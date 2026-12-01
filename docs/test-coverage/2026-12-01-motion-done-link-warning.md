### `sala motion done` without `--link`: `tests/motion.sh`, new cases (Tue Dec 1st 2026)

Why: a chat session's done line without `--link` is linked by the page to the first chat reply at or after the done time. On a turn the owner did not start, that reply can be one he never sees. `done` now prints one warning sentence on stderr and says to pass `--link` to the reply that carries the answer. It warns and refuses nothing.

Held: the chat session's `done` without `--link` prints the warning on stderr (not on stdout), exits 0 and still marks the line done; with `--link` stderr is empty; a session that is not the chat session (its line is taken off) prints no warning. The usage text of `done` in `lib/motion.py` and `lib/motion.sh` names the warning and why, and the generated help carries it.

Not covered, and why: the page's own choice of reply (the page tests hold it); a wording check beyond the two phrases the test reads, so the sentence can be edited without a test change.
