#!/usr/bin/env bash
# .github/scripts/after-release.sh, what the release engine runs after a deploy ([deploy] after_cmd in release.toml;
# tests/release.sh checks that the engine starts it). Two things: the live guard (a fast-lane change must show on the live
# page, else a revert PR is opened, never merged), then .github/scripts/regen-pr.sh (a fake here; tests/regenpr.sh holds
# what it does). A throwaway checkout with a local bare origin; gh, curl, the origin's URL and stackshot's client are
# fakes: no network, no live page, no real pull request.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
. "$ROOT/tests/lib.sh"
lib_r stackshot-path.sh; export LIB_STACKSHOT_PATH=$LIB_FILE
for v in $(compgen -e | grep -E '^(RELEASE_|REGEN_|STACKSHOT_|SALA_(DEPLOY|LIVE_GUARD|LOG_DIR|CONFIG|STACKSHOT_DIR|WEB_SOCKET))'); do unset "$v"; done
T="$(mktemp -d)"
HOLDER=""
trap '[ -z "$HOLDER" ] || kill "$HOLDER" 2>/dev/null; rm -rf "$T"' EXIT
exec {TLOCK}<"$T"; flock -s "$TLOCK"
export HOME="$T/home" FAKE_DIR="$T/fake"; mkdir -p "$HOME" "$FAKE_DIR"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid
export XDG_STATE_HOME="$HOME/state" SALA_WEB_SOCKET="$HOME/sala-web.sock" SALA_LIVE_GUARD_TRIES=2 SALA_LIVE_GUARD_SLEEP=0
REAL_GIT="$(command -v git)"; export REAL_GIT UNKNOWN="$T/gh.unknown"

# --- the fakes ----------------------------------------------------------------------------------------------------------
BIN="$T/bin"; mkdir -p "$BIN"
cat > "$T/client.py" <<'PY'
import os, sys
open(os.environ["FAKE_DIR"] + "/client.log", "a").write(" ".join(a.replace("\n", " ") for a in sys.argv[1:]) + "\n")
PY
export STACKSHOT_CLIENT="$T/client.py"
cat > "$BIN/gh" <<'SH'
#!/bin/bash
echo "gh $*" >> "$FAKE_DIR/calls"
case "$1 $2" in
    "pr view") [ ! -e "$FAKE_DIR/viewfail" ] || exit 1; printf '{"mergeCommit": {"oid": "%s"}}\n' "$(cat "$FAKE_DIR/mergeoid")" ;;
    "pr list") cat "$FAKE_DIR/prlist" 2>/dev/null; exit 0 ;;
    "pr create") [ ! -e "$FAKE_DIR/createfail" ] || { echo "GraphQL: something went wrong" >&2; exit 1; }
        while [ $# -gt 0 ]; do [ "$1" != --body-file ] || cp "$2" "$FAKE_DIR/prbody"; shift; done
        echo https://github.com/o/r/pull/900 ;;
    *) echo "$*" >> "$UNKNOWN"; exit 1 ;;
