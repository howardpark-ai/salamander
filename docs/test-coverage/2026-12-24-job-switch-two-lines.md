### A job switch cut off by a signal still leaves a log line (Thu Dec 24th 2026)

Before: the line was written after the job had been changed, so a signal to the process group in the middle left a job off with no line. Now `job on`, `off` and `run` write a line before they act and one after.

**What the tests keep**

1. The web job-board test: SIGHUP and SIGTERM to the whole process group during each of the three verbs leave the first line.
2. `tests/jobs.sh`: two lines a change, a failed stop or start logged as failed.

**What it drops**

A signal before the first line is written: nothing has been changed by then.
