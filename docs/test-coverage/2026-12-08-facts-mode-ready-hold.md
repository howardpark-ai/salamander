### A stored ready line holds no reply in facts mode (Tue Dec 8th 2026)

With `SALA_WEB_STRIP_SOURCE=facts` the strip rows are computed from the transcript and carry no `ready` key, so no ready row is drawn and nothing can be tapped. The chat thread still read the stored `sala motion` lines and hid the first final reply at or after each open `ready` line, so such a reply reached the owner neither in the chat nor on the panel. `chatpage.held_by_ready` now returns an empty hold when `config.strip_source()` is `facts` (the same reading `chatpage.assemble` uses). Stored-rows mode is unchanged.

`web/tests/test_chat_ready_hold.py`, on invented data:
  - facts mode, an open ready line and a final reply after it: the thread shows the reply, and so does the `replies=1` read;
  - stored mode, the same data: the reply is still held (guard);
  - facts mode, a done line and a dropped line: the reply shows, as in stored mode;
  - `held_by_ready` itself: empty in facts mode, one held reply in stored mode.

Not covered: when strip rows open or close, and the ready loop's own sending (both unchanged).