esac
SH
cat > "$BIN/curl" <<'SH'
#!/bin/bash
# the live page over its socket: GET / and /static/<name> answer with $FAKE_DIR/served.ROOT and served.<name> (404 when
# absent; status.<name> overrides it); curlfail makes curl itself fail; first.<name> is served instead for the first
# firstn.<name> asks (a page that is wrong for a while, then right)
echo "curl $*" >> "$FAKE_DIR/curlcalls"
[ ! -e "$FAKE_DIR/curlfail" ] || exit 7
out=/dev/null; url=
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift ;; --max-time|--unix-socket|-w) shift ;; http*) url="$1" ;; esac; shift; done
p="${url#http://localhost}"; if [ "$p" = / ]; then n=ROOT; else n="${p#/static/}"; fi
src="$FAKE_DIR/served.$n"
if [ -f "$FAKE_DIR/firstn.$n" ] && [ "$(cat "$FAKE_DIR/firstn.$n")" -gt 0 ]; then echo $(( $(cat "$FAKE_DIR/firstn.$n") - 1 )) > "$FAKE_DIR/firstn.$n"; src="$FAKE_DIR/first.$n"; fi
code=200; [ -f "$src" ] && cat "$src" > "$out" || { : > "$out"; code=404; }
[ ! -f "$FAKE_DIR/status.$n" ] || code="$(cat "$FAKE_DIR/status.$n")"
printf '%s' "$code"
SH
cat > "$BIN/git" <<'SH'
#!/bin/bash
# the checkout's origin is a local folder; the script is told it is a GitHub repository
[ "$*" = "remote get-url origin" ] && { echo https://github.com/o/r.git; exit 0; }
exec "$REAL_GIT" "$@"
SH
cat > "$BIN/sleep" <<'SH'
#!/bin/bash
# with $FAKE_DIR/stop-the-script, the script is stopped between two looks, as a stopped unit would be: TERM to the caller,
# by its PID, and only when that is a bash running after-release.sh
if [ -e "$FAKE_DIR/stop-the-script" ] && tr '\0' ' ' < "/proc/$PPID/cmdline" | grep -q 'after-release\.sh'; then kill -TERM "$PPID"; fi
exec /bin/sleep 0.05
SH
chmod +x "$BIN"/*
export PATH="$BIN:$PATH"

# --- the production checkout ----------------------------------------------------------------------------------------------
CO="$T/co"; ORIGIN="$T/origin.git"
CSS=web/src/sala_web/static/style.css; I18N=web/src/sala_web/static/i18n-en.js
g() { "$REAL_GIT" -C "$CO" "$@"; }
mkdir -p "$CO/lib" "$CO/.github/scripts" "$CO/tests" "$CO/web/src/sala_web/static" "$CO/docs"
"$REAL_GIT" init -q -b main "$CO"
cp "$ROOT/release.sh" "$CO/"; cp "$LIB_STACKSHOT_PATH" "$CO/lib/"
cp "$ROOT/.github/scripts/after-release.sh" "$ROOT/.github/scripts/fastlane.py" "$CO/.github/scripts/"
printf '[report]\nto = "pages/demo"\n' > "$CO/release.toml"   # the guard's messages go where it says
printf '#!/usr/bin/env bash\necho "regen $*" >> "$FAKE_DIR/calls"\n' > "$CO/.github/scripts/regen-pr.sh"
# fastlane.py reads tests/suites.map at the merge's first parent
printf 'suite destination docs/note.md\nnone web/src/sala_web/static/*.css web/src/sala_web/static/i18n-*.js\n' > "$CO/tests/suites.map"
printf 'a{color:#000}\n' > "$CO/$CSS"; printf 'window.X = {\n  "a.b": "one"\n};\n' > "$CO/$I18N"; printf 'note\n' > "$CO/docs/note.md"; printf 'x = 1\n' > "$CO/web/src/sala_web/app.py"
g add -A; g commit -qm base; g remote add origin "$ORIGIN"

fresh_origin() { rm -rf "$ORIGIN"; "$REAL_GIT" init -q --bare -b main "$ORIGIN"; g push -q origin main; }
mkchange() {  # <css|i18n|py|docs> <pr> [owner/branch]: merge such a change into main as GitHub would; sets F (the file) and MERGE
    local kind="$1" n="$2" from="${3:-o/b$2}" body
    case "$kind" in
        css) F=$CSS; body="a{color:#$n}" ;;
        i18n) F=$I18N; body=$'window.X = {\n  "a.b": "one",\n  "n.'"$n"'": "two"\n};' ;;
        py) F=web/src/sala_web/app.py; body="x = $n" ;;
        docs) F=docs/note.md; body="note $n" ;;
    esac
    g checkout -q -b "b$n" main; printf '%s\n' "$body" > "$CO/$F"; g add -- "$F"; g commit -qm "change $n"
    g checkout -q main; g merge -q --no-ff -m "Merge pull request #$n from $from" -m "change number $n" "b$n"
    MERGE="$(g rev-parse HEAD)"; fresh_origin
}
later() { printf '%s\n' "$1" > "$CO/$F"; g add -- "$F"; g commit -qm "a later change"; g push -q origin main; }   # <content>: a later commit on main writes $F
setup() {  # fresh fake answers: GitHub names $MERGE as the PR's merge commit, and the page serves it
    rm -rf "$FAKE_DIR"; mkdir -p "$FAKE_DIR"
    echo "$MERGE" > "$FAKE_DIR/mergeoid"
    printf '<html>\n' > "$FAKE_DIR/served.ROOT"; g show "$MERGE:$F" > "$FAKE_DIR/served.${F##*/}"
}
stale() { g show "$MERGE^1:$F" > "$FAKE_DIR/served.${F##*/}"; }   # the page still serves what was there before the PR
after() {  # <pr> [RELEASE_CHANGED] [RELEASE_COMMIT] → $out, $rc: run as the engine runs it
    out="$(cd "$CO" && RELEASE_PR="$1" RELEASE_CHANGED="${2-aaaaaaa..bbbbbbb, 1 commit(s)}" RELEASE_COMMIT="${3-$(g rev-parse HEAD)}" bash .github/scripts/after-release.sh 2>&1)"; rc=$?
}
calls() { cat "$FAKE_DIR/calls" 2>/dev/null; }
msgs() { cat "$FAKE_DIR/client.log" 2>/dev/null; }
nmsgs() { msgs | grep -c . || true; }
created() { calls | grep -c '^gh pr create' || true; }
curls() { grep -c '^curl' "$FAKE_DIR/curlcalls" 2>/dev/null || true; }
asked() { [ -e "$FAKE_DIR/curlcalls" ]; }
regen_ran() { calls | grep -qx 'regen origin'; }
reverts() { "$REAL_GIT" -C "$ORIGIN" for-each-ref --format='%(refname:short)' refs/heads/revert; }
left() { echo "$(g worktree list | wc -l) $(ls "$XDG_STATE_HOME/salamander/releases" 2>/dev/null | grep -c '^live-guard-')"; }   # "1 0": nothing left behind

