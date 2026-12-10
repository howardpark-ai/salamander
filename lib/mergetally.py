#!/usr/bin/env python3
"""lib/mergetally.py -- `salamander merge-tally`: per KST day, how many PRs became ready to merge, how many merged, and the waiting pile.

Read-only over the release logs (<state>/releases/pr-N.log); the one thing it writes is the daily row `--append-yesterday` adds to
<state>/merge-tally.tsv. Standard library only; `gh` is a child process, run only for a PR whose log does not say it merged.

  ready    the PR's release started: the time of the first "release of PR #N starts" line of its log (else the log's first line).
  merged   the log's own line "merged" or "merged by GitHub's merge queue as <sha>"; with neither, `gh pr view N --json mergedAt`.
  waiting  at the end of a day: ready by then, and neither merged nor (per gh) closed by then.
  wait     per day, over the PRs merged that day: the median and the 90th percentile (nearest rank) of the minutes from ready to merged, and n.
Times in the logs are UTC; the days here are Asia/Seoul days.
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import re
import subprocess
import sys

KST = dt.timezone(dt.timedelta(hours=9))
STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) (.*)$")
START = re.compile(r"^release of PR #(\d+) starts in \S+ \((\S+)\)")
MERGED = re.compile(r"^merged(?: by GitHub's merge queue as \S+.*)?$")
GH_TIMEOUT = 60
NO_TIME = object()   # read_log's answer for a log with no timestamp line


class Pr:
    """One PR's log: when it became ready, when it left the line (merged or closed), and whether gh was needed and failed."""
    __slots__ = ("n", "repo", "ready", "merged", "closed", "unresolved")

    def __init__(self, n, repo, ready):
        self.n, self.repo, self.ready = n, repo, ready
        self.merged = self.closed = None
        self.unresolved = False


def parse_ts(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def read_log(path, n):
    ready = repo = merged = None
    first = None
    with open(path, errors="replace") as f:
        for line in f:
            m = STAMP.match(line.rstrip("\n"))
            if not m:
                continue
            ts, text = m.groups()
            if first is None:
                first = ts
            s = START.match(text)
            if s and ready is None:
                ready, repo = ts, s.group(2)
            if merged is None and MERGED.match(text):
                merged = ts
    ready = ready or first
    if ready is None:
        return NO_TIME
    pr = Pr(n, repo, parse_ts(ready))
    if merged:
        pr.merged = parse_ts(merged)
    return pr


def gh_state(pr):
    cmd = ["gh", "pr", "view", str(pr.n), "--json", "mergedAt,closedAt,state"]
    if pr.repo:
        cmd += ["--repo", pr.repo]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=GH_TIMEOUT, stdin=subprocess.DEVNULL)
        d = json.loads(out.stdout) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        d = None
    if not isinstance(d, dict):
        pr.unresolved = True
        return
    at = lambda k: parse_ts(d[k]) if d.get(k) and d[k][:4] != "0001" else None
    pr.merged = at("mergedAt")
    if pr.merged is None and d.get("state") == "CLOSED":
        pr.closed = at("closedAt")


def load(releases, jobs=8):
    prs = []
    notime = 0
    for name in sorted(os.listdir(releases)):
        m = re.fullmatch(r"pr-(\d+)\.log", name)
        if not m:
            continue
        try:
            pr = read_log(os.path.join(releases, name), int(m.group(1)))
        except OSError:
            continue
        if pr is NO_TIME:
            notime += 1
        elif pr:
            prs.append(pr)
    need = [p for p in prs if p.merged is None]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
        list(ex.map(gh_state, need))
    return prs, notime


def kst_day(t):
    return t.astimezone(KST).date()


def tally(prs, first, last):
    """Rows for each day first..last: (day, ready, merged, waiting). Waiting at a day's end counts the PRs ready by then and not out by then."""
    rows = []
    d = first
    while d <= last:
        r = sum(1 for p in prs if kst_day(p.ready) == d)
        m = sum(1 for p in prs if p.merged and kst_day(p.merged) == d)
        w = sum(1 for p in prs if kst_day(p.ready) <= d and not ((p.merged and kst_day(p.merged) <= d) or (p.closed and kst_day(p.closed) <= d)))
        rows.append((d, r, m, w))
        d += dt.timedelta(days=1)
    return rows


