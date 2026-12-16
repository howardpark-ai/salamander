"""Which door a request came in by (docs/web-proxy.md, *The app door*).

A reverse proxy in front of sala-web may serve an address meant for the Android app alone. It sets the request header `X-Sala-Door: app` on a
request that came in through that address, and deletes any `X-Sala-Door` a client sent on every other door, so the header means what it says only
when the proxy does that. With no such proxy nothing sends the header and every request is the normal door.

`is_app_door` is the one question asked of it: true only when the header's value is exactly `app` (the name is case-insensitive, the value is
not: `App`, `APP`, `app,x`, ` app` and an empty value are all the normal door).

`is_key_door` is the same question for the value `key`: the address a relay on another box uses, which key_door_guard.py answers only with the
proxy key. The proxy sets `X-Sala-Door: key` there (overriding any client value) and deletes the header on every other address.
"""

from __future__ import annotations

HEADER = "x-sala-door"
APP = "app"
KEY = "key"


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
