### tests/continuedin.sh: new, 30 (the continued-in follow, `lib/continuedin.sh`)
A live Claude Code pane that moves to a new transcript id (a `continued-in` record in the old transcript, same pid) keeps its pane map row
and session registry row. A private tmux socket, an isolated HOME locked with flock, the compiled fake claude (its registry row set per pane),
eight panes: no record (and one quoted JSON-escaped inside a message) moves nothing; `SALA_CONTINUED_IN=off` moves nothing; with the pane map
frozen (a recycle) every pane is skipped: the map unchanged, no watch log line, no ledger write or deferral, no session registry record. After
the freeze one `watch` tick follows a record that has four more lines after it (a, f, h) and a chain of two (b), each on the pid's registry row
alone; the pane map names the new id and no row an old one, the ledger log has the four `follow` lines with caller `watch, continued-in`, the
watch log one line per pane (b says 2 hops), and the session registry lists the new id after the old (b: old, middle, new, in order). Not
followed, said once in the watch log and not repeated by later runs: a registry row that still names the old id even though the new transcript
exists and the record is newer than the process (e: another process's switch or a hand `--resume`), a new id with no transcript (d; the
transcript appearing is no evidence, the registry row changing to the new id is, and `watch --continued` alone then follows), a follow the
ledger refuses because the new id is another row's conversation (g). Two `revive --save-map` runs (write_sidecar) after the follows, and a
watch run after them, leave the map byte for byte the same (no ping-pong). `cont_record` on a transcript with a record ~62 KB from the end
returns the id and the record's time quickly, the
default window is 256 KiB, a record outside an 8 KiB window is not seen. Nothing posted to Slack. Not checked: the real CLI writing the record
(probed once by reading a large transcript, whose record had four lines after it), `lib/follow.py` firing `watch --continued` and killing a
run after `SALA_FOLLOW_TIMEOUT` (an inotify daemon; the handler is one line like `rename`), a record more than `SALA_CONTINUED_TAIL`
(256 KiB) from the end of the old transcript (not seen by the tick; write_sidecar repairs it at a recycle).
