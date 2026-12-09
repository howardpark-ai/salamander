### Restore waits for the new pane's shell before it resumes (Thu Dec 10th 2026)

A session that `restore` (and so the end of a recycle, the boot half of a reboot and a wake) recreates was resumed by `revive --only` straight after `tmux new-session -d`. A pane reads `tmux` as its foreground command until its shell has exec'd, and `revive` leaves any pane that does not read a shell alone ("running 'tmux' — left alone"). On a loaded machine the read came first, so the session came back recreated but never resumed. Measured on a test box: the first read was `tmux` in 155 of 300 tries at 3x CPU load and in 0 of 300 idle; the pane took a median 6 ms to read bash idle, 102 ms at 3x load, 256 ms at 10x, and at most 524 ms. The hosted `ledger-recycle` suite failed this way on merge groups (`conversations wrong after the recycle`, `starts: UA 1 (was 1)`).

**What moved**

1. `lib/common.sh`: `is_shell_cmd` (the list of shells `revive` resumes into: bash, sh, zsh, fish) and `pane_wait_shell <pane>`, which polls the pane's `#{pane_current_command}` every 0.2 s until it is a shell, for at most `SALA_PANE_SHELL_WAIT` seconds (default 10, 0 = no wait). `restore_session` creates the session with `-P -F '#{pane_id}'`, waits on that exact pane, then calls `revive --only`. A pane that never reads a shell within the wait gets a line on stderr naming what it reads, and `revive` runs as before and reports what it finds.
2. `lib/revive.sh`: its two shell checks call `is_shell_cmd` instead of repeating the list. The classification is unchanged. `revive --only NAME --cwd DIR`, which also creates the session and then sweeps it, waits the same way (it slept a flat 0.5 s before).
3. `config.example` documents `SALA_PANE_SHELL_WAIT`.
4. Not changed: `spawn` (it types its command into the new pane with `shell_send`, no `revive`), `rc` (starts its server as the session's command), the `wake` path without `--cwd` (it goes through `restore_session`).

**Checked**

`tests/ledger-recycle.sh` gains a section that sets the test server's `default-command` to a python that sleeps 3 s and then execs bash, so the new pane reads `python3` (not a shell) for 3 s. (A plain `sleep 3; exec bash` reads `bash` from the start, because tmux runs it under a shell, and would not hit the race.) Two checks: with `SALA_PANE_SHELL_WAIT=1` the pane never reads a shell in time, `restore` says so, reports "not resumed" and starts no claude; with the default wait `restore` resumes the session on its own conversation and the fake claude's start count goes up by one. Before the fix the second check fails with `running 'python3' — left alone` and no conversation; after it, it passes.

**Not covered.** The real race (the pane's first read being `tmux`) depends on host load, so the suite forces the same outcome with a slow starter rather than load. The `revive --cwd` wait is exercised by the existing suites that use it, not by a slow-start case.
