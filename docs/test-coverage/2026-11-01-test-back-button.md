### `web/tests/test_back_button.py`: +6 (one test over 3 links and 2 widths, a link in a reply to sala's own page stays in sala)

On a phone, a sala link inside a reply opened Chrome's in-app view, not sala. Every link a reply renders is `target=_blank`
(md() in `app.js`) and the click handler that routes `#s=` and `#sessions` links through `go()` skipped any link with a target. It now
lets `_blank` through, still bounded by its same-origin, same-path, sala-route test. The test renders a reply with `md()` and
dispatches clicks: a bare `#s=<name>`, the full-origin URL, `#sessions`, and the paths `/s/<name>` and `overview` plain-clicked are sala's (`defaultPrevented`) and leave the
sidebar click's history (a phone's one entry becomes the view, a browser pushes one); ctrl, cmd, shift, alt and a middle click on the
same link are left to the browser; a stackshot link, a GitHub link and another path of sala's own origin are left to the browser; every
link keeps `target=_blank` and `rel="noopener noreferrer"`. It fails on the old `app.js` and passes on the new one. Not checked: the
installed app on a phone.
