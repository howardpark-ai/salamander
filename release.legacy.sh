#!/usr/bin/env bash
# release.legacy.sh: the release script from before the shared engine (release.sh now runs that). Kept for one rollback
# window and then removed: `./release.legacy.sh <pr>` releases as before. Where the text below says release.sh, it means this file.
# release.sh — merge a PR and deploy it, detached: the releaser starts it and leaves, and the result comes back as one
# stackshot message to projects/salamander (modelled on stackshot's). Runs on the production machine, from the production
# checkout (~/salamander), which sala runs from directly.
#
#   ./release.sh <pr>             start: a transient user unit (salamander-release-<pr>) runs the steps below; prints the unit
#                                 and the log path, returns at once. A PR that is ALREADY MERGED (by hand, or by a merge helper:
#                                 main moved but the production checkout was not deployed) is found at step 1 and released the
#                                 other way, below
#   ./release.sh --merged <pr>    the same start, but the PR must already be merged: an open one is refused, never merged
#   ./release.sh --status [<pr>]  the unit's state and the log's tail (the latest release when no pr is given)
#   ./release.sh --sweep-queue [--dry-run]
#                                 only the sweep, once: cancels the Actions runs of merge groups GitHub's queue dropped (event merge_group, queued or in
#                                 progress, head not in the queue or branch gone, older than SALA_SWEEP_GRACE s, 600 by default); --dry-run prints what it would cancel.
#                                 A release runs it after its enqueue and every 3 min of the queue wait. Cancels nothing when the queue cannot be read;
#                                 an empty queue cancels only runs whose branch is gone; an entry with no head commit yet counts as live (its runs are kept);
#                                 each gh call has a timeout (SALA_SWEEP_GH_TIMEOUT s, 120) and the sweep a deadline (SALA_SWEEP_TIMEOUT s, 300), then it stops.
#                                 Never changes a release's exit status.
#   ./release.sh --run [--merged] <pr>
#                                 the steps themselves (what the unit runs):
#                                 1. the PR is open and mergeable; 2. (the drift check of the production checkout is no longer here: it runs after the merge, step 5,
#                                 so a dirty checkout never stops a PR from merging); 3. its checks
#                                 pass (waits up to 45 min for a pending one, looking every SALA_RELEASE_POLL s, 60 by default); 4. `gh pr merge --merge --delete-branch --admin`;
#                                 5. the deploy side, from the merge commit: a deploy pause (below) or a drifted production checkout (./deploy.sh --check) ends it as
#                                 "merged, not deployed: <why>" (one message, exit 0, the PR stays merged); then the merge commit's own checks on main are waited for like step 3
#                                 (a failing one fails the release, nothing deployed), and `DEPLOY_TO=<merge commit> ./deploy.sh` runs (drift check, fast-forward to exactly
#                                 that commit, never a later tip, bash -n, install.sh when needed; waits up to 15 min for a recycle that holds the recycle lock); 6. one message to projects/salamander:
#                                 green with the PR, the commit and what changed, or red with the step that failed and the log
#                                 (no green message when the deploy changed nothing: deploy.sh said "changed: nothing", one log line instead).
#                                 The live release is also reported to stackshot (`client.py released --pr <PR url> --sha <merge commit>`, just
#                                 before that message), which settles the items whose step is `release PR #N`; stackshot refuses it until its
#                                 server accepts this repo (then it is only logged), and it never fails the release.
#   Step 4 has two ways, chosen by what GitHub says about main (SALA_RELEASE_MERGE: auto, the default; direct; queue). With NO merge queue on main
#   (the ruleset is off or disabled) the PR is merged at once as above. With GitHub's merge queue ON, `gh pr merge` cannot merge it (it asks for auto-merge,
#   which this repository does not allow): the PR is put in the queue (GraphQL enqueuePullRequest, pinned to the head the checks passed on), the release waits
#   for GitHub to merge it (SALA_RELEASE_QUEUE_WAIT s, 7200 by default; the queue tests the entry on its own branch with tests.yml's merge_group run), deletes the
#   branch, and deploys the merge commit GitHub made. A PR the queue removes (but for ONE RETRY, below), closes or leaves waiting fails the release, nothing deployed (a PR
#   that merges after the wait gave up is deployed by `release.sh --merged <pr>`). `direct` never asks GitHub and always merges at once (--admin); `queue` fails
#   when main has no queue. docs/merge-queues.md.
#   ./release.sh deploy --resume  removes <state>/releases/deploy.paused (below), so the next release deploys again
#   The deploy pause: a deploy that FAILS after it started (deploy.sh rolled the checkout back to its last-good commit itself) writes <state>/releases/deploy.paused
#   (when=, pr=, reason=, one per line). While it exists a release still merges its PR but reports "merged, not deployed: deploys paused" and exits 0: only the deploy is skipped.
#   A deploy refused before it touched the checkout (drift, a lock, no fetch) pauses nothing. The way out: `release.sh deploy --resume`, then `release.sh --merged <pr>` for a
#   merged PR; or `release.sh --merged <pr>` alone for a later green one: a release of an already merged PR is never held by the pause, deploys when main's checks on its
#   commit pass, and a deploy that moved the checkout (not `changed: nothing`) removes the file itself; `when=` is UTC, like the log. CONTRIBUTING.md, What a deploy does.
#   The queue marker: while it waits on an open PR (checks, then the queue) the run keeps <state>/releases/queue/pr-<n> (pr, head, state=checks|queued, pid, since, updated) and removes it when it ends; a marker whose pid is dead is stale (docs/merge-queues.md).
#   ONE RETRY of the queue, once per release run: a PR removed because the merge group failed its required checks (GitHub's removal reason `failed_checks`, no
#   other) is put in the queue again when all of this, read again after the removal, holds: the merge group GitHub removed it with was built from the queued head
#   and shows a failed job of a workflow run; the PR is open, not a draft and mergeable; its head is still the queued commit; its own checks pass; main still has
#   the queue. When one does not hold the release fails as for any removal, the line ending "not queued again: <why>". No retry for a removal by hand,
#   any other reason or none, a closed PR, the queue wait running out, a refused or errored enqueue call, or a deploy; a conflict is not retried either, but it may be mended
#   (THE CONFLICT MEND, below). Nothing is hidden by it: the log names the
#   failed run (id and url) and its failed jobs and says the PR is queued again, the final report says it was queued twice (a later failure's line says so too),
#   and a second drop for failed checks fails the release naming both runs. SALA_RELEASE_QUEUE_WAIT counts for each of the two passes from its own enqueue, so a
#   release waits at most twice that for the queue.
#   THE CONFLICT MEND, once per release run (SALA_RELEASE_MEND_MAX, 1; SALA_RELEASE_MEND=off turns it off, on by default): a PR that GitHub says is CONFLICTING at step 1, or that the queue
#   removed for a merge conflict (removal reason `merge_conflict`), is mended when every conflicted file is a generated one. It fetches main and refs/pull/<n>/head (git only,
#   SALA_RELEASE_REMOTE, origin), merges main into the PR head in a temporary worktree (removed on every way out), and reads the conflicted paths. Generated = listed in main's
#   .github/single-writer-files (a folder entry stands for the files under it; never a list in this script). When every conflicted path is generated: main's copy is taken (a pull request
#   does not commit the generated files any more, CONTRIBUTING.md *Generated files*: this drops the pull request's own edit of them, which the single-writer check would refuse, and nothing is regenerated), the merge is committed and pushed to the PR
#   branch (a plain push, never forced, through the named remote), and GitHub must show that commit as the PR head (SALA_RELEASE_MEND_WAIT s, 180). The release then goes on as for any new head: the
#   checks of that head are waited for (step 3), and a PR the queue removed is queued again. One log line says it was mended ("mend: PR #n conflicted with main only in generated files (...)"), and
#   the final report says so. A conflict in ANY hand-written file is never resolved: the merge is aborted, nothing is pushed, and the release fails naming the files ("FAILED at mergeable: merge
#   conflict in hand-written files: a, b; the PR author merges main and resolves them"). A PR from a fork, a clean merge, a rejected push, a
#   second conflict in the same release, or the switch off: no mend, one "mend refused: <why>" line (none with the switch off), and the release fails as before. lib/mq's on_conflict is for the `sala mq` driver only.
#   An already merged PR (state MERGED at step 1) skips the mergeable test and step 4, and step 3 waits instead for the check
#   runs on the PR's merge commit on main (`gh api repos/<repo>/commits/<sha>/check-runs`, the same 45 min; all must
#   pass, a failing one stops the release before the deploy). When none show up it waits a 2 min grace, then goes on only if
#   GitHub lists no workflow run for that commit at all (`actions/runs?head_sha=<sha>`). The message says it was already merged.
#   A check is judged by its newest run: when one commit carries several runs of the same check (same app and name; a
#   workflow run again after the PR body was edited, a re-run), only the newest (highest check-run id) counts, an older run is ignored
#   whether it passed or failed; a newest run still going still waits, a newest one that failed still fails.
#   A run canceled before its matrix expanded leaves a canceled row named `... (${{ matrix.shard }})`; it is ignored once a later run of the same app,
#   workflow and event has reported the expanded names (`actions/runs?head_sha=<sha>`, read only then). Any other canceled check still fails.
#   The CI-run poller: while the file `salamander ci-poll` keeps for this repo (<state>/ci-runs/<owner>__<repo>.json, docs/ci-runs.md)
#   is fresh (SALA_RELEASE_CIFILE_MAX_AGE s, 120; 0 = ignore it) and shows a workflow run of the commit still going, the loop waits on it and
#   makes no check-runs call. It only ever says "still going": a finished run, no run of the sha, a missing or stale file all go to the
#   check-runs read below, which alone decides pass or fail, so the file can make a release wait longer but never pass or fail it earlier.
#   The Codex trial review: right after step 1 finds the PR OPEN (never for an already merged PR or `--merged`), `salamander codex-review <repo> <pr>` is
#   started detached (its own transient unit salamander-codex-review-<pr>-<time>, else `setsid nohup`) with its output in <state>/releases/codex-review-pr-<pr>.log,
#   and never waited for: it is a second opinion posted as a PR comment (docs/codex-review.md), and neither its start failing nor its run can change this
#   script's steps or exit status. One line in the release log says it was started or why not.
#   GitHub's API budget: the checks are read with `gh api -i` and the url's last ETag (If-None-Match), so a 304, which
#   GitHub does not count against the owner's 5,000 calls an hour, costs nothing; an open PR's checks are the check runs of its head
#   commit (`pulls/<pr>` for the head, then `commits/<head>/check-runs`), not `gh pr checks`. Every read is kept per url in
#   <state>/gh-cache and reused for SALA_RELEASE_GH_TTL s (the poll interval) by every release on the box, under a flock, so
#   six releases waiting on one commit read it once a minute between them, never more than once per interval per url.
#   The live guard: after a deploy that moved the checkout, right after the stackshot report, a FAST-LANE change (`.github/scripts/fastlane.py <merge commit>^1 <merge commit>` says fast=true,
#   CONTRIBUTING.md *The fast lane*) is checked on the live page: each .css and i18n-*.js file it touched under web/src/sala_web/static/ is fetched from the running sala-web over its unix socket
#   (SALA_WEB_SOCKET, else $XDG_RUNTIME_DIR/sala-web/sala-web.sock) and must equal the production checkout's CURRENT HEAD copy byte for byte (read again at every look: a later release may have moved
#   the file, and then the page rightly serves that one; the merge commit must still be an ancestor of HEAD, else the guard is skipped; a file gone at HEAD is dropped), and GET / must answer 200;
#   SALA_LIVE_GUARD_TRIES looks (10), SALA_LIVE_GUARD_SLEEP s apart (3), each curl cut at 10 s. When it does not match, the deploy lock (<state>/deploy.lock, deploy.sh's) is taken, waiting at most
#   SALA_LIVE_GUARD_LOCK_WAIT s (300), so no deploy is half way, and the page is looked at once more under it; a pass there opens nothing; a lock not had in time opens nothing and sends one message.
#   Only then ONE revert PR is opened (the lock is let go first; branch revert/pr-<pr> pushed through SALA_RELEASE_REMOTE, `git revert -m 1` on a temporary worktree of main, removed on every way out; titled
#   "revert: PR #<pr> failed the live check", last body line `Release: auto`) and one message names it; a revert that conflicts is aborted and only said. It never merges, queues or releases, never runs
#   deploy.sh --rollback, never fails the release (every error is one "live guard:" log line), and opens nothing when the branch or an open PR from it exists. SALA_LIVE_GUARD=off skips it.
#   ./release.sh --live-guard [--dry-run] <merge commit> [<pr>]
#                                 only the guard, once, against the production socket (a rehearsal); --dry-run prints what it would push and open and pushes and creates nothing. <pr> is read from "Merge pull request #<n>" when omitted
#
# Never restarts the tmux server, a session or a unit of sala's (deploy.sh does not either; the web app's sala-web.service
# is the one unit deploy.sh restarts, for a file under web/). Log: ~/.local/state/salamander/releases/pr-<n>.log
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; cd "$HERE"
REPO="$(git remote get-url origin | sed -E 's#(git@github.com:|https://github.com/|ssh://git@github.com/)##; s#\.git$##')"
LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/salamander/releases"; mkdir -p "$LOGDIR"
PAUSE="$LOGDIR/deploy.paused"   # written by a deploy that failed (when, pr, reason: one key=value per line); while it stands a release still merges but does not deploy; `release.sh deploy --resume` removes it
# stackshot's client: STACKSHOT_CLIENT, else stackshot/fleet/client.py under SALA_STACKSHOT_DIR (client.py there on an older checkout: lib/stackshot-path.sh; from the environment only: this script reads no config;
# unset: ~/stackshot; set empty: no stackshot, nothing is sent and each message is only logged)
SS_DIR="${SALA_STACKSHOT_DIR-$HOME/stackshot}"
. "$HERE/lib/stackshot-path.sh"
stackshot_prog_r _SS_CLIENT "$SS_DIR" client
CLIENT="${STACKSHOT_CLIENT:-$_SS_CLIENT}"
WAIT_CHECKS="${SALA_RELEASE_WAIT:-2700}"   # 45 min: a runner may queue jobs, and a PR's suites can queue behind other PRs' and smoke runs
POLL="${SALA_RELEASE_POLL:-60}"      # seconds between two looks at the checks (was 20; every look is GitHub REST calls from the owner's 5,000 an hour, shared by every tool and agent on the box)
GH_CACHE="$LOGDIR/gh-cache"          # the checks reads below, kept per url (body + ETag) and shared by every release on this box
GH_TTL="${SALA_RELEASE_GH_TTL:-$POLL}"   # seconds a read is reused before GitHub is asked again: the poll interval, so a url is read at most once per interval however many releases wait on it (0 = never reuse; the tests set it)
GRACE="${SALA_RELEASE_GRACE:-120}"   # an already merged PR: how long main's commit may show no check run before "no workflow ran" is believed
CIFILE_MAX_AGE="${SALA_RELEASE_CIFILE_MAX_AGE:-120}"   # how old the CI-run poller's file (<state>/ci-runs/<owner>__<repo>.json) may be and still be believed about a run that is going; 0 = never use it
MERGE_MODE="${SALA_RELEASE_MERGE:-auto}"   # step 4: auto (ask GitHub whether main has a merge queue), direct (never ask: always `gh pr merge --admin`), queue (the queue or a failure)
QUEUE_WAIT="${SALA_RELEASE_QUEUE_WAIT:-7200}"   # seconds a PR may stay in GitHub's merge queue, per pass (the one retry is a second pass), before the release gives up waiting (an entry's checks time out well before)
case "$MERGE_MODE" in auto|direct|queue) ;; *) echo "SALA_RELEASE_MERGE is '$MERGE_MODE': auto, direct or queue" >&2; exit 2 ;; esac
MEND="${SALA_RELEASE_MEND:-on}"   # the conflict mend (header, THE CONFLICT MEND): on, or off = a conflict fails the release as it always did
MEND_MAX="${SALA_RELEASE_MEND_MAX:-1}"   # mends at most in one release, so a second conflict after the first push cannot loop
MEND_WAIT="${SALA_RELEASE_MEND_WAIT:-180}"   # seconds GitHub may take to show the pushed head on the PR
MEND_REMOTE="${SALA_RELEASE_REMOTE:-origin}"   # the git remote the mend fetches from and pushes to (the tests point it at a local bare repository)
case "$MEND" in on|off) ;; *) echo "SALA_RELEASE_MEND is '$MEND': on or off" >&2; exit 2 ;; esac
mends=0; mend_head=""; mend_note=""; MEND_TMP=""
# ci_file_pending <sha>: exit 0 (and one line on stdout) when the poller's file for this repo is fresh and shows a workflow run of <sha> that has not completed; any other case (no file, stale, no run of the sha, all completed, no poller code in this checkout) exit 1: ask GitHub
ci_file_pending() { [ -f "$HERE/lib/cipoll.py" ] && python3 -I "$HERE/lib/cipoll.py" pending "$REPO" "$1" --max-age "$CIFILE_MAX_AGE" 2>/dev/null; }

