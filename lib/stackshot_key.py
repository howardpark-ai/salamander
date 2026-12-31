#!/usr/bin/env python3
"""stackshot_key.py: sala's own key for stackshot, and the short-lived pass the key trades for (docs/stackshot-contracts.md, "A caller's own key").

stackshot can trust a caller by a key the caller makes and keeps instead of by the name of the machine it runs on. sala makes an Ed25519 key
pair, keeps the private half and asks the server to trust the public half (`enroll`, once; the owner approves it on a board item). From then on
a signed claim is traded for a pass that lasts ten minutes, and the pass goes on the New session form's calls (`post project-agent`,
`post project-agent-rename`, `post project-agent-retire`, the color combos writes) where the machine token went.

    python3 stackshot_key.py init        make the key if there is none (idempotent); prints the short fingerprint
    python3 stackshot_key.py enroll [--board NAME]
                                         init, then POST /keys/enroll; prints the state, the short fingerprint, the board item and what happens next.
                                         With --board, the key is enrolled on that other board of boards.toml (see below) instead of the home board
    python3 stackshot_key.py status [--board NAME]
                                         is there a key, its short fingerprint, and the server's state for it (approved | pending | unknown); with --board, that board's
    python3 stackshot_key.py form-pass [--board NAME]
                                         a pass on stdout (never on a terminal), or nothing and exit 1: the web app's way to ask (lib/stackshot_form.py is the shell side)
    python3 stackshot_key.py forget-pass [--board NAME]
                                         drop the cached pass (the web app does when the server refused one)

`sala stackshot-key <init|enroll|status> [--web] [--board NAME]` is the same (lib/stackshot-key.sh).

--web (any verb): the web server's own key, `sala-web`, in place of sala's. It is a second key pair, for the one question only the web server may ask (`POST /client/may-sign-in`
takes a key approved under the sender `sala-web` and no other; web/src/sala_web/signin_check.py). It has its own folder (stackshot-web-key/key beside stackshot-key/), pass cache
(stackshot-webpass) and log mark, so making, enrolling or forgetting it touches nothing of sala's key.

Other boards: a call the stackshot client routes to another board (a project that lives there) needs a pass of a key enrolled on THAT board; the home pass is never sent there. The boards
are the tables of boards.toml, the file stackshot's client and sala-web read ($SALA_WEB_BOARDS, else ${XDG_CONFIG_HOME:-~/.config}/stackshot/boards.toml): `url` (or `url_file`) is the
address the board is reached at from this machine (the tunnel, for a board on another box) and `web` is the board's public address. The trade for such a board (`/keys/pass`, never enroll)
carries that board's own `token_file` token as `Authorization: Bearer` when the file holds one, and the Cloudflare Access service token where sala-web's accesstoken.py says so; it follows no redirect. A board's server takes a claim only when its
audience is its public address (or that address's bare origin), so for such a board the claim's `aud` is `web` while the trade is POSTed to `url`. A board with no `web` is skipped:
sala does not guess its public address. A board reached at its own name (the path of `url` ends in `/<name>`) takes, for a trade there, only the audience of the answer call:
`aud` is then `web` (with `/<name>` added when its path does not end in it) plus `/client/answer`. That pass opens `POST /<name>/client/answer` and nothing else, so it serves the web app's tap
(`form-pass --board`) and is not handed to the client's calls (get_board_passes leaves such a board out, and they keep the machine token). Each board's pass is cached in its own file beside the home one (stackshot-pass-<board>) and goes to the client in a per-board environment variable
(lib/stackshot_form.py names it). A board that does not trust the key yet (not enrolled or approved: `enroll --board NAME`) costs the call one line on standard error and nothing else.

Where things are:
  the private key   ${XDG_STATE_HOME:-~/.local/state}/salamander/stackshot-key/key  (directory 0700, file 0600): 32 raw bytes, base64url without padding. Made once, with
                    O_CREAT|O_EXCL (a link of a private temporary file), never overwritten, and never printed, logged, put in an argv, an environment variable or an error text.
  the pass cache    ${XDG_RUNTIME_DIR}/salamander/stackshot-pass (directory 0700, file 0600, written atomically); without XDG_RUNTIME_DIR a per-user folder in /tmp.
                    A pass is reused until 60 s before it expires, so a command that makes several form calls trades once. The pass is a secret too: never printed (but by
                    `form-pass`, to a pipe), never in an argv, never logged.
  the log           $SALA_LOG_DIR/salamander-stackshot-key.log (default ~/.claude): ONE line per five minutes at most, saying why no pass was used.

Settings (all optional): SALA_STACKSHOT_PASS=off (use no pass at all: the machine token, as before), SALA_STACKSHOT_KEY_DIR, SALA_STACKSHOT_WEB_KEY_DIR (--web's key folder) and SALA_STACKSHOT_PASS_DIR (the folders above),
SALA_STACKSHOT_PASS_BACKOFF (seconds a failed trade is not tried again, default 30). The server address is the one stackshot's own client uses (STACKSHOT_URL, else
<secrets>/client.url, else [client] url of stackshot.toml) and is also the home claim's audience, without a trailing slash.

Standard library plus `cryptography` (the package the signature needs). Without it, or without a key, or with a server that says no, `get_pass()` answers None and the caller
goes on with the machine token: a pass is never required for a call that worked before. The module prints no secret on any path."""
from __future__ import annotations

