### The auto retire and the idle tick: `tests/autospawn.sh` extended (Sat Dec 5th 2026)

The change: `sala op retire NAME --auto --item <board>#N --from stackshot-auto` retires an auto engineer with no owner's words, and sala-watch's idle tick retires one that has been idle `SALA_OP_AUTOSPAWN_IDLE_MIN` minutes (30) with its item completed (`lib/op.sh`, THE AUTO RETIRE). Both ship off: the switch is `SALA_OP_AUTOSPAWN`, default off.

New (`tests/autospawn.sh`, sections "the auto retire door" and "the idle tick"):
  - the door's refusals for a retire (switch off, `--from` other than `stackshot-auto`, a source that is not allowed, a session's pane) queue nothing; a name with no auto marker, a marker of another item and a name with no live session each get their own exit code (16, 17); words, another flag or a second name are refused with exit 2;
  - a retire with no `--auto` and no words is still refused, and `--item` with a retire and no `--auto` is refused;
  - the accepted call: a queued marker with `autoretire=`, `auto=1`, the peer, a tsv line with verb `retire`, the op log line, and a plan that writes nothing;
  - the runner asks again: the switch turned off after queueing leaves the operation stuck with nothing ended and no `claude -p`;
  - a run for real against the fake claude: the session ends, the marker goes, the lane row and tsv are as expected;
  - the idle tick: nothing with the switch off; nothing for an engineer that is busy, idle for too short a time, or whose item is open or unreadable; one queued retire for an idle engineer whose item is completed; no second one while the first is queued; the tick's own call is accepted only from its subshell (`--from sala-watch` from a shell or with the variable exported is refused).

Marker bound to its session (`tests/autospawn.sh`, section "the marker is bound to its session"): the spawn's marker gains a `tmuxid=` line (the tmux session id and creation epoch of the session the spawn made); the door, the tick and the runner's re-check refuse a live session of the same name whose identity differs, and a marker with no `tmuxid` line.
  - a different session under the name (the engineer killed, another started under the same name): the door exits 16 and says the marker does not belong to the live session; the tick queues nothing; the marker is left in place;
  - the matching session still retires as before (door accepted, the run ends the session, the marker goes);
  - an old marker with no `tmuxid` line is refused by the door (16) and skipped by the tick;
  - a queued retire whose session was replaced after queueing ends stuck with nothing ended;
  - a session replaced while the runner waits for the recycle lock (the lock held by another process, the marker's identity changed during the wait): the operation ends stuck with nothing ended, no retire run, no `claude -p`, the session and its marker stay (the runner asks the identity again once the lock is held);
  - the respawn consequence (an engineer spawned before the `tmuxid` line existed cannot be auto-retired) is the old-marker case above, and is stated in the contract's Marker bullet and the usage header.

Not covered, and why: a real ssh login for the retire door (the logind stand-in of the spawn section is reused; the real-login section is the spawn's); stackshot's own `get item-record` (a stand-in command answers); help text, the contract's full entry and the mandate wording (a later change).
