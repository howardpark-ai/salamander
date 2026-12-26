## The sign-in check against the board server

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_signin_check.py`, `test_signin_gate.py`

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

### Letting the answer decide

`SALA_SIGNIN_CHECK_DECIDES=1` (also `true`, `on`, `yes`; in the environment or sala's config file; read on each request; **off by default**) makes the board server's answer decide who may use this server (`src/sala_web/signin_gate.py`). With it off, nothing above or below changes. With it on:

- **Who is asked about.** Every identity a request carries: the app's session cookie, the forwarded identity header, the gate's cookie. `SALA_OWNER_EMAILS` and `SALA_APP_ALLOWED_EMAILS_FILE` are no longer consulted for who gets in (the app's Google sign-in still needs its client id and session secret files, but no allow-list file). Turned off again, the lists decide as before, and a server with no allow-list file has the app's Google sign-in off. A request with no identity gets in nowhere but the sign-in doors, the manifest and the icons, whether `SALA_REQUIRE_SIGNIN` is set or not. The comparison above stops: there is nothing to compare.
- **The three answers.** `yes` is in, as the owner. `no` is `403` "owner only" (`400` at the app's native sign-in). **No answer** (unreachable, slow, any status but 200, unreadable, `SALA_SIGNIN_CHECK_URL` unset) is `503` "unavailable": never an entry, and never a sign-out. No cookie is expired, so the Android app stays signed in, shows its failed-load screen with a retry, and gets back in with the next yes.
- **How long an answer holds.** In memory until it expires, 10 minutes at most, and never on disk. A removed account is shut out within that time. So is everyone while the board server does not answer: there is no grace past an answer's expiry. A "no answer" is held 5 seconds, then asked again.
- **What is already open.** The page's live streams are asked again every 2 seconds and end. Phone notices go only to a subscription whose own identity is admitted then; a subscription saves the identity of the request that saved it with the setting off too, and one that holds none gets nothing until its page or app is opened again (which saves it again); a notice that fell due while it got nothing is not sent later. The web terminals belong to ttyd, so this server cannot tell whose each is: when an admitted identity stops being admitted it hangs up all of them (the children of `ttyd` that run this checkout's `contrib/sala-web-ttyd-attach`), and it does the same when it starts with the setting on. The tmux sessions stay; a terminal opened again goes through `GET /api/tty-auth` or `/app-signin/verify`, which follow the answer. A terminal your proxy hands out without asking either is outside this. This hang-up is not a guarantee where live terminals go through a relay: this server acts only on an identity it holds an answer for, so there the guarantee that a removed account loses its open terminal comes from stackshot's relay, which closes the terminal's socket. The emergency sign-in (*The emergency link*) has no such guarantee.
- **The emergency way in** (*The emergency link*) never asks the board server and works while it cannot be reached.

**Before turning it on.** Each of these refuses everyone but the emergency link:

- the web server's key is not enrolled and approved (`sala stackshot-key enroll --web`), or `SALA_STACKSHOT_PASS=off`;
- `SALA_SIGNIN_CHECK_URL` is unset or wrong, or the board server is down;
- no member the board server knows as allowed signs in here (the lines of the comparison above show what it answers for the identities in use: look for `board=yes`);
- this server learns no address: neither `SALA_OWNER_IDENTITY_HEADER` nor `SALA_ACCOUNT_SOURCE` is set, and it is not the app.

Check that `sala sign-in-link` works from this machine first. A restart holds no answer, so the first request of each identity waits for the board server (up to 3.5 seconds), and each release ends the open web terminals once. A script on this machine that sends `sala web-identity`'s headers is judged like a person: the address it sends must be an allowed one. That is `SALA_LOCAL_CALLER_EMAIL` when set, else the first `SALA_OWNER_EMAILS` address (`sala@localhost` when neither is set, which no board server allows).

**Turning it on and off.** Add `SALA_SIGNIN_CHECK_DECIDES=1` to `~/.config/salamander/config`; remove the line (or set `0`) to go back. Neither needs a restart, an install step or a unit copied; the terminals are hung up within 15 seconds of turning it on.

**The log** has one line when an identity's answer changes, `sign-in gate: answer=no was=yes door=tailnet reason=unknown_address member=-`, and one per refusal, `sign-in gate: refused: door=app answer=none reason=no_answer why=http_503`. No line holds an address, a token or a key. `journalctl --user -u sala-web | grep 'sign-in gate:'` lists them.
