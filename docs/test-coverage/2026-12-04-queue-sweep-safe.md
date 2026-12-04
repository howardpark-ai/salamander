### The sweep of dropped merge-queue runs stays safe on an empty queue, a slow `gh` and a new entry: `tests/release.sh` (Fri Dec 4th 2026)

The cause: the sweep (`release.sh --sweep-queue`, and inside a release) had three gaps. A queue answer that was good but empty cancelled every old `merge_group` run on that alone. No `gh` call had a timeout, so a hung call hung the release. An entry with no head commit yet ended the sweep, so the dropped runs behind it were never swept.

New (against the fake `gh`; no real run is touched):
  - an empty queue with the runs' branches still existing cancels nothing;
  - an empty queue cancels an old run only when its branch answers a clean 404, keeps a young run, and keeps every run when the branch read answers a 500;
  - a queue answer of the wrong shape (no `nodes` list) cancels nothing even when a branch is gone;
  - an entry with no head commit counts as live: the runs of its pull request (the number in the branch name) are kept and the dropped runs of other pull requests are still cancelled; with that entry alone, its run is kept and the others need their branch gone;
  - a queue read that never answers is cut by `SALA_SWEEP_GH_TIMEOUT`: one log line, no run list read, nothing cancelled, exit 0;
  - a cancel that never answers is cut the same way and the sweep stops, so the next run is not tried;
  - a spent sweep deadline (`SALA_SWEEP_TIMEOUT=0`) stops the sweep before any `gh` call;
  - a release whose sweep hangs still goes on to the deploy.

Pins changed: the old case "an empty queue: an old run is cancelled" now expects the run kept while its branch exists, and cancelled only when the branch is gone.
