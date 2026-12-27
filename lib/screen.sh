# shellcheck shell=bash
# lib/screen.sh — the screen server on a second machine (docs/web-proxy.md, *Screens on one machine, sessions on another*), brought to
# main by deploy.sh after a release. Off unless SALA_SCREEN_SSH (the environment, else sala's config file) names that machine by its
# ssh destination: then nothing here runs and a deploy reads as it did.
#   screen_host             the ssh destination, or nothing
#   screen_update <commit>  the screen machine updated for release <commit>; SCREEN_NOTE = what the release's summary line adds ("" = nothing)
#   screen_remote <commit>  the work on the screen machine itself; deploy.sh sends this function over ssh and never calls it here

# screen_remote <commit>: 0 = moved to the commit and answering, 10 = nothing to do, 11 = no screen server is set up and enabled
# on this machine (nothing touched), 12 = updated to main, which is not that commit (the last line names it), anything else =
# failed, with why on the last line. The work itself is the system unit sala-screen-update.service (web/contrib), which the releasing
# account may start and nothing more: it takes main, not a commit. No unit of the releasing account is made or started; one left from
# before the server had its own account is a failure, so that a server nothing updates any more is said at every release.
screen_remote() {
    set -u
    local sha="$1" co="${SALA_SCREEN_ROOT:-}/opt/sala-screen/checkout" mark="$HOME/.local/state/sala-screen/deployed" u state head="" current=1
    local units=(sala-screen-web.service sala-screen-proxy.service) update=sala-screen-update.service
    [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "not a 40-hex commit: $sha"; return 1; }
    if [ ! -e "$co/.git" ]; then
        [ -e "$HOME/salamander-screen/.git" ] || return 11
        state="$(XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" systemctl --user is-enabled "${units[0]}" 2>/dev/null)"
        case "$state" in disabled|masked|not-found) return 11 ;; esac
        echo "it still runs under this account and is no longer updated; docs/web-proxy.md, The screen server's account, moves it"
        return 1
    fi
    # the checkout is another account's, and what main holds runs as that account: its HEAD is taken only as a commit
    # no link anywhere below its home is followed: one could name a file that only this account can read
    at() { local c; c="$(timeout 5 python3 -I -c 'import os, stat, sys
fd = os.open(sys.argv[1], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
for name, flags in ((".git", os.O_DIRECTORY), ("HEAD", os.O_NONBLOCK)):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | flags, dir_fd=fd)
if stat.S_ISREG(os.fstat(fd).st_mode):
    sys.stdout.buffer.write(os.read(fd, 40))' "$co" 2>/dev/null | tr -d '\0')"; [[ "$c" =~ ^[0-9a-f]{40}$ ]] && printf '%s' "$c"; }
    for u in "${units[@]}"; do
        state="$(systemctl is-enabled "$u" 2>/dev/null)"
        case "$state" in
            enabled|enabled-runtime) ;;
            '') echo "cannot ask the service manager about $u"; return 1 ;;
            *) return 11 ;;
        esac
    done
    # a detached checkout: HEAD is the commit, read with no git, which refuses another account's repository
    head="$(at)"
    [ "$(cat "$mark" 2>/dev/null)" = "$sha $head" ] || current=0
    for u in "${units[@]}"; do systemctl is-active --quiet "$u" || current=0; done
    [ "$current" = 0 ] || return 10
    rm -f "${mark:?}"
    systemctl --no-ask-password start "$update" || { echo "$update failed (journalctl -u $update -u ${units[0]} -u ${units[1]})"; return 1; }
    for u in "${units[@]}"; do systemctl is-active --quiet "$u" || { echo "$u is not running after the update"; return 1; }; done
    head="$(at)"; [ -n "$head" ] || { echo "$co names no commit after the update"; return 1; }
    mkdir -p "${mark%/*}" && printf '%s\n' "$sha $head" > "$mark" || { echo "cannot write $mark"; return 1; }
    [ "$head" = "$sha" ] || { echo "${head:0:9}"; return 12; }
}

screen_host() {
    local h="${SALA_SCREEN_SSH:-}"
    [ -n "$h" ] || h="$( (grep -E '^(export )?SALA_SCREEN_SSH=' "${SALA_CONFIG:-$HOME/.config/salamander/config}" 2>/dev/null || true) | tail -1 | cut -d= -f2- | sed -e 's/[[:space:]]*#.*$//' -e "s/[\"']//g" -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    printf '%s' "$h"
}

# A failure never fails the deploy: the sessions' machine is already live, and a failed deploy would roll it back and pause every
# release for a machine that only draws screens. The summary line says it instead, and the next deploy tries again.
SCREEN_NOTE=""
screen_update() {
    local sha="$1" host out why rc=0 limit=()
    SCREEN_NOTE=""
    host="$(screen_host)"
    [ -n "$host" ] || return 0
    if [[ "$host" == -* || ! "$host" =~ ^[A-Za-z0-9_.@-]+$ ]]; then
        SCREEN_NOTE="screen server: NOT updated (SALA_SCREEN_SSH is not an ssh destination)"
        return 0
    fi
    ! command -v timeout >/dev/null 2>&1 || limit=(timeout 600)
    out="$({ declare -f screen_remote; echo 'screen_remote "$@" </dev/null; exit $?'; } \
        | ${limit[@]+"${limit[@]}"} ssh -o BatchMode=yes -o ConnectTimeout=10 "$host" bash -s -- "$sha" 2>&1)" || rc=$?
    case "$rc" in
        0) SCREEN_NOTE="screen server: updated" ;;
        10) echo "screen server: already updated for ${sha:0:9}" ;;
        12) SCREEN_NOTE="screen server: updated to main ($(printf '%s\n' "$out" | tail -1 | cut -c1-9)), not this commit" ;;
        11) echo "screen server: none set up and enabled on $host; nothing done there" ;;
        *)  [ -z "$out" ] || printf '%s\n' "$out" | sed 's/^/  screen: /' >&2
            why="$(printf '%s\n' "$out" | sed '/^[[:space:]]*$/d' | tail -1 | cut -c1-160)"
            [ "$rc" != 124 ] || why="no answer in 600 s"
            SCREEN_NOTE="screen server: NOT updated (${why:-exit $rc})" ;;
    esac
}
