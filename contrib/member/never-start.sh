#!/usr/bin/env bash
# contrib/member/never-start.sh add|remove NAME — on the machine that does NOT run NAME, list or unlist a name another machine owns
# (SALA_NEVER_START_FILE: lib/common.sh, THE NAMES THIS MACHINE STARTS). Run `add` before the session starts on the other machine, and
# `remove` once it is retired there. NAME is the one you type: nothing is read from another machine. `add` refuses a name a session
# here holds, so a listing never stops a session this machine already runs or can restore.
set -euo pipefail
die() { echo "never-start: $1" >&2; exit 1; }
[ $# = 2 ] && { [ "$1" = add ] || [ "$1" = remove ]; } || die "usage: never-start.sh add|remove NAME"
verb=$1 name=$2
[[ $name =~ ^[A-Za-z0-9_][A-Za-z0-9_-]*$ ]] || die "'$name' is not a session name"
SALA_ROOT=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd); SALA_BIN=$SALA_ROOT/bin/salamander
export SALA_ROOT SALA_BIN
set +e +o pipefail
# shellcheck source=/dev/null
. "$SALA_ROOT/lib/common.sh"
set -e -o pipefail
[ -n "${SALA_NEVER_START_FILE:-}" ] || die "SALA_NEVER_START_FILE is not set in $SALA_CONFIG: set it (a file name there, such as never-start) and run this again"
name_list_path_r list "$SALA_NEVER_START_FILE"
[ ! -e "$list" ] || { [ -f "$list" ] && [ -r "$list" ]; } || die "$list cannot be read"
mkdir -p "$(dirname "$list")"
add_name() {
  local tmux_out names last
  # What holds a name here: tmux sessions, pane-map rows (a gone one can still be restored) and live registry rows. A source that
  # cannot be read lists nothing; only "no server" and a file that is not there mean it holds no name.
  if ! tmux_out=$(LC_ALL=C tmux list-sessions -F '#{session_name}' 2>&1); then
    case $tmux_out in
      *"no server running"*|*"(No such file or directory)"*) tmux_out="" ;;
      *) die "tmux cannot be read ($tmux_out): nothing listed" ;;
    esac
  fi
  names=$(python3 -I -c 'import json, sys
def read(path, take):
    try:
        with open(path, "rb") as f: return take(f.read())
    except FileNotFoundError: return []
for n in read(sys.argv[1], lambda b: [l.split(b"\t")[0] for l in b.splitlines()]): print(n.decode("utf-8", "replace"))
for n in read(sys.argv[2], lambda b: [r["name"] for r in json.loads(b)["sessions"].values() if r.get("state") == "live"]): print(n)' \
    "$SALA_SIDECAR" "$SALA_SESSIONS_FILE") || die "the pane map or the session registry cannot be read: nothing listed"
  # capitals do not tell names apart on this list
  ! grep -qixF -- "$name" <<<"$tmux_out"$'\n'"$names" || die "'$name' is held on this machine (a session, a pane-map row or a registry row): not listed"
  name_list_scan "$list" "$name" 1
  if [ "$NL_HIT" != 1 ]; then
    if [ -s "$list" ]; then   # no file yet: nothing to end with a newline
      last=$(tail -c1 "$list" | od -An -tx1 | tr -d ' \n')   # as hex: $(…) alone would drop a trailing NUL byte
      [ "$last" = 0a ] || printf '\n' >>"$list"
    fi
    printf '%s\n' "$name" >>"$list"
  fi
  echo "never-start: '$name' is listed in $list: this machine does not start it"
}
remove_name() {
  local real
  # byte for byte (grep -a, C locale), into a new file that is renamed over the list: a damaged line elsewhere costs nothing
  if [ -f "$list" ] && LC_ALL=C grep -a -qxF -- "$name" "$list"; then
    real=$(readlink -f "$list")
    tmp=$(mktemp "$real.XXXXXX")
    trap 'rm -f -- "$tmp"' EXIT
    cp -p "$real" "$tmp"   # the list's mode
    LC_ALL=C grep -a -vxF -- "$name" "$real" >"$tmp" || [ $? = 1 ]   # 1: no line is left
    mv -f "$tmp" "$real"
  fi
  name_list_scan "$list" "$name" 1
  [ "$NL_HIT" != 1 ] || die "'$name' is still listed in $list, on a line with more on it or in other capitals: remove it by hand"
  echo "never-start: '$name' is not listed in $list"
}
tsv_locked "$list" "the never-start list's" "${verb}_name"   # one lock for both: an add never lands in a file remove is replacing
