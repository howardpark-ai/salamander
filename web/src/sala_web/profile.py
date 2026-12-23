"""The chat session's picture and name as the owner set them on the page (routes_profile.py; the sheet is static/v3-profile.js).

Kept in the folder `profile` beside sala's config file (config.profile_dir): `<key>.json`, the key being the chat session's registry id, which a
rename keeps (chat_of; SALA_CHAT_SESSION itself where the registry has no row), holds the name, the picture shown now,
the one before it (one step back) and when the picture last changed; uploaded pictures are files of random name beside it. A picture a person
put in `avatars/` by hand (config.avatars) is never written, moved or deleted here: the state calls it "hand". Of an upload (or its removal) and
a hand-placed file the newer one shows, and with the upload removed the hand-placed file shows again: the letter is for a session with neither.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
from pathlib import Path

from PIL import Image, ImageOps

from . import sessionref as SR
from . import sessions as S
from .config import PROFILE_NAME_MAX, avatars, chat_session, default_chat_name, profile_dir, profile_state

log = logging.getLogger("sala_web")

SIDE = 512                  # the stored picture's width and height
MAX_PIXELS = 40_000_000     # a picture of more is refused before it is decoded
UPLOAD_RE = re.compile(r"up:([0-9a-f]{32}\.jpg)")
_UNSEEN = {0x115F, 0x1160, 0x2800, 0x3164, 0xFFA0}   # fillers and the blank braille pattern: letters or symbols that draw nothing
_lock = threading.Lock()    # one change at a time: each reads the state, then writes it


def normalize_picture(data: bytes) -> bytes:
    """`data` (a JPEG, PNG or WebP) decoded and encoded again as a 512 px square JPEG, turned as its orientation says, with nothing else of
    the file kept (no place, no camera). ValueError for anything that does not decode as one of the three."""
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as im:
            if im.width * im.height > MAX_PIXELS:
                raise ValueError("too many pixels")
            turned = ImageOps.exif_transpose(im).convert("RGBA")
    except ValueError:
        raise
    except Exception as e:  # a broken file fails in many ways (OSError, SyntaxError, a decompression bomb's own error)
        raise ValueError("not a picture") from e
    flat = Image.new("RGB", turned.size, (255, 255, 255))   # a new image: it carries no metadata of the upload
    flat.paste(turned, mask=turned.getchannel("A"))
    out = io.BytesIO()
    ImageOps.fit(flat, (SIDE, SIDE), Image.Resampling.LANCZOS).save(out, "JPEG", quality=90)
    return out.getvalue()


def clean_name(value: object) -> str:
    """A name from the sheet: one line, trimmed, at most PROFILE_NAME_MAX characters; "" means the default. ValueError for anything else."""
    if not isinstance(value, str):
        raise ValueError("the name must be text")
    name = " ".join(unicodedata.normalize("NFC", value).split())
    if name and all(ord(c) in _UNSEEN or unicodedata.category(c)[0] in "CMZ" for c in name):
        raise ValueError("the name is empty")
    if any(unicodedata.category(c).startswith("C") for c in name):
        raise ValueError("the name has a character that cannot be shown")
    if len(name) > PROFILE_NAME_MAX:
        raise ValueError(f"the name can have at most {PROFILE_NAME_MAX} characters")
    return name


def chat_of(registry: Path) -> tuple[str, str]:
    """SALA_CHAT_SESSION (a name, an id or an old name) resolved to (the key its profile is kept under, the name it has now): the registry id
    and the row's name, else the setting for both; ("", "") with no chat session. The pictures on the page go by that name."""
    ref = chat_session()
    row = SR.find(S.load_registry_rows(registry), ref) if ref else None
    return (row["id"], row.get("name") or ref) if row else (ref, ref)


def chat_name(registry: Path) -> str:
    """The name the chat session's entry calls it: the one set on the page's profile sheet, else default_chat_name(). Read on each call."""
    v = profile_state(chat_of(registry)[0]).get("name")
    if isinstance(v, str) and v.strip():
        return " ".join(v.split())[:PROFILE_NAME_MAX]
    return default_chat_name()


def _load(key: str) -> dict:
    """The stored profile, without a picture entry that is neither text nor null (a file edited by hand)."""
    return {k: v for k, v in profile_state(key).items() if k not in ("current", "previous") or v is None or isinstance(v, str)}


def _or_hand(ref: str | None, hand: tuple[Path, int] | None) -> str | None:
    """A stored picture entry as it shows: no upload means the hand-placed file, where there is one."""
    return ref or ("hand" if hand else None)


