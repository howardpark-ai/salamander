## Notifications

A browser can be told when there is something to see: **Notifications** in the sidebar's Settings box, then Allow when the
browser asks. It is per browser: turn it on in each one that should be told (on Android, in the installed app or in
Chrome; on iOS only the installed app has push at all). The same switch turns it off.

What is sent:

- a new decision or step on the **Your move** list: a new item, or a new question or step on one already there, one
  notification an item. A note on an item, or the same question coming back (even after something else was asked in
  between), sends nothing;
- **replies**: in the chat session, every message from the session that the chat view shows: final replies (a pre-answer
  too), the progress lines written before tool calls, question cards (the notification shows the question's first line)
  and sent files. The owner's own messages and what the chat view keeps back are never sent. In any other session, only
  the **final answer** to a turn the owner typed, never a pre-answer or a progress line. One notification a conversation,
  a newer message replacing the older;
- the reply to a **scheduled turn** (`[scheduled-turn]`).

A tap opens the item or the conversation. Nothing is sent while a sala page, the full-size terminal included, is visible
on any device (a visible page says so every 10 seconds, and is forgotten 25 seconds after it stops). What was already
there when notifications were turned on is not sent; a board that could not be read then, or that is added later, is
treated the same way the first time it is read.

The settings are lines in `~/.config/salamander/config`, read again each time, so a change needs no restart:

| Setting | Values (default first) |
|---|---|
| `SALA_PUSH_YOURMOVE` | `on`, `off` |
| `SALA_PUSH_REPLIES` | `chat` (as above), `mine` (the chat session too sends only final answers to turns the owner typed), `all` (every final reply of every session), `off` |
| `SALA_PUSH_SCHEDULED` | `on`, `off` |
| `SALA_PUSH_PREVIEW` | `line` (the first line), `kind` (only the kind of event; no text leaves the machine) |
| `SALA_PUSH_QUIET` | `off`, or quiet hours `HH:MM-HH:MM` (e.g. `23:00-07:00`) in `SALA_TZ`'s zone. What happens inside is sent once, combined, when they end |

It is standard Web Push (RFC 8030, 8291, 8292), so it needs no account with anyone: the server makes its own VAPID key
pair on first use (`push-vapid.pem` in the state folder, mode 600; only the public key is ever given out), keeps the
subscriptions beside it, drops one the push service reports gone, and sends each message encrypted to the browser through
the push service that browser uses. The machine needs to reach that service over https. The log has a line for each send
and failure, never the text.