# gh_read <REST path>: GET it with `gh api -i`, conditionally and shared. The answer is kept in $GH_CACHE per url with
# its ETag, under a flock on that url, so two releases asking for the same url one after the other make one call: the second finds
# the first's answer younger than GH_TTL s. Older, the ETag goes out as If-None-Match, and a 304 (which GitHub does not count against
# the 5,000 an hour; gh exits 1 on it, so the status line is read, not the exit status) gives the kept body back and renews its age.
# A failed call prints one line on stderr (the log) and returns 1, with nothing on stdout.
gh_read() {
    GH_CACHE="$GH_CACHE" GH_TTL="$GH_TTL" python3 -c '
import fcntl, hashlib, os, re, subprocess, sys, time
path, cd, ttl = sys.argv[1], os.environ["GH_CACHE"], float(os.environ.get("GH_TTL") or 0)
os.makedirs(cd, mode=0o700, exist_ok=True)
base = os.path.join(cd, hashlib.sha1(path.encode()).hexdigest())
lk = open(base + ".lock", "a")
fcntl.flock(lk, fcntl.LOCK_EX)              # one reader per url at a time; the lock goes with the process
def rd(p):
    try:
        with open(p, encoding="utf-8") as f: return f.read()
    except OSError: return None
body, etag = rd(base + ".body"), (rd(base + ".etag") or "").strip()
if body is not None and ttl > 0:
    try:
        if time.time() - os.stat(base + ".body").st_mtime < ttl: sys.stdout.write(body); sys.exit(0)
    except OSError: pass
cmd = ["gh", "api", path, "-i"] + (["-H", "If-None-Match: " + etag] if body is not None and etag else [])
try: r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
except Exception as e: print("gh_read %s: %s" % (path, type(e).__name__), file=sys.stderr); sys.exit(1)
sep = "\r\n\r\n" if "\r\n\r\n" in r.stdout else "\n\n"
head, _, rest = r.stdout.partition(sep)
m = re.match(r"HTTP/\S+\s+(\d+)", head)
status = int(m.group(1)) if m else 0
if status == 304 and body is not None:
    os.utime(base + ".body", None); sys.stdout.write(body); sys.exit(0)
if status == 200 and rest.strip():
    em = re.search(r"^etag:\s*(.+?)\s*$", head, re.I | re.M)
    for suffix, text in ((".body", rest), (".etag", em.group(1) if em else "")):
        t = "%s%s.%d.tmp" % (base, suffix, os.getpid())
        with open(t, "w", encoding="utf-8") as f: f.write(text)
        os.replace(t, base + suffix)
    for n in os.listdir(cd):                # answers older than an hour go (a lock file a day: it is never unlinked under a holder): the folder stays a few files
        q = os.path.join(cd, n)
        try:
            if time.time() - os.stat(q).st_mtime > (86400 if n.endswith(".lock") else 3600): os.unlink(q)
        except OSError: pass
    sys.stdout.write(rest); sys.exit(0)
print("gh_read %s: HTTP %s %s" % (path, status or "?", "".join((r.stderr or "").strip().splitlines()[-1:])), file=sys.stderr); sys.exit(1)
' "$1"
}

# checks_of <sha>: the commit's check runs as JSON [{name, bucket, url}], put into gh pr checks' buckets: not completed = pending; success = pass; neutral and
# skipped = skipping; cancelled = cancel; anything else (failure, timed_out, …) = fail. A check is judged by its newest run only: the same check (app + name) can
# have several runs on one commit (a workflow run again after the PR body was edited, a re-run), and an older one, passed or failed, is superseded. A run canceled
# before its matrix expanded leaves a row named by the template (`web-shard (${{ matrix.shard }})`) that no later run reuses: it is left out once a later workflow run
# of the same app, workflow and event reports a name the template expands to, one the canceled run had no job of. When the commit's workflow runs cannot be read,
# the row stays. An unreadable answer prints [] and returns non-zero.
checks_of() {
    local runs flows="" rc=0
    runs="$(gh_read "repos/$REPO/commits/$1/check-runs?per_page=100")" || rc=1
    # the workflow runs are asked for only when a canceled template row may be there; TTL 0, since a list kept from before the later run would hold the row
    if [[ "$runs" == *'${{'* && "$runs" == *'"cancelled"'* ]]; then
        flows="$(GH_TTL=0 gh_read "repos/$REPO/actions/runs?head_sha=$1&per_page=100")" || flows=""
    fi
    printf '%s' "$runs" | python3 -c '
import json,re,sys
try: runs=json.load(sys.stdin)["check_runs"]
except Exception: runs=[]
try:
    with open(sys.argv[1]) as f: flows={w["check_suite_id"]:(w["id"],w["workflow_id"],w["event"]) for w in json.load(f)["workflow_runs"]}
except Exception: flows={}
def app(r): return (r.get("app") or {}).get("id")
def flow(r): return flows.get((r.get("check_suite") or {}).get("id"))   # (workflow run id, workflow id, event)
def replaced(old):
    parts=re.split(r"\$\{\{.*?\}\}",old.get("name",""))
    mine=flow(old)
    if old.get("conclusion")!="cancelled" or len(parts)==1 or not "".join(parts).strip() or not mine: return False
    shape=re.compile(".+".join(map(re.escape,parts)))
    own={r.get("name") for r in runs if flow(r)==mine}   # a static job `x plan` fits `x ${{ matrix.shard }}` too
    for r in runs:
        new,name=flow(r),r.get("name","")
        if new and new[0]>mine[0] and new[1:]==mine[1:] and app(r)==app(old) and name not in own and "${{" not in name and shape.fullmatch(name): return True
    return False
# runner-guard-selftest.yml fails by design (the runner refuses its job), so its check is no verdict on the commit
runs=[r for r in runs if not replaced(r) and r.get("name")!="runner-guard-selftest"]
def bucket(r):
    if r.get("status")!="completed": return "pending"
    c=r.get("conclusion")
    return "pass" if c=="success" else "skipping" if c in ("neutral","skipped") else "cancel" if c=="cancelled" else "fail"
newest={}
for r in runs:
    k=((r.get("app") or {}).get("id"),r.get("name",""))
    t=(r.get("id") or 0,r.get("started_at") or "")   # ids grow with creation, and a queued run has no started_at yet; the start time orders only runs with no id
    if k not in newest or t>=newest[k][0]: newest[k]=(t,r)
print(json.dumps([{"name":r.get("name",""),"bucket":bucket(r),"url":r.get("details_url") or r.get("html_url") or ""} for t,r in newest.values()]))' <(printf '%s' "$flows") || rc=1
    return "$rc"
}
# checks_verdict: checks_of's JSON on stdin → fail | pending | pass | none (no check, or only skipped ones)
checks_verdict() {
    python3 -c '
import json,sys
cs=json.load(sys.stdin)
b={c["bucket"] for c in cs}
print("fail" if "fail" in b or "cancel" in b else "pending" if "pending" in b else "pass" if "pass" in b else "none")'
}

