"""The boards the page of the Android app is told of, for static/applinks.js, which points its board links at the board that serves the page (web/readme/250-hosts.md)."""

from __future__ import annotations

import html
import json

from . import clientkind
from . import itemref as IR


def boards_attr(user_agent: str, home_name: str, home_web: str) -> str:
    """` data-boards="…"` for <html>: the home board's name and every board's [name, web address], the home board first; "" for any client but the app."""
    if not clientkind.is_app(user_agent):
        return ""
    rows = [(home_name, home_web)] + [(b.name, b.web) for b in IR.other_boards().values()]
    boards = [[name, web] for name, web in rows if name and web.startswith(("http://", "https://"))]
    return f' data-boards="{html.escape(json.dumps({"home": home_name, "boards": boards}))}"'
