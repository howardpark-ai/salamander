### The strip's cap of 8 keeps live rows before closed ones: `stripsource.py`, `stripproject.py` (Tue Dec 8th 2026)

Behind `SALA_WEB_STRIP_SOURCE=facts` (default `stored`, unchanged). Nothing changes with the switch off.

The defect: `stripsource.rows` took the newest 8 of the projected rows. A closed row (an answer drawn in the last 10 minutes, or a message aged a day, kept for `ANSWERED_KEEP`) does reach `stripsource`, so eight newer closed rows could hide an older row that is still open, working, arrived or stuck.

The fix: `stripsource.cap` picks the live rows first (newest first, at most 8), fills the rest of the 8 with the newest closed rows, and returns the kept rows in the same newest-first order as before. With 8 rows or fewer nothing changes.

A second, small guard in `stripproject._row`: a reply with no `uuid` raised `KeyError` where the row takes its answer, and a drawn line with no uuid could match it in the drawn lookup. It is now treated as not drawn, its answer is "", and no other case changes.

Tests: `test_strip_source.py` (a closed row reaches the strip source; a live row survives eight newer closed rows; live first then the newest closed, one newest-first order; more than 8 live rows keep the newest 8 and no closed one; 8 or fewer unchanged), `test_strip_project.py` (a reply with no uuid beside a drawn line with no uuid: arrived, then aged closed, no error). No test removed or edited: the existing cap test uses only working rows, so its order holds.