echo "== a fast-lane change the live page serves"
mkchange css 201; setup; after 201
[ "$rc" = 0 ] && [ "$(grep -c 'live guard: ok' <<<"$out")" = 1 ] && [ "$(created)" = 0 ] && [ -z "$(reverts)" ] && [ "$(nmsgs)" = 0 ] && [ "$(left)" = "1 0" ] \
    && ok "css whose served bytes match: one 'live guard: ok' line, no PR, no message, nothing left behind" || bad "match: rc=$rc left=$(left) $(calls) $out"
grep -qF -- "--unix-socket $SALA_WEB_SOCKET" "$FAKE_DIR/curlcalls" && grep -qF -- "--max-time 10" "$FAKE_DIR/curlcalls" && has "$out" "style.css adds: #201" \
    && ok "the page is asked over sala-web's socket, and the log lists the color the change added" || bad "ask: $(cat "$FAKE_DIR/curlcalls") $out"
has "$(calls)" "gh pr view 201 --repo o/r --json mergeCommit" && regen_ran && ok "the PR's merge commit is asked of GitHub, and regen-pr.sh runs after the check" || bad "calls: $(calls)"
mkchange i18n 202; setup; after 202
[ "$rc" = 0 ] && has "$out" "live guard: ok" && [[ $out == *"i18n-en.js adds: "*"n.202"* ]] &&[ "$(created)" = 0 ] && ok "a translation file that matches: ok, the added key listed" || bad "i18n: rc=$rc $out"

