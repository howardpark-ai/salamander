### `tmux-exact.sh` no longer fails when a loaded host starts its panes late: `tests/tmux-exact.sh` (Tue Dec 8th 2026)

Test only. No product code changes.

The defect: on a loaded shared runner the suite failed at its premise check, "the caller's busy panes did not come up". The suite types `busy -c 'read -t 600 x'` and a copy named `claude` into two panes and waits for each pane's shell to have a child, then reads the same children again for the check and for the cleanup list. Three things could fail that on a slow host: the keys are sent before the pane's shell reads its terminal and are lost; the wait ends too soon (20 s at a load factor of 1); and `pgrep -P ... | head -1` names a transient child of the shell that is gone when it is read again.

What is proven: the old wait had a fixed bound of 20 s, the keys were sent with no check that the shell was up, and the child was read with no check of what it was. What is inferred: which of the three caused the one observed failure. The failed step took 12 s, less than the wait's bound, so the wait most likely held on a transient child and the check that read the children again found none; the run's log is no longer available to confirm it.

The fix, in the same check with the same assertion and message: a marker command is sent to each pane first and the long-running command only after the shell has run it; `kids_of` names only a child whose exe is one of the suite's two copies of bash; the wait bound is 120 s times the load factor.

Not changed: the broken-pipe write at `busyhooks.sh` line 158 is that case's intent (the hook must not read stdin, so a slow writer gets a closed pipe), and "resume didn't start within 5s" is `lib/revive.sh`'s own notice for a fake that does not start. Neither fails a check.

Tests: `tests/run.sh tmux-exact` repeated, and once under CPU load. No test removed or skipped.
