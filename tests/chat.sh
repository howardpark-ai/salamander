#!/usr/bin/env bash
# tests/chat.sh — `sala chat log` (lib/chat.sh, lib/chatlog.py; docs/subcommands.md) through bin/salamander, the way a script or a hook calls it. The unit cases
# (every flag, the zone, the match rules) are web/tests/test_chat_rendered.py; here the dispatch, the help and the exit codes. One temporary tree (locked while
# the suite runs, removed at its end); nothing touches the real state folder. No process is killed, no tmux.
#   help    `chat --help`, `chat log --help` print the usage and exit 0; no verb exits 2; an unknown verb or option exits 2 with a sentence on stderr
#   log     a delivered log written by hand (the format of web/src/sala_web/chatrendered.py): the session's lines, oldest first, in SALA_TZ; --json is one
#           array; another session's lines never show; --since and --until narrow them; no log at all prints nothing and exits 0
#   delivered  `chat delivered` through the registry and projects folder the dispatcher passes: a wrong id, no id and an unknown session exit 2; a made-up
#           transcript gives waiting (sent), answered (the peer's reply landed), then drawn (the digesting reply is in the delivered log), in SALA_TZ
#   settle, remove  through the dispatcher: a wrong call exits 2; a record that is not there and a reply the chat never showed are refused (exit 1); a shown answer
#           closes the record, and `remove` closes one the owner asked to have removed (web/tests/test_promise_panel.py holds the rules)
#   send    through the dispatcher: help, a wrong call (exit 2), an unregistered run under the chat session's name (exit 1, nothing stored), a stored message
#           (web/tests/test_chat_send.py holds the rules)
#   check   exit 0 for a message that was rendered (by its whole text, its whole id or hash), 1 for one that was not, a session with no log, and a message of another
#           session; --check prints one last line (check found / check not found); a wrong call exits 2
# Usage: bash tests/chat.sh   (exit 0 = pass; a second)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
. "$ROOT/tests/lib.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-chat.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
trap 'exec 8<&-; rm -rf "$T"' EXIT
export HOME=$T/home SALA_CONFIG=/dev/null XDG_STATE_HOME=$T/state SALA_STATE_DIR=$T/state/salamander SALA_TZ=Asia/Seoul
mkdir -p "$HOME" "$SALA_STATE_DIR"
S="bash $ROOT/bin/salamander chat"
L=$SALA_STATE_DIR/chat-rendered.log
tab=$'\t'

# -- help ------------------------------------------------------------------------------------------------------------------------------------
out=$($S --help 2>&1); rc=$?
[ "$rc" = 0 ] && [[ $out == *"sala chat log --session NAME"* && $out == *"never proof"* ]] && ok "chat --help prints the usage and exit 0" || bad "chat --help: rc=$rc"
out=$($S log --help 2>&1); rc=$?
[ "$rc" = 0 ] && [[ $out == *"--check X"* && $out == *"Exit: 0 done"* ]] && ok "chat log --help prints the whole usage, the exit codes included" || bad "chat log --help: rc=$rc"
$S >/dev/null 2>&1; rc=$?
[ "$rc" = 2 ] && ok "no verb: exit 2" || bad "no verb: rc=$rc"
out=$($S nope 2>&1 >/dev/null); rc=$?
[ "$rc" = 2 ] && [[ $out == *"unknown verb 'nope'"* ]] && ok "an unknown verb: exit 2 and a sentence" || bad "unknown verb: rc=$rc [$out]"
out=$($S --bogus 2>&1 >/dev/null); rc=$?
[ "$rc" = 2 ] && [[ $out == *"unknown option"* ]] && ok "an unknown option: exit 2 and a sentence" || bad "unknown option: rc=$rc [$out]"

out=$($S settle 2>&1); rc=$?
[ "$rc" = 2 ] && [[ $out == *"usage: sala chat settle"* ]] && ok "settle: no ids: exit 2 and its usage" || bad "settle bare: rc=$rc [$out]"
out=$($S settle r:chat-a:1 msg-first-one 2>&1); rc=$?
[ "$rc" = 1 ] && [[ $out == *"refused: no such record"* ]] && ok "settle: a record that is not there: refused, exit 1" || bad "settle unknown record: rc=$rc [$out]"

