### A strip row closes when any reply of its turn is drawn: `stripproject.py` (Tue Dec 8th 2026)

Nothing calls the projection for display yet and `app.py`, `stripfacts.py` and every switch are untouched, so nothing he sees changes.

A replay over real data found a row stuck in "arrived" until the 24 hour keep time. `_row` took only the first reply of the digesting turn at or after the work's end and looked only at that one for "drawn". When the chat view drew a later reply of the same turn, the row never closed. Two shapes seen: a turn with two replies seconds apart where only the second is drawn, and a notice-started turn whose first reply is never drawn while a later in-place answer to the same message is.

Now a row closes when any reply of the digesting turn written at or after the work's end is drawn. The row's `answer` is the earliest drawn of them (by draw time) and `since` is that draw. While none is drawn the row is "arrived" and its `answer` is still the first such reply. A reply written before the end never counts. The row states, the aged close and the keep time are unchanged.

Tests in `web/tests/test_strip_project.py`:
- `test_only_the_second_reply_of_the_turn_is_drawn_and_the_row_closes`: two replies, only the second drawn; arrived before the draw, closed at it, gone after the keep time.
- `test_the_first_reply_never_drawn_and_a_later_reply_drawn_closes_the_row`: notice-started turn, a later in-place reply drawn.
- `test_no_reply_of_the_turn_drawn_leaves_the_row_arrived`: nothing of the turn drawn; the row stays arrived with the first reply as answer.
- `test_a_reply_drawn_before_the_end_does_not_close_the_row`: an early draw of a reply written before the end does not close it.
- `test_when_several_replies_are_drawn_the_earliest_draw_names_the_answer`.

All earlier cases pass unchanged.
