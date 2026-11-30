### `web/tests/test_sidebar_hover.py`: new, 10 (the sidebar on a wide screen, Fri Oct 23rd 2026)

On a wide window the sidebar is over the page and closed on every load (it starts closed, the left edge or the title
bar's button slides it in, moving away hides it, a click on the button keeps it open for that page only, nothing kept).
Headless Chromium at 1280 px with real DevTools mouse events. Held: it starts closed and takes no room (`#main` at the left
edge, the sidebar `position: fixed`, the old in-sidebar hide button gone); the pointer on the 8 px strip along the left edge
slides it in (`body.side-peek`, the page does not move) and leaving closes it, a pointer on the sidebar itself keeps it; the
button does the same, stays above the sidebar in its header with the brand clear of it, and the way from the button down into the
rows does not shut it; a click pins it (`side-pin`, `aria-expanded`), the pointer may leave, the next click closes it at
once though the pointer is on the button, and a reload starts closed; **no pref is read or written**: a `sideHidden: true`
left in `prefs.json` opens nothing and is not in the page's `state.prefs`, the page makes no PUT to `api/prefs` through all of
the above (every request recorded), the file is byte for byte as it was, the endpoint no longer serves the key and refuses a
PUT of it (an old page's write is refused, not kept) and drops a leftover one on the next write, and no source file of the page
mentions `sideHidden`, `side-hidden` or `side-hide`; the sidebar stays while the New session form is up and goes when it closes; a
phone keeps its drawer (no edge strip, the pointer does nothing, a tap opens `side-open`); the stylesheet's wide rules and
the keyboard's `:has(:focus-visible)` are present. Existing suites changed with it: `test_back_button.py` (`tap` brings the
sidebar in by the pointer before a tap on a row), `test_header_fold.py` and `test_board_items_ui.py` (the wide header is the
whole window now: the defect's width is 762 px, not 1000), `test_composer_fit.py` (the composer at the left edge, the sidebar
fixed), `test_new_session.py` (the button opens the sidebar before the New session popover), `test_prefs.py` (the default
without the key). Not checked: how it feels (the 250 ms before it leaves, the 8 px strip, the 0.18 s slide), a touch screen
wider than 760 px (a tap fires the mouse events, so it should peek and pin; nothing here tapped), a real keyboard's Tab into
the closed sidebar.

#### `web/tests/test_sidebar_hover.py`, follow-up: a pinned sidebar docks (Fri Oct 23rd 2026)

A sidebar open by hover may sit over the title bar; one toggled on by clicking the icon should not. The file is now 15 tests. A PEEK (pointer on the left strip or the button) still slides over the page, title
bar included: the page does not move, the button stays above it. A CLICK pins and DOCKS it: the sidebar is `position: static`
beside the page, `#main`, `#top`, the overview and the composer start at 280 px and end at the window's right edge, the title bar's
children are all right of 280, the button is in the title bar and is the element at its own centre, nothing scrolls sideways, the
edge strip is gone, and the pointer going to the left edge, onto the sidebar and away changes nothing; the next click closes it at
once (no slide-out over the title bar: the page is back at 0, `position: fixed`, closed, and it stays closed); hover then click: the
sidebar's left edge is sampled on every frame through the click and a second of rest and is 0 in every sample (never off the edge,
never sliding), then `side-pin` alone; docked, the chat view's composer and title bar span 280 to 1280; a reload starts closed.
`test_a_click_pins…` became `test_a_click_docks_it_beside_the_page…` (the second click now hits the button where the docked layout
put it), `test_no_pref_is_read_or_written` follows the button the same way. Not checked: how the dock feels (the page jumps right
by 280 px at once, no animation, by choice: a peek that becomes a pin does not move the sidebar itself), a window resized across 760
px while docked (the existing media-query handler clears both states), a touch screen wider than 760 px.
The toggle no longer sits in the title bar: it is fixed at the top left and does not move when the sidebar docks (see `test_sidebar_fixed_head.py`).