import base64
import collections
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LABEL = "sala"            # what the key is for, as the server shows it on the board item
SENDER = "sala"           # the label the key's calls carry; the server accepts `sala` and every `sala-...` (sala-spawn, sala-rename, sala-retire, sala-web)
CLAIM_LIFE = 55           # seconds a claim lives (the server refuses more than 60)
CLAIM_MAX = 2048          # the server's limit on a claim's length
REUSE_MARGIN = 60         # a cached pass is reused until this many seconds before it expires
PASS_PREFIX = "ssp_"
TIMEOUT = 8.0             # one request to the server
LOG_GAP = 300             # at most one log line per this many seconds
BACKOFF = 30              # seconds a failed trade is not tried again
OFF_WORDS = ("off", "0", "no", "false")


# The two keys. `name` is the label and the sender it is enrolled under; `folder` and `env` say where its private half is kept; `cache` and `mark` name its pass and its
# log mark, so neither key touches the other's files (a board's name is added with a "-", and neither name is another's plus one).
Key = collections.namedtuple("Key", "name folder env cache mark flag without")
HOME_KEY = Key(SENDER, "stackshot-key", "SALA_STACKSHOT_KEY_DIR", "stackshot-pass", "stackshot-key-logged", "", "the machine token goes instead")
WEB_KEY = Key("sala-web", "stackshot-web-key", "SALA_STACKSHOT_WEB_KEY_DIR", "stackshot-webpass", "stackshot-webkey-logged", " --web", "the web server's question goes unasked")
_key = HOME_KEY      # main() picks WEB_KEY for --web; an importer (lib/stackshot_form.py) keeps sala's own


class KeyProblem(Exception):
    """No usable key: the text says why and never holds a secret."""


# ---- small helpers --------------------------------------------------------------------------------------------------------------
def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _home() -> str:
    return os.path.expanduser("~")


def state_home() -> str:
    v = os.environ.get("XDG_STATE_HOME")
    return v if v and os.path.isabs(v) else os.path.join(_home(), ".local", "state")


def key_dir() -> str:
    return os.environ.get(_key.env) or os.path.join(state_home(), "salamander", _key.folder)


def key_file() -> str:
    return os.path.join(key_dir(), "key")


def pass_dir() -> str:
    v = os.environ.get("SALA_STACKSHOT_PASS_DIR")
    if v:
        return v
    xr = os.environ.get("XDG_RUNTIME_DIR")
    if xr and os.path.isabs(xr):
        return os.path.join(xr, "salamander")
    return "/tmp/salamander-%d" % os.getuid()


def pass_off() -> bool:
    return os.environ.get("SALA_STACKSHOT_PASS", "").strip().lower() in OFF_WORDS


