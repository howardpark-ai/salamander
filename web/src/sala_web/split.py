"""The split between the screens and the sessions: a Caddy configuration for the machine that draws the screens, made from sides.py.

    python -m sala_web.split --name <name> --port <port> --bind <private address> --cert <pem> --tls-key <pem> --key-file <file> \\
        --socket <sala-web's socket> --session-address <private address:port> --session-name <name> --relay-address <private address> \\
        [--session-ca <pem>] \\
        [--peers-address <private address:port> --peers-name <name> --peers-key-file <file> [--peers-ca <pem>]]

The site is a key door (docs/web-proxy.md): a call without the trusted-proxy key is a bare 401 before any route is chosen. A SCREEN route goes to the
sala-web on this machine. Everything else, the terminal and any path or method nobody placed included, goes to the listener the session machine
already has, which checks the key again. The key is the caller's own header, passed on; this configuration never adds it
there.

With the --peers-* settings, the three routes of sides.PEERS, and nothing else, go to a second listener instead,
once the caller's key has passed as for any call. That listener is handed its own key in place of the caller's, and
X-Forwarded-User as X-Auth-Request-Email. It is handed no cookie and no other credential of the caller's
(PEERS_DROPPED).

The terminal is ttyd behind that listener, which asks it for the key alone. So a TERMINAL path is passed on only after this machine's sala-web
answers OWNER_ASK with a 2xx; any other answer, or none, is what the caller gets.

What Caddy would log about a request carries its headers, the key among them, so LOG_FILTER deletes them for every logger.

screen_serves() is the same placement as a question about one call: the screen role (screenrole.py) refuses whatever it says no to.

No flush_interval: Caddy flushes an event stream as it is written by itself, and -1 would keep the call to a side open after the browser left.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
from dataclasses import dataclass

from . import sides as SD
from .config import sala_setting

KEY_HEADER = "X-Stackshot-Proxy-Key"   # owner.KEY_HEADER_DEFAULT, the header the relay sends
MOUNTS = ("/static",)                  # the routes that hold everything below them
READS = ("GET", "HEAD")
TERMINAL = "/tty /tty/*"               # a Caddy `path` matcher, the one the session machine's proxy hands to ttyd
OWNER_ASK = "/api/tty-auth"            # the owner's route a proxy asks before it hands the terminal over (access.py)
DOT_STEP = r"(?:^|/)\.\.?(?:/|$)"      # a "." or ".." step in a path
RELAY_USER = "X-Forwarded-User"        # the signed-in address as the relay sends it
PEERS_USER = "X-Auth-Request-Email"    # where the second listener reads it
# The caller's proofs of who it is here: the second listener needs none of them and could replay them
PEERS_DROPPED = ("Cookie", "Authorization", "Proxy-Authorization", "X-Sala-Peer-Key")
# One {key} of a route, as sent: "<peer>:<session id>", the ":" plain or %3A. No "." and no other escape, so no
# dot step or encoded slash.
PEER_KEY = "(?:[A-Za-z0-9_:-]|%3[Aa])+"
# The screen routes that also take a POST. Every other screen route takes GET and HEAD; any other method goes to the sessions' listener.
WRITES = ("/app-signin/pickup", "/app-signin/nonce", "/app-signin/google", "/app-signin/link", "/oauth2/callback")
SIGNIN = "/app-signin/"
# Sign-out has work on both machines: an emergency link's session ends where the link was made (here), the app's push subscription is held by the
# sessions' side. It runs here first, then on the sessions' side, whose answer the caller gets.
SIGNOUT = "/app-signin/signout"

LOG_FILTER = """\
	log default {
		format filter {
			wrap json
			fields {
				request>headers delete
				request>tls delete
				resp_headers delete
				headers delete
				request>uri regexp \\?.* ""
			}
		}
	}
