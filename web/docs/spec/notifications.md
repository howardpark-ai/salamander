## Notifications

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_push.py`, `test_push_ui.py`, `test_push_tap_ui.py`, `test_push_withdraw.py`

A browser can be told when there is something to see: **Notifications** in the sidebar's Settings box, then Allow when the
browser asks. It is per browser: turn it on in each one that should be told (on Android, in the installed web app or in
Chrome; on iOS only the installed web app has push at all). The same switch turns it off.

**In the Android app.** Android's web view has no push, so a native Android app that shows sala has to receive it
itself. The same switch then controls the app's notifications: over the app's page bridge (`window.salaApp`) the page
asks the app for a Web Push subscription made for this server's key, and registers it like a browser's
(`static/v3-push.js` documents the messages). The app gets one from Google's push service through
[UnifiedPush](https://unifiedpush.org)'s embedded FCM distributor, so the server sends to it as to any browser and no
account is needed. An app that does not answer the bridge shows no switch.

**One ring a phone.** When the app registers, the server drops the subscriptions that may be a phone browser's, and
while the app has one it saves none from a browser on an Android phone: that browser's switch reads off, and a press
says the app already notifies. Desktop and tablet browsers are left alone. A subscription saved before devices were
marked cannot be told apart, so the app's registration drops those too; a desktop browser saves its own again the next
time a sala page in it loads or comes back into view. The server knows an Android phone browser by its user agent, so
it counts every Android phone as one, and a phone browser set to ask for desktop sites as a desktop.

What is sent:

- a new decision or step on the **Your move** list: a new item, or a new question or step on one already there, one
  notification an item. A note on an item, or the same question coming back while the item stayed on the list, sends
  nothing;
- **replies**: in the chat session, one ring a turn, on the final reply of a finished turn (a pre-answer too); the
  progress lines and other messages written on the way stay silent. Question cards (the notification shows the
  question's first line) and sent files ring as they are drawn. The owner's own messages and what the chat view keeps back are never sent. In any other session, only
  the **final answer** to a turn the owner typed, never a pre-answer or a progress line. One notification a conversation,
  a newer message replacing the older. Who started the turn decides, never the words of the reply: a reply of a turn the owner did not start (a peer's
  message, a notice, a background task's result) sends nothing unless it opens with the urgent mark `[for <owner>] urgent: <reason>`; it stays in the chat as a
  waiting row. A reply of a turn the owner typed, and of a scheduled turn, sends as before;
- the reply to a **scheduled turn** (`[scheduled-turn]`).

Replies ring only for a session sala has registered: one with a live row in its session registry
([session-registry.md](../../../docs/session-registry.md)). Any other Claude Code run on the machine (a throwaway or
headless run, or one started by hand) rings nothing, and its turns are not written to the chat store; `sala adopt`
registers a hand-started one. A name or tmux session alone registers nobody (*Which session a run is* there). With `SALA_SESSIONS=off` no new session is registered, so a new one rings nothing.

**A replaced message changes its notification.** When the chat session replaces a sent message whose notification is still out (`--replaces`, *The chat session*), the notification is sent again under its tag, without sound, with the new message's first line; a replacement that rings by itself is not sent twice. Only with the preview set to the first line, and not in quiet hours or while a page is visible (then at a later round).

**A handled notice leaves.** When an item goes off the Your move list (answered, step ticked, withdrawn, completed,
parked) on any device, its notification is withdrawn, and the item rings again if it comes back. An item is off the list
only when its board was read and does not hold it. A reply's notification is withdrawn the same way once the owner has opened that
conversation on any device (`POST api/read`; a session seen for the first time has its marker without anyone reading it, which withdraws
nothing). The Android app gets a message that shows nothing and closes the
notification; it replaces the notification where the push service has not delivered it yet (a `Topic`, four at a time).
An app that shows every message is sent no such thing, so it takes an app version that says it can. A browser may not
receive a push and show nothing, so it is sent none either: it closes handled notifications when a sala page in it is
open, and with the next push that shows one (`GET /api/push/gone`).

A tap opens the item or the conversation. An item opens inside the page, in the Board view, so the left rail (wide) or the tab bar (phone) is there and the chat's
thread is not read: the notice's `url` is `board?/<board>/items/<n>` (`notify.shell_address`). A push subscription made from a page on another origin than the board's
gets the message with `board` and `item` instead, as that page cannot frame the board. A subscription that comes through the board's proxy (it carries the trusted-proxy key, [*Hosts*](hosts.md)) counts as the board's origin, and replaces what was stored for that browser or app. Nothing but a withdrawal is sent while a sala page, the full-size terminal included, is visible
on any device (the owner's visible page says so every 10 seconds and is forgotten 25 seconds after it stops; a deploy waits for it too,
*The quiet wait* in CONTRIBUTING.md). A page does not repeat it while its stream is up: the open stream stands for the deploy, and
before a notification goes the server asks it over its stream and waits up to 5 seconds for the answer, which a page that lost its network
cannot give. What was already
there when notifications were turned on is not sent; a board that could not be read then, or that is added later, is
treated the same way the first time it is read.

The settings are lines in `~/.config/salamander/config`, read again each time, so a change needs no restart:

| Setting | Values (default first) |
|---|---|
| `SALA_PUSH_YOURMOVE` | `on`, `off` |
| `SALA_PUSH_REPLIES` | `chat` (as above), `mine` (the chat session too sends only final answers to turns the owner typed), `all` (every final reply of every registered session), `off` |
| `SALA_PUSH_SCHEDULED` | `on`, `off` |
| `SALA_PUSH_PREVIEW` | `line` (the first line), `kind` (only the kind of event; no text leaves the machine) |
| `SALA_PUSH_QUIET` | `off`, or quiet hours `HH:MM-HH:MM` (e.g. `23:00-07:00`) in `SALA_TZ`'s zone. What happens inside is sent once, combined, when they end |

It is standard Web Push (RFC 8030, 8291, 8292), so it needs no account with anyone: the server makes its own VAPID key
pair on first use (`push-vapid.pem` in the state folder, mode 600; only the public key is ever given out), keeps the
subscriptions beside it, drops one the push service reports gone, and sends each message encrypted to the browser through
the push service that browser uses. The machine needs to reach that service over https. The log has a line for each new
registration, send and failure, never the text or the address.

## Sessions on another machine

One sala-web notifies for replies of sessions that run on other machines, each with its own sala-web.

On each **session machine**, `SALA_PUSH_EVENTS_KEY_FILE` names a file with a secret of its own, not the peer key's. It opens
`GET /api/push/events` and nothing else: every other route and method gets 403. The answer says that a reply came, in which
session and when: ids, the kind (reply or scheduled), the session's name and the time, no word of the reply. Unset the
setting and the read is refused.

On the **page machine**, `SALA_PUSH_VMS_FILE` names a JSON file, read at every tick; unset, nothing is asked:

    {"vms": [{"name": "vm-a", "url": "http://127.0.0.1:18443", "key_file": "/path/vm-a.key"}]}

- `url` is the local end of a forward to that machine's sala-web; only a loopback address is taken. `key_file` holds that
  machine's events key.
- Which replies ring is that machine's rule, the same as here, under this side's `SALA_PUSH_REPLIES`; scheduled replies,
  preview, quiet hours and visible pages are judged here. The notification's words are written here: the session's name and
  "New reply". The push key and the subscriptions never leave this machine.
- Each machine is asked on its own. A reply rings once, over a restart of either side or an outage; one older than 6 hours
  rings no more.
- A tap opens `s/<agent id>?host=<name>`, or `chat?host=<name>` for that machine's chat session.
- A machine rings five times a minute at most and a session there once in 30 seconds; what is over waits. A reply timed
  more than five minutes ahead is refused. The title is the session's name when it holds only letters, digits, `_`, `-` and
  spaces, else the machine's name.
- Not covered: Your move items of that machine, and withdrawing its notice once the conversation was opened.
