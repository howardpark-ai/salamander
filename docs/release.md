# How a pull request is released

A section named in *italics* is a heading on this page, on [`CONTRIBUTING.md`](../CONTRIBUTING.md) (the rules) or on one of its other pages: [`release.md`](release.md), [`deploy.md`](deploy.md), [`ci.md`](ci.md).

## The releaser's run

Item 4 of *The branch model*.

4. **The releaser merges it.** The releaser is the project's builder session (a background agent, `demo-builder` here), which also reviews: it reads the
   diff first (the maintainer agent reviews, and a small change goes on CI alone). Then it runs one
   command on the coordinator machine, `~/salamander/release.sh <pr>`. That
   runs detached (a transient user unit, `salamander-release-<pr>`): it checks the PR is open and mergeable (a dirty
   production checkout never stops a PR from merging), waits for the PR's checks (a job the change did not need reports as skipped,
   which counts as a verdict; a pass is still needed), merges, either with `gh pr merge --merge --admin`
   (`--admin` because a ruleset limits who may update branches, which makes a plain merge refused client-side; the required checks still apply to it)
   or, when GitHub's merge queue is on for `main`, by putting the PR in that queue and waiting until GitHub has merged it (`docs/merge-queues.md`),
   waits for `main`'s own run on the merge commit, runs `deploy.sh` in the production checkout (*The deploy lane* in
   *What a deploy does*, below), and reports to the project as a `[release]` message: green with the PR, the
   commit and what changed, or red with the step that failed and the log. A release whose deploy changed nothing sends no
   message. The live release is also reported to stackshot (`client.py released --pr <PR url> --sha <merge commit>`), which
   settles the items whose step is `release PR #N`; a failure of it never fails the release. A merge commit that no
   workflow has run on after 2 min has nothing to wait for: it is deployed, and the report says so.
   Two things are put right without anyone:
   - a PR the queue drops because the merge group failed its required checks is put in the queue once more by the same run,
     when the head is still the queued commit and the PR is still open, ready and green. The log and the report name the
     failed run, so a flaky test stays visible; a second such drop fails the release. No other failure is retried.
   - a PR that conflicts with `main` only in generated files (`.github/single-writer-files`) gets a merge of `main` with
     main's copies pushed to its branch, and the release waits for the checks on that. A conflict in any other file fails
     the release.

   `release.sh --status [<pr>]` shows a run; logs are under `~/.local/state/salamander/releases/`.
   A PR somebody already merged (by hand) is released the same way, without the merge: `release.sh <pr>`, or
   `release.sh --merged <pr>`, which refuses a PR that is still open.
   Hand a reviewed, anchored PR to the builder session at once, with no CI watch: `release.sh` waits for the checks,
   and the stackshot anchor delivers the CI notices.
   The wait spends GitHub's 5,000 calls an hour, which every tool and agent on the coordinator machine shares: it looks
   once a minute, and releases on the same machine share each answer. A new poll of GitHub in this repo is as sparing.

## The release engine

`release.sh` holds no release logic: it runs stackshot's `release.sh --repo <this checkout>`, so both repositories release the
same way and a release fix is made once. This repository's side is `release.toml` (the unit's name, the state folder, the check
`gate`, the waits, `./deploy.sh` and its rollback, what is retried and mended) and `.github/scripts/after-release.sh`. The
engine starts that script, detached, after a deploy (`[deploy] after_cmd`; its output is `<state>/releases/after-<pr>.log`):
the fast lane's live check (*The fast lane*, below), then the pull request that regenerates the generated files
(*Generated files*). It does neither when the deploy changed nothing.

The engine is the checkout in `SALA_STACKSHOT_DIR`, else `~/stackshot`; without one, `release.sh <pr>`, `--merged`, `--status`
and `--sweep-queue` print one line and run `release.legacy.sh` instead; any other command prints one line and releases nothing.
(Only a missing or non-executable engine falls back: a release the engine started and failed is never run again.) A started release runs a copy of the engine kept under `<state>/releases/engine/`, so updating that checkout does not
change a running release. `tests/release.sh` runs the engine at the commit in `tests/release-engine.ref`. `release.sh --help`
prints this repository's commands and then the engine's. Two commands are this wrapper's own, because the engine has no verb
for them: `--sweep-queue [--dry-run]` (*Two merge queues*) and `--live-guard [--dry-run] <merge commit> [<pr>]`.

