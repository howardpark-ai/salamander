# A reply that is only the label and the footer is not drawn (2026-12-14)

Why: a turn the owner did not start can end in a reply that is the reply-class label plus the closing Write-up / Board / Page notes and nothing else. The page cuts the label and the footer off, nothing is left, and the cell was still drawn with a time and a copy button. `chatkeep.is_stub` only knew the "nothing to tell" first line with a tiny footer.

Rule: `chatturns.is_empty_body` (the Python twin of `splitFooter`, `chatturns.split_footer`) says nothing is left; `chatkeep.is_void(text, by)` is the one question every reader asks: the stub in any turn, an empty body in a turn the owner did not start. A turn he started draws as before.

Places that ask it: the Keeper (chat view, plain view, kept line), the causal rule (`chatcausal._candidates`, the digest-less turn, `drawable_from`), the strip's void mark (`stripfacts`), the push text (`notify.first_line`), and the record's delivery rows (`chatrecord.delivery_event`, so live capture and backfill agree; a reply that names inbox items keeps its row).

Held in `web/tests/test_chat_empty_body.py` (the shapes, the agreement with `splitFooter` run in node, Keeper, strip, push text, live capture), `test_chat_record.py` (backfill), `test_chat_causal.py` and `test_push.py` (the drawn-by-the-causal-rule case).

Not changed: the stored text, the copy button, the transcript, `splitFooter()` in the page, and replies of a scheduled turn in the plain view (it shows every row of one by its own rule).
