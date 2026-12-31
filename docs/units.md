# sala's systemd units, and the model lane each runs on

The unit files of sala's scheduled jobs live in this repo; the scripts they run live in their own
repos. The Jobs page of sala's web app (`/jobs`) lists them all and reads these lines from each
service unit:

```
X-Model-Lane=<lane>      # subscription-1, bedrock, aws-platform, api, subscription-2, sdk or none (older lane words are still read as aliases)
X-Project=<scope/project> # the job's project, as an agent's name tooltip on the Agents tab shows it: projects/demo-docs, team/docs …
```

An optional `X-Model-Note=<text>` line in `[Unit]` (at most one) is shown as the *Lane note* in the job's open row on the Jobs page, for a call the lane
alone does not say (`sala-watch.service` uses it for the hourly api key check).

**The project.** `X-Project=` is the job's project: the value of `project` in `GET /api/schedules` (`owner` in `GET /api/jobs`), never a mapping kept in the web code. The Jobs page does not show it; it flags a job with none as `no project`. The value is stored as the label an agent's name tooltip on the Agents tab
shows (`<scope>/<project>`, lower case). A job with no `X-Project=` has no project, and `sala job check` reports it as the gap `no-project`. Set it when the job is added (`sala job add --project`) or later with
`sala job set-project NAME PROJECT`.

**The placement.** `X-Runs-With=` says where the job runs when the fleet moves to another box, so a move script can enable and disable timers by it: `servers`
(the job goes with the servers to the other box), `sessions` (it stays with the Claude sessions and sala) or `home` (it only makes sense on the home or personal
box). It sits in `[Unit]` after `X-Project=`. A job with no `X-Runs-With=`, or one whose value is none of the three, is **unplaced**: `sala job list` shows
`unplaced` in its RUNS WITH column and `sala job list --unplaced` lists only those. Being unplaced is not a gap: `sala job check` does not report it and
`sala job add` without `--runs-with` still adds the job and says in its output that the job is unplaced. Set it when the job is added (`sala job add --runs-with
servers|sessions|home`) or later with `sala job set-runs-with NAME PLACEMENT` (any other value is refused). The units sala ships carry it
(`tests/units.sh` checks that every `.service` with a timer beside it has exactly one valid `X-Runs-With=`).

**Showing a project under another name.** The units sala ships carry the neutral `X-Project=sala/salamander`, and they are copied byte for byte, so an
instance does not edit them. `SALA_UNIT_PROJECT_MAP` in the sala config (space-separated `from=to` pairs, for example `sala/salamander=lab/sala`) makes
`sala job list`, the gap check and the Jobs page's data (`GET /api/schedules`) show a unit's `X-Project=` value `from` as `to`. A pair with no `=` or an empty side is ignored,
a `from` named twice takes the last, and unset or empty means no mapping. It changes what is shown and checked, never a file; `set-project` and `add`
still write the value they are given.

**What a failure alert needs of the project.** stackshot files a failed run under a project page (`projects/ops`), not under a `scope/project` label, and a board that
does not know the label refuses the post. So the label a unit posts must be a page key: map each label a unit carries to its page with `SALA_UNIT_PROJECT_MAP`
(`infra/ops=projects/ops`). `SALA_JOB_ALERT_FALLBACK` (a page key, unset by default) is the net under that: a failure whose project is no active project page with a
front or builder agent in stackshot's project record (`-` included) is posted under the fallback page instead, and the journal line says so.
`sala job check-alerts` runs that resolution offline, with no post, for every job `sala job list` shows and prints each job's label, page and agent; it lists the
jobs with no route (`NO ROUTE`) and exits 1 (`--quiet`: only those), and exits 2 when the project record cannot be read. `sala watch` does not run it: run it after
adding a job or a map pair.

`X-` keys in `[Unit]` are ignored by systemd, so the lines are metadata only. `tests/units.sh` checks that every `.service` with an
`ExecStart` under `systemd/` and `contrib/*/systemd/` has exactly one, with a valid value (and, if it has an `X-Model-Note=`, one that is not empty), that it
has exactly one `X-Project=<scope/project>`, that a service with a timer beside it has exactly one `X-Runs-With=` of `servers`, `sessions` or `home`, and that every `.timer` has its `.service`. The lanes are the ones in [lanes.md](lanes.md) (`sala lane --help`); `none` means the unit starts no model call.
The value is what the unit's script runs by default, read from the code; where a variable can move it, a
`# X-Model-Lane note:` comment in the unit names the variable. **Change the line in the same PR as the change that moves the lane.**

