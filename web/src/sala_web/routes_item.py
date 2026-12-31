"""The board-item and color-combination routes, moved out of app.py's create_app: GET /api/board-items, GET /api/v3/item/{key:path},
GET /api/v3/canvas/{n}, and the saved color combinations (GET and POST /api/colors/combos, POST /api/colors/combos/delete).

`routes(st, _live_and_sleeping, read_json_post, owned, verified_address)` takes the shared state as `st`, the owner's gate and address rule, and two
helpers of create_app that other groups use too, so they stay there: the live-then-sleeping session list, and the JSON POST reader with its origin, type and size guards. The route order in create_app is
unchanged: app.py splats this list where the six Route lines were.
"""

from __future__ import annotations

import json

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import colors as CLR
from . import tapanswer as TAP
from .apphelpers import _err, ui_lang


def routes(st, _live_and_sleeping, read_json_post, owned, verified_address) -> list[Route]:
    async def get_board_items(request: Request) -> Response:
        # the live sessions' names are the keys the board knows them by (the pane name, as the sidebar lists them)
        live = await run_in_threadpool(_live_and_sleeping)   # a sleeping session still has its items
        lang = await run_in_threadpool(ui_lang, st.prefs_path)
        wait = request.query_params.get("wait") == "1"       # the page's second ask: held while the board is being read
        return JSONResponse(
            await st.board.get([s.name for s in live], lang, wait), headers={"Cache-Control": "no-store"}
        )

    # One board item for the v3 item panel (itempanel.py); nothing in either page calls it yet. GET only (the router answers 405 to
    # the rest); the key is checked before it reaches a URL, so a bad one costs no request to the board.
    async def get_v3_item(request: Request) -> Response:
        lang = await run_in_threadpool(ui_lang, st.prefs_path)
        status, body = await run_in_threadpool(st.item_reader.read, request.path_params["key"], request.query_params.get("ref"), request.query_params.get("home") == "1", lang, request.query_params.get("fresh") == "1")
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
    # A tap on a decision card in the chat (tapanswer.py), the owner's, behind SALA_CHAT_TAP_ANSWER (default off: 404, as if the route were not there)
    async def post_v3_item_answer(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        who = await run_in_threadpool(verified_address, request)
        url_path = st.item_reader.url_path
        status, out = await run_in_threadpool(TAP.answer, request.path_params["key"], body, url_path, who)
        return JSONResponse(out, status_code=status, headers={"Cache-Control": "no-store"})

    async def tap_answer(request: Request) -> Response:
        return await owned(post_v3_item_answer)(request) if TAP.enabled() else _err(404, "not found")
    # One canvas for the item sheet's inline view (previewpanel.py), read from the board of the item named by ?ref= (the home board with none).
    async def get_v3_canvas(request: Request) -> Response:
        status, body = await run_in_threadpool(st.canvas_reader.read, request.path_params["n"], request.query_params.get("ref"), request.query_params.get("home") == "1")
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
    # The color tool's saved combinations (colors.py; the panel is the pinned static/colortool.js): proxied to stackshot's one list with sala's
    # pass (or this machine's token) and the label sala-web, which this server sets (the browser sends a name and the 14 colors, or an id); not
    # cached; every answer is the list or {"error", "field"}
    def colors_reply(status: int, body: dict) -> Response:
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    async def colors_body(request: Request) -> object:
        body = await read_json_post(request)
        if isinstance(body, Response):      # the origin, type, size and JSON guards answer as {"ok", "error"}: this page's shape is {"error", "field"}
            try:
                msg = json.loads(body.body).get("error") or "bad request"
            except ValueError:
                msg = "bad request"
            return colors_reply(body.status_code, {"error": msg, "field": None})
        return body

    async def get_colors_combos(request: Request) -> Response:
        return colors_reply(*CLR.answer(await run_in_threadpool(st.color_calls.list)))

    async def post_colors_combos(request: Request) -> Response:
        body = await colors_body(request)
        if isinstance(body, Response):
            return body
        req = CLR.validate_save(body)
        if isinstance(req, tuple):
            return colors_reply(*req)
        return colors_reply(*CLR.answer(await run_in_threadpool(st.color_calls.save, req)))

    async def post_colors_combos_delete(request: Request) -> Response:
        body = await colors_body(request)
        if isinstance(body, Response):
            return body
        req = CLR.validate_delete(body)
        if isinstance(req, tuple):
            return colors_reply(*req)
        return colors_reply(*CLR.answer(await run_in_threadpool(st.color_calls.delete, req)))

    return [
        Route("/api/board-items", get_board_items),
        Route("/api/v3/item/{key}/answer", tap_answer, methods=["POST"]),
        Route("/api/v3/item/{key:path}", get_v3_item, methods=["GET"]),
        Route("/api/v3/canvas/{n}", get_v3_canvas, methods=["GET"]),
        Route("/api/colors/combos", get_colors_combos),
        Route("/api/colors/combos", post_colors_combos, methods=["POST"]),
        Route("/api/colors/combos/delete", post_colors_combos_delete, methods=["POST"]),
    ]
