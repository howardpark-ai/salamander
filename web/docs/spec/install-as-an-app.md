## Install as an app

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_installable.py`, `test_stackshot_titles.py`

The page is an installable web app (on Android Chrome it installs as an app, not as a shortcut). What makes it one:

- **A web app manifest**, `static/manifest.webmanifest`, served at the site root as `/manifest.webmanifest`
  (`application/manifest+json`, `Cache-Control: no-cache`): name and short name `sala`, `start_url` and `scope`
  `./` (relative, so the app is the whole site whatever host serves it), `display: standalone`, the dark theme's page
  background (`--bg` in `style.css`) as `background_color` and `theme_color`, and the icons below. The page links it
  with `crossorigin="use-credentials"`: behind an access proxy the manifest is fetched with the proxy's cookie;
  without it the fetch gets the login redirect and Chrome sees no manifest, hence no install.
- **Icons** under `static/icons/`: `icon-192.png` and `icon-512.png` (purpose any, rounded corners),
  `icon-512-maskable.png` (full-bleed, the glyph inside the 80% safe zone, for Android's own icon shapes) and
  `apple-touch-icon.png` (180). Stackshot's recipe: its dark tile, `#1f1f21`, with sala's `>_` glyph in its orange,
  `#f0a06a`, at the same heavy line (4 of 32, stackshot's 8 of 64), fixed in `tools/make_icons.py`; the inline tab icons in
  `index.html` and `terminal.html` carry the same colours and weight. Why: the two apps' icons read as a pair. The
  underscore starts at x=18 of 32 (it was 17) so the heavier line does not run into the chevron at 16 and 20 px. The
  full-bleed tile (`#1f1f21`) sits on the manifest's splash colour (`#161617`, the dark page) as a slightly lighter
  square. To redraw them (after a change of the glyph), in `web/`: `uv run --no-project --with pillow tools/make_icons.py`; Pillow is
  pulled in for that one command and is not a dependency of the app. Commit the PNGs it writes.
- **A service worker**, `static/sw.js`, served at the root as `/sw.js` (a worker controls only what is under the path
  it is served from; `text/javascript`, `no-cache`) and registered by `app.js` once the page has loaded (feature-
  detected; a refused registration changes nothing). It has **no `fetch` handler and no cache**: it intercepts
  nothing, so the browser fetches as if no worker were there. Current Chrome does not need a handler for its install
  prompt. A worker that passes every request through with `fetch(req)` can fail: Chrome's private-network rules block that fetch
  in an app window installed while the host resolved to a public IP and later resolved to a private address (ERR_FAILED; a hard reload,
  which skips the worker, works). Its handlers are `install` (`skipWaiting`),
  `activate` (`clients.claim`) and the two of [notifications](notifications.md), `push` and `notificationclick`, so a changed `/sw.js` replaces the old worker and takes over every open
  client at once. `tests/test_installable.py` holds that there is no fetch listener.
- In `index.html`: `<link rel="apple-touch-icon">`; two `<meta name="theme-color">`, one per colour scheme (`media=`),
  each the theme's `--bg`, since Chrome colours the installed app's status bar and the strip behind Android's gesture
  bar from it (with the manifest's single light colour, dark mode showed light bars); the
  manifest's `background_color` and `theme_color` are seen on the launch splash screen only, and a manifest has no
  per-scheme variant, so they are the dark theme's `--bg` (a light splash was the same light strip), while the two metas still give each scheme its own bars once the page loads;
  `viewport-fit=cover` in the viewport meta, so the page draws to the screen's edges, with the composer, the sidebar
  and `#main` padded by `env(safe-area-inset-*)` in `style.css`; `<meta name="color-scheme" content="light dark">`
  and `html, body { background: var(--bg) }`, so nothing light shows behind the dark page before its stylesheet
  lands, behind an overscroll or while the keyboard resizes the view.

**On stackshot's address** ([*Hosts*](hosts.md), *The name of the site*) the manifest's `name` and `short_name` are `stackshot` and its icons are stackshot's, and the `/sw.js` served there puts stackshot's name and icon on notifications. The naming leaves `id`, `start_url` and `scope` as they would otherwise be (with the pages at the root of the address, *Hosts* says what they are).

Chrome's installability criteria it meets: a manifest with a name, icons of 192 and 512 (one maskable), a start URL
inside the scope, standalone display, and served over https (a proxy in front). (A worker with a fetch handler was once part of
that list; it is not any more, see the service worker above.)
`tests/test_installable.py` checks the manifest, the icons, the worker and the page's links; Chrome's own verdict
(`Page.getInstallabilityErrors` over the DevTools protocol against a local instance) is "no errors". In Chrome on Android the app appears under the menu's "Install app" (or "Add to Home screen" → Install); on a
desktop Chrome, DevTools → Application → Manifest shows what it parsed and any installability error.

