## The owner's accounts: Advanced is an admin feature

The **Advanced** switch in the sidebar foot and what it brings (the **Fleet tools** group: Schedules, Machines, Usage analysis and Session list, and the fleet
pieces of the page) are for the owner's accounts. Any other signed-in account (a trial user, an invited person) gets a page with no switch and no Fleet tools,
and the server refuses the routes behind them, so hiding is not the only thing keeping them out.

**Who is the owner.** `SALA_OWNER_EMAILS` (the environment, else sala's config file; addresses split by commas, spaces or new lines, any case; read on each
request, so no restart). **With no list set, every request is the owner's**: that is the single-user install, and it cannot lock the owner out of his own
machine. Set the list as soon as a second account can sign in. With a list set, a request is the owner's only when its identity is on it; a request with no
identity is not. No address is in the repository.

**The identity of a request**, the first that answers: the app's own session cookie (`__Host-sala_app`, *The app's Google sign-in*: signature, expiry and the
allow list are checked); the identity header the gate forwards, **only when `SALA_OWNER_IDENTITY_HEADER` names it** (for example `X-Auth-Request-Email`; off by
default, because a gate that does not overwrite that header on every request would let any client write it, and the example gate in `docs/web-proxy.md` does not
set it); the gate's own cookie, asked of the sign-in proxy the way the account row is (*The account in the menu*, `SALA_ACCOUNT_SOURCE`). With only the gate's
cookie (the example gate) set `SALA_ACCOUNT_SOURCE` too, or no request has an identity and nobody is the owner once a list is set.

**What a non-owner gets.** `403` with the body `owner only` from `GET /api/schedules`, `/api/machines`, `/api/usage`, `/api/usage/digest`, `/api/usage/replies`, `/api/harness`, `/api/lanes/<id>`, `/api/shell/open`, `/api/shell/keys`, `/api/shell/keylog`, and
from every view of the old page under `/old/` (the full session list, with its Show all sessions, Show sleeping and Unread toggles, is `/old/overview`). A `PUT /api/prefs` that
carries `v3Advanced` is `403` too (the other settings still save), and `GET /api/prefs` reads `v3Advanced` as `false` whatever the file holds. The page is served with
`<html data-owner="0">`, and then the sidebar builds no Advanced switch and no Fleet tools. The routes the daily page uses (`/api/sessions`, the chat, the
composer) are not gated.

**Fleet tools has a fourth row, Session list**, a link to `/old/overview`: the page that lists every session with the old toggles. (The v3 page has no
list of all sessions of its own; its Overview and rail show the same sessions without those toggles.)
