### The urgent marker line is not shown in the chat view (Wed Dec 9th 2026)

Display only. A front agent opens a reply with `[for <owner>] urgent: <reason>`. The chat view took off `[for <owner>]` and left the raw line `urgent: <reason>` at the top of the reply. Detection is unchanged.

**What moved**

1. `chatturns.shown_text(raw, mark)` (new) and `chatturns._urgent_line_re(mark)`: when the owner's mark (`_mark_re`: the name, "owner", "the owner", any case, optional `:`) is followed on the same line by `urgent`, optional spaces and a colon, the whole first line is not shown when text follows. A reply that is only that line shows its reason. No urgent line, no change.
2. `chatkeep._strip_mark` uses `shown_text` first, then the old mark strip. Every shown reply goes through it: the live view, stored history and pages, the turn's progress lines (`chatthread`) and a hidden turn's marked reply.
3. `chatturns._MARK_THEN_LABEL` also reads the mark, an urgent line, then a label on the next line (`[for X] urgent: r`, `[answer]`, body), so the label is read and taken off there too. The text it hands on keeps the mark and the urgent line.
4. `_mark_re` is not changed. `readyauto.urgent_mark`, `chatcausal`, `last_message`, `kept_today`, `chatanswer.visible_reply` and the kept-line rules read the raw text as before.
5. `web/readme/180-the-chat-session.md`: one sentence.

**Tests.** `web/tests/test_urgent_marker_strip.py` (new):
- the line is not shown with text after it, in a turn the owner started and in a hidden turn, for the name, `owner`, `the owner`, the colon variant, upper case and loose spacing;
- a reply that is only the line shows its reason (with trailing blank lines too);
- the label goes with the line in every order, `split_label` reads it, and a label inside the reason's own line is not a label;
- the word urgent elsewhere, `urgent:` with no mark, another person's mark, and `urgent:` on the line after the mark are left as they were;
- an empty reason with text after it drops the line;
- a multi-block reply: only the first block is stripped, a later block that opens with `urgent:` stays;
- detection: `urgent_mark`, the mark rule, `last_message`, `visible_reply`, `label_of` and the turn's stored text see the raw reply.
`test_chatkeep.py` (1 new): the line and the reason-only reply in the chat view's read. `test_chat_causal.py` (1 changed): a marked reply of only `urgent: <reason>` still draws with the gate closed and now shows the reason alone.

**Not covered.** A mark and a label on one line before the urgent word (`[for X] [answer] urgent: r`) shows `urgent: r`: the label's split leaves the mark on its own line. A reply `[for X] urgent:` with no reason and nothing after it shows `urgent:`. No browser test: the strip is server side.
