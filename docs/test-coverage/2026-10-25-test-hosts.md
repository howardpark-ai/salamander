### `web/tests/test_hosts.py`: 8 → 5 (Sun Oct 25th 2026)

An earlier hostname of the app was retired; the current address serves the same page and terminal.
The 301 from an old hostname to the canonical one, the old-hosts and canonical-host settings and the checks
that went with them (the redirect's path, query, HEAD and port cases, the manifest and worker, `/tty/` left alone, an open tab's
calls served, the settings parsed from the environment) are gone with the code. What stays guards the one thing the removal could
break: the app has no host list, so the retired name must behave like any unknown host. A navigation on it (and on an unknown host
and on sala) is served 200 with no `Location`, the manifest, worker and config alike; a PUT or POST with an Origin matching its Host
is accepted on any host, and one whose Origin names another host (the live name for the retired one and back, a stranger, `null`) is
refused with 403; the sala host serves the API, static files, an upload and the SSE stream; the index's `/?arg=` redirect to ttyd is
the same on every host; the two settings, set in the environment, change nothing. Not checked: the proxy's routing of the retired name
(the ingress is not in this repo).
