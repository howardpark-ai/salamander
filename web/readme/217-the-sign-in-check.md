## The sign-in check against the board server

The board server can answer whether an address may sign in (stackshot's client contract, *May this address sign in?*). Before that answer decides anything, this server asks it beside each real sign-in and logs whether the answer agrees with what the server did (`src/sala_web/signin_check.py`). **The comparison decides nothing**: the sign-in proxy's login, `SALA_APP_ALLOWED_EMAILS_FILE` and `SALA_OWNER_EMAILS` still decide every outcome. A sign-in only queues the question and goes on; one thread of its own asks it, so a slow, failed or refused answer delays, changes and breaks nothing.

- **Setting.** `SALA_SIGNIN_CHECK_URL` is the address of the board server to ask (`http://` or `https://`, normally the address the other stackshot calls go to), in the environment or sala's config file, read at each sign-in. Unset (the default) is off: no question, no line, and every sign-in as it was.
- **Its own key.** The question goes with a pass of this server's own key, sender `sala-web`: run `sala stackshot-key enroll --web` on this machine once, and the board's owner approves it there. It is a second key beside the one `enroll` makes without `--web`, which stays as it is. Without an approved key, and with `SALA_STACKSHOT_PASS=off`, each line says `why=no_pass`.
- **When it asks**, and what it calls the door:

| sign-in | asked | `old` |
|---|---|---|
| the app's native Google sign-in (`POST /app-signin/google`) | at the sign-in, once Google's token passed every check | whether the address is on the app's allow list |
| the app's sign-in through the board's relay (`GET /app-signin/start` with no gate cookie) | at the sign-in | whether it got a session: the owner's address and on the allow list |
| a browser, or the app's WebView, behind a gate (the forwarded identity header, or the gate's cookie) | at the first request that carries the identity, then once in an answer's lifetime (10 minutes) | `yes`: this server admits every identity its gate passes |

  The door is `app` for the Android app (its WebView, its app-only address, its sign-in), `relay` for a request the board server's relay sent (it carries the trusted-proxy key), else `tailnet`. A later request with the app's own session cookie is not a sign-in and is not asked about. A server with neither `SALA_OWNER_IDENTITY_HEADER` nor `SALA_ACCOUNT_SOURCE` learns no address from its gate, so there is nothing to compare for those sign-ins.
- **The wait** is 3 seconds. A timeout, any status but 200 and a reply that cannot be read are `no_answer`, never one of the board's reasons; after one, the same identity is asked again no sooner than a minute later.
- **The log** (the service's journal) has one line per comparison, for example `sign-in check: door=app old=yes board=yes reason=admin result=agree member="Pat"`. `board` is `yes`, `no` or `none` (no answer), `result` is `agree`, `differ` or `none`, `member` is the board member's name or `-`, and a `no_answer` line ends `why=` with a word, a status or an error's type. No line holds an address, a token or a key. `journalctl --user -u sala-web | grep 'sign-in check:'` lists them.
