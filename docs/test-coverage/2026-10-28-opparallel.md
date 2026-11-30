### `tests/opparallel.sh`: new, 57 (Wed Oct 28th 2026)

The parallel rule of the operation queue (`lib/op.sh`, `op_shape` and `op_tick_locked`; `recycle_lock_shared` in `lib/common.sh`;
the snapshot lock in `lib/spawn.sh`). Fakes only: the compiled fake claude on a private tmux socket, stub `systemd-run` and
`systemctl`, a fake page check, stackshot client and register hook, a fake resurrect save; a stub `sort` and a `sitecustomize`
put random delays into the pane map, the sessions registry and every verb, so two operations meet at the lock and not by luck.
Decisions: parallel-safe operations start together up to the cap in one pass, the rest wait; `SALA_OP_PARALLEL=1` is one at a
time and a non-number is the default 3; a second operation on a name waits and a younger one on that name does not jump
ahead; a solo operation (recycle) waits for all running ones, blocks the younger ones and has the queue to itself once
it runs; a lane default, a retire of a name only the registry resolves, the master's retire and rename, a marker that fits no
shape and a running marker with no class all run alone; a waiting operation holds its names. Each verb's own declaration is read in one shell (spawn
and its fork source, retire of a live session, rename: par with the shared lock; the rest solo). The races: 20 rounds
(`SALA_OPPAR_ROUNDS`) of two spawns and a retire, a rename every third round, run side by side with random delays, each round
checking the pane map (the controls kept, one whole row per new session, none lost or torn), the registry rows and ledger,
the side records, the lane and model rows, the operation markers, the result messages and Slack-post stubs and the stackshot
client's call log, that no more than the cap ran at once, that verb processes of different operations really ran at the same
moment, that the recycle lock was only ever held shared, and that no two resurrect saves overlapped. The recycle lock: shared
holders at once, an exclusive taker (a relaunch driver) refused beside them and a shared taker beside it, `recycle_locked` reading
locked. With real runners: a solo operation starts after the running spawn ended and the retire behind it after it;
`SALA_OP_PARALLEL=1` runs three operations one after the other; two retires of one session never overlap; a burst of five spawns runs three at a time and
leaves five whole rows on their own conversations, with the follow-up tick asked. The suite cleans up on exit and on TERM, INT
and HUP (processes still running on its HOME are killed before the folder goes), and holds a lock on its temp folder.