say() { echo "$(date -u +%FT%TZ) $*"; }
tell() {  # one message to the project; never fails the run
    [ -n "$CLIENT" ] && python3 "$CLIENT" message projects/salamander "$1" --sender release >/dev/null 2>&1 || say "message not sent: $1"
}

# The queue marker (docs/merge-queues.md): <state>/releases/queue/pr-<n>, key=value lines (pr, head, state=checks|queued, pid, since, updated), so a
# watcher can tell a PR this release is waiting on from one nobody is queuing. Written for an open PR only, atomically (a temp file in the folder, then
# mv -f), rewritten when state or head changes, removed when the release ends for any reason, and only when its pid= is this process's. A marker
# whose pid is alive and not ours was written by another release of the PR: never rewritten or removed here. It never fails the release.
QDIR="$LOGDIR/queue"; q_pr=""; q_head=""; q_state=""; q_since=""
q_owner() { sed -n 's/^pid=//p' "$QDIR/pr-$q_pr" 2>/dev/null | head -1; }
q_write() {  # <state> <head>
    [ -n "$q_pr" ] || return 0
    [ "$1" = "$q_state" ] && [ "$2" = "$q_head" ] && [ -f "$QDIR/pr-$q_pr" ] && return 0
    local p tmp="$QDIR/.pr-$q_pr.$$.tmp"; p="$(q_owner)"
    { [ -z "$p" ] || [ "$p" = "$$" ] || ! kill -0 "$p" 2>/dev/null; } || return 0
    mkdir -p "$QDIR" 2>/dev/null && printf 'pr=%s\nhead=%s\nstate=%s\npid=%s\nsince=%s\nupdated=%s\n' "$q_pr" "$2" "$1" "$$" "$q_since" "$(date +%s)" > "$tmp" 2>/dev/null \
        && mv -f "$tmp" "$QDIR/pr-$q_pr" 2>/dev/null || { rm -f "$tmp" 2>/dev/null; return 0; }
    q_state="$1"; q_head="$2"
}
q_end() { [ -n "$q_pr" ] || return 0; [ "$(q_owner)" = "$$" ] && rm -f "$QDIR/pr-$q_pr"; rm -f "$QDIR/.pr-$q_pr.$$.tmp"; return 0; }
q_begin() { q_pr="$1"; q_since="$(date +%s)"; trap q_end EXIT; trap 'exit 143' TERM; trap 'exit 130' INT; }

# report_live <pr> <merge commit>: the release is live, so tell stackshot (client.py released --pr <PR url> --sha <merge commit>): the server settles
# the open items whose step is `release PR #N` (closes one whose only open step it is, ticks the step of another and tells its mover). A repo
# stackshot does not accept yet is refused by it, which is only a log line here. Never fails the run: no client, a refusal or an unreachable
# server is one line in the log, and the one `tell` after it still goes out. The fds above 4 are closed for the client, as stackshot's own release.sh does.
report_live() {
    local out
    if [ -z "$CLIENT" ]; then say "stackshot not configured: live release not reported"; return 0; fi
    if out="$(python3 "$CLIENT" released --pr "https://github.com/$REPO/pull/$1" --sha "$2" 2>&1 9>&- 8>&- 7>&- 6>&- 5>&-)"; then
        say "items of PR #$1: $(echo "$out" | sed 's/^stackshot: //' | paste -sd ';' -)"
    else
        out="$(echo "$out" | tr '\n' ' ')"; say "live release not reported to stackshot: ${out:0:300}"
    fi
    return 0
}

# ---- GitHub's merge queue (step 4). release.sh puts the PR in (the enqueuePullRequest mutation; a second time only for the one retry below) and only reads the queue's
# state; it never takes a PR out of it. The three reads are GraphQL, one call each, from the same hourly budget as the rest; none is cached.
# ghq_target <pr>: $gq_mq = 1 when main has a merge queue (the ruleset is on), 0 when not; $gq_prid = the PR's node id. 1 when GitHub's answer cannot be read.
ghq_target() {
    local out
    out="$(gh api graphql -f query='query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){mergeQueue(branch:"main"){id} pullRequest(number:$p){id}}}' \
        -f o="${REPO%%/*}" -f n="${REPO##*/}" -F p="$1" 2>/dev/null)" || return 1
    out="$(echo "$out" | python3 -c '
import json, sys
try:
    r = json.load(sys.stdin)["data"]["repository"]
    print(1 if r.get("mergeQueue") else 0, r["pullRequest"]["id"])
except Exception: sys.exit(1)' 2>/dev/null)" || return 1
    read -r gq_mq gq_prid <<< "$out"
    [[ "$gq_mq" =~ ^[01]$ ]] && [ -n "$gq_prid" ] || { gq_mq=""; return 1; }
}
# ghq_read <pr>: $gq_state (OPEN | MERGED | CLOSED), $gq_oid (the merge commit, "" until there is one), $gq_entry ("" when the PR is not in the queue, else "<STATE> position <n>"). 1 when the answer cannot be read.
ghq_read() {
    local out es ep
    out="$(gh api graphql -f query='query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){pullRequest(number:$p){state mergeCommit{oid} mergeQueueEntry{state position}}}}' \
        -f o="${REPO%%/*}" -f n="${REPO##*/}" -F p="$1" 2>/dev/null)" || return 1
    out="$(echo "$out" | python3 -c '
import json, sys
try:
    p = json.load(sys.stdin)["data"]["repository"]["pullRequest"]
    e = p.get("mergeQueueEntry") or {}
    pos = e.get("position")
    print(p["state"], (p.get("mergeCommit") or {}).get("oid") or "-", e.get("state") or "-", "-" if pos is None else pos)
except Exception: sys.exit(1)' 2>/dev/null)" || return 1
    read -r gq_state gq_oid es ep <<< "$out"
    [ -n "$gq_state" ] || return 1
    [ "$gq_oid" != "-" ] || gq_oid=""
    if [ "$es" = "-" ] || [ -z "$es" ]; then gq_entry=""; else gq_entry="$es position $ep"; fi
}
# ghq_reason <pr> <epoch>: GitHub's latest removal of the PR from the queue (the timeline's RemovedFromMergeQueueEvent) dated at or after <epoch> (an older one belongs to an earlier enqueue):
# $gq_reason = the reason in words; $gq_checks = 1 only when GitHub's own reason is `failed_checks`, else 0; $gq_conflict = 1 only when it is `merge_conflict`, else 0; $gq_mg = the event's beforeCommit, which for such a removal is the commit the queue built
# and tested (the merge group), "-" when none; $gq_parents = that commit's parents, comma-separated, "-" when none; $gq_at = the event's epoch. 1 when there is none yet or it cannot be read.
# A word a log waiter looks for (" FAILED ", " done: ") is softened.
ghq_reason() {
    local out
    out="$(gh api graphql -f query='query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){pullRequest(number:$p){timelineItems(last:10,itemTypes:[REMOVED_FROM_MERGE_QUEUE_EVENT]){nodes{... on RemovedFromMergeQueueEvent{reason createdAt beforeCommit{oid parents(first:5){nodes{oid}}}}}}}}}' \
        -f o="${REPO%%/*}" -f n="${REPO##*/}" -F p="$1" 2>/dev/null)" || return 1
    out="$(echo "$out" | SINCE="${2:-0}" python3 -c '
import json, os, re, sys, datetime
since = int(os.environ["SINCE"])
try: nodes = [x for x in json.load(sys.stdin)["data"]["repository"]["pullRequest"]["timelineItems"]["nodes"] if x]
except Exception: sys.exit(1)
def epoch(x):
    try: return int(datetime.datetime.fromisoformat(x["createdAt"].replace("Z", "+00:00")).timestamp())
    except Exception: return -1
nodes = sorted((n for n in nodes if epoch(n) >= since), key=epoch)
if not nodes: sys.exit(1)
WORDS = {"failed_checks": "the merge group failed its required checks", "merge_conflict": "a merge conflict with main", "manual": "removed from the queue by hand",
         "branch_protection_failure": "branch protection failed for the merge group"}
last = nodes[-1]
raw = " ".join((last.get("reason") or "no reason given").split())[:300]
def oid(c):
    v = str((c or {}).get("oid") or "")
    return v if re.fullmatch("[0-9a-f]{40}", v) else ""
try:
    group = last.get("beforeCommit") or {}
    mg, parents = oid(group), ",".join(filter(None, (oid(p) for p in (group.get("parents") or {}).get("nodes") or [])))
except Exception: mg, parents = "", ""
print(1 if raw.lower() == "failed_checks" else 0, 1 if raw.lower() == "merge_conflict" else 0, mg or "-", parents or "-", epoch(last))
print(WORDS.get(raw.lower(), raw).replace(" FAILED ", " failed ").replace(" done: ", " done "))' 2>/dev/null)" || return 1
    { read -r gq_checks gq_conflict gq_mg gq_parents gq_at; IFS= read -r gq_reason; } <<< "$out"
}
# wait_queue <pr> <epoch of the enqueue call>: reads the PR every POLL s until it is MERGED (0, the merge commit in $merge_sha), or has left the queue without merging (1, the reason in $removed_why), or is CLOSED (2), or
# QUEUE_WAIT s have passed (3). GitHub shows a new entry a moment late and a merged PR a moment after its entry is gone, so "left the queue" is believed on the second look after the entry was seen,
# and "never showed" on the third look without it. A look that cannot be read is waited out like a pending one.
wait_queue() {
    local waited=0 seen=0 absent=0 said=-1 swept=0
    gq_checks=0 gq_conflict=0 gq_mg=- gq_parents=- gq_at=0
    while :; do
        if ghq_read "$1"; then
            case "$gq_state" in
                MERGED) if [ -n "$gq_oid" ]; then merge_sha="$gq_oid"; return 0; fi ;;
                CLOSED) return 2 ;;
            esac
            if [ -n "$gq_entry" ]; then seen=1; absent=0; else absent=$((absent + 1)); fi
            if [ "$gq_state" = OPEN ] && [ -z "$gq_entry" ] && [ "$absent" -ge $((seen ? 2 : 3)) ]; then
                if ghq_reason "$1" "$2"; then removed_why="removed from the merge queue: $gq_reason"
                elif [ "$seen" = 1 ]; then removed_why="left the merge queue, and GitHub's timeline gives no reason"
                else removed_why="the PR did not show in the merge queue after the enqueue call and is not merged"; fi
                return 1
            fi
            if [ -n "$gq_entry" ] && { [ "$said" -lt 0 ] || [ $((waited - said)) -ge 300 ]; }; then
                said=$waited; say "in the merge queue ($gq_entry): $((waited/60)) min since the enqueue, up to $((QUEUE_WAIT/60)) min"
            fi
            if [ "$waited" -gt 0 ] && [ $((waited - swept)) -ge 180 ]; then swept=$waited; sweep_dropped_queue_runs || true; fi   # every 3 min; the sweep right after the enqueue is the one at 0
        fi
        [ "$waited" -lt "$QUEUE_WAIT" ] || return 3
        sleep "$POLL"; waited=$((waited + POLL))
    done
}

