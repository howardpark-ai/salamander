## Hosts

The app is served at whatever address its deployment gives it, e.g. **https://sala.example.com** (an ingress sends the host root to the app's socket and `/tty/` to ttyd, behind one
access-proxy application). It has no host list of its own:
whatever `Host` a request carries is served the same way, a navigation is never redirected, and a POST or PUT is
accepted when its `Origin` matches the Host it came in on. `tests/test_hosts.py` covers each case.

An address whose proxy rewrites the `Host` (so the page's `Origin` no longer matches it) is listed in sala's setting `SALA_APP_ORIGINS`: full origins such as `https://app.example.test`, separated by commas or spaces. A POST or PUT whose `Origin`, lowercased, equals one entry exactly (scheme, host and port; no wildcard, no suffix match) is accepted; the setting is read on each request, and unset (the default) changes nothing.

The path prefix (`SALA_WEB_PATH_PREFIX`) may also arrive per request: a trusted proxy (one that passes the `SALA_TRUSTED_PROXY_KEY_FILE` key check) can send it in `X-Forwarded-Prefix`, so one door of the app is served under a prefix while the others stay at the root. A value that is not a plain path (a `.` or `..` segment, a space, over 100 characters) or a request without the right key is ignored and the setting stays in force. `tests/test_prefix_header.py` covers each case.

An address meant for the Android app alone may be marked by the proxy in front of it with the request header `X-Sala-Door: app` (set on that address, deleted from any incoming request on every other one). sala-web then answers `GET /app-update/latest` and `GET /app-update/apk` with no sign-in, and only those; the value must be exactly `app`. Nothing sends the header unless that proxy does, so without it every request is the normal door.
