### The shadow run of the new strip: `stripshadow.py`, `stripfacts.py` (Tue Dec 8th 2026)

Stage G4a-3b-ii of the strip rebuild. With the new switch off (the default) nothing runs and nothing he sees changes. With it on, one tick writes a log and nothing else.

**What moved**

1. `web/src/sala_web/stripshadow.py` (new). `strip_shadow_loop(st, settings, live_and_sleeping)` returns `(tick, loop)` as `readyloop.ready_loop` does. Every `TICK_S` (10 s) the tick, when `SALA_WEB_STRIP_SHADOW` is on, looks at the chat session only (the only session that has a strip), reads its facts with `stripfacts.read_facts`, projects them with `stripproject.project` and reads the stored lines the live strip shows (`motion.read_lines`). All of it runs in a worker thread, never on a request's path. `app.py` gets 7 lines: the import, the loop's creation, its start and its stop with the other loops.
2. `config.strip_shadow()`: off by default; `on`, `1`, `yes`, `true` turn it on; read on each tick. Documented in `config.example`, `docs/sala-guide.md` and `web/readme/270-run.md` (`web/README.md` is generated).
3. `strip-shadow.log` in sala's state folder, beside `chat-rendered.log`. One line per tick for a session whose lines changed since the last tick: `new` and `stored` rows (texts cut at 40 characters, at most 20 each), their counts, `compare` (`same`, `differs`, `inconclusive`), `differs`, `window_capped`, `oldest_covered`, `ms` (the read, projection and stored read of that session; not the file write). A tick that changed nothing writes nothing. A tick that fails writes one `{"error", "msg"}` line (once per kind and message until a tick succeeds), logs a warning and the loop goes on. Mode 600.
4. Size cap: at 1 MB (`LOG_CAP`) the file moves to `strip-shadow.log.1`, replacing the older copy, so the two files together hold at most about 2 MB.
5. `window_capped`: a session whose read stopped at the cap is logged with `window_capped: true` and `compare: inconclusive`, never `differs`.
6. G4a-1, the message id match (`stripfacts._walk`). Stackshot's message id and `reply_to` went live at 01:54 KST. The data is in the transcript: the sender's tool result says `message id m-xxxxxxxx` (the result's `tool_use_id` is the launch's id) and a peer line whose first line ends ` · re m-xxxxxxxx` is the reply. A message launch whose result named its ids ends, status done, when every one of them has such a reply (the time and turn of the last). Only the header line counts, so an id quoted in a message's body ends nothing; a line typed by him or by sala never does. The old sender-and-window pairing is stackshot's own and is not repeated here: a message with no id, or a reply with no `re`, still ends nothing.

**Which gap touches the shadow comparison.** Both known gaps leave a row open that is in fact answered: (a) a message sent to a project page key that the router then rules loses its `reply_to`, so the reply's header has no `re`; (b) the held lines a front agent reads carry no id. The chat session is a front agent, so (b) is the one that reaches it: a reply held for the chat session and read later makes no end, and its row stays open until it ages out (24 h). In the log that shows as `new` rows with no stored line (`differs`). It is not tested against a real held line: none exists in a transcript yet.

**Tests.** `test_strip_shadow.py` (12 tests): the switch's words and default; switch off, no read, no file, nothing changed in the tree; a line per changed session and none while nothing changes (three changes); no session, no transcript, no chat session; a sleeping session's stuck row; a capped window is `inconclusive` however far the sides are apart; the file cap and the mode; one error line for three equal failures and a loop that goes on to the good line; a failing session list; a log that cannot be written; nothing written but the log (the state folder holds the motion folder and the log); in the app, with the switch off no file, with it on a line, `GET /api/chat` equal before and after, nothing in the pane and the outbox. `test_strip_facts.py` (4 new): the id pair ends the launch; five ways with no end (no id in the result, no `re`, another id, the id only in the body, a held line with no id); a call that sent two messages ends when both are answered; a line he types never ends one.

**Perf** (on the remote test box, a synthetic 62.9 MB transcript of 42 479 lines, the chat session's, grown by one line a second while 150 sequential `GET /api/chat` ran, the app's own test client):

| tick | p50 | p95 | max |
|---|---|---|---|
| off | 2.2 ms | 163.1 ms | 187.5 ms |
| on, 10 s | 1.5 ms | 168.0 ms | 354.6 ms |
| off again | 1.8 ms | 165.6 ms | 187.0 ms |
| on, 0.5 s (a stress, 20 times the real rate) | 3.9 ms | 168.1 ms | 240.1 ms |

The p95 is the read `GET /api/chat` itself does when the transcript has grown (one call in about twenty here), the same with the tick off; the tick moves it by 2 to 5 ms, inside the spread of the two off runs (163 and 166). One call in the on-10 s run took 355 ms against a 188 ms maximum with it off: a single sample, not repeated in the 0.5 s run. The tick wrote 2 lines in the whole run: the rows did not change while the transcript grew. An unchanged poll costs a stat in the tick (the facts cache) and nothing on the request. The probe test was not committed.

**Replay.** `strip_replay.py` on the 60 MB tail of a real background-role transcript (no chat messages in it, so no row at any of the five moments): cold read 235 ms, warm 0.1 ms, `window_capped` true from Dec 7th 12:55 KST. It has 25 message launches and no end by id yet: no reply with a `re` header exists in any transcript on this machine so far (the ids began at 01:54 KST and the replies that use `reply_to` are few). The id match is proven on made-up transcripts only. The replay fixture (`test_strip_replay.py`) is unchanged and passes.

**Not covered**
- Sessions other than the chat session: they have no strip, so the tick looks at none.
- The stored side is `motion.read_lines` without the sweep that `GET /api/chat` applies (the sweep deletes answered lines from the file, a write the shadow stays out of), so a line the sweep would drop counts as stored until the sweep runs in a request. `compare` is by count of live rows (new rows that are not `closed` against stored lines), a coarse test: the rows' texts are logged for a reader to compare.
- A real run on the live web process with the switch on: that is the next step, after merge.
- The session fact is `alive`, `asleep` or `dead` from the session list; the G1 record's `background` flag is not passed (the `cross` mark stays empty).
