# The web UI on your own machine: ttyd, and HTTPS with a login in front

sala's web UI (sala-web, `web/README.md`) shows the sessions in a browser: a chat per session, a composer that types into a pane,
a Terminal tab and a Shell drawer. This page is how someone else installs it. Three user units make the web UI, and one proxy in front
of them is the login.

```
browser --HTTPS + login--> proxy (Caddy below) --unix socket--> sala-web     (the app, everything but /tty/)
                                              \--unix socket--> ttyd        (the Terminal tab and the Shell drawer, at /tty/)
```

| piece | where | what it is |
|---|---|---|
| `sala-web.socket`, `sala-web.service` | `web/contrib/` | the app, a Python (starlette, uvicorn) process on a unix socket, `$XDG_RUNTIME_DIR/sala-web/sala-web.sock` |
| `sala-web-ttyd.service` | `web/contrib/` | [ttyd](https://github.com/tsl0922/ttyd) on a unix socket, `$XDG_RUNTIME_DIR/sala-web-ttyd/ttyd.sock`, serving a tmux session in the browser under the path `/tty/` |
| `sala-web-ttyd-attach` | `web/contrib/` | the command ttyd runs per tab: `/tty/?arg=<session>` attaches that tmux session, and only an existing one |
| the proxy | this page | HTTPS and the login; not part of sala |

## The rule: nothing is reachable without a login

**Neither socket may be reachable from any machine or any other user without a login in front of it.** sala-web types into the Claude
panes and can start sessions; ttyd is a shell of your user in a browser tab. Neither has a login of its own, which is why both listen on
unix sockets only (mode 0600, in a 0700 directory), never on a TCP port: a loopback port would give the same access to every local user.

- Do not change them to listen on a TCP port, not even on `127.0.0.1`, and do not publish a port or a tunnel route that goes to one of
  the sockets without an authentication step ahead of it.
- The login must cover **both**: the app (`/`) and ttyd (`/tty/`). A proxy that protects only `/` leaves a shell open at `/tty/`.
  The app's `/terminal` page (the Shell drawer's *Open full size*, a full-window frame of the same `/tty/`) needs no route of its own: the
  proxy sends everything except `/tty` to the app, so the login that covers `/` covers it. Do not route it to ttyd.
- One path is meant to be let through without a login: `POST /app-signin/pickup`, where the Android app trades a one-time code and its verifier
  for the cookie of a sign-in made at `/app-signin/start` (`web/docs/spec/app-sign-in.md`). The app has no cookie yet, so a proxy that
  carries that app skips its login for this one path and no other (`start` stays behind the login). The route guards itself: single-use codes, a 60 s life, a verifier check, a rate limit, one answer for every failure.
- Where the app's sign-in returns over a verified app link (`SALA_APP_LINK_URL`, `web/docs/spec/app-sign-in.md`), two public GETs are let through as well, on the link's host: `/.well-known/assetlinks.json` (no sign-in and no redirect, or Android rejects it) and `/app-signin/done` (a fixed page). `/app-signin/done` must not redirect, because a browser carries the part after `#` onto the redirect target.
- Serve it over HTTPS only. A login over plain HTTP is a password in the clear.
- Check it from outside the machine when you are done (*Check it*, below). A route that answers without asking for credentials is a bug
  to fix before anything else.

## Install the units

You need `tmux`, `python3`, [`uv`](https://docs.astral.sh/uv/) and `ttyd` (`sudo apt install ttyd` on Debian and Ubuntu; 1.7.7 is the
version the web UI was tested with).

```sh
~/salamander/install.sh --web          # copies the three units, starts nothing
cd ~/salamander/web && uv sync --frozen
systemctl --user daemon-reload
systemctl --user enable --now sala-web.socket sala-web.service sala-web-ttyd.service
loginctl enable-linger "$USER"         # the units keep running when you are not logged in
```

`install.sh --web` copies the units from `web/contrib/` to `${XDG_CONFIG_HOME:-~/.config}/systemd/user/` and writes this checkout's
path into their `ExecStart=` lines: as `%h/<path>` when the checkout is under your home (`~/salamander` gives
`%h/salamander/web/.venv/bin/sala-web`), as the absolute path otherwise. A plain `install.sh` installs no web unit (it only migrates old ones, below). It is safe to run
again; it overwrites the three files, so change a unit with a drop-in (`systemctl --user edit sala-web.service`), not in place.

