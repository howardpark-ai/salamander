### The Harness page's header time and row paths: `web/tests/test_harness_words.py` (no browser) and `web/tests/test_harness_ui.py` (browser), new and changed (Tue Dec 1st 2026)

Why: the header printed the catalog's `generated_at` as written (`2026-11-30T10:59:48Z`), and a row showed the same path as its title and again as its location, with long paths wrapping mid-word. The header now shows the instant in KST (`Mon Nov 30th 19:59`), a row shows a path once, and a long path breaks only after a `/`.

Held (no browser, under node, from the marked block of `harness.js`): a `Z` instant, a `+09:00` instant, a no-colon `+0900` instant and an offset that is not KST (`-05:00`, `+02:00`) each come out in KST as weekday, month, day with its ordinal, 24-hour HH:MM, no seconds and no zone; a conversion across midnight moves the day, weekday and month; 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st, 22nd and 23rd are spelled right; an empty text, a date with no zone, a time with no zone, prose and an impossible date come back as they were; a value that is no text comes back and nothing throws; a path is cut after each slash and joins back unchanged.

Held (browser, 390 x 844): the header line shows the KST wording for an offset-form `generated_at`; a row whose location equals its title shows the path once (as the title, no Where field) and a row with a different location keeps it; the title holds the path as text with one `<wbr>` after each `/` and nothing wider than the window; the path's text occurs once in the row. The sample-file test now expects the KST wording for its `Z` instant.

Not covered, and why: the line-breaking itself (which slash a given width breaks at is the browser's own layout, and a test of it would hold only for one font); the Korean page's header (it is the same wording in both languages by the owner's rule).

What each suite keeps and drops, and why: [`docs/test-coverage.md`](docs/test-coverage.md).