echo "== a fast-lane change the live page does not serve: a revert PR, never merged"
mkchange css 203; setup; stale; after 203; B="$("$REAL_GIT" -C "$ORIGIN" rev-parse -q --verify refs/heads/revert/pr-203)"
[ "$rc" = 0 ] && [ -n "$B" ] && [ "$(created)" = 1 ] && has "$(calls)" "gh pr create --repo o/r --base main --head revert/pr-203 --title revert: PR #203 failed the live check" && ! has "$(calls)" "pr merge" \
    && [ "$(left)" = "1 0" ] && regen_ran && ok "the revert branch is pushed and one PR opened; nothing merged; regen-pr.sh still runs" || bad "differ: rc=$rc left=$(left) $(calls) $out"
[ "$(nmsgs)" = 1 ] && has "$(msgs)" "message pages/demo [release] PR #203 failed the live check after its fast-lane deploy: the page does not serve it. Revert PR https://github.com/o/r/pull/900 opened; nothing was merged or released" \
    && ok "one message, to release.toml's report target, with the revert PR's address" || bad "message: $(msgs)"
[ "$("$REAL_GIT" -C "$ORIGIN" show "$B:$F")" = "$(g show "$MERGE^1:$F")" ] && [ "$("$REAL_GIT" -C "$ORIGIN" rev-parse main)" = "$MERGE" ] && [ "$("$REAL_GIT" -C "$ORIGIN" rev-list --count "$MERGE..$B")" = 1 ] \
    && ok "the branch is main plus one revert of the merge; main is untouched" || bad "revert content: $("$REAL_GIT" -C "$ORIGIN" log --oneline -3 "$B")"
BODY="$(cat "$FAKE_DIR/prbody")"; HW="$(g show "$MERGE:$F" | sha256sum | cut -c1-12)"
[ "$(grep -c '' <<<"$BODY")" -le 40 ] && [ "$(tail -n 1 <<<"$BODY")" = "Release: auto" ] && [ "$(grep '^## ' <<<"$BODY" | paste -sd,)" = "## Why,## What changed,## Verification" ] && has "$BODY" "$F: expected sha256 $HW, served " \
    && ok "the PR body: short, Why / What changed / Verification, the file and its hashes, ends with 'Release: auto'" || bad "body: $BODY"
setup; stale; after 203
[ "$rc" = 0 ] && [ "$(created)" = 0 ] && [ "$(nmsgs)" = 0 ] && has "$out" "revert/pr-203 already exists on origin, no second revert PR opened" && ok "the same failure again: the branch exists, nothing opened" || bad "twice: rc=$rc $out"
"$REAL_GIT" -C "$ORIGIN" branch -q -D revert/pr-203; setup; stale; echo "https://github.com/o/r/pull/77" > "$FAKE_DIR/prlist"; after 203
[ "$rc" = 0 ] && [ "$(created)" = 0 ] && [ -z "$(reverts)" ] && has "$out" "an open PR from revert/pr-203 exists already (https://github.com/o/r/pull/77)" && ok "an open PR from that branch: nothing pushed or opened" || bad "open PR: rc=$rc $out"
mkchange css 216 some-owner/some-branch; setup; stale; after 216; RMSG="$("$REAL_GIT" -C "$ORIGIN" log -1 --format=%B revert/pr-216 2>/dev/null)"
[ "$(head -1 <<<"$RMSG")" = "revert: PR #216 failed the live check" ] && has "$RMSG" "Reverts the merge of PR #216." && ! has "$RMSG" some-owner && ! has "$RMSG" some-branch && ! has "$RMSG" "$MERGE" && [ -z "$(g config --get user.name)" ] \
    && ok "the revert commit names the PR number only (no owner, branch or commit), and no git identity is written" || bad "revert message: [$RMSG] $out"

