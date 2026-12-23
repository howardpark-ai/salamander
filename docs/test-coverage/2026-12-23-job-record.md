### `sala job add` and `remove` write the job's record on the board server (`tests/jobs.sh`) (Wed Dec 23rd 2026)

**What the tests keep**, against a stub client that parses its arguments as strictly as the real one:

1. The arguments of the write, after the unit is made, with a session's pass taken off.
2. The removal of this machine's row, the whole record where this is its only machine, another machine's row left.
3. A refused or failed write or removal: the job is still added or removed, exit 0, with the command for later.
4. `--scope system` writes nothing and prints the command; an unknown class is refused before any file.

`tests/lib.sh` sets `SALA_JOB_RECORD=off` for every suite, and one check holds that nothing is called then.
