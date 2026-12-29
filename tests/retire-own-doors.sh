#!/usr/bin/env bash
# The two other ways an operation is queued with no words, split out of tests/retire-own.sh so the two run side by side (each stays well under
# tests/run.sh's per-suite limit on a loaded box): the throwaway tag a bare spawn writes (lib/spawn.sh), and the reason door for revive and restore
# (lib/op.sh, the words policy; docs/session-registry.md). Checked like tests/retire-own.sh, with the compiled fake claude on a private tmux socket
# and an isolated HOME (no real session, pane or unit is touched, and nothing is queued on the live queue).
#   - THE THROWAWAY TAG: a bare spawn (from a Claude session or a plain shell) writes throwaway=1 on the row, a spawn with
#     --project/--role or --side never does, and setting a project, a role or a side mark (sessions set, sessions tag) takes it off; any live session
#     but the row itself retires a tagged row with no words, its spawner alive or not, under any name; a tag written onto a row
#     that has a project, a side mark or an agents-map entry opens nothing, nor does it lift the bypass-flag/--keep-web refusal or the fail-closed agents-map
#     check; the other rows these two suites make have the tag taken off by the `spawn` helper (they stand in for rows from before the tag) and keep the earlier
#     rules; the runner ends a tagged row (retire's own idle check, no --busy);
#   - THE REASON DOOR (lib/op.sh op_words_policy, op_reason_revive_ok; the same process-ancestry placement of the caller as above): `op revive --only NAME… [--force]` with
#     `--item board#N` or `--why "<text>"` and no --words is queued from any live Claude session (SALA_OP_REASON_FROM empty), for live registry rows that are not
#     the asker: the marker (item= or reason=, one ownrow= per session in order, the nowords note), `op --list`, `--status` and the log; refused with nothing queued
#     for no reason, a bad item (team#x, #5, 5, two lines), a why of two words / empty / two lines / over 200 characters, both together, a sweep, --rescue and --lane-default,
#     --item or --why on any other verb, a name with no row or a row's id, the asker (also among several), a sender outside SALA_OP_REASON_FROM, a plain shell, a
#     detached call, a person's pane, another session's pane, `--auto`; every other verb with no words keeps the plain refusal and retire's door is unchanged; the policy table
#     (op_words_policy) for each verb; the stuck helper's brief; the runner judges it again (op --run by hand) and goes stuck with nothing relaunched and no claude -p on a changed
#     row id, a lost or malformed reason, an extra or removed session, a bad shape, a sender no longer allowed, a session that became the sender; the untouched
#     marker relaunches that one session and no other.
#   - THE SAME DOOR FOR restore (lib/op.sh op_reason_restore_ok, op_restore_target_ok; lib/restore.sh --dry-run is its plan): `op restore --only NAME… --item board#N|--why "<text>" --from YOU` with no words recreates a
#     session whose tmux session is gone (its pane-map row stands, its conversation is live nowhere): the plan (`op --plan restore`) refuses a live tmux session (and names revive), a name with no row and a conversation live in
#     another session, and prints the tmux session, directory, conversation, lane and model otherwise; the queue refuses all of those, the asker, a sweep (--missing), --force, a bare name, a sender outside
#     SALA_OP_REASON_FROM, a plain shell, a spoofed pane, another session's pane and a person's shell; a raw `sala restore` from a Claude session stays refused and points to the queue; the marker (item= or reason=, ownrow=
#     the row's conversation id, nowords), `op --list`, `--status` and the log; the runner (op --run by hand, passing the guard by its unit) recreates the session and resumes the conversation once, for one name or two, and
#     goes stuck with nothing recreated and no claude -p helper when the marker no longer fits (ids, reason, shape, sender, tmux session back, conversation live elsewhere, row replaced);
# Usage: bash tests/retire-own-doors.sh   (exit 0 = pass; ~3 min on a quiet box)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SESSION_ID SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT \
      SALA_RELAUNCH_KIND SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_REBOOT SALA_OP_STUCK SALA_REBOOT_HOOKS SALA_NO_RELAUNCH \
      SALA_STACKSHOT_DIR SALA_AGENT_CHECK_SCRIPT SALA_PROJECT_RECORD
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, fake_up, tmux_socket_rm, as_op_unit
lib_r op.sh; export LIB_OP=$LIB_FILE
. "$ROOT/tests/fixtures/retire-own-harness.sh"

# The rows the cases below ask about, as tests/retire-own.sh makes and checks them: two of owner's and one of other's (throwaways), two started from a
# plain shell, a project agent, a side session, and a row whose name a project's agents map lists.
rows_ok() { local n; for n in "$@"; do [ "$(rowq "$n" id)" != "<none>" ] || { bad "setup: no row for $n"; exit 1; }; done; }
spawn sala-test-own1 "$(uuid 11)" "$PO" >/dev/null; spawn sala-test-own2 "$(uuid 12)" "$PO" >/dev/null; spawn sala-test-theirs "$(uuid 13)" "$PX" >/dev/null
spawn sala-test-nospawn "$(uuid 14)" >/dev/null; spawn sala-plain-nospawn "$(uuid 18)" >/dev/null
spawn sala-test-proj "$(uuid 15)" "$PO" >/dev/null; spawn sala-test-sidey "$(uuid 16)" "$PO" >/dev/null
sessions_set sala-test-proj project=projects/test role=back; sessions_set sala-test-sidey side=1
record_set missing; spawn sala-test-mapped "$(uuid 106)" >/dev/null; record_set fresh
rows_ok sala-test-own1 sala-test-own2 sala-test-theirs sala-test-nospawn sala-plain-nospawn sala-test-proj sala-test-sidey sala-test-mapped

