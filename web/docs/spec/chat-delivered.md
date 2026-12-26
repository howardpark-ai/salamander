## Was the reply drawn: `sala chat delivered`

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_chat_delivered.py`

A session that hands work to a peer closes its board item only after the result has shown on the owner's chat screen. The delivered log (`chat-rendered.log`, read by `sala chat log`) is keyed by the transcript's reply uuid, not by the id of the message the hand-off carried (`m-1a2b3c4d`, from the sender's tool result). `sala chat delivered --session NAME [--json] <message-id>...` pairs them. It reads the session's current transcript once and the delivered log's two files, and never writes a file or takes a lock the chat page needs (at most 50 ids a call; an id of another shape is exit 2).

The pairing is the one the "in progress" strip makes (`stripfacts.py` walks the transcript: the sender's `message id m-...` and the peer line whose header ends ` · re m-...`, or a later native cross-session message from the same peer; `stripproject.py` names the digesting turn, the turn the end of the launch landed in, and its first reply with words at or after the end; `chatrendered.drawn_lines` reads the log). `lib/chatdelivered.py` only joins them; the web package is loaded from the same checkout and imports nothing outside the standard library (`stripsource.py` takes its logger by name for that).

| State | Means |
|---|---|
| `unknown` | the session's transcript holds no sent message with this id. A transcript over 24 MiB is read from its end only (the strip's own window): an older send reads `unknown` too, and a note on stderr says how far back the read went |
| `waiting` | sent; the peer's reply has not landed |
| `answered` | the peer's reply landed; the reply that digests it is not in the delivered log, or is not written yet (or the launch sent other messages that are still unanswered) |
| `held` | that reply is not drawn, and the owner's reply-hold hook keeps it back until the owner's next turn (a not-yet-shown row of that hook's file for this conversation matches the reply: its time within 300 s, the texts equal, or their first characters, at least 20, agreeing at the start of the row's text with a short label before it allowed). `reply` is its uuid, `drawn_at` null. The sender waits on the owner, nothing is lost. A row the hook has marked shown leaves the state `answered`; a drawn reply is `drawn` whatever the file says. The file is only read: no write, no lock |
| `drawn` | that reply is in the delivered log: `reply` is its uuid and `drawn_at` the log's time |

With `--json` the output is one object keyed by id, each value `{"state", "reply", "drawn_at"}`; `reply` is the digesting reply's uuid once it is written (null before), `drawn_at` is ISO 8601 in the owner's zone (`SALA_TZ`, else the machine's own) and null unless `drawn`. Without it, one line each: `m-1a2b3c4d drawn 2026-12-09T21:50:03+09:00`. Exit 0 whenever the call worked, 2 for a wrong call, including a session the registry does not know. A reply drawn before the log began, or older than its rotated copy, reads as `answered`: an absence in the log is never proof of "not drawn". Only the session's current conversation is read. `web/tests/test_chat_delivered.py` holds it.
