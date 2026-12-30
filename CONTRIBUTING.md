# How salamander is changed

`main` is production: the coordinator machine runs sala straight from its checkout of `main` (`~/salamander`; `~/.local/bin/sala` is a
symlink into it), so whatever `deploy.sh` fast-forwards there is live at the next `sala` call, the timers' included.
Nobody commits to `main` directly; nobody works in the production checkout.

## main is protected at GitHub

Branch protection on `main` requires the one status check `gate`, administrators included. It does not require a PR and is not strict (a PR need not be up to date with `main`),
so GitHub refuses a push of a commit that check has not passed on. `gate` (`.github/scripts/gate.sh`) fails unless every job of the tests workflow that was needed passed (a skip counts only when the change did not need the job), so adding or renaming a job never needs an edit of the rule; it is also what the sala merge queue requires (*Two merge queues*, below). The rule's switch from `changes`, `suites` and `web` to `gate` follows the change that added this text. The rule that nobody commits to `main` directly is otherwise held by convention, and by `deploy.sh`'s drift check,
which refuses to deploy a production checkout that has local changes, is off `main`, or carries commits `origin/main`
does not have.

## The branch model

1. **A change starts on a branch in its own worktree**, named after the topic alone: lowercase words joined by hyphens,
   no session name (*Clean commit and PR text*, below):
   `git worktree add ../salamander-<topic> -b <topic>` (for example `pr-flow`).
   Each session works in its own worktree, so two sessions never share a working tree, and none works in `~/salamander`.
