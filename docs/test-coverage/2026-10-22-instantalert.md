### `tests/instantalert.sh`: new, 32 (Thu Oct 22nd 2026)

The instant alert (`lib/hook.sh` `hook notify`, `lib/stuck.sh` `sq_instant`). The stuck watch posts a question only once it has
been up for 90 s (the timer's second tick), so a pane stopped on a permission dialog or AskUserQuestion's menu sits for up to
three minutes before the owner hears of it. Claude Code's Notification hook (`permission_prompt`, raised about 6 s after a dialog
shows with no keystroke; payload checked on a live CLI, 2.1.307) now posts at once. The checks guard what would make that a
second, noisier post instead of an earlier one: the alert goes out with a confirm window of 1000 s set (it must not wait for
it), through the watch's own post path and in the watch's own wording (session, the question read off the pane, the link),
and writes the watch's keys (`hash`, `since`, `posted`, `tries`) so that the watch's tick after it, and the same notification
twice, post nothing; the watch posting first leaves the hook silent; another question is another alert. The types and switches:
`idle_prompt` and an unlisted type, a hook with no `TMUX_PANE` (a `claude -p`, a unit), `SALA_STUCK_INSTANT=off`/`0` and
`SALA_STUCK_POST=off` do nothing; a payload with no type but the permission words is alerted; `SALA_STUCK_INSTANT_TYPES` widens
the list. A screen the watch's reading does not know (an elicitation form) is alerted on the notification's own words, once. A
notify command that fails leaves the question to the watch's retry (posted empty, tries 1, hash kept) and the watch's next tick
posts it. `--dry-run` prints the post and writes, logs and posts nothing; garbage on stdin, an empty payload and a read-only
state directory all exit 0 (a hook must never fail a turn). No token or key value in any post, log, state or attempted post; plain words only. The layout of a fresh pane (the dialog in the upper half, blank rows under it) and AskUserQuestion's blank
row between its question and options are not drawn by the fake claude, so the two `lib/stuck.sh` fixes for them were checked once by hand against a live CLI in a private tmux server. Not checked: the real Notification delivery (the same hand check),
the post to Slack itself (a file stands in).
