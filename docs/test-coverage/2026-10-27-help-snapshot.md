### `tests/help-snapshot.sh`, `tests/skills-flags.sh` and `tests/help-gates.sh`: new, 1 + 1 + 21 (Tue Oct 27th 2026)

The help-text gates (tokenless gates): a sala release must not ship with out-of-date help
or skills text. Outside the rule's letter on purpose ("no tests for wording"): these are not tests of what the help says but
gates that hold when it changes, and `help-gates.sh` tests the gates, each on a deliberate drift. (Sat Nov 7th 2026: the
model check that once stood beside them, a pull request job calling a model on a CLI-touching diff, is removed with its
script, its tests and its CI job; no check on a pull request calls a model or signs in to AWS.)
- `help-snapshot.sh` (check 1) is one check: `sala --help` and the usage of each verb that has a safe help call (`PROBES` in the
  file), run in a clean environment, against the committed `tests/help-snapshot.txt`. Drift fails with the unified diff and
  `bash tests/help-snapshot.sh --update`. The verbs with no help path of their own are listed in the snapshot, not failed.
- `skills-flags.sh` (check 2) is one check: every `sala <verb> --flag` the files of the directory `SKILLS_DIR` names, inside backticks or a code
  block, exists in the regenerated help (`.github/scripts/skills-flags.py`); a flag the help has and no skill names only
  WARNs. `SKILLS_DIR` only; no other location is searched. No skills directory (`SKILLS_DIR` unset or not a directory, as on a CI runner): a skip, exit 0.
- `help-gates.sh` checks the gates: (1) a copy of `bin/` and `lib/` in another directory passes (paths normalised, two runs
  equal), a top-level help line edited fails with the diff and the fix line, `--update` into a throwaway snapshot makes it pass,
  a verb's own usage edited (restore) is caught in its section, a missing root fails; (2) fixture skills: a good mention
  passes, an unmentioned flag only WARNs, a stale flag and a removed verb FAIL with `file:line`, prose, pipes and quoted words
  are not read, no skills directory SKIPs (`SKILLS_DIR` set to a missing directory, unset, and unset with a plugin copy under
  `~/.claude/plugins/synced` that stays unread), `SKILLS_DIR` is the one directory read, and the real regenerated help rejects a stale `sala lane` flag and accepts real ones.
