#!/usr/bin/env bash
# contrib/member/update.sh — fast-forward this checkout; unless a whole install already ran on its commit, run the member install again with the
# arguments it was given (so an install that failed is tried again at the next run).
# A commit whose install would refuse those arguments is not moved to: the unit fails and the checkout stays where it was.
# A checkout that cannot fast-forward (edited in place, or on no branch with an upstream) fails the unit and is left as it is.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
DIR="${XDG_CONFIG_HOME:-$HOME/.config}/sala-member"
# The session report off until a whole install runs again: a heartbeat that does not know it would post its fuller reports.
# The settings go too (a session's end runs the heartbeat as well as the timer); a timer enabled before the option stays on.
report_off() {
  local dropin="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/sala-heartbeat.timer.d/session-state.conf"
  [ -e "$dropin" ] || return 0
  grep -q '^# enabled before' "$dropin" || "${SALA_JOB_SYSTEMCTL:-systemctl}" --user disable --now sala-heartbeat.timer
  sed -i '/^# >>> member install >>>$/,/^# <<< member install <<<$/{/^SALA_\(SESSION_STATE\|HEARTBEAT_\)/d}' "$HOME/.config/salamander/config"
  rm -f "$DIR/installed"
}
git -C "$ROOT" fetch --quiet
if [ "$(git -C "$ROOT" rev-parse HEAD)" != "$(git -C "$ROOT" rev-parse '@{u}')" ]; then
  # the incoming install.sh, run where this one is; one without --check (the branch was taken back to it) is not asked
  new=$(git -C "$ROOT" show '@{u}:contrib/member/install.sh')
  if [[ $new == *'--check)'* ]]; then
    mapfile -t args <"$DIR/install-args"
    SALA_MEMBER_REV='@{u}' bash -c "$new" "$ROOT/contrib/member/install.sh" "${args[@]}" --check || { rc=$?; report_off; exit "$rc"; }
  else
    report_off   # nothing says this one knows the report: off before the checkout holds its heartbeat
  fi
fi
git -C "$ROOT" merge --ff-only --quiet '@{u}'
[ "$(git -C "$ROOT" rev-parse HEAD)" != "$(cat "$DIR/installed" 2>/dev/null)" ] || exit 0
mapfile -t args <"$DIR/install-args"
"$ROOT/contrib/member/install.sh" "${args[@]}" || { rc=$?; report_off; exit "$rc"; }
