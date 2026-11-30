### `tests/stackshotshape.sh`: new, 12 (Mon Oct 26th 2026); 14 with contract 12 (the same day) and `web/tests/test_roles_cmd.py`: new, 3

Contract 12's guard (`docs/stackshot-contracts.md`; contract-version 12 since the aws-platform rename, which adds two checks: a writer records aws-platform for either spelling, and the new word is one of the lanes sala lists): stackshot reads sala's `lanes.tsv`, `lane-default` and `salamander-limit.json` directly,
so a change to a row format or a key breaks its `lane` done check and its limit reading with no error on either side. Kept: each file
written by sala's own writer (`lane_write`, `lane_set_default`, `lane_rename`, `lane_drop`; the real `watch --limit` against two fake
panes and a weekly-limit record) and read back by a copy of stackshot's reading rule: `<session>\t<lane>` rows, two fields, sorted,
a lane sala knows; the default alone on the first line; a session with no row on the default, with no default on `subscription-1`; a rename moving
the row, a retire dropping it; `panes` keyed by transcript uuid with `s`, `lane`, `lim` (a plain and a per-model one), `since` and `reset`
as integers; a gone pane dropped. Dropped (not written): `lane-signin.state` (`tests/signin.sh` has sala's own side), the posts' wording,
the other lanes' rows (the format does not differ). Not checked: stackshot itself reading the files (its `tests/check_scenario.py`); the
reader here is a copy of its rule and drifts if stackshot's changes. `test_roles_cmd.py`: sala-web's roles command default (unset
`SALA_STACKSHOT_DIR` is `~/stackshot`, a set one is used, the roles-command setting wins) and the empty case (no command, a plain `rolesError`,
nothing run). Existing: `tests/autorecycle.sh` lost its puller catch-up section (the step is gone) and keeps the provision sets'.
