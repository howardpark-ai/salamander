### `tests/laterlist.sh` no longer fails when it runs past two minutes (Thu Dec 10th 2026)

The suite failed once in CI (a merge-group run, shard 1, 126 s) at its last assertion, "the old file is left as it was and nothing is posted": the post file held `⚠️ *sala-test-mm is not in the pane map*` and the same line for `sala-test-lt`. The earlier 14 failed runs of the repository had no other laterlist failure (one other run failed in `rename.sh`, a different cause).

Cause: a clock, not a missing registration and not a defect in `lib/`. The suite's two fake sessions never get a pane-map row. `unmapped_report` (`lib/watch.sh`) skips an unmapped session while its tmux session is younger than `SALA_UNMAPPED_YOUNG` (default 120 s, `spawn_in_flight` in `lib/common.sh`); past that it posts once per session and remembers it. On a quick run every tick falls inside the window. On a slow runner the window ended between two ticks, and the one post landed after the suite had emptied its post file for the last check. The suite was timing-dependent on its own speed; a faster or slower run than 120 s decided it.

Fix: the suite exports `SALA_UNMAPPED_YOUNG=86400`, so no tick of this suite ever reports an unmapped session, however long it runs. No assertion changed, no sleep added or removed. Waiting for a row would not do here: there is never a row to wait for, and the report is not what the suite tests (`tests/ledger.sh` tests it).

Check: the old suite with the window made to expire before its last tick (`export SALA_UNMAPPED_YOUNG=0` put in front of the last `watch`, which is what a slow run does) failed with the CI line, both sessions named. The fixed suite passed three runs in a row. The ordinary old suite does not fail by itself on a fast box; its failure needs a run past the window, so the repeat was by that injected expiry, not by a slow machine.

Not covered: the same window in any other suite that starts fake sessions without a row and runs past 120 s (none seen failing).
