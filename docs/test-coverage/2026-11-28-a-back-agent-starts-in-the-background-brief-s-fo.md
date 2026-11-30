### A back agent starts in the background brief's folder on every wake and relaunch (Sat Nov 28th 2026)

What broke: a session started as a front agent and tagged back woke in its old folder and so loaded the front rules; only `wake --cwd` moved it.

Kept (`tests/sleepverbs.sh`, private tmux server, the compiled fake claude, which runs in whatever folder the typed line puts it in): with
`SALA_BACK_CWD` set, a session with no role, a front agent, the role word back with no project and a side session wake in their own folder, as
does a back agent with the setting unset or naming no directory; a session tagged back wakes on the same conversation in that directory (a
leading `~` included) and its pane-map row records it; `--cwd` wins; the same for a forced relaunch of a running claude, the self-worker,
`restore` and a wake whose tmux session is gone; the dry runs name the folder and change nothing. `tests/sessions-spawn.sh`: `unpark` of a
back agent. `tests/holdmatch.sh`: a running subagent of a conversation resumed from another folder is still found where the transcript is.

Not staged: the CLI's own trust question for a folder it has not seen (`SALA_BACK_CWD` is where back agents are spawned).
