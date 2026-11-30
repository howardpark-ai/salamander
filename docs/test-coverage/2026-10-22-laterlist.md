### `tests/laterlist.sh`: new, 28 (the later-relaunch list's limit, Thu Oct 22nd 2026)

A pane the recycle set aside (the deferred list) because background shells hold it is never relaunched while they run, and an endless wait loop (`until grep … sleep 3`) can keep it there for hours. `watch` tells such a pane again an hour after it was set aside and posts once at a limit. The checks guard that this never moves a pane
and never goes silent or noisy: a clock made of the row's own `since` and `told_at` fields (no test waits an hour); nothing told
or posted under an hour, the row's counters at zero and the pane not relaunched; told again at an hour (the waiting flag raised
and marked told, the recycle's line pushed to the idle session's socket, since a session held by shells runs no tool call for the
hook to speak through), not twice in one hour, a second and a third time an hour apart, never a fourth, and not early (30 min
after a tell); one post past `SALA_LATER_LIMIT` that names the pane, claude's version, sala's revision, how long and the command
the Stop hook's record lists (a `--token=` value in that command line masked), never a second one; the limit tunable from the
environment; the pane still there and on the list after the post (nothing relaunched, nothing given up); a row written before the
change (six fields, empty set id) read and rewritten with the set id's place kept as `-`; the shells ending: `watch` relaunches
the pane and the row and the waiting flag are gone with it. Not checked: the post's wording beyond its facts, a session that
really obeys the tell (the fake claude only logs the push), the real hook speaking through a tool call.
