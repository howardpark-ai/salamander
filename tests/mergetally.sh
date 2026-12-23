#!/usr/bin/env bash
# `salamander merge-tally` (lib/mergetally.sh, lib/mergetally.py), run through the real verb against a temporary folder of made-up pr-N.log files and a fake `gh`
# on PATH that logs every call and answers from files in $FAKE_DIR. No network, no real release log. Kept because the owner reads this table to tell whether merges keep
# pace with the requirements sent, and `--append-yesterday` writes its row to a file for good: a wrong day (KST against UTC), a merge counted twice, or a closed PR left in the
# pile would all read as a fact. Checks: the table of four days for six PRs (ready by the log's first start line, merged by the log's "merged" line or the merge queue's
# line, merged by gh for a log without either, a closed unmerged PR leaving the pile, a PR gh cannot answer for staying in it); the one verdict line (merged against ready
# over the finished days, the pile grown, grown over the last 3 days); gh asked only for the logs without a merged line and with the repo the log names; the release logs
# unchanged; --append-yesterday writing the header and one row, and a second run adding nothing; --help, a bad --days and an unknown flag; no logs folder. Not checked:
# the real gh, GitHub, systemd.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-mergetally.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
trap 'rm -rf "$T"' EXIT
export HOME="$T/home"; mkdir -p "$HOME/bin"; export PATH="$HOME/bin:$PATH"
unset SALA_CONFIG SALA_LOG_DIR SALA_STATE_DIR
export XDG_STATE_HOME="$T/state" FAKE_DIR="$T/fake"; mkdir -p "$FAKE_DIR"
STATE="$XDG_STATE_HOME/salamander"; REL="$STATE/releases"; mkdir -p "$REL"

cat > "$HOME/bin/gh" <<'FAKE'
#!/bin/bash
echo "gh $*" >> "$FAKE_DIR/calls"
n=$3
[ -f "$FAKE_DIR/gh.$n" ] || exit 1
cat "$FAKE_DIR/gh.$n"
FAKE
chmod +x "$HOME/bin/gh"

# KST noon of the day <k> days ago, as the logs' UTC stamp (03:00Z): far from either day edge
day() { TZ=Asia/Seoul date -d "$1 days ago" +%F; }
stamp() { echo "$(day "$1")T03:00:00Z"; }
D3=$(day 3); D2=$(day 2); D1=$(day 1); D0=$(day 0)
start() { echo "$(stamp "$2") release of PR #$1 starts in /x/salamander (example/queue-repo)"; }

# 1 ready and merged on D-3 (the log says merged)
{ echo "$(stamp 3) some earlier line"; start 1 3; echo "$(stamp 3) merged"; } > "$REL/pr-1.log"
# 2 ready on D-2, the merge queue's line on D-1
{ start 2 2; echo "$(stamp 1) merged by GitHub's merge queue as abc1234 (the entry's checks ran on that commit)"; } > "$REL/pr-2.log"
# 3 ready on D-2, no merged line: gh says merged today
{ start 3 2; echo "$(stamp 2) FAILED at merge queue: still in the queue"; } > "$REL/pr-3.log"
echo '{"mergedAt":"'"$(stamp 0)"'","closedAt":"'"$(stamp 0)"'","state":"MERGED"}' > "$FAKE_DIR/gh.3"
# 4 ready on D-2, closed unmerged on D-1
start 4 2 > "$REL/pr-4.log"
echo '{"mergedAt":"0001-01-01T00:00:00Z","closedAt":"'"$(stamp 1)"'","state":"CLOSED"}' > "$FAKE_DIR/gh.4"
# 5 ready on D-1, gh fails for it
start 5 1 > "$REL/pr-5.log"
# 6: a later start line must not move the ready day, and a codex-review log must not be read as a PR
{ start 6 1; start 6 0; echo "$(stamp 0) merged"; } > "$REL/pr-6.log"
echo "$(stamp 0) not a pr log" > "$REL/codex-review-pr-7.log"
before=$(cd "$REL" && cksum pr-*.log codex-review-pr-7.log)

mt() { bash "$ROOT/bin/salamander" merge-tally "$@"; }

