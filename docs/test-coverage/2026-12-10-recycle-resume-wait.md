### `ledger-recycle.sh` no longer fails when a loaded host brings a resumed claude up late: `tests/ledger-recycle.sh` (Thu Dec 10th 2026)

Test only. No product code changes.

The defect: on loaded merge-queue runners the suite failed twice with `resume didn't start within 5s` (`lib/revive.sh`'s notice that the resumed claude was not live in its pane in time), then `FAIL conversations wrong after the recycle`, which follows from it: the sessions the recycle was to bring back were not back when the check read them. Both runs passed on retry.

The cause: `tests/lib.sh` exports `SALA_RESUME_WAIT=5` (production default 30, `lib/common.sh`) so the suites that exercise a resumed claude that dies (`phases.sh`, `sets-self.sh`) stay quick. This suite runs `sala recycle --force` (a detached driver) and `sala reboot --resume` with fake claudes that do come up, so nothing here needs the short wait, and 5 s is too tight when the runner is busy.

What is proven: the failing message is the 5 s wait running out, and this suite has no step that depends on a short wait (the one failed resume, `FAKE_RESUME_FAIL`, runs through `revive --only` and keeps the 5 s). What is not shown: that the old value fails here on demand; it was seen only on loaded runners.

The fix: `SALA_RESUME_WAIT=30` as an inline prefix on the three commands that resume sessions (`recycle --force` and the two `reboot --resume` runs), with a one-line comment. The global value in `tests/lib.sh` is unchanged. The wait only ever ends early on success, so a quiet host takes no longer.

Tests: `tests/run.sh ledger-recycle` repeated. No test removed or skipped.
