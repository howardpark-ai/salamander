"""What an open page compares to know whether it must reload: two versions made from the CONTENT of the page's own files.

The page is everything under static/: the HTML shells (index.html, terminal.html), the scripts, the vendor files, the fonts and
icons, the manifest and the service worker. Its version (`page`) is a hash of those files' bytes and paths, the style sheets
(*.css) left out. A page that finds the server's `page` differs from the one it was served shows the "Reload" strip; the same
files give the same version, whatever their modification times and whichever commit the server runs, so a release that restarts
the server and changes nothing the browser loads shows nothing.

The style sheets have their own version (`styles`): a change there is applied to the open page by swapping the sheets' links in
place (app.js swapStyles), with no reload, so it never moves `page`. A `<style>` block inside index.html or terminal.html is part of
that HTML file, so it counts as the page.

A page's HTML names each script, style sheet, font and icon by that file's OWN version (`stamp`), so a release gives a new address
only to the files it changed. A browser keeps a file asked for by the version of what it holds now (`current`) without checking again.

A file is hashed once and again only when its size or modification time changes (the time is only the cache's key, never part of the
version), so a call costs one stat per file.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

STYLE_SUFFIX = ".css"
DIGITS = 12
SET_SUFFIXES = (".js", STYLE_SUFFIX)   # app.js asks for these by the version of their whole set too
KEPT_SUFFIXES = (*SET_SUFFIXES, ".woff2", ".png", ".svg")
_ADDRESS = re.compile(r"(static/([\w./-]+)\?v=)\{\{s?v\}\}")

# (path, size, mtime_ns) -> the file's sha256 hex: a file is read again only when it changed
_hashes: dict[tuple[str, int, int], str] = {}


def _file_hash(p: Path, st) -> str:
    key = (str(p), st.st_size, st.st_mtime_ns)
    h = _hashes.get(key)
    if h is None:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        if len(_hashes) > 4096:   # a bound only: a tree has a few dozen files
            _hashes.clear()
        _hashes[key] = h
    return h


def file_version(root: Path, rel: str) -> str:
    """One file's version, a short hex digest of its content; "" when `root` has no such file."""
    p = root / rel
    try:
        return _file_hash(p, p.stat())[:DIGITS]
    except OSError:
        return ""


def stamp(root: Path, html: str) -> str:
    """The page with each `static/<file>?v={{v}}` (or `{{sv}}`) given that file's own version. A name with no file keeps its placeholder."""
    return _ADDRESS.sub(lambda m: m[1] + v if (v := file_version(root, m[2])) else m[0], html)


def current(root: Path, rel: str, asked: str) -> bool:
    """Whether `asked` is a version of what the file `rel` holds now: its own, or, for a script or style sheet, its whole set's
    (page or styles, which moves whenever any file of the set does: app.js asks by that one when it swaps sheets or loads a script)."""
    suffix = Path(rel).suffix
    if suffix not in KEPT_SUFFIXES or not asked:
        return False
    return asked == file_version(root, rel) or (suffix in SET_SUFFIXES and asked == versions(root)[suffix == STYLE_SUFFIX])


def versions(root: Path) -> tuple[str, str]:
    """(page, styles) of the files under `root`: each a short hex digest of the files' relative paths and contents."""
    page, styles = hashlib.sha256(), hashlib.sha256()
    for p in sorted(root.rglob("*")):
        try:
            if not p.is_file():
                continue
            h = _file_hash(p, p.stat())
        except OSError:   # a file removed between the listing and the read (a deploy in progress): the next call sees the new tree
            continue
        d = styles if p.suffix == STYLE_SUFFIX else page
        d.update(p.relative_to(root).as_posix().encode() + b"\0" + h.encode() + b"\n")
    return page.hexdigest()[:DIGITS], styles.hexdigest()[:DIGITS]
