#!/usr/bin/env bash
# contrib/member/update.sh — fast-forward this checkout; unless a whole install already ran on its commit, run the member install again with the
# arguments it was given (so an install that failed is tried again at the next run).
# A commit whose install would refuse those arguments is not moved to: the unit fails and the checkout stays where it was.
# A checkout that cannot fast-forward (edited in place, or on no branch with an upstream) fails the unit and is left as it is.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DIR="${XDG_CONFIG_HOME:-$HOME/.config}/sala-member"
git -C "$ROOT" fetch --quiet
if [ "$(git -C "$ROOT" rev-parse HEAD)" != "$(git -C "$ROOT" rev-parse '@{u}')" ]; then
  # the incoming install.sh, run where this one is; one without --check (the branch was taken back to it) is not asked
  new=$(git -C "$ROOT" show '@{u}:contrib/member/install.sh')
  if [[ $new == *'--check)'* ]]; then
    mapfile -t args <"$DIR/install-args"
    bash -c "$new" "$ROOT/contrib/member/install.sh" "${args[@]}" --check
  fi
fi
# An install restarts sala-web: wait for quiet first, before the checkout moves (lib/webunits.sh, the quiet wait).
if [ "$(git -C "$ROOT" rev-parse '@{u}')" != "$(cat "$DIR/installed" 2>/dev/null)" ] && git -C "$ROOT" merge-base --is-ancestor HEAD '@{u}'; then
  . "$ROOT/lib/webunits.sh"
  mapfile -t incoming < <(git -C "$ROOT" rev-list 'HEAD..@{u}')
  web_quiet_wait "$(web_quiet_dir)/restart-now" ${incoming[@]+"${incoming[@]}"}
  export SALA_QUIET_WAITED=1
fi
git -C "$ROOT" merge --ff-only --quiet '@{u}'
[ -z "${SALA_QUIET_WAITED:-}" ] || web_quiet_deployed ${incoming[@]+"${incoming[@]}"}
[ "$(git -C "$ROOT" rev-parse HEAD)" != "$(cat "$DIR/installed" 2>/dev/null)" ] || exit 0
mapfile -t args <"$DIR/install-args"
exec "$ROOT/contrib/member/install.sh" "${args[@]}"
