### The v3 page is the page at `/`, and `/v3` is a redirect: `web/tests/test_v3_shell.py`, `web/tests/test_addresses.py`, `web/tests/test_chat_view_address.py`, `web/tests/test_chatpage.py`

The cause: the new page lived under `/v3` and `/` was a 302 to it, so every link, address and the installed app's start went through a prefix and a hop. Stage 1 serves the page at `/` and at every view's path, and makes `/v3` and `/v3/<path>` a relative 302 to the unprefixed path (query kept). The old page stays served at `/old/` (no redirect), linked from nowhere, until stage 2 deletes it with its tests.

New:
  - `test_v3_shell.py`: `/` and every view path serve the page with `data-ui="v3"` and the right `<base>`; no link of it starts with `v3`, `old`, `/v3` or `/old`; `/v3...` is a relative 302 (checked under a path prefix) to the unprefixed path with the query kept, and following it gives the page; the manifest's start address opens the page with no redirect; the menu has no row to the old page and its i18n word is gone from both tables; `/old/...` still serves the old page and the served page carries no link to it.
  - `test_chat_view_address.py`, `test_addresses.py`: the same checks for the chat view (`/chat`), `/s/<chat session>` being the plain view, and the address script reading an old `v3/` link as the same view.

Changed: `test_chatpage.py` (`/chat` serves the page instead of redirecting to `v3/chat`); the `/v3`-prefixed addresses of the v3 browser tests are the unprefixed ones.

Not covered, and why: the old page and its tests are not touched (stage 2 deletes them); a live reverse proxy with a path prefix (the redirects and the `<base>` are checked by URL joining).
