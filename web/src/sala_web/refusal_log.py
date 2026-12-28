"""One line per refused sign-in check: the reason, the route and the time, nothing else (docs/spec/sign-in-check.md, *The log*).

The route is the one declared in access.LEVELS, never the path as sent, which can name a session or a person. No query string, header, cookie or address is read."""

from __future__ import annotations

import logging
from functools import lru_cache

from starlette.routing import compile_path

from . import tz as TZ

NO_IDENTITY = "no_identity"
NOT_OWNER = "not_owner"
NOT_ADMIN = "not_admin"

log = logging.getLogger("sala_web.refusals")


@lru_cache(maxsize=1)
def _patterns() -> tuple:
    from .access import LEVELS   # access.py writes these lines too
    return tuple((compile_path(route)[0], route) for route in LEVELS)


def route_of(path: str) -> str:
    """The declared route `path` belongs to, else "other"."""
    if path.startswith("/static/"):
        return "/static"
    return next((route for pattern, route in _patterns() if pattern.match(path)), "other")


def refused(reason: str, route: str) -> None:
    log.info("sign-in refused: reason=%s route=%s time=%s", reason, route, TZ.now().strftime("%Y-%m-%d %H:%M:%S %Z"))