"""


@dataclass(frozen=True)
class Door:
    name: str               # the certificate name the relay calls this machine by
    port: int
    bind: str               # a private address of this machine
    cert: str
    tls_key: str
    key_file: str           # the trusted-proxy key, the same one the sessions' listener checks
    socket: str             # this machine's sala-web
    session_address: str    # the sessions' listener, address:port
    session_name: str       # the certificate name of that listener
    relay_address: str      # where the relay calls from: its X-Forwarded-For is appended to, anyone else's is replaced
    session_ca: str = ""    # empty: the system's trust store
    peers_address: str = ""   # the second listener, address:port; empty: the peer routes go where sides.py puts them
    peers_name: str = ""      # its certificate name
    peers_key_file: str = ""  # the key it checks, sent in place of the caller's
    peers_ca: str = ""        # empty: the system's trust store


def _name(value: str) -> str:
    label = r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    if not re.fullmatch(rf"{label}(?:\.{label})*", value):
        raise ValueError(f"not a host name: {value!r}")
    return value


def _file(value: str) -> str:
    if not re.fullmatch(r"/[A-Za-z0-9._+/-]+", value):
        raise ValueError(f"not an absolute path of plain characters: {value!r}")
    return value


def _private(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    address = ipaddress.ip_address(value)
    if address.is_global or address.is_unspecified or address.is_multicast:
        raise ValueError(f"not a private address: {value!r}")
    return address


def _port(value: int) -> int:
    if not 0 < value < 65536:
        raise ValueError(f"not a port: {value!r}")
    return value


def _upstream(value: str) -> str:
    host, _, port = value.rpartition(":")
    address = _private(host.removeprefix("[").removesuffix("]"))
    host = f"[{address}]" if address.version == 6 else str(address)
    return f"{host}:{_port(int(port))}"


def pattern(path: str) -> str:
    """The regular expression for the route written `path` in sides.SIDES."""
    if path in MOUNTS:
        return re.escape(path) + "(?:/.*)?"
    kinds = {"": "[^/]+", "int": "[0-9]+", "path": ".*"}
    parts = re.split(r"\{\w+(?::(\w+))?\}", path)   # literal, converter, literal, ...
    return "".join(kinds[part or ""] if i % 2 else re.escape(part) for i, part in enumerate(parts))


def _expression(paths: list[str]) -> str:
    return "^(?:" + "|".join(pattern(path) for path in paths) + ")$"


def _any(paths: list[str]) -> str:
    return f"`{_expression(paths)}`"


def placed() -> dict[str, str]:
    """The route table as this machine's settings place it (sides.placed)."""
    return SD.placed(bool(sala_setting("SALA_PEERS_FILE").strip()))


def screen_serves(method: str, path: str, sides: dict[str, str] = SD.SIDES) -> bool:
    """True when this call is the screens'. As the configuration below routes it: a screen route by a method it takes there, with no
    "." or ".." step in the path and no sessions' route matching it too."""
    screens = [p for p, side in sides.items() if side == SD.SCREEN and (method in READS or (method == "POST" and (p in WRITES or p == SD.PEER_SEND)))]
    sessions = [p for p, side in sides.items() if side == SD.SESSION]
    if not screens or re.search(DOT_STEP, path) or (sessions and re.fullmatch(_expression(sessions), path)):
        return False
    return bool(re.fullmatch(_expression(screens), path))


