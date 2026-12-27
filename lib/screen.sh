# shellcheck shell=bash
# lib/screen.sh — the screen server on a second machine (docs/web-proxy.md, *Screens on one machine, sessions on another*), kept at
# the released commit by deploy.sh. Off unless SALA_SCREEN_SSH (the environment, else sala's config file) names that machine by its
# ssh destination: then nothing here runs and a deploy reads as it did.
#   screen_host             the ssh destination, or nothing
#   screen_update <commit>  the screen machine brought to <commit>; SCREEN_NOTE = what the release's summary line adds ("" = nothing)
#   screen_remote <commit>  the work on the screen machine itself; deploy.sh sends this function over ssh and never calls it here

# screen_remote <commit>: 0 = moved to the commit and answering, 10 = it already was, 11 = no screen server is set up and enabled
# on this machine (nothing touched), anything else = failed, with why on the last line. Its checkout and units are fixed: the unit
# files in web/contrib name the same checkout.
screen_remote() {
    set -u
    local sha="$1" co="$HOME/salamander-screen" mark="$HOME/.local/state/sala-screen/deployed" u state i current=1
    local units=(sala-screen-web.service sala-screen-proxy.service)
    export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    [[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "not a 40-hex commit: $sha"; return 1; }
    [ -e "$co/.git" ] || return 11
    for u in "${units[@]}"; do
        state="$(systemctl --user is-enabled "$u" 2>/dev/null)"
        case "$state" in
            enabled|enabled-runtime) ;;
            '') echo "cannot ask the service manager about $u"; return 1 ;;
            *) return 11 ;;
        esac
    done
    [ "$(cat "$mark" 2>/dev/null)" = "$sha" ] || current=0
    for u in "${units[@]}"; do systemctl --user is-active --quiet "$u" || current=0; done
    [ "$current" = 0 ] || return 10
    [ -z "$(git -C "$co" status --porcelain --untracked-files=no)" ] || { echo "local changes in $co; left as it was"; return 1; }
    # the object store is shared with the machine's own checkout, whose pull job may be fetching at the same moment
    for i in 1 2 3; do
        git -C "$co" cat-file -e "$sha^{commit}" 2>/dev/null && break
        git -C "$co" fetch --quiet origin 2>/dev/null || sleep 2
    done
    git -C "$co" cat-file -e "$sha^{commit}" 2>/dev/null || { echo "the commit could not be fetched into $co"; return 1; }
    # a commit from before the screen server would start the whole app here, or nothing
    git -C "$co" cat-file -e "$sha:web/contrib/sala-screen-web" 2>/dev/null || { echo "that commit has no screen server; $co left as it was"; return 1; }
    rm -f "$mark"
    git -C "$co" checkout --quiet --detach "$sha" || { echo "checkout failed in $co"; return 1; }
    (cd "$co/web" && uv sync --frozen --quiet) || { echo "uv sync --frozen failed in $co/web"; return 1; }
    systemctl --user daemon-reload || { echo "daemon-reload failed"; return 1; }
    systemctl --user reset-failed "${units[@]}" >/dev/null 2>&1
    systemctl --user restart "${units[@]}" || { echo "the screen units did not restart (journalctl --user -u ${units[0]} -u ${units[1]})"; return 1; }
    for i in $(seq 20); do
        curl --silent --fail --max-time 5 --output /dev/null --unix-socket "$XDG_RUNTIME_DIR/sala-screen/web.sock" http://localhost/manifest.webmanifest && break
        [ "$i" != 20 ] || { echo "sala-web there does not answer after the restart"; return 1; }
        sleep 1
    done
    for u in "${units[@]}"; do systemctl --user is-active --quiet "$u" || { echo "$u is not running after the restart"; return 1; }; done
    mkdir -p "${mark%/*}" && printf '%s\n' "$sha" > "$mark" || { echo "cannot write $mark"; return 1; }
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
        10) echo "screen server: already at ${sha:0:9}" ;;
        11) echo "screen server: none set up and enabled on $host; nothing done there" ;;
        *)  [ -z "$out" ] || printf '%s\n' "$out" | sed 's/^/  screen: /' >&2
            why="$(printf '%s\n' "$out" | sed '/^[[:space:]]*$/d' | tail -1 | cut -c1-160)"
            [ "$rc" != 124 ] || why="no answer in 600 s"
            SCREEN_NOTE="screen server: NOT updated (${why:-exit $rc})" ;;
    esac
}
