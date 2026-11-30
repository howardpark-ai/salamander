### `web/tests/test_schedules_swr.py` (new, 7), `web/tests/test_schedules.py` (+13, 3 changed): the Schedules tab opens at once from the last reading (Wed Nov 4th 2026)

What it is: `GET /api/schedules` no longer asks systemd on every open (one `systemctl cat` per unit); it is served the way the lane cards
are (`swr.py`, `schedules.SchedulesCache`): the last reading at once, a new one read in the background once it is 30 s old, the page following up while the answer says
`refreshing` (`web/README.md`, *Schedules*). The unit files are read with one `systemctl cat` per scope. Kept because the tab is opened to look at, so a wrong answer costs a tab
that waits again (the reason for the change), a read started per request (a page polling would pile up systemctl runs on the machine), a failed read that blanks the table or
puts an exception's text on the page, a unit file cut at the wrong place (a job shown with another job's lane or schedule, or flagged for a lane it has), or a refresh that
redraws the table under the owner's hand.

Kept (`test_schedules_swr.py`, a fake collector that counts its reads, can be held on a gate and can fail; no systemd, no process, no file): the first request after a restart
answers `pending` + `refreshing` at once and the read runs; a later request gets the stored reading in under 100 ms while a held read runs behind it, two requests start one read,
and the new reading replaces the old one when it lands; a reading inside its 30 s is not read again (twenty requests, one read); a failed read keeps the last reading (same
`fetchedAt`) with `error` and `errorKind`, without the exception's text, waits before the next try and heals on the next good read; a first read that fails stays `pending` with the
error; `?fresh=1` makes the reading due at once and still answers at once, and a second one while it runs starts no other; the reading is memory only (no file in the state folder).
`test_schedules.py` (the fake machine's `systemctl cat` now takes several units, prints a symlink's header as `# <file> -> <target>`, adds drop-ins, skips and fails on a missing
unit): four timers are read with one `cat` call; the rows from the batch equal the rows from one `cat` per unit (the fallback, with drop-ins, a note, a plain file, a rendered
unit); a unit the batch does not return is asked alone and the others keep their text (their lane and project, the missing one flagged); `split_cat` cuts at each unit's own
header, a drop-in's header and a comment that looks like a header do not start a unit, a unit with no header is left out; `cat_units` asks alone for a unit without a unit file
and for one that shares another's file, and reads a unit named twice once. In headless Chromium (else skipped; the answers of `api/schedules` are a stub that hands out a list in
turn): the stored reading is drawn on the first answer and replaced when the second lands, and the page then stops asking; a `pending` first answer shows *Reading the timers…*
and then the table; a new reading keeps the sort and the *Flagged only* box (the filtered rows are the new reading's) and the scroll position; a repeated reading (same
`fetchedAt`) leaves the very same row nodes in place; Reload asks for `?fresh=1` and shows the new reading; a failed refresh keeps the table and says so without the error text;
leaving the tab ends the follow-up. Changed: `test_the_api_returns_what_the_collector_returns` waits for the background read and expects `fetchedAt`; the static check of the page
now allows the one follow-up timeout (cleared when the tab closes) and no interval, and `load(true)` for Reload; `test_the_api_runs_the_collector_at_each_request` is gone (nothing
is read at each request now; `test_a_reading_inside_its_ttl_is_not_read_again` and the `fresh` test take its place); the packaged-unit test checks that no `cat` names a hidden unit.
A check that broke on purpose: redrawing on every answer fails the repeated-reading test.

Not checked: a restart of the real service behind the proxy and a real phone (the width is emulated).
