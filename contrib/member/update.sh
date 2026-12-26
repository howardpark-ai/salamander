#!/usr/bin/env bash
# contrib/member/update.sh — fast-forward this checkout; when it moved, run the member install again with the arguments it was given.
# A checkout that cannot fast-forward (edited in place, or on no branch with an upstream) fails the unit and is left as it is.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
ARGS="${XDG_CONFIG_HOME:-$HOME/.config}/sala-member/install-args"
before=$(git -C "$ROOT" rev-parse HEAD)
git -C "$ROOT" pull --ff-only --quiet
[ "$(git -C "$ROOT" rev-parse HEAD)" != "$before" ] || exit 0
mapfile -t args <"$ARGS"
exec "$ROOT/contrib/member/install.sh" "${args[@]}"
