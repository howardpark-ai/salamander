### A background agent that has rested 12 hours falls asleep by itself (Thu Dec 10th 2026)

A background ("back") agent of a project that has rested `SALA_AGENT_SLEEP_AFTER` seconds (43200, 12 h) is put to sleep by the watch, one agent at a time: its claude ends, so its RAM and CPU are freed, its tmux session and pane-map row stay, and the conversation is kept on disk. A message for it wakes it into the same conversation through the existing wake pass (`wake_tick`, always on). While it is on, the whole-project tick (`sleep_tick`, `SALA_IDLE_SLEEP`) does nothing (one watch-log line per run) and the reports list no project, so no agent is listed twice; with it off that tick is unchanged and stays off by default. The new pass is **off by default** (`SALA_AGENT_SLEEP=on` turns it on).

**What moved**

1. `lib/wrapup.sh`: *THE SLEEP OF IDLE BACK AGENTS*: `agent_check` (the order of refusals: asleep, pinned project, front agent, woken lately, `sleep_ready` with the 12 h settle time, open board item), `agent_eval_all`, `agent_report`, `agent_sleep_locked`, `agent_sleep_tick`. `sleep_ready` takes the settle time from `SLEEP_SETTLE_SECONDS` when it is set, and `sleep_report` now ends with the per-agent lines.
2. `lib/watch.sh`: the pass runs after `wake_tick`; `watch --sleep` runs both ticks, and its dry run lists both.
3. `lib/common.sh`, `config.example`: five settings (`SALA_AGENT_SLEEP`, `_AFTER`, `_PER_TICK`, `_QUIET`, `_RETRY`), printed by `sala config`.
4. `lib/sleep.sh`: the help text and header; `--candidates` prints one line per back agent.
5. `docs/subcommands/290-sleep.md`, `430-watch.md`, `670-config.md`: the rule, the order of refusals, the wake path, the rollout.

**Tests**

`tests/agentsleep.sh` (private tmux server, the compiled fake claude, three projects, one of them pinned; a stub of the open-items answer; every setting is set in the suite and the idle ages are hours apart from the settle times):
- `sala config` prints the five settings with their defaults, `config.example` documents them, and with the default 12 h an agent idle for 2.5 h is not rested.
- The report (`sala sleep --candidates`, `watch --sleep --dry-run`): one line per back agent and none for a front agent; sleeping, awake, pinned, open-item, with the idle time and the first reason; one candidate marked for the next run and the rest waiting for the per-run cap; nothing changes.
- Off: a full tick and `watch --sleep` sleep nobody.
- On: the longest-idle candidate falls asleep per run (marker, claude ended, session and pane-map row kept, one watch-log line with the reason, one `sleep.log` line); a front agent, an agent of a pinned project, an agent that moves an open board item, one with a message waiting and one that has not rested all stay awake.
- Wake: a message line for a slept agent wakes it through `watch --wake` into the same conversation (same id, started once more, marker gone, line still in the inbox, one wake log line); an agent just woken is left alone for `SALA_AGENT_SLEEP_QUIET` and is a candidate again once its wake stamp is gone.
- Retry: a failed sleep (a stub of the verb) is logged with its reason, kept as a failure time, shown as skipped in the report, and the next candidate is tried instead.
- Cap: `SALA_AGENT_SLEEP_PER_TICK=0` sleeps nobody, `2` sleeps the two longest idle.
- A stackshot that cannot be asked about open items keeps the agent awake; junk in a setting reads as its default; the whole-project tick's report still prints and is still off.

**Not covered.** A real claude's `/exit` and a real resume (the fake claude stands in; `tests/sleeping.sh` and `tests/sleepverbs.sh` cover the verb's own end and wake), the real stackshot answer for open items and for the inbox, and the real idle clock over 12 hours (the suite uses a one-hour settle time and idle ages of minutes and hours).
