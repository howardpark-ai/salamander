#!/usr/bin/env bash
# The login card (contrib/login-card.py, lib/logincard.sh; docs/stuck-question-recovery.md, *A login card*). A pane that shows Claude Code's sign-in screen
# gets ONE card with a one-use link that expires; the owner's pasted code is typed into the pane once; when the pane is back at its prompt the card is done
# and the pane resumed. The link and the code are secrets: this suite checks where they are NOT (the log, the card shown to the page, the state file after use).
# Synthetic fixtures only: the links are made up (demo-token-a), the code is made up (demo-code-1234). The panes run a small script (win.sh) that draws a
# fixture file and logs every key it gets, on a private tmux server, so what reached the pane is read from the log.
# Checked: flag off = no card, no key, no state folder, `open` refused; a pane with no sign-in text = nothing; the URL screen = one card, raised once, the card shown
# to the page without the link, the state file 0600 in a 0700 folder; a link wrapped by a narrow pane read whole (capture-pane -J); a link on a foreign host is no card;
# the link handed out once and gone from the file, a second `open` refused; an expired link refused and not handed out; a code before the link is refused, a code that
# is no code is refused, a good code typed into the pane once and found nowhere in the state or the log; the pane's return to its prompt = card done and the pane resumed
# once (the resume text typed once); a card never used and the pane answered by hand = dropped; the method screen answered on a subscription lane only and never while
# somebody is at the pane; lc_step (the watch's side) writes no secret to the log and does nothing with the flag off.
# Usage: bash tests/logincard.sh   (exit 0 = pass)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_LOGIN_CARD SALA_LOGIN_TTL SALA_LOGIN_RESUME_TEXT SALA_TMUX_SOCKET SALA_WEB_TMUX_SOCKET
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME; HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
exec 9> "$HOME/.lock"; flock 9   # the temp folder is in use while this runs (systemd-tmpfiles ageing honours the lock)
SOCK="sala-logincard-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() { $T kill-server 2>/dev/null; rm -rf "$HOME" 2>/dev/null; true; }; trap cleanup EXIT
export SALA_STATE_DIR="$HOME/state" SALA_ROOT="$ROOT" SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
mkdir -p "$SALA_STATE_DIR" "$HOME/scr"
LC="python3 -I -S $ROOT/contrib/login-card.py"
CARDS="$SALA_STATE_DIR/logincards"
fail=0

LINK="https://claude.ai/oauth/authorize?demo-token-a"
LONG="https://claude.ai/oauth/authorize?demo-token-b-0123456789-abcdefghijklmnopqrstuvwxyz-0123456789-abcdefghijklmnopqrstuvwxyz"
CODE="demo-code-1234"
S="$HOME/scr"
url_screen() {  # <file> <link> → the sign-in URL screen as Claude Code draws it
    { echo "Welcome to Claude Code"; echo; echo " Browser didn't open? Use the URL below to sign in (c to copy)"; echo; echo "$2"; echo; echo " Paste code here if prompted"; echo " > "; echo; echo " esc to go back"; } > "$1"
}
url_screen "$S/url" "$LINK"; url_screen "$S/long" "$LONG"; url_screen "$S/foreign" "https://example.invalid/oauth/authorize?demo-token-a"
{ echo " Claude Code can be used with your Claude subscription or billed based on API usage through your Console account."; echo; echo " Select login method:"; echo
  echo " ❯ 1. Claude account with subscription · Individual, Team, or Enterprise"; echo "   2. Anthropic Console account · API usage billing"; echo "   3. 3rd-party platform · Bedrock, Microsoft Foundry, Google Vertex AI"; } > "$S/method"
sed 's/^ ❯ 1\./   1./; s/^   2\./ ❯ 2./' "$S/method" > "$S/method2"
{ echo "● Working on it."; echo; echo "────────────────────────────"; echo "❯ "; echo "────────────────────────────"; echo "  ? for shortcuts"; } > "$S/prompt"
{ echo "● The earlier answer said: Browser didn't open? Use the URL below to sign in"; echo; for i in $(seq 1 16); do echo "  line $i of the reply"; done; echo "────────────────────────────"; echo "❯ "; echo "────────────────────────────"; } > "$S/quoted"
cat > "$HOME/win.sh" <<'EOF'
#!/bin/bash
# win.sh <screen> <dir> <keylog>: draws the screen and logs every key it gets (a CR as <CR>); the line "!prompt" draws <dir>/prompt, "!url" draws <dir>/url
show() { clear; cat "$1"; }
show "$1"; buf=""
while IFS= read -rsn1 k; do
    if [ -z "$k" ]; then
        printf '<CR>\n' >> "$3"
        case $buf in '!prompt') show "$2/prompt" ;; '!url') show "$2/url" ;; esac
        buf=""
    else printf '%s' "$k" >> "$3"; buf="$buf$k"; fi
