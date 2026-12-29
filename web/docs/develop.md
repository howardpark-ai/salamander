## Develop

```sh
uv run --frozen pytest             # in web/
```

`tests/test_send.py` starts a private tmux server (`tmux -L <private-name> -f /dev/null`) whose pane imitates
Claude Code's input box and records what it receives; it never touches the default tmux server. The tests that read
the rendered page (`tests/conftest.py`: `served`, `browser`) serve the app on a loopback port with a fake session
whose pid is the test process and drive a headless Chromium over `--remote-debugging-pipe` at a phone's width
(390 px, dark); they look for `chromium` or `google-chrome` on PATH, then playwright's `chrome-headless-shell` under
`~/.cache/ms-playwright`, and are skipped without one. No test reads the board: `conftest.py` points
`SALA_WEB_STACKSHOT_TOKEN` and `SALA_WEB_STACKSHOT_URL` at missing files for every test (`tests/test_board_items.py`
feeds the cache a fake fetch; `tests/test_board_items_ui.py` stubs `api/board-items` in the page). To try the send
path against Claude Code itself, start one on a private server
(`tmux -L <private-name> -f /dev/null new-session -d ... claude`) and run sala-web with `--tmux-socket <private-name>`.

The frontend is `src/sala_web/static/` (one HTML file, vanilla JS, CSS, no build step). A reply (and its thinking) is
markdown, rendered by `marked` and sanitized by `DOMPurify` (`md()`: every link opens in a new tab with
`rel="noopener noreferrer"`, one to a mockup address of sala's own included, except in the installed app, where a link to sala's own origin opens in the same window; a `javascript:` URL loses its href). A reply keeps what `DOMPurify` keeps by default, drawings
(`svg`), video, audio, formulas (`math`) and its own inline `style` included, and its box (`.md`, `style.css`) has layout and
paint containment: nothing the reply draws, positioned, fixed, moved, scaled, raised, shadowed or pulled by a negative margin,
paints, takes a click or stretches the page outside the box. The one
exception is a video's full screen and picture in picture: its controls offer both as they do anywhere, the browser draws
them over the page, and the reader starts them. No reply box scrolls sideways. What is wider comes down to the box or wraps:
media, and anything the reply gives a width in its style, stops at the box's width (`style.css`); `mdFit()` does the same for
a drawing or a video with a wide `width` attribute, keeping its shape, and edits inline style that would hold content wide, a
least width, a line kept from wrapping, a scroll box of the reply's own (`mdFitStyle()` in `shared.js`); a formula, which
cannot wrap, is drawn smaller (`mdFitFormulas()`, at half size at the least once it is wider than the window had room for).
What still does not fit, such as content placed or pushed past the edge, is cut at the box's edge. Tables and code blocks
keep their own ways: a table wider than the box scrolls inside itself, and a code block wraps. A box that
contains does not let the margins at its edges merge with the space around it, so `mdEdges()` (`app.js`) hands the margins
of the elements down its top and bottom edges to the box itself, which keeps the spacing; a numbered list that reaches four
digits, whose numbers would hang left past the box's edge, is indented further (`mdHang()`), and a box that holds a formula
has half an em of room above and below, since a formula's strokes reach past its height. What no box can hold, what would
act or pass for a control of the page, and what would answer to a name of the page's own goes (`MD_PURIFY`, `mdAttr` and
`mdStyle` in `shared.js`, `mdSanitize()` in `app.js`): style sheets (a drawing's too), `link`, `meta`, `base`; forms and
their controls (the words stay; the only input is a task list's disabled checkbox) and dialogs (an open one's words stay);
`popover` and the attributes that open one or press something else (a popover's words stay hidden); `autofocus`,
`accesskey`, `contenteditable`; every `data-*` and every class but a code block's `language-…`, since the page finds its own
elements by those. Every `id` and `name`, and every pointer at one (`url(#…)`, a drawing's `href="#…"`, an animation's
target and the events it waits on, `usemap`, `headers` and the `aria-*` lists of ids), gets a prefix of the reply's own; an
animation that names its target any other way loses it. A `tabindex` above 0 becomes 0; a pointer picture
(`cursor: url(…)`), `-webkit-user-modify`, `anchor-name` and `view-transition-name` leave inline style; a video's
`autopictureinpicture`, which asks for picture in picture without the reader, goes; a formula's element is no
link. Text shown as written is not affected. `tests/test_md_rules.py` (node) holds the rules and `test_md_rules_ui.py` (the
page, a headless Chromium) tries each way out of the box. Before `marked` sees the text, `mdPrep()` (`shared.js`, pure, tested in node and in the page) puts a blank line before a numbered item that CommonMark would leave as paragraph text: a list may interrupt a paragraph only at "1.", so "Next steps:\n6. x\n7. y" drew as lines, flush left, beside indented lists. It acts only on a line-start `N.` or `N)` (N 2 to 999) outside a code fence, under prose (no list item or indented line in the block above), when the reply has an item numbered N-1 or N+1, and whose text does not start with another `N.`; dates such as `2026. 1. 5.` and `5. 1. 2026.`, a lone number and numbers mid-sentence stay text. A line right under a bullet stays that bullet's continuation. A reply's footer, the labeled note lines a session leaves last (each with its `- `
bullets), renders apart from the body (`replyNodes()`, `.md.footer`): 0.85 of the body's
16px in `--muted` (AA in both themes: 5.6:1 light, 7.1:1 dark), under a 1px `--border` rule when a body precedes it,
each note a block of its own so adjacent notes keep their lines (markdown alone ran several of them into one
paragraph, and lazily joined a note line onto the bullet before it). Its links keep the accent. A footer link on one
line gets 3px of extra tap height above and below its text from an invisible `::after` box, so its tap target is at least
a body link's. A footer link that wraps has no extra area beyond its text, so its target is its own text:
`markWrappedLinks()` (`app.js`) puts `.wrapped` on a link of two lines or more, which turns its `::after` off, because that
box is one rectangle from the first line's left edge to the last line's right edge, partial or empty for a wrapped link. It
runs when a message is added, when the chat's width changes and when a web font arrives (Pretendard and D2Coding swap in after the
first layout and change the text's widths; one call per frame however many `loadingdone` events come), each of which moves a line break. There is no
vertical padding on a footer link: that
put its text a device pixel off the footer text's row at a fractional browser zoom, so the text stays on
the footer baseline. The link stays a plain inline box; an `inline-block` does not break
between lines and moves a long link and the words around it onto rows of their own. In the default mode (Advanced off) the footer is hidden: it is not drawn (`data-shut`),
takes no space and has no toggle; with Advanced on it shows as above (`html.adv-on`, kept by `markAdvanced()`, which also follows the
switch on replies already drawn). Rendering only: the text, the copy button and the transcript keep every line. The rule (`splitFooter()` in
`shared.js`, pure, tested in node and in the page): a *note line* is a line that opens with one of a short fixed set of
labels followed by `:` (or by an item or a link, for the labels that take one), or the page-note form `Page <slug with a />:`
(a deck's `Page 1: …` is prose, and so is a sentence that merely starts with one of the label words); a bold lead reads as the plain
one. A `- ` or `* ` bullet, an indented line or a blank line belongs to the note above it. The footer is the trailing run of such
lines from its earliest note line to the end; bullets above the first note are body. One closing paragraph may follow
the footer: when the reply ends in a paragraph of prose (its first line not a note, no blank
line inside, at most 8 lines) and the lines before it, past the blank line, end in a run of notes that is not made of page notes
alone, that run is the footer and the paragraph its *tail*, rendered as body text under the footer (`.md.tail`: full
size, the text colour, a 10px gap, no rule). A note followed by anything else (two paragraphs, a paragraph that begins
with a note line, a run of page notes alone before a paragraph) stays body. A run of page notes alone at the
end counts only when it has two or more notes, starts the reply, or follows a blank line, so a body paragraph that merely
begins with `Page …` stays body. A reply without a footer renders as plain markdown; when the footer starts the reply
there is no rule above it; the copy button copies the text as written, footer, tail and all. In a reply, inline code that
holds only an `http(s)` address is a link, and inline code alone on its line (in a paragraph or a list item) is drawn as a
code block with its copy button (`mdCodeValues()` in `app.js`). Text shown as written, the owner's own prompt bubble, a
message from another session (a notice fold) and a tool result, is not markdown-rendered, but its `[label](https://…)`
links and bare `http(s)` URLs are made tappable (`linkTokens` in `shared.js`, text nodes and `<a>` elements, never
innerHTML); they would show as plain text otherwise. A reply line the API sends as a `thinking` block
(*narration*: a narration line shown in the terminal was hidden in the chat with the thinking) is read
from the block's `signature`, the way Claude Code 2.1.311 does (`signature_kind()` in `transcript.py`): the signature is
base64 of a protobuf, field 2 > field 1 > field 8 is a label, `thinking` for real (hidden) thinking and `narration` for
model text. A narration block with text that is not blank is served as a plain `text` block, so it is a reply line whatever
the **Thinking & tool calls** toggle says; every other non-empty thinking block, an unsigned one and one whose signature
does not read included, stays a `thinking` fold behind the toggle, and an empty one is not shown. Chat behaviour worth knowing:
the view stays pinned to the bottom (a `ResizeObserver` re-scrolls as images and markdown settle) until the owner
scrolls up, which shows a jump-to-bottom button; a sent message shows at once as a pending bubble and is replaced by
the transcript's copy when it arrives (matched on its text, ignoring `[Image #N]` chips and Claude Code's
`<pasted_content>` wrapper, else, for a slash command, the first new prompt after the send; a message in the outbox
also goes when the server says it was delivered, *The page*); scope and project headers reorder by dragging
(pointer events, so touch works too) and fold on a click. `marked` 12.0.2 and
`DOMPurify` 3.5.0 are vendored in `static/vendor/` (DOMPurify's pin, lockfile, license, checksum and how to move it:
`vendor-src/dompurify/README.md`). `tools/make_icons.py` redraws the app icons (*Install as an
app*); nothing under `tools/` runs in the app.

**No new lookup of a session by its name.** A name changes at a rename; the registry id does not. `tests/test_no_name_lookup.py` parses every `src/sala_web/*.py` with `ast` and fails on a comparison of a session's name with anything but a string constant, and on a session's name used as a dict key, a path part, inside `quote(...)` or after a `:` or `/` in an f-string; it also fails on a `"salaweb.` storage key built with `+ name` in `static/*.js`. The failure says which line: key on the session id, or resolve the typed name to the id at the edge (`sessionref.find`, `pick`, `is_ref`). Each lookup that stays is one line, `file:function:reason`, in `tests/name_lookup_allow.txt`: an `edge` (a typed name resolved to the id right there), an `in-memory` map, a `display` label, or `id now, fix pending`, which the change that fixes the site deletes. A listed line that matches no code fails the test too, so the list only shrinks.
