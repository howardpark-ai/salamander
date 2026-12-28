#!/usr/bin/env bash
# The hooks' write into the chat store (lib/hook.sh stop and prompt -> lib/chatstore.py -> web/src/sala_web/chatstore.py).
# Checks: a Stop payload becomes one store line (the final reply, the label and the background count stored with it, to the owner; "[sessions only]" kept off it) with no
# web server and no network (no listener anywhere, the line is still written); a Stop with stop_hook_active voids the reply before it; a UserPromptSubmit payload becomes an input line
# on the early-exit path too (no notice, flag or lane note up) and the hook's own work after it still sees the whole payload; a delivered message is "other"; every failure (an unwritable store, bad input, no registry
# name, SALA_CHAT_STORE=off) leaves the hook at exit 0 with nothing on stdout, and the replyclass record and the busy record as before.
# No tmux, no fake claude. Isolated HOME, locked while the suite runs.
# Usage: bash tests/chatstore.sh   (exit 0 = pass; seconds)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_CHAT_STORE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec 9< "$HOME"; flock 9
cleanup() { rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
mkdir -p "$HOME/.claude/sessions"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off
SALA="$ROOT/bin/salamander"
fail=0
STATE="$HOME/.local/state/salamander"; ST="$STATE/chat-record/store"
row() { printf '{"pid":%s,"sessionId":"%s","name":"%s","status":"idle","statusUpdatedAt":%s000,"version":"9.9.9"}\n' "$1" "$2" "$3" "$(date +%s)" > "$HOME/.claude/sessions/$1.json"; }
hook() { printf '%s' "$2" | "$SALA" hook "$1"; }
# sala's registry rows: register NAME [CONVERSATION]. A session with no row is one sala never registered; its hooks write nothing. The id is the name here, so the file is <name>.jsonl.
register() { python3 -I - "$STATE/sessions.json" "$1" "${2:-}" <<'PY'
import json, os, sys
path, name, conv = sys.argv[1:]
os.makedirs(os.path.dirname(path), exist_ok=True)
try: doc = json.load(open(path))
except OSError: doc = {"schema": 1, "sessions": {}}
doc["sessions"][name] = {"id": name, "name": name, "aliases": [], "state": "live", "transcripts": [{"id": conv}] if conv else []}
json.dump(doc, open(path, "w"))
PY
}
n() { { grep -v '"kind":"turn_end"' "$ST/$1.jsonl" 2>/dev/null || true; } | wc -l; }   # the lines but the turn_end marks
ends() { { grep '"kind":"turn_end"' "$ST/$1.jsonl" 2>/dev/null || true; } | wc -l; }
field() { python3 -I -c 'import json,sys; print(json.loads([l for l in open(sys.argv[1]).read().splitlines() if "\"turn_end\"" not in l][int(sys.argv[3])])[sys.argv[2]])' "$ST/$1.jsonl" "$2" "${3:--1}"; }   # <name> <key> [line]
U1=$(uuid 1); U2=$(uuid 2); U3=$(uuid 3)
row 101 "$U1" alpha
register alpha "$U1"

echo "== Stop: the final reply is a store line (no web server, no network)"
out=$(hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"[pre-answer] Looking.\",\"background_tasks\":[{\"id\":\"t\"}],\"session_crons\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "exit 0, nothing on stdout" || bad "rc=$rc out='$out'"
[ "$(n alpha)" = 1 ] && [ "$(field alpha id)" = "r:alpha:1" ] && [ "$(field alpha label)" = pre-answer ] && [ "$(field alpha bg)" = 1 ] && [ "$(field alpha body)" = Looking. ] \
    && [ "$(field alpha to)" = user ] && [ "$(field alpha from)" = alpha ] && [ "$(field alpha day)" = "$(date -u +%F)" ] && ok "one line: id, label, background count and body stored; to the owner" || bad "line: $(cat "$ST/alpha.jsonl" 2>/dev/null)"
[ -s "$STATE/replyclass/$U1.jsonl" ] && [ -s "$STATE/busy/$U1" ] && ok "the reply class record and the busy record are written as before" || bad "records missing"
hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"[answer] Done.\",\"background_tasks\":[],\"session_crons\":[]}" >/dev/null
[ "$(field alpha id)" = "r:alpha:3" ] && [ "$(field alpha label)" = answer ] && [ "$(field alpha bg)" = 0 ] && ok "the next Stop is number 3 (the first Stop's turn_end line took 2), an answer" || bad "second: $(tail -1 "$ST/alpha.jsonl")"
hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"[sessions only] ack\",\"background_tasks\":[]}" >/dev/null
[ "$(field alpha to)" = sessions ] && [ "$(field alpha body)" = ack ] && ok "[sessions only] keeps the reply off the owner" || bad "sessions: $(tail -1 "$ST/alpha.jsonl")"
e=$(ends alpha)
hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"\",\"background_tasks\":[]}" >/dev/null
[ "$(n alpha)" = 3 ] && [ "$(ends alpha)" = $((e + 1)) ] && ok "an empty reply writes no reply line, and the turn still ends" || bad "empty: lines=$(n alpha)"
hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"No count field.\"}" >/dev/null
[ "$(n alpha)" = 4 ] && [ "$(field alpha bg)" = 0 ] && ok "a payload with no background_tasks still stores the reply (the class record is the one that needs the field)" || bad "nofield: lines=$(n alpha)"

python3 -I - "$ST/alpha.jsonl" <<'PY' && ok "every Stop wrote a turn_end line after its reply (bg stored; a sessions-only reply and an empty one too)" || bad "turn_end: $(cat "$ST/alpha.jsonl")"
import json, sys
r = [json.loads(l) for l in open(sys.argv[1])]
e = [x for x in r if x["kind"] == "turn_end"]
assert [x["bg"] for x in e[:2]] == [1, 0] and len(e) == 5 and all(x["from"] == "alpha" and x["src"] == "hook-stop" for x in e)
assert r[0]["kind"] == "text" and r[1]["kind"] == "turn_end" and r[1]["seq"] == r[0]["seq"] + 1
PY

echo "== Stop with stop_hook_active: the reply before it was blocked"
row 102 "$U2" beta
register beta "$U2"
hook stop "{\"session_id\":\"$U2\",\"last_assistant_message\":\"First try.\",\"background_tasks\":[]}" >/dev/null
hook stop "{\"session_id\":\"$U2\",\"stop_hook_active\":true,\"last_assistant_message\":\"Second try.\",\"background_tasks\":[]}" >/dev/null
python3 -I - "$ST/beta.jsonl" <<'PY' && ok "first try voided by the next line, then the second try" || bad "void: $(cat "$ST/beta.jsonl")"
import json, sys
r = [json.loads(l) for l in open(sys.argv[1])]
r = [x for x in r if x["kind"] != "turn_end"]
assert [x["seq"] for x in r] == [1, 3, 4] and r[1]["kind"] == "void" and r[1]["ref"] == "r:beta:1" and r[2]["body"] == "Second try."
PY

echo "== UserPromptSubmit: terminal input, on the early-exit path"
hook prompt "{\"session_id\":\"$U1\",\"prompt\":\"typed in the terminal\",\"hook_event_name\":\"UserPromptSubmit\"}" >/dev/null; rc=$?
[ "$rc" = 0 ] && [ "$(field alpha from)" = user ] && [ "$(field alpha to)" = alpha ] && [ "$(field alpha src)" = hook-prompt ] && [ "$(field alpha body)" = "typed in the terminal" ] && ok "an input line of the owner, no notice needed" || bad "prompt: rc=$rc $(tail -1 "$ST/alpha.jsonl")"
hook prompt "{\"session_id\":\"$U1\",\"prompt\":\"Another Claude session sent a message:\\nfrom: demo-x\\n\\nhi\"}" >/dev/null
[ "$(field alpha from)" = other ] && ok "a delivered message is from other" || bad "delivered: $(tail -1 "$ST/alpha.jsonl")"
before=$(n alpha); out=$(hook prompt '{"session_id":"'$U1'","prompt":""}'); [ "$(n alpha)" = "$before" ] && [ -z "$out" ] && ok "an empty prompt writes nothing" || bad "empty prompt"
# the hook's own work after the store write still runs: with a notice up the hook goes on past the early exit and exits 0
mkdir -p "$STATE"; printf 'a notice\n' > "$STATE/notices.tsv"
out=$(hook prompt "{\"session_id\":\"$U1\",\"prompt\":\"after a notice\"}"); rc=$?
[ "$rc" = 0 ] && [ "$(field alpha body)" = "after a notice" ] && ok "with a notice up: the line is written and the hook still exits 0" || bad "notice: rc=$rc"
rm -f "$STATE/notices.tsv"

echo "== the hooks as they were: failures never reach the turn"
row 103 "$U3" gamma
register gamma "$U3"
mv "$STATE/chat-record" "$HOME/cr.saved"; echo "a file in the folder's place" > "$STATE/chat-record"
out=$(hook stop "{\"session_id\":\"$U3\",\"last_assistant_message\":\"x\",\"background_tasks\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ -s "$STATE/busy/$U3" ] && [ -s "$STATE/replyclass/$U3.jsonl" ] && ok "Stop, store unwritable: exit 0, silent, busy and class records as before" || bad "stop unwritable rc=$rc out='$out'"
out=$(hook prompt "{\"session_id\":\"$U3\",\"prompt\":\"x\"}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "prompt, store unwritable: exit 0, silent" || bad "prompt unwritable rc=$rc out='$out'"
rm -f "$STATE/chat-record"; mv "$HOME/cr.saved" "$STATE/chat-record"
out=$(hook stop 'not json {'); rc=$?; [ "$rc" = 0 ] && [ -z "$out" ] && ok "Stop, malformed payload: exit 0, silent" || bad "malformed stop rc=$rc"
out=$(hook prompt 'not json {'); rc=$?; [ "$rc" = 0 ] && [ -z "$out" ] && ok "prompt, malformed payload: exit 0, silent" || bad "malformed prompt rc=$rc"
before=$(find "$ST" -type f | sort | tr '\n' ' ')
hook stop '{"session_id":"nobody","last_assistant_message":"x","background_tasks":[]}' >/dev/null; hook prompt '{"session_id":"../x","prompt":"x"}' >/dev/null
[ "$(find "$ST" -type f | sort | tr '\n' ' ')" = "$before" ] && ok "no registry name, or a session id with a slash: nothing written" || bad "wrote for a nameless session"
echo "== a session sala never registered writes nothing; a registered one is known by its conversation too"
U5=$(uuid 5); row 105 "$U5" "Demo throwaway reply"
before=$(find "$ST" -type f | sort | tr '\n' ' ')
hook prompt "{\"session_id\":\"$U5\",\"prompt\":\"say the word\"}" >/dev/null
out=$(hook stop "{\"session_id\":\"$U5\",\"last_assistant_message\":\"The word.\",\"background_tasks\":[]}"); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && [ "$(find "$ST" -type f | sort | tr '\n' ' ')" = "$before" ] && ok "unregistered: no store file from the prompt or the reply" || bad "unregistered wrote: $(ls "$ST")"
U7=$(uuid 7); row 107 "$U7" alpha
hook stop "{\"session_id\":\"$U7\",\"last_assistant_message\":\"a copy\",\"background_tasks\":[]}" >/dev/null
[ "$(find "$ST" -type f | sort | tr '\n' ' ')" = "$before" ] && ! grep -q "a copy" "$ST/alpha.jsonl" && ok "a registered session's name copied by another run: nothing written" || bad "copied name wrote"
rm -f "$HOME/.claude/sessions/107.json"
U6=$(uuid 6); row 106 "$U6" "renamed inside"; register delta "$U6"
hook stop "{\"session_id\":\"$U6\",\"last_assistant_message\":\"known by id\",\"background_tasks\":[]}" >/dev/null
grep -q "known by id" "$ST/delta.jsonl" 2>/dev/null && ! ls "$ST"/\~renamed_inside-*.jsonl >/dev/null 2>&1 && ok "registered by its conversation, running under another name: written under the row's name" || bad "by conversation: $(ls "$ST")"
b=$(n alpha); SALA_CHAT_STORE=off hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"off\",\"background_tasks\":[]}" >/dev/null; SALA_CHAT_STORE=off hook prompt "{\"session_id\":\"$U1\",\"prompt\":\"off\"}" >/dev/null
[ "$(n alpha)" = "$b" ] && ok "SALA_CHAT_STORE=off: nothing written" || bad "off still wrote"
[ ! -e "$ST/alpha.sends-only.shown" ] && ok "off, no session under the send-only rule: no span kept" || bad "span kept with no rule"
echo 1000 > "$ST/alpha.sends-only"
SALA_CHAT_STORE=off hook prompt "{\"session_id\":\"$U1\",\"prompt\":\"off\"}" >/dev/null
SALA_CHAT_STORE=off hook stop "{\"session_id\":\"$U1\",\"last_assistant_message\":\"off\",\"background_tasks\":[]}" >/dev/null
[ "$(n alpha)" = "$b" ] && [ "$(wc -l < "$ST/alpha.sends-only.shown" 2>/dev/null)" = 2 ] && ok "off under the rule: both hooks keep the span written that way, and write no line" || bad "off span: $(ls "$ST")"
rm -f "$ST/alpha.sends-only" "$ST/alpha.sends-only.shown"
echo "== a name outside the name rule has a file; an old line rolls to a gz and the reply is still written"
U4=$(uuid 4); row 104 "$U4" "odd one"
register "odd one" "$U4"
hook stop "{\"session_id\":\"$U4\",\"last_assistant_message\":\"first\",\"background_tasks\":[]}" >/dev/null
f=$(ls "$ST"/\~odd_one-*.jsonl 2>/dev/null | head -1)
[ -n "$f" ] && [ "$(wc -l < "$f")" = 2 ] && grep -q '"id":"r:odd one:1"' "$f" && ok "a name with a space: one stable file, the id keeps the name" || bad "odd name: $(ls "$ST")"
python3 -I - "$f" <<'PY'
import json, sys
p = sys.argv[1]
old = {"v": 1, "id": "r:odd one:0", "seq": 0, "from": "odd one", "to": "user", "kind": "text", "status": "ok", "label": None, "bg": 0, "body": "ancient", "ts": 1000, "day": "1970-01-01", "src": "hook-stop"}
keep = open(p).read()
open(p, "w").write(json.dumps(old) + "\n" + keep)
PY
hook stop "{\"session_id\":\"$U4\",\"last_assistant_message\":\"second\",\"background_tasks\":[]}" >/dev/null; rc=$?
g=$(ls "$ST"/\~odd_one-*.jsonl.gz 2>/dev/null | head -1)
[ "$rc" = 0 ] && [ -n "$g" ] && [ "$(zcat "$g" | wc -l)" = 1 ] && [ "$(wc -l < "$f")" = 4 ] && grep -q '"id":"r:odd one:3"' "$f" && ok "the 1970 line rolled to a gz, the new reply is number 3 in the live file, its turn_end line number 4" || bad "roll: rc=$rc $(ls "$ST")"
echo; [ "$fail" = 0 ] && echo "chatstore: pass" || echo "chatstore: FAIL"
exit $fail