def _num_env(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, "")))
    except ValueError:
        return float(default)


def _private_dir(path: str) -> bool:
    """Make the directory (mode 0700) if it is not there; True when it is ours, a real directory (no link) and closed to others after this."""
    try:
        parent = os.path.dirname(path.rstrip("/"))
        if parent:
            os.makedirs(parent, mode=0o755, exist_ok=True)
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            pass
        st = os.lstat(path)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
            return False
        if st.st_mode & 0o077:
            os.chmod(path, 0o700)
        return True
    except OSError:
        return False


# ---- the key --------------------------------------------------------------------------------------------------------------------
def _crypto():
    try:
        from cryptography.exceptions import InvalidSignature  # noqa: F401
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except Exception:   # not installed, or broken: the same answer
        raise KeyProblem("the Python package cryptography is missing, so sala cannot sign a claim") from None
    return serialization, Ed25519PrivateKey


def make_key() -> bool:
    """Make the key pair when there is none: True when made, False when a key is already there (never overwritten)."""
    serialization, Ed25519PrivateKey = _crypto()
    kd, kf = key_dir(), key_file()
    if not _private_dir(kd):
        raise KeyProblem("the key folder cannot be made private (%s)" % kd)
    if os.path.lexists(kf):
        return False
    raw = Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    tmp = os.path.join(kd, ".key.%d.%s" % (os.getpid(), secrets.token_hex(4)))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write((b64u(raw) + "\n").encode("ascii"))
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, kf)      # exclusive and atomic: the final name appears complete, or not at all, and never replaces a key
        except FileExistsError:
            return False
        except OSError:
            raise KeyProblem("the key file cannot be created in %s" % kd) from None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return True


def load_private():
    """The Ed25519 private key object; KeyProblem (no secret in its text) when there is none or it cannot be used."""
    serialization, Ed25519PrivateKey = _crypto()
    kf = key_file()
    try:
        fd = os.open(kf, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        raise KeyProblem("no key yet (run: sala stackshot-key enroll%s)" % _key.flag) from None
    except OSError:
        raise KeyProblem("the key file cannot be opened") from None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise KeyProblem("the key file is readable by others or not ours: run chmod 600 on it (the key is not used until then)")
        data = f.read(512).strip()
    try:
        raw = unb64u(data.decode("ascii"))
        if len(raw) != 32:
            raise ValueError
        return Ed25519PrivateKey.from_private_bytes(raw)
    except Exception:
        raise KeyProblem("the key file is not a key sala made") from None


def public_raw(priv) -> bytes:
    serialization, _ = _crypto()
    return priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def fingerprint(priv) -> str:
    """SHA-256 of the 32 public bytes, in hex (64 characters)."""
    return hashlib.sha256(public_raw(priv)).hexdigest()


def short(fp: str) -> str:
    return fp[:16]


# ---- the server -----------------------------------------------------------------------------------------------------------------
def _toml() -> dict:
    try:
        import tomllib
        p = os.environ.get("STACKSHOT_CONFIG") or os.environ.get("BOARD_MCP_CONFIG") or os.path.join(_home(), ".config", "stackshot", "stackshot.toml")
        with open(os.path.expanduser(p), "rb") as f:
            return tomllib.load(f)
    except Exception:
        return {}


def server_url() -> str:
    """The board's address as stackshot's client reads it (client.py server_url): STACKSHOT_URL, else <secrets>/client.url, else [client] url; no trailing slash; "" when none."""
    u = os.environ.get("STACKSHOT_URL", "").strip()
    cfg = _toml()
    if not u:
        sec = (cfg.get("paths") or {}).get("secrets") if isinstance(cfg.get("paths"), dict) else None
        sec = os.path.expanduser(str(sec)) if sec else os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(_home(), ".config"), "stackshot")
        try:
            with open(os.path.join(sec, "client.url"), encoding="utf-8") as f:
                u = f.read().strip()
        except OSError:
            u = ""
    if not u and isinstance(cfg.get("client"), dict):
        u = str(cfg["client"].get("url") or "").strip()
    return u.rstrip("/") if u.startswith(("http://", "https://")) else ""


