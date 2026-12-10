# lib/mergetally.sh -- `salamander merge-tally [--days N]` and `salamander merge-tally --append-yesterday`: per KST day, the PRs that became ready to
# merge, the PRs merged and the waiting pile, read from the release logs. The work is lib/mergetally.py (standard library; `gh` only for a PR whose
# log does not say it merged). Sourced by bin/salamander ($sub is the verb); no tmux, no model call.
mt_usage() {
    cat <<'USAGE'
usage: salamander merge-tally [--days N]
       salamander merge-tally --append-yesterday

  Read-only. Per Asia/Seoul day, from ~/.local/state/salamander/releases/pr-N.log, three numbers about the merge queue:
    ready    PRs whose release started that day (the first "starts" line of the log)
    merged   PRs merged that day (the log's "merged" line; for a log without one, `gh pr view N --json mergedAt`)
    waiting  at the end of that day: ready but not yet merged (a PR gh reports closed unmerged leaves the pile when it closed)
  Prints a table of the last N days (default 7, today included and marked) and one line: whether merged >= ready over the finished days and
  whether the pile grew (also over the last 3 days). A PR gh cannot answer for counts as waiting, and a note says how many.
  A second table (its lines start with "wait") gives, per day, over the PRs merged that day: n, and the median and 90th percentile (nearest rank) of the minutes from ready to merged
  ("-" for a day with none).
  --append-yesterday  (the daily timer) add yesterday's row to ~/.local/state/salamander/merge-tally.tsv once (day, ready, merged, waiting, wait_n,
                      wait_p50_min, wait_p90_min)
  Exit 0 ok, 1 no release logs, 2 a wrong call.
USAGE
}
case "${1:-}" in -h|--help) mt_usage; exit 0 ;; esac
_mt_ok=1
case "$#:${1:-}" in
    0:) ;;
    2:--days) [[ "${2:-}" =~ ^[0-9]+$ ]] || _mt_ok= ;;
    1:--append-yesterday) ;;
    *) _mt_ok= ;;
esac
[ -n "$_mt_ok" ] || { mt_usage >&2; exit 2; }
export SALA_STATE_DIR
exec python3 -I "$SALA_ROOT/lib/mergetally.py" "$@"
