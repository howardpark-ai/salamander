### verbflags: the queue verbs' flags, one table (2026-12-26)

- `tests/verbflags.sh` holds `lib/verbs/queue.sh` to the queue (`op_shape` takes every queued flag and refuses the direct-only and unknown ones), to the help (`salamander --help` usage lines, `op --help --full`) and to the parsers of `retire`, `close-shell`, `forget-row`, `restore`, `sleep` and `wake` (`--dry-run` probes).
- Not covered: the parsers of the other queue verbs (a call of theirs is not safe to probe), and a flag a parser takes that neither the help nor the table names.
