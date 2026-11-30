### The New session form makes no front agent: `web/tests/test_new_session.py`, `test_new_session_ux.py` (Sun Nov 29th 2026)

The form's server takes only `back` (a project's lead) and `none` (a session to work with, started in the home folder); `front` is a 400 on `POST /api/spawn` and on `GET /api/spawn/suggest`, and nothing reaches sala for it. The page's own name fallback never makes a `-main`, and the agent it adds to the project is never a front one. Covered: the 400 for role `front` on both routes, the suggestion and the queued argv for `back` and `none`, the fallback name for `back` and `none` with no agent on the project (the browser check runs in CI only).

Not covered, and why: the shell path, `sala spawn --role front` with `SALA_CHAT_SESSION` unset, still works as before (the refusal is the entry above); `lib/spawn.sh`'s `--suggest-name` still answers `-main` for a front role, which only a direct caller can ask.

Changed: `web/src/sala_web/spawn.py`, `web/src/sala_web/app.py`, `web/src/sala_web/static/app.js`, `web/README.md`, `docs/subcommands.md`, `docs/test-coverage.md`, `web/tests/test_new_session.py`, `web/tests/test_new_session_ux.py`.
