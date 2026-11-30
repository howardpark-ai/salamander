### `tests/lane-subscription-codes.sh`: new, 69 (the login lanes become subscription-1 and subscription-2, Sun Nov 1st 2026)

The two login lanes are `subscription-1` and `subscription-2`; the first one's display name lives in one
setting (the lane table's `label` field, `SALA_LANE_SUBSCRIPTION1_LABEL`, default `Subscription 1`) and everything sala shows reads it. The older lane
words stay read as aliases, as `awsplatform` did, and no stored file is migrated. **Names**: `lane_norm`, `lane_known`, `lane_canonical`,
`lane_state_id` and `lane_field` take both words; the lane lists name the new codes only; `lane_varid` gives `SUBSCRIPTION1` and the
config written before (`SALA_LANE_MAX_*`, `SALA_LANE_TEAM_*`) still counts. **Older words read as new codes** in `lanes.tsv`,
`lane-default`, `lane-state.tsv`, `lane-home.tsv`, `SALA_LANE_FALLBACK`, a typed word (`sala lane default team`, `sala op`, `sala spawn
--lane`), the registry (`sessions.py`) and the Python helpers (`lanewords.py`, `unitjob.py`). **New writes** record the new codes, and
a dormant row written under the old word is replaced, never paired with a new one. **A read rewrites nothing**: files that say `max`,
`team` or `awsplatform` are byte-identical after every reader has run. **Display name**: `lane_label` and its Python twin give the default label
for the code or the older word, and the setting changes it everywhere at once.
**`sala lane names [--json] [--write]`**: the text form, the exact JSON shape stackshot reads, the override showing in it.
**`lane-names.json`** in the state folder: written by `--write` and by a `sala watch` tick that finds it missing, the config newer or the code newer (a second tick with nothing
changed leaves inode and mtime alone; touching the config makes the next tick rewrite it; a config touch that changed no name is checked once), atomically (no temporary
file left) and only when the content differs. **`lane_label` (Python)**: parsed once per process while the file is unchanged, again when it changes; with no file the
fixed defaults answer and no command runs. **laneok keys**: an old-word key and its new code's key merge to the larger (newer) success, in either order. **Grep check**: no user-visible older lane word for
our lanes in `lib/`, `bin/` and `web/src`, outside comments, the lane table's own definitions and an allow-list of vendor plan
names. The existing suites that named the old codes (lanes, lanefields, lanefallback, lanedormant, limitwatch, rescue, signin,
sdklane, spawn, op, units, retire and the rest) now use the new codes; the old-word fixtures stay in `lane-rename.sh` and here. Not
checked: the live state (isolated home throughout), a real pane relaunch (the fake claude), the docs' wording (the map keeps docs out of the suites), stackshot's own reading of the new file.
