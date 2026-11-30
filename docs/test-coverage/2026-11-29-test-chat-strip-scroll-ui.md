### The chat strip keeps its scroll and its open row through a read: `web/tests/test_chat_strip_scroll_ui.py` (browser), new; `test_chat_group_words.py` follows (Sun Nov 29th 2026)

The cause: `paintChatStrip` drew both lists again at every read of `api/chat`; `SalaAnswerFrame.strip` takes the done rows out of the first list while it works and a layout read in between (the keep-place scroll of the thread) cut the list's scroll to the short list's, so a list scrolled down jumped back to near the top a moment after a read. Now a read with the same data draws nothing (a key of what is drawn from), and a read that changes a line puts each list's scroll back.

Kept (`test_chat_strip_scroll_ui.py`, a headless Chromium at 390x844 and 1280x800, CI only): with eight done lines and fourteen "On it" lines, the first list scrolled to its middle with an answer row open, a read with the same data keeps the scroll, the open row and the same row elements; a read with a changed done line and one with a new move keep the scroll and the open row; the second list keeps its scroll and its rows through the same two reads.

Changed: `test_chat_group_words.py` reads the language hook's new form (it clears the drawn key before it paints).
