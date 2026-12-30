#!/usr/bin/env python3
"""web-identity.py: the request headers a LOCAL caller of sala-web's unix socket sends so it is answered as the owner (docs/web-proxy.md, *Local callers*).

`sala web-identity --headers` prints them one per line, `Name: value`, for curl's `-H @file` (feed it a process substitution, never argv) or any client that reads lines.
With SALA_REQUIRE_SIGNIN and SALA_SIGNIN_CHECK_DECIDES off and neither SALA_SIGNIN_CHECK_URL nor SALA_OWNER_EMAILS set it prints nothing: neither the
sign-in guard nor the owner gate asks who it is. Nothing is printed either when
there is no identity door to use here: SALA_OWNER_IDENTITY_HEADER is unset, or SALA_TRUSTED_PROXY_KEY_FILE is set and the file is empty or unreadable
(the identity header would be ignored without the key, so sending it only adds noise). With `--headers` it always exits 0; a caller treats an empty output as "no headers". The values are secrets, so nothing but that
one flag prints them: `-h`/`--help` prints the usage, and no argument or any other one prints it on stderr and exits 2.

The identity is the one the guard already accepts (web/src/sala_web/owner.py): the header SALA_OWNER_IDENTITY_HEADER names, carrying the address
SALA_LOCAL_CALLER_EMAIL names, else the first address of SALA_OWNER_EMAILS, and, when SALA_TRUSTED_PROXY_KEY_FILE is set, the key header
(SALA_TRUSTED_PROXY_KEY_HEADER, default X-Stackshot-Proxy-Key) with the file's secret. The socket is mode 0600, so reaching it is already the owner's.

Where neither gives an address: with SALA_SIGNIN_CHECK_URL set, nothing is printed (and a line on stderr says what to set), since the board server decides
and would refuse a made-up one; without it, `sala@localhost` (with no owner list every signed-in request is the owner's). Where the board server decides,
it is asked about this address like any other, so it must be one the board server allows. Settings are read the way sala-web reads them (the environment,
else sala's config file), at each call. No value is logged or put in a command line. Standard library only."""
from __future__ import annotations

import os
import re
import sys

USAGE = """usage: sala web-identity --headers
  print the request headers a local caller of sala-web's socket sends to be answered as the owner.
  The values are secrets: give them straight to the client, as in curl -H @<(sala web-identity --headers)"""
ON_VALUES = ("1", "true", "on", "yes")
HEADER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}$")
EMAIL_RE = re.compile(r"[^\s\x00-\x1f\x7f@<>\"']{1,64}@[A-Za-z0-9.-]{1,190}")
KEY_HEADER_DEFAULT = "X-Stackshot-Proxy-Key"
LOCAL_ADDRESS = "sala@localhost"


def _config_value(raw: str) -> str:
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        val = raw[1:end] if end > 0 else raw[1:]
    else:
        val = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    home = os.path.expanduser("~")
    if val.startswith("~/") or val == "~":
        val = home + val[1:]
    return val.replace("${HOME}", home).replace("$HOME", home)


def setting(name: str) -> str:
    """The environment wins, else the last `NAME=value` line of sala's config file: the same reading as web/src/sala_web/config.py sala_setting."""
    v = os.environ.get(name)
    if v:
        return v
    path = os.environ.get("SALA_CONFIG") or os.path.join(os.path.expanduser("~"), ".config", "salamander", "config")
    found = ""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*(?:export\s+)?" + re.escape(name) + r"=(.*)$", line.rstrip("\n"))
                if m:
                    found = _config_value(m.group(1))
    except (OSError, UnicodeDecodeError):
        return ""
    return found


def board_named() -> bool:
    """A board server is named, so its answer decides who is let in (web/src/sala_web/config.py signin_board_named)."""
    return bool(setting("SALA_SIGNIN_CHECK_URL").strip())


def named_address() -> str:
    """SALA_LOCAL_CALLER_EMAIL, else the first address of SALA_OWNER_EMAILS; "" when neither gives one."""
    named = [setting("SALA_LOCAL_CALLER_EMAIL"), *re.split(r"[,\s]+", setting("SALA_OWNER_EMAILS"))]
    return next((a for a in (p.strip() for p in named) if EMAIL_RE.fullmatch(a)), "")


def headers() -> list[tuple[str, str]]:
    board = board_named()
    asked = board or any(setting(n).strip().lower() in ON_VALUES for n in ("SALA_REQUIRE_SIGNIN", "SALA_SIGNIN_CHECK_DECIDES"))
    if not asked and not re.search(r"[^,\s]", setting("SALA_OWNER_EMAILS")):
        return []
    name = setting("SALA_OWNER_IDENTITY_HEADER").strip()
    if not HEADER_RE.fullmatch(name):
        return []
    address = named_address() or ("" if board else LOCAL_ADDRESS)
    if not address:
        return []
    out = [(name, address)]
    key_file = setting("SALA_TRUSTED_PROXY_KEY_FILE").strip()
    if key_file:
        try:
            with open(key_file, "rb") as f:
                secret = f.read(4096).strip().decode("latin-1")
        except OSError:
            return []
        if not secret or re.search(r"[\x00-\x1f\x7f]", secret):
            return []
        key_name = setting("SALA_TRUSTED_PROXY_KEY_HEADER").strip()
        out.append((key_name if HEADER_RE.fullmatch(key_name) else KEY_HEADER_DEFAULT, secret))
    return out


def main(argv: list[str]) -> int:
    if "-h" in argv or "--help" in argv:
        print(USAGE)
        return 0
    if argv != ["--headers"]:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        text = "".join(f"{n}: {v}\n" for n, v in headers())
        if not text and board_named() and not named_address():
            print("web-identity: SALA_SIGNIN_CHECK_URL is set and no address is named: set SALA_LOCAL_CALLER_EMAIL to an account the board server allows",
                  file=sys.stderr)
    except Exception:
        text = ""
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