**Putting a job on a lane.** The line is a label; the lane is whatever environment the job's `claude` starts with. A unit
gets a lane's environment from sala, never by pasting values into the unit: `ExecStart=%h/.local/bin/salamander lane exec <lane> -- COMMAND…`
starts COMMAND with the variables that would pick another provider or login removed (`ANTHROPIC_API_KEY`, `ANTHROPIC_CUSTOM_HEADERS`,
`ANTHROPIC_AUTH_TOKEN`, `AWS_BEARER_TOKEN_BEDROCK`, the Bedrock, Claude-Platform-on-AWS and Foundry switches, `CLAUDE_CONFIG_DIR`) and every
variable any other lane sets (the profile, region, workspace id, the pinned `ANTHROPIC_DEFAULT_*_MODEL` ids, the cache switches: derived from the lanes' own
definitions, `lane_job_unset` in `lib/common.sh`), for every lane, `subscription-1` included: each is unset (`env -u`), never left present with an empty value,
because Claude Code reads a present-but-empty `CLAUDE_CODE_USE_ANTHROPIC_AWS` as set (a `lane exec subscription-1 -- claude --cloud …` from an aws-platform pane
was refused for it). Then the lane's own set (for bedrock: `AWS_PROFILE`, `CLAUDE_CODE_USE_BEDROCK=1`, `AWS_REGION`, `ANTHROPIC_BEDROCK_REGION_PREFIX` and the three pinned
model ids, the values `lane_env_prefix` puts on a session's launch line; not the 1-hour prompt cache switch, which only a pane's launch line carries (`ENABLE_PROMPT_CACHING_1H_BEDROCK=1` on bedrock, `ENABLE_PROMPT_CACHING_1H=1` on aws-platform and api): a one-shot job never reuses a cache entry and the 1-hour write costs more), and fails without running COMMAND when the lane is not ready.
`salamander lane env <lane>` prints the same pairs (never a secret; the AWS keys are the profile's); for `subscription-1`, which sets none, it prints nothing (one line on stderr when stdout is a terminal). Everything COMMAND starts inherits
them, so a script's `claude --model sonnet|haiku|opus` resolves to the lane's pinned ids; a script must not name a model id of its own
(a model may not run on every lane). Do not wrap a long-lived or fleet-managing process this way (`sala-watch` itself): what it starts, a
relaunched pane included, would inherit the lane; its own model calls take `SALA_JOB_LANE` through `job_env_args` instead.

## The units

| unit | where | timer | lane | what decides it |
|---|---|---|---|---|
| `sala-watch.service` | `systemd/` | every 2 min | `bedrock` | the tick makes no model call itself; the ones it can start run on the lane `SALA_JOB_LANE` names (default `subscription-1`; set `bedrock` or `api` to move them): the stuck-operation helper, one `claude -p` per stuck op (`SALA_OP_STUCK`, default on; `lib/op.sh` `op_helper`), and the parked-question sweep `claude -p --resume` (`lib/question.sh` `qs_claude`, started by `lib/watch.sh` `question_sweep_tick`). `job_env_args` (`lib/common.sh`) puts the lane's environment on that one `claude` only, never on the watch, so a pane it relaunches never inherits it; a lane that is not ready leaves the stuck operation stuck and the question parked, said in the log. Also, while a session's row or the default is `api` or `sdk`, the sign-in watch sends one `max_tokens` 1 Messages API request an hour with the api lane's key (`lib/watch.sh` `sw_api_probe`): a key check, not a session |
| `sala-heartbeat.service` | `systemd/` | every 5 min; also `heartbeat --agent-state` (registry and `agent-state.json` only, no ssh, no git) a few seconds after a subagent ends, started by the SubagentStop hook | `none` | `lib/heartbeat.sh` reads the registry, runs `claude --version`, ssh and git; no `claude -p`, no API call |
| `sala-follow.service` | `systemd/` | none (resident) | `none` | `lib/follow.py` watches `~/.claude/sessions` and runs `sala rename --sync` (a name changed) or `sala watch --continued` (a sessionId changed); no model call |
| `sala-cipoll.service` | `systemd/` | none (resident, `Restart=always`) | `none` | `lib/cipoll.py poll` (`salamander ci-poll`): one `gh api -i` read of `actions/runs` per repo of `~/.config/salamander/ci-repos` (else `lib/ci-repos`) every `SALA_CIPOLL_INTERVAL` s, with the url's ETag, one atomic JSON file per repo under `~/.local/state/salamander/ci-runs/` (`docs/ci-runs.md`); no model call. A resident service, so `sala job add` (service + timer) does not make it and `sala job check` (timers only) does not list it; it follows `sala-follow.service`: the file lives in `systemd/` and is linked by hand (`ln -sf ~/salamander/systemd/sala-cipoll.service ~/.config/systemd/user/`, `daemon-reload`, `enable --now`) |
| `sala-briefing-summary-lean.service` | `contrib/briefing/systemd/` | daily at 06:00 UTC (the unit's `OnCalendar` names its zone) | `bedrock` | `summary-lean.sh --post` calls `claude -p` directly; ExecStart is `salamander lane exec bedrock -- …`, `CLAUDE_CONFIG_DIR` only when `BRIEFING_CLAUDE_CONFIG_DIR` is set (it is empty) |
| `sala-briefing-defunct.service` | `contrib/briefing/systemd/` | daily at 06:15 UTC (the unit's `OnCalendar` names its zone) | `bedrock` | `defunct.sh` (off until `BRIEFING_FORWARD_LABEL` is set) → `run_claude_retry` (`lib.sh` `run_claude`: the Agent SDK on the API key while the key is accepted (the shared record: lanes.md "The sdk lane"), else `run_cli` runs `claude -p` on the lane) |
| `sala-briefing-release.service` | `contrib/briefing/systemd/` | daily at 06:30 UTC (the unit's `OnCalendar` names its zone) | `bedrock` | `release-alert.sh` → `release-watch.sh`: the probes call no model; the relay turn is the Agent SDK on the API key while the key is accepted, else `claude -p --model haiku` on the lane (`release-watch.sh` `relay`); ExecStart is `salamander lane exec bedrock -- …` |
| `sala-briefing-aws-limit.service` | `contrib/briefing/systemd/` | once a day (`OnCalendar=*-*-* 20:10:00 UTC`) | `none` | `aws-limit.sh` → `aws_limit.py`: reads the newest "Monthly Claude API Spend Exceeding Thresholds" email through `gmail_fetch.py`'s portal client (read only) and keeps its limit, tier and pause date in `~/.local/state/salamander/aws-api-limit.json` for the aws-platform card on the Overview; no model call; off until `SALA_AWS_LIMIT_ORG` is set (`contrib/briefing/README.md`, *The API spend limit*) |
| `sala-unit-gaps.service` | `systemd/` | none (started by `sala-unit-gaps.path`) | `none` | `sala job check --post` (`lib/unitjob.py`) reads the unit folders; its only calls are one stackshot `post job-gap open` per new gap and one `clear` per fixed gap; no model call |
| `sala-pr-watcher-cleanup.service` | `systemd/` | once a day (`OnCalendar=*-*-* 04:00:00 Asia/Seoul`) | `none` | `lib/pr_watcher_cleanup.py` (run as `python3 -I`, stdlib only): deletes the finished one-time scheduled tasks that cloud sessions leave on the Claude account to watch a pull request (*PR-watcher cleanup*, below); calls the account's `/v1/code/triggers` and `/v1/code/sessions` endpoints with the CLI's sign-in, `gh api` for a pull request's state and stackshot's `client.py message` for the ask; no model call |
| `sala-web-usage-count.service` | `systemd/` | every 30 minutes (`OnCalendar=*:0/30`) | `none` | `web/contrib/sala-web-usage-count` runs `python -m sala_web.usage_job` in the web app's own virtual environment: it counts what this machine's Claude Code replies cost at list prices and saves the count in sala-web's state directory, where the Usage analysis tab reads it (`web/docs/spec/usage-analysis.md`, *Usage analysis*); opening the tab never counts. Exit 1 leaves the last saved count in place. The unit's `ExecStart` is the script in the production checkout, so it works once a deploy has landed it; no model call, nothing asked of Anthropic or AWS |
| `sala-test-trim.service` | `systemd/` | weekly (`OnCalendar=Mon *-*-* 09:00:00 Asia/Seoul`) | `none` | `.github/scripts/trim_report.py --root ~/salamander --fresh-timings` (run through `uv run --script`; CONTRIBUTING.md, *Keeping the suites trim*): prints the size report of the test suites (suite count, serial minutes from the logs of the last 10 merge-queue runs laid over the committed record, the slowest eight, test-line growth) and keeps the run in its state file under `${XDG_STATE_HOME:-~/.local/state}/salamander/test-trim/`; it reads with `gh` (the unit's `PATH` puts `~/.local/bin` first) and writes no timings file; a threshold above its limit adds a `TRIGGER:` line to the journal and, when the thresholds file sets `on_trigger`, hands the triggers to that command; it fails (and `OnFailure=` reports it) when the logs give no timings (exit 1), the config is bad (2) or the command does not take the triggers (3, owed again next run); it opens and cleans up nothing itself, and makes no model call of its own (the `on_trigger` command may, on the lane it picks). The unit's `ExecStart` is the script in the production checkout, so it works once a deploy has landed it |
| `sala-timings-refresh.service` | `systemd/` | weekly (`OnCalendar=Mon *-*-* 10:00:00 Asia/Seoul`) | `none` | `.github/scripts/timings-pr.sh` (CONTRIBUTING.md, *Timings*): reads the logs of the last 10 merge-queue runs with `gh` and, only when the refreshed test times would cut a slowest CI shard by more than 10%, opens one bot pull request with them; no model call. It runs on the machine that holds the bot's credential. The unit's `ExecStart` is the script in the production checkout, so it works once a deploy has landed it (*Adding the timer*, below) |
| `sala-bg-agents.service` | `systemd/` | every 10 min (`OnBootSec=5min`, `OnUnitActiveSec=10min`) | `none` | `salamander bg-agents` ([bg-agents.md](bg-agents.md)): reads the want list and starts the background agent of at most one project a run, then records it; it makes no model call itself (the agent it starts runs on its own lane). Off unless `SALA_BGAGENTS=on` in the config: off prints one line, exits 0 and reads, writes and starts nothing. Installed by `sala job relink sala-bg-agents` after the deploy |
| `machine-follow.service` | `systemd/` | every 10 min (`machine-follow.timer`) and when `machine-follow.path` fires | `none` | `lib/machine-follow.py` (the dispatcher, no `--host`): fingerprints what the machines follow, starts `machine-follow@<hostname>.service` with `systemctl --user start --no-block` for each machine that is due and has no instance running, then exits (`TimeoutStartSec=5min`); no model call. The unit names have no `sala-` prefix on purpose (*machine-follow*, below); a unit linked by hand like `sala-cipoll.service` |
| `machine-follow@.service` | `systemd/` | none (a template, started by the dispatcher) | `none` | `lib/machine-follow.py --host %i`: one machine's follow, its step run with its own timeout (the data file); `TimeoutStartSec=4h`, above the largest step plus the settle wait, or a server's step, health checks and rollback; no `[Install]`, never enabled; no model call |
| `sala-job-failed@.service` | `systemd/` | none (a template: a job's `OnFailure=` starts `sala-job-failed@<the failing unit>.service`) | `none` | `sala job alert failed %i` (`lib/jobalert.py`): at a first failure schedules one more run of the unit; at the second, or at once for a unit that is not run again, drops the marker `failed/<unit>` in the state folder and makes one stackshot call, `client.py job-failed`; no model call, no polling ([below](#a-failed-run-reaches-stackshot)) |
| `machine-follow.path` | `systemd/` | triggers `machine-follow.service` | `none` | `PathChanged=` on `~/stackshot/.git/refs/heads/main`, `~/salamander/.git/refs/heads/main`, `~/.bun/install/global/bun.lock` and `~/.local/bin/claude`: a deploy, a knowledge-base install or a CLI update on the driving machine |
| `machine-follow.timer` | `systemd/` | `OnBootSec=5min`, then every 10 min after the last start | `none` | the fallback for a missed path event and the refresh a machine with `catch_up_minutes` gets |
| `machine-follow-alarm.service` | `systemd/` | hourly (`machine-follow-alarm.timer`) | `none` | `lib/machine-follow.py --check-alive ~/.local/state/machine-follow-beat`: alerts and fails when the dispatcher's beat is missing or a day old (*The version record*, below); linked on a host other than the dispatcher's |
| `machine-follow-alarm.timer` | `systemd/` | `OnBootSec=10min`, then every hour | `none` | runs the alarm above |

## PR-watcher cleanup

`sala-pr-watcher-cleanup.timer` (once a day, 04:00 Asia/Seoul) runs `lib/pr_watcher_cleanup.py`. A cloud session that wants a pull request checked later sets a
one-time scheduled task on the signed-in Claude account; when it fires, the account gets a "turned off" notice and a switched-off task stays behind. The
job lists the account's tasks and removes the finished watchers.

**What it looks at.** Only a PR watcher: a task with no cron expression whose prompt names a pull request (`owner/repo#N`, a github.com `/pull/N`
link, or `PR #N`). A recurring routine, a one-time task that names no pull request and a task another account created are never deleted.

**When a watcher is done.** It fired and is off (`ended_reason` `run_once_fired`); or, not yet fired, every pull request it names (each with its repo) is
merged or closed; or its session is archived or no longer exists. A watcher switched off without ever firing, or one whose pull request or session cannot be
read, is left alone and logged once.

**What happens to a done watcher.** The job reads the creating session (`persistent_session_id`, else the first session id in the task's config):
`GET /v1/code/sessions/<id>`.
- *No live creator* (the session is archived, not found, not connected, or the task names none): the task is deleted at once and the session is never woken.
  Live is only a session whose status is `active` and whose connection is `connected`; the API gives nothing finer, so anything else counts as not live. A
  wrong call here costs nothing, since the task is finished anyway.
- *A live creator*: the creator is sent one message through stackshot (`client.py message <session> - --sender pr-watcher-cleanup`) asking it to delete the
  task, and the job deletes it itself `SALA_PRWATCH_GRACE_S` (86400, 24 h) after the ask, at the first pass from then on: with the once-a-day timer, one or two days later. The message is never sent twice for a task. If it cannot be sent
  (no `client.py` on the box, a refusal) the next pass tries again, and the deletion comes 24 h after the task was first seen done.

**Errors.** A failed call (the list, a session, GitHub, the delete itself) leaves that task as it was and the pass goes on to the next; the exit status is
1 when any call failed. An expired access token touches nothing and exits 0 (the CLI refreshes the token the next time a session on that login runs). The
sign-in is the one `lib/rc.sh` and `lib/revive.sh` use: the access token in `<claude config dir>/.credentials.json` as a bearer token, and the account's
organization uuid from `.claude.json`; it is never written to the log, the state or the output.

**Installing.** A deploy does not copy or link a unit (*What a deploy does*, CONTRIBUTING.md), and the files were not made by `sala job add`, so no link exists yet. After the deploy: `ln -sf ~/salamander/systemd/sala-pr-watcher-cleanup.service ~/salamander/systemd/sala-pr-watcher-cleanup.timer ~/.config/systemd/user/`, `systemctl --user daemon-reload`, `systemctl --user enable --now sala-pr-watcher-cleanup.timer`.

**Where it writes.** `~/.local/state/salamander/pr-watcher-cleanup/` (`SALA_PRWATCH_STATE_DIR`): `pr-watcher-cleanup.log` has one line per action, in the `SALA_TZ` zone (the machine's own zone when unset),
with the task id, session, pull requests and reason (`delete`, `ask`, `skip`, `error`; no notice goes to the owner), and `state.json` has what was asked
and when. `python3 -I lib/pr_watcher_cleanup.py --dry-run` prints what it would delete or ask and writes nothing; `--only TASK_ID` (repeatable) limits a pass to the named tasks, for a check by hand.

There is no separate `sala-release` timer: `release.sh` is run on demand by the maintainer, not by a timer, and the
release watcher above is the briefing `sala-briefing-release`. `sala-op-<id>` units are transient (`systemd-run`) and have no file.

Where a unit's result or alert is delivered is not in its name: the `sala-briefing-*` names and the `~/.config/sala-briefing` token folder are
identifiers only. Every post goes to sala's alert destination, the Slack app's direct message that the config maps (`BRIEFING_BOT_APP_<NAME>` and
`BRIEFING_BOT_CHANNEL_<NAME>`, `config.example`); `sala op` prints the destination it resolves from the config at that moment.

## machine-follow

`lib/machine-follow.py` keeps the machines one driving machine looks after level with it. One dispatcher, one path unit, one timer and one template unit
(their `.service`, `@.service`, `.path` and `.timer` rows above): when something a machine follows changes on the driving machine (the `~/stackshot` or `~/salamander` commit, the Claude CLI
version, the installed knowledge-base build), the dispatcher starts `machine-follow@<hostname>.service` for each machine that is due, and that instance runs the
machine's step (a script or command of the owner's, with its own timeout) and records the follow. A slow machine never holds up a quick one: each runs as its
own instance, and an instance still running is left alone. A step exits 0 (followed; the state is written), 75 (the machine is stopped, unreachable or not
ready: nothing done, not a failure, tried again at the next dispatch or after the entry's `retry_minutes`) or anything else (a failure; the instance exits 1).
`machine-follow.py --dry-run` says which machines are due and why and changes nothing; `--host <hostname>` runs one machine's follow now, `--force` with it
treats the machine as due.

- **The unit names have no `sala-` prefix.** They are linked by hand like `sala-cipoll.service`: the file lives in `systemd/`, a deploy copies and links
  nothing.
- **The data file** (`machines.toml`: `run_on`, the host the script runs on, and one `[machines.<hostname>]` entry per machine with `follows`, `command`,
  `timeout_minutes` and the optional `before_command`, `reach`, `catch_up_minutes`, `retry_minutes`) is the owner's data and is not in this repository.
  Its path is the setting `SALA_MACHINE_FOLLOW_MACHINES` (`config.example`): from the process environment, else the line in `~/.config/salamander/config`
  (the units have no sala environment, so the script reads that file as text, the way sala-web does), else `~/.config/salamander/machine-follow.toml`. A missing
  file is one line on stderr and exit 2; a wrong entry is named in one line (exit 2); a host other than `run_on` is refused (exit 64). A `~/` in a step's
  command is the home folder.
- **The state** is `~/.local/state/machine-follow/<hostname>.json` (what was followed and when, written only when the step exits 0; the Machines tab of the web
  UI reads it), `<hostname>.attempt.json` (the last skip or failure, so `retry_minutes` can hold the next try back) and `<hostname>.lock` (one run per
  machine at a time).
- **Run on the `run_on` machine only.** The script refuses on any other host, and the units have no `ConditionHost=` (it would name a machine in this
  repository), so link the family only where it runs. `machine-follow@.service` has no `[Install]`: it is started by name, never enabled.
- **The lane is `none`** (no model call). `TimeoutStartSec=3h` of the template stays above the largest `timeout_minutes` of the data file plus the settle wait
  (a due follower of a tool install waits until the install has been still for 60 s, up to 10 minutes); `tests/machinefollow.sh` keeps the template's
  timeout above the largest step timeout plus the settle wait, and the owner checks the largest entry of the data file when it changes.
- **Installing:** after the deploy, `ln -sf ~/salamander/systemd/machine-follow.{path,timer,service} ~/salamander/systemd/machine-follow@.service ~/.config/systemd/user/`
  (it replaces an existing link in one step, so the unit is never missing), `systemctl --user daemon-reload`, and for a first install
  `systemctl --user enable --now machine-follow.path machine-follow.timer`. An existing install keeps its enabled `.path` and `.timer`: the reload is enough.
  Look: `systemctl --user list-timers machine-follow.timer`, `journalctl --user -u machine-follow -u 'machine-follow@*'`, `python3 ~/salamander/lib/machine-follow.py --dry-run`.

### The version record

With `SALA_MACHINE_FOLLOW_VERSIONS` (the process environment, else sala's config file) the machines follow a record instead of what the dispatcher's host has.
The record is a TOML file of exactly four keys, written by whoever releases:

```toml
stackshot = "<full commit id>"
salamander = "<full commit id>"
claude-cli = "1.2.3"
gbrain = "0.1.2"
```

The path unit does not watch the record: the 10 min timer picks up a new one. Unset, everything above holds as written and the fields below are refused.

**What a step gets.** Every command of an entry runs with `MACHINE_FOLLOW_TO_STACKSHOT`, `_SALAMANDER`, `_CLAUDE_CLI` and `_GBRAIN` (the record), the same four as
`MACHINE_FOLLOW_FROM_*` (what the machine last followed, empty when unknown) and `MACHINE_FOLLOW_RUN_ID`. A step installs exactly the `TO` versions, never the latest.

**Stages.** An entry's `stage` is `trial`, `first`, `rest` (the default) or `server`. There is exactly one `trial` and exactly one `first`, and both list all four
things in `follows`. A machine is due as before, and also while its last started run has not succeeded (whatever it exited with, 75
included), and waits until every machine of an earlier stage (in that order) runs the recorded versions of what it follows. A
server also waits for the servers above it in the file, and only one server is updated at a time.

**Health checks.** An entry may have a `health_command` (5 min), run after a step that exits 0. A failed `trial`, `server` or health-checked entry is not tried again
until the versions it follows change in the record, or with `--force`. `--force` does not skip the stage order or a block.

**The server script contract.** A `server` needs `health_command` and `rollback_command` (30 min), takes no `before_command`, and its `timeout_minutes` is at most 180.

- The step snapshots what it is about to change under `MACHINE_FOLLOW_RUN_ID`. Exit 0: updated. Exit 75: nothing changed. Anything else, or a failed health check,
  runs the rollback and then the health check again. That check gets `MACHINE_FOLLOW_ROLLED_BACK=1` and the `TO` variables set to the `FROM` ones (empty when the
  earlier version is unknown).
- The rollback restores only the snapshot of that run id; with none it changes nothing and exits 0. It waits for, or stops, an update still running, and exits 75
  when one still runs or the machine is unreachable.
- A marker is written before the update. A run that finds one never updates again: it calls the rollback with `MACHINE_FOLLOW_INTERRUPTED=1` and the marker's run id,
  `TO` and `FROM`. Exit 75 keeps the marker; a rollback that leaves the machine healthy records a failed update. No other server is updated while a marker exists.
  A marker that cannot be read blocks the servers.
- A failed rollback (or an unhealthy machine after it) blocks every server until `machine-follow.py --clear <hostname>`, run after the machine is repaired. `--clear` also drops an unfinished update that stays
  stuck (the same versions are then not tried again without `--force`).

**Alerts** (a behind one says why; the alarm repeats each day) go through `salamander alert`, once each: a failed trial, server update or rollback (`URGENT`), an update that did not finish, and a machine behind the
record for a day. A post gets 30 s and a run's posts 60 s together. An alert that cannot be posted stays queued, and the dispatcher exits 1 without a beat.

**Top-level commands** of the data file, both required with a record. `takeover_command` exits 0 once the follower this one replaces has no enabled or running unit; nothing is
started until it has, and it is asked until its first success writes `takeover.done` in the state folder. `beat_command` runs after every good dispatch (60 s); it
writes the alarm's file, `~/.local/state/machine-follow-beat`, on the alarm host.

**The alarm** is `machine-follow-alarm.{service,timer}`, on a host other than the dispatcher's, with a salamander checkout, Python 3.11+ and a working
`salamander alert`. Enable its timer after the first beat.

**Cutover from a follower on another path or host.**

1. Set the variable, write the record and the data file, link the new units and run `machine-follow.py --dry-run`.
2. `systemctl --user disable --now` the old follower's path and timer, and wait for its instances to end.
3. `systemctl --user enable --now` the new `machine-follow.timer`.

The way back: disable the new units, delete `takeover.done` from the state folder, enable the old ones.

## Getting the units onto a box

The repo's convention is a copy: `install.sh` prints the `cp` line for the watch. `deploy.sh`
installs and restarts none of them. Linking instead of copying means a unit file changes the moment `deploy.sh` fast-forwards
`~/salamander`, and is read by systemd at the next `daemon-reload`.

To replace the loose files by links into the production checkout (run by hand, one go; nothing here restarts a unit):

```
U=~/.config/systemd/user; S=~/salamander
for f in sala-watch.service sala-watch.timer sala-heartbeat.service sala-heartbeat.timer sala-follow.service; do ln -sf "$S/systemd/$f" "$U/$f"; done
for f in sala-briefing-{aws-limit,defunct,release,summary-lean}.{service,timer}; do ln -sf "$S/contrib/briefing/systemd/$f" "$U/$f"; done
systemctl --user daemon-reload
systemctl --user list-timers 'sala-*'      # the timers are still enabled and scheduled
```

`ln -sf` replaces the regular file with the link in one step, so the unit is never missing. `sala-follow.service` is resident and keeps
the code it started with; the reload does not restart it.

## Installing a job the repo already holds

`sala job add NAME --repo REPO --existing` installs the `NAME.service` and `NAME.timer` already in the repo's unit folder, for a job that
moves to or also runs on another machine. It takes the job from those files, rewrites none, keeps links that already point at them and needs no
`--checkout`. `--off` (with or without `--existing`) enables the timer and leaves it off, as `sala job off` does; `sala job on NAME` starts it.
Each machine needs `REPO` in its own `~/.config/salamander/unit-repos.tsv` (the tracked table lists no repo). `sala job remove` also deletes the
unit files from the checkout, so restore them with git when only this machine is meant to stop running the job.

## The daily release job

`lib/release-daily.sh` (`--dry-run`, `--root`, `--repo`, `--branch`, `--remote`; no model call, lane `none`) tags the deployed main commit with the next
SemVer version and publishes a GitHub Release. It is a systemd user timer added with `sala job add`, never by hand, and never commits or pushes a branch.

- **Which commit and which version.** The deployed commit is HEAD of the production checkout, and it must be on `origin/main`. The last tag is the highest `v0.<minor>.<patch>` tag
  reachable from it (a last tag of 1.0.0 or above stops the job: the versioning plan covers 0.x). The merged PRs are the ones `gh pr list` returns whose merge commit is in
  `<last tag>..<deployed commit>`. A title marked breaking (`type!:`, `type(scope)!:` or `BREAKING CHANGE:`) makes a minor bump, any other change a patch. Nothing merged since the
  last tag: it says so and ends. Only the title is read, so a `BREAKING CHANGE:` footer in a PR body does not count.
- **One version a day.** When the last tag's release was published today (Asia/Seoul), the run ends before writing. A rerun after a release finds the tag on the deployed commit
  and does nothing. The notes are `- <title> (#<number>)` lines under `Changes since <last tag>:`, in PR order.
- **The public scan.** Each title goes through `.github/scripts/clean_text.py`'s rules (board ids, attribution lines, session URLs and the owner's deny list, read from
  `CLEAN_TEXT_DENY` or `~/.config/salamander/clean-text-deny`) and through four more (Korean, a home path, a mention, a token: GitHub, `sk-`, AWS access key and Slack shapes and a `Bearer` token). A title that fails is left out of the notes and named in the log with the
  rule (never the text); it still counts for the version. With no deny list on the box a real run stops (exit 2) and a dry run warns.
- **Identity.** The release and its tag are made by the `gh` on the unit's `PATH` (`~/.local/bin` first), which is the agents' GitHub App bot, the account the
  `bot-only-tags` ruleset lets create tags (it made `v0.1.0`). The job refuses to run with `GH_TOKEN`, `GITHUB_TOKEN` or `GH_ENTERPRISE_TOKEN` set, which would override it, and logs the login that made the release.
- **Tags on the remote.** Before creating, the job lists the next tag on the remote (`git ls-remote --tags`): a tag that exists there, fetched or not, or a listing that fails, refuses (exit 2), because `gh release create` ignores `--target` for an existing tag. A tag on the deployed commit with no release page is not repaired: the job logs `WARNING: tag <t> has no release page` and exits 3.
- **Exit:** 0 released, dry run or nothing to do; 1 a step failed (`gh pr list`, `gh release create`); 2 refused; 3 the last tag has no release page. Test: `tests/release-daily.sh`.
- **Adding the timer (once, after the deploy).** From a worktree of the repo (a `flow pr` repo, so `--checkout`), then the unit files go in by pull request and `sala job relink release-daily` follows the deploy:
  `sala job add release-daily --class server --repo salamander --script lib/release-daily.sh --schedule "*-*-* 23:30:00 Asia/Seoul" --description "Daily release: tag the deployed main commit with the next 0.x version and publish a GitHub Release" --lane none --project infra/salamander --runs-with home --checkout <worktree>`

## The weekly timings pull request

`sala-timings-refresh.timer` runs `.github/scripts/timings-pr.sh` (CONTRIBUTING.md, *Timings*) on the machine that holds the bot's credential.

**Adding the timer (once, after the deploy).** `sala job add` refuses a name whose files exist, so in a worktree of the deployed main: delete the two files,
let `sala job add` link and record the job, put the files in git back over the ones it wrote (they carry the unit's `PATH=`), then point the links at
the production checkout:

```
rm systemd/sala-timings-refresh.service systemd/sala-timings-refresh.timer
sala job add sala-timings-refresh --class server --repo salamander --script ~/salamander/.github/scripts/timings-pr.sh --schedule "Mon *-*-* 10:00:00 Asia/Seoul" --description "Weekly pull request refreshing the recorded test times CI deals its shards by, when the refresh cuts a slowest shard by more than 10%" --lane none --project infra/salamander --runs-with home --checkout "$PWD"
git checkout -- systemd/sala-timings-refresh.service systemd/sala-timings-refresh.timer
sala job relink sala-timings-refresh
```

## Every scheduled job is in git: `sala job` and the gap watcher

Every scheduled job is a systemd service + timer kept in git in the repo that owns the script, with a
`Description=`, an `X-Model-Lane=` and an `X-Project=` line in the service's `[Unit]`. `sala job` does it in one command, with no model call
(`lib/job.sh`, `lib/unitjob.py`), and a watcher finds the jobs that are not.

```
sala job add NAME --repo REPO --script PATH --schedule SCHEDULE [--schedule …] --description "…" --lane LANE --project SCOPE/PROJECT [--runs-with servers|sessions|home] [--note "…"] [--args "…"] [--scope user|system] [--checkout DIR] [--class user|operations|server] [--job-board BOARD] [--runs-as AGENT] [--sign-in NAME …] [--trigger repeating|on-demand|one-off]
sala job list [--unplaced]          # our timers: name, repo, schedule, lane, project, runs with (or unplaced), in git yes/no, scope, state (on/off)
sala job on NAME | off NAME [--by WHO]   # off stops the timer and keeps it stopped across a reboot (a marker file + a drop-in, never `systemctl disable`); on starts it; one JSON line before and one after a change in <state>/job-switch.log (switched_at, switched_by, name, machine, account, enabled, from, to, result)
sala job run NAME [--by WHO]        # start the service once, now; refused for an off or standby job; two lines in job-switch.log
sala job set-project NAME PROJECT [--checkout DIR] [--quiet]   # write X-Project= into the job's git file; prints what to commit
sala job set-runs-with NAME servers|sessions|home [--checkout DIR] [--quiet]   # write X-Runs-With= the same way
sala job remove NAME [--checkout DIR]   # stop, clean --what=state, disable, unlink (what disable already removed is skipped), daemon-reload, reset-failed, delete the repo copies
sala job relink NAME                # after the pull request that added a job is deployed
sala job check [--post] [--quiet]   # the gap watcher's pass
```

- **Where the files go** is the repo table: `~/.config/salamander/unit-repos.tsv` when the box has one, else the tracked `lib/unit-repos.tsv`, which lists no repo (a new repo is one more line; `SALA_JOB_REPOS` names another file). Each repo's row says its unit folder (`user_dir` for user scope, `system_dir` for system scope, for example `units/{name}/systemd`); `salamander` gets `systemd/`. `stackshot` has no
  folder to write to: it renders its units from `units/*.in` with its `install.sh` and a fixed list, so a stackshot job is a stackshot
  pull request, and `sala job add --repo stackshot` refuses and says so. A repo that is not in the table is refused.
- **User scope** (the default): the two files are written into the repo's folder, linked into `~/.config/systemd/user`,
  `daemon-reload`, `enable --now <name>.timer`. **System scope** only writes the files and prints the `sudo install … && sudo systemctl
  enable --now` line for the owner: sala never uses sudo.
- **The job's record on the board server.** A scheduled job is also a record on the board server, and a timer with no record counts as drift. Once the
  units are made, `add` writes it with stackshot's `client.py post job put`: the name, trigger, each schedule line, description, lane,
  project, repo checkout, script, args, scope, and this machine and account (the client adds them). `--class`, `--job-board`, `--runs-as` and `--sign-in` (the name of a
  sign-in the job may use, repeats, never its value) go to the record. Where records are written, `add` needs `--class` (`user` also needs a board and an
  agent of it to run as, `operations` a board, `server` neither) and refuses without them before any file is written; the machine's token decides the
  member and whether it may write that class. `remove` sends `post job remove NAME --machine <this host>`, and where the server answers that this is the job's
  only machine, removes the record itself. A write that fails leaves the job as it is and keeps the command's exit status: it says why and prints the
  command for later. `--scope system` writes and removes nothing, and prints the command. `SALA_JOB_RECORD=off` turns both off (the test suites set it).
  The job commands can have a sign-in of their own, for a machine whose own token the server refuses: the folder `~/.config/stackshot/jobs/` (mode 0700)
  with `client.token`, `client.url` and a `stackshot.toml` that includes `../stackshot.toml` and points the secrets path at that folder. When that
  `stackshot.toml` exists, `add` and `remove` run the record call with `STACKSHOT_CONFIG` set to it; every other sala command goes on as before.
- **Trigger.** `--trigger repeating` (the default), `on-demand` (a condition starts the job: `--schedule` is when it looks for it) or `one-off`. A one-off's
  unit carries `X-Job-Trigger=one-off`; after a run that succeeds (a `sala-run-skipped:` run is none) `lib/jobrun.py` runs `sala job archive NAME`, which
  switches the timer off (as `sala job off`) and archives the record. A failed run leaves the job on and listed. `remove` keeps a finished one-off's
  record, archived. A `--scope system` one-off has no run wrapper and is not archived by itself.
- **It commits nothing.** It prints the `git status` and the exact steps. A repo with `flow main` commits straight to main (`pull --rebase
  --autostash`, `push`). A repo with `flow pr` (salamander) goes by branch and pull request, and nobody edits its production checkout:
  `--checkout` is a worktree (`git worktree add`), the files are written there and linked from there, and once the release has deployed
  the pull request `sala job relink <name>` points the links at the production checkout. A new unit file under `systemd/` also needs
  `bash tests/suitemap.sh --measure units` (the map names the files a suite opens).
- **`--checkout` names the copy that changes.** `set-project`, `set-runs-with`, `set-record`, `unset-record`, `set-alert` and `remove` edit or
  delete the job's file in that checkout and leave the linked production copy as it is, in a `flow main` repo too; without it a `flow main`
  repo's linked file is the one changed. A checkout that lacks the job's files is refused and nothing changes. `remove` still disables and
  unlinks the job on the box. With `--all` the checkout applies to the `flow pr` repos' jobs and to the jobs of the repo it is a checkout of. `--all` with a directory that is no
  listed repo's checkout or worktree is refused.
- **`remove` also drops the job's rows from this machine's tables** (`job-boards.tsv`, `job-descriptions.ko.tsv`, `job-groups.tsv`,
  `job-flow.tsv` in `~/.config/salamander/`) and clears its failed-run marker. Only lines whose key is exactly the job go; a pattern that
  covers other jobs stays. The rows go with or without `--checkout`. For a system-scope job they go before the printed `sudo`
  command is run, and the job keeps running until it is.
- **Refused, with the usage line and nothing written:** no or empty `--description`, no or unknown `--lane`, no `--project` or one that is not
  `scope/project`, a `--runs-with` that is none of `servers`, `sessions`, `home`, an unknown `--repo`, a
  `--script` that is not a file (or is neither executable nor `.py`/`.sh`), a schedule `systemd-analyze` does not accept, a taken name, a
  repo with no unit folder, a `flow pr` repo without a worktree. A `.py` script runs through `uv run --script`.
- **Schedules** are `OnCalendar` expressions or `OnBootSec=`/`OnUnitActiveSec=` forms (`--schedule` repeats). `OnCalendar` takes a zone
  after the time, for example `Europe/Berlin`.
- **Tests never touch installed units:** `SALA_JOB_USER_DIR`, `SALA_JOB_SYSTEM_DIR`, `SALA_JOB_SYSTEMCTL`, `SALA_JOB_REPOS` point the verbs at
  a temporary tree (`tests/jobs.sh`).

**The gap watcher.** `sala job check` looks at our timers: the `.timer` files in `~/.config/systemd/user` and (read only) in
`/etc/systemd/system`, leaving out a unit whose file resolves under `/usr/` or `/lib/` (a package's). A gap is one of
`no-description` (no `Description=` in the service), `no-lane` (no `X-Model-Lane=`), `bad-lane` (none of the seven), `no-project` (no
`X-Project=`), `not-git` (a
unit file that is neither a symlink into a git repo, nor a stackshot-rendered file whose template exists, nor byte for byte a tracked
file of the same name in a repo of the table, or in the repo of the unit's script) or `git-differs` (a plain copy that differs from the git file of its name). It reads files; the only git call is for a regular file's tracked twin, and a hit is
remembered (`unit-gaps.twin` in the state folder). It mirrors `web/src/sala_web/schedules.py` (the Jobs page flags the same).
`--post` opens each gap as **one board item**, `client.py post job-gap open <timer> <code> --repo <owner/name> --detail "<the gap, the
files and the fix, one line of at most 600 characters>" --sender sala-unit-gaps --project <page>`, which prints the item's id (`docs/stackshot-contracts.md`, interface 26). `--project` is the table's `project` column for that repo (it picks the board that holds the project, so the item is not filed on a machine's own board when the project is on another; a repo with no project there sends no `--project`; a `clear` takes none). `--repo` is the GitHub owner/name of the repo that owns the unit's script, the
table's last column (`github`; a script in no repo of the table
→ the `*` row, else the `SALA_JOB_GITHUB` setting; both empty = the gap is not posted, and `sala job check` says so; stackshot refuses a repo it does not list). **The mover is stackshot's to set**: the
builder of that repo's project (the table's `builder` column is what `sala job check` shows, not what is sent). A gap is opened once, deduped
by timer and gap code in `unit-gaps.tsv` (state folder, with the item id), so a repeat open never happens; at most three opens and three
clears a pass, and none more in a pass once the board does not answer. When the gap is fixed, `client.py post job-gap clear <timer> <code>
--sender sala-unit-gaps` closes the item and the record is dropped; a clear that fails keeps the record and is tried at the next pass, as is an
open that fails (nothing is recorded for it). A gap that comes back is opened again. With no `client.py` on the box, or one from before the
`job-gap` call, the pass logs a line and does nothing (exit 0).

**Backfilling the project of the jobs that predate `X-Project=`.** The first `sala job check --post` on a machine with jobs that predate `X-Project=` would open a
`no-project` item for every job that has none (at most three a pass, but every pass), so run the backfill first:

```
bash ~/salamander/contrib/backfill-job-projects.sh --dry-run    # lists each job, its project and the unit file it would edit; writes nothing
bash ~/salamander/contrib/backfill-job-projects.sh              # runs `sala job set-project NAME PROJECT --quiet` for each listed job
```

The list of jobs and projects is the box's map, the file `SALA_BACKFILL_MAP` names (config.example: `scope/project: job …` lines and an optional
`rendered: job …` line; unset, the script does nothing); a job that is not on it is left without a project, so
`sala job check` reports it. The units of a repo with flow main are edited in place on its main checkout and the script prints the commit steps (`pull
--rebase --autostash`, `add`, `commit`, `push`); the units of `salamander` are the repo's own and carry `X-Project=` already. A
unit the map lists on its `rendered:` line (a unit another repo renders from a template) is skipped and named: its `X-Project=` goes into the template (a pull
request). The exit status is 0 only when no job failed and no listed job is missing.

It runs from `sala-unit-gaps.path` (`PathChanged=` on both unit folders: a unit file added, removed or renamed; an in-place edit of a
file that is a symlink's target is seen by the tick) and from the `sala-watch` tick every 2 minutes (`unit_gaps_tick`, one python
process; `SALA_UNIT_GAPS=off` turns it off). A burst of unit writes is one run: the service waits 5 s (`ExecStartPre=/bin/sleep 5`) before it
checks, and the path unit's start limit is 20 starts in 60 s (`TriggerLimitIntervalSec=60s`, `TriggerLimitBurst=20`). A lower limit trips in a burst of unit writes: the path unit goes to `failed` (trigger-limit-hit) and stays dead until it is restarted; recover a failed one with `systemctl --user reset-failed sala-unit-gaps.path && systemctl --user restart sala-unit-gaps.path`. Install the path unit once, like the other units here:
`ln -sf ~/salamander/systemd/sala-unit-gaps.{path,service} ~/.config/systemd/user/ && systemctl --user daemon-reload &&
systemctl --user enable --now sala-unit-gaps.path`.

## The run record

Every scheduled job can leave one line per run, which the Jobs page shows as the job's last result, its last five runs and, on the job's own page, every run in the record. `lib/jobrun.py` does it: a unit's `ExecStart=` is
`/usr/bin/python3 -I -S %h/salamander/lib/jobrun.py run %n -- COMMAND [ARGS...]`. The wrapper runs COMMAND with the same stdin, passes its stdout and stderr on as they come, ends with COMMAND's own
exit status (a signal that ended it is raised again on the wrapper), and then appends one JSON line to `~/.local/state/salamander/job-runs/<unit>.jsonl` (`SALA_STATE_DIR` moves the folder):
`{"v":1,"job","start","end","result" (ok | failed | skipped),"exit","summary","reason","item"}` (epoch seconds). `summary` is always there; `reason` only on a failed run; `item` only when the job named one (below). A record without `item` is as valid as one with it, and a reader treats a missing key as "none".

- **Summary.** The text of the last line the job printed that starts `sala-run-summary: `, else the last line of its output, else `exit status N`. A job that did nothing prints
  `sala-run-skipped: WHY` and exits 0, and the run is `skipped`. For a failed run `reason` is the last line of its stderr.
- **Item.** A job that knows the board item a failed run belongs to prints `sala-run-item: REF` (REF as `team/123`, a board and its item number; the last such line counts, anything else is dropped), and the record carries it as `item`; the page links a failed run to it. The wrapper never looks an item up and never files one.
- **Capped.** The file keeps the last 500 runs (`RUN_KEEP`): once it holds 600 lines (`TRIM_AT`) the oldest are cut off under a lock, so a job that runs every 2 minutes stays small. The lock is on a sidecar file, `<unit>.lock`, so a cut (a rename) never leaves a waiting run appending to the file it replaced. The folder is mode 0700 and the files 0600.
- **Never in the way.** The record is a courtesy. Any error writing it is one line on stderr and the job still ends with its own status and output. A command that cannot be started ends 127
  and leaves a failed record. A run killed with SIGKILL leaves no line.
- **Where it comes from.** `sala job add` writes the wrapper into every new job. An existing job picks it up the way `set-alert` does: `sala job set-record NAME|--all [--checkout DIR]` rewrites the
  `ExecStart=` in the service file in git (never an installed file by hand, no restart) and prints the commit steps; once that is deployed and the user manager has reloaded, the job's next run writes a line. A unit it
  does not fit (system scope, not `Type=oneshot`, no or several `ExecStart=`, a `-@:+!` prefix, rendered from a template) is left and named.
- **User scope only.** `%h` is `/root` in a system unit, where `lib/jobrun.py` is not, so the wrapper would stop the job from starting. `sala job add --scope system` writes none (and says so), and
  `set-record` refuses a system-scope unit by name (`--all` leaves it and names it). `unset-record` still works on one.
- **Undo.** `sala job unset-record NAME|--all` takes the wrapper words out again (the record files stay and can be deleted by hand).
- **No record yet.** The History list of a job with no record is read from its journal and marked "from logs" (no exit status); with nothing there either it says "No record yet."

## Walled jobs

A walled job runs as a system unit under a Linux user of its own, so it reads only what that user can: one user for each person's jobs on a board (`job-<member>-<board>`) and one for a board's operations jobs (`job-ops-<board>`). No two walls share a name: where the plain form could be read two ways (a `-` in the member's name), is over 31 characters or holds a character a user name cannot, the name starts `job--` and ends in a hash of the two (`python3 lib/jobwall.py account --board B [--member M]`). A member recorded by anything but a plain name (an invited member is recorded by their email address) gets `job--`, the board's name and the hash, so no address is in an account, unit, path or log. Server jobs stay on the admin account.

`lib/jobwall.py` is the applier. It runs as root from a root-owned copy of that one file, on a timer of one minute, and makes the machine match the job records inside an approved list. The list is a file in a repo the walled users cannot write; the applier fetches its own clone of that repo and reads it at `origin/main` (the settings are `/etc/sala-jobs/config.json`; the file's head says what both hold).

- **Root trusts nothing another account can write.** The applier, its settings, the clone of the list's repo, a clone of each repo a listed job's code comes from (`clones` in the settings, keyed by the `repo` the list names), the copy of this repo that `sala` runs from, stackshot's client and the tools the walled jobs run (`/usr/local/lib/sala-jobs/tools`) are all root's and writable by no one else, and it checks each of them, everything under them and where their links lead, before use. A clone's remote is a network URL (`http`, `https`, `ssh`, `git` or `[user@]host:path`) or the full path, or `file:///` path, of an existing repository on the machine that no other account can write; a clone with any other remote, or one that borrows another repo's objects, is refused. A path that fails the check stops the pass with nothing changed; a code clone that fails it refuses that repo's jobs.
- **Only the fetched branch is read, of the clone that was checked.** `list_ref` is `<remote>/<branch>` (default `origin/main`): the applier fetches without tags and reads `refs/remotes/<remote>/<branch>` by its full name, in the list's clone and in each code clone, so a tag of the same name is not read. Root's git is given the clone's own `.git` and none of the caller's environment. A clone whose git settings include another file is refused. Not looked at: who serves a remote over the network (an address that leads back to this machine included) and what root's own git, ssh and system settings name.
- **What root alone reads is closed to everyone else, walled jobs included.** The settings, the clone of the list's repo, the code's clones and a folder on the machine that one of them fetches from give other accounts no permission (`0600`, `0700`), checked the same way: the list names members, and a clone's git settings may hold a fetch credential.
- **The admin account only lends its sign-in.** The job records and the run reports need it, so those two run as that account, from the root-owned programs, with a `PATH` of root-only folders and none of the account's settings file, stackshot checkout, `uv` or Python packages (`env` in the root-owned settings adds what is needed). Its records can still switch a listed job on or off; they never change what runs.
- **Starting it changes nothing about what runs.** As root it keeps only the variables systemd hands a unit's hooks, and reads no path or command from its environment, so an account that may only start its unit decides nothing.

`tests/jobwall.sh` checks the rules without root; `.github/scripts/jobwall-root.sh` runs the applier as root with a second user and a canary job (stand-in sign-ins and `claude`), on a hosted runner only.

What installs the applier makes these copies and clones, gives root what it needs to fetch a private one (in the clone's own git settings) and names them in the settings.

- **The list says what runs.** A job's repo, script, arguments, sign-in names, schedule, code paths, seeded sign-in names and the addresses it may reach all come from the list. A record only switches a listed job on or off. A record that differs in what runs (class, board, member, repo, script, arguments, sign-in names, account) leaves the job off and is printed; a missing record leaves it off.
- **Refused whatever the list says:** a server job, a code path under a repo's `context/`, `projects/` or handoff folders, a link in the code, adb's port and the ports the web UI is served on in front of its sockets, and a job name that another unit or a user timer already has.
- **Every value is held to one allow rule** (`RULES` in `lib/jobwall.py`), matched whole, before it reaches a unit file, a path, a unit or user name, a command line or the firewall rule: no control character or NUL, no `%`, `$`, quote or backslash, no `../`. Arguments are plain words with one space between them, and addresses are written in their one canonical form. A description is the one exception: it is one line of printable text with any punctuation, written only as the unit's `Description=` with every `%` doubled; a last backslash and `../` are refused.
- **A bad entry is refused and its job left as it was built:** units, code, addresses and a run in flight stay; its record can still switch it off, and nothing switches it on again until the entry is fixed. While an entry has no usable name, no job that the list does not name is removed. A record of the wrong shape leaves its job off.
- **A rejection raises one alert.** A refused entry, a record that differs from the list in what runs, and a record that names a wall account for a job the list does not hold are posted as a failed run is (`sala job alert walled`), once, under the unit name `sala-wall-refused-<job>.service` (`…-entry-<hash>` for an entry with no usable name). The pass that finds it accepted or gone closes it. A post or a close that stackshot does not take is made again at the next pass. An archived record raises none.
- **Nothing is decided on a failed read.** When the list or the records cannot be read, the applier changes nothing. When the list's repo or a code clone cannot be fetched, the last fetched list or code is applied, `status.json` says so and the pass exits 1.
- **Only a job taken out of the list loses its units** (and a finished one-off or an archived job). A job refused on a pass for anything but a bad entry (a unit name already taken, its code not read) keeps its last good units, switched off, and its user stays in the firewall rule. A run of a unit that is removed, or moves to another user, is stopped first. When a job's record says its member left the board, the job is switched off and a run already in flight is stopped.
- **Code** is the listed paths at `origin/main` of the root-owned clone, never the admin account's checkout: a change is live once it is merged and the next pass has fetched it. It is copied to `/usr/local/lib/sala-jobs/code/<user>/<job>/`, root-owned and read by that user only.
- **The unit** has `User=`, `ProtectHome=yes`, `ProtectProc=invisible`, `ProtectSystem=strict`, `PrivateTmp=yes`, `NoNewPrivileges=yes` and a state folder of its own (`/var/lib/sala-jobs/<user>`, its `HOME`).
- **Network:** an nftables table (`inet sala_jobs`) refuses a walled user every address of the machine, of private and shared ranges and of the networks the machine is on, but for DNS and the listed address and port pairs. Each unit loads it before it starts and does not start without it.
- **Runs** are reported as a user job's are: the unit's root hook hands the result and the output to `sala job alert walled` on the admin account, which writes the run record, holds the failure for one retry and posts it; a one-off that succeeded is archived.
- **Sign-ins:** a job is handed only the names its entry lists. Each is a file in a store only root reads, `/etc/sala-jobs/signins/<user>/<name>`; the unit takes it with `LoadCredential=`, and the job reads it at `$CREDENTIALS_DIRECTORY/<name>`. As root, `jobwall.py signin set <user> <name>` stores what comes in on stdin, `signin list` prints names, `signin rm` deletes one; no command prints a value. A name the store does not hold, or a stored value another account than root can read, keeps the job off and raises one alert. `signin rm` fails when it cannot delete. `remove` keeps the store.
- **A token file the job rewrites:** name it in the entry's `seed` as well. Before the run it is copied to `$STATE_DIRECTORY/signins/<name>`; the job's own copy stays until a new value is stored, `signin rm` deletes the sign-in, or no entry of its wall seeds it (the applier does not act on that last one while an entry of the list is bad). The jobs of one wall are one user, so each can read the others' copies.
- **The model:** a job that lists the model's sign-in (`bedrock`, or `model.sign_in` in the settings) gets the Amazon Bedrock environment, so it needs no claude.ai login. The stored value is an AWS shared credentials file with a `[default]` section, for a key that may only call the models. The settings name `model.region` and `model.daily_usd`; without both the job stays off, as does a job that lists `bedrock` when `model.sign_in` names a key the job does not list.
- **The daily cap** is a soft stop that fails closed. `claude` on a wall's `PATH` adds up what the wall spent since 00:00 KST, at list price, and does not start at or over `daily_usd`, nor with `--no-session-persistence` (exit 78). Each wall has a spend record, `/var/lib/sala-jobs/spend/<user>`: the applier makes it, in a folder of root's, so the wall writes it and cannot delete it. A wall that has run nothing has the record the applier made; a record that is missing, unreadable, does not parse or holds no date is no first run, and nothing starts. The same holds for a transcript that cannot be read or parsed, and for a run that ended well or was killed and left no usage record (until 00:00 KST). The record keeps what was counted, so a removed transcript or a moved `CLAUDE_CONFIG_DIR` does not start again. A `claude` whose wrapper is killed is killed with it. One run of a wall goes at a time; the next waits up to 10 minutes, then exits 75. A record that was removed is made again closed until 00:00 KST. To open a wall again, root writes `{"day": "", "replies": {}, "open": null}` into its record, which drops what it counted today. One long run can end past the cap; a job that calls the model another way, or that rewrites its own record or environment, is not stopped. Deleting the model key cuts a person off.
- **Switching:** `sala job on|off` and the web switch write the record; the applier applies it within two minutes. An off job's timer stays enabled and is stopped, and an off file (`/var/lib/sala-jobs/off/<job>`) keeps a reboot from starting it. `sala job run` does not start a walled job.
- **By hand:** `jobwall.py apply --dry-run` prints what would be built. `jobwall.py remove` takes the units, the users, their code and state, and the firewall rule away, and leaves `/etc/sala-jobs/removed`: while that file is there `apply` builds nothing and exits 1, and what installs the applier does not install it again. A run it cannot stop keeps its unit, switched off; the users, code and firewall rule then stay and `remove` exits 1, so run it again.

## A failed run reaches stackshot

A scheduled job that fails is run once more. If it fails again, stackshot is told, and the job's next success closes the report. systemd does the telling: no poll watches the jobs. `sala watch` only picks up a retry that got lost.

```
[Unit]                                    # of the job's service file
OnFailure=sala-job-failed@%n.service      # %n = the job's own unit name
[Service]
ExecStopPost=-%h/salamander/bin/salamander job alert ok %n
```

- **A failed run** (any non-success: exit code, signal, timeout) starts the template `systemd/sala-job-failed@.service` for that unit. It runs
  `sala job alert failed UNIT`.
- **The first failure is not reported.** The marker `failed/UNIT` in sala's state folder (`~/.local/state/salamander/failed/UNIT`) gets one line, the time
  of the failing run, the project and the word `retrying`, and `systemd-run --user --on-active=5min --collect` schedules `sala job alert retry UNIT`.
  That starts the unit only if the marker still says `retrying`, so a success in between (the next timer run, a run by hand) cancels the retry. A
  success while the marker says `retrying` removes it and posts nothing.
- **A retry that does not run the job posts the first failure.** The retry waits for the start to end and looks for a new main process
  (`ExecMainStartTimestampMonotonic`), because `systemctl start` exits 0 when a false `Condition…=` or `ExecCondition=` skips the job. A start that fails
  before the job runs (a false `Assert…=`, a start limit, a failing `ExecStartPre=`) is posted the same way.
- **A lost retry is posted by `sala watch`.** A restart of the machine drops the transient timer. Each watch run (`sala watch --job-retries` for this
  part alone) posts the first failure of every marker that still says `retrying` 15 minutes after it was written while the unit is not running, or 6 hours
  after, running or not. It starts nothing. A post that does not go is tried again at the next run.
- **A second failure** (the retry, or the next timer run, while the marker says `retrying`) rewrites the marker without that word and posts ONE call to stackshot's client
  (the client is found as for `sala job check`: `SALA_STACKSHOT_CLIENT`, else `SALA_STACKSHOT_DIR/stackshot/fleet/client.py`, else `~/stackshot/stackshot/fleet/client.py`; the client holds the box's token, sala never reads it):

  ```
  client.py job-failed <unit> <host> <ISO-Z time of the failing run> <project>
  ```

  `<unit>` is the unit's name as systemd gives it (`nightly.service`), `<host>` the box's hostname, the time is `ExecMainExitTimestamp` of the unit (else `StateChangeTimestamp`, else now)
  as `2026-11-23T01:58:38Z`, and `<project>` is the unit's `X-Project=` as `GET /api/schedules` reports it (`SALA_UNIT_PROJECT_MAP` applied), or a single `-` for a unit with none or one that is
  not `scope/project`: stackshot files that under the general builder. With `SALA_JOB_ALERT_FALLBACK` set, a project that is no active project page (a label the map does not turn into a page key) is sent as the fallback page. The check of every job's route is `sala job check-alerts` (above). A job that keeps failing posts again (one call per failing run, with no further retry); stackshot dedups.
- **A post that stackshot refuses is not forgotten.** The marker becomes `TIME TAB PROJECT TAB unsent TAB the refusal` (the refusal as the client said it, at most 300 characters),
  `sala notice` tells every live session once ("job alert: UNIT failed and stackshot did not take the report ..."), and `sala watch` (`job-retries:` in `salamander-watch.log`)
  posts it again an hour after the last try, the log line giving the refusal of the try before. A post that goes removes nothing but rewrites the marker as a reported failure; a success
  of the unit while the marker says `unsent` removes it and posts nothing (no item was filed). The exception is a job that fails often (below): a good run mends nothing there, so
  the marker stays until the post goes, and no second notice is told. A fifth field `often` keeps it even after the day's count falls below five.
- **A successful run** runs `sala job alert ok UNIT` through `ExecStopPost=`. It does nothing, in no python, unless the marker `failed/UNIT` exists: a one-minute timer's green runs post
  nothing. With the marker of a reported failure (and `$SERVICE_RESULT` = `success`: `ExecStopPost=` also runs after a failed run, and that one is the template's) it posts
  `client.py job-ok <unit> <host> <ISO-Z time of the success>` and removes the marker. A post that did not go keeps the marker, so the next success tries again.
- **Not run again: posted at the first failure.**
  - a system unit;
  - a unit that is not `Type=oneshot`;
  - a run that exited with status 78 (`EX_CONFIG` of sysexits), in `ExecStart=` or `ExecStartPre=`: a script exits with it to say that another run is no use;
  - a unit that the exceptions table below gives `0`, or any unit while that table cannot be read or has a malformed line;
  - a retry that could not be scheduled;
  - any unit while the user's `sala-watch.timer` is not active: nothing would report a retry that got lost.
- **The exceptions table** is `~/.config/salamander/job-flow.tsv` (under `$XDG_CONFIG_HOME` when set), one per machine and not part of this repo. It names the
  jobs that must not run twice, one a line, four fields separated by one tab: a unit name pattern, `0` (never run again) or `1` (run again), why in
  English, why in Korean. The two last fields may be left out.
  - Blank lines are skipped, and so are lines whose first character other than white space is `#`. Spaces around a field are ignored.
  - The pattern takes shell wildcards, is case-sensitive and must match a whole name: `NAME.service`, `NAME` or `NAME.timer` all name the job
    `NAME.service`.
  - The first line that matches wins. With no file, or no matching line, a unit is run once more.
  - A line is malformed when it has no tab, an empty pattern, a pattern with white space in it, or a second field other than `0` or `1`. One malformed
    line anywhere stops every retry, and so does a file that cannot be read (not UTF-8, a folder, a link to nothing).

  ```
  # unit-pattern<TAB>retry<TAB>why<TAB>why in Korean
  send-*.service	0	sends mail: a second run sends it twice	(the same, in Korean)
  ```
- **A job that fails often is reported even though its retries succeed.** Five separate failures in 24 hours (failed runs in a row count once), by the job's run record,
  post the next failure at once, with no retry, and the good runs after it post no `job-ok`: the report stands, so stackshot files it once its grace period is over.
  The first good run after the count falls below five closes it. A walled job's refusal report (`sala-wall-refused-*`) is no job run and is never counted. The Jobs page shows a failed run whose one retry is waiting (the marker says `retrying`) as "failed once, retrying" and not as a failed job.
- **The journal** of `sala-job-failed@UNIT.service` has one line for each decision: the retry is scheduled, there is none and why, or the failure was posted
  and what stackshot answered. What the retry did is in the journal of the transient unit that `systemd-run` made, and what the watch picked up is in
  `salamander-watch.log` (`job-retries:`).
- **Why not `Restart=`.** systemd's `Restart=` has no count of retries, and `StartLimitBurst=` counts timer starts and starts by hand too.
- **Fails soft.** All the `job alert` verbs end in exit 0 whatever happens (no client on the box, a client without the verb, a refusal, a timeout, an unwritable state folder): one line on stderr
  (the journal of the unit), never a failed job or a failed template unit. `ExecStopPost=` and the template's `ExecStart=` carry a `-` as well.
- **The contract** with stackshot is interface 36 of [stackshot-contracts.md](stackshot-contracts.md).
- **The names are in one place.** The client's two verbs are `CLIENT_VERBS` in `lib/jobalert.py`; a rename on stackshot's side is that one line. (`job-failed` and
  `job-ok` are stackshot's verbs; a client without them is one log line.)
- **What happens next.** stackshot keeps one open item per unit and host, moved by the project's builder, and the next success closes it. It may hold a first failure for a grace
  period before the item exists; the template unit's journal says which (`stackshot answered: …`, the item's id or "no item yet"). Interface 36 has the rule.

**Where the lines come from.** `sala job add` writes both lines into every new service file. `sala job set-alert NAME [--checkout DIR] [--quiet]` writes them into an existing job's
service file in git, as `set-project` does (a flow-pr repo needs the worktree as `--checkout`; a unit rendered from a template is refused: its template gets the lines), and prints what to
commit. Nothing is edited in place on a box by sala beyond that git file, and a unit file outside this repo is the owner repo's to change (below).

**Installing the template.** `install.sh` links it into the user unit folder (`~/.config/systemd/user/sala-job-failed@.service` -> this checkout's `systemd/`) and runs `systemctl --user daemon-reload`;
a link already in place is left alone and nothing is reloaded, and nothing is enabled, started or disabled. It also drops a link in the user unit folder (or a `*.target.wants/` beside it) whose target is in this checkout's `systemd/` and no longer exists (a retired job's unit file), with a plain `rm`, one line `dropped dangling link <path>` each, and reloads once; a regular file, a link elsewhere and a link to a file that exists stay. A system-scope job needs the same file in `/etc/systemd/system`, installed as root
(`sudo systemctl link <the checkout>/systemd/sala-job-failed@.service`). Until the template is there a job's `OnFailure=` starts nothing, and `sala job add` and `set-alert` say so.

**What to add to a job whose unit is not in this repo** (every registry job gets the two lines; the template above serves all of them):

| where | what to do |
|---|---|
| a job of a repo with flow main (the config repo's units) | `sala job set-alert NAME` for each job, then the commit steps it prints; `sala job list` names them |
| a job of a flow-pr repo (not this one: the `systemd/` and `contrib/briefing/systemd/` services that have a timer carry the two lines already) | `sala job set-alert NAME --checkout <worktree>` in a branch, then a pull request |
| a unit another repo renders from a template (stackshot's `units/*.in`) | add the same two lines to the template itself (a pull request on that repo); `set-alert` refuses it |
| a unit with no `X-Project=` | works: the project is posted as `-`; `sala job check` still reports the `no-project` gap |
