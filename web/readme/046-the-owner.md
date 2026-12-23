## The owner's accounts: Advanced is an admin feature

The **Advanced** switch in the sidebar foot and what it brings (the Machines row of the Sessions group, and the fleet
pieces of the page) are for the owner's accounts. Any other signed-in account (a trial user, an invited person) gets a page with no switch and none of those rows,
and the server refuses the routes behind them, so hiding is not the only thing keeping them out.

**The Usage analysis is the one fleet piece the owner keeps with Advanced off.** The Overview's tab bar then holds the Usage analysis tab alone (Reload at its
right end), its panel is drawn under the lane cards and the Overview opens on it, and `/usage` opens it too. The Agents table, the Machines tab
and panel, the Machines row and the other fleet views stay Advanced's. The Jobs page and its row are the owner's, with Advanced off or on. It reads `GET /api/usage` as it did, so for an account that is not the owner (the
route answers `403`) the bar, the panel and `/usage` stay absent: the gate row says `when: "owner"` (`static/v3-advanced.js`), shown with Advanced on or for the owner's page.

**Who is the owner.** `SALA_OWNER_EMAILS` (the environment, else sala's config file; addresses split by commas, spaces or new lines, any case; read on each
request, so no restart). **With no list set, every request is the owner's**: that is the single-user install, and it cannot lock the owner out of his own
machine. Set the list as soon as a second account can sign in. With a list set, a request is the owner's only when its identity is on it; a request with no
identity is not. No address is in the repository.

**The identity of a request**, the first that answers: the app's own session cookie (`__Host-sala_app`, *The app's Google sign-in*: signature, expiry and the
allow list are checked); the identity header the gate forwards, **only when `SALA_OWNER_IDENTITY_HEADER` names it** (for example `X-Auth-Request-Email`; off by
default, because a gate that does not overwrite that header on every request would let any client write it, and the example gate in `docs/web-proxy.md` does not
set it); the gate's own cookie, asked of the sign-in proxy the way the account row is (*The account in the menu*, `SALA_ACCOUNT_SOURCE`). With only the gate's
cookie (the example gate) set `SALA_ACCOUNT_SOURCE` too, or no request has an identity and nobody is the owner once a list is set.

**A trusted proxy's key.** `SALA_TRUSTED_PROXY_KEY_FILE` (a file holding a shared secret, re-read when its mtime changes) and `SALA_TRUSTED_PROXY_KEY_HEADER`
(default `X-Stackshot-Proxy-Key`) let a proxy on another box send the identity header safely. With the file set, the identity header counts only on a request
whose key header matches; a request with a wrong or missing key has it ignored and is not the owner, even with no list set; a request with neither header
is judged as before; an empty or unreadable file passes no request. Unset, nothing changes. See `docs/web-proxy.md`.

**What a non-owner gets.** `403` with the body `owner only` from `GET /api/schedules`, `GET /api/jobs`, `POST /api/jobs/<job>/switch`, `POST /api/jobs/<job>/run`, `/api/machines`, `/api/usage`, `/api/usage/digest`, `/api/usage/replies`, `/api/harness`, `/api/lanes/<id>`, `/api/shell/open`, `/api/shell/keys`, `/api/shell/keylog`, `/api/call-record` (a phone app's upload of a voice call's record), `/api/debug/<kind>` (the opt-in timing recorder's post and the maintainer's read), the full-size terminal page `/terminal`, every `/api/spawn` route (the New session form and Quick session's: options, suggested name, the spawn, its state, the project list and its writes; the one exception is `GET /api/spawn/status?op=<id>` for a wake operation, below).
A `PUT /api/prefs` that
carries `v3Advanced` is `403` too (the other settings still save), and `GET /api/prefs` reads `v3Advanced` as `false` whatever the file holds. The page is served with
`<html data-owner="0">`, and then the sidebar builds no Advanced switch and no Jobs or Machines rows. The routes the daily page uses (the chat, the
composer, the session list) are not gated, and neither is `POST /api/wake`: the Wake button of a sleeping session and a message sent to one are the daily session view's. So that a non-owner still sees a wake fail, `GET /api/spawn/status?op=<id>` answers any account for a wake operation, with `op`, `state` and `result` and no other field (no arguments, no unit, no queue); for any other operation, an unknown or malformed id, or no id it answers `403 owner only` to a non-owner. The owner's answer is the full record.

**New session** has no row: `/new`, the page that starts a session through sala's queue (`sala op spawn`), is opened by its address,
and its Quick session switch (`/side`) is on that page. Every session is on the Overview's Agents tab (*Group by*: Status, Lane, Role or Project).
There a working session's row has a green dot with a pulsing ring (a still ring with `prefers-reduced-motion`); an idle one's is a plain green dot; a sleeper's is a hollow ring.
The `?` in the Group by bar opens a key to every dot (working, idle, waiting for input, a shell command still running, sleeping, unknown); a press opens and closes it, and a press elsewhere or Escape closes it.
`/new` and `/side` are views the Advanced gate holds (`static/v3-advanced.js`): with Advanced off, and so for every account that is not the owner, they
are replaced in place by the chat's or the Overview's address. The sidebar's Chat and Overview entries are not
gated.
