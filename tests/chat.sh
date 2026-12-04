#!/usr/bin/env bash
# tests/chat.sh — `sala chat log` (lib/chat.sh, lib/chatlog.py; docs/subcommands.md) through bin/salamander, the way a script or a hook calls it. The unit cases
# (every flag, the zone, the match rules) are web/tests/test_chat_rendered.py; here the dispatch, the help and the exit codes. One temporary tree (locked while
# the suite runs, removed at its end); nothing touches the real state folder. No process is killed, no tmux.
#   help    `chat --help`, `chat log --help` print the usage and exit 0; no verb exits 2; an unknown verb or option exits 2 with a sentence on stderr
#   log     a delivered log written by hand (the format of web/src/sala_web/chatrendered.py): the session's lines, oldest first, in SALA_TZ; --json is one
#           array; another session's lines never show; --since and --until narrow them; no log at all prints nothing and exits 0
#   check   exit 0 for a message that was rendered (by its text, the start of its id), 1 for one that was not, a session with no log, and a message of another
#           session; --check is silent; a wrong call exits 2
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
$S log --session chat-a --check "the deck is due at noon" >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: a shown message by its text: exit 0" || bad "check text: rc=$rc"
$S log --session chat-a --check "msg-second" >/dev/null 2>&1; rc=$?; [ "$rc" = 0 ] && ok "check: by the start of its id: exit 0" || bad "check id: rc=$rc"
$S log --session chat-a --check "never shown" >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: a message that was not shown: exit 1" || bad "check none: rc=$rc"
$S log --session chat-a --check "Another chat only." >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: another session's message is not this session's: exit 1" || bad "check other: rc=$rc"
out=$($S log --session chat-a --check "deck" 2>&1); [ -z "$out" ] && ok "check: prints nothing" || bad "check printed [$out]"
$S log --session chat-a --check "deck" --since 2026-12-04T18:15 >/dev/null 2>&1; rc=$?; [ "$rc" = 1 ] && ok "check: a message before --since does not count: exit 1" || bad "check since: rc=$rc"
$S log --check "deck" >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "check: no --session is a wrong call: exit 2" || bad "no session: rc=$rc"
$S log --session chat-a --since "tomorrow" >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "a time that is not one: exit 2" || bad "bad time: rc=$rc"
$S log --session chat-a --bogus >/dev/null 2>&1; rc=$?; [ "$rc" = 2 ] && ok "an unknown option of log: exit 2" || bad "bogus: rc=$rc"

echo "chat: $([ $fail = 0 ] && echo pass || echo FAIL)"
exit $fail
