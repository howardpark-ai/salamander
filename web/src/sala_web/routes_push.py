"""The notification routes (notify.py, webpush.py; static/v3-push.js is their one caller, in a browser and in the Android app). All are
the owner's.

  GET  /api/push                {"active": bool}: whether any browser or app has notifications on
  GET  /api/push/key            {"publicKey": str}: the VAPID public key, made on the first call
  POST /api/push/subscribe      {"subscription": PushSubscription.toJSON(), "lang": "en" | "ko", "app": true from the Android app}
                                -> {"ok": true, "saved": bool}; false: a phone browser's, not saved because the app has notifications
                                (webpush.py)
  POST /api/push/unsubscribe    {"endpoint": str}
  POST /api/push/presence       {"page": str, "visible": bool}; a visible beat also touches the file `viewed` beside the app's
                                socket, which deploy.sh reads before it restarts the app (no route gives it out)
  GET  /api/push/gone           {"gone": [str]}: the tags of the notices withdrawn lately (pushwithdraw.py)

  GET  /api/push/events         {"events": [...]}: that a reply came, in which session and when, for another machine's
                                notifier (vmpush.py). Served to the events key alone (peer_guard.py)

A subscribe with "withdraw": true beside "app" is an app that takes withdrawals.

A saved subscription also holds the identity of the request that saved it (owner.Owner.email_of, never a field of the body), when the request has one. Only while the
board server decides who may use this server (signin_gate.py) does that matter for sending: nothing is sent to one whose identity is not admitted then, or that holds
none.
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import vmpush as VP
from . import webpush as WP
from .owner import proxy_key_matches
from .apphelpers import _err, log
from .config import board_origins
from .activity import mark_typed
from .notify import mark_viewed
from .peer_guard import is_events

NO_STORE = {"Cache-Control": "no-store"}


def routes(notifier, owned, read_json_post, owners=None) -> list[Route]:
    store, presence = notifier.store, notifier.presence
    reader = VP.Reader(notifier.settings, notifier.now, notifier.opened_upto)

    async def body_of(request: Request) -> dict | Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        return body if isinstance(body, dict) else _err(400, "body must be a JSON object")

    async def state(request: Request) -> Response:
        return JSONResponse({"active": bool(await run_in_threadpool(store.subscriptions))}, headers=NO_STORE)

    async def key(request: Request) -> Response:
        try:
            public = await run_in_threadpool(store.public_key)
        except (OSError, ValueError):
            return _err(500, "the push key cannot be read or saved")
        return JSONResponse({"publicKey": public}, headers=NO_STORE)

    async def subscribe(request: Request) -> Response:
        body = await body_of(request)
        if isinstance(body, Response):
            return body
        device = WP.device_of(body.get("app"), request.headers.get("user-agent", ""))
        sub = WP.parse_subscription(body.get("subscription"), body.get("lang"), device, body.get("withdraw"))
        if sub is None:
            return _err(400, "not a push subscription")
        origin, boards = request.headers.get("origin", "").lower(), board_origins().split()
        # behind the board's proxy (its key) the Origin is this server's own name, not the page's, and the page is on the board's address
        if origin and boards and origin not in boards and not proxy_key_matches(request.headers):
            sub["framed"] = False      # this page is on another origin than the board's, so it cannot show a board page in its frame (notify.render)
        if owners is not None:      # whose it is: kept with the gate off too, so that turning it on (signin_gate.py) pauses no notice
            who = await run_in_threadpool(owners.email_of, request)
            if who:
                sub["who"] = who
        try:
            saved = await run_in_threadpool(store.add, sub)
        except OSError:
            return _err(500, "could not save the subscription")
        return JSONResponse({"ok": True, "saved": saved})

    async def unsubscribe(request: Request) -> Response:
        body = await body_of(request)
        if isinstance(body, Response):
            return body
        if not isinstance(body.get("endpoint"), str):
            return _err(400, "endpoint is missing")
        try:
            removed = await run_in_threadpool(store.remove, body["endpoint"])
        except OSError:
            return _err(500, "could not remove the subscription")
        if removed:
            log.info("push: unregistered")
        return JSONResponse({"ok": True})

    async def beat(request: Request) -> Response:
        body = await body_of(request)
        if isinstance(body, Response):
            return body
        page = body.get("page")
        if not isinstance(page, str) or not 0 < len(page) <= 64 or not isinstance(body.get("visible"), bool):
            return _err(400, "page and visible are needed")
        presence.beat(page, body["visible"])
        if body["visible"]:
            mark_viewed(notifier.settings)
        if body.get("input") is True:   # a tap or a key on the page is recorded (activity.py)
            mark_typed(notifier.settings)
        return JSONResponse({"ok": True})

    async def gone(request: Request) -> Response:
        return JSONResponse({"gone": await run_in_threadpool(notifier.gone)}, headers=NO_STORE)

    async def events(request: Request) -> Response:
        if not is_events(request.scope):
            return Response(status_code=404)     # without the events key there is no such route
        mode = request.query_params.get("replies", "chat")
        if mode not in VP.MODES:
            return _err(400, "replies is chat, mine, all or off")
        return JSONResponse({"events": await run_in_threadpool(reader.events, mode)}, headers=NO_STORE)

    return [
        Route(VP.ROUTE, events),
        Route("/api/push", owned(state)),
        Route("/api/push/gone", owned(gone)),
        Route("/api/push/key", owned(key)),
        Route("/api/push/subscribe", owned(subscribe), methods=["POST"]),
        Route("/api/push/unsubscribe", owned(unsubscribe), methods=["POST"]),
        Route("/api/push/presence", owned(beat), methods=["POST"]),
    ]