echo "== a long answer from fastlane.py: the match is early and much follows it"
mkchange css 224; setup; cp "$CO/.github/scripts/fastlane.py" "$T/fastlane.real.py"
printf 'print("fast=true")\nprint("css=x\\n" * 200000)\n' > "$CO/.github/scripts/fastlane.py"   # far more than a pipe holds
after 224
cp "$T/fastlane.real.py" "$CO/.github/scripts/fastlane.py"
[ "$rc" = 0 ] && has "$out" "live guard: ok" && asked && ok "still read as a fast-lane change: the live page is checked" || bad "long answer: rc=$rc ${out:0:600}"

echo "== changes there is nothing live to check for"
mkchange py 204; setup; after 204
[ "$rc" = 0 ] && has "$out" "live guard: PR #204 is not a fast-lane change, skipped" && ! asked && [ "$(created)" = 0 ] && regen_ran && ok "a .py change: skipped, the page never asked, regen-pr.sh runs" || bad "py: rc=$rc $out"
mkchange docs 205; setup; after 205
[ "$rc" = 0 ] && has "$out" "touches no stylesheet or i18n file, so nothing live to check" && ! asked && [ "$(created)" = 0 ] && ok "a docs-only change: nothing live to check" || bad "docs: rc=$rc $out"
mkchange css 206; setup; stale; SALA_LIVE_GUARD=off after 206
[ "$rc" = 0 ] && has "$out" "live guard: skipped (SALA_LIVE_GUARD=off)" && ! asked && [ "$(created)" = 0 ] && regen_ran && ok "SALA_LIVE_GUARD=off: nothing asked or opened, regen-pr.sh runs" || bad "off: rc=$rc $out"
setup; stale; after 206 nothing
[ "$rc" = 0 ] && has "$out" "the deploy changed nothing: no live check, no regeneration" && ! asked && [ -z "$(calls)" ] && ok "a deploy that changed nothing: no check, no regeneration, GitHub not asked" || bad "nothing: rc=$rc $(calls) $out"

echo "== a page that does not answer"
mkchange css 207; setup; : > "$FAKE_DIR/curlfail"; after 207
[ "$rc" = 0 ] && [ "$(curls)" = 6 ] && [ "$(created)" = 1 ] && has "$out" "after 2 look(s)" && has "$out" "GET / answered nothing" && ok "no answer: two looks and one more under the deploy lock, then the revert PR" || bad "curlfail: rc=$rc curls=$(curls) $out"
mkchange css 208; setup; echo 500 > "$FAKE_DIR/status.ROOT"; after 208
[ "$rc" = 0 ] && has "$out" "GET / answered 500 (expected 200)" && [ "$(created)" = 1 ] && ok "GET / answering 500 fails the check even when the file matches" || bad "500: rc=$rc $out"

echo "== a revert that cannot be made or opened"
mkchange css 210; later 'a{color:#later}'; setup; stale; after 210
[ "$rc" = 0 ] && [ -z "$(reverts)" ] && [ "$(created)" = 0 ] && has "$out" "does not apply cleanly on main" && [ "$(nmsgs)" = 1 ] && has "$(msgs)" "does not apply cleanly" && [ "$(left)" = "1 0" ] && [ -z "$(g status --porcelain)" ] \
    && ok "a conflict: aborted, no branch or PR, one message, nothing left behind" || bad "conflict: rc=$rc left=$(left) $(msgs) $out"
mkchange css 211; setup; stale; : > "$FAKE_DIR/createfail"; after 211
[ "$rc" = 0 ] && has "$out" "revert/pr-211 is pushed but the PR was not created" && [ "$(nmsgs)" = 1 ] && has "$(msgs)" "branch revert/pr-211 is pushed" && [ "$(left)" = "1 0" ] && ok "gh pr create failing: one message names the pushed branch" || bad "createfail: rc=$rc $(msgs) $out"

