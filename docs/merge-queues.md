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

## The release queue

`release.sh <pr>` holds its caller's unit for the whole queue wait (about 18 minutes, nearly all of it CI on the merge group) and deploys once per PR. `release.sh queue <pr> [<pr>...]` is for a caller that cannot wait, and it deploys once per batch:

- **The call** checks each PR as `--run` does, but only as things stand now: open, mergeable, the production checkout not drifted, the PR's checks passing, `main` has the merge queue (`SALA_RELEASE_MERGE=direct` or no queue refuses it; use `release.sh <pr>`). A PR whose checks are still pending is refused, not waited for. A passing PR is enqueued pinned to its head and added to `~/.local/state/salamander/releases/queue`; the call then returns. Exit 1 when any PR was refused (the others are still queued).
- **The unit**, one transient unit `salamander-release-queue-<epoch>` (its name is in `queue.unit`), takes the PRs in `queue` as a batch, waits for GitHub to merge each (or to remove it), runs `deploy.sh` once if any merged, and looks again, so PRs queued meanwhile are the next batch. One `deploy.sh` run per batch is one `sala-web` restart, when `web/` changed. It ends when the queue is empty.
- **A second call** while the unit runs adds to it (state changes are under `flock` on `queue.lock`); with no unit running, or one that died (the PRs stay listed), it starts a new one. `queue N` for a PR already queued adds nothing but does the same restart; `queue` alone only shows state. A PR with its own `salamander-release-<pr>` unit running is not queued, and `release.sh <pr>` refuses a PR that is in the queue. Two deploys never run at once: `deploy.sh` holds its lock, which a plain release takes too.
- **State files**, in the releases folder under the state directory: `queue` (the PR numbers, one a line), `queue.heads` (`<pr> <head> <epoch>` per enqueue), `queue.lock` (the `flock` file) and `queue.unit` (the unit's name while one runs). There is no queue log: the unit's output goes to the journal (`journalctl --user -u <unit>`) and each PR's own log.
- **Logs** are as for one release: `pr-<n>.log` gets `enqueued:`, `merged by GitHub's merge queue as <sha>` and `done: <sha>`, so `sala --version` plus `done:` proves a PR live. A PR GitHub removes (or that is closed, or still unmerged when `SALA_RELEASE_QUEUE_WAIT` ends) gets `FAILED at ...` and a message, and the batch goes on without it; a failed deploy fails every merged PR of the batch.
- **No retry.** The one retry below belongs to `release.sh <pr>`; a PR the queue drops for failed checks is queued again by hand.
- **Batching in GitHub's queue.** Entries are tested together: the ruleset here has `max_entries_to_build` 6, `max_entries_to_merge` 4, `min_entries_to_merge` 1 and `ALLGREEN`, so up to four PRs queued together merge as one group. A group is built by merging the entries onto each other, so two PRs that edit the same lines (for instance each adding the first entry under `## Per suite` in `docs/test-coverage.md`) conflict and the later one is removed with `merge_conflict`; queue such PRs one after the other, or keep their text apart.

## The one retry

Most drops for failed checks pass the next time on the very same head (flaky browser tests), so `release.sh` queues such a PR once more by itself. Once per release run, and only when all of this holds, each read again after the removal:

1. GitHub's removal reason (`RemovedFromMergeQueueEvent.reason` in the PR's timeline) is `failed_checks`.
2. The merge group GitHub removed (the event's `beforeCommit`) has the queued head among its parents, and its check runs show at least one failed job of a workflow run. This is where the run's id, url and failed job names come from.
3. The PR is open, not a draft and mergeable (an `UNKNOWN` mergeability is asked again, up to 12 times, at most 10 s apart).
4. Its head is the commit that was queued.
5. The PR's own check runs pass now (a pending, failed or cancelled one is not green).
6. `main` still has the merge queue.

Anything that cannot be read counts as "does not hold". The PR is then enqueued again, pinned to the same head.

- **Never retried:** a merge conflict, a removal by hand, a branch protection failure, any other reason or no reason in the timeline, an entry that never showed, a closed PR, the queue wait running out, a refused or errored enqueue call (handled as before), a deploy failure, a direct merge, `--merged`.
- **What the log says:** the failed run (id, url) with its failed jobs (and how many were still running, since GitHub removes an entry at the first required failure), then `queuing PR #N again, …`. When a drop for failed checks is not retried, the failure line ends `not queued again: <why>`. No line before the last holds `done:` or `FAILED`, so a waiter on the log is not woken early.
- **What the report says:** a green one ends `· queued twice: the first merge group failed its required checks (<run>, failed jobs: …) · log …`; a second drop for failed checks reads `FAILED at merge queue: removed from the merge queue: the merge group failed its required checks twice, the second time after the one retry (first: <run>…; second: <run>…); …`; any other failure after the retry carries `(this release queued the PR a second time, …)`.
- **Time:** each pass has its own `SALA_RELEASE_QUEUE_WAIT` from its enqueue, so a release waits at most twice that (4 h at the default) for the queue. A pass ends much sooner when the entry's checks finish; the queue gives them 60 minutes to respond (`check_response_timeout_minutes`, below).

## What stays outside the repository

Two rulesets and a host file. Ruleset ids are those of the repository the commands below were run against; `<owner>/<repo>` stands for it in them.

**The queue ruleset** (created `disabled`; `bypass_actors` is empty on purpose: nobody, administrators included, merges around the queue). Required checks are the three that branch protection requires:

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
- Branch protection on `main` stays (`changes`, `suites`, `web`, administrators included), so the required checks apply to the queue's ref and to `main` both.
- `merge_group.base_sha` is `main`'s head for an entry at the front of the queue; for an entry stacked on another it may be the entry ahead. Either only changes which suites are selected, never whether a required check reports.
- Only GitHub's queue and `sala mq` write `gh-readonly-queue/…` and `queue/…` branches; neither is a branch to work on.
- GitHub's merge queue was proven on Sun Nov 8th 2026: a lone PR went through `release.sh` and merged through the queue.
