#!/usr/bin/env bash
# contrib/member/never-start.sh add|remove NAME — on the machine that does NOT run NAME, list or unlist a name another machine owns
# (SALA_NEVER_START_FILE: lib/common.sh, THE NAMES THIS MACHINE STARTS). Run `add` before the session starts on the other machine, and
# `remove` once it is retired there. NAME is the one you type: nothing is read from another machine. `add` refuses a name a session
# here holds, so a listing never stops a session this machine already runs or can restore.
set -euo pipefail
die() { echo "never-start: $1" >&2; exit 1; }
[ $# = 2 ] && { [ "$1" = add ] || [ "$1" = remove ]; } || die "usage: never-start.sh add|remove NAME"
verb=$1 name=$2
[[ $name =~ ^[A-Za-z0-9_-]+$ ]] || die "'$name' is not a session name"
SALA_ROOT=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd); SALA_BIN=$SALA_ROOT/bin/salamander
export SALA_ROOT SALA_BIN
set +e +o pipefail
# shellcheck source=/dev/null
. "$SALA_ROOT/lib/common.sh"
set -e -o pipefail
[ -n "${SALA_NEVER_START_FILE:-}" ] || die "SALA_NEVER_START_FILE is not set in $SALA_CONFIG: set it (a file name there, such as never-start) and run this again"
name_list_path_r list "$SALA_NEVER_START_FILE"
[ ! -e "$list" ] || { [ -f "$list" ] && [ -r "$list" ]; } || die "$list cannot be read"
if [ "$verb" = add ]; then
  # tmux sessions, pane-map rows (a gone one can still be restored) and live registry rows; capitals do not tell names apart on this list
  held=$({ tmux list-sessions -F '#{session_name}' 2>/dev/null || true
           cut -f1 "$SALA_SIDECAR" 2>/dev/null || true
           python3 -I -c 'import json, sys
try: rows = json.load(open(sys.argv[1]))["sessions"].values()
except FileNotFoundError: rows = []
print("\n".join(r["name"] for r in rows if r.get("state") == "live"))' "$SALA_SESSIONS_FILE" || die "the session registry cannot be read: nothing listed"; })
  ! grep -qixF -- "$name" <<<"$held" || die "'$name' is held on this machine (a session, a pane-map row or a registry row): not listed"
  name_list_scan "$list" "$name" 1
  if [ "$NL_HIT" != 1 ]; then
    mkdir -p "$(dirname "$list")"
    [ ! -s "$list" ] || [ -z "$(tail -c1 "$list")" ] || echo >>"$list"
    echo "$name" >>"$list"
  fi
  echo "never-start: '$name' is listed in $list: this machine does not start it"
else
  if [ -f "$list" ] && grep -qxF -- "$name" "$list"; then
    rest=$(grep -vxF -- "$name" "$list" || true)
    if [ -n "$rest" ]; then printf '%s\n' "$rest" >"$list"; else : >"$list"; fi
  fi
  name_list_scan "$list" "$name" 1
  [ "$NL_HIT" != 1 ] || die "'$name' is still listed in $list, on a line with more on it or in other capitals: remove it by hand"
  echo "never-start: '$name' is not listed in $list"
fi
