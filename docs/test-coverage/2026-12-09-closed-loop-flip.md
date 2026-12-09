### Closed-loop flip: `config.py`, `chatpage.py`, `app.py`, `outbox.py`, `readyauto.py`, `lib/hook.sh`, `static/app.js`, `static/waiting.js` (Wed Dec 9th 2026)

The chat strip is now always the computed panel (`stripsource.rows` over the transcript and `chat-rendered.log`), and the causal rule and the hold and press are always on. Everything that read or wrote the stored `sala motion` lines on the web side is gone. `sala motion` and `lib/motion*` are not touched.

**What moved**

1. `config.strip_source`, `strip_shadow`, `ready_auto`, `chat_causal` and `Settings.motion_dir` are gone, and so are their environment variables (`SALA_WEB_STRIP_SOURCE`, `SALA_WEB_STRIP_SHADOW`, `SALA_WEB_READY_AUTO`, `SALA_WEB_CHAT_CAUSAL`). Nothing is left to switch back to.
2. Deleted: `stripshadow.py`, `chatanswer.py` (the sweep of answered stored rows), `readyloop.py` (the stored-row delivery), `motion.py` (the web reader of the stored lines). `readyauto.py` keeps the answer gate and the urgent mark (`gate_open`, `urgent_mark`, `row_urgent`, `last_is_open`, `label_of`, `ask_by`) and no sender.
3. `chatpage.assemble` has one path. `held_by_ready`, `ready_hit`, `asks_of`, `answered`, `on_it`, `with_item`, `known_items`, `reply_pos` and the stored branch are gone; `waiting`, `cards` and the other-board reference stay.
4. `POST /api/outbox/<name>` refuses a body with a `reply` field (400). The outbox no longer settles a tap against a stored line. `tap_view` and `ready_tap_short` stay so a transcript that holds an old tap turn still draws the short bubble.
5. `lib/hook.sh` no longer reads open lines: the reply-class record is `pre-answer` when background work runs, else `answer`. Records of an older hook that hold `open_lines` still read; nothing uses the field.
6. The page: no tap on a ready row, no Cancel on a row, no reply reference over the composer; the "Reply ready" row is only the press of hold and press.

**Gaps left open**

- (a) The strip's (?) note (`chat.onit.note`) still describes the old tap on a ready row; its two languages and the tests that pin its words are a text change of their own.
- (b) The live perf check of the panel's read time against the previous default was not run.

**Tests**

| File | What it holds |
|---|---|
| `web/tests/test_chatpage.py`, `test_chat_causal.py`, `test_chat_press.py`, `test_answer_gate.py`, `test_strip_source.py` | the same behavior on the computed panel with no switch (the rule on, the gate, hold and press, the cap and the states) |
| `web/tests/test_chat_onit.py` | the row helpers; a row with a stored `ready` or `tapped` is just a working row; `tapReady` and `cancelTap` are gone from the page |
| `web/tests/test_chat_ready_tap_view.py`, `test_chat_thread_tap.py` | an old tap turn in a transcript, the search and the thread draws the short bubble; the file keeps the turn |
| `web/tests/test_replyclass.py`, `tests/replyclass.sh` | the hook's record without open lines; a record of an older hook still reads |
| `web/tests/test_urgent_marker_strip.py`, `test_item_ref.py`, `test_same_number_item_refs.py`, `test_yourmove_boards.py`, `test_boards_feed.py` | the urgent mark and the item reference on the computed rows |

Deleted with the code they covered: `test_strip_shadow.py`, `test_chat_answered.py`, `test_chat_answered_rendered.py`, `test_chat_ready_auto.py`, `test_chat_ready_hold.py`, `test_chat_ready_tap.py`, `test_chat_ready_tap_hidden.py`, `test_chat_reply_line.py`, `test_chat_motion_done.py`, `test_v3_strip_row_time_ui.py`, `test_chat_ready_row_tap_ui.py`, `test_chat_reply_ready_chat_view_ui.py`, `helpers_chat_ready_row_tap_ui.py`.

Browser tests after the flip: `web/tests/test_chat_onit_ui.py` and its helper `helpers_chat_onit_ui.py` now draw computed rows (`state`, `answer`, `reply_head`); the tap tests (a tap sends a turn, a refused turn, tap by key) are deleted with the tap, the state and button test is rewritten for the oldest answer-ready row, a press by click or key now checks the press route, and the unused `.tapped` and `.tap-cancel` rules are out of `style.css`.