class Board:
    """One other board of boards.toml: its name, the address it is reached at from here (`post_to`), the audience its server takes in a claim (`aud`, its public address; "" when the file
    gives none) and the file of this machine's token for it (`token_file`; "" when the file gives none). `answer_only`: its pass opens the answer call alone (claim_audience)."""
    def __init__(self, name: str, post_to: str, aud: str, token_file: str = "", answer_only: bool = False):
        self.name, self.post_to, self.aud, self.token_file, self.answer_only = name, post_to, aud, token_file, answer_only


def claim_audience(name: str, url: str, web: str) -> tuple[str, bool]:
    """(the audience of a claim for a listed board, whether the pass it buys opens `POST /client/answer` alone). `url` and `web` come without a trailing slash; `web` "" gives no audience.
    A trade at the board's own name (the path of `url` ends in `/<name>`) takes only `<public address with the name>/client/answer`; any other trade takes `web`."""
    own = "/" + name
    if not web or not urllib.parse.urlsplit(url).path.endswith(own):
        return web, False
    return web + ("" if urllib.parse.urlsplit(web).path.endswith(own) else own) + "/client/answer", True


def boards_file() -> str:
    v = os.environ.get("SALA_WEB_BOARDS")
    if v:
        return os.path.expanduser(v)
    cfg = os.environ.get("XDG_CONFIG_HOME")
    return os.path.join(cfg if cfg and os.path.isabs(cfg) else os.path.join(_home(), ".config"), "stackshot", "boards.toml")


def other_boards() -> list[Board]:
    """The other boards of boards.toml, in file order ([] when there is no file or it does not parse). The format is the one stackshot's client and sala-web read: `[boards.<name>]` with
    `url` or `url_file` (the address reached from here) and `web` (the public address). A board with no address to reach is left out. The home board has no table; one that has the home
    address is left out too."""
    try:
        import tomllib
        with open(boards_file(), "rb") as f:
            doc = tomllib.load(f)
    except Exception:
        return []
    tables = doc.get("boards")
    home = server_url()
    out: list[Board] = []
    for name, t in (tables.items() if isinstance(tables, dict) else []):
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name) or not isinstance(t, dict):
            continue
        url = str(t.get("url") or "").strip()
        if not url and t.get("url_file"):
            try:
                with open(os.path.expanduser(str(t["url_file"])), encoding="utf-8") as f:
                    url = f.read().strip()
            except OSError:
                url = ""
        url = url.rstrip("/")
        if not url.startswith(("http://", "https://")) or url == home:
            continue
        web = str(t.get("web") or "").strip().rstrip("/")
        token_file = t.get("token_file")
        aud, answer_only = claim_audience(name, url, web if web.startswith(("http://", "https://")) else "")
        out.append(Board(name, url, aud, os.path.expanduser(token_file) if isinstance(token_file, str) and token_file.strip() else "", answer_only))
    return out


def find_board(name: str) -> Board | None:
    return next((b for b in other_boards() if b.name == name), None)


def _page_token(board: Board) -> str:
    """The token in that board's token_file; "" when there is none, it cannot be read, or it is not one a header can carry (http.client puts such a value into its error's text)."""
    if not board.token_file:
        return ""
    try:
        with open(board.token_file, encoding="ascii") as f:
            token = f.read(4097).strip()
    except (OSError, UnicodeError):
        return ""
    return token if len(token) <= 4096 and re.fullmatch(r"[!-~]+", token) else ""


