"""Which side of sala-web answers each route: the screens, or the sessions.

SCREEN needs no tmux, no transcript, no sala state and no board token, so a server that only draws the screens can answer it. SESSION is everything else, and the
side of a path nobody declared. split.py makes the front proxy's routes from this; tests/test_sides.py fails until a new route is declared,
as access.py's test does.
A SCREEN route still reads sala-web's own settings and files (the sign-in records, the saved prefs) on the machine that serves it.
"""

from __future__ import annotations

SCREEN = "screen"
SESSION = "session"

# by the route's path as app.routes writes it, like access.LEVELS
SIDES: dict[str, str] = {
    **dict.fromkeys((
        # The pages. Page titles (pagetitle.py) read the address, the saved language and Advanced switch, the lane names held and, when it is
        # there, sala's session registry (the chat session's name). The served page reads the registry too (that name, its picture, the Help chip).
        # All of it may be missing: the page then goes without.
        "/", "/agents", "/overview", "/machines", "/usage", "/lane/{id}", "/jobs/{name}", "/jobs/{name}/on/{machine}", "/new", "/side", "/harness", "/board",
        "/jobs", "/search", "/find", "/list", "/schedules", "/sessions", "/chat", "/old", "/old/{rest:path}", "/v3", "/v3/{rest:path}",
        "/mockup", "/mockup/{n:path}",
        "/manifest.webmanifest", "/sw.js", "/static",
        # The versions an open page compares with what it loaded: only the server that drew it can say.
        "/api/page-version",
        # App sign-in. /app-signin/link redeems a code `sala sign-in-link` writes on its own machine, so the link must be made where this side runs.
        "/app-signin/start", "/app-signin/pickup", "/app-signin/nonce", "/app-signin/google", "/app-signin/verify", "/app-signin/signout",
        "/app-signin/link", "/oauth2/callback",
        # The app link's two public GETs (appsignin.py): the page a browser shows when the link did not open the app,
        # and Android's assetlinks check.
        "/app-signin/done", "/.well-known/assetlinks.json",
    ), SCREEN),
    **dict.fromkeys((
        # Reads sala's session registry (chat name, pictures), runs `sala --version`, and names this machine and its Shell session.
        "/api/config",
        # Answers with the display name in sala-web's prefs, which PUT /api/account/name writes on the sessions' side.
        "/api/account",
        # With Advanced off it reads the session registry to pick its redirect: with no registry every session's address lands on the chat.
        "/s/{name:path}",
        # The terminal and what the proxy asks before it hands over ttyd.
        "/terminal", "/shell", "/api/tty-auth",
        # Read sala's operation logs, and the app package published under sala's state folder.
        "/op", "/op/{id:path}", "/app-update/latest", "/app-update/apk",
        # Read the board with its token and address files (and the boards file), which a screen server does not hold: its key only asks
        # who may sign in. The item also takes the saved language, which is written on this side.
        "/api/v3/item/{key:path}", "/api/v3/canvas/{n}",
        # A board write and the color combos go with sala's pass; the board item list is asked per live session.
        "/api/v3/item/{key}/answer", "/api/colors/combos", "/api/colors/combos/delete", "/api/board-items",
        "/api/account/name", "/api/prefs",
        "/api/chat", "/api/chat/open", "/api/chat/ready", "/api/chat/rendered", "/api/chat/replies", "/api/chat/session", "/api/chat/thread",
        "/api/avatar/{name}", "/api/sessions", "/api/resolve/{ref:path}", "/api/overview", "/api/lane-names", "/api/quota", "/api/credit",
        "/api/spend", "/api/bedrock-key", "/api/schedules", "/api/schedules/{job}/runs", "/api/machines", "/api/harness", "/api/usage",
        "/api/usage/digest", "/api/usage/replies", "/api/jobs", "/api/jobs/{job}/runs", "/api/jobs/{job}/switch", "/api/jobs/{job}/run",
        "/api/search", "/api/lanes/{lane}",
        "/api/peers", "/api/peers/{key}/transcript", "/api/peers/{key}/send",
        "/api/s/{pid:int}/transcript", "/api/sleeping/{name}/transcript", "/api/s/{pid:int}/stream", "/api/stream",
        "/api/s/{pid:int}/send", "/api/s/{pid:int}/stop", "/api/s/{pid:int}/send-now", "/api/s/{pid:int}/dialog",
        "/api/s/{pid:int}/logincard", "/api/s/{pid:int}/logincard/open", "/api/s/{pid:int}/logincard/code", "/api/s/{pid:int}/logincard/rearm",
        "/api/s/{pid:int}/usagecard", "/api/s/{pid:int}/tty",
        # Another machine's terminal: ttyd's page read from this machine's ttyd, and the relay to that machine.
        "/api/vmtty/{host}/{pid:int}/{sid}/", "/api/vmtty/{host}/{pid:int}/{sid}/token",
        "/api/vmtty/{host}/{pid:int}/{sid}/ws",
        "/api/outbox/{name}", "/api/outbox/{name}/{mid}/cancel", "/api/outbox/{name}/{mid}/edit",
        "/api/moved-unsent",   # what that outbox still holds for the sessions that moved to a VM
        "/api/image/{sid}/{uuid}/{i:int}/{j}", "/api/file-image/{sid}/{uuid}/{i:int}/{k:int}", "/api/md-image/{sid}/{uuid}/{i:int}/{n:int}",
        "/api/upload", "/api/upload/chunked", "/api/upload/chunked/{folder}", "/api/upload/{folder}/{name}", "/api/upload-image/{name}",
        "/api/profile", "/api/profile/picture", "/api/profile/picture/back", "/api/profile/name",
        "/api/call-record", "/api/app-error",
        "/api/shell/open", "/api/shell/keys", "/api/shell/keylog",
        "/api/push", "/api/push/gone", "/api/push/key", "/api/push/subscribe", "/api/push/unsubscribe", "/api/push/presence",
        "/api/read",
        "/api/spawn", "/api/spawn/options", "/api/spawn/suggest", "/api/spawn/status", "/api/spawn/item", "/api/spawn/projects",
        "/api/spawn/project", "/api/spawn/project/job", "/api/spawn/project-list", "/api/spawn/project-agent", "/api/wake",
        "/api/debug/{kind}",
    ), SESSION),
}


# Other machines' sessions (peers.py). With SALA_PEERS_FILE set on the machine that draws the screens, these are the
# screens': it holds the
# peers' keys and collects, so moving the collecting there is a setting and a new proxy configuration (split.py), not a
# change here
PEER_SEND = "/api/peers/{key}/send"   # the one of them that takes a POST
PEERS = ("/api/peers", "/api/peers/{key}/transcript", PEER_SEND)


def placed(peers_here: bool) -> dict[str, str]:
    return {**SIDES, **dict.fromkeys(PEERS, SCREEN)} if peers_here else SIDES


def side_of(path: str) -> str:
    """The side that answers the route written `path`; one nobody declared is the sessions'."""
    return SIDES.get(path, SESSION)