echo "== the table and the verdict"
: > "$FAKE_DIR/calls"
out=$(mt --days 4 2>&1); rc=$?
want=$(printf '%-12s %6s %7s %8s\n%-12s %6d %7d %8d\n%-12s %6d %7d %8d\n%-12s %6d %7d %8d\n%-12s %6d %7d %8d  (today, so far)' \
    "day (KST)" ready merged waiting "$D3" 1 1 0 "$D2" 3 0 3 "$D1" 2 1 3 "$D0" 0 2 1)
# D-1: PR2 merged, PR4 closed (not merged); ready PR5 and PR6. Waiting at D-1's end: 3, 5, 6. D0: PR3 and PR6 merged: PR5 waits.
[ "$rc" = 0 ] && [[ $out == "$want"* ]] && ok "four days: ready, merged and waiting per KST day" || bad "table rc=$rc: $out"$'\n'"want: $want"
has "$out" "note: gh could not answer for 1 PR(s)" && ok "the PR gh cannot answer for is named in a note" || bad "no note: $out"
last=${out##*$'\n'}
[ "$last" = "merged 2 < ready 6 over 3 finished day(s): merged does NOT keep pace. Waiting pile 0 -> 3: grew; over the last 3 days it grew." ] \
    && ok "the verdict line" || bad "verdict: $last"

echo "== gh is asked only where the log has no merged line, with the log's repo"
c=$(cat "$FAKE_DIR/calls")
[ "$(grep -c . "$FAKE_DIR/calls")" = 3 ] && has "$c" "gh pr view 3 --json mergedAt,closedAt,state --repo example/queue-repo" && has "$c" "gh pr view 4 " \
    && has "$c" "gh pr view 5 " && ! has "$c" "gh pr view 1 " && ! has "$c" "gh pr view 2 " && ! has "$c" "gh pr view 6 " && ok "three calls: PRs 3, 4, 5" || bad "calls: $c"

echo "== read-only, and a short window"
[ "$(cd "$REL" && cksum pr-*.log codex-review-pr-7.log)" = "$before" ] && [ ! -e "$STATE/merge-tally.tsv" ] && ok "the release logs are unchanged and no file is written" || bad "something was written"
out=$(mt 2>&1); [ "$(grep -c '^20' <<<"$out")" = 7 ] && ok "default: seven days" || bad "default window: $out"
out=$(mt --days 1 2>&1); [ "$(grep -c '^20' <<<"$out")" = 1 ] && has "$out" "no finished day in the window yet" && ok "one day is today alone: no verdict" || bad "days 1: $out"

echo "== --append-yesterday with gh failing: no row, non-zero, no file"
out=$(mt --append-yesterday 2>&1); rc=$?
[ "$rc" != 0 ] && [ ! -e "$STATE/merge-tally.tsv" ] && has "$out" "gh could not answer" && ok "gh fails for PR 5: nothing written, exit $rc, reason on stderr" || bad "refuse rc=$rc out=$out"
echo '{"mergedAt":"0001-01-01T00:00:00Z","closedAt":"0001-01-01T00:00:00Z","state":"OPEN"}' > "$FAKE_DIR/gh.5"

echo "== a log with no time is left out, with a note"
echo "no stamp here" > "$REL/pr-8.log"
out=$(mt --days 2 2>&1); has "$out" "note: 1 log(s) with no time were left out" && ok "the timestamp-less log is named in a note" || bad "no note: $out"
rm -f "$REL/pr-8.log"

echo "== --append-yesterday"
out=$(mt --append-yesterday 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(cat "$STATE/merge-tally.tsv")" = "$(printf 'day\tready\tmerged\twaiting\twait_n\twait_p50_min\twait_p90_min\n%s\t2\t1\t3\t1\t1440\t1440' "$D1")" ] && ok "the header and yesterday's row" || bad "append rc=$rc out=$out file=$(cat "$STATE/merge-tally.tsv" 2>&1)"
out=$(mt --append-yesterday 2>&1); [ "$(wc -l < "$STATE/merge-tally.tsv")" = 2 ] && has "$out" "already in" && ok "a second run adds nothing" || bad "second append: $out"

echo "== the calls that are refused"
out=$(mt --help 2>&1); rc=$?; [ "$rc" = 0 ] && has "$out" "usage: salamander merge-tally" && ok "--help: exit 0" || bad "help rc=$rc"
for a in "--days" "--days x" "--days 0" "--bogus" "--days 3 --append-yesterday"; do
    out=$(mt $a 2>&1); rc=$?
    { [ "$rc" = 2 ] && has "$out" "usage:"; } || { [ "$rc" = 2 ] && has "$out" "--days takes"; } && ok "'$a': exit 2" || bad "'$a': rc=$rc out=$out"
done
out=$(XDG_STATE_HOME="$T/none" bash "$ROOT/bin/salamander" merge-tally 2>&1); rc=$?
[ "$rc" = 1 ] && has "$out" "no release logs" && ok "no logs folder: exit 1" || bad "no logs rc=$rc out=$out"

echo "== the wait from ready to merged, per day of merge (a fresh set of logs)"
export XDG_STATE_HOME="$T/state2"; STATE="$XDG_STATE_HOME/salamander"; REL="$STATE/releases"; mkdir -p "$REL"
at() { echo "$(day "$1")T$2:00Z"; }   # UTC stamp on KST day <k> ago, at HH:MM (02:00 to 04:00 stays inside the KST day)
wlog() { { echo "$(at "$2" "$3") release of PR #$1 starts in /x/salamander (example/queue-repo)"; echo "$(at "$4" "$5") merged"; } > "$REL/pr-$1.log"; }
# day-4: two PRs (even): waits 10 and 30 min -> median 20, p90 30
wlog 11 4 02:00 4 02:10; wlog 12 4 02:00 4 02:30
# day-3: three PRs (odd): 5 min, 60 min, and one ready on day-4 and merged on day-3 (1440 min) -> median 60, p90 1440
wlog 13 3 02:00 3 02:05; wlog 14 3 02:00 3 03:00; wlog 15 4 03:00 3 03:00
# day-2: no PR merged (one is ready, gh answers OPEN); day-1 and today: none
echo "$(at 2 02:00) release of PR #16 starts in /x/salamander (example/queue-repo)" > "$REL/pr-16.log"
echo '{"mergedAt":"0001-01-01T00:00:00Z","closedAt":"0001-01-01T00:00:00Z","state":"OPEN"}' > "$FAKE_DIR/gh.16"
out=$(mt --days 5 2>&1); rc=$?
wt=$(grep '^wait ' <<<"$out" | sed 's/^wait //')
want=$(printf '%-12s %6s %7s %8s\n%-12s %6d %7s %8s\n%-12s %6d %7s %8s\n%-12s %6d %7s %8s\n%-12s %6d %7s %8s\n%-12s %6d %7s %8s' \
    "day (KST)" n median p90 "$(day 4)" 2 20 30 "$(day 3)" 3 60 1440 "$(day 2)" 0 - - "$(day 1)" 0 - - "$(day 0)" 0 - -)
[ "$rc" = 0 ] && [ "$wt" = "$want" ] && ok "even n=2 (20, 30), odd n=3 with a next-day merge (60, 1440), empty days print a dash" || bad "wait table rc=$rc: $wt"$'\n'"want: $want"
has "$out" "minutes waited from ready to merged" && ok "the table says what it measures" || bad "no caption: $out"
echo '{"mergedAt":"'"$(at 2 04:00)"'","closedAt":"'"$(at 2 04:00)"'","state":"MERGED"}' > "$FAKE_DIR/gh.16"
out=$(mt --days 5 2>&1); wt=$(grep "^wait $(day 2) " <<<"$out" | sed 's/^wait //')
[ "$(tr -s ' ' <<<"$wt")" = "$(day 2) 1 120 120" ] && ok "gh's mergedAt gives a wait too (02:00 to 04:00: 120 min)" || bad "gh wait: $wt"
rm -f "$STATE/merge-tally.tsv"
out=$(mt --append-yesterday 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$(tail -1 "$STATE/merge-tally.tsv")" = "$(printf '%s\t0\t0\t0\t0\t-\t-' "$(day 1)")" ] && ok "an empty day appends zeros and dashes, no division by zero" || bad "empty append rc=$rc: $out $(cat "$STATE/merge-tally.tsv")"

[ "$fail" = 0 ]
