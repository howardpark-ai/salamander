## The account in the menu

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_account.py`, `test_account_ui.py`, `test_v3_account_row_ui.py`

When a sign-in proxy stands in front of sala-web (*A sign-in with an account*, `docs/web-proxy.md`), the **⋯** menu of the page shows who is
signed in: an **Account** section at the top, above Screens. It holds a circle with the first letter of the address and the address itself (shown whole: a long one wraps onto a
second line inside its row, breaking after the @ or a dot when it can and inside a piece only when that piece alone is too long, and its title is the full address), a **?** button whose click tooltip says "You are signed in to this site with this account. Only this machine sees it.", and two rows:
**Sign out** and **Switch account**. There is no picture: a provider's picture would be a request to a third party, and sala makes none. With a source set
and nobody signed in the section is one grey row, "Not signed in here". With no source (the default) the section is not drawn and the menu is as it was, save for *With no proxy*, below.
No new button is in the bar: at 390 px it is the existing ⋯ menu.

How it knows: sala-web has no sign-in of its own, so on `GET /api/account` it forwards the request's own gate cookie (the `__Host-sala_signin*` and
`CF_Authorization` cookies, the ones *The app sign-in* handles, and no other cookie) to the proxy's `/oauth2/userinfo` and reads the `email` of the answer. The
answer is `{"email": "<address>" | null, "source": true | false}`, plus `signOut` and `switch` (the two paths) when a source is set, with `Cache-Control:
no-store`. Any failure (no source, no cookie, a refusal, a proxy that is down or slow, an answer that is not an address) is `null`, never an error of the page.
The page asks once when it opens and again when the menu is opened after 30 s.

**The display name.** With an address the answer also holds `name`, the text the sidebar's header shows: the name saved for that address, else the part of
the address before the @. A **Display name** row under the address in the Account section opens a small inline edit (Enter or Save keeps it, Escape cancels,
empty goes back to the default; at most 40 characters, one printable line). It is saved with `PUT /api/account/name` and `{"name": "<text>"}`: the address is the one of
the request's own sign-in cookie, never one in the body (a body with any other field is a 400), so one account cannot set another's name; a request with no
address is a 403 (not a 401, which the sign-in script takes for the sign-in proxy's and answers by reloading the page), a body that is not JSON a 415 or 400, a request from another site a 403, and the answer is `{"ok": true, "name": "<name shown>"}`. The names
are kept per address (lowercase) in the machine's `prefs.json` under `displayNames`; `GET /api/prefs` does not give them and `PUT /api/prefs` refuses them.
Tests: `web/tests/test_display_name.py`.

The Android app's WebView has no gate cookie: it carries the app's own session cookie (`__Host-sala_app`, *The app's Google sign-in*). With no gate
cookie that answers, `GET /api/account` reads the address of that cookie (signed, unexpired and, with no board server named, still on the allow list), so the row shows the same account
the app signed in with. The gate's answer wins when there is one. A request with neither, a forged or expired app cookie, or a server with no app sign-in
has no address. With no account source see *With no proxy*, below.

A browser's two rows are `/app-signin/signout?to=sign-out` and `?to=switch`: this server's own sign-out, then a 303 to the configured path below
(`SALA_ACCOUNT_SIGN_OUT_PATH`, `SALA_ACCOUNT_SWITCH_PATH`), where the proxy ends its session. So a browser's sign-out reaches this server: it ends the
request's emergency session and, for the owner, the web terminals (*What is already open* in [sign-in-check.md](sign-in-check.md)). It expires the app's
and the emergency cookie, leaves the gate's cookies to the proxy and leaves the app's notifications. The target comes from the settings alone, never from
the request, and the redirect happens with no identity, under any sign-in requirement, and when closing something failed. A sign-out made at the proxy's
own address never reaches this server and ends nothing here.

When the address came from the app's cookie, or the request's User-Agent carries the app's `salaapp/<version>` token (the browser sign-in leaves only gate cookies in the WebView), `signOut` and `switch` are both `/app-signin/signout`, with no `?to=`, and go on to no proxy path: the gate's sign-in cannot run in
a WebView (Google refuses it there) and the proxy's sign-out would leave the app's cookie in place. That path (`GET`, behind the gate) expires `__Host-sala_app` and the gate's own cookies
that the request carries (`CF_Authorization`, `__Host-sala_signin*`, each with `Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=0` and no Domain),
and answers a 303 to `/` whether or not the app sign-in is on (it does not answer 404), where the app has no session and shows its own sign-in with Google's account picker, so **Switch
account** in the app is a sign-out that lands on the picker. The app keeps no address.

**With no proxy.** With no account source, but with this server's own check on (the board server decides, or `SALA_REQUIRE_SIGNIN`), the section
names the account of sala-web's own cookie: the app's session cookie (`__Host-sala_app`), else the owner's cookie of the emergency button while the
button's session is live (`__Host-sala_owner` with `__Host-sala_emergency`). Both rows are then `/app-signin/signout`, with no `?to=`: it expires those
cookies, ends an emergency session and answers a 303 to `/`, where the request has no sign-in and is answered as a signed-out one. A request with
neither cookie (an identity header, the board's relay, an emergency link) is answered as before. Each sign-out or switch writes one line to
sala-web's log, without the address.

**Through the board's relay.** A relayed request carries no cookie of this server: the address comes from the identity header with the proxy key, with or
without an account source. A browser there gets the address and neither row, and the menu draws no empty section for them. The Android app (its
User-Agent carries `salaapp/<version>`) is on the board's app address, so it gets both rows as `/app-signin/signout`, never under the page's path prefix:
the board passes that path on at its root and ends its own session, and the app watches for exactly that request and clears its cookies.

Settings (the environment, else a line `NAME=value` of sala's config file; read on each request, so a change needs no restart):

| Setting | Default | What it is |
|---|---|---|
| `SALA_ACCOUNT_SOURCE` | unset = off | the proxy's unix socket (an absolute path, e.g. `/run/user/1000/oauth2-proxy/oauth2-proxy.sock`, asked for `/oauth2/userinfo`), or the http(s) URL of its userinfo endpoint. Anything else is off. The socket's owner must be the user that runs sala-web: the shipped unit has no sandbox that would stop it |
| `SALA_ACCOUNT_SIGN_OUT_PATH` | `/oauth2/sign_out` | where a browser's **Sign out** ends up: a path on this site (`GET`; the proxy clears its cookie and answers a 302) |
| `SALA_ACCOUNT_SWITCH_PATH` | `/oauth2/sign_out?rd=%2Foauth2%2Fstart` | where a browser's **Switch account** ends up: the same sign-out, then the proxy's sign-in page. A value that is not a path of this site (a full address, `//host`) is ignored for the default |

What is kept: the answer for a cookie, in memory for 60 s (a failure for 5 s), under a SHA-256 of the gate cookies as forwarded, at most 256. The cookie and
its hash are never written to disk, never logged and never answered.

**The sign-in log.** When an address is verified for a cookie this process has not seen before, one line is appended to `signins.log` in sala-web's state
folder (`$XDG_STATE_HOME/sala-web`, default `~/.local/state/sala-web`, or `SALA_WEB_STATE_DIR`), and the same line goes to sala-web's log (the journal):

```
2026-12-02T09:30:00+09:00 signin email=a@example.com source=gate-cookie-first-seen
```

The time is the zone of `SALA_TZ` (else the machine's own), with its offset. The file is mode 0600 and rotates at 1 MB, keeping `signins.log.1` and
`signins.log.2`. This is **first seen by sala-web, not the login moment**: a cookie that was signed in an hour ago is logged when its first request
arrives here, and a restart of sala-web forgets what it saw, so each live session is logged once more after one. The gate's own journal (the proxy's) has
the login moment. Tests: `web/tests/test_account.py` (the source, the cache, the failure cases, the log and its mode, the route) and
`web/tests/test_account_ui.py` (the menu, in a browser, CI only).