echo "== the reference is the checkout's HEAD, and the revert waits for the deploy lock"
LK="$HOME/.claude/deploy.lock"; mkdir -p "$HOME/.claude"
lock_free() { flock -n "$LK" true; }
mkchange css 214; later 'a{color:#moved214}'; setup; g show "HEAD:$F" > "$FAKE_DIR/served.style.css"; after 214
[ "$rc" = 0 ] && has "$out" "live guard: ok" && [ -z "$(reverts)" ] && ok "a later commit moved the file and the page serves that: ok" || bad "moved: rc=$rc $out"
setup; g show "HEAD:$F" > "$FAKE_DIR/served.style.css"; g show "$MERGE:$F" > "$FAKE_DIR/first.style.css"; echo 2 > "$FAKE_DIR/firstn.style.css"; after 214
[ "$rc" = 0 ] && has "$out" "ok after a second look under the deploy lock" && [ "$(curls)" = 6 ] && [ -z "$(reverts)" ] && lock_free && ok "wrong for two looks, right under the lock: no PR, the lock let go" || bad "second look: rc=$rc curls=$(curls) $out"
mkchange css 215; setup; stale
( exec 8>"$LK"; flock 8; exec /bin/sleep 120 ) & HOLDER=$!
for _ in $(seq 200); do [ -e "$LK" ] && ! lock_free && break; /bin/sleep 0.05; done
SALA_LIVE_GUARD_LOCK_WAIT=1 after 215
kill "$HOLDER" 2>/dev/null; wait "$HOLDER" 2>/dev/null; HOLDER=""
[ "$rc" = 0 ] && has "$out" "was not free within 1 s, so a deploy is running: no revert PR opened" && [ -z "$(reverts)" ] && [ "$(created)" = 0 ] && [ "$(nmsgs)" = 1 ] && has "$(msgs)" "but a deploy was running" && [ "$(left)" = "1 0" ] \
    && ok "the deploy lock held through the wait: no PR, one message" || bad "lock held: rc=$rc $(msgs) $out"
setup; stale; after 215
[ "$rc" = 0 ] && has "$out" "still failing under the deploy lock" && [ "$(created)" = 1 ] && lock_free && ok "still wrong under the lock: the revert PR, and the lock is free afterwards" || bad "still failing: rc=$rc $out"

echo "== a checkout that no longer holds the change"
mkchange css 217; g rm -q "$F"; g commit -qm "a later commit removes the stylesheet"; setup; after 217
[ "$rc" = 0 ] && has "$out" "none of the touched files is left at the checkout's HEAD, skipped" && ! asked && [ "$(created)" = 0 ] && ok "the file is gone at HEAD: skipped" || bad "gone: rc=$rc $out"
g revert -n HEAD >/dev/null && g commit -qm "the stylesheet is back"
mkchange css 218; setup; g reset -q --hard "$MERGE^1"; after 218
[ "$rc" = 0 ] && has "$out" "live guard: the checkout no longer contains ${MERGE:0:7}, skipped" && ! asked && [ "$(created)" = 0 ] && ok "rolled back off the merge commit: skipped" || bad "rolled back: rc=$rc $out"

echo "== one deploy that carried two merged PRs: both are checked (the second one's own release deploys nothing)"
mkchange i18n 220; A="$MERGE"; AF="$F"; mkchange css 221
setup; echo "$A" > "$FAKE_DIR/mergeoid"; g show "HEAD:$AF" > "$FAKE_DIR/served.${AF##*/}"; stale; after 220
[ "$rc" = 0 ] && [ "$(grep -c 'live guard: ok' <<<"$out")" = 1 ] && [ "$(reverts)" = revert/pr-221 ] && [ "$(created)" = 1 ] && ok "the release of #220 deployed #221 too: #221 is checked and its revert PR opened" || bad "range: rc=$rc reverts=$(reverts) $out"
fresh_origin; setup; echo "$A" > "$FAKE_DIR/mergeoid"; g show "HEAD:$AF" > "$FAKE_DIR/served.${AF##*/}"; stale; after 220 "aaaaaaa..${A:0:7}" "$A"
[ "$rc" = 0 ] && [ -z "$(reverts)" ] && ! has "$out" "#221" && ok "a deploy that stopped at #220's merge: only #220 is checked" || bad "own only: rc=$rc $out"

