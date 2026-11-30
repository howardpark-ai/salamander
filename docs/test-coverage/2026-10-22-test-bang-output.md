### `web/tests/test_bang_output.py`: new, 8; `web/tests/test_transcript.py`: 7 added; `test_bang_pending.py`: one line changed

The output of a finished `!` command was a closed "command output" fold, one tap from what the owner had just asked for. It is now
its own block kind (`bang_output`) and shows open under its `! <cmd>` line. What the checks keep: the parser (a record with both tags, stderr alone, stdout then stderr with no tag left in the text, no output at all, a clip at `TEXT_LIMIT` that says so;
a slash command's `<local-command-stdout>`, a task notification and another wrapper staying folded notices; the command line
still a command block; stdout that holds the closing tag as text not cut short and the stderr read once; an unmatched opening
tag showing its text, not "(no output)"). Keyboard: the text a tab stop, and focus landing on the Fold button when "Show all" goes. On the page, at 1280 and 390 px: the box open and not in a `<details>`, headed "Output · N lines", a real
Fold button with `aria-expanded` and `aria-controls`, the box right after its command line, the first 12 of 30 lines with links
still links and "Show all 30 lines", "(no output)" for an empty one, nothing wider than the chat; Show all opening the rest in
place; Fold closing and opening one box and leaving the others; the slash command's output still a closed fold; the truncation
note kept; the live block of a running command removed in the same call that draws the box, the box right under the command
line, and the stream's later "not running" changing nothing. Headless Chromium parts skipped without one. Not checked: a real
Claude Code `!` command end to end (the records are rebuilt from the shape in test_bang_pending.py), a screen reader, the production
service.
