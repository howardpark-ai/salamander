"""The sidebar in a headless Chromium (skipped when none is installed; GitHub CI runs it): inside the Android app, whose WebView user agent ends in
` salaapp/<versionName>`, the foot shows `app <versionName>` under the version line; in an ordinary browser it shows no such row. All names are invented."""

from __future__ import annotations

import stat

import pytest

from conftest import CHAT_READY, advanced_on

PLAIN = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
FRONT = {"name": "demo", "role": "front", "lane": "subscription-1", "status": "idle"}
ROW = "document.getElementById('v3-app-version')"


@pytest.fixture(autouse=True)
def sala_that_prints_a_version(tmp_path, monkeypatch):
    stub = tmp_path / "sala-version"
    stub.write_text("#!/bin/sh\n[ \"$1\" = \"--version\" ] && echo 'sala v0.1.0-39-g30121e9'\n")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(stub))


def open_with(browser, served, ua: str) -> None:
    browser.send("Emulation.setUserAgentOverride", {"userAgent": ua})
    advanced_on(served)
    browser.open(f"{served['url']}/v3/s/demo")
    browser.wait_ready(CHAT_READY)
    browser.wait_ready("document.querySelectorAll('#v3-side-foot .v3-version').length >= 1")


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_app_version_is_drawn_under_the_version_line(served, browser):
    open_with(browser, served, PLAIN + " salaapp/0.5.2")
    browser.wait_ready(f"!!{ROW}")
    got = browser.evaluate(f"""(() => {{
      const foot = document.getElementById('v3-side-foot'), rows = [...foot.querySelectorAll('.v3-version')];
      return {{ text: {ROW}.textContent, texts: rows.map((r) => r.textContent), inFoot: foot.contains({ROW}) }}; }})()""")
    assert got["inFoot"] and got["text"] == "app 0.5.2"
    assert got["texts"] == ["sala v0.1.0-39-g30121e9", "app 0.5.2"], got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_an_ordinary_browser_has_no_app_row(served, browser):
    open_with(browser, served, PLAIN)
    got = browser.evaluate(f"({{ row: !!{ROW}, texts: [...document.querySelectorAll('.v3-version')].map((r) => r.textContent) }})")
    assert got == {"row": False, "texts": ["sala v0.1.0-39-g30121e9"]}, got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_a_token_with_odd_text_injects_nothing(served, browser):
    open_with(browser, served, PLAIN + " salaapp/1.0<img src=x onerror=window.pwned=1>")
    browser.wait_ready(f"!!{ROW}")
    got = browser.evaluate(f"({{ text: {ROW}.textContent, kids: {ROW}.children.length, imgs: document.querySelectorAll('#v3-side-foot img').length, pwned: !!window.pwned }})")
    assert got == {"text": "app 1.0", "kids": 0, "imgs": 0, "pwned": False}, got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_a_token_that_is_not_a_version_draws_no_row(served, browser):
    open_with(browser, served, PLAIN + " salaapp/<b>x</b>")
    assert browser.evaluate(f"!!{ROW}") is False


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_token_parser(served, browser):
    open_with(browser, served, PLAIN)
    cases = [(PLAIN + " salaapp/0.5.2", "0.5.2"), (PLAIN + " salaapp/1.2.3-rc.1+7", "1.2.3-rc.1+7"), (PLAIN, ""), ("", ""),
             ("xsalaapp/1.0", ""), ("salaapp/", ""), ("salaapp/v1", ""), ("salaapp/2.0 extra", "2.0")]
    got = browser.evaluate("(() => { const f = window.salaAppVersion; return %s.map((c) => f(c[0])); })()" % [list(c) for c in cases])
    assert got == [v for _, v in cases], got