echo "== GitHub cannot name the merge commit"
mkchange css 222; setup; : > "$FAKE_DIR/viewfail"; after 222
[ "$rc" = 0 ] && has "$out" "live guard: ok" && [ "$(calls | grep -c '^gh pr view')" = 3 ] && ok "three tries, then the checkout's own merge commit for that PR" || bad "fallback: rc=$rc $(calls) $out"
setup; : > "$FAKE_DIR/viewfail"; after 999
[ "$rc" = 0 ] && has "$out" "neither GitHub nor this checkout names the merge commit of PR #999, skipped" && regen_ran && ok "neither knows it: the check is skipped with one line, regen-pr.sh runs" || bad "unknown PR: rc=$rc $out"
setup; after ""
[ "$rc" = 2 ] && has "$out" "RELEASE_PR is not a pull request number" && [ -z "$(calls)" ] && ok "run with no PR number: one line, exit 2, nothing done" || bad "no PR: rc=$rc $out"

echo "== the script stops before the live check is done: it says so itself"
mkchange css 223; setup; stale; : > "$FAKE_DIR/stop-the-script"; after 223
[ "$rc" = 143 ] && [ "$(created)" = 0 ] && ! regen_ran && [ "$(left)" = "1 0" ] && ok "stopped between two looks: no revert PR, no regeneration, nothing left behind" || bad "stopped: rc=$rc left=$(left) $(calls) $out"
[ "$(nmsgs)" = 1 ] && has "$(msgs)" "message pages/demo [release] PR #223: the step after its deploy stopped unexpectedly (exit 143) before the live check was done" && has "$(msgs)" "release.sh --live-guard <merge commit> 223" && has "$(msgs)" "after-223.log --sender release" \
    && ok "one message, to release.toml's report target: how it ended, the command to check by hand, the log" || bad "stopped message: $(msgs) $out"

echo "== by hand: ./release.sh --live-guard (needs no release engine)"
byhand() { out="$(SALA_STACKSHOT_DIR="$T/nowhere" bash "$CO/release.sh" --live-guard "$@" 2>&1)"; rc=$?; }
mkchange css 212; setup; stale; byhand --dry-run "$MERGE"
[ "$rc" = 0 ] && has "$out" "dry run: would push revert/pr-212 " && has "$out" "nothing pushed or created" && [ -z "$(reverts)" ] && [ "$(created)" = 0 ] && [ "$(nmsgs)" = 0 ] && [ "$(left)" = "1 0" ] \
    && ok "--dry-run says what it would push and open, and does neither" || bad "dry: rc=$rc $out"
setup; byhand "$MERGE" 212
[ "$rc" = 0 ] && has "$out" "live guard: ok" && [ "$(created)" = 0 ] && ! regen_ran && ok "on a change that is live: ok, and no regeneration by hand" || bad "by hand: rc=$rc $out"
byhand no-such-commit
[ "$rc" = 2 ] && has "$out" "usage: release.sh --live-guard [--dry-run] <merge commit> [<pr>]" && ok "an unknown commit: the usage line, exit 2" || bad "usage: rc=$rc $out"
byhand "$MERGE^2"
[ "$rc" = 2 ] && has "$out" "no PR number in the subject" && ok "a commit that names no PR: asked for the number, exit 2" || bad "no number: rc=$rc $out"

[ ! -e "$UNKNOWN" ] && ok "every gh call is one the fake knows" || bad "gh calls the fake does not know: $(head -3 "$UNKNOWN")"
[ "$fail" = 0 ]
