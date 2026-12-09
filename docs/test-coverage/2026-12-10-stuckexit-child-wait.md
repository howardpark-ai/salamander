### The stuck-exit suite waits for the child named claude (Thu Dec 10th 2026)

Test only, no change to the product. In `tests/stuckexit.sh`, the gate check "a process named claude whose binary is not a Claude Code install" started `$HOME/anc/claude` (python under that name) in a new pane and took the first child of the pane's shell (`pgrep -P ... | head -1`). On a loaded runner the shell's start-up can run a short helper (`run-parts` showed as its comm) that is a child before the python process exists. The suite then read that helper's comm, failed the `comm = claude` check, and `end_stuck_claude` acted on a pid that was not the python one.

**What moved**

1. `tests/stuckexit.sh`: the wait now looks at every child of the pane's shell and takes the one whose `/proc/<pid>/comm` is `claude`, polling every 0.5 s for up to 20 s. If none appears the suite fails with a message naming the pane's pid and the children it saw.
2. Not changed: `cpid` (it already picks the process named claude under the pane, so a helper cannot be chosen); the other `pgrep -P` uses in `tests/`, none of which asserts a comm after taking the first child (`busyhooks.sh` prints one in a message only; `barepane.sh`, `sleeping.sh` and `tmux-exact.sh` filter by name or exe; `retire-verbs.sh` only waits for any child).

**Checked**

A pane script that starts a `sleep` child (ahead of it) and then a python named claude: the old loop picked the sleep (comm `sleep`), the new one picked the python (comm `claude`). The suite then passed 3 times in a row (29 checks each, about 43 s).

**Not covered.** The race itself depends on host load, so the suite does not force it; the check above was run by hand.
