### `web/tests/test_bang_pending.py`: new, 7 (Wed Oct 21st 2026)

A `!` shell command typed in the chat box ran once, but its bubble stayed at the bottom marked "Queued: not in the
transcript yet" with the same text. Claude Code records a `!` input as a `<bash-input>` entry, which the server turns into
a command block, never a text block, so the pending bubble (matched against text blocks only) never merged and turned
"queued" after 60 s. What the checks keep guards a shell command run twice: the parser's block for a `<bash-input>` record (a plain user record, with the output in a separate `<bash-stdout>` record); the pending bubble merging with that
block, whitespace-normalised; another command, an entry older than the send and a slash command not merging; the bubble
never turning "queued", its note saying it is not sent twice, and no Retry on it (a failed send keeps Edit only); an
ordinary message still merging, still turning "queued" and a failed one keeping Retry; the "first new prompt" fallback
not taking a `!` bubble. Four of the seven fail on the page without the fix. The page parts run in a headless Chromium
(skipped without one) with the send stubbed and the 60 s timer fired by hand. Not checked: a real Claude Code pane
running a `!` command, a real browser, the production service.
