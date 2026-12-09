### The in-place model suite ends the asker's turn when the runner says it waits (Thu Dec 10th 2026)

Test only, no change to the product. In `tests/modelinplace.sh`, the section "the asking session, from the queue's runner" marked the pane busy, started `( sleep 4; regstatus … idle ) &`, then ran `sala model` with `SALA_OP_ID` and `SALA_OP_FROM` set to the pane. On a loaded hosted runner `sala model` took longer than 4 s to reach its first look at the pane, so the pane was already idle: the runner never printed "the asking session is still in its turn", never waited, and the check for that line failed. The switch itself had worked in place (same process, `haiku/low` recorded), so the product was right and the test's clock was too tight.

**What moved**

1. `tests/modelinplace.sh`: the command's output goes to a file, and the background step that ends the turn polls that file (`waitfor`, with the suite's load factor) for the line "the asking session is still in its turn", then marks the pane idle. The turn now ends only after the runner has said it is waiting, so the check still proves a wait, however slow the start.
2. Not changed: the assertions (the waiting line, "switched in place", same pid, same start count, settings as before), `SALA_MODEL_INPLACE_ASKER_WAIT=20` (the runner's own deadline starts when it says it waits, and the pane goes idle right after), and the second check (another asker's busy pane is not waited for).

**Checked**

With a 6 s delay put in front of `sala model` for both versions: the old suite failed on that check ("asker wait", the first line of the log, no waiting line), the new one passed (124 s). Unforced, the new suite passed 3 times in a row.

**Not covered.** A host slow enough to push the runner past `SALA_MODEL_INPLACE_ASKER_WAIT` after it says it waits is not forced; the pane goes idle at once then, so only a stalled poll would matter.