def _access_headers(req: urllib.request.Request) -> None:
    """The Cloudflare Access service token, by sala-web's rule and from its sources (web/src/sala_web/accesstoken.py, loaded by path as contrib/briefing/holds.py does). Never raises."""
    try:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "web", "src", "sala_web", "accesstoken.py")
        spec = importlib.util.spec_from_file_location("accesstoken", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.add(req)
    except Exception:
        pass             # without the headers the board refuses the trade, and the trade's own line says so


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None      # the 3xx is then the answer: nothing is sent anywhere else


def post_json(base: str, path: str, obj: dict, timeout: float = TIMEOUT, listed: Board | None = None) -> tuple[int, dict | None, str]:
    """One POST -> (HTTP status, JSON object or None, "" or why it failed). Status 0: the server was not reached. Neither the address nor the body is in the why. With no `listed` board it
    carries no token; with one (a listed board's pass trade) it carries that board's own token and the Access headers, where there are any, and follows no redirect."""
    req = urllib.request.Request(base + path, data=json.dumps(obj).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "sala-stackshot-key"})

    token, send = "", urllib.request.urlopen
    if listed is not None:
        token = _page_token(listed)
        if token:
            req.add_unredirected_header("Authorization", "Bearer " + token)
        _access_headers(req)
        send = urllib.request.build_opener(_NoRedirect).open

    def dec(raw: bytes):
        try:
            text = raw.decode("utf-8", "replace")
            d = json.loads(text.replace(token, "[token]") if token else text)      # a server's words reach the log: never the token among them
            return d if isinstance(d, dict) else None
        except ValueError:
            return None
    try:
        with send(req, timeout=timeout) as r:
            return r.status, dec(r.read(65536)), ""
    except urllib.error.HTTPError as e:
        try:
            body = dec(e.read(65536))
        except Exception:
            body = None
        return e.code, body, ""
    except Exception as e:
        return 0, None, type(getattr(e, "reason", e)).__name__


def _words(d: dict | None, key: str = "error", n: int = 120) -> str:
    v = d.get(key) if isinstance(d, dict) else ""
    return " ".join(str(v or "").split())[:n].replace("ssp_", "ssp-")


def enroll_key(priv, base: str) -> tuple[int, dict | None, str]:
    label = LABEL if _key is HOME_KEY else _key.name
    return post_json(base, "/keys/enroll", {"public_key": b64u(public_raw(priv)), "label": label, "sender": _key.name})


def make_claim(priv, aud: str, now: float | None = None) -> str:
    """The compact JWS the server trades for a pass: header {"alg":"EdDSA"}, payload iss (the fingerprint), aud, iat, exp = iat + 55, jti (random, 32 characters)."""
    now = int(time.time() if now is None else now)
    head = b64u(json.dumps({"alg": "EdDSA"}, separators=(",", ":")).encode("ascii"))
    body = b64u(json.dumps({"iss": fingerprint(priv), "aud": aud, "iat": now, "exp": now + CLAIM_LIFE, "jti": secrets.token_urlsafe(24)},
                           separators=(",", ":")).encode("ascii"))
    claim = "%s.%s.%s" % (head, body, b64u(priv.sign(("%s.%s" % (head, body)).encode("ascii"))))
    if len(claim) > CLAIM_MAX:
        raise KeyProblem("the claim is longer than the server takes")
    return claim


def trade(priv, base: str, aud: str | None = None, listed: Board | None = None) -> tuple[str, str, float, str]:
    """Trade a fresh claim for a pass -> (kind, pass, expires epoch, detail). kind: pass | pending | unknown | refused | unreachable | error. Only kind `pass` has a pass.
    The claim is POSTed to `base`; its audience is `aud`, which is `base` itself for the home board and a board's public address for another board, which is also given as `listed` (post_json)."""
    t0 = time.time()
    try:
        claim = make_claim(priv, base if aud is None else aud, t0)
    except KeyProblem as e:
        return "error", "", 0.0, str(e)
    st, d, why = post_json(base, "/keys/pass", {"claim": claim}, listed=listed)
    if st == 0:
        return "unreachable", "", 0.0, "the server was not reached (%s)" % (why or "no answer")
    if st == 200 and isinstance(d, dict) and isinstance(d.get("pass"), str) and d["pass"].startswith(PASS_PREFIX):
        try:
            life = float(d.get("expires_in") or 600)
        except (TypeError, ValueError):
            life = 600.0
        return "pass", d["pass"], t0 + max(1.0, min(life, 3600.0)), ""
    state = _words(d, "state", 20)
    if st == 403 and state == "pending":
        return "pending", "", 0.0, "the key is still waiting for the owner's approval"
    if st == 403:
        return "unknown", "", 0.0, "the server does not trust this key (not enrolled, revoked, or not approved yet)"
    return "refused", "", 0.0, "the server answered HTTP %d%s" % (st, (": " + _words(d)) if _words(d) else "")


