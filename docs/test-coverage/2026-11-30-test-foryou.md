### Removed: `web/tests/test_foryou.py` (stackshot's For you list: the shapes and the three routes) (Mon Nov 30th 2026)

Why: no page has shown the For you list since the items sheet was removed, and nothing in `static/` or anywhere else in this repository called `GET /api/for-you`, `POST /api/for-you/seen` or `POST /api/items/<key>/watch`. The module `foryou.py`, the three routes and interface 22 of `docs/stackshot-contracts.md` (retired in version 74) are gone, so there is nothing left for this test to hold. The entries above stay as the record of that test.
What it held and no longer needs to: the shapes of the list, Seen and Watch / Mute answers and their checks, the serve-stale cache, and the refusals as plain sentences, against `fake_stackshot.py`. `web/tests/timings.json` loses its line and `tests/suites.map` no longer names the file or `foryou.py`.
Changed: `web/tests/test_formpass.py` keeps the color combos writes (pass) and reads (token) and drops the For you calls; `web/tests/fake_stackshot.py` drops its For you list, flags and the Seen and Watch answers.
Not covered, and why: the real stackshot's For you routes; they are stackshot's own and sala no longer calls them.
