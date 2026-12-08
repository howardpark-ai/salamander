### install.sh drops a unit link whose file is gone (Wed Dec 9th 2026)

A unit file deleted from the checkout's `systemd/` folder (a retired job) left its link in the user unit folder or in a `*.target.wants/` beside it. systemd kept listing the unit as `not-found` and the schedules page showed it as an orphan.

**What moved**

1. `install.sh`: after the template link, every symlink in `$SALA_JOB_USER_DIR` and its `*.target.wants/` whose target starts with this checkout's `systemd/` and does not exist is removed with `rm`, one line `dropped dangling link <path>` each. `daemon-reload` runs once, only when a link was removed, through `SALA_JOB_SYSTEMCTL`; a failing reload (no user manager) is a warning, exit unchanged. `systemctl disable` is not used.
2. `docs/units.md`: one sentence beside the template install.

**Tests.** `tests/jobalert.sh`, next to the install.sh cases:
- a dangling link in the folder and one in `timers.target.wants/` are dropped, two lines said, one reload, no `disable`;
- a good link into `systemd/`, a dangling link pointing outside the checkout, a live link elsewhere and a regular file stay;
- a second run says nothing about a link and does not reload.

**Not covered.** A relative link target is not read as inside `systemd/` and is left alone. The real systemd is not run; systemctl is the suite's stub.