# ---- the log, at most one line per five minutes -----------------------------------------------------------------------------------
def _state_dir() -> str:
    return os.environ.get("SALA_STATE_DIR") or os.path.join(state_home(), "salamander")


def _log_dir() -> str:
    v = os.environ.get("SALA_LOG_DIR") or os.path.join(_home(), ".claude")
    return v if os.path.isabs(v) else os.path.join(_home(), v)


def note(why: str, now: float | None = None, board: str = "") -> None:
    """One line in salamander-stackshot-key.log saying why no pass was used; at most one per LOG_GAP seconds (for each board on its own). Never raises, never holds a secret."""
    try:
        now = time.time() if now is None else now
        mark = os.path.join(_state_dir(), _key.mark + ("-" + board if board else ""))
        try:
            if 0 <= now - os.stat(mark).st_mtime < LOG_GAP:
                return
        except OSError:
            pass
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        with open(mark, "w", encoding="utf-8"):
            pass
        os.utime(mark, (now, now))
        os.makedirs(_log_dir(), exist_ok=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now))
        with open(os.path.join(_log_dir(), "salamander-stackshot-key.log"), "a", encoding="utf-8") as f:
            f.write("[%s] no pass used (%s): %s\n" % (stamp, ("for board %s, none is sent there" % board) if board else _key.without, " ".join(why.split())[:300]))
    except OSError:
        pass


# ---- the pass cache -------------------------------------------------------------------------------------------------------------
def _cache_paths(board: str = "") -> tuple[str, str, str, str] | None:
    """The cache folder and the pass, lock and failed-trade files; another board has files of its own beside the home ones (stackshot-pass-<board>...)."""
    d = pass_dir()
    if not _private_dir(d):
        return None
    n = _key.cache + ("-" + board if board else "")
    return d, os.path.join(d, n), os.path.join(d, n + ".lock"), os.path.join(d, n + ".failed")


def _read_cache(path: str, fp: str, aud: str, now: float) -> str:
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if st.st_uid != os.getuid() or st.st_mode & 0o077:
                return ""
            d = json.loads(f.read(4096).decode("utf-8"))
        if d.get("fp") == fp and d.get("aud") == aud and isinstance(d.get("pass"), str) and d["pass"].startswith(PASS_PREFIX) and float(d["exp"]) - now > REUSE_MARGIN:
            return d["pass"]
    except Exception:
        pass
    return ""


def _write_cache(path: str, fp: str, aud: str, pw: str, exp: float) -> None:
    tmp = "%s.%d.%s" % (path, os.getpid(), secrets.token_hex(4))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(json.dumps({"fp": fp, "aud": aud, "pass": pw, "exp": exp}).encode("utf-8"))
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def forget_pass(board: str = "") -> None:
    paths = _cache_paths(board)
    if paths:
        for p in (paths[1], paths[3]):
            try:
                os.unlink(p)
            except OSError:
                pass


def get_pass() -> str | None:
    """A pass for the form's calls (from the cache, else traded), or None: then the caller uses the machine token as it always did. Never raises; one log line per five
    minutes at most says why there was none. SALA_STACKSHOT_PASS=off is a silent None."""
    if pass_off():
        return None
    try:
        return _get_pass()
    except Exception as e:     # a pass is a convenience: nothing here may stop a call that worked before
        note("the pass step failed (%s)" % type(e).__name__)
        return None


