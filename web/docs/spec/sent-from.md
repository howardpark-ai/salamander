## Where a message was sent from

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_client_record.py`

For each message the owner sends from a page (`POST /api/outbox/<name>`, and an edit of one), the server reads the request's `User-Agent` (and the `X-Sala-Build` header `waiting.js` sends: the `sala-web-version` the page was loaded with) and names the client (`clientkind.py`, `client_from_user_agent`): `android-app` (the app's WebView agent ends in ` salaapp/<version>`), `mobile-web` (an Android, iPhone or iPad browser), `pc-web` (any other browser) or `unknown` (no agent, or a script). One thing follows.

- The session is told. A known client's message is typed with one line after it, `<system-reminder>sent from: Android app 0.5.2</system-reminder>` (labels: `Android app <version>`, `mobile web (Chrome, Android)`, `PC web (Chrome, Windows)`, each with `, web build <id>` when the page sent one). A sent message's line ends the label with `; msg <n>`, the number of its line in the chat store (an edit has none): the `UserPromptSubmit` hook pairs the terminal's copy with that line by the number, also when Claude Code has wrapped a paste, stamp included, in `<pasted_content>` tags, so the message is never stored twice. The page, the chat record and search cut a system-reminder from the text, so he never sees the line, and the outbox list the page reads has the text without it. An `unknown` client's message, a `!` command and a message that starts with `/` get no such line: the session is never told a guess. A chat page message that starts with `/` is typed with a blank braille mark in front (`slashesc.py`), so the session reads it as text and never runs it as a command; every reader takes the mark off again.

A browser that is the app's WebView of a version older than 0.5.2 sends no token and reads as mobile web. `tests/test_client_record.py` holds it, with real User-Agent strings.
