#!/usr/bin/env bash
# tests/motion.sh — `sala motion` (lib/motion.sh, lib/motion.py; docs/subcommands.md). Everything runs in one temporary tree (locked while the suite
# runs, removed at its end); nothing touches the real state folder, systemd or the board. No process is killed, no tmux.
#   add       a line is stored in <state>/motion/<session>.json (folder 700, file 600) and nothing else is left in the folder but the lock; the same line
#             again changes nothing (not listed twice, and `at` stays the time it was first added); white space is folded to single spaces; an empty line,
#             a line of 121 characters and a ninth open line are refused with a sentence and change nothing; exactly 120 characters and exactly 8 open lines are taken;
#             done lines waiting for the owner take no room from open ones (3 done + 8 open are listed, a ninth open one is refused)
#   done      by exact text and by number; the line stays, marked done (list says so), and the sentence says where it went; a done line is refused
#             again; --link keeps an https, /path or page-anchor address; a bad link is refused (exit 2); an unknown line or number is refused; add of
#             the same text after done starts a new open line and leaves the done one
#   clear     (the chat session, which every section but "elsewhere" is run as) takes the open lines off and leaves each done one with its time and link, saying how many stayed (also when the list holds only done
#             lines, where an open line is still taken); an emptied list says "nothing right now"; --json is an array of {n, text, at}
#   kept      nothing expires a line (the clock injected): a month later it is listed and a write keeps it with its first time
#   session   --for NAME names the session; with none and outside a session the command asks for it (exit 1); a name that is not one is refused;
#             one session's lines are not another's; a file that is not the format reads as no lines
#   parallel  several adds at once under the lock: every one lands, none is lost, the file is always whole JSON
#   elsewhere a session that is not the chat session (another is set, or none): done takes the line off, so eight add and done leave room for a ninth;
#             done lines left from when it was the chat session are taken off by done and by clear; the setting is read from the config file too, the
#             what that file assigns counting over a value the shell had; a link is checked and not kept
#   derived   the chat session's `list` (and --json) also prints the strip's derived rows (asked, ready) after the stored lines, from a fake sala-web on a
#             unix socket: labeled, unnumbered, `done N` unchanged, the motion file untouched; nothing extra for another session, another chat session in the
#             answer, an answer that is not JSON, a 500, a sala-web that never answers (given up on in about 3 s) or no socket, exit 0 in each
#   text      control characters, DEL and U+0080-U+009F among them, are not kept in a line
#   item      add --item stores the board item id on that line only and list --json carries it; the same line again with the same item changes
#             nothing, with another item replaces it (never listed twice); an id that is no id, a missing id and --item on done are refused (exit 2)
#   notify    the item-closed notice (`notify`, `watch --motion`), the board and the inbox stubbed: a completed item's open line tells its session once (each
#             session, one board read per item), marks the line and removes nothing; an open, unknown or absent item sends nothing; a repeat sends nothing; another
#             item on the same line tells again; a refused push marks nothing and is retried; a board that cannot be read sends nothing and says so; --dry-run
#   notify-log the delivered log (chat-rendered.log) wording the notice: no log, a log that began after the line and another session keep the old notice; a message drawn since
#             the line, even an unrelated one, leaves it sent with the old text; none drawn says the answer was not delivered; a strip row is no delivery
#   add-item  `add --item` with the board stubbed: a completed item adds one more line ("that item is already completed"), the line is added, exit 0; an open,
#             unknown or unreadable item and a machine with no client add nothing to the output; a line given a completed item as its new item says so too
#             an open item whose mover is a lead session (-engineer) other than the chat session is refused (exit 2, nothing written, also for the item replaced on a
#             line already listed) unless --asked, which adds it with no warning; no refusal for the chat session as mover, another mover, no mover, an unknown
#             or unreadable item, a completed item, no --item; --asked on those, or with no --item, does nothing, and on done is exit 2
#   stale     the reminder to a session whose open line has stayed open (the clock moved with SALA_MOTION_NOW; a line with no item: 1 hour, again after 2, the knobs
#             SALA_MOTION_STALE_AFTER_NOITEM and _REPEAT_NOITEM, off at 0; a line with an item at 61 minutes none): nothing below SALA_MOTION_STALE_AFTER (3 hours),
#             one message at it, none before SALA_MOTION_STALE_REPEAT (12 hours) has passed and one after; a done line never; a refused push marks nothing and is
#             retried; the knob off, a smaller value, a bad value; --dry-run and --for; an item warning and a reminder both due give only the warning; an
#             unreadable board lets the reminder go; the "nudged" mark survives the CLI's rewrites; the watch tick sends and logs it
#   drop      a line taken off outright with --why (3 to 200 characters, printed, not stored): an open line, a done line waiting for the owner (chat
#             session), by number; no or a bad --why, --link on drop and --why on done refused (exit 2); an unknown line or number exit 1; the other
#             lines keep their order; no temporary file, mode 600, the exclusive lock waited for
#   log       every add, ready, done, drop and clear leaves one line in <state>/motion.log (time, action, session, item, text cut at 120, who), a
#             repeated add none; a drop keeps its reason; past 1 MB the file is moved to motion.log.1
#   usage     the help, a wrong verb, a missing argument (exit 2)
# Usage: bash tests/motion.sh   (exit 0 = pass; a few seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
. "$ROOT/tests/lib.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-motion.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
FAKE_PID=
trap '[ -n "$FAKE_PID" ] && [ "$(readlink "/proc/$FAKE_PID/exe" 2>/dev/null)" = "$(readlink -f "$(command -v python3)")" ] && kill "$FAKE_PID" 2>/dev/null; exec 8<&-; rm -rf "$T"' EXIT
export HOME=$T/home SALA_CONFIG=/dev/null XDG_STATE_HOME=$T/state SALA_STATE_DIR=$T/state/salamander
export SALA_WEB_SOCKET=$T/none.sock   # no sala-web: `list` asks the socket for the derived rows, and no section but "derived" may reach a real one
unset SALA_MOTION_DIR SALA_MOTION_NOW SALA_MOTION_SELF
export SALA_MOTION_ITEM_CMD=   # set and empty: `add --item` reads no board until a section stubs the read
export SALA_CHAT_SESSION=chat-test   # the chat session: its done lines wait for the owner
mkdir -p "$HOME"
S="bash $ROOT/bin/salamander motion"
D=$SALA_STATE_DIR/motion
NOW=1800000000

# -- add -----------------------------------------------------------------------------------------------------------------------------------
export SALA_MOTION_NOW=$NOW
out=$($S add "Slide 4 is being redrawn" --for chat-test 2>"$T/err"); rc=$?
[ "$rc" = 0 ] && has "$out" "added (1 of 8 open)" && ok "add: one line is stored" || bad "add: rc=$rc out=[$out] err=[$(cat "$T/err")]"
[ "$(stat -c %a "$D")" = 700 ] && [ "$(stat -c %a "$D/chat-test.json")" = 600 ] && ok "modes: folder 700, file 600" || bad "modes: $(stat -c %a "$D" "$D/chat-test.json")"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d=={"v":1,"lines":[{"text":"Slide 4 is being redrawn","at":int(sys.argv[2])}]}, d' "$D/chat-test.json" "$NOW" \
    && ok "the file is the documented JSON" || bad "file content: $(cat "$D/chat-test.json")"