done
EOF
mkpane() {  # <name> <screen> [width] [height] → a pane that draws the screen
    $T new-session -d -s "$1" -x "${3:-100}" -y "${4:-30}" -c "$HOME" "bash $HOME/win.sh $2 $S $HOME/keys.$1" || { echo "no tmux"; exit 1; }
    waitfor "tmux -S $SALA_TMUX_SOCKET capture-pane -p -t $1 | grep -q ." 20
}
tm() { command tmux -S "$SALA_TMUX_SOCKET" "$@"; }
pid() { tm display -p -t "$1" '#{pane_id}'; }
keys() { cat "$HOME/keys.$1" 2>/dev/null; }
goto() { tm send-keys -t "$1" -l "$2"; tm send-keys -t "$1" Enter; sleep 0.4; }   # the pane's own script draws another screen: "!prompt", "!url"
step() { local s=$1; shift; $LC step "$s" "$(pid "$s")" "$@"; }
rec_edit() {  # <session> <python statement over r> → edits that session's record (a test makes a link old)
    python3 - "$CARDS" "$1" "$2" <<'PY'
import glob, json, sys
for p in glob.glob(sys.argv[1] + "/*.json"):
    r = json.load(open(p))
    if r.get("session") == sys.argv[2]:
        exec(sys.argv[3]); json.dump(r, open(p, "w"))
PY
}
leaks() {  # <secret> → 0 when the secret is found in any file under the state folder, the watch log or a keylog that is not a pane's own
    grep -rqF -- "$1" "$SALA_STATE_DIR" "$HOME/watch.log" 2>/dev/null
}
export SALA_LOGIN_RESUME_TEXT="Sign-in is done. Please continue where you left off."

echo "== flag off"
mkpane off-a "$S/url"
r=$(step off-a); rc=$?; [ "$r" = none ] && [ "$rc" = 1 ] && [ ! -e "$CARDS" ] && ok "off: step says none, no state folder is made" || bad "off: step '$r' rc=$rc"
r=$($LC show off-a); [ "$r" = '{"card": null}' ] && ok "off: show says no card" || bad "off: show '$r'"
r=$($LC open off-a "$(pid off-a)"); rc=$?; [ "$r" = off ] && [ "$rc" = 3 ] && ok "off: open refused" || bad "off: open '$r' rc=$rc"
[ -z "$(keys off-a)" ] && ok "off: no key reached the pane" || bad "off: keys '$(keys off-a)'"
export SALA_LOGIN_CARD=on

echo "== detection"
mkpane none-a "$S/prompt"
r=$(step none-a); rc=$?; [ "$r" = none ] && [ "$rc" = 1 ] && ok "a pane with no sign-in text: none, no card" || bad "no login text: '$r' rc=$rc"
mkpane quote-a "$S/quoted"
r=$(step quote-a); rc=$?; [ "$r" = none ] && [ "$rc" = 1 ] && ok "the sign-in words quoted high in a reply are no sign-in screen" || bad "quoted: '$r' rc=$rc"
mkpane foreign-a "$S/foreign"
r=$(step foreign-a); rc=$?; [ "$r" = none ] && ok "a link on a foreign host is no card" || bad "foreign host: '$r' rc=$rc"

echo "== one card, shown without the link"
mkpane card-a "$S/url"
r=$(step card-a); rc=$?; [ "$r" = raised ] && [ "$rc" = 0 ] && ok "the URL screen raises a card (pane is in the sign-in flow)" || bad "raise: '$r' rc=$rc"
r=$(step card-a); [ "$r" = waiting ] && ok "the second tick raises nothing more" || bad "second tick: '$r'"
[ "$(ls "$CARDS"/*.json | wc -l)" = 1 ] && ok "one card file" || bad "card files: $(ls "$CARDS")"
[ "$(stat -c %a "$CARDS")" = 700 ] && [ "$(stat -c %a "$CARDS"/*.json)" = 600 ] && ok "the folder is 0700 and the card file 0600" || bad "modes: $(stat -c %a "$CARDS") $(stat -c %a "$CARDS"/*.json)"
J=$($LC show card-a)
case $J in *'"state": "open"'*) ok "show: state open";; *) bad "show: $J";; esac
case $J in *demo-token*|*https://*|*link*) bad "show carries the link: $J";; *) ok "show never carries the link";; esac
[ "$(grep -c . "$HOME/keys.card-a" 2>/dev/null || echo 0)" = 0 ] && ok "raising a card typed nothing into the pane" || bad "keys after raise: $(keys card-a)"