# sweep_dropped_queue_runs [--dry-run]: cancel the Actions runs (event merge_group, queued or in progress) of merge groups GitHub's queue dropped when it rebuilt, so they stop
# holding runner slots. A run is dropped when its head sha is no queue entry's headCommit, or when its branch (gh-readonly-queue/main/pr-<n>-<sha>) no longer exists (a clean 404 on
# git/ref/heads/<branch>; any other answer keeps the run); a live entry's group has both. An EMPTY queue (a good answer with no entry) is not proof alone: every run then needs
# its branch confirmed gone (the same 404) before it is cancelled. An entry with no headCommit yet (a just-enqueued group) counts as live: the runs of its pull request (the
# <n> in the branch name) are kept, and the sweep goes on for the others. Cancels nothing when the queue cannot be read or is malformed, has no data (no queue), or lists 50 entries
# (more may be live); touches only runs older than SALA_SWEEP_GRACE s (600). Every gh call has a timeout (SALA_SWEEP_GH_TIMEOUT s, 120) and the whole sweep a deadline
# (SALA_SWEEP_TIMEOUT s, 300): either one stops the sweep with one log line, cancelling nothing more. A cancel is `force-cancel` (a plain cancel left queued runs stuck as queued).
# Idempotent, so releases running at once may all sweep. Never fails: always returns 0.
sweep_dropped_queue_runs() {
    local dry="${1:-}" q qs ip id sha mins live br ref rc t0=$SECONDS
    sweep_gh() { local left=$(( ${SALA_SWEEP_TIMEOUT:-300} - (SECONDS - t0) )) each="${SALA_SWEEP_GH_TIMEOUT:-120}"; [ "$left" -gt 0 ] || return 124; [ "$left" -lt "$each" ] && each=$left; timeout "$each" gh "$@"; }
    sweep_stop() { [ "$1" = 124 ] && say "sweep: a gh call timed out (or the sweep ran past its ${SALA_SWEEP_TIMEOUT:-300} s limit); stopped, nothing more cancelled"; return 0; }
    q="$(sweep_gh api graphql -f query='query($o:String!,$n:String!){repository(owner:$o,name:$n){mergeQueue(branch:"main"){entries(first:50){nodes{headCommit{oid} pullRequest{number}}}}}}' \
        -f o="${REPO%%/*}" -f n="${REPO##*/}" 2>/dev/null)" || { sweep_stop $?; return 0; }
    qs="$(sweep_gh run list --repo "$REPO" --event merge_group --status queued --json databaseId,headSha,headBranch,createdAt --limit 100 2>/dev/null)" || { sweep_stop $?; return 0; }
    ip="$(sweep_gh run list --repo "$REPO" --event merge_group --status in_progress --json databaseId,headSha,headBranch,createdAt --limit 100 2>/dev/null)" || { sweep_stop $?; return 0; }
    while read -r id sha mins live br; do
        [ -n "$id" ] || continue
        if [ "$live" = 1 ]; then   # the group is a queue entry's (or the queue read empty): dropped all the same when its branch is gone (only a clean 404 says so; any other answer keeps the run)
            [ -n "$br" ] && [ "$br" != - ] || continue
            ref="$(sweep_gh api "repos/$REPO/git/ref/heads/$br" 2>&1)" && continue
            rc=$?; [ "$rc" != 124 ] || { sweep_stop 124; return 0; }
            [[ "$ref" == *"HTTP 404"* ]] || continue
        fi
        if [ "$dry" = --dry-run ]; then say "would sweep dropped merge-queue run $id (${sha:0:7}, $mins min old)"; continue; fi
        if sweep_gh api -X POST "repos/$REPO/actions/runs/$id/force-cancel" >/dev/null 2>&1; then say "swept dropped merge-queue run $id (${sha:0:7}, $mins min old)"
        else rc=$?; [ "$rc" != 124 ] || { sweep_stop 124; return 0; }; say "sweep: cancelling merge-queue run $id failed; left alone"; fi
    done < <(Q="$q" QS="$qs" IP="$ip" GRACE_S="${SALA_SWEEP_GRACE:-600}" python3 -c '
import datetime, json, os, re, time
try:
    nodes = json.loads(os.environ["Q"])["data"]["repository"]["mergeQueue"]["entries"]["nodes"]
    if len(nodes) >= 50 or any(n is None for n in nodes): raise SystemExit
    live = {n["headCommit"]["oid"] for n in nodes if (n.get("headCommit") or {}).get("oid")}
    pending = {int(n["pullRequest"]["number"]) for n in nodes if not (n.get("headCommit") or {}).get("oid")}   # no head commit yet: counts as live, its runs are kept
    runs = json.loads(os.environ["QS"]) + json.loads(os.environ["IP"])
    grace = int(os.environ["GRACE_S"])
    for r in runs:
        age = time.time() - datetime.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")).timestamp()
        m = re.search(r"/pr-(\d+)-", r.get("headBranch") or "")
        if m and int(m.group(1)) in pending: continue
        # an empty queue is no proof alone: every run is then treated as a live group, cancelled only when its branch is confirmed gone
        if age >= grace: print(int(r["databaseId"]), r["headSha"], int(age // 60), int(r["headSha"] in live or not nodes), r.get("headBranch") or "-")
except Exception: pass' 2>/dev/null)
    return 0
}

# enqueue <pr> <head>: put the PR in the queue, pinned to <head> (the node id is ghq_target's $gq_prid). Returns when GitHub accepted it, or when the call
# errored and the PR is queued or merged all the same; else fails the release (`fail` exits).
enqueue() {
    local pr="$1" head="$2" out enq_err
    if out="$(gh api graphql -f query='mutation($id:ID!,$h:GitObjectID!){enqueuePullRequest(input:{pullRequestId:$id,expectedHeadOid:$h}){mergeQueueEntry{state position}}}' -f id="$gq_prid" -f h="$head" 2>&1)" \
       && echo "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if not d.get("errors") and (d.get("data") or {}).get("enqueuePullRequest") else 1)' 2>/dev/null; then
        say "enqueued: the merge queue accepted the head ${head:0:7}"
        return 0
    fi
    # the call can error after the PR was queued or merged (a 504, a PR queued already by an earlier run of this release): read it once more before believing the error
    enq_err="$(echo "$out" | python3 -c '
import json, sys
lines = [l for l in sys.stdin.read().splitlines() if l.strip()]
msgs = []
for l in lines:
    try: msgs += [e.get("message", "") for e in (json.loads(l).get("errors") or [])]
    except Exception: pass
print("; ".join(m for m in msgs if m) or (lines[-1] if lines else "no answer"))' 2>/dev/null)"
    if ghq_read "$pr" && { [ "$gq_state" = MERGED ] || [ -n "$gq_entry" ]; }; then
        say "the enqueue call errored ($enq_err) but the PR is ${gq_state}${gq_entry:+, in the merge queue ($gq_entry)}: carrying on"
    else fail "merge" "the merge queue refused the PR: $enq_err"; fi
}

# ---- the one retry of the queue (the header, ONE RETRY). A drop for failed required checks is most often a flaky test: the same head passes the next time.
# Everything the retry rests on is read again. A job or check name comes from GitHub, so the words a log waiter looks for ("FAILED", "done:") are softened
# wherever one is written.
# mg_failed_run <commit>: what failed on the merge group's commit, read now: $mg_desc = "run <id> <url>, failed jobs: <names>[ (<n> still running when read)]".
# 1, with $mg_desc empty, when that cannot be read (3 tries) or no failed job of a workflow run is on it.
mg_failed_run() {
    local tries
    mg_desc=""
    [[ "$1" =~ ^[0-9a-f]{40}$ ]] || return 1
    for tries in 1 2 3; do
        mg_desc="$(GH_TTL=0 checks_of "$1" | python3 -c '
import json, re, sys
repo = sys.argv[1]
cs = json.load(sys.stdin)
bad = [c for c in cs if c["bucket"] == "fail"]
ids = sorted({m.group(1) for m in (re.search("/actions/runs/([0-9]+)", c["url"]) for c in bad) if m}, key=int)
if not ids: sys.exit(1)
names = sorted(" ".join(c["name"].split()).replace("FAILED", "failed").replace("done:", "done")[:60] for c in bad)
running = sum(c["bucket"] == "pending" for c in cs)
print(", ".join("run %s https://github.com/%s/actions/runs/%s" % (i, repo, i) for i in ids) + ", failed jobs: " + ", ".join(names[:8])
      + (" and %d more" % (len(names) - 8) if len(names) > 8 else "") + (" (%d still running when read)" % running if running else ""))' "$REPO")" && return 0
        mg_desc=""
        [ $tries = 3 ] || sleep "$((POLL < 10 ? POLL : 10))"
    done
    return 1
}
# retry_check <pr> <queued head>: may the PR, just removed for failed checks (ghq_reason's and mg_failed_run's answers in hand), go into the queue a second
# time? 0: yes, with $gq_prid read again for the enqueue. 1: no, with why in $retry_no. Anything that cannot be read is a no.
retry_check() {
    local pr="$1" head="$2" view vals state= mergeable= draft= oid= tries=0 checks verdict
    retry_no=""
    [[ ",$gq_parents," == *",$head,"* ]] || { retry_no="GitHub does not show the removed merge group as built from the queued head ${head:0:7}"; return 1; }
    [ -n "$mg_desc" ] || { retry_no="no failed job of a workflow run can be read on the merge group's commit"; return 1; }
    while :; do
        view="$(gh pr view "$pr" --repo "$REPO" --json state,mergeable,isDraft,headRefOid 2>/dev/null)" && vals="$(echo "$view" | python3 -c '
import json,sys
d=json.load(sys.stdin)
print(d["state"], d["mergeable"], "no" if d["isDraft"] is False else "yes", d["headRefOid"])' 2>/dev/null)" || vals=""
        read -r state mergeable draft oid <<< "$vals"
        # unreadable, or mergeability still being computed (main may just have moved): ask again
        { [ -z "$vals" ] || { [ "$state" = OPEN ] && [ "$mergeable" = UNKNOWN ]; }; } && [ "$tries" -lt 12 ] || break
        tries=$((tries + 1)); sleep "$((POLL < 10 ? POLL : 10))"
    done
    [ -n "$vals" ] || { retry_no="the PR cannot be read again"; return 1; }
    [ "$state" = OPEN ] || { retry_no="the PR is $state"; return 1; }
    [ "$draft" = no ] || { retry_no="the PR is a draft"; return 1; }
    [ "$oid" = "$head" ] || { retry_no="the PR head is now ${oid:0:7}, not the queued ${head:0:7}"; return 1; }
    [ "$mergeable" = MERGEABLE ] || { retry_no="GitHub says $mergeable (a conflict with main, or still computing)"; return 1; }
    checks="$(GH_TTL=0 checks_of "$head")" || checks="[]"
    verdict="$(echo "$checks" | checks_verdict)"
    if [ "$verdict" != pass ]; then
        retry_no="$(echo "$checks" | python3 -c 'import json,sys; print(", ".join(c["name"]+"="+c["bucket"] for c in json.load(sys.stdin) if c["bucket"] not in ("pass","skipping")))')"
        retry_no="${retry_no//FAILED/failed}"; retry_no="${retry_no//done:/done}"
        retry_no="the PR's own checks are not green now (${retry_no:-none with a verdict, or they cannot be read})"
        return 1
    fi
    gq_mq=""; gq_prid=""
    for tries in 1 2 3; do ghq_target "$pr" && break; [ $tries = 3 ] || sleep "$((POLL < 10 ? POLL : 10))"; done
    [ "$gq_mq" = 1 ] || { retry_no="main's merge queue is off, or GitHub's answer about it cannot be read"; return 1; }
}

# ---- the conflict mend (the header, THE CONFLICT MEND). git only, no GitHub call but the one read of the PR head after the push. Runs inside run(): $pr, $view and fail are its.
mgit() { GIT_TERMINAL_PROMPT=0 timeout "${SALA_RELEASE_MEND_GIT_TIMEOUT:-120}" git "$@"; }   # a git call that talks to the remote: never asks for a password, never hangs
mend_clean() {  # the temporary worktree and its folder, on every way out
    [ -n "$MEND_TMP" ] || return 0
    git -C "$HERE" worktree remove --force "$MEND_TMP/wt" >/dev/null 2>&1; git -C "$HERE" worktree prune >/dev/null 2>&1
    rm -rf "$MEND_TMP"; MEND_TMP=""
}
# mend_work <branch>: merge main into the PR head in $MEND_TMP/wt. Returns 0 when the merge was pushed to the PR branch ($mend_sha the pushed commit, $mend_files the generated paths that conflicted);
# 1 when it was refused ($mend_why); 2 when a conflicted path is hand-written ($mend_files, nothing pushed). A path is generated when .github/single-writer-files on main lists it (a folder
# entry, with or without a closing /, stands for every file under it); the list is main's, so a PR cannot widen it. Never forces a push.
mend_work() {
    local branch="$1" wt="$MEND_TMP/wt" main head p e rc remote_head
    local -a conflicted=() hand=() gen=()
    mend_why=""; mend_files=""; mend_sha=""
    mgit -C "$HERE" fetch -q "$MEND_REMOTE" main >/dev/null 2>&1 && main="$(git -C "$HERE" rev-parse --verify -q 'FETCH_HEAD^{commit}')" \
        && mgit -C "$HERE" fetch -q "$MEND_REMOTE" "refs/pull/$pr/head" >/dev/null 2>&1 && head="$(git -C "$HERE" rev-parse --verify -q 'FETCH_HEAD^{commit}')" \
        || { mend_why="cannot fetch main and the PR head from $MEND_REMOTE"; return 1; }
    mapfile -t gen < <(git -C "$HERE" show "$main:.github/single-writer-files" 2>/dev/null | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' | grep -v -e '^#' -e '^$')
    [ "${#gen[@]}" -gt 0 ] || { mend_why="main has no .github/single-writer-files, so no file is known to be generated"; return 1; }
    git -C "$HERE" worktree add -q --detach "$wt" "$head" >/dev/null 2>&1 || { mend_why="cannot make a temporary worktree"; return 1; }
    git -C "$wt" merge -q --no-commit --no-ff "$main" >/dev/null 2>&1; rc=$?
    mapfile -d '' -t conflicted < <(git -C "$wt" diff --name-only --diff-filter=U -z 2>/dev/null)
    if [ "${#conflicted[@]}" = 0 ]; then
        git -C "$wt" merge --abort >/dev/null 2>&1
        mend_why="merging main ${main:0:7} into the PR head ${head:0:7} here gives no conflicted file (merge exit $rc), so there is nothing to mend"; return 1
    fi
    for p in "${conflicted[@]}"; do
        for e in "${gen[@]}"; do e="${e%/}"; if [ "$p" = "$e" ] || [[ "$p" == "$e"/* ]]; then continue 2; fi; done
        hand+=("$p")
    done
    if [ "${#hand[@]}" -gt 0 ]; then
        git -C "$wt" merge --abort >/dev/null 2>&1
        mend_files="$(printf '%s, ' "${hand[@]}")"; mend_files="${mend_files%, }"; return 2
    fi
    mend_files="$(printf '%s, ' "${conflicted[@]}")"; mend_files="${mend_files%, }"
    for p in "${conflicted[@]}"; do   # in a merge of main into the PR head, "theirs" is main
        git -C "$wt" checkout -q --theirs -- "$p" >/dev/null 2>&1 && git -C "$wt" add -- "$p" >/dev/null 2>&1 || { mend_why="cannot take main's copy of $p"; return 1; }
    done
    git -C "$wt" commit -q -m "Merge main into $branch: take main's generated files" >/dev/null 2>"$MEND_TMP/commit.log" \
        || { mend_why="cannot commit the merge: $(tail -n 1 "$MEND_TMP/commit.log" | cut -c1-200)"; return 1; }
    mend_sha="$(git -C "$wt" rev-parse HEAD)"
    mgit -C "$wt" push -q "$MEND_REMOTE" "HEAD:refs/heads/$branch" >/dev/null 2>"$MEND_TMP/push.log" \
        || { mend_why="the push to $branch was rejected ($(tail -n 1 "$MEND_TMP/push.log" | cut -c1-200))"; mend_sha=""; return 1; }
    remote_head="$(mgit -C "$wt" ls-remote "$MEND_REMOTE" "refs/heads/$branch" 2>/dev/null | cut -f1)"
    [ "$remote_head" = "$mend_sha" ] || { mend_why="pushed ${mend_sha:0:7}, but $MEND_REMOTE shows ${remote_head:-nothing} for $branch"; mend_sha=""; return 1; }
    return 0
}
# mend_wait_head <sha>: 0 once GitHub shows <sha> as the PR's head (looked for up to MEND_WAIT s), 1 when it does not ($mend_seen = what it shows).
mend_wait_head() {
    local want="$1" waited=0 step=$((POLL < 5 ? POLL : 5))
    while :; do
        mend_seen="$(gh pr view "$pr" --repo "$REPO" --json headRefOid,state 2>/dev/null | python3 -c '
import json,sys
try: print(json.load(sys.stdin)["headRefOid"])
except Exception: print("")')"
        [ "$mend_seen" != "$want" ] || return 0
        [ "$waited" -lt "$MEND_WAIT" ] || return 1
        sleep "$step"; waited=$((waited + step))
    done
}
# mend_run <step>: the one mend of a release, for a PR in conflict with main ($pr, $view). 0 = the merge is pushed and GitHub shows it as the PR's head (the caller waits for the checks of that head,
# $mend_head); 1 = nothing was pushed, one "mend refused" line says why (the caller fails as it always did); a conflict in a hand-written file ends the release here, naming the files.
mend_run() {
    local step="$1" branch cross rc old_traps
    [ "$MEND" = on ] || return 1
    if [ "$mends" -ge "$MEND_MAX" ]; then say "mend refused: a conflict was mended $mends time(s) in this release already (SALA_RELEASE_MEND_MAX=$MEND_MAX)"; return 1; fi
    cross="$(echo "$view" | python3 -c 'import json,sys; print("fork" if json.load(sys.stdin).get("isCrossRepository") else "")')"
    branch="$(echo "$view" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("headRefName") or "")')"
    if [ -n "$cross" ]; then say "mend refused: the PR comes from a fork, whose branch this repository cannot push to"; return 1; fi
    [ -n "$branch" ] || { say "mend refused: GitHub names no head branch for the PR"; return 1; }
    mends=$((mends + 1))
    MEND_TMP="$(mktemp -d "${TMPDIR:-/tmp}/salamander-mend-$pr.XXXXXX")" || { MEND_TMP=""; say "mend refused: cannot make a temporary folder"; return 1; }
    old_traps="$(trap -p EXIT TERM INT)"
    trap 'mend_clean; q_end' EXIT; trap 'exit 143' TERM; trap 'exit 130' INT
    mend_work "$branch"; rc=$?
    mend_clean; trap - EXIT TERM INT; [ -z "$old_traps" ] || eval "$old_traps"
    case "$rc" in
        0) ;;
        2) fail "$step" "merge conflict in hand-written files: $mend_files; the PR author merges main and resolves them" ;;
        *) say "mend refused: $mend_why"; return 1 ;;
    esac
    say "mend: PR #$pr conflicted with main only in generated files ($mend_files): took main's, pushed the merge ${mend_sha:0:7} to $branch"
    mend_wait_head "$mend_sha" || fail "$step" "the conflict was mended and ${mend_sha:0:7} pushed to $branch, but GitHub still shows ${mend_seen:0:7} as the PR's head after $MEND_WAIT s; release.sh $pr again"
    mend_head="$mend_sha"; mend_note=" · a merge conflict in generated files was mended: the merge ${mend_sha:0:7} was pushed to $branch"
    return 0
}

# codex_review_start <pr>: start `salamander codex-review <repo> <pr>` (the trial review, docs/codex-review.md) detached and leave it. It gets its own transient user
# unit, because this script runs in one and systemd ends a unit's whole cgroup when its main process exits, which would cut a review that outlives the release; with
# no user manager (or no systemd-run) it falls back to `setsid nohup`. The output goes to its own log, never into the release's. Always returns 0 and says one line.
codex_review_start() {
    local pr="$1" crlog="$LOGDIR/codex-review-pr-$1.log" unit v; local -a senv=()
    unit="salamander-codex-review-$pr-$(date +%s)"
    if [ ! -x "$HERE/bin/salamander" ]; then say "codex-review not started: no bin/salamander in $HERE"; return 0; fi
    for v in PATH XDG_STATE_HOME SALA_CONFIG SALA_CODEX_REVIEW SALA_CODEX_BIN SALA_CODEX_HOME SALA_CODEX_MAX_DIFF SALA_CODEX_TIMEOUT SALA_CODEX_PUBLIC_SCAN SALA_CODEX_SCAN_TIMEOUT; do
        [ -n "${!v+x}" ] && senv+=("--setenv=$v=${!v}")
    done
    if systemd-run --user --quiet --collect --unit "$unit" -p "StandardOutput=append:$crlog" -p "StandardError=append:$crlog" "${senv[@]}" \
           "$HERE/bin/salamander" codex-review "$REPO" "$pr" </dev/null >/dev/null 2>&1; then
        say "codex-review started for PR #$pr (unit $unit, output $crlog)"
    elif (setsid nohup "$HERE/bin/salamander" codex-review "$REPO" "$pr" >> "$crlog" 2>&1 </dev/null &) 2>/dev/null; then
        say "codex-review started for PR #$pr (detached, no user unit; output $crlog)"
    else
        say "codex-review not started: neither systemd-run nor setsid could start it"
    fi
    return 0
}

# regen_start <pr>: after a release ended "done", start .github/scripts/regen-pr.sh (CONTRIBUTING.md, *Generated files*) detached and leave it: it opens one pull request that
# regenerates the generated files when main's differ, or logs why not. Best effort: a missing script, a refused start or a failing script changes nothing about this release,
# and this function always returns 0. Like codex_review_start it gets its own transient user unit (this script runs in one, and systemd ends a unit's whole cgroup when its main
# process exits), with `setsid nohup` as the fallback; its one line ("regen: opened PR #N" / "regen: nothing to regenerate" / "regen: skipped: <why>") is appended to this
# release's log. It does not release the pull request it opens, and the release of that one finds no difference to regenerate.
regen_start() {
    local pr="$1" rlog="$LOGDIR/pr-$1.log" unit v; local -a senv=()
    unit="salamander-regen-$pr-$(date +%s)"
    if [ ! -f "$HERE/.github/scripts/regen-pr.sh" ]; then say "regen: skipped: no .github/scripts/regen-pr.sh in $HERE"; return 0; fi
    for v in PATH XDG_STATE_HOME REGEN_CMD REGEN_REPO REGEN_STALE_HOURS GH_TOKEN GH_HOST; do
        [ -n "${!v+x}" ] && senv+=("--setenv=$v=${!v}")
    done
    if systemd-run --user --quiet --collect --unit "$unit" -p "WorkingDirectory=$HERE" -p "StandardOutput=append:$rlog" -p "StandardError=append:$rlog" "${senv[@]}" \
           bash "$HERE/.github/scripts/regen-pr.sh" "$MEND_REMOTE" </dev/null >/dev/null 2>&1; then
        say "regen: started (unit $unit)"
    elif (cd "$HERE" || exit 1; setsid nohup bash "$HERE/.github/scripts/regen-pr.sh" "$MEND_REMOTE" >> "$rlog" 2>&1 </dev/null &) 2>/dev/null; then   # `;` and not `&&`: the `&` must hold the one command, or its shell keeps the release's output open until the script ends
        say "regen: started (detached, no user unit)"
    else
        say "regen: skipped: neither systemd-run nor setsid could start it"
    fi
    return 0
}

# ---- the live guard (CONTRIBUTING.md, *The fast lane*). A fast-lane change skips the heavy test shards, so after its deploy the live page is asked whether it really serves the
# change: each touched .css / i18n-*.js file is fetched from the running sala-web over its unix socket and compared byte for byte with the production checkout's HEAD copy (read at every look: releases
# are not serialized with the guard, so a later fast-lane release may have moved the file), and GET / must answer 200. When it does not match (after SALA_LIVE_GUARD_TRIES looks, SALA_LIVE_GUARD_SLEEP s
# apart: sala-web restarts after a deploy) the deploy lock is taken (SALA_LIVE_GUARD_LOCK_WAIT s at most), the page is looked at once more under it, and only a second failure opens a revert PR, never merged: `Release: auto` on it is the only hand-off.
# NEVER fails the release: every error is one `live guard:` log line and run() goes on. SALA_LIVE_GUARD=off skips it.
LG="${SALA_LIVE_GUARD:-on}"; LG_TRIES="${SALA_LIVE_GUARD_TRIES:-10}"; LG_SLEEP="${SALA_LIVE_GUARD_SLEEP:-3}"; LG_DRY=0; LG_TMP=""
LG_LOCK_WAIT="${SALA_LIVE_GUARD_LOCK_WAIT:-300}"; [[ "$LG_LOCK_WAIT" =~ ^[0-9]+$ ]] || LG_LOCK_WAIT=300
# the deploy lock is deploy.sh's own: <state>/deploy.lock, state = SALA_DEPLOY_STATE, else the log dir (SALA_LOG_DIR, the config file's SALA_LOG_DIR, else ~/.claude); same derivation as deploy.sh
LG_STATE="$( (grep -E '^SALA_LOG_DIR=' "${SALA_CONFIG:-$HOME/.config/salamander/config}" 2>/dev/null || true) | tail -1 | cut -d= -f2- | tr -d '"' )"
LG_STATE="${SALA_LOG_DIR:-${LG_STATE:-$HOME/.claude}}"; LG_STATE="${LG_STATE/#\~/$HOME}"; LG_STATE="${SALA_DEPLOY_STATE:-$LG_STATE}"
LG_SOCK="${SALA_WEB_SOCKET:-${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/sala-web/sala-web.sock}"
[[ "$LG_TRIES" =~ ^[0-9]+$ ]] && [ "$LG_TRIES" -ge 1 ] || LG_TRIES=10
[[ "$LG_SLEEP" =~ ^[0-9]+$ ]] || LG_SLEEP=3
lg_clean() {  # the temporary worktree and its folder, on every way out
    [ -n "$LG_TMP" ] || return 0
    git -C "$HERE" worktree remove --force "$LG_TMP/wt" >/dev/null 2>&1; git -C "$HERE" worktree prune >/dev/null 2>&1
    rm -rf "$LG_TMP"; LG_TMP=""
}
lg_get() { curl -s --max-time 10 --unix-socket "$LG_SOCK" -H @<(python3 -I "$HERE/lib/web-identity.py" 2>/dev/null) -o "$2" -w '%{http_code}' "http://localhost$1" 2>/dev/null; }   # <path> <outfile>: the HTTP status ("000" or nothing when curl failed)
# lg_look <path>…: one look at the live page against the checkout's HEAD copy of each path, read now (HEAD can move between looks; a path gone at HEAD is not asked); $lg_bad = one line per mismatch, empty when all matches. Returns 0 when it all matches.
lg_look() {
    local f="$LG_TMP/served" code got want p
    lg_bad=""
    code="$(lg_get / "$f")"; [ "$code" = 200 ] || lg_bad+="GET / answered ${code:-nothing} (expected 200)"$'\n'
    for p in "$@"; do
        git -C "$HERE" cat-file -e "HEAD:$p" 2>/dev/null || continue
        want="$(git -C "$HERE" show "HEAD:$p" | sha256sum | cut -c1-64)"
        code="$(lg_get "/static/${p##*/}" "$f")"
        if [ "$code" != 200 ]; then lg_bad+="$p: GET answered ${code:-nothing} (expected 200); expected sha256 ${want:0:12}"$'\n'
        else got="$(sha256sum < "$f" | cut -c1-64)"; [ "$got" = "$want" ] || lg_bad+="$p: expected sha256 ${want:0:12}, served ${got:0:12}"$'\n'; fi
    done
    [ -z "$lg_bad" ]
}
# lg_lock_look <path>…: the deploy lock (deploy.sh's, same file, same flock), waiting at most $LG_LOCK_WAIT s, one more look under it, then the lock is let go (the fd closed) before the caller goes on.
# Returns 0 when that look matches, 1 when it does not ($lg_bad), 2 when the lock could not be had in time.
lg_lock_look() {
    local fd rc
    if command -v flock >/dev/null 2>&1; then
        mkdir -p "$LG_STATE" 2>/dev/null; exec {fd}>"$LG_STATE/deploy.lock" || return 2
        flock -w "$LG_LOCK_WAIT" "$fd" || { exec {fd}>&-; return 2; }
    else fd=""; fi
    lg_look "$@"; rc=$?
    [ -z "$fd" ] || exec {fd}>&-
    return $rc
}
# lg_added <sha> <path>: up to 5 i18n keys or hex colors the change added to <path>, for a human reader of the log
lg_added() {
    local d; d="$(git -C "$HERE" diff -U0 "$1^1" "$1" -- "$2" 2>/dev/null | grep '^+' | grep -v '^+++')"
    case "$2" in
        *.css) printf '%s\n' "$d" | grep -oE '#[0-9A-Fa-f]{3,8}\b' | awk '!s[$0]++' | head -5 | paste -sd, - | sed 's/,/, /g' ;;
        *) printf '%s\n' "$d" | sed -n 's/^+ *"\([^"]*\)":.*/\1/p' | awk '!s[$0]++' | head -5 | paste -sd, - | sed 's/,/, /g' ;;
    esac
}
# lg_revert <pr> <sha> <title> <what did not match>: the revert PR, once ($LG_TMP exists). Returns 0 whatever happens; every outcome is a log line and at most one message.
lg_revert() {
    local pr="$1" sha="$2" title="$3" why="$(printf '%s' "$4" | tr '\n' ';' | sed 's/;$//')" detail="$4" branch="revert/pr-$1" wt="$LG_TMP/wt" body="$LG_TMP/body.md" ptitle="revert: PR #$1 failed the live check" out url base np rc
    local -a mflag=()
    out="$(mgit -C "$HERE" ls-remote --heads "$MEND_REMOTE" "refs/heads/$branch" 2>&1)" || { say "live guard: cannot look for $branch on $MEND_REMOTE, no revert PR opened: ${out:0:200}"; return 0; }
    [ -z "$out" ] || { say "live guard: $branch already exists on $MEND_REMOTE, no second revert PR opened"; return 0; }
    url="$(timeout 60 gh pr list --repo "$REPO" --head "$branch" --state open --json url --jq '.[].url' 2>&1)" || { say "live guard: cannot list the open PRs of $branch, no revert PR opened: ${url:0:200}"; return 0; }
    [ -z "$url" ] || { say "live guard: an open PR from $branch exists already ($(echo "$url" | head -1)), no second revert PR opened"; return 0; }
    mgit -C "$HERE" fetch -q "$MEND_REMOTE" main >/dev/null 2>&1 && base="$(git -C "$HERE" rev-parse --verify -q 'FETCH_HEAD^{commit}')" \
        || { say "live guard: cannot fetch main from $MEND_REMOTE, no revert PR opened"; [ "$LG_DRY" = 1 ] || tell "[release] PR #$pr failed the live check after its fast-lane deploy; no revert PR could be opened (cannot fetch main); nothing was merged: $why"; return 0; }
    git -C "$HERE" worktree add -q --detach "$wt" "$base" >/dev/null 2>&1 || { say "live guard: cannot make a temporary worktree, no revert PR opened"; return 0; }
    np="$(git -C "$HERE" rev-list --parents -n1 "$sha" 2>/dev/null | wc -w)"; [ "$np" -gt 2 ] && mflag=(-m 1)
    # no default message: it names the merged branch and its owner, which a push check on a public repo refuses; the commit carries the PR number only
    if ! out="$(git -C "$wt" revert --no-commit "${mflag[@]}" "$sha" 2>&1 && git -C "$wt" commit -q -m "$ptitle" -m "Reverts the merge of PR #$pr." 2>&1)"; then
        git -C "$wt" revert --abort >/dev/null 2>&1
        say "live guard: the revert of ${sha:0:7} does not apply cleanly on main ${base:0:7}, aborted, no revert PR opened: $(echo "$out" | tail -n 1 | cut -c1-200)"
        [ "$LG_DRY" = 1 ] || tell "[release] PR #$pr failed the live check after its fast-lane deploy, and its revert does not apply cleanly on main (${base:0:7}); no revert PR opened, nothing was merged: $why"
        return 0
    fi
    {   printf '## Why\n\nPR #%s was deployed through the fast lane (the heavy test shards were skipped) and the live page does not serve it: %s\n\n' "$pr" "$(echo "$title" | cut -c1-120)"
        printf '## What changed\n\nReverts merge commit %s of PR #%s on top of main %s (`git revert -m 1`).\n\n' "${sha:0:7}" "$pr" "${base:0:7}"
        printf '## Verification\n\nrelease.sh looked at the live page %s time(s), %s s apart, over the sala-web socket. What did not match:\n\n' "$LG_TRIES" "$LG_SLEEP"
        printf '%s' "$detail" | head -n 20 | sed 's/^/- /'
        printf '\nOpened by release.sh; it merged, queued and released nothing.\n\nRelease: auto\n'
    } > "$body"
    if [ "$LG_DRY" = 1 ]; then
        say "live guard: dry run: would push $branch (the revert of ${sha:0:7} on main ${base:0:7}) to $MEND_REMOTE and open a PR in $REPO titled \"$ptitle\" (last body line: Release: auto); nothing pushed or created"
        return 0
    fi
    mgit -C "$wt" push -q "$MEND_REMOTE" "HEAD:refs/heads/$branch" >/dev/null 2>"$LG_TMP/push.log" \
        || { say "live guard: the push of $branch was rejected, no revert PR opened ($(tail -n 1 "$LG_TMP/push.log" | cut -c1-200))"; return 0; }
    url="$(timeout 120 gh pr create --repo "$REPO" --base main --head "$branch" --title "$ptitle" --body-file "$body" 2>&1)"; rc=$?
    if [ $rc -ne 0 ] || [ -z "$url" ]; then
        say "live guard: $branch is pushed but the PR was not created (exit $rc): ${url:0:200}"
        tell "[release] PR #$pr failed the live check after its fast-lane deploy; branch $branch is pushed on $REPO but opening its revert PR failed; nothing was merged: $why"; return 0
    fi
    url="$(echo "$url" | tail -n 1)"; say "live guard: opened the revert PR $url (nothing merged)"
    tell "[release] PR #$pr failed the live check after its fast-lane deploy: the page does not serve it. Revert PR $url opened; nothing was merged or released"
    return 0
}
# lg_work <pr> <sha> <title>: the guard's steps; always returns 0
lg_work() {
    local pr="$1" sha="$2" title="$3" fl p n=0 out ok=0 added
    local -a files=() kept=()
    git -C "$HERE" merge-base --is-ancestor "$sha" HEAD 2>/dev/null || { say "live guard: the checkout no longer contains ${sha:0:7}, skipped"; return 0; }
    fl="$(python3 "$HERE/.github/scripts/fastlane.py" "$sha^1" "$sha" 2>&1)" || { say "live guard: fastlane.py could not run, skipped: $(printf '%s' "$fl" | tail -n 1 | cut -c1-200)"; return 0; }
    # not a pipe: under pipefail, grep -q leaving early kills the writer and a match reads as none
    grep -qx 'fast=true' <<<"$fl" || { say "live guard: not a fast-lane change, skipped"; return 0; }
    mapfile -t files < <(git -C "$HERE" diff --name-only "$sha^1" "$sha" 2>/dev/null | grep -E '^web/src/sala_web/static/([^/]+\.css|i18n-[A-Za-z0-9_-]+\.js)$')
    [ "${#files[@]}" -gt 0 ] || { say "live guard: the fast-lane change touches no stylesheet or i18n file, so nothing live to check"; return 0; }
    for p in "${files[@]}"; do
        added="$(lg_added "$sha" "$p")"; [ -z "$added" ] || say "live guard: ${p##*/} adds: $added"
        if git -C "$HERE" cat-file -e "HEAD:$p" 2>/dev/null; then kept+=("$p"); else say "live guard: ${p##*/} no longer exists at the checkout's HEAD, left out of the check"; fi
    done
    files=("${kept[@]}")
    [ "${#files[@]}" -gt 0 ] || { say "live guard: none of the touched files is left at the checkout's HEAD, skipped"; return 0; }
    LG_TMP="$(mktemp -d "$LOGDIR/live-guard-$pr.XXXXXX")" || { LG_TMP=""; say "live guard: cannot make a temporary folder, skipped"; return 0; }
    while [ "$n" -lt "$LG_TRIES" ]; do
        n=$((n + 1))
        if lg_look "${files[@]}"; then ok=1; break; fi
        [ "$n" -ge "$LG_TRIES" ] || sleep "$LG_SLEEP"
    done
    if [ "$ok" = 1 ]; then say "live guard: ok: ${#files[@]} file(s) served as the checkout's HEAD has them (${files[*]##*/}) and GET / answered 200 (look $n of $LG_TRIES)"; return 0; fi
    say "live guard: the live page does not serve PR #$pr after $n look(s): $(printf '%s' "$lg_bad" | tr '\n' ';' | sed 's/;$//')"
    lg_lock_look "${files[@]}"; ok=$?
    if [ "$ok" = 0 ]; then say "live guard: ok after a second look under the deploy lock"; return 0; fi
    if [ "$ok" = 2 ]; then
        say "live guard: the deploy lock ($LG_STATE/deploy.lock) was not free within $LG_LOCK_WAIT s, so a deploy is running: no revert PR opened"
        [ "$LG_DRY" = 1 ] || tell "[release] PR #$pr failed the live check after its fast-lane deploy, but a deploy was running (the deploy lock was held for $LG_LOCK_WAIT s), so no revert PR was opened; nothing was merged: $(printf '%s' "$lg_bad" | tr '\n' ';' | sed 's/;$//')"
        return 0
    fi
    say "live guard: still failing under the deploy lock: $(printf '%s' "$lg_bad" | tr '\n' ';' | sed 's/;$//')"
    lg_revert "$pr" "$sha" "$title" "$lg_bad"
    return 0
}
# live_guard <pr> <merge commit> <title>: always returns 0, and removes its temporary folder on every way out
live_guard() {
    local old_traps
    [ "$LG" = off ] && { say "live guard: skipped (SALA_LIVE_GUARD=off)"; return 0; }
    old_traps="$(trap -p EXIT TERM INT)"
    trap 'lg_clean; q_end' EXIT; trap 'exit 143' TERM; trap 'exit 130' INT
    lg_work "$1" "$2" "$3" || say "live guard: stopped by an error"
    lg_clean; trap - EXIT TERM INT; [ -z "$old_traps" ] || eval "$old_traps"
    return 0
}

run() {
    local pr="$1" want_merged="${2:-}" log="$LOGDIR/pr-$1.log" title sha changed live_sha
    local retry_note=""   # set once the PR is queued a second time: every later failure's line carries it
    exec > >(tee -a "$log") 2>&1
    say "release of PR #$pr starts in $HERE ($REPO)"
    fail() { say "FAILED at $1: $2$retry_note"; tell "[release] PR #$pr FAILED at $1: $2$retry_note · log $log"; exit 1; }
    # UNKNOWN is GitHub still computing mergeability (right after another merge to main): ask again, up to 2 min
    local view tries=0
    while :; do
        view="$(gh pr view "$pr" --repo "$REPO" --json state,mergeable,title,headRefName,isCrossRepository,mergeCommit 2>&1)" || fail "pr view" "$(echo "$view" | tail -1)"
        grep -q '"state":"OPEN"' <<<"$view" && grep -q '"mergeable":"UNKNOWN"' <<<"$view" && [ "$tries" -lt 12 ] || break
        tries=$((tries + 1)); sleep 10
    done
    title="$(echo "$view" | python3 -c 'import json,sys; print(json.load(sys.stdin)["title"])')"
    local state mergeable; state="$(echo "$view" | python3 -c 'import json,sys; print(json.load(sys.stdin)["state"])')"; mergeable="$(echo "$view" | python3 -c 'import json,sys; print(json.load(sys.stdin)["mergeable"])')"
    # MERGED: somebody merged it already (by hand, a merge helper), so main moved and the production checkout may not have
    # followed. The merge is skipped and the checks that matter are the ones on main's merge commit.
    local mode=open merge_sha= msha= head_sha= what=checks via=direct via_note= twice_note= branch= removed_why=
    if [ "$state" = MERGED ]; then
        mode=merged
        merge_sha="$(echo "$view" | python3 -c 'import json,sys; print((json.load(sys.stdin).get("mergeCommit") or {}).get("oid") or "")')"
        [ -n "$merge_sha" ] || fail "merge commit" "the PR is MERGED but GitHub names no merge commit"
        msha="${merge_sha:0:7}"; what="checks on main ($msha)"
    elif [ -n "$want_merged" ]; then
        fail "pr state" "the PR is $state, not merged (--merged is for a PR somebody already merged; release.sh <pr> merges an open one)"
    else
        [ "$state" = OPEN ] || fail "pr state" "the PR is $state"
        if [ "$mergeable" = CONFLICTING ] && mend_run "mergeable"; then mergeable=MERGEABLE; fi   # the one conflict mend; a refusal falls through to the failure below
        [ "$mergeable" = MERGEABLE ] || fail "mergeable" "GitHub says $mergeable (a conflict with main, or still computing)"
    fi
    say "PR #$pr: $title$([ "$mode" = merged ] && echo " (already merged as $msha)")"
    if [ "$mode" = open ]; then codex_review_start "$pr" || true; else say "codex-review not started: the PR is already merged"; fi
    # (The production checkout's drift check is not here any more: it runs after the merge, below, so a dirty checkout never stops a PR from merging.)
    # The buckets gh pr checks sorts a check into: pass, fail, pending, skipping, cancel. A job tests.yml's `changes` job
    # did not need (the web tests for a sala change, the suites for a web-only one) reports as skipping, which is a
    # verdict: it counts as neither a pass nor a pending. Only a pass settles the PR, so a PR whose every check were
    # skipped would wait like one with none (it cannot happen while `changes` itself reports, but a gate that merges on
    # nothing is the wrong default).
    # await_checks <sha>: wait for the checks and settle them (returns on a pass; a failure or the wait running out ends the release through `fail`). With no <sha> it
    # is the open PR before the merge (its head commit, followed when it moves, and the queue marker); with a <sha> it is that commit on main. $head_sha is the commit judged.
    await_checks() {
        local onsha="$1" waited=0 checks
        while :; do
            # Conditional, shared reads: gh_read sends the url's last ETag, a 304 is not counted by GitHub, and a read made
            # in the last GH_TTL s by any release on this box is reused. An open PR: its head commit (the PR can be pushed to while it
            # waits) and then that commit's check runs, which is what `gh pr checks` listed, in the same buckets.
            if [ -n "$onsha" ]; then head_sha="$onsha"
            else head_sha="$(gh_read "repos/$REPO/pulls/$pr" | python3 -c '
import json,sys
try: print(json.load(sys.stdin)["head"]["sha"])
except Exception: print("")')" || head_sha=""
                # after a conflict mend: the head GitHub shows must be the pushed one before any check is believed (a cached read can still show the old head)
                if [ -n "$mend_head" ]; then if [ "$head_sha" = "$mend_head" ]; then mend_head=""; else head_sha=""; fi; fi
            fi
            [ -n "$onsha" ] || q_write checks "${head_sha:-$q_head}"
            if [ -z "$head_sha" ]; then checks="[]"
            elif ci_note="$(ci_file_pending "$head_sha")"; then
                # the CI-run poller's file (lib/cipoll.py) shows a workflow run of this commit still going, so there is nothing to
                # ask GitHub: wait, exactly as a pending check run would make this loop wait. Only a "still going" can come from the file; a
                # finished, absent or stale answer falls to the check-runs read below, which alone gives a pass or a fail.
                say "$what: $ci_note; waiting on the ci-runs file, no GitHub call"
                checks='[{"name":"ci-runs file","bucket":"pending"}]'
            else
                checks="$(checks_of "$head_sha")" || checks="[]"
            fi
            local verdict; verdict="$(echo "$checks" | checks_verdict)"
            case "$verdict" in
                pass) say "$what pass: $(echo "$checks" | python3 -c '
import json,sys
cs=json.load(sys.stdin)
passed=[c["name"] for c in cs if c["bucket"]=="pass"]; skipped=[c["name"] for c in cs if c["bucket"]=="skipping"]
print(", ".join(passed) + ("; skipped, not needed by this change: " + ", ".join(skipped) if skipped else ""))')"; break ;;
                none) say "no check with a verdict yet$(echo "$checks" | python3 -c 'import json,sys; cs=json.load(sys.stdin); print(" (skipped: "+", ".join(c["name"] for c in cs)+")" if cs else "")')"
                    # main's commit with no check run at all: believed only after the grace, and only when GitHub also lists no
                    # workflow run for the commit (a run that was queued but has no job yet keeps the wait going)
                    if [ -n "$onsha" ] && [ $waited -ge "$GRACE" ]; then
                        local nruns; nruns="$(gh_read "repos/$REPO/actions/runs?head_sha=$onsha&per_page=1" | python3 -c '
import json,sys
try: print(int(json.load(sys.stdin)["total_count"]))
except Exception: print("?")')"
                        [ "$nruns" = 0 ] && { say "no workflow run on $msha either: nothing to wait for"; break; }
                    fi ;;
                fail) fail "checks" "a check failed$([ -n "$onsha" ] && echo " on main ($msha), so nothing was deployed"): $(echo "$checks" | python3 -c 'import json,sys; print(", ".join(c["name"]+"="+c["bucket"] for c in json.load(sys.stdin)))')" ;;
            esac
            [ $waited -lt $WAIT_CHECKS ] || fail "checks" "still pending after $((WAIT_CHECKS/60)) min$([ -n "$onsha" ] && echo " on main ($msha), so nothing was deployed")"
            sleep "$POLL"; waited=$((waited+POLL))
        done
    }
    if [ "$mode" = open ]; then q_begin "$pr"; await_checks ""; else await_checks "$merge_sha"; fi
    if [ "$mode" = merged ]; then
        say "PR #$pr was already merged (main's commit $msha); no merge, on to the deploy"
    else
        # 4. How the PR goes in is decided by what GitHub says about main: a merge queue on it (its ruleset is on) -> the PR is put in the queue and GitHub merges it once the entry's checks pass; none (no
        # such ruleset, or it is disabled) -> merged at once. SALA_RELEASE_MERGE=direct never asks (the way back with no API call), =queue refuses the direct merge.
        via=direct
        if [ "$MERGE_MODE" != direct ]; then
            local tries; gq_mq=""; gq_prid=""
            for tries in 1 2 3; do ghq_target "$pr" && break; [ $tries = 3 ] || sleep "$((POLL < 10 ? POLL : 10))"; done
            [ -n "$gq_mq" ] || fail "merge" "GitHub's answer about main's merge queue and the PR cannot be read, so it is not known whether the PR is put in the queue or merged at once (SALA_RELEASE_MERGE=direct merges at once)"
            [ "$gq_mq" = 1 ] && via=queue
            [ "$MERGE_MODE" != queue ] || [ "$via" = queue ] || fail "merge queue" "SALA_RELEASE_MERGE=queue, and main has no merge queue (the ruleset is off or disabled)"
        fi
        if [ "$via" = queue ]; then
            # one pass through the queue, and a second one only after a drop for failed required checks that retry_check allows (the header, ONE RETRY)
            local pass=1 since first_run="" first_at=0 rcq
            while :; do
                # a removal counts for a pass when it is dated at or after its enqueue, and after the removal that ended the first pass
                since="$(date +%s)"; [ "$since" -gt "$first_at" ] || since=$((first_at + 1))
                enqueue "$pr" "$head_sha"
                q_write queued "$head_sha"
                sweep_dropped_queue_runs || true
                wait_queue "$pr" "$since"; rcq=$?
                case "$rcq" in
                    0) break ;;
                    1) if [ "$gq_conflict" = 1 ] && mend_run "merge queue"; then   # removed for a conflict with main: mended, then the new head's checks, then the queue again
                           first_at="$gq_at"; q_write checks "$mend_head"; await_checks ""
                           say "queuing PR #$pr again because the conflict with main was mended; the new head ${head_sha:0:7}'s checks pass"
                           continue
                       fi
                       [ "$gq_checks" = 1 ] || fail "merge queue" "$removed_why; nothing was merged or deployed"
                       if mg_failed_run "$gq_mg"; then say "the merge group GitHub removed (commit ${gq_mg:0:7}): $mg_desc"; fi
                       if [ "$pass" = 2 ]; then
                           retry_note=""
                           fail "merge queue" "$removed_why twice, the second time after the one retry (first: $first_run; second: ${mg_desc:-its failed run cannot be read}); nothing was merged or deployed"
                       fi
                       retry_check "$pr" "$head_sha" || fail "merge queue" "$removed_why; nothing was merged or deployed; not queued again: $retry_no"
                       pass=2; first_run="$mg_desc"; first_at="$gq_at"
                       retry_note=" (this release queued the PR a second time, after the first merge group failed its required checks: $first_run)"
                       say "queuing PR #$pr again, the one retry of this release, because the merge group failed its required checks ($first_run); the head is still ${head_sha:0:7}, the PR is open, ready and mergeable and its own checks pass" ;;
                    2) fail "pr state" "the PR was closed while it waited for the merge queue" ;;
                    *) fail "merge queue" "still in the queue or not merged $((QUEUE_WAIT/60)) min after the enqueue, which is as long as this release waits; if GitHub merges it later, release.sh --merged $pr deploys it" ;;
                esac
            done
            msha="${merge_sha:0:7}"; via_note=" through GitHub's merge queue"
            [ "$pass" = 1 ] || twice_note=" · queued twice: the first merge group failed its required checks ($first_run)"
            say "merged by GitHub's merge queue as $msha (the entry's checks ran on that commit); on to the deploy"
            # the head branch, as `gh pr merge --delete-branch` removes it: best effort, and never a branch of a fork
            if [ "$(echo "$view" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("isCrossRepository") and "fork" or "")')" != fork ]; then
                branch="$(echo "$view" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("headRefName") or "")')"
                if [ -n "$branch" ] && gh api "repos/$REPO/git/refs/heads/$branch" -X DELETE >/dev/null 2>&1; then say "deleted the head branch $branch"
                else say "head branch ${branch:-?} not deleted (GitHub refused, or it is gone)"; fi
            fi
        else
            # --admin: a ruleset limits who may update branches, so GitHub reports the PR as BLOCKED and gh refuses a plain merge client-side.
            # It does not skip the required checks (administrators are not exempt from them): a failing or unfinished one still refuses it.
            out="$(gh pr merge "$pr" --repo "$REPO" --merge --delete-branch --admin 2>&1)" || fail "merge" "$(echo "$out" | tail -1)"
            say "merged"
        fi
    fi
    # 5. The PR is merged: nothing below can un-merge it. The marker goes now (the PR is not waited on any more).
    q_end
    # The PR's merge commit, which the deploy is pinned to: main's commit when it was already merged or the queue made it, else what GitHub names
    # after our merge, else the first-parent merge of this checkout's origin/main or HEAD (a checkout that has not fetched yet does not show it)
    live_sha="$merge_sha"
    if [ -z "$live_sha" ]; then
        for tries in 1 2 3; do
            live_sha="$(gh pr view "$pr" --repo "$REPO" --json mergeCommit --jq '.mergeCommit.oid // empty' 2>/dev/null)"; [ "$live_sha" = null ] && live_sha=
            [ -z "$live_sha" ] || break
            [ $tries = 3 ] || sleep "$((POLL < 3 ? POLL : 3))"
        done
        [ -n "$live_sha" ] || live_sha="$(git -C "$HERE" log --first-parent --merges --format=%H --grep "Merge pull request #$pr from" -n1 $(git -C "$HERE" rev-parse --verify --quiet origin/main >/dev/null && echo origin/main) HEAD 2>/dev/null)"
    fi
    # From here every refusal is "merged, not deployed: <why>": the merge stands, the deploy is skipped, and the release itself succeeds (exit 0).
    not_deployed() { say "merged, not deployed: $1"; tell "[release] PR #$pr merged, not deployed: $1 — $title · log $log"; }
    [ -n "$live_sha" ] || { not_deployed "neither GitHub nor this checkout names the merge commit of PR #$pr, so there is nothing to pin the deploy to (release.sh --merged $pr deploys it once it shows)"; return 0; }
    msha="${live_sha:0:7}"
    # A deploy pause (CONTRIBUTING.md, What a deploy does): the merge goes through, the deploy waits. A release of an already merged PR is the by-hand
    # way past it: it deploys when main's checks on its commit pass, and a deploy that succeeds clears the pause.
    deploy_paused_why() {
        [ "$mode" = open ] && [ -f "$PAUSE" ] || return 1
        local w p r; w="$(sed -n 's/^when=//p' "$PAUSE" | head -1)"; p="$(sed -n 's/^pr=//p' "$PAUSE" | head -1)"; r="$(sed -n 's/^reason=//p' "$PAUSE" | head -1)"
        echo "deploys paused (since ${w:-?}, after PR #${p:-?} failed to deploy: ${r:-no reason recorded}); release.sh deploy --resume lifts it, then release.sh --merged $pr deploys this one"
    }
    local why out rc
    if why="$(deploy_paused_why)"; then not_deployed "$why"; return 0; fi
    out="$(./deploy.sh --check 2>&1)" || { echo "$out"; not_deployed "the production checkout has drifted: $(echo "$out" | sed -n 2p | sed 's/^ *//'); once it is clean, release.sh --merged $pr deploys it"; return 0; }
    say "production checkout clean"
    # the merge commit's own checks on main (a merged PR's were waited for above): the deploy runs only on a commit whose run passed
    if [ "$mode" = open ]; then what="checks on main ($msha)"; await_checks "$live_sha"; fi
    if why="$(deploy_paused_why)"; then not_deployed "$why"; return 0; fi   # a deploy that failed while this release waited
    out="$(DEPLOY_TO="$live_sha" SALA_RELEASE_RUN=1 SALA_DEPLOY_LOCK_WAIT=900 ./deploy.sh 2>&1)"; rc=$?; echo "$out"
    sha="$(git rev-parse --short HEAD)"
    if [ $rc -ne 0 ]; then
        # deploy.sh rolled the checkout back to last-good itself; one that refused before it touched the checkout (drift, a lock, a fetch) leaves nothing to pause for
        why="$(echo "$out" | tail -1)"
        case "$why" in
            "deploy refused:"*) fail "deploy" "$why (main is merged; the production checkout is unchanged at $sha; deploys are not paused; release.sh --merged $pr deploys it once the cause is fixed)" ;;
        esac
        printf 'when=%s\npr=%s\nreason=%s\n' "$(date -u +%FT%TZ)" "$pr" "$(echo "$why" | tr '\n\r' '  ' | cut -c1-300 | sed 's/ *$//')" > "$PAUSE.tmp" && mv -f "$PAUSE.tmp" "$PAUSE"
        fail "deploy" "$why (main is merged; the production checkout is at $sha; deploys are paused: release.sh deploy --resume lifts it, or release.sh --merged <pr> of a later green commit deploys)"
    fi
    changed="$(echo "$out" | sed -n 's/^changed: //p' | tail -1)"; changed="${changed:-see the log}"
    # only a deploy that moved the checkout to the pinned commit lifts the pause: one that changed nothing (the checkout was already at or past it) proves nothing about the failure that wrote it
    if [ -f "$PAUSE" ] && [ "$changed" != nothing ]; then rm -f "$PAUSE"; say "this deploy succeeded: the deploy pause is lifted"; fi
    say "done: $sha — $changed"
    regen_start "$pr" || true   # best effort, detached: the release is done whatever it does
    report_live "$pr" "$live_sha"
    [ "$changed" = nothing ] || live_guard "$pr" "$live_sha" "$title"   # the live guard (header): only after a deploy that moved the checkout, and it never fails the release
    # a deploy that changed nothing (the production checkout was already at origin/main: deploy.sh printed "changed: nothing") tells the
    # project nothing that its sessions do not already have: the line goes to the log only
    if [ "$changed" = nothing ]; then say "no message: the deploy changed nothing (the production checkout was already at main)"; return 0; fi
    tell "[release] PR #$pr merged and deployed$via_note$([ "$mode" = merged ] && echo " (it was already merged; the checks on main passed)") — $title — main at $sha; changed: $changed$twice_note$mend_note · log $log"
}

