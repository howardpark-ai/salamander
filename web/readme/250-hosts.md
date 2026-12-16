## Hosts

The app is served at whatever address its deployment gives it, e.g. **https://sala.example.com** (an ingress sends the host root to the app's socket and `/tty/` to ttyd, behind one
access-proxy application). It has no host list of its own:
whatever `Host` a request carries is served the same way, a navigation is never redirected, and a POST or PUT is
accepted when its `Origin` matches the Host it came in on. `tests/test_hosts.py` covers each case.

An address whose proxy rewrites the `Host` (so the page's `Origin` no longer matches it) is listed in sala's setting `SALA_APP_ORIGINS`: full origins such as `https://app.example.test`, separated by commas or spaces. A POST or PUT whose `Origin`, lowercased, equals one entry exactly (scheme, host and port; no wildcard, no suffix match) is accepted; the setting is read on each request, and unset (the default) changes nothing.

The path prefix (`SALA_WEB_PATH_PREFIX`) may also arrive per request: a trusted proxy (one that passes the `SALA_TRUSTED_PROXY_KEY_FILE` key check) can send it in `X-Forwarded-Prefix`, so one door of the app is served under a prefix while the others stay at the root. A value that is not a plain path (a `.` or `..` segment, a space, over 100 characters) or a request without the right key is ignored and the setting stays in force. `tests/test_prefix_header.py` covers each case.

An address meant for the Android app alone may be marked by the proxy in front of it with the request header `X-Sala-Door: app` (set on that address, deleted from any incoming request on every other one). sala-web then answers `GET /app-update/latest` and `GET /app-update/apk` with no sign-in, and only those; the value must be exactly `app`. Nothing sends the header unless that proxy does, so without it every request is the normal door.

An address meant for a relay on another box alone may be marked `X-Sala-Door: key` the same way (set there, deleted elsewhere): sala-web then answers a request only when it carries the trusted-proxy key (`SALA_TRUSTED_PROXY_KEY_FILE`), and gives every other request on that address a bare 401 with an empty body, websockets closed.

Two settings, both empty by default (nothing changes while they are empty, and both are read on each request), serve one address with sala under `/sessions/`. `SALA_BOARD_URL` (an http or https address) adds a **Board** link at the right end of the bar, opening in the same tab. `SALA_REDIRECT_OLD_ADDRESS_TO` (a base URL) answers a GET or HEAD page request on the old direct address with 302 to `<base>/sessions<path and query>`; only the app's HTML pages are redirected (the root, the views, `/s/`, `/lane/`, `/chat`, `/terminal`); never redirected are every other path (`/api/`, `/static/`, `/app-update/`, `/app-signin/`, `/tty`, `/sw.js`, `/manifest.webmanifest`), websockets, the app-only door, the server's own port 8445 listener (not the client's Host) and a request whose trusted-proxy key header holds the key of `SALA_TRUSTED_PROXY_KEY_FILE`. `tests/test_board_link.py` and `tests/test_old_address.py` cover them.
