# Merge queues: GitHub's and `sala mq`

A PR reaches `main` one of three ways. The repository carries what all three need, so switching between them is a change of
GitHub settings and a host file, not a change of code.

| way | who tests the merge | who merges | on when |
|---|---|---|---|
| direct | nobody: the PR's own checks only | `release.sh` (`gh pr merge --merge --admin`) | `main` has no merge queue and the host file is `off` (today's default) |
| GitHub's merge queue | GitHub, on `gh-readonly-queue/main/pr-N-<sha>`, a `merge_group` run | GitHub | the ruleset *main merge queue* is `active` |
| `sala mq` | the driver, on `queue/main/g<seq>`, a push run (`docs/mq.md`) | the driver (`mode = "on"`) | the host file says `mode = "on"` (or `"shadow"`: tests, never merges) |

Use one queue at a time. With GitHub's queue active, keep the host file at `off`: both would build and merge the same PRs.

## What the repository carries

- **`.github/workflows/tests.yml`** runs for an entry of either queue: `on: merge_group` (types `checks_requested`) and `on: push` to `main` and `queue/**`.
  An entry runs every suite and the web tests, whatever its change was: the queue is the full gate on the tree that lands, a PR runs only the suites its change reaches, and the push to `main` that follows runs no suite
  (`changes` only; `suites` and `web` report skipped). `CONTRIBUTING.md`, *CI layout*.
- **`gate`**, a job at the end of `tests.yml` (needs `changes`, `suites`, `web`; `if: always()`): it fails unless each of them is `success` or `skipped`.
  `sala mq` reads a check that completed without `success` as failed, and `suites` and `web` are skipped on some changes, so it cannot require them; it requires `gate`.
- **`.github/mergequeue.toml`**, the sala queue's rules, read from `origin/main`: `base = "main"`, `queue_mode = "chain"`, `queue_prefix = "queue/main/"`, `required = ["gate"]`, `suites = "all"`.
  It takes effect once it is on `main`.
- **`release.sh`** asks GitHub whether `main` has a merge queue (`repository.mergeQueue(branch: "main")`). With one it enqueues the PR pinned to the head commit
  (the GraphQL mutation `enqueuePullRequest`; `gh pr merge` cannot be used, it asks for auto-merge, which is off here), waits until the PR reads MERGED (a removal is read from the PR's timeline and fails the release with GitHub's reason, but for *The one retry*, below),
  then deploys from the merge commit as for a direct merge. Without one it merges directly, as before. `SALA_RELEASE_MERGE=auto|direct|queue` (default `auto`) overrides the question:
  `direct` never asks and merges at once (the way back that needs no API call), `queue` fails when `main` has no queue. `SALA_RELEASE_QUEUE_WAIT` (default 7200 s) is how long it waits for the merge, in each pass through the queue (*The one retry*, below).
  After a `sala mq` merge, `release.sh --merged <pr>` deploys.

## The one retry

`release.sh` now runs stackshot's release script, which has no retry, no conflict mend and no queue marker yet: this
section and the two after it describe `release.legacy.sh` (`CONTRIBUTING.md`, *The release engine*).

Most drops for failed checks pass the next time on the very same head (flaky browser tests), so `release.sh` queues such a PR once more by itself. Once per release run, and only when all of this holds, each read again after the removal:

1. GitHub's removal reason (`RemovedFromMergeQueueEvent.reason` in the PR's timeline) is `failed_checks`.
2. The merge group GitHub removed (the event's `beforeCommit`) has the queued head among its parents, and its check runs show at least one failed job of a workflow run. This is where the run's id, url and failed job names come from.
3. The PR is open, not a draft and mergeable (an `UNKNOWN` mergeability is asked again, up to 12 times, at most 10 s apart).
4. Its head is the commit that was queued.
5. The PR's own check runs pass now (a pending, failed or cancelled one is not green).
6. `main` still has the merge queue.

Anything that cannot be read counts as "does not hold". The PR is then enqueued again, pinned to the same head.

- **Never retried:** a merge conflict (it may be mended, below), a removal by hand, a branch protection failure, any other reason or no reason in the timeline, an entry that never showed, a closed PR, the queue wait running out, a refused or errored enqueue call (handled as before), a deploy failure, a direct merge, `--merged`.
- **What the log says:** the failed run (id, url) with its failed jobs (and how many were still running, since GitHub removes an entry at the first required failure), then `queuing PR #N again, …`. When a drop for failed checks is not retried, the failure line ends `not queued again: <why>`. No line before the last holds `done:` or `FAILED`, so a waiter on the log is not woken early.
- **What the report says:** a green one ends `· queued twice: the first merge group failed its required checks (<run>, failed jobs: …) · log …`; a second drop for failed checks reads `FAILED at merge queue: removed from the merge queue: the merge group failed its required checks twice, the second time after the one retry (first: <run>…; second: <run>…); …`; any other failure after the retry carries `(this release queued the PR a second time, …)`.
- **Time:** each pass has its own `SALA_RELEASE_QUEUE_WAIT` from its enqueue, so a release waits at most twice that (4 h at the default) for the queue. A pass ends much sooner when the entry's checks finish; the queue gives them 60 minutes to respond (`check_response_timeout_minutes`, below).

## The conflict mend

A PR the queue drops for a merge conflict stays open and in conflict, and the by-hand fix for a generated file is always the same: take main's copy (a pull request does not commit the generated files, so its own edit of one is dropped, not merged). So `release.sh` does that once per release run, when GitHub says the PR is `CONFLICTING` at step 1 or the queue removed it with the reason `merge_conflict`. GitHub's queue never runs lib/mq's `on_conflict` hook (that is for `sala mq`), so this is `release.sh`'s own step.

- **What it does:** fetches main and `refs/pull/<n>/head` (git only), merges main into the PR head in a temporary worktree (removed on every way out) and reads the conflicted paths. When every one is a generated file, it takes main's copy of each (nothing is regenerated: the bot pull request after the next release brings main's copy up to date, `CONTRIBUTING.md`, *Generated files*), commits the merge and pushes it to the PR branch (a plain push through the named remote, never forced). It then waits for GitHub to show that commit as the PR head, waits for that head's checks like any new head, and queues the PR again if the queue had dropped it.
- **What is generated:** the paths listed in main's `.github/single-writer-files` (a folder entry stands for the files under it). The list is main's, so a PR cannot widen it, and `release.sh` holds no list of its own.
- **A hand-written file in the conflict:** never resolved. The merge is aborted, nothing is pushed, and the release fails naming the files: `FAILED at mergeable: merge conflict in hand-written files: <files>; the PR author merges main and resolves them` (`merge queue` in place of `mergeable` when the queue dropped it).
- **Refused, with one `mend refused: <why>` log line and the usual failure:** a PR from a fork, a merge that is clean here, a rejected push, a second conflict in the same release.
- **Knobs:** `SALA_RELEASE_MEND=off` turns it off (no mend, no line), `SALA_RELEASE_MEND_MAX` (1) is how many a release may do, `SALA_RELEASE_MEND_WAIT` (180 s) is how long GitHub may take to show the pushed head, `SALA_RELEASE_REMOTE` (`origin`) is the git remote it fetches from and pushes to.
- **What the log and the report say:** `mend: PR #<n> conflicted with main only in generated files (<files>): took main's, pushed the merge <sha> to <branch>`; the final green report ends `· a merge conflict in generated files was mended: the merge <sha> was pushed to <branch>`.

## The queue marker

A PR that `release.sh` is waiting on, for its checks or in GitHub's queue, is not an unqueued PR. So while it waits on an open PR the run keeps one file for it, for a watcher (an alarm for "green and mergeable but not queued") to read:

- **Path:** `<state>/releases/queue/pr-<N>`, next to the release log (`~/.local/state/salamander/releases/pr-<N>.log` by default; `XDG_STATE_HOME` moves both). Plain text, one `key=value` per line.
- **Keys:** `pr` (the number), `head` (the commit the release is working on), `state` (`checks` while it waits for the checks, `queued` once GitHub accepted the enqueue call; the one retry's second enqueue keeps `queued`), `pid` (the `release.sh` process), `since` (epoch seconds, when the release started waiting), `updated` (epoch seconds of the last write).
- **Written:** when the checks wait starts, and again, atomically (a temp file in the folder, then `mv -f`), when `state` or `head` changes (the head moves when the PR is pushed to while it waits). Not written for an already merged PR or `--merged`.
- **Removed:** when the release ends for any reason (pass, failure, SIGINT, SIGTERM), and only when `pid=` is its own. A marker whose pid is alive and not its own belongs to another release of the PR and is left as it is.
- **Stale:** a release killed hard (SIGKILL, a reboot) leaves its marker. A reader treats a marker whose `pid` is not alive as stale: the PR is not being waited on.

## What stays outside the repository

Two rulesets and a host file. Ruleset ids are those of the repository the commands below were run against; `<owner>/<repo>` stands for it in them.

**The queue ruleset** (created `disabled`; `bypass_actors` is empty on purpose: nobody, administrators included, merges around the queue). The required check is the one that branch protection requires, `gate` (until the switch, the three it replaces: `changes`, `suites`, `web`):

```
gh api repos/<owner>/<repo>/rulesets -X POST --input - <<'JSON'
{
  "name": "main merge queue",
  "target": "branch",
  "enforcement": "disabled",
  "bypass_actors": [],
  "conditions": {"ref_name": {"include": ["refs/heads/main"], "exclude": []}},
  "rules": [
    {"type": "merge_queue", "parameters": {
      "merge_method": "MERGE",
      "grouping_strategy": "ALLGREEN",
      "max_entries_to_build": 6,
      "min_entries_to_merge": 1,
      "max_entries_to_merge": 4,
      "min_entries_to_merge_wait_minutes": 0,
      "check_response_timeout_minutes": 60}},
    {"type": "required_status_checks", "parameters": {
      "strict_required_status_checks_policy": false,
      "do_not_enforce_on_create": false,
      "required_status_checks": [
        {"context": "changes", "integration_id": 15368},
        {"context": "suites", "integration_id": 15368},
        {"context": "web", "integration_id": 15368}]}}
  ]
}
JSON
```

**`bot-only-pushes`** (id 26763160, branches, active; creation, update and deletion limited to three integrations) must let the queue's own writes through. GitHub's queue creates its
`gh-readonly-queue/…` branches and fast-forwards `main` as itself, which no bypass list names, so those two refs are excluded (the pattern has two stars because the branch name has two slashes after the prefix):

```
gh api repos/<owner>/<repo>/rulesets/26763160 -X PUT --input - <<'JSON'
{
  "name": "bot-only-pushes",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [
    {"actor_id": 1236702, "actor_type": "Integration", "bypass_mode": "always"},
    {"actor_id": 2853652, "actor_type": "Integration", "bypass_mode": "always"},
    {"actor_id": 5598690, "actor_type": "Integration", "bypass_mode": "always"}],
  "conditions": {"ref_name": {
    "include": ["~ALL"],
    "exclude": ["refs/heads/main", "refs/heads/gh-readonly-queue/**/*"]}},
  "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}]
}
JSON
```

While the queue ruleset is active, its `merge_queue` rule is what keeps everyone from pushing to `main`, so excluding `main` here opens nothing. If the queue ruleset is ever disabled, put `refs/heads/main` back out of `exclude` first.

**The sala queue's host file**, `~/.config/mergequeue/<owner>__<repo>.toml` on the machine that runs it. No file means `off`. To run a shadow pass:

```
mode = "shadow"
remote = "https://github.com/<owner>/<repo>.git"
git_name = "salamander contributors"
git_email = "noreply@example.invalid"
```

`remote` is an https URL because the queue branches are pushed with the machine's GitHub App credential, which bypasses `bot-only-pushes`; an SSH remote would push as a person and be refused.

## Switching to GitHub's queue

Order matters: a required check that never reports stalls the queue.

1. The PR that adds the workflow trigger, `gate`, the rules file and `release.sh` support merges first, the direct way (`release.sh <pr>`).
2. Create the queue ruleset `disabled` (above). Read it back: `gh api repos/<owner>/<repo>/rulesets`.
3. Edit `bot-only-pushes` (above). Read it back.
4. Enable: `gh api repos/<owner>/<repo>/rulesets/<queue ruleset id> -X PUT -F enforcement=active`.
5. Prove it (below). From then on `release.sh <pr>` enqueues by itself.

Administration permission on the repository is needed for steps 2 to 4. `gh pr merge --admin` cannot merge while the queue ruleset is active (there is no bypass), which is why `release.sh` has the queue path.

## Switching back

Either of these is enough, the first is instant and local:

- `SALA_RELEASE_MERGE=direct release.sh <pr>`: merges directly. It works only while the queue ruleset is `disabled`; with it active GitHub refuses a direct merge.
- Disable the queue ruleset (`-X PUT -F enforcement=disabled`), take `refs/heads/main` out of `bot-only-pushes`'s `exclude` again, then `release.sh <pr>` finds no queue and merges directly.

For `sala mq`: set `mode = "on"` in the host file with GitHub's queue disabled (and `shadow` first, below). `mode = "off"` is the instant fallback.

## Proofs

**GitHub's queue.** A throwaway docs-only PR (so `suites` and `web` are skipped and `gate` passes at once): `release.sh <pr>`. Expected: a `merge_group` run on a `gh-readonly-queue/main/pr-<n>-<sha>` branch,
its `changes`, `suites`, `web` and `gate` checks, the PR MERGED, the head branch deleted, `deploy.sh` run, one `[release]` message saying it merged "through GitHub's merge queue".
`gh api repos/<owner>/<repo>/rulesets` and `gh run list --event merge_group` show the state.

**`sala mq` in shadow.** With the host file at `mode = "shadow"` and GitHub's queue disabled:

```
salamander mq doctor --repo <owner>/<repo>      # exit 0
salamander mq add <pr> --repo <owner>/<repo>
salamander mq wait <pr> --timeout 1800 --repo <owner>/<repo>   # exit 3: tested in shadow, nothing merged
```

Then set the mode back to `off`. Exit codes of `mq wait`: 0 merged, 1 failed, 2 gave up, 3 tested in shadow, 4 replay skip.

## Things to know

- A lone PR is tested twice: its own run (the suites its change reaches) and the queue entry's (every suite); the queue's response timeout is 60 minutes.
- A PR merged through the queue lands as the very commit the entry's checks ran on, so the push to `main` runs no suite again; `release.sh` deploys that commit.
- `release.sh --merged <pr>` judges the checks of the merge commit by their newest run: the entry's `suites` and `web` passes, then the push run's `changes` pass and skipped `suites` and `web`, which counts as a pass.
- Branch protection on `main` stays (one required check, `gate`, administrators included), so the required check applies to the queue's ref and to `main` both. (The ruleset's switch from `changes`, `suites` and `web` to `gate` follows the change that added this line.)
- `merge_group.base_sha` is `main`'s head for an entry at the front of the queue; for an entry stacked on another it may be the entry ahead. Either only changes which suites are selected, never whether a required check reports.
- When GitHub's queue rebuilds (a PR ahead leaves), the runs of the groups it dropped (event `merge_group`) can keep running or sit queued and hold runner slots. `release.sh` sweeps them: right after an enqueue and every 3 minutes of the queue wait, and by hand with `release.sh --sweep-queue [--dry-run]`, it force-cancels the queued or running `merge_group` runs older than 10 minutes (`SALA_SWEEP_GRACE`, seconds) whose head is no queue entry's group or whose `gh-readonly-queue/…` branch no longer exists. It cancels nothing when the queue cannot be read or its answer is malformed. A queue that answers well but lists no entry is not trusted alone: every run is then cancelled only when its `gh-readonly-queue/…` branch is confirmed gone (a clean 404), the same check a live entry's run gets, so a momentary empty answer never cancels a live group (its branch still exists). An entry with no head commit yet counts as live: the runs of its pull request (the number in the branch name) are kept and the sweep goes on for the rest. Every `gh` call of the sweep has a timeout (`SALA_SWEEP_GH_TIMEOUT`, 120 seconds) and the whole sweep a deadline (`SALA_SWEEP_TIMEOUT`, 300 seconds); when either runs out the sweep logs one line and stops, cancelling nothing on a partial read, and the release carries on. A failed cancel never fails a release. The workflow's concurrency block is not used for this: a `merge_group` ref is unique per entry, and one shared group would cancel live entries.
- Only GitHub's queue and `sala mq` write `gh-readonly-queue/…` and `queue/…` branches; neither is a branch to work on.
- GitHub's merge queue was proven on Sun Nov 8th 2026: a lone PR went through `release.sh` and merged through the queue.