def caddyfile(door: Door, sides: dict[str, str] = SD.SIDES) -> str:
    """The whole configuration. `sides` is the route table; a test passes one with more in it."""
    name, session_name = _name(door.name), _name(door.session_name)
    screens = [path for path, side in sides.items() if side == SD.SCREEN]
    sessions = [path for path, side in sides.items() if side == SD.SESSION]

    def matcher(label: str, methods: str, paths: list[str]) -> str:
        # A sessions' route wins where the two overlap. A path with a "." or ".." step is the sessions' whatever it looks like.
        return (f"\t@{label} {{\n"
                f"\t\tmethod {methods}\n"
                f"\t\tpath_regexp {label} {_any(paths)}\n"
                f"\t\tnot path_regexp {label}_sessions {_any(sessions)}\n"
                f"\t\tnot vars_regexp {label}_dots {{http.request.uri.path}} `{DOT_STEP}`\n"
                f"\t}}\n")

    def here(match: str, *extra: str) -> str:
        lines = [f"reverse_proxy {match} unix/{_file(door.socket)} {{", "\theader_up X-Sala-Door key", *extra, "}"]
        return "".join(f"\t\t{line}\n" for line in lines)

    def there(match: str, indent: str, address: str = door.session_address, server: str = session_name,
              ca: str = door.session_ca, *extra: str) -> str:
        trust = [f"\t\ttls_trust_pool file {_file(ca)}"] if ca else []
        lines = [
            f"reverse_proxy {match}https://{_upstream(address)} {{",
            f"\theader_up Host {server}",
            # the relay writes Origin in this machine's name; the listener behind knows its own
            f"\theader_up Origin `^https://{re.escape(name)}$` https://{server}",
            "\theader_up X-Sala-Door key",
            *extra,
            "\ttransport http {",
            f"\t\ttls_server_name {server}",
            *trust,
            "\t}",
            "}",
        ]
        return "".join(f"{indent}{line}\n" for line in lines)

    matchers, routes = [f"\t@terminal path {TERMINAL}\n"], []
    # a GET of its own: with the upgrade left on, the question would arrive as a websocket
    asks = [f"forward_auth @terminal unix/{_file(door.socket)} {{", f"\turi {OWNER_ASK}", "\theader_up X-Sala-Door key",
            "\theader_up -Upgrade", "\theader_up -Connection", "}"]
    routes.append("".join(f"\t\t{line}\n" for line in asks))
    peers = (door.peers_address, door.peers_name, door.peers_key_file)
    if any(peers) or door.peers_ca:
        if not all(peers):
            raise ValueError("the second listener takes an address, a name and a key file together")
        server, peers_key = _name(door.peers_name), "{file." + _file(door.peers_key_file) + "}"
        for label, methods, paths in (("peers_far", " ".join(READS), [p for p in SD.PEERS if p != SD.PEER_SEND]),
                                      ("peers_far_write", "POST", [SD.PEER_SEND])):
            # matched on the address as sent, not the decoded path: another spelling of these routes is not one of them
            written = "|".join(PEER_KEY.join(map(re.escape, p.split("{key}"))) for p in paths)
            match = (f"\t\tmethod {methods}\n"
                     f"\t\tvars_regexp {label} {{http.request.uri}} `^(?:{written})(?:\\?.*)?$`\n")
            matchers.append(f"\t@{label} {{\n{match}\t}}\n")
            matchers.append(f"\t@{label}_nokey {{\n{match}\t\tnot vars_regexp {label}_key {peers_key} .\n\t}}\n")
            # a key file that is empty or gone sends nothing on
            routes.append(f"\t\trespond @{label}_nokey 503\n")
            # header_up sets, so a value the caller sent is replaced, by nothing when the relay named no user
            routes.append(there(f"@{label} ", "\t\t", door.peers_address, server, door.peers_ca,
                                f"\theader_up {KEY_HEADER} {peers_key}",
                                *(f"\theader_up -{header}" for header in PEERS_DROPPED),
                                f"\theader_up {PEERS_USER} {{http.request.header.{RELAY_USER}}}"))
    signout = SIGNOUT in screens
    if signout:
        matchers.append(matcher("signout", "GET", [SIGNOUT]))
        # the screens' answer holds the cookie deletions: copied first, so the browser gets them when the sessions' side gives no answer
        routes.append(here("@signout", "\t@ended status 303", "\thandle_response @ended {",
                           "\t\tcopy_response_headers {", "\t\t\tinclude Set-Cookie", "\t\t}",
                           *("\t\t" + line for line in there("", "").splitlines()), "\t}"))
    for label, methods, paths, extra in (
        # the sign-in routes keep X-Forwarded-For: their per-client limits count by it
        ("signin", " ".join(READS), [p for p in screens if p.startswith(SIGNIN)], ()),   # sign-out's GET is taken above
        ("signin_write", "POST", [p for p in screens if p in WRITES], ()),
        ("peers_write", "POST", [p for p in screens if p == SD.PEER_SEND], ()),
        # a page load notes the caller's box for `sala where` from X-Forwarded-For, which here is the relay's address: not passed on
        ("pages", " ".join(READS), [p for p in screens if not p.startswith(SIGNIN)], ("\theader_up -X-Forwarded-For",)),
    ):
        if paths:
            matchers.append(matcher(label, methods, paths))
            routes.append(here(f"@{label}", *extra))

    key = "{file." + _file(door.key_file) + "}"
    return (
        "# Made by `python -m sala_web.split` from sala_web/sides.py. Do not edit: make it again.\n"
        "{\n"
        "\tadmin off\n"
        "\tauto_https off\n"
        "\tpersist_config off\n"
        "\tgrace_period 3s\n"
        "\tservers {\n"
        "\t\tprotocols h1 h2\n"
        # the sign-in limits count by the caller's address, which the relay wrote: without this Caddy puts the relay's own in its place
        f"\t\ttrusted_proxies static {_private(door.relay_address)}\n"
        "\t}\n"
        f"{LOG_FILTER}"
        "}\n"
        "\n"
        f"https://{name}:{_port(door.port)} {{\n"
        f"\tbind {_private(door.bind)}\n"
        f"\ttls {_file(door.cert)} {_file(door.tls_key)}\n"
        f"\t@nokey not header {KEY_HEADER} {key}\n"
        f"\t@emptykey not vars_regexp {key} .\n"
        + "".join(matchers)
        + "\troute {\n"
        "\t\trequest_header -X-Sala-Door\n"
        "\t\trespond @emptykey 401\n"
        "\t\trespond @nokey 401\n"
        + "".join(routes)
        + there("", "\t\t")
        + "\t}\n"
        "}\n"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m sala_web.split", description=__doc__.split("\n", 1)[0])
    for flag in ("name", "bind", "cert", "tls-key", "key-file", "socket", "session-address", "session-name", "relay-address"):
        parser.add_argument(f"--{flag}", required=True)
    parser.add_argument("--port", type=int, required=True)
    for flag in ("session-ca", "peers-address", "peers-name", "peers-key-file", "peers-ca"):
        parser.add_argument(f"--{flag}", default="")
    args = parser.parse_args(argv)
    try:
        text = caddyfile(Door(**vars(args)), placed())
    except ValueError as err:
        parser.error(str(err))
    print(text, end="")


if __name__ == "__main__":
    main()
