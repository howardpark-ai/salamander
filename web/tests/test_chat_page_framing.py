"""No other site may show the chat page in a frame: its cards are pressed (app.py, the page's Content-Security-Policy). No browser."""

from __future__ import annotations

import pytest

from test_access import env  # noqa: F401  (a fixture)
from test_first_rows import save_prefs


@pytest.mark.parametrize("path", ["/", "/chat", "/s/" + "0" * 8, "/overview", "/jobs"])
def test_the_page_names_itself_as_the_only_frame_ancestor(env, path):  # noqa: F811
    save_prefs(env, v3Advanced=True)
    page = env["client"].get(path, follow_redirects=True)   # with no chat session set, /chat goes to the root
    assert page.status_code == 200 and page.headers["content-security-policy"] == "frame-ancestors 'self'"
    if "etag" in page.headers:
        again = env["client"].get(path, headers={"If-None-Match": page.headers["etag"]})
        assert again.status_code == 304 and again.headers["content-security-policy"] == "frame-ancestors 'self'"
