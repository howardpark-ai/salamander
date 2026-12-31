"""Settings, from the environment (and the CLI flags in app.main, which override them).

Defaults follow the XDG base directories: the socket lives in $XDG_RUNTIME_DIR, uploads in $XDG_STATE_HOME, the
Anthropic Admin API key (the API spend card's) in $XDG_CONFIG_HOME/anthropic/admin-key and stackshot's client token and
server address (the board items') in $XDG_CONFIG_HOME/stackshot/, where stackshot's own client keeps them.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import sentimages as SI


# the views whose data a server may not hold yet: one word a view, so they come back one by one
MOVING_WORDS = ("schedules", "lanes", "harness", "oplog", "quota", "usage", "spend", "graphs", "jobs")
_unknown_moving: set[str] = set()


def views_moving(value: str) -> frozenset[str]:
    """SALA_VIEWS_MOVING's words (commas or spaces between them); an unknown one is logged once and ignored."""
    found = [w for w in re.split(r"[\s,]+", value.lower()) if w]
    for w in found:
        if w not in MOVING_WORDS and w not in _unknown_moving:
            _unknown_moving.add(w)
            logging.getLogger("sala_web.config").warning(
                "SALA_VIEWS_MOVING: unknown word %r ignored (known: %s)", w[:40], " ".join(MOVING_WORDS))
    return frozenset(w for w in found if w in MOVING_WORDS)


def card_on(name: str) -> bool:
    """A card's switch (SALA_LOGIN_CARD, SALA_USAGE_CARD): off unless sala's config or the environment says on."""
    return sala_setting(name, "off").lower() in ("1", "on", "yes", "true")


def config_path() -> str:
    """sala's config file: $SALA_CONFIG, else ~/.config/salamander/config."""
    return os.environ.get("SALA_CONFIG") or str(Path.home() / ".config" / "salamander" / "config")


def sala_setting(name: str, default: str = "") -> str:
    """One sala setting, the way sala reads it: the process environment wins, else the line `NAME=value` in sala's config file
    ($SALA_CONFIG, default ~/.config/salamander/config; read as text, never sourced, so a quoted value, a trailing `# note`, an
    `export ` prefix and a leading $HOME or ~ are understood and nothing else is run), else `default`. sala-web has no sala
    environment of its own, so this is how a setting written once in sala's config reaches it."""
    v = os.environ.get(name)
    if v:
        return v
    path = config_path()
    found = ""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*(?:export\s+)?" + re.escape(name) + r"=(.*)$", line.rstrip("\n"))
                if m:
                    found = _config_value(m.group(1))   # the last assignment wins, as in a sourced file
    except (OSError, UnicodeDecodeError):
        return default
    return found or default


PREFIX_RE = re.compile(r"[A-Za-z0-9._~-]+(?:/[A-Za-z0-9._~-]+)*")
PREFIX_MAX = 100
_request_prefix: contextvars.ContextVar[str | None] = contextvars.ContextVar("sala_web_request_prefix", default=None)


def path_prefix() -> str:
    """The path the app is served under behind a strip-prefix proxy, or "" (the default: served at the root). It is the prefix of the request being
    served when a trusted proxy sent one (request_prefix below), else SALA_WEB_PATH_PREFIX (`/sessions` for `https://host/sessions/`). Normalized to
    a leading "/" and no trailing one; a value with a character a path segment cannot hold is "" (off). The proxy removes it before the app sees the
    path, so no route changes: only the absolute links and redirects the app builds carry it."""
    per_request = _request_prefix.get()
    if per_request is not None:
        return per_request
    v = sala_setting("SALA_WEB_PATH_PREFIX").strip().strip("/")
    return "/" + v if v and PREFIX_RE.fullmatch(v) else ""


def on_stackshot() -> bool:
    """Whether the request is served as part of stackshot's address, which chooses the page's title ending and tab icon,
    and the installed app's and its notifications' name and icons (pagetitle.py), and nothing else:
    a trusted proxy sent the prefix with it, or the settings put sala under a path prefix beside a board
    (web/docs/spec/hosts.md)."""
    return _request_prefix.get() is not None or bool(path_prefix() and board_url())