def get_board_pass(name: str) -> str | None:
    """A pass for one other board of boards.toml, or None after a log line. Never raises."""
    if pass_off():
        return None
    try:
        b = find_board(name)
        if b is None or not b.aud:
            note("boards.toml gives no address or no public address (web) for this board, so no claim can be made for it", board=name)
            return None
        priv = load_private()
        return _traded(priv, fingerprint(priv), b.post_to, b.aud, name, b)
    except Exception as e:
        note(str(e) if isinstance(e, KeyProblem) else "the pass step failed (%s)" % type(e).__name__, board=name)
        return None


def get_board_passes() -> list[tuple[str, str | None]]:
    """A pass for each other board of boards.toml, for the client's calls -> [(board name, pass or None)], in file order; [] with the pass step off, no key or no boards file. A board whose pass would open the answer
    call alone is not listed. None: that board gave no pass (no public
    address, key not enrolled or approved there, not reached): one log line per five minutes for that board says why. Never raises."""
    if pass_off():
        return []
    try:
        boards = [b for b in other_boards() if not b.answer_only]      # such a pass is refused on the client's calls, which work with the machine token
        if not boards:
            return []
        priv = load_private()
        fp = fingerprint(priv)
    except KeyProblem:       # no key: the home call says so; the boards need not
        return []
    except Exception as e:
        note("the pass step failed (%s)" % type(e).__name__)
        return []
    got: list[tuple[str, str | None]] = []
    for b in boards:
        try:
            if not b.aud:
                note("boards.toml gives no public address (web) for this board, so no claim can be made for it", board=b.name)
                got.append((b.name, None))
                continue
            got.append((b.name, _traded(priv, fp, b.post_to, b.aud, b.name, b)))
        except Exception as e:
            note("the pass step failed (%s)" % type(e).__name__, board=b.name)
            got.append((b.name, None))
    return got


def _get_pass() -> str | None:
    try:
        priv = load_private()
        fp = fingerprint(priv)
    except KeyProblem as e:
        note(str(e))
        return None
    base = server_url()
    if not base:
        note("no stackshot server address on this machine")
        return None
    return _traded(priv, fp, base, base, "")


