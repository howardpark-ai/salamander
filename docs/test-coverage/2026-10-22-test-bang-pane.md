### `web/tests/test_bang_pane.py`: new, 21; `web/tests/test_bang_live.py`: 20 became 26 (a live-pane check on Claude Code 2.1.312)

A first version showed a running `!` command in the chat and offered Stop, gated on a `<bash-input>` transcript record and on a pane
with no input box. On 2.1.312 neither holds (no `bash-` line until the command ends; the input box stays, with the output,
`+14 lines (18s)`, `(ctrl+b ctrl+b (twice) to run in background)` and a footer `esc to interrupt`), so the chat never showed
the block and Stop answered 409. `tmuxio.bang_pane` now decides from the capture. What the checks keep: a running command found
with its command from the `! ` echo and its text from the output lines (no rules, box, footer, hint or elapsed-time line: `+N lines (Ns)`, a bare `(Ns)` after short output, `Running… (Ns)` for a quiet command, h/m parts included; a quiet command with only that timer still counts; the same
text when the counter ticks; the same under colour codes; either marker alone is enough; a pane with no input box read the
same; the last 40 lines, each cut); and none of these taken for a running one: a finished command, one stopped with Escape
(the command back in a shell-mode box), a model turn that shows `esc to interrupt`, a model's own Bash call with the same
`ctrl+b ctrl+b` hint and an older `! ` echo higher up (the guard: the nearest turn above the box must be the echo; without it
this fails), a thinking spinner after a finished command, a screen whose echo scrolled off. In the stream and at Stop, on a
private tmux server with fake panes showing these screens and a transcript with no `!` record: the block shown, unchanged text
not resent, changed text resent, cleared when the prompt is back, shown again on a reconnect, found when started while the page is
open, never shown for a model turn or a model's Bash call, an idle pane looked at every 2 s and not every 0.75 s; Stop sends
Escape alone or Escape then Ctrl-C, and answers 409 with nothing sent for a finished command, a model turn and a model's Bash
call. The older transcript-record tests stay as the fallback's. Not checked: a real Claude Code pane (the fixtures are rebuilt from a described capture, not a verbatim file; the exact indentation of the echo and the output, and whether a
command shorter than 2 s shows either marker, are unverified), a command whose echo scrolls off a long screen (not found, by
design), and the production service.