def prefix_or(default: str) -> str:
    """The request's prefix when a trusted proxy sent one, else `default` (a value read once at startup, such as Settings.path_prefix)."""
    per_request = _request_prefix.get()
    return default if per_request is None else per_request


def header_prefix(raw: str | None) -> str | None:
    """A prefix a proxy sent in X-Forwarded-Prefix, normalized the way the setting is, or None when it is not usable: empty, over 100 characters,
    a character a path segment cannot hold, or a `.` or `..` segment."""
    if raw is None or len(raw) > PREFIX_MAX or raw.startswith("//"):
        return None
    v = raw.strip().strip("/")
    if not v or not PREFIX_RE.fullmatch(v) or any(seg in (".", "..") for seg in v.split("/")):
        return None
    return "/" + v


@contextlib.contextmanager
def request_prefix(value: str | None):
    """Make path_prefix() answer `value` (a header_prefix result) for the code run inside, in this task and the threads and tasks it starts; None
    leaves the setting in force. The previous value is restored on exit."""
    token = _request_prefix.set(value)
    try:
        yield
    finally:
        _request_prefix.reset(token)


def app_origins() -> frozenset[str]:
    """Extra origins a POST may carry besides the Host it came in on: sala's setting SALA_APP_ORIGINS, full origins (scheme, host and
    port, no path) separated by commas or spaces, lowercased. Default empty = only the Host's own origin. Read on each call."""
    return frozenset(o for o in sala_setting("SALA_APP_ORIGINS").lower().replace(",", " ").split() if o)


def _web_address(name: str) -> str:
    """A web address setting (read on each call, so no restart): the value of `name` when it is an http or https URL with a host, no space and
    no `#`, without a trailing "/"; else "" (off). Anything else, a `javascript:` link included, is never put into a page or a redirect."""
    v = sala_setting(name).strip().rstrip("/")
    return v if re.fullmatch(r"https?://[^\s/?#]+(?:/[^\s?#]*)?", v) else ""


def board_origins() -> str:
    """The origins on which the page's links to the board are paths of that origin, as one string (a space between): the origin of SALA_BOARD_URL and the
    ones SALA_BOARD_ORIGINS lists (full origins, no path, separated by commas or spaces: the address the Android app opens, where the board's pages are
    served too). The page's script (v3-rail.js) makes a board link a path only when the page itself is on one of them; on any other origin (this app's own
    address) the link keeps the configured address, since a path there would be a page of this app. Nothing in a request says which address a page was
    opened on, so this list is the setting's. Read on each call; empty when no board is set."""
    board = board_url()
    if not board:
        return ""
    own = re.match(r"https?://[^/]+", board).group(0).lower()
    extra = [o for o in sala_setting("SALA_BOARD_ORIGINS").lower().replace(",", " ").split() if re.fullmatch(r"https?://[^\s/?#]+", o)]
    return " ".join(dict.fromkeys([own, *extra]))


def board_url() -> str:
    """SALA_BOARD_URL: the address of the rail's Board group and the phone's Board tab. Empty (the default) = neither is drawn."""
    return _web_address("SALA_BOARD_URL")


def signin_check_url() -> str:
    """SALA_SIGNIN_CHECK_URL: the address of the main board's server, asked whether an address may use this server (signin_gate.py). Empty (the
    default, or a value that is not an http or https address) = nothing to ask."""
    return _web_address("SALA_SIGNIN_CHECK_URL")


def signin_board_named() -> bool:
    """SALA_SIGNIN_CHECK_URL holds a value: the board server's answer decides who may use this server (signin_gate.py), and this server's own lists
    are not read. The value as written, so one that is not an address refuses everyone rather than going back to the lists."""
    return bool(sala_setting("SALA_SIGNIN_CHECK_URL").strip())


def redirect_old_address_to() -> str:
    """SALA_REDIRECT_OLD_ADDRESS_TO: the base URL a page request on the old direct address is sent to, as <base>/sessions<path> (old_address.py).
    Empty (the default) = no redirect."""
    return _web_address("SALA_REDIRECT_OLD_ADDRESS_TO")


