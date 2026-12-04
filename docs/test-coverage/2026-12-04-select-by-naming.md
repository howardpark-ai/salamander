### A pull request runs the tests whose text names a changed lib/ or bin/ file: `tests/ci.sh`, `tests/webshard.sh` (Dec 4th 2026)

The loss it guards: a pull request that changes `lib/op.sh` merged green while the queue entry, which runs every test, failed. The map holds what a suite opened when it ran, so a suite that names a file behind a branch the run never took was missing from its line, and the web tests were chosen by `web/` and `.github/` changes alone, so no web test ran for a `lib/` change at all.

Changed:
  - `tests/ci.sh`, section *suitemap.sh*: `--select` for a lib file that a suite's text names and the map does not (the map's suite and the naming one), for a comment-only change (the text suites, as before), for a lib file no test names (the map's suites only, as before) and for look-alike names (`xd.sh`, `$X/d.sh`, `mod-d.sh`, `tests/d.sh` do not name `lib/d.sh`).
  - `tests/ci.sh`, section *--select-web*: the web test files that name a changed file by path or by basename, a name only a helper module holds (the test that imports the helper), a deleted file, `bin/salamander` (a name with no dot counts by its path alone), comment-only changes, a range that does not resolve, a tree with no web tests, a `conftest.py` that names the file (all), and more than half of the web test files naming it (all).
  - `tests/ci.sh`, section *changed.sh*: the `webtests` line for each of those, and web turned on by a lib file alone.
  - `tests/webshard.sh`: `WEB_TESTS` deals only the named files, a shard left nothing exits 0 with nothing printed, and no `WEB_TESTS` behaves as before.

Not covered, and why: the workflow's `plan` step and the skipped steps of a shard with no file run only on GitHub; the wiring is read from the YAML, and its result shows on the pull request that changes the workflow.