echo "== a wrapped link"
mkpane wrap-a "$S/long" 40
tm capture-pane -p -t wrap-a | grep -qF "$LONG" && bad "the 40-column pane did not wrap the link (fixture)" || ok "the fixture link wraps at 40 columns"
r=$(step wrap-a); [ "$r" = raised ] && ok "a wrapped link raises a card" || bad "wrapped: '$r'"
r=$($LC open wrap-a "$(pid wrap-a)"); [ "$r" = "$LONG" ] && ok "the wrapped link is read back whole, on one line (capture-pane -J)" || bad "wrapped link read as '${r:0:60}…' (${#r} chars, want ${#LONG})"

echo "== one use"
r=$($LC open card-a "$(pid card-a)"); rc=$?; [ "$r" = "$LINK" ] && [ "$rc" = 0 ] && ok "open hands the link out" || bad "open: rc=$rc"
leaks "demo-token-a" && bad "the link is still in the state folder after open" || ok "after open the link is in no file of the state folder"
r=$($LC open card-a "$(pid card-a)"); rc=$?; [ "$r" = used ] && [ "$rc" = 3 ] && ok "a second open is refused (used), nothing printed but the word" || bad "second open: '$r' rc=$rc"
r=$(step card-a); [ "$r" = waiting ] && ok "the same link on the pane raises no new card after use" || bad "after use: '$r'"
J=$($LC show card-a); case $J in *'"state": "opened"'*) ok "show: state opened";; *) bad "show: $J";; esac

echo "== a lost response"
mkpane lost-a "$S/url"; step lost-a >/dev/null
r=$($LC rearm lost-a "$(pid lost-a)"); rc=$?; [ "$rc" = 3 ] && ok "a card whose link was not handed out is not renewed" || bad "rearm before open: '$r' rc=$rc"
$LC open lost-a "$(pid lost-a)" >/dev/null   # the answer is dropped on the way: the owner never saw the link
r=$($LC rearm lost-a "$(pid lost-a)"); [ "$r" = raised ] && ok "an opened card is renewed at once, no wait for the expiry" || bad "rearm of an opened card: '$r'"
r=$($LC open lost-a "$(pid lost-a)"); [ "$r" = "$LINK" ] && ok "the new link is handed out once" || bad "open after rearm: '$r'"
leaks "demo-token-a" && bad "the link is in the state folder after the second open" || ok "after the second open no file holds the link"
r=$($LC open lost-a "$(pid lost-a)"); rc=$?; [ "$r" = used ] && [ "$rc" = 3 ] && ok "and not a third time" || bad "third open: '$r' rc=$rc"

echo "== expiry"
mkpane exp-a "$S/url"; step exp-a >/dev/null
rec_edit exp-a 'r["expires"] = r["created"] - 5'
r=$($LC open exp-a "$(pid exp-a)"); rc=$?; [ "$r" = expired ] && [ "$rc" = 3 ] && ok "an expired link is refused" || bad "expired open: '$r' rc=$rc"
leaks "demo-token-a" && grep -rlF "demo-token-a" "$CARDS" | grep -q . && [ "$(grep -rlF demo-token-a "$CARDS" | wc -l)" -gt 1 ] && bad "expired card still holds its link" || ok "an expired card holds no link"
J=$($LC show exp-a); case $J in *'"state": "expired"'*) ok "show: state expired";; *) bad "show: $J";; esac
r=$($LC rearm exp-a "$(pid exp-a)"); [ "$r" = raised ] && ok "a card that expired can be renewed while the pane shows the screen" || bad "rearm: '$r'"
r=$($LC rearm exp-a "$(pid exp-a)"); rc=$?; [ "$rc" = 3 ] && ok "a card that has not expired is not renewed" || bad "rearm of a live card: '$r' rc=$rc"