def _config_value(raw: str) -> str:
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        val = raw[1:end] if end > 0 else raw[1:]
    else:
        val = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    home = str(Path.home())
    if val.startswith("~/") or val == "~":
        val = home + val[1:]
    return val.replace("${HOME}", home).replace("$HOME", home)


# The tmux session of the Shell drawer: a plain login bash on this box, never a Claude pane. It is not a Claude session, so
# every list, the registry and the revive logic ignore it. The name is sala's setting SALA_SHELL_SESSION (default sala-shell),
# read the same way sala reads it: from the environment, else from sala's config file. The web UI gets it from /api/config.
SHELL_SESSION = sala_setting("SALA_SHELL_SESSION", "sala-shell")


def brand_suffix() -> str:
    """What follows "salamander" in the page's title bar: sala's setting SALA_BRAND_SUFFIX, one line of at most 40 characters;
    "" (the default) shows "salamander" alone. Read on each call, so a changed config line shows at the next page load."""
    return " ".join(sala_setting("SALA_BRAND_SUFFIX").split())[:40]


def log_dir() -> Path:
    """Where `sala op` writes an operation's log: sala's setting SALA_LOG_DIR (the environment, else the line in sala's config file; default
    ~/.claude). A relative folder is under $HOME (the CLI does the same, lib/common.sh), never under this process's working directory.
    Read on each call, so a folder changed in the config is followed at the next request, as the CLI follows it at the next post."""
    return Path.home() / (sala_setting("SALA_LOG_DIR") or ".claude")


def help_session() -> str:
    """The session the overview's Get Help chip opens: sala's setting SALA_HELP_SESSION, one session name (letters, digits, dot,
    underscore, dash; at most 64); the capture (chatcapture.chat_transcript) also takes the session's registry id or a unique prefix of it. "" (the default, and any other value) = the page shows no Get Help chip. Read on each call."""
    v = sala_setting("SALA_HELP_SESSION").strip()
    return v if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", v) else ""


def said_vouch() -> bool:
    """Whether sala-web vouches the owner's typed messages to the board (vouch.py): sala's setting SALA_WEB_SAID_VOUCH. On by default; "0", "off", "no" or
    "false" turns it off. Read on each cycle, so a changed config line takes effect without a restart."""
    return sala_setting("SALA_WEB_SAID_VOUCH").strip().lower() not in ("0", "off", "no", "false")


SESSION_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def chat_session() -> str:
    """The one session that is the owner's chat: sala's setting SALA_CHAT_SESSION, one session name (letters, digits, dot, underscore,
    dash; at most 64). "" (the default, and any other value) = nothing is configured: no entry, no strip, and /chat opens the main page. Read on each call."""
    v = sala_setting("SALA_CHAT_SESSION").strip()
    return v if SESSION_NAME_RE.fullmatch(v) else ""


# the longest name the page's profile sheet takes (routes_profile.py): what the phone header's pill shows whole beside the avatar
PROFILE_NAME_MAX = 10


def profile_dir() -> Path:
    """The folder `profile` beside sala's config file: what the owner set for the chat session on the page (profile.py writes it)."""
    return Path(config_path()).parent / "profile"