def _traded(priv, fp: str, base: str, aud: str, board: str, listed: Board | None = None) -> str | None:
    """A pass for one board, from its cache, else traded: the claim (audience `aud`) is POSTed to `base`. `board` is "" for the home board. None, after a log line, when there is none."""
    paths = _cache_paths(board)
    lock = None
    try:
        if paths:
            lock = os.open(paths[2], os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            end = time.time() + 12
            while True:      # one trader at a time: the others find its pass in the cache
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.time() > end:
                        break
                    time.sleep(0.05)
            hit = _read_cache(paths[1], fp, aud, time.time())
            if hit:
                return hit
            try:
                gap = _num_env("SALA_STACKSHOT_PASS_BACKOFF", BACKOFF)
                if time.time() - os.stat(paths[3]).st_mtime < gap:
                    return None      # a trade failed a moment ago and said why: not asked again yet
            except OSError:
                pass
        kind, pw, exp, detail = trade(priv, base, aud, listed)
        if kind == "pass":
            if paths:
                _write_cache(paths[1], fp, aud, pw, exp)
                try:
                    os.unlink(paths[3])
                except OSError:
                    pass
            return pw
        note(detail, board=board)
        if paths:
            try:
                with open(paths[3], "w", encoding="utf-8"):
                    pass
                os.utime(paths[3], None)
            except OSError:
                pass
        return None
    finally:
        if lock is not None:
            os.close(lock)      # closing releases the flock


# ---- the verbs ------------------------------------------------------------------------------------------------------------------
def _fail(msg: str, rc: int = 1) -> int:
    print("stackshot-key: " + msg, file=sys.stderr)
    return rc


def cmd_init() -> int:
    try:
        made = make_key()
        priv = load_private()
    except KeyProblem as e:
        return _fail(str(e))
    print("key: %s (%s)" % ("made" if made else "already there", short(fingerprint(priv))))
    return 0


def _target(board: str) -> tuple[str, str, str, Board | None] | str:
    """(address to post to, audience of a claim, cache name, the listed board) for the home board (board "", no listed board) or one other board; else the error text."""
    if not board:
        base = server_url()
        return (base, base, "", None) if base else "no stackshot server address on this machine (STACKSHOT_URL, or client.url beside stackshot's token)"
    b = find_board(board)
    if b is None:
        return "no board named %s in %s (or it has no address)" % (board, boards_file())
    if not b.aud:
        return "board %s has no public address (web) in %s, so no claim can be made for it" % (board, boards_file())
    return b.post_to, b.aud, board, b


def cmd_enroll(board: str = "") -> int:
    try:
        made = make_key()
        priv = load_private()
    except KeyProblem as e:
        return _fail(str(e))
    tgt = _target(board)
    if isinstance(tgt, str):
        return _fail(tgt)
    base, _aud, cache, _listed = tgt
    st, d, why = enroll_key(priv, base)
    fp = short(fingerprint(priv))
    if st == 0:
        return _fail("the server was not reached (%s); the key is %s and the same command can be run again" % (why or "no answer", "made" if made else "kept"))
    if st != 200 or not isinstance(d, dict) or d.get("state") not in ("pending", "approved"):
        return _fail("the server refused the enroll (HTTP %d%s)" % (st, (": " + _words(d)) if _words(d) else ""))
    forget_pass(cache)
    item = str(d.get("item") or "")
    print("state: %s" % d["state"])
    print("key: %s" % fp)
    if d["state"] == "pending":
        print("item: %s" % (item if item else "none raised (the server names no project for it)"))
        print("next: the owner approves it on that item" if item else "next: the owner approves it on the server's command line")
    else:
        print("item: none (already approved)")
        if _key is WEB_KEY:
            print("next: nothing; the web server's sign-in check uses a pass now")
        else:
            print("next: nothing; the New session form's calls use a pass now" if not board else "next: nothing; calls routed to board %s use a pass now" % board)
    return 0


def cmd_status(board: str = "") -> int:
    try:
        priv = load_private()
    except KeyProblem as e:
        print("key: none")
        print("detail: %s" % e)
        return 0
    print("key: present")
    print("fingerprint: %s" % short(fingerprint(priv)))
    tgt = _target(board)
    if isinstance(tgt, str):
        print("server: unknown (%s)" % tgt)
        return 0
    base, aud, cache, listed = tgt
    kind, pw, exp, detail = trade(priv, base, aud, listed)
    if kind == "pass":
        paths = _cache_paths(cache)
        if paths:
            _write_cache(paths[1], fingerprint(priv), aud, pw, exp)
        print("server: approved")
    elif kind == "pending":
        print("server: pending")
    else:
        print("server: unknown%s" % ((" (" + detail + ")") if detail else ""))
    return 0


def cmd_form_pass(board: str = "") -> int:
    if sys.stdout.isatty():
        return _fail("a pass is not printed to a terminal", 2)
    pw = get_board_pass(board) if board else get_pass()
    if not pw:
        return 1
    sys.stdout.write(pw + "\n")
    return 0


def main(argv: list[str]) -> int:
    verbs = {"init": cmd_init, "enroll": cmd_enroll, "status": cmd_status, "form-pass": cmd_form_pass, "forget-pass": lambda board="": (forget_pass(board), 0)[1]}
    usage = ("usage: stackshot_key.py init | enroll [--board NAME] | status [--board NAME] | form-pass [--board NAME] | forget-pass [--board NAME];"
             " --web with any of them for the web server's key")
    global _key
    _key = WEB_KEY if argv[2:].count("--web") == 1 else HOME_KEY
    if _key is WEB_KEY:
        argv = argv[:2] + [a for a in argv[2:] if a != "--web"]
    if len(argv) < 2 or argv[1] not in verbs:
        print(usage, file=sys.stderr)
        return 2
    if len(argv) == 2:
        return verbs[argv[1]]()
    if argv[1] != "init" and len(argv) == 4 and argv[2] == "--board" and re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", argv[3]):
        return verbs[argv[1]](argv[3])
    print(usage, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
