## Canvas pages

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_mockup_redirect.py`, `test_v3_preview_read.py`

Design pages are canvases on the board. sala stores and serves none: `GET /mockup/<n>` is only the old address of a page, kept so a link in an old reply still leads somewhere. With `SALA_CANVAS_FORWARD` on (`on`, `1`, `true` or `yes`) and
`SALA_CANVAS_FORWARD_URL` set to the board's `https://host[:port]` (nothing after it), `GET` and `HEAD` of `/mockup/<n>`, `<n>` being plain digits (up to 15), answer a 302 to `<base>/canvas/<n>` (a leading zero is dropped). The target is built
from the configured base and the integer alone: no part of the request (host, query, the rest of the path) reaches it. Every other address under `/mockup` (not a plain number, a trailing slash, a version path) answers 404 with the text `no such Canvas`,
and so does every address while forwarding is off or the base is not valid (the last also logs one warning line). Any method but GET and HEAD is a 405 with `Allow`. Both settings are read at each request (the environment, then sala's config file).
The service worker has no fetch handler, so it never touches `/mockup/`.

There is no sign-in of its own: sala-web has none and the proxy in front of the site is the sign-in ([web-proxy.md](../../../docs/web-proxy.md)); the route is served by the same app, so it is inside that sign-in.

Every response under `/mockup/` (a 302, a 404, a 405) carries the headers it carried when it served pages, kept as they were (`mockup.HEADERS`):

```
Content-Security-Policy: sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com data:;
  img-src data:; media-src data:; connect-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Cache-Control: private, no-cache
```

`tests/test_mockup_redirect.py` holds the route: a number is a 302 to the configured canvas (also for 23, 169 and 170), nothing but plain digits is ever redirected (dot-dot paths, encoded slashes and backslashes, CRLF, signs, non-ASCII digits, a 16-digit number, a request that
names another host), forwarding off or a bad base is a 404, and the worker has no fetch handler.

**Links to this address.** Every link to a mockup address of sala's own (`/mockup/<n>`, same origin), in a reply (markdown, or a bare address in a prompt, a notice or a tool result) or in a link card, has `target=_blank` and `rel="noopener noreferrer"` (`linkTarget` in `app.js`), so it opens in a new tab and the chat's page is never left: a link that followed the page's own tab made the browser ask "Leave site?" and lost the session page. One exception: in the installed app (display mode `standalone`) a new tab is a new app window whose Back closes the whole app, so a link to a page of sala's own origin carries no `target` and no `rel` there and opens in the same window; a link to another origin stays `_blank` everywhere. Sala's own chat addresses (`s/<name>`) are as before (taken by sala, no reload). `mailto:`, `tel:` and in-page `#` anchors are as before.

**Link cards.** The chat strip draws a link card only for a `/mockup/<n>` link of this site and for a claude.ai artifact link. A link to the board's own `/canvas/<n>` address gets no link card.

**In the item sheet.** The v3 item sheet (`static/v3-item.js`) shows the item's first canvas inline, under the Canvas heading and above the ask's options, with the canvas's link card under it (the way to open it full size); a second canvas stays a link. The card's address is `mockup/<n>` for an item of the home board and `mockup/<board>/<n>` for an item of another listed board (the item's answer names that board in `board`), so the canvas opens on the item's own board, not the home board's canvas of that number. The page reads `GET /api/v3/canvas/<n>` (`previewpanel.py`), which reads the board's `GET /client/canvases/<n>` (`{number, title, html}`) and answers `{number, title, html, csp}`. The board is the item's own, read the way the item itself is (`?ref=<the item's reference>`, `itemref.py`): a listed other board is read with its own address and token from the boards file, any other reference (and none) the home board. The read takes at most 3 s and is kept 5 s per board and number; it runs off the page's thread, so the sheet never waits on it. The html goes into an `<iframe>` as its `srcdoc` with `sandbox="allow-scripts"` and nothing else (never `allow-same-origin`, so the canvas cannot reach sala's page, its cookies or its API) and the `csp` limits the old `/mockup/` address was served with. The frame's own page sets its colours; the box around it sits on the page's tokens in light and dark. A desktop shows it at 480 px; a phone (up to 640 px) collapses it to 220 px with an **Expand** button (**Collapse** to fold it back, up to 560 px open), and a collapsed frame takes no touch, so a swipe over it scrolls the sheet. A canvas the board cannot return (404, a refused token, a timeout, an unreachable board, an answer with no html) leaves the link alone and one quiet line, never an error. Tests: `tests/test_v3_preview_read.py` (the route, with a stand-in board per board) and `tests/test_v3_item_preview_ui.py` (browser).
