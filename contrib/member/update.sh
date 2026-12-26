#!/usr/bin/env bash
# contrib/member/update.sh — fast-forward this checkout; unless a whole install already ran on its commit, run the member install again with the
# arguments it was given (so an install that failed is tried again at the next run).
# A checkout that cannot fast-forward (edited in place, or on no branch with an upstream) fails the unit and is left as it is.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DIR="${XDG_CONFIG_HOME:-$HOME/.config}/sala-member"
git -C "$ROOT" pull --ff-only --quiet
[ "$(git -C "$ROOT" rev-parse HEAD)" != "$(cat "$DIR/installed" 2>/dev/null)" ] || exit 0
mapfile -t args <"$DIR/install-args"
exec "$ROOT/contrib/member/install.sh" "${args[@]}"
