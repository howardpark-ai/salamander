### The "On it" rows show their time only when late: `web/tests/test_chat_onit.py` +1 and changed, `web/tests/test_chat_onit_ui.py` (browser) changed (Sun Nov 29th 2026)

The path guarded: a row that counted "since N min ago" up under an unchanged title told the owner nothing, and an old line is now the thing worth seeing; a late row that did not turn amber and red, or a fresh row that kept its time, would hide or bury it.

Kept (`test_chat_onit.py`, no browser; the helpers run in node): a row is late past 3 hours and red past 24, never with no time; the since text is whole hours under a day, then whole days, rounded down, and never minutes or "just now"; the Korean wording; a fresh row is its topic alone with its exact time on the row's tooltip; the minute turns a fresh row late in place, with the same row and the same meta node; the long-press still shows the exact time.

Kept (`test_chat_onit_ui.py`, a headless Chromium at 1280x800 and 390x844, else skipped; GitHub CI runs it): a 4-hour row reads "since 4 hours ago" in amber, a 2-day row "since 2 days ago" in red, and a 1-hour or just-set row has no time text; every row's tooltip is its exact time; the tab's late count and dot read "open over 3 hours" and follow the threshold; the Korean page's tab count and row words; the existing no-sideways-scroll checks cover that no label wraps wider than its place.
