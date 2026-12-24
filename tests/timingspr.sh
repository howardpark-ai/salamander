#!/usr/bin/env bash
# tests/timingspr.sh: the weekly timings pull request (.github/scripts/timings-pr.sh, run by systemd/sala-timings-refresh.timer; CONTRIBUTING.md, *Timings*).
# Everything runs in a locked temporary folder against a local bare repository standing for the remote, and a stub `gh` on PATH that answers the run logs and the
# pull request calls from files (`pr list` filtered and cut as gh does) and logs every call; no network, nothing of this checkout is written. The push, stale-PR and error paths the script shares with
# regen-pr.sh (.github/scripts/bot-pr.sh) are held by tests/regenpr.sh.
#   1. the gain is over 10%: one branch bot/timings-<short sha>, one commit holding only the timings files by the neutral identity, pushed plainly, one pull
#      request whose body ends `Release: auto`; the run record's line; no worktree or temp folder left
#   2. the record is current: no branch, no pull request, `sala-run-skipped:` with the figures
#   3. the shard counts are tests.yml's: the same record and logs that gain at 2 web shards gain nothing when the matrix says 1
#   4. an open young timings pull request is not doubled; a stale one is closed and replaced; when nothing is to refresh it is left alone
#   5. logs that show no web time, a `gh run list` that fails, a workflow with no matrix: exit 1, nothing pushed
#   6. a time or a --min-gain that is not a finite number is dropped or refused
# Usage: bash tests/timingspr.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d) || exit 1
exec 9>"$T/.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
trap 'rm -rf "$T"' EXIT
export HOME=$T/home; mkdir -p "$HOME" "$T/tmp" "$T/bin"
export TMPDIR=$T/tmp
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@example.invalid GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@example.invalid
SUBJECT="chore: refresh the recorded test times"

# the stub gh: `run list` answers one merge_group run, `run view --log` prints $T/log, `pr list` answers $T/prs.json as gh would, `pr create` and `pr close` are logged
cat > "$T/bin/gh" <<'EOF'
#!/usr/bin/env bash
echo "gh $*" >> "$T/ghcalls"
case "$1 $2" in
    "run list")  [ -e "$T/listfail" ] && { echo "HTTP 502" >&2; exit 1; }; echo '[{"databaseId": 11, "event": "merge_group"}]' ;;
    "run view")  [ -e "$T/meanwhile" ] && cp "$T/meanwhile" "$T/prs.json"; cat "$T/log" ;;   # another run's pull request appears while the logs are read
    "pr list")   python3 -I - "$T/prs.json" "$@" <<'PY'
import json, sys
path, args = sys.argv[1], sys.argv[2:]
opt = lambda name: args[args.index(name) + 1] if name in args else None
rows = [dict({"baseRefName": "main", "isCrossRepository": False}, **r) for r in json.load(open(path))]
rows = [r for r in rows if opt("--head") in (None, r["headRefName"]) and opt("--base") in (None, r["baseRefName"]) and (opt("--state") != "open" or r["state"] == "OPEN")]
rows = sorted(rows, key=lambda r: r["createdAt"], reverse=True)[:int(opt("--limit") or 30)]
print(json.dumps([{k: r[k] for k in opt("--json").split(",")} for r in rows]))
PY
        ;;
    "pr create") [ -e "$T/createfail" ] && { echo "HTTP 502" >&2; exit 1; }
                 while [ $# -gt 0 ]; do [ "$1" = --body-file ] && cp "$2" "$T/lastbody"; shift; done
                 echo "https://github.com/o/r/pull/77" ;;
    "pr close")  : ;;
    *)           echo "unexpected gh $*" >> "$T/ghbad"; exit 1 ;;
esac
EOF
chmod +x "$T/bin/gh"
export PATH="$T/bin:$PATH" T
export TIMINGS_REPO=o/r TIMINGS_PUSH_PAUSE=0

