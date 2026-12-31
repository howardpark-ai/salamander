## The composer

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_composer_cm6.py`, `test_composer_editable.py`, `test_composer_lists.py`, `test_composer_attach.py`, `test_attach_module.py`, `test_chat_quote_ui.py`, `test_user_bubble_lists.py`

The composer is CodeMirror 6, configured as a plain-text box with
drawn list markers. `index.html` holds only its mount (`#composer-editor`); `app.js` (the composer section) makes the editor
there from `static/vendor/cm6-composer.min.js`, a bundle built from `web/vendor-src/cm6-composer` (*The bundle* below); its
editable, CodeMirror's `.cm-content`, carries the id `#input`. What the keys do and how a list looks is `entry.js` in that
directory; `app.js` wires the editor to the page (the send, the draft, the placeholder, the images). `getText`, `setText`,
`selectionOf`, `selectOffsets` and `focusEnd` are the textarea's value and selection API for the rest of `app.js`; **the
document is the text that is sent, byte for byte** (`getText()` is `state.doc.toString()`): the dot and the indent of a list
are drawn, never typed, so `- item` is sent as `- item` and `1. item` as `1. item`.

The editable is a `contenteditable="true"`, not a textarea, and not `plaintext-only`. Why: a phone keyboard offers its image
insertion (a keyboard's clipboard chips and GIFs go through Android's `InputConnection.commitContent`) only to an editor that
declares image MIME types, and Chrome on Android declares them for a contenteditable, not for a textarea; with the textarea,
a phone pasted text from the keyboard but no image. Two things keep that as it was with CodeMirror:
the bundle sets `EditorView.EDIT_CONTEXT = false` (on Android CodeMirror 6.43 would otherwise hand the keyboard to the browser's
EditContext API in place of the contenteditable), and `style.css` sets `-webkit-user-modify: read-write` on `#input` (CodeMirror
styles its editable `read-write-plaintext-only`, which Chrome treats as not richly editable, and refuses an `<img>` in). The
wrapped lines are CodeMirror's (`white-space: break-spaces`, `overflow-wrap: anywhere`), 22 px a line with 4 px above and below,
growing to 40vh and scrolling past it, in the app's colour variables (light and dark follow the app).

- **Lists**. A line is a list line when it is optional leading spaces, then `- `, `* ` or digits
  and `. ` (`LIST_RE`). The marker, indent included, is drawn as a widget in place of those characters: a round dot for
  `- ` and `* ` (it is a disc the theme draws in the
  muted colour, half the text's size across and centred on the lowercase letters, not a font's `•`, which came out about
  4 px at 15 px; the `•` stays in the widget as unpainted text), the number (`1.`, styled apart from the text, digits
  aligned) for `1. `, a slight indent for the dot, two spaces of indent one level deeper, and the item's wrapped lines
  hanging under its text, not under the dot. The marker is an atomic range: the arrow keys skip it whole, a tap on it puts
  the caret at the item's text, a selection may not end inside it. **The caret never rests before the marker or in it**
  (`- ` still becomes
  a bullet): a caret (an empty selection) at a list line's start, or anywhere in its marker, indent included, is put at
  the marker's end, the item's text. A transaction filter does it for every way a caret gets there: a tap or click at,
  before or on the dot, Home, ArrowUp and ArrowDown onto the line, ArrowRight from the end of the line above, a
  programmatic selection, an edit that makes the marker around the caret. ArrowLeft (and Ctrl+Left) with the caret at the
  item's text goes on to the end of the line above, as from any line's start, since the text's start is the line's start
  for the caret; Ctrl+Up from there goes to the line above too. **A selection never takes
  a bullet with its ends** (Shift+Home used to select the bullet): a
  range's start at a list line's start, or in its marker, is put at the item's text (Shift+Home, Shift+Left, Shift+Up, a
  drag that begins on the dot), and its end inside a marker is put at the line's start, before the dot (Shift+Down, a drag
  that ends on the dot); Shift+Left with the head at the item's text goes on to the end of the line above. Select All
  (anchor at the start, head at the end) is the one range that keeps the first `- `. The document is
  not touched by any of it: `- item` is sent as `- item`. **Backspace** with the caret at the start of an item's text (right after the marker) takes the marker and
  its indent away and leaves the text, plain: the line is visibly out of the list (no dot, no hanging indent, the text at the
  left edge); anywhere else Backspace is the editor's own, so the next one deletes a character. Typing `- ` at a line's start
  makes the dot at once.