ls -A "$D" | grep -v '^\.lock$' | grep -v '^chat-test\.json$' | grep -q . && bad "add left something besides the file and the lock: $(ls -A "$D")" || ok "add leaves no temporary file"
before=$(cat "$D/chat-test.json")
out=$(SALA_MOTION_NOW=$((NOW + 600)) $S add "  Slide 4 is   being redrawn " --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "already listed" && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print(len(json.load(sys.stdin)))')" = 1 ] \
    && ok "the same line again is not listed twice" || bad "duplicate add: rc=$rc [$out]"
[ "$(cat "$D/chat-test.json")" = "$before" ] && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print(json.load(sys.stdin)[0]["at"])')" = "$NOW" ] \
    && ok "the same line again keeps the time it was first added" || bad "re-add moved the time: $(cat "$D/chat-test.json")"
$S clear --for chat-test >/dev/null
$S add "  two   spaces
and a newline  " --for chat-test >/dev/null 2>&1
[ "$($S list --for chat-test)" = "1. two spaces and a newline" ] && ok "white space is folded to single spaces" || bad "fold: [$($S list --for chat-test)]"
$S clear --for chat-test >/dev/null

# refusals change nothing
$S add "x" --for chat-test >/dev/null
before=$(cat "$D/chat-test.json")
$S add "" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && [ -s "$T/err" ] && ok "an empty line is refused (exit 1, a sentence)" || bad "empty: rc=$rc"
long=$(printf 'a%.0s' $(seq 1 121))
$S add "$long" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "121 characters" && ok "121 characters are refused, not cut, and the sentence says how long it was" || bad "121 chars: rc=$rc err=[$(cat "$T/err")]"
[ "$(cat "$D/chat-test.json")" = "$before" ] && ok "a refused line changes nothing" || bad "file changed by a refusal"
exact=$(printf 'b%.0s' $(seq 1 120))
$S add "$exact" --for chat-test >/dev/null 2>&1 && ok "exactly 120 characters are taken" || bad "120 chars refused"
$S clear --for chat-test >/dev/null
for n in 1 2 3 4 5 6 7 8; do $S add "line $n" --for chat-test >/dev/null 2>&1 || bad "add line $n refused"; done
$S add "line 9" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "8 open lines are listed" && has "$(cat "$T/err")" "closing or confirming one makes room" && ! has "$(cat "$T/err")" "done ones included" && ok "a ninth open line is refused with a sentence" || bad "ninth: rc=$rc err=[$(cat "$T/err")]"
[ "$($S list --for chat-test | wc -l)" = 8 ] && ok "eight lines stay eight" || bad "list after a ninth: $($S list --for chat-test | wc -l)"
# done lines waiting for the owner take no room from open ones
$S clear --for chat-test >/dev/null
for n in 1 2 3; do $S add "d$n" --for chat-test >/dev/null 2>&1; $S done "d$n" --for chat-test >/dev/null 2>&1; done
refused=""; for n in 1 2 3 4 5 6 7; do $S add "o$n" --for chat-test >/dev/null 2>&1 || refused="$refused o$n"; done
[ -z "$refused" ] && [ "$($S list --for chat-test | wc -l)" = 10 ] && ok "3 done lines waiting and 7 open lines: every add is accepted" || bad "3 done + 7 open:$refused $($S list --for chat-test)"
$S add "o8" --for chat-test >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && [ "$($S list --for chat-test | wc -l)" = 11 ] && [ "$($S list --for chat-test | sed -n 11p)" = "11. o8" ] && ok "the eighth open line is accepted behind 3 done ones and is listed" || bad "3 done + 8 open: rc=$rc $($S list --for chat-test)"
$S add "o9" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "8 open lines are listed" && has "$(cat "$T/err")" "closing or confirming one makes room" && ! has "$(cat "$T/err")" "done ones included" && [ "$($S list --for chat-test | wc -l)" = 11 ] \
    && ok "8 open lines (3 done ones beside them): a ninth open line is refused with the open-line sentence" || bad "8 open + 3 done: rc=$rc err=[$(cat "$T/err")]"
$S done "o8" --for chat-test >/dev/null 2>&1; $S add "o9" --for chat-test >/dev/null 2>&1 && ok "marking an open line done makes room for another" || bad "room after done"
rm -f "$D/chat-test.json"   # it holds done lines, which no command takes off here

# -- done ----------------------------------------------------------------------------------------------------------------------------------
$S clear --for chat-test >/dev/null
for n in 1 2 3 4; do $S add "line $n" --for chat-test >/dev/null 2>&1; done
out=$($S done 3 --for chat-test 2>&1); has "$out" "done: line 3" && has "$out" "my turn" && [ "$($S list --for chat-test | sed -n 3p)" = "3. line 3  [done, waiting for the owner's confirm or reply]" ] && [ "$($S list --for chat-test | wc -l)" = 4 ] \
    && ok "done N keeps the line, marked done, and the sentence says where it went" || bad "done 3: [$out] [$($S list --for chat-test)]"
$S done "line 1" --for chat-test >/dev/null 2>&1 && [ "$($S list --for chat-test | head -1)" = "1. line 1  [done, waiting for the owner's confirm or reply]" ] && ok "done takes a line by its exact text" || bad "done by text: [$($S list --for chat-test)]"
$S done "line 1" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "already done" && ok "done on a done line is refused (exit 1, a sentence)" || bad "done twice: rc=$rc err=[$(cat "$T/err")]"
$S done "line 9" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && [ -s "$T/err" ] && ok "done on a line that is not there is refused" || bad "done unknown: rc=$rc"
$S done 99 --for chat-test >/dev/null 2>&1; [ $? = 1 ] && ok "done on a number out of range is refused" || bad "done 99"
$S done "line" --for chat-test >/dev/null 2>&1; [ $? = 1 ] && ok "done does not match part of a line" || bad "done partial"
out=$($S done 4 --link https://example.com/r --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; r=json.load(sys.stdin)[3]; print(r["link"], r["done"] is not None)')" = "https://example.com/r True" ] \
    && ok "done --link keeps the address with the line" || bad "done link: rc=$rc [$out]"
$S done 2 --link "javascript:alert" --for chat-test >/dev/null 2>&1; rc=$?
[ "$rc" = 2 ] && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print(json.load(sys.stdin)[1]["done"])')" = None ] && ok "a link that is not https, /path or a page anchor is refused (exit 2, nothing done)" || bad "bad link: rc=$rc"
refused=""
for l in "#nope" "#" "#s=" "#lane=a&b" "//example.com/x" "/\\example.com/x"; do
    $S done 2 --link "$l" --for chat-test >/dev/null 2>"$T/err"; rc=$?
    [ "$rc" = 2 ] && has "$(cat "$T/err")" "#s=SESSION" && has "$(cat "$T/err")" "#sessions" && has "$(cat "$T/err")" "https address" || refused="$refused [$l rc=$rc]"
done
[ -z "$refused" ] && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print(json.load(sys.stdin)[1]["done"])')" = None ] \
    && ok "an anchor that names no view, and another site written as a path, are refused with the forms that are taken (nothing done)" || bad "bad anchors:$refused"
$S done 2 --link "#s=chat-test" --for chat-test >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print(json.load(sys.stdin)[1]["link"])')" = "#s=chat-test" ] \
    && ok "done --link keeps one of the page's own anchors" || bad "anchor link: rc=$rc"
SALA_CHAT_SESSION=warn-test $S add "w1" --for warn-test >/dev/null 2>&1; SALA_CHAT_SESSION=warn-test $S add "w2" --for warn-test >/dev/null 2>&1
out=$(SALA_CHAT_SESSION=warn-test $S done "w1" --for warn-test 2>"$T/err"); rc=$?
[ "$rc" = 0 ] && has "$out" "done: w1" && ! has "$out" "warning" && has "$(cat "$T/err")" "motion: warning: without --link the page links the first chat reply" && has "$(cat "$T/err")" "pass --link" \
    && [ "$(SALA_CHAT_SESSION=warn-test $S list --json --for warn-test | python3 -I -c 'import json,sys; print([x["done"] is not None for x in json.load(sys.stdin) if x["text"]=="w1"])')" = "[True]" ] \
    && ok "chat session: done without --link warns on stderr only, exits 0 and still marks the line done" || bad "no-link warning: rc=$rc out=[$out] err=[$(cat "$T/err")]"
out=$(SALA_CHAT_SESSION=warn-test $S done "w2" --link https://example.com/w --for warn-test 2>"$T/err"); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/err" ] && ok "chat session: done with --link prints no warning" || bad "link no warning: rc=$rc err=[$(cat "$T/err")]"
out=$($S add "line 1" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; r=json.load(sys.stdin); print(len(r), [x["done"] is None for x in r if x["text"]=="line 1"])')" = "5 [False, True]" ] \
    && ok "add after done starts a new open line and leaves the done one" || bad "add after done: rc=$rc [$out]"

# -- ready: an open line whose work is done (no answer written ahead; the owner's tap sends a turn) -----------------------------------------------------------------------------------------------
# the line stays open (not on the done list, still counted), stores "ready" (epoch seconds), a second ready keeps the first time; list --json shows it
cp "$D/chat-test.json" "$T/before-ready.json"; rm -f "$D/chat-test.json"   # the list of the sections around this one is put back at its end
for n in a b c; do $S add "rd $n" --for chat-test >/dev/null 2>&1; done
out=$(SALA_MOTION_NOW=5000000000 $S ready 2 --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "ready: rd b" && [ "$($S list --for chat-test | sed -n 2p)" = "2. rd b  [ready]" ] && ! has "$($S list --for chat-test)" "done" \
    && ok "ready N marks an open line ready and it stays open (not marked done)" || bad "ready 2: rc=$rc [$out] [$($S list --for chat-test)]"
[ "$(python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1]))["lines"]; print(r[1]["ready"], "done" in r[1], "ready" in r[0])' "$D/chat-test.json")" = "5000000000 False False" ] \
    && ok "ready stores epoch seconds on that row only" || bad "ready stored: $(cat "$D/chat-test.json")"
out=$(SALA_MOTION_NOW=5000000999 $S ready "rd b" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "already ready" && [ "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["lines"][1]["ready"])' "$D/chat-test.json")" = 5000000000 ] \
    && ok "ready twice on one line keeps the first time" || bad "ready twice: rc=$rc [$out]"
[ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print([r["ready"] for r in json.load(sys.stdin)])')" = "[None, 5000000000, None]" ] \
    && ok "list --json carries ready on every line (null when there is none)" || bad "list --json ready: $($S list --json --for chat-test)"
$S ready "rd zz" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "no such line" && ok "ready on an unknown line is refused (exit 1)" || bad "ready unknown: rc=$rc [$(cat "$T/err")]"
$S ready 9 --for chat-test >/dev/null 2>&1; [ $? = 1 ] && ok "ready on a number out of range is refused" || bad "ready 9"
$S ready --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "ready with no line is a usage error (exit 2)" || bad "ready no arg"
$S ready "rd a" --link /x --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "ready --link is refused (exit 2)" || bad "ready --link"
$S done "rd c" --for chat-test >/dev/null 2>&1; $S ready "rd c" --for chat-test >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "already done" && ok "ready on a done line is refused" || bad "ready on done: rc=$rc [$(cat "$T/err")]"
$S done "rd b" --for chat-test >/dev/null 2>&1
[ "$($S list --for chat-test | sed -n 2p)" = "2. rd b  [done, waiting for the owner's confirm or reply]" ] && ok "a ready line can then be marked done (the done list takes it)" || bad "ready then done: $($S list --for chat-test)"
# the room: a ready line still counts against the 8 open lines
rm -f "$D/chat-test.json"
for n in 1 2 3 4 5 6 7 8; do $S add "full $n" --for chat-test >/dev/null 2>&1; done
$S ready 1 --for chat-test >/dev/null 2>&1; $S add "full 9" --for chat-test >/dev/null 2>&1; [ $? = 1 ] && ok "a ready line still counts as one of the 8 open lines" || bad "ready counts open"
# the contract the help and the result line give the session: no answer is written ahead, the owner's tap sends a turn, and the final reply of the ready turn is a stub
rm -f "$D/chat-test.json"; $S add "tap a" --for chat-test >/dev/null 2>&1
h=$($S --help 2>&1)
has "$h" "the work is done; no answer is written ahead" && has "$h" '[ready-tap] <time it became ready> ready · <the line>' && has "$h" "and two English sentences" && has "$h" "answer about that line from live reads, not from memory" && has "$h" "with every time relative to now" && ! has "$h" "a short follow-up question" \
    && ok "the help says ready means the work is done, no answer is written ahead, and names the turn the owner's tap sends" || bad "help ready contract"
! has "$h" "so the first final reply after it is the answer" && ! has "$h" "until the owner taps the row, then it shows as a bubble" && ok "the help no longer says the reply after ready is the answer shown on the tap" || bad "help still has the old reveal"
has "$h" "one-line stub" && ok "the help tells the session to write a one-line stub as the final reply of the ready turn" || bad "help stub"
out=$($S ready "tap a" --for chat-test 2>&1)
has "$out" "no answer is written ahead" && has "$out" "sends you a turn and you answer it then" && ! has "$out" "first final reply" && ok "the result line of ready says the tap sends a turn and the session answers then" || bad "ready result line: [$out]"
# not the chat session: no page shows the line, so ready takes it off as done does
rm -f "$D/chat-test.json"
SALA_CHAT_SESSION=other-test $S add "elsewhere r" --for chat-test >/dev/null 2>&1
out=$(SALA_CHAT_SESSION=other-test $S ready "elsewhere r" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "taken off" && ! has "$($S list --for chat-test)" "elsewhere r" && ok "ready in a session that is not the chat session takes the line off, as done does" || bad "ready elsewhere: rc=$rc [$out]"
cp "$T/before-ready.json" "$D/chat-test.json"; rm -f "$T/before-ready.json"

# -- clear, list ---------------------------------------------------------------------------------------------------------------------------
# the list now: line 1 (done), line 2 (done, link), line 3 (done), line 4 (done, link), line 1 (open)
want=$(python3 -I -c 'import json,sys; print(json.dumps([x for x in json.load(open(sys.argv[1]))["lines"] if "done" in x], sort_keys=True))' "$D/chat-test.json")
out=$($S clear --for chat-test 2>&1); rc=$?
got=$(python3 -I -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["lines"], sort_keys=True))' "$D/chat-test.json")
[ "$rc" = 0 ] && [ "$got" = "$want" ] && ok "clear takes the open line off and leaves every done one as it was" || bad "clear with done lines: rc=$rc kept=[$got]"
has "$out" "cleared 1 line for chat-test; 4 done lines kept until the owner confirms or replies" && ok "clear says how many done lines it kept" || bad "clear sentence: [$out]"
for n in 5 6 7 8; do $S add "line $n" --for chat-test >/dev/null 2>&1; done
$S done "line 5" --for chat-test >/dev/null 2>&1; $S done "line 6" --for chat-test >/dev/null 2>&1; $S done "line 7" --for chat-test >/dev/null 2>&1; $S done "line 8" --for chat-test >/dev/null 2>&1
out=$($S clear --for chat-test 2>&1)
$S add "line 9" --for chat-test >/dev/null 2>"$T/err"; rc=$?
has "$out" "cleared 0 lines" && has "$out" "8 done lines kept" && [ "$rc" = 0 ] \
    && ok "8 done lines stay through clear and leave room for an open line" || bad "full of done: [$out] rc=$rc err=[$(cat "$T/err")]"
has "$($S --help 2>&1)" "In the chat session a done line the owner has not acknowledged stays" && ok "the help says clear leaves the chat session's unacknowledged done lines" || bad "help on clear"
rm -f "$D/chat-test.json"   # no command takes a done line off: the file is removed for the checks below
$S add "one" --for chat-test >/dev/null
out=$($S clear --for chat-test 2>&1)
[ "$out" = "motion: cleared 1 line for chat-test" ] && ok "clear of open lines alone says only what it took off" || bad "clear open: [$out]"
[ "$($S list --for chat-test)" = "nothing right now" ] && ok "list on an empty list says nothing right now" || bad "empty list: [$($S list --for chat-test)]"
[ "$($S list --json --for chat-test)" = "[]" ] && ok "list --json on an empty list is []" || bad "empty json"
$S add "one" --for chat-test >/dev/null; $S add "two" --for chat-test >/dev/null
python3 -I -c 'import json,sys; r=json.loads(sys.argv[1]); assert [x["n"] for x in r]==[1,2] and [x["text"] for x in r]==["one","two"] and all(isinstance(x["at"],int) for x in r), r' "$($S list --json --for chat-test)" \
    && ok "list --json is an array of {n, text, at}" || bad "json shape"

# -- kept ------------------------------------------------------------------------------------------------------------------------------------
$S clear --for chat-test >/dev/null
$S add "old line" --for chat-test >/dev/null
later=$((NOW + 30 * 86400))
[ "$(SALA_MOTION_NOW=$later $S list --for chat-test)" = "1. old line" ] && ok "a line a month old is still listed" || bad "expired: [$(SALA_MOTION_NOW=$later $S list --for chat-test)]"
SALA_MOTION_NOW=$later $S add "new line" --for chat-test >/dev/null
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); n=int(sys.argv[2]); assert [(x["text"], x["at"]) for x in d["lines"]]==[("old line", n), ("new line", n + 30 * 86400)], d' "$D/chat-test.json" "$NOW" \
    && ok "a write keeps the old line with its first time" || bad "old line dropped or moved: $(cat "$D/chat-test.json")"
SALA_MOTION_NOW=$later $S done "old line" --for chat-test >/dev/null 2>&1
[ "$(SALA_MOTION_NOW=$later $S list --for chat-test | head -1)" = "1. old line  [done, waiting for the owner's confirm or reply]" ] && ok "done keeps an old line, marked done" || bad "done old: [$($S list --for chat-test)]"

# -- session ---------------------------------------------------------------------------------------------------------------------------------
rm -f "$D/chat-test.json"   # it holds a done line
$S add "mine" --for chat-test >/dev/null; $S add "theirs" --for chat-other >/dev/null
[ "$($S list --for chat-test)" = "1. mine" ] && [ "$($S list --for chat-other)" = "1. theirs" ] && ok "one session's lines are not another's" || bad "sessions mixed"
$S list >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "--for NAME" && ok "outside a session --for is asked for" || bad "no session: rc=$rc err=[$(cat "$T/err")]"
SALA_MOTION_SELF=chat-test $S list | grep -q mine && ok "inside a session the default is that session" || bad "default session"
SALA_MOTION_SELF=chat-test $S list --for chat-other | grep -q theirs && ok "--for wins over the session's own name" || bad "--for precedence"
$S list --for ../x >/dev/null 2>&1; [ $? = 1 ] && ok "a name that is not a session name is refused" || bad "bad name"
$S list --for=chat-test | grep -q mine && ok "--for=NAME is the same as --for NAME" || bad "--for=NAME"
printf 'not json' > "$D/chat-test.json"
[ "$($S list --for chat-test)" = "nothing right now" ] && ok "a file that is not the format reads as no lines" || bad "foreign file"
printf '{"v":1,"lines":[{"text":"ok","at":%s},{"text":5,"at":1},{"text":"no clock"}]}' "$NOW" > "$D/chat-test.json"
[ "$($S list --for chat-test)" = "1. ok" ] && ok "a malformed row is skipped, the rest read" || bad "malformed row: [$($S list --for chat-test)]"

# -- parallel --------------------------------------------------------------------------------------------------------------------------------
$S clear --for chat-par >/dev/null
for n in 1 2 3 4 5 6; do $S add "p$n" --for chat-par >/dev/null 2>&1 & done
wait
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); t=sorted(x["text"] for x in d["lines"]); assert t==["p%d"%i for i in range(1,7)], t' "$D/chat-par.json" \
    && ok "six adds at once all land and the file is whole JSON" || bad "parallel: $(cat "$D/chat-par.json")"

# -- elsewhere: a session whose lines no page shows ----------------------------------------------------------------------------------------
W=work-test
count() { $S list --json --for "$W" | python3 -I -c 'import json,sys; print(len(json.load(sys.stdin)))'; }
for chat in chat-test ""; do
    rm -f "$D/$W.json"; refused=""
    for n in 1 2 3 4 5 6 7 8 9; do
        SALA_CHAT_SESSION=$chat $S add "job $n" --for $W >/dev/null 2>&1 || refused="$refused add$n"
        SALA_CHAT_SESSION=$chat $S done "job $n" --for $W >/dev/null 2>&1 || refused="$refused done$n"
    done
    [ -z "$refused" ] && [ "$(count)" = 0 ] && ok "elsewhere (chat session '$chat'): done takes the line off, nine add and done all go through" || bad "elsewhere '$chat':$refused $(cat "$D/$W.json")"
done
$S add "a" --for $W >/dev/null; $S add "b" --for $W >/dev/null
out=$($S done 1 --link https://example.com/r --for $W 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "motion: done: a" && has "$out" "link is not kept" && [ "$($S list --for $W)" = "1. b" ] && ok "elsewhere: done N with a link takes the line off and says the link is not kept" || bad "elsewhere link: rc=$rc [$out]"
$S done 1 --link "javascript:alert" --for $W >/dev/null 2>&1; [ $? = 2 ] && [ "$(count)" = 1 ] && ok "elsewhere: a bad link is still refused" || bad "elsewhere bad link"
# the board's own host (the web address in SALA_STACKSHOT_WEB) takes only an item or a canvas address (STACK_FORMS); other hosts and paths are as before
stk=https://board.example.invalid
export SALA_STACKSHOT_WEB=$stk
bad_l=""
for l in "$stk/board/items/42" "$stk/board/canvas/17" "$stk/items/43" "$stk/canvas/9/" "https://example.com/board/item/1"; do
    $S add "s" --for $W >/dev/null 2>&1
    $S done "s" --link "$l" --for $W >/dev/null 2>"$T/err"; rc=$?
    [ "$rc" = 0 ] || bad_l="$bad_l [$l rc=$rc]"
done
[ -z "$bad_l" ] && ok "a board item or canvas address (four forms) and another host's any path are taken" || bad "board taken:$bad_l"
bad_l=""
for l in "$stk/board/item/42" "$stk/board/canvas/abc" "$stk/items/" "$stk/board/items/42/../x" "$stk" "$stk/board/items/42?x=1"; do
    $S add "s" --for $W >/dev/null 2>&1
    $S done "s" --link "$l" --for $W >/dev/null 2>"$T/err"; rc=$?
    [ "$rc" = 2 ] && has "$(cat "$T/err")" "/<board>/items/N" && has "$(cat "$T/err")" "/<board>/canvas/N" && has "$(cat "$T/err")" "/items/N" || bad_l="$bad_l [$l rc=$rc]"
done
[ -z "$bad_l" ] && ok "any other path on the board host is refused (exit 2) with the accepted forms named" || bad "board refused:$bad_l"
# no board host set (the setting empty): no address is the board's, so the item-shaped forms are held to nothing and any https address is taken
SALA_STACKSHOT_WEB= $S done "s" --link "$stk/board/item/42" --for $W >/dev/null 2>&1; [ $? = 0 ] && ok "no board host set: an address is not held to the board forms" || bad "no board host set"
$S add "s" --for $W >/dev/null 2>&1
unset SALA_STACKSHOT_WEB
$S done "s" --for $W >/dev/null 2>&1   # the last refused line off again
$S add "c" --for $W >/dev/null; out=$($S done "c" --for $W 2>"$T/err"); rc=$?
[ "$rc" = 0 ] && ! has "$(cat "$T/err")" "warning" && [ "$(count)" = 1 ] && ok "elsewhere: done without --link prints no warning (the line is taken off)" || bad "elsewhere no link: rc=$rc err=[$(cat "$T/err")]"
out=$($S clear --for $W 2>&1)
[ "$out" = "motion: cleared 1 line for $W" ] && [ "$(count)" = 0 ] && ok "elsewhere: clear empties the list" || bad "elsewhere clear: [$out]"
# eight done lines held from when the session was the chat session, two of them of one text
held() {
    rm -f "$D/$W.json"
    for n in 1 2 3 4 5 6 7; do SALA_CHAT_SESSION=$W $S add "old $n" --for $W >/dev/null; SALA_CHAT_SESSION=$W $S done "old $n" --for $W >/dev/null; done
    SALA_CHAT_SESSION=$W $S add "old 7" --for $W >/dev/null; SALA_CHAT_SESSION=$W $S done "old 7" --for $W >/dev/null
}
held
SALA_CHAT_SESSION=$W $S add "next" --for $W >/dev/null 2>&1; [ $? = 0 ] && [ "$(count)" = 9 ] && ok "as the chat session, eight done lines take no room from an open one" || bad "held setup: $(cat "$D/$W.json")"
[ "$($S list --for $W | head -1)" = "1. old 1  [done, on no page: \`done\`, \`drop\` or \`clear\` takes it off]" ] && ok "elsewhere: list says a held done line is on no page" || bad "held list: [$($S list --for $W | head -1)]"
for n in 2 3 4 5 6 7 8; do $S add "next $n" --for $W >/dev/null 2>&1 || bad "held add next $n refused"; done
$S add "next 9" --for $W >/dev/null 2>"$T/err"; rc=$?
[ "$rc" = 1 ] && has "$(cat "$T/err")" "8 open lines are listed" && has "$(cat "$T/err")" "sala motion done N" && [ "$(count)" = 16 ] \
    && ok "elsewhere: eight open lines behind held done ones refuse a ninth, naming the way out" || bad "held full: rc=$rc err=[$(cat "$T/err")]"
$S done 1 --for $W >/dev/null 2>&1; rc=$?
$S done "old 7" --for $W >/dev/null 2>&1; rc2=$?
$S done "next 8" --for $W >/dev/null 2>&1; rc3=$?
[ "$rc$rc2$rc3" = 000 ] && [ "$(count)" = 13 ] && $S add "next 9" --for $W >/dev/null 2>&1 && ok "elsewhere: done takes a held done line off, by number and by a text two lines hold" || bad "held done: rc=$rc$rc2$rc3 $(cat "$D/$W.json")"
held
out=$($S clear --for $W 2>&1)
[ "$out" = "motion: cleared 8 lines for $W" ] && [ "$(count)" = 0 ] && ok "elsewhere: clear takes held done lines off too" || bad "held clear: [$out]"
# the setting in sala's config file, as sala-web reads it; a changed setting counts at the next command
printf 'export SALA_CHAT_SESSION="%s"   # the chat\n' "$W" > "$T/config"
conf() { env -u SALA_CHAT_SESSION SALA_CONFIG="$T/config" bash "$ROOT/bin/salamander" motion "$@" --for $W; }
conf add "from config" >/dev/null; conf done "from config" >/dev/null 2>&1; conf clear >/dev/null
[ "$(count)" = 1 ] && ok "a chat session set in the config file keeps its done line" || bad "config chat: $(cat "$D/$W.json")"
SALA_CONFIG="$T/config" $S clear --for $W >/dev/null
[ "$(count)" = 1 ] && ok "what the config file assigns counts over a value the shell had" || bad "config over shell: $(cat "$D/$W.json")"
printf 'SALA_CHAT_SESSION=another\n' > "$T/config"
conf clear >/dev/null
[ "$(count)" = 0 ] && ok "after the config file names another session, clear empties the list" || bad "config change: $(cat "$D/$W.json")"

# -- text -----------------------------------------------------------------------------------------------------------------------------------
$S add "$(printf 'a\x7fb\xc2\x9bc\xc2\x85d\x01e')" --for $W >/dev/null 2>&1
[ "$($S list --for $W)" = "1. abc de" ] && ok "control characters, DEL and U+0080-U+009F among them, are not kept" || bad "control characters: $(cat "$D/$W.json")"
printf '{"v":1,"lines":[{"text":"x\\u009by","at":%s}]}' "$NOW" > "$D/chat-test.json"
$S done "xy" --for chat-test >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && python3 -I -c 'import json,sys; assert json.load(open(sys.argv[1]))["lines"][0]["text"]=="xy"' "$D/chat-test.json" \
    && ok "a stored line with such a character is cleaned when it is marked done" || bad "stored control character: rc=$rc $(cat "$D/chat-test.json")"

# -- drop: a line taken off outright, with a reason -------------------------------------------------------------------------------------------
texts() { $S list --json --for "$1" | python3 -I -c 'import json,sys; print("|".join(r["text"] for r in json.load(sys.stdin)))'; }
rm -f "$D/chat-test.json"
for t in alpha bravo charlie delta; do $S add "$t" --for chat-test >/dev/null; done
$S done delta --for chat-test >/dev/null   # a done line waiting for the owner (the chat session keeps it)
out=$($S drop bravo --why "wrong line, the item carries it" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "dropped: bravo" && has "$out" "why: wrong line, the item carries it" && [ "$(texts chat-test)" = "alpha|charlie|delta" ] \
    && ok "drop: an open line goes, the sentence says why, the others keep their order" || bad "drop open: rc=$rc [$out] $(texts chat-test)"
grep -q "wrong line" "$D/chat-test.json" && bad "drop: the reason was stored in the line file" || ok "drop: the reason is not stored in the file"
out=$($S drop delta --why "answer goes to a board item" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "dropped a done line: delta" && [ "$(texts chat-test)" = "alpha|charlie" ] \
    && ok "drop: a done line waiting for the owner goes too, in the chat session" || bad "drop done: rc=$rc [$out] $(texts chat-test)"
$S add "echo" --for chat-test >/dev/null
out=$($S drop 2 --why="by number" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "dropped: charlie" && [ "$(texts chat-test)" = "alpha|echo" ] && ok "drop: by number in list" || bad "drop N: rc=$rc [$out] $(texts chat-test)"
before=$(cat "$D/chat-test.json")
out=$($S drop alpha --for chat-test 2>&1); rc=$?
[ "$rc" = 2 ] && has "$out" "--why" && [ "$(cat "$D/chat-test.json")" = "$before" ] && ok "drop: no --why is refused (exit 2), nothing changes" || bad "drop no why: rc=$rc [$out]"
LONGWHY=$(printf 'x%.0s' $(seq 201))
for w in "ab" "$LONGWHY" "   "; do
    $S drop alpha --why "$w" --for chat-test >/dev/null 2>&1; rc=$?
    [ "$rc" = 2 ] && [ "$(cat "$D/chat-test.json")" = "$before" ] && ok "drop: a reason of ${#w} characters is refused" || bad "drop why ${#w} chars: rc=$rc"
done
out=$($S drop echo --why "abc" --for chat-test 2>&1) && ok "drop: a 3-character reason is taken" || bad "drop 3-char why: [$out]"
$S add "echo" --for chat-test >/dev/null
$S drop echo --why "${LONGWHY%x}" --for chat-test >/dev/null 2>&1 && ok "drop: a 200-character reason is taken" || bad "drop 200-char why"
before=$(cat "$D/chat-test.json")
out=$($S drop nothing-here --why "no such line" --for chat-test 2>&1); rc=$?
[ "$rc" = 1 ] && has "$out" "no such line for chat-test: nothing-here" && [ "$(cat "$D/chat-test.json")" = "$before" ] && ok "drop: an unknown line is one sentence, exit 1, nothing changes" || bad "drop unknown: rc=$rc [$out]"
out=$($S drop 9 --why "no such number" --for chat-test 2>&1); rc=$?
[ "$rc" = 1 ] && has "$out" "no such line" && ok "drop: an unknown number is refused (exit 1)" || bad "drop unknown N: rc=$rc [$out]"
$S drop alpha --why "xyz" --for chat-test --link https://example.com >/dev/null 2>&1; [ $? = 2 ] && ok "--link on drop: exit 2" || bad "--link on drop"
$S done alpha --why "not for done" --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "--why on done: exit 2" || bad "--why on done"
ls -A "$D" | grep -v '^\.lock$' | grep -v '\.json$' | grep -q . && bad "drop left a temporary file: $(ls -A "$D")" || ok "drop leaves no temporary file"
[ "$(stat -c %a "$D/chat-test.json")" = 600 ] && ok "drop: the file keeps mode 600" || bad "drop mode"
# the lock: a held exclusive lock holds drop back until it is released, and the write still lands whole
rm -f "$D/chat-test.json"; $S add "keep" --for chat-test >/dev/null; $S add "lose" --for chat-test >/dev/null
( flock -x 9; sleep 2 ) 9>"$D/.lock" &
sleep 0.5
start=$SECONDS; $S drop lose --why "lock check" --for chat-test >/dev/null 2>&1; rc=$?
wait
[ "$rc" = 0 ] && [ $((SECONDS - start)) -ge 1 ] && [ "$(texts chat-test)" = "keep" ] && python3 -I -c 'import json,sys; json.load(open(sys.argv[1]))' "$D/chat-test.json" \
    && ok "drop: waits for the exclusive lock, then writes whole JSON" || bad "drop lock: rc=$rc after $((SECONDS - start))s"
# duplicate text (a done line and a new open line of the same text): drop takes the open row, the one done would pick
rm -f "$D/chat-test.json"; $S add dup --for chat-test >/dev/null 2>&1; $S done dup --for chat-test >/dev/null 2>&1; $S add dup --for chat-test >/dev/null 2>&1; $S add other --for chat-test >/dev/null 2>&1
$S drop dup --why "same row check" --for chat-test >/dev/null 2>&1; rest_=$($S list --for chat-test | sed 's/^\([0-9]*\)\. /\1:/; s/  \[done.*/ done/' | tr '\n' '|')
[ "$rest_" = "1:dup done|2:other|" ] && ok "drop: with duplicate text the open row goes and the done row stays, as done would pick" || bad "drop duplicate: left [$rest_]"
# control characters and a newline in --why: one output line, no ESC
rm -f "$D/chat-test.json"; $S add "ctl" --for chat-test >/dev/null 2>&1
out=$($S drop ctl --why $'bad\x1b[31m reason\nsecond line\x07' --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(printf '%s\n' "$out" | grep -c 'why:')" = 1 ] && ! printf '%s' "$out" | grep -q $'\x1b' && ! printf '%s' "$out" | grep -q $'\x07' \
    && ok "drop: control characters and a newline in --why leave one why line and no ESC" || bad "drop ctl why: rc=$rc [$out]"
# another session (no page shows its lines): drop works there too
rm -f "$D/$W.json"; $S add "p" --for $W >/dev/null; $S add "q" --for $W >/dev/null
$S drop p --why "other session" --for $W >/dev/null 2>&1 && [ "$(texts $W)" = "q" ] && ok "drop: another session's line goes too" || bad "drop elsewhere"

# -- usage -----------------------------------------------------------------------------------------------------------------------------------
out=$($S --help 2>&1); rc=$?; [ "$rc" = 0 ] && has "$out" "sala motion add" && ok "--help prints the usage" || bad "help: rc=$rc"
$S >/dev/null 2>&1; [ $? = 2 ] && ok "no verb: exit 2" || bad "no verb"
$S frobnicate >/dev/null 2>&1; [ $? = 2 ] && ok "an unknown verb: exit 2" || bad "unknown verb"
$S add --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "add with no line: exit 2" || bad "add no arg"
$S clear extra --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "clear with an argument: exit 2" || bad "clear arg"
$S add "x" --json --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "--json on add: exit 2" || bad "--json on add"
$S notify --why x --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "--why on notify: exit 2" || bad "--why on notify"

# -- item: the board item a line belongs to --------------------------------------------------------------------------------------------------
rm -f "$D/chat-test.json"   # a done line left by the sections above would shift the numbers
$S add "Report on the first move" --item "demo#12" --for chat-test >/dev/null 2>&1; rc=$?
$S add "A line with no item" --for chat-test >/dev/null 2>&1
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["lines"]; assert d[0]["item"]=="demo#12" and "item" not in d[1], d' "$D/chat-test.json" \
    && [ "$rc" = 0 ] && ok "item: --item is stored on its line and on no other" || bad "item stored: rc=$rc $(cat "$D/chat-test.json")"
[ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["item"], d[1]["item"])')" = "demo#12 None" ] \
    && ok "item: list --json carries it" || bad "item in list --json"
out=$($S add "Report on the first move" --item "demo#12" --for chat-test 2>&1); has "$out" "nothing changed" && ok "item: the same line with the same item changes nothing" || bad "item re-add: [$out]"
out=$($S add "Report on the first move" --item "demo#13" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "its item is now demo#13" && [ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(len(d), d[0]["item"])')" = "2 demo#13" ] \
    && ok "item: the same line with another item replaces the item and is not listed twice" || bad "item replace: rc=$rc [$out]"
$S add "Bad item" --item "no good" --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "item: an id with a space is refused (exit 2)" || bad "bad item"
$S add "Bad item" --item --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "item: --item with no id is refused (exit 2)" || bad "item no arg"
$S done 1 --item "demo#1" --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "item: --item on done is refused (exit 2)" || bad "item on done"

# -- notify: the item-closed notice -----------------------------------------------------------------------------------------------------------
# The board and the inbox are two stubs: the item read answers from a file per item (its status, `down` for a board that cannot be read), the push logs
# the session and the text and exits with the code in $T/tell-rc.
mkdir -p "$T/items" "$T/movers"
cat > "$T/item-stub.sh" <<'STUB'
#!/usr/bin/env bash
id=$1; echo "$id" >> "$T/reads.log"
f="$T/items/${id//#/_}"
[ -f "$f" ] || { echo "[404] no item $id"; exit 1; }
c=$(cat "$f")
case $c in
    down) echo "[0] URLError: connection refused"; exit 1 ;;
    garbage) echo "not json" ;;
    *) mv=; [ -f "$T/movers/${id//#/_}" ] && mv=$(cat "$T/movers/${id//#/_}")
       printf '{"id":"x","shown":"%s","record":{"subject":"s","status":"%s","metadata":{"mover":"%s"}}}\n' "$id" "$c" "$mv" ;;
esac
STUB
cat > "$T/tell-stub.sh" <<'STUB'
#!/usr/bin/env bash
printf '%s\t%s\n' "$1" "$(cat)" >> "$T/told.log"
exit "$(cat "$T/tell-rc" 2>/dev/null || echo 0)"
STUB
export T
export SALA_MOTION_ITEM_CMD="bash $T/item-stub.sh" SALA_MOTION_TELL_CMD="bash $T/tell-stub.sh"
N="$S notify"
told() { [ -f "$T/told.log" ] && wc -l < "$T/told.log" || echo 0; }
rm -rf "$D"; : > "$T/reads.log"; echo 0 > "$T/tell-rc"
$S add "Report A" --item "demo#1" --for chat-test >/dev/null
$S add "Report B" --item "demo#2" --for chat-test >/dev/null
$S add "Report C no item" --for chat-test >/dev/null
$S add "Report D unknown" --item "demo#4" --for chat-test >/dev/null
$S add "Report E elsewhere" --item "demo#1" --for other-session >/dev/null
: > "$T/reads.log"   # the adds above read their items too (the notice below); the count here is the pass's own
echo completed > "$T/items/demo_1"; echo open > "$T/items/demo_2"
out=$($N 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(told)" = 2 ] && grep -q "^chat-test	.*line 1 (Report A) is still open although its item demo#1 is closed, so an answer was probably missed.*mark the line done now with .salamander motion done 1.*give the answer in the chat now" "$T/told.log" \
    && grep -q "^other-session	.*demo#1" "$T/told.log" && ok "notify: each open line whose item is completed gets one notice, in its own session" || bad "notify: rc=$rc told=$(told) [$out] $(cat "$T/told.log" 2>/dev/null)"
! grep -q "demo#2\|Report C\|demo#4" "$T/told.log" && ok "notify: an open item, a line with no item and an unknown item send nothing" || bad "notify: told too much: $(cat "$T/told.log")"
has "$out" "demo#4 is not known to the board" && ok "notify: an unknown item is one log line" || bad "unknown item line: [$out]"
[ "$(sort "$T/reads.log" | uniq -d | wc -l)" = 0 ] && ok "notify: one board read per item, though two sessions name it" || bad "reads: $(cat "$T/reads.log")"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["lines"]; assert d[0]["told"]=="demo#1" and "done" not in d[0] and "told" not in d[1] and d[0]["text"]=="Report A", d' "$D/chat-test.json" \
    && ok "notify: the line is marked told, stays open and is not marked done" || bad "mark: $(cat "$D/chat-test.json")"
before=$(told); out=$($N 2>&1)
[ "$(told)" = "$before" ] && ok "notify: a repeat pass sends nothing" || bad "repeat sent again: $(cat "$T/told.log")"
[ "$($S list --json --for chat-test | python3 -I -c 'import json,sys; print(len(json.load(sys.stdin)))')" = 4 ] && ok "notify: no line was removed" || bad "lines removed"
echo completed > "$T/items/demo_2"; $N >/dev/null 2>&1
[ "$(told)" = $((before + 1)) ] && ok "notify: another line whose item completes later is told then" || bad "later item: $(cat "$T/told.log")"
$S add "Report A" --item "demo#9" --for chat-test >/dev/null; echo completed > "$T/items/demo_9"; before=$(told); $N >/dev/null 2>&1
[ "$(told)" = $((before + 1)) ] && ok "notify: the same line given another item is told again, once" || bad "new item: $(cat "$T/told.log")"
# done lines (the chat session keeps them) and the web writer's rewrite keep the mark
$S done "Report B" --for chat-test >/dev/null; before=$(told); $N >/dev/null 2>&1
[ "$(told)" = "$before" ] && ok "notify: a line marked done is not told" || bad "done line told"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["lines"]; assert d[0]["told"]=="demo#9" and "done" in d[1], d' "$D/chat-test.json" \
    && ok "notify: a later write of the file keeps the mark" || bad "mark lost: $(cat "$D/chat-test.json")"

# a push that is refused marks nothing and is tried again; a dry run sends and writes nothing
rm -rf "$D"; : > "$T/told.log"; echo 3 > "$T/tell-rc"
$S add "Report F" --item "demo#1" --for chat-test >/dev/null
out=$($N 2>&1)
[ "$(told)" = 1 ] && has "$out" "paused for a relaunch" && ! grep -q '"told"' "$D/chat-test.json" && ok "notify: a push that is not delivered marks nothing and says why" || bad "refused push: [$out] $(cat "$D/chat-test.json")"
echo 0 > "$T/tell-rc"; before=$(told); out=$($N --dry-run 2>&1)
[ "$(told)" = "$before" ] && has "$out" "would tell chat-test" && ! grep -q '"told"' "$D/chat-test.json" && ok "notify --dry-run: says what it would send, sends and writes nothing" || bad "dry run: [$out]"
$N >/dev/null 2>&1
[ "$(told)" = $((before + 1)) ] && grep -q '"told": "demo#1"' "$D/chat-test.json" && ok "notify: the refused push is delivered at the next pass and marked" || bad "retry: $(cat "$D/chat-test.json")"

# the board cannot be read: nothing sent, one log line, never a guess
rm -rf "$D"; : > "$T/told.log"
$S add "Report G" --item "demo#1" --for chat-test >/dev/null; echo down > "$T/items/demo_1"
out=$($N 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(told)" = 0 ] && has "$out" "the board cannot be read" && ! grep -q '"told"' "$D/chat-test.json" && ok "notify: a board that cannot be read sends nothing and says so" || bad "board down: rc=$rc [$out]"
echo garbage > "$T/items/demo_1"; out=$($N 2>&1)
[ "$(told)" = 0 ] && has "$out" "the board cannot be read" && ok "notify: an answer that is not the item's record sends nothing" || bad "garbage answer: [$out]"
out=$(SALA_MOTION_ITEM_CMD= $N 2>&1)
[ "$(told)" = 0 ] && has "$out" "no stackshot client" && ok "notify: no client on the machine sends nothing and says so" || bad "no client: [$out]"
# --for limits the pass, usage errors
echo completed > "$T/items/demo_1"; $S add "Report H" --item "demo#1" --for another >/dev/null
$N --for another >/dev/null 2>&1
grep -q "^another	" "$T/told.log" && ! grep -q "^chat-test	" "$T/told.log" && ok "notify --for NAME: only that session's lines" || bad "--for: $(cat "$T/told.log")"
$N extra >/dev/null 2>&1; [ $? = 2 ] && ok "notify with an argument: exit 2" || bad "notify arg"
$S list --dry-run --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "--dry-run on list: exit 2" || bad "dry-run on list"
# nothing to do starts no read: no lines with an item
rm -rf "$D"; : > "$T/reads.log"; $S add "Plain" --for chat-test >/dev/null; $N >/dev/null 2>&1
[ ! -s "$T/reads.log" ] && ok "notify: no line with an item reads nothing" || bad "needless read"
# the delivered log (<state>/chat-rendered.log) decides what a delivery is: with data for the line, the notice is still sent (a drawn message is no proof the answer
# was delivered) with its old text, and none drawn means it says so; with no log, a log that began after the line or another session, the notice is as it was
rl() { python3 -I -c 'import datetime,sys; print(datetime.datetime.fromtimestamp(int(sys.argv[1]) + int(sys.argv[2])).astimezone().isoformat(timespec="seconds"))' "${SALA_MOTION_NOW:-$(date +%s)}" "$1"; }   # the suite's clock (SALA_MOTION_NOW) plus seconds
R=$SALA_STATE_DIR/chat-rendered.log
rm -rf "$D" "$R"; : > "$T/told.log"; echo completed > "$T/items/demo_1"
$S add "Report R" --item "demo#1" --for chat-test >/dev/null; : > "$T/told.log"
$N >/dev/null 2>&1
[ "$(told)" = 1 ] && grep -q "probably missed" "$T/told.log" && ok "notify: no delivered log, the notice is the old one" || bad "no log: $(cat "$T/told.log")"
rm -rf "$D"; : > "$T/told.log"; $S add "Report R" --item "demo#1" --for chat-test >/dev/null
printf '%s\tchat-test\tu-old\tassistant\t0123456789ab\tearlier\n' "$(rl -3600)" > "$R"   # the log began before the line; nothing since it
$N >/dev/null 2>&1
[ "$(told)" = 1 ] && grep -q "was not delivered" "$T/told.log" && ok "notify: the log speaks and shows nothing drawn since the line, the notice says it was not delivered" || bad "none drawn: $(cat "$T/told.log")"
rm -rf "$D"; : > "$T/told.log"; $S add "Report R" --item "demo#1" --for chat-test >/dev/null
printf '%s\tchat-test\tu-new\tassistant\t0123456789ab\tlater\n' "$(rl 60)" >> "$R"
out=$($N --dry-run 2>&1)
$N >/dev/null 2>&1
[ "$(told)" = 1 ] && has "$out" "would tell chat-test" && ! has "$out" "would not tell" && grep -q "probably missed" "$T/told.log" && ! grep -q "was not delivered" "$T/told.log" && ok "notify: an unrelated message drawn since the line does not hold the notice back, and it does not claim the answer was not delivered" || bad "drawn: [$out] $(cat "$T/told.log")"
printf '%s\tchat-test\tu-old\tassistant\t0123456789ab\tearlier\n%s\tchat-test\tr1\trow\t0123456789ab\tonly a row\n' "$(rl -3600)" "$(rl 90)" > "$R"
$N >/dev/null 2>&1
[ "$(told)" = 1 ] && ok "notify: a row of the strip is no delivery" || bad "row counted: $(cat "$T/told.log")"
rm -rf "$D"; : > "$T/told.log"; $S add "Report R" --item "demo#1" --for chat-test >/dev/null
rm -f "$R"; printf '%s\tchat-test\tu-new\tassistant\t0123456789ab\tlater\n' "$(rl 600)" > "$R"   # the log began after the line: it cannot speak for it
$N >/dev/null 2>&1
[ "$(told)" = 1 ] && grep -q "probably missed" "$T/told.log" && ok "notify: a line from before the log began keeps the old notice" || bad "before log: $(cat "$T/told.log")"
rm -rf "$D"; : > "$T/told.log"; $S add "Report R" --item "demo#1" --for other-session >/dev/null
printf '%s\tchat-test\tu-x\tassistant\t0123456789ab\tx\n' "$(rl -3600)" > "$R"
$N >/dev/null 2>&1
[ "$(told)" = 1 ] && grep -q "^other-session	.*probably missed" "$T/told.log" && ok "notify: a session that is not the chat session has no log, the old notice" || bad "other session: $(cat "$T/told.log")"
rm -f "$R"
# add --item: one more line when the board says the item is already completed; the line is added all the same, exit 0; nothing extra for an open, unknown or
# unreadable item or a machine with no client, and never a refusal
rm -rf "$D"; : > "$T/reads.log"
echo completed > "$T/items/demo_20"; echo open > "$T/items/demo_21"; echo down > "$T/items/demo_23"; echo garbage > "$T/items/demo_24"
out=$($S add "Report done item" --item "demo#20" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added (1 of 8 open)" && has "$out" "that item is already completed" && [ "$(printf '%s\n' "$out" | wc -l)" = 2 ] \
    && python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["lines"]; assert d[0]["item"]=="demo#20", d' "$D/chat-test.json" \
    && ok "add --item: a completed item says so in one more line, exit 0, and the line is added with its item" || bad "completed notice: rc=$rc [$out]"
[ "$(cat "$T/reads.log")" = "demo#20" ] && ok "add --item: one board read of that item" || bad "reads: $(cat "$T/reads.log")"
for st in 21 22 23 24; do   # open, unknown (no file: the board's 404), board down, an answer that is not a record
    out=$($S add "Report item $st" --item "demo#$st" --for chat-test 2>&1); rc=$?
    [ "$rc" = 0 ] && has "$out" "added" && ! has "$out" "completed" && [ "$(printf '%s\n' "$out" | wc -l)" = 1 ] \
        && ok "add --item: item demo#$st says nothing extra and the line is added" || bad "item demo#$st: rc=$rc [$out]"
done
out=$(SALA_MOTION_ITEM_CMD= $S add "Report no client" --item "demo#20" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && ! has "$out" "completed" && ok "add --item: no board client on the machine says nothing and adds" || bad "no client: rc=$rc [$out]"
$S add "Report moved item" --item "demo#26" --for chat-test >/dev/null 2>&1; echo completed > "$T/items/demo_25"
out=$($S add "Report moved item" --item "demo#25" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "its item is now demo#25" && has "$out" "that item is already completed" && ok "add --item: a line given a completed item as its new item says so too" || bad "replace: rc=$rc [$out]"
: > "$T/reads.log"; $S add "No item at all" --for chat-test >/dev/null 2>&1
[ ! -s "$T/reads.log" ] && ok "add without --item reads no board" || bad "needless read on add: $(cat "$T/reads.log")"
# add --item: REFUSED (exit 2, nothing written) when the open item's mover is a lead session (a name ending in -engineer) other than the chat session, unless --asked
rm -rf "$D"
echo open > "$T/items/demo_30"; echo demo-engineer > "$T/movers/demo_30"
echo open > "$T/items/demo_31"; echo demo-worker > "$T/movers/demo_31"
echo open > "$T/items/demo_32"; echo demo-engineer > "$T/movers/demo_32"
echo open > "$T/items/demo_33"
echo down > "$T/items/demo_34"; echo demo-engineer > "$T/movers/demo_34"
echo completed > "$T/items/demo_35"; echo demo-engineer > "$T/movers/demo_35"
$S add "Plain line" --for chat-test >/dev/null; before=$(cat "$D/chat-test.json")
out=$($S add "Lead line" --item "demo#30" --for chat-test 2>"$T/err"); rc=$?
[ "$rc" = 2 ] && [ -z "$out" ] && has "$(cat "$T/err")" "refused: item demo#30 is a build item moved by a lead session" && has "$(cat "$T/err")" "Pass --asked only if the owner asked you for this answer in his last message and it comes within about an hour" \
    && has "$(cat "$T/err")" "drop --item or the line, and keep the job on the item" && [ "$(cat "$D/chat-test.json")" = "$before" ] \
    && ok "add --item: an open item moved by a lead session is refused (exit 2, the rule and both ways out on stderr), the lines file is unchanged" || bad "lead refusal: rc=$rc out=[$out] err=[$(cat "$T/err")]"
out=$($S add "Lead line" --item "demo#30" --asked --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added (2 of 8 open)" && [ "$(printf '%s\n' "$out" | wc -l)" = 1 ] && ! has "$out" "refused" && ! has "$out" "only for an answer" && $S list --json --for chat-test | grep -q '"item": "demo#30"' \
    && ok "add --item --asked: the line is added with its item and no warning" || bad "lead --asked: rc=$rc [$out]"
# an already listed line given a lead's item: refused too, and the old item stays
$S add "Listed line" --item "demo#33" --for chat-test >/dev/null; before=$(cat "$D/chat-test.json")
out=$($S add "Listed line" --item "demo#30" --for chat-test 2>"$T/err"); rc=$?
[ "$rc" = 2 ] && [ -z "$out" ] && has "$(cat "$T/err")" "refused" && [ "$(cat "$D/chat-test.json")" = "$before" ] && ok "add --item: the item replaced on an already listed line is refused likewise and nothing changes" || bad "replace refusal: rc=$rc [$out] [$(cat "$T/err")]"
out=$($S add "Listed line" --item "demo#30" --asked --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "its item is now demo#30" && ! has "$out" "refused" && ok "add --item --asked: the item is replaced on an already listed line" || bad "replace --asked: rc=$rc [$out]"
rm -rf "$D"
out=$(SALA_CHAT_SESSION=demo-engineer $S add "Own line" --item "demo#32" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && ! has "$out" "refused" && ok "add --item: the chat session itself as the mover is not refused" || bad "chat session mover: rc=$rc [$out]"
for st in 31 33 34; do   # a mover that is no lead, a record naming no mover, a board that cannot be read
    out=$($S add "Quiet line $st" --item "demo#$st" --for chat-test 2>&1); rc=$?
    [ "$rc" = 0 ] && has "$out" "added" && ! has "$out" "refused" && [ "$(printf '%s\n' "$out" | wc -l)" = 1 ] \
        && ok "add --item: item demo#$st is not refused and the line is added" || bad "quiet item demo#$st: rc=$rc [$out]"
done
out=$($S add "Unknown mover item" --item "demo#36" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && ok "add --item: an item the board does not know is not refused" || bad "unknown: rc=$rc [$out]"
out=$($S add "Closed lead item" --item "demo#35" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "already completed" && has "$out" "added" && ! has "$out" "refused" && ok "add --item: a completed item is added with the completed notice only" || bad "completed lead: rc=$rc [$out]"
rm -rf "$D"
out=$($S add "No item here" --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && ok "add without --item is not refused" || bad "no item: rc=$rc [$out]"
out=$($S add "Asked, no item" --asked --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && ok "add --asked with no --item is accepted and does nothing" || bad "asked no item: rc=$rc [$out]"
out=$($S add "Asked, worker" --item "demo#31" --asked --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && ok "add --asked with a mover that is no lead is accepted and does nothing" || bad "asked worker: rc=$rc [$out]"
$S done "x" --asked --for chat-test >/dev/null 2>&1; [ $? = 2 ] && ok "--asked on done: exit 2" || bad "asked on done"
# a bare number given to --item is the board's item of that number: it is read, refused and stored as board#N
BN=board   # the id prefix is built from a variable so the file holds no literal board id
rm -rf "$D"
echo open > "$T/items/board_51"; echo demo-engineer > "$T/movers/board_51"
echo open > "$T/items/board_52"; echo demo-worker > "$T/movers/board_52"
$S add "Plain line" --for chat-test >/dev/null; before=$(cat "$D/chat-test.json")
out=$($S add "Bare lead line" --item 51 --for chat-test 2>"$T/err"); rc=$?
[ "$rc" = 2 ] && [ -z "$out" ] && has "$(cat "$T/err")" "refused: item $BN#51 is a build item moved by a lead session" && [ "$(cat "$D/chat-test.json")" = "$before" ] \
    && ok "add --item 51: a bare number on an open lead-moved item is refused (exit 2) and nothing is written" || bad "bare lead refusal: rc=$rc out=[$out] err=[$(cat "$T/err")]"
out=$($S add "Bare lead line" --item 51 --asked --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && $S list --json --for chat-test | grep -q '"item": "'"$BN"'#51"' && ! $S list --json --for chat-test | grep -q '"item": "51"' \
    && ok "add --item 51 --asked: the line is added and stored as $BN#51" || bad "bare lead --asked: rc=$rc [$out]"
out=$($S add "Bare worker line" --item 52 --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "added" && ! has "$out" "refused" && $S list --json --for chat-test | grep -q '"item": "'"$BN"'#52"' \
    && ok "add --item 52: a bare number on a non-lead item is added and stored as $BN#52" || bad "bare worker: rc=$rc [$out]"
out=$($S add "Form line" --item "$BN#51" --for chat-test 2>"$T/err"); rc=$?; out2=$($S add "Form line" --item 51 --for chat-test 2>"$T/err2"); rc2=$?
[ "$rc" = 2 ] && [ "$rc2" = 2 ] && [ "$out" = "$out2" ] && [ "$(cat "$T/err")" = "$(cat "$T/err2")" ] \
    && ok "add --item: a bare number and $BN#N give the same answer" || bad "bare vs $BN#: rc=$rc/$rc2 [$out] [$out2]"
out=$($S add "Seven digits" --item 1234567 --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && $S list --json --for chat-test | grep -q '"item": "1234567"' && ok "add --item: seven digits is not read as a board number" || bad "seven digits: rc=$rc [$out]"
# the watch tick (`sala watch --motion`, the same call the 2-minute tick makes): its lines go to the watch log; off with SALA_MOTION_NOTIFY=off; at most one pass
# per SALA_MOTION_NOTIFY_EVERY seconds
export SALA_LOG_DIR=$T/log; mkdir -p "$SALA_LOG_DIR"
rm -rf "$D"; : > "$T/told.log"; echo completed > "$T/items/demo_1"; echo 0 > "$T/tell-rc"
$S add "Report W" --item "demo#1" --for chat-test >/dev/null
SALA_MOTION_NOTIFY=off bash "$ROOT/bin/salamander" watch --motion >/dev/null 2>&1
[ "$(told)" = 0 ] && ok "watch tick: SALA_MOTION_NOTIFY=off sends nothing" || bad "off switch"
bash "$ROOT/bin/salamander" watch --motion >/dev/null 2>&1
[ "$(told)" = 1 ] && grep -q "motion notify: told chat-test" "$SALA_LOG_DIR/salamander-watch.log" && ok "watch tick: the notice is sent and the line is in the watch log" || bad "tick: told=$(told) $(cat "$SALA_LOG_DIR/salamander-watch.log" 2>/dev/null)"
$S add "Report X" --item "demo#1" --for chat-test >/dev/null
bash "$ROOT/bin/salamander" watch --motion >/dev/null 2>&1
[ "$(told)" = 2 ] && ok "watch --motion ignores the interval" || bad "--motion told=$(told)"

# -- stale: the reminder to a session whose line has stayed open -------------------------------------------------------------------------------
# Same two stubs; the clock is moved with SALA_MOTION_NOW. The lines here name an open item (demo#40), so the threshold is 3 hours, the repeat 12 hours;
# lines with no item (1 hour, 2 hours) come after this part.
export SALA_MOTION_NOW=$NOW
unset SALA_MOTION_STALE_AFTER SALA_MOTION_STALE_REPEAT
rm -rf "$D"; : > "$T/told.log"; echo 0 > "$T/tell-rc"; rm -f "$T/items/"* "$T/movers/"*; echo open > "$T/items/demo_40"
$S add "Look into X" --item "demo#40" --for chat-test >/dev/null
at() { SALA_MOTION_NOW=$((NOW + $1)) $N "${@:2}" 2>&1; }
nudged() { python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["lines"][int(sys.argv[2])].get("nudged"))' "$D/chat-test.json" "${1:-0}"; }
out=$(at 10799)
[ "$(told)" = 0 ] && [ "$(nudged)" = None ] && ok "stale: below the threshold nothing is sent and nothing marked" || bad "below threshold: told=$(told) [$out]"
out=$(at 10800)
[ "$(told)" = 1 ] && grep -q '^chat-test	\[sala motion\] Your "On it" line 1 (Look into X) has been open for 3 hours\..*mark it done now with .salamander motion done 1.*answer now with what you have or the new state, then mark it done' "$T/told.log" \
    && [ "$(nudged)" = $((NOW + 10800)) ] && ok "stale: at the threshold exactly one message, with the line, the hours and the two cases, and the time is remembered" || bad "at threshold: told=$(told) [$out] $(cat "$T/told.log")"
at 20000 >/dev/null; at $((10800 + 43199)) >/dev/null
[ "$(told)" = 1 ] && [ "$(nudged)" = $((NOW + 10800)) ] && ok "stale: not again before the repeat time" || bad "repeat too early: told=$(told)"
out=$(at $((10800 + 43200)))
[ "$(told)" = 2 ] && [ "$(nudged)" = $((NOW + 10800 + 43200)) ] && tail -1 "$T/told.log" | grep -q "open for 15 hours" && ok "stale: again after the repeat time, with the hours then" || bad "repeat: told=$(told) [$out]"
$S add "Done soon" --item "demo#40" --for chat-test >/dev/null; $S done "Done soon" --for chat-test >/dev/null
before=$(told); at $((NOW + 999999)) >/dev/null
tail -n +$((before + 1)) "$T/told.log" | grep -q "Done soon" && bad "a done line was reminded" || ok "stale: a done line is never reminded"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["lines"]; assert d[0]["text"]=="Look into X" and "done" not in d[0] and "nudged" in d[0] and "done" in d[1], d' "$D/chat-test.json" \
    && ok "stale: nothing was removed and no line was marked done" || bad "stale marks: $(cat "$D/chat-test.json")"
# a ready line is open but is neither reminded as stale nor told its item closed (the answer is waiting on the page)
rm -rf "$D"; : > "$T/told.log"; echo completed > "$T/items/demo_1"
$S add "Ready one" --item "demo#40" --for chat-test >/dev/null; $S add "Ready two" --item "demo#1" --for chat-test >/dev/null
$S ready "Ready one" --for chat-test >/dev/null; $S ready "Ready two" --for chat-test >/dev/null
at 999999 >/dev/null
[ "$(told)" = 0 ] && ok "stale: a ready line gets neither the reminder nor the item-closed notice" || bad "ready notify: told=$(told)"
# a push that is refused marks nothing and is tried again at the next pass (the same exit codes as the item notice)
rm -rf "$D"; : > "$T/told.log"; $S add "Look into Y" --item "demo#40" --for chat-test >/dev/null
for rc in 2 3 4; do
    echo $rc > "$T/tell-rc"; out=$(at 20000)
    [ "$(nudged)" = None ] && ok "stale: a push refused with exit $rc marks nothing" || bad "refused $rc: nudged=$(nudged) [$out]"
done
has "$out" "not reminded" && ok "stale: a refused push is one log line" || bad "refused line: [$out]"
echo 0 > "$T/tell-rc"; before=$(told); at 20001 >/dev/null
[ "$(told)" = $((before + 1)) ] && [ "$(nudged)" = $((NOW + 20001)) ] && ok "stale: the refused reminder is delivered and marked at the next pass" || bad "stale retry: told=$(told) nudged=$(nudged)"
# the knob: off and 0 send nothing, a smaller number moves the threshold, a bad value is the default
rm -rf "$D"; : > "$T/told.log"; $S add "Look into Z" --item "demo#40" --for chat-test >/dev/null
for v in off 0 no; do SALA_MOTION_STALE_AFTER=$v at 999999 >/dev/null; done
[ "$(told)" = 0 ] && [ "$(nudged)" = None ] && ok "stale: SALA_MOTION_STALE_AFTER off, no and 0 send nothing" || bad "knob off: told=$(told)"
SALA_MOTION_STALE_AFTER=600 at 599 >/dev/null; [ "$(told)" = 0 ] && SALA_MOTION_STALE_AFTER=600 at 600 >/dev/null; [ "$(told)" = 1 ] && ok "stale: SALA_MOTION_STALE_AFTER moves the threshold" || bad "knob value: told=$(told)"
SALA_MOTION_STALE_AFTER=600 SALA_MOTION_STALE_REPEAT=100 at 700 >/dev/null; [ "$(told)" = 2 ] && ok "stale: SALA_MOTION_STALE_REPEAT moves the repeat time" || bad "repeat knob: told=$(told)"
rm -rf "$D"; : > "$T/told.log"; $S add "Look into W" --item "demo#40" --for chat-test >/dev/null
SALA_MOTION_STALE_AFTER=soon at 10800 >/dev/null; [ "$(told)" = 1 ] && ok "stale: a value that is no number is the default" || bad "bad knob: told=$(told)"
# --dry-run says what it would send and writes nothing; --for limits the pass
rm -rf "$D"; : > "$T/told.log"; $S add "Look into V" --item "demo#40" --for chat-test >/dev/null; $S add "Look into U" --item "demo#40" --for other-session >/dev/null
before=$(cat "$D/chat-test.json"); out=$(at 20000 --dry-run)
[ "$(told)" = 0 ] && [ "$(cat "$D/chat-test.json")" = "$before" ] && has "$out" "would remind chat-test: line 1 (Look into V) has been open for 5 hours" && ok "stale: --dry-run says what it would send and sends and writes nothing" || bad "stale dry run: told=$(told) [$out]"
at 20000 --for other-session >/dev/null
grep -q "^other-session	" "$T/told.log" && ! grep -q "^chat-test	" "$T/told.log" && ok "stale: --for NAME limits the pass" || bad "stale --for: $(cat "$T/told.log")"
# an item warning and a reminder both due: one message, the warning, which starts the reminder's repeat clock (nudged); the next pass sends nothing; the reminder comes after the repeat time
rm -rf "$D"; : > "$T/told.log"; echo completed > "$T/items/demo_1"
$S add "Look into T" --item "demo#1" --for chat-test >/dev/null
out=$(at 20000)
[ "$(told)" = 1 ] && grep -q "still open although its item demo#1 is closed" "$T/told.log" && ! grep -q "has been open for" "$T/told.log" && [ "$(nudged)" = $((NOW + 20000)) ] \
    && ok "stale: with the item warning due, the pass sends only the warning" || bad "both due: told=$(told) [$out] $(cat "$T/told.log")"
at 20001 >/dev/null; at $((20000 + 43199)) >/dev/null
[ "$(told)" = 1 ] && ok "stale: the pass after the warning sends nothing, and nothing before the repeat time" || bad "after warning: told=$(told)"
at $((20000 + 43200)) >/dev/null
[ "$(told)" = 2 ] && tail -1 "$T/told.log" | grep -q "has been open for 17 hours" && ok "stale: the reminder comes after the repeat time counted from the warning" || bad "reminder after warning: told=$(told)"
# a board that cannot be read does not stop the reminder
rm -rf "$D"; : > "$T/told.log"; echo down > "$T/items/demo_1"
$S add "Look into S" --item "demo#1" --for chat-test >/dev/null
out=$(at 20000)
[ "$(told)" = 1 ] && has "$out" "the board cannot be read" && grep -q "has been open for" "$T/told.log" && ok "stale: an unreadable board still lets the reminder go" || bad "board down: told=$(told) [$out]"
# the field survives a rewrite by the CLI (add, done of another line) and is read from a stored file
$S add "Look into R" --item "demo#40" --for chat-test >/dev/null; $S done "Look into R" --for chat-test >/dev/null
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["lines"]; assert d[0]["nudged"]==int(sys.argv[2]), d' "$D/chat-test.json" $((NOW + 20000)) \
    && ok "stale: the mark survives the CLI's rewrites" || bad "nudged lost: $(cat "$D/chat-test.json")"
# a line with NO item: the reminder comes after SALA_MOTION_STALE_AFTER_NOITEM (1 hour) and again after SALA_MOTION_STALE_REPEAT_NOITEM (2 hours); a line with an item is not reminded at 61 minutes
rm -rf "$D"; : > "$T/told.log"; unset SALA_MOTION_STALE_AFTER_NOITEM SALA_MOTION_STALE_REPEAT_NOITEM
$S add "Quick topic" --for chat-test >/dev/null; $S add "Item topic" --item "demo#40" --for chat-test >/dev/null
at 3599 >/dev/null
[ "$(told)" = 0 ] && ok "no-item: nothing below one hour" || bad "no-item early: told=$(told)"
out=$(at 3660)
[ "$(told)" = 1 ] && grep -q '^chat-test	\[sala motion\] Your "On it" line 1 (Quick topic) has been open for 61 minutes\. A line with no board item is for an answer within the hour: answer now and mark it done with `salamander motion done 1`; if it is a job that takes longer, take the line off with `salamander motion drop 1 --why "<reason>"` and keep the job on its board item\. .*sent again after 2 hours' "$T/told.log" \
    && ! grep -q "Item topic" "$T/told.log" && [ "$(nudged 0)" = $((NOW + 3660)) ] && [ "$(nudged 1)" = None ] \
    && ok "no-item: a line open 61 minutes gets one reminder (minutes, the done and drop ways out), the line with an item none" || bad "no-item at 61 min: told=$(told) [$out] $(cat "$T/told.log")"
qt() { grep -c "Quick topic" "$T/told.log"; }   # the no-item line's reminders (the line with an item has its own clock, 3 hours)
at 3700 >/dev/null; at $((3660 + 7199)) >/dev/null
[ "$(qt)" = 1 ] && ok "no-item: not again before two more hours" || bad "no-item repeat early: told=$(told)"
at $((3660 + 7200)) >/dev/null
[ "$(qt)" = 2 ] && grep "Quick topic" "$T/told.log" | tail -1 | grep -q "open for 3 hours" && ok "no-item: again after two more hours, in hours" || bad "no-item repeat: told=$(told) $(tail -1 "$T/told.log")"
rm -rf "$D"; : > "$T/told.log"; $S add "Quick topic" --for chat-test >/dev/null
for v in off 0; do SALA_MOTION_STALE_AFTER_NOITEM=$v at 99999 >/dev/null; done
[ "$(told)" = 0 ] && [ "$(nudged)" = None ] && ok "no-item: SALA_MOTION_STALE_AFTER_NOITEM off and 0 send nothing" || bad "no-item off: told=$(told)"
SALA_MOTION_STALE_AFTER_NOITEM=600 at 600 >/dev/null; [ "$(told)" = 1 ] && has "$(tail -1 "$T/told.log")" "open for 10 minutes" && ok "no-item: SALA_MOTION_STALE_AFTER_NOITEM moves the threshold" || bad "no-item knob: told=$(told)"
SALA_MOTION_STALE_AFTER_NOITEM=600 SALA_MOTION_STALE_REPEAT_NOITEM=100 at 700 >/dev/null; [ "$(told)" = 2 ] && ok "no-item: SALA_MOTION_STALE_REPEAT_NOITEM moves the repeat time" || bad "no-item repeat knob: told=$(told)"
rm -rf "$D"; : > "$T/told.log"; $S add "Item topic" --item "demo#40" --for chat-test >/dev/null
SALA_MOTION_STALE_AFTER_NOITEM=0 at 10800 >/dev/null
[ "$(told)" = 1 ] && ok "no-item: the knob off leaves the line-with-item reminder alone" || bad "item reminder with noitem off: told=$(told)"
# a session with nothing to read: no motion file, nothing happens
rm -rf "$D"; : > "$T/told.log"; $N >/dev/null 2>&1; [ "$(told)" = 0 ] && ok "stale: no folder, no message" || bad "no folder"
# the watch tick runs the same pass
rm -rf "$D" "$T/log"; mkdir -p "$SALA_LOG_DIR"; : > "$T/told.log"; echo completed > "$T/items/demo_1"
$S add "Look into Q" --item "demo#40" --for chat-test >/dev/null
SALA_MOTION_NOW=$((NOW + 20000)) bash "$ROOT/bin/salamander" watch --motion >/dev/null 2>&1
[ "$(told)" = 1 ] && grep -q "motion notify: reminded chat-test" "$SALA_LOG_DIR/salamander-watch.log" && ok "stale: the watch tick sends the reminder and logs it" || bad "tick: told=$(told) $(cat "$SALA_LOG_DIR/salamander-watch.log" 2>/dev/null)"
# -- notify with more than one board: each item is read on its own board, a board that does not answer is said and the others still read --------------
# A boards file lists `pier` (this machine's own board is named by SALA_WEB_HOME_BOARD). The stub client tells the boards apart by what the pass puts in its
# environment (the address and the token of the board an item is on) and logs only a word and the item id, never either.
mkdir -p "$T/items-home" "$T/items-pier"
printf 'tok-pier-test\n' > "$T/pier.token"; chmod 600 "$T/pier.token"
printf '[boards.pier]\nurl = "http://pier.invalid"\ntoken_file = "%s/pier.token"\n' "$T" > "$T/boards.toml"
cat > "$T/item-multi.sh" <<'STUB'
#!/usr/bin/env bash
id=$1; who=home
if [ "${STACKSHOT_URL:-}" = http://pier.invalid ]; then
    who=pier
    [ "${STACKSHOT_CLIENT_PASS:-}" = tok-pier-test ] || { echo "[401] refused"; exit 1; }
fi
echo "$who $id" >> "$T/multi-reads.log"
f="$T/items-$who/${id//#/_}"
[ -f "$f" ] || { echo "[404] no item $id"; exit 1; }
c=$(cat "$f")
[ "$c" = down ] && { echo "[0] URLError: connection refused"; exit 1; }
printf '{"id":"x","shown":"%s","record":{"subject":"s","status":"%s","metadata":{"mover":""}}}\n' "$id" "$c"
STUB
export SALA_WEB_BOARDS=$T/boards.toml SALA_WEB_HOME_BOARD=main SALA_MOTION_ITEM_CMD="bash $T/item-multi.sh"
echo completed > "$T/items-home/board_7"; echo completed > "$T/items-pier/pier_3"
multi_lines() { rm -rf "$D"; : > "$T/told.log"; $S add "Home line" --item 7 --for chat-test >/dev/null; $S add "Pier line" --item "pier#3" --for chat-test >/dev/null; : > "$T/multi-reads.log"; }
secretless() { ! has "$1" "tok-pier-test" && ! has "$1" "pier.invalid" && ! grep -q "tok-pier-test\|pier.invalid" "$T/told.log"; }
multi_lines
out=$($N 2>&1)
[ "$(told)" = 2 ] && grep -q "line 1 (Home line) is still open although its item main#7 is closed" "$T/told.log" && grep -q "line 2 (Pier line) is still open although its item pier#3 is closed" "$T/told.log" \
    && [ "$(sort "$T/multi-reads.log" | tr '\n' ,)" = "$(printf 'home %s#7,pier pier#3,' board)" ] && secretless "$out" \
    && ok "boards: each item is read on its own board and the notice names it (never a bare number)" || bad "boards: told=$(told) reads=[$(cat "$T/multi-reads.log")] [$out] $(cat "$T/told.log")"
multi_lines; echo down > "$T/items-pier/pier_3"
out=$($N 2>&1)
[ "$(told)" = 1 ] && grep -q "Home line" "$T/told.log" && has "$out" "the board cannot be read (pier: not reached, no answer" && ! grep -q '"told"[^}]*pier#3' "$D/chat-test.json" && secretless "$out" \
    && ok "boards: a board that does not answer is said as no answer and the other board's item is still told" || bad "boards, one silent: told=$(told) [$out]"
echo completed > "$T/items-pier/pier_3"; printf 'tok-other\n' > "$T/pier.token"
multi_lines
out=$($N 2>&1)
[ "$(told)" = 1 ] && grep -q "Home line" "$T/told.log" && has "$out" "pier: not reached, refused sign-in" && secretless "$out" \
    && ok "boards: a board that refuses the token is said as refused sign-in, the other still read" || bad "boards, one refusing: told=$(told) [$out]"
rm -f "$T/pier.token"
multi_lines; : > "$T/multi-reads.log"
out=$($N 2>&1)
[ "$(told)" = 1 ] && has "$out" "pier: not reached, no token file" && ! grep -q "^pier" "$T/multi-reads.log" && secretless "$out" \
    && ok "boards: a missing token file is said as no token file and that board is not asked" || bad "boards, no token file: told=$(told) [$out]"
printf 'tok-pier-test\n' > "$T/pier.token"; chmod 600 "$T/pier.token"
rm -rf "$D"; : > "$T/told.log"; $S add "Ghost line" --item "ghost#s4" --for chat-test >/dev/null
out=$($N 2>&1)
[ "$(told)" = 0 ] && has "$out" "ghost#s4 is on a board this machine does not list" && ok "boards: an item of a board the file does not list sends nothing and says so" || bad "boards, unlisted: [$out]"
unset SALA_WEB_BOARDS SALA_WEB_HOME_BOARD
export SALA_MOTION_ITEM_CMD="bash $T/item-stub.sh"
export SALA_MOTION_NOW=$NOW
unset SALA_MOTION_ITEM_CMD SALA_MOTION_TELL_CMD

# -- derived: the rows the strip works out and never stores, in `list` of the chat session ------------------------------------------------------
# A fake sala-web on a unix socket (a python process of this section, stopped by its PID) answers GET /api/chat with the file named; `slow` never answers.
cat > "$T/fakeweb.py" <<'PYEOF'
import os, socket, sys, time
sock, body, mode = sys.argv[1], sys.argv[2], sys.argv[3]
s = socket.socket(socket.AF_UNIX)
s.bind(sock)
s.listen(8)
open(sock + ".up", "w").close()
while True:
    c, _ = s.accept()
    try:
        c.recv(65536)
        if mode == "slow":
            time.sleep(8)
        else:
            data = open(body, "rb").read()
            c.sendall(b"HTTP/1.0 " + (b"500 Err" if mode == "err" else b"200 OK") + b"\r\nContent-Type: application/json\r\n\r\n" + data)
    except OSError:
        pass
    finally:
        c.close()
PYEOF
fake_start() {   # <body file> <mode>: serves $T/web.sock
    fake_stop; rm -f "$T/web.sock" "$T/web.sock.up"
    python3 -I "$T/fakeweb.py" "$T/web.sock" "$1" "$2" & FAKE_PID=$!
    for _ in $(seq 100); do [ -e "$T/web.sock.up" ] && break; sleep 0.1; done
}
fake_stop() {
    [ -n "$FAKE_PID" ] && [ "$(readlink "/proc/$FAKE_PID/exe" 2>/dev/null)" = "$(readlink -f "$(command -v python3)")" ] && { kill "$FAKE_PID" 2>/dev/null; wait "$FAKE_PID" 2>/dev/null; }
    FAKE_PID=
}
cat > "$T/web.json" <<'JEOF'
{"session": "chat-test", "mine": [], "motion": [
 {"text": "stored one", "at": 1799999000},
 {"text": "Which plan did you pick?", "at": 1799999900, "derived": "asked", "id": "u-1"},
 {"text": "The report is done", "at": 1799999950, "ready": 1799999950, "derived": "ready", "id": "u-2"}]}
JEOF
sed 's/"chat-test"/"other-chat"/' "$T/web.json" > "$T/web-other.json"
echo '<html>not json' > "$T/web-junk.json"
W=$SALA_WEB_SOCKET; export SALA_WEB_SOCKET=$T/web.sock
$S clear --for chat-test >/dev/null; $S add "stored one" --for chat-test >/dev/null
fake_start "$T/web.json" ok
before=$(cat "$D/chat-test.json")
out=$($S list --for chat-test 2>&1); rc=$?
want='1. stored one
derived asked: Which plan did you pick? (not stored; answer it in the chat)
derived ready: The report is done (not stored; mark it with `sala motion ready` or `done` on that reply, or the owner taps it and you answer then)'
[ "$rc" = 0 ] && [ "$out" = "$want" ] && ok "derived: the chat session's list prints the derived rows after the stored lines, labeled, with no number" || bad "derived text: rc=$rc [$out]"
js=$($S list --json --for chat-test 2>&1)
python3 -I -c 'import json,sys
a=json.loads(sys.argv[1]); assert len(a)==3, a
assert a[0]["n"]==1 and a[0]["text"]=="stored one" and "derived" not in a[0], a[0]
assert a[1]["derived"]=="asked" and a[1]["id"]=="u-1" and "n" not in a[1], a[1]
assert a[2]["derived"]=="ready" and a[2]["ready"]==1799999950 and "jump" not in a[2], a[2]' "$js" \
    && ok "derived: --json carries the derived rows as sala-web gives them, told apart by the derived key" || bad "derived json: [$js]"
[ "$(cat "$D/chat-test.json")" = "$before" ] && ok "derived: the motion file is not written" || bad "derived: the file changed: $(cat "$D/chat-test.json")"
out=$($S done 1 --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "stored one" && ok "derived: done N still indexes the stored lines" || bad "derived done 1: rc=$rc [$out]"
$S drop 1 --why "test cleanup" --for chat-test >/dev/null
out=$($S list --for chat-test 2>&1)
[ "$(printf '%s\n' "$out" | head -1)" = "derived asked: Which plan did you pick? (not stored; answer it in the chat)" ] && ! has "$out" "nothing right now" \
    && ok "derived: with no stored line the derived rows are listed and \"nothing right now\" is not said" || bad "derived empty list: [$out]"
out=$($S list --for someone-else 2>&1)
[ "$out" = "nothing right now" ] && ok "derived: another session's list is unchanged" || bad "derived other session: [$out]"
out=$(SALA_CHAT_SESSION=someone-else $S list --for chat-test 2>&1)
[ "$out" = "nothing right now" ] && ok "derived: a session that is not the chat session gets none" || bad "derived not chat: [$out]"
fake_start "$T/web-other.json" ok
out=$($S list --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = "nothing right now" ] && ok "derived: an answer for another chat session adds nothing" || bad "derived session differs: rc=$rc [$out]"
fake_start "$T/web-junk.json" ok
out=$($S list --json --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = "[]" ] && ok "derived: an answer that is not JSON adds nothing" || bad "derived junk: rc=$rc [$out]"
fake_start "$T/web.json" err
out=$($S list --json --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = "[]" ] && ok "derived: a refused read (500) adds nothing" || bad "derived 500: rc=$rc [$out]"
cat > "$T/web-sur.json" <<'JEOF'
{"session": "chat-test", "motion": [
 {"text": "bad \ud800 half", "at": 1799999900, "derived": "asked", "id": "u-1"},
 {"text": "left\u202eright\u200f\u2066x", "at": 1799999910, "derived": "asked", "id": "u-3"},
 {"text": "kept row", "at": 1799999950, "derived": "ready", "id": "u-2"}]}
JEOF
fake_start "$T/web-sur.json" ok
out=$($S list --for chat-test 2>"$T/err"); rc=$?
want='derived asked: leftrightx (not stored; answer it in the chat)
derived ready: kept row (not stored; mark it with `sala motion ready` or `done` on that reply, or the owner taps it and you answer then)'
[ "$rc" = 0 ] && [ "$out" = "$want" ] && ! has "$(cat "$T/err")" Traceback && ok "derived: a lone surrogate row is dropped, direction controls are stripped, the other rows print, exit 0" || bad "derived surrogate text: rc=$rc [$out] [$(cat "$T/err")]"
out=$($S list --json --for chat-test 2>"$T/err"); rc=$?
python3 -I -c 'import json,sys
a=json.loads(sys.argv[1]); assert [r["id"] for r in a]==["u-3","u-2"], a' "$out" && [ "$rc" = 0 ] && ! has "$(cat "$T/err")" Traceback \
    && ok "derived: --json drops the lone surrogate row, keeps the others, exit 0" || bad "derived surrogate json: rc=$rc [$out] [$(cat "$T/err")]"
fake_start "$T/web.json" slow
t0=$(date +%s)
out=$($S list --for chat-test 2>&1); rc=$?
t1=$(date +%s)
[ "$rc" = 0 ] && [ "$out" = "nothing right now" ] && [ $((t1 - t0)) -le 5 ] && ok "derived: a sala-web that does not answer is given up on after about 3 seconds" || bad "derived slow: rc=$rc [$out] took $((t1 - t0))s"
fake_stop
out=$($S list --for chat-test 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = "nothing right now" ] && ok "derived: no socket at all adds nothing" || bad "derived no socket: rc=$rc [$out]"
export SALA_WEB_SOCKET=$W

# -- log ------------------------------------------------------------------------------------------------------------------------------------
# every action leaves one line in <state>/motion.log (time, action, session, item, text cut at 120, who); the session's file keeps only what is open
rm -rf "$D" "$SALA_STATE_DIR/motion.log"
L=$SALA_STATE_DIR/motion.log
export SALA_MOTION_NOW=$NOW SALA_MOTION_SELF=session-a
$S add "first line" --item demo#7 --for session-b >/dev/null 2>&1
$S add "second line" --for session-b >/dev/null 2>&1
$S add "third line" --for session-b >/dev/null 2>&1
$S add "fourth line" --for session-b >/dev/null 2>&1
$S ready "first line" --for session-b >/dev/null 2>&1
$S done "second line" --for session-b >/dev/null 2>&1
$S drop "third line" --why "no longer needed" --for session-b >/dev/null 2>&1
$S clear --for session-b >/dev/null 2>&1
$S add "kept line" --for session-b >/dev/null 2>&1
$S add "kept line" --for session-b >/dev/null 2>&1   # already listed: no second event
n=$(wc -l < "$L")
[ "$n" = 9 ] && ok "log: nine actions, nine lines (a repeated add adds none)" || bad "log: $n lines: $(cat "$L")"
cut -f2,3,4,6 "$L" | sed -n '1p;5p;6p;7p;8p' | tr '\n' '|' | grep -qx $'add\tsession-b\tdemo#7\tsession-a|ready\tsession-b\tdemo#7\tsession-a|done\tsession-b\t-\tsession-a|drop\tsession-b\t-\tsession-a|clear\tsession-b\t-\tsession-a|' \
    && ok "log: action, session, item and who are in their columns" || bad "log columns: $(cat -A "$L")"
[ "$(cut -f5 "$L" | sed -n '7p;8p')" = "third line (why: no longer needed)
fourth line" ] && ok "log: a drop keeps its reason and a clear the texts it took off" || bad "log text: $(cut -f5 "$L")"
[ "$(cut -f1 "$L" | head -1 | grep -cE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}[+-][0-9]{2}:[0-9]{2}$')" = 1 ] && ok "log: time is date -Is" || bad "log time: $(head -1 "$L")"
[ "$(stat -c %a "$D")" = 700 ] && [ ! -e "$D/motion.log" ] && ok "log: it sits beside the motion folder, not in it" || bad "log place"
rm -f "$L"; unset SALA_MOTION_SELF
$S add "$(printf 'x%.0s' $(seq 1 120))" --for session-b >/dev/null 2>&1
[ "$(cut -f5 "$L" | awk '{print length($0)}')" = 120 ] && [ "$(cut -f6 "$L")" = "-" ] && ok "log: the text is cut at 120 characters and a caller with no session is -" || bad "log cut: $(cat "$L")"
$S clear --for session-b >/dev/null 2>&1
# one MB x 2: a log past 1 MB is moved to motion.log.1 and a new one starts
rm -f "$L" "$L.1"; head -c 1048577 /dev/zero | tr '\0' 'a' > "$L"
$S add "after the cap" --for session-b >/dev/null 2>&1
[ -s "$L.1" ] && [ "$(wc -l < "$L")" = 1 ] && [ "$(stat -c %s "$L.1")" -gt 1048576 ] && ok "log: past 1 MB the file is rotated to motion.log.1" || bad "log rotate: $(ls -l "$SALA_STATE_DIR")"
$S clear --for session-b >/dev/null 2>&1; rm -f "$L" "$L.1"
# private, one line per cleared text, injection, a reason capped, a log that cannot be written
export SALA_MOTION_SELF=session-a
$S add "$(printf 'p%.0s' $(seq 1 120))" --for session-b >/dev/null 2>&1
$S add "$(printf 'q%.0s' $(seq 1 120))" --for session-b >/dev/null 2>&1
$S add "$(printf 'r%.0s' $(seq 1 120))" --for session-b >/dev/null 2>&1
rm -f "$L"
$S clear --for session-b >/dev/null 2>&1
[ "$(wc -l < "$L")" = 3 ] && [ "$(cut -f5 "$L" | awk '{print length($0)}' | sort -u)" = 120 ] && [ "$(cut -f2 "$L" | sort -u)" = clear ] \
    && ok "log: a clear of three 120-character lines leaves three lines, each whole" || bad "log clear: $(cat "$L")"
[ "$(stat -c %a "$L")" = 600 ] && ok "log: motion.log is mode 600" || bad "log mode: $(stat -c %a "$L")"
python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import motion
motion.clear_events(sys.argv[2], "session-b", ["t%d" % i for i in range(25)])' "$ROOT/lib" "$D" 2>/dev/null
[ "$(tail -n 21 "$L" | wc -l)" = 21 ] && [ "$(tail -1 "$L" | cut -f5)" = "… +5 more" ] && [ "$(tail -2 "$L" | head -1 | cut -f5)" = t19 ] && ok "log: a clear of 25 lines leaves 20 and one '… +5 more'" || bad "log clear cap: $(tail -3 "$L")"
rm -f "$L"
$S add $'one\n2026-01-01T00:00:00+00:00\tdone\tx\tforged' --for session-b >/dev/null 2>&1
$S drop 1 --why $'two words\nforged\tcolumn' --for session-b >/dev/null 2>&1
[ "$(wc -l < "$L")" = 2 ] && [ "$(awk -F'\t' '{print NF}' "$L" | sort -u)" = 6 ] && ok "log: a newline or tab in the text or the reason makes no second line or column" || bad "log injection: $(cat -A "$L")"
rm -f "$L"
# an escape code (ESC[31m), a C1 control (U+009B) and a NUL-free bell in the text, the reason or the session name: one line, six columns, no ESC byte, the owner's words kept
$S add $'red\x1b[31m text\xc2\x9b\x07 end' --for session-b >/dev/null 2>&1
$S drop 1 --why $'why\x1b[0m here' --for session-b >/dev/null 2>&1
python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import motion
motion.event(sys.argv[2], "drop", "sess\x1b[31mion\x9b", "t", item="i\x1b[1m")' "$ROOT/lib" "$D" 2>/dev/null
[ "$(wc -l < "$L")" = 3 ] && [ "$(awk -F'\t' '{print NF}' "$L" | sort -u)" = 6 ] && ! grep -q "$(printf '\033')" "$L" && ! grep -q "$(printf '\007')" "$L" \
    && [ "$(tail -1 "$L" | cut -f3,4)" = "$(printf 'sess [31mion\ti [1m')" ] && ok "log: an escape code or C1 control character in the text, reason, session or item is folded to a space (one line, six columns, no ESC)" || bad "log control chars: $(cat -A "$L")"
rm -f "$L"
$S add "cap test" --for session-b >/dev/null 2>&1
$S drop 1 --why "$(printf 'w%.0s' $(seq 1 200))" --for session-b >/dev/null 2>&1
[ "$(tail -1 "$L" | cut -f5)" = "cap test (why: $(printf 'w%.0s' $(seq 1 200)))" ] && ok "log: a 200-character reason is kept whole" || bad "log reason: $(tail -1 "$L")"
python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import motion
motion.event(sys.argv[2], "drop", "session-b", "x", None, "y" * 500)' "$ROOT/lib" "$D"
[ "$(tail -1 "$L" | cut -f5 | awk '{print length($0)}')" = $((1 + 7 + 200 + 1)) ] && ok "log: a longer reason is cut at 200" || bad "log reason cap: $(tail -1 "$L" | cut -f5 | awk '{print length($0)}')"
rm -f "$L"; mkdir "$L"
out=$($S add "unwritable log" --for session-b 2>"$T/err"); rc=$?
[ "$rc" = 0 ] && [ ! -s "$T/err" ] && has "$out" "added" && ok "log: a log that cannot be written leaves the exit code and stderr unchanged" || bad "log unwritable: rc=$rc out=[$out] err=[$(cat "$T/err")]"
$S clear --for session-b >/dev/null 2>&1; rmdir "$L"; unset SALA_MOTION_SELF

echo "motion: $([ $fail = 0 ] && echo pass || echo FAIL)"
exit $fail
