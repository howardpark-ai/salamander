### `tests/lane-rename.sh`: new, 83 (awsplatform → aws-platform, Mon Oct 26th 2026)

The lane's name is data in sala's files and a token in sala's code, and a pane already runs on the lane with the old word recorded in
the live state, so the old word has to keep working while the new one is written. **Hyphen safety**, spot by spot: a shell variable
name cannot hold a hyphen, so `lane_varid` (hyphen dropped, upper case) names the config variables, and the checks read a lane's fields,
the problems message and the lane's directory name through it (`SALA_LANE_AWSPLATFORM_*` keep their names, so an operator's config keeps
working); a `case` arm, an awk field, a JSON value, `env -u` words and a function name are each exercised with the hyphenated word.
**The old word as input**: `lane_norm`, `lane_known`, `lane_canonical`, `lane_default` and `lane_effective` read it as aws-platform; a
typed `sala lane`, `sala op lane`, `sala spawn --lane` take it and record the new word. **Records written before**: a `lanes.tsv` row,
the `lane-default` line, a `lane-state.tsv` dormant record keyed by the old word, `salamander-limit.json` panes and the registry's
lane read as the new word; writers rewrite the rows they carry along and write nothing when nothing changed. **`proc_lane` and
`lane_out`** print the new name for `CLAUDE_CODE_USE_ANTHROPIC_AWS=1`. **`sala lane --migrate`** (`--dry-run` first): the dry run
changes nothing; the real run rewrites `lanes.tsv`, `lane-default`, `lane-state.tsv` and the registry with one backup each
(`<file>.pre-aws-platform-<stamp>`), keeps the mode, appends one `migrate` line to `lanes.log` and leaves its history as it was; a
second run says "nothing to migrate" and writes nothing. `sessions.py` helpers (`norm_lane`, `table_fields`, `relane`). Not checked:
the live state (the migration ran only in temporary homes), a real pane relaunch (the fake claude), stackshot's own reading.
