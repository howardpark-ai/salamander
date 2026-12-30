#!/usr/bin/env bash
# deploy.sh — bring the production checkout to origin/main. sala runs straight from this checkout
# (~/.local/bin/sala is a symlink into it), so whatever lands here is live at the next `sala` call. main is production:
# this checkout is deployed to, never worked in (CONTRIBUTING.md).
#
#   ./deploy.sh              the drift check, fetch, `bash -n` the incoming tree, fast-forward main, `bash -n` again on
#                            disk, re-run install.sh when the change needs it, one `changed:` line
#   DEPLOY_TO=<sha> ./deploy.sh   (also with --dry-run) deploy exactly that 40-hex commit, which must be on origin/main: a fast-forward to it, never to a later tip;
#                            a checkout already at it or past it prints "changed: nothing". release.sh sets it to the PR's merge commit
#   ./deploy.sh --now        a deploy that restarts sala-web at once, without the wait for quiet (below)
#   ./deploy.sh --check      the drift check only: report, change nothing (no fetch; GitHub's main is read with ls-remote)
#   ./deploy.sh --dry-run    the drift check, fetch, and what a deploy would do (commits, files, install.sh, notes); the
#                            checkout is not touched (the fetch moves only the remote-tracking ref origin/main and, best effort, adds tags, which `sala version` reads)
#   ./deploy.sh --web        the web step alone (below), in this checkout: after a deploy whose web step failed
#   ./deploy.sh --screen     the screen server's step alone (below), at this checkout's commit; exit 1 when it fails
#   ./deploy.sh --rollback   the drift check (on main, clean, nothing unpushed), then `git reset --keep` to the last good commit
#                            (the record below) and, when web files differ between the two, the web step again; refuses
#                            with no record, or when the record is not HEAD or an ancestor of it, and then changes nothing
#   DEPLOY_TO=<sha> ./deploy.sh --rollback   the same, to that 40-hex commit (HEAD or an ancestor of it) instead of the record's; a
#                            record that is not that commit or older is moved to it. release.sh rolls back this way
#
# The web app lives under web/ (sala-web, once merged in; Wed Oct 14th 2026). A deploy that brings a file under web/ runs
# its own deploy after the fast-forward, the way web/docs/deploying.md says: `uv sync --frozen` in web/, then
# `systemctl --user restart sala-web.service` (systemd holds the socket, so the restart drops no request). Nothing of
# that runs for a change elsewhere, and a web-only change runs nothing of sala's install (install.sh is re-run only for
# the files below). Without a web/pyproject.toml the step is a line and nothing else, so this is inert until web/ exists.
# A change under web/ that only holds tests or documents (web_file_inert, below: web/tests/, web/docs/, *.md, ...) runs
# nothing either: a running server reads neither, so sala-web is not restarted for it (an open page is told nothing).
# THE QUIET WAIT (lib/webunits.sh): a deploy that will restart sala-web first waits while sala is in use: someone typed, an answer is
# being produced, or a tmux client was used, and only while sala-web is active; at most 7200 s (SALA_DEPLOY_QUIET_CAP_S) counted
# from the first wait, then it goes on and says so. A commit named urgent (bash lib/webunits.sh urgent <commit>) in what it would
# deploy goes at once. It waits BEFORE the fast-forward (the old server never serves new files) and BEFORE it takes its locks, only
# for a change under web/ (not tests or documents) or to lib/webunits.sh; under the locks it looks again, and lets them go to
# wait more. --now skips it, and so does the file <state>/restart-now (used up by the deploy that sees it, also one already
# waiting): the way to hurry a release. --web and --rollback never wait. A release's engine holds its own lock while this
# waits (release.toml [wait] lock_s covers it): a --rollback or --now by hand goes on beside such a wait. After a --rollback, or
# once the engine pauses its release queue (before a rollback of its own waits for that lock), the waiting deploy refuses.
#
# THE SCREEN SERVER (lib/screen.sh; docs/web-proxy.md): off unless SALA_SCREEN_SSH names a second machine that draws the screens. Then
# a deploy, a run with nothing to deploy and a rollback have the screen server there take main and restart, when one is set up and enabled
# there (its update unit takes no commit, so a rollback does not move it back). A failure there is said in the summary line and never fails the deploy. --web leaves it alone.
#
# The drift check refuses a checkout with uncommitted changes to tracked files (untracked files are only listed, and
# .claude/ not even that), one not on main, or one with commits that are not on origin/main.
# A deploy refuses while a recycle or revive holds the recycle lock, because a driver that
# sources lib/ halfway through its run would mix two versions (SALA_DEPLOY_LOCK_WAIT=<s> waits that long first; release.sh
# sets it).
# install.sh is re-run only when install.sh or config.example changed: it is idempotent and restarts nothing (two
# symlinks into this checkout, the config seeded only when missing, warnings; web units of the old name migrated, lib/webunits.sh).
# release.sh sets SALA_RELEASE_RUN=1 for its deploy, and install.sh then leaves out its tmux, Claude Code and systemd setup hints (warnings stay); a run by hand prints them.
# bin/salamander is linked, not copied, so a change to it needs no install. The systemd units are copied by hand, so a change under systemd/ is reported, not installed.
# Never restarts the tmux server, a session or a unit of sala's: the long-running pieces (sala-follow.service, a recycle's
# retry worker) keep the code they started with until their own next start, and the `note:` lines say so. The one unit
# it restarts is the web app's, sala-web.service, and only for a file under web/ (above).
# A deploy that finished every step (fast-forward, `bash -n`, install, the web step) writes <state>/last-good, one 40-hex commit,
# and holds <state>/deploy.lock from the drift check to its end, so two deploys never run at once (the second refuses, or waits
# SALA_DEPLOY_LOCK_WAIT seconds first; the same value also bounds the wait for the recycle lock, so the worst case is twice it). A deploy that fails after the fast-forward runs the rollback itself and says
# "rolled back to <sha>"; with no record it says so and rolls nothing back. <state> is the log directory of the recycle lock
# (SALA_LOG_DIR, the config file's, else ~/.claude); SALA_DEPLOY_STATE=<dir> sets it apart (a drill on a scratch checkout).
# The release engine's own lock (~/.local/state/salamander/releases/deploy.lock, SALA_RELEASE_LOCK moves it) is taken as well, unless
# SALA_DEPLOY_LOCK_HELD=1 says the caller (the engine, by release.toml) holds it.
# SALA_DEPLOY_CHECKOUT=<dir> points it at another checkout (default: the directory this script is in), so a branch's
# deploy.sh can check production before it is merged.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
CO="$(cd "${SALA_DEPLOY_CHECKOUT:-$HERE}" && pwd)"
MODE=deploy; NOW=0
case "${1:-}" in
    '') ;;
    --now) NOW=1 ;;
    --check) MODE=check ;;
    --dry-run) MODE=dry ;;
    --web) MODE=web ;;
    --rollback) MODE=rollback ;;
    --screen) MODE=screen ;;
    -h|--help) sed -n '2,63p' "$0"; exit 0 ;;
    *) echo "usage: deploy.sh [--now | --check | --dry-run | --web | --screen | --rollback]" >&2; exit 2 ;;