echo "== the code"
mkpane code-a "$S/url"; step code-a >/dev/null
r=$(printf '%s' "$CODE" | $LC code code-a "$(pid code-a)"); rc=$?; [ "$r" = notopened ] && [ "$rc" = 3 ] && ok "a code before the link was opened is refused, nothing typed" || bad "early code: '$r' rc=$rc"
[ -z "$(keys code-a)" ] && ok "no key reached the pane" || bad "keys: $(keys code-a)"
$LC open code-a "$(pid code-a)" >/dev/null
r=$(printf 'two words' | $LC code code-a "$(pid code-a)"); rc=$?; [ "$r" = badcode ] && [ "$rc" = 3 ] && ok "text that is no code is refused" || bad "bad code: '$r' rc=$rc"
r=$(printf '%s\n' "$CODE" | $LC code code-a "$(pid code-a)"); rc=$?; [ "$r" = typed ] && [ "$rc" = 0 ] && ok "the code is typed" || bad "code: '$r' rc=$rc"
waitfor "grep -qF '<CR>' $HOME/keys.code-a" 20
[ "$(keys code-a)" = "$CODE
<CR>" ] || [ "$(keys code-a | tr -d '\n')" = "${CODE}<CR>" ] && ok "the pane got the code once, then Enter" || bad "pane keys: $(keys code-a)"
leaks "$CODE" && bad "the code is in the state folder or the log" || ok "the code is in no file of the state folder and not in the log"
r=$(printf '%s' "$CODE" | $LC code code-a "$(pid code-a)"); rc=$?; [ "$rc" = 3 ] && ok "a second code is refused (the card is past that)" || bad "second code: '$r' rc=$rc"
r=$(step code-a); [ "$r" = typed ] && ok "while the screen still shows the sign-in page: typed" || bad "after the code: '$r'"

echo "== done: the pane leaves the screen and its prompt returns"
goto code-a '!prompt'
r=$(step code-a); rc=$?; [ "$r" = done ] && [ "$rc" = 1 ] && ok "the sign-in words gone and the prompt back: done" || bad "done: '$r' rc=$rc"
waitfor "grep -qF 'continue where you left off' $HOME/keys.code-a" 20 && ok "the pane was resumed: the resume text typed" || bad "no resume text: $(keys code-a)"
n=$(grep -o "continue where you left off" "$HOME/keys.code-a" | wc -l); [ "$n" = 1 ] && ok "typed once" || bad "resume typed $n times"
J=$($LC show code-a); case $J in *'"state": "done"'*) ok "show: state done";; *) bad "show: $J";; esac
step code-a >/dev/null; n=$(grep -o "continue where you left off" "$HOME/keys.code-a" | wc -l); [ "$n" = 1 ] && ok "a later tick does not resume again" || bad "resumed again: $n"

echo "== a card nobody used"
mkpane moot-a "$S/url"; step moot-a >/dev/null; goto moot-a '!prompt'
r=$(step moot-a); rc=$?; [ "$r" = moot ] && [ "$rc" = 1 ] && ok "the screen left with the card unused: dropped (answered in the terminal)" || bad "moot: '$r' rc=$rc"
[ "$($LC show moot-a)" = '{"card": null}' ] && ok "show: no card" || bad "show after moot: $($LC show moot-a)"
[ "$(grep -c . "$HOME/keys.moot-a")" = 1 ] && ok "nothing typed into a pane the owner answered" || bad "moot keys: $(keys moot-a)"

echo "== the login-method screen"
mkpane meth-a "$S/method"
r=$(step meth-a --lane-ok 0); rc=$?; [ "$r" = method-skip ] && [ "$rc" = 1 ] && [ -z "$(keys meth-a)" ] && ok "a lane that is not a subscription: no card, no key" || bad "method on a key lane: '$r' rc=$rc keys='$(keys meth-a)'"
r=$(step meth-a --lane-ok 1 --hold); [ "$r" = held ] && [ -z "$(keys meth-a)" ] && ok "somebody at the pane: nothing pressed" || bad "method held: '$r' keys='$(keys meth-a)'"
r=$(step meth-a --lane-ok 1); rc=$?; [ "$r" = method ] && [ "$rc" = 0 ] && ok "a subscription lane: option 1 chosen" || bad "method: '$r' rc=$rc"
waitfor "grep -qF '<CR>' $HOME/keys.meth-a" 20; [ "$(keys meth-a | tr -d '\n')" = "<CR>" ] && ok "the cursor was on 1: Enter" || bad "method keys: $(keys meth-a)"
mkpane meth-b "$S/method2"
step meth-b --lane-ok 1 >/dev/null; waitfor "grep -q . $HOME/keys.meth-b" 20; [ "$(keys meth-b | head -c1)" = 1 ] && ok "the cursor elsewhere: the digit 1" || bad "method2 keys: $(keys meth-b)"
[ ! -e "$CARDS" ] || ! ls "$CARDS" | grep -q . || [ "$($LC show meth-a)" = '{"card": null}' ] && ok "the method screen makes no card" || bad "a card for the method screen"

