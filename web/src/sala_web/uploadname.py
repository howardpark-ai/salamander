"""The names a stored upload may have (the upload route makes them, the chat checks a reference against them). No web
framework here: chatview.py is loaded by lib/'s `python3 -I -S` scripts."""

from __future__ import annotations

import re
import unicodedata

from .appconst import UPLOAD_DIR_RE, UPLOAD_NAME_MAX_BYTES, UPLOAD_NAME_MAX_CHARS


def _safe_char(ch: str) -> bool:
    return ch in "._-" or (ch.isascii() and ch.isalnum()) or (not ch.isascii() and (ch.isalpha() or ch.isdecimal()))


def safe_upload_name(raw: str) -> str:
    """A file name made safe to store and to paste into a pane unquoted: no path part, no control character, only
    letters (non-ASCII ones too), digits, dot, dash and underscore; whitespace and every other character become an
    underscore (runs of them one), runs of dots one dot, no leading dot, 120 characters and 240 bytes at most with the
    extension kept, never empty ("file")."""
    name = unicodedata.normalize("NFC", raw or "")
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = "".join(ch if _safe_char(ch) else "_" for ch in name)
    name = re.sub(r"_{2,}", "_", re.sub(r"\.{2,}", ".", name)).lstrip(".")
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 20:  # no extension, or a tail too long to be one: cut the whole name
        stem, ext = name, ""
    else:
        ext = "." + ext
    while stem and (len(stem) + len(ext) > UPLOAD_NAME_MAX_CHARS or len((stem + ext).encode()) > UPLOAD_NAME_MAX_BYTES):
        stem = stem[:-1]
    return (stem + ext).lstrip(".") or "file"


def valid_file_ref(ref: str) -> bool:
    """"<32 hex>/<name>" with a name that safe_upload_name() could have made: nothing else is a stored file."""
    folder, sep, name = ref.partition("/")
    return bool(sep and UPLOAD_DIR_RE.fullmatch(folder) and name and safe_upload_name(name) == name
                and ".." not in name and "/" not in name)
