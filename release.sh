#!/usr/bin/env bash
# release.sh: merge a PR and deploy it, with the release engine this repository shares with stackshot: stackshot's
# release.sh, run as `release.sh --repo <this checkout>`. How this repository is released is release.toml; a change to
# how a release works is made in the engine, not here.
#
#   ./release.sh <pr>             start the release in a transient user unit (salamander-release-<pr>) and return
#   ./release.sh --merged <pr>    release a PR that is merged already: wait for main's tests on it, deploy, report
#                                 (refused while the PR is open)
#   ./release.sh --status [pr]    the unit's state and the end of its log (the newest PR when none is named)
#   ./release.sh queue N [N...]   the release queue (queue --list, queue --drop N, queue --resume)
#   ./release.sh deploy --resume  lift the deploy pause a failed deploy leaves
#   ./release.sh --sweep-queue [--dry-run]
#                                 cancel the test runs of merge-queue entries the queue has replaced (a release does
#                                 this by itself while it waits in the queue)
#   ./release.sh --live-guard [--dry-run] <merge commit> [<pr>]
#                                 rehearse the fast lane's live check (.github/scripts/after-release.sh)
#   ./release.sh --help           this text, then the engine's own description of every step and command
#
# What a release does by itself, as release.toml sets it: queues a PR once more when the queue drops it for failed
# checks; mends a conflict that is in generated files alone; deploys a merge commit no workflow ran on after 2 minutes;
# after a deploy that changed something starts .github/scripts/after-release.sh (the live check and the regeneration
# pull request; its log is after-<pr>.log); and sends no message when the deploy changed nothing.
#
# The engine is $SALA_STACKSHOT_DIR/release.sh (unset: ~/stackshot). A release's unit runs a copy of the engine taken
# into this repository's state folder when it starts, so a deploy of stackshot never rewrites a script that is running.
# With no usable engine nothing is released: one line says why, and the exit status is 1. A command that names a PR to
# release writes that line to the PR's release log too.
HERE="$(cd "$(dirname "$0")" && pwd)"
# the live check is this repository's own: it needs no engine
[ "${1:-}" != --live-guard ] || exec bash "$HERE/.github/scripts/after-release.sh" "$@"
SS_DIR="${SALA_STACKSHOT_DIR-$HOME/stackshot}"
if [ -z "$SS_DIR" ] || [ ! -x "$SS_DIR/release.sh" ] || [ ! -f "$SS_DIR/tools/release_config.py" ]; then
    why="no release engine in '$SS_DIR' (SALA_STACKSHOT_DIR, or ~/stackshot: a checkout with release.sh and tools/release_config.py): nothing was released"
    # a command that releases a PR leaves the failure in that PR's log, as a failed release does. The folder is
    # release.toml's state_dir, written out here because reading that file takes the engine
    logs=""
    case "${1:-} ${2:-}" in
        [0-9]*|"--merged "*|"--run "*|"--group "*|"queue "[0-9]*)
            for pr in "$@"; do
                [[ "$pr" =~ ^[0-9]+$ ]] || continue
                log="$HOME/.local/state/salamander/releases/pr-$pr.log"
                mkdir -p "${log%/*}" && echo "$(date -u +%FT%TZ) FAILED at engine: $why" >> "$log" && logs="$logs $log"
            done ;;
    esac
    echo "release.sh: $why${logs:+ (written in$logs)}" >&2
    exit 1
fi
case "${1:-}" in
    # the engine has no verb for the sweep; it ships the tool a release runs, which reads the repository from origin
    --sweep-queue) shift; cd "$HERE" && exec python3 "$SS_DIR/tools/sweep_queue_runs.py" "$@"; exit 1 ;;
    ''|-h|--help)
        awk 'NR > 1 { if ($0 !~ /^#/) exit; sub(/^# ?/, ""); print }' "$0"
        printf '\n---- the engine, stackshot release.sh ----\n' ;;
esac
exec "$SS_DIR/release.sh" --repo "$HERE" "$@"
