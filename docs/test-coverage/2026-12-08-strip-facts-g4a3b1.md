### Four findings of the review of the strip's reader, fixed: `stripfacts.py`, `stripproject.py` (Tue Dec 8th 2026)

Stage G4a-3b-i of the strip rebuild. Nothing calls the reader yet and `app.py` is untouched, so nothing he sees changes.

1. A read that hit the 24 MB window cap before `since` was never cached, so every tick would re-read up to 24 MB. A capped read is now cached like a whole one: no later read of the same file would reach further, so it serves any `since`. The cache key is still (device, inode, size, mtime), so a grown or replaced file is read again. Measured on a 60 MB tail of a real transcript: the warm read went from about 150 ms to 0.1 ms.
2. `ITEM_RE` took a capitalized board name at a sentence start (`Name#12`) for no item, which made a stray row. The name is now lowercase with an optional capital first letter (still no `PR#12`, `C#5` or `SomeThing#7`), and `names_item` skips a word on the explicit stoplist `NOT_ITEMS` (issue, pull, bug, ticket and their plurals) in any case: `issue#4` is no item. No board name is written in the source. A stoplist word does not hide a real item in the same text.
3. Test added: a task notice of an id that was never launched is an end the reader keeps and `project` ignores, so it makes no row (it passed on main: the guard was there, the test was missing).
4. A launch older than the cap was dropped without a trace. `read_facts` now returns `window_capped` (True when the read stopped at the cap before `since`, so a launch older than `oldest_covered` is not in the facts) and `oldest_covered` (epoch seconds of the window's first line; None when the whole file was read). Both follow the `since` asked, also on a cached read. The shadow tick (G4a-3b) logs them. `strip_replay.py` prints them.

Tests (failing first on main, except 3): `test_strip_facts.py` (capped read cached, and read again after growth and after the file is replaced; the flag, its oldest time, through the cache; an end of an unlaunched id from the files), `test_strip_project.py` (a capital-first name is an item; a stoplist word is no item; a real item next to one).

Replay: the three biggest live transcripts' 60 MB tails give the same facts and rows on main and here; only the new window line and the warm time differ. Not touched: `app.py`, the readme, any stored file.
