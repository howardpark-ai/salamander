### With `SALA_CHAT_SESSION` set a renamed side session lists no agent and is a session of its project: `tests/rename.sh` (Sat Nov 28th 2026)

The paths guarded: on an installation with one front agent, renaming a side conversation listed it as a new front agent and put a role on its row; kept as a side session instead, it would have shown no unread count.

Covered: the plan and the real run make no stackshot call, also with a project record that cannot answer; the side record ends as it does with the setting unset (moved to `side/retired/`, no earlier-name line, the marker with it, the row's side fields cleared); the row gets the project and `no_role=1` and no role; the project comes from the record, else from the origin's row; with neither the rename is refused in its plan and in the run, nothing renamed; the unregistered-session watch posts nothing about the renamed session. The setting unset is covered by the side cases before.

Not covered, and why: the real stackshot server (the client is a stub); the web list and unread count themselves (`web/tests` read the `no_role` row as before); a move of the record that fails on the filesystem (it prints a warning, the session is renamed already).
