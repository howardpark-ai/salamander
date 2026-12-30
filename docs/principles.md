# Principles

What this page covers: the goals the web app's chat and in-progress panel are built to, each with its why where one is recorded and the test that checks it. Back to the [README](../README.md).

Each principle has a code `SA-NN`, the principle, a why where one is recorded and a `Test:` line. A change that conflicts with a principle is not patched: it is reopened as a question about the goal or the why. A principle no test checks says `no test yet`. The page states goals: where today's code differs from a principle, or where two principles are not yet reconciled, its `Note:` line says so. A test name is a file stem: `test_foo` means `web/tests/test_foo.py` exists (`web/tests/test_principles_scenario.py` checks this page).

## SA-01 An unanswered message shows as a row

A message the user sent that is still unanswered always shows as a row under in-progress.
Why: what is pending must not be missing from the panel.
Test: no test yet
Note: not yet reconciled with today's code. The panel lists the answers promised in the chat and the replies held back from it, so a sent message that got neither has no row.

## SA-02 The panel is right as a whole

The in-progress panel is correct as a whole: what belongs in it appears, and what is done leaves it.
Why: rows that should rise did not and rows that should fall did not.
Test: no test yet

## SA-03 Messages do not pile up while the user is away

While the user is not looking, at most one message is left in the chat. The rest wait in the panel, and a tap on one starts a turn on that item. Only urgent items arrive at once.
Why: too many messages must not pile up unseen.
Test: test_chat_hold_marked
Note: the tests cover the held mark and the urgent mark. No test yet counts the messages left while the user is away. What counts as "away" is not settled against SA-09, which decides by the last chat message instead.

## SA-04 Urgent is narrow

Only two cases are urgent: a job with money or a deadline within the hour, and a system that was running and stopped. The session writes "urgent" and the reason.
Test: test_answer_gate, test_chat_hold_marked
Note: not yet reconciled with SA-10, which sends a decision needed within the hour straight to the chat.

## SA-05 A quick answer goes at once, a longer one waits on a row

A direct answer goes to the chat at once. An answer still being prepared waits on a row in the panel, and a tap on it sends it to the chat.
Test: test_chat_onit_ui
Note: whether a tapped ready answer is sent as written or written fresh (SA-16) is not settled.

## SA-06 Only two cases add a row on their own

The app adds a row without being asked in two cases only: a message with no answer, and a hidden answer that has no ready row. The app itself does this, not a session.
Test: no test yet

## SA-07 The panel is rebuilt from facts the app holds

The panel is built from the facts the app itself holds, not from stored guesses.
Test: no test yet

## SA-08 An answer reaches the user and the chat does not pile up

An answer to the user's message must reliably reach the user. Its state (being prepared, ready but not yet delivered, delivered) and the place to find it must be clear and predictable. The chat must not fill with messages until it is hard to read. A quick answer goes to the chat at once, or a ready row waits in the panel for a tap. When a board item is created, the chat says so.
Why: the user should not have to keep checking another place to see the whole picture.
Test: test_promise_panel
Note: the test covers a promised answer keeping its row until its message is drawn, a held reply having a row to open it, and a row removed because the owner asked. It does not check that the chat reports a created board item.

## SA-09 The last chat message decides where the next goes

If the last chat message is the user's own, or a pre-answer (a message that only says an answer is being prepared), the next message goes straight to the chat. If the last message already went straight, further ones queue as ready rows in the panel.
Test: test_answer_gate

## SA-10 The writer labels a message as a pre-answer or an answer

The session that writes a chat message labels it a pre-answer or an answer when it sends it, through a harness, so the app does not only judge it afterwards. A turn that handed off work or gave a partial answer counts as a pre-answer. A decision needed within the hour always goes straight to the chat.
Why: the gate in SA-09 cannot work unless the writing side labels the message.
Test: test_replylabel
Note: the last sentence is not yet reconciled with SA-04.

## SA-11 What a row does

Four goals for the ready row: it disappears as soon as its answer is drawn in the chat; its first line, about 60 characters, shows; it stays as it is until the user taps it; only items that come from the user's own messages notify.
Test: no test yet
Note: today an answer left unanswered for a day becomes a question on the user's list, so "until the user taps it" is the goal and not yet true.

## SA-12 No time limit the user never set

The panel assumes no fixed time limit (such as 3 or 24 hours) that the user never set.
Test: test_promise_panel
Note: no row leaves on its age. One time limit is left, and it is not the panel's: a promise open for an hour (unless the config says otherwise) alerts the lead of the session's project, once.

## SA-13 One clear source of truth for each thing

The panel, the chat record and the board are each their own source of truth, defined clearly. How a user's message starts work is defined step by step, as a flowchart.
Test: no test yet

## SA-14 The chat is an entity with its own record

The chat is its own entity with an absolute record, as a session has a transcript: a delivery queue whose messages are really delivered to the chat, and a transcript of what was really shown, which holds the delivered messages and the user's prompts. The transcript is one source of truth.
Test: test_chat_record

## SA-15 The answer to the prompt comes first

After the user's prompt, the answer to that prompt comes first and the message that was waiting comes below it as a summary.
Why: a waiting message appearing above the answer feels awkward.
Test: test_delivery_queue
Note: the server does not draw a held reply once his prompt arrives (it is withdrawn, neither above his message nor below the answer). Putting a fresh summary below the answer is the session's work (SA-16), and nothing yet asks the session to write it.

## SA-16 A held result is written fresh

A held result is not delivered as written. When the user's prompt arrives, the information received earlier is read and a fresh answer is written from it.
Why: things may have changed meanwhile, and a stale answer would sound outdated, or even wrong.
Test: test_delivery_queue
Note: the owner has decided the rule itself. The server no longer replays a held result at his prompt; no code yet asks the session to write the fresh one. Whether it covers a ready row that the user taps (SA-05) is still not settled.

## SA-17 The panel draws prompts not yet filled from the chat's own record

The panel draws the prompts not yet answered from the app's own chat record.
Test: test_chat_record
Note: not yet reconciled with today's code. The panel draws the open promise records of the chat's own record, one row for each prompt that got a promise; a prompt with no promise has none.

## SA-18 Panel fixes merge as soon as they are ready

Fixes to the panel are merged as soon as they are ready, not held back.
Test: no test yet

## SA-19 A row's time says what it is the time of

The time shown on hover over a row says what it is the time of.
Test: test_chat_onit_time_label_ui

## SA-20 Row text never overlaps

The text of a panel row never overlaps. A state mark comes before the row and the time sits at the end of the title line.
Why: the row layout had overlapping texts and was to be redesigned.
Test: no test yet

## SA-21 A promised result is announced when it arrives

When a result the user was promised arrives (a cause found), the chat tells the user at that moment and names the cause, without waiting to be asked. Work that finishes or restarts is a result of its board item: it may be told, but no chat answer ever waits for it. A held reply that is already waiting when the user's next message arrives is still written fresh below the answer to that message, never released as written (SA-15, SA-16). So the answer is written when the result arrives and goes to the chat, or to a ready row if it must wait.
Why: after "I will let you know" the user has no other way to see the state.
Test: no test yet
