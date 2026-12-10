### A new pane's shell is waited for until it has finished starting (Thu Dec 10th 2026)

`restore` and `revive --cwd` waited until a new pane's `#{pane_current_command}` read as a shell. Two states read that way and are not a started shell. tmux runs a `default-command` through `<shell> -c`, so the pane reads `bash` until that launcher has exec'd the command. A shell still in its startup files reads `bash` while it has a child. Revive then found `python3` (the test's slow starter) or the child, and left the pane alone. On a loaded runner the first state failed `ledger-recycle` as `slow shell start` or `capped wait`.

**What moved**

1. `lib/common.sh`: `pane_wait_shell` now waits for `pane_shell_ready` (a shell, not the `-c` launcher, no child), seen twice 0.5 s apart. `lib/revive.sh`'s own pause and child loop after it are gone, so both callers share one wait under `SALA_PANE_SHELL_WAIT`.
2. `tests/ledger-recycle.sh`: the slow-start case holds the pane in the launcher for 1 s before the starter, and a new case runs `sleep 3` from `~/.profile`. Both fail against the old wait. The capped case's starter runs for 600 s, so it no longer matters how soon revive reads the pane.

**Not covered.** A shell that sits in a startup file with no child for longer than 0.5 s (a builtin `read -t`, a loop in the shell itself) still reads as ready.
