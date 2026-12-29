## Deploying

A change takes the salamander repo's path (`../CONTRIBUTING.md`): a branch in a worktree of the repo, the checks
below run in its `web/`, a PR against `main`, and `release.sh <pr>`, run by the releaser, which waits for CI, merges
and runs `deploy.sh` in the production checkout. For a file under `web/` the deploy fast-forwards `main` (static/ is
live from here on), runs `uv sync --frozen` in `web/` and restarts `sala-web.service` (the restart drops no request:
the socket is systemd's). A change under `web/` that only holds tests or documents (`web/tests/`, `web/docs/`, `*.md`,
`web/LICENSE*`, `web/.gitignore`) does neither: a running server reads none of them, so it is not synced or restarted for
it. The list is `web_file_inert` in `../deploy.sh`, the one place, held by `../tests/deploy.sh`; a change that also touches
any other file under `web/` (code, the page's files, `uv.lock`, a unit, `tools/`) runs the step as before. CI, the `web` job of `.github/workflows/tests.yml`, runs the same checks for a change
under `web/` and none of sala's suites; a change outside `web/` runs none of these.

```sh
# in the worktree's web/, before the PR:
uv run --frozen pytest
find src -name '*.js' -not -path '*/vendor/*' -print0 | xargs -0 -n1 node --check
```

What open browser windows see:

- **The page's version** is a hash of the content of the page's own files, `pageversion.py`: every file under `static/`
  (the HTML shells, the scripts, the vendor files, the fonts and icons, the manifest, the service worker) by path and bytes, the
  style sheets (`*.css`) left out. It carries no file time and no commit, so the same files give the same version, and a
  release that only changes server code, tests or documents (a restart) leaves it as it was. It is `version` in
  `GET /api/config`, in the first event of every SSE stream (`event: version`) and in a `<meta name="sala-web-version">`
  in the page. The style sheets have a version of their own, `styles` (the same three places,
  `<meta name="sala-web-styles">`), a hash of the `*.css` files. A `<style>` block inside `index.html` or `terminal.html`
  is part of that HTML file, so a change to it is a page change.
- **What the browser keeps.** The page names each script, style sheet, font and icon with `?v=` and that file's own hash,
  so a release gives a new address only to the files it changed. A file asked for by a version of what it holds now (its
  own hash, or, for a script or sheet, `version` or `styles` of its whole set) is answered
  `private, max-age=31536000, immutable`. Everything else under `static/` (an address with no `?v=` or an old one, the
  icons the manifest and the service worker name), the pages, the manifest and the service worker are `no-cache`: asked for
  again at every load.
- **Compression.** The static files (the font, a woff2, and the PNG icons are compressed already), the pages and the JSON
  answers go out gzipped to a request that takes it (`compress.py`).
- **Minified as served.** A script or style sheet of ours asked for by the current version of its file, as the served page asks,
  goes out minified by esbuild (`minify.py`; the binary comes with `uv sync`, from the `esbuild-bin` wheel). Nothing generated
  is kept in the repository and the release has no build step: the first request after a restart or a change minifies the file
  and keeps the result in memory, with its Brotli form for a request that takes it. Each file is minified on its own, so the names one script takes from another stay. Any other
  address, and `vendor/`, is served as the file is; so is everything when esbuild cannot run (a warning in the log).
- **The Overview and Jobs pages draw first.** On those two pages the composer's editor, the markdown libraries and, on an
  English page, the Korean words are named as `type="text/late"` scripts (`routes_pages.late_scripts`), and `app.js`
  (`SalaLate`) runs them once the view is drawn, at the first press or key, or after 6 s. A view gone on to before they are
  in is drawn in place once they are; if they are not in after 8 s, its address is loaded as its own page. The Overview's first ask is `api/overview?cached=1`: the newest answer the server
  holds, at once, with `asOf`; a fresh read follows it, and rows older than 10 s say "as of" their time until it is in.
- **The first rows come before the scripts.** On `/overview` (with Advanced on) and `/jobs`, for the owner, the server writes the few scripts that draw a row
  into the page, above every `<script src>` of the body, with `static/first-rows.js` after them (`first_rows.py`): the same `sessions.js` and `jobs.js`, so there
  is one renderer. No data is in the page. `first-rows.js` draws from the answers the top of the page already asked the API for, and `app.js` draws the same
  rows again from those answers when it takes over. Nothing is drawn early when the saved language is not the page's, the Overview is grouped by project, the
  address carries a `#`, or the API refuses. The rows are not controls until `app.js` is in (a link is followed as a link). Such a page carries an `ETag`, so a
  load that finds it unchanged is answered 304. Nothing is drawn early either when `app.js` has already arrived (the files from the browser's cache), since it
  draws in a moment. A browser's first visit is drawn in the machine's own face from start to end, since a web font that came in under a drawn page would move
  it: after the page's `load` the font files that draw its text are fetched into the browser's cache and nothing on screen changes. Later visits
  (`localStorage` `sala.font`) link the font's stylesheet at once, and the early rows wait up to 300 ms for it.
- **The page** compares both with the ones it loaded, as the server that draws the page tells them (`GET /api/page-version`;
  `api/config` and the streams may be another machine's, *web-proxy.md*, so theirs only make the page ask), at the start of every stream, every 60 s while it is visible (while its
  stream is up: when the stream says the config or the version changed), and when the tab comes back into view or gets focus (a hidden tab's timers ask the server nothing). A different page version shows a strip at the top, "sala was updated. Reload". After
  a reload that still does not have that version, the strip says "This page is still the old version after a reload.", has no button, and nothing reloads by itself for it. A
  different styles version never does: the page copies each local sheet's `<link>` with the new `?v=` right after the old
  one and removes the old one when the copy has loaded (`swapStyles` in `app.js`), so the new styles are in force with
  no reload, and the scroll position, the composer's text and the open views stay as they were; a copy that fails to load
  is dropped, the old sheet stays and the next check tries again. The same check (`applyConfig` in `app.js`, the one the
  page also runs at start) re-reads what `/api/config` tells and applies it: the title bar's suffix, the zone every time
  is shown in, the scopes, the Shell's names; a changed zone redraws the Overview and the relative times. The page
  reloads by itself only when nothing can be lost: the tab is hidden, the composer is empty, and no upload or unsent
  message is pending (at most once a minute per tab, so it cannot loop). The composer's text is kept in
  `localStorage` per session across any reload and put back after it (*Back*; attached images are not).
  The header carries a Reload of its own (an icon in the bar, a row in its ⋯ menu once the session name needs the room, [*The header*](spec/header.md)),
  always there, because the installed app has no browser bar to reload from; it takes the same path as the banner's button, the draft stored first, and a plain reload
  brings the current build (the page is served `no-cache`, a changed file has a new address and the worker never caches).
- **A static file that failed to load** is asked for again by the page itself, with no reload. A request a phone's network drops never reaches
  the server, and a stylesheet or script that fails is skipped without a word (the side panel's search box came up unstyled, with no
  Colors button, until a reload). `index.html` opens its head with a small inline script (so it hears every failure, whatever fails after it):
  a failed `static/*.css` or `static/*.js` of the page, or at load a stylesheet that has no sheet, or the color tool's two scripts with no tool
  (`ColorTool`, `SalaColors`), gets a copy of its element put where it stood (the cascade order holds, and a copy never lands after the look's
  `<style>`) with a cache-busting `&r=<time>`, 0.3 s, 0.6 s, 0.9 s and 1.2 s after each failure: at most 4 tries per file, then it stops
  (a file that is really gone costs 5 requests, not a loop). The checks run at the page's `load` and again 4 s and 12 s after the markup was
  read; a file that loaded is never asked for twice. A recovered color tool starts its own button (`SalaColors.init()`, which the end of the
  body had skipped; it is safe to call twice). Only the main page does this: `terminal.html` has no panel. `tests/test_asset_recovery.py`
  stages the failure (aborted and 404) and holds that the file comes back, the box is styled, the button is drawn once,
  and nothing reloads.
- **During a restart** the SSE stream ends (uvicorn ends streams at once on SIGTERM and gives an in-flight send up to
  8 s), the page shows a quiet "Reconnecting…" in the header if the gap lasts past 800 ms, and EventSource reconnects
  after 1 s (the server sends `retry: 1000`; if the browser gives up, the page reopens the stream, backing off to
  15 s). The reconnected stream's `reset` adds what came meanwhile to the chat shown (it is drawn again only when
  its newest message is not in the tail sent): a view pinned to the bottom stays there, a view scrolled up keeps the message being read in place. GETs, the prefs PUT and uploads retry briefly on
  a network error or a 502–504 / 52x; a send is never repeated on its own (its bubble offers Retry).
- **The Terminal tab** (ttyd) does not depend on sala-web and is not reloaded on a version change.
- **Copy in the Terminal tab**: a selection made with the mouse is tmux's (`mouse on`), and tmux (`set-clipboard on`)
  hands it to the terminal as OSC 52. ttyd 1.7.7's page has no handler for OSC 52, so the app registers one on the frame's
  `window.term` (same origin; `hookTerminalClipboard` in termclip.js, polled for 10 s after the frame loads, again when it reloads)
  and writes the decoded text with `copyText`; `?` queries and empty or invalid payloads are ignored. Any program in the pane
  can set the clipboard this way, as with tmux itself. Held Shift while dragging, xterm.js makes its own selection and tmux
  does not see the mouse (xterm.js's rule off macOS); copying that selection is the browser's, not this code's, and untested
  here. A ttyd that is not on the same origin is left alone.
  Where it lives: `static/termclip.js` (loaded by the main page and by the full-size page; `copyText`, `hookTerminalClipboard`).
  **Three views have it:** the Terminal tab, the Shell drawer, and the **full-size page** (`GET /terminal?arg=<tmux session>`,
  `static/terminal.html` and `terminal.js`): ttyd's page in a frame under a 44 px bar that holds the sala logo, a link to `chat` (see *The logo, the way back to the chat*), hooked like the other two. The drawer's
  "Open full size" link and the old `/?arg=<session>` links (a redirect to `/terminal?arg=...`) open it, in place of ttyd's bare
  `/tty/` page, which has none of this code. When `?arg` is the Shell session (`api/config` `shellSession`) the page first posts
  `POST api/shell/open`, the drawer's call, and sets the frame's address when it has answered (a bookmark, a restored tab or an old link
  comes here without the drawer ever opening, and ttyd attaches only to a session that exists); it waits at most 8 s, and loads the frame
  whatever the answer (a refused or lost call changes nothing but ttyd's own message in the frame). Any other `?arg` is attached as it is:
  the page never makes a session for another name. The proxy sends only `/tty` to ttyd and everything else, `/terminal` included, to the
  app, so the one login that covers `/` covers the page (`../docs/web-proxy.md`); the frame is the same `/tty/` (the address in
  `GET /api/config`). A person who types `/tty/?arg=...` into a tab by hand still gets ttyd's bare page.
  **A long drag** (a selection longer than the drawer, holding the mouse at the edge while the pane scrolls): Chrome lets a page
  write the clipboard only within about 5 s of a click or key press, counted from the mouse-down, and the OSC 52 sequence of a
  drag that took longer arrives after that. `copyText` then fails (both `navigator.clipboard` and `execCommand`), and the text,
  which used to be dropped without a word, is kept under a "Copy" button over the terminal (`offerTerminalCopy`;
  `.term-copy-offer` in `termclip.css`). A click is a fresh gesture, so the offer has no timer: it goes away on its click, when a
  newer selection replaces it, when a key is typed in that terminal (a keydown inside the frame), or when the frame loads another page.
  `tests/test_terminal_drag_copy.py` makes drags (quick, and slow with the button) and a Ctrl+V in all three views against
  ttyd, the full-size view opened from the drawer's own link.
- **Paste in a terminal** (all three views): Ctrl+V pastes on Windows and Linux (and Ctrl+Shift+V, and Shift+Insert as before; Cmd+V on a Mac).
  xterm.js turns every Ctrl+letter keydown into the control character (Ctrl+V is 0x16) and cancels the event, so the browser never
  fired `paste`; ttyd 1.7.7 attaches no key handler of its own. The same `hookTerminalClipboard` therefore attaches one with
  `term.attachCustomKeyEventHandler` (once per term, again for a reloaded frame): for the keydown of Ctrl+V, Shift allowed, no Alt
  and no Meta, it returns false, so xterm ignores the key without cancelling it and the browser's own paste reaches xterm's
  textarea (the handler never calls `preventDefault`); every other key, Ctrl+C included, still goes to the pane. On a Mac
  (`navigator.platform`) the handler lets everything through, as Cmd+V already pastes there. Trade-off: a literal ^V (vim's
  block-visual mode, the shell's quoted-insert) cannot be typed into the pane from the browser on Windows or Linux.
  `tests/test_terminal_ctrl_v.py` runs the handler against a fake `term`, and
  ttyd on a scratch tmux session (private socket) with key events, behind a small same-origin router.

Before the socket unit existed (`RuntimeDirectory=` in the service), a restart removed the socket and the proxy
showed its "origin is down" page until the new process bound it again.

Exposing it (an ingress to `$XDG_RUNTIME_DIR/sala-web/sala-web.sock`, a login, DNS) is not
part of `web/`.

