### `tests/lanefields.sh`: new, 109 (Thu Oct 22nd 2026)

The lane fields (`lib/common.sh` "THE LANE FIELDS", `lib/lane.sh` `--list` and `--json`): what a lane is (provider, client, org,
billing, plan, account, credential, region, status) apart from how it launches. Fields only, so what is guarded is the
launch side of the change, not the table's wording. **An unknown lane word**: `lane_known` fails for a word that is no lane and every entry that takes a lane (`lane_check`, `sala lane <word> …`, `lane default <word>`, `spawn --lane <word>`) refuses it by name; a stale word never falls back to the default without a sound and the op queue never accepts it. **bedrock** is a known lane
that `lane_check` refuses as not set up, so no pane and no default can be put on a lane with no launcher (a relaunch onto it
would sit at a shell). **sdk** stays an accepted word (an alias of api with client claude-agent-sdk) with its settings
`SALA_LANE_SDK_PIN`, `SALA_LANE_SDK_CMD` unchanged: a row of sdk in `lanes.tsv` must keep launching as
it did. **`lanes.tsv` is never rewritten**: a seeded table (rows of the accepted older words and of an unknown one) is compared byte for byte, mtime
included, across the table, `--list`, `--json` and four refusals; a written row is still `<session>TAB<lane>`; a row of an unknown word is flagged under the table and launches on the default, and a default file naming an older word reads as its lane (stackshot reads these names). The rest is the spec held in place so a later edit cannot drift from it: every field of the four lanes, the
spec's lists (providers, clients, plans, statuses) and the usage/subscription rules, config overrides winning and a bad
override flagged, `--json` parsed (a program reads it: null for a field a lane leaves out, the sdk alias) and `--list`'s
columns lined up. A few of these are wording by the rule above; they stay because the fields and the table
are the deliverable. No tmux server is started.
