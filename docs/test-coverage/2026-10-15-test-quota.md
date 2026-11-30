### `web/tests/test_quota.py`: 9 → 25 (Thu Oct 15th 2026)

The Overview's lane cards: each account lane's usage limits from Anthropic's usage endpoint (`web/README.md`, *Overview*
and the API table). Neither of the rule's losses applies to a read-only card; the checks kept guard two things. The
sign-in token: read from the lane's file, sent as the bearer, never in an answer, a state file or an error. And what the
page does when Anthropic refuses: a lane card read "usage endpoint answered HTTP 429" in red while the page itself kept
the refusal going by asking again every 55 s, so a check that hammers upstream, or a card that cries wolf over numbers it
still has, is what these guard. Server (the usage endpoint a fake; no real credentials file is read): the labels,
percents and plan; one upstream ask per lane per 5 minutes however often asked; an expired token is not sent, nor a
missing or unreadable sign-in, and such a failure (kind `sign_in`) is looked at again at the next poll with no wait
saved; a 401 keeps the last answer; an unexpected error carries only its type and backs off; the request's URL and
headers, and a 500's error with no token in it; answers kept on disk and served at once after a restart, refreshed when
due. The backoff: a 429 carries its `Retry-After` (a count of seconds; an HTTP date as seconds from now; none or
unreadable as none; a date gone by as a negative, which the clamp makes a minute); with one the lane waits exactly that
long, polled often, and sends nothing meanwhile (the fake's call counter), clamped to a minute and to 3 hours; without
one 2, 4, 8, 16, 30, 30, 30 minutes, each wait checked 2 s before its end (nothing sent) and at it (one ask); a success
clears the error, the kind and the next try and starts the series over; another status and no network back off from a
minute (1, 2, 4, 8, 16, 30, 30) as kind `failed` with the last numbers kept; the two lanes on their own (lane A refused, lane B fine: lane B refreshes on its TTL while lane A waits, and lane A's wait grows alone); the wait saved in the lane's file next
to the figures (`nextTry`, `errorKind`; never the error text, the flags or the token; 0600), a restart with the wait
still ahead sending nothing and saying the kind and the next try, one with the wait over refreshing at once and
dropping it; a refusal before any answer kept across a restart the same way; end to end through `fetch_usage` (only `urlopen` faked): a 429 with `Retry-After: 2400` asks nothing more through 2399 s of the page's 55 s polling and one more ask at 2401 s, then a `URLError` keeps the last good numbers with kind `failed` and a backed-off next try. Card (headless Chromium, both kinds): with
saved numbers the line is `.q-err.q-soft`, in the colour the `--muted` token computes to and not the `--error` token's,
opaque, AA contrast (4.5:1) on the card in the dark and the light theme, the three rows still drawn, no second "as of"
in the head, the numbers' time and the next try in it (as the page's own Intl writes them in the `SALA_TZ` zone), no "endpoint",
"HTTP" or status in it and the server's words on hover only; with nothing saved the line is red (`--error`), with the
next try and no rows; a good answer has no line on either lane card. Not checked: a real 429 from Anthropic (the
`Retry-After` shapes are RFC 9110's), the production service, a real phone.
