# What the suites cover, and why

## The rule (CONTRIBUTING.md, "What gets a test")

A check stays only if it guards a path that can:

- **lose a session, a conversation or an unsent draft**: relaunch, exit, resume, retire, rename, recycle, the reboot
  drain, the busy check and its hooks, the mod's draft and exit refusals, the guard hook's denies;
- or **corrupt the pane map or the resurrect restore point**: ledger writes, follow, freeze, the fleet-server guard,
  snapshot.

Checks of these are dropped:

- wording and formatting (the exact Slack or post text, a headline's emoji, a log line's phrasing, help text), unless a
  program parses that text;
- cases that duplicate another check's protection;
- trivia: parse-only checks that `tests/syntax.sh` already makes, config echoes, cosmetic ordering.

When unsure, the check stays, and its entry (*Per suite*, below) says why. A new check follows the same rule.

Counts are the `ok` lines of a passing run.

`web/` (sala-web) is outside this rule: it has its own pytest suite, `web/tests/`, run
by CI's `web-shard` jobs (gathered in the `web` check) for a change under `web/` or `.github/`, or to a `lib/` or `bin/` file a web test names (not for a fast-lane change), and documented in `web/README.md` (*Develop*, *Deploying*) and in
CONTRIBUTING.md (*web/*). The board items entry (`docs/test-coverage/2026-10-15-test-board-items.md`) is here because its checks guarded something the
rule's two losses do not name and a reader would otherwise drop: what the page tells the user is waiting on them. The page no
longer says it (the item count button, its sheet and the Overview's red count are gone; `2026-11-05-test-board-items-ui.md` says
what stayed), so its page checks are history.

## Totals

798 checks before, 554 after. `bash tests/run.sh` (main and this branch run alternately) took about the same before and after,
with no measurable change. The suites run side by side, so the wall time is set by the slowest ones (`sets`, `ledger`,
`sets-master`), and their flows all stayed: what went were checks on flows that run anyway. The suites that lost a flow got
faster on their own (`busyhooks`, `briefing`). Later the run grew (`lanes`, `sets` and `ledger` were the slowest; 1361 checks)
and was brought back down with 1365 checks by the same rule: `watch`'s sign-in step off outside `signin.sh`, its bridge settle
a knob, `lanes` and `ledger` each split in two files (their entries in `docs/test-coverage/` say what moved); no check dropped.

## What the suites share, and what they cost

**`tests/lib.sh` helpers.** Fourteen helpers that 27 suites each carried as their own copy now live in `tests/lib.sh`, written
in the shell's own builtins (a copy per suite started a `grep`, `awk`, `sed` or `od` per call, thousands of times a run).
A suite that needs another shape defines its own after sourcing the file. Nothing a check asserts changed: each helper
returns what the copy returned, and the cases below were compared old against new before the copies went.

| helper | what it answers |
|---|---|
| `uuid <n>` | a fixed-shape uuid for fake session n |
| `has <text> <needle>` | 0 when the text holds the needle (was `grep -qF`) |
| `cpid <suffix>` | the pid of the claude in tmux session `sala-test-<suffix>` |
| `starts <uuid>` | how many times a fake started on that uuid (lines `start <uuid> …` in `$FAKE_LOG`) |
| `posts`, `post <text>`, `nposts <text>`, `lastpost` | the Slack posts a suite's fake poster appends to `$POSTS`: how many, the first holding the text, how many hold it, the newest |
| `iso <epoch>` | the CLI's timestamp form (`…T…:…:….000Z`) |
| `rid` | a fresh record uuid |
| `set_reg_status <pid> <status>` | that claude's registry row says `<status>` now (the first `"status":"…"`) |
| `enq <verb> …` | runs `sala op …`; sets `OUT`, `RC` and `ID` (the queued op's id) |
| `same_file <a> <b>` | 0 when two files hold the same bytes (was `cmp -s`) |
| `slurp <file>` | a file's text, empty when it cannot be read (for `$(slurp f)` where `$(cat f 2>/dev/null)` stood) |

Also there: `waitfor`, `load_factor`, `scale`, `nap` and `lock_wait` (the load-proof waits: a busy box stretches a bound, it
does not fail a check that only needed more time), `as_op_unit`, `tmux_socket_rm`.

**`tests/count-procs.sh`** is the measure, not a suite (`tests/run.sh` skips it). It runs the named suites one at a time under
`strace -f` and prints, per suite, FORK (processes created, `$(…)` subshells included) and EXEC (programs started, the cost
that matters), the total, and with `-t` the most started commands. A change to a hot path in `lib/` is counted on the suites
that run through it, one at a time, before and after (CONTRIBUTING.md, *Counting processes*, has the habits for `lib/`).
`busyhooks`, `limitwatch` and `modelinplace`, the three that failed under CPU load, pass under eight `yes > /dev/null`
loops (`ok` counts 59, 89, 67, as unloaded).

## Which suites a PR runs (Tue Oct 27th 2026)

**`tests/suites.map` and `tests/suitemap.sh`** are the measure of the other kind: not what a suite checks, but which tracked
files it opens. `--measure` runs each suite under `strace -f -y` (open, openat, openat2) and keeps the tracked files it
opened, minus the shared `full` files and its own file; `--select <from> <to>` turns a PR's diff into the suites that
open a changed file; `--check` keeps the map honest (every suite has its line, every file is covered). A PR runs that
selection; a merge-queue entry runs every suite (a fast-lane change runs none), so a file the map misses fails there, before the merge. The map says what a suite *opens*,
not what it *checks*: a suite that reads a file as data but asserts nothing about it still lists it, and a flow that
reaches a file only by a path the run did not take (a suite that stops at an early failure, a `git clone` of the
checkout, a file handed to a process the trace does not follow) is not on the line. Those are the misses the queue catches.
The `text` suites (`syntax`, `lanefields`) read most of the repo as text, so a change that is only comments still runs
them. `syntax` also opens every tracked file just to read its first line (a shebang test), so it is a `firstline` suite: the
files on the `none` line stay off its line only, since `lanefields` reads docs/lanes.md as content. A suite that fails under `strace` (its timing checks, or a Claude ancestor on the process tree) may have a partial
line: measure from a shell outside a Claude session and re-measure it alone.

## Per suite

One file per entry, in `docs/test-coverage/`, named `YYYY-MM-DD-<suite or topic>.md` (the date of the change, KST). Newest
first is `ls -r docs/test-coverage/`. An entry starts with its `###` heading and carries its own date. A new entry is a
new file and nothing else in this one changes, so two open pull requests that each add an entry never touch the same
lines (see CONTRIBUTING.md, *Adding a test-coverage entry*). Do not add a list of the entries here: a list is one more place
every pull request edits.
