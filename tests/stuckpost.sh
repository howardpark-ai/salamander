#!/usr/bin/env bash
# The stuck-question watch (lib/watch.sh, STUCK-QUESTION WATCH): a pane
# stopped on a terminal-only question (a permission dialog, the read-outside-the-working-folder prompt, a menu: what
# pane_prompt reads as a prompt) hangs unattended, so `watch` posts it once per session per question — the session, the
# dialog's text with secrets masked, the sala-web link — and again only for another question or a later episode. The fake
# claude shows a dialog from a file (FAKE_PROMPT_FILE, drawn as 2.1.29x draws a permission dialog) and holds the pane until a
# key; Slack is a file (SALA_NOTIFY_CMD). Checked: one post for the stuck pane, naming it, the dialog's title, command and
# question and its sala-web link, with no key, token or webhook value in it; the next tick silent; another question → one more
# post; the dialog answered → the record dropped, stuck again → posted again; an idle pane and a busy one never posted; a
# question quoted in the output with the composer under it not a question; the confirm window; a failing notify command →
# the post tried on the next SALA_STUCK_RETRIES ticks, then given up for that question, a later question posted; `watch
# --stuck --dry-run` printing the post and posting, logging and writing nothing; SALA_STUCK_POST=0 reading and keeping
# nothing; a plain `watch` tick running the step; a retired session's record dropped; no secret or alarming word anywhere.
# The Your move row, against a fake stackshot client.py (SALA_STACKSHOT_CLIENT): one open per posted question with the
# session, sender sala-stuck and the one-line 200-character question, none for the same question again, a second open for another
# question; one clear when the dialog goes (tick, retired session, PostToolUse / Stop hook in the pane), none again, none with no row;
# a refusing client leaving the post, its dedup and the hook unharmed, a refused clear retried four times at most.
# Isolated HOME, a private tmux server started with -f /dev/null, the compiled fake claude; no real session is touched.
# Usage: bash tests/stuckpost.sh   (exit 0 = pass; ~20 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_RC_SESSION SALA_NO_RELAUNCH SALA_STUCK_POST SALA_STUCK_CONFIRM SALA_STUCK_RETRIES SALA_FLEET_HOSTS
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, tmux_socket_rm
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r stuck.sh; export LIB_STUCK=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; fake_claude "$HOME/.local/share/claude/versions/9.9.9" || { rm -rf "$HOME"; exit 1; }   # the temp HOME goes with this exit (an EXIT trap may not exist yet here)
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="cat >> $POSTS"
export SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_SIGNIN_ALERT=off   # the other watches: not under test
export SALA_SESSION_URL='https://sala.example.test/s/{name}' SALA_STUCK_CONFIRM=0 SALA_STUCK_RETRIES=2
SALA="$ROOT/bin/salamander"; SOCK="sala-stuckpost-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
WLOG="$HOME/.claude/salamander-watch.log"; STATE="$HOME/.local/state/salamander/stuck.state"; ATTEMPTS="$HOME/attempts.txt"
cleanup() {
    local p
    $T kill-server 2>/dev/null; [ -z "${SOCK2:-}" ] || { command tmux -L "$SOCK2" -f /dev/null kill-server 2>/dev/null; tmux_socket_rm "$SOCK2"; }; tmux_socket_rm; sleep 1
    for p in $(pgrep -x claude); do [ "$HOME/.local/share/claude/versions/9.9.9" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$LIB_COMMON"
mk() {  # <suffix> <uuid> [prompt file] — a fake claude in tmux session sala-test-<suffix>, wide enough that no dialog line wraps
    local n="$1" u="$2" pf="${3:-}"
    $T new-session -d -s "sala-test-$n" -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" ${pf:+-e FAKE_PROMPT_FILE="$pf"}
    $T send-keys -t "sala-test-$n" "claude" Enter
}
pane() { tmux display -p -t "sala-test-$1" '#{pane_id}'; }
screen() { tmux capture-pane -p -t "$(pane "$1")" | grep -v '^[[:space:]]*$'; }
# A tick skips its pass while another holder has the stuck lock, and the hook's detached closer (lib/hook.sh _row_check) holds it
# a moment past the clear the test waits for: so the lock is waited for first, or the tick after a hook does nothing.
sw() { [ ! -e "$STATE.lock" ] || flock -w 60 "$STATE.lock" true; "$SALA" watch --stuck >/dev/null 2>&1; }
stv() { awk -F= -v k="$1" '$1==k {print substr($0, length(k)+2); exit}' "$STATE" 2>/dev/null; }
TOKEN="sk-ant-FAKE0123456789abcdefghijklmnopqrstuv"; DUMMY="dummy-key-NOT-REAL-$$"; HEX="0123456789abcdef0123456789abcdef"
HOOK="https://hooks.slack.com/services/T0000/B0000/FAKEFAKEFAKEFAKE"
# the dialogs, drawn as Claude Code 2.1.29x draws a permission dialog: a box, the title, the body, the question, the options
box() {  # <line>… → the box
    local l; echo "╭──────────────────────────────────────────────────────────────────────────────────────────────────────────╮"
    for l in "$@"; do printf '│ %-104s │\n' "$l"; done
    echo "╰──────────────────────────────────────────────────────────────────────────────────────────────────────────╯"
}
bash_q() {  # <command> <description> → a Bash permission dialog
    box "Bash command" "" "  $1" "  $2" "" "Do you want to proceed?" "❯ 1. Yes" "  2. Yes, and don't ask again for similar commands in $DLG" "  3. No, and tell Claude what to do differently (esc)"
}
read_q() { box "Read file outside of the working directory" "" "  $1" "" "Do you want to allow reads from $(dirname "$1") for this session?" "❯ 1. Yes" "  2. Yes, and keep allowing reads from $(dirname "$1")" "  3. No, and tell Claude what to do differently (esc)"; }
# The folder the dialogs name. NOT $HOME: a post is cut at 200 characters (lib/stuck.sh), $HOME is under TMPDIR, and a CI runner's
# TMPDIR is 41-47 characters (RUNNER_TEMP), so a dialog naming $HOME was cut in CI and the expected text did not match.
# Nothing here reads or writes it: it is only text on a screen, so its length is the test's own.
DLG=/srv/stp
PF="$HOME/q-stuck.txt"
bash_q "curl -H \"Authorization: Bearer $TOKEN\" https://example.invalid/x" "Fetch the thing" > "$PF"
mk stuck "$(uuid 1)" "$PF"; mk idle "$(uuid 2)"; mk busy "$(uuid 3)"
fake_up sala-test-stuck sala-test-idle sala-test-busy || exit 1
waitfor 'screen stuck | grep -q "Do you want to proceed"' 20 || { echo "  FAIL the stuck pane shows no dialog: $(screen stuck)"; exit 1; }
waitfor 'screen idle | grep -q "❯"' 20 || { echo "  FAIL the idle pane shows no prompt"; exit 1; }
for f in "$HOME"/.claude/sessions/*.json; do   # the busy pane: its registry row says a turn is running
    grep -q '"name":"sala-test-busy"' "$f" && python3 - "$f" <<'PY'
import json, sys, time
p = sys.argv[1]; o = json.load(open(p)); o["status"] = "busy"; o["statusUpdatedAt"] = int(time.time() * 1000); json.dump(o, open(p, "w"))
PY
done
pane_prompt "$(pane stuck)" && ok "pane_prompt reads the dialog as a terminal-only prompt (the relaunch's own reading)" || bad "pane_prompt misses the dialog: $(screen stuck)"

echo "== one post for the stuck pane, the idle and busy panes left alone"
sw; p=$(lastpost)
[ "$(posts)" = 1 ] && ok "one post" || bad "$(posts) posts: $(slurp "$POSTS")"
has "$(head -1 <<< "$p")" "sala-test-stuck is waiting for an answer in its terminal" && ok "the headline names the session" || bad "headline: $(head -1 <<< "$p")"
has "$p" "it asks: Bash command · curl -H " && has "$p" " · Fetch the thing · Do you want to proceed?" && ok "the question: the dialog's title, command and question" || bad "post: $p"
has "$p" "answer it in sala: https://sala.example.test/s/sala-test-stuck" && ok "the web UI's link for that session, under the app's name (sala)" || bad "no link: $p"
! has "$p" "$TOKEN" && has "$p" "Authorization: …" && ok "the token in the command masked" || bad "the token in the post: $p"
! grep -q 'sala-test-idle\|sala-test-busy' "$POSTS" && ok "the idle pane and the busy pane: not posted" || bad "$(grep 'sala-test-idle\|sala-test-busy' "$POSTS")"
H1=$(stv s.sala-test-stuck.hash); [ -n "$H1" ] && [ -n "$(stv s.sala-test-stuck.posted)" ] && ok "state: the question's hash and the post remembered" || bad "state: $(slurp "$STATE")"
[ -z "$(grep 'sala-test-idle\|sala-test-busy' "$STATE")" ] && ok "state: nothing for the other panes" || bad "state: $(<"$STATE")"
sw; sw
[ "$(posts)" = 1 ] && ok "the next ticks: silent" || bad "$(posts) posts after two more ticks"

echo "== another question: one more post"
read_q "$DLG/.config/salamander/config" > "$PF"; tmux send-keys -t sala-test-stuck Escape   # the first dialog answered, the next one up
waitfor 'screen stuck | grep -q "Read file outside"' 20 || bad "the second dialog did not show: $(screen stuck)"
sw; p=$(lastpost)
[ "$(posts)" = 2 ] && has "$p" "it asks: Read file outside of the working directory · $DLG/.config/salamander/config · Do you want to allow reads from $DLG/.config/salamander for this session?" \
    && ok "a different question: posted once, its own text" || bad "$(posts) posts: $p"
[ "$(stv s.sala-test-stuck.hash)" != "$H1" ] && ok "state: the new hash" || bad "state: $(<"$STATE")"
sw; [ "$(posts)" = 2 ] && ok "then silent" || bad "$(posts) posts"

echo "== the dialog answered: the record dropped; stuck again: posted again"
rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt: $(screen stuck)"
sw
[ "$(posts)" = 2 ] && [ -z "$(stv s.sala-test-stuck.hash)" ] && grep -q 'stuck: sala-test-stuck no longer shows its question' "$WLOG" && ok "no question: nothing posted, the record dropped, logged" || bad "$(posts) posts; state: $(<"$STATE"); log: $(tail -2 "$WLOG")"
read_q "$DLG/.config/salamander/config" > "$PF"; tmux send-keys -t sala-test-stuck Enter   # the same question comes back later
waitfor 'screen stuck | grep -q "Read file outside"' 20 || bad "the dialog did not come back: $(screen stuck)"
sw
[ "$(posts)" = 3 ] && has "$(lastpost)" "Read file outside of the working directory" && ok "a later episode of the same question: posted again" || bad "$(posts) posts: $(lastpost)"

echo "== the confirm window"
bash_q "rm -f $DLG/stp-scratch.txt" "Remove the scratch file" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "stp-scratch"' 20 || bad "the third dialog did not show"
SALA_STUCK_CONFIRM=1000 sw; SALA_STUCK_CONFIRM=1000 sw
[ "$(posts)" = 3 ] && [ -n "$(stv s.sala-test-stuck.since)" ] && [ -z "$(stv s.sala-test-stuck.posted)" ] && ok "inside the window: not posted, the first sight remembered" || bad "$(posts) posts; state: $(<"$STATE")"
sw; [ "$(posts)" = 4 ] && has "$(lastpost)" "rm -f $DLG/stp-scratch.txt" && ok "past it: posted once" || bad "$(posts) posts: $(lastpost)"

echo "== a question quoted in the output, the composer under it: no question"
printf '%s\n\n%s\n\n%s\n' "I could run it for you. Do you want to proceed?" "────────────────────────────" "❯ " > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "I could run it"' 20 || bad "the quoted question did not show"
sw
[ "$(posts)" = 4 ] && [ -z "$(stv s.sala-test-stuck.hash)" ] && ok "not posted, no record (the earlier record dropped)" || bad "$(posts) posts; state: $(<"$STATE")"

echo "== the notify command failing: tried on the next ticks, then given up for that question"
bash_q "env ANTHROPIC_API_KEY=$DUMMY ./stp-run.sh --hex $HEX" "Run it with the key" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "stp-run.sh"' 20 || bad "the fourth dialog did not show"
for i in 1 2 3 4 5; do SALA_NOTIFY_CMD="cat >> $ATTEMPTS; exit 1" sw; done
[ "$(grep -c '^[^ ]' "$ATTEMPTS")" = 3 ] && [ "$(posts)" = 4 ] && ok "three attempts over five ticks (one, then SALA_STUCK_RETRIES more), nothing posted" || bad "$(grep -c '^[^ ]' "$ATTEMPTS" 2>/dev/null) attempts, $(posts) posts"
[ "$(grep -c 'stuck: the post for sala-test-stuck failed (exit 1), try' "$WLOG")" = 3 ] && grep -q 'try 3 of 3 — given up for this question' "$WLOG" && ok "each attempt logged, the give-up said" || bad "log: $(grep 'failed' "$WLOG")"
sw; [ "$(posts)" = 4 ] && ok "the command back: still nothing for that question" || bad "$(posts) posts: $(lastpost)"
! grep -qF -- "$DUMMY" "$ATTEMPTS" && ! grep -qF -- "$HEX" "$ATTEMPTS" && grep -q 'API_KEY=…' "$ATTEMPTS" && ok "the key's value and the hex run masked in the attempted post" || bad "attempted post: $(<"$ATTEMPTS")"
bash_q "git push -u origin stp-branch" "Push the branch" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "git push"' 20 || bad "the fifth dialog did not show"
sw; [ "$(posts)" = 5 ] && has "$(lastpost)" "git push -u origin stp-branch" && ok "a later question: posted" || bad "$(posts) posts: $(lastpost)"

echo "== --dry-run: the post printed, nothing posted, logged or written"
bash_q "curl $HOOK -d x" "Post to the hook" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "Post to the hook"' 20 || bad "the sixth dialog did not show"
n=$(grep -c . "$WLOG"); s=$(<"$STATE")
out=$("$SALA" watch --stuck --dry-run 2>&1)
has "$out" "would post for sala-test-stuck:" && has "$out" "it asks: Bash command · curl https://hooks.slack.com/… -d x · Post to the hook · Do you want to proceed?" && has "$out" "answer it in sala: https://sala.example.test/s/sala-test-stuck" \
    && ok "the dry run prints the post, the webhook masked" || bad "dry run: $out"
[ "$(posts)" = 5 ] && [ "$(grep -c . "$WLOG")" = "$n" ] && [ "$(<"$STATE")" = "$s" ] && ok "nothing posted, logged or written" || bad "$(posts) posts; log +$(( $(grep -c . "$WLOG") - n )); state: $(<"$STATE")"
sw; [ "$(posts)" = 6 ] && ok "the real tick after it: posted" || bad "$(posts) posts"

echo "== the knob off, a plain watch tick"
bash_q "ls $DLG/stp-knob" "List it" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "stp-knob"' 20 || bad "the seventh dialog did not show"
s=$(<"$STATE"); SALA_STUCK_POST=0 sw; SALA_STUCK_POST=off sw
[ "$(posts)" = 6 ] && [ "$(<"$STATE")" = "$s" ] && ok "SALA_STUCK_POST=0 / off: nothing posted, the state untouched" || bad "$(posts) posts; state: $(<"$STATE")"
for s in $(tmux list-sessions -F '#{session_name}'); do "$SALA" adopt "$s" >/dev/null 2>&1; done   # into the pane map first: a plain tick runs the whole tick, its unmapped report included
"$SALA" watch >/dev/null 2>&1   # the tick runs this step with the rest
[ "$(posts)" = 7 ] && has "$(lastpost)" "stp-knob" && ok "a plain watch tick runs the step" || bad "$(posts) posts after a plain watch: $(lastpost)"

echo "== the Your move row: opened with the post, once per question; closed when the pane stops waiting; stackshot failing changes nothing"
FC="$HOME/fc"; mkdir -p "$FC"
cat > "$FC/client.py" <<'PY'
import os, sys
# a fake stackshot client.py: `post terminal-prompt open|clear`; appends "verb TAB session TAB question TAB sender" to ./calls; refuses (exit 1) while ./fail exists.
# STRICT like the real one (stackshot client.py `_opts` and `terminal_prompt`): `--name value` pairs only, in two argv slots; `--question=x` or anything else left over
# prints the usage and exits 1; the question one line, 200 characters at most (TERMINAL_PROMPT_Q_MAX). `--board` is cut out first, as the real client's `_select_board`
# does: the argument after any `--option` that takes a value is that value, so a question starting with `--` hides a `--board` right after it
a = sys.argv[1:]; d = os.path.dirname(os.path.abspath(__file__))
USAGE = "usage: client.py post terminal-prompt open --session <name|id> --question \"<one line, at most 200 characters>\" --sender <label>"
if a[:2] != ["post", "terminal-prompt"]: sys.exit(2)
v, r, opt = (a[2] if len(a) > 2 else ""), a[3:], {}
if v not in ("open", "clear"): print(USAGE, file=sys.stderr); sys.exit(1)
SWITCHES = ("--apply", "--back", "--dry-run", "--failed", "--front", "--fyi", "--json", "--ok", "--question", "--test")
i, board = 0, ""
while i < len(r):   # `v` and the words before it hold no option, so the walk over the rest is the real one
    if i > 0 and r[i - 1].startswith("--") and "=" not in r[i - 1] and r[i - 1] not in SWITCHES and r[i - 1] != "--board": i += 1
    elif r[i] == "--board":
        if i + 1 >= len(r) or not r[i + 1].strip() or r[i + 1].startswith("--"): print("stackshot: --board needs a board name", file=sys.stderr); sys.exit(1)
        board = r[i + 1].strip(); del r[i:i + 2]
    elif r[i].startswith("--board="): board = r[i].partition("=")[2].strip(); del r[i]
    else: i += 1
for k in (("session", "question", "sender") if v == "open" else ("session", "sender")):
    if "--" + k in r:
        i = r.index("--" + k)
        if i + 1 >= len(r): print("--" + k + " needs a value\n" + USAGE, file=sys.stderr); sys.exit(1)
        opt[k] = r[i + 1]; del r[i:i + 2]
if r: print(USAGE, file=sys.stderr); sys.exit(1)
s, q, snd = opt.get("session", "").strip(), opt.get("question", "").strip(), opt.get("sender", "").strip()
if not s or not snd or (v == "open" and not q): print(USAGE, file=sys.stderr); sys.exit(1)
if v == "open" and ("\n" in q or "\r" in q or len(q) > 200): print("the question must be one line of at most 200 characters\n" + USAGE, file=sys.stderr); sys.exit(1)
open(os.path.join(d, "calls"), "a").write("\t".join([v, s, q, snd, board]) + "\n")
if os.path.exists(os.path.join(d, "longfail")):   # a library's warnings ahead of the refusal, as the real client's stderr has them
    for i in range(30): print("UserWarning: the registry database is not readable %03d %s" % (i, "w" * 80), file=sys.stderr)
    print("stackshot: terminal prompt not opened [400] " + "r" * 600 + " END-OF-REASON", file=sys.stderr); sys.exit(1)
if os.path.exists(os.path.join(d, "fail")): print("stackshot: refused (test)", file=sys.stderr); sys.exit(1)
if v == "open": print("board#77")
PY
export SALA_STACKSHOT_CLIENT="$FC/client.py"
fcn() { local n=0 l; { while IFS= read -r l || [ -n "$l" ]; do [[ $l == "$1"$'\t'* ]] && n=$((n + 1)); done < "$FC/calls"; } 2>/dev/null; echo "$n"; }   # <verb> → how many calls
fclast() { tail -1 "$FC/calls" 2>/dev/null; }
W="alpha beta gamma delta alpha beta gamma delta alpha beta gamma delta"   # three of these lines and the title: far over 200 characters
box "Bash command" "" "  echo $W" "  $W" "  $W" "  Say a lot" "" "Do you want to proceed?" "❯ 1. Yes" "  2. No, and tell Claude what to do differently (esc)" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "Say a lot"' 20 || bad "the long dialog did not show: $(screen stuck)"
p0=$(posts); sw
q=$(fclast | cut -f3)
[ "$(posts)" = $((p0 + 1))  ] && [ "$(fcn open)" = 1 ] && [ "$(fclast | cut -f1,2,4)" = $'open\tsala-test-stuck\tsala-stuck' ] && ok "one open for the post, with the session and the sender sala-stuck" || bad "$(posts) posts; calls: $(slurp "$FC/calls")"
[ "${#q}" = 200 ] && [[ $q != *$'\n'* ]] && [[ $q == "Bash command · echo alpha beta"* ]] && ok "the question: the post's summary, one line, ${#q} characters (200 at most)" || bad "question (${#q}): $q"
[ "$(stv s.sala-test-stuck.row)" = 1 ] && [ "$(stv s.sala-test-stuck.pane)" = "$(pane stuck)" ] && [ "$(stv s.sala-test-stuck.sess)" = sala-test-stuck ] && ok "state: row=1 (and the pane and the session it belongs to)" || bad "state: $(<"$STATE")"
sw; sw
[ "$(posts)" = $((p0 + 1)) ] && [ "$(fcn open)" = 1 ] && ok "the next ticks: no second post, no second open" || bad "$(posts) posts; calls: $(slurp "$FC/calls")"
bash_q "git log --oneline -3" "Show the log" > "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "Show the log"' 20 || bad "the next dialog did not show"
sw
[ "$(fcn open)" = 2 ] && [[ $(fclast | cut -f3) == *"git log --oneline -3 · Show the log"* ]] && [ "$(stv s.sala-test-stuck.row)" = 1 ] && ok "a different question for the same session: open again (stackshot updates the question), row=1 kept" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt: $(screen stuck)"
sw
[ "$(fcn clear)" = 1 ] && [ "$(fclast | cut -f1,2,4)" = $'clear\tsala-test-stuck\tsala-stuck' ] && [ -z "$(stv s.sala-test-stuck.row)" ] && [ -z "$(stv s.sala-test-stuck.hash)" ] && ok "the dialog gone: one clear, row and record dropped" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
sw; sw
[ "$(fcn clear)" = 1 ] && ok "the next ticks: no second clear" || bad "$(fcn clear) clears"
grep -q 'stuck: terminal-prompt open ok: board#77' "$WLOG" && grep -q 'stuck: terminal-prompt clear ok' "$WLOG" && ok "both calls logged in the sala log (the stackshot answer with them)" || bad "log: $(grep terminal-prompt "$WLOG")"
! grep -q 'board#77' "$POSTS" && ok "the stackshot answer is not in any post" || bad "answer in a post"

echo "== the stackshot call failing: the notice is posted all the same; nothing to clear afterwards"
: > "$FC/fail"; p0=$(posts); o0=$(fcn open); c0=$(fcn clear)
bash_q "git push origin fail-branch" "Push it" > "$PF"; tmux send-keys -t sala-test-stuck Enter   # (the pane is at its prompt: Enter starts the next dialog)
waitfor 'screen stuck | grep -q "fail-branch"' 20 || bad "the dialog did not show"
sw
[ "$(posts)" = $((p0 + 1)) ] && has "$(lastpost)" "git push origin fail-branch" && [ "$(fcn open)" = $((o0 + 1)) ] && [ -z "$(stv s.sala-test-stuck.row)" ] && [ -n "$(stv s.sala-test-stuck.posted)" ] && ok "open refused (exit 1): the post went out, posted is kept, no row=1" || bad "$(posts) posts; calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
grep -q 'stuck: terminal-prompt open failed (exit 1): stackshot: refused (test)' "$WLOG" && ok "the refusal logged with its reason" || bad "log: $(grep terminal-prompt "$WLOG" | tail -2)"
sw; [ "$(posts)" = $((p0 + 1)) ] && [ "$(fcn open)" = $((o0 + 1)) ] && ok "not retried on the next tick (the notice is the record)" || bad "$(fcn open) opens"
rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt"
sw
[ "$(fcn clear)" = "$c0" ] && [ -z "$(stv s.sala-test-stuck.hash)" ] && ok "no row open: no clear call, the record dropped as before" || bad "$(fcn clear) clears; state: $(<"$STATE")"
rm -f "$FC/fail"

echo "== a clear stackshot refuses is tried again, four times at most"
bash_q "git pull origin keep-row" "Pull it" > "$PF"; tmux send-keys -t sala-test-stuck Enter
waitfor 'screen stuck | grep -q "keep-row"' 20 || bad "the dialog did not show"
sw; o0=$(fcn open); c0=$(fcn clear)
[ "$(stv s.sala-test-stuck.row)" = 1 ] && ok "row=1 after the open" || bad "state: $(<"$STATE")"
rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt"
: > "$FC/fail"; sw
[ "$(fcn clear)" = $((c0 + 1)) ] && [ "$(stv s.sala-test-stuck.row)" = 2 ] && [ -z "$(stv s.sala-test-stuck.hash)" ] && [ "$(stv s.sala-test-stuck.sess)" = sala-test-stuck ] && ok "clear refused: the question's record dropped, the row kept (2 = one failure)" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
rm -f "$FC/fail"; sw
[ "$(fcn clear)" = $((c0 + 2)) ] && [ -z "$(stv s.sala-test-stuck.row)" ] && ok "the next tick: cleared, the row dropped" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
: > "$FC/fail"; bash_q "git pull origin keep-row2" "Pull it" > "$PF"; tmux send-keys -t sala-test-stuck Enter
waitfor 'screen stuck | grep -q "keep-row2"' 20 || bad "the dialog did not show"
rm -f "$FC/fail"; sw; c0=$(fcn clear); rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt"
: > "$FC/fail"; for i in 1 2 3 4 5 6; do sw; done
[ "$(fcn clear)" = $((c0 + 4)) ] && [ -z "$(stv s.sala-test-stuck.row)" ] && grep -q 'terminal-prompt clear for sala-test-stuck given up after 4 tries' "$WLOG" && ok "four refused clears, then given up and the record dropped" || bad "$(( $(fcn clear) - c0 )) clears; state: $(<"$STATE"); log: $(tail -2 "$WLOG")"
rm -f "$FC/fail"

echo "== the hook path: PostToolUse / Stop in the pane closes the row once the dialog is gone"
bash_q "git fetch origin hook-row" "Fetch it" > "$PF"; tmux send-keys -t sala-test-stuck Enter
waitfor 'screen stuck | grep -q "hook-row"' 20 || bad "the dialog did not show"
sw; c0=$(fcn clear)
[ "$(stv s.sala-test-stuck.row)" = 1 ] || bad "no row before the hook run: $(<"$STATE")"
SP="$(pane stuck)"; IP="$(pane idle)"
hk() { echo '{}' | TMUX_PANE="$1" "$SALA" hook "$2" >/dev/null 2>&1; }   # <pane> <post-tool|stop>
hk "$IP" post-tool; hk "$IP" stop; sleep 1
[ "$(fcn clear)" = "$c0" ] && [ "$(stv s.sala-test-stuck.row)" = 1 ] && ok "another pane's hook runs: nothing called" || bad "calls: $(slurp "$FC/calls")"
hk "$SP" post-tool; sleep 1
[ "$(fcn clear)" = "$c0" ] && [ "$(stv s.sala-test-stuck.row)" = 1 ] && ok "a tool finished while the dialog still holds the pane: the row stays" || bad "calls: $(slurp "$FC/calls")"
rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt"
hk "$SP" post-tool
waitfor '[ "$(fcn clear)" = $((c0 + 1)) ] && [ -z "$(stv s.sala-test-stuck.hash)" ]' 20 && [ -z "$(stv s.sala-test-stuck.row)" ] && [ -z "$(stv s.sala-test-stuck.hash)" ] && [ "$(fclast | cut -f1,2)" = $'clear\tsala-test-stuck' ] && ok "PostToolUse in that pane, the dialog gone: one clear, row and record dropped" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
hk "$SP" post-tool; hk "$SP" stop; sleep 1
[ "$(fcn clear)" = $((c0 + 1)) ] && ok "later hook runs: no second clear" || bad "$(fcn clear) clears"
bash_q "git fetch origin stop-row" "Fetch it" > "$PF"; tmux send-keys -t sala-test-stuck Enter
waitfor 'screen stuck | grep -q "stop-row"' 20 || bad "the dialog did not show"
sw; rm -f "$PF"; tmux send-keys -t sala-test-stuck Escape
waitfor 'screen stuck | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt"
hk "$SP" stop
waitfor '[ "$(fcn clear)" = $((c0 + 2)) ] && [ -z "$(stv s.sala-test-stuck.hash)" ]' 20 && [ -z "$(stv s.sala-test-stuck.row)" ] && ok "the Stop hook closes it the same way" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"

echo "== the session retired while stuck: its record dropped, its row closed"
bash_q "git fetch origin gone-row" "Fetch it" > "$PF"; tmux send-keys -t sala-test-stuck Enter
waitfor 'screen stuck | grep -q "gone-row"' 20 || bad "the dialog did not show"
sw; P_END=$(posts); c0=$(fcn clear)
[ "$(stv s.sala-test-stuck.row)" = 1 ] || bad "no row before the retire: $(<"$STATE")"
tmux kill-session -t sala-test-stuck
waitfor '! tmux has-session -t =sala-test-stuck 2>/dev/null' 20
sw
[ "$(fcn clear)" = $((c0 + 1)) ] && [ "$(fclast | cut -f1,2)" = $'clear\tsala-test-stuck' ] && ok "gone: the session's row closed (its name kept in the state)" || bad "calls: $(slurp "$FC/calls")"
unset SALA_STACKSHOT_CLIENT
[ -z "$(stv s.sala-test-stuck.hash)" ] && [ -z "$(stv s.sala-test-stuck.row)" ] && grep -q 'stuck: sala-test-stuck is gone — its record dropped' "$WLOG" && [ "$(posts)" = "$P_END" ] && ok "gone: the record dropped, logged, nothing posted" || bad "state: $(<"$STATE"); log: $(tail -2 "$WLOG")"

echo "== the prompt box's border line is not part of the question"
. "$LIB_STUCK"
BD="$HOME/border-q.txt"
dash=$(printf '╌%.0s' $(seq 1 150)); spaced=$(printf -- '- %.0s' $(seq 1 75))
$T new-session -d -s sala-test-border -x 160 -y 40 -c "$HOME" "cat $BD; sleep 600"
bd_drawn() { [ "$(tmux capture-pane -p -t "$(pane border)")" = "$(sed 's/ *$//' "$BD")" ]; }   # the whole of $BD is on the screen (capture-pane drops trailing spaces)
bq() {  # <file> → the summary sq_read gives for the screen in <file>, shown in the border pane
    cp "$1" "$BD"; $T respawn-pane -k -t sala-test-border "cat $BD; sleep 600"
    waitfor bd_drawn || echo "  the border pane never showed $1: $(screen border)" >&2
    local r; r=$(sq_read "$(pane border)") && printf '%s' "${r#*$'\t'}"
}
CMD="git status --short | head -3; git checkout -b next-c"
for kind in "$dash" "$spaced"; do
    { echo "$kind"; echo "Bash command"; echo; echo "  $CMD"; echo "  Show the status"; echo "$kind"; echo; echo "Do you want to proceed?"; echo "❯ 1. Yes"; echo "  2. No, and tell Claude what to do differently (esc)"; } > "$HOME/bq1.txt"
    o=$(bq "$HOME/bq1.txt")
    [ "$o" = "Bash command · $CMD · Show the status · Do you want to proceed?" ] && ok "a border line of ${kind:0:3}… above and below the command: dropped, the question starts with the title and the command" || bad "border pane: $o"
done
{ echo "$dash"; echo "│ Bash command"; echo "│   $CMD"; echo "│ $spaced │"; echo "Do you want to proceed?"; echo "❯ 1. Yes"; echo "  2. No"; } > "$HOME/bq2.txt"
o=$(bq "$HOME/bq2.txt")
[ "${o:0:12}" = "Bash command" ] && [[ $o != *"- - -"* ]] && [[ $o != *"╌╌"* ]] && ok "the border line first, a boxed border line inside: both dropped, the box side stripped from the content" || bad "border pane: $o"
{ echo "Bash command"; echo "  ls -- -x --flag"; echo "- - -"; echo "- - - 5 items"; echo "======"; echo "a_b = c-d"; echo "Do you want to proceed?"; echo "❯ 1. Yes"; echo "  2. No"; } > "$HOME/bq3.txt"
o=$(bq "$HOME/bq3.txt")
[ "$o" = "Bash command · ls -- -x --flag · - - - 5 items · a_b = c-d · Do you want to proceed?" ] && ok "a command with '--' and a '- - - 5 items' line kept (they have letters or digits); '- - -' and '======' dropped" || bad "border pane: $o"
{ echo "$dash"; echo "Bash command"; echo "  $CMD"; echo "Do you want to proceed?"; echo "❯ 1. Yes"; } > "$HOME/bq4.txt"
o=$(bq "$HOME/bq4.txt"); [ "${#o}" -le 200 ] && [[ $o == *"$CMD"* ]] && ok "the 200 characters are spent on the question, not on the border" || bad "border pane (${#o}): $o"
longdlg() {  # <extra script line>… → a Bash dialog whose script is 30 lines, some ending in "?", then a description, the question, the rows, the footer
    local i; echo "$dash"; echo " Bash command"; echo
    for i in $(seq 1 30); do if [ $((i % 4)) = 0 ]; then echo "   [ -n \"\$ready_$i\" ] && echo \"step $i done?\""; else echo "   echo step $i"; fi; done
    echo "   Refresh the generated files"; echo
    echo " Do you want to proceed?"; echo " ❯ 1. Yes"; echo "   2. Yes, and don't ask again for similar commands"; echo "   3. No"; echo; echo " Esc to cancel · Tab to amend"
}
longdlg > "$HOME/bq5.txt"; o=$(bq "$HOME/bq5.txt")
[ "$o" = "Do you want to proceed?" ] && ok "a 30-line command dialog: the notice quotes the question, not a middle line of the script" || bad "long dialog: $o"
{ echo "$dash"; echo " Edit file"; echo "   $CMD"; echo "   Show the status"; echo; echo " Do you want to make this edit?"; echo " ❯ 1. Yes"; echo "   2. No"; echo; echo " Esc to cancel"; } > "$HOME/bq6.txt"
o=$(bq "$HOME/bq6.txt"); [ "$o" = "Edit file · $CMD · Show the status · Do you want to make this edit?" ] && ok "a short dialog: its lines from the title to the question, as before" || bad "short dialog: $o"
{ echo "$dash"; echo " Bash command"; echo "   curl -H \"Authorization: Bearer $TOKEN\" https://example.invalid/x"; echo "   $(printf 'pad%.0s' $(seq 1 60))"; echo "   Fetch the thing"; echo; echo " Do you want to proceed?"; echo " ❯ 1. Yes"; echo "   2. No"; echo; echo " Esc to cancel"; } > "$HOME/bq7.txt"
o=$(bq "$HOME/bq7.txt"); [ "${#o}" -le 200 ] && [[ $o == "Bash command · curl -H \"Authorization: …"* && $o == *" · Do you want to proceed?" && $o != *"$TOKEN"* ]] && ok "a dialog too long to quote whole: title, the command's start (secret masked), question, within 200" || bad "secret dialog (${#o}): $o"
{ echo "$dash"; echo " Bash command"; echo "   cat <<EOF"; echo "Do you want to delete everything?"; echo "EOF"; for i in 1 2 3 4 5 6; do echo "   echo step $i"; done; echo "   Print the notes"; echo; echo " Do you want to proceed?"; echo " ❯ 1. Yes"; echo "   2. No"; echo; echo " Esc to cancel"; } > "$HOME/bq8.txt"
o=$(bq "$HOME/bq8.txt"); [ "$o" = "Do you want to proceed?" ] && ok "a quoted older 'Do you want to' above the real dialog: the last one is the question" || bad "quoted dialog: $o"
{ echo "$dash"; echo " Pick a colour"; echo " Which one?"; echo " ❯ 1. Red"; echo "   2. Blue"; echo; echo " Esc to cancel"; } > "$HOME/bq9.txt"
o=$(bq "$HOME/bq9.txt"); [ "$o" = "Pick a colour · Which one?" ] && ok "a dialog with no 'Do you want to' line: its summary as before" || bad "menu: $o"
$T kill-session -t sala-test-border 2>/dev/null

echo "== the open call's arguments are the real client's (--question=… was left over for client.py, which prints the usage and exits 1)"
export SALA_STACKSHOT_CLIENT="$FC/client.py"; : > "$FC/calls"; rm -f "$FC/fail"
QD='- starts with a dash'; QS="Bash command · echo \"a  b\" 'c d' · it's  \"quoted\" \$HOME \`x\`"; QL=$(printf 'word%.0s ' $(seq 1 80))
sq_row_open sala-test-argchk s.argchk %9 "$QD"
[ "$(fcn open)" = 1 ] && [ "$(fclast | cut -f2,3)" = $'sala-test-argchk\t- starts with a dash' ] && [ "$(stv s.argchk.row)" = 1 ] && ok "a question starting with '-': taken by the strict fake client (two arguments), row=1" || bad "calls: $(slurp "$FC/calls"); state: $(<"$STATE")"
sq_row_open sala-test-argchk s.argchk %9 "$QS"
[ "$(fcn open)" = 2 ] && [ "$(fclast | cut -f3)" = "$(printf '%s' "$QS" | tr -s '[:space:]' ' ')" ] && ok "spaces, quotes, \$ and a backtick in the question: passed through whole, whitespace squeezed" || bad "calls: $(slurp "$FC/calls")"
sq_row_open sala-test-argchk s.argchk %9 "$QL"
[ "$(fcn open)" = 3 ] && [ "$(fclast | cut -f3 | wc -m)" -le 201 ] && ok "a long question: cut at 200 characters, within what client.py takes" || bad "calls: $(slurp "$FC/calls")"
sq_row_open "bad session" s.argchk2 %9 "x"; sq_row_open sala-test-argchk s.argchk %9 "a
b"
[ "$(fcn open)" = 5 ] && [ "$(fclast | cut -f3)" = "a b" ] && ok "a session name with a space and a question with a line break: passed on as arguments, the line break squeezed to a space" || bad "calls: $(slurp "$FC/calls")"
sq_row_open sala-test-argchk s.argchk %9 "   "; rc=$?
[ "$rc" = 0 ] && grep -q 'stuck: terminal-prompt open failed (exit 1): usage:' "$WLOG" && ok "an empty question: refused by the client, logged, never fatal" || bad "rc $rc; log: $(tail -2 "$WLOG")"
# the REAL client.py's own argument parser against sala's arguments, with its network call (post) replaced; skipped where stackshot is not on this box
# (the package path, else the root path of a checkout from before the package: there the file is the program itself; in a new checkout the root file is a forwarder, which
# would swap the module this test patches)
SSHOME="$(getent passwd "$EUID" | cut -d: -f6)/stackshot"
if [ -f "$SSHOME/stackshot/fleet/client.py" ]; then REALC="${SALA_REAL_STACKSHOT_CLIENT:-$SSHOME/stackshot/fleet/client.py}"; else REALC="${SALA_REAL_STACKSHOT_CLIENT:-$SSHOME/client.py}"; fi
if [ -f "$REALC" ] && python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    cat > "$FC/real.py" <<'PY'
import importlib.util, json, os, sys
# the real stackshot client.py with post() replaced by a recorder: its _opts / terminal_prompt run on sala's own argv, nothing goes on the network
d = os.path.dirname(os.path.abspath(__file__)); real = os.environ["REAL_CLIENT"]
spec = importlib.util.spec_from_file_location("stackshot_client", real); c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)
def post(what, body, timeout=0):
    open(os.path.join(d, "real-calls"), "a").write(json.dumps([what, body]) + "\n"); return 200, {"item": "board#77"}
c.post = post
sys.exit(c.main(["client.py"] + sys.argv[1:]))
PY
    export REAL_CLIENT="$REALC" SALA_STACKSHOT_CLIENT="$FC/real.py"; : > "$FC/real-calls"; n0=$(wc -l < "$WLOG")
    sq_row_open sala-test-real s.real %9 "$QD"; sq_row_open sala-test-real s.real %9 "$QS"; sq_row_open sala-test-real s.real %9 "$QL"
    sq_row_run clear --session sala-test-real
    got=$(python3 -c 'import json,sys
for l in open(sys.argv[1]): w, b = json.loads(l); print(w, b["action"], b["session"], b["sender"], len(b.get("question", "")), b.get("question", "")[:20])' "$FC/real-calls" 2>&1)
    [ "$(wc -l < "$FC/real-calls")" = 4 ] && [[ $got == *"terminal-prompt open sala-test-real sala-stuck 20 - starts with a dash"* ]] && [[ $got == *"terminal-prompt clear sala-test-real sala-stuck 0 "* ]] \
        && ok "the real client.py takes sala's open (dash, quotes, 200 characters) and clear arguments: question, session and sender reach its request body" || bad "real client calls: $got; log: $(tail -n +$((n0 + 1)) "$WLOG" | grep terminal-prompt)"
    ! tail -n +$((n0 + 1)) "$WLOG" | grep -q 'terminal-prompt open failed' && ok "no open failure logged against the real client's parser" || bad "log: $(tail -n +$((n0 + 1)) "$WLOG" | grep terminal-prompt)"
else
    echo "  skip the real client.py parser check: no $REALC on this box"
fi
unset SALA_STACKSHOT_CLIENT REAL_CLIENT

echo "== scrub_text: the shell's fast path hands every non-ASCII text to python (whose case folding reads ſ as s and ı as i)"
sc_bad=""
for sc in 'ſecret=hunter2' 'paſſword=hunter2' 'authorizatıon: hunter2' 'credentıal=hunter2' 'secret=hunter2' 'a note about 日本語 and ſecret=hunter2'; do
    sc_out=$(printf '%s' "$sc" | scrub_text); case $sc_out in *hunter2*) sc_bad+=" [$sc → $sc_out]";; esac
done
[ -z "$sc_bad" ] && ok "ſ and ı spellings of secret, password, authorization, credential are masked like the ASCII ones" || bad "not masked:$sc_bad"
[ "$(printf '%s' 'plain 日本語 note' | scrub_text)" = 'plain 日本語 note' ] && [ "$(printf '%s' 'plain note' | scrub_text)" = 'plain note' ] && ok "text without a secret passes unchanged, with and without non-ASCII" || bad "plain text changed"

echo "== scrub_text and sq_read: short key names, secret-ish names, flags with a value, and a secret the pane wrapped over two lines"
SV="abcd1234efgh5678"; SV1="abcd1234"; SV2="efgh5678"   # invented values
$T new-session -d -s sala-test-border -x 160 -y 40 -c "$HOME" "cat $BD; sleep 600"   # the border pane again (killed above)
leaks() { case $1 in *"$SV1"*|*"$SV2"*) return 0;; esac; return 1; }
sc_bad=""
for sc in "c=$SV" "s=$SV" "code=$SV" "state=$SV" "nonce=$SV" "open https://x.test/cb?c=$SV&n=1" "MY_SERVICE_TOKEN=$SV" "DB_PASS=$SV" "db-pass=$SV" "API_KEY=$SV" "Some-Secret-Value=$SV" "AUTH_HEADER=$SV" "SVC_CRED=$SV" "export SIGNING_KEY=\"$SV1 $SV2\"" \
          "run --token $SV" "run --password $SV" "run --api-key $SV" "run --db-password $SV" "run --token '$SV1 $SV2' now" "run -token $SV"; do
    sc_out=$(printf '%s' "$sc" | scrub_text); leaks "$sc_out" && sc_bad+=" [$sc → $sc_out]"
done
[ -z "$sc_bad" ] && ok "scrub_text masks c= s= code= state= nonce=, a bare NAME=value with token/secret/key/pass/auth/cred in the name, and --token/--password/--api-key flags with a spaced value" || bad "not masked:$sc_bad"
sc_bad=""
for sc in "KEY=" "ls -la /srv/u/project/notes.txt" "https://example.test/docs?page=2&lang=en" "the author wrote a note about a passport" "git log --oneline -5" "npx jest --passWithNoTests src" "cat /srv/u/keys.txt" "x=1 y=2 name=value" "run --token-file /srv/u/t.txt" "git status --short" "keyboard=us" "passenger=2" "password_policy=strict" "KEY_FILE=/srv/u/a.pem" "author=bob" "run --token --other-flag" "run --token -v now"; do
    sc_out=$(printf '%s' "$sc" | scrub_text); [ "$sc_out" = "$sc" ] || sc_bad+=" [$sc → $sc_out]"
done
[ -z "$sc_bad" ] && ok "harmless text (paths, URLs without a secret parameter, ordinary words, flags that name no secret) passes unchanged" || bad "changed:$sc_bad"
sc_bad=""
for sc in "run DB_KEY=
$SV" "run API_KE
Y=$SV" "run DB_KEY=$SV1
$SV2" "run --token
$SV" "run s=$SV1
$SV2" "run code=
$SV" "run --api-key
$SV1$SV2 now"; do
    sc_out=$(printf '%s' "$sc" | scrub_text); leaks "$sc_out" && sc_bad+=" [${sc//$'\n'/⏎} → ${sc_out//$'\n'/⏎}]"
done
[ -z "$sc_bad" ] && ok "scrub_text: a secret wrapped over two lines (NAME= then the value, a split name, a split value, a flag then its value) is masked" || bad "wrapped, not masked:$sc_bad"
wd() {  # <command line 1> [<line 2>] → a permission dialog around those lines in the border pane; prints the summary sq_read gives
    { echo "$dash"; echo "Bash command"; echo; echo "  $1"; [ -z "${2:-}" ] || echo "  $2"; echo "  Run it"; echo "$dash"; echo; echo "Do you want to proceed?"; echo "❯ 1. Yes"; echo "  2. No, and tell Claude what to do differently (esc)"; } > "$HOME/wd.txt"
    bq "$HOME/wd.txt"
}
sc_bad=""
for pair in "run DB_KEY=|$SV" "run API_KE|Y=$SV" "run DB_KEY=$SV1|$SV2" "run --token|$SV" "run --api-key $SV1|$SV2" "curl https://x.test/cb?s=$SV1|$SV2" "run --password|$SV1$SV2" "run SVC_SECRET|=$SV" "open https://x.test/cb?c=$SV&n=1|" "run NONCE=$SV|" "run --password $SV|"; do
    o=$(wd "${pair%%|*}" "${pair#*|}")
    case $o in "Bash command ·"*"Do you want to proceed?") ;; *) sc_bad+=" [no summary for ${pair//|/ / }: $o]";; esac
    leaks "$o" && sc_bad+=" [${pair//|/ / } → $o]"
done
[ -z "$sc_bad" ] && ok "sq_read: a secret on one pane line or wrapped over two (each way) is gone from the summary the Slack post, the board row and the alert carry" || bad "sq_read leaks:$sc_bad"
o1=$(wd "run DB_KEY=" "$SV"); o2=$(wd "run DB_KEY=" "$SV")
[ -n "$o1" ] && [ "$o1" = "$o2" ] && ok "sq_read: the summary of a wrapped secret is steady from one read to the next" || bad "unsteady: $o1 / $o2"
{ echo "$dash"; echo " Which fruit do you want?"; echo; echo " ❯ 1. Zebra DB_KEY=$SV"; echo "      run with --token"; echo "      $SV"; echo "   2. Apple"; echo "      Show it from c=$SV1"; echo; echo " Enter to select · Esc to cancel"; } > "$HOME/ow.txt"
cp "$HOME/ow.txt" "$BD"; $T respawn-pane -k -t sala-test-border "cat $BD; sleep 600"; waitfor bd_drawn
sq_opts_load "$(pane border)"
{ [ "$SQ_OPT_STATUS" = ok ] && ! leaks "$SQ_OPT_ROWS${SQ_OPT_L[*]}"; } && ok "sq_options: an option's label and description (also one wrapped over two lines) go through the scrub before they reach the board" || bad "options: '$SQ_OPT_STATUS' ${SQ_OPT_ROWS//$'\n'/⏎}"
QV1="zk4Qw9Tr"; QV2="Lm2Xv8Nb"   # a value with a space in it, in quotes (invented)
qleaks() { case $1 in *"$QV1"*|*"$QV2"*) return 0;; esac; return 1; }
sc_bad=""
for sc in "API_TOKEN=\"$QV1 $QV2\"" "PASSWORD='$QV1 $QV2'" "SECRET=\"$QV1 $QV2\"" "TOKEN=\"$QV1 $QV2\"" "db_password=\"$QV1 $QV2\" next" "run --password=\"$QV1 $QV2\" now" "run --password='$QV1 $QV2'" "API_TOKEN=“$QV1 $QV2”" "SECRET=‘$QV1 $QV2’" "token: \"$QV1 $QV2\"" "AUTH_HEADER=\"$QV1 $QV2\"" "run --token \"$QV1 $QV2\" now" "code=\"$QV1 $QV2\"" "MY_KEY='$QV1 $QV2' x"; do
    sc_out=$(printf '%s' "$sc" | scrub_text); qleaks "$sc_out" && sc_bad+=" [$sc → $sc_out]"
done
[ -z "$sc_bad" ] && ok "scrub_text: a quoted value with a space in it (TOKEN, PASSWORD, SECRET, KEY names, --password=, straight and curly quotes) is masked whole, the closing quote with it" || bad "quoted value:$sc_bad"
sc_out=$(printf '%s' "API_TOKEN=\"$QV1 $QV2\" and more" | scrub_text); [ "$sc_out" = "API_TOKEN=… and more" ] && ok "scrub_text: the text after a quoted value is left as it was" || bad "after a quoted value: $sc_out"
sc_bad=""
for sc in "run API_TOKEN=\"$QV1
$QV2\"" "run PASSWORD='$QV1
$QV2'" "run SECRET=\"
$QV1 $QV2\"" "run --password=\"$QV1
$QV2\" now"; do
    sc_out=$(printf '%s' "$sc" | scrub_text); qleaks "$sc_out" && sc_bad+=" [${sc//$'\n'/⏎} → ${sc_out//$'\n'/⏎}]"
done
[ -z "$sc_bad" ] && ok "scrub_text: a quoted value with a space that is also wrapped over two lines is masked" || bad "wrapped quoted value:$sc_bad"
sc_bad=""
for pair in "run API_TOKEN=\"$QV1|$QV2\"" "run PASSWORD='$QV1|$QV2'" "run SECRET=\"|$QV1 $QV2\""; do
    o=$(wd "${pair%%|*}" "${pair#*|}")
    case $o in "Bash command ·"*"Do you want to proceed?") ;; *) sc_bad+=" [no summary for ${pair//|/ / }: $o]";; esac
    qleaks "$o" && sc_bad+=" [${pair//|/ / } → $o]"
done
[ -z "$sc_bad" ] && ok "sq_read: a wrapped quoted value with a space is gone from the summary" || bad "sq_read quoted:$sc_bad"
sc_out=$(printf 'export API_KEY=abc123xyz\nDo you want to proceed?' | scrub_text)
[ "$sc_out" = $'export API_KEY=…\nDo you want to proceed?' ] && ok "scrub_text: a secret whole on its line leaves the next line as it was (export API_KEY=… above the question)" || bad "neighbour: ${sc_out//$'\n'/⏎}"
sc_out=$(printf 'run --token abc123\nDo it' | scrub_text)
[ "$sc_out" = $'run --token …\nDo it' ] && ok "scrub_text: --token abc123 above a line leaves that line as it was" || bad "neighbour: ${sc_out//$'\n'/⏎}"
for pair in "export API_KEY=abc123xyz|Do you want to proceed?" "run --token abc123|Do you want to proceed?"; do
    o=$(wd "${pair%%|*}" "${pair#*|}")
    case $o in *"Do you want to proceed?") ok "sq_read: the question line under a one-line secret is read whole (${pair%%|*})";; *) bad "sq_read neighbour (${pair%%|*}): $o";; esac
done
sc_out=$(printf 'run --token -abc123xyz now' | scrub_text); case $sc_out in *abc123xyz*) bad "a flag value that starts with a dash: $sc_out";; *) ok "scrub_text: --token -abc123xyz is masked (a value that starts with a dash)";; esac
sc_out=$(printf 'run --password -x1y2z3w4 now' | scrub_text); case $sc_out in *x1y2z3w4*) bad "a password with a dash: $sc_out";; *) ok "scrub_text: --password -x1y2z3w4 is masked";; esac
sc_out=$(python3() { return 127; }; printf 'token=%s and k=v' "$SV" | scrub_text; echo "rc=$?")
case $sc_out in *"$SV"*) bad "python3 missing: not masked: $sc_out";; *"k=v"*"rc=0") ok "scrub_text with python3 missing: masks as before, prints the rest and returns 0";; *) bad "python3 missing: $sc_out";; esac
sc_out=$(set -e; python3() { return 127; }; printf 'MY_KEY=%s' "$SV" | scrub_text; echo " alive")
case $sc_out in *"$SV"*) bad "python3 missing: MY_KEY not masked: $sc_out";; *" alive") ok "scrub_text with python3 missing under set -e: masked, caller not aborted";; *) bad "python3 missing under set -e: $sc_out";; esac
optwin() {  # <label 1> <desc 1> <label 2> <desc 2> [<label 3> <desc 3>] → a choice window in the border pane, read into SQ_OPT_*
    { echo "$dash"; echo " Which one?"; echo; echo " ❯ 1. $1"; [ -z "$2" ] || echo "      $2"; echo "   2. $3"; [ -z "$4" ] || echo "      $4"; [ -z "${5:-}" ] || echo "   3. $5"; [ -z "${6:-}" ] || echo "      $6"; echo; echo " Enter to select · Esc to cancel"; } > "$HOME/ow2.txt"
    cp "$HOME/ow2.txt" "$BD"; $T respawn-pane -k -t sala-test-border "cat $BD; sleep 600"; waitfor bd_drawn
    sq_opts_load "$(pane border)"
}
$T new-session -d -s sala-test-border -x 160 -y 40 -c "$HOME" "cat $BD; sleep 600"
optwin "Zebra DB_KEY=" "zk4Qw9TrLm2Xv8Nb" "Apple" "A red one"
{ [ "$SQ_OPT_STATUS" = ok ] && ! qleaks "$SQ_OPT_ROWS${SQ_OPT_L[*]}" && [[ ${SQ_OPT_ROWS} != *"zk4Qw9TrLm2Xv8Nb"* ]]; } && ok "sq_options: a label that ends in NAME= with the value on the first description line is masked" || bad "label wrap: '$SQ_OPT_STATUS' ${SQ_OPT_ROWS//$'\n'/⏎}"
[[ $SQ_OPT_ROWS == *$'opt\t2\tApple\tA red one'* ]] && ok "sq_options: an option with nothing to mask keeps its label and description as they were" || bad "plain option changed: ${SQ_OPT_ROWS//$'\n'/⏎}"
optwin "state=open" "" "state=closed" "" "state=all" ""
{ [ "$SQ_OPT_STATUS" = ok ] && [ "${#SQ_OPT_L[@]}" = 3 ] && [ "${SQ_OPT_L[0]}" != "${SQ_OPT_L[1]}" ] && [ "${SQ_OPT_L[1]}" != "${SQ_OPT_L[2]}" ] && [ "${SQ_OPT_L[0]}" != "${SQ_OPT_L[2]}" ]; } && ok "sq_options: state=open, state=closed and state=all stay three rows with three different labels (status ok, so the card is raised)" || bad "state labels: '$SQ_OPT_STATUS' $SQ_OPT_WHY ${SQ_OPT_L[*]}"
optwin "Set SECRET_KEY=prod" "" "Set SECRET_KEY=dev" ""
{ [ "$SQ_OPT_STATUS" = ok ] && [ "${#SQ_OPT_L[@]}" = 2 ] && [ "${SQ_OPT_L[0]}" != "${SQ_OPT_L[1]}" ]; } && ok "sq_options: two labels that read the same once the value is masked stay two rows" || bad "secret_key labels: '$SQ_OPT_STATUS' $SQ_OPT_WHY ${SQ_OPT_L[*]}"
optwin "Same" "" "Same" ""
[ "$SQ_OPT_STATUS" = skip ] && [[ $SQ_OPT_WHY == *collides* ]] && ok "sq_options: two labels that are the same as drawn still collide" || bad "same labels: '$SQ_OPT_STATUS' $SQ_OPT_WHY"
$T kill-session -t sala-test-border 2>/dev/null

echo "== scrub_text: a trailing line break, CRLF, long texts, blank lines, names that end in value/text/keybase, and a long run of name characters"
SV="abcd1234efgh5678"; SV1="abcd1234"; SV2="efgh5678"   # invented values
leaks() { case $1 in *"$SV1"*|*"$SV2"*) return 0;; esac; return 1; }
sc_out=$(python3() { : > "$HOME/py.called"; return 127; }; rm -f "$HOME/py.called"; printf 'just some words\n' | scrub_text; printf 'x'; [ ! -e "$HOME/py.called" ] && printf 'nopy')
[ "$sc_out" = $'just some words\nxnopy' ] && ok "scrub_text: a text whose only line break is the last one takes the shell's fast path (no python start)" || bad "trailing newline starts python: ${sc_out//$'\n'/⏎}"
sc_out=$(python3() { : > "$HOME/py.called"; return 127; }; rm -f "$HOME/py.called"; printf 'just some words\r\n' | scrub_text; printf 'x'; [ ! -e "$HOME/py.called" ] && printf 'nopy')
[ "$sc_out" = $'just some words\r\nxnopy' ] && ok "scrub_text: a text whose only line break is a final CRLF takes the fast path too" || bad "trailing CRLF starts python: ${sc_out//$'\n'/⏎}"
sc_out=$(printf 'export API_KEY=%s\n\nDo it now\n' "$SV" | scrub_text)
[ "$sc_out" = $'export API_KEY=…\n\nDo it now' ] || [ "$sc_out" = $'export API_KEY=…\n\nDo it now\n' ] && ok "scrub_text: a secret whole on its line leaves the first word after a blank line as it was" || bad "blank line neighbour: ${sc_out//$'\n'/⏎}"
sc_out=$(printf 'run --token\n%s\n' "$SV" | scrub_text); leaks "$sc_out" && bad "trailing line break after a wrapped secret: ${sc_out//$'\n'/⏎}" || { [ "${sc_out%$'\n'}" = $'run --token\n…' ] && ok "scrub_text: a wrapped secret followed by the final line break is masked, the break kept" || bad "trailing break: ${sc_out//$'\n'/⏎}"; }
sc_bad=""
for sc in $'run DB_KEY=\r\n'"$SV"$'\r\n' $'run --token\r\n'"$SV"$'\r\n' $'run DB_KEY='"$SV1"$'\r\n'"$SV2"$'\r\nok\r\n'; do
    sc_out=$(printf '%s' "$sc" | scrub_text); leaks "$sc_out" && sc_bad+=" [${sc//$'\r'/␍} → ${sc_out//$'\r'/␍}]"
done
[ -z "$sc_bad" ] && ok "scrub_text: a secret wrapped over two CRLF lines is masked" || bad "CRLF wrapped:$sc_bad"
sc_out=$(printf 'export API_KEY=%s\r\nDo it\r\n' "$SV" | scrub_text)
[ "$sc_out" = $'export API_KEY=…\r\nDo it\r' ] && ok "scrub_text: CRLF line breaks come back as CRLF, the next line as it was" || bad "CRLF kept: ${sc_out//$'\r'/␍}"
sc_bad=""
for at in 5 60 90; do   # the wrapped secret sits at line $at of a 100-line text, far past the first 30 lines
    sc=""; for i in $(seq 1 100); do
        if [ "$i" = "$at" ]; then sc+="run DB_KEY=$SV1"$'\n'; elif [ "$i" = $((at + 1)) ]; then sc+="$SV2"$'\n'; else sc+="plain line $i"$'\n'; fi
    done
    sc_out=$(printf '%s' "$sc" | scrub_text); leaks "$sc_out" && sc_bad+=" [at line $at]"
    [ "$(printf '%s\n' "$sc_out" | grep -c '^plain line ')" = 98 ] || sc_bad+=" [at line $at: a plain line changed]"
done
[ -z "$sc_bad" ] && ok "scrub_text: a secret wrapped over two lines is masked anywhere in a long text (no 30-line limit), and the lines around it stay" || bad "long text:$sc_bad"
sc_bad=""
for sc in "run TOKENVALUE=$SV now" "SECRETKEYBASE=$SV" "secrettext=$SV" "secretvalue=$SV" "export SECRET_KEY_BASE=$SV" "tokenvalue=\"$SV1 $SV2\""; do
    sc_out=$(printf '%s' "$sc" | scrub_text); leaks "$sc_out" && sc_bad+=" [$sc → $sc_out]"
done
[ -z "$sc_bad" ] && ok "scrub_text: tokenvalue=, secretvalue=, secrettext= and secretkeybase= are masked" || bad "name not masked:$sc_bad"
sc_bad=""
for sc in "tokenizer=bpe" "secretary=bob" "textvalue=3"; do
    sc_out=$(printf '%s' "$sc" | scrub_text); [ "$sc_out" = "$sc" ] || sc_bad+=" [$sc → $sc_out]"
done
[ -z "$sc_bad" ] && ok "scrub_text: tokenizer=, secretary= and textvalue= are still left as they were" || bad "changed:$sc_bad"
LONGF="$HOME/long-name.txt"; python3 -c "import sys; sys.stdout.write('key_' * 40000)" > "$LONGF"
timeout 10 python3 -c "$SALA_SCRUB_PY"$'\nimport sys\nsys.stdout.write(scrub_all(sys.stdin.read()))' < "$LONGF" > /dev/null; sc_rc=$?
[ "$sc_rc" = 0 ] && ok "scrub: 160,000 characters of key_key_… with no = are read in under 10 s (main needs minutes) (the name pattern's backtracking is bounded)" || bad "long name run: rc=$sc_rc (124 = timed out)"
python3 -c "import sys; sys.stdout.write('a_' * 300 + 'x' * 5000 + 'token=' + 'y' * 20)" > "$LONGF"
timeout 20 python3 -c "$SALA_SCRUB_PY"$'\nimport sys\nsys.stdout.write(scrub_all(sys.stdin.read()))' < "$LONGF" > /dev/null; sc_rc=$?
[ "$sc_rc" = 0 ] && ok "scrub: a name run far longer than the name pattern's bound ends in a read, not a hang" || bad "very long name: rc=$sc_rc"
rm -f "$LONGF"
sc_out=$(printf 'MY_SERVICE_TOKEN=%s' "$SV" | scrub_text); [ "$sc_out" = "MY_SERVICE_TOKEN=…" ] && ok "scrub_text: an ordinary secret-ish name is still masked after the bound" || bad "bound: $sc_out"

echo "== a pane on another tmux server (a probe's) never posts to the owner or opens a board row; on the fleet's own server it does"
SOCK2="sala-stuckpost-probe-$$"; T2="tmux -L $SOCK2 -f /dev/null"; MARK="$HOME/probe-marker.txt"; PLOG="$HOME/probe-log.txt"; PDLG="$HOME/probe-dialog.txt"
bash_q "ls /srv/stp" "List it" > "$PDLG"
$T2 new-session -d -s probe -x 160 -y 40 "cat $PDLG; sleep 120"
waitfor "$T2 capture-pane -p -t probe | grep -q 'Do you want to proceed'" 20 || bad "the probe pane shows no dialog"
: > "$FC/calls"
probe() {  # <fleet socket> — what a probe's code does: source the libs, tmux reaching the probe's server, SALA_TMUX_SOCKET as given; prints the exit code of sq_send
    ( unset TMUX; export SALA_TMUX_SOCKET="$1" SALA_NOTIFY_CMD="cat >> $MARK" WLOG="$PLOG" SALA_STACKSHOT_CLIENT="$FC/client.py"
      eval "tmux() { command tmux -L $SOCK2 -f /dev/null \"\$@\"; }"
      . "$LIB_COMMON"; . "$LIB_STUCK"
      sq_send "probe headline" "a bullet"; echo "send=$?"
      sq_row_open probe-sess s.probe %1 "Bash command · ls · Do you want to proceed?" )
}
rm -f "$MARK" "$PLOG"
r=$(probe "${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK" 2>&1)
[ "$r" = "send=0" ] && ok "sq_send on another server: returns 0 (counted as sent, no retry)" || bad "sq_send on another server: $r"
[ ! -e "$MARK" ] && ok "sq_send on another server: the notify command did not run (no marker)" || bad "marker written: $(<"$MARK")"
[ "$(grep -c 'not posted, the pane is on another tmux server' "$PLOG")" = 1 ] && grep -q "tmux-$EUID/$SOCK2" "$PLOG" && grep -q 'probe headline' "$PLOG" \
    && ok "one log line names the socket seen and the headline" || bad "log: $(cat "$PLOG" 2>/dev/null)"
[ "$(fcn open)" = 0 ] && ok "sq_row_open on another server: no board row opened" || bad "board calls: $(slurp "$FC/calls")"
rm -f "$MARK" "$PLOG"
r=$(probe "${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK2" 2>&1)
[ "$r" = "send=0" ] && grep -q 'probe headline' "$MARK" 2>/dev/null && ok "the same call with the probe's socket as the fleet's: the notify command ran (marker written)" || bad "fleet socket: $r; marker: $(cat "$MARK" 2>/dev/null)"
[ ! -s "$PLOG" ] || ! grep -q 'not posted' "$PLOG" && [ "$(fcn open)" = 1 ] && ok "and the board row was opened, no skip line" || bad "board calls: $(slurp "$FC/calls"); log: $(cat "$PLOG" 2>/dev/null)"
$T2 kill-server 2>/dev/null; tmux_socket_rm "$SOCK2"

echo "== the row goes to the session's own board, its clear too; the default board's sessions get no flag"
boardcol() { fclast | cut -f5; }
export SALA_STACKSHOT_CLIENT="$FC/client.py"   # (unset again by the real-client section above)
export SALA_ROSTER_FILE="$HOME/roster.json"
printf '{"schema":1,"generated":"%s","board":"home","projects":{},"agents":{"sala-test-far":{"board":"other"},"sala-test-near":{"board":"home"}}}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$SALA_ROSTER_FILE"
row() {  # <session> <open|settle> [summary] — sq_row_open / sq_settle as the watch calls them, under the fleet's socket
    ( . "$LIB_COMMON"; . "$LIB_STUCK"; on_fleet_server() { return 0; }
      if [ "$2" = open ]; then sq_row_open "$1" "s.$1" %1 "${3:-Bash command · ls · Do you want to proceed?}"; else sq_settle "$1" "s.$1"; fi ) > "$HOME/row.out" 2>&1 || echo "row $1 $2: $(<"$HOME/row.out")"
}
for s in far:other near: unlisted:; do
    n="sala-test-${s%%:*}"; want=${s#*:}
    row "$n" open
    [ "$(fclast | cut -f1,2)" = "open"$'\t'"$n" ] && [ "$(boardcol)" = "$want" ] && ok "$n: opened on board '${want:-default}'" || bad "$n: $(fclast)"
    row "$n" settle
    [ "$(fclast | cut -f1,2)" = "clear"$'\t'"$n" ] && [ "$(boardcol)" = "$want" ] && ok "$n: cleared on board '${want:-default}'" || bad "$n: $(fclast)"
done
row sala-test-far open '--force is set · Do you want to proceed?'
[ "$(fclast | cut -f1,2,3,5)" = $'open\tsala-test-far\t--force is set · Do you want to proceed?\tother' ] && ok "a question starting with '--' on another board: opened there, the question whole" || bad "$(fclast); log: $(grep 'terminal-prompt open failed' "$WLOG" | tail -1 | cut -c1-200)"
row sala-test-far settle
row sala-test-far open; rm -f "$HOME/roster.json"; row sala-test-far settle
[ "$(boardcol)" = other ] && ok "the clear goes to the board the row was opened on, with the roster gone" || bad "$(fclast)"
unset SALA_ROSTER_FILE

echo "== a refusal is logged whole, the warnings ahead of it notwithstanding"
: > "$FC/longfail"; row sala-test-near open; rm -f "$HOME/fc/longfail"
grep -q 'terminal-prompt open failed (exit 1): stackshot: terminal prompt not opened \[400\] rrr.*END-OF-REASON' "$WLOG" && ok "the whole refusal, first on the line" || bad "log: $(grep 'terminal-prompt open failed' "$WLOG" | tail -1 | cut -c1-400)"

echo "== the board-choice seam gets SALA_QUESTION_PROJECT, set in the config and never exported"
r=$( unset SALA_QUESTION_PROJECT; . "$LIB_COMMON"; . "$LIB_STUCK"
     SALA_QUESTION_PROJECT=projects/example SALA_CHOICE_RAISE_CMD='printf "project=%s" "$SALA_QUESTION_PROJECT"'; sq_board_run RAISE </dev/null )
[ "$r" = "project=projects/example" ] && ok "the seam's command sees it" || bad "seam: $r"

echo "== the newer-model dialog: answered from the recorded model pick, else left with its row"
MF="$HOME/q-model.txt"; KL="$HOME/model.keys"; SD="$HOME/.local/state/salamander"; mkdir -p "$SD"
printf 'sala-test-dlg\tbedrock\n' >> "$SD/lanes.tsv"
$T new-session -d -s sala-test-dlg -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$(uuid 9)" -e FAKE_NAME=sala-test-dlg -e FAKE_LOG="$FAKE_LOG" -e FAKE_PROMPT_FILE="$MF" -e FAKE_PROMPT_KEY_LOG="$KL" -e FAKE_PROMPT_ONCE=1
$T send-keys -t sala-test-dlg claude Enter; fake_up sala-test-dlg || bad "no dialog pane"
# the dialog's text as CLI 2.1.354 draws it on a wide pane: <family> <pinned> <latest> <latest id> <cursor row>
model_q() {
    local y="  " n="  "; if [ "$5" = 1 ]; then y="❯ "; else n="❯ "; fi
    printf '%s\n' "────────────────────────────────────────" "  Newer $1 model available" "" "  Currently pinned:  $1 $2" "  Latest available:  $1 $3 ($4)" "" \
        "  Update settings to use $1 $3? Claude Code will restart to apply." "" "  $y""1. Yes" "  $n""2. No" "" "  enter to confirm · esc to cancel"
}
narrow_q() {  # the same dialog on a narrow pane: the id and the question wrap
    printf '%s\n' "────────────────────────────────────────" "  Newer Sonnet model available" "" "  Currently pinned:  Sonnet 5.5" "  Latest available:  Sonnet 5.6 (global.anthropic.claude" "                     -sonnet-5-6)" "" \
        "  Update settings to use Sonnet 5.6? Claude Code will" "  restart to apply." "" "    1. Yes" "  ❯ 2. No" "" "  enter to confirm · esc to cancel"
}
show() {  # <file text on stdin> — put that screen up in the pane
    if screen dlg | grep -q 'enter to confirm'; then tmux send-keys -t sala-test-dlg Escape; fi; rm -f "$HOME/q-model.txt"; waitfor 'screen dlg | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt: $(screen dlg)"
    sw; cat > "$MF"; : > "$KL"; tmux send-keys -t sala-test-dlg Enter
    waitfor 'screen dlg | grep -q "enter to confirm"' 20 || bad "the dialog did not show: $(screen dlg)"
}
tick2() { env SALA_HEAL_AFTER=0 "$@" "$SALA" watch --stuck >/dev/null 2>&1; env SALA_HEAL_AFTER=0 "$@" "$SALA" watch --stuck >/dev/null 2>&1; }   # [VAR=value…] — seen, then answered
keys() { tr '\n' ' ' < "$KL" 2>/dev/null; }
opened() { grep -c $'^open\tsala-test-dlg\t' "$FC/calls"; }
OP=global.anthropic.claude-opus
model_q Opus 5.5 5.6 "$OP-5-6" 1 | show; o0=$(opened); tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-6
[ "$(keys)" = "enter " ] && [ "$(opened)" = "$o0" ] && ok "pick = Latest, cursor on Yes: Enter, no row" || bad "keys: $(keys); screen: $(screen dlg)"
grep -q 'sala-test-dlg: answered the newer-model dialog .* with Yes (the recorded pick is Opus 5.6)' "$WLOG" && ok "the answer logged" || bad "log: $(grep sala-test-dlg "$WLOG" | tail -3)"
model_q Opus 5.5 5.6 "$OP-5-6" 1 | show; o0=$(opened); tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-5
[ -z "$(keys)" ] && [ "$(opened)" -gt "$o0" ] && ok "pick = Currently pinned: never No, no key, the row opened" || bad "keys: $(keys); screen: $(screen dlg)"
narrow_q | show; tick2 SALA_LANE_BEDROCK_SONNET_MODEL=global.anthropic.claude-sonnet-5-6
[ "$(keys)" = "1 " ] && ok "wrapped text, cursor on No, pick = Latest: Yes" || bad "keys: $(keys); screen: $(screen dlg)"
printf 'sala-test-dlg\t%s\t-\n' claude-opus-5-6 > "$SD/models.tsv"
model_q Opus 5.5 5.6 "$OP-5-6" 1 | show; tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-5
[ "$(keys)" = "enter " ] && ok "the session's own full-id pick (sala model) comes before the lane's" || bad "keys: $(keys)"
rm -f "$SD/models.tsv"
model_q Opus 5.5 5.6 "$OP-5-6" 1 | show; o0=$(opened); tick2
[ -z "$(keys)" ] && [ "$(opened)" -gt "$o0" ] && ok "no recorded pick (only the built-in default): no key, the row opened" || bad "keys: $(keys); opens $o0 -> $(opened)"
model_q Opus 5.5 5.6 "$OP-5-6" 1 | show; o0=$(opened); tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-4-8
[ -z "$(keys)" ] && [ "$(opened)" -gt "$o0" ] && ok "a pick that is neither: no key, the row opened" || bad "keys: $(keys)"
{ model_q Opus 5.5 5.6 "$OP-5-6" 1; echo "❯ "; } | show; tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-6
[ -z "$(keys)" ] && ok "the dialog's words above an input box: no key" || bad "keys: $(keys)"
model_q Opus 5.5 5.6 "$OP-5-6" 1 | sed 's/1\. Yes/1. Yes, and more/' | show; tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-6
[ -z "$(keys)" ] && ok "a reworded dialog: no key" || bad "keys: $(keys)"
# a tall pane with the dialog near its top: the blank rows under it are not part of the screen's tail
top40_blank() { ! tmux capture-pane -p -t "$(pane "$1")" | tail -n 40 | grep -q '[^[:space:]]'; }   # <suffix> → 0 when the raw last 40 rows are empty
model_q Opus 5.5 5.6 "$OP-5-6" 1 | show; o0=$(opened)
$T clear-history -t sala-test-dlg; $T resize-window -t sala-test-dlg -y 98
waitfor 'top40_blank dlg' 20 || bad "the tall pane has no 40 blank rows under the dialog (fixture): $(screen dlg)"
tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-6
[ "$(keys)" = "enter " ] && [ "$(opened)" = "$o0" ] && ok "a 98-row pane, the dialog near its top: Enter, no row" || bad "tall pane: keys: $(keys); opens $o0 -> $(opened)"
rm -f "$HOME/q-model.txt"
# the same tall pane, each prompt the heal knows quoted in a conversation above an input box with an unsent draft: the first look sees the title near the
# top now, and the strict readers must still refuse it. Each prompt is first drawn alone, so a fixture no reader knows cannot pass
down() { rm -f "$HOME/q-model.txt"; tmux send-keys -t sala-test-dlg Escape; }   # take the screen that is up out of the pane
put() {  # <text the screen ends with> — the screen on stdin, up in the pane at its prompt
    waitfor 'screen dlg | grep -q "❯ *$"' 20 || bad "the pane did not come back to its prompt: $(screen dlg)"
    { printf '\033[H\033[2J'; cat; } > "$MF"; : > "$KL"; tmux send-keys -t sala-test-dlg Enter
    waitfor "screen dlg | grep -q '$1'" 20 || bad "the screen did not show: $(screen dlg)"
}
kind() { ( unset SALA_LANE_MODELS_SET; export SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-6; . "$LIB_COMMON"; . "$LIB_STUCK"; sq_heal_kind sala-test-dlg "$(pane dlg)" ); }
quoted() {  # <kind> <footer word> <prompt text>
    printf '%s\n' "$3" | put "$2"
    [ "$(kind)" = "$1" ] && ok "a 98-row pane: the $1 prompt alone is read" || bad "the $1 fixture alone is not read: $(screen dlg)"
    down
    printf '%s\n' "● The screen said:" "" "$3" "" "────────────────────────────────────────" "❯ an unsent draft" "────────────────────────────────────────" "  ? for shortcuts" | put 'an unsent draft'
    top40_blank dlg || bad "the tall pane has no 40 blank rows under the input box (fixture): $(screen dlg)"
    tick2 SALA_LANE_BEDROCK_OPUS_MODEL=$OP-5-6
    [ -z "$(keys)" ] && [ -z "$(kind)" ] && ok "a 98-row pane: the $1 prompt quoted above an unsent draft: no key" || bad "quoted $1: keys: $(keys); screen: $(screen dlg)"
    down
}
quoted resume 'Esc to cancel' "$(printf '%s\n' '  This session is 6h 47m old and 165.4k tokens.' '' '  ❯ 1. Resume from summary (instant, recommended)' '    2. Resume full session as-is' '' '  Enter to confirm · Esc to cancel')"
quoted resume 'esc to resume' "$(printf '%s\n' '  Resume this conversation?' '' '  ❯ 1. Resume' '    2. Start a new conversation' '' '  enter to confirm · esc to resume')"
quoted picker 'Esc to cancel' "$(printf '%s\n' '  Select model' '' '  ❯ 1. Default' '    2. Opus' '' '  Enter to confirm · Esc to cancel')"
quoted newer 'esc to cancel' "$(model_q Opus 5.5 5.6 "$OP-5-6" 1)"

echo "== the board message (a machine with no Slack): fixed words only, once per question, a clear refusal retried up to a cap, sent outside the stuck lock"
MC="$HOME/mc"; mkdir -p "$MC"; echo up > "$MC/mode"
cat > "$MC/client.py" <<'PY'
import os, sys, time
d = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1:2] in (["job-failed"], ["job-ok"]) and "sala-test-msg" in sys.argv[2]:
    open(os.path.join(d, "jobs"), "a").write(" ".join(sys.argv[1:]) + "\n")
    if sys.argv[1] == "job-failed":
        if os.path.exists(os.path.join(d, "jobfail")):
            print("stackshot: job-failed not sent [0] TimeoutError", file=sys.stderr); sys.exit(1)
        print("demo#7")
if sys.argv[1:2] != ["message"]: sys.exit(0)
body = sys.stdin.read()
if "sala-test-msg" not in body: sys.exit(0)   # other panes of this suite still show questions
mode = open(os.path.join(d, "mode")).read().strip()
open(os.path.join(d, "attempts"), "a").write(sys.argv[2] + "\n")
if mode == "vm-hang":   # a send still running while the question is answered; then the VM's refusal
    for _ in range(600):
        time.sleep(0.1)
        try:
            if open(os.path.join(d, "mode")).read().strip() != "vm-hang": break
        except OSError: sys.exit(1)
    mode = "vm"
if mode == "vm": print("[403] Refused: this call is not open to a VM's board token."); sys.exit(1)
if mode == "refuse": print("[403] not a member of this board"); sys.exit(1)
if mode == "hang":   # ends when the mode changes, when the suite's HOME goes, or after 60 s
    for _ in range(600):
        time.sleep(0.1)
        try:
            if open(os.path.join(d, "mode")).read().strip() != "hang": break
        except OSError: sys.exit(1)
open(os.path.join(d, "calls"), "a").write(" ".join(sys.argv[1:]) + "\n")
open(os.path.join(d, "body"), "w").write(body)
PY
# the watch hands the send to its own transient unit: this stand-in runs the unit's command, in the background while $MC/bg exists
printf '#!/usr/bin/env bash\nwhile [ $# -gt 0 ] && [ "$1" != bash ]; do shift; done\nif [ -e "%s/bg" ]; then "$@" </dev/null >/dev/null 2>&1 & else "$@"; fi\n' "$MC" > "$HOME/.local/bin/systemd-run"; chmod +x "$HOME/.local/bin/systemd-run"
lines() { if [ -e "$MC/$1" ]; then grep -c . "$MC/$1"; else echo 0; fi; }
PW="MadeUpPw-7731"
bash_q "mysql -u root -p$PW shop; curl -u admin:$PW x" "Wait for an answer" > "$HOME/q-msg.txt"
mk msg "$(uuid 8)" "$HOME/q-msg.txt"; fake_up sala-test-msg || bad "no msg pane"
waitfor 'screen msg | grep -q "mysql"' 20 || bad "the message pane shows no dialog: $(screen msg)"
tell() { SALA_NOTIFY_CMD='' SALA_STACKSHOT_CLIENT="$MC/client.py" SALA_ALERT_MESSAGE_TO="sala-test-msg back-a back-b" SALA_ALERT_MESSAGE_AFTER="$1" SALA_ALERT_MESSAGE_TRIES=2 SALA_ALERT_SEND_TIMEOUT="${TO:-20}" sw; }
ask() {  # <command word> — another question up in the msg pane
    bash_q "./$1.sh" "Another one" > "$HOME/q-msg.txt"; tmux send-keys -t sala-test-msg Escape
    waitfor "screen msg | grep -q '$1'" 20 || bad "the $1 dialog did not show: $(screen msg)"
}
tell 1000
[ "$(lines attempts)" = 0 ] && ok "not before it has waited" || bad "told early: $(slurp "$MC/attempts")"
SALA_CHAT_SESSION=sala-test-msg tell 0
[ "$(lines attempts)" = 0 ] && ok "no message about a front agent's question" \
    || bad "told for a front agent: $(slurp "$MC/attempts")"
tell 0
[ "$(lines calls)" = 1 ] && [ "$(cat "$MC/calls")" = "message back-a - --sender sala-watch" ] && ok "sent, never to the stuck session" || bad "calls: $(slurp "$MC/calls"); log: $(tail -3 "$WLOG")"
tell 0
[ "$(lines attempts)" = 1 ] && ok "once per question" || bad "attempts: $(slurp "$MC/attempts")"
[ "$(slurp "$MC/body")" = "[sala watch] sala-test-msg has waited 0 min at a question in its terminal"$'\n'"https://sala.example.test/s/sala-test-msg" ] \
    && ok "the fixed words, the session, the minutes and the link" || bad "body: $(slurp "$MC/body")"
! grep -qF "$PW" "$MC/body" && ok "a made-up password in the dialog is not sent" || bad "the password was sent"
screen msg | grep -q "Do you want to proceed" && ok "the dialog is still there: no key pressed" || bad "the dialog is gone: $(screen msg)"
echo refuse > "$MC/mode"; ask stp-refused; : > "$MC/attempts"
tell 0; tell 0; tell 0; tell 0
[ "$(xargs < "$MC/attempts")" = "back-a back-b back-a back-b" ] && grep -q 'not a member of this board' "$WLOG" && grep -q 'the message about sala-test-msg was refused 2 times: given up' "$WLOG" \
    && ok "a clear refusal: the next name, retried up to the cap, the reason logged" || bad "attempts: $(xargs < "$MC/attempts"); log: $(grep message "$WLOG" | tail -4)"
echo hang > "$MC/mode"; ask stp-cutoff; : > "$MC/attempts"
TO=2 tell 0; TO=2 tell 0
[ "$(xargs < "$MC/attempts")" = "back-a" ] && ok "a send cut off counts as possibly delivered: no resend, no next name" || bad "attempts: $(xargs < "$MC/attempts")"
ask stp-hanging; : > "$MC/attempts"; : > "$MC/bg"
TO=60 tell 0
waitfor '[ "$(lines attempts)" = 1 ]' 20 || bad "the send did not start: $(tail -3 "$WLOG")"
flock -n "$STATE.lock" true && ok "a hanging send holds no stuck lock" || bad "the lock is held"
ask stp-posted; n=$(posts)
SALA_STACKSHOT_CLIENT="$MC/client.py" SALA_ALERT_MESSAGE_TO=back-a SALA_ALERT_MESSAGE_AFTER=1000 sw
[ "$(posts)" = $((n + 1)) ] && ok "and the post goes out meanwhile" || bad "$(posts) posts, wanted $((n + 1))"
mv "$MC/bg" "$MC/fg"; echo up > "$MC/mode"
echo vm > "$MC/mode"; ask stp-vm; : > "$MC/jobs"
tell 0; tell 0
[ "$(lines jobs)" = 1 ] && grep -qE '^job-failed sala-question\.sala-test-msg\.[0-9]+ ' "$MC/jobs" \
    && ok "a VM's token: one job alert for the question" || bad "jobs: $(slurp "$MC/jobs"); log: $(tail -3 "$WLOG")"
unit=$(awk 'NR==1 {print $2}' "$MC/jobs")
rm -f "$HOME/q-msg.txt"; tmux send-keys -t sala-test-msg Escape
waitfor '! screen msg | grep -q "Do you want to proceed"' 20 || bad "the dialog did not close: $(screen msg)"
tell 0; tell 0
[ "$(awk '$1 == "job-ok" {print $2}' "$MC/jobs")" = "$unit" ] \
    && ok "the question answered: one job-ok for the same unit" || bad "jobs: $(slurp "$MC/jobs")"
# answered while the send runs, and the job-failed then fails (it may still have arrived): the job-ok goes all the same
echo vm-hang > "$MC/mode"; : > "$MC/jobs"; : > "$MC/attempts"; : > "$MC/jobfail"; mv "$MC/fg" "$MC/bg"
bash_q "./stp-late.sh" "Another one" > "$HOME/q-msg.txt"; \
    tmux send-keys -t sala-test-msg Enter   # (the pane is at its prompt)
waitfor 'screen msg | grep -q stp-late' 20 || bad "the stp-late dialog did not show: $(screen msg)"
tell 0
waitfor '[ "$(lines attempts)" = 1 ]' 20 || bad "the send did not start: $(tail -3 "$WLOG")"
mv "$MC/bg" "$MC/fg"
rm -f "$HOME/q-msg.txt"; tmux send-keys -t sala-test-msg Escape
waitfor '! screen msg | grep -q "Do you want to proceed"' 20 || bad "the dialog did not close: $(screen msg)"
sw; echo vm > "$MC/mode"
waitfor '{ tell 0; grep -q "^job-ok " "$MC/jobs"; }' 20 \
    && ok "answered during a send whose job-failed failed: job-ok sent" || bad "jobs: $(slurp "$MC/jobs")"
rm -f "$MC/jobfail"
# what the send finds afterwards (lib/stuck.sh sq_tell_run), with a stub send during which something
# happens to x. y shows the same dialog, first seen in the same tick.
during() {  # <what happens during x's send> → the alert-jobs files left, each as name=unit
    ( . "$LIB_COMMON"; . "$LIB_STUCK"; SALA_STATE_DIR="$HOME/during"
      SQ_STATE="$SALA_STATE_DIR/stuck.state"; SQ_TELL_DIR="$SALA_STATE_DIR/tell.d"
      rm -rf "$HOME/during"; mkdir -p "$SALA_STATE_DIR/alert-jobs" "$SQ_TELL_DIR"; : > "$SQ_STATE"
      for s in x y; do
          echo "unit-$s" > "$SALA_STATE_DIR/alert-jobs/question.$s"; sq_set "s.$s.hash" h1; sq_set "s.$s.since" 5
      done
      printf '%s\n' h1 x s.x text > "$SQ_TELL_DIR/s.x"
      alert_message() { eval "$HAPPENS"; return 1; }
      alert_job_flush() { :; }
      HAPPENS=$1; sq_tell_run
      cd "$SALA_STATE_DIR/alert-jobs" &&
          for f in *; do printf '%s=%s ' "$(sed -E 's/\.[0-9]+\.over$/.over/' <<<"$f")" "$(cat "$f")"; done )
}
r=$(during 'sq_drop s.x'); [ "$r" = "question.x.over=unit-x question.y=unit-y " ] \
    && ok "answered: over, another session's same dialog aside" || bad "ended: $r"
r=$(during 'sq_set s.x.hash h2; sq_set s.x.since 9'); [ "$r" = "question.x=unit-x question.y=unit-y " ] \
    && ok "a new question during the send: the alert stays" || bad "new question: $r"
r=$(during 'stuck_state_rename x z'); [ "$r" = "question.y=unit-y question.z=unit-x " ] \
    && ok "a rename during the send: the alert follows" || bad "rename: $r"
# the rename lands before the alert is written down: it is under the old name still
r=$(during 'mv "$SALA_STATE_DIR/alert-jobs/question.x" "$HOME/held"; stuck_state_rename x z
    mv "$HOME/held" "$SALA_STATE_DIR/alert-jobs/question.x"')
[ "$r" = "question.y=unit-y question.z=unit-x " ] \
    && ok "a rename before the alert is written down: it follows too" || bad "early rename: $r"
echo up > "$MC/mode"

echo "== the window alert: a front agent's question told to its board's back agent, once per window, arrival checked"
WA="$HOME/wa"; mkdir -p "$WA"; echo up > "$WA/mode"
cat > "$WA/client.py" <<'PY'
import datetime, json, os, sys, time
d = os.path.dirname(os.path.abspath(__file__))
if sys.argv[1:3] == ["get", "roster"]:
    board = sys.argv[sys.argv.index("--board") + 1] if "--board" in sys.argv else "home"
    r = json.load(open(os.path.join(d, "roster-" + board + ".json")))
    r["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(json.dumps(r)); sys.exit(0)
if sys.argv[1:2] in (["job-failed"], ["job-ok"]):
    if "sala-test-win" not in sys.argv[2]: sys.exit(0)
    if sys.argv[1] == "job-failed" and open(os.path.join(d, "mode")).read().strip() == "refuse":
        print("[403] not a member of this board"); sys.exit(1)
    open(os.path.join(d, "jobs"), "a").write(sys.argv[1] + " " + sys.argv[2] + "\n"); sys.exit(0)
if sys.argv[1:2] != ["message"]: sys.exit(0)
body = sys.stdin.read()
if "sala-test-win" not in body: sys.exit(0)
open(os.path.join(d, "attempts"), "a").write(sys.argv[2] + "\n")
mode = open(os.path.join(d, "mode")).read().strip()
try: refused = open(os.path.join(d, "refused")).read().split()
except OSError: refused = []
if mode == "refuse" or sys.argv[2] in refused: print("[400] Refused: no session by that name in the heartbeat"); sys.exit(1)
if mode == "hang":   # ends when the mode changes, when the suite's HOME goes, or after 60 s
    for _ in range(600):
        time.sleep(0.1)
        try:
            if open(os.path.join(d, "mode")).read().strip() != "hang": break
        except OSError: sys.exit(1)
open(os.path.join(d, "calls"), "a").write(" ".join(sys.argv[1:]) + "\n")
open(os.path.join(d, "body"), "w").write(body)
PY
roster() {  # <board> <its back agent> [agents as JSON]
    local agents=${3:-}; [ -n "$agents" ] || agents='{}'
    printf '{"schema":1,"board":"%s","projects":{},"agents":%s,"fields":{"back":"%s"}}' "$1" "$agents" "$2" > "$WA/roster-$1.json"
}
wsw() { SALA_NOTIFY_CMD='' SALA_STACKSHOT_CLIENT="$WA/client.py" SALA_CHAT_SESSION=sala-test-win SALA_ALERT_MESSAGE_TO='' SALA_RECORD_LIVE_TTL=0 SALA_WINDOW_ALERT_SEEN=1 SALA_ALERT_SEND_TIMEOUT="${TO:-20}" SALA_ALERT_MESSAGE_AFTER="${AFTER:-1000}" SALA_ALERT_MESSAGE_TRIES=10 sw; }
age() { sed -i "s/^s\.sala-test-win\.since=.*/s.sala-test-win.since=$(( $(date +%s) - $1 ))/" "$STATE"; }
wst() { stv s.sala-test-win.wstate; }
tries() { if [ -e "$WA/attempts" ]; then grep -c . "$WA/attempts"; else echo 0; fi; }
wask() {  # <command word> — another question up in the front agent's pane, seen by one tick and then a minute old
    bash_q "./$1.sh" "Another one" > "$HOME/q-win.txt"; tmux send-keys -t sala-test-win Escape
    waitfor "screen win | grep -q '$1'" 20 || bad "the $1 dialog did not show: $(screen win)"
    : > "$WA/attempts"; : > "$WA/calls"; : > "$WA/jobs"; : > "$WA/refused"; AFTER=1000 wsw; age 61
}
jobs_of() { grep -c "^$1 sala-question\.sala-test-win\." "$WA/jobs" 2>/dev/null || :; }
bash_q "./stw-first.sh" "Another one" > "$HOME/q-win.txt"
mk win "$(uuid 21)" "$HOME/q-win.txt"; fake_up sala-test-win || bad "no front pane"
waitfor 'screen win | grep -q stw-first' 20 || bad "the front pane shows no dialog: $(screen win)"
roster home demo-back
wsw; age 45; wsw
[ "$(tries)" = 0 ] && ok "a front agent: not told before one minute" || bad "told early: $(slurp "$WA/attempts")"
age 61; wsw
[ "$(slurp "$WA/calls")" = "message demo-back - --sender sala-watch" ] && [ "$(wst)" = told ] \
    && ok "a front agent with no chat page open: its board's back agent is told after a minute" || bad "calls: $(slurp "$WA/calls"); log: $(tail -3 "$WLOG")"
has "$(slurp "$WA/body")" "[sala watch] sala-test-win has a permission prompt open in its terminal since " && has "$(slurp "$WA/body")" "(alert w-" \
    && has "$(slurp "$WA/body")" "https://sala.example.test/s/sala-test-win" && ! grep -q stw-first "$WA/body" \
    && ok "the session, the kind, the time and the link; no word from the pane" || bad "body: $(slurp "$WA/body")"
AFTER=0 wsw; AFTER=0 wsw
[ "$(tries)" = 1 ] && ok "once per window" || bad "attempts: $(slurp "$WA/attempts")"
screen win | grep -q "Do you want to proceed" && ok "the window is still there: no key pressed" || bad "the dialog is gone: $(screen win)"

echo refuse > "$WA/mode"; wask stw-refused
AFTER=0 wsw; AFTER=0 wsw
[ "$(tries)" = 2 ] && [ -z "$(wst)" ] && ok "a failed send: not marked told, tried again" || bad "attempts: $(slurp "$WA/attempts"); state: $(wst)"
echo up > "$WA/mode"; AFTER=0 wsw; AFTER=0 wsw
[ "$(tries)" = 3 ] && [ "$(wst)" = told ] && ok "arrives at a later try, and only once" || bad "attempts: $(slurp "$WA/attempts"); state: $(wst)"

echo hang > "$WA/mode"; wask stw-cut
TO=2 AFTER=0 wsw; echo up > "$WA/mode"; AFTER=0 wsw
[ "$(tries)" = 1 ] && [ "$(wst)" = unknown ] && ok "a send with no answer: not marked told, never a second copy" || bad "attempts: $(slurp "$WA/attempts"); state: $(wst)"

roster home demo-back '{"sala-test-win":{"board":"other"}}'; roster other demo-other; wask stw-other
wsw
[ "$(slurp "$WA/calls")" = "message demo-other - --sender sala-watch --board other" ] \
    && ok "a session of another board: that board's back agent" || bad "calls: $(slurp "$WA/calls")"

roster home sala-test-win; wask stw-own
SALA_WINDOW_ALERT_FALLBACK=demo-infra wsw
[ "$(slurp "$WA/calls")" = "message demo-infra - --sender sala-watch" ] \
    && ok "the back agent's own window: the fallback is told" || bad "calls: $(slurp "$WA/calls")"

roster home demo-back; wask stw-fallback; echo demo-back > "$WA/refused"
SALA_WINDOW_ALERT_FALLBACK=demo-infra wsw; SALA_WINDOW_ALERT_FALLBACK=demo-infra AFTER=0 wsw
[ "$(slurp "$WA/calls")" = "message demo-infra - --sender sala-watch" ] && [ "$(tries)" = 2 ] && [ "$(wst)" = told ] && [ "$(jobs_of job-failed)" = 0 ] \
    && ok "the back agent cannot be delivered to: the fallback is told, once" || bad "attempts: $(slurp "$WA/attempts"); calls: $(slurp "$WA/calls"); state: $(wst)"

roster home ""; wask stw-unnamed
SALA_WINDOW_ALERT_FALLBACK=demo-infra wsw; SALA_WINDOW_ALERT_FALLBACK=demo-infra AFTER=0 wsw
[ "$(slurp "$WA/calls")" = "message demo-infra - --sender sala-watch" ] && [ "$(tries)" = 1 ] && [ "$(wst)" = told ] \
    && ok "no back agent named: the fallback is told, once" || bad "calls: $(slurp "$WA/calls"); state: $(wst)"

roster home ""; wask stw-nobody
wsw; AFTER=0 wsw; AFTER=0 wsw
[ "$(tries)" = 0 ] && [ "$(jobs_of job-failed)" = 1 ] && [ "$(wst)" = told ] \
    && ok "nobody named: one job alert" || bad "jobs: $(slurp "$WA/jobs"); state: $(wst); log: $(tail -3 "$WLOG")"
rm -f "$HOME/q-win.txt"; tmux send-keys -t sala-test-win Escape
waitfor '! screen win | grep -q stw-nobody' 20 || bad "the dialog did not close: $(screen win)"
wsw; wsw
[ "$(jobs_of job-ok)" = 1 ] && ok "the question ended: its job alert is closed" || bad "jobs: $(slurp "$WA/jobs"); log: $(tail -3 "$WLOG")"
bash_q "./stw-again.sh" "Another one" > "$HOME/q-win.txt"; tmux send-keys -t sala-test-win Enter   # a dialog up again, for the next wask
waitfor 'screen win | grep -q stw-again' 20 || bad "the front pane shows no dialog again: $(screen win)"

roster home demo-back; wask stw-none-take; printf 'demo-back demo-infra\n' > "$WA/refused"
SALA_WINDOW_ALERT_FALLBACK=demo-infra wsw; SALA_WINDOW_ALERT_FALLBACK=demo-infra AFTER=0 wsw
[ "$(tries)" = 2 ] && [ "$(jobs_of job-failed)" = 1 ] && [ "$(wst)" = told ] \
    && ok "back agent and fallback both refused: one job alert, no more sends" || bad "attempts: $(slurp "$WA/attempts"); jobs: $(slurp "$WA/jobs"); state: $(wst)"

roster home sala-test-win; wask stw-own-alone
wsw; AFTER=0 wsw
[ "$(tries)" = 0 ] && [ "$(jobs_of job-failed)" = 1 ] && ok "the back agent's own window with no fallback: one job alert" || bad "jobs: $(slurp "$WA/jobs"); state: $(wst)"

roster home ""; wask stw-unfiled; echo refuse > "$WA/mode"
AFTER=0 wsw; before=$(wst)$(jobs_of job-failed); echo up > "$WA/mode"; AFTER=0 wsw; AFTER=0 wsw; AFTER=0 wsw
[ "$before" = 0 ] && [ "$(jobs_of job-failed)" = 1 ] && [ "$(wst)" = told ] \
    && ok "a job alert that could not be filed is tried again, then filed once" || bad "before: $before; jobs: $(slurp "$WA/jobs"); state: $(wst)"

# a recipient on this machine: its inbox, and arrived only once its transcript holds the alert
SL="$WA/sock.log"; TR="$HOME/.claude/projects/x/$(uuid 22).jsonl"; : > "$TR"
$T new-session -d -s sala-test-bk -x 160 -y 40 -c "$HOME" -e FAKE_SESSION_ID="$(uuid 22)" -e FAKE_NAME=sala-test-bk -e FAKE_LOG="$FAKE_LOG" -e FAKE_SOCK_LOG="$SL"
$T send-keys -t sala-test-bk claude Enter; fake_up sala-test-bk || bad "no back pane"
bkrow=$(grep -l '"name":"sala-test-bk"' "$HOME"/.claude/sessions/*.json | head -1)
pushed() { if [ -e "$SL" ]; then grep -c '(alert w-' "$SL"; else echo 0; fi; }
roster home sala-test-bk; sed -i 's/"status":"idle"/"status":"busy"/' "$bkrow"
wask stw-local; AFTER=0 wsw; AFTER=0 wsw
[ "$(pushed)" = 1 ] && [ "$(tries)" = 0 ] && [ "$(wst)" = sent ] \
    && ok "on this machine: the inbox, no board message; busy and unseen: not told, not repeated" || bad "pushed: $(pushed); state: $(wst); log: $(tail -3 "$WLOG")"
cat "$SL" >> "$TR"; AFTER=0 wsw; AFTER=0 wsw
[ "$(pushed)" = 1 ] && [ "$(wst)" = told ] && ok "in the transcript: told, one copy" || bad "pushed: $(pushed); state: $(wst)"
sed -i 's/"status":"busy"/"status":"idle"/' "$bkrow"; : > "$SL"; : > "$TR"
wask stw-lost; AFTER=0 wsw; AFTER=0 wsw
[ "$(pushed)" = 2 ] && [ "$(wst)" = sent ] && ok "idle and not in the transcript: it did not arrive, pushed again" || bad "pushed: $(pushed); state: $(wst)"
# a socket nobody listens on: the push fails
python3 -c 'import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$WA/dead.sock"
sed -i "s|\"messagingSocketPath\":\"[^\"]*\"|\"messagingSocketPath\":\"$WA/dead.sock\"|" "$bkrow"
wask stw-deadsock
SALA_WINDOW_ALERT_FALLBACK=demo-infra wsw
[ "$(slurp "$WA/calls")" = "message demo-infra - --sender sala-watch" ] && [ "$(wst)" = told ] \
    && ok "a failed inbox push: the fallback is told" || bad "calls: $(slurp "$WA/calls"); state: $(wst); log: $(tail -3 "$WLOG")"

echo "== nothing sensitive or alarming anywhere"
! grep -qF -- "$TOKEN" "$POSTS" "$WLOG" "$STATE" "$ATTEMPTS" && ! grep -qF -- "$DUMMY" "$POSTS" "$WLOG" "$STATE" "$ATTEMPTS" && ! grep -qF -- "$HEX" "$POSTS" "$WLOG" "$STATE" "$ATTEMPTS" && ! grep -qF -- "$HOOK" "$POSTS" "$WLOG" "$STATE" "$ATTEMPTS" \
    && ok "no token, key, hex run or webhook value in any post, log, state or attempted post" || bad "a secret-looking value leaked"
! grep -qiE 'leak|breach|kill|quota|credential' "$POSTS" && ok "no alarming word in any post" || bad "alarming word: $(grep -iE 'leak|breach|kill|quota|credential' "$POSTS")"
! grep -qE '^[^ ].*[|]' "$POSTS" && ok "no state separator in a headline" || bad "$(grep -E '^[^ ].*[|]' "$POSTS")"

[ "$fail" = 0 ] && echo "stuckpost: pass" || echo "stuckpost: FAIL"
exit $fail
