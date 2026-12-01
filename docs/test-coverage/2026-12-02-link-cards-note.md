### The canvas page's readme says a link to the board's own canvas address gets no link card: documentation only (Wed Dec 2nd 2026)

Why: the chat strip's link cards (`_LINK` in `web/src/sala_web/chatpage.py`) cover a `/mockup/<n>` link of this site and a claude.ai artifact link; a link to the board's own `/canvas/<n>` address gets no card. `web/readme/170-canvas.md` now says so, and `web/README.md` is regenerated from it.

Held: nothing new. The change is documentation only; no behaviour and no test changed, and no test was added.

Not covered, and why: a card for a `/canvas/<n>` link does not exist, so there is nothing to test.
