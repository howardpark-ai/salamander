# `sala reboot` — the participant contract (v1)

`sala reboot` takes a box down cleanly and brings it back in order. sala drives the sequence; every service that holds state or
delivers into sessions takes part through **one executable per service** (a *hook*) that implements five verbs.
sala knows nothing else about the service: no unit names, no paths, no queues.

## Registration

In sala's config, in **stop order** (the boot side runs them in reverse, i.e. start order):

```
SALA_REBOOT_HOOKS="queue=/path/to/queue-hook stackshot=/path/to/stackshot-hook store=/path/to/store-hook"
```

`name=path`, space-separated. A hook must be runnable by the sala user without a prompt (use `sudo -n` inside it for
system units, and say so in its header).

## Verbs

Every verb: exit **0** = done and verified, anything else = failed. The **last line of stdout** is a one-line human
summary, which sala puts into its report verbatim, so make it say what happened in plain words (≤ 120 chars). Put details
in your own log. A verb must finish within its time budget; sala kills it after the budget and treats that as a failure.

| Verb | Budget | Must do | Exit 0 means |
|---|---|---|---|
| `pause --at <ISO-8601 UTC>` | 30 s | Switch inbound delivery to **queue-only**: keep receiving and recording, deliver nothing into sessions. Persist the paused state and `--at` so it **survives a restart and a reboot** (the service must come back up still paused). Idempotent. | paused, persisted |
| `flush-stop` | 300 s | Commit/persist everything pending (queues, cursors, pending writes pushed), then stop the service cleanly. | the service is stopped **and** nothing is left unflushed |
| `start` | 120 s | Start the service (used by `--dry-run` and by a halted run's rollback; at a real boot, systemd starts it). It must come up **paused** if it was paused. | running and healthy |
| `status` | 15 s | Report state. **Exit 0** = running and healthy, **exit 3** = stopped, anything else = broken. The summary line says `paused since <ISO>` when paused. | — |
| `resume --since <ISO-8601 UTC> --sessions <file>` | 600 s | Leave queue-only mode. Deliver what was queued, **oldest first, only to the sessions listed** in `<file>` (one Claude transcript uuid per line — the panes sala verified as resumed and bridged; anything for a session not in the list stays queued and is reported). Then catch up from `--since` (for a delivery service: re-read its sources and deliver new items as ordinary notices marked as catch-up). Clear the persisted pause. Idempotent. | unpaused; summary says queued / delivered / held / catch-up counts |

Services with nothing to pause (a plain data store) implement `pause` and `resume` as no-ops that exit 0 with a one-line summary.

**Inbox hold files and `resume`.** stackshot's `resume` holds back the sessions it did not verify in two files of its own in
the inbox hold folder, `held-resume-msg.txt` and `held-resume-hub.txt`, rewritten whole at each resume (a held key of a retired
session is dropped when it writes). It never touches `held-msg.txt` and `held-hub.txt`, which are sala's hold files for a pane
that is relaunching (`docs/stackshot-contracts.md`, interface 3); stackshot reads the union of the two files per source, a missing
file counting as empty. sala never reads, writes or frees `held-resume-*`: a key held there has no expiry on sala's side and
leaves only when stackshot's next resume writes the file.

## What sala does with them

`sala reboot --dry-run` (the acceptance test) and `sala reboot --go` (the real one, only on the owner's word; a session queues it with `sala op reboot --from NAME --words "…"`), from the
pane you run it in:

1. **Pause:** records `T` = now (UTC); runs `pause --at T` on every hook. Any failure → resume all, stop.
2. **Drain:** waits until every pane except the one running the command is idle (busy ones are held; a pane still busy after the budget
   halts the run), drains feedback drafts, takes a resurrect snapshot, and records every pane's conversation uuid and
   claude.ai id.
3. **Flush and stop, in order:** `flush-stop`, then `status` must exit 3, per hook in `SALA_REBOOT_HOOKS` order; a final
   heartbeat. Any failure → **halt: no reboot**, `start` + `resume` the ones already stopped, report.
4. **Dry run:** `start` every hook in reverse order (each `status` must exit 0), then `resume --since T --sessions <live>`.
   **Real run:** writes the reboot marker (`T`, the pane snapshot, the planned checks) and issues the reboot as the
   running session's last act. Where the machine holds a root unit `hp-reboot.service` (`hp-poweroff.service` for a
   power-off) that the sala user may start, sala starts it and needs no sudo; a unit that runs and fails halts the run.
   Without the unit, or where the start is not allowed, it is `sudo -n systemctl reboot`, then `sudo -n shutdown -r now`.
   The start waits for the unit, which may wait for a running package upgrade. If the wait is lost (Ctrl-C, a closed
   terminal) while the unit's job stands, the reboot is still queued: the marker and the freeze stay, the services stay
   stopped, and `sala watch` clears the marker and says so if the unit ends with the machine still up. The same holds when
   systemd cannot be asked about the unit, and the report then says the reboot may still be queued. Further interrupts are
   ignored until the marker records the unit. A queued `sala op reboot` or `sala op poweroff` is not reported as done: it
   stays running until the machine goes down, and ends stuck if the marker is cleared with the machine still up.

**At boot** (the marker is present): `sala watch` launches the boot half as its own systemd unit. It waits for revive,
recreates every session of the frozen pane-map roster that did not come back (see *The pane map during a reboot*),
checks each pane's claude.ai id against the snapshot (re-bridging with `/remote-control` where needed) and writes the
verified session list. Then it polls every hook's `status` together and runs `resume --since T --sessions <file>` on each
one **the moment it exits 0**, so a slow hook holds nobody else. A hook still stopped (exit 3) at 300 s gets one `start`.
A hook not up by 300 s is reported to Slack at once, as **still coming up** (any exit but 0 and 3) or **down**
(exit 3 and the start failed), and stays on watch for up to 30 min after boot: if it comes up, sala resumes it and says so
in Slack; if not, it says it gave up and retires the marker (renamed to `<marker>.done-<time>`, so a saved note is not
held back by `note --deliver`), and `sala reboot --resume` still finishes the run: it starts and resumes the hook once it is up. The summary
lines go into the one post-boot report, a Slack post, which is sent once every hook is resumed or reported.
So a hook's `status` should exit 3 only when the service is really stopped, not while it is starting.

**What `sala reboot --status` says of the last run:** after the hooks' lines it prints
`last run: <mode> · paused at <T> · step <step>`. The shutdown half moves the step through `pause`, `drain`, `flush` and
`rebooting` (`--resume` writes `resumed`); the boot half ends it. A finished boot half (the marker retired) records
`booted` with its finish time, shown as `step booted (finished <ISO>)`; a boot half that gave up on a hook (the marker
retired the same way) records `boot-waiting`, so the run reads as unfinished for a real reason and not as a stale `rebooting`. A state
written before the boot half recorded `booted_at` prints the plain line, with no finish time. A state whose step is one of
`pause`, `drain`, `flush`, `dry-resume` or `rebooting`, with **no marker** and a state file last written before this boot, is a
run that nothing finished (a boot half that never ran, a state file carried over from another host), so the
line ends ` (an older run that did not finish; no reboot is waiting)`. A marker present (the boot half still to come), a state
written since this boot (a run going now) and the finished steps (`booted`, `boot-waiting`, `halted`, `done`, `resumed`) print
as before. The state file is only read: `--status` never rewrites or removes it.

## The pane map during a reboot

sala's record of which conversation lives in which tmux session is the pane map (`~/.local/state/salamander/pane-map.tsv`:
tmux session, uuid, name, cwd), a ledger only honored paths change — see the design note in [design-notes.md](design-notes.md). For a reboot it is also the
**roster**: at the pause step `sala reboot` freezes it (a copy of its rows next to it, with the owner pid, boot id,
reason and time). While the freeze stands no `spawn`, `rename`, `retire`, `unpark` or `adopt` goes through (each refuses
up front and says so), and a conversation switch observed in a live pane is deferred and applied when the freeze is
lifted. A dry run lifts it at its end, a halted run in its rollback, and a real reboot in the boot half; a freeze whose
owner is gone (a run that died) is cleared by `sala watch` within minutes, with a report. A `sala reboot` started while
the map is already frozen (a recycle still running) refuses before anything is paused.

