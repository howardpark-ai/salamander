# What a deploy does, and the web app

A section named in *italics* is a heading on this page, on [`CONTRIBUTING.md`](../CONTRIBUTING.md) (the rules) or on one of its other pages: [`release.md`](release.md), [`deploy.md`](deploy.md), [`ci.md`](ci.md).

## What a deploy does

`~/salamander/deploy.sh`, run in the production checkout (`release.sh` runs it; by hand only to finish a release whose
deploy step failed):

- **the drift check** first: refuses when the checkout has uncommitted changes to tracked files (untracked `.claude/`
  is fine), is not on `main`, or has commits that are not on `origin/main`; also refuses while a recycle or revive holds
  sala's recycle lock (`release.sh` waits up to 15 min for it);
- `git fetch`, `bash -n` over the incoming tree (a file that does not parse stops it before anything lands),
  `git merge --ff-only origin/main`, `bash -n` again on disk;
- `install.sh` again only when `install.sh` or `config.example` changed: it is idempotent and restarts nothing.
  `bin/salamander` is a symlink, not a copy, so a change to it needs no install;
- **the web step**, when a file under `web/` changed (the web app, sala-web; *web/* below): after the fast-forward,
  `uv sync --frozen` in `web/`, then `systemctl --user restart sala-web.service` (systemd holds the socket, so the restart
  drops no request), the way sala-web's own `web/docs/deploying.md` deploys it. Nothing of it runs for a change elsewhere, and a web-only
  change runs nothing of sala's install. Without a `web/pyproject.toml` it is one line and nothing else. When it fails
  the deploy exits 1 with sala's side landed, and `./deploy.sh --web` in the production checkout runs the step alone
  once the cause is fixed;
- **The quiet wait** (`lib/webunits.sh`): a deploy that will restart sala-web first waits while sala is in use. It waits
  only while `sala-web.service` is active and one of these holds: someone typed less than 300 s ago, an answer is being
  produced (seen less than 60 s ago), or a tmux client was used less than 300 s ago. It waits at most 7200 s, counted from
  the first wait; releases that follow one another share the count, which starts again once none has found sala in use for
  1800 s. Then it restarts anyway and says so. Only a change
  under `web/` (not one of tests or documents alone) or to `lib/webunits.sh` waits. It waits before the fast-forward and
  before `deploy.sh` takes its locks, looks again once it has them, and lets them go to wait more.
  - The records are the mtimes of `typed` and `answering`, which the web app touches beside its socket
    (`web/src/sala_web/activity.py`): in the folder of `SALA_WEB_SOCKET` when set, else `sala-web/` under
    `$XDG_RUNTIME_DIR` or `/run/user/<uid>`. A record that is not there never holds. The wait's own files are in
    `~/.local/state/salamander/quiet/` (`SALA_STATE_DIR` moves it).
  - `bash lib/webunits.sh check [<commit>]` answers 0 (go) or 75 (wait; ask again within 1800 s).
    `bash lib/webunits.sh urgent <commit>` names a commit (7 to 40 hex) urgent: a deploy that would bring it goes at once,
    and for 7200 s, until it is deployed, so does a deploy waiting ahead of it.
  - To hurry: `./deploy.sh --now`, or `touch ~/.claude/restart-now` (the state directory's; used up by the deploy that sees
    it, also one already waiting, so it works for a release).
  - `--web` and `--rollback` never wait. In a release the engine holds its own deploy lock while `deploy.sh` waits
    (`release.toml` `[wait] lock_s` covers it): `./deploy.sh --rollback` or `--now` by hand goes on beside such a wait.
    After a rollback by hand, or once the engine pauses its release queue (it does so before a rollback of its own waits
    for the lock), the waiting deploy refuses and deploys nothing;
- **the record and the way back:** a deploy that passed every step above writes `last-good` (one 40-hex commit) in sala's log
  directory (`SALA_DEPLOY_STATE=<dir>` moves it, for a drill), holding `deploy.lock` there from the drift check to its end, so two
  deploys never run at once (the second refuses, or waits `SALA_DEPLOY_LOCK_WAIT` seconds, which the recycle-lock check shares, so the
  worst case is twice the value; `release.sh` waits). The release engine keeps its own lock in another file
  (`~/.local/state/salamander/releases/deploy.lock`, `release.toml`'s `state_dir`): a deploy by hand takes that one too, after the
  first, and `release.toml` sets `SALA_DEPLOY_LOCK_HELD=1` so a deploy the engine runs, which holds it already, does not wait for it; `install.sh`, `uv` and `systemctl` run without the lock's file descriptor. A deploy
  that fails after the fast-forward (`bash -n` on disk, `install.sh`, the web step) rolls itself back and says "rolled back to <sha>";
  `./deploy.sh --rollback` does the same by hand, after the drift check (on `main`, clean, nothing unpushed): `git reset --keep` to
  `last-good`, then the web step again when web files differ between the two commits. It refuses, changing nothing, with no record, from
  a feature branch or a dirty tree, and when `last-good` is not `HEAD` or an ancestor of it. If the rollback's own web step fails, the
  checkout is still at `last-good` and the message says to run `./deploy.sh --web`. With no record a failed deploy says it rolled nothing back, and the last line names `--web`.
  `DEPLOY_TO=<40-hex commit> ./deploy.sh --rollback` goes to that commit (`HEAD` or an ancestor of it) instead, with or without a
  record, and moves a `last-good` that was ahead of it back to it;
- one `changed:` line with the range, the commits and the files, and `note:` lines for what a deploy does not do: a
  changed unit under `systemd/` is not copied into `~/.config/systemd/user`, and `sala-follow.service`, being resident,
  keeps the code it started with until its next restart.

**The deploy lane.** A merge never waits on the deploy side, and a deploy never moves past the commit it was asked for:

- `DEPLOY_TO=<40-hex commit> ./deploy.sh` (also with `--dry-run`) fast-forwards to exactly that commit, which must be on `origin/main`
  after the fetch, never to a later tip; a checkout already at it or past it prints `changed: nothing`, and a name that is not a full
  commit, an unknown commit or one that is not on `origin/main` is refused, changing nothing. `release.sh` sets it to the newest
  commit holding the PR's merge whose run on `main` passed.
- After the merge `release.sh` waits for that run. A failing one fails the release, and `main` keeps the merge until it is
  reverted or fixed. It pauses no deploy; a release that `release.sh queue` started pauses that queue. What happens to
  production depends on whether the checkout holds the merge by then:
  - It does not (the usual case): nothing is deployed.
  - It does, because something deployed past it meanwhile: the engine rolls production back to the last commit it recorded
    as passing on `main` (`<state>/releases/last-good`). That takes out everything deployed after that commit, a later
    release included, and each PR taken out gets its own message. It rolls nothing back, and the report says why, when there
    is no such record or the recorded commit already holds the merge. A later release by the engine records its own commit
    before it deploys it, so the rollback happens after a deploy that left no record: `deploy.sh` by hand.
- A deploy that fails after it moved the checkout is rolled back and writes `<state>/releases/deploy.paused`
  (`~/.local/state/salamander/releases/`; one line naming the PR, the step and the time in UTC). While it exists the next releases
  still merge, deploy nothing and fail at `deploy paused`. A refusal that touched nothing (drift, a lock, no fetch:
  `deploy refused: ...`) fails that release but pauses nothing.
- The way out: `release.sh deploy --resume` removes the file and deploys nothing itself; then `release.sh --merged <pr>` deploys a
  merged PR and everything before it. Until the resume every release is held, `--merged` too.

It never restarts the tmux server, a session or a unit of sala's (sala-web.service, above, is the one unit it restarts).
`deploy.sh --check` reports drift and changes nothing;
`deploy.sh --dry-run` shows what a deploy would do (it fetches, which moves only `origin/main`).
`SALA_DEPLOY_CHECKOUT=~/salamander ./deploy.sh --check` runs a branch's `deploy.sh` against production.

## web/: the web app (sala; package and units sala-web)

`web/` is the web UI for the sessions, called sala at
its own web address (SALA_SESSION_URL links to it), merged in from its own repository,
with its history (`git subtree add
--prefix=web`, no squash). Its package (`sala_web`), command, units and socket are named sala-web (an older name is gone),
which is what the name means below; its older-named environment variables keep their names. It is a Python app of its own with its own lockfile (`web/pyproject.toml`, `web/uv.lock`,
`web/src/sala_web/`, the units under `web/contrib/`), described by `web/README.md`; nothing of sala's sources it, and
it reads sala's state only through files (`models.tsv`). A change there takes the branch model above (a branch in a
worktree, a PR, `release.sh`); what differs:

- **tests:** `web/tests/` is a pytest suite, not one of `tests/run.sh`'s. Run it in the worktree's `web/`:
  `uv run --frozen pytest` (it syncs from the lockfile itself, so no separate sync is needed), then `node --check` over
  `src/**/*.js` (vendored files left out), then the type check and lint (next bullet). For a change under `web/`, CI runs the tests and `node --check` in the `web-shard` jobs, the type check and lint in the `lint` job, and skips the suites. The pytest part is split in eight shards that run
  side by side (`.github/scripts/web-shard.sh <shard> <n>` deals the `tests/test_*.py` files by their recorded times in
  `web/tests/timings.json`, so a new test file needs no list and no line anywhere: it weighs the median until a refresh records it,
  *Timings* below; each shard runs its files serially, since parallel workers in one job gave
  load-dependent failures in the browser tests), and the job named `web` gathers them into the one check. A change outside `web/` runs the suites
  and skips it; one under `.github/` runs both (*CI* below). `tests/syntax.sh` and `deploy.sh`'s `bash -n` pass over
  `web/` too: its Python files are parsed, and nothing under it carries a shell shebang.
- **type check and lint:** `web/tools/lint/check.py` runs ruff and mypy over the Python and `tsc --checkJs` and ESLint over the
  page scripts, as a ratchet: what `web/tools/lint/baseline.json` records passes, one finding more of a rule in a file fails.
  In `web/`: `npm ci --prefix tools/lint`, then
  `uv run --frozen --with ruff==0.17.8 --with mypy==2.5.0 python tools/lint/check.py`. After fixing findings, or moving code
  between files, rewrite the baseline with `--update`; it refuses when a rule's total grew. A new published page object that
  another file reads by bare name gets a line in `web/tools/lint/globals.d.ts`. CI's `lint` job runs all four; `fast-check`
  runs the two script checks when an `i18n-*.js` file changed.
- **tables:** a page's tables never scroll sideways, at any width; where columns do not fit, rows fold into cards, and `web/tests/test_table_width.py` guards it, so a design change that would let a table scroll is stopped.
- **deploy:** the web step above, only for a file under `web/`. The units run the app from the production checkout
  (`ExecStart=%h/salamander/web/.venv/bin/sala-web`, the socket `%t/sala-web/sala-web.sock`); `static/` is served from
  the checkout, so a frontend change is live at the fast-forward, before the restart. A changed unit under
  `web/contrib/` is copied into `~/.config/systemd/user` by hand, like one under `systemd/`.
- **the page's version** an open page compares (`/api/config` → `version`): a hash of the content of the files under
  `web/src/sala_web/static/`, the style sheets apart (`web/src/sala_web/pageversion.py`); no file time, no commit. A release
  that changes only server code, tests or documents leaves it, so an open page shows no "Reload" strip; a change to a script or
  markup changes it and does; a change to a `*.css` file changes only `styles`, which the page swaps in place with no reload.
  The commit stays in `/api/config` as `commit`, for whoever asks which code runs.
- **what a deploy restarts:** `deploy.sh` runs the web step (sync, restart) for a file under `web/` except tests and documents
  (`web_file_inert`: `web/tests/`, `web/docs/`, `*.md`, `web/LICENSE*`, `web/.gitignore`); a change of only those restarts nothing.
