#!/usr/bin/env bash
# release.sh: merge a PR and deploy it, with the release engine this repository shares with stackshot: stackshot's
# release.sh, run as `release.sh --repo <this checkout>`. How this repository is released is release.toml; a change to
# how a release works is made in the engine, not here.
#
#   ./release.sh <pr>             start the release in a transient user unit (salamander-release-<pr>) and return
#   ./release.sh --status [pr]    the unit's state and the end of its log (the newest PR when none is named)
#   ./release.sh queue N [N...]   the release queue (queue --list, queue --drop N, queue --resume)
#   ./release.sh deploy --resume  lift the deploy pause a failed deploy leaves
#   ./release.sh --help           the engine's own description of every step and command
#
# The engine is $SALA_STACKSHOT_DIR/release.sh (unset: ~/stackshot). A release's unit runs a copy of the engine taken
# into this repository's state folder when it starts, so a deploy of stackshot never rewrites a script that is running.
# release.legacy.sh is the script this repository released with before, kept for one rollback window.
HERE="$(cd "$(dirname "$0")" && pwd)"
SS_DIR="${SALA_STACKSHOT_DIR-$HOME/stackshot}"
if [ -z "$SS_DIR" ] || [ ! -x "$SS_DIR/release.sh" ] || [ ! -f "$SS_DIR/tools/release_config.py" ]; then
    echo "release.sh: no release engine in '$SS_DIR' (SALA_STACKSHOT_DIR, or ~/stackshot: a checkout with release.sh and tools/release_config.py): nothing was released" >&2
    exit 1
fi
exec "$SS_DIR/release.sh" --repo "$HERE" "$@"