case "${1:-}" in
    --run)
        shift; want_merged=; [ "${1:-}" = --merged ] && { want_merged=1; shift; }
        [[ "${1:-}" =~ ^[0-9]+$ ]] || { echo "usage: release.sh --run [--merged] <pr>" >&2; exit 2; }; run "$1" "$want_merged" ;;
    --status)
        pr="${2:-}"; [ -n "$pr" ] || pr="$(ls -t "$LOGDIR"/pr-*.log 2>/dev/null | head -1 | sed -E 's/.*pr-([0-9]+)\.log/\1/')"
        [ -n "$pr" ] || { echo "no release yet"; exit 0; }
        st="$(systemctl --user is-active "salamander-release-$pr.service" 2>/dev/null)"   # prints "inactive" and exits 3 once the unit is gone
        case "$st" in active|activating|deactivating) ;; *) st=finished ;; esac
        echo "unit salamander-release-$pr: $st"
        tail -n 15 "$LOGDIR/pr-$pr.log" 2>/dev/null ;;
    --sweep-queue)
        case "${2:-}" in ''|--dry-run) sweep_dropped_queue_runs "${2:-}"; exit 0 ;; *) echo "usage: release.sh --sweep-queue [--dry-run]" >&2; exit 2 ;; esac ;;
    --live-guard)
        shift; [ "${1:-}" = --dry-run ] && { LG_DRY=1; shift; }
        lgsha="$(git -C "$HERE" rev-parse --verify -q "${1:-}^{commit}" 2>/dev/null)" || { echo "usage: release.sh --live-guard [--dry-run] <merge commit> [<pr>]" >&2; exit 2; }
        lgpr="${2:-$(git -C "$HERE" log -1 --format=%s "$lgsha" | sed -nE 's/^Merge pull request #([0-9]+) .*/\1/p')}"
        [[ "$lgpr" =~ ^[0-9]+$ ]] || { echo "release.sh --live-guard: no PR number in the subject of ${lgsha:0:7}; give it: release.sh --live-guard [--dry-run] <merge commit> <pr>" >&2; exit 2; }
        live_guard "$lgpr" "$lgsha" "$(git -C "$HERE" log -1 --format=%b "$lgsha" | sed -n 1p)"; exit 0 ;;
    deploy)
        case "${2:-}" in
            --resume)
                if [ -f "$PAUSE" ]; then echo "deploys resumed: removed $PAUSE ($(paste -sd' ' "$PAUSE" 2>/dev/null))"; rm -f "$PAUSE"
                else echo "deploys were not paused ($PAUSE does not exist)"; fi ;;
            *) echo "usage: release.sh deploy --resume" >&2; exit 2 ;;
        esac ;;
    ''|-h|--help) sed -n '2,101p' "$0"; exit 2 ;;
    *)
        flag=; [ "$1" = --merged ] && { flag=--merged; shift; }
        pr="${1:-}"; [[ "$pr" =~ ^[0-9]+$ ]] || { echo "usage: release.sh [--merged] <pr> | --status [pr] | --run [--merged] <pr> | deploy --resume" >&2; exit 2; }
        if systemctl --user is-active --quiet "salamander-release-$pr.service" 2>/dev/null; then echo "release of PR #$pr is already running (release.sh --status $pr)"; exit 1; fi
        systemd-run --user --quiet --collect --unit "salamander-release-$pr" -p WorkingDirectory="$HERE" \
            --setenv=PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" "$HERE/release.legacy.sh" --run $flag "$pr"     # gh and python3 as the shell sees them
        echo "started salamander-release-$pr: $([ -n "$flag" ] && echo "deploys the already merged PR #$pr once the checks on main pass" || echo "merges PR #$pr when its checks pass (an already merged one is only deployed)"), and reports to projects/salamander · log $LOGDIR/pr-$pr.log" ;;
esac
