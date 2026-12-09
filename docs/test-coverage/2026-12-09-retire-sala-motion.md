### Retire the `sala motion` verbs: `bin/salamander`, `lib/watch.sh`, `tests/laterlist.sh` (Wed Dec 9th 2026)

Nothing reads stored motion lines any more (the chat strip's "On it" rows are computed on each read), so the verbs that wrote them are gone.

**What was removed**

1. `sala motion` (add, ready, done, drop, clear, list, notify) from the dispatch in `bin/salamander`, with `lib/motion.sh`, `lib/motion.py`, the help text, the `motion` help screen (`tests/help-snapshots/motion.txt`) and the `motion` probe in `tests/help-snapshot.sh`. The help snapshots were regenerated.
2. In `lib/watch.sh`: `motion_tick`, its call in the tick, the `--motion` flag (`MOTION_ONLY`), the `motion_notify_at` state key and the header lines. `config.example` lost the six `SALA_MOTION_*` knobs.
3. The docs parts `docs/subcommands/630-motion-add.md` and `635-motion-ready.md` (so `docs/subcommands.md`, regenerated), the "Telling one session its On it item is closed" section of `docs/notices-and-hooks.md`, the motion row of `docs/sala-guide-for-ai.md`, and the sentences about done motion lines in the `SALA_CHAT_SESSION` rows of both guides.
4. `tests/motion.sh` and its `tests/suites.map` and `tests/timings.json` entries.

**What stays**

The `motion` key of `GET /api/chat` (the panel's computed rows) and everything the computed panel needs. A `motion/*.json` file left in a user's state folder by an older sala is read by nothing and never deleted.

**Tests**

| File | What it holds |
|---|---|
| `tests/laterlist.sh` | `sala motion list` answers as any unknown subcommand (exit 2, the one line `salamander: unknown subcommand 'motion'`, no traceback); `sala watch` runs with an old `motion/*.json` file in the state folder, writes no motion log line or state key, posts nothing and leaves the file as it was |
| `tests/help-snapshot.sh`, `tests/help-gates.sh` | the help no longer names the verbs or `watch --motion` |
| `tests/suitemap.sh --check` | the map names no deleted file |