**At boot**, once revive has finished (its boot record), the boot half holds the frozen roster against tmux: every
session of it that resurrect and revive did not bring back is recreated — the tmux session detached at a shell in the
row's cwd (a back agent's: `SALA_BACK_CWD`, when that names a directory), then `revive --only NAME`, which resumes
the row's conversation by uuid under the usual dedupe guard — and
one post says "Reboot: N sessions recreated" (🚨 for any that could not be). Then the freeze is lifted, the pane check
against the snapshot runs over the full set, and the hooks are resumed as below. `sala reboot --resume`, standing in
for a boot half that never ran, does the same comparison first. After a boot that was not a clean `sala reboot` there
is no roster; the post-boot report names the rows with no tmux session, and `sala restore --missing` brings them back.

## Power-off

`sala reboot --go --poweroff` is the same protocol with a different last act. Steps 1 to 4 are unchanged (pause inbound, drain every pane,
flush-stop each hook in order, final heartbeat); then sala writes the marker, with one more line, `mode=poweroff`, runs `sync`, and
powers the box off (`systemctl poweroff`, then `shutdown -P now`) instead of rebooting it. A refused command halts the run exactly as a refused
reboot does: the marker is removed and everything stopped is started and resumed again. `--dry-run --poweroff` is the same dry run, reported as a
power-off dry run. A session queues it with `sala op poweroff` (the owner's words, one at a time across `reboot` and `poweroff`).

Nothing boots the box: it stays off until someone powers it on, which may be hours or days later. The boot half is the one above, found by the
same marker (its boot id differs from this boot's): revive, the roster comparison, the pane check, and every hook resumed with
`--since <paused_at>`, so a gap of any length is the hook's to span. Its report and posts say power-off and powered back on where a reboot's
say reboot. **A hook needs no change**: it sees the same verbs in the same order, and nothing in them says whether the box goes down to come back
in a minute or in a week. `sala reboot --status` shows the mode in its `last run:` line (`--go --poweroff`).

## Session notes (for sessions, not services)

A session whose work continues after the reboot leaves itself a note before the drain: `sala note "<what I do next>"`
from its own pane. Notes are
not reboot-specific: one comes back after its session's next relaunch of any kind (see `lib/note.sh`). During a clean
reboot, watch holds off and the boot half delivers the due notes once the hooks are resumed or reported, and posts to Slack
about any whose session is not back. The shutdown report names the sessions with notes; a dry run changes nothing.
