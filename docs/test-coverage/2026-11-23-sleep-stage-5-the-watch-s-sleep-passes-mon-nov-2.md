### Sleep stage 5: the watch's sleep passes (Mon Nov 23rd 2026)

New `tests/sleeptick.sh`; `tests/sleepshow.sh` follows the contract text (version 52, the changelog line for 51 and for 52, none later). Stage 5 adds `sleep_tick`,
which puts idle projects to sleep from the watch (see the next section), **off by default** (`SALA_IDLE_SLEEP=on|1|yes|true` turns it on; the live configs do not set it), and `wake_tick`,
which is always on and wakes a sleeper that has a stackshot message line waiting. Both run `sala sleep` / `sala wake` as the CLI, as the watch runs
`revive --only`, so the verbs' refusals and re-checks apply; `inbox_line_waiting` is the one predicate for a message line that `sleep_ready` and `wake_tick` share. A wake writes a wake stamp
(`$SALA_SLEEP_DIR.woke/<conversation uuid>`) that keeps the tick off the session for `SALA_SLEEP_AFTER`. `tests/sleeptick.sh` runs on a private tmux socket with the
compiled fake claude and an isolated, locked and removed HOME, with sleepers made by hand (`sala sleep NAME…`). Checked: `sala config` prints `SALA_IDLE_SLEEP` (`off`), `SALA_SLEEP_AFTER`, `SALA_SLEEP_QUIET` and `SALA_SLEEP_PER_TICK` and
the values set; `config.example` documents the idle knob; the wake tick with the idle tick off wakes the sleepers with a line in `hub/` or `msg/` (one with a held key too), each once on its own
conversation, not past `SALA_WAKE_PER_RUN` (the rest on the next run), not a sleeper with no line, not for a notice, not a session that is not asleep, one
`wake: woke NAME — inbox line waiting` line each, `watch --wake --dry-run` changes nothing, and the inbox files stay byte for byte as before; the routing fields are matched exactly (a line for `<name>-extra` and a text that only mentions the name or the conversation id wake and
refuse nothing, in `tests/sleeptick.sh` and `tests/sleeping.sh`; a line routed by name or by conversation id does); with a cap of one the wake preview skips a session in retry backoff and names the one the real run acts on, which the real run then does; and the wake skips, without a failure stamp,
a candidate whose pane-map row no longer holds its conversation id. Not checked: a real fleet's first run with the tick on (the dry run is how an owner looks first); the sleeper staying asleep across a
reboot is stage 1's (`tests/sleeping.sh`: no revive, restore or heal brings it back); stackshot writing the message line (its own side); a real claude's registry
row after a resume (the stamp makes the tick independent of it).