- **Tab and Shift+Tab** (Tab indents rather than moving the focus on, to the send button for
  one). Tab puts two spaces at the caret, in place of a selection. On a list line, or with a selection across lines, it
  indents the line(s) instead: two spaces at the start of every line the selection touches (a selection ending at a line's
  start leaves that line out), the caret and the selection staying on their text (a range end at the start of a list line stays
  before its marker, since the indent is drawn with the marker); Shift+Tab takes up to two leading spaces off those lines,
  and with none to take nothing happens, the key still taken. The key that makes a new line (Shift+Enter; Enter itself in
  touch mode) on a list line continues it: the same indent and the next marker (`- ` and `* ` as they are, a number counting
  up), the text after the caret moved behind it, a selection within the line replaced; on an
  empty item it ends the list, the marker and its indent gone and the line left empty; a selection across lines, or a range from
  the line's start, is a plain break. Escape then Tab leaves the box (CodeMirror's tab-focus mode, armed for two seconds by
  Escape; the next Tab is the browser's, the focus moving on); any other key, or the focus coming back, arms the editor's Tab
  again. Ctrl+Left/Right cross a line break instead of stopping at it (otherwise the editor's word moves), Ctrl+Up/Down jump a
  line; Shift extends. Every edit is one dispatch (one undo step, `userEvent` set); Ctrl+Z and Ctrl+Y are the editor's.
- **Numbered lists** are renumbered after Tab, Shift+Tab and the new-line key, over the run of consecutive list lines around the
  caret (a blank or plain line ends a run; `-` and `*` items are not touched): a nested list counts from 1 and the outer list
  goes on, so `1. a`, Tab on `2.` gives `  1.`, and Shift+Tab takes the next outer number. The run's first number stays as
  typed (`9.` alone stays `9.`, Enter after it gives `10.`). The counting is `renumberLists` of the MIT-licensed `overtype`
  package, vendored as one function (*The bundle*); only digits are rewritten, in the same transaction as the key, so one Ctrl+Z
  takes both back. A phone has no Tab key, so on a touch screen (`(pointer: coarse)`) an Indent and an Outdent button (`#list-keys`, above the
  composer's row, 44 px each) show while the editor is focused and the caret's line is a numbered item (`LIST_RE` with its number group), and
  are hidden on every other line and on a computer. They run the same command as Tab and Shift+Tab (`indentItem` of the bundle), so the
  renumbering is the same; a press does not take the focus, so the keyboard stays up.
- **Text in**: a paste or a drop of text is the editor's own, plain text only (it reads `text/plain`, never the HTML flavour), in
  one undo step; formatting commands (`beforeinput` of the `format*` kinds, `insertLink`) are refused. A line break that arrives as
  an insertion with no Enter key before it (`insertLineBreak` or `insertParagraph` from a script, or an IME that commits `"\n"` as
  text) is the new-line command's on a desktop browser: the browser's own break would be read back as two lines. On Android and
  iOS it is left to CodeMirror, which turns the keyboard's Enter into the key press itself.
- **Images in**, all feeding `addImage` like the attach button, through `EditorView.domEventHandlers` that run ahead of the
  editor's own (and, returning true, cancel them; without that an image-only paste would replace the selection with nothing, and
  a dropped file would be read as text): files in a `paste` event; files in a `beforeinput` (`insertFromPaste`, `insertFromDrop`,
  `insertReplacementText` with a `DataTransfer`), for an insertion that comes without a paste event; files in a `drop` on the
  editor (the window's drop handler attaches them); and an `<img>` the browser put into the editable itself (its own paste of a
  bitmap, a keyboard's insertion), which a mutation observer lifts out (`fetch` of its `src` to a file) and removes, with the
  `<div>` it came in. That observer is made, and watches `#composer-editor`, before the editor exists: observers are called in
  the order they were made, so it removes the node before CodeMirror's own observer reads it as a new line of text.
  CodeMirror's own `<img class="cm-widgetBuffer">` beside a widget is not an image. The links are the links of one chain
  (Chromium runs them in that order for one paste, and the link that takes the files cancels the rest), so a later link skips the
  bytes an earlier one attached within the second: one gesture, one chip. A paste takes its images from `clipboardData.files`
  and reads `.items` only when files is empty (*What it can and cannot do*).
- **Enter**: on a desktop Enter sends and Shift+Enter is a new line. In touch mode, a phone or a tablet typing on its on-screen
  keyboard (the media query `(pointer: coarse) and (hover: none)`, read at each key), Enter is a new line and only the Send
  button or Ctrl/Cmd+Enter sends, as in the Claude app: an on-screen keyboard has no Shift to hold with Enter. On Chrome on Android CodeMirror holds an Enter or Backspace key event
  back for a moment and then runs its key bindings with it (or with the DOM change it caused), which is how the touch-mode Enter
  reaches the new-line command there. A keyboard attached to a tablet keeps Shift+Enter and Ctrl/Cmd+Enter. Android in desktop
  mode (desktop windowing) reports a fine pointer with hover and gets the desktop rule; a phone or tablet with a mouse or
  keyboard attached stays in touch mode, since Chromium keeps the touchscreen its primary pointer there
  (`ui/base/pointer/pointer_device_android.cc`). The placeholder (the bundle's own, not CodeMirror's `placeholder()` widget; *The placeholder* below;
  changed with the media queries through a compartment, and `aria-placeholder` with it) says which: "Enter sends, Shift+Enter for a new line" on a desktop, "Enter adds a
  line, tap Send" on a wide touch screen, the short "Message the session" on a phone.
- **Never during an IME composition**: a key with `keyCode` 229 (the legacy code of a key an IME is processing; Chrome on Android
  wraps every composition in such a key) or `isComposing`, or any key between `compositionstart` and `compositionend`, runs none of
  the composer's commands, and none of CodeMirror's own standard ones either (all of the keymap is behind the same guard): the
  browser commits the composed text and breaks the line itself, once, and CodeMirror reads the result. A composition inside a list
  item keeps its marker drawn, and Backspace of the IME at the item's start does not leave the list. The draft per session in
  `localStorage` (*Back*) is the document. `setText` replaces the editor's state (`setState`): no change event (callers refresh
  the send button themselves, as before), the caret at the end, and the undo history starts over, so Ctrl+Z after a send or a
  switch cannot bring back a sent message or another session's text.

What the headless tests cannot show is the phone itself: whether Chrome on the phone advertises image types for this editable
and how its keyboard delivers the image (a paste event, a `beforeinput`, or an `<img>`: all three are handled, each exercised
here with a synthetic event or DOM insertion), whether CodeMirror's Enter and Backspace handling on Chrome on Android (without
EditContext) and its composition handling for a CJK IME behave as they do under DevTools' `Input.imeSetComposition`, and
whether the keyboard finishes a composition before an Enter. `tests/test_composer_editable.py` holds the editable to the
textarea's behaviour (the send payload byte for byte, the placeholder, the draft across a reload, a composition, Ctrl+arrows, each
image path, the contenteditable and its read-write modify); `tests/test_composer_lists.py` holds Tab, Shift+Tab and the list
continuation to the rules above (the text and the caret after each key, the focus, Escape then Tab, the payload with its indents
and markers, undo, the draft, the modifier and composition guards), on a desktop and in touch mode; `tests/test_composer_touch.py`
holds Enter in both modes and the placeholder; `tests/test_composer_caret.py` holds the empty composer's caret and the
placeholder's place (*The placeholder* below); `tests/test_composer_cm6.py` holds the bundle (vendored, pinned, loaded before
`app.js`, nothing else loaded), the drawn markers (the bullet's disc measured from a screenshot: size against the text and
against the old glyph, centred on the letters, both themes), the caret rules (at, before and in the marker; Home, the arrows,
Ctrl+arrows, a tap, a programmatic move), Backspace, a composition in a list item (also from the line's start), an image
paste and a file drop on the editor, the history after a send, and the look at 320, 390 and 1280 px in both themes.

### The attachment module

What the composer does with files (the attach button and its Android menu, the chips, the uploads with their progress, the shrink of a
big image, drag and drop, and the one-gesture-one-chip paste logic described under [*Images and files*](what-it-can-and-cannot-do.md)) is one module,
`static/attach.js` with `static/attach.css`, that uses nothing of `app.js`: `SalaAttach.create(hostEl, cfg)` puts the button, its menu
and the two hidden file inputs at the start of `hostEl` (the composer's row, `position: relative`) and returns a handle. `app.js` is
one host; a page that copies the two files is another (`tests/test_attach_module.py` loads the module in a page with no `app.js`).

`cfg` (every key is optional): `endpoint` (the upload address, default `api/upload`: an image is POSTed whole, any other file to
`<endpoint>?name=<name>`), `fetch` (the host's authenticated fetch, used for an image), `limits` (bytes: `perFile` 500 MB,
`perImageSource` 20 MB, `maxFiles` and `totalBytes` unlimited, `reencodeOver` 5 MB, `chunkOver` 32 MiB and `chunkSize` 8 MiB: a file over `chunkOver` goes up in pieces to `<endpoint>/chunked`; the handle's `limits` is the live object),
`onChange(uploads)` (after the chips were drawn: the host's send button reads it), `onChosen(file)`, `onStatus(message, kind)` (a
notice; default a line under the chips), `onUnauthorized()` (a file upload answered 401), `t(key, vars)` (the words; English is built
in, a key the host does not know falls back to it), `isBusy()` (the host is sending: the attach button is disabled), `dropTarget`
(the element drag and drop is watched on; none, no drop handling; where one composer's target is inside another's, a drop goes to the inner one only), `takesDrops()` (false while the composer is off screen: a drop attaches nothing, and the browser still does not open the file; default always true), `chipsEl` (where the chips go; default a new element before
`hostEl`) and `renderSend(slot)` (the host puts its own send button in the slot, the last child of `hostEl`).

The handle: `getUploads()`, `clear()`, `add(files)`, `isUploading()`, `bindPaste(editableEl)` (the paste and `beforeinput` links with
the de-duplication, for a plain editable; it returns the function that unbinds), `restore(entries)` (files already uploaded, put back
as chips), `render()` and `refresh()` (draw again after the language or the busy state changed), and for a host with its own editor
`handlePaste(e)`, `handleBeforeInput(e)`, `seenInEarlierLink(link, file, at)` and `addImage(file)`; `app.js`'s CodeMirror composer
calls these from its own handlers and keeps its own `<img>` lifting (`liftImage`). `SalaAttach` also exports `humanSize`, `fileIcon`,
`clipboardFiles`, `clipboardImages`, `sniffImageType` and `IMAGE_EXT`.

To copy it into another page: `static/attach.js`, `static/attach.css` (it reads the host's theme variables `--panel`, `--border`,
`--muted`, `--text`, `--accent`, `--hover`, `--faint` and `--error`), and the strings of `static/i18n-en.js` the module asks `t` for:
the sixteen `app.up.*` keys and `ui.cmp.attach`, `ui.cmp.menu`, `ui.cmp.photos`, `ui.cmp.files` (the module's English defaults match
them, so a page with no table needs none). The server side is the host's own: `POST <endpoint>` with the image as the body and
`POST <endpoint>?name=` with the file, each answering `{"ok": true, "name": <reference>}`.

### Quoting a reply

`static/chatquote.js` (`window.SalaQuote`) shows a button for a selection inside one assistant reply (`.msg.assistant .md`),
never for the composer, a user's message or the sidebar. On a desktop it is a button beside the END of the selection: on
its last line when nothing follows there, else raised above that line, so the line's following characters and the lines
below stay readable where there is room. On a touch screen it is a chip (about 40 x 28 px drawn, 48 x 44 px to tap) near
the end of the selection, kept above the bottom 78 px of the viewport and flipped above the selection when needed. It also
keeps out of two full-width strips of 64 px, one under the end of the selection and one above its start, because iOS
draws its own selection menu (Copy, Look Up, Translate, Find) on one of those two sides and the page cannot tell which;
the chip may land farther from the selection for that, and uses the strips' room only when no spot outside them exists
(`placeChip` in `static/chatquote.js`). A tap
captures the text on pointerdown and puts it at the END of the composer as lines with "> ", through `app.js` `quoteInto`
(`setText`, then the send button, the draft and the focus). What is already typed stays byte for byte; the quote starts
on a new line, and two quotes with nothing typed between get one empty line. Nothing is sent. A send carries the box's
text byte for byte, with one exception: sent with nothing typed after a quote, the newline the quote added is left out
(held in memory, so a draft restored by a reload is sent with it). A user's message shows its "> " runs as a blockquote
(`.msg.user .bubble blockquote`), the lines after it outside it, the links kept, with no markdown renderer. The quote is a
faint accent-tinted box (8px radius, a 4px accent left edge) with 13px text in the message's own colour, in both themes.
`tests/test_chat_quote_ui.py` holds the button's presence and absence, the composer text for each case, the draft and the
send, the bubble, the links in a quote, the chip above 78 px at 390 x 844 and outside the two menu strips (a real iPhone callout is not driven; the placement is checked against the strips), and the desktop button's place at the end of
the selection, off the text that follows it.

### Lists in a user's message

A list typed in the composer ("- " or "* " bullets, "1. " numbers, nested by indent) is drawn as a list in the owner's own bubble, the
same way a reply's list is: `static/userlists.js` (`window.SalaUserLists`) finds the lists with marked's lexer (after `mdPrep`, so a
numbered run under a line of prose is a list there too) and builds `<ul>`/`<ol class="user-list">` nodes. Only lists are drawn: the
text between them and the text of each item are the source as typed (cut from the source at the positions marked's lexer gives, never from its tokens' own text, so no line break is added or lost; an item loses only its marker, the one space after it and its content indent, and keeps the line break that ends its last line), through the same text-and-links nodes as before, so line breaks,
"[Image #N]", `snake_case`, `2*3*4`, "# x", backticks, bold and HTML keep their characters (HTML is never parsed). The sent bubble
(`pendingNode`) and the transcript's (`renderMessage`) both go through `userNodes` in `app.js`, `SalaQuote.userParts` takes it for
the text outside a "> " quote; a list inside a quote stays text. Copying: the message's copy button copies the raw text; a selection
copied from a bubble that has a list is rewritten by a `copy` listener (`userlists.js`) to the typed text, each item getting back its
marker as typed (`data-mark`) when the selection covers the item's start, nested lists indented by their parent's marker width. A
bubble with a quote keeps the browser's copy. The look is in `style.css` (`.msg.user .bubble .user-list`: no margin, 1.6em of padding,
2.2em for numbers). `tests/test_user_bubble_lists.py` (browser) and `tests/test_user_bubble_lists_text.py` (node) hold the cases.

### The placeholder

The empty composer's placeholder is a `<div class="cm-placeholder">` of the bundle's own (`placeholderPlugin` in `entry.js`),
a child of the editor's box beside the scroller and **not inside the contenteditable**, drawn over the empty line (absolutely
placed, one line, an ellipsis for a text longer than the row, no pointer events), and in the DOM only while the document is
empty and no composition is under way (it goes at `compositionstart`, comes back at `compositionend`). It replaces CodeMirror's
`placeholder()` extension, whose widget is a non-editable `<span>` inside the empty line: the line then has three places for the
caret (before the span, after it, before the `<br>`), a tap past the text's middle puts the browser's own caret after the span,
CodeMirror leaves it there since all three are document offset 0, and the caret and Android's handle are drawn at the end of
"Message the session". With the placeholder out of the line, the empty line is a lone `<br>` and the caret has one place, the
line's start. (Measured in headless Chromium: the caret of a DOM selection after the span was painted 140 px along; taking the
span out of the flow with CSS was no cure, since Chromium then paints no caret at all beside a non-editable span.) The phone's
own tap and handle cannot be driven here; `tests/test_composer_caret.py` finds the caret in a screenshot for each place the
selection can be, and checks the placeholder's place, its ellipsis at 360 px and its going with a composition.