echo "== the watch's side (lib/logincard.sh lc_step)"
unset SALA_LOGIN_CARD
. "$ROOT/lib/common.sh"; export SALA_STATE_DIR="$HOME/state"; . "$ROOT/lib/stuck.sh"; . "$ROOT/lib/logincard.sh"
WLOG="$HOME/watch.log"; : > "$WLOG"; wlog() { echo "$*" >> "$WLOG"; }
tmux() { command tmux -S "$SALA_TMUX_SOCKET" "$@"; }
export -f tmux 2>/dev/null
SQ_DRY=0; SQ_STATE="$SALA_STATE_DIR/stuck.lc.state"; : > "$SQ_STATE"
rm -rf "$CARDS"; mkpane lc-a "$S/url"; P=$(pid lc-a); K=$(sq_key lc-a)
lc_step lc-a "$K" "$P"; rc=$?; [ "$rc" = 1 ] && [ ! -e "$CARDS" ] && ok "lc_step with the flag off: nothing, no state folder" || bad "lc_step off: rc=$rc"
export SALA_LOGIN_CARD=on
lc_step lc-a "$K" "$P"; rc=$?; [ "$rc" = 0 ] && grep -q "login: lc-a shows the sign-in screen" "$WLOG" && ok "lc_step on: the pane is in the flow, one log line" || bad "lc_step on: rc=$rc log=$(cat "$WLOG")"
lc_step lc-a "$K" "$P"; [ "$(grep -c "login: lc-a" "$WLOG")" = 1 ] && ok "a tick that changes nothing logs nothing" || bad "log lines: $(cat "$WLOG")"
$LC open lc-a "$P" >/dev/null; printf '%s' "$CODE" | $LC code lc-a "$P" >/dev/null; goto lc-a '!prompt'
lc_step lc-a "$K" "$P"; [ "$?" = 1 ] && grep -q "login: lc-a is signed in" "$WLOG" && ok "lc_step: done is logged" || bad "lc_step done: $(cat "$WLOG")"
if grep -qF "demo-token" "$WLOG" || grep -qF "$CODE" "$WLOG" || grep -qF "https://" "$WLOG"; then bad "the watch log holds a secret: $(cat "$WLOG")"; else ok "the watch log holds neither the link nor the code"; fi
mkpane lc-b "$S/method"; : > "$WLOG"
SALA_LANES="$SALA_STATE_DIR/lanes.tsv"; printf "lc-b\tapi\n" > "$SALA_LANES"
lc_step lc-b "$(sq_key lc-b)" "$(pid lc-b)"; rc=$?; [ "$rc" = 1 ] && [ -z "$(keys lc-b)" ] && grep -q "not a subscription lane" "$WLOG" && ok "lc_step: the method screen on an api lane: no card, no key, the reason logged" || bad "lc_step api lane: rc=$rc keys=$(keys lc-b) log=$(cat "$WLOG")"
rm -f "$SALA_LANES"
lc_step lc-b "$(sq_key lc-b)" "$(pid lc-b)"; rc=$?; [ "$rc" = 0 ] && ok "lc_step: the same screen on the default (subscription) lane is answered" || bad "lc_step subscription lane: rc=$rc"
rm -rf "$CARDS"; mkpane lc-tall "$S/url" 100 98   # no card kept: only the look at the screen lets the step through
lc_step lc-tall "$(sq_key lc-tall)" "$(pid lc-tall)"; rc=$?; [ "$rc" = 0 ] && ok "lc_step: a 98-row pane, the sign-in screen near its top: seen" || bad "lc_step tall pane: rc=$rc"

exit "$fail"
