### `tests/pset-target.sh`: new, 28 (`SALA_PSET_TARGET`, Fri Oct 16th 2026)

*Changed Sun Nov 22nd 2026 (the master path retired, stage 1, the last section of this file): there is no master leg; the live-master and not-live-master checks below are gone and a session still named `SALA_MASTER` is checked to hear nothing.*

A provision set's session/owner items go to the master; with no master configured (`SALA_MASTER` unset) a
configured `SALA_PSET_TARGET`, a front agent, takes the same text with `[for the user]` on its first line. Two fake claudes
in a private tmux server (what reaches each one's socket is read from `FAKE_SOCK_LOG`), Slack stubbed to a file. Kept:
target live + no master → exactly one message, `[for the user]` first, the master's text and the exact settle command after
it, no Slack post, the items told, never sent twice; the target not live + no master → the Slack post as before and the
items told; target unset + no master → the Slack post, nothing delivered (the regression that the knob changes nothing
unset); a live master → only the master hears, without the `[for the user]` line; a master configured but not live → the item stays
pending with the failure recorded, no post, with the target unset, live or not live alike (the target is never told: a master
briefly down mid-recycle keeps its items). Run against the old `lib/common.sh` 9 checks fail.
Not checked: a target whose pane is live but whose socket refuses the push (exit 4; same branch as not live), the real
`watch` tick that calls `pset_followup`.