def profile_state(key: str) -> dict:
    """The stored profile under `key` (profile.py `chat_of`: `profile/<key>.json`); {} when there is none or it cannot be read."""
    if not key:
        return {}
    try:
        doc = json.loads((profile_dir() / f"{key}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def default_chat_name() -> str:
    """The chat session's name when the page set none: sala's setting SALA_CHAT_NAME (one line of at most 40 characters), else the part of the
    session's name after its last hyphen, capitalized ("" when no session is configured)."""
    v = " ".join(sala_setting("SALA_CHAT_NAME").split())[:40]
    if v:
        return v
    last = chat_session().rsplit("-", 1)[-1]
    return last[:1].upper() + last[1:]


AVATAR_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg"}


def avatars() -> dict[str, tuple[Path, int]]:
    """The sessions that have a picture of their own: a file `<session name>.svg` (or .png, .webp, .jpg) in the folder `avatars` beside sala's
    config file; of two for one session the newer counts. Each with its file's change time. Read on each call, so a picture put there or
    changed shows at the next page load, with no restart."""
    found: dict[str, tuple[Path, int]] = {}
    try:
        for p in (Path(config_path()).parent / "avatars").iterdir():
            if p.suffix in AVATAR_TYPES and SESSION_NAME_RE.fullmatch(p.stem) and p.is_file():
                at = p.stat().st_mtime_ns
                if p.stem not in found or at > found[p.stem][1]:
                    found[p.stem] = (p, at)
    except OSError:
        pass
    return found


def owner_name() -> str:
    """What the page's own text and the words it queues call the human running this machine: sala's setting SALA_OWNER_NAME
    (default "the owner"; one line of at most 40 characters). Read on each call, like brand_suffix."""
    return " ".join(sala_setting("SALA_OWNER_NAME").split())[:40] or "the owner"


def _runtime_dir() -> Path:
    v = os.environ.get("XDG_RUNTIME_DIR")
    return Path(v) if v else Path(f"/run/user/{os.getuid()}")


def _config_home() -> Path:
    v = os.environ.get("XDG_CONFIG_HOME")
    return Path(v) if v else Path.home() / ".config"


def _stackshot_client_in(d: Path) -> Path:
    """The client under stackshot's checkout <d>: stackshot/fleet/client.py, or client.py in the root of a checkout from before the
    package (stackshot leaves a forwarder there until Sun Nov 22nd 2026; lib/stackshot-path.sh is the shell side of this)."""
    new = d / "stackshot" / "fleet" / "client.py"
    old = d / "client.py"
    return old if old.is_file() and not new.is_file() else new


def _stackshot_get_cmd(*args: str) -> list[str]:
    """`python3 <stackshot client.py> <args>` under SALA_STACKSHOT_DIR (unset: ~/stackshot; set empty: no stackshot, no command)."""
    d = os.environ.get("SALA_STACKSHOT_DIR")
    if d is None:
        d = str(Path.home() / "stackshot")
    return ["python3", str(_stackshot_client_in(Path(d).expanduser())), *args] if d else []


def _projects_cmd() -> list[str]:
    """The project record command the New session form reads: SALA_WEB_PROJECTS_CMD, else `python3 <client.py> get projects --scope all`
    (the same stackshot directory as the roles command; empty when SALA_STACKSHOT_DIR is empty, then the form scans the pages checkout)."""
    explicit = os.environ.get("SALA_WEB_PROJECTS_CMD", "").split()
    return explicit or _stackshot_get_cmd("get", "projects", "--scope", "all")


def _roles_cmd() -> list[str]:
    """The roles command: SALA_WEB_ROLES_CMD, else `python3 <stackshot dir>/stackshot/fleet/client.py get roles`
    (`<stackshot dir>/client.py` on a checkout from before stackshot's package). The directory is sala's knob
    SALA_STACKSHOT_DIR (read from the environment, as every setting here): unset it is ~/stackshot, the same default
    every other stackshot command in sala uses; set empty there is no stackshot on this box and no command (the overview then
    says so in rolesError and shows the sessions without roles)."""
    explicit = os.environ.get("SALA_WEB_ROLES_CMD", "").split()
    if explicit:
        return explicit
    d = os.environ.get("SALA_STACKSHOT_DIR")
    if d is None:
        d = str(Path.home() / "stackshot")
    return ["python3", str(_stackshot_client_in(Path(d).expanduser())), "get", "roles"] if d else []


def _roster_cmd() -> list[str]:
    """The roster command the Overview's Board column reads: SALA_WEB_ROSTER_CMD, else `python3 <client.py> get roster` (the same
    stackshot directory as the roles command; empty when SALA_STACKSHOT_DIR is empty)."""
    explicit = os.environ.get("SALA_WEB_ROSTER_CMD", "").split()
    return explicit or _stackshot_get_cmd("get", "roster")


def _job_records_cmd() -> list[str]:
    """The command the Jobs page reads the job records with (jobrecords.py): SALA_WEB_JOB_RECORDS_CMD (set empty: no records), else
    `python3 <client.py> get jobs --all`; empty when this box has no stackshot client."""
    explicit = os.environ.get("SALA_WEB_JOB_RECORDS_CMD")
    if explicit is not None:
        return explicit.split()
    argv = _stackshot_get_cmd("get", "jobs", "--all")
    return argv if argv and os.path.isfile(argv[1]) else []


def _state_home() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return Path(v) if v else Path.home() / ".local" / "state"


def _stackshot_toml() -> dict:
    """stackshot's own settings file, $XDG_CONFIG_HOME/stackshot/stackshot.toml, as a dict; {} when it is not there or does
    not parse. Read for where its pages checkout is and which directories hold pages (the New session form's project
    list comes from the same files stackshot's pages.py checks a key against)."""
    import tomllib
    try:
        with open(_config_home() / "stackshot" / "stackshot.toml", "rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return {}


def _stackshot_web() -> str:
    """The board's web address, where an item's page is linked (<this>/items/<id>): SALA_WEB_STACKSHOT_WEB when the variable is
    set (empty means no link), else the board_url of stackshot's own settings file ([instance]), else "" (no link: the item is
    shown without one)."""
    v = os.environ.get("SALA_WEB_STACKSHOT_WEB")
    if v is None:
        v = (_stackshot_toml().get("instance") or {}).get("board_url") or ""
    return str(v).strip().rstrip("/")


def _home_board() -> str:
    """The home board's name, the name of a bare item id of this machine's own board: SALA_WEB_HOME_BOARD, else the
    last path segment of stackshot's board_url ([instance]; `https://host/home` is `home`), else the instance's name, else ""."""
    v = os.environ.get("SALA_WEB_HOME_BOARD")
    if v is not None:
        return v.strip()
    inst = _stackshot_toml().get("instance") or {}
    seg = str(inst.get("board_url") or "").strip().rstrip("/").rsplit("/", 1)[-1]
    if seg and "." not in seg and ":" not in seg:   # a bare host (`https://board.example`) has no board segment
        return seg
    return str(inst.get("name") or "").strip()


home_board_name = _home_board   # the name sala gives a bare item id of this machine's own board when the machine reads more than one


def _brain_dir() -> Path | None:
    """The pages checkout (the brain mirror): SALA_WEB_BRAIN_DIR, else stackshot's own [paths] brain, else sala's setting
    SALA_BRAIN_DIR; None when none of them names one (the project list is then empty, with that reason)."""
    v = os.environ.get("SALA_WEB_BRAIN_DIR")
    if v:
        return Path(v).expanduser()
    brain = (_stackshot_toml().get("paths") or {}).get("brain") or sala_setting("SALA_BRAIN_DIR")
    return Path(str(brain)).expanduser() if brain else None


def _page_dirs() -> list[str]:
    v = os.environ.get("SALA_WEB_PAGE_DIRS")
    if v:
        return v.replace(",", " ").split()
    dirs = (_stackshot_toml().get("pages") or {}).get("dirs")
    if isinstance(dirs, list) and dirs and all(isinstance(d, str) and d for d in dirs):
        return list(dirs)
    return sala_setting("SALA_PAGE_DIRS", "projects").replace(",", " ").split() or ["projects"]   # sala's own line, default projects


def _stackshot_path(key: str) -> Path | None:
    """One path of stackshot's own settings file ([paths] `key`), with a leading ~ expanded; None when it names none."""
    v = (_stackshot_toml().get("paths") or {}).get(key)
    return Path(str(v)).expanduser() if v else None


def _stackshot_state() -> Path:
    """Where stackshot writes what it knows for itself (site/versions.json, clients/fleet/): SALA_WEB_STACKSHOT_STATE,
    else stackshot's own [paths] state, else $XDG_STATE_HOME/stackshot. The Machines tab reads these files and never writes them."""
    v = os.environ.get("SALA_WEB_STACKSHOT_STATE")
    return Path(v).expanduser() if v else (_stackshot_path("state") or _state_home() / "stackshot")


def _fleet_names_file() -> Path | None:
    """The fleet's names file (os hostname, fleet name, board letter): SALA_WEB_FLEET_NAMES, else stackshot's [paths] fleet_names; None for neither."""
    v = os.environ.get("SALA_WEB_FLEET_NAMES")
    return Path(v).expanduser() if v else _stackshot_path("fleet_names")


def _follow_machines_file() -> Path | None:
    """The list of machines that follow the coordinator (machine-follow's machines.toml): SALA_WEB_MACHINE_FOLLOW_MACHINES, else
    claude/machine-follow/machines.toml beside the folder that holds the fleet names file; None when neither names a place."""
    v = os.environ.get("SALA_WEB_MACHINE_FOLLOW_MACHINES")
    if v:
        return Path(v).expanduser()
    names = _fleet_names_file()
    return names.parent / "claude" / "machine-follow" / "machines.toml" if names else None


def _heartbeat_state_dir() -> Path | None:
    """The live store the heartbeat writes (sala's setting SALA_HEARTBEAT_STATE_DIR); None when unset. Read-only here."""
    v = sala_setting("SALA_HEARTBEAT_STATE_DIR")
    return Path(v).expanduser() if v else None


def _follow_state_dir() -> Path:
    """Where machine-follow records each machine's last follow (<host>.json): SALA_WEB_MACHINE_FOLLOW_STATE, else $XDG_STATE_HOME/machine-follow."""
    v = os.environ.get("SALA_WEB_MACHINE_FOLLOW_STATE")
    return Path(v).expanduser() if v else _state_home() / "machine-follow"


def _machine_health_dir() -> Path:
    """Where lib/machinehealth.py keeps each machine's readings: SALA_WEB_MACHINE_HEALTH_DIR, else sala's
    SALA_MACHINE_HEALTH_DIR, else $XDG_STATE_HOME/machine-health."""
    v = _web_setting("SALA_WEB_MACHINE_HEALTH_DIR") or sala_setting("SALA_MACHINE_HEALTH_DIR")
    return Path(v).expanduser() if v else _state_home() / "machine-health"


def _machine_readings_file() -> Path | None:
    """The machine readings file (lib/machinereadings.py): SALA_WEB_MACHINE_READINGS; None when unset."""
    v = _web_setting("SALA_WEB_MACHINE_READINGS")
    return Path(v).expanduser() if v else None


def _web_setting(name: str) -> str:
    """A path setting of the web UI's own: `name` in the environment, else `name` in sala's config file (sala_setting),
    else empty."""
    return os.environ.get(name) or sala_setting(name)


def board_items_period(default: float) -> float:
    """SALA_WEB_BOARD_ITEMS_PERIOD (environment, else sala's config file): the seconds between two rounds of board item
    reads (board.py). `default` when it is unset or not a number of at least 60."""
    try:
        v = float(_web_setting("SALA_WEB_BOARD_ITEMS_PERIOD"))
    except ValueError:
        return default
    return v if v >= 60 else default


def _optional_path(name: str) -> Path | None:
    v = os.environ.get(name, "").strip()
    return Path(v) if v else None


def web_state_dir() -> Path:
    """sala-web's state folder (the read markers, the saved usage answers)."""
    return Path(_web_setting("SALA_WEB_STATE_DIR") or _state_home() / "sala-web")


SCREEN_ROLE = "screen"


def web_role() -> str:
    """SALA_WEB_ROLE: "" (the default, the whole app) or "screen" (screenrole.py). Any other word stops the start: a screen machine with a
    misspelt one would come up as the whole app."""
    role = _web_setting("SALA_WEB_ROLE").strip()
    if role not in ("", SCREEN_ROLE):
        raise ValueError(f'SALA_WEB_ROLE is "screen" or unset, not {role!r}')
    return role


@dataclass
class Settings:
    # SALA_WEB_SOCKET pins the socket path. Under socket activation the
    # path is the socket unit's ListenStream=, which install.sh --web writes from the same setting.
    socket: Path = field(default_factory=lambda: Path(
        _web_setting("SALA_WEB_SOCKET") or _runtime_dir() / "sala-web" / "sala-web.sock"))
    state_dir: Path = field(default_factory=web_state_dir)
    role: str = field(default_factory=web_role)
    # THE OLD SOCKET PATHS, kept working for one release after the units were renamed (web/docs/renamed-units.md): at start
    # each is made a symlink to the socket it stands for, when its parent directory exists. install.sh --web and deploy.sh
    # set them (a drop-in of sala-web.service) on an install that ran the units under their old name; unset = nothing.
    compat_socket: Path | None = field(default_factory=lambda: _optional_path("SALA_WEB_COMPAT_SOCKET"))
    compat_ttyd_socket: Path | None = field(default_factory=lambda: _optional_path("SALA_WEB_COMPAT_TTYD_SOCKET"))
    # where sala-web-ttyd.service listens (its --interface); the target of the old ttyd socket's link
    ttyd_socket: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_TTYD_SOCKET") or _runtime_dir() / "sala-web-ttyd" / "ttyd.sock"))
    claude_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_CLAUDE_DIR") or Path.home() / ".claude"))
    # where `sala op` writes an operation's log (salamander-op-<id>.log, lib/op.sh, oplog.py). None (the default) = sala's own SALA_LOG_DIR, read
    # on each request (log_dir() below), so a folder changed in sala's config is followed by the running service, as the CLI follows it on each
    # post; a path here (tests) fixes it.
    log_dir: Path | None = None
    # the views that show one sentence in place of data this server does not hold yet (SALA_VIEWS_MOVING)
    moving: frozenset[str] = field(default_factory=lambda: views_moving(sala_setting("SALA_VIEWS_MOVING")))
    # tmux -L <name>; empty means the default server. Tests point this at a private server.
    tmux_socket_name: str = field(default_factory=lambda: os.environ.get("SALA_WEB_TMUX_SOCKET", ""))
    roles_cmd: list[str] = field(default_factory=_roles_cmd)
    roles_ttl: float = 30.0
    roster_cmd: list[str] = field(default_factory=_roster_cmd)   # each agent's own board, for the Overview's Board column
    roster_ttl: float = 30.0
    projects_cmd: list[str] = field(default_factory=_projects_cmd)   # the New session form's project list (stackshot's project record)
    # sala's record of the model and effort a session is relaunched on (salamander lib/common.sh "models"): one
    # "<tmux session>\t<model>\t<effort or ->" row per session with a model of its own; read-only here
    sala_models: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_SALA_MODELS") or _state_home() / "salamander" / "models.tsv"))
    terminal_url: str = field(default_factory=lambda: os.environ.get(
        "SALA_WEB_TERMINAL_URL", path_prefix() + "/tty/?arg="))   # an explicit value is kept; the default follows the request's prefix (app.py /api/config)  # ttyd behind the same host and Access app (under the path prefix, when one is set)
    path_prefix: str = field(default_factory=path_prefix)   # SALA_WEB_PATH_PREFIX, read once: "" or "/sessions"
    max_upload_bytes: int = 20 * 1024 * 1024   # an image
    # any other file: streamed to disk, refused past this size or when it would leave under min_free_bytes free
    max_file_upload_bytes: int = 500 * 1024 * 1024
    min_free_bytes: int = 2 * 1024 * 1024 * 1024
    # the places an image a session sends (SendUserFile) may be read from, and its size cap (sentimages.py): the home
    # directory and Claude Code's scratch directory /tmp/claude-<uid>; SALA_WEB_IMAGE_ROOTS overrides with a
    # colon-separated list (the tests point it at a temporary directory)
    image_roots: list[Path] = field(default_factory=SI.served_roots)
    max_sent_image_bytes: int = SI.MAX_BYTES
    # the API spend card (metered and sdk lanes) reads the Admin API with this key. The promotional credit's anchor
    # file (sala-web/credit.json, SALA_WEB_CREDIT_CONFIG) is no longer read
    admin_key: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_ADMIN_KEY") or _config_home() / "anthropic" / "admin-key"))
    # THE BOARD: each session's open stackshot items, read from stackshot's client API with this machine's
    # token (board.py). The files are stackshot's own, as its client.py reads them (the same user as sala-web): the token
    # is read at each refresh and only ever sent as the Authorization header; the address file holds the server's URL
    # (STACKSHOT_URL in the environment overrides it, as for stackshot's client). The web address is where an item's
    # page is linked (/items/<id>).
    stackshot_token: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_STACKSHOT_TOKEN") or _config_home() / "stackshot" / "client.token"))
    stackshot_url: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_STACKSHOT_URL") or _config_home() / "stackshot" / "client.url"))
    stackshot_web: str = field(default_factory=_stackshot_web)
    home_board: str = field(default_factory=_home_board)   # the home board's name: what a bare item id of this machine's own board is named
    # THE NEW SESSION FORM (spawn.py): the one write to sala. `sala op spawn …` is run as an argv list (the
    # program found on PATH, else sala's own install places); the project list is read from the pages under stackshot's
    # pages checkout (stackshot.toml [paths] brain, [pages] dirs; read-only, names and titles); the queued operation's state
    # from sala's own marker under its state directory (ops/<id>.op, read-only). The mandate files the form writes live
    # under state_dir/mandates/.
    sala_cmd: list[str] = field(default_factory=lambda: os.environ.get("SALA_WEB_SALA_CMD", "").split() or ["sala"])
    sala_state_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("SALA_WEB_SALA_STATE") or _state_home() / "salamander"))
    brain_dir: Path | None = field(default_factory=_brain_dir)
    # THE HARNESS PAGE (harness.py): the catalog file another program writes, read-only; empty = harness.DEFAULT_PATH
    harness_catalog: str = field(default_factory=lambda: _web_setting("SALA_HARNESS_CATALOG"))
    page_dirs: list[str] = field(default_factory=_page_dirs)
    # THE MACHINES TAB (machines.py): files other programs write, read-only here. stackshot's state folder holds the machines'
    # versions; the fleet names file and machine-follow's list and records say which machines there are and how each
    # one stays current. Nothing is asked of GitHub, ssh or a machine: the tab shows the last reading, with its age.
    stackshot_state: Path = field(default_factory=_stackshot_state)
    fleet_names_file: Path | None = field(default_factory=_fleet_names_file)
    follow_machines_file: Path | None = field(default_factory=_follow_machines_file)
    follow_state_dir: Path = field(default_factory=_follow_state_dir)
    # sala's live heartbeat store (SALA_HEARTBEAT_STATE_DIR): <dir>/<letter>/machines.json is the list's online and versions readings. None when unset.
    heartbeat_state_dir: Path | None = field(default_factory=lambda: _heartbeat_state_dir())
    machine_health_dir: Path = field(default_factory=lambda: _machine_health_dir())
    # a collector's readings of the machines, a JSON file of schema 1 (machines.py). None when unset.
    machine_readings_file: Path | None = field(default_factory=lambda: _machine_readings_file())

    @property
    def uploads_dir(self) -> Path:
        return self.state_dir / "uploads"

    @property
    def outbox_dir(self) -> Path:
        """Where the outbox keeps the messages sent from the pages, one file a session (outbox.py): sala-web's own state, mode 700."""
        return self.state_dir / "outbox"

    @property
    def sleep_dir(self) -> Path:
        """Where sala keeps its sleeping markers, one file a sleeping session named by its conversation id (SALA_SLEEP_DIR, default
        <sala state>/sleeping; sala's common.sh, THE SLEEPING SESSIONS). Read-only here."""
        return Path(sala_setting("SALA_SLEEP_DIR") or self.sala_state_dir / "sleeping")

    @property
    def pane_map(self) -> Path:
        """sala's pane map (SALA_SIDECAR, default <sala state>/pane-map.tsv): tmux session, conversation id, name, cwd, tab-separated. Read-only here."""
        return Path(sala_setting("SALA_SIDECAR") or self.sala_state_dir / "pane-map.tsv")

    @property
    def mandates_dir(self) -> Path:
        return self.state_dir / "mandates"

    @property
    def sessions_dir(self) -> Path:
        return self.claude_dir / "sessions"

    @property
    def projects_dir(self) -> Path:
        return self.claude_dir / "projects"
