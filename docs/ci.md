# CI, the suites' tools and the clean-text check

A section named in *italics* is a heading on this page, on [`CONTRIBUTING.md`](../CONTRIBUTING.md) (the rules) or on one of its other pages: [`release.md`](release.md), [`deploy.md`](deploy.md), [`ci.md`](ci.md).

## CI

CI runs on GitHub's hosted runners unless a maintainer routes it elsewhere. A pull request's `web-shard` reads the variable `WEB_RUNNER`, the runners that carry the `browser` label, set only while enough of them are free to leave some for the merge queue (a runner takes one job at a time, so a shard never shares a runner with another job). `fast-check` and `pr-title-version` have
`runs-on: ubuntu-latest` and `smoke-macos` has `macos-latest`. `gate` is hosted too, except on a merge-queue entry (below). The heavy jobs (`tests.yml`'s `suites-shard`, `smoke.yml`'s `smoke-linux`) read the
repository variable `HEAVY_RUNNER`, the light ones (`tests.yml`'s `changes`, `suites` and `web`, `clean-text.yml`'s `clean-text`) read
`LIGHT_RUNNER`: each a JSON list of runner labels, set while enough self-hosted runners of that kind are free (online and not busy). Unset or empty, the job runs on
`ubuntu-latest`, and a pull request from a fork always does, so a fork's pull request and an outside contributor's run CI with nothing to configure.
A merge-queue entry (GitHub's queue, event `merge_group`, or a push to `queue/**`) runs `tests.yml`'s `changes`, `suites-shard`, `suites`, `web` and `gate` on the variable `QUEUE_RUNNER`:
our queue runners while at least 8 of them are free, else hosted. (`web-shard` reads `QUEUE_WEB_RUNNER` for a queue entry, the queue runners that carry `browser`, under the same free count and only while at least 2 of those with `browser` are online, and `WEB_RUNNER` while it is unset; `smoke.yml` and `clean-text.yml` still run a queue entry hosted.) The suites are written against Ubuntu 26.04's tmux 3.6
(`hosted-setup.sh` warns on another). A `suites-shard` job, hosted or self-hosted, runs two suites per CPU at once and never more than 8 (passed as `tests/run.sh -j`), not all of them.
Several runners can share one machine, so at most one `suites-shard` job per 10 CPUs (at least one) runs its suites on a machine at a time (`.github/scripts/suite-slot.sh`: a `flock` per slot, under the runners' shared `HOME`). A job with no free slot waits, says so in its log, and after 30 minutes runs anyway. A merge-queue job (event `merge_group`, or a push to `queue/**`) goes first: while one waits, no other job on that machine takes a slot. A hosted runner has one job and never waits. The limit holds between runners of one user; runners under different users do not see each other's slots.

**A VM builder's branches.** A builder in a VM makes branches that are pushed as `vm/<vm-name>/<branch>`. Their code never runs on a self-hosted runner: not on the pull request, and not in any merge-queue entry that holds it, its own or a later one stacked on it. Whatever the variables above say:

- `.github/workflows/route.yml` decides once a run. It is hosted, checks out nothing and answers `self_hosted`. Every job whose `runs-on:` can name a self-hosted runner needs it (`needs: route`) and starts the expression with `needs.route.outputs.self_hosted != 'true' && fromJSON('["ubuntu-latest"]') ||`. A job added without that fails `tests/vmrunner.sh`. `runner-guard-selftest.yml` is left out: it runs on `repository_dispatch` only, from `main`'s copy.
- A `route` job that fails or times out skips nothing: every job below it has a status function in its `if:`, reads no answer and is hosted.
- A pull request: the head branch's name. A push or a manual run: hosted on `vm/**` and `queue/**`, so a `sala mq` entry is hosted. `vm/` is matched in any letter case. The advisory review, which hands a token to an agent that reads the diff, does not run on a `vm/` pull request.
- An entry of GitHub's queue names no member's branch, so the decision walks its merge commits from the head down to `main` and reads the head branch of the pull request behind each one's second parent. A failed lookup, a commit that is not such a merge (another merge method), or a comparison longer than one reply is hosted.
- What this rests on, outside these files: the delivery of a VM's branch refuses any change under `.github/` (a pull request runs its own copy of the workflows); every branch that carries a VM's commits is pushed under `vm/`, since the name is all GitHub sees; and no self-hosted runner carries the label `ubuntu-latest`, `windows-latest` or `macos-latest`.
- So this holds only while the branch's workflows are unedited: a commit that reaches a `vm/` branch by another way and changes them can name any runner, and only a check on the runner itself holds against that.
- Once reviewed and merged, the code is `main`'s, and `main`'s runs use the self-hosted runners as before.

A hosted runner is a bare image, so a job that needs tools asks the local action `.github/actions/hosted-tools` (every step asks
`runner.environment`). It installs, per job:

| job | installed on a bare hosted image |
|---|---|
| `changes`, `clean-text` | nothing (git, bash, gh and python3 are on the image) |
| `suites-shard` (each of the two shards; the `suites` gate installs nothing) | Python 3.14 (`actions/setup-python`), uv (`astral-sh/setup-uv`, its cache keyed on `web/uv.lock`), tmux and lsof (apt), then `uv sync --frozen` in `web/` for `tests/neutral-install.sh`'s offline web check |
| `web-shard` (each of the eight shards; the `web` gate installs nothing; a self-hosted runner installs nothing and must already have uv, node, tmux, ttyd and Chrome, and skips the tests that need Caddy when it has none) | Python 3.14, uv, tmux (apt), ttyd 1.7.7 (the release's static binary, its sha256 pinned in `.github/scripts/hosted-setup.sh`), Caddy 2.11.9 (the release's tarball, its sha512 pinned there), and a check that the image's Google Chrome is there (a missing browser fails the job; the page tests would otherwise skip and read as a pass) |
| `smoke-linux` | tmux and lsof |

`.github/scripts/hosted-setup.sh <tmux|lsof|ttyd|caddy|chrome>...` does the installing and exits 0 at once unless the runner sets
`RUNNER_ENVIRONMENT=github-hosted`. A pull request from a fork runs with a read-only token and no secrets but can read repository
variables, so a variable is never a place for anything private: the clean-text deny list is a repository secret, which a fork's pull request does not receive, and that part of the check is skipped there.

**CI layout.** The merge queue is the full gate, a pull request is fast feedback, and `main` is not tested again:

- **The queue entry runs every suite and the web tests in full** (GitHub's `merge_group` run, or a push to `queue/**` for `sala mq`), on the commit that `main` becomes. What passes there is what lands, so `main` stays green,
  and a suite that `tests/suites.map` missed on the PR fails here, before the merge.
- **A pull request runs only what its change reaches** (`tests/suites.map`, below), so its feedback is quick.
- **A draft runs a short check alone:** the map check (`changes`), `lint` and `clean-text.yml`; no suite, no web test, no `fast-check`, no root or image job. Its `gate` job
  is named `draft check (suites not run)`, so the required check `gate` is not reported and nothing can merge on it. Marking the pull request ready (`ready_for_review`)
  runs everything. A draft's code, a `vm/` branch's included, is therefore tested only once it is marked ready.
- **A push to `main` runs no suite and no web test.** Its `changes` job runs (the map check), and `suites` and `web` report *skipped*, which the branch rule accepts and `release.sh` reads as a verdict. The pushed commit is the one the queue
  tested, so a rerun would test the same tree twice.
- **A release takes the commit the queue tested:** `release.sh` puts the PR in the queue pinned to its head, waits for MERGED and for `main`'s push run on the merge commit the queue made (`changes` passes, `suites` and `web` are
  skipped, so the run succeeds), and deploys it. `--merged <pr>`, for a PR merged some other way, waits for the same run.
- **A newer push to a pull request cancels that pull request's run still going, and nothing else is ever cancelled.** `tests.yml` and `clean-text.yml` carry a `concurrency` group keyed by the PR number, with
  `cancel-in-progress` true for the `pull_request` event only; every other event (`merge_group`, a push to `queue/**`, a push to `main`) gets its own group, the run id, so a queue entry is never cancelled by another run.
  `release.sh` reads the check runs of the PR's current head commit only, and a cancelled run of an older head sits on that older commit, so it never counts against the new head; on one commit the newest run of a check name decides, so a
  run cancelled by a newer run of the same commit (a reopened PR, an edited body for `clean-text`) is superseded by it. The one gap is the moment between the two on one commit: a cancelled check with no newer one yet reads as `cancel`, which `release.sh`
  reports as a failed check, and a release started again a minute later passes. The release also waits while the CI-run poller's file shows any run of the head not completed, which covers it once the newer run is listed there.

**Lint.** The `lint` job runs ruff (rules `F`, `B`, `E9`, `PLE`, `ruff.toml`) over the Python and ShellCheck (warnings and errors,
less SC2034 and SC2154) over the shell outside `web/`, and `gate` requires it. It is a ratchet: `.github/lint-baseline.tsv` holds how
many findings of each rule each file had, so those pass and one more fails. CI also holds each rule's total in the baseline to the base
branch's, so raising a count does not let a finding in (moving findings between files does not change a total). Fix a new finding, or disable it on its line with the reason
(`# noqa: <rule>`, `# shellcheck disable=<code>`). After removing findings, or moving a file that has some, rewrite the baseline:
`uv run --no-project --with ruff==0.17.8 --with shellcheck-py==0.11.0.1 python .github/scripts/lint.py --update`.
The web app under `web/` has its own type check and lint with its own baseline, run by the `web-shard` and `fast-check` jobs
([`docs/deploy.md`](deploy.md), *web/*).

Several things keep CI small:

- **`tests.yml` runs only what a change needs.** Its first job, `changes`, sorts the files the change touches
  (`.github/scripts/changed.sh`: on a PR, GitHub's merge of the PR into `main` against its first parent; for a queue entry, everything;
  for a push to `main`, nothing): `suites-shard` (`tests/run.sh`, which includes `syntax` and `briefing`, in two
  shards) runs when the change touches a file
  a suite opens (*Which suites a PR runs*, below), `web-shard` (the web app's own tests under `web/`, in eight shards: `uv sync --frozen`,
  `uv run --frozen pytest` over the shard's files, `node --check` over its scripts in shard 1; inert until `web/pyproject.toml`
  exists) when something under `web/` did, or, for just the files that name it, when a `lib/` or `bin/` file did (the next bullet); a change to both runs both, a change under `.github/` too. `suites` and `web` are the gates over
  the shards: each fails unless every one of its shards passed and is the one check name for its tests
  (the shards show as `suites-shard (1)` and `(2)`, `web-shard (1)` to `web-shard (8)`; the branch ruleset requires `gate` alone, which judges every other job, so `suites` and `web` keep their names for `release.sh` and the queue, and a matrix
  job's own name carries its index, which is why the gates exist). A job that is not needed reports as
  *skipped* (the shards and their gate together), which `release.sh` reads as a verdict (a workflow kept from running by `on: paths` would report nothing,
  and the gate would wait on it); the job names (`changes`, `suites`, `web`) are what it reads, and a `suites-shard` or `web-shard` check
  that fails fails the PR on its own too. `release.sh` merges
  only when a check passed and none failed or is pending. `gate` (needs `changes`, `suites` and `web`; runs always) fails unless each of them passed or was skipped: one name for "everything this run needed passed",
  which the sala merge queue can require because it reads a skipped check as failed. The workflow also runs on `merge_group` (GitHub's queue) and on a push to `queue/**` (the sala queue), where it runs every suite and the web tests whatever the change was (*CI layout*, above).
- **Which suites a PR runs (Tue Oct 27th 2026).** A PR runs the suites that open the files it changes; a
  queue entry always runs every suite, so a file the selection missed is caught there, before the merge. `tests/suites.map` records,
  per suite, the tracked files it opened when it ran (measured under `strace`, never written by hand); `bash tests/suitemap.sh
  --select <from> <to>` turns a diff into `all`, the suite names, or nothing (the rules are in the tool's header).
  A docs-only change runs no suite, a change to the harness or the shared code (`full` in the map: `bin/salamander`,
  `lib/common.sh`, `tests/lib.sh`…) runs all of them, and a change that is only comments in a shell or Python file
  runs the `text` suites (`syntax`, `lanefields`) alone. `changes` first runs `bash tests/suitemap.sh --check` (a second,
  no suite run), and a failure fails the PR: a suite with no line, a tracked file that is neither on a line nor `full`
  nor `none`, a line naming a file that is gone. **Keeping the map:** a new suite needs `bash tests/suitemap.sh
  --measure <name>`; a new file that a suite now opens, or a file a suite stopped opening, means re-measuring the suites
  that use it (`git add` a new file first: only tracked files count). Measure from a shell that is not under a Claude
  session (`systemd-run --user --pipe --wait`): the suites that test sala's guards refuse a Claude ancestor, and a suite that fails under
  strace may have a partial line (the tool warns). `-j 3` at most on a shared machine. A file no suite should ever need goes on the `none`
  line with its reason beside it; code never does.
- **A changed `lib/` or `bin/` file reaches every test whose text names it (Dec 4th 2026).** The map is what a suite opened on one
  run, so it misses a file a suite names behind a branch that run did not take (a `. lib/op.sh` inside a helper), and the web tests were
  chosen by `web/` and `.github/` changes alone: a PR that changed `lib/op.sh` ran no test that sources it, and every queue entry
  with it failed. So `--select` adds, for a changed `lib/` or `bin/` file, each `tests/<suite>.sh` whose text names it, and `bash tests/suitemap.sh
  --select-web <from> <to>` names the `web/tests/test_*.py` files that do (`changed.sh` prints them as `webtests`, `tests.yml` hands them to
  `web-shard.sh` as `WEB_TESTS`, and a shard left with no file skips its steps). A test **names** a file when its text holds the
  file's basename standing alone (`op.sh` in `"op.sh"`, `(op.sh)`, `/ "op.sh"`, not in `$x/op.sh`, `tests/op.sh` or `xop.sh`) or its path (`lib/op.sh`);
  a name with no dot, `bin/salamander`, is a common word and counts by its path alone. A comment that mentions the file counts, so the selection errs
  on the side of running more. A helper in `web/tests/` that names the file counts for the test files that mention that helper; a `conftest.py` that
  names it, or more than half of the web test files doing so, runs every web test (the honest answer for a file nearly everything touches).
  A path built from variables (`$LIB/$name`) is not seen: the map and the queue entry stay the net for it. A change under `web/` or `.github/` still runs every web test.
  The rule and its limits are in the header of `tests/suitemap.sh` (*NAMING*), and `tests/ci.sh` checks it.
- **The fast lane: a small copy, css or docs change skips the heavy shards.** The `changes` job runs `.github/scripts/fastlane.py`, which says `fast=true` only when
  every changed file is on the allow list and the change is small, and `fast=false` for anything else, including any error in the script (it fails closed). The
  allow list: `web/src/sala_web/static/*.css`, `web/src/sala_web/static/i18n-*.js` and `docs/**/*.md` that no suite but `destination` reads (a docs page named on another suite's line of `tests/suites.map`, matched by a `full` line, or not named there at all, such as `docs/lanes.md`, stays on the full path; so does any change when the map cannot be read), with at most 40 added plus deleted lines in all, and
  nothing else: no file under `tests/`, `web/tests/` or `.github/`, no `pyproject.toml` or `uv.lock`, no `.py`, `.sh` or `.html` file, and no rename, delete, binary
  file or mode change. `web/README.md` and `web/readme/*.md` are not on it (the web tests read them). On a fast change `changes` reports `sala=false` and `web=false`,
  so `suites-shard`, `suites`, `web-shard` and `web` are skipped, and the job `fast-check` runs instead: the i18n key tests (`web/tests/test_i18n.py`, every
  English key in the Korean table and the reverse) when an `i18n-*.js` file changed; the brace balance of each touched stylesheet
  (`.github/scripts/css_balance.py`) and `web/tests/test_theme_contrast.py` when a `.css` file did; and `tests/destination.sh` when a docs file did. No browser test runs
  on the fast path. `clean-text.yml` runs on every PR as before. `gate` needs `fast-check` as well: with `fast=true` it passes only when `fast-check` passed and the four
  test jobs were skipped, and with anything else in `fast` it passes only when `fast-check` was skipped and every other job is judged as before (`gate.sh`, `tests/ci.sh`).
  **The base of the diff** is per event: a pull request, its head against its merge base with the base branch; a merge-queue entry (or a push to `queue/**`),
  its commit against the current tip of `main`, so the entries ahead of it count and one large or off-list entry ahead makes it a full run. A change that wants a full
  run anyway touches a file off the list. `tests/ci.sh` covers the qualifier (the allow list, 40 and 41 lines, a rename, an empty diff, a missing base, garbage).
  **The live guard.** A fast-lane change skips the heavy shards, so `.github/scripts/after-release.sh` checks the result after a release's deploy: when the deploy moved the checkout and `fastlane.py <merge commit>^1 <merge commit>`
  says `fast=true` (asked for the released PR's merge, and for every later merge the same deploy carried), each `.css` and `i18n-*.js` file the change touched under `web/src/sala_web/static/` is fetched from the running sala-web over its unix socket
  (`SALA_WEB_SOCKET`, else `$XDG_RUNTIME_DIR/sala-web/sala-web.sock`) and must equal the production checkout's current `HEAD` copy byte for byte (read again at every look, because a later fast-lane release may have moved the file and the page then rightly serves that one; the merge commit must still be an ancestor of `HEAD`, else the guard is skipped, and a file gone at `HEAD` is left out), and `GET /` must answer 200. It looks up to
  `SALA_LIVE_GUARD_TRIES` times (10), `SALA_LIVE_GUARD_SLEEP` seconds apart (3), because sala-web restarts after a deploy. When it still does not match, it takes the deploy lock (`<state>/deploy.lock`, the one `deploy.sh` holds; at most `SALA_LIVE_GUARD_LOCK_WAIT` seconds, 300) so no deploy is half way, and looks once more under it: a pass there opens nothing, and a lock that stays held sends one message and opens nothing. Only a second failure makes it open one revert PR
  (branch `revert/pr-<pr>`, `git revert -m 1` of the merge commit on a temporary worktree of `main`, last body line `Release: auto`) and sends one message naming it. It never merges, queues or
  releases anything, never runs `deploy.sh --rollback`, runs on its own and so never fails the release (every error is one `live guard:` line in `<state>/releases/after-<pr>.log`), opens nothing when the branch or an open PR from
  it exists, and only says so when the revert conflicts. `SALA_LIVE_GUARD=off` skips it. To rehearse it on the production machine: `release.sh --live-guard [--dry-run] <merge commit> [<pr>]`; with `--dry-run`
  it prints what it would push and open and creates nothing. `tests/afterrelease.sh` covers it with a fake `curl` and `gh`.
- **Timings: the shards are balanced by recorded times, `tests/timings.json` and `web/tests/timings.json`.** CI splits both families
  the way pytest-split (`least_duration`) and CircleCI's split-by-timings do: a committed file records how long each test took, and
  `.github/scripts/deal.py` deals the tests to the shards by greedy longest-first bin packing (each test, the slowest first, to the shard
  with the least time so far), so the slowest shard, which sets the wall time, is as light as the tests allow. A split by file size
  followed time badly (the three heaviest web files were 11% of the web time), and the shell suites started in alphabetical order, so a
  long one started late ran alone at the end. Shell suites are keyed by `tests/<suite>.sh` and dealt by `tests/run.sh --shard K/N` (which also
  starts any run longest first); web test files are keyed by `tests/test_<name>.py` and dealt by `.github/scripts/web-shard.sh`.
  Every shard, a job on its own runner, computes the whole deal itself, and the deal is deterministic. The fallbacks mean the record never
  has to be complete: **a test missing from the file weighs the median recorded time** (so a new test or suite needs no entry, and is
  neither free nor the heaviest), and **a key in the file whose test is gone is ignored**. Nothing fails on a stale record, it only
  balances worse. **Refreshing:** `python3 -I .github/scripts/update_timings.py` (from the root of a checkout, `gh` signed in) rebuilds both
  files from the logs of the last 10 successful `tests.yml` runs of the `merge_group` event, GitHub's merge queue (`--runs N`; `--event NAME`
  to read another event; `--from-logs FILE…` for logs saved by hand; `--dry-run` writes nothing). Only queue runs are read because only they
  run every suite and every web test in full, while a pull request runs the selection its change reaches and a push to main runs none, so
  the logs of those hold few or no timings; this is how pytest-split and similar tools record durations, from full runs. A queue run of a
  partial selection still counts for the keys it shows: the suites' times from the `════ tests/<suite>.sh (pass, <n>s)` lines, the web files' from the timestamps of pytest's progress
  lines, each the median over the runs, a key no run showed kept, a key whose file is gone dropped. It ends by printing the estimated
  worst shard at 1 and 2 suite shards and at 4 and 6 web shards: quote those in the pull request. **When to run it:** after the shard
  count changes, after adding or removing a number of tests that moves a family by a tenth (a new heavy web test file, a suite that
  grew from seconds to minutes), or when a family's slowest shard is clearly longer than the others in a run (the shards of one run
  should end within a minute or two of each other). Commit the two files by themselves, in a pull request of their own; a change to them
  runs only `tests/deal.sh`, `tests/webshard.sh` and `tests/trimreport.sh`, and the web shards when `web/` changed. The updater rewrites both files, so to refresh one family
  put the other back with `git checkout -- <file>`. From a machine where `gh` is not signed in, save the logs of the runs (`gh run view <id> --log > <name>.txt`, a name that
  does not end in `.log`, which `.gitignore` skips) and pass them with `--from-logs`. To check a refresh, compare the web estimate of the old record dealt over the new times with the durations of the
  `web-shard (n)` jobs of a recent queue run: on Nov 26th 2026 the old record predicted 7.6, 6.8, 11.7, 16.9, 8.0 and 15.5 minutes against jobs of 7.2, 6.4, 13.0, 17.4, 8.7 and 15.8, and the refreshed record
  predicts 11.1 minutes for every shard, which is the mean, so the floor is the mean and not the biggest file (`tests/test_chat_boot_ui.py`, 5.5 minutes, runs alone in a shard and is under it). A stale record
  costs wall time, never a wrong result. **The weekly pull request:** `.github/scripts/timings-pr.sh` (`systemd/sala-timings-refresh.timer`,
  `docs/units.md`) runs the updater with `--min-gain 10` on main and, only when a family's slowest shard would be more than 10% shorter at the
  shard counts of `tests.yml`, opens one `bot/timings-*` pull request (`Release: auto`) with that family's file. The job that queues releases asks for no verify comment on it while it touches nothing but the two timing files.
- **`clean-text.yml` is a workflow of its own** (*Clean commit and PR text*, above): a PR's title and body can change with no
  push, and `tests.yml` would run every suite again for each edit. It runs on
  `opened`, `edited`, `synchronize` and `reopened`, and not on a push to `main`. Its job name, `clean-text`, is the check
  name `release.sh` reads.
- **`pr-title-version`, a second job of `clean-text.yml`, is advisory** (*PR title and version*, above): it always ends green, so `release.sh`'s gate reads it as one more pass and no branch rule needs it.
- **`advisory-review.yml` is a workflow of its own and advisory**: on `opened`, `ready_for_review` and the label `review` it has an AI reviewer comment on the PR (never on a draft or a fork PR, never on a push). Its job ends green whatever the review did, it is not in `gate`'s `needs`, and no branch rule or `release.sh` step needs it. When the review step fails, the job prints a `::warning::advisory review did not run`, adds a line to the job summary and prints the reason from one small diagnostic call. To stop it, delete the file.

`smoke.yml` runs only when started by hand (Actions > smoke > Run workflow): its Linux leg and its
`macos-latest` leg. It no longer runs on a push: `smoke` and `phases` are suites, so `tests.yml` runs them when
a change reaches the files they open, and in every merge-queue entry. The artifacts are a line each, kept 7 days; they count against the account's
Actions storage.

## The suites

It exits 1 when any suite failed. A single suite still runs on its own (`bash tests/ledger.sh`). They need `tmux`, a C
compiler (`cc`, for `tests/fake-claude.c`), `python3` and `flock`. Each runs in a temporary `HOME` on a private tmux
socket (`sala-<suite>-<pid>`, removed at the end) with its own copy of the compiled fake `claude`, so they share nothing, run in
parallel, and are safe to run on the coordinator machine next to the live sessions. `run.sh` stops a suite that runs past
`SALA_SUITE_TIMEOUT` seconds (default 1200) and reports it as failed with exit 124, so a hang costs a red suite and its
output, not the CI job's 90 minutes. **The CI runners can differ from the coordinator machine**: a suite never
names a host that exists as a fixture (a fleet host named like the box it runs on is that box's local leg), never passes a process name or comm into a regex unescaped
(`re_escape_r` in `lib/common.sh`), and skips only what the box cannot do, saying so.

**Writing a suite**, what `tests/lib.sh` gives it.

- short timings: every production wait a suite would sit through is an env var with its production default in `lib/`
  (`: "${SALA_X:=default}"`), and `tests/lib.sh` sets it short (the list and the values are at its top). A new wait in
  `lib/` that a suite runs into gets the same treatment, never a longer test;
- `ok`, `bad`, `waitfor '<condition>' [half-seconds]`, and `fake_up <name>…` (wait until the fake `claude` runs);
- `fake_claude <path>` puts the compiled fake `claude` at `<path>`: `run.sh` builds it once per run and each suite copies
  it; a suite run alone compiles its own;
- load-proof waits: `waitfor` checks at once, then backs off from 0.1 s to 1 s, and its bound is stretched by
  `load_factor` (1 + the 1-minute load per CPU, at most 6) so a busy box does not fail a check that only needed more
  time; `scale <secs>` does the same for a bound of your own; `nap <secs>` waits without starting a `sleep`;
  `lock_wait <file> <secs>` waits for a lock file to be taken (one `flock -w`, no poll). A suite's `wait_lock` is
  `lock_wait <lockfile> <secs>`;
- `tmux_socket_rm`, called in the suite's cleanup after `kill-server`. A web test that starts a tmux server
  (`web/tests/test_send.py`, `test_bang_live.py`) unlinks its `-L` socket file after `kill-server` the same way: tmux 3.6
  keeps it, one per run, in `/tmp/tmux-<uid>/`.
- Every `mktemp` in a suite sits under an `EXIT` trap that removes it (a suite's own HOME is the usual place for scratch
  files). `tests/run.sh` traps INT, TERM and HUP and sends the stop on to each suite (their `EXIT` trap is their cleanup)
  before it exits 143: the suites run in its background, where bash ignores SIGINT, so a cancelled CI job used to leave
  them running as orphans that the runner killed at the end of the job.
  A suite needs no `trap … TERM`: bash runs its `EXIT` trap at once on SIGTERM, whereas an explicit `trap … TERM` waits for
  the foreground command to end first. The same holds for the code under test: a script in `lib/` or `contrib/` that makes a
  scratch file or folder names it (`mktemp "${TMPDIR:-/tmp}/sala-<what>.XXXXXX"`, never a bare `mktemp`, which leaves an anonymous
  `tmp.XXXXXXXXXX`) and removes it from an `EXIT` trap, not by an `rm` after the command, which a stop skips (`lib/question.sh`
  keeps its scratch files in `QS_TMPS` for its trap). A suite that runs such code sets `TMPDIR` to a folder of its own and
  asserts that it is empty afterwards, a stop included (`tests/boardseam.sh`, `tests/psets.sh`, `tests/rename.sh`).
- the helpers suites used to copy, in the shell's own builtins: `uuid`, `has`, `cpid`, `starts`, `posts`, `post`,
  `nposts`, `lastpost`, `iso`, `rid`, `set_reg_status`, `enq`, `same_file`, `slurp` (what each answers is in docs/test-coverage.md, *What the
  suites share*). Use them; a suite that needs another shape defines its own after sourcing `tests/lib.sh`.

Wait for a condition (`waitfor`, `fake_up`), never a fixed `sleep`, wherever a condition exists; a sleep is left only for
a "nothing happens in this window" check, kept short together with the timing it covers. `watch`'s sign-in step is off
in `tests/lib.sh` (`SALA_SIGNIN_ALERT=off`): the compiled fake does not answer `claude auth status`, so each login lane
cost a tick 30 s; `tests/signin.sh` turns it on with a fake that answers. A suite that times a flow finds where the
seconds go with `PS4='+ $(date +%s.%N) ' bash -x tests/<name>.sh` and the gaps between consecutive lines.

**Counting processes.** The suites start thousands of short processes (every `salamander` call is a
bash with its subshells, `tmux`, `grep`, `awk`, `sleep`…), and on a box with live sessions that is most of the load.
`bash tests/count-procs.sh [-t] [-T secs] [suite…]` runs the suites one at a time under `strace -f` and prints, per suite
and in total, the forks and the programs started (`-t` adds the most started commands); `COUNT_PROCS_DIR=<dir>` keeps the
traces. It is a tool, not a suite: `tests/run.sh` skips it, as it skips `tests/suitemap.sh` (the map's tool: `--measure`,
`--check`, `--select`) and `tests/lib.sh`; the tool lists in `run.sh`, `count-procs.sh` and `suitemap.sh` must agree. Before and after a change that touches a hot path in `lib/`,
count the suites it runs through. In `lib/` prefer the shell's own: parameter expansion, `read`, `mapfile`, `printf -v`
(`printf '%(%s)T' -1` for the clock; `_nul_read <file>` for a NUL-separated file such as /proc/<pid>/cmdline, since `mapfile -d` needs bash 4.4) over `$(…)` with `awk`, `cut`, `head`, `dirname` or `date`; `common.sh`
has fork-free readers (`registry_field_r`, `_kv_first_r`, `_tsv_row_r`, `_lane_field_r`…) whose `_r` suffix means "the
answer in a variable you name".

## Clean commit and PR text

The board id, attribution line and session URL rules are built into the script. The owner's name, domain and the machine and session names are not listed
here or in the script, because listing them would put them in the repository. They are lines of the deny data, which lives in a repository
**secret** named `CLEAN_TEXT_DENY` (secrets are masked in logs; the check does not run with secrets on a fork's pull request; never put
anything private in a repository variable): one case-insensitive Python regular expression per line (a plain word is one), separated by newlines
only, never by commas, because a comma can be part of a regex. Blank lines and lines starting with `#` are skipped. Each is
matched on ASCII word boundaries (letters, digits and `_`), so a name followed directly by a non-ASCII letter (`nameé`) is caught; a hyphen
continues a word only when a word character is on its other side, so `--name` and `name-` are caught and `name-ci` is another
name (a branch such as `name-fix` needs a line that spells that out, `name(-[a-z0-9]+)*`). A line that is not a valid regex stops
the check with exit status 2, naming the source and the line number and never the line. While the secret is unset or empty that
part of the check is skipped, and the check says so in one line. Outside CI (`--local` and the hooks) the same lines come from the
environment variable `CLEAN_TEXT_DENY` when it holds a pattern, else from `$XDG_CONFIG_HOME/salamander/clean-text-deny`.

Every rule uses ASCII word boundaries, so non-ASCII text directly before or after a name, host or id does not hide it.

**The check** is `.github/workflows/clean-text.yml`, job `clean-text`, which runs `.github/scripts/clean_text.py` on every PR
(opened, edited, synchronized, reopened). The script that runs is the base branch's copy, so a PR's change to it takes effect once
merged; `pr-title-version` checks out the base branch for the same reason. It reads the head branch name, the title, the body and every non-merge commit in the
PR's range (the commits `refs/remotes/origin/<base branch>` lacks, fetched fresh within 120 seconds, so a branch that merged the
base back in is not blamed for the base's own commits; the base sha is the fallback when the fetch fails or times out), prints each hit as `<where>: <the matched text> (<rule>)`, one per line, and fails. It never prints a whole body.
Editing the title or the body runs it again, so fixing the text there turns a red check green without a push; a commit
message can only be fixed by rewriting the commit and pushing. `release.sh` needs no change for it: the job is one more
check run on the PR's head commit, which its gate reads like any other (a pass is needed, a failure stops the release).

`core.hooksPath` replaces a machine's own global hooks directory, so `.githooks/chain-global` runs the global hook of the same name
(`commit-msg`, `pre-commit`, `pre-merge-commit`, `pre-push`; the user's global `core.hooksPath`, else
`${XDG_CONFIG_HOME:-$HOME/.config}/git/hooks`) after the repo's own check, when it exists and is executable: same arguments, same stdin,
and the first failure stops the run (`tests/githooks-chain.sh`).

`git commit --no-verify` and `git push --no-verify` skip them; the CI check still catches that text on the PR. `install.sh`
does not configure the checkout's git, so the setting is made by hand in each clone.

**The machine and session names** (the deny words) are not in the repository. In CI they are the repository secret
`CLEAN_TEXT_DENY` (a secret, never a variable). For `--local` and the hooks they are read from the environment variable `CLEAN_TEXT_DENY` when it holds a
pattern, else from the file `${XDG_CONFIG_HOME:-$HOME/.config}/salamander/clean-text-deny` (one regex per line, the same format
as the secret; a line starting with `#` is a comment, and a `#` after a pattern is part of the pattern). The file may be the
same file another checker reads, since the format is one Python regex per line. With neither, that part is skipped with a
notice and the other rules still run: ask for the list and put it in the file once.

## Keeping the suites trim

- **Size is watched by a weekly report, and a cleanup pass runs only when the report asks for one.** `python3 -I
  .github/scripts/trim_report.py` (standard library only, it changes nothing in the checkout; run from a checkout or with `--root`)
  prints the number of suites (the shell suites `tests/*.sh` that CI runs and the web test files `web/tests/test_*.py`, reported
  separately and together), the test lines (the `ok` lines of the shell suites, the `assert` lines of the web files), the serial
  minutes and the slowest eight from the committed `tests/timings.json` and `web/tests/timings.json` (no network), and what changed
  since its previous run. With `--fresh-timings`, which the weekly timer's unit passes, it reads the logs of the last 10 merge-queue
  runs through `gh` and lays their medians over the committed numbers (`update_timings.py`'s own reading and median, nothing written
  to either file), so the minutes do not wait for someone to refresh the record; if the logs cannot be read the run fails instead of
  reporting old numbers. Its limits (`max_suites`, `max_serial_minutes`, `max_suite_minutes`, `max_test_line_growth`) are in
  `${XDG_CONFIG_HOME:-~/.config}/salamander/test-trim.toml` (or `--config FILE`); when a value is above its limit the report ends
  with a `TRIGGER: <which>` line. The same file may name an `on_trigger` command: the report hands it the triggers as JSON on stdin
  (with `item_project` and `item_mover`, strings it only passes on), which is how an instance opens its own follow-up, and a command
  that does not take them is owed them again at the next run while the job fails (exit 3). **A scan for duplicate or obsolete suites
  runs only after a `TRIGGER` line, never on a calendar.** The script's docstring says exactly what is counted and what the command
  reads; `tests/trimreport.sh` checks it.

Why a script of its own: the repository is public and self-contained, its suites are shell and pytest files, and their times come
from two things it already has, the committed record (`timings.json`) and the merge queue's logs; what a trigger opens, and where,
differs per instance, so that part stays outside the repository, behind `on_trigger`.
