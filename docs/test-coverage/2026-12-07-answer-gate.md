### A ready row is sent by sala only while the answer gate is open: `web/tests/test_answer_gate.py` new, four cases added to `test_chat_ready_auto.py`, `tests/replyclass.sh` and `test_replyclass.py` extended (Mon Dec 7th 2026)

The cause: every answer to the owner has to reach him, and answers sent one after another pile up in the chat so that he scrolls. The gate (`readyauto.gate_open`, used by `pick`) lets a ready row go by itself only when the chat's last message is his, or is a pre-answer, or the row is urgent. A row held back stays a ready row for his own tap and goes when the gate opens. A last message of unknown class leaves the gate open.

New (`test_answer_gate.py`, pure: made-up transcript lines and record files):
  - the table of the rule: his message last, a pre-answer last, an answer last (closed), an answer last with no record (open), urgent by the line's mark, urgent by the item's `expected_by` within the hour (a decision or due wait; not a later one, another wait, no date, a mark with no reason or another item);
  - the class of a reply is the record of its own turn (the first record at or after the reply, within five minutes, before the next turn began), never the one before;
  - `chatturns.last_message`: the newest message the chat shows (a hidden turn and a background notice show nothing, a marked reply shows, he speaking into a turn makes it his), sala's own tap is passed over and his own tap is his;
  - `pick`: a closed row is neither sent nor marked, the oldest row the gate lets through goes, a row the owner tapped is still marked, a waiting turn still blocks; with no gate it is as before;
  - the writer's label seam (`label_of`) overrides the facts when it answers.

Added to `test_chat_ready_auto.py` (the real app): a row waits while the last message is an answer and goes when he writes; an urgent row goes anyway; a pre-answer or no record opens the gate.

The Stop hook's record (`tests/replyclass.sh`, `test_replyclass.py`): open lines counted by `lib/motion.py load()`, a file with invalid UTF-8 still takes the record, a file keeps its last 500 records without being read whole, a crash's dotfile is pruned.
