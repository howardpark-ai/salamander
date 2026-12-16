## Hosts

The app is served at whatever address its deployment gives it, e.g. **https://sala.example.com** (an ingress sends the host root to the app's socket and `/tty/` to ttyd, behind one
access-proxy application). It has no host list of its own:
whatever `Host` a request carries is served the same way, a navigation is never redirected, and a POST or PUT is
accepted when its `Origin` matches the Host it came in on. `tests/test_hosts.py` covers each case.

An address whose proxy rewrites the `Host` (so the page's `Origin` no longer matches it) is listed in sala's setting `SALA_APP_ORIGINS`: full origins such as `https://app.example.test`, separated by commas or spaces. A POST or PUT whose `Origin`, lowercased, equals one entry exactly (scheme, host and port; no wildcard, no suffix match) is accepted; the setting is read on each request, and unset (the default) changes nothing.

