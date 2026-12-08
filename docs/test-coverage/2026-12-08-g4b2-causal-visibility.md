### The causal visibility rule of the chat: `chatcausal.py`, `SALA_WEB_CHAT_CAUSAL` (Tue Dec 8th 2026)

Stage G4b-2 of the strip rebuild. It changes what the owner sees, behind one switch, off by default: `SALA_WEB_CHAT_CAUSAL` (read with `config.sala_setting`; only the value `on` turns it on). Rollback is the switch alone.

**The rule.** A reply draws in the chat when the owner started the turn, or it is a scheduled turn's, or (new) it digests an open row's notice. The digesting turn is `stripproject.digests`: the turn the latest end of a strip row's work landed in, once every work of the row has ended (a background task's notice, or a peer's reply that names the message id). Its replies written at or after that end draw, once and in their place. `[for <owner>]` stays the optional urgent mark: a marked reply draws at once, whatever the gate says. Everything else stays hidden and counted as a kept line, as before.

**The gate (decision kept).** A digesting reply keeps the existing gate rule (`readyauto.last_is_open`): it draws at once only while the chat's last message is the owner's, a pre-answer, of unknown class, or there is none. When the last message is an answer, the reply is held. It loses only the tap: the strip shows it as an `arrived` row (a computed row has no tap), and it draws, in its place in the file, when the owner's next message opens the gate. G2's gate code (`gate_open`, `last_is_open`, `row_urgent`, the marker, `pick`) is kept; `last_is_open` takes an optional class function.

**The class.** From the strip's projection (`chatcausal.class_at`): a reply written while some row has no end yet (state open) is a "pre-answer", any other an "answer". The Stop hook's record (`lib/hook.sh`, `replyclass.py`, and the class check that reads it) is still written and its `background` field is kept; this rule does not read it, and `hook.sh` is not touched. A class that cannot be read leaves the gate open.

**Arrived rows, settled.** An arrived row is a computed row whose notice has landed but whose answering reply is not yet drawn. With the switch on the digesting reply draws once and the row closes (when the screen has drawn it, `chat-rendered.log`). A notice that lands in another turn makes no row (an end with no launched work, an end before the row's other work has ended, a peer line that answers nothing) and its reply is hidden as before. The set of digesting turns does not depend on what is drawn or on the row's age, so a reply does not vanish when its row closes.

**What changed.** `config.chat_causal`; `stripproject.digests` (pure); `chatcausal.py` (new: `draw`, `draws_from`, `class_at`); the optional `draw` argument (default empty) of `chatturns.last_message` and `kept_today`, `chatkeep.Keeper`, `chatthread.Selector` and its readers, `chatunread`; `readyauto.last_is_open(cls=)`; `chatthread.answer`, `unread.py` and `chatpage.assemble` call `chatcausal.draw`, which returns an empty set at once with the switch off. Docs: `config.example`, `docs/sala-guide.md`, `web/readme/180-the-chat-session.md`, `web/readme/270-run.md` (`web/README.md` is generated and not edited).

**Proven** (`web/tests/test_chat_causal.py`; 37 tests, all pass, with the 1 088 tests of 25 related files, which are unchanged and pass):
- the switch: off by default and for any word but `on`, read on each call and from the config file;
- a user-started turn draws; a notice-digesting turn draws once and its row goes arrived then closed (drawn); a peer reply that ends the owner's message draws; a scheduled turn draws;
- a reply to a notice naming no launched work, to one that lands before the row's other work has ended, and to a peer line that answers nothing stays hidden;
- the gate: a digesting reply after an answer is held (strip: arrived, no `ready`, no `tapped`) and draws in place at the owner's next message; after a pre-answer or the owner's message it draws at once; the table of `last_is_open` with a class function;
- `[for <owner>]`: a marked reply draws with the gate closed and without its mark; `urgent_mark` and `row_urgent` are as before;
- read errors: a class that raises leaves the gate open; a facts error draws nothing by the rule, raises nothing, logs once;
- switch off: the thread equals the thread read without the rule for each of six switch values, and `draw` reads no file;
- the unread count and the kept count follow the thread; `last_message` sees a drawn reply of a task's turn; `digests` ignores a sala message, an item message and an unlaunched end, and is the same after the row closes.

**Not proven, stated limits.**
- Browser tests were not run (CI only); no page code changed.
- The replay tool (G4a-3) was not run: no real chat was read, so there is no count of how many real replies the rule would draw.
- Class from the projection counts only a row with no end yet as open. A row whose work is half ended counts as answered, so a reply written then closes the gate (the held case in the test uses exactly that). The old record also counted `open_lines` and `background` together; the two can differ on real data.
- The gate closes rarely by construction: a reply written before the last end of a row's work is a pre-answer while that work is out. Most digesting replies therefore draw at once.
- Cost is not measured. With the switch on, a changed transcript is read again from its end back a day (turns and facts) once per change, then kept by (path, size, time, owner). `stripfacts` keeps its own walk; the turn read is not incremental.
- A digesting turn older than that day, or past the 24 MB window cap, is not in the set and stays hidden.
- `routes_transcript.py`'s keeper of the chat session (the session's own page stream) and `entry_answer` (a Search result) do not take the set; they read as before. `readyloop` passes no class function: it gates stored ready rows, which exist only with `SALA_WEB_STRIP_SOURCE` at `stored`.
- The rule is meaningful with `SALA_WEB_STRIP_SOURCE=facts` (on in production). With stored rows the facts it reads are the same, but the strip shows other rows.
- A reply whose only text is a stub ("nothing to say") draws nothing, and is left out of the set.

No test was removed or weakened.