esac
g() { git -C "$CO" "$@"; }
short() { g rev-parse --short "$1"; }
refuse() { echo "deploy refused: $*" >&2; exit 1; }

# The web step: the web app's venv synced to its lockfile, then its unit restarted (sala-web's own deploy, web/docs/deploying.md).
# Run after the fast-forward when a file under web/ (or lib/webunits.sh, this step's own code) changed, and by `--web` alone; never for a change elsewhere. An install
# whose web units still have their old name is migrated instead of restarted (lib/webunits.sh: the new units installed and
# started as the old ones ran, the old ones stopped, disabled and left as aliases, their drop-ins copied to the new units, the state
# directory moved (or merged into the new one, with the web service stopped: also on an install migrated earlier), the old socket paths and the old command kept working for one release).
. "$HERE/lib/webunits.sh"
# The screen server on a second machine (lib/screen.sh): does nothing unless SALA_SCREEN_SSH is set.
. "$HERE/lib/screen.sh"
deploy_web() {
    [ -f "$CO/web/pyproject.toml" ] || { echo "web: no web/pyproject.toml in $CO; nothing to sync or restart"; return 0; }
    command -v uv >/dev/null 2>&1 || { echo "web: uv is not on PATH; the venv was not synced and sala-web not restarted" >&2; return 1; }
    (cd "$CO/web" && uv sync --frozen 2>&1 | sed 's/^/  web: /'; exit "${PIPESTATUS[0]}") || { echo "web: uv sync --frozen failed in $CO/web; sala-web not restarted" >&2; return 1; }
    if web_legacy_name >/dev/null; then
        web_migrate "$CO" || { echo "web: the migration of the units from their old name failed" >&2; return 1; }
        echo "web: venv synced (uv sync --frozen in web/), units migrated to sala-web"
        return 0
    fi
    web_legacy_cmd_link "$CO" || return 1   # the old command's link, while the old name's units still exist as aliases
    web_state_merge || { echo "web: the old state directory could not be merged into the new one; sala-web not restarted" >&2; return 1; }
    systemctl --user restart sala-web.service || { echo "web: the restart of sala-web.service failed" >&2; return 1; }
    echo "web: venv synced (uv sync --frozen in web/), sala-web.service restarted"
    echo "  restarted sala-web.service"   # the release report's `restarted:` list is read from lines of exactly this shape
}
if [ "$MODE" = web ]; then deploy_web || exit 1; exit 0; fi

