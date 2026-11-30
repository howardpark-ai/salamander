### `tests/modelinplace.sh`: new, 67 (Mon Oct 26th 2026)

The in-place model switch (`lib/model.sh` "SWITCHED IN PLACE FIRST", `lib/common.sh` "THE IN-PLACE SWITCH"): `sala model` on a
pane that is idle with an empty input box types `/model` and `/effort` into it instead of relaunching it, then puts the
lane's saved defaults back. The two losses the rule names are both here. **An unsent draft**: the gate refuses a pane whose
box holds text, and the check is that nothing is typed onto it and the draft is still on the screen afterwards. **A session
or a conversation**: a busy pane must not be typed into (the dialog hangs mid-turn), an unexpected dialog must get an
Escape and never an Enter (an Enter would confirm whatever it asks), and every failure after the first keystroke must end
in the relaunch it replaced. The third thing guarded is a side effect the rule does not name but a reader would drop: Claude
Code saves each `/model` and `/effort` as the lane's **default**, so a switch that did not put it back would move every
session started afterwards; that is why the byte-for-byte comparison of `settings.json` is checked on the success path and
on all three failure paths (a command that never confirms, a default saved with no confirmation line, an effort refused
after the model had switched), why the settings helpers are checked alone (a key somebody else changed meanwhile kept, no
write when nothing differs, the atomic rename with the mode kept and no temp file left, a failed write leaving the file as it
was, an unreadable file refused before anything is typed, a file that did not exist removed again, a symlink kept a link),
and why a second lane's own `settings.json` is the one restored while `~/.claude/settings.json` is not touched. The plan
(`--dry-run`, `sala op --plan`) is checked because the owner reads it before agreeing: it must say *would switch in place* or
*would relaunch*, with the reason, and for the asking session (busy with the very turn that queued it) *once the pane is
idle*; the runner's wait for that session and the recycle lock the whole switch runs under are checked too. A mutation of
the restore call (replaced by a no-op) fails 16 checks.

Not tested here: a real claude. The fake is shaped by a probe of 2.1.310 (the dialog, the *Set model to* and *Set effort level
to* lines, the two keys saved); whether a real CLI re-reads a `settings.json` we have just restored and moves the running
session back is not known. `SALA_MODEL_INPLACE=off` is set in `tests/lib.sh` for every other suite, so `models.sh` and `op.sh`
keep checking the relaunch path (their only change: `op.sh`'s notice text and one plan line).

Added on Thu Oct 29th 2026 (4 checks, 67 → 71): a batch (`sala model haiku --effort low <k> <d>`) mixes the two
paths in one command: the idle pane with an empty box is switched in place (the same process, `/model haiku` typed, the
saved defaults put back byte for byte) and the pane with an unsent draft gets nothing typed and is handed to the batch's
ONE sweep (`relaunch sweep: one revive for 1 pane(s)`); both rows are recorded and the summary says `1 switched in place,
1 relaunching`.