`release.legacy.sh <pr>` is the script from before the engine, kept for one rollback window (`tests/release-legacy.sh`).
`docs/merge-queues.md` still describes it where it says so. What it does and the engine does not: it reads the
`SALA_RELEASE_*` settings and `XDG_STATE_HOME` (from its own environment, so with `--run <pr>`, which releases in your shell:
the unit that `release.legacy.sh <pr>` starts is given `PATH` alone), it writes the queue marker
`<state>/releases/queue/pr-<n>`, and it ends a release that merged but could not deploy as "merged, not deployed" with exit 0
(the engine reports a failed release).

A deploy that fails after it moved the production checkout is rolled back (`./deploy.sh --rollback` with `DEPLOY_TO`) and pauses
deploys: later releases still merge, and none deploys until `./release.sh deploy --resume`. A deploy that refused and never moved
the checkout pauses nothing.

## Two merge queues

A PR can also merge through a queue that tests it on top of `main` (and of the entries ahead of it) before `main` moves: GitHub's merge queue, or `sala mq` (`docs/mq.md`). The tests workflow runs for an entry of either one
(a `merge_group` event, or a push to `queue/**`) with every suite and the web tests, plus `gate` for the sala queue to require (*CI layout*, below). `.github/mergequeue.toml` holds the sala queue's rules. Which way a PR goes in, how to switch
and what stays out of the repo (the rulesets, the host file) is in `docs/merge-queues.md`; `[merge] mode` in `release.toml` is `auto`, so a release takes the queue when `main` has one and merges at once when it has none. `release.sh --sweep-queue [--dry-run]` cancels the runs of merge groups GitHub's queue dropped (a release also does it while it waits for the queue; it cancels nothing when the queue's branches cannot be read or none is listed, and no run younger than 10 min).

## Generated files: the regenerating pull request

After a release whose deploy changed something, `.github/scripts/after-release.sh` runs `.github/scripts/regen-pr.sh` (best effort: its failure changes nothing about the release, and it logs one `regen:` line into `<state>/releases/after-<pr>.log`). The script runs the generator on a temporary worktree of `origin/main` and, when a file in `.github/single-writer-files` differs, pushes the branch `bot/regen-<short sha>` and opens one pull request, `chore: regenerate the generated files`, ending `Release: auto`, so it goes through main's merge queue like any other (a direct push to main is refused, and a pull request opened with the Actions token starts no checks, so it is opened from the machine that holds the bot's credential). It never releases that pull request itself. At most one is open: while one younger than six hours exists the script leaves it alone, an older one is closed and replaced, and a branch whose pull request is closed or merged is deleted. If the generator changes a path outside the list, nothing is committed. The push is tried up to three times (the pre-push scan gate can refuse it after a long wait when its lane is busy), `REGEN_PUSH_PAUSE` seconds apart (default 180), looking again for an open regen pull request and for the branch on the remote before each new try; if all three are refused the gate's last lines go to stderr before the one `skipped: the push of ... was refused` line. A push is never forced. When `gh pr create` fails, the line carries gh's error, and an open pull request into main from that branch of this repository (another run's) counts as opened. A fork's pull request, or one into another base, is never counted, closed or waited for. The single-writer check lets that pull request through by its branch name (`bot/regen-*`, a branch of this repository, never a fork's) and requires it to hold listed paths only. Nobody authors that pull request, so its `regen-check` job makes it again instead of a reviewer reading it: `.github/scripts/regen-check.sh origin/main <head>` runs the base commit's own generator on the base commit and fails on any byte or file mode that differs from the head (a path the pull request lacks included) and on any changed path outside the list. `gate` requires the job on that pull request; it is skipped everywhere else. `tests/regenpr.sh` tests the script, `tests/singlewriter.sh` the check, and `tests/afterrelease.sh` and `tests/release.sh` what runs the script.
