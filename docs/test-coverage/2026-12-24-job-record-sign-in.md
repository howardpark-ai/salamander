### The job commands' own sign-in (`tests/jobs.sh`) (Thu Dec 24th 2026)

**What the tests keep**, under a temporary HOME:

1. With `~/.config/stackshot/jobs/stackshot.toml`, `add` and `remove` call the client with `STACKSHOT_CONFIG` set to it and no session pass.
2. The command printed after a failed write names that config.
3. A job-gap post does not get it. With no such file the client call is as before.
