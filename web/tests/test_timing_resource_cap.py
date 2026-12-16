"""The recorder's resource cap leaves room for the page's own files and the api calls after them.

The page names about seventy files under static/ in index.html, and the recorder counts each as a resource before the first api
call. A cap that sat just above that count lost api/sessions once two files were added (the login card's script and stylesheet),
and each file added later would do it again. This holds the cap above the files named in index.html plus a margin for the api
calls that follow them.

Pure text: no server, no browser.
"""

from __future__ import annotations

import re

from sala_web.app import STATIC

API_MARGIN = 60  # the api calls, the manifest and the worker the page makes after its files, with room for a poll or two


def test_the_resource_cap_has_room_after_the_pages_own_files():
    cap = int(re.search(r"const RESOURCE_CAP = (\d+);", (STATIC / "timing-debug.js").read_text(encoding="utf-8")).group(1))
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    files = len(set(re.findall(r'(?:src|href)="(static/[^"?]+)', html)))
    assert files > 50, files
    assert cap >= files + API_MARGIN, (cap, files)