# the log of the queue run: four web files, 100 s, 10 s, 100 s, 10 s, as pytest's progress lines show them (no suite reaches 20, so the suites are added per case)
weblog() {  # <seconds of a> <b> <c> <d>
    local t=0 f
    line() { printf 'web-shard (1)\tpytest\t2026-01-01T%02d:%02d:%02d.0000000Z %s\n' $((t / 3600)) $((t / 60 % 60)) $((t % 60)) "$1"; }
    line "collected 4 items"
    for f in a b c d; do t=$((t + $1)); shift; line "tests/test_$f.py .    [ 50%]"; done
}
suitelog() {  # 20 suites of 5 s each
    local i
    for i in $(seq -w 1 20); do printf 'suites-shard (1)\trun\t2026-01-01T00:00:00.0000000Z ════ tests/s%s.sh (pass, 5s)\n' "$i"; done
}
record() {  # <file> <key> <seconds>…
    local path=$1 sep=""; shift
    { printf '{"version": 1, "unit": "seconds", "timings": {'
      while [ $# -ge 2 ]; do printf '%s"%s": %s' "$sep" "$1" "$2"; sep=", "; shift 2; done
      printf '}}\n'; } > "$path"
}
workflow() {  # <web matrix>
    printf 'jobs:\n  suites-shard:\n    strategy:\n      matrix:\n        shard: [1, 2]\n  web-shard:\n    strategy:\n      matrix:\n        shard: [%s]\n  web:\n    needs: web-shard\n' "$1" > .github/workflows/tests.yml
}

# a fixture: a bare repo "remote.git" with main, and a work clone "w". The web record says a and b are the slow files, so two shards get a+c and b+d by the
# logs' real times (200 s and 20 s); the refreshed record pairs a slow file with a fast one (110 s and 110 s). The suites' record is current.
mkfx() {  # <name> [<web matrix>]
    F=$T/$1; rm -rf "$F"; mkdir -p "$F"
    git init -q --bare -b main "$F/remote.git"
    git clone -q "$F/remote.git" "$F/w" 2>/dev/null
    ( cd "$F/w" || exit 1
      git checkout -q -b main
      mkdir -p .github/scripts .github/workflows tests web/tests
      for f in timings-pr.sh bot-pr.sh update_timings.py deal.py; do cp "$ROOT/.github/scripts/$f" .github/scripts/; done
      cp "$ROOT/tests/run.sh" tests/
      for i in $(seq -w 1 20); do echo true > "tests/s$i.sh"; done
      touch web/tests/test_{a,b,c,d}.py
      workflow "${2:-1, 2}"
      record tests/timings.json tests/s01.sh 5
      record web/tests/timings.json tests/test_a.py 100 tests/test_b.py 90 tests/test_c.py 9 tests/test_d.py 10
      git add -A; git commit -q -m fixture; git push -q origin main 2>/dev/null )
    { weblog 100 10 100 10; suitelog; } > "$T/log"
    : > "$T/ghcalls"; rm -f "$T/ghbad" "$T/lastbody" "$T/listfail" "$T/meanwhile" "$T/createfail"; echo '[]' > "$T/prs.json"
}
job() { ( cd "$F/w" && bash .github/scripts/timings-pr.sh origin 2>&1 ); }   # sets $?: use `out=$(job); rc=$?`
branches() { git -C "$F/remote.git" for-each-ref --format='%(refname:short)' 'refs/heads/bot/*' | tr '\n' ' '; }
creates() { grep -c '^gh pr create' "$T/ghcalls" || true; }
open_pr() {  # <number> <hours old>
    echo "[{\"number\":$1,\"state\":\"OPEN\",\"headRefName\":\"bot/timings-old\",\"isCrossRepository\":false,\"createdAt\":\"$(date -u -d "@$(($(date +%s) - $2 * 3600))" +%FT%TZ)\"}]" > "$T/prs.json"
}
leftovers() { { git -C "$F/w" worktree list | tail -n +2; ls -A "$T/tmp"; } | tr '\n' ' '; }

echo "== 1. over the threshold: one pull request"
mkfx c1
short=$(git -C "$F/remote.git" rev-parse --short main); main_before=$(git -C "$F/remote.git" rev-parse main)
out=$(job); rc=$?
b=bot/timings-$short
[ "$rc" = 0 ] && has "$out" "sala-run-summary: opened PR #77" && ok "it opens the pull request and says so to the run record" || bad "rc=$rc: $out"
[ "$(creates)" = 1 ] && grep -q "pr create --repo o/r --base main --head $b --title $SUBJECT" "$T/ghcalls" && ok "one gh pr create, from $b" || bad "calls: $(cat "$T/ghcalls")"
[ "$(git -C "$F/remote.git" diff --name-only "$main_before" "$b" 2>/dev/null)" = web/tests/timings.json ] && ok "the commit holds only the record that gains (the current suites record is left)" || bad "changed: $(git -C "$F/remote.git" diff --name-only "$main_before" "$b" 2>&1)"
[ "$(git -C "$F/remote.git" log -1 --format='%ae %ce' "$b" 2>/dev/null)" = "noreply@example.invalid noreply@example.invalid" ] && [ "$(git -C "$F/remote.git" rev-parse main)" = "$main_before" ] \
    && ok "by the neutral identity, main untouched" || bad "identity or main: $(git -C "$F/remote.git" log -1 --format='%ae %ce' "$b" 2>&1)"
body=$(cat "$T/lastbody" 2>/dev/null)
[ "$(grep '^## ' "$T/lastbody" 2>/dev/null | tr '\n' '|')" = "## Why|## What changed|## Scope|## Verification|" ] && [ "$(tail -n 1 "$T/lastbody")" = "Release: auto" ] && ok "the body's sections, ending Release: auto" || bad "body: $body"
has "$body" "web: slowest of 2 shards 200 s -> 110 s (45.0% less): refreshed" && ok "the body carries the figures at the matrix's two web shards" || bad "body: $body"
[ -z "$(leftovers)" ] && [ ! -e "$T/ghbad" ] && ok "no worktree or temp folder left, no other gh call" || bad "left: $(leftovers) $(cat "$T/ghbad" 2>/dev/null)"

echo "== 2. the record is current: nothing is made"
mkfx c2
( cd "$F/w" && record web/tests/timings.json tests/test_a.py 100 tests/test_b.py 10 tests/test_c.py 100 tests/test_d.py 10 && git commit -qam current && git push -q origin main 2>/dev/null )
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "sala-run-skipped: nothing to refresh: " && has "$out" "web: slowest of 2 shards 110 s -> 110 s (0.0% less): kept" && ok "skipped, with the figures" || bad "rc=$rc: $out"
[ "$(creates)" = 0 ] && [ -z "$(branches)" ] && [ -z "$(leftovers)" ] && ok "no branch, no pull request, nothing left" || bad "branches: $(branches) left: $(leftovers)"

echo "== 3. the shard counts are the workflow's"
mkfx c3 "1"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "web: slowest of 1 shards 220 s -> 220 s" && [ "$(creates)" = 0 ] && ok "with one web shard in the matrix the same logs gain nothing" || bad "rc=$rc: $out"

echo "== 4. one open timings pull request at a time"
mkfx c4; open_pr 5 1
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "skipped: PR #5 (bot/timings-old) is already open" && [ "$(creates)" = 0 ] && [ -z "$(branches)" ] && ok "a young one is not doubled" || bad "rc=$rc: $out"
open_pr 5 170
out=$(job); rc=$?
[ "$rc" = 0 ] && grep -q '^gh pr close 5 ' "$T/ghcalls" && [ "$(creates)" = 1 ] && ok "a stale one is closed and replaced" || bad "rc=$rc: $out $(cat "$T/ghcalls")"
mkfx c4b "1"; open_pr 5 170
out=$(job); rc=$?
[ "$rc" = 0 ] && ! grep -q '^gh pr close' "$T/ghcalls" && ok "nothing to refresh: the open one is left alone" || bad "rc=$rc: $(cat "$T/ghcalls")"

mkfx c4c; open_pr 5 1; mv "$T/prs.json" "$T/meanwhile"; echo '[]' > "$T/prs.json"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "skipped: PR #5" && [ "$(creates)" = 0 ] && [ -z "$(branches)" ] && ok "one opened while the logs were read: nothing is pushed or opened" || bad "rc=$rc: $out"
mkfx c4d; open_pr 5 1; mv "$T/prs.json" "$T/after-push"; echo '[]' > "$T/prs.json"
printf '#!/bin/sh\ncp "%s" "%s"\n' "$T/after-push" "$T/prs.json" > "$F/remote.git/hooks/post-receive"; chmod +x "$F/remote.git/hooks/post-receive"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "skipped: PR #5" && [ "$(creates)" = 0 ] && ok "one opened during the push: no second one is opened" || bad "rc=$rc: $out"
[ -z "$(branches)" ] && ok "(and the pushed branch, which has no pull request, is deleted)" || bad "branches: $(branches)"
mkfx c4e; open_pr 5 1; b=bot/timings-$(git -C "$F/remote.git" rev-parse --short main)
sed "s#bot/timings-old#$b#" "$T/prs.json" > "$T/after-push"; echo '[]' > "$T/prs.json"
printf '#!/bin/sh\ncp "%s" "%s"\n' "$T/after-push" "$T/prs.json" > "$F/remote.git/hooks/post-receive"; chmod +x "$F/remote.git/hooks/post-receive"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "skipped: PR #5" && [ "$(branches)" = "$b " ] && ok "another run's pull request of this very branch keeps the branch" || bad "rc=$rc: $out $(branches)"
mkfx c4f; touch "$T/createfail"
out=$(job); rc=$?
[ "$rc" = 1 ] && has "$out" "gh pr create failed" && [ -z "$(branches)" ] && [ -z "$(leftovers)" ] && ok "a pull request that cannot be opened leaves no branch" || bad "rc=$rc: $out $(branches)"

echo "== 5. it fails loudly and pushes nothing"
mkfx c5; suitelog > "$T/log"
out=$(job); rc=$?
[ "$rc" = 1 ] && has "$out" "no log showed web" && [ -z "$(branches)" ] && ok "logs that show no web time" || bad "rc=$rc: $out"
mkfx c5b; touch "$T/listfail"
out=$(job); rc=$?
[ "$rc" = 1 ] && has "$out" "gh run list failed" && [ -z "$(branches)" ] && ok "a gh run list that fails" || bad "rc=$rc: $out"
mkfx c5c; ( cd "$F/w" && echo 'jobs: {}' > .github/workflows/tests.yml && git commit -qam nomatrix && git push -q origin main 2>/dev/null )
out=$(job); rc=$?
[ "$rc" = 1 ] && has "$out" "matrix in the suites-shard job" && [ -z "$(branches)" ] && [ -z "$(leftovers)" ] && ok "a workflow with no shard matrix" || bad "rc=$rc: $out"

echo "== 6. a time that is no finite number is never recorded"
mkfx c6
{ suitelog; printf 'suites-shard (1)\trun\t2026-01-01T00:00:00.0000000Z ════ tests/s01.sh (pass, %ss)\n' "$(printf '9%.0s' $(seq 400))"; } > "$T/inf.log"
out=$(cd "$F/w" && python3 -I -B .github/scripts/update_timings.py --from-logs "$T/inf.log" 2>&1); rc=$?
[ "$rc" = 0 ] && ! grep -q Infinity "$F/w/tests/timings.json" && ok "a pass line too long to be finite is dropped" || bad "rc=$rc: $out $(head -c 300 "$F/w/tests/timings.json")"
out=$(cd "$F/w" && python3 -I -B .github/scripts/update_timings.py --from-logs "$T/inf.log" --min-gain nan 2>&1); rc=$?
[ "$rc" = 2 ] && has "$out" "finite" && ok "--min-gain nan is refused" || bad "rc=$rc: $out"

[ "$fail" = 0 ] && echo "timingspr: all passed" || echo "timingspr: FAILED"
exit "$fail"
