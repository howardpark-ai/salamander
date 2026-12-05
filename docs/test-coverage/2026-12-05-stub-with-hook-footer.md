### The chat also hides `No response requested.` followed only by the Stop-hook footer: `web/tests/test_chat_thread.py`, `web/tests/test_unread_chat.py` (Sat Dec 5th 2026)

Why: a Stop-hook check makes a session append a `Write-up:` / `Board:` footer to its reply, so the stub reached the chat as `No response requested.` plus footer lines and the exact-text hide missed it. `chatkeep.is_stub` is the one rule; the thread and the unread count both read the Keeper, so both follow it.

Held: the stub with a `Board:` line, with `Write-up:` and `Board:` bullets (`- <id>: no change|updated, <reason>`), with blank lines or an empty `Board:` shows nothing and counts 0; the stub with any other word (before, after, between), a bullet with no `Board:` line above it, a lower-case `board:`, a bullet of another shape, or the stub in the middle of other text still shows and counts.

Follow-up: the rule accepts only the known footer shapes. `Write-up:` hides only as `none` (end of line, or `,`/`:` and a reason); `Board:` hides only as `no change` / `updated` (same ending) or bare with `- <name>#<n or n>: no change|updated, <reason>` bullets below. A real answer on a `Board:` or `Write-up:` line (`Board: <answer>`, `Write-up: lesson saved`, `Board: nochange`) or a malformed bullet shows and counts. Held in both test files; the module docstring no longer says the hidden reply is exactly the stub.
