## The emergency sign-in link

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_emergency_link.py`, `test_emergency_button.py`, `test_emergency_button_ui.py`

A way into sala-web that needs no board server: `sala sign-in-link`, run in a shell on the web server's machine, prints a link that signs one browser in as the owner (`src/sala_web/emergency.py` issues and keeps, `src/sala_web/routes_emergency.py` redeems). It needs no setting and no board server, Google or key.

With only a phone and no shell, the same page has a button that works while the board server does not answer (*The button*, below).

```sh
sala sign-in-link                                   # the address is SALA_SIGNIN_LINK_URL, else SALA_SESSION_URL's when that ends /s/{id}
sala sign-in-link --url https://web.example.test    # or says where the web server is opened
```

- **Issued only on the machine.** No request over the network issues a link, sends one or asks for one. Whoever has a shell as the user sala-web runs as can issue one, the web page's own Shell included.
- **One use, 10 minutes.** A new link replaces the one before. At most 5 are issued in 10 minutes.
- **Opening it** shows a page with one **Sign in** button. The code is after the link's `#`, which a browser does not send, so no access log holds it and a chat or mail preview that fetches the address uses nothing up. The button posts the code to `POST /app-signin/link` (5 tries a minute for one client, 120 for the process; one answer for every failure).
- **The session** is one hour in that browser (cookie `__Host-sala_emergency`), with the owner's rights, passing `SALA_REQUIRE_SIGNIN`. There is one at a time: the next use of a link ends it, and so does `/app-signin/signout`. HTTPS only, as the cookie is `Secure`.
- **A cookie that is not a live session opens nothing.** A request naming the cookie needs a live emergency session or an identity, also where nothing else asks for a sign-in: a front server may keep such a request here on the cookie's name alone. A browser left with an ended session's cookie is refused until the cookie expires or a new emergency sign-in replaces it.
- **Kept** in `${XDG_STATE_HOME:-~/.local/state}/salamander/web-signin-link/` (folder 700, files 600): `state.json` holds the SHA-256 of the live code and of the live session cookie, never a code or a cookie. Removing the folder ends both. `events.log` has a line for every issue, use, refusal and sign-out (a save that failed is logged as failed, not as done), and the service's journal has the web server's own.
- **A proxy's login stays in front.** `/app-signin/link` is behind the sign-in proxy like every path the proxy is not told to skip, so the link works for a person who can still pass that login. Through the board's relay it needs the board server; use the web server's own address, and name it in `SALA_SIGNIN_LINK_URL` where `SALA_SESSION_URL` names the board's. A front server that sends this address's pages on to the board server must leave this page, and every request carrying the session cookie, where they are.

### The button: a phone alone, while the board server does not answer

Open `<the web server's address>/app-signin/link` with no code, pass the proxy's sign-in, press **Sign in** (`src/sala_web/emergency_button.py` decides). A home screen icon for that address makes it two taps; the owner adds the icon.

- **When there is one.** Only where the board server's answer decides who may use this server (*The board server decides who may sign in*): `SALA_SIGNIN_CHECK_URL` naming that server, `SALA_OWNER_EMAILS` naming the owner, and `SALA_OWNER_IDENTITY_HEADER` or `SALA_ACCOUNT_SOURCE` saying who is asking. It has no setting of its own. Without any of these the page is the link's alone. With all of them the owner sees the button at that address any day, and a press while the board server answers says so and signs nobody in: that is the way to check the set-up beforehand. That press also asks the board server about the owner and keeps what it says.
- **It opens only when all of these hold:**
  - the request's identity is on `SALA_OWNER_EMAILS` (from the gate's cookie where `SALA_ACCOUNT_SOURCE` is set, else the forwarded header; never the Android app's cookie, and never a request that came through the board's relay or the app's own address);
  - the press came from a page of this address holding a ticket that was never used and is less than 5 minutes old;
  - it is one of 5 presses in 10 minutes, counted before anything is asked and kept across restarts (another account's presses are counted apart);
  - the last yes or no the board server gave for that address was not "no";
  - the board server does not answer now.
- **"Does not answer"** means that no response came: a refused, reset or closed connection, a name that does not resolve, a TLS failure or a timeout, or a gateway's 502, 503, 504, 520 to 527 or 530, which say the server behind it is not there. A failure that comes back at once is tried again every half second for 3 seconds, so one dropped connection opens nothing; an attempt still waiting then is listened to until 10 seconds after the press, and a response in that time is an answer, so against a server that hangs a press takes 10 seconds. Every other status is an answer, 500, 401, 403, 404, 429 and redirects included: a server that answers badly is still there, and what is not clearly silence is not treated as it. The question is a `POST /client/may-sign-in` with no pass and no address. It is judged from this machine: a break in its own way out, or a `SALA_SIGNIN_CHECK_URL` that is wrong in a way nothing answers, counts too.
- **The session** is one hour in one browser, under the link's cookie name, so whatever sends the link's session to this machine sends this one too (this server's own move to a new address leaves both where they are). It is one hour by the wall clock and by the time since the machine started, so setting the clock back adds none, and a restart of the machine ends it. It holds only while the same identity comes with the cookie. A second press does not extend it; while a link's session or the button's is live the button opens no other; a link used later replaces it; `/app-signin/signout` ends it.
- **A "no" shuts it.** Each yes or no the board server gives this server for an owner's address is kept (`refused.json`, the address as a SHA-256), a no that comes late, within 10 seconds of the question, included. A press asks about the owner itself, so a no is kept even when nothing else had asked. After a "no" the button is shut for that address until a later yes, across restarts, and its open session ends. While the session is open this server goes on asking about its owner every 2 seconds, so a board server that comes back is heard, and the session ends as soon as its no is. A removal this server never heard before the board server stopped answering is not known to it.
- **When the session ends**, by its hour, a sign-out or a "no", the web terminals are hung up within 2 seconds, as ttyd cannot tell whose each is. A link's session ends them the same way, by its hour, a sign-out or a later link. A sign-out that another site's link or a typed address sent ends the session and hangs up none; neither does a session that ran out while this server was stopped. The tmux sessions stay.
- **Logged.** Every press and what came of it is a `button:` line in `events.log` and an `emergency button:` line in the service's journal. No line holds an address, a ticket or a cookie.
