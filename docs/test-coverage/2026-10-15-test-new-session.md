### `web/tests/test_new_session.py`: new, 45 (one shape check parametrized 23 ways, Thu Oct 15th 2026); 44 after the scope picker (Sat Oct 24th 2026)

Changed with the scope picker (where the text below describes the old project rows, the exit 3 block with its Copy
button or the New project entry, this note wins): the `sala` fixture also starts `FakeStackshot`
(`web/tests/fake_stackshot.py`) and points the app's token and address files at it, so no test reaches the real stackshot.
Rewritten: the project rows test is now *the scopes, the one box, the role and the suggested name* (scope chips, the
listed rows of the scope, the filter by key, name or title, Enter picking the first row); the exit 3 test now asserts the
queue's not-listed answer is said in words and the ADD-TO-PAGE block, its `<pre>` and the Copy button never appear; the exit 4
words; the second-submit text (*Working…*); the contrast test (a hidden project reached by a query, then the agent refusal,
every text in the new sheet); the markup test (`nsPost("api/spawn", ` and `fetch(url, { method: "POST"`, no ADD-TO-PAGE
and no `ns-copy`, the new ids present). Removed: the New project entry test (the folder and slug fields are gone; the
`+ New project` row and its checks are in `test_new_session_scope.py`) and the exit 3 block-and-Copy test (replaced by the
one above).

The New session form, the one way the page makes a session, through sala's operation queue (`web/README.md`, *New
session*). What a wrong answer costs is a session the owner did not ask for, or one they asked for that never comes: a spawn
sent with another project, role, name or mandate than the form showed; a mandate that reaches sala changed; typed text
that reaches a shell; a second spawn from a double tap; a refusal shown as markup; or the queue's own answer (the lines
to add to the page, the missing page) lost on the way to them. Every check guards one of those. Nothing runs sala or
touches tmux: `sala` is a stand-in script in tmp_path that records its argv and the mandate file's text and answers as
the queue does in the mode the test set; the project pages are files under a temporary pages checkout; api/sessions is
a stub whose list the test extends to make the new session "appear". Server (a TestClient): the options from the pages
(sorted, nested included; a README, a redirect or archive stub, a file outside the page dirs and a name that is no key
left out; the lanes offered (never sdk); the efforts, the caps; a missing checkout named in `error`); the
suggested name from `sala spawn --suggest-name` and a bad key or role refused before sala; 23 bad bodies refused with
400 (a name with a capital, a dash at either end, a space, 49 characters, empty; a key without its dir, outside the
dirs, with a capital, a trailing slash, `..`; a role that is neither; a back agent without a mandate or with a blank
one; an effort, a lane (`sdk`, `api; id`) or a model (`opus; rm -rf /`) off the shape; a non-string; a field the form
does not have; a non-object) or 413 (a 20 KB + 1 mandate), none reaching sala and no mandate file left; a cross-origin
Origin, `null`, text/plain, GET, a 64 KB body and broken JSON refused as every POST is, the same origin accepted; the
argv as one list in its order with the mandate as a file path, the words last and of the agreed shape, a non-ASCII multi-line mandate with quotes, a leading dash, backticks, `$(id)`, `${HOME}` and a tab arriving in the file byte for
byte plus a final newline, 0600, under `state_dir/mandates/`, kept after a queued spawn, the empty folded options and
the empty front mandate not sent, CRLF as LF; exit 3 as `not-listed` with the exact block from the unindented marker
line to the end (the plan's indented copy not it) and sala's keeper line, exit 4 as `no-page`, exit 1 as `refused`
with the ✗ lines, exit 0 without a `queued op` line and a run past the timeout (the process stopped) and a missing
sala as 502, each leaving no mandate file; a second spawn while one runs 409 `busy` and never run; the marker read
(`arg=` lines gathered, `=` inside a value kept, `ops/done/` found, a bad id 400, none 404); the date stamp's ordinals
and the words; old mandate files pruned and other files left. Page (headless Chromium): the row above the Overview
(the markup, a button with the dialog attributes; the new-session section of app.js with no `innerHTML` and no keydown
handler on the mandate; the README's line changed); at 390 px a tap opens a bottom sheet across the viewport with the
focus on its close button, Escape closes it with the focus back on the row, at 320 and 390 px no sideways scroll with
it open, the scrim closes it, at 1280 px a popover under the row and left-aligned with it inside the viewport with the
focus in the filter, the row's second tap closing it; the sheet an entry of the tab's history as the items sheet is
(`test_back_button.py`'s rules): on a phone Back closes it and leaves the drawer open, one more Back closes the drawer,
closed by its own button its entry goes with it, on a desktop one Back closes it, the record listing `drawer` and
`new` in order; the project rows sorted with key and title at 40 px, the lanes with their configured labels, the filter by key or title (case-insensitive), Enter in the filter picking the first page and
submitting nothing, the empty-match line, back asking sala's other name and requiring a mandate, a name the owner edited
kept through a role change and replaced by the suggestion on another project (the four suggest calls in order); the
name checked inline as the backend checks it (six bad shapes, one good) and a model with a shell character disabling
the button; an IME composition committing in the mandate, Enter a new line and Tab a focus move with no tab
character; a submit queuing the spawn (the record's argv and the mandate file's text as typed), *queued* with the op
id, the status kept through a close and reopen, *starting* once the marker says running, *ready* with the session's
link once the name is in the list, the link opening the session and closing the sheet; a stuck marker as *failed*
with its result line; exit 3 as the block in a `<pre>` byte for byte, the Copy button putting it on the clipboard and
saying *Copied*, the keeper sentence, no mandate file left and the form usable again; exit 4 saying who creates the
page and a refusal with `<script>` staying text (no script element); the New project entry showing the folder and the
slug, naming the page key, refusing a bad slug, keeping the button disabled and posting nothing, folding away when a
page is picked; a second submit while one runs (a click, two `requestSubmit`s) sending nothing; WCAG AA (4.5:1 on the
first opaque ground, translucent layers composited) for every text in the sheet with a result, an error and the
folded fields shown, in both themes, and no sideways scroll at 320, 390 and 1280 px. Not checked: a real `sala op
spawn` (never run from a test or by hand for this change: the stand-in answers in sala's shapes, read from lib/op.sh
and lib/spawn.sh), the real pages checkout and pages.py, a physical phone or a CJK IME (DevTools' composition only), the access proxy in front, the production service.
