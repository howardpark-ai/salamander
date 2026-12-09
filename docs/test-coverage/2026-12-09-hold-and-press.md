### Hold and press: `chatcausal.py`, `routes_chat.py`, `chatthread.py`, `chatpage.py`, `config.py`, `static/app.js`, `static/style.css` (Wed Dec 9th 2026)

Computed panel only (`SALA_WEB_STRIP_SOURCE=facts`; the default `stored` is unchanged and shows what it showed). The press adds no turn to the session.

**What moved**

1. `chatcausal.groups_from` returns the held groups (one turn's held replies each, in file order) with the drawn set; a group with a pressed uuid draws whatever the gate says. `held()`, `press()`, `pressed()` and the press log (`chat-pressed.log`, mode 600, 64 KB cap, newest half kept, written under a lock) are new. The memo key holds the log's stamp, so a press shows on the next read.
2. `POST /api/chat/press {uuid}`: 403 cross-origin, 415 not JSON, 413 over 4 KB, 400 bad body or id, 404 no chat session or a reply that is not held, 409 a reply that is not the oldest held (names the oldest), 429 over 60 a minute, 200 `{ok}` (a second press of the same reply is 200 with `again`). It reads the transcript and the logs, never the process.
3. The strip row `answer-ready` carries `answer` (the held reply's uuid). The page shows "Reply ready" with the first words as text and makes only the oldest such line a button; a press posts to `api/chat/press` and reads the thread and the strip again.
4. A press is not a delivery. The line ends only when `chat-rendered.log` names the reply.

**Gaps B left open**

- (a) A dead or asleep session: the held reply stays pressable (the press needs no process) and the line stays `answer-ready`, not "Stuck"; an unpressed line stays and carries `due_handoff` at 24 hours (the hand-off itself is the next step).
- (b) `reply_head` is set with `textContent` (`el(..., { text })`); a head with tags makes no element (browser test).
- (c) `stripproject._free` ignores `readyauto.label_of`: `label_of` returns None for every turn and the facts hold no turn object, so the strip and the chat cannot disagree today. Not changed; a test pins both gates on the same cases and fails when a label is set, so the one who sets it must make the strip read it.
- (d) `config.chat_causal()` is true whenever the panel is computed, so a `deliver-now` row's reply is drawn by the rule with `SALA_WEB_CHAT_CAUSAL` unset. With the stored panel the setting is read as before.

**Tests**

| File | What it holds |
|---|---|
| `web/tests/test_chat_press.py` | the panel turns the rule on (and the stored one does not); held reply kept out and named; press draws at the bottom with the transcript byte-for-byte unchanged; press is not delivery; unpressed line stays and gets `due_handoff`; oldest first; dead and asleep session; press log (restart, mode, cap, damaged line); gate parity; the route (oldest only, no outbox, repeat, not held, refusals, rate cap) |
| `web/tests/test_chat_press_ui.py` | Chromium: only the oldest line is a button, the words are text, a press posts the uuid and no outbox turn, a refused press says so |
| `web/tests/test_strip_states.py` | the row shape carries `answer`; the page maps `answer-ready` to the held look |

Mutation: removing the pressed-group clause in `groups_from` fails 4 tests of `test_chat_press.py` (press draws, oldest first, dead session, route).
