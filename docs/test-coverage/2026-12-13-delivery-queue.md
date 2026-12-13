### One hold decision for a written reply (Sun Dec 13th 2026)

Display only (the chat thread, the in-progress panel). Three places held or released a written reply, each with its own copy of the rule and its own clock: the chat's causal rule (`chatcausal.groups_from`), the strip's gate (`stripproject._gate`, `_free`, `_passed_before`) and the pin at the bottom of the newest page (`chatthread._pins`). They could disagree. A reply written at 03:19 while the chat's last message was an answer was held; the owner typed at 03:22; the chat then drew the reply ABOVE his message, in its file place.

**What moved**

1. `web/src/sala_web/deliveryqueue.py` (new, pure): `decide(reply, ctx)` returns deliver, hold or drop with a reason and a place (`in_order`, or `after_prompt` when the owner's newest message is newer than the reply). Rule order: no words, drawn, passed, hooks not passed, pressed or urgent, gate. `head(queue)` is the one held group a press may draw.
2. `chatcausal.groups_from`, `stripproject._row` and `chatthread._pins` each build the facts and ask `decide`. `_gate_open`, `_urgent`, `stripproject._gate`, `_free`, `_passed_before`, and `readyauto.last_is_open`, `gate_open`, `row_urgent`, `ask_by`, `label_of` are gone. `readyauto` keeps the urgent mark.
3. A reply released by his next message is recorded in `Drawn.late`; the thread page puts it right below that message (`chatthread._below`), or pins it at the bottom of the newest page when the page lacks it. The set of drawn replies is unchanged, so the unread counts, the notices and the kept lines see the same replies as before.
4. The press order is one queue: `chatpage.assemble` marks the oldest `answer-ready` row `pressable`, the press route refuses another with 409, and `static/app.js` no longer works out the oldest row itself.

**Tests** (made-up transcripts)

1. `test_delivery_queue.py` (new): the decision matrix; the 03:19 / 03:22 replay on a page that holds both and on one that holds only the reply; a source check that exactly one `decide` exists and no old gate function is left.
2. Changed to the new order (a released reply is drawn after his message): `test_chat_hold_marked.py` (three tests), `test_chat_press.py`. `test_chat_causal.py` keeps its own old-rule reference for the growing-transcript comparison. `test_answer_gate.py` keeps the urgent mark, `last_message` and `first_at_or_after`; its gate tests moved to the matrix.
3. Browser tests that read the pressable row (`test_chat_press_ui.py`, `test_chat_onit_ui.py`, `test_chat_pinned_ui.py`, `test_chat_layer_ui.py`) run in CI only.
