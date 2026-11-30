### `web/tests/test_single_tilde.py`: new, 5 (Mon Oct 26th 2026)

A reply that wrote "10~19% ... 20~46" in one paragraph showed everything between the two tildes struck out. Cause: the
vendored marked 12.0.2 takes a single "~" for GFM strikethrough too. `noSingleTildeStrike` (shared.js, called once by app.js, the
only place marked is called) overrides marked's `del` tokenizer: a span starting with "~~" is left to marked's own rule, any other
"~" is text. What the checks keep guards a reply that is mangled the other way: a real strike lost, or a tilde in code changed.
Kept: the cause as a canary (marked alone still strikes between two lone tildes; a marked that stops doing so makes the override
redundant and this says so); "10~19% and 20~46" rendering with no `<del>` and both tildes in the text, with "~5 minutes",
"~/path", "a ~ b ~ c", "~a~" and an unclosed "~~" also unstruck; "~~x~~" still `<del>x</del>`, and the same html as marked alone
in a list, a table cell, bold and with bold inside; a "~" inside an inline code span, a backtick fence and a tilde fence
untouched. The page part renders the same reply in a headless Chromium (skipped without one). The page case and the first
assertions fail without the override. The service worker keeps no cache and the assets carry `?v=` from their mtime, so no
version bump is owed. Not checked: a real phone.
