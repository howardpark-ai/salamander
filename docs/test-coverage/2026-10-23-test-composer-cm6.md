### `web/tests/test_composer_cm6.py`: new, 13 (Fri Oct 23rd 2026: the composer on CodeMirror 6); 17 since Sat Oct 24th 2026

The composer moved from a hand-made contenteditable to CodeMirror 6 (`web/README.md`, *The composer* and *The bundle*). The
rule's first loss applies twice over: the box holds an unsent message under the owner's hands, and what the session receives is
the document, so a marker typed into the text, a caret that lands inside one, a Backspace that eats the wrong thing or an IME key that edits the box is a message they did not write. The bundle is vendored (a minified script with the MIT banner, the exact
versions of `@codemirror/state`, `view` and `commands` in the banner, the README and `package.json`, the lockfile's resolved
versions, the recipe's files, nothing fetched at runtime, loaded before `app.js`, served from `/static` with no other script on
the page, CodeMirror's EditContext off in the source and the bundle). Headless Chromium, trusted keys over DevTools: `- a` is
drawn as a dot (a widget with `contenteditable=false`, its glyph in from the line's left edge and clear of the text, in the muted
colour) while the document stays `- a`; the new line continues the list and the box's text is sent byte for byte with no
glyph in it, bubble included; `1. ` keeps its number in a styled, hanging marker, `* ` is a dot, a nested item sits further in,
`-a`, `1.a` and a dash mid-line are no lists, a long item wraps under its text. The caret: ArrowLeft from the text start goes
to 2 and stops there on the first line (not 0, never 1); the indent is part of the marker; numbered items;
vertical motion onto the marker's columns lands on the text; a programmatic move inside a marker or to the line's start is
put on the item's text, and a selection end inside it on an edge; Shift+Left extends over the whole marker; a tap on the dot
or left of it lands on the item's text, right of it in the text; the "- " typed at a line's start leaves the caret on the
text, and spaces put in front of a marker by the page make a nested item with the caret on its text. Backspace at an item's
start takes the marker and indent and leaves the text (`- abc`, `  - abc`, `1. a`, an empty last item, a nested star, the only
empty item), the line then has no dot, no padding and its text at the left edge, Backspace elsewhere is the ordinary one, the
next one after leaving deletes a character, a selection with markers in it is deleted whole. An IME composition in an item:
the marker stays drawn while it composes, commits after the marker, the composition events are as typed, an Enter key with
`keyCode` 229 sends and adds nothing, a Backspace with `keyCode` 229 at the item's start does not leave the list, and a
numbered list typed with composed text sends as typed. A paste of an image in a list item is a chip and the document is as it
was; a text paste with an HTML flavour is the plain text in one undo step; a file dropped on the editor is a chip and never text
(CodeMirror's own drop would read it as text); after a send Ctrl+Z does not bring the message back and Ctrl+Y redoes typing; a
list draft is stored as plain markdown and comes back drawn after a reload. The look at 320, 390 and 1280 px in both colour
schemes: no sideways scroll, the row and the send button inside the screen, 22 px lines, past 40vh the editor scrolls instead of
growing, text and marker contrast at least 4.5 against the row, and the colours are the app's variables of the scheme; the
empty box is the send button's 30 px and grows two lines at 22 px each.

Added for Sat Oct 24th 2026: the bullet was too small and the cursor could move in front of it; `- ` still becomes a bullet and both are fixed: four tests. The bullet is a disc the theme draws, measured from a DevTools screenshot of the marker box and of the item's own letters (`xxxx`), in the dark and the light scheme, on an item and a nested one: at least 0.45 and at most 0.8 of the font size across and as high, round (width and height within 2 px), at least 1.5 times the ink of the `•` glyph it replaced (measured in the text's font on a canvas), its middle within 2 px of the middle of the letters' ink, the marker box still 1.5em wide with the text clear of it, the `•` still in the DOM and unpainted (`-webkit-text-fill-color`), the document and the nested disc's place unchanged. The caret rests at the item's text and never before the marker or in it: put at every offset from the line's start to the text's start, for `- `, `* `, an indent of one and two levels, `1. `, `12. ` and an empty item, on the first line and on later ones with plain lines around; a programmatic selection (`selectOffsets`, a dispatched selection); the `- ` typed at a line's start; Home from the text, from mid-text, on a later line and twice in a row; ArrowLeft stops at the text on the first line and goes on to the end of the line above elsewhere (two keys, then one character back), on indented and numbered items too; ArrowRight from the end of the line above; ArrowDown and ArrowUp onto a list line from several columns; Ctrl+Left, Ctrl+Up and Ctrl+Down; a tap left of, on and right of the dot, on a later line and on a nested item; a range from the line's start survives (Select All, Shift+Left over the marker, Right collapsing it to the text). Backspace where the caret lands (a caret put at the line's start) leaves the list, typing there goes into the text, and the text sent is `- item` with no glyph. An IME composition from a caret put at the line's start (`- `, a nested item, `1. `, in front of text) stays after the marker with the marker drawn at every step and commits after it. Not checked: a physical phone (an on-screen keyboard's Enter, Backspace, image chip and IME composition through CodeMirror without EditContext), Firefox and Safari, the font.

Changed with it, because the editable's DOM is CodeMirror's now and no longer a text node: `test_composer_editable.py`,
`test_composer_touch.py`, `test_composer_lists.py`, `test_back_button.py` and `test_composer_fit.py` read the text through
`getText()` and the placeholder as CodeMirror's `.cm-placeholder` (not a `.blank` class and `::before`); the hand-made editable's
DOM-shape checks (how the browser's `<div>` and `<br>` read as lines, the `html` of the box) are gone with the walk they held; a
caret inside a marker is not a state any more (the Tab cases keep the caret before the marker, the Enter case at the marker's
edges); Ctrl+Left by words is the editor's; an `<img>` lift is checked with CodeMirror's own `cm-widgetBuffer` images left alone;
`#input` is a `contenteditable="true"` with `-webkit-user-modify: read-write` (CodeMirror's plaintext-only is overridden) and
`break-spaces` wrapping.
