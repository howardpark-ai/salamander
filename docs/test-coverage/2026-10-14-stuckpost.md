### `tests/stuckpost.sh`: new, 32 (Wed Oct 14th 2026)

The stuck-question watch (`lib/watch.sh` STUCK-QUESTION WATCH, `lib/common.sh` `SALA_PROMPT_RE` and `scrub_text`). A pane
stopped on a terminal-only question — a permission dialog, the read-outside-the-working-folder prompt, a numbered menu — is
a session that does nothing until someone answers in the terminal, and nobody watches a headless pane: the inbox is not
read while the dialog is up, and sala never types into such a pane (its relaunches wait the prompt out, `pane_prompt`). The
checks guard what would leave the owner untold, bury the one post that matters, or put something in a post that must not be
there: the fake claude shows a dialog from a file (`FAKE_PROMPT_FILE`, drawn as 2.1.29x draws a permission dialog, at the
bottom of the screen) and holds the pane until a key, `pane_prompt` is checked to read it as a prompt (the watch reads the
same 30 lines with the same pattern, so a dialog it posts is one every relaunch waits out), and one tick posts exactly once,
naming the session, the dialog's title, command and question and the session's sala-web link (the way to answer it from a
phone); the next ticks are silent; another question is posted (the pane is still held, by something else); the dialog
answered drops the record and the same question coming back later is posted again (a record kept past the episode would
hide the next one). An idle pane and a busy one (its registry row says a turn is running) are never posted; a question
quoted in a session's own output with the composer under it is not a question (`pane_prompt` counts it, cautiously, for a
relaunch; a post on it would be noise on every tick). The confirm window keeps a dialog that is being answered right then
out of Slack. The notify command failing: the post is tried on the next `SALA_STUCK_RETRIES` ticks and then given up for
that question, each attempt logged, and a later question still posts (a failure must neither end the tick nor repeat for
ever). `--stuck --dry-run` prints the post and posts, logs and writes nothing; the knob off reads and keeps nothing; a plain
`watch` tick runs the step (the timer's path); a retired session's record is dropped. The sweep holds what must never
reach a post, a log or the state: a token in the dialog's command (`Authorization: Bearer …`), an `ANTHROPIC_API_KEY=` value,
a 32-digit hex run, a Slack webhook url, each masked, and none of the dummy values anywhere; plain words only, no state separator in a headline. The wording beyond the session name, the dialog's lines and the link is not checked. Not checked:
the real CLI's dialog as drawn by the current version (the fake draws the 2.1.29x shape: a box, the title, the body, the
question, `❯ 1.` options), and a real Slack post (the notify command is a file).
