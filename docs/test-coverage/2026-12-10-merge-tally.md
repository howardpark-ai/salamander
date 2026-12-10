### `salamander merge-tally` per KST day (Thu Dec 10th 2026)

Why: the owner's goal is that merges keep pace with the requirements sent. The release logs hold the facts but nobody added them up by day.

**What it checks** (`tests/mergetally.sh`, one new suite, about 1 s, made-up logs and a stub `gh`, no network)

1. Six PRs over four days: the table of ready, merged and waiting per KST day (logs stamped at KST noon, so a UTC/KST slip shows).
2. The ready time is the first start line, even when the log holds a later one; a `codex-review-pr-N.log` is not a PR log.
3. Merged comes from the log's `merged` line or the merge queue's line; `gh` is asked only for the logs without either, with the repo the log names (three calls, not six).
4. A closed unmerged PR leaves the pile and is not counted as merged; a PR `gh` cannot answer for stays in the pile and a note names how many.
5. The verdict line: merged against ready, pile grew, pile grew over 3 days.
6. Read-only: the release logs are byte-identical afterwards; `--append-yesterday` writes the header and one row, a second run adds nothing.
7. `--help`, a bad `--days`, an unknown flag, and no logs folder.

Not checked: the real `gh`, GitHub, the systemd timer.
