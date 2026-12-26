## The screen's height

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_composer_fit.py`, `test_landscape_keyboard_ui.py`

The shell, `#app`, is as tall as the part of the page on the screen: `app.js` ("the shell's height" section) sets
`--app-h` on `<html>` to `visualViewport.height` on every resize and scroll of the visual viewport, resize of the
window and return to the page, and `style.css` sizes `#app` (and the sidebar at a phone's width) from it, `100dvh`
without the script. The composer, the sidebar and `#main` pad the safe-area insets (`viewport-fit=cover` above), so
the compose row sits above the gesture bar. The keyboard shrinks the visual viewport the same way
(`interactive-widget=resizes-content` in the viewport meta: the keyboard resizes both viewports, which keeps the
composer above it and the visual viewport unscrolled); a pinch-zoom shrinks it in CSS pixels without hiding anything,
so above scale 1 the variable is dropped and `100dvh` holds.

iOS WebKit ignores `interactive-widget`: with the keyboard up it keeps the layout viewport at full height and scrolls
the page up by about the keyboard, so `visualViewport.offsetTop` is above 0 and a shell of the right height at the page top
would have its title bar above the screen and an empty band under the composer. `app.js` therefore also sets `--app-top` to
`offsetTop` (unset at 0, so Android Chrome and desktop are as before, and dropped with `--app-h` above scale 1), and
`style.css` places `#app` (`position: relative; top`), the sidebar at a phone's width and the shell drawer's bottom by it.
An iPhone in landscape is wider than 760 px and takes the wide layout, whose toggle and header block, edge strip and closed
sidebar are `position: fixed` from the layout viewport's top, so they follow the offset too: `--fixed-top` (the block's top)
is `--app-top` plus `--inset-top` (the safe area and the update banner), the strip and the closed sidebar start at
`--app-top`, and the sidebar's own `padding-top` keeps `--inset-top` only, because docked it sits in `#app`, which the
offset has already moved.

iOS also keeps reporting `safe-area-inset-bottom` (the home bar's 34 px) while the keyboard covers the home bar, so a composer
that pads it would leave about 44 px of empty band above the keyboard. `fitShell` therefore sets the class `kbd-up` on
`<html>` while the soft keyboard is up, and `style.css` drops the bottom inset under it: the composer pads 10 px (instead of
`10px + env(safe-area-inset-bottom)`), the New session form at a phone's width 24 px and the shell drawer 0. The class is on
when all three hold: an editable element has the focus (`input`, `textarea`, `select`, `[contenteditable]` or an `iframe`, the terminal's frame, read from
`document.activeElement`; a button or a checkbox opens no keyboard), `innerHeight - visualViewport.height` is over 100 px (on
iOS the layout viewport keeps its full height, so the difference is about the keyboard's height; on Android Chrome the
keyboard resizes both viewports together and a bar's lag is about 50 px, so it stays near 0 and the class stays off), and the
scale is at most 1.01 (it is removed with the variables while zoomed); once on, it stays while the viewport is short even after the
blur, because iOS keeps the visual viewport shrunken until the keyboard's closing animation ends (the inset would otherwise push the
composer up for those frames), and goes when the viewport is back. A hardware keyboard (an editable focused, nothing
covered) and every state without a keyboard keep the inset, so with the keyboard down nothing changes. `focusin` and `focusout`
run `fitShell` like the viewport events, so a focus change updates it, and the late pass after 350 ms stays.

Why not `100dvh` alone (seen on Android Chrome): right after a keyboard
image paste and the keyboard's close, the composer's lower half (the paperclip, the send button, the model line) sat
under the screen's bottom edge for a while with nothing changed. `100dvh` and
`innerHeight` are the layout viewport, which Chrome on Android brings up to date only once its own bars (the address
bar; the strip it draws over the gesture bar, which it hides while the keyboard is up) have finished showing or
hiding, and not on every frame of the change; after the keyboard's close it can stay at the taller, bars-hidden height
while the bars are back, and a page that cannot scroll gives it no scroll to lay out again on. The visual viewport is
what the browser draws, kept current through those transitions. Sources: the Chrome blog on the keyboard's resize
behaviour (`interactive-widget`), Chrome's edge-to-edge migration guide (`viewport-fit=cover`, the dynamic
`safe-area-inset-bottom`), MDN's Visual Viewport API ("what is actually visible on the screen") and viewport units
(the dynamic viewport's size "is not stable"), web.dev on viewport units ("updating is throttled as the UA UI expands
or retracts").

`tests/test_composer_fit.py` drives the keyboard (both viewports shrunk, a chip row pasted, both restored), a bar
(a shorter layout viewport) and the stale state (the visual viewport shorter than the layout viewport, staged by
shadowing `visualViewport.height`: the protocol cannot produce it) in a headless Chromium, and checks the composer's
box against the visible area at each step; iOS's offset is staged the same way (`offsetTop`, `height` and `scale`
shadowed, `resize` and `scroll` dispatched) and `#app`, the title bar, the composer, the sidebar and the drawer are checked
against it, in the narrow layout and in the wide one (844 x 390: the block, the strip, the peeking and the docked
sidebar, an update banner); the keyboard's `kbd-up` class is checked with Chromium's safe-area override (34 px): on with an editable focused at the iOS
stage (composer 10 px, New session form 24 px, drawer 0), off with nothing editable focused, with the keyboard unstaged, at
the Android lag (the threshold is 100 px) and under a zoom; a gesture bar, Chrome's insets, its transitions and WebKit itself
(not run in these tests) are a phone's to show. On an iPhone, with the keyboard up, the composer sits directly on it with no band
(also in the New session form and the shell drawer). On an iPhone, portrait and landscape: tap the composer (keyboard up: the title bar at the top of the
screen, the composer directly on the keyboard, no empty band; in landscape the toggle and the name sit on the title bar, and
the peeking or docked sidebar starts at the screen's top). **The check on the phone**, in a Chrome tab and in the installed app, each: open a session, tap the
composer (keyboard up: the composer whole above the keyboard, the chat still showing), paste an image from the
keyboard (a chip row above the input, still whole), close the keyboard with the back gesture (the composer whole above
the gesture bar, the model line under it visible), scroll the chat up and down (the same), switch to another app and
back (the same), rotate and back (the same). With `?debug=timing` on, every step leaves `viewport` lines in the
timing log; a `compBottom` above `vvH` there is the cut-off caught.

