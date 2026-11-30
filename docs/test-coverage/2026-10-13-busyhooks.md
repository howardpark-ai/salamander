### `tests/busyhooks.sh`: 68 → 44

Kept: the whole busy check. `hook stop` from every payload shape (exit 0, silent, a record or none), the record and its
stamp, the waiters, `is_idle` with a busy record (a shell task; a subagent, a monitor, a workflow), an empty one, a stale
one, the parked fork, the 10 s settle; `hook post-tool` silent without a flag and without reading stdin, the line once
per relaunch and again for a new one, silent after the clear; pruning and clearing; the ready path end to end (busy by
its record, the flag, not relaunched while busy, relaunched at once on the empty record, the flag down, the worker done).

Dropped:
- `is_idle_reason`'s exact sentences (the busy verdict stays), the line's text on its own, the words per kind, the kind
  from `SALA_RELAUNCH_KIND`, the config override of the text, the flag's `what`.
- the worker's wake log line, the closure post naming the pane.
- the second ready-path run (`SALA_RELAUNCH_KIND=update`): the kind changes only the words, so it repeated the first.
- the no-flag timing echo (reported, never checked).

Borderline keep: "flag up: additionalContext = the relaunch notice" compares the exact line. The JSON is parsed by Claude
Code, and the line carries the `sala ready` instruction the ready path depends on.

Added after the cut (Sat Oct 10th): a claude whose only child is a plugin's MCP server (`CLAUDE_PLUGIN_ROOT` in its
environment) is idle by the child-pid guess, and one with a plain child beside it is busy naming only the plain child.
A recycle skipped most panes because a plugin's MCP server read as background work: a session never relaunched.

Added for the auto-armed artifact watch (Sat Oct 10th; 6 checks): a record holding only the watch Claude Code arms
on publish (its description text) reads idle and keeps the URLs; the watch beside a shell reads busy, the shell named; the
same words on another monitor, or other words after the URL, still count. End to end, `revive --only` relaunches a pane
whose only task is the watch as it is: nothing reaches the resumed session's inbox and the sweep says nothing of the watch
(the CLI arms it again on the resume; a watch the session itself stops comes back only on the user's own message, which is
why sala neither stops nor re-requests one); a pane with the watch and a shell stays as it is. A recycle skipped panes
for the watch alone; a pane read idle with real work beside the watch would lose that work at /exit. The fake claude
logs what reaches its messaging socket (`FAKE_SOCK_LOG`, a thread, so no child process appears under it).

Added for every artifact watch label (a follow-up, Sun Oct 11th; 5 checks): with only "auto-armed on publish" exempt,
a watch the session armed on request ("watch requested") kept its pane busy for ever, and the auto-armed watch came back
after a relaunch as "re-armed on session resume" and blocked the next recycle; no artifact watch is work in
flight. Each of the seven labels Claude Code 2.1.296 writes alone reads idle and keeps the URL; "watch requested" and
"re-armed on session resume" are checked on their own as well; a requested watch beside a shell reads busy, the shell
named and the watch not counted; near misses (more words after the label, a cut-off label, another case, two labels)
still count. The earlier near miss "(watch requested)" on a monitor became "(watch started)", an unknown label.
