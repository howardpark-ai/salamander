"""Which door a request came in by (docs/web-proxy.md, *The app door*).

A reverse proxy in front of sala-web may serve an address meant for the Android app alone. It sets the request header `X-Sala-Door: app` on a
request that came in through that address, and deletes any `X-Sala-Door` a client sent on every other door, so the header means what it says only
when the proxy does that. With no such proxy nothing sends the header and every request is the normal door.

`is_app_door` is the one question asked of it: true only when the header's value is exactly `app` (the name is case-insensitive, the value is
not: `App`, `APP`, `app,x`, ` app` and an empty value are all the normal door).

`is_key_door` is the same question for the value `key`: the address a relay on another box uses, which key_door_guard.py answers only with the
proxy key. The proxy sets `X-Sala-Door: key` there (overriding any client value) and deletes the header on every other address. A request on
it was made by the relay's server, so the right-most X-Forwarded-For entry is that server; `left_of_hops` is the client the relay forwarded.
"""

from __future__ import annotations

from .config import sala_setting

HEADER = "x-sala-door"
APP = "app"
KEY = "key"
HOPS_ENV = "SALA_KEY_DOOR_HOPS"
HOPS_MAX = 8


def trusted_hops() -> int:
    """How many right-most X-Forwarded-For entries a key-door request carries from trusted hops (SALA_KEY_DOOR_HOPS, default 1, 1 to 8; anything else is 1)."""
    raw = sala_setting(HOPS_ENV).strip()
    return int(raw) if raw.isascii() and raw.isdigit() and 1 <= int(raw) <= HOPS_MAX else 1


def left_of_hops(header: str | None) -> str | None:
    """The X-Forwarded-For entry left of the trusted hops' own entries, as sent: the client a relay forwarded. None when there is none."""
    entries = (header or "").split(",")
    i = len(entries) - 1 - trusted_hops()
    return entries[i] if i >= 0 else None


def is_app_door(headers) -> bool:
    """`headers` is a starlette Headers (case-insensitive lookup) or any mapping with lower-case names. A repeated header is the normal door."""
    getlist = getattr(headers, "getlist", None)
    if getlist is not None:
        values = getlist(HEADER)
    else:
        v = headers.get(HEADER)
        values = [] if v is None else [v]
    return len(values) == 1 and values[0] == APP


def is_key_door(headers) -> bool:
    """True only when the header is present once with the exact value `key`."""
    getlist = getattr(headers, "getlist", None)
    if getlist is not None:
        values = getlist(HEADER)
    else:
        v = headers.get(HEADER)
        values = [] if v is None else [v]
    return len(values) == 1 and values[0] == KEY
