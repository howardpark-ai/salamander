### `tests/boardseam.sh`: new, 61 (the board seams and the sweep, Thu Oct 22nd 2026)

The parked question's two seams filled with stackshot's shell verbs (`contrib/question-board.py` with `question-board-file.sh` and
`-answer.sh`; `lib/question.sh` `qs_seam`). The client is `tests/fake-stackshot-client.py`, which refuses what the real `post
question` and server refuse (over 5 lines or 8,000 characters, an ask over 240 characters or with `;` / ` · ` in the Decide part,
options not 2 to 6 or not exactly one recommended, a label over 40 characters), so a script that would be refused by the board is
refused here. The checks guard that a parked question reaches the owner and that only the owner's decision resumes it: the default wiring
(no client → the post path, as before; a client at `SALA_STACKSHOT_CLIENT`, at the default checkout path, or named in the config
file as a plain assignment → the board scripts; an explicit seam wins; `off` disables); the filing call (project and its override,
subject, request id = question id, sender = the label, the exact ask, one `--option` per option, the recommended one, the text on
stdin); a second filing reaching the client with the same request id and sender and getting the same item; the option mapping
(a `(Recommended)` label, a Bash call as Yes / No, two questions, a multi-select, a label with `=` or over 40 characters → no
buttons); the board's limits met by the script (a 9,000-character question cut with the pointer line, eight questions, `;` and
` · ` and `done:` in the question, the ask within 240 and the subject within 80); the answer seam (a decision by label and by the owner's words, two questions, a Bash yes; a comment, no answer, an empty one, a decision that is no option, free text, an unreachable
client and an item-less question all leave it parked, the reason logged); a client refusal (the run still parks, `filed` stays
empty, the sweep files it again to the same item); a key in a question masked before the client sees it. A question the board will not take is never left unannounced: the count of failed filings (the hook's try first), no post at the
first two, one at the third naming the reason, the question and the answer command, never a second while the sweep keeps trying, the
count cleared when the board comes back; `SALA_QUESTION_FILE_TRIES=1` and a timeout (exit 124) worded as no answer in time. The
sweep in the watch tick (`watch --questions` with stub `systemd-run` and `systemctl`): no questions directory or only finished ones
launch nothing and call no client; an open question with a decision launches `sala-auto-qsweep` once (RuntimeMaxSec) and the run
resumes; the next ticks inside the interval, a sweep still running and `SALA_QUESTION_SWEEP_EVERY=0` launch nothing; a launch
that cannot start does not fail the tick. Not checked: the real board
(no real item is filed and no real answer read), a decision click by the owner, the real `systemd-run` unit.
