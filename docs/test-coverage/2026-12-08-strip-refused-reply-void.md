### The computed strip treats a reply a Stop hook refused as void: `stripfacts.py`, `chatkeep.py` (Tue Dec 8th 2026)

Behind `SALA_WEB_STRIP_SOURCE=facts` (default `stored`, unchanged). Nothing changes with the switch off.

The defect, by count and kind: in the owner's chat three strip rows stayed "arrived" for over 20 minutes with no way to close. All three paired to one digesting reply, a final assistant text written and then followed, 3 seconds later, by two meta user lines (the Stop hook feedback, no origin) and a `stop_hook_summary` line with a non-empty `hookErrors`. The hook refused the reply and the turn ended with a stub. The chat drops a refused reply for good (`chatkeep.Keeper.settle`), so it is never drawn and the rows could not close, but `stripfacts` marked a reply void only when it was empty or a stub.

The fix:
- `chatkeep.is_hook_feedback` (the test `settle` already made, extracted unchanged) and `chatkeep.is_refusal` (that, or a `stop_hook_summary` with a non-empty `hookErrors` list).
- `stripfacts._Walk` keeps the reply just written. A refusal line right after it marks it `void: true`, also when the line arrives in a later feed. Any other line of the turn that says something (an assistant line, a user line that starts or answers something) ends the window, so only the reply directly before the refusal is voided, as `settle` does.
- `facts()` returns copies of the reply records, so a snapshot read before a later feed is not changed.
- `stripproject` is untouched: it already skips void replies, so a row pairs to the next real reply, or stays working when there is none.

Known limit: the transcript reader (`chatturns._parse_lines`) keeps only user, assistant and attachment lines, so a `stop_hook_summary` line never reaches the walk from a file; in a file the feedback line is the signal that works (the real case carries both). The summary rule is held by tests that feed the walk directly. Widening the shared reader is left out of this change.

Tests (`test_strip_facts.py`, synthetic transcripts): a refused reply is void; an unrefused reply is not; a summary line with errors refuses and one with an empty or missing `hookErrors` does not (walk fed directly); only the reply before the refusal is void; a refusal after other lines voids nothing; a refusal in a later feed voids the earlier reply, through the cache and through the walk directly; a row whose only reply was refused makes no row (as for a stub), and once a later real reply is written the row pairs to it.