**The words follow the page's language.** The placeholder (the short text on a phone, the long one wide, the touch variant on a tablet) and the
editable's `aria-label` are set in one place, `paintComposerWords` in `app.js`: at start, on every language change, on a width or touch-mode change
(the placeholder) and after every `setText`. `setText` is the one caller of `resetDoc`, which builds the editor's state again from the extensions it
was created with, and those hold the words of the moment of creation; before `paintComposerWords` a send, a session switch or a draft put back brought
them back, so a page made before the saved language arrived (or in the other language) showed English over a Korean page. `tests/test_composer_words.py`
holds the cause (a model of `resetDoc` running the real functions in node) and `tests/test_composer_words_ui.py` the page.

**Bold beside Korean, Chinese and Japanese letters.** Plain CommonMark leaves `**"x"**` as asterisks when a Korean letter
follows with no space, so the page takes the emStrong tokenizer of `marked-cjk-friendly` (MIT), vendored as
`static/vendor/marked-cjk-friendly.js` with its version and notice in the file's head; `tests/test_cjk_emphasis_ui.py`
holds it.

### The bundle

`static/vendor/cm6-composer.min.js` is CodeMirror 6 (`@codemirror/state` 6.7.6, `view` 6.43.13, `commands` 6.11.1, with
`@codemirror/language` and the lezer packages that `commands` pulls in) and `entry.js`, as one classic script with the global
`cm6Composer` (`createEditor`, `resetDoc`, `setPlaceholder`, `EditorView`, `EditorState`, `EditorSelection`, `LIST_RE`,
`versions`). The repo has no npm build, so it is built in a scratch directory and the output committed, the way `marked.min.js`
and `purify.min.js` are vendored, with no CDN at runtime. The recipe, the pinned versions, the lockfile, the license and how to
rebuild are in `web/vendor-src/cm6-composer/README.md`; a change to `entry.js` or to a version is a rebuild and a commit of the
bundle with it. The one function that counts a numbered list is `renumberLists` of `overtype` 2.8.0 (MIT, Copyright (c) 2025 David Miranda), vendored
as `renumber-lists.js` with its notice (`LICENSE-overtype`, and the bundle's banner). It is MIT; CodeMirror needs no other file at runtime (its styles are injected by the script).

### Timing

Temporary: a load that is slow on a phone while the server answers every request in milliseconds needs to be seen from the
page. So `app.js` leaves a `performance.mark()` at each step of a load (`perfMark`, first thing in
the file): `app.js start`, `init`, `sessions:request`, `sessions:response`, `sessions:rendered`, `sessions:painted`,
`restore`, `select`, `stream:open`, `stream:opened`, `stream:first-event`, `stream:reset` (count, bytes),
`history:rendered` (count, bytes, ms), `history:painted`, `overview:rows` and `jobs:rows` (the list's first rows on screen,
before the scripts that work it when they are drawn early, *The first rows come before the scripts* under *Deploying*),
`overview:painted` (the Agents page's list drawn from an answer by the page's scripts, so its controls work), `usage:painted`
(the Usage page's figures drawn), `jobs:painted` (the same of the Jobs table), `stream:append`, `version` (the server's and the page's),
`reload` with its cause (`auto`, `banner`, `menu`, `overview`, `late`), `sessions:error`, `fetch:retry`, `fetch:error`,
`stream:error`, `sw:registered`, `sw:statechange`, `sw:updatefound`, `sw:controllerchange`. A mark costs microseconds,
stays in the page.

**The open record** (always on, the owner's pages, no switch): each page load posts one record named `open` to the same log: the
ms of the first of each load step above (`at`), their counts and bytes, the navigation timing and type, the build, whether the
worker controls the page, the page's resources as totals (count, fetched, bytes, slowest) and its long tasks, the page the launch
opened (`page`: a route name such as `chat`, `board` or `session`), `device` (`phone` or `desktop`, by the window's width) and
`headless` (the browser is a headless one, so a check or a lab run). No address, query, session or item name or id, title or page
text. Sent when the page is shown (`history:painted`; on the Agents, Usage and Jobs pages their own `overview:painted`,
`usage:painted` or `jobs:painted`), when the page is hidden or left, or after 60 s (`why`). With the flag on, the full recorder runs instead.

A person's loads and check renders: a render through `sala view-door` writes no record at all, because the door forwards GET
and HEAD only and the record is a POST. A test or a lab server writes to its own state directory. A headless browser pointed at
the real server any other way is recorded with `headless: true`; leave those out when reading load times.

- **Enable** by opening `https://sala.example.com/?debug=timing` (your sala address) once in the browser (on the phone: in Chrome, then
  the installed app keeps it: the flag is `localStorage` `sala.debug.timing`); `?debug=off` clears it. With the flag the
  block at the top of `app.js` loads `static/timing-debug.js`, which posts to `POST /api/debug/timing`: the marks with
  their details; a `hello` (the browser, short; standalone or not; whether the worker controls the page; the build; the
  navigation timing: type `navigate`, `reload` or `back_forward`, redirects, response start, DOMContentLoaded, load);
  the resource timing of the page's own files and API calls (duration, time to first byte, bytes transferred, 0 for
  the cache, the status, how long the worker took before the request went out); long tasks (over 50 ms);
  visibility changes, `pageshow` (from the back/forward cache or not), `pagehide`, online/offline; errors thrown
  (message and place); the viewports (`viewport`, for the composer cut off under the screen's edge, see *The screen's
  height*: the visual viewport's height, offset and scale, `innerHeight`, `clientHeight`, a measured `100dvh`, `#app`'s
  height and the `--app-h` set, the composer's box with its row's and the model line's bottoms, its bottom padding,
  whether the composer has the focus; at start, on a resize of the visual viewport or the window, a scroll of the
  visual viewport, the composer's focus or blur, and once settled; only when a value changed). Every record carries the
  page load's id (new each load), the client's id (kept in
  `localStorage`) and the ms offset from the navigation's start. Batched for 300 ms, sent with `fetch keepalive`,
  with `sendBeacon` at `pagehide`; at most 1000 records a load; never a message's text or anything typed.
- **Read** over the socket:
  `curl --unix-socket "$XDG_RUNTIME_DIR/sala-web/sala-web.sock" 'http://x/api/debug/timing?n=500'` gives one line a
  record, `HH:MM:SS.mmm load client +ms name k=v …` (the time in the `SALA_TZ` zone, the server's; `+ms` the page's offset), the last
  200 by default, up to 2000; `?raw=1` the JSON lines. The log is `$XDG_STATE_HOME/sala-web/timing-debug.log`
  (`debuglog.py`: mode 0600, rotates past 2 MB to `.1`).
- **What it shows next time:** where a load's time went, as gaps between one load's marks (navigation start →
  `app.js start`: the files; `sessions:request` → `response`: the API; `response` → `sessions:painted`: the sidebar;
  `stream:open` → `stream:reset`: the history's download; `reset` → `history:rendered` → `history:painted`: the render,
  with its `longtask` lines); every reload with its cause (`reload cause=banner`, the update banner's button; `auto`, a
  hidden tab's; `menu`; `overview`), so a loop or a tap storm reads from the log; `hello nav.type` and `redirects`
  and a `resource … status=` other than 200 (a proxy redirect or a 5xx on the phone's path); `sessions:error` and
  `fetch:retry` (a request that failed or was retried); the `sw:*` lines (whether the worker held the load).
- **Measure** without a phone: `uv run --frozen python tools/measure_load.py` (in `web/`) serves a fleet of fake
  sessions and a 200-message transcript of a few hundred KB (`tests/bigfixture.py`) to a headless Chromium with 6x CPU
  throttling and a slow-4G network (`--cpu`, `--rtt`, `--down`, `--messages`, `--bytes`, `--runs`, `--json`), once
  cold and once reloaded under the worker, and prints the marks, the resources, the long tasks and the CPU profile.
  A trace put the render's time in style and layout of the thousands of nodes
  the messages make (forced by the scroll to the bottom), in a second layout of everything when the web fonts arrive,
  and in building the nodes (markdown, sanitizing, one `innerHTML` parse per copy button, a rescan of the chat for
  each message's place). The render builds a reset's messages in a fragment and swaps them in at once, pairs a
  result with its call through the fragment's own map, clones the copy icon and appends the sanitized markdown as
  nodes (the same tree as a one-shot parse: `tests/test_timing_debug.py` checks it on the long transcript).
- **Remove** when the slow load is understood: the block at the top of `app.js` and its `perfMark(` calls
  (`reloadPage(cause)` can keep its argument), `static/timing-debug.js`, `timingdebug.py` with its entry in `appstate.py`'s
  `debug_logs`, `tests/test_timing_debug.py` (the render checks in it are worth keeping), this section and the row
  under *API*; `tests/bigfixture.py` and `tools/measure_load.py` stay as the render's fixture and tool;
  `debuglog.py`, the `/api/debug/<kind>` routes and `debug_logs` go too when this is the last debug log; the log file goes with `~/.local/state/sala-web/timing-debug.log*`.

