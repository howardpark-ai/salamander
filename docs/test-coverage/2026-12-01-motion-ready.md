### `sala motion ready`: `tests/motion.sh` (the ready section and one stale case) and `web/tests/test_chat_motion_done.py` (three cases, no browser), new (Tue Dec 1st 2026)

Why: the chat page's strip will show a line whose answer needs more work as "ready" and a click will send that answer to chat. This stage is the CLI verb and the server's read only; nothing the user sees changes. `motion ready` stores `ready` (epoch seconds) on an open line and leaves the line open.

Held (shell): `ready` by number and by exact text marks the line `[ready]` in `list` and does not mark it done; the stored row carries `ready` and no other row does; a second `ready` keeps the first time and says so; `list --json` carries `ready` on every line (`null` without one); an unknown line, a number out of range, no argument, `--link` and a line already done are refused with their exit codes; a ready line can still be marked done; a ready line still counts against the 8 open lines; in a session that is not the chat session `ready` takes the line off as `done` does; `notify` sends a ready line neither the stale-line reminder nor the item-closed warning.

Held (web, no browser): through `GET /api/chat`, a ready open line is in `motion` (not `mine`) with its `ready` time and a `jump` to the first reply at or after it; a ready line with no reply yet has `ready` and no `jump`; an open line without `ready` and a done line are as they were; the reader keeps `ready` on an open line only and drops one that is not a positive whole number.

Not held: the page does not draw a ready line yet (a later change), so no browser case exists.
