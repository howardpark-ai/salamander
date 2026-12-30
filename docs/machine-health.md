# Machine health: CPU and memory, the last 24 hours

The Machines tab (`/machines`, admin only) draws, per machine, CPU and memory use, the time work had to wait, each peak with its time,
and whether the machine was overloaded. `lib/machinehealth.py` holds the collector, the file format and the rule.

## The overload rule

Overloaded = over a 5-minute reading, at least one task waited for a CPU 50% of the time or more (PSI cpu `some`), or every non-idle
task was stalled on memory at once 10% of the time or more (PSI memory `full`). High use alone never counts.

`some` and `full` are defined by the Linux kernel's [PSI documentation](https://docs.kernel.org/accounting/psi.html) (J. Weiner, April
2018). The 50% and 10% limits are sala's own choice.

## Collecting

`lib/machinehealth.py sample` reads every machine the tab lists: this box's `/proc` directly, the others over ssh (`BatchMode`, the
`Host` alias of the fleet's ssh file). Nothing is installed on them and no page view runs ssh. Where the ssh login is a Windows one,
the reading is taken inside a WSL distribution that is already running (`wsl.exe`). A stopped WSL is not started: that machine shows a gap.

Each login is a logon on the other machine. One reading uses one ssh connection for all its commands, and a Windows login that gives no
reading (WSL stopped) is left alone for 30 minutes, so its graph can start up to 30 minutes after WSL does. Neither rule knows when a
machine booted or whether anyone has signed in: the first reading after a restart can still come before sign-in.

Register it once, on the box that runs sala, after the change is deployed. salamander takes unit files by branch and pull request,
so `--checkout` is a fresh worktree of the deployed main:

```bash
sala job add machine-health --class server --repo salamander --script ~/salamander/lib/machinehealth.py --args sample --schedule '*:0/5' \
  --description "Reads each machine's CPU and memory for the Machines tab" --lane none --project sala/salamander --runs-with sessions \
  --checkout <worktree>
```

The command writes `systemd/machine-health.service` and `.timer` into the worktree, links them and starts the timer. Run
`bash tests/suitemap.sh --measure units` there, commit the files, open the pull request, and after its release run
`sala job relink machine-health` so the links point at the production checkout ([units.md](units.md)).

`lib/machinehealth.py sample --dry-run` says whom it would ask. History starts with the first run; a machine that was asleep or not
reached shows a gap. On a Windows machine reached through WSL the figures are the WSL side's, and the page says so.

Files are kept in `SALA_MACHINE_HEALTH_DIR` (default `$XDG_STATE_HOME/machine-health`), 48 hours deep. The web app reads the same
folder (`SALA_WEB_MACHINE_HEALTH_DIR` overrides).

A renamed machine keeps its graph: each reading carries a digest of the install's `/etc/machine-id`, and a machine with no file under its
new name takes over the file that carries the same digest under a name no longer listed.
The Machines page also makes names whose files carry one digest one card, and counts a reading no older than two periods as online where no running puller says otherwise.
