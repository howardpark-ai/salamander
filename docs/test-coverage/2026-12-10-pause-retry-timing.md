### The pause suite's retry-wait check no longer depends on the runner's speed (Thu Dec 10th 2026)

Test only, no change to the product. In `tests/pause.sh`, section "i again" checks that `watch` does not try a failed pause again inside the SALA_PAUSE_RETRY wait, and does try again after it. The suite set SALA_PAUSE_RETRY to 10 s. On a loaded hosted runner (a merge-queue run, shard 1, 368 s for the suite) the first `watch` pass, the wait for its lock and the second pass took more than 10 s, so the retry wait was already over at the second tick. `watch` then tried again, as it should, and the checks "the next tick inside the retry wait: no new try" and "after the retry wait: tried again, one more Escape" failed (tries 2, and a second Escape too early).

**What moved**

1. `tests/pause.sh`: the section sets SALA_PAUSE_RETRY to 300 s for its own checks and restores 10 s after it. The "retry wait is over" step now ages the failed try and the `.tried` file by 400 s (over 300 s, under the 600 s that a pane with no failed try waits), so it still tells a retry wait from the 10-minute wait.
2. Not changed: `lib/` (`pause_retry_in_r` and the watch gate behave as written), and the 10 s value for every other section.

**Checked**

The old test with a 12 s sleep added before the second `watch` pass failed on a remote test box with the same two lines as the CI run (watch 2, watch 3; 182 s). The new test with the same sleep passed (117 s). With the sleep removed the suite passed 3 times in a row.

**Not covered.** A runner slower than 300 s between two ticks of one section would still fail it.
