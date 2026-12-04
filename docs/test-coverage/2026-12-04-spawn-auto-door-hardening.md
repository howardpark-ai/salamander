### Spawn auto door hardening: `tests/autospawn.sh` extended (about 12 asserts); one existing assert changed (Fri Dec 4th 2026)

The change: four follow-ups to the auto spawn door (`docs/stackshot-contracts.md`, interface 42). The door stays off by default.

New (`tests/autospawn.sh`, section "hardening"; each assert fails on the code before this change):
  - a cap in the config that is not a whole number from 1 to 1000000 (`many`, `lots`, `0`, `-2`, a value of more than 6 digits) is the documented default (1 per project, 4 in all) and one op log line says so: before, a non-numeric cap compared as false and the door was unlimited, a zero or negative cap refused everything with no word why;
  - the mandate text no longer says sala ends the session: it says the spawning lead or the owner retires it, and the template holds no promise of sala ending it;
  - the sweep: a marker whose session is live is kept whatever its operation's state; with no live session a marker whose operation ended (done, stuck, cancelled or failed) is swept at the next door call before the caps count, with one op log line; a young running operation with no session yet keeps its place. Before, a done or running marker was never swept, so finished spawns kept a project full;
  - a refused door call logs the claimed `--from` and the caller's `pid`, `ppid`, parent name, `uid` and the user the environment names, on the one `op refused` line, with no environment dump and no secret from the environment.

Changed: the old assert "an old marker whose op is done is kept" now keeps it only while a session of that name is live (the same rule, stated for the live case).

Not covered, and why: the sweep with a real tmux server of another account; the controlling user is the environment's `USER` or `LOGNAME`, which the caller can set, so it is a fact to read, not proof (the door's checks do not rely on it); automatic retire (a later change).
