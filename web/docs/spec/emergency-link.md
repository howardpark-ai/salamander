## The emergency sign-in link

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_emergency_link.py`

A way into sala-web that needs no board server: `sala sign-in-link`, run in a shell on the web server's machine, prints a link that signs one browser in as the owner (`src/sala_web/emergency.py` issues and keeps, `src/sala_web/routes_emergency.py` redeems). It needs no setting and no board server, Google or key.

```sh
sala sign-in-link                                   # the address is SALA_SIGNIN_LINK_URL, else SALA_SESSION_URL's when that ends /s/{id}
sala sign-in-link --url https://web.example.test    # or says where the web server is opened
```

- **Issued only on the machine.** No request over the network issues a link, sends one or asks for one. Whoever has a shell as the user sala-web runs as can issue one, the web page's own Shell included.
- **One use, 10 minutes.** A new link replaces the one before. At most 5 are issued in 10 minutes.
- **Opening it** shows a page with one **Sign in** button. The code is after the link's `#`, which a browser does not send, so no access log holds it and a chat or mail preview that fetches the address uses nothing up. The button posts the code to `POST /app-signin/link` (5 tries a minute for one client, 120 for the process; one answer for every failure).
- **The session** is one hour in that browser (cookie `__Host-sala_emergency`), with the owner's rights, passing `SALA_REQUIRE_SIGNIN`. There is one at a time: the next use of a link ends it, and so does `/app-signin/signout`. HTTPS only, as the cookie is `Secure`.
- **Kept** in `${XDG_STATE_HOME:-~/.local/state}/salamander/web-signin-link/` (folder 700, files 600): `state.json` holds the SHA-256 of the live code and of the live session cookie, never a code or a cookie. Removing the folder ends both. `events.log` has a line for every issue, use, refusal and sign-out (a save that failed is logged as failed, not as done), and the service's journal has the web server's own.
- **A proxy's login stays in front.** `/app-signin/link` is behind the sign-in proxy like every path the proxy is not told to skip, so the link works for a person who can still pass that login. Through the board's relay it needs the board server; use the web server's own address, and name it in `SALA_SIGNIN_LINK_URL` where `SALA_SESSION_URL` names the board's. A front server that sends this address's pages on to the board server must leave this page, and every request carrying the session cookie, where they are.
