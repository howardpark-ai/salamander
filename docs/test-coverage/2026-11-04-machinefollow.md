### `tests/machinefollow.sh`: new, 58 (machine-follow, Wed Nov 4th 2026)

What it is: machine-follow (`lib/machine-follow.py`, the four units `systemd/machine-follow.{path,timer,service}` and `machine-follow@.service`, *machine-follow* in `docs/units.md`) is the
dispatcher that keeps the machines it drives level with the machine it runs on: the stackshot and salamander commits, the Claude CLI, an installed knowledge-base build. Its test
is in the scenario style this repository uses for a lib script (`tests/machinefollow_scenario.py`, plain asserts, a locked scratch folder
removed in `finally`). Kept because a wrong answer here costs the owner a machine that is not brought level when something it follows changed, or one brought level every 10 minutes
(an ssh each time), a slow machine holding up a quick one, a state file that claims a follow that did not happen (the machine then looks current in the Machines tab and is not
followed again), or a failing step read as a skip.

Checked, under made-up machine names: the data file (the shape, nine kinds of wrong entry each named in one line with exit 2 and nothing written, a `before_command` that is not a
list of strings, the setting that finds the file in its three forms and its order, a missing file one line and exit 2); the units against the script and the data (the four paths the
path unit watches, the timer, the `ExecStart` lines, no `[Install]` on the template, `TimeoutStartSec=3h` above the largest step plus the settle wait); the first run (every
machine in file order, each with its own limit, the state in the `SALA_TZ` zone); nothing changed runs nothing; each followed thing (stackshot, salamander, claude-cli, a knowledge-base build) making only the
machines that follow it due; the catch-up; `--host`, `--force`, `--dry-run` (nothing started, run, probed or written) and the wrong host (64); one machine's lock; the dispatcher
starting only due instances and running no step, probe or wait, and leaving an active instance alone and a machine held back by its retry; the real `systemctl --user is-active` and
`start --no-block` calls against a stub; the settle rule (60 s still, ten minutes at most, per knowledge-base follower only, the line naming the host it runs on); 75 as a skip, an
unreachable machine as a skip, any other code as a failure of its own instance only; the state file and the attempt file (success writes one, a skip or failure keeps the old
one; `retry_minutes`); both steps of one entry always running, the worse result, the first capped at 20 minutes and by the entry's limit; the real runner (`~/`, a kill at the limit
with its whole group, exit codes, 127) and `main` with it; the real fingerprints against throwaway git repositories and files; the real script as a command with an isolated HOME
(the data file found by the config line, a missing one, the wrong host, a dry run writing nothing).

Not checked: a real ssh probe or step, a real systemd run (the units are read as text and `systemd-analyze` is not run), the real machines, the real data file (it is the
owner's, outside this repository, so the largest `timeout_minutes` against the template's `TimeoutStartSec` is checked here against a made-up 150 minutes only), the step scripts
(they live beside the data file), and the web UI's reading of the records.
