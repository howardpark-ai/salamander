### `test_a_message_whose_process_is_alive_is_never_read_as_lost` no longer fails on a slow runner (Tue Dec 8th 2026)

The test failed once in CI (a merge-group run whose shard took 803 s): the message was queued, as asserted, but the pane had been typed into once (`submitted == ["Z4"]`). The same code passed on a rerun.

Cause: a weakness of the test's setup, not a race in the sender. `queued_before` (`web/tests/test_outbox_send.py`) made its entry with `Outbox.add`, which writes a held entry, and then `Outbox.update` set it queued. The app's outbox loop runs the whole time (a tick every 0.1 s in the tests). A tick that landed between the two calls saw a held message for a live session with an idle pane, typed it, and marked it queued with the live process's pid. The state then read `queued` and the pane had one submission. The sender and `_track` are right: a queued message of a live process is never sent again, and `lost_ids` names a message only with an enqueue line and a dead process.

Fix: `queued_before` now builds the entry apart (a throwaway `Outbox`, so it has every field `add` gives) and puts it into the running outbox already queued, in one step. No held entry is ever visible to the loop. Every test that uses `queued_before` gets the same safety (the "not sent again" and "sent again once" cases, the clear case and the never-shown case). No assertion changed, no sleep changed, no test removed.

Check: with a pause forced between `add` and `update` the old helper made the test fail every time (`['Z4'] == []`); the test then passed 30 runs in a row with every core busy, and the whole file once.

Not covered: the same window in a test that calls `box.add` and `box.update` itself (none does today).
