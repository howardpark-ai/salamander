# The CI-run poller and its files

One resident process per machine polls GitHub Actions for the repos builders wait on, and every waiter reads its file instead of
asking GitHub. GitHub's REST budget (5,000 calls an hour) is the account's, shared by every tool and agent on the machine;
a builder or a release waiting on CI used to spend it with a read of its own every minute or less. Now the cost is fixed: one
conditional read a minute per repo in the list (a 304 answer to an
`If-None-Match` is not counted by GitHub), plus, for a repo with a builder, a conditional read of its queued runs every 5 minutes and a few
reads for a run that may be stuck ([A stuck run](#a-stuck-run)). For a repo that opts in, it also tells the builder about a failed run
([A failed run](#a-failed-run)).

| piece | where |
|---|---|
| the poller | `salamander ci-poll` (`lib/cipoll.sh`, `lib/cipoll.py`), run by `systemd/sala-cipoll.service` (resident, `Restart=always`, lane `none`) |
| the repo list | `~/.config/salamander/ci-repos` if the machine has one, else the tracked `lib/ci-repos`, which lists no repo, so a fresh install polls nothing and the poller's log says so (override: `SALA_CIPOLL_REPOS`); one `owner/name` a line, `#` comments; read every pass, so a repo added is polled from the next pass with no restart |
| the opt-in list | `~/.config/salamander/ci-notify-repos` if the machine has one, else the tracked `lib/ci-notify-repos`, which lists no repo, so no failed run is told about until a repo is named (override: `SALA_CIPOLL_NOTIFY_REPOS`); same format as the repo list, read every pass. A repo there must also be in the repo list |
| the files | `$XDG_STATE_HOME/salamander/ci-runs/<owner>__<repo>.json` (`~/.local/state/salamander/ci-runs/…` when `XDG_STATE_HOME` is unset; override: `SALA_CIRUNS_DIR`) |
| the reader | `salamander ci-runs <owner/repo> [--sha SHA] [--max-age SECS] [--text]` (`lib/cipoll.py runs`) |

## The file

One JSON object, one line, written atomically (a tmp file in the same folder, `fsync`, `rename`): a reader sees the old file or the new one, never half of one.

```json
{"repo":"owner/name","updated":1790000000,"updated_iso":"2026-01-01T00:00:00Z","runs":[
  {"id":1234567890,"name":"tests","head_sha":"0123456789abcdef0123456789abcdef01234567","head_branch":"main","event":"push",
   "status":"completed","conclusion":"failure","created_at":"2026-01-01T00:00:00Z","updated_at":"2026-01-01T00:07:00Z",
   "html_url":"https://github.com/owner/name/actions/runs/1234567890","run_attempt":1}]}
```

- `repo`: `owner/name`. `updated`: epoch seconds of the last SUCCESSFUL look at GitHub, set on every successful cycle, a `304 Not Modified` included
  (the data is as fresh as that look); `updated_iso`: the same in UTC. **A reader judges freshness by `updated`, never by the file's mtime.**
- `runs`: `GET repos/<repo>/actions/runs?per_page=30` (the 30 newest workflow runs of the repo, newest first, as GitHub orders them), each cut to
  `id, name, head_sha, head_branch, event, status, conclusion, created_at, updated_at, html_url, run_attempt`. `status` is `queued`, `in_progress` or
  `completed`; `conclusion` is `null` until completed, then `success`, `failure`, `cancelled`, `skipped`, `neutral`, `timed_out`, `action_required`…
  A re-run keeps the run's `id` and raises `run_attempt`.
- **It is a window, not a history.** Only the newest 30 runs of the repo are in it. A run of a commit that is NOT in the file may be a run that never
  existed or one that has scrolled out; the file cannot say which. It can say that a run is going, or has finished, when it lists it. Do not read an
  absence as "no workflow ran".
- **It is job-blind.** A workflow run, not its jobs or check runs: a check run of another GitHub App, or a job's own name, is not in it.

## When GitHub does not answer

On any error (a non-200/304 answer, no answer at all, a 200 that is not a run list) the poller **leaves the old file exactly as it was**, so its
`updated` ages and a reader sees it age, logs one line (`cipoll: <repo>: HTTP 500 …; file kept; backing off 0.2s (failure 1)`), and waits twice as long
before that repo's next look, doubling each failure up to `SALA_CIPOLL_BACKOFF_MAX` (600 s). A 403 or 429 that carries `Retry-After`, or `x-ratelimit-remaining: 0`
with an `x-ratelimit-reset`, waits for that (at most an hour) and reads **no repo** meanwhile, the budget being the account's. The first good look after
errors logs `reachable again`. A change in the runs is logged once; a look that found nothing new logs nothing. No token is ever logged (a token-shaped string
in `gh`'s error is replaced). The poller starts by removing a `*.tmp` file a killed one left.

## A stuck run

GitHub can leave a workflow run `queued` with an empty job list. Such a run never starts, reports no check and cannot be cancelled or rerun;
only a new run fixes it. `release.sh` of a project may handle the ones it waits on; the poller flags every other one it sees (a PR with no release
running, a push to main or to a queue branch, a scheduled or manual run). **It only says so**: it replaces, cancels and reruns nothing.

**What is flagged**: a run whose status is `queued`, whose attempt started (`run_started_at`, else `created_at`) 30 minutes ago or more
(`SALA_CIPOLL_STUCK_AFTER`), that is the newest run of its workflow, event and branch the poller has seen (an older one is superseded and
stays so), and whose jobs read (`repos/<repo>/actions/runs/<id>/jobs?per_page=1`) answers `total_count` 0 with no job. A run that has a job,
even a queued one, is waiting for a runner and is not flagged. A jobs read that fails or is not that answer flags nothing.

**Where it is seen**: the 30-run list may span less than the 30 minutes on a busy repo, so two things keep a run in view. Every queued run
seen is remembered and judged after it leaves the list. And for each repo with a builder, every 5 minutes (`SALA_CIPOLL_STUCK_LIST`, 300 s)
a conditional read of `repos/<repo>/actions/runs?status=queued&per_page=100` finds a queued run the poller never saw: one already stuck when
it started, or one that came and left the 30 while it was stopped or GitHub failed.

**Who is told**: the builder of the repo, from the repo table `sala job` reads ([units.md](units.md): `SALA_JOB_REPOS`, else
`~/.config/salamander/unit-repos.tsv`, else the tracked `lib/unit-repos.tsv`, which lists no repo): the `builder` column of the row whose
`github` column is that `owner/name` (the `*` row and an empty `github` name no repo). One line a repo, columns separated by tabs:

```
demo-web	~/demo-web	-	-	pr	projects/demo-web	demo-web-builder	-	example-org/demo-web
```

A repo with no builder there is logged once (`no builder for <repo> in the repo table …`), its jobs are not read and nothing is sent; a line
added later is used at once (a run still listed or remembered is then judged).

**How**: one message into that session's inbox, as a turn (`lib/cipoll-tell.sh`, sala's inbox push), naming the repo, workflow, run id, branch and
PR, event, URL and how to make a new run for that event (for a PR: close and reopen it, or push). A session that is not live, is paused or
takes no push gets nothing then: the message stays pending, is tried again every interval and is delivered when the session takes it. Nothing
goes to Slack or to the owner.

**Once**: `ci-stuck.json`, beside the `ci-runs` folder (`~/.local/state/salamander/ci-stuck.json`), written atomically, holds for each repo the
queued runs being watched, the pending messages and the delivered ones (the newest 500), so a restart sends nothing again. A run is marked
delivered right after the push, so a poller killed between the two sends it once more. While the file cannot be written, nothing is sent; a
file that is not a record is moved to `ci-stuck.json.bad`, and a run still stuck may then be flagged again.

**Cost and bounds**: the queued-runs read, one a repo with a builder every 5 minutes (a `304` is not counted), and nothing more until a run is
past the limit. Then at most `SALA_CIPOLL_STUCK_READS` (5) further reads in one pass: one for a run in the 30-run list (its jobs), two for any
other (the run, then its jobs); a run not found stuck is read again after `SALA_CIPOLL_STUCK_RECHECK` (600 s). Each of these reads is cut off
after `SALA_CIPOLL_STUCK_TIMEOUT` (20 s), and one that gives no usable answer ends its kind for that pass. None is made during a rate-limit
wait, one that meets a rate limit starts it, and a repo whose list read just failed is not judged.

**Limits**: a queued run older than the newest 100 queued ones is not found by that read; and an old stuck run whose replacement the poller
never saw is flagged once although it was replaced.

## A failed run

A repo named in the opt-in list gets one more notice: when a workflow's newest run on the repo's default branch fails, the builder is told. It
is off for every repo until the repo is named in `ci-notify-repos`, so no existing repo changes behavior.

**What is told**: a run in the repo's file that is `completed` with conclusion `failure` (not `cancelled`, `skipped`, `timed_out`), on the
repo's default branch, that is the newest run of its workflow on that branch (by `created_at`: a newer run that is still going, or green, replaces it,
and a run on another branch never does), and whose `updated_at` is 24 hours ago or less, so red runs from before the repo was added do not flood on the
first pass. The default branch is read with `gh api repos/<repo>` the first time a candidate is found and then once an hour; a read that fails
is logged and tried again in 5 minutes, and tells nothing meanwhile. The repo's own 30-run list is all that is judged: no job is read.

**Who is told, and how**: the same as a stuck run: the `builder` of the repo's row in the repo table, one message into its inbox as a turn
(`lib/cipoll-tell.sh`); nothing goes to Slack, to mail, to the board or to the owner. The message names the repo, workflow, run id, conclusion,
short head sha, branch and the run URL. A repo with no row, or a builder of `-`, is logged once (`no builder for <repo> … a failed run there is not
told`) and nothing is sent; a builder added later is used at once. A builder that is not live, is paused or takes no push gets nothing then,
and nothing is recorded: the run is judged again every pass and delivered once the builder takes it, if it is still the newest of its workflow and inside the 24 hours.

**Once**: `ci-failed.json`, beside the `ci-runs` folder, written atomically, holds for each repo the run ids already told (the newest 500), so a
restart tells nothing again. A run is recorded right after the push, so a poller killed between the two tells it once more. A file that is not a
record is moved to `ci-failed.json.bad`, and a run still in the window may then be told again.

**Turn it on**: add the repo's `owner/name` to `~/.config/salamander/ci-notify-repos`, make sure it is also in `ci-repos`, and that its row in
`~/.config/salamander/unit-repos.tsv` has a `builder`. No restart.

## Reading it

```
salamander ci-runs example-org/demo-web --sha 0123456        # the file's JSON, runs cut to the commits starting with the sha (7+ characters)
salamander ci-runs example-org/demo-docs --text              # a header (with the run url prefix once) and one tab-separated line a run: id, status/conclusion, branch, sha, name
```

| exit | meaning | stdout |
|---|---|---|
| 0 | the file is fresh (default `--max-age 120` seconds; `0` = no limit). With `--sha` and no run of it: `"runs":[]`, still 0 | the JSON (or the text) |
| 2 | usage, a repo that is not `owner/name`, a `--sha` of under 7 characters | none |
| 3 | no file for that repo: the poller does not poll it (ask for it to be added to the list) or has not run | none |
| 4 | the file is older than `--max-age`: the poller is not keeping it fresh (stopped, or GitHub has been failing) | none |
| 5 | the file is unreadable or has no `updated` | none |

On 3, 4 and 5 stderr says why. **Fall back on those**: read GitHub yourself, as you did before (`gh api` with the url's ETag, at your usual interval). A
caller that cannot tell "the file says nothing" from "GitHub says nothing" must treat both as "ask GitHub".

`release.sh` is the first caller (below). A builder waiting on CI for its own PR reads the file the same way:

```
salamander ci-runs example-org/demo-web --sha "$(git rev-parse HEAD)" --text || gh run watch …   # the fallback is the rule's: one background watch, --interval 60
```

## What release.sh does with it

`release.sh` runs stackshot's release engine, which asks `salamander ci-runs` about the commit it waits for and, like what is
described below, only ever waits longer because of the answer. The command names and settings in the rest of this section are
`release.legacy.sh`'s.

`release.legacy.sh` waits for a PR's checks by reading the commit's check runs every minute. Now, each look first asks `cipoll.py pending`: when the file
for the repo is fresh (`SALA_RELEASE_CIFILE_MAX_AGE`, 120 s; `0` = never use the file) **and lists a workflow run of that commit that has not completed**,
the look makes no check-runs call and the release goes on waiting (one log line: `… 1 of 1 run(s) of 0123456 not completed (file 18s old); waiting on the ci-runs file, no GitHub call`).
In every other case, which is: the run is listed as completed, no run of the commit is listed, the file is missing, stale or unreadable, or this checkout has no `lib/cipoll.py`,
the look is the check-runs read it always was, through `gh_read` with its ETag and its 60 s shared cache, and **that read alone decides pass or fail**. So the
file can only make a release wait, never pass or fail one, and no gate is weaker; what it saves is the wait's calls (the bulk of a release's cost: the 5 to 45
minutes a run takes).
Two consequences: a failing job is noticed when the file shows the workflow run completed (a minute or two after it fails, the run's other jobs having to finish
first), not at the moment the job fails as the check-runs read did; and a check run that belongs to no workflow run is read only once the workflow runs are done.

## Adding a repo

Add its line to `~/.config/salamander/ci-repos` (one `owner/name` a line; the poller reads the file every pass). The
poller costs one read a minute per repo whatever the number of waiters. For its stuck runs to be flagged, give it a builder too
([A stuck run](#a-stuck-run)). For its failed runs to be told, name it in `ci-notify-repos` too ([A failed run](#a-failed-run)).

A running poller keeps the code it started with: after a release that changes `lib/cipoll.py`, `systemctl --user restart sala-cipoll.service`.

## Installing the unit (after the release that adds it deploys)

`sala job add` writes a service and a timer, so it does not fit a resident service; the unit follows `sala-follow.service` (docs/units.md): the file is in
`systemd/`, linked by hand into the user unit folder.

```
ln -sf ~/salamander/systemd/sala-cipoll.service ~/.config/systemd/user/ && systemctl --user daemon-reload && systemctl --user enable --now sala-cipoll.service
```
