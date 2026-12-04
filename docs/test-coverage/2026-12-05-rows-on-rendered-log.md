### Two decisions read the delivered log: `web/tests/test_chat_answered_rendered.py` (new), `tests/motion.sh` (notify-log section)

The cause: "the chat" is what the owner's screen drew (`chat-rendered.log`), but a stored "On it" row went when the transcript held a reply, and the missed-answer notice fired from the board alone. A reply the page never drew cleared a row; a notice said "probably missed" with no look at what was shown.

Now `chatanswer.answered` also needs the reply's id in the log as an `assistant` message of the session, and `sala motion notify` words the item-closed notice from it ("not delivered" when no message of the chat session was drawn since the line; the old text otherwise) and still always sends it. Where the log cannot speak (no log, a line older than its oldest entry, a session other than the chat session) the old rule stands.

Covered: the reply in the log clears the row; the transcript reply the log lacks leaves it, the file and motion.log untouched; the id as a `user`, a `row` or for another session is no delivery; a report after a poll clears the row on the next poll; no log and a row older than the log keep the transcript rule; `shown.knows`; the notice with no log, with nothing drawn, with an unrelated message drawn (still sent, old text, `--dry-run` reads like the send), with only a strip row, with a log that began after the line, and for another session; every doc and help text says "delivered log".

Not covered: a real browser report feeding a real poll (`test_chat_rendered_ui.py` holds the report; here the log is written by `chatrendered.record`), and a reply drawn under another uuid than the transcript's last reply (the page names a message by the transcript line's uuid).