def _shown(state: dict, hand: tuple[Path, int] | None) -> str | None:
    """The picture on the page: the state's, unless a hand-placed file is newer than its last change; None = the letter."""
    at = state.get("at")
    if isinstance(at, int) and (hand is None or hand[1] <= at):
        return _or_hand(state.get("current"), hand)
    return "hand" if hand else None


def _file_of(ref: str | None, hand: tuple[Path, int] | None) -> tuple[Path, int] | None:
    if ref is None:
        return None
    m = UPLOAD_RE.fullmatch(str(ref))
    if m:
        path = profile_dir() / m.group(1)
        try:
            return path, path.stat().st_mtime_ns
        except OSError:
            return hand   # the upload's file is gone: what a person placed, if anything
    return hand


def faces(registry: Path) -> dict[str, tuple[Path, int]]:
    """config.avatars() with the chat session's entry as its profile has it."""
    found = avatars()
    key, label = chat_of(registry)
    if not key:
        return found
    hand = found.get(label)
    picture = _file_of(_shown(_load(key), hand), hand)
    if picture:
        found[label] = picture
    else:
        found.pop(label, None)
    return found


def _now(registry: Path) -> tuple[str, dict, tuple[Path, int] | None]:
    """The chat session's key, its stored state and its hand-placed picture."""
    key, label = chat_of(registry)
    return key, _load(key), avatars().get(label)


def doc(registry: Path) -> dict:
    """What the sheet shows."""
    key, state, hand = _now(registry)
    shown = _shown(state, hand)
    custom = state.get("name")
    return {"ok": True, "name": chat_name(registry), "custom": custom if isinstance(custom, str) else "", "defaultName": default_chat_name(),
            "nameMax": PROFILE_NAME_MAX, "removable": shown not in (None, "hand"), "canBack": _can_back(state, hand, shown)}


def _can_back(state: dict, hand: tuple[Path, int] | None, shown: str | None) -> bool:
    return "previous" in state and _or_hand(state["previous"], hand) != shown


def _write_state(key: str, old: dict, new: dict) -> None:
    """The new state in place of the old, then the uploads only the old one named are removed. An OSError leaves the old state and no new file."""
    folder = profile_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = folder / f".{key}.{secrets.token_hex(4)}.part"
    try:
        part.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        os.replace(part, folder / f"{key}.json")
    finally:
        part.unlink(missing_ok=True)   # gone already when the replace happened
    kept = {new.get("current"), new.get("previous")}
    for ref in {old.get("current"), old.get("previous")} - kept:
        if m := UPLOAD_RE.fullmatch(str(ref)):
            with contextlib.suppress(OSError):   # the change is saved: a left-over file does not undo it
                (folder / m.group(1)).unlink(missing_ok=True)


def set_picture(jpeg: bytes, registry: Path) -> None:
    with _lock:
        key, state, hand = _now(registry)
        folder = profile_dir()
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        upload = f"{secrets.token_hex(16)}.jpg"
        at = max(time.time_ns(), hand[1] + 1 if hand else 0)   # an upload shows even beside a file dated in the future
        try:
            (folder / upload).write_bytes(jpeg)
            _write_state(key, state, {**state, "previous": _shown(state, hand), "current": f"up:{upload}", "at": at})
        except OSError:
            (folder / upload).unlink(missing_ok=True)
            raise
    log.info("profile: picture saved session=%s bytes=%d", key, len(jpeg))


def remove_picture(registry: Path) -> None:
    with _lock:
        key, state, hand = _now(registry)
        shown = _shown(state, hand)
        if shown in (None, "hand"):   # nothing the page put there
            return
        _write_state(key, state, {**state, "previous": shown, "current": None, "at": max(time.time_ns(), hand[1] + 1 if hand else 0)})
    log.info("profile: picture removed session=%s", key)


def previous_picture(registry: Path) -> bool:
    """One step back: the previous picture and the shown one change places. False when there is nothing to go back to."""
    with _lock:
        key, state, hand = _now(registry)
        shown = _shown(state, hand)
        if not _can_back(state, hand, shown):
            return False
        _write_state(key, state, {**state, "previous": shown, "current": state["previous"], "at": max(time.time_ns(), hand[1] + 1 if hand else 0)})
    log.info("profile: picture put back session=%s", key)
    return True


def set_name(name: str, registry: Path) -> None:
    """`name` as clean_name gave it; "" goes back to the default."""
    with _lock:
        key, state, _ = _now(registry)
        new = {k: v for k, v in state.items() if k != "name"}
        if name:
            new["name"] = name
        _write_state(key, state, new)
    log.info("profile: name %s session=%s", f"saved ({len(name)} characters)" if name else "put back to the default", key)