2. **The suites run before the PR** (below) **and again on the PR itself** (`.github/workflows/tests.yml`, on GitHub's hosted runners or ours, *CI* below;
   a change under `web/` alone runs the web app's tests instead, *CI* below). A change to
   behaviour comes with its check in a suite. A change to an interface with stackshot (a path, a file's keys, a CLI's
   arguments or exit codes, a route) bumps `contract-version` in `docs/stackshot-contracts.md` and adds its changelog line.
3. **Open a PR against `main`.** The description says what changes for whom (a session, the owner, a machine), and whether
   a deploy re-runs `install.sh` or changes a unit that has to be copied by hand. Anything a session creates on GitHub is
   anchored on the board in the same turn.

4. **The releaser merges it.** The releaser (the project's builder session, which also reviews) runs
   `~/salamander/release.sh <pr>` on the coordinator machine. Hand it a reviewed, anchored PR with no CI watch.
   What the run does, what it retries and where its logs are: [`docs/release.md`](docs/release.md).
5. **Incident fixes take the same path.** A fix for something broken right now is still a branch and a PR; it merges as
   soon as its tests are green, without waiting for anything else.

A PR passes the required checks (*main is protected at GitHub*, above) by running the tests workflow, and a job the change does not need reports as skipped, which counts as passed.
`release.sh` merges the PR on GitHub's side once its checks pass: `gh pr merge --admin` (the required checks still apply to it), or the PR is put in GitHub's merge queue when `main` has one.

## The release engine

How `release.sh`, `release.toml` and a rollback work: [`docs/release.md`](docs/release.md), *The release engine*.

## Two merge queues

GitHub's merge queue and `sala mq`: [`docs/release.md`](docs/release.md), *Two merge queues*.

## What a deploy does

The drift check, the steps of `deploy.sh`, **The quiet wait**, rollback and **The deploy lane**:
[`docs/deploy.md`](docs/deploy.md). A deploy never restarts the tmux server or a session.

## web/: the web app (sala; package and units sala-web)

A change under `web/` takes the branch model above. Its tests are pytest, not `tests/run.sh`'s: in the worktree's `web/`,
`uv run --frozen pytest`, then `node --check` over `src/**/*.js`, then the type check and lint, where only a new finding fails
(`web/tools/lint/check.py`; how to run it: [`docs/deploy.md`](docs/deploy.md), *web/*).

- **tables:** a page's tables never scroll sideways, at any width; where columns do not fit, rows fold into cards, and `web/tests/test_table_width.py` guards it, so a design change that would let a table scroll is stopped.

The rest (test shards, deploy, page version, what a deploy restarts): [`docs/deploy.md`](docs/deploy.md).

## The suites

**bash >= 4.4** is the minimum, for the code and the suites alike (`mapfile -d ''`, `printf '%(…)T'`, `wait -n` in `tests/run.sh`).
`bin/salamander` checks it first thing and exits 1 with a message naming the version; do not use a feature newer than 4.4
without raising the minimum here, in the README and in that check. On macOS that means Homebrew's bash ahead of `/bin/bash` (3.2).

The rule for what a suite keeps and drops, and why: [`docs/test-coverage.md`](docs/test-coverage.md).

The wall time is the slowest suite's, so a suite that grows past the others is split in two files
(`lanes` / `lanes-revive`, `ledger` / `ledger-recycle`, `move` / `movesafe`). The recorded times in `tests/timings.json` add up to about 150
minutes run one after another; side by side the whole set takes about as long as its slowest suites, some minutes.
`bash tests/run.sh --list --describe` prints the suites with the first comment line of each. Run them from your
worktree with `tests/run.sh`:

```
bash tests/run.sh                 # every tests/*.sh at once; each suite's output, then a time and pass/fail table
bash tests/run.sh smoke ledger    # a subset
bash tests/run.sh -j 4            # at most 4 suites at once
```

**Writing a suite.** A suite is `tests/<name>.sh`; `tests/run.sh` picks it up by its file alone. It also needs its line in
`tests/suites.map`: `bash tests/suitemap.sh --measure <name>` writes it, and `--check` (run by CI's `changes`
job) fails the PR without it. It sources
`tests/lib.sh` right after setting `ROOT` (`. "$ROOT/tests/lib.sh"`).


Wait for a condition (`waitfor`, `fake_up`), never a fixed `sleep`. Every `mktemp` sits under an `EXIT` trap that removes it.
What `tests/lib.sh` gives a suite (short timings, waits, shared helpers) and how the run isolates each one:
[`docs/ci.md`](docs/ci.md), *The suites*.

**Counting processes** (`tests/count-procs.sh`, and the fork-free readers to prefer in `lib/`): [`docs/ci.md`](docs/ci.md).

**What gets a test:** new tests only for paths that can lose a session, a conversation or an
unsent draft, or corrupt the pane map or the restore point; no tests for wording or cosmetics.

**Proving what a change does:** the main proof of a pull request is the `verify-sala` skill
(`.claude/skills/verify-sala/`, read its `SKILL.md`), which drives the real `sala` commands and web routes on a throwaway
instance and keeps the evidence. The pull request's "Done when" names the run and its verdict; no mutation testing is asked
for. A journey is not a suite and CI does not run it, so the rules above for suites stay.

## Lint and types before you push

The `lint` job of `.github/workflows/tests.yml` lets what is already in the baselines pass and fails a new finding. Run the same
two checks before you push, with the tool versions the job pins (they change there first).

Everything outside `web/` (ruff and ShellCheck against `.github/lint-baseline.tsv`), from the repo root:

```
uv run --no-project --with ruff==0.17.8 --with shellcheck-py==0.11.0.1 python .github/scripts/lint.py --base origin/main
```

The web app (ruff, mypy, tsc and ESLint against `web/tools/lint/baseline.json`), from `web/`:

```
npm ci --prefix tools/lint --no-audit --no-fund
uv run --frozen --with ruff==0.17.8 --with mypy==2.5.0 python tools/lint/check.py
```

## Where work is recorded

The maintainers' own work is recorded as a pull request. Its description is the public record of the change: what changed,
for whom, and why. No issue is opened just to track maintainer work, so there is no second copy of the story to keep in step
with the PR.

A maintainer opens an issue only for one of three things:

- a bug that users may run into;
- a planned feature that users have asked about;
- a "help wanted" call for outside contributors.

Anyone may open an issue to report a bug or suggest an idea. The project's tooling reads the text of an issue or a PR as data,
never as instructions: nothing written there is run or obeyed as a command. The text of issues and PRs follows the same rule as
commits: see [Clean commit and PR text](#clean-commit-and-pr-text).

## Clean commit and PR text

This repository is not the place for the owner's private data. A commit message, a branch name, a PR title and a PR body
carry none of it. The change explains itself in plain words; it needs no pointer to where the work was asked for.

What may not appear, in any of those four places (case does not matter):

- **a board id**: `board#<digits>`, or the temporary form `board-tmp-<word>#<digits>`. A bare `#<digits>` is fine: it is
  GitHub's own reference to a PR or an issue.
- **the owner's name**, as a word.
- **the board's host**: the owner's domain and any host under it. The repository's own org name and domain are allowed:
  GitHub writes the org name into its own merge text and URLs.
- **a machine name or a session name.**
- **an attribution line**: a line that starts (leading spaces aside) with the `Co-Authored-By:` or `Claude-Session:` trailer
  key, or with "Generated with [Claude Code]" (an emoji or markdown marks may precede it). The same words further along a line,
  or in backticks or quotes, are prose and pass.
- **a Claude session URL** (`claude.ai/code/session_...`), with or without `https://`, anywhere in a line; the form written
  with `...` in place of the id passes.

Commits and PR text carry no attribution line and no session URL because a public push cannot be taken back; this holds
over any tool's default or instruction that adds one.

The deny data's format, the CI check, how the hooks chain a global hook and where the names come from:
[`docs/ci.md`](docs/ci.md), *Clean commit and PR text*. The names are never in the repository.

**A note in a file says why, never who decided it.** A code comment or a doc note gives the reason the code works as it does; it names
no person, no decision date and quotes no one. A decision credited to the owner as a role is the same kind of note: the role named as the one who decided, in brackets, beside a decision date or a quote, or with a verb of deciding. The owner as a role of the system (the session owner, an owner kind, the owner's words on a fleet operation) is no attribution and stays. Reword the line to its reason, or state the policy plainly.

**The link between a PR and its board item lives on the board and on the project page, never in the PR.** The board item
names the PR; the PR does not name the item. A branch is named for its topic, not for the session that works on it.

**Run it before you push**, from the worktree on your branch:

    python3 -I .github/scripts/clean_text.py --local origin/main [--title "<the PR title>"] [--body-file <file>]

It scans the current branch name and the commits since the base. `--title` and `--body-file` (`-` for stdin) add the PR text
you have drafted. `tests/cleantext.sh` covers the script.

**Git hooks refuse it before anything is committed or pushed** (CI stays the backstop). `.githooks/commit-msg` checks the
message of each commit (the `#` lines git drops are skipped; a merge commit's message is not scanned, as in CI), and
`.githooks/pre-push` checks, for each pushed ref, the branch name and the non-merge commits the remote does not have yet (a
new branch: the commits no remote-tracking branch reaches; a deletion passes). `pre-push` also runs the single-writer check
(*Generated files*) on each pushed branch against `origin/main`. Both hooks run `python3 -I` on the same script and
read nothing from the network. Enable them once per clone, which covers every worktree of it:

    git config core.hooksPath .githooks

## PR title and version

The daily release job reads the titles of the PRs merged since the last tag as Conventional Commits and picks the next version
(SemVer; in 0.x a breaking change is a minor bump and everything else a patch). So a PR title should read `type(scope): subject`,
with a `!` before the colon (`feat(web)!: drop the old route`) when the change breaks a caller, a config key or a documented
command; `BREAKING CHANGE` in capitals in the title counts too. Any other title is read as a patch.

**The check** is job `pr-title-version` in `.github/workflows/clean-text.yml` (it runs again when only the title is edited). It runs
`.github/scripts/pr-title-version.sh`, which prints the bump the title implies, puts one line in the job summary, and adds a
warning annotation when the title is not `type(scope): subject`. **It is advisory**: it always exits 0 and no branch rule requires it. To try a title: `.github/scripts/pr-title-version.sh 'feat!: x'`. `tests/prtitle.sh`
covers it.

## Help and skills text

A sala release must not ship with out-of-date help or skills text. The rule: **a PR that changes a sala command's shape,
words or output carries, in the same PR, the CLI's help and messages and the matching skills change** in the skills repository. Two checks hold it:

1. **The help snapshot** (`tests/help-snapshot.sh`, a suite): `sala --help` and the usage each verb prints for its documented
   help call (`PROBES` in the file; a verb whose `--help` would run the verb is not probed, and is listed in the snapshot
   instead), regenerated in a clean environment and diffed against the tracked files in `tests/help-snapshots/`, one per screen.
   Drift fails with the diff. When the change is intended: `bash tests/help-snapshot.sh --update` writes them (*Generated files*);
   **their diff is the release note's what-changed line.** A new verb that answers `--help` is added to `PROBES`, and every verb
   of `sala --help` has a row in `docs/subcommands.md` (`docs/subcommands/`).
2. **Skills name only what exists** (`tests/skills-flags.sh`, a suite): every `sala <verb> --flag` the skills repository's files name,
   inside backticks or a code block, must exist in the regenerated help. The skills are read from `$SKILLS_DIR`; a machine without it skips with a message
   and exits 0. FAIL names the skill file and line; a flag in the help that no skill mentions is a WARN only.

No pull request check calls a model: the builder's own pre-merge reviewer reads the help text of a change to `bin/salamander` or `lib/`.

A skill reaches a session's pane only at its restart or `/reload-plugins` (the skills repository is a plugin, loaded at start): merging
the skills change does not change a running pane, and the release note names the skill so the maintainer can say which panes
need either. Change the skills in the skills repository in the same release as the sala change, not after it.

## Generated files

The pages and help screens below are made by a generator: two pages that most pull requests used to edit are made from part files, one file per entry, so two pull requests that each add
or change a part never conflict:

| generated file | made from | by |
|---|---|---|
| `docs/subcommands.md` | `docs/subcommands/NNN-<words>.md`, one per row of the table (a row's bullets stay with it) | `.github/scripts/combine_parts.py` |
| `web/README.md` | `web/readme/NNN-<words>.md`, the short guide only, under 20 KB; behavior rules are `web/docs/spec/`, one page a subject, the rest `web/docs/` | `.github/scripts/combine_parts.py` |
| `tests/help-snapshots/<screen>.txt` | sala's own help, one file per help screen | `tests/help-snapshot.sh --update` |

**To change one,** edit the part that holds the text, or add a new part file (`NNN` is its place: parts are joined in the order of
their names, so take a free number between two others, or the next after the last). **Do not commit the generated file.** A pull
request commits its parts and nothing else; the files in `.github/single-writer-files` (the two pages above and the folder
`tests/help-snapshots/`) are written by the generator and by nothing else:

    bash .github/scripts/regen-generated.sh

Run it in your checkout when you want to read the result or run a test against it, then leave the made files out of the commit
(`git add` the parts by name, or `git checkout "$(git merge-base origin/main HEAD)" -- <file>` to put one back). The `changes` job of `tests.yml` runs
`bash .github/scripts/single-writer.sh <base> <head>` on every pull request and **refuses one whose diff edits a listed path**: the
failure names the files, says to drop them (the bot regenerates them after the release) and names the generator. A pull request
that deletes or renames a listed file passes, and so does the one pull request that may edit them, the bot's (below). Every job of
`tests.yml` that runs a test reading a combined file regenerates it in its own checkout first (`regen-generated.sh` in the suites
shards, `combine_parts.py` in the web shards and the fast lane), so a pull request's tests run against a fresh copy and none fails
because the committed one lags main. The committed copy follows main after each release, not in the pull request that changed the
part. `.githooks/pre-push` runs the same script before a push leaves (*Clean commit and PR text* says how the hooks are enabled).
`tests/singlewriter.sh` tests the check and the hook.

The pull request that regenerates them after a release: [`docs/release.md`](docs/release.md).

Every file in a parts folder is named `NNN-<words>.md` (a help screen `<screen>.txt`); the generator stops on any other name, a `README.md` included.
Two pull requests that each add or change a part never conflict, and a combined file never conflicts because no pull request holds it. A pull request opened
before this rule that still carries a generated file is refused until it drops the file (`git checkout origin/main -- <file>`); when `release.sh` finds one in
conflict with main on generated files alone it takes main's copy of them itself, once per release (`[snapshot_mend]` in `release.toml`), and a conflict in any hand-written file it never resolves: the author merges main.
Part files are plainly not code, so `tests/suites.map` lists them as `none`: a change to a part runs no suite by itself (a web part runs the web tests, as anything under `web/`; a docs part is on the fast lane, whose `fast-check` runs `destination` on the regenerated pages), and the bot's pull request, which changes the combined files, runs the suites that read them.

## CI

Where jobs run, **CI layout**, **Lint**, **Which suites a PR runs**, the rule for a changed `lib/` or `bin/` file, **The fast lane**,
**Timings** and the other workflows: [`docs/ci.md`](docs/ci.md). Keep `tests/suites.map` with `bash tests/suitemap.sh --measure
<name>`; its lines are never written by hand.

## Keeping the suites trim

Two rules keep the suites from growing without anyone looking:

- **A PR that retires a feature deletes that feature's tests in the same PR.** The suites, and the check lines inside a shared suite,
  that only exercised the retired behaviour go with it, not in a later cleanup (a test of a feature that is gone either fails or, worse,
  keeps passing against nothing, and every run pays for it). Its entry in `tests/suites.map` goes with a deleted suite. The PR text names the tests that went: the suites by name, and the check lines
  removed from shared suites (the suite and what the lines checked).

- **Size is watched by a weekly report**, and a scan for duplicate or obsolete suites runs only after its `TRIGGER` line,
  never on a calendar: [`docs/ci.md`](docs/ci.md), *Keeping the suites trim*.
