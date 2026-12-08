### The cost of the causal visibility rule: `chatcausal.py` (Tue Dec 8th 2026)

Stage G4b-2b. It changes no result, only what a changed transcript costs with `SALA_WEB_CHAT_CAUSAL=on`. The switch-off path is not touched (`draw` still returns at once; `chatturns.build_turns` is the same loop, now written as `TurnBuilder`).

**Finding.** With the switch on, each changed poll of GET /api/chat re-read the transcript window and re-ran the projection over it: about 9.8x the switch-off p95 (bar: at most 2x). Unchanged polls were fine.

**Where the time went** (profile of one changed poll, 1,650 lines, 79 gate checks of digesting replies): 87 percent in `class_at`, which ran `stripproject.project` over every fact once per digesting reply (a pass that builds a row and its text for each message); the rest was the second read of the window (`_turns`: parse and `build_turns`) beside the strip's own incremental walk.

**What changed** (PR 640's machinery, reused):
- `stripproject.open_at(facts)`: whether `project(facts, now)` has a row in state OPEN, as a bisection on intervals. A row is open on one interval of `now` (his message known, its first work launched, none of its work ended, younger than `KEEP_OPEN`, some text to show), so the intervals are found in one pass over the facts and a query is O(log n). It is exact, not an estimate: the age edge is the float subtraction's own threshold (`_aging`), and a fact with no usable time raises, whereupon `chatcausal._class_fn` asks the projection (`class_at`) as before.
- `chatturns.TurnBuilder`: `build_turns` as an object that can be fed in parts. `build_turns` is `TurnBuilder` fed once.
- `stripfacts._Walk(turns=True)` (asked by `read_facts(..., turns=True)`, only `chatcausal` asks): the walk feeds the same parsed lines to a `TurnBuilder`, so the lines appended to the transcript are parsed once and serve the facts and the turns. `read_facts` returns `turns`, `turn_floor` (the least start of a turn) and `turn_size`; `turns` is None when the read did not start at the file's start.
- `chatcausal.compute` takes the facts and the kept turns from that one cached walk (its own cache dict, `_FACTS`). It reads the window again (`_turns`, as before) only when the kept turns are not the ones that read would give.

**When the kept turns are the old read's turns (identical by construction).** `_turns` reads windows of 2 MiB, 8 MiB, 24 MiB from the file's end until the first turn in the window starts a day back, the window holds the file, or the cap. The kept turns are those of the whole file, so they equal the old read exactly when the old read is the whole file: the file is no longer than the first window (`WINDOW_FIRST`), or it is no longer than the cap and no turn in it starts at or before `now - 1 day` (then no window stops early, and the loop reaches the whole file). Any other file (longer than 2 MiB with a turn older than a day, or longer than 24 MiB) is read as before: turns from the window at its end, so it costs what it cost (the projection saving still applies). The facts are the same call as before (`read_facts(path, [], now, now - DAY, cache)`, its own incremental walk), so they are as before in every case.

**State limits.** `_FACTS` keeps the walks of at most `TRANSCRIPTS` (2) transcripts (`_trim`); a walk keeps its facts and, when its read started at the file's start, its turns: the user and assistant texts of the file, at most the cap (24 MiB) of text. A transcript that grew by more than `stripfacts.INC_MAX` (1 MiB) since its last whole read, or that was rewritten, is read whole again. The set memo is unchanged (`MEMO_ENTRIES`, 16 sets of uuids).

**Proven** (`web/tests/test_chat_causal.py`, `web/tests/chat_causal_synth.py`; made-up data only):
- 20 growing transcripts (10 seeds, with and without a clock that steps back), 16 polls each, 1 to 12 lines appended per poll, the last line sometimes half written: the draw set is equal to the old logic's (`ref_draws`, the old code kept in the test, with its own incremental facts cache) at every poll; the table is not vacuous (replies are drawn). A 1,650-line, 450 KB transcript over 30 polls: equal at each.
- With the windows made small: a file past the first window whose turns are all newer than a day takes the kept turns (no window read, asserted); one with an older turn is read as before; both equal the old set.
- A changed poll parses only the appended lines (the count of parsed lines equals the appended lines) and reads no window.
- `open_at` against `project` on 300 random fact sets (duplicate ids, items, sala messages, waiting ends, ends before their launch, dead and asleep sessions, ages at the `KEEP_OPEN` edge with `nextafter` neighbors): equal at each probe. Mutating the interval edge makes 39 of them fail.
- `TurnBuilder` fed in random parts equals `build_turns` fed whole (strict and not); the bounded state; the facts read gives turns only for a read from the start. The existing tests of the 25 related files are unchanged and pass (one test, the unreadable class, now replaces `_class_fn` where it replaced `class_at`: the class is read through it).

**Measured** (one Linux test box; `GET /api/chat`'s `chatpage.assemble`, `SALA_WEB_STRIP_SOURCE=facts`; a made-up transcript of 1,650 lines, 450 KB, growing by 120 lines in 60 polls of 2 lines, four rounds from a fresh file = 240 changed polls per run, each run twice; times in ms; a timing script kept out of the repo):

| code | switch | changed p50 | changed p95 | unchanged p95 |
|---|---|---|---|---|
| before | off | 9.5 / 9.3 | 15.4 / 15.2 | 0.06 / 0.08 |
| before | on | 123.2 / 122.0 | 142.8 / 140.3 | 0.10 / 0.06 |
| after | off | 9.4 / 9.3 | 15.4 / 15.1 | 0.09 / 0.09 |
| after | on | 11.6 / 11.3 | 19.2 / 17.4 | 0.07 / 0.06 |

Before: 9.3x and 9.2x the off p95. After: 1.25x and 1.15x (bar 2x met). These absolute times are lower than the finding's (230 ms against 25 ms, on another transcript and run): the ratio is what carries over. The made-up transcript has about 80 replies that need a class in 1,650 lines; one with more of them cost more before and costs about the same now (a class is a bisection).

**Not proven, stated limits.**
- A transcript longer than 2 MiB with a turn older than a day (a long-lived session) still reads its window per change; only the projection saving applies there. Not measured at that size.
- Browser tests were not run (CI only); no page code changed.
- The switch-off cost is not changed and was not re-measured beyond the table above (same code path).
- Cold start (the first poll of a transcript, or a rewritten one) costs one whole read, as before.
- No real chat was read; the 4 timing runs are made-up data.
