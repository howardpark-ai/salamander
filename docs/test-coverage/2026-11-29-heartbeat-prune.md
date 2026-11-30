### The heartbeat prunes the records of a retired machine: `tests/heartbeat-prune.sh`, new (Sun Nov 29th 2026)

Covered, in `tests/heartbeat-prune.sh` (a made-up names file with a retired letter, the heartbeat run for real in a sandbox home with no fleet hosts): a retired letter's folder in the live store (`machine.json`, `sessions.json`, `session-registry.json`) is removed by one run with exactly one line, `pruned records of retired machine <letter>`; a live letter's folder and a letter the names file does not know are byte for byte as they were; a second run removes nothing and prints no prune line; this box's own letter, even when the names file marks it retired, and a letter that a live row also holds keep their folders, also when a retired comment names the same machine as that live row (its folder stays, no prune line, the fleet sweep still lists its host); `--dry-run` removes nothing; a retired folder that comes back is pruned again.

Changed: `lib/heartbeat.sh`, `docs/heartbeat-store.md`, `tests/suites.map` (the new suite's line).

Not covered, and why: the sweep skipping a retired host left in `SALA_FLEET_HOSTS` (it needs an ssh round trip; the skip is one `continue` on the letter the names file gives); the session registry (its rows are not pruned: a retire never deletes a row).
