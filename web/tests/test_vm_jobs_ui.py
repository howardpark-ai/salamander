"""A VM's rows on the Jobs page (/jobs) in a headless Chromium (skipped when none is installed; GitHub CI runs it), at a
desktop and a phone size: switched off and on, asked about for a safety job, run now, its runs opened; a VM that takes
no switch has no button and says so, in both languages. Two real servers, as test_vm_jobs.py; all values are
invented."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_serve import serve_app
from sala_web.app import create_app
from sala_web.config import Settings
from test_cards_feed import clean, hold, reading  # noqa: F401  (`clean`: a fixture)
from test_peers import ADDRESS, certificate  # noqa: F401  (a fixture)
from test_signin_gate import HEADER
from test_vm_jobs import Odd, feed_from, machine, switches  # noqa: F401  (`switches`: a fixture)

SENTENCES = {"en": "It cannot be switched on or off on this page. Please say so in the chat.",
             "ko": "\uc774 \ud654\uba74\uc5d0\uc11c\ub294 \ucf1c\uace0 \ub04c \uc218 \uc5c6\uc2b5\ub2c8\ub2e4. "
                   "\ucc44\ud305\uc5d0\uc11c \ub9d0\uc500\ud574 \uc8fc\uc138\uc694."}
ROW = {DESKTOP: '.jb-row[data-key="%s"]', PHONE: '.jb-pr[data-key="%s"]'}


@pytest.fixture
def site(tmp_path, monkeypatch, certificate):
    """(the VM "vm-a", the showing page's address): "vm-b" sends a row and takes no switch."""
    plain = Odd(certificate, job="other", takes=False)
    try:
        with machine(tmp_path / "vm", certificate) as vm:
            (vm.state / "job-runs").mkdir(parents=True)
            (vm.state / "job-runs" / "tidy.jsonl").write_text(
                json.dumps({"start": 1700000000, "end": 1700000007, "result": "ok", "summary": "3 files"}) + "\n")
            feed_from(tmp_path, monkeypatch, certificate, vm_a=vm.url, vm_b=plain.url)
            top = tmp_path / "page"
            app = create_app(Settings(socket=top / "s.sock", state_dir=top / "state", claude_dir=top / "claude",
                                      sala_state_dir=top / "sala", tmux_socket_name="salaweb-pytest-none",
                                      roles_cmd=["false"]))
            hold(app.state.schedules._swr, {**reading([]), "fetchedAt": 1})
            server, thread, port = serve_app(app)
            try:
                yield vm, f"http://127.0.0.1:{port}"
            finally:
                app.state.shutting_down.set()
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        plain.srv.shutdown()
        plain.srv.server_close()


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_vms_row_is_pressed_and_one_without_the_setting_says_so(site, browser, size):
    vm, url = site
    browser.send("Network.enable")
    browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride",
                 {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Page.navigate", {"url": url + "/jobs"})

    def q(selector: str) -> str:
        return f"document.querySelector('#jb-sections {selector}')"

    def until(expression: str) -> None:
        assert wait_for(browser, expression, 20.0), (expression, browser.evaluate(
            "(document.getElementById('jobs-pane') || document.body).textContent"), vm.asked())

    def press(selector: str) -> None:
        until(f"!!{q(selector)} && !{q(selector)}.disabled")
        browser.evaluate(f"{q(selector)}.click(); ''")

    def checked(key: str, on: str) -> None:
        until(f"{q(f'.jb-sw[data-sw=\"{key}\"]')}?.getAttribute('aria-checked') === '{on}'")

    def asked(n: int) -> list:
        until("true")
        for _ in range(100):
            if len(vm.asked()) >= n:
                break
            browser.evaluate("new Promise((r) => setTimeout(r, 100))")
        return [x[1:3] for x in vm.asked()]

    until(f"!!{q(ROW[size] % 'vm-a/tidy')} && !!{q(ROW[size] % 'box-a/other')}")
    sw = '.jb-sw[data-sw="vm-a/tidy"]'
    checked("vm-a/tidy", "true")
    press(sw)
    checked("vm-a/tidy", "false")
    press(sw)
    checked("vm-a/tidy", "true")
    press('.jb-run[data-for="vm-a/tidy"]')
    assert asked(3) == [["off", "tidy"], ["on", "tidy"], ["run", "tidy"]]
    until("document.getElementById('jb-sections').textContent.includes('Asked to run now.')")

    press('.jb-sw[data-sw="vm-a/nightly-backup-x"]')
    until(f"!!{q('.jb-ask')}")
    assert len(vm.asked()) == 3, "nothing is sent before the answer"
    press('.jb-ask-yes[data-for="vm-a/nightly-backup-x"]')
    checked("vm-a/nightly-backup-x", "false")
    assert asked(4)[-1] == ["off", "nightly-backup-x"]

    # the VM that takes no switch: no button where the switch and run-now would be, and the sentence, without a tap
    far = q(ROW[size] % "box-a/other")
    place = f"{far}.querySelector('.jb-c-onoff')" if size == DESKTOP else f"{far}.nextElementSibling"
    for lang, sentence in SENTENCES.items():
        browser.evaluate(f"SalaI18n.setLang('{lang}'); ''")
        until(f"{place}.textContent.includes({json.dumps(sentence)})")
        assert browser.evaluate(f"{place}.querySelectorAll('button').length") == 0
        assert browser.evaluate(f"{place}.offsetParent !== null && "
                                f"{place}.getBoundingClientRect().right <= innerWidth + 1")
        assert browser.evaluate("document.querySelectorAll('#jb-sections [data-sw=\"box-a/other\"], "
                                "#jb-sections [data-for=\"box-a/other\"]').length") == 0
    browser.evaluate("SalaI18n.setLang('en'); ''")
    assert "read-only here" not in browser.evaluate("document.getElementById('jobs-pane').textContent")

    if size == DESKTOP:
        press('.jb-row[data-key="vm-a/tidy"] .jb-chev')
        until(f"{q('.jb-xr .jb-rt')}?.textContent.includes('3 files')")
    else:
        press('.jb-pr[data-key="vm-a/tidy"] .jb-pn')
        press("a.jb-allrun")
        until("document.querySelector('#jb-job .jb-rcards')?.textContent.includes('3 files')")
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth")