Set `SALA_WEB_SOCKET` (the environment or sala's config file) before `install.sh --web` to pin the app's socket elsewhere: it is
written as `sala-web.socket`'s `ListenStream=`, and the proxy below must name the same path.

**An install from before the units were renamed** is migrated by `install.sh` or `deploy.sh` (`web/docs/renamed-units.md`,
*Renamed units*). The proxy is not edited: for one release the old socket paths are symlinks to the new sockets, so a
Caddyfile or a cloudflared config that still names them keeps working. Point it at the paths below before the next release.

By hand instead: the units in `web/contrib/` name the checkout as `%h/salamander/web` (sala-web.service) and
`%h/salamander/web/contrib` (sala-web-ttyd.service). A checkout anywhere else needs that text changed in the copies, or a drop-in with an
empty `ExecStart=` line followed by the full line.

`sala-web-ttyd.service` runs `/usr/bin/ttyd`; if yours is elsewhere (`command -v ttyd`) use a drop-in the same way.

Without the proxy the web UI answers on its socket, to you only:

```sh
curl -H @<(sala web-identity --headers) --unix-socket "$XDG_RUNTIME_DIR/sala-web/sala-web.sock" http://x/api/sessions   # -H matters once SALA_OWNER_EMAILS or SALA_SIGNIN_CHECK_URL is set
curl --unix-socket "$XDG_RUNTIME_DIR/sala-web-ttyd/ttyd.sock" -o /dev/null -w '%{http_code}\n' http://x/tty/    # 200
```

## Idle connections

sala-web closes an idle connection after 3 minutes. A proxy in front of it has to give one up sooner, or it can send a request down a
connection that sala-web is just closing: a POST then fails with a 502 and is not retried. Caddy's default (2 minutes) and cloudflared's (90 s)
do; do not set a proxy's upstream keep-alive to 3 minutes or more.

## A proxy with a login: Caddy

[Caddy](https://caddyserver.com/) gets a certificate (Let's Encrypt) by itself, passes websockets through, reaches unix sockets, and has
a basic-auth login in three lines. This example was tested; two more follow it.

What it needs:

- A name for the machine, here `sala.example.com`, with a DNS record to its public address and TCP ports 80 and 443 open to it (Let's
  Encrypt asks on both). On a machine behind a router, forward them. For a machine reachable only through a VPN, use
  the VPN's own HTTPS certificates instead and skip this example.
- Caddy running **as your user**, so it can open the 0600 sockets. The distribution's package starts its own system `caddy.service` on
  ports 80 and 443 as the user `caddy`, which cannot reach them; stop it for good: `sudo systemctl disable --now caddy`.
- Permission for your user to bind port 443. The usual way is one line of system configuration:
  `echo 'net.ipv4.ip_unprivileged_port_start=80' | sudo tee /etc/sysctl.d/50-unprivileged-ports.conf && sudo sysctl --system`
  (every local user may then bind ports 80 and above; on a shared machine give Caddy the capability instead:
  `sudo setcap cap_net_bind_service=+ep /usr/bin/caddy`, repeated after each package update).

The password hash goes into the Caddyfile; the password itself is typed, never put on a command line:

```sh
caddy hash-password        # asks twice, on the terminal; prints a $2a$... hash
```

`~/.config/sala-web/Caddyfile` (`chmod 600`), with `alice` and the hash replaced by your own:

```
{
	# the admin API is off: by default it listens on a localhost TCP port that any local user can use to reconfigure Caddy
	admin off
}

sala.example.com {
	# One login for everything below. Caddy 2.8 and later also accept the spelling basic_auth.
	basicauth {
		alice $2a$14$REPLACE_WITH_THE_OUTPUT_OF_caddy_hash-password
	}

	# ttyd: the Terminal tab and the Shell drawer
	@tty path /tty /tty/*
	handle @tty {
		reverse_proxy unix/{$XDG_RUNTIME_DIR}/sala-web-ttyd/ttyd.sock
	}

	# everything else is the web UI
	handle {
		reverse_proxy unix/{$XDG_RUNTIME_DIR}/sala-web/sala-web.sock
	}
}
```

`reverse_proxy` passes the `Host` header on unchanged, which ttyd's `--check-origin` and the web UI's own origin check on a POST need:
a proxy that rewrites `Host` breaks the terminal and every send. A second login-less site block, or a `handle` outside the `basicauth`,
is the hole the rule above forbids.

`~/.config/systemd/user/sala-web-proxy.service`:

```ini
[Unit]
Description=Caddy: HTTPS and a login in front of the sala-web web UI
After=network-online.target sala-web.socket sala-web-ttyd.service
Wants=network-online.target

[Service]
Type=simple
Environment=XDG_RUNTIME_DIR=%t
ExecStart=/usr/bin/caddy run --config %E/sala-web/Caddyfile --adapter caddyfile
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

```sh
caddy validate --config ~/.config/sala-web/Caddyfile --adapter caddyfile
systemctl --user daemon-reload && systemctl --user enable --now sala-web-proxy.service
```

A Caddyfile change is applied with `systemctl --user restart sala-web-proxy.service` (the admin API that `caddy reload` uses is off).

Basic auth has no limit on wrong guesses: use a long random password, and prefer one of the two examples below if the machine is on
the open internet and the login is all that stands between it and a shell.

## A sign-in with an account: Caddy and oauth2-proxy

[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) signs the browser in with an account (Google, GitHub, any OpenID Connect
provider), and Caddy asks it about every request before passing it on. What the Caddy example above needs still holds (the name, the
ports, Caddy as your user and its unit); `sala.example.com`, `alice@example.com` and `/home/alice` are placeholders. The routing below
was run with Caddy 2.11.9 and oauth2-proxy 7.15.6, a password file standing in for the provider: no real provider's sign-in was part
of it.

What a request without a sign-in must get, which the web UI is built on:

| the request | the answer |
|---|---|
| a page load in a tab or the installed app (`Sec-Fetch-Dest: document`) | 302 to the sign-in page |
| everything else: the page's own requests, the event stream, a frame, a websocket upgrade | 401 |
| the manifest and the four icon files, by their exact paths | served: public |

On a 401 the open page loads itself again, once, and that page load arrives at the sign-in. A redirect in its place would lead a
background request to another origin, where the page could not tell what happened.

1. At the provider, make an OAuth client whose redirect URL is `https://sala.example.com/oauth2/callback`.
2. Put the `oauth2-proxy` binary of its [release](https://github.com/oauth2-proxy/oauth2-proxy/releases) in `~/.local/bin` (check the
   published checksum), then write its files, readable by you alone. The client secret is typed, never put on a command line:

```sh
mkdir -p -m 700 ~/.config/oauth2-proxy && cd ~/.config/oauth2-proxy
(umask 077; head -c 32 /dev/urandom > cookie-secret)
(umask 077; echo alice@example.com > emails)                      # who may sign in, one address a line
(umask 077; read -rsp 'client secret: ' s && printf %s "$s" > client-secret)
```

`~/.config/oauth2-proxy/oauth2-proxy.cfg`:

```toml
provider = "google"
client_id = "REPLACE_WITH_THE_CLIENT_ID"
client_secret_file = "/home/alice/.config/oauth2-proxy/client-secret"
cookie_secret_file = "/home/alice/.config/oauth2-proxy/cookie-secret"
redirect_url = "https://sala.example.com/oauth2/callback"

# an allow list of addresses. No email_domains line: "*" lets in any account the provider has, and an account here is a shell
authenticated_emails_file = "/home/alice/.config/oauth2-proxy/emails"
# only the cookie of a sign-in made here gets in, never a token a client brings along
skip_jwt_bearer_tokens = false

reverse_proxy = true
cookie_secure = true
cookie_expire = "168h"          # then a new sign-in
upstreams = ["static://202"]    # it answers Caddy's questions only; the traffic goes through Caddy
```

Leave `skip_provider_button` off: oauth2-proxy's sign-in page is what carries the part of an address after `#` through a first sign-in,
since a browser never sends it to a server: a link of before the page's views had paths (`/#s=<name>`) needs it. A view's own address
(`/s/<name>`) is in the sign-in's `rd`. Leave `cookie_refresh` unset: a renewed cookie does
not reach the browser through `forward_auth`.

`~/.config/systemd/user/oauth2-proxy.service` (the socket is mode 0600 in a 0700 directory, which systemd removes when the unit stops):

```ini
[Unit]
Description=oauth2-proxy: the sign-in in front of the sala-web web UI
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
RuntimeDirectory=oauth2-proxy
RuntimeDirectoryMode=0700
UMask=0077
ExecStart=%h/.local/bin/oauth2-proxy --config=%E/oauth2-proxy/oauth2-proxy.cfg --http-address=unix://%t/oauth2-proxy/oauth2-proxy.sock,mode=0600
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

`~/.config/sala-web/Caddyfile`, in place of the one above (the same `sala-web-proxy.service` runs it):

```
{
	admin off
}

sala.example.com {
	# route: the three blocks are tried in the order written
	route {
		# the sign-in's own pages
		handle /oauth2/* {
			reverse_proxy unix/{$XDG_RUNTIME_DIR}/oauth2-proxy/oauth2-proxy.sock {
				header_up X-Real-IP {remote_host}
				header_up X-Forwarded-Uri {uri}
			}
		}

		# public: exactly these paths, compared as sent (a `path` matcher would also pass other spellings of them)
		@public expression `{path} in ['/manifest.webmanifest', '/static/icons/apple-touch-icon.png', '/static/icons/stackshot-apple-touch-icon.png', '/static/icons/icon-192.png', '/static/icons/icon-512.png', '/static/icons/icon-512-maskable.png']`
		handle @public {
			reverse_proxy unix/{$XDG_RUNTIME_DIR}/sala-web/sala-web.sock
		}

		# everything else, /tty/ included: signed in, or refused
		handle {
			route {
				forward_auth unix/{$XDG_RUNTIME_DIR}/oauth2-proxy/oauth2-proxy.sock {
					uri /oauth2/auth
					header_up X-Real-IP {remote_host}

					@out status 401
					handle_response @out {
						@page header Sec-Fetch-Dest document
						redir @page /oauth2/sign_in?rd={%uri} 302
						respond 401
					}
				}

				# ttyd asks nobody who is calling: sala-web says whether this is the owner (*Only the owner*, below)
				@tty path /tty /tty/*
				forward_auth @tty unix/{$XDG_RUNTIME_DIR}/sala-web/sala-web.sock {
					uri /api/tty-auth
					# the question is a plain GET: left on, an upgrade turns the terminal's websocket request into one to sala-web
					header_up -Upgrade
					header_up -Connection
				}
				reverse_proxy @tty unix/{$XDG_RUNTIME_DIR}/sala-web-ttyd/ttyd.sock
				reverse_proxy unix/{$XDG_RUNTIME_DIR}/sala-web/sala-web.sock
			}
		}
	}
}
```

The redirect uses `{%uri}`, the placeholder that percent-encodes the address, so an `&` in the page's own query stays inside `rd` (with
`{uri}` the `rd` stops at the first `&`). It needs a Caddy that has this placeholder: the example was run with Caddy 2.11.9, and
Caddy 2.6.2 was reported to render it empty, which sends the sign-in no address at all. After a change, check it with a page whose
query has an `&` in it: the `rd` in the `Location` must decode to that address.

**The emergency button behind this proxy.** `/oauth2/*` here is oauth2-proxy's, `/oauth2/callback` included, so the Google sign-in that
sala-web can run for its emergency button (`web/docs/spec/emergency-link.md`) is never reached. Leave the routes as they are and let the
button learn the owner from this proxy: set `SALA_ACCOUNT_SOURCE` (below).

#### Removing the proxy's login

Only where `SALA_SIGNIN_CHECK_URL` names a board server (*Who the board server allows*, below), so that sala-web itself refuses every
request it cannot name. Never remove the login otherwise (*The rule*, above). For the emergency button to work without it:

1. Take out the `handle /oauth2/*` block and the `forward_auth` to oauth2-proxy, so `/oauth2/callback` reaches sala-web. Keep the
   `forward_auth` to `/api/tty-auth`: it is then the terminal's only check.
2. Register `https://sala.example.com/oauth2/callback` as a redirect URL of the client in `SALA_APP_GOOGLE_CLIENT_ID_FILE`.
3. Unset `SALA_ACCOUNT_SOURCE` and `SALA_OWNER_IDENTITY_HEADER`. With no proxy login, a client could send that header itself. Where the
   key door or a local caller needs it, keep it only with `SALA_TRUSTED_PROXY_KEY_FILE` set, which refuses the header without the key,
   and never let this site add the key to a browser's request.

```sh
systemctl --user daemon-reload && systemctl --user enable --now oauth2-proxy.service
systemctl --user restart sala-web-proxy.service
```

Check it as under *Check it*, and the redirect and the public file too:

```sh
curl -s -o /dev/null -w '%{http_code}\n' -H 'Sec-Fetch-Dest: document' https://sala.example.com/    # 302, to /oauth2/sign_in
curl -s -o /dev/null -w '%{http_code}\n' https://sala.example.com/manifest.webmanifest              # 200
```

What to expect once it runs:

- A sign-in ends after `cookie_expire`. The open page notices at its next request, keeps what was typed and not sent, and loads itself
  again once. If it is refused after that too, it stays as it is and shows what it shows for a lost connection.
- A connection already open (a session's live chat, a terminal) is not cut when the sign-in ends: it lasts until it drops. To shut
  someone out at once, take the address off the list, change the cookie secret and restart both `oauth2-proxy.service` and
  `sala-web-proxy.service`. The owner's own **Sign out** or **Switch account** in the page's menu (below) does hang up the web
  terminals; a sign-out made at `/oauth2/sign_out` directly does not.
- A browser that sends no `Sec-Fetch-Dest` (Safari before 16.4) gets the 401 for a page load too; it signs in at
  `https://sala.example.com/oauth2/sign_in`.

The page's ⋯ menu can show who is signed in, with **Sign out** and **Switch account** rows (`web/docs/spec/account.md`; in the Android app both rows end the app's own session at `/app-signin/signout` and land on its sign-in). With no proxy, see *With no proxy* in that page; behind a proxy it is off until sala-web is told where the proxy
is: in sala's config file (the socket of the unit above, as an absolute path, since `%t` is not expanded there)

```
SALA_ACCOUNT_SOURCE=/run/user/1000/oauth2-proxy/oauth2-proxy.sock
```

sala-web then sends the request's own gate cookie to `/oauth2/userinfo` of that socket and shows the `email` it answers; the two rows go to sala-web's own sign-out
(`/app-signin/signout?to=sign-out` and `?to=switch`), which hangs up the web terminals and redirects to `/oauth2/sign_out` and
`/oauth2/sign_out?rd=%2Foauth2%2Fstart` (oauth2-proxy answers a 302 to the relative `rd`, and ignores a full address there). Caddy already sends `/oauth2/*` to the proxy.
It adds a line to `signins.log` in sala-web's state folder for each cookie it sees for the first time (not the login moment: the proxy's own journal has that).

## Only the owner

With `SALA_OWNER_EMAILS` set, or a board server named in `SALA_SIGNIN_CHECK_URL` (*Who the board server allows*, below), sala-web answers only the owner (`web/docs/spec/owner.md`): every other signed-in account, and a request with no
identity, gets `403`, `owner only`. The exceptions are the sign-in's own doors (`/app-signin/*`, `GET /api/account`), the app's public files
(`/manifest.webmanifest`, `/sw.js`, `/static/`) and, on the app door and the key door with the proxy key, `/app-update/*`. They are declared in `web/src/sala_web/access.py`. With no list,
nothing changes.

**The app has to know who is calling.** It reads the proxy's identity header (`SALA_OWNER_IDENTITY_HEADER`), or asks `SALA_ACCOUNT_SOURCE` about the
gate's cookie, and it forwards that cookie only when its name is `__Host-sala_signin` (oauth2-proxy: `cookie_name = "__Host-sala_signin"`; the second
example above keeps the default name, so add the line, which signs everyone out once) or `CF_Authorization`. With a list and neither of the two, the
owner is refused too.

**The terminal is ttyd, which the app never sees.** The proxy has to ask before it hands `/tty/` over: `GET /api/tty-auth` on sala-web answers `204`
to the owner and `403` to anyone else (`204` to everyone while no list is set; a request naming the emergency cookie with no live session or identity
is refused first, *Require a sign-in*, below). The second example above does it with a `forward_auth` of its own for
`/tty`. That question must carry the identity the app's own requests carry: the browser's cookies pass by themselves, and if your proxy adds the
identity header or the shared key to what it sends sala-web, add the same `header_up` lines to this `forward_auth`. A proxy that cannot ask (the
cloudflared tunnel above) leaves ttyd to the login alone, so that login must admit only the owner. An install made from the example before this text
keeps its Caddyfile: nothing edits it, so add the block by hand and restart the proxy.

## Require a sign-in in sala-web itself

The proxy is the door, but the server behind it answers whoever reaches it. A second door that skips the proxy (a socket or port a local
program can open, a second site block, a tunnel with no login) reaches the same server, and a request with no identity was answered there:
the page said "not signed in" and the server still served the chat, the session list, board items, transcripts, images and the upload.

`SALA_REQUIRE_SIGNIN=1` (the environment, else sala's config file; `1`, `true`, `on` or `yes`; read on each request, no restart) puts one guard in front of
every route and every websocket, including any route added later. It is off by default, and with it off nothing changes, save for a request whose Cookie
header names the emergency link's cookie (`__Host-sala_emergency`, `web/docs/spec/emergency-link.md`): that one is judged as if the setting were on,
so a value that is no live emergency session opens nothing. With it on, a request is served
only when it is on the list below or it carries an identity: the app's own session cookie, the header named by `SALA_OWNER_IDENTITY_HEADER`, or a gate
cookie the proxy vouches for through `SALA_ACCOUNT_SOURCE` (the same lookup the owner check uses; the proxy's answer is kept in memory for 60 s, so it is asked
once per cookie a minute, not once per request). Whether `SALA_OWNER_EMAILS` is set does not matter: the guard asks only whether there is an identity, and an
identity that is not on the owner list then gets the `403` of *Only the owner*, above. Any other request is answered the way the board
answers a signed-out one: a browser navigation (`GET` with `Accept: text/html`, not a websocket upgrade) is redirected (`302`) to the board's
`/ui/login?next=<this path and query, URL-encoded>` (a local path only, never `//` or a host; the board is `SALA_BOARD_URL`, and the address is relative when
that is the Host the request came in on); every other request gets `401`, `text/plain`, the body `signed out: open the board in the browser to sign in again`,
`Cache-Control: no-store` and no `Location`. With no `SALA_BOARD_URL` a browser gets the `401` too. A websocket is closed before it is accepted (code 1008).

**Who the board server allows.** Where `SALA_SIGNIN_CHECK_URL` names a board server, an identity is not enough and no list here is read: the board server must answer yes for it, on every request and under open streams. A no gets `403`, no answer (and no approved `sala-web` key) `503` (never a sign-out), the guard stands whether `SALA_REQUIRE_SIGNIN` is set or not, and `GET /app-signin/signout` is open too. The proxy still signs people in. What it refuses, the key to approve first and how to turn it off: `web/docs/spec/sign-in-check.md`.

**Local callers.** A script on this box that reads sala-web over its unix socket (the back-lane watch's quota read, the after-deploy page check, the host move's socket check, the scheduled turn's panel read) has no proxy and no cookie, so with the guard on it would get the `401`, and with an owner list set the `403`. `sala web-identity --headers` prints the headers both already accept, one `Name: value` per line: the `SALA_OWNER_IDENTITY_HEADER` header with the `SALA_LOCAL_CALLER_EMAIL` address, or without that setting the first `SALA_OWNER_EMAILS` address (with neither, `sala@localhost`; where `SALA_SIGNIN_CHECK_URL` is set, nothing at all), and, when `SALA_TRUSTED_PROXY_KEY_FILE` is set, the key header with the file's secret. Callers feed it to curl as `-H @<(sala web-identity --headers)` so no value reaches a command line. Where `SALA_SIGNIN_CHECK_URL` is set, the board server is asked about that address as about anyone's, so it must be one the board server allows, and with no address named the script is refused (`sala web-identity --headers` says what to set on stderr). With no board server named and `SALA_OWNER_EMAILS` set, the address sent must be on that list, so a `SALA_LOCAL_CALLER_EMAIL` that is not on it gets the `403`. With the guard off, no board server named and no owner list it prints nothing, and nothing is printed when the identity header is not set or the key file cannot be read (the header would be ignored without the key). So with an owner list or a board server set, a local caller is answered only if `SALA_OWNER_IDENTITY_HEADER` is set. The guard's list is unchanged.

**View door.** A headless render on the same box cannot add the identity header to each request. `sala view-door exec -- <command>` runs a forwarder on `127.0.0.1` (a free port) only while the command runs and gives the command its address in `SALA_VIEW_DOOR_URL`. The door forwards `GET` and `HEAD` of the shell's pages and the read-only `/api` routes they read on load, and `GET` alone (not `HEAD`) of `/api/s/<pid>/dialog`, a session's question card, with no query key but `host`; the `POST` that answers it is refused (a chat image the transcript holds included; `/api/page-version`, two hashes of the page's own files that the "update available" notice compares; the Overview's Usage tab and the Jobs page, `/usage` and `/jobs` (`/schedules` is a redirect to `/jobs`), with `/api/usage`, `/api/usage/digest`, `/api/schedules` and `/api/jobs`: job names, run counts and cost figures, no key or chat text. A job's run history, the Usage Explorer's reply list and the Machines tab's data are not on the list (the door draws them from samples, below), and `?fresh=1` is a read the page's own Reload makes). At phone width (760 px and under) the Overview shows its lane cards folded into one chip row that only a click opens, and no address hash or query opens it, so render the cards at a width over 760 px), adds the headers `sala web-identity --headers` prints, drops the request's own cookie and credentials, refuses a request that is not from loopback or carries a proxy header, and logs one key-and-path-only JSON line per request under the state folder's `view-door/`. It makes no credential and no cookie, and the guard's list is unchanged. The pages hold private chat material: a render of a real chat stays on this box, never on a board item, canvas, PR or CI artifact; checks use test content, and a render of a real chat reports layout facts only. The board's own pages are served by the board at `SALA_BOARD_URL`, another origin, so by default the door does not forward them and the shell's Board tab does not open there. With `--board` the door makes the page's Board link its own address (`/_board`), so the shell shows the board, and forwards `GET` and `HEAD` of these, and nothing else, to the board with the board's read-only render cookie. Under `/_board`: the home, `fragment-routes.json`, an item page and its brief, a project page under `projects/` or `infra/`, `runners`, `closed`, `projects`, `canvas`, `audits`, `search`, `open` and a canvas page. Under `/_board` and at the board's own address: a canvas's `raw` document, the hashed `static/` scripts and styles, `fonts/` and an item's brief (`items/<id>/brief`, which the item panel reads). A board at its host's root also answers these behind `/<name>`, its own name only: the door asks the board for `/<name>/` once and takes the name only when that page is the board's home at that address; else the address is refused. `X-Sala-Shell: 1` is passed on when the render sends it, so a fragment request gets the fragment and a frame gets the whole page. A redirect to a listed path of the same board is relayed as the door's own path and any other redirect is refused. The board itself answers `403` for a page its render cookie may not read. The door reads the cookie's file (`render-cookie` in the stackshot config folder, or `render-cookie.<name>` when the board URL's path starts with that name) inside its own process and sends it only to the board's own host, pinned from `SALA_BOARD_URL` (https, or a loopback board); the render never sees it, sala-web never gets it, a `Set-Cookie` of the board is dropped, and the log stays key-and-path-only. With no cookie file the board paths answer `503` and the rest of the door works. The guard stays: a render of the real chat or the real board stays on this box, test content only, layout facts only. `sala view-door --help` has the rest. `--sample-board` shows stackshot's invented sample board instead of a real one, and sends it no credential. There the door also forwards `GET` and `HEAD` of `/answer-tokens`, that exact path at the door's root, to the sample server, so an answer box can draw as usable; sending an answer is refused, and the real board's `/answer-tokens` is never forwarded. Whether a page is drawn as a fragment or in the board frame, and whether an answer box can be used, follows what the stackshot checkout's sample server answers at `/fragment-routes.json` and `/answer-tokens` (`docs/subcommands/696-view-door.md`).

**View door samples.** Some cards and pages are drawn from a read the door refuses, so under it they were blank, hidden or missing. The door now answers those `GET`s and `HEAD`s itself with invented data that says SAMPLE on screen (`lib/view_door_samples.py`; `docs/subcommands/696-view-door.md` lists what is sampled). The samples are in the door only: sala-web does not load the file, so no sign-in can be sent one, and the refused request is never forwarded. A refused page (`/machines`, `/harness`, `/new`, `/side`, `/search`, `/find`, `/lane/<id>`, `/jobs/<name>`) is the HTML of `/overview` served at that address. Under samples every session view shows the login and usage-limit cards, whatever the session's state (the question card is never a sample: it is read from sala-web), so `--no-samples` is the switch for a look at the page as this machine's data draws it. No real terminal is drawn: every terminal frame is pointed at `/tty/`, which the door answers itself with a stand-in page of invented text (that page only, no socket or token), and `/sample-shell` is the shell at `/overview` with the Shell drawer and its Paste box open; the one POST the drawer makes is answered inside the page and never sent. A write is refused as before, and the `/terminal` page and an operation's log are not sampled. No mode reaches a real terminal: `/api/config` and the event streams name the door's own `tty/?arg=` as the terminal address, and a redirect that would leave the door is refused.

Allowed with no identity, the same open paths as the proxy's own site file and nothing more of the app: `GET`/`HEAD` of `/manifest.webmanifest`, `/sw.js`,
the five icons under `/static/icons/` (`icon-192.png`, `icon-512.png`, `icon-512-maskable.png`, `apple-touch-icon.png`, `stackshot-apple-touch-icon.png`) and
`/static/vendor/cm6-composer.min.js`; `GET /api/account` (it answers `"email": null`); `GET /app-signin/verify` (it answers its own 401); and
`POST /app-signin/pickup`, `/app-signin/nonce` and `/app-signin/google`; and `GET`/`POST` of `/app-signin/link`, the emergency link's page, which signs a browser in only with a one-time code that `sala sign-in-link` printed in a shell on this machine, or, by its button, the owner while the board server does not answer (`web/docs/spec/emergency-link.md`; the proxy's login stays in front of it); `GET`/`POST` of `/oauth2/callback`, where Google sends the browser back when the button's page asked it who is there (it sets a cookie only for the owner). `GET /app-signin/signout?to=sign-out` or `?to=switch` (a browser's Sign out and Switch account) is answered with no identity too, so it always reaches the proxy's sign-out.

Allowed with no identity on the app-only door (*The app door*, below) and on the key door with the right proxy key (*The key door*, below): `GET /app-update/latest` and
`GET /app-update/apk`. The same paths on any other door are not on the list.

**The app door.** A proxy may serve one address for the Android app alone. It must set the request header `X-Sala-Door: app` on a request that came in
through that address and delete any `X-Sala-Door` the client sent on every other door; sala-web trusts the header on that condition. Only the exact value
`app` counts (`App`, `APP`, `app,x`, an empty value or a repeated header do not). The header opens just the two app-update GET routes (the public Android
package and its version file, whose install re-checks the signature, so nothing secret is served); every other route keeps its own sign-in and owner check.

**The key door.** An address meant for a relay on another box alone may be marked `X-Sala-Door: key` the same way (set there, deleted elsewhere). sala-web answers a
request on it only when it carries the trusted-proxy key (`SALA_TRUSTED_PROXY_KEY_FILE`) and gives any other a bare 401 (a refusal leaves a one-line warning in the log: method, path, reason, answer and how long ago the last call was accepted, at most one line per reason and answer per minute, never the key or the query string). With the right key, `GET /app-update/latest` and
`GET /app-update/apk` are answered with no signed-in identity, so the Android app can ask the board's address for updates; the routes stay GET only (another method is a
405), and every other path on the key door keeps its own sign-in and owner check. The right-most `X-Forwarded-For` entry of a request on this
door is the relay's own server, so a page visit counts for `sala where` only by the visitor's address the relay forwards, left of it
(`SALA_KEY_DOOR_HOPS`); a relay that forwards none records nothing.

Leave it off on a host whose only sign-in is the proxy while another door bypasses that proxy: turning it on there would shut that door for everyone,
including you, until the door has a sign-in of its own (the app's Google sign-in, or a gate cookie the source vouches for). Turn it on once every way in
carries an identity.

## Another way: cloudflared with Cloudflare Access

Cloudflare's tunnel needs no open port and no certificate on the machine, and Access is the login (a one-time code mailed to an address
you list, or a Google or GitHub account). This outline was not run for this page; the settings are Cloudflare's own and may have moved.
At the time of writing the Zero Trust free plan covers up to 50 users, and a tunnel costs nothing: check the plan's current terms.

1. Put `example.com` on Cloudflare, install `cloudflared`, `cloudflared tunnel login`, `cloudflared tunnel create sala`.
2. **First** create the Access application (Zero Trust, Access, Applications, self-hosted) for `sala.example.com`, whole host, with one
   policy: Allow, Emails, `alice@example.com`. One application covers `/` and `/tty/`. Only then add the DNS route
   (`cloudflared tunnel route dns sala sala.example.com`), so the name never answers without the login.
3. `~/.cloudflared/config.yml`, running as your user (a user unit like the Caddy one above, `cloudflared tunnel run sala`):

```yaml
tunnel: sala
credentials-file: /home/alice/.cloudflared/<tunnel id>.json
ingress:
  - hostname: sala.example.com
    path: ^/tty(/|$)
    service: unix:/run/user/<uid>/sala-web-ttyd/ttyd.sock
  - hostname: sala.example.com
    service: unix:/run/user/<uid>/sala-web/sala-web.sock
  - service: http_status:404
```

`<uid>` is your user id (`id -u`; write the number in); cloudflared's file takes no `%t`. The ttyd rule comes first because the first rule that matches wins.

## A trusted proxy on another box: a shared key

A proxy on another box can reach sala-web through a listener that has no sign-in of its own (for example one bound to a private network
address). It sends the owner's address in the header named by `SALA_OWNER_IDENTITY_HEADER` (for example `X-Forwarded-User`) and a shared
secret in a second header. sala-web trusts the address only when the secret matches:

- `SALA_TRUSTED_PROXY_KEY_FILE`: the path of a file that holds the secret. Unset (the default) means this feature is off and nothing
  changes. The file is read at startup and again whenever its modification time changes, so a rotation is a rewrite of the file, with no restart.
- `SALA_TRUSTED_PROXY_KEY_HEADER`: the header that carries the secret. Default `X-Stackshot-Proxy-Key`.

With the file set, a request whose key header matches (constant-time compare) is identified by the identity header as usual. A request that
sends the identity header or a key header without a matching key has the identity header ignored and is not the owner, even when
`SALA_OWNER_EMAILS` is unset, so owner-only routes answer 403. A request with neither header (the sign-in doors above, which use their own
cookie) is judged as before. Do not point `SALA_OWNER_IDENTITY_HEADER` at a header that a sign-in door above also sends, because that door would then need the key too.
An empty or unreadable key file fails closed for this path only: no request passes the key check, and one log line (never the secret) says so.

## The peer key

A second machine of the same person can read this one's session list and chats with a key that opens nothing else. It is off by default.
`SALA_PEER_KEY_FILE` names a file with the secret; the caller sends it in `X-Sala-Peer-Key`, and needs no owner address.

With `SALA_PEER_SEND=on` the key also serves `POST /api/s/<pid>/send` for plain text (`web/docs/spec/peers.md`, *Typing*); off by default.

With `SALA_PEER_CHAT=on` and `SALA_PEER_SEND=on` the chat key also serves `POST /api/start`: an owner signed in at the asking machine
starts a session with no agent role here, by name, project, model, lane and effort alone, each checked on this machine; `GET
/api/start` gives this machine's choices and defaults for those, and a start's state (`web/docs/spec/peers.md`, *Starting a session there*).

A message from another machine may not start with `!`, `/`, `#` or `&`; on a later line those are plain text and refuse nothing. A message
to the chat session is taken whatever it starts with, and typed so that it is words: this machine decides which session that is. Where this
machine also serves another one its chats and terminal (`SALA_PEER_CHAT=on`), a message from that page to any other session may start with
`!`, `/` or `#` only when the account signed in there is the one address `SALA_PEER_ADMIN_EMAIL` names here. Unset or empty, such a message
is refused for everyone, the other owners this machine lets in included. Set it in this machine's sala config (on a member install: by
hand, outside the member install block).

With the key, sala-web serves `GET /api/sessions`, `GET /api/s/<pid>/transcript`, `GET /api/sleeping/<name>/transcript`,
`GET /api/chat/thread` and `GET /api/cards` (*The fleet cards' numbers*, below). Every other route and method, the terminal and every websocket included, gets 403. The list is `ALLOWED` in
`web/src/sala_web/peer_guard.py`. A peer's read of the session list leaves the unread marks as they were.
The list also holds `GET /api/retired/<ref>/transcript` (a retired session's conversation); the read-only key below does not reach it.

The header alone makes a request a peer request, so it is refused (401) with no peer key set, with a wrong key, with one whose file is empty
or unreadable, and with one that equals the relay's key. A key file is read again when its modification time changes: emptying it switches
that key off.
On the key door a request needs the relay's key first, so a peer is not served there.

### A shell from the linked page

A page server that has no sessions of its own can open one linked machine's shell in its Shell drawer. It is the same terminal as the local
drawer's (ttyd's page: colours, cursor, full-screen programs, resizing, the phone's key row, Open full size); only the connection differs.
Both switches are off unless set, and they are the drawer's alone. Each goes in that machine's sala config.

**On the session machine** (the one whose shell it is):

- `SALA_PEER_SHELL=on` serves the peer socket `WS /api/shell/tty`, which relays to that machine's own `sala-web-ttyd.service`, attached to
  its shell session (`SALA_SHELL_SESSION`, default `sala-shell`; letters, digits, `-` and `_`). The session is made when it is missing, and
  `detach-on-destroy` is turned on for it, so that the terminal ends when the shell exits and never moves on to another session.
- It is a full shell of that account, so it asks for all of these: a key of `SALA_PEER_KEY_FILE` or `SALA_PEER_KEY_FILE_2` (never the
  read-only one), `SALA_PEER_CHAT=on`, a signed-in address that is in the owner list and is the one `SALA_PEER_ADMIN_EMAIL` names, a request
  from loopback, and a served exchange number. With the switch off the address is answered as one the server does not know.
- `sala-web-ttyd.service` has to run there.

**On the page server:**

- `SALA_SHELL_HOST=<peer name>` makes the Shell drawer open that machine's shell. The name is one of `SALA_VM_CHAT_HOSTS`, over a loopback
  peer.
- `sala-web-ttyd.service` has to run there too: it draws the terminal's page (`GET /vm-shell/`), and no page or script of the other machine
  is ever served. The server needs no tmux. The proxy sends `/vm-shell/` to sala-web like any other address; only `/tty` goes to ttyd.
- `SALA_PEER_ADMIN_EMAIL` has to be set here too, the same setting name as on the session machine. Only a signed-in admin of this server
  whose address it names reaches `/vm-shell/`, `/vm-shell/token` and `/vm-shell/ws`, asked at each, and the socket only from the page's own
  origin. Unset, or another address, those addresses are answered as ones the server does not know, and the page is not told that the
  feature is there (`/api/config`). A server with no owner list and no board server serves it to nobody.
- The terminal's page asks for a token before every connect; it is good once, for a minute, for that admin.

**Both:** typing needs `SALA_PEER_SEND=on` on both machines; without it the terminal is read only. The key, the address and the switches are
asked again before every message that reaches the terminal and every few seconds while it is open. Each open and close is logged with the
time, the machine and the signed-in address, never a key pressed or the screen.

A linked terminal is closed wherever the page server ends its own web terminals: an owner's **Sign out** or **Switch account** on any
browser or device, the board server's no, and the end of an emergency session. All of them close, whoever opened them, and a token or a
connection from before that opens nothing. As with a local terminal, a browser that is still signed in can then open a new one.

The terminal can set the reader's clipboard (tmux's copy) and never read it, and sets it only while it is in front: seen, focused, the
drawer open. The server replaces the other machine's terminal preferences with its own. One message to the terminal, a paste for one,
carries at most 1 MiB; a longer one ends the connection. Scrolling back with the wheel or a finger is tmux's: it works where that account's
`~/.tmux.conf` has `set -g mouse on`, which sala does not set.

Closing the terminal, or losing the connection, leaves the shell running. tmux keeps a window at the size of the last client that was on
it, so the session machine notes each window's size before the terminal attaches and puts it back, with the window's own `window-size`
setting, once no client is left on the session. It cannot do so if sala-web itself is stopped while a terminal is open, and it does not for
a window made, or another session switched to, from inside the terminal.

### A session's terminal from the linked page

The Terminal view of a linked machine's session is text alone. Switched on for that machine, it is the full terminal a local session has
(ttyd's page, attached to the session's tmux session as a local one is, no key or mouse setting changed); only the connection differs.
These switches are separate from the drawer's, and either feature can be on alone.

- **On the session machine:** `SALA_PEER_TERMINAL=on` serves the peer socket `WS /api/session/tty/{sid}`. The caller names a session id and
  nothing else: the machine looks it up in its own session list and finds the tmux session itself; an id it does not have is refused before
  anything connects. It asks what `SALA_PEER_SHELL` asks (above), and `sala-web-ttyd.service` has to run.
- **On the page server:** `SALA_VM_TERMINAL_HOSTS=<peer name>[,<peer name>]` names the machines it applies to, each also one of
  `SALA_VM_CHAT_HOSTS`, over a loopback peer; a machine added later is not included by itself. `sala-web-ttyd.service` has to run. The
  addresses are `GET /vm-term/{host}/{sid}/`, `GET /vm-term/{host}/{sid}/token` and `WS /vm-term/{host}/{sid}/ws`, for the signed-in admin
  whose address `SALA_PEER_ADMIN_EMAIL` names on this server too (above); anyone else keeps the text view. A token is for one admin, one
  machine and one session.

A terminal attached to a session is a terminal of that account: tmux's own keys reach other windows and sessions, and can start a shell, as
they can in the local Terminal view. So this switch gives that reach whether or not `SALA_PEER_SHELL` is on.

What is said above of typing (`SALA_PEER_SEND`), the checks while open, the log (which also names the session id), the clipboard, long
pastes, scrolling back and the window sizes after closing holds here too; closing leaves the session running.

### No shell on the page server

A server that draws the page for other machines holds the page's sign-in and their peer keys, so it gives no terminal into itself. It has
no shell of its own when any of these holds: `SALA_SHELL_HOST` is set; `SALA_NO_OWN_SESSIONS` is set (any value but `0`, `false`, `off` or
`no`); or linked machines are configured (`SALA_VM_CHAT_HOSTS`, `SALA_VM_TERMINAL_HOSTS` or `SALA_PEERS_FILE`) and there is no `sala` to run,
looked for as sala-web runs it. A checkout at `~/salamander` counts as a `sala`, so set `SALA_NO_OWN_SESSIONS=1` on such a server.

With linked machines configured and `SALA_NO_OWN_SESSIONS` unset, sala-web logs one warning when it starts; set it to `0` on a machine
with sessions of its own to say so.

It then refuses `POST /api/spawn`, `POST /api/start` and `POST /api/wake` for itself (a start or a wake for a linked machine is forwarded),
`POST /api/shell/open`, `/api/shell/keys` and `/api/shell/keylog`, `GET /api/tty-auth` for the terminal (below), and the peer sockets
`/api/shell/tty`, `/api/session/tty/{sid}` and `/api/s/{pid}/tty`, and makes no shell session when it starts. The page says that no
terminal was opened. The linked machines' terminals are not touched.

`sala-web-ttyd.service` still has to run there for them (above): it is a local ttyd behind a unix socket. Do not give it a `/tty` route in
the proxy. A proxy that does not ask `/api/tty-auth` would hand that ttyd to whoever passes the login.

A proxy may ask `/api/tty-auth` before every request (`contrib/member/Caddyfile` does), so on such a server its answer goes by the address
the proxy says it is asking about, in `X-Forwarded-Uri` (Caddy's `forward_auth` sets it). The owner gets `204` for a path that cannot be
`/tty` or below it. It is `403` for `/tty` in any spelling, for any path whose first name starts with `tty` or has a character other than
ASCII letters, digits and `._~-`, for a path with a `.` or `..` step or not starting with `/`, and for a question with no such header or
more than one. A proxy other than Caddy has to set the header itself, over anything the client sent, to the address it routes by. A screen
server (*Screens on one machine, sessions on another*) is not judged this way: the terminal behind its proxy is the sessions' machine's.

### Two keys

`SALA_PEER_KEY_FILE_2` names a second key file, and either key is served with the same reach. Use it to add the key of a new collecting
machine while the old one keeps its own: add the line to sala's config by hand, outside the member install block, with the file at mode 600
(`contrib/member/install.sh` neither writes nor checks it). The proxy route for peers is the one `--peer-key-file` writes, so keep that option.
To finish the change, empty the old key's file, or put the new key in `SALA_PEER_KEY_FILE` and unset the second setting.

### A key that only reads

`SALA_PEER_READ_KEY_FILE` names the file of a key that can read and do nothing else, for a machine that only collects. Its reach is fixed
on this machine: `SALA_PEER_SEND`, `SALA_PEER_CHAT` and the request's other headers do not widen it. It asks no owner address and no
loopback origin (`SALA_PEER_LOCAL_ONLY` still applies). sala-web serves it these, with these query parameters and no other:

| `GET` | query |
| --- | --- |
| `/api/sessions` | none |
| `/api/s/<pid>/transcript` | `n`, `before`, `after` |
| `/api/sleeping/<name>/transcript` | `n`, `before`, `after` |
| `/api/s/<pid>/dialog` | none |

Everything else gets 403, the chat thread and every websocket included. The list is `READ_ONLY` in `web/src/sala_web/peer_guard.py`.

In this key's answer to `GET /api/sessions`, a row carries `permissionMode` where the session's conversation file records one: the last
recorded, so a mode just switched at the terminal shows once the file says it. A sleeping row has none, and no other request gets the field.
A collecting sala-web passes it on in its own rows.

A secret that sits in this file and in another key file has this reach. That holds only while this file holds it, so to switch such a
secret off, empty every file that does. The relay's key is refused here as in the others.

Add the line to sala's config by hand, outside the member install block, with the file at mode 600 (`contrib/member/install.sh` neither
writes nor checks it). The proxy route for peers is the one `--peer-key-file` writes, so keep that option: it may name this same file, or
an empty or missing one.

Every request with this key is logged, served or refused, the session list each time it is asked: method, path without the query, the
status answered, source address and `SALA_PEER_READ_KEY_FILE`.

### The fleet cards' numbers

The same key also reads `GET /api/cards`: what this machine's cards show, as numbers and states, for a web server on another machine that
holds no sign-in, key or session of its own. The fields are a fixed list (`web/src/sala_web/cardfields.py`): per lane the percentages,
reset times, plan name, dormant day and reason (one of sala's own words) and the kind of the last error; the credit and spend amounts,
counts and model names; each job's name, machine, on/off, schedule words, next run, lane and last result as a word; each machine's
package versions, failed setup or update (without its reason), how it follows and its CPU and memory readings. No token, key, address,
session name or id, conversation, path, command, job summary or error text is on the list, and a field that is not on it is not sent. It
takes no query parameter or body, and `GET` alone. Asking it reads the same caches the cards do.

On the showing machine, `SALA_CARD_PEERS` (environment or sala's config) says which peer of `SALA_PEERS_FILE` feeds which card:

```
SALA_CARD_PEERS="quota=vm-a quota.subscription-3=vm-b:subscription-1 spend=vm-a jobs=vm-a,vm-b machines=vm-a"
```

`quota` feeds every subscription lane and `quota.<lane>` one of them, with `:<code>` for the lane's code on the peer where it differs;
`spend` feeds the credit and AWS spend cards; `jobs` and `machines` take several peers. A card not named, or the setting unset, is this
machine's own. When a sign-in moves to another machine, change this one line. The peer's answer is cut to the same list again, fetched
behind a page's ask at most once a minute, and kept in the state folder (`cards-<peer>.json`, mode 600). A fed card shows the age of the
reading itself; a peer that stops answering leaves its last figures; one never heard reads "No reading yet from <peer>". A fed job takes
a switch and "Run now" only from a peer that says so (below); else its row has no button and says it cannot be switched on this page. With
`jobs` set no second machine is read over ssh.

### A VM's jobs from the page

`SALA_PEER_JOBS=on` (off by default), on the machine whose jobs they are, lets the same peer key (not the read-only one) do three more
things for that machine's own jobs: `GET /api/jobs/<job>/runs`, `POST /api/jobs/<job>/switch` and `POST /api/jobs/<job>/run`. Each needs
the signed-in owner's address in `X-Sala-Peer-User` (one of `SALA_PEER_OWNER_EMAILS`, else `SALA_OWNER_EMAILS`), the exchange number, and
a request from this machine as *Only from this machine* reads it; none takes a query or a percent-encoded path, and `SALA_PEER_SEND` and
`SALA_PEER_CHAT` neither open nor are needed for them. Only a timer of this machine's own list is taken, never one of another machine: a
press is not passed on. A safety job is switched off only with `"confirm": true`, judged on this machine's own list, and each call is
logged here with the job, the address and what came of it. The page sends a press once; its peers file must reach the machine through a
forwarded port on the page's own machine (a loopback `url`).

### Only from this machine

`SALA_PEER_LOCAL_ONLY=on` (off by default) refuses (403) every request with a right key that does not come from this machine: the connection,
or the address the listener in front reports in `X-Sala-Peer-From`, has to be loopback. Turn it on where the collecting machine's ssh forward
ends on this machine and connects to the listener at `127.0.0.1`. A forward that ends on another host, or that connects to this machine's
network address, is refused too. It says where a request came from, not who sent it: any local user who holds a key passes. A listener in front
has to set `X-Sala-Peer-From` over whatever was sent, as the member install's does. A terminal or stream that is already open stays open:
restart sala-web after turning it on.

### The log

Each accepted peer request is one line in sala-web's journal: method, path without the query, source address (`unknown` when there is none) and
the setting that names the key used, never a header, a key or a body. The session list is asked about every 10 seconds, so it is logged at most
once per source and key in 5 minutes; every other accepted request is logged each time. "Accepted" is the key check's verdict: the route can
still answer with an error. A websocket is logged when it opens. The read-only key's requests are logged as *A key that only reads* says.

A front proxy that asks sala-web before it passes a request on (`forward_auth`) must pass a request with `X-Sala-Peer-Key` to sala-web
alone, without asking first and never to the terminal; asked first, sala-web refuses it. `contrib/member/install.sh --peer-key-file` does this.

## The events key: notifications for sessions on another machine

One sala-web notifies for replies of sessions that run on other machines, each with its own sala-web. It asks each of them with a
key narrower than the peer key, sent in the peer key's header.

On each **session machine**, `SALA_PUSH_EVENTS_KEY_FILE` names a file with a secret of its own, not a peer key's (the read-only one
included) and not the relay key's; make a new one for each machine, set this only on the machines the page is to notify for, and close the
file to other accounts (`chmod 600`): a file that another account can read or write is not used. The caller sends it in
`X-Sala-Peer-Key`. It serves `GET /api/push/events?replies=chat|mine|all|off` and nothing
else: every other route and method gets 403, and the peer key does not serve that route. The answer says that a reply came, in
which session and when: ids, the kind (reply or scheduled), the session's name, the time, whether it is urgent and
whether it was opened there since, no word of the reply. A throwaway session's reply is not listed. Unset the
setting, or remove or empty the file, and the read is refused: that ends this machine's secret and no other's. It is
served to a request from that machine alone, so a listener in front must say the source address in `X-Sala-Peer-From`: keep its listener on loopback,
and open the forward to it from the page machine. And an accepted read is logged as the peer
key's are, at most once per source in 5 minutes. A front proxy that asks sala-web first already passes this header on for
the peer key (`contrib/member/install.sh --peer-key-file` sets that up, and keeps the header out of its log), so the read
goes through it as well, and sala-web holds it to the one route.

On the **page machine**, `SALA_PUSH_VMS_FILE` names a JSON file, read at every tick; unset, nothing is asked:

    {"vms": [{"name": "vm-a", "url": "https://127.0.0.1:18443", "key_file": "/path/vm-a.key",
              "cert_file": "/path/vm-a.crt"}]}

- `url` is the local end of a forward to that machine's sala-web or to its web server; only a loopback address is taken.
  The url is `https` and needs `cert_file`, the one certificate accepted, compared before the key is sent (as for the peers file);
  an `http` url is refused. `key_file` holds that machine's events key, one per machine, in a file only this account can read (`chmod 600`): a machine with no key, a key
  file open to others, or the same secret as another, is not asked. Removing a machine's entry or its key file stops
  asking that machine and no other.
- Which replies ring is that machine's rule, the same as here, under this side's `SALA_PUSH_REPLIES`; scheduled replies,
  preview, quiet hours and visible pages are judged here. The notification's words are written here: the title is this
  machine's name for that one, then the session's name, and the text "New reply". The push key and the subscriptions never
  leave this machine.
- Each machine is asked on its own. A reply rings once, over a restart of either side, an outage or a move of its session between machines; one older than 6 hours
  rings no more.
- A tap opens `s/<session name>@<name>` (encoded), the page's address of another machine's session, or `chat` for the chat
  session living on that machine (`SALA_CHAT_HOST`). A machine whose sessions the page does not show (not in
  `SALA_VM_CHAT_HOSTS`) opens the overview. To have the tap open the session, give the machine the same name in
  `SALA_PUSH_VMS_FILE`, `SALA_PEERS_FILE` and `SALA_VM_CHAT_HOSTS`.
- A machine rings five times a minute at most and a session there once in 30 seconds; what is over waits. A reply timed
  more than five minutes ahead is refused. The session's name is in the title when it holds only letters, digits, `_`, `-`
  and spaces, else the machine's name stands alone. In quiet hours another machine's notices are dropped before this one's.
- With `SALA_PUSH_PREVIEW=kind` the title is the machine's name, and a tap opens the overview (or `chat`): the session's
  address holds its name. The one notice for several things names every machine it holds in its title, and lists this
  machine's lines first.
- Not covered: Your move items of that machine, and withdrawing its notice once the conversation was opened. A notice of
  other machines' replies alone takes no collapse slot.
- An entry of `SALA_PUSH_VMS_FILE` that cannot be used is logged by its position, never its values.
- A page server in a server VM of its own holds each session machine's events key and certificate, and reaches each over
  a forward that ends on that machine's web server, port 8443 (`https://127.0.0.1:<local port>`). No other port of the
  session machine is forwarded.

## The request log

Every request to sala-web, from a browser or another machine, on a unix socket or a port, is one line in its journal: source address (empty
on a unix socket), method, path, status, size of the body as sent and time taken.

    INFO:     sala-web:  - "GET /api/s/4242/transcript?before=81920&all HTTP/1.1" 200 5120B 12ms

Of the query only the parameter names are written, never a value: it carries what a person typed and may carry a secret. The exceptions are
the cursors and counts named in `KEPT` (`web/src/sala_web/request_log.py`), and only when the value is digits. A part with no value
(`?words`) and a name that is not short and plain show as `?`; after 20 parameters the rest show as `...`. The line is written when the
answer ends, so an open stream's appears when it closes, and it stands in place of uvicorn's access line. A websocket's line is uvicorn's
own, written when it is accepted or refused, with the query cut the same way and no size or time. The lines for a request forwarded to
another machine are the record of what was sent where, and keep two more values: the session, written only as a name (lowercase letters,
digits and dashes, at most 32), a session id or a pid, and the host, written only as a configured machine's name. Anything else shows as `?`.

An error's own words can quote what was sent, so no line holds them: a refused or failed request names the fault's type, and the traceback
of an unhandled error shows where each fault was raised and its type.

## Under a path prefix

The app can be one path of a site, for example `https://sala.example.com/sessions/`, behind a reverse proxy that **strips the prefix** before it reaches
the app. Set `SALA_WEB_PATH_PREFIX=/sessions` (the environment, or sala's config file; no trailing slash) in the unit's environment. It is read once at start. Unset
(the default), nothing changes: the app is served at the root, byte for byte as before.

What the proxy must do:

- **Strip the prefix**: `/sessions/api/config` reaches the app as `/api/config`. The app has no route of its own for the prefix. `/sessions/` arrives as `/` and answers the page.
- **Redirect the bare prefix** `/sessions` to `/sessions/` itself. The page's `<base>` and every link in it are relative, so the browser needs the slash to resolve them.
- **Pass `Host` unchanged.** The app (and ttyd's `--check-origin`) compare the `Origin` of a write with the `Host` of the request; an `Origin` has no path, so the prefix takes no part. A proxy that rewrites `Host` makes every write a 403.
- **Not buffer the event stream**: `/sessions/api/s/<pid>/stream` must be flushed as it is written (Caddy: `flush_interval -1`; nginx: `proxy_buffering off`).
- **Send the terminal to ttyd.** The terminal frame loads `<prefix>/tty/` (the default of `SALA_WEB_TERMINAL_URL` becomes `/sessions/tty/?arg=`), so give `/sessions/tty/*` its own rule, in front of the strip-prefix one, that reaches ttyd (started with `--base-path /sessions/tty`, so its own websocket address is under the prefix too; not checked here against a real ttyd). A value of `SALA_WEB_TERMINAL_URL` that you set yourself is used as written.

What the app adds the prefix to: the links and redirects it builds with an absolute path (`/?arg=` to `<prefix>/terminal?arg=`, the app sign-in's sign-out back to `<prefix>/`), the Sign out and Switch account rows
of the menu (`<prefix>/app-signin/signout`, which for a browser redirects on to `<prefix>/oauth2/sign_out`; `SALA_ACCOUNT_SIGN_OUT_PATH` and `SALA_ACCOUNT_SWITCH_PATH`, when set, are used as written, so write the
prefix in them if the sign-in proxy sits under it), and the terminal address. The script of the page takes its own two root links from the page's `<base>`, so nothing is set twice.

Two things stay as they are:

- **The cookies stay `Path=/`.** `__Host-sala_app` and `__Host-sala_signin` carry the `__Host-` prefix, which a browser accepts only with `Path=/`. They are sent to every path of the host, the prefix's siblings included, and a sibling app on the same host can overwrite or clear them. Give each app on the host its own cookie names or its own host name if that matters.
- **The app's own `/sessions` route** (a redirect to the Overview) becomes `/sessions/sessions` under that prefix.

## Screens on one machine, sessions on another

`install.sh` does not set this up, and setting it up sends nothing to it: that takes pointing an address at it.

The routes that only draw the screens can be answered by a sala-web on a second machine, while the sessions, their routes and the terminal
stay where they are. `web/src/sala_web/sides.py` says which side each route is. The Caddy configuration for the second machine is made from
it, in `web/`:

```sh
uv run --frozen python -m sala_web.split --name screens.example.test --port 8445 --bind <this machine's private address> \
  --cert /etc/sala/screens.pem --tls-key /etc/sala/screens.key --key-file /etc/sala/proxy-key --socket <sala-web's socket> \
  --session-address <private address of the sessions' listener>:8445 --session-name sessions.example.test \
  --relay-address <private address the relay calls from> > Caddyfile
```

Make it again after an update; do not edit it. It needs Caddy 2.8 or later. What it does:

- **It is a key door.** A call without the key in `--key-file` is a bare 401 that reaches nothing. The listener behind `--session-address` is
  a key door too and checks the same key again; this proxy passes the caller's header on and never adds the key itself.
- **A screen route goes to `--socket`**, by GET and HEAD, plus the POSTs of the app sign-in. Everything else goes to the sessions' listener:
  their routes, `/tty/` with its websocket, and any path or method nobody placed. That listener sees its own name in `Host` and, for this
  machine's name, in `Origin`.
- **The terminal asks the owner first.** ttyd behind the sessions' listener asks for the key alone, so before `/tty` or `/tty/*` (page,
  assets, websocket) is passed on, this proxy asks the screens' sala-web `GET /api/tty-auth` with the caller's headers, as *Only the owner*,
  above. That terminal is not the second machine's own, so a second machine with no shell of its own still says yes. Any answer but a yes is what the caller gets (`403` not the owner, `503` no answer from the board server, `401` no identity, or a
  redirect to the board's sign-in for a page load), and `502` while that sala-web is down.
- **Sign-out runs on both**, since each holds part of what it ends. The browser's cookies are cleared even when the sessions' side does not
  answer; the call then returns that error.
- **The caller's address is kept.** `X-Forwarded-For` from `--relay-address` is appended to, so the app sign-in counts its limits per client
  (`web/docs/spec/hosts.md`); from any other address it is replaced.
- **The key is in no Caddy log line.** Caddy's errors carry the request's headers, so the configuration deletes them from every log line.
- Both addresses must be private ones: `--bind 0.0.0.0` and a public address are refused.

What the second machine needs of its own, and what is lost:

- `SALA_TRUSTED_PROXY_KEY_FILE`, naming the file given as `--key-file`: sala-web there checks the key again, and answers this proxy 401 to
  everything without it.
- The first machine's `SALA_OWNER_EMAILS`, `SALA_OWNER_IDENTITY_HEADER` and `SALA_REQUIRE_SIGNIN` (environment or sala's config file). With
  no owner list, a request that reaches it is the owner's.
- The same app sign-in secret and client id as the first machine, or an app cookie made on one is refused on the other. The allow list is
  not needed: a screen server names a board server, which decides instead.
- The first machine's `SALA_ACCOUNT_SOURCE` does not carry over when it names a socket there. With none, sala-web on the second machine does
  not know a browser by the gate's cookie: it knows one by `SALA_OWNER_IDENTITY_HEADER` with the proxy key, by the app's cookie or by an
  emergency link.
- An emergency sign-in link's session is made and held there: a call that reaches the sessions' side with only its cookie is not signed in.
- The pages read the language and the Advanced switch from that machine's prefs, while `/api/prefs` writes on the sessions' machine.
- A page load answered there records nothing for `sala where`.
- That machine holds no board token, so a board item or canvas shown inside sala is read on the sessions' machine, and is not there while it is off.

Set `SALA_WEB_ROLE=screen` for the sala-web on the second machine (the environment or sala's config file, read at start):

- It runs no background loop and never runs tmux.
- It answers only what this proxy sends it, from the same placement. Any other call, `/tty/` and every websocket included, is refused
  before a handler runs (`404`, or a closed handshake). The one exception is the proxy's owner question before the terminal,
  `GET /api/tty-auth`.
- Emergency sign-in links work there as before.
- Unset or empty is the whole app. Any other value stops the start.

### The two units

`web/contrib/` has them: `sala-screen-web.service` (sala-web in the screen role, on `/run/sala-screen/web.sock`) and
`sala-screen-proxy.service` (Caddy on the configuration above, made again at every start, on `127.0.0.1` only). Both are system units
that run as `sala-screen`, from the checkout `/opt/sala-screen/checkout`, which another account owns and they only read, and take
their settings from `/etc/sala-screen/env` (systemd's `NAME=value`, full paths, no `~`; any other name is refused at install):

| Setting | |
| --- | --- |
| `SALA_SIGNIN_CHECK_URL` | required: the board server that decides who signs in (`web/readme/217-the-sign-in-check.md`). Without it sala-web there does not start, so it never runs on address lists alone |
| `SALA_TRUSTED_PROXY_KEY_FILE` | required: the key file, for Caddy and for sala-web |
| `SALA_SCREEN_NAME`, `SALA_SCREEN_CERT`, `SALA_SCREEN_TLS_KEY` | required: this machine's certificate name, and the certificate and its key |
| `SALA_SCREEN_SESSION_ADDRESS`, `SALA_SCREEN_SESSION_NAME` | required: the sessions' listener, `address:port`, and its certificate name |
| `SALA_SCREEN_PORT`, `SALA_SCREEN_BIND`, `SALA_SCREEN_RELAY_ADDRESS`, `SALA_SCREEN_SESSION_CA` | optional: `8445`, `127.0.0.1`, `127.0.0.1`, the system's trust store. The CA is a file in the settings folder (`install` copies it) or one on the second machine that only root can change and `sala-screen` can read |
| `SALA_BOARD_URL`, `SALA_BOARD_ORIGINS` | optional: where a browser with no sign-in is sent, and the page's board links |
| `SALA_OWNER_EMAILS`, `SALA_OWNER_IDENTITY_HEADER`, `SALA_REQUIRE_SIGNIN`, `SALA_TRUSTED_PROXY_KEY_HEADER`, `SALA_OWNER_NAME` | optional: as on the first machine |
| `SALA_APP_SESSION_SECRET_FILE`, `SALA_APP_GOOGLE_CLIENT_ID_FILE`, `SALA_APP_GOOGLE_AZP_FILE` | optional: the Android app's sign-in, off without the first two (`web/readme/216-the-app-google-sign-in.md`) |
| `SALA_APP_ORIGINS`, `SALA_APP_SIGNIN_SCHEME`, `SALA_APP_SIGNIN_LINK_ONLY`, `SALA_APP_LINK_URL`, `SALA_APP_LINK_PACKAGE`, `SALA_APP_LINK_CERT_SHA256`, `SALA_WEB_PATH_PREFIX` | optional: as on the first machine |
| `SALA_CHAT_SESSION`, `SALA_BRAND_SUFFIX`, `SALA_CANVAS_FORWARD`, `SALA_CANVAS_FORWARD_URL` | optional: as on the first machine; the pages served there read them |
| `SALA_HELP_SESSION` | optional: as on the first machine; the Get Help chip is drawn only where that machine's session registry names the session |

`lib/screen-settings.py` writes that file. Run it on the first machine, with the second machine's ssh destination:

```sh
python3 lib/screen-settings.py --from screen.env <ssh destination>
python3 lib/screen-settings.py --check <ssh destination>
```

- Each setting comes from the first of: `--from FILE` (`NAME=value` lines), the environment, the running `sala-web.service`, sala's config
  file. The `SALA_SCREEN_*` names exist on no first machine, so give them in a `--from` file.
- A `*_FILE` setting's file is copied to `~/.config/sala-screen/` there, mode 600, and the env file there names the copy. `install --settings`
  copies them on to `/etc/sala-screen/`, which is what the server reads.
- `SALA_SCREEN_CERT` and `SALA_SCREEN_TLS_KEY` are paths on the second machine. Not given and not set there, they become `screen.crt` and
  `screen.key` in that folder; the script prints the `tailscale cert` commands that fill them.
- In a value sent as it is, a leading `~` and `$HOME` mean the second machine's home.
- Values travel on ssh's standard input. None is printed or passed as an argument.
- Where the second machine holds a different value or file, nothing is written. `--overwrite` replaces it. Its other lines are kept.
- Where a `*_FILE` line there names a file outside `~/.config/sala-screen/` that does not already hold the same bytes, nothing is written
  without `--overwrite`.
- `--check` writes nothing and says for each name whether the second machine has it. Where the screen server's account is installed there, it reads
  `/etc/sala-screen.names`, which `install` and `cert` write: the names that are set in the live settings, never a value. Before the first `install` with
  this list it reads the copy in `~/.config/sala-screen` and says so.
- `SALA_ACCOUNT_SOURCE` and the allow list are not copied.

### The screen server's account

The server does not share an account with anything else on its machine, and nothing that `main` holds runs as root there:

| Account | Runs | Owns |
| --- | --- | --- |
| `sala-screen` | the web server and its proxy | its home, `/var/lib/sala-screen` |
| `sala-screen-build` | the update: fetch, checkout, `uv sync` | `/opt/sala-screen`: the checkout, its environment, their Python and uv's cache |

- Neither has a login shell, sudo or a group but its own. Neither can enter the operator's home (an ACL entry; the units also set
  `ProtectHome=yes`). Both are expired, so ssh takes no key for them; the units and `sudo -u` do not ask. `install` ends any session
  already open for either.
- The settings are root's, and `sala-screen` alone can read them.
- An nft table lets both open connections only to DNS and to port 443 on public addresses, and `sala-screen` also to what `--allow` names.
  So no other local port answers them, and neither answers a call from another machine. No unit of theirs starts without that table.
  A start, restart or reload of `nftables.service` loads it again (a start and a reload inside their own job, by a drop-in that `install`
  places). Each packet they send is checked, so a connection opened while the table was away does not stay.
  If a reload of the limits leaves no table, the limits' unit stops, and the servers with it. They stay stopped until the rules load and
  `systemctl restart sala-screen-web.service sala-screen-proxy.service`, or a release, starts them.
  A manual `nft flush ruleset` by root is not covered: `systemctl reload sala-screen-firewall.service` puts the table back.

Requirements on the second machine: `nft`, `setfacl` (the `acl` package), `git`, `curl`, `uv` and `caddy` in `/usr/local/bin` or
`/usr/bin`, and polkit 0.106 or later (`pkaction --version`; 0.105, as on Ubuntu 22.04, ignores `/etc/polkit-1/rules.d`, and `install`
refuses it). To set it up:

1. If an earlier setup runs under the operator account, stop it now and not before, since from here to the end of step 3 nothing
   answers: `systemctl --user disable --now sala-screen-web.service sala-screen-proxy.service`. Move `~/.config/sala-screen` aside:
   nothing of it is taken over. Until this step every release says that this server is not updated.
2. On the first machine, write the settings to the operator account of the second: `python3 lib/screen-settings.py --from screen.env
   <ssh destination>`.
3. On the second, as the operator, from a clone that only root can change, at a commit whose `web/contrib` you have read:

```sh
sudo env HOME=/root git clone --quiet https://github.com/howardpark-ai/salamander /root/sala-screen-setup
sudo env HOME=/root git -C /root/sala-screen-setup checkout --quiet --detach <reviewed commit>
sudo bash /root/sala-screen-setup/web/contrib/sala-screen-account install --settings ~/.config/sala-screen \
  --allow <sessions' listener address:port> [--allow <board server's private address:port>] \
  [--closed <another server's settings, key or database sign-in on this machine>]...
sudo bash /root/sala-screen-setup/web/contrib/sala-screen-account cert <SALA_SCREEN_NAME>
# the web server's own key, asked of the board server; the owner approves it there, and until then everyone is refused
sudo -u sala-screen env HOME=/var/lib/sala-screen STACKSHOT_URL=<SALA_SIGNIN_CHECK_URL> \
  python3 /opt/sala-screen/checkout/lib/stackshot_key.py enroll --web
```

- The script, the units, the rules and the refused address ranges come from that clone and never from `main` as it moves. The script does
  not run from a copy another account can change. Keep the clone for `cert` and `remove`.
- `--settings` is read as the operator. A link in place of a file, or a name that is not a setting, stops the install with nothing copied.
- `--closed` names a file or folder that must stay closed to both accounts: the install tries each one as each account and stops when one
  opens. The operator's home is always tried. The units close PostgreSQL's, tailscaled's and Docker's sockets by themselves.
- `install` prints every file it places. Run it again to change the settings or the allowed addresses (the list is replaced each time).
  For a change to the units or the rules, move the clone to a commit you have read and run it again: a release never places them. A run
  that fails leaves the rules that were in place.
- `install` also places `sala-screen-cert.timer`, and a root-owned copy of the script in `/usr/local/sbin` for it to run. Each week it
  runs `tailscale cert --min-validity 720h` for `SALA_SCREEN_NAME`, so a certificate with less than 30 days left is renewed, and the proxy
  restarts only when the certificate or its key changed. `cert` does the same by hand.
- A failed renewal fails `sala-screen-cert.service`, and the operator's `~/salamander` posts it to stackshot (`sala job alert`); the next
  good run closes it. Without that checkout there, only the unit and its journal show it.
- An existing setup gets the timer by moving the clone to a commit that has it and running `install` again, with the same `--allow` and
  `--closed`.
- An emergency sign-in link: `sudo -u sala-screen env HOME=/var/lib/sala-screen python3 -I
  /opt/sala-screen/checkout/web/src/sala_web/emergency.py`.

To take it away: `sudo bash /root/sala-screen-setup/web/contrib/sala-screen-account remove`. It deletes both accounts, their homes, the
checkout, the settings, the units, the polkit rule and the ACL entries. An entry it cannot take away (the operator account or its
home is gone) is named as skipped, and the rest is still deleted. It does not start an earlier setup again. For that, put its
`~/.config/sala-screen` back, link its two unit files again (`disable` removed the links) and start them:

```sh
systemctl --user link ~/salamander-screen/web/contrib/sala-screen-web.service ~/salamander-screen/web/contrib/sala-screen-proxy.service
systemctl --user enable --now sala-screen-web.service sala-screen-proxy.service
```

It then draws the screens of the commit it had, and no release moves it.

If a bad commit was on `main`, run `remove` and then the install again: its code may have run as `sala-screen-build`, which owns the
checkout, and a later update does not undo what it left there.

What to see on the second machine once it runs, as the operator:

```sh
ss -ltn | grep 8445                                            # 127.0.0.1 only
curl -s -o /dev/null -w '%{http_code}\n' --resolve screens.example.test:8445:127.0.0.1 https://screens.example.test:8445/overview   # 401
for a in sala-screen sala-screen-build; do
  sudo runuser -u $a -- ls "$HOME"                             # Permission denied
  sudo runuser -u $a -- curl -sS -m 5 http://127.0.0.1:<a port that answers you>/   # could not connect
  sudo -l -U $a                                                # not allowed to run sudo
done
systemctl --no-ask-password restart sala-screen-web.service    # refused
systemctl --no-ask-password start sala-screen-update.service   # works: the one right the operator has
```

That a stranger is refused is checked on the second machine, with the key read from its file and kept out of the command line. It prints
`owner only 403` (`503` while the board server cannot be asked, `401` when the key did not match):

```sh
printf '%s\n' "X-Stackshot-Proxy-Key: $(sudo cat <the key file>)" "<SALA_OWNER_IDENTITY_HEADER>: stranger@example.test" |
  curl -s -w ' %{http_code}\n' -H @- --resolve screens.example.test:8445:127.0.0.1 https://screens.example.test:8445/overview
```

### Releases keep it current

On the first machine, the one that releases, set `SALA_SCREEN_SSH` to the second machine's ssh destination (the operator account
there). From then on `deploy.sh`, after a deploy or a rollback, starts `sala-screen-update.service` there, which the polkit rule lets
that account start and do nothing else with. The unit, as `sala-screen-build`, takes `main` into the checkout and installs the locked
wheels. Root's part is to restart both units, and sala-web counts as started once it answers for its manifest. `./deploy.sh --screen` does
that step alone: the first time, or after a failure.

- Nothing of this runs while the setting is empty, and nothing is touched where the two units are not both enabled.
- A second machine that still runs the units of an earlier setup, under the operator account, is not updated, and each release's summary
  says so until it is moved (*The screen server's account*).
- A failure is written in the release's summary line (`screen server: NOT updated (…)`). It does not fail or roll back the release, and
  the next deploy tries again. Until then the second machine draws the screens of the older commit.
- It takes `main`, never a named commit: after a rollback, or when `main` has moved on, the summary says `updated to main (…)`.
- `deploy.sh --web` restarts the first machine only.

## Check it

From a machine that is not this one, or at least not through a saved login:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://sala.example.com/            # 401 (Access: a redirect to its login page)
curl -s -o /dev/null -w '%{http_code}\n' https://sala.example.com/tty/         # 401, the same
curl -s -o /dev/null -w '%{http_code}\n' -u alice https://sala.example.com/    # asks for the password; 200
ss -ltnp                                                                       # no listener belongs to sala-web or ttyd
```

Then open the site in a browser, sign in, open a session's Terminal tab and press Ctrl+` for the Shell drawer: both load `/tty/`
from the same host, which is what `SALA_WEB_TERMINAL_URL` (default `/tty/?arg=`) points to, so a proxy that serves ttyd from another host
or path needs that variable set to match (`web/README.md`, *Settings*).

## Things to know

- The Shell drawer is a plain login shell in its own tmux session, which the web UI creates when it starts (if a tmux server is already running), when the drawer is opened and when the full-size page opens it. Terminal tab
  and drawer attach to the tmux server of your user (the default one); a private tmux server named with `SALA_WEB_TMUX_SOCKET` is read by
  `sala-web-ttyd-attach` too, if the unit gets the same `Environment=` line.
- ttyd serves one shell per open tab, as your user, with your whole home reachable. Treat the login as the key to the machine.
- The web UI reads sala's files under your home and `~/.claude`; it needs no other access, and runs as your user, not as root.

## A machine's tag, and what its rows say

The page tags another machine's sessions with the `name` of its entry in `SALA_PEERS_FILE`. An optional `"label"` in
that entry (lowercase letters, digits, dashes) is shown instead; `name` stays the machine's address in links and
settings. A row shows the role, model, effort, lane and board that machine reports; both machines need the version
that sends them.

The session list puts a VM's row where this machine's own row would stand: in its project's group, with its unread
count. A row whose machine reports no project stays in a group of its own under the machine's tag. The count and the
read marker are the VM's: its list read by a machine that shows its chats (`SALA_PEER_CHAT`, never the read-only key)
keeps the marker of a session seen for the first time, so a later reply counts before the session was ever opened.
With `SALA_PEER_SEND` off on the machine that serves the page, a VM's row shows no count: marking it read is a write.
The chat session's link cards (a `/mockup/<n>` page, a claude.ai artifact) are not taken from the VM: the machine that
serves the page makes them from the reply's words and its own address.

## A session moved into a VM

A moved session leaves a sleeping copy on the front machine. For that copy to give way to the VM's row, do both on the
front machine: list the name with `contrib/member/never-start.sh add NAME`, and release it to that one VM by adding
`"released": ["NAME"]` to the VM's own entry in `SALA_PEERS_FILE`. The file is read at each request. A name that two
VMs list is released to neither, and a session awake on the front machine is never replaced. A sleeping copy also
gives way to an awake session of the same name there, when its conversation is new since the move. Without a release,
a copy whose move mark (below) names a linked VM still gives way to that VM's row of the same conversation, and its
old address opens that row. To make the front copy count again, run `contrib/member/never-start.sh remove NAME`.

A sleeping copy whose move mark (`<sleeping dir>.moving/<conversation id>`, the VM's name; `sleep --for-move` writes
it) names a VM that `SALA_PEERS_FILE` does not list reads "in its own VM" instead of "sleeping", from that record
alone.
