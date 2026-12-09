### `sala chat delivered`: was the hand-off's reply drawn (`lib/chatdelivered.py`, Wed Dec 9th 2026)

A new read-only verb of `sala chat`. For each message id a hand-off carried (`m-1a2b3c4d`), it says whether the reply that carried the peer's answer was drawn on the owner's chat screen, and when. Nothing the owner sees changes; no file is written.

**What moved**

1. `lib/chatdelivered.py` (new): finds the session's current transcript the way `sala sessions transcript` does, reads it once through `stripfacts`, takes the digesting turn's first reply with words (the strip's rule) and looks it up in the drawn log (`chatrendered.drawn_lines`). States `unknown`, `waiting`, `answered`, `drawn`; text and `--json` output; exit 2 for a wrong call.
2. `lib/chatlog.py` hands the verb `delivered` to it; `lib/chat.sh` usage and `bin/salamander` help name it and pass the registry and projects paths.
3. `stripfacts.read_walk` (new): one uncached read of a transcript that also hands on the walk's `sent` and `replied`, which `facts()` does not carry.
4. `stripsource.py` takes its logger by name (`logging.getLogger("sala_web")`, the logger `apphelpers.log` already is) instead of importing `apphelpers`, so the strip's modules load with no third-party package.
5. Docs: `docs/subcommands/680-chat-log.md`, `docs/sala-guide-for-ai.md`, `web/readme/185-chat-delivered.md`.

**Tests**

- `web/tests/test_chat_delivered.py` (new): each state (unknown, waiting, answered with and without a written reply, drawn with the time in the owner's zone); a reply written before the peer's answer, a stub reply skipped for the next one with words, a launch of two messages answered only when both replied; the rotated log copy and the first draw time; the text and JSON forms, order and a repeated id; wrong calls (shape of an id, none, 51, no session, an unknown, an ambiguous or a missing registry, an unknown option); a session with no transcript here; no writes (the state folder, registry, transcript, `lib/` and `web/src` the same before and after) with the command run under `python3 -I -S`.
- `tests/chat.sh`: the dispatch, the help and the exit codes of `chat delivered` through `bin/salamander`.

**Real-transcript fixes (shared with the in-progress panel).** `stripfacts._MSG_ID_OF_RESULT` no longer needs a word boundary before `message id` (a Portal result holds a literal backslash and `n` right before it), and `_reply_to` also reads the `[stackshot message]` line within the first four lines of a peer line (the CLI writes a lead line and a `from:` line first). The panel pairs more hand-offs with these: on one real 350 MB transcript, in the 24 MiB window the panel reads, matched sends went from 0 to 6 and peer replies from 0 to 14. A duplicate id pairs with its first send and first reply. Tests: `test_chat_delivered.py` has a real-shape group (literal backslash-n result, three-line peer header, string result, a body line saying `re m-...`, an id sent twice, a send older than the window reading `unknown` with a stderr note).

**Not covered.** A transcript over 24 MiB reads only its end: an older send is `unknown` (the note on stderr says so). A real session's registry and projects folder are not read (the registry and the transcripts are made up). A conversation that moved to a new transcript after the hand-off is not followed. The facts cache of the web app is in another process and is not shared: the command reads the transcript once.
