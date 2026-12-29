## The owner's accounts: with a list set, sala-web is the owner's alone

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_owner.py`, `test_access.py`, `test_owner_proxy_key.py`

With `SALA_OWNER_EMAILS` set, every page, route, stream and the terminal answer only the owner's accounts; any other account gets `403`. The
**Advanced** switch in the sidebar foot and what it brings (the Machines row of the Sessions group, and the fleet pieces of the page) are the
owner's too.

**The Machines and Usage analysis pages are an admin's** (next paragraph); what follows about their tabs, rows and addresses is for an owner who is one.

**The admin pages.** `/machines`, `/usage`, `GET /api/machines` and `GET /api/usage` (with `/api/usage/digest` and `/api/usage/replies`) ask the owner's
rule first and then the person's role. Where a board server is named (`SALA_SIGNIN_CHECK_URL`, [the sign-in check](sign-in-check.md)), only its yes with the reason `admin` for the
request's identity passes: a yes with any other reason gets `403`, and the served page has no Machines, Usage or Runners entry (`<html data-admin="0">`).
An account it answers no, a request it gives no answer for and a request with no identity are refused before this, as on every page ([the sign-in check](sign-in-check.md)). The role
is not read from an address list. With no board server named there are no roles, and the owner's rule is all. An emergency session is an admin's. The
Runners page is the board's own: the board refuses it and its data to anyone but its admin. The refusal of a yes that is not an admin's is one log line,
`sign-in refused: reason=not_admin route=/api/usage time=<when>` ([the log](sign-in-check.md)).

**The lane cards and API spend are an admin's too.** `/lane/<id>`, `GET /api/quota`, `/api/credit`, `/api/spend`, `/api/bedrock-key` and `/api/lanes/<id>` ask the same two rules, the page's stream brings no one else their answers, and the Overview of an account that is not an admin has no lane cards: nothing of them is asked or drawn.

**The Usage analysis is the one fleet piece the owner keeps with Advanced off.** The Overview's tab bar then holds the Usage analysis tab alone (Reload at its
right end), its panel is drawn under the lane cards and the Overview opens on it, and `/usage` opens it too. The Agents table, the Machines tab
and panel, the Machines row and the other fleet views stay Advanced's. The Jobs page and its row are the owner's, with Advanced off or on. It reads `GET /api/usage`, and the gate row says `when: "owner"`
(`static/v3-advanced.js`), shown with Advanced on or for the owner's page.

**Where `SALA_SIGNIN_CHECK_URL` names a board server ([the sign-in check](sign-in-check.md)), the board server's answer decides instead and this list is not read** for who gets in: an account
it allows is the owner, any other is refused. The rest of this page is for an install with no board server named.

**Who is the owner.** `SALA_OWNER_EMAILS` (the environment, else sala's config file; addresses split by commas, spaces or new lines, any case; read on each
request, so no restart). **With no list set, every request is the owner's**: that is the single-user install, and it cannot lock the owner out of his own
machine. Set the list as soon as a second account can sign in. With a list set, a request is the owner's only when its identity is on it; a request with no
identity is not. No address is in the repository.

**The identity of a request**, the first that answers: the app's own session cookie (`__Host-sala_app`, *The app's Google sign-in*: signature, expiry and the
allow list are checked, the list only with no board server named); the identity header the gate forwards, **only when `SALA_OWNER_IDENTITY_HEADER` names it** (for example `X-Auth-Request-Email`; off by
default, because a gate that does not overwrite that header on every request would let any client write it, and the example gate in `docs/web-proxy.md` does not
set it); the gate's own cookie, asked of the sign-in proxy the way the account row is (*The account in the menu*, `SALA_ACCOUNT_SOURCE`). With only the gate's
cookie (the example gate) set `SALA_ACCOUNT_SOURCE` too, or no request has an identity and nobody is the owner once a list is set.

**A trusted proxy's key.** `SALA_TRUSTED_PROXY_KEY_FILE` (a file holding a shared secret, re-read when its mtime changes) and `SALA_TRUSTED_PROXY_KEY_HEADER`
(default `X-Stackshot-Proxy-Key`) let a proxy on another box send the identity header safely. With the file set, the identity header counts only on a request
whose key header matches; a request with a wrong or missing key has it ignored and is not the owner, even with no list set; a request with neither header
is judged as before; an empty or unreadable file passes no request. Unset, nothing changes. See `docs/web-proxy.md`.

**What a non-owner gets.** `403` with the body `owner only` from every route (a websocket is refused), except the sign-in's own doors
(`/app-signin/*` and `GET /api/account`, so an account can still sign out or switch), the app's public files (`/manifest.webmanifest`, `/sw.js`,
`/static/`) and, on the app door and the key door with the proxy key, `/app-update/*`. One table decides it, `web/src/sala_web/access.py`: a new route is declared there, and is the
owner's until it is. The terminal is ttyd behind the proxy, which asks `GET /api/tty-auth` before it lets `/tty/` through (`docs/web-proxy.md`,
*Only the owner*). With no list set nothing is refused.

**New session** has no row: `/new`, the page that starts a session through sala's queue (`sala op spawn`), is opened by its address,
and its Quick session switch (`/side`) is on that page. Every session is on the Overview's Agents tab (*Group by*: Status, Lane, Role or Project).
There a working session's row has a green dot with a pulsing ring (a still ring with `prefers-reduced-motion`); an idle one's is a plain green dot; a sleeper's is a hollow ring.
The `?` in the Group by bar opens a key to every dot (working, idle, waiting for input, a shell command still running, sleeping, unknown); a press opens and closes it, and a press elsewhere or Escape closes it.
`/new` and `/side` are views the Advanced gate holds (`static/v3-advanced.js`): with Advanced off they
are replaced in place by the chat's or the Overview's address. The sidebar's Chat and Overview entries are not
behind that gate.
