### A sign-in proxy whose sign-in ends: `web/tests/test_signin.py` (browser, one test without), new (Thu Nov 26th 2026)

With a proxy in front that answers 401 once its sign-in has ended, `static/signin.js` loads the page again, once. A wrong answer is a dead page, a reload that repeats, typed text or an unsent message lost with the reload, or a signed-in page reloaded.

Kept (a headless Chromium against the real server with a stand-in proxy in front, else skipped; GitHub CI runs it): a refused send reloads once, and after the sign-in the page's address, the composer's draft, a field of the New session form and the unsent message with its file are back; a stream that stops asks, and an attached file stays; a refused upload asks; requests still refused after the reload never reload again, one a minute or more after a good answer does; a terminal frame that reads its token again, or comes up refused, reloads the page; 502, 403 and 503, one refused request with `api/config` answering, a terminal service that is down, and blocked storage reload nothing. Without a browser: both pages load the script before what asks the server, and no module of sala answers 401.

Not covered, and why: a real provider's sign-in; a real ttyd's reconnect; the installed app on Android and iPhone; the proxy example of `docs/web-proxy.md`, which needs the proxy's own binaries (run by hand once).