# The one place that says which files under web/ leave sala-web alone: tests and documents, which a running server reads
# neither of. Anything else under web/ (code, the page's files, the lockfile, the units, tools) restarts it.
web_file_inert() {
    case "$1" in
        web/tests/*|web/docs/*|web/*.md|web/LICENSE*|web/.gitignore) return 0 ;;
    esac
    return 1
}

# The shell files of a revision: tracked *.sh, bin/salamander, and anything whose first line is a sh/bash shebang.
shell_files_at() {
    local rev="$1" f
    g ls-tree -r --name-only "$rev" | while IFS= read -r f; do
        case "$f" in
            *.sh|bin/salamander) echo "$f" ;;
            *.py|*.md|*.c|*.plist|*.service|*.timer|*.yml|LICENSE|.gitignore) ;;
            *) first="$(g show "$rev:$f" 2>/dev/null | sed -n 1p | tr -d '\0')"; [[ "$first" =~ ^#!.*[/\ ](ba)?sh(\ |$) ]] && echo "$f" ;;
        esac
    done
}
syntax_at() {  # <rev> → 0 when every shell file of that revision parses; prints the ones that do not
    local rev="$1" f bad=0
    while IFS= read -r f; do
        if ! out="$(g show "$rev:$f" | bash -n 2>&1)"; then echo "  bash -n failed: $f: $(echo "$out" | sed -n 1p)" >&2; bad=1; fi
    done < <(shell_files_at "$rev")
    return $bad
}

LOGD="$( (grep -E '^SALA_LOG_DIR=' "${SALA_CONFIG:-$HOME/.config/salamander/config}" 2>/dev/null || true) | tail -1 | cut -d= -f2- | tr -d '"' )"
LOGD="${SALA_LOG_DIR:-${LOGD:-$HOME/.claude}}"; LOGD="${LOGD/#\~/$HOME}"
LOCK="$LOGD/salamander-recycle.lock"
STATE="${SALA_DEPLOY_STATE:-$LOGD}"; LASTGOOD="$STATE/last-good"

QUIET="$(web_quiet_dir)"
# A release's deploy that waits for quiet holds <quiet>/release-waiting: its engine holds the release lock meanwhile, and a
# rollback by hand must not be refused for that.
release_waiting() { [ -e "$QUIET/release-waiting" ] && ! flock -n -x "$QUIET/release-waiting" true 2>/dev/null; }
mark_waiting() {
    [ "${SALA_DEPLOY_LOCK_HELD:-}" = 1 ] && [ -z "${WFD:-}" ] && command -v flock >/dev/null 2>&1 || return 0
    { mkdir -p "$QUIET" && : >> "$QUIET/release-waiting"; } 2>/dev/null || return 0
    exec {WFD}>>"$QUIET/release-waiting"
    flock -s -n "$WFD" || true
}

# The deploy lock, held from here to the end of a deploy or a rollback (fd closes with the process).
take_locks() {
    mkdir -p "$STATE"
    if command -v flock >/dev/null 2>&1; then
        exec {DLFD}>"$STATE/deploy.lock"   # the commands that run long or start others (install.sh, the web step) are called with {DLFD}>&- {ELFD}>&-, so none inherits the lock
        flock -w "${SALA_DEPLOY_LOCK_WAIT:-0}" "$DLFD" || refuse "another deploy or rollback holds the deploy lock ($STATE/deploy.lock); try again once it has ended"
        # The release engine's own deploy lock is a second file: <release.toml state_dir>/deploy.lock, ~/.local/state/salamander/releases
        # on a real install, while $STATE above is the log directory (~/.claude). A deploy by hand takes it too, so it cannot run beside
        # a release's deploy. The engine holds it while it runs this script and says so with SALA_DEPLOY_LOCK_HELD=1 (release.toml
        # [deploy] env); taking it then would wait for the engine itself. Taken after $STATE's lock by hand, the engine takes only this one.
        if [ "${SALA_DEPLOY_LOCK_HELD:-}" = 1 ]; then
            exec {ELFD}>/dev/null
        elif { [ "$MODE" = rollback ] || [ "$NOW" = 1 ]; } && release_waiting; then
            echo "a release is waiting for quiet: going on beside it"
            exec {ELFD}>/dev/null
        else
            ELOCK="${SALA_RELEASE_LOCK:-$HOME/.local/state/salamander/releases/deploy.lock}"; mkdir -p "$(dirname "$ELOCK")"
            exec {ELFD}>"$ELOCK"
            flock -w "${SALA_DEPLOY_LOCK_WAIT:-0}" "$ELFD" || refuse "a release holds the release engine's deploy lock ($ELOCK); try again once it has ended"
        fi
    else
        exec {DLFD}>/dev/null; exec {ELFD}>/dev/null   # no flock: nothing is held, but the fds are still there to close
    fi
}

# the urgent names whose commit is in HEAD already are done with: left, they would end every wait until they lapse
prune_urgent() {
    local u at c
    [ -r "$QUIET/urgent" ] || return 0
    while read -r u at; do
        c="$(g rev-parse --verify --quiet "$u^{commit}" 2>/dev/null)" && g merge-base --is-ancestor "$c" HEAD && web_quiet_deployed "$c" || true
    done < <(cat "$QUIET/urgent")
}

# The commits of a deploy that will restart sala-web, one a line; status 1 when this one will not (or would be refused). It
# changes nothing but origin/main (the fetch).
restart_commits() {
    local new f web=0
    [ "$(g symbolic-ref --quiet --short HEAD 2>/dev/null)" = main ] && [ -z "$(g --no-optional-locks status --porcelain --untracked-files=no)" ] || return 1
    g fetch --quiet origin main 2>/dev/null || return 1
    prune_urgent
    new="${DEPLOY_TO:-$(g rev-parse origin/main 2>/dev/null)}"
    [[ "$new" =~ ^[0-9a-f]{40}$ ]] && g merge-base --is-ancestor "$new" origin/main 2>/dev/null && g merge-base --is-ancestor HEAD "$new" 2>/dev/null || return 1
    g cat-file -e "$new:web/pyproject.toml" 2>/dev/null || return 1
    while IFS= read -r f; do
        case "$f" in web/*|lib/webunits.sh) web_file_inert "$f" || web=1 ;; esac
    done < <(g diff --name-only HEAD "$new")
    [ $web = 1 ] && g rev-list "HEAD..$new"
}

if [ "$MODE" = deploy ] && [ "$NOW" = 0 ]; then
    _WEB_QUIET_ROLLED="$(cat "$QUIET/rolled-back" 2>/dev/null || true)"
    if [ "${SALA_DEPLOY_LOCK_HELD:-}" = 1 ]; then   # the engine's queue pause lies beside its lock
        pause="${SALA_RELEASE_LOCK:-$HOME/.local/state/salamander/releases/deploy.lock}"; pause="${pause%/*}/queue.paused"
        [ -f "$pause" ] || _WEB_QUIET_PAUSE="$pause"
    fi
    while :; do
        if commits="$(restart_commits)"; then
            mark_waiting
            # shellcheck disable=SC2086  # one commit a word
            web_quiet_wait "$STATE/restart-now" $commits
        fi
        take_locks
        # shellcheck disable=SC2086
        commits="$(restart_commits)" && (exec {DLFD}>&- {ELFD}>&-; web_quiet_holds $commits) || break   # what it runs inherits no lock
        exec {DLFD}>&- {ELFD}>&-   # never wait holding them: a rollback must get in
    done
    [ -z "${WFD:-}" ] || exec {WFD}>&-
    ! _web_quiet_rolled_back || refuse "a rollback ran while this deploy waited for quiet; nothing was deployed (deploy again to go forward)"
    [ -z "${_WEB_QUIET_UNTIL:-}" ] || ! _web_quiet_paused || refuse "the release queue was paused while this deploy waited for quiet (a rollback may be waiting for the lock); nothing was deployed"
elif [ "$MODE" = deploy ] || [ "$MODE" = rollback ] || [ "$MODE" = screen ]; then
    take_locks
fi

record_good() {  # <commit>: written whole, then moved into place
    { printf '%s\n' "$1" > "$LASTGOOD.tmp" && mv -f "$LASTGOOD.tmp" "$LASTGOOD"; } || echo "warning: could not write $LASTGOOD; a later failed deploy cannot roll back to this one" >&2
}

# The rollback: the checkout back to the last good commit, or to the commit given as $1 (--rollback with DEPLOY_TO), the web step again when web files differ between the two.
# The target must be HEAD or an ancestor of HEAD (a rollback goes back along this branch, never sideways). RESET_DONE=1 once
# the checkout was moved, so a caller can tell "nothing rolled back" from "rolled back, then the web step failed".
RESET_DONE=0
rollback() {  # [<commit>]
    local to="${1:-}" good what=last-good cur f web=0
    if [ -n "$to" ]; then
        good="$to"; what=DEPLOY_TO
        [[ "$good" =~ ^[0-9a-f]{40}$ ]] && g cat-file -e "$good^{commit}" 2>/dev/null || { echo "rollback: DEPLOY_TO '$good' is not a full 40-hex commit of $CO; nothing rolled back" >&2; return 1; }
    else
        [ -f "$LASTGOOD" ] || { echo "rollback: no last-good record ($LASTGOOD); nothing rolled back" >&2; return 1; }
        good="$(cat "$LASTGOOD")"
        [[ "$good" =~ ^[0-9a-f]{40}$ ]] && g cat-file -e "$good^{commit}" 2>/dev/null || { echo "rollback: $LASTGOOD does not hold a commit of $CO; nothing rolled back" >&2; return 1; }
    fi
    cur="$(g rev-parse HEAD)"
    g merge-base --is-ancestor "$good" "$cur" || { echo "rollback: $what $(short "$good") is neither HEAD ($(short "$cur")) nor an ancestor of it; nothing rolled back" >&2; return 1; }
    if [ "$cur" != "$good" ]; then
        g reset --keep --quiet "$good" || { echo "rollback: git reset --keep to $(short "$good") failed in $CO" >&2; return 1; }
        RESET_DONE=1
    fi
    # a record left ahead of the target would send a later failed deploy back to a commit that was just rolled back
    if [ -n "$to" ] && [ -f "$LASTGOOD" ] && ! g merge-base --is-ancestor "$(cat "$LASTGOOD")" "$good" 2>/dev/null; then record_good "$good"; fi
    if [ "$cur" != "$good" ]; then
        while IFS= read -r f; do
            case "$f" in web/*|lib/webunits.sh) web_file_inert "$f" || web=1 ;; esac
        done < <(g diff --name-only "$good" "$cur")
        if [ $web = 1 ]; then deploy_web {DLFD}>&- {ELFD}>&- || { echo "rollback: the checkout is back at $(short "$good"), but the web step of the rollback failed; run ./deploy.sh --web in $CO once the cause is fixed" >&2; return 1; }; fi
    fi
    echo "rolled back to $good"
}

# --- the drift check ---------------------------------------------------------------------------------------------------
drift=()
branch="$(g symbolic-ref --quiet --short HEAD 2>/dev/null || echo "detached HEAD at $(short HEAD)")"
[ "$branch" = main ] || drift+=("not on main ($branch)")
dirty="$(g status --porcelain --untracked-files=no)"
[ -z "$dirty" ] || drift+=("uncommitted changes to tracked files: $(echo "$dirty" | awk '{print $NF}' | sed -n 1,8p | paste -sd' ')")
g rev-parse --verify --quiet origin/main >/dev/null || refuse "no origin/main in $CO"
ahead="$(g rev-list --count origin/main..HEAD)"
[ "$ahead" = 0 ] || drift+=("$ahead commit(s) not on origin/main: $(g log -n5 --format=%h origin/main..HEAD | paste -sd' ')")
untracked="$(g status --porcelain --untracked-files=normal | sed -n 's/^?? //p' | grep -v '^\.claude/$' || true)"
behind="$(g rev-list --count HEAD..origin/main)"
refuse_drift() {
    refuse "the production checkout $CO has drifted — $(IFS=';'; echo "${drift[*]}" | sed 's/;/; /g'). Work happens on a branch in a worktree, never here (CONTRIBUTING.md)"
}
# A rollback by hand moves the checkout, so it passes the same drift check first (main, clean, nothing unpushed), then the
# record must be HEAD or an ancestor of it (rollback() above)
if [ "$MODE" = rollback ]; then
    [ ${#drift[@]} = 0 ] || refuse_drift
    rc=0; rollback "${DEPLOY_TO:-}" || rc=$?
    # a deploy waiting for quiet reads this and gives up: it would otherwise deploy past what was just rolled back
    if [ $rc = 0 ] || [ $RESET_DONE = 1 ]; then { mkdir -p "$QUIET" && printf '%s %s\n' "$(date +%s)" "$$" > "$QUIET/rolled-back"; } 2>/dev/null || echo "warning: could not write $QUIET/rolled-back; stop a waiting release by hand" >&2; fi
    [ $rc = 0 ] || exit 1
    screen_update "$(g rev-parse HEAD)" {DLFD}>&- {ELFD}>&-
    [ -z "$SCREEN_NOTE" ] || echo "$SCREEN_NOTE"
    exit 0
fi
# The screen step alone, at this checkout's commit: the first run after the screen server is set up, or a retry. Only a released commit, so
# the drift check holds here too.
if [ "$MODE" = screen ]; then
    [ ${#drift[@]} = 0 ] || refuse_drift
    [ -n "$(screen_host)" ] || { echo "screen server: SALA_SCREEN_SSH is not set; nothing to do"; exit 0; }
    screen_update "$(g rev-parse HEAD)" {DLFD}>&- {ELFD}>&-
    [ -z "$SCREEN_NOTE" ] || echo "$SCREEN_NOTE"
    [[ "$SCREEN_NOTE" != *"NOT updated"* ]] || exit 1
    exit 0
fi

if [ "$MODE" = check ]; then
    if [ ${#drift[@]} = 0 ]; then
        echo "drift check of $CO: clean — on main at $(short HEAD), no changes to tracked files, nothing that is not on origin/main"
    else
        echo "drift check of $CO: DRIFT"; printf '  %s\n' "${drift[@]}"
    fi
    [ -z "$untracked" ] || echo "  note: untracked files besides .claude/ (not drift, but a fast-forward that adds one of these paths fails): $(echo "$untracked" | sed -n 1,8p | paste -sd' ')"
    # the time in SALA_TZ (the environment, else the config file's line); with none set, this machine's own local time, labelled by its zone
    ZONE="$( (grep -E '^(export )?SALA_TZ=' "${SALA_CONFIG:-$HOME/.config/salamander/config}" 2>/dev/null || true) | tail -1 | cut -d= -f2- | sed -e 's/[[:space:]]*#.*$//' -e "s/[\"']//g" )"
    ZONE="${SALA_TZ:-$ZONE}"
    if [ -n "$ZONE" ]; then fetched="$(TZ="$ZONE" date -r "$(g rev-parse --path-format=absolute --git-path FETCH_HEAD)" '+%F %H:%M %Z' 2>/dev/null || true)"
    else fetched="$(date -r "$(g rev-parse --path-format=absolute --git-path FETCH_HEAD)" '+%F %H:%M %Z' 2>/dev/null || true)"; fi
    echo "  origin/main as last fetched${fetched:+ ($fetched)}: $(short origin/main); HEAD is $behind commit(s) behind it"
    if remote="$(g ls-remote --quiet origin refs/heads/main 2>/dev/null | cut -f1)" && [ -n "$remote" ]; then
        if [ "$remote" = "$(g rev-parse origin/main)" ]; then echo "  main on GitHub: ${remote:0:7}, the same"
        else echo "  main on GitHub: ${remote:0:7}, moved since the last fetch (a deploy fetches it)"; fi
    else
        echo "  main on GitHub: not reachable from here (ls-remote failed)"
    fi
    [ ${#drift[@]} = 0 ]; exit
fi

[ ${#drift[@]} = 0 ] || refuse_drift

recycle_free() {
    if command -v flock >/dev/null 2>&1 && [ -e "$LOCK" ] && ! flock -w "${SALA_DEPLOY_LOCK_WAIT:-0}" "$LOCK" true 2>/dev/null; then   # release.sh waits; by hand it is a refusal
        [ "$MODE" = dry ] && echo "note: a recycle or revive holds the recycle lock right now; a deploy would be refused until it ends" \
            || refuse "a recycle or revive holds the recycle lock ($LOCK); deploy once it has ended (sala's log says when)"
    fi
}
recycle_free

# --- fetch and plan ------------------------------------------------------------------------------------------------------
if ! g fetch --quiet origin main 2>/dev/null; then
    url="$(g remote get-url origin 2>/dev/null | sed -E 's#//[^/@]*@#//#' || true)"     # never a credential that sits in the URL
    refuse "cannot fetch main from origin (${url:-no origin remote})"
fi
# The tags `sala version` reads. Best effort: a tag that moved upstream, or a local tag of the same name at another commit, makes
# this fetch exit 1 ("would clobber existing tag"), and that must never fail a deploy whose main fetch worked.
g fetch --quiet --tags origin 2>/dev/null || true
OLD="$(g rev-parse HEAD)"; NEW="$(g rev-parse origin/main)"
# Nothing to deploy here: the screen server is still brought to HEAD (the retry after a failed update), and only what happened there is a change.
nothing_to_deploy() {  # <why>
    echo "$1"
    [ "$MODE" = dry ] || screen_update "$(g rev-parse HEAD)" {DLFD}>&- {ELFD}>&-
    echo "changed: ${SCREEN_NOTE:-nothing}"; exit 0
}
# DEPLOY_TO=<40-hex commit>: deploy exactly that commit (release.sh passes the PR's merge commit), never a later tip of main. It must be a commit of origin/main (after the fetch above);
# a checkout already at it or past it has nothing to deploy.
if [ -n "${DEPLOY_TO:-}" ]; then
    [[ "$DEPLOY_TO" =~ ^[0-9a-f]{40}$ ]] || refuse "DEPLOY_TO is '$DEPLOY_TO': it must be a full 40-hex commit"
    g cat-file -e "$DEPLOY_TO^{commit}" 2>/dev/null || refuse "DEPLOY_TO ${DEPLOY_TO:0:7} is not a commit of $CO, even after the fetch of main"
    g merge-base --is-ancestor "$DEPLOY_TO" origin/main || refuse "DEPLOY_TO ${DEPLOY_TO:0:7} is not on origin/main ($(short origin/main))"
    ! g merge-base --is-ancestor "$DEPLOY_TO" "$OLD" || nothing_to_deploy "already at or past ${DEPLOY_TO:0:7} (HEAD is $(short HEAD)); nothing to deploy"
    NEW="$DEPLOY_TO"
fi
[ "$OLD" != "$NEW" ] || nothing_to_deploy "already at origin/main ($(short HEAD)); nothing to deploy"
g merge-base --is-ancestor "$OLD" "$NEW" || refuse "${DEPLOY_TO:+DEPLOY_TO }origin/main ($(short "$NEW")) does not contain HEAD ($(short "$OLD")); this checkout has commits of its own, or main was rewritten"
files="$(g diff --name-only "$OLD" "$NEW")"
ncommits="$(g rev-list --count "$OLD..$NEW")"; nfiles="$(echo "$files" | grep -c . || true)"
echo "deploying $(short "$OLD")..$(short "$NEW") to $CO, $ncommits commit(s):"; g log --oneline "$OLD..$NEW" | sed 's/^/  /'
echo "files:"; echo "$files" | sed 's/^/  /'
install=0; web=0; web_inert=0; notes=()
while IFS= read -r f; do
    case "$f" in
        web/*|lib/webunits.sh)   # the web app (and lib/webunits.sh, the web step's own code): deploy_web after the fast-forward; nothing of sala's install for it
            if web_file_inert "$f"; then web_inert=1; else web=1; fi ;;
        install.sh|config.example) install=1 ;;
        systemd/*) notes+=("$f changed: the installed copy in ~/.config/systemd/user is not updated by a deploy; copy it and daemon-reload by hand, and restart the unit when it suits") ;;
        lib/follow.*|lib/common.sh|bin/salamander) notes+=("$f changed: sala-follow.service is resident and keeps the code it started with until its next restart (a deploy restarts nothing)") ;;
    esac
done <<< "$files"
[ $install = 1 ] && echo "install.sh: re-run (install.sh or config.example changed)" || echo "install.sh: not needed"
[ $web = 1 ] || [ $web_inert = 0 ] || echo "web/: only tests or documents under web/ changed: sala-web is not restarted"
[ $web = 0 ] || echo "web/: a file under web/ changed: after the fast-forward, uv sync --frozen in web/ and a restart of sala-web.service"
[ $web = 0 ] || ! old_web="$(web_legacy_name)" || echo "web/: the web units are installed under their old name ($old_web.*): the web step migrates them to sala-web instead of the restart"
[ ${#notes[@]} = 0 ] || printf 'note: %s\n' "${notes[@]}" | awk '!seen[$0]++'
syntax_at "$NEW" || refuse "a shell file of origin/main ($(short "$NEW")) does not parse; nothing was changed here"
echo "bash -n: the incoming tree parses"
summary="changed: $(short "$OLD")..$(short "$NEW"), $ncommits commit(s), $nfiles file(s) ($(echo "$files" | sed -n 1,6p | paste -sd' ')$([ "$nfiles" -le 6 ] || echo " …")); install.sh $([ $install = 1 ] && echo re-run || echo 'not needed')$([ $web = 0 ] || echo '; web: sala-web synced and restarted')"
if [ "$MODE" = dry ]; then
    echo "dry run: nothing changed; a deploy would print:"; echo "  $summary"
    [ -z "$(screen_host)" ] || echo "screen server: a deploy would then bring $(screen_host) to the same commit"
    exit 0
fi

# --- land it -------------------------------------------------------------------------------------------------------------
[ $web = 0 ] || rm -f "$STATE/restart-now"   # used up by the deploy it was for, waiting or not
g merge --ff-only --quiet "$NEW"
failed_after_ff() {  # <what failed>: back to last-good when there is a record, exit 1
    echo "deploy: $1 after the fast-forward (to $(short "$NEW"))" >&2
    if rollback; then echo "deploy: failed; the checkout is at last-good; fix the cause and deploy again" >&2
    elif [ $RESET_DONE = 1 ]; then echo "deploy: failed; the checkout was reset to last-good ($(short HEAD)), but the web step of the rollback failed; run ./deploy.sh --web in $CO once the cause is fixed" >&2
    else echo "deploy: not rolled back; sala's side is deployed; fix the cause and run ./deploy.sh --web in $CO" >&2; fi
    exit 1
}
syntax_at HEAD || failed_after_ff "bash -n fails on disk"
if [ $install = 1 ]; then "$CO/install.sh" {DLFD}>&- {ELFD}>&- 2>&1 | sed 's/^/  install: /' || failed_after_ff "install.sh failed"; fi
if [ $web = 1 ]; then deploy_web {DLFD}>&- {ELFD}>&- || failed_after_ff "the web step failed"; fi
# every step passed: this commit is the last good one
record_good "$(g rev-parse HEAD)"
prune_urgent
screen_update "$(g rev-parse HEAD)" {DLFD}>&- {ELFD}>&-
echo "$summary${SCREEN_NOTE:+; $SCREEN_NOTE}"
