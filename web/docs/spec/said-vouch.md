## Said vouch

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_vouch.py`

The board lets a front agent's relay of the owner's words lift a wait only when the words are proven to be typed by him. The board cannot read a transcript; sala-web can, so it
tells the board over sala's own key (`vouch.py`).

- **What is vouched.** For each live front agent (the roles map says `front`; a Slack agent is left out) a message the owner typed, as `chatturns.classify_user` says (the chat view's rule: not a line sala typed, a peer's message, a task
  notice, a hook's or sdk prompt, nor a `!` command), of at most 4000 characters and at least 8 that are not spaces, and not older than 15 minutes. It is posted as `POST /client/said-vouch`
  `{"sender": "sala", "agent", "text", "ts"}` with the message's own time in epoch seconds. A message vouched twice is harmless (the board keeps one entry).
- **To whom.** Only the board address the other calls use (`client.url`), with sala's pass (`formpass.py`; with no pass nothing is sent: the machine token is never used for this call).
- **When.** The transcripts are statted every 4 seconds and only a file that grew is read, from a byte offset kept for it, so a message is vouched within about 10 seconds. The front list is read on each cycle.
- **State.** `$XDG_STATE_HOME/salamander/said-vouch.json` (`SALA_WEB_SALA_STATE`) holds, per agent, the transcript's file name, the offset read and the last uuids vouched: no text. After a restart nothing is replayed.
- **The switch.** `SALA_WEB_SAID_VOUCH=off` (environment or sala's config file); on by default.
- **When the board does not take it.** A 404 (the endpoint is not live), a 5xx, a network error or no pass: the message waits and the task backs off 30 s, doubling to 10 minutes, and goes on when the board answers; a 403 the same; a 400 skips only that
  message (no wait; the other messages and agents go on in the same cycle). The page and the rest of the app are never held up.
- **What is logged.** One line per cause (the status, or "not reached", or "no pass") until a call succeeds, in the service's journal. Never the text, the pass or the address.

`tests/test_vouch.py` runs it against a stand-in board and key script.

