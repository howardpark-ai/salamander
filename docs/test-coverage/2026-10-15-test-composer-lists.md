### `web/tests/test_composer_lists.py`: new, 14 (Thu Oct 15th 2026)

Tab as an indent and lists that continue in the composer (`web/README.md`, *The composer*, "Tab and lists"). The rule's
first loss applies: these keys edit an unsent draft under the owner's hands, and the session receives the text the box shows,
so a wrong edit, a lost caret or a payload that differs from the box is a message they did not write. Every check guards one of those, or the way out of the key trap. Headless Chromium, trusted keys over DevTools, on a desktop and in emulated
touch mode: Tab in the empty box is two spaces with the focus still in the box and nothing sendable, mid-line at the
caret, over a selection in its place, twice in a row never a focus move; Shift+Tab takes two, one or no leading spaces off
the caret's line alone with the caret and a selection kept on their text, and with none to take neither moves the focus
backwards; Tab on `- `, `* `, `1. `, an empty `- ` and an indented item nests it with the caret on its text (a caret put at the line's
start too; a range from the line's start keeps its start before the marker), a dash without
its space, `1.a` and a dash mid-line are plain lines; a selection across lines indents and outdents every line it touches
(a selection ending at a line's start leaves that line out; two, one and no spaces taken per line; backward stays
backward; list lines nest as lines; nothing to outdent changes nothing). Escape then Tab leaves the box (the focus moves
on, the text untouched) and a focus back, a key press after Escape, or the one passed Tab arms it again, while a second
Escape or a Shift pressed alone does not. The guards, on synthetic keydowns the handler must leave alone: Tab with Ctrl,
Alt or Meta, with Shift+Ctrl, with `isComposing`, with `keyCode` 229, Shift+Enter with either, and all of them between a
`compositionstart` and a `compositionend`, each not prevented and the text as it was, the keys the page's again after the
end; a DevTools IME composition with a 229 key during it and Tab nesting after the commit. Lists: Shift+Enter on a
desktop continues `- a`, `* a`, `1. a` (`2. `), `9. a` (`10. `), an indented item with its indent, a list after a blank
line, and the item typed on continues again; the empty item ends the list leaving the line empty (the indent gone too, a
numbered item, an item of spaces alone, a middle item between two), the box empty again after the only item, and the
next Shift+Enter is the plain break; mid-line splits the item with the caret after the new marker, a selection within the
line is replaced then continued, a caret put at the line's start or inside the marker is at the item's text, so Shift+Enter there splits the item,
a range from the line's start and a selection across lines get the browser's own break; the `- ` typed stays the text `- `; plain lines (`a - b`, `-x`, `1.a`, `1) a`, `-`) break as before.
Touch mode: Enter continues and ends a list, Enter on a plain line stays a new line, Shift+Enter and Tab from an
attached keyboard do the same, the Send button and Ctrl+Enter send the box's text. The payload of a six-line draft with
nested and numbered items and a blank line is the box's text byte for byte on a desktop and in touch mode, a trailing
marker included, and the pending bubble shows it; Ctrl+Z takes back a continuation, a nest, a multi-line outdent and a
list's end one key each; a draft with its indents and markers survives a reload. Not checked: a physical phone (an on-screen keyboard: whether it commits a composition before its Enter, what its Tab arrives as), a CJK IME, Firefox or
Safari (whether `execCommand` is there; the fallback splices the text and dispatches the event itself), the production
service.
