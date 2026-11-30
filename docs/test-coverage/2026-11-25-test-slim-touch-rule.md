### `web/tests/test_slim_touch_rule.py` new, 8, and `web/tests/test_slim_touch.py` new, 4: a one-line row's button is slim under a finger on every page (Wed Nov 25th 2026)

The slim 30 px button with a 44 px tap area lived only in `index.html`'s own style (Send, then Reload as a second copy), so `/chat`, which does not load that style, kept a tall 44 px Send. The rule is now one
class, `.slim-touch`, in `style.css` (which every page loads), and the style guide in `web/README.md` says a one-line row's button takes the class and never a copy. A wrong answer is a second copy of the rule
in a page's style, a Send or Reload on a page that does not load `style.css`, a button without the class, a tap area under 44 px, a button drawn taller than 30 px, or a page that scrolls sideways.
`test_slim_touch_rule.py` is pure text: the rule is in `style.css` once (the `--ctl: 30px` rule and the `::after` box with `inset: -7px`, in one coarse-pointer block), `inset: -7px` is nowhere else under `static/`,
`index.html` sizes neither Send nor Reload under a finger, `#send` and `#reload-btn` carry the class, and every page with a Send or Reload loads `style.css` (when this row was written `/chat` was a page of its own with its own Send; its checks went
with the page, see the fourth step of the chat session below).
`test_slim_touch.py` holds it in a headless Chromium on a touch screen: the main page's Send and Reload drawn 30 px high with a 44 px `::after` box at 412 and 320 px, no sideways scroll at 412 and 320 px, and the Send 32 x 32 with no `::after` box under a mouse at 1280 px.
The text test also holds that `--ctl` is defined once, in `style.css`. Not covered, and why: a physical phone's touch
handling (the tap area is read from the layout, not from a finger; the hit test is held for the main page in `test_composer_touch_row.py` and `test_update_banner_look.py`).
