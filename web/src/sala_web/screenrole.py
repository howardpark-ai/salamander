"""The screen role (SALA_WEB_ROLE=screen): this process draws the screens and answers nothing of the sessions'.

It runs no background loop and touches no tmux (app.py's lifespan), and ScreenOnly refuses every call that split.screen_serves does not
place here, the terminal and any websocket included, before a handler runs. The placement is the one the front proxy is made from
(sides.py through split.py), so a call the proxy would pass to the sessions' machine is refused if it arrives here anyway.
The one exception is the GET of split.OWNER_ASK: the proxy asks it on this machine's socket before it passes a terminal address on. A browser's
call of that path still goes to the sessions' machine.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

from . import split
from .apphelpers import _err

REFUSAL = "not served here: this server draws the screens, the sessions are answered by another"
WS_POLICY_CLOSE = 1008


class ScreenOnly:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind == "websocket":   # no screen route has one; closing before accepting refuses the handshake
            await receive()
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        if kind == "http" and not self.serves(scope["method"], scope["path"].removeprefix(scope.get("root_path", ""))):
            await _err(404, REFUSAL)(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def serves(method: str, path: str) -> bool:
        return (method, path) == ("GET", split.OWNER_ASK) or split.screen_serves(method, path, split.placed())