echo "== the throwaway tag (tag only): a bare spawn writes it, any session retires a tagged row, an untagged one keeps the earlier rules"
tag_raw() {  # <name> → the tag written straight onto the live row of that name, whatever else the row has (a row that gained a project or a role AFTER it was tagged)
    python3 - "$REG" "$1" <<'PY'
import json, sys
f, name = sys.argv[1:3]
d = json.load(open(f))
for r in d["sessions"].values():
    if r["name"] == name and r["state"] == "live": r["throwaway"] = "1"
json.dump(d, open(f, "w"))
PY
}
TAGGED=1 spawn sala-plain-tag1 "$(uuid 201)" "$PO" >/dev/null; TAGGED=1 spawn sala-plain-tag2 "$(uuid 202)" "$PX" >/dev/null; TAGGED=1 spawn sala-plain-tag3 "$(uuid 203)" >/dev/null
[ "$(rowq sala-plain-tag1 throwaway)" = 1 ] && [ "$(rowq sala-plain-tag1 spawned_by)" = sala-test-owner ] && ok "a bare spawn from a Claude session writes throwaway=1 (and spawned_by as before)" || bad "tag1: throwaway='$(rowq sala-plain-tag1 throwaway)' spawned_by='$(rowq sala-plain-tag1 spawned_by)'"
[ "$(rowq sala-plain-tag3 throwaway)" = 1 ] && [ "$(rowq sala-plain-tag3 spawned_by)" = "" ] && ok "a bare spawn from a plain shell writes it too (it has no spawner)" || bad "tag3: throwaway='$(rowq sala-plain-tag3 throwaway)' spawned_by='$(rowq sala-plain-tag3 spawned_by)'"
[ "$(rowq sala-test-own1 throwaway)" = "" ] && ok "(the other suite rows had the tag taken off: they stand in for rows from before it)" || bad "own1 still tagged: '$(rowq sala-test-own1 throwaway)'"
# a spawn with a project, a role or a side flag never writes it
tmux set-environment -g FAKE_SESSION_ID "$(uuid 221)"; tmux set-environment -g FAKE_NAME sala-plain-kproj
callin "$PO" "$SALA" spawn sala-plain-kproj --cwd "$HOME/work" --project projects/test --role back --mandate "x" --no-confirm; rc=$RC; out=$OUT
if [ "$(rowq sala-plain-kproj id)" = "<none>" ]; then bad "spawn with a project: no row (rc=$rc): $out"
else [ "$(rowq sala-plain-kproj throwaway)" = "" ] && [ "$(rowq sala-plain-kproj project)" = projects/test ] && ok "a spawn with --project and --role never writes the tag (row live, project='$(rowq sala-plain-kproj project)' role='$(rowq sala-plain-kproj role)')" || bad "spawn with a project wrote the tag: '$(rowq sala-plain-kproj throwaway)'"; fi
tmux set-environment -g FAKE_SESSION_ID "$(uuid 222)"; tmux set-environment -g FAKE_NAME sala-test-side-kite01
callin "$PO" "$SALA" spawn sala-test-side-kite01 --cwd "$HOME/work" --side --project projects/test --item team#9001; rc=$RC; out=$OUT
if [ "$(rowq sala-test-side-kite01 id)" = "<none>" ]; then bad "spawn --side: no row (rc=$rc): $out"
else [ "$(rowq sala-test-side-kite01 throwaway)" = "" ] && [ "$(rowq sala-test-side-kite01 side)" = 1 ] && ok "a spawn with --side never writes the tag (row live, side='$(rowq sala-test-side-kite01 side)')" || bad "spawn --side wrote the tag: '$(rowq sala-test-side-kite01 throwaway)'"; fi
# a tagged row that is given a project, a role or a side mark loses the tag (sessions set, sessions tag)
TAGGED=1 spawn sala-plain-tagp "$(uuid 211)" >/dev/null; TAGGED=1 spawn sala-plain-tagt "$(uuid 212)" >/dev/null; TAGGED=1 spawn sala-plain-tags "$(uuid 213)" >/dev/null
sessions_set sala-plain-tagp project=projects/test role=back; sessions_py tag sala-plain-tagt --project projects/test >/dev/null 2>&1; sessions_set sala-plain-tags side=1
[ "$(rowq sala-plain-tagp throwaway)" = "" ] && [ "$(rowq sala-plain-tagt throwaway)" = "" ] && [ "$(rowq sala-plain-tags throwaway)" = "" ] && ok "set project/role, tag --project and set side each clear the tag" || bad "tag not cleared: set='$(rowq sala-plain-tagp throwaway)' tag='$(rowq sala-plain-tagt throwaway)' side='$(rowq sala-plain-tags throwaway)'"
sessions_set sala-plain-tag3 lane=subscription-1; [ "$(rowq sala-plain-tag3 throwaway)" = 1 ] && ok "an unrelated field set leaves the tag alone" || bad "tag3 lost the tag on a lane set"
# any live session retires a tagged row: the spawner alive, any name, no spawner at all
enq_as "$PX" retire sala-plain-tag1 --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_TAG" ] && [ -z "$(mval "$ID" words)" ] && [ -n "$(mval "$ID" ownrow)" ] && ok "an unrelated live session (other) retires owner's tagged throwaway while owner is live, under a name no pattern covers: queued, note '$NW_TAG', row id stored" || bad "tagged by other: rc=$RC — $OUT"
dropall
enq_as "$PO" retire sala-plain-tag2 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_TAG" ] && ok "and the other way round (owner retires other's, other is live)" || bad "tagged by owner: rc=$RC — $OUT"
dropall
enq_as "$PO" retire sala-plain-tag3 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_TAG" ] && ok "a tagged row from a plain shell (no spawner): queued by any session" || bad "tagged, no spawner: rc=$RC — $OUT"
dropall
enq_as "$PO" retire sala-plain-tag1 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NOWORDS" ] && ok "its own spawner still ends it under the spawner rule (note '$NOWORDS')" || bad "tagged, spawner: rc=$RC — $OUT"
dropall
SALA_MASTER=sala-test-other enq_as "$PX" retire sala-plain-tag1 --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_TAG" ] && ok "another session ends a tagged row of any name (a leftover SALA_MASTER line changes nothing)" || bad "tagged by another session: rc=$RC — $OUT"
dropall
# still refused, tag or not
refuse_tag() {  # <why> <fragment> <pane> <op args…>: a refusal of a tagged row (the message need not name the old rule)
    local why=$1 frag=$2 p=$3; shift 3
    enq_as "$p" "$@"
    if [ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "refused here: " && has "$OUT" "$frag"; then ok "refused: $why"; else bad "$why: rc=$RC queued=$(queued) — $OUT"; dropall; fi
}
tag_raw sala-test-owner
refuse_tag "a tagged row asked to end itself" "is the asking session itself" "$PO" retire sala-test-owner --from sala-test-owner
sessions_set sala-test-owner throwaway=
tag_raw sala-test-proj; tag_raw sala-test-sidey; tag_raw sala-test-mapped
[ "$(rowq sala-test-proj throwaway)" = 1 ] && [ "$(rowq sala-test-proj project)" = projects/test ] && ok "(a row that has a project AND the tag, written straight onto it: it must not count)" || bad "tag_raw proj"
refuse_tag "a tagged row that has a project and a role (the tag does not count)" "is a project agent, not a throwaway" "$PX" retire sala-test-proj --from sala-test-other
refuse_tag "a tagged row that is a side session" "is a side session" "$PX" retire sala-test-sidey --from sala-test-other
refuse_tag "a tagged row on a project's agents map (the record lists it)" "is on a project's agents map" "$PX" retire sala-test-mapped --from sala-test-other
record_set stale
refuse_tag "a tagged row when the project record is stale (fails closed: no other source is asked)" "could not confirm that 'sala-plain-tag2' is unlisted" "$PO" retire sala-plain-tag2 --from sala-test-owner
record_set fresh
enq_as "$PO" retire sala-plain-tag2 --from sala-test-owner --busy
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "takes no bypass flag and no --id" && ok "a tagged row still takes no bypass flag and no --keep-web with no words" || { bad "tagged --busy: rc=$RC — $OUT"; dropall; }
# an untagged row keeps the earlier rules, untouched by the tag
[ "$(rowq sala-test-theirs throwaway)" = "" ] && [ "$(rowq sala-plain-nospawn throwaway)" = "" ] || bad "legacy rows carry a tag"
refuse "an untagged row whose spawner is live (as before the tag)" "was started by 'sala-test-other', who is still live" "$PO" retire sala-test-theirs --from sala-test-owner
refuse "an untagged row with no spawner under a name that is no throwaway's (as before the tag)" "has no spawner on its registry row and its name is not a throwaway's" "$PO" retire sala-plain-nospawn --from sala-test-owner
enq_as "$PO" retire sala-test-nospawn --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "$NW_ANY" ] && ok "an untagged row with no spawner and a throwaway's name: any session, note '$NW_ANY' (the name-pattern rule is kept for it)" || bad "legacy name rule: rc=$RC — $OUT"
dropall
# the runner: a tagged row is ended (retire's own idle check applies; a no-words retire has no --busy)
enq_as "$PO" retire sala-plain-tag2 --from sala-test-owner; IDT=$ID
rc=$(runop "$IDT")
[ "$(dval "$IDT" state)" = done ] && [ "$(dval "$IDT" nowords)" = "$NW_TAG" ] && ! tmux has-session -t =sala-plain-tag2 2>/dev/null && ok "queued by an unrelated session and run: done, session gone, the archived marker keeps '$NW_TAG'" || bad "tag run: rc=$rc marker: $(cat "$OPS/done/$IDT.op" "$OPS/$IDT.op" 2>/dev/null | tail -8) log: $(tail -5 "$HOME/run.out")"
dropall

echo "== a builder machine's shell: SALA_OP_SHELL_THROWAWAY=on queues a throwaway's retire from a plain shell with no words"
NW_SHELL="words: none (throwaway, retired from a shell on a builder machine: user $(id -un))"
export SSH_CONNECTION=   # the run itself may have come over ssh; the source address is set only in the case that asks for it
TAGGED=1 spawn sala-test-shell1 "$(uuid 410)" >/dev/null || bad "spawn shell1"
refuse "a plain shell with the setting off (the default)" "pass --words in a plain shell" "" retire sala-test-shell1 --from sala-test-owner
SALA_OP_SHELL_THROWAWAY=on refuse "setting on: a project agent" "is a project agent" "" retire sala-test-proj --from sala-test-owner
SALA_OP_SHELL_THROWAWAY=on refuse "setting on: a side session" "is a side session" "" retire sala-test-sidey --from sala-test-owner
SALA_OP_SHELL_THROWAWAY=on refuse "setting on: a name on a project's agents map" "is on a project's agents map" "" retire sala-test-mapped --from sala-test-owner
SALA_OP_SHELL_THROWAWAY=on refuse "setting on: --from naming the live spawner of an untagged row proves nothing from a shell" "is still live" "" retire sala-test-theirs --from sala-test-other
SALA_OP_SHELL_THROWAWAY=on refuse "setting on: an untagged row whose name is no throwaway's" "name is not a throwaway's" "" retire sala-plain-nospawn --from sala-test-owner
SALA_OP_SHELL_THROWAWAY=on refuse "setting on: no bypass flag" "takes no bypass flag" "" retire sala-test-shell1 --from sala-test-owner --busy
callin "$PO" env SALA_OP_SHELL_THROWAWAY=on "$SALA" op retire sala-test-theirs --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "is still live" && ok "setting on: a Claude session's call gains nothing" || { bad "claude call with the setting: rc=$RC — $OUT"; dropall; }
SALA_OP_SHELL_THROWAWAY=on enq_as "" retire sala-test-shell1 --from sala-test-owner; IDS=$ID
[ "$RC" = 0 ] && [ -n "$IDS" ] && [ "$(mval "$IDS" nowords)" = "$NW_SHELL" ] && [ "$(mval "$IDS" shell)" = 1 ] && ok "setting on: a tagged throwaway is queued from a plain shell, note '$NW_SHELL'" || bad "shell door: rc=$RC — $OUT"
rc=$(runop "$IDS")
[ "$(dval "$IDS" state)" = stuck ] && tmux has-session -t =sala-test-shell1 2>/dev/null && ok "the runner asks again: the setting off by then ends nothing" || bad "setting off at run time: rc=$rc state=$(dval "$IDS" state)"
dropall
SALA_OP_SHELL_THROWAWAY=on enq_as "" retire sala-test-shell1 --from sala-test-owner; IDS=$ID
rc=$(SALA_OP_SHELL_THROWAWAY=on runop "$IDS")
[ "$(dval "$IDS" state)" = "done" ] && ! tmux has-session -t =sala-test-shell1 2>/dev/null && ok "queued from a shell and run: done, session gone" || bad "shell run: rc=$rc state=$(dval "$IDS" state) — $(cat "$HOME/run.out")"
dropall
# the record says who ran the shell, beside the claimed --from, and the reply does not call that shell a session
SLOG="$HOME/shell-sock.log"; : > "$SLOG"
tmux set-environment -g FAKE_SOCK_LOG "$SLOG"; spawn sala-test-shellask "$(uuid 411)" >/dev/null || bad "spawn shellask"; tmux set-environment -gu FAKE_SOCK_LOG
TAGGED=1 spawn sala-test-shell2 "$(uuid 412)" >/dev/null || bad "spawn shell2"
SALA_OP_SHELL_THROWAWAY=on SSH_CONNECTION='203.0.113.7 50000 198.51.100.1 22' enq_as "" retire sala-test-shell2 --from sala-test-shellask; IDS=$ID
NW_SSH="words: none (throwaway, retired from a shell on a builder machine: user $(id -un), ssh from 203.0.113.7)"
[ "$RC" = 0 ] && [ -n "$IDS" ] && [ "$(mval "$IDS" nowords)" = "$NW_SSH" ] && grep -qF -- "$NW_SSH" "$HOME/.claude/salamander-op.log" && ok "over ssh: the marker and the op log add the Unix user and the source address" || bad "ssh shell door: rc=$RC — $OUT"
rc=$(SALA_OP_SHELL_THROWAWAY=on runop "$IDS")
for _ in $(seq 1 100); do grep -q "sala op $IDS\]" "$SLOG" && break; sleep 0.1; done
TOLD=$(grep "sala op $IDS\]" "$SLOG" | head -1)
has "$TOLD" "a builder machine's shell ended a throwaway" && ! has "$TOLD" "the session ended a throwaway" && ok "the reply says a shell ended it, not a session" || bad "reply: rc=$rc — ${TOLD:-nothing told: $(tail -3 "$HOME/.claude/salamander-op.log")}"
dropall

echo "== a builder machine with no stackshot key: the shell door ends a throwaway's name without asking the board"
# Keyless is read from this machine's own files and environment, never from a call: the stub client fails every call (or is slow), and the open-items
# check is NOT stubbed (SALA_RETIRE_ITEMS_CMD empty). The account's home is this sandbox too, by a stub getent.
printf '#!/bin/sh\necho "u:x:0:0::$(cat "%s/account-home"):/bin/sh"\n' "$HOME" > "$HOME/.local/bin/getent"; chmod +x "$HOME/.local/bin/getent"
echo "$HOME" > "$HOME/account-home"
CALLS="$HOME/client.calls"
cat > "$HOME/board-client.py" <<'PY'
import os, sys, time
with open(os.path.join(os.environ["HOME"], "client.calls"), "a") as f: f.write(" ".join(sys.argv[1:]) + "\n")
mode = os.environ.get("BOARD_STUB", "down")
if mode == "slow":
    if sys.argv[1:3] == ["get", "items"]: print('{"items": []}'); sys.exit(0)
    time.sleep(5)
sys.exit(1)
PY
SAVED_ITEMS_CMD=$SALA_RETIRE_ITEMS_CMD
export SALA_RETIRE_ITEMS_CMD='' SALA_STACKSHOT_CLIENT="$HOME/board-client.py" SALA_OP_SHELL_THROWAWAY=on
CFG="$HOME/.config/stackshot"
record_set missing
spawn scratch-keyless "$(uuid 420)" >/dev/null; spawn sala-test-keyed "$(uuid 421)" >/dev/null; TAGGED=1 spawn sala-plain-keyless "$(uuid 422)" >/dev/null
# a keyed machine: whatever is slow or fails, it refuses
keyed_refuses() { refuse "keyed ($1)" "could not confirm that 'sala-test-keyed' is unlisted" "" retire sala-test-keyed --from sala-test-owner; }
mkdir -p "$CFG"
: > "$CFG/client.token"; keyed_refuses "a token, the server failing"; rm -f "$CFG/client.token"
: > "$CFG/client.token"
BOARD_STUB=slow SALA_RECORD_LIVE_TIMEOUT=1 keyed_refuses "a token, the record ask timing out and the items call answering"
rm -f "$CFG/client.token"
for v in STACKSHOT_CLIENT_PASS STACKSHOT_CLIENT_PASS_OTHER; do export "$v=x"; keyed_refuses "$v in the environment"; unset "$v"; done
# a settings file names the secrets folder the client reads the token in; one that cannot be read or followed counts as keyed
mkdir -p "$HOME/vault"; : > "$HOME/vault/client.token"
printf '[paths]\nsecrets = "~/vault"\n' > "$CFG/stackshot.toml"; keyed_refuses "a token in the secrets folder the settings file names"
printf '[paths]\nsecrets = "~/.config/stackshot"\n' > "$HOME/other.toml"
STACKSHOT_CONFIG="$HOME/other.toml" keyed_refuses "the same, with the environment naming another settings file"
rm -f "$CFG/stackshot.toml"
printf '[paths]\nsecrets = "%s/vault"\n' "$HOME" > "$HOME/named.toml"
STACKSHOT_CONFIG="$HOME/named.toml" keyed_refuses "a token folder named by the STACKSHOT_CONFIG file"
BOARD_MCP_CONFIG="$HOME/named.toml" keyed_refuses "a token folder named by the BOARD_MCP_CONFIG file"
STACKSHOT_CONFIG="$HOME/no-such.toml" keyed_refuses "a STACKSHOT_CONFIG file that is not there"
printf 'include = "%s/named.toml"\n' "$HOME" > "$CFG/stackshot.toml"; keyed_refuses "a token folder named by the included base"
printf 'include = "no-such.toml"\n' > "$CFG/stackshot.toml"; keyed_refuses "an included base that is not there"
printf '[paths\n' > "$CFG/stackshot.toml"; keyed_refuses "a settings file that cannot be parsed"
printf '[paths]\nsecrets = "vault"\n' > "$CFG/stackshot.toml"; keyed_refuses "a secrets folder that is relative"
ln -sfn "$HOME/no-such-folder" "$HOME/gone"; printf '[paths]\nsecrets = "~/gone"\n' > "$CFG/stackshot.toml"; keyed_refuses "a secrets folder that is a link to nothing"
rm -rf "$HOME/vault"; rm -f "$HOME/gone" "$HOME/other.toml" "$HOME/named.toml" "$CFG/stackshot.toml"
mkdir -p "$HOME/.local/state/salamander/agent-keys"; : > "$HOME/.local/state/salamander/agent-keys/x.key"
keyed_refuses "a pane's agent key"; rm -f "$HOME/.local/state/salamander/agent-keys/x.key"
mkdir -p "$HOME/account/.config/stackshot"; : > "$HOME/account/.config/stackshot/client.token"; echo "$HOME/account" > "$HOME/account-home"
keyed_refuses "a token in the account's home while HOME names another"; echo "$HOME" > "$HOME/account-home"; rm -rf "$HOME/account"
rmdir "$CFG"; ln -s "$HOME/no-such-folder" "$CFG"; keyed_refuses "a client folder that is a link to nothing"; rm -f "$CFG"
mkdir -p "$CFG"; chmod 000 "$CFG"; keyed_refuses "a client folder that may not be read"; chmod 700 "$CFG"; rmdir "$CFG"
# keyed, queued while the open items could be asked: the runner asks them again, and the server's failure then stops it
record_set fresh; mkdir -p "$CFG"; : > "$CFG/client.token"
SALA_RETIRE_ITEMS_CMD=$SAVED_ITEMS_CMD enq_as "" retire sala-test-keyed --from sala-test-owner; IDS=$ID
[ -n "$IDS" ] || bad "keyed queue: rc=$RC — $OUT"
rc=$(runop "$IDS")
[ "$(dval "$IDS" state)" = stuck ] && tmux has-session -t =sala-test-keyed 2>/dev/null && has "$(cat "$HOME/run.out")" "stackshot could not be asked whether" && ok "keyed: the open-items check still runs and its failure still stops the retire" || bad "keyed items: rc=$rc state=$(dval "$IDS" state) — $(cat "$HOME/run.out")"
rm -f "$CFG/client.token"; rmdir "$CFG"; record_set missing; dropall
# no key at all, as a builder machine is set up: an address and a settings file, and no token
mkdir -p "$CFG"; echo http://127.0.0.1:1 > "$CFG/client.url"
printf '[client]\nurl = "http://127.0.0.1:1"\n[paths]\nsecrets = "~/.config/stackshot"\n' > "$CFG/stackshot.toml"
refuse "keyless: a tagged row whose name is no throwaway's" "could not confirm that 'sala-plain-keyless' is unlisted" "" retire sala-plain-keyless --from sala-test-owner
refuse "keyless: a project agent" "is a project agent" "" retire sala-test-proj --from sala-test-owner
refuse "keyless: a side session" "is a side session" "" retire sala-test-sidey --from sala-test-owner
callin "$PO" env SALA_OP_SHELL_THROWAWAY=on SALA_STACKSHOT_CLIENT="$SALA_STACKSHOT_CLIENT" SALA_RETIRE_ITEMS_CMD='' "$SALA" op retire sala-test-keyed --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "could not confirm that 'sala-test-keyed' is unlisted" && ok "keyless: a Claude session's call gains nothing" || bad "keyless, a Claude call: rc=$RC — $OUT"
dropall
# the plan form is judged as the queued retire is: from a plain shell it goes through the same door
: > "$CALLS"
OUT=$("$SALA" op --plan retire scratch-keyless 2>&1); RC=$?
[ "$RC" = 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "has no stackshot key" && ! has "$OUT" "could not be asked" && ok "keyless: the plan of a throwaway's retire from a plain shell does not ask the board" || bad "keyless plan: rc=$RC — $OUT"
grep -q 'items\|projects' "$CALLS" && bad "keyless plan: the board was asked: $(cat "$CALLS")" || ok "keyless: the plan asked for neither the record nor the open items"
callin "$PO" env SALA_OP_SHELL_THROWAWAY=on SALA_STACKSHOT_CLIENT="$SALA_STACKSHOT_CLIENT" SALA_RETIRE_ITEMS_CMD='' "$SALA" op --plan retire scratch-keyless
[ "$RC" != 0 ] && has "$OUT" "could not be asked whether" && ok "keyless: the plan from a Claude session's call still asks" || bad "keyless plan, a Claude call: rc=$RC — $OUT"
: > "$CALLS"
enq_as "" retire scratch-keyless --from sala-test-owner; IDS=$ID
[ "$RC" = 0 ] && [ -n "$IDS" ] && [ "$(mval "$IDS" nowords)" = "$NW_SHELL" ] && ok "keyless: a throwaway's name is queued from a plain shell" || bad "keyless queue: rc=$RC — $OUT"
rc=$(runop "$IDS")
[ "$(dval "$IDS" state)" = "done" ] && ! tmux has-session -t =scratch-keyless 2>/dev/null && ok "keyless: run with the items check unstubbed: done, session gone" || bad "keyless run: rc=$rc state=$(dval "$IDS" state) — $(cat "$HOME/run.out")"
grep -q 'items\|projects' "$CALLS" && bad "keyless: the board was asked: $(cat "$CALLS")" || ok "keyless: neither the record nor the open items were asked for"
dropall
rm -f "$CFG/client.url" "$CFG/stackshot.toml"; rmdir "$CFG"
export SALA_RETIRE_ITEMS_CMD=$SAVED_ITEMS_CMD; unset SALA_STACKSHOT_CLIENT SALA_OP_SHELL_THROWAWAY
rm -f "$HOME/.local/bin/getent"; record_set fresh

echo "== the reason door: a revive of live sessions with --item or --why is queued with no words (the words policy; every other verb keeps the refusal)"
RA=sala-test-theirs; RB=sala-test-own2; RC_=sala-plain-nospawn   # three live rows (and tmux sessions) to revive; owner and other ask
nstart() { local n; n=$(grep -c "^start $1" "$FAKE_LOG" 2>/dev/null); echo "${n:-0}"; }   # <uuid> → how many times that fake claude was started
allstarts() { local n; n=$(grep -c "^start " "$FAKE_LOG" 2>/dev/null); echo "${n:-0}"; }
rrefuse() {  # <why> <fragment> <expected rc, or "" for any non-zero> <pane> <op args…>
    local why=$1 frag=$2 xrc=$3 p=$4; shift 4
    enq_as "$p" "$@"
    if [ "$RC" != 0 ] && { [ -z "$xrc" ] || [ "$RC" = "$xrc" ]; } && [ "$(queued)" = 0 ] && has "$OUT" "$frag"; then ok "refused: $why"; else bad "$why: rc=$RC queued=$(queued) — $OUT"; dropall; fi
}
NWI="words: none (team#9007: revive of one session)"
enq_as "$PO" revive --only "$RA" --item team#9007 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && ok "queued with no words: $(head -1 <<< "$OUT")" || bad "reason door, item: rc=$RC — $OUT"
if [ -n "$ID" ]; then
    [ "$(mval "$ID" verb)" = revive ] && [ "$(awk -F= '$1=="arg"{printf "%s ", $2}' "$OPS/$ID.op")" = "--only $RA " ] && [ -z "$(mval "$ID" words)" ] && [ "$(mval "$ID" nowords)" = "$NWI" ] && [ "$(mval "$ID" item)" = team#9007 ] \
        && [ -z "$(mval "$ID" reason)" ] && [ "$(mval "$ID" ownrow)" = "$(rowq $RA id)" ] && [ -n "$(rowq $RA id)" ] && [ "$(mval "$ID" from)" = sala-test-owner ] \
        && ok "the marker: revive --only $RA, words empty, item=team#9007, ownrow = the row id, nowords='$NWI'" || bad "marker: $(<"$OPS/$ID.op")"
    has "$OUT" "$NWI" && ok "the queued line carries the note" || bad "queued line: $OUT"
    LIST=$("$SALA" op --list 2>&1); STAT=$("$SALA" op --status "$ID" 2>&1)
    has "$LIST" "$NWI" && has "$STAT" "item: team#9007" && has "$STAT" "nowords: $NWI" && ok "op --list shows the note and op --status the item" || bad "list/status: $LIST / $STAT"
    grep -qF -- "$NWI" "$HOME/.claude/salamander-op.log" 2>/dev/null && ok "the op log line says it" || bad "op log: $(tail -3 "$HOME/.claude/salamander-op.log" 2>/dev/null)"
fi
dropall
NWN="words: none (ops#9007: revive of one session)"
enq_as "$PO" revive --only "$RA" --item ops#9007 --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" item)" = ops#9007 ] && [ "$(mval "$ID" nowords)" = "$NWN" ] && has "$OUT" "$NWN" \
    && ok "an item with its board's name (ops#9007): queued with no words, the id kept as written" || bad "named item: rc=$RC — $OUT / $(cat "$OPS/$ID.op" 2>/dev/null)"
dropall
rrefuse "an item of a repo (owner/repo#5), not a board item" "is not a board item id" 2 "$PO" revive --only "$RA" --item owner/repo#5 --from sala-test-owner
tmpkind=board-tmp   # built at run time: no literal temporary id sits in this public file
rrefuse "a temporary ${tmpkind}-box#5 is no reason's item" "is not a board item id" 2 "$PO" revive --only "$RA" --item "${tmpkind}-box#5" --from sala-test-owner
rrefuse "a name with no number (ops#)" "is not a board item id" 2 "$PO" revive --only "$RA" --item 'ops#' --from sala-test-owner
enq_as "$PO" revive --only "$RA" --why "the pane is alive but does not answer" --from sala-test-owner
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "words: none (reason: the pane is alive but does not answer)" ] && [ "$(mval "$ID" reason)" = "the pane is alive but does not answer" ] && [ -z "$(mval "$ID" item)" ] && [ -z "$(mval "$ID" why)" ] \
    && ok "--why: queued, the marker keeps reason= (not why=, which is the stuck handler's) and the note shows it" || bad "why: rc=$RC — $OUT / $(cat "$OPS/$ID.op" 2>/dev/null)"
dropall
enq_as "$PX" revive --only "$RA" --only "$RB" --force --item team#9007 --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(awk -F= '$1=="arg"{printf "%s ", $2}' "$OPS/$ID.op")" = "--only $RA --only $RB --force " ] && [ "$(mval "$ID" nowords)" = "words: none (team#9007: revive of 2 sessions)" ] \
    && [ "$(mvals "$ID" ownrow | paste -sd, -)" = "$(rowq $RA id),$(rowq $RB id)" ] && ok "--force and two --only (asked by another session): queued, one ownrow per session in order, 'revive of 2 sessions'" || bad "two --only: rc=$RC — $OUT / $(cat "$OPS/$ID.op" 2>/dev/null)"
dropall
enq_as "$PO" revive --only "$RA" --item team#9007 --from sala-test-owner --words "Rowan said revive it"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" words)" = "Rowan said revive it" ] && [ -z "$(mval "$ID" nowords)" ] && [ -z "$(mval "$ID" ownrow)" ] && [ "$(mval "$ID" item)" = team#9007 ] && ok "with --words, --item is only recorded (words kept, no nowords note, no ownrow)" || bad "words + item: rc=$RC — $OUT"
dropall
enq_as "" revive --only "$RA" --why "recorded next to the words" --from t --words "revive it"
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" reason)" = "recorded next to the words" ] && [ -z "$(mval "$ID" nowords)" ] && ok "with --words, --why is recorded too (from a plain shell)" || bad "words + why: rc=$RC — $OUT"
dropall
enq_as "$PO" --plan revive --only "$RA" --item team#9007 --from sala-test-owner
[ "$RC" = 0 ] && has "$OUT" "plan only: nothing queued" && [ "$(queued)" = 0 ] && ok "--plan with --item: the dry run shown, nothing queued" || bad "plan: rc=$RC — $OUT"

echo "== the reason door's refusals: nothing queued, the sentence says what is missing"
rrefuse "no reason at all (the owner's words are named)" "needs a reason: --item NAME#N (or board#N)" "" "$PO" revive --only "$RA" --from sala-test-owner
rrefuse "the generic refusal names the door too" "The one other: \`op revive --only NAME" "" "$PO" revive --only "$RA" --from sala-test-owner
rrefuse "an item that is not board#N: team#x" "is not a board item id" 2 "$PO" revive --only "$RA" --item team#x --from sala-test-owner
rrefuse "an item that is not board#N: #5" "is not a board item id" 2 "$PO" revive --only "$RA" --item '#5' --from sala-test-owner
rrefuse "an item that is not board#N: 5" "is not a board item id" 2 "$PO" revive --only "$RA" --item 5 --from sala-test-owner
rrefuse "an item with two lines" "is not a board item id" 2 "$PO" revive --only "$RA" --item $'team#9007\nteam#9008' --from sala-test-owner
rrefuse "--item with no value" "--item needs a board item id" 2 "$PO" revive --only "$RA" --from sala-test-owner --item
rrefuse "a why of two words" "three words or more" 2 "$PO" revive --only "$RA" --why "restart it" --from sala-test-owner
rrefuse "an empty why" "--why needs a reason" 2 "$PO" revive --only "$RA" --why "" --from sala-test-owner
rrefuse "a why of two lines" "one line" 2 "$PO" revive --only "$RA" --why $'it is alive\nbut not working' --from sala-test-owner
rrefuse "a why of more than 200 characters" "at most 200 characters" 2 "$PO" revive --only "$RA" --why "$(printf 'word %.0s' $(seq 1 60))" --from sala-test-owner
rrefuse "an item and a why together" "not both" 2 "$PO" revive --only "$RA" --item team#9007 --why "it is alive but idle" --from sala-test-owner
rrefuse "a sweep (no --only) with an item" "no --words" 1 "$PO" revive --item team#9007 --from sala-test-owner
rrefuse "a sweep with --force and an item" "no --words" 1 "$PO" revive --force --item team#9007 --from sala-test-owner
rrefuse "--rescue is not a revive flag of the queue" "revive takes --only NAME and --force only" 2 "$PO" revive --only "$RA" --rescue --item team#9007 --from sala-test-owner
rrefuse "--lane-default is not either" "revive takes --only NAME and --force only" 2 "$PO" revive --only "$RA" --lane-default --item team#9007 --from sala-test-owner
rrefuse "--item on recycle" "accepted only with revive" 2 "$PO" recycle --item team#9007 --from sala-test-owner --words "recycle"
rrefuse "--item on retire (even with words)" "accepted only with revive" 2 "$PO" retire "$RB" --item team#9007 --from sala-test-owner --words "retire"
rrefuse "--item on lane" "accepted only with revive" 2 "$PO" lane subscription-1 "$RB" --item team#9007 --from sala-test-owner --words "lane"
rrefuse "--item on model" "accepted only with revive" 2 "$PO" model "$RB" opus --item team#9007 --from sala-test-owner --words "model"
rrefuse "--why on retire (no words)" "accepted only with revive" 2 "$PO" retire "$RB" --why "it is not working at all" --from sala-test-owner
rrefuse "--why on close-shell" "accepted only with revive" 2 "$PO" close-shell "$RB" --why "it is not working at all" --from sala-test-owner --words "x"
rrefuse "the --item/--why refusal names the owner (not a bare 's words)" "every other verb needs ${SALA_OWNER_NAME}'s words" 2 "$PO" recycle --item team#9007 --from sala-test-owner --words "recycle"
rrefuse "a name with no row" "has no live registry row under that exact name" "" "$PO" revive --only sala-test-ghost --item team#9007 --from sala-test-owner
rrefuse "the row's id in place of its name" "is not the registry row's own name" "" "$PO" revive --only "$(rowq $RB id)" --item team#9007 --from sala-test-owner
rrefuse "the asking session itself" "is the asking session itself" "" "$PO" revive --only sala-test-owner --item team#9007 --from sala-test-owner
rrefuse "the asking session among several" "is the asking session itself" "" "$PO" revive --only "$RA" --only sala-test-owner --item team#9007 --from sala-test-owner
SALA_OP_REASON_FROM="sala-test-other" rrefuse "a sender the allow list does not name (SALA_OP_REASON_FROM)" "may not revive with no words" "" "$PO" revive --only "$RA" --item team#9007 --from sala-test-owner
SALA_OP_REASON_FROM="sala-test-other" enq_as "$PX" revive --only "$RA" --item team#9007 --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && ok "and the one it names is queued" || bad "allow list, listed sender: rc=$RC — $OUT"
dropall
# the caller is placed by process ancestry, as for retire's door
OUT=$("$SALA" op revive --only "$RA" --item team#9007 --from sala-test-owner 2>&1); RC=$?
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a plain shell with no words: refused (a human there passes --words)" || { bad "plain shell: rc=$RC queued=$(queued) — $OUT"; dropall; }
OUT=$(TMUX_PANE="$PANE_O" "$SALA" op revive --only "$RA" --item team#9007 --from sala-test-owner 2>&1); RC=$?
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a plain shell with TMUX_PANE set to owner's pane and --from owner: refused" || { bad "spoofed pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-other env TMUX_PANE="$PANE_O" "$SALA" op revive --only "$RA" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "this call runs in session 'sala-test-other'" && ok "a claude child in other's pane claiming --from owner: refused (placed in other)" || { bad "wrong session: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-human env TMUX_PANE="$PANE_O" "$SALA" op revive --only "$RA" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a person's shell in a pane (no claude above the call): refused" || { bad "human pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
rm -f "$HOME/orph.out"
callin sala-test-owner bash -c '( ( while kill -0 $$ 2>/dev/null; do sleep 0.05; done; "$1" op revive --only "$3" --item team#9007 --from sala-test-owner > "$2" 2>&1; echo "rc=$?" >> "$2" ) & )' _ "$SALA" "$HOME/orph.out" "$RA"
waitfor "grep -q '^rc=' '$HOME/orph.out' 2>/dev/null" 60 || bad "the orphaned call did not end"
OUT=$(<"$HOME/orph.out"); has "$OUT" "rc=1" && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "an orphaned call (double fork, adopted by init): refused" || { bad "orphan: $OUT"; dropall; }
rrefuse "--auto in a Claude session (a relayed message is never the owner's words)" "--auto is for markers sala writes itself" "" "$PO" revive --only "$RA" --item team#9007 --from sala-test-owner --auto
rm -f "$HOME/auto.out" "$HOME/auto.anc"
( o=$BASHPID; ( while kill -0 "$o" 2>/dev/null; do sleep 0.05; done; p=$BASHPID; anc=""; while [ "$p" -gt 1 ] 2>/dev/null; do anc="$anc $(cat /proc/$p/comm 2>/dev/null)"; p=$(awk '{print $4}' /proc/$p/stat 2>/dev/null); done; echo "$anc" > "$HOME/auto.anc"
    "$SALA" op revive --only "$RA" --item team#9007 --from t --auto > "$HOME/auto.out" 2>&1; echo "rc=$?" >> "$HOME/auto.out" ) & )
waitfor "grep -q '^rc=' '$HOME/auto.out' 2>/dev/null" 60 || bad "the orphaned --auto call did not end"
OUT=$(<"$HOME/auto.out")   # (a suite run from a Claude session's pane may still sit under a claude, where the older --auto refusal is the one that answers)
[ "$(queued)" = 0 ] && { has "$OUT" "carries no --item or --why" || { grep -qw claude "$HOME/auto.anc" && has "$OUT" "--auto is for markers sala writes itself"; }; } && ok "--auto from a plain shell with an item: refused too (the door is not an auto path)" || { bad "auto, shell: queued=$(queued) — $OUT"; dropall; }
# every other verb with no words keeps the plain refusal, and retire's throwaway door is not this door
for v in "recycle" "update" "close-shell $RB" "forget-row sala-test-ghost" "rename $RB sala-test-renamed2" "lane default max" "model $RB opus" "provision"; do
    enq_as "$PO" $v --from sala-test-owner
    if [ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "no --words" && ! has "$OUT" "refused here: "; then ok "'$v' with no words: still refused, no door named for it"; else bad "'$v' no words: rc=$RC queued=$(queued) — $OUT"; dropall; fi
done
enq_as "$PO" retire "$RB" --from sala-test-owner --item team#9007
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "accepted only with revive" && ok "a retire with an item is refused at shape time, not read as a throwaway retire" || { bad "retire + item: rc=$RC — $OUT"; dropall; }
enq_as "$PO" retire sala-test-theirs --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "was started by 'sala-test-other', who is still live" && ok "retire's throwaway door unchanged: another session's throwaway is still refused" || { bad "retire door: rc=$RC — $OUT"; dropall; }

echo "== the policy table and the stuck helper's rules"
POL=$( . "$LIB_OP"; for c in "recycle" "update" "revive" "revive --force" "revive --only a" "revive --only a --force" "revive --only a --only b --force" "revive --only a --rescue" "revive --only" "retire a" "retire --id x" \
        "close-shell a" "forget-row a" "rename a b" "lane x a" "model a opus" "provision" "spawn a" "reboot" "frob"; do op_words_policy $c; printf '%s=%s;' "${c// /_}" "$OP_POLICY"; done )
EXPECT="recycle=owner;update=owner;revive=owner;revive_--force=owner;revive_--only_a=reason;revive_--only_a_--force=reason;revive_--only_a_--only_b_--force=reason;revive_--only_a_--rescue=owner;revive_--only=owner;retire_a=throwaway;retire_--id_x=throwaway;close-shell_a=owner;forget-row_a=owner;rename_a_b=owner;lane_x_a=owner;model_a_opus=owner;provision=owner;spawn_a=owner;reboot=owner;frob=owner;"
[ "$POL" = "$EXPECT" ] && ok "op_words_policy: revive with --only names (and --force) is reason, retire is throwaway, a sweep, any other flag and every other verb is owner" || bad "policy: $POL"
dropall
enq_as "$PO" revive --only "$RA" --force --item team#9007 --from sala-test-owner; IDB=$ID
BRIEF=$( . "$LIB_OP"; op_brief "$IDB" "it exited 1" )
has "$BRIEF" "revive [--force] --only <those NAMEs>" && has "$BRIEF" "NEVER run \`salamander retire\`" && has "$BRIEF" "that session revives the sessions named" && ok "the helper's brief: for a no-words revive only revive [--force] --only the named sessions, and no retire" || bad "brief: $BRIEF"
dropall

echo "== the runner judges the revive again before it relaunches anything"
S0=$(allstarts); NA0=$(nstart "$(uuid 13)"); NB0=$(nstart "$(uuid 12)")
enq_as "$PO" revive --only "$RA" --force --item team#9007 --from sala-test-owner; IDR=$ID
[ -n "$IDR" ] || bad "control not queued: $OUT"
rc=$(runop "$IDR")
waitfor "[ \"\$(nstart '$(uuid 13)')\" -gt $NA0 ]" 60
[ "$(dval "$IDR" state)" = done ] && [ "$(dval "$IDR" nowords)" = "$NWI" ] && [ "$(nstart "$(uuid 13)")" -gt "$NA0" ] && [ "$(( $(allstarts) - S0 ))" = "$(( $(nstart "$(uuid 13)") - NA0 ))" ] \
    && ok "control: the untouched marker runs 'revive --only $RA --force': done, that one session relaunched and no other (nowords kept on the archived marker)" || bad "control run: rc=$rc starts +$(( $(allstarts) - S0 )) / ${RA} +$(( $(nstart "$(uuid 13)") - NA0 )) marker: $(cat "$OPS/done/$IDR.op" 2>/dev/null | tail -8) log: $(tail -5 "$HOME/run.out")"
fake_up "$RA"
mismatch() {  # <label> <sed script or "" > <env assignment or ""> <fragment of the result> [<fragment 2, default "nothing was ">] → a queued revive of RA, the marker edited, run: stuck, nothing relaunched, no helper
    local label=$1 ed=$2 envv=$3 frag=$4 frag2=${5:-nothing was } s0 id rc2
    enq_as "$PO" revive --only "$RA" --force --item team#9007 --from sala-test-owner; id=$ID
    [ -n "$id" ] || { bad "$label: not queued: $OUT"; return; }
    [ -z "$ed" ] || sed -i "$ed" "$OPS/$id.op"
    s0=$(allstarts); rm -f "$HOME/helper.called"
    rc2=$(env ${envv:+"$envv"} SALA_OP_STUCK=on SALA_OP_CLAUDE="$HOME/stub-helper" "$SALA" op --run "$id" > "$HOME/run.out" 2>&1; echo $?)
    if [ "$(dval "$id" state)" = stuck ] && has "$(dval "$id" result)" "$frag" && has "$(dval "$id" result)" "$frag2" && [ "$(allstarts)" = "$s0" ] && [ -z "$(dval "$id" helper)" ] && [ ! -e "$HOME/helper.called" ] && ! grep -q "running: salamander" "$HOME/run.out"; then
        ok "$label: stuck with the reason, nothing relaunched, no claude -p"
    else bad "$label: rc=$rc2 starts=$(( $(allstarts) - s0 )) marker: $(tail -9 "$OPS/done/$id.op" 2>/dev/null) log: $(tail -4 "$HOME/run.out")"; fi
    dropall
}
mismatch "the row id replaced" 's/^ownrow=.*/ownrow=not-the-row/' "" "now is not the one the operation was queued for"
mismatch "the row id deleted" '/^ownrow=/d' "" "carries 0 registry row id(s)"
mismatch "the item deleted" '/^item=/d' "" "carries no reason"
mismatch "the item malformed" 's/^item=.*/item=team#x/' "" "is not a board item id"
mismatch "an item and a reason together" '/^item=/a reason=it is not working at all' "" "both an item and a reason"
mismatch "a reason of two words" 's/^item=.*/reason=restart it/' "" "three words or more"
mismatch "a second session added to the arguments, no row id for it" "/^arg=--force/a arg=--only"$'\n'"/^arg=--force/a arg=$RB" "" "registry row id(s)"
mismatch "a flag --rescue added (the shape no longer fits)" '/^arg=--force/a arg=--rescue' "" "does not fit the verb's shape" "revive takes"
mismatch "the sweep (the --only removed)" '/^arg=--only/d;/^arg=sala-test-theirs/d' "" "not a throwaway retire that still passes"
mismatch "the sender no longer allowed" "" "SALA_OP_REASON_FROM=sala-test-other" "may no longer revive with no words"
mismatch "the sender is the session itself" "s/^from=.*/from=$RA/" "" "is the asking session itself"
mismatch "the marker is a different verb with no words (recycle)" 's/^verb=revive/verb=recycle/;/^arg=/d' "" "not a throwaway retire that still passes"

echo "== the reason door for restore: a session whose tmux session is gone is recreated by the queue's runner, with no words"
# three throwaways whose tmux session is then ended: the pane-map row (and the registry row) stay, the claude is gone. GA is restored; GB is for the
# several-names cases; GC's conversation is started again in another session (live elsewhere).
GA=sala-test-gone1; GB=sala-test-gone2; GC=sala-test-gone3; UA=$(uuid 301); UB_=$(uuid 302); UC=$(uuid 303)
gone() {  # <session>… → each tmux session ended, and the claude it ran gone with it (the pane-map row stays)
    local s c; for s in "$@"; do c=$(claude_pid_under "$(tmux display -p -t "=$s:" '#{pane_pid}' 2>/dev/null)"); tmux kill-session -t "=$s" 2>/dev/null; [ -n "$c" ] && waitfor "! kill -0 $c 2>/dev/null" 20; done; return 0; }
for a in "$GA $UA" "$GB $UB_" "$GC $UC"; do set -- $a; out=$(spawn "$1" "$2" "$PO"); [ $? = 0 ] || bad "spawn $1: $out"; done
fake_up "$GA" "$GB" "$GC" || exit 1
NWR="words: none (team#9007: restore of one session)"
# a session whose tmux session exists is revive's business: the plan says so, nothing is queued
enq_as "$PO" --plan restore --only "$GA" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && has "$OUT" "its tmux session exists" && has "$OUT" "salamander revive --only $GA" && [ "$(queued)" = 0 ] && ok "--plan: a session with a tmux session is refused, and the text names revive" || { bad "plan, live session: rc=$RC — $OUT"; dropall; }
rrefuse "a live tmux session: no restore is queued" "its tmux session exists" "" "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner
gone "$GA" "$GB" "$GC"
! tmux has-session -t "=$GA" 2>/dev/null && [ -n "$(awk -F'\t' -v s="$GA" '$1==s' "$SALA_SIDECAR")" ] && ok "setup: $GA has no tmux session and its pane-map row stands" || bad "setup: $(awk -F'\t' -v s="$GA" '$1==s' "$SALA_SIDECAR")"
# the plan for a missing tmux session passes, and prints what the run would do
enq_as "$PO" --plan restore --only "$GA" --item team#9007 --from sala-test-owner
[ "$RC" = 0 ] && has "$OUT" "would create the tmux session '$GA'" && has "$OUT" "$HOME/work" && has "$OUT" "resumes conversation $UA" && has "$OUT" "lane " && has "$OUT" "model " \
    && has "$OUT" "plan only: nothing queued" && [ "$(queued)" = 0 ] && ! tmux has-session -t "=$GA" 2>/dev/null && ok "--plan: a missing tmux session passes; the tmux session, directory, conversation, lane and model are printed; nothing queued or created" || { bad "plan, missing session: rc=$RC — $OUT"; dropall; }
echo "    sample plan:"; sed 's/^/      /' <<< "$OUT"
enq_as "$PO" --plan restore --only "$GA" --only "$GB" --from sala-test-owner
[ "$RC" = 0 ] && has "$OUT" "'$GA'" && has "$OUT" "'$GB'" && [ "$(queued)" = 0 ] && ok "--plan with two names, no reason: the dry run needs none (nothing is queued)" || { bad "plan, two names: rc=$RC — $OUT"; dropall; }
# plan refusals: a name with no row, a conversation live elsewhere
enq_as "$PO" --plan restore --only sala-test-ghost --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && has "$OUT" "not in the pane map" && [ "$(queued)" = 0 ] && ok "--plan: a name with no pane-map row is refused" || { bad "plan, no row: rc=$RC — $OUT"; dropall; }
LE=sala-test-elsewhere
$T new-session -d -s "$LE" -c "$HOME/work" -e FAKE_SESSION_ID="$UC" -e FAKE_NAME="$LE" -e FAKE_LOG="$FAKE_LOG"; $T send-keys -t "$LE" 'claude' Enter; fake_up "$LE"
enq_as "$PO" --plan restore --only "$GC" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && has "$OUT" "its conversation is live already" && [ "$(queued)" = 0 ] && ok "--plan: a conversation live in another session is refused" || { bad "plan, live elsewhere: rc=$RC — $OUT"; dropall; }
rrefuse "a conversation live elsewhere: nothing queued" "its conversation is live already" "" "$PO" restore --only "$GC" --item team#9007 --from sala-test-owner
gone "$LE"

# the door's refusals: nothing queued
rrefuse "a name with no pane-map row" "not in the pane map" "" "$PO" restore --only sala-test-ghost --item team#9007 --from sala-test-owner
rrefuse "no reason at all (the owner's words are named)" "needs a reason: --item NAME#N (or board#N)" "" "$PO" restore --only "$GA" --from sala-test-owner
rrefuse "the generic refusal names the restore door too" "op restore --only NAME [--only NAME]… --from YOU" "" "$PO" restore --only "$GA" --from sala-test-owner
rrefuse "a bad item" "is not a board item id" 2 "$PO" restore --only "$GA" --item team#x --from sala-test-owner
rrefuse "a why of two words" "three words or more" 2 "$PO" restore --only "$GA" --why "bring back" --from sala-test-owner
rrefuse "an item and a why together" "not both" 2 "$PO" restore --only "$GA" --item team#9007 --why "the pane map still has it" --from sala-test-owner
rrefuse "--missing (a sweep) is not queued" "not queued: name the sessions" 2 "$PO" restore --missing --item team#9007 --from sala-test-owner
rrefuse "--force is not a restore flag" "restore takes --only NAME only" 2 "$PO" restore --only "$GA" --force --item team#9007 --from sala-test-owner
rrefuse "a bare name without --only" "restore takes --only NAME only" 2 "$PO" restore "$GA" --item team#9007 --from sala-test-owner
rrefuse "no --only at all" "restore needs at least one --only NAME" 2 "$PO" restore --item team#9007 --from sala-test-owner
rrefuse "the same name twice" "names '$GA' twice" 2 "$PO" restore --only "$GA" --only "$GA" --item team#9007 --from sala-test-owner
rrefuse "the asking session itself" "is the asking session itself" "" "$PO" restore --only "$PO" --item team#9007 --from sala-test-owner
SALA_OP_REASON_FROM="sala-test-other" rrefuse "a sender the allow list does not name" "may not restore with no words" "" "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner
OUT=$("$SALA" op restore --only "$GA" --item team#9007 --from sala-test-owner 2>&1); RC=$?
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a plain shell with no words: refused" || { bad "plain shell: rc=$RC queued=$(queued) — $OUT"; dropall; }
OUT=$(TMUX_PANE="$PANE_O" "$SALA" op restore --only "$GA" --item team#9007 --from sala-test-owner 2>&1); RC=$?
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a plain shell with TMUX_PANE set to owner's pane and --from owner: refused" || { bad "spoofed pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-other env TMUX_PANE="$PANE_O" "$SALA" op restore --only "$GA" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "this call runs in session 'sala-test-other'" && ok "a claude child in other's pane claiming --from owner: refused (placed in other)" || { bad "wrong session: rc=$RC queued=$(queued) — $OUT"; dropall; }
callin sala-test-human env TMUX_PANE="$PANE_O" "$SALA" op restore --only "$GA" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "process ancestry" && ok "a person's shell in a pane (no claude above the call): refused" || { bad "human pane: rc=$RC queued=$(queued) — $OUT"; dropall; }
for v in "recycle" "model $PO opus"; do
    enq_as "$PO" $v --item team#9007 --from sala-test-owner
    [ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "accepted only with revive, restore, sleep and wake" && ok "'$v --item': refused, the reason door is revive's, restore's, sleep's and wake's only" || { bad "'$v --item': rc=$RC — $OUT"; dropall; }
done

# a raw `sala restore` from a Claude session stays refused (the guard); the test names pass ops_guard by design, so the name here is none of the suite's
callin "$PO" env SALA_CGROUP_FILE=/dev/null "$SALA" restore plain-nosuch
[ "$RC" != 0 ] && has "$OUT" "restore is a fleet operation" && has "$OUT" "sala op restore --only NAME --why" && ok "a raw restore from a Claude session (no queue unit): refused, and the text points to 'sala op restore'" || bad "raw restore: rc=$RC — $OUT"
callin "$PO" env SALA_CGROUP_FILE=/dev/null "$SALA" restore --missing
[ "$RC" != 0 ] && has "$OUT" "restore is a fleet operation" && ! tmux has-session -t "=$GA" 2>/dev/null && ok "a raw restore --missing from a Claude session: refused, nothing recreated" || bad "raw restore --missing: rc=$RC — $OUT"

# the queued run
dropall
S0=$(allstarts); NA0=$(nstart "$UA")
enq_as "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner; IDQ=$ID
[ "$RC" = 0 ] && [ -n "$IDQ" ] && ok "queued with no words: $(head -1 <<< "$OUT")" || bad "restore, item: rc=$RC — $OUT"
echo "    queue command: sala op restore --only $GA --item team#9007 --from sala-test-owner"; sed 's/^/      /' <<< "$OUT"
if [ -n "$IDQ" ]; then
    [ "$(mval "$IDQ" verb)" = restore ] && [ "$(awk -F= '$1=="arg"{printf "%s ", $2}' "$OPS/$IDQ.op")" = "--only $GA " ] && [ -z "$(mval "$IDQ" words)" ] && [ "$(mval "$IDQ" nowords)" = "$NWR" ] && [ "$(mval "$IDQ" item)" = team#9007 ] \
        && [ -z "$(mval "$IDQ" reason)" ] && [ "$(mval "$IDQ" ownrow)" = "$UA" ] && [ "$(mval "$IDQ" from)" = sala-test-owner ] \
        && ok "the marker: restore --only $GA, words empty, item=team#9007, ownrow = the row's conversation id, nowords='$NWR'" || bad "marker: $(<"$OPS/$IDQ.op")"
    LIST=$("$SALA" op --list 2>&1); STAT=$("$SALA" op --status "$IDQ" 2>&1)
    has "$LIST" "$NWR" && has "$STAT" "item: team#9007" && ok "op --list shows the note and op --status the item" || bad "list/status: $LIST / $STAT"
    grep -qF -- "$NWR" "$HOME/.claude/salamander-op.log" 2>/dev/null && ok "the op log line says it" || bad "op log: $(tail -3 "$HOME/.claude/salamander-op.log" 2>/dev/null)"
    rc=$(runop "$IDQ")
    waitfor "[ \"\$(nstart '$UA')\" -gt $NA0 ]" 60
    [ "$(dval "$IDQ" state)" = done ] && tmux has-session -t "=$GA" 2>/dev/null && [ "$(nstart "$UA")" = $((NA0 + 1)) ] && [ "$(( $(allstarts) - S0 ))" = 1 ] && [ "$(dval "$IDQ" nowords)" = "$NWR" ] \
        && ok "the runner restored it: state done, $GA exists again, its conversation resumed once and no other session started" || bad "run: rc=$rc state=$(dval "$IDQ" state) starts +$(( $(allstarts) - S0 )) marker: $(tail -8 "$OPS/done/$IDQ.op" 2>/dev/null) out: $(<"$HOME/run.out")"
    grep -q "running: salamander restore $GA" "$HOME/run.out" && ok "the runner ran the plain verb: salamander restore $GA" || bad "run log: $(<"$HOME/run.out")"
    [ "$(tmux display -p -t "=$GA:" '#{pane_current_path}')" = "$HOME/work" ] && ok "in the row's directory" || bad "cwd: $(tmux display -p -t "=$GA:" '#{pane_current_path}')"
    has "$(<"$POSTS")" "$GA" && ok "the post names the session restored" || bad "posts: $(tail -5 "$POSTS")"
fi
enq_as "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner
[ "$RC" != 0 ] && has "$OUT" "its tmux session exists" && [ "$(queued)" = 0 ] && ok "queued again after the run: its tmux session exists, so refused (revive's business)" || { bad "again: rc=$RC — $OUT"; dropall; }
# --why, two names asked by another session
enq_as "$PX" restore --only "$GB" --why "the pane map still holds it" --from sala-test-other
[ "$RC" = 0 ] && [ -n "$ID" ] && [ "$(mval "$ID" nowords)" = "words: none (reason: the pane map still holds it)" ] && [ "$(mval "$ID" reason)" = "the pane map still holds it" ] && [ -z "$(mval "$ID" item)" ] && [ "$(mval "$ID" ownrow)" = "$UB_" ] \
    && ok "--why: queued, the marker keeps reason= and the conversation id" || bad "restore --why: rc=$RC — $OUT / $(cat "$OPS/$ID.op" 2>/dev/null)"
dropall
gone "$GA"
enq_as "$PX" restore --only "$GA" --only "$GB" --item team#9007 --from sala-test-other; IDM=$ID
[ "$RC" = 0 ] && [ -n "$IDM" ] && [ "$(mval "$IDM" nowords)" = "words: none (team#9007: restore of 2 sessions)" ] && [ "$(mvals "$IDM" ownrow | paste -sd, -)" = "$UA,$UB_" ] \
    && ok "two --only: queued, one ownrow per session in order, 'restore of 2 sessions'" || bad "two --only: rc=$RC — $OUT / $(cat "$OPS/$IDM.op" 2>/dev/null)"
NA0=$(nstart "$UA"); NB0=$(nstart "$UB_")
rc=$(runop "$IDM"); waitfor "[ \"\$(nstart '$UA')\" -gt $NA0 ] && [ \"\$(nstart '$UB_')\" -gt $NB0 ]" 60
[ "$(dval "$IDM" state)" = done ] && tmux has-session -t "=$GA" 2>/dev/null && tmux has-session -t "=$GB" 2>/dev/null && ok "both sessions recreated and resumed by one run" || bad "two-name run: rc=$rc state=$(dval "$IDM" state) out: $(<"$HOME/run.out")"
dropall
# with the owner's words the plain forms still queue (a --missing is never queued, even then)
enq_as "$PO" restore --missing --from sala-test-owner --words "bring them all back"
[ "$RC" != 0 ] && [ "$(queued)" = 0 ] && has "$OUT" "not queued: name the sessions" && ok "restore --missing is not queued even with the owner's words" || { bad "--missing with words: rc=$RC — $OUT"; dropall; }

echo "== the runner judges the restore again before it recreates anything"
restore_mismatch() {  # <label> <sed script or ""> <env assignment or ""> <fragment of the result> [<fragment 2, default "nothing was restored">] [<between-queue-and-run step>] → a queued restore of GA, changed, run: stuck, nothing recreated, no helper
    local label=$1 ed=$2 envv=$3 frag=$4 frag2=${5:-nothing was restored} step=${6:-:} s0 id rc2
    gone "$GA"
    enq_as "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner; id=$ID
    [ -n "$id" ] || { bad "$label: not queued: $OUT"; return; }
    [ -z "$ed" ] || sed -i "$ed" "$OPS/$id.op"
    eval "$step"
    s0=$(allstarts); rm -f "$HOME/helper.called"
    rc2=$(env ${envv:+"$envv"} SALA_OP_STUCK=on SALA_OP_CLAUDE="$HOME/stub-helper" "$SALA" op --run "$id" > "$HOME/run.out" 2>&1; echo $?)
    if [ "$(dval "$id" state)" = stuck ] && has "$(dval "$id" result)" "$frag" && has "$(dval "$id" result)" "$frag2" && [ "$(allstarts)" = "$s0" ] && [ -z "$(dval "$id" helper)" ] && [ ! -e "$HOME/helper.called" ] && ! grep -q "running: salamander" "$HOME/run.out" \
        && { [ "$step" != : ] || ! tmux has-session -t "=$GA" 2>/dev/null; }; then
        ok "$label: stuck with the reason, nothing recreated, no claude -p"
    else bad "$label: rc=$rc2 starts=$(( $(allstarts) - s0 )) marker: $(tail -9 "$OPS/done/$id.op" 2>/dev/null) log: $(tail -4 "$HOME/run.out")"; fi
    dropall
}
restore_mismatch "the conversation id replaced" 's/^ownrow=.*/ownrow=not-the-row/' "" "now is not the one the operation was queued for"
restore_mismatch "the conversation id deleted" '/^ownrow=/d' "" "carries 0 conversation id(s)"
restore_mismatch "the item deleted" '/^item=/d' "" "carries no reason"
restore_mismatch "the item malformed" 's/^item=.*/item=team#x/' "" "is not a board item id"
restore_mismatch "a second session added to the arguments" "/^arg=$GA\$/a arg=--only"$'\n'"/^arg=$GA\$/a arg=$GB" "" "conversation id(s)"
restore_mismatch "a flag --force added" "/^arg=$GA\$/a arg=--force" "" "does not fit the verb's shape" "restore takes --only NAME only"
restore_mismatch "the sender no longer allowed" "" "SALA_OP_REASON_FROM=sala-test-other" "may no longer restore with no words"
restore_mismatch "the sender is the session itself" "s/^from=.*/from=$GA/" "" "is the asking session itself"
restore_mismatch "its tmux session came back" "" "" "its tmux session exists" "nothing was restored" "tmux new-session -d -s $GA 'sleep 300'"
tmux kill-session -t "=$GA" 2>/dev/null
restore_mismatch "its conversation live in another session since" "" "" "its conversation is live already" "nothing was restored" "\$T new-session -d -s $LE -c $HOME/work -e FAKE_SESSION_ID=$UA -e FAKE_NAME=$LE -e FAKE_LOG=$FAKE_LOG; \$T send-keys -t $LE claude Enter; fake_up $LE"
gone "$LE"
restore_mismatch "the pane-map row replaced by another conversation" "" "" "now is not the one the operation was queued for" "nothing was restored" "sed -i \"s/^$GA\t$UA/$GA\t$(uuid 399)/\" \"\$SALA_SIDECAR\""
sed -i "s/^$GA\t$(uuid 399)/$GA\t$UA/" "$SALA_SIDECAR"
restore_mismatch "the marker is a different verb with no words (recycle)" 's/^verb=restore/verb=recycle/;/^arg=/d' "" "not a throwaway retire that still passes" "nothing was ended"
# the untouched marker restores that one session and no other
gone "$GA"
S0=$(allstarts); NA0=$(nstart "$UA")
enq_as "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner; IDC=$ID
rc=$(runop "$IDC"); waitfor "[ \"\$(nstart '$UA')\" -gt $NA0 ]" 60
[ "$(dval "$IDC" state)" = done ] && [ "$(( $(allstarts) - S0 ))" = 1 ] && ok "control: the untouched marker restores that one session and no other" || bad "control: rc=$rc state=$(dval "$IDC" state) starts +$(( $(allstarts) - S0 ))"
dropall

echo "== the policy table covers restore, and the stuck helper's brief"
POLR=$( . "$LIB_OP"; for c in "restore" "restore --missing" "restore --only a" "restore --only a --only b" "restore --only a --force" "restore --only" "restore a" "restore --only a --missing"; do op_words_policy $c; printf '%s=%s;' "${c// /_}" "$OP_POLICY"; done )
[ "$POLR" = "restore=owner;restore_--missing=owner;restore_--only_a=reason;restore_--only_a_--only_b=reason;restore_--only_a_--force=owner;restore_--only=owner;restore_a=owner;restore_--only_a_--missing=owner;" ] \
    && ok "op_words_policy: restore with --only names is reason; a sweep, --force, a bare name and any other flag is owner" || bad "restore policy: $POLR"
gone "$GA"
enq_as "$PO" restore --only "$GA" --item team#9007 --from sala-test-owner; IDB=$ID
BRIEF=$( . "$LIB_OP"; op_brief "$IDB" "it exited 1" )
has "$BRIEF" "salamander restore <those NAMEs>" && has "$BRIEF" "NEVER run \`salamander retire\`" && has "$BRIEF" "that session restores the sessions named" && ok "the helper's brief: for a no-words restore only restore the named sessions, and no retire" || bad "restore brief: $BRIEF"
dropall

echo "== the help says it"
HELP=$("$SALA" op --help --full 2>&1)
has "$HELP" "op revive --only NAME… --item NAME#N (or board#N) --from YOU" && has "$HELP" "--why" && has "$HELP" "SALA_OP_REASON_FROM" && has "$HELP" "format check only" && ok "op --help describes the reason door (format check only, the allow list)" || bad "op --help (revive): $HELP"
has "$HELP" "throwaway tag" && has "$HELP" "NO words" && ok "op --help describes the exception" || bad "op --help: $HELP"
has "$HELP" "never with a bypass flag, --keep-web or --id" && has "$HELP" "must confirm NAME is on no agents map" && has "$HELP" "or any session when NAME has no live spawner" && ! has "$HELP" "SALA_MASTER" && ok "and its rules: no bypass flag, --keep-web or --id, the older rule for an untagged row, the agents-map check fails closed, no SALA_MASTER named" || bad "op --help rules: $HELP"

[ "$fail" = 0 ] && echo "PASS" || { echo "FAIL"; exit 1; }