out=$($S remove 2>&1); rc=$?
[ "$rc" = 2 ] && [[ $out == *"usage: sala chat remove"* ]] && ok "remove: no id: exit 2 and its usage" || bad "remove bare: rc=$rc [$out]"
out=$($S remove r:chat-a:1 2>&1); rc=$?
[ "$rc" = 1 ] && [[ $out == *"refused: no such record"* ]] && ok "remove: a record that is not there: refused, exit 1" || bad "remove unknown record: rc=$rc [$out]"
P=$SALA_STATE_DIR/chat-record/promises
mkdir -p "$P" "$SALA_STATE_DIR/chat-record/store"
for n in 1 2; do
    printf '{"id": "r:chat-a:%s", "session": "chat-a", "sid": "", "reply_id": "r:chat-a:%s", "opened_at": 100%s, "text": "Looking.", "state": "open"}\n' "$n" "$n" "$n" > "$P/chat-a.$n.json"
    printf '{"id": "r:chat-a:%s", "seq": %s, "ts": 100%s, "from": "chat-a", "to": "user", "kind": "text", "label": "pre-answer", "body": "Looking.", "status": "ok"}\n' "$n" "$n" "$n"
done > "$SALA_STATE_DIR/chat-record/store/chat-a.jsonl"
printf '{"id": "r:chat-a:3", "seq": 3, "ts": 2000, "from": "chat-a", "to": "user", "kind": "text", "label": "answer", "body": "Done.", "status": "ok"}\n' >> "$SALA_STATE_DIR/chat-record/store/chat-a.jsonl"
state() { python3 -c 'import json, sys; r = json.load(open(sys.argv[1])); print(r["state"], r.get("why"), r.get("closed_by"))' "$P/chat-a.$1.json"; }
out=$($S settle r:chat-a:1 r:chat-a:3 2>&1); rc=$?
[ "$rc" = 1 ] && [[ $out == *"not shown in the chat"* ]] && [ "$(state 1)" = "open None None" ] && ok "settle: a reply the chat never showed: refused, the record stays open" || bad "settle not shown: rc=$rc [$out] [$(state 1)]"
printf '2026-12-04T18:00:00+09:00\tchat-a\tr:chat-a:3\tassistant\t%s\tDone.\n' abc123abc123 > "$L"
out=$($S settle r:chat-a:1 r:chat-a:3 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(state 1)" = "closed settled r:chat-a:3" ] && ok "settle: a shown answer closes the record" || bad "settle shown: rc=$rc [$out] [$(state 1)]"
out=$($S remove r:chat-a:2 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(state 2)" = "closed purged_on_request owner" ] && ok "remove: the record is closed as the owner's removal" || bad "remove: rc=$rc [$out] [$(state 2)]"
rm -rf "$SALA_STATE_DIR/chat-record" "$L"

# -- no log ----------------------------------------------------------------------------------------------------------------------------------
out=$($S log --session chat-a 2>&1); rc=$?
[ "$rc" = 0 ] && [ -z "$out" ] && ok "no log yet: nothing printed, exit 0" || bad "no log: rc=$rc [$out]"
$S log --session chat-a --check "anything" >/dev/null 2>&1; rc=$?
[ "$rc" = 1 ] && ok "no log yet: --check says it was not shown (exit 1)" || bad "no log, --check: rc=$rc"

# -- the log ---------------------------------------------------------------------------------------------------------------------------------
{
    printf '2026-12-04T18:00:00+09:00\tchat-a\tmsg-first-one\tassistant\t%s\tThe deck is due at noon.\n' abc123abc123
    printf '2026-12-04T18:30:00+09:00\tchat-a\tmsg-second-two\tuser\t%s\tWhat is due on Friday?\n' def456def456
    printf '2026-12-04T18:31:00+09:00\tchat-b\tmsg-third-three\tassistant\t%s\tAnother chat only.\n' 012345012345
} > "$L"
out=$($S log --session chat-a 2>&1); rc=$?
first=$(sed -n 1p <<< "$out"); second=$(sed -n 2p <<< "$out")
[ "$rc" = 0 ] && [ "$(wc -l <<< "$out")" = 2 ] && [ "$first" = "2026-12-04 18:00:00${tab}assistant${tab}msg-first-one${tab}The deck is due at noon." ] \
    && [[ $second == "2026-12-04 18:30:00${tab}user${tab}"* ]] && ok "log: the session's lines, oldest first, in SALA_TZ" || bad "log: rc=$rc [$out]"
[[ $out != *"Another chat only"* ]] && ok "log: another session's line is not shown" || bad "log shows another session"
out=$(SALA_TZ=Asia/Dubai $S log --session chat-a | sed -n 1p)
[[ $out == "2026-12-04 13:00:00"* ]] && ok "log: another zone shows the same moment in it" || bad "zone: [$out]"
out=$($S log --session chat-a --json); rc=$?
[ "$rc" = 0 ] && python3 -I -c 'import json,sys; d=json.load(sys.stdin); assert [r["kind"] for r in d]==["assistant","user"] and d[0]["time"]=="2026-12-04T18:00:00+09:00" and d[0]["hash"]=="abc123abc123"' <<< "$out" \
    && ok "log --json: one array with time, id, kind, hash and text" || bad "json: rc=$rc [$out]"
out=$($S log --session chat-a --since 2026-12-04T18:15 --until 2026-12-04T19:00); [ "$(wc -l <<< "$out")" = 1 ] && [[ $out == *"What is due"* ]] \
    && ok "log: --since and --until narrow it" || bad "since/until: [$out]"
out=$($S log --session chat-a --since 18:15 2>&1); rc=$?
[ "$rc" = 0 ] && ok "log: --since takes HH:MM" || bad "since HH:MM: rc=$rc [$out]"

# -- check -----------------------------------------------------------------------------------------------------------------------------------
$S log --session chat-a --check "the deck is due at noon." >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: a shown message by its text: exit 0" || bad "check text: rc=$rc"
$S log --session chat-a --check "msg-second-two" >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: by its whole id: exit 0" || bad "check id: rc=$rc"
$S log --session chat-a --check "msg-second" >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: the start of an id is not the id: exit 1" || bad "check id start: rc=$rc"
$S log --session chat-a --check "def456def456" >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: by its whole hash: exit 0" || bad "check hash: rc=$rc"
$S log --session chat-a --check "def456" >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: a piece of a hash is not the hash: exit 1" || bad "check hash piece: rc=$rc"
$S log --session chat-a --check "the deck" >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: a piece of a text is not the message: exit 1" || bad "check piece: rc=$rc"
$S log --session chat-a --check "never shown" >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: a message that was not shown: exit 1" || bad "check none: rc=$rc"
$S log --session chat-a --check "Another chat only." >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: another session's message is not this session's: exit 1" || bad "check other: rc=$rc"
out=$($S log --session chat-a --check "the deck is due at noon." 2>&1); [ "$out" = "check found" ] && ok "check: prints exactly the one line check found" || bad "check printed [$out]"
out=$($S log --session chat-a --check "never shown" 2>&1); [ "$out" = "check not found" ] && ok "check: a message not shown prints exactly the one line check not found" || bad "check none printed [$out]"
$S log --session chat-a --check "the deck is due at noon." --since 2026-12-04T18:15 >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: a message before --since does not count: exit 1" || bad "check since: rc=$rc"
printf '2026-12-04T18:40:00+09:00\tchat-a\tmsg-ok-ok-ok\tuser\t%s\tok then\n' 777777777777 >> "$L"
$S log --session chat-a --check "ok" >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: ok does not match a message that only has ok in it: exit 1" || bad "check ok: rc=$rc"
$S log --session chat-a --check "ok then" >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: ok then matches the message ok then: exit 0" || bad "check ok then: rc=$rc"
printf '2026-12-04T18:41:00+09:00\tchat-a\tmsg-ok-two\tuser\t%s\tok\n' 888888888888 >> "$L"
$S log --session chat-a --check "OK" >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: ok matches a stored ok: exit 0" || bad "check stored ok: rc=$rc"
$S log --check "deck" >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "check: no --session is a wrong call: exit 2" || bad "no session: rc=$rc"
$S log --session chat-a --since "tomorrow" >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "a time that is not one: exit 2" || bad "bad time: rc=$rc"
$S log --session chat-a --bogus >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "an unknown option of log: exit 2" || bad "bogus: rc=$rc"

# -- delivered -------------------------------------------------------------------------------------------------------------------------------
D="$S delivered"
$D >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "delivered: no session and no id: exit 2" || bad "delivered bare: rc=$rc"
$D --session chat-a m-1a2b3c4 >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "delivered: an id of another shape: exit 2" || bad "delivered bad id: rc=$rc"
out=$($D --session chat-a m-1a2b3c4d 2>&1 >/dev/null); rc=$?
[ "$rc" = 2 ] && [[ $out == *"no session 'chat-a'"* && $out == *"usage: sala chat delivered"* ]] && ok "delivered: a session the registry does not know: exit 2, a sentence and the usage" || bad "delivered unknown session: rc=$rc [$out]"
TID=11111111-2222-4333-8444-555555555555
mkdir -p "$HOME/.claude/projects/-proj"
printf '{"schema":1,"sessions":{"s1":{"id":"s1","name":"chat-a","state":"live","transcripts":[{"id":"%s"}]}}}\n' "$TID" > "$SALA_STATE_DIR/sessions.json"
TR=$HOME/.claude/projects/-proj/$TID.jsonl
{
  echo '{"type":"user","uuid":"h","timestamp":"2026-12-07T01:00:00.000Z","isSidechain":false,"origin":{"kind":"human"},"message":{"role":"user","content":"ask the peer"}}'
  echo '{"type":"assistant","uuid":"a1","timestamp":"2026-12-07T01:00:01.000Z","isSidechain":false,"message":{"role":"assistant","model":"m","stop_reason":"tool_use","content":[{"type":"tool_use","id":"toolu_M","name":"mcp__portal__portal_codemode_execute","input":{"code":"async () => codemode.stackshot_message({to: \"p\", text: \"please look\"})"}}]}}'
  echo '{"type":"user","uuid":"r","timestamp":"2026-12-07T01:00:02.000Z","isSidechain":false,"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"toolu_M","content":[{"type":"text","text":"delivered to p\nmessage id m-1a2b3c4d"}]}]}}'
} > "$TR"
out=$($D --session chat-a m-1a2b3c4d m-ffffffff 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = "$(printf 'm-1a2b3c4d waiting\nm-ffffffff unknown')" ] && ok "delivered: sent, no reply yet is waiting; an id never sent is unknown" || bad "delivered waiting: rc=$rc [$out]"
{
  echo '{"type":"user","uuid":"p","timestamp":"2026-12-07T01:00:05.000Z","isSidechain":false,"isMeta":true,"origin":{"kind":"peer"},"message":{"role":"user","content":"[stackshot message] from p · 2026-12-07 10:00 KST · id m-99887766 · re m-1a2b3c4d\nlooked"}}'
  echo '{"type":"assistant","uuid":"a3","timestamp":"2026-12-07T01:00:06.000Z","isSidechain":false,"message":{"role":"assistant","model":"m","stop_reason":"end_turn","content":[{"type":"text","text":"they looked"}]}}'
} >> "$TR"
out=$($D --session chat-a --json m-1a2b3c4d 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = '{"m-1a2b3c4d": {"state": "answered", "reply": "a3", "drawn_at": null}}' ] && ok "delivered: the peer's reply landed and its digest is not drawn: answered, with the reply" || bad "delivered answered: rc=$rc [$out]"
printf '2026-12-09T21:50:03+09:00\tchat-a\ta3\tassistant\t%s\tthey looked\n' 999999999999 >> "$L"
out=$(SALA_TZ=Asia/Dubai $D --session chat-a --json m-1a2b3c4d 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = '{"m-1a2b3c4d": {"state": "drawn", "reply": "a3", "drawn_at": "2026-12-09T16:50:03+04:00"}}' ] && ok "delivered: the reply is in the delivered log: drawn, with its time in SALA_TZ" || bad "delivered drawn: rc=$rc [$out]"
out=$($D --session chat-a m-1a2b3c4d 2>&1)
[ "$out" = "m-1a2b3c4d drawn 2026-12-09T21:50:03+09:00" ] && ok "delivered: the text form is one line" || bad "delivered text: [$out]"

# -- send ------------------------------------------------------------------------------------------------------------------------------------
export SALA_CHAT_SESSION=chat-send SALA_OWNER_NAME=Rowan CLAUDE_CODE_SESSION_ID=11111111-2222-3333-4444-555555555555
unset SALA_CHAT_SEND_CHECK SALA_CHAT_STORE SALA_REG_DIR
mkdir -p "$HOME/.claude/sessions"
printf '{"pid": 1, "name": "chat-send", "sessionId": "%s"}\n' "$CLAUDE_CODE_SESSION_ID" > "$HOME/.claude/sessions/1.json"
COPY=99999999-2222-3333-4444-555555555555   # a run under the chat session's name that sala never registered
printf '{"pid": 2, "name": "chat-send", "sessionId": "%s"}\n' "$COPY" > "$HOME/.claude/sessions/2.json"
printf '{"schema":1,"sessions":{"s2":{"id":"s2","name":"chat-send","state":"live","transcripts":[{"id":"%s"}]}}}\n' "$CLAUDE_CODE_SESSION_ID" > "$SALA_STATE_DIR/sessions.json"
out=$($S send --help 2>&1); rc=$?
[ "$rc" = 0 ] && [[ $out == *"sala chat send --kind"* ]] && ok "send --help prints its usage and exit 0" || bad "send --help: rc=$rc [$out]"
out=$($S send </dev/null 2>&1); rc=$?
[ "$rc" = 2 ] && [[ $out == *"sala chat send --kind"* ]] && ok "send: a wrong call: exit 2 and the usage" || bad "send bare: rc=$rc [$out]"
out=$(echo "Hello." | CLAUDE_CODE_SESSION_ID=$COPY $S send --kind news 2>&1); rc=$?
[ "$rc" = 1 ] && ! grep -rqs "Hello" "$SALA_STATE_DIR/chat-record/store" && ok "send: the chat session's name on an unregistered run: exit 1, nothing stored" || bad "send other session: rc=$rc [$out]"
out=$(echo "Hello." | $S send --kind news 2>&1); rc=$?
[ "$rc" = 0 ] && [[ $out == "sent r:chat-send:1"* ]] && grep -q '"src":"send"' "$SALA_STATE_DIR/chat-record/store/s2.jsonl" && ok "send: the chat session's message is stored" || bad "send: rc=$rc [$out]"

echo "chat: $([ $fail = 0 ] && echo pass || echo FAIL)"
exit $fail