def wait_stats(prs, day):
    """(n, median, p90) of the minutes from ready to merged, over the PRs merged on KST `day`; (0, None, None) for none. The p90 is the nearest rank."""
    w = sorted(max(0.0, (p.merged - p.ready).total_seconds() / 60) for p in prs if p.merged and kst_day(p.merged) == day)
    n = len(w)
    if not n:
        return 0, None, None
    med = w[n // 2] if n % 2 else (w[n // 2 - 1] + w[n // 2]) / 2
    return n, med, w[-(-9 * n // 10) - 1]


def fmt_min(x):
    return "-" if x is None else "%d" % int(x + 0.5)


def verdict(prs, rows, today):
    """One line over the whole days of `rows` (today, unfinished, is left out): merged >= ready, and whether the pile grew."""
    done = [r for r in rows if r[0] < today]
    if not done:
        return "no finished day in the window yet"
    ready, merged = sum(r[1] for r in done), sum(r[2] for r in done)
    before = tally(prs, done[0][0] - dt.timedelta(days=1), done[0][0] - dt.timedelta(days=1))[0][3]
    end = done[-1][3]
    piles = [before] + [r[3] for r in done]
    grew3 = len(piles) >= 4 and piles[-1] > piles[-4]
    return ("merged %d %s ready %d over %d finished day(s): %s. Waiting pile %d -> %d: %s%s." % (
        merged, ">=" if merged >= ready else "<", ready, len(done), "merged keeps pace" if merged >= ready else "merged does NOT keep pace",
        before, end, "grew" if end > before else "did not grow",
        ("; over the last 3 days it " + ("grew" if grew3 else "did not grow")) if len(piles) >= 4 else ""))


def main(argv):
    ap = argparse.ArgumentParser(prog="salamander merge-tally", add_help=False)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--append-yesterday", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    a = ap.parse_args(argv)
    state = os.environ.get("SALA_STATE_DIR") or os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "salamander")
    releases = os.path.join(state, "releases")
    if a.days < 1 or a.days > 3650:
        print("salamander merge-tally: --days takes a number from 1 to 3650", file=sys.stderr)
        return 2
    if not os.path.isdir(releases):
        print("salamander merge-tally: no release logs in %s" % releases, file=sys.stderr)
        return 1
    today = dt.datetime.now(KST).date()
    prs, notime = load(releases)
    bad = sum(1 for p in prs if p.unresolved)
    if a.append_yesterday:
        day = today - dt.timedelta(days=1)
        out = os.path.join(state, "merge-tally.tsv")
        have = open(out).read() if os.path.exists(out) else ""
        if any(l.startswith(day.isoformat() + "\t") for l in have.splitlines()):
            print("merge-tally: %s is already in %s" % (day, out))
            return 0
        if bad:
            print("merge-tally: gh could not answer for %d PR(s) whose log has no merged line; no row written for %s, so a wrong waiting count is not kept" % (bad, day), file=sys.stderr)
            return 1
        _, r, m, w = tally(prs, day, day)[0]
        n, p50, p90 = wait_stats(prs, day)
        with open(out, "a") as f:
            if not have:
                f.write("day\tready\tmerged\twaiting\twait_n\twait_p50_min\twait_p90_min\n")
            f.write("%s\t%d\t%d\t%d\t%d\t%s\t%s\n" % (day, r, m, w, n, fmt_min(p50), fmt_min(p90)))
        print("merge-tally: %s ready %d merged %d waiting %d wait(n=%d p50=%s p90=%s min) -> %s" % (day, r, m, w, n, fmt_min(p50), fmt_min(p90), out))
        return 0
    rows = tally(prs, today - dt.timedelta(days=a.days - 1), today)
    print("%-12s %6s %7s %8s" % ("day (KST)", "ready", "merged", "waiting"))
    for d, r, m, w in rows:
        print("%-12s %6d %7d %8d%s" % (d, r, m, w, "  (today, so far)" if d == today else ""))
    print("minutes waited from ready to merged, of the PRs merged that day:")
    print("wait %-12s %6s %7s %8s" % ("day (KST)", "n", "median", "p90"))
    for d, *_ in rows:
        n, p50, p90 = wait_stats(prs, d)
        print("wait %-12s %6d %7s %8s" % (d, n, fmt_min(p50), fmt_min(p90)))
    if notime:
        print("note: %d log(s) with no time were left out" % notime)
    if bad:
        print("note: gh could not answer for %d PR(s) whose log has no merged line; they count as still waiting" % bad)
    print(verdict(prs, rows, today))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
