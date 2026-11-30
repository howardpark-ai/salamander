### A second front agent is refused while `SALA_CHAT_SESSION` is set: `tests/sessions.sh` +4, `tests/spawn.sh` +6 (Sun Nov 29th 2026)

With the setting set, `sessions tag --role front` on any other session and `spawn --project --role front` for any other name (or none) fail before anything is written or any pane is made, with a message that names the setting and says a project's lead is `--role back`. Covered: the tag refusal, the same under `--dry-run`, the chat session itself still taggable front, `--role back` not refused (`tests/sessions.sh`); the spawn refusal with and without a NAME, `--role back` and `--role none` not refused by the gate, the chat session's own name passing the gate, no session made by a refusal (`tests/spawn.sh`). Unset, nothing changes: the existing checks run with the setting empty.

Not covered, and why: the web New session form no longer offers `front` (the entry below). `sala rename` of a side session already registers no front with the setting set (its own checks).

Changed: `lib/common.sh`, `lib/spawn.sh`, `lib/sessions.py`, `lib/sessions.sh`, `bin/salamander`, `docs/subcommands.md`, `docs/sala-guide.md`, `docs/test-coverage.md`, `tests/help-snapshot.txt`, `tests/sessions.sh`, `tests/spawn.sh`.
