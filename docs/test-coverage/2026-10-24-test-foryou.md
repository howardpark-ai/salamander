### `web/tests/test_foryou.py` and `web/tests/test_foryou_ui.py`: new, 40 and 19 (Sat Oct 24th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

stackshot's For you list at the top of the items sheet, with Seen and Watch | Mute (`web/README.md`, *For you*;
`docs/stackshot-contracts.md`, interface 22). Neither of the rule's losses applies to a read-only list with two small writes, so the
checks kept guard what a wrong answer costs: a row the user never sees or cannot get rid of, a flag set on the wrong item or on none,
a refusal shown as a success (or a harmless 404 shown as a failure), a trace or the token on the page, a value that reaches stackshot unchecked, a layout that jumps or
overflows on a phone. Server (`test_foryou.py`, stackshot a fake on 127.0.0.1, `fake_stackshot.py`; conftest points the token and
URL at missing files otherwise): the row's fields and what is dropped (no number, a bool for a number, nothing to say, a `url` that is
not http(s), an `item` that is not `<word>#<number>`, text cut, only a real `true` urgent), the list parse (order kept, bad rows
dropped, only `{board#N: watch|mute}` flags, the 200-row cap, an answer that is not the list refused), the two confirmations read
loosely (no `rows` in a seen answer, no `flags` in a watch answer, gaps filled from what was asked), every value that goes out
(entry number or `all`, `board#N` or its number, the three states, no extra fields, the sender always `sala-web`), a plain sentence
for each stackshot status (403, 404, 400, 401, unreachable, no token, a multi-line or long message not passed on), the list at once
and then filled, one read a minute however many pages ask, a failed read keeping the last list with a plain error and clearing it on
the next good read, no token and an unreachable server dialling nothing, Seen for one entry and for all changing the cached list at
once without another read, a seen call before any read, a bad seen or watch never reaching stackshot, every refusal of stackshot a
plain sentence that changes nothing, the flag for the item by `board%23N` and by the bare number, a watch answer without flags
merged into the ones we had, the origin, content-type and size guards on both POSTs, and the token and address in no response and no
file. Page (`test_foryou_ui.py`, headless Chromium, the real app against the fake, sessions, overview and board items stubbed): the
section first in the sheet with a row per entry (what, item, project, when with the time in the `SALA_TZ` zone on hover, Open to the item's page in a
new tab, Seen, the urgent word and edge, Watch | Mute only for an entry with an item, watching pressed by default), the session's own
items still below it, the dot on the chip with the count in its label, the empty line the same height as the loading line (the
sheet does not move when the answer lands), Seen taking one row only after stackshot answered and the focus going to the section's
title, Mark all seen, a slow answer disabling the button so a second tap sends nothing, Watch / Mute setting the flag at stackshot
(the same state again sending nothing), the muted line with Unmute (`default`), flags set elsewhere showing on their rows and a
muted item with no row still listed, a failed read in plain words with the session's items still there, a refusal of Seen or of
Watch | Mute in plain words with the row still there and the next good action clearing it, the chip not moving when the dot comes
and goes, the section at 390, 760, 1024, 1280, 1400, 1600 and 1920 px (nothing wider than the sheet, no button cut, no sideways
scroll, the sheet inside the screen, touch-sized buttons on a phone, every control named), and AA contrast of the buttons, the tag
and the text in both themes with the pressed button told apart by weight. A Seen for an entry stackshot no longer lists (404:
a double tap, or seen on another page) takes the row away with no error, on the server and on the page. Not checked: a real stackshot
answer to any of the three calls (the shapes are taken from the description of stackshot's calls, and the fake is the only
stand-in; nothing here called a live stackshot), the refusal text of stackshot's 403 on another machine, and a Seen racing a background read that started before it (the
list can show the seen row again until the next read, at most a minute).
