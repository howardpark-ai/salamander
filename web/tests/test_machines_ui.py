"""The Overview's Machines tab in a browser (static/machines.js, machines.css, the tab and panel in index.html, app.js's tab routing), at a
desktop's width (1280) and a phone's (390): the machine cards, with a footer that says how old the reading is. The page reads the real api/machines, which reads a made-up fleet written to a
temporary folder (machines_world.py, removed when the test ends); nothing here reaches GitHub, ssh or this box's real stackshot files.

What a wrong answer costs: a tab that is not reachable by its link, Back or the keyboard, a read the owner did not ask for (or none when the tab
opens), a card missing or in the wrong place, a button in a view that is only a view, a phone that scrolls sideways, a tab that shows a
blank or an error where a reading is missing, markup built from data (a name that carries `<img onerror=…>` must stay text).

The page runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else skipped. Set SALA_MACHINES_SHOTS to a
folder to leave a screenshot of each width there.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import time

import pytest

from machines_world import settings as world_settings, world

# v3 draws the Usage and Machines views only with Advanced on: the owner of these views has it on
pytestmark = pytest.mark.usefixtures("advanced")

SHOTS = os.environ.get("SALA_MACHINES_SHOTS")
DESKTOP = {"width": 1280, "height": 1600, "deviceScaleFactor": 1, "mobile": False}
PHONE = {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True}
# every api/machines request the page makes is counted (the real answer still comes back)
COUNT = """(() => { const real = window.fetch.bind(window); window.__mcFetches = 0;
  window.fetch = (url, opts) => { if (String(url).startsWith("api/machines")) window.__mcFetches++; return real(url, opts); }; })();"""
CARD = "#mc-grid .mc-card"


@contextlib.contextmanager
def fleet(served, monkeypatch, **kw):
    """The made-up fleet, read by the served app."""
    with world(**kw) as w:
        s, mine = served["settings"], world_settings(w)
        for k in ("stackshot_state", "fleet_names_file", "follow_machines_file", "follow_state_dir", "heartbeat_state_dir",
                  "machine_health_dir"):
            setattr(s, k, getattr(mine, k))
        monkeypatch.setenv("XDG_CONFIG_HOME", str(w.config))
        yield w


def wait(browser, expr: str, what: str, ms: int = 15000):
    v = browser.evaluate("""new Promise((res) => { const t0 = Date.now(); (function poll() {
      let v; try { v = (%s); } catch (e) { v = null; }
      if (v || Date.now() - t0 > %d) res(v || null); else setTimeout(poll, 100); })(); })""" % (expr, ms))
    assert v, what
    return v


def open_tab(served, browser, size: dict, hash_: str = "#machines", cards: bool = True) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": COUNT})
    browser.open(f"{served['url']}/{hash_}", dark=True)
    browser.send("Emulation.setDeviceMetricsOverride", size)
    browser.wait_ready()                  # the page's stylesheet and fonts come from a CDN: a loaded runner takes far longer than 15 s
    if cards:
        wait(browser, f'document.querySelectorAll("{CARD}").length > 0', "the machine cards", 60000)
    else:
        wait(browser, 'document.querySelector("#overview-pane") && document.body.classList.contains("overview-open")', "the Overview", 60000)


def screenshot(browser, name: str) -> None:
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, name), "wb") as f:
            f.write(base64.b64decode(browser.send("Page.captureScreenshot", {"format": "png"})["data"]))


# what the page shows, as a dict of text: the cards, the footer and the notes
SHOWN = """(() => {
  const t = (n) => n.textContent.replace(/\\s+/g, " ").trim();
  return {
    tab: document.querySelector("#overview-pane").dataset.tab,
    count: (document.querySelector("#v3-go-machines .v3-nav-count") || {}).textContent || "",
    cards: [...document.querySelectorAll("#mc-grid .mc-card")].map((c) => ({ name: c.querySelector(".mc-name").textContent, bad: c.classList.contains("mc-bad"),
      rows: [...c.querySelectorAll(".mc-vr")].map((r) => [...r.children].map(t)), fails: [...c.querySelectorAll(".mc-fail")].map(t), last: t(c.querySelector(".mc-fl")),
      missing: [...c.querySelectorAll(".mc-nr")].map(t) })),
    footer: t(document.querySelector("#mc-upd")),
    none: t(document.querySelector("#mc-none")),
    controls: document.querySelectorAll("#ov-machines button, #ov-machines input, #ov-machines select, #ov-machines form, #ov-machines textarea").length,
    note: t(document.querySelector("#mc-note")),
  };
})()"""


def test_the_machines_page_shows_the_cards_and_the_age_and_has_no_control_in_it(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP)
        m = browser.evaluate(SHOWN)
    assert m["tab"] == "machines", m
    assert m["count"] == "6" and [c["name"] for c in m["cards"]] == ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"]
    by = {c["name"]: c for c in m["cards"]}
    assert by["alpha-box"]["rows"] == [["claude code", "2.1.5", "latest ✓"], ["gbrain", "0.5.0", "→ 0.6.0"]] and by["alpha-box"]["last"] == "the machine the others follow"
    assert by["beta-box"]["rows"] == [["claude code", "2.1.2", "→ 2.1.5"]] and by["beta-box"]["last"] == "updates itself"
    assert by["eps-host"]["last"] == "follows alpha-box · last 10:43" and by["zeta-host"]["last"] == "follows alpha-box"
    assert by["delta-box"]["rows"] == [["claude code", "2.1.5", "offline"]] and by["gamma-box"]["rows"] == []
    assert by["gamma-box"]["missing"] == ["claude, sala: no reading of this machine"] and by["gamma-box"]["last"] == "update method not reported"
    assert by["beta-box"]["missing"] == ["sala: no reading of this machine"]
    # a failed update or setup is a line inside its card and marks the card; the others are not marked
    assert by["beta-box"]["bad"] and by["beta-box"]["fails"] == ["setup failed ✗ step 4", "update failed ✗ claude code 2.1.2"]
    assert [c["name"] for c in m["cards"] if c["bad"]] == ["beta-box"]
    assert m["footer"] == "updated 4 min ago" and m["none"] == "" and m["note"] == ""      # the age of the versions file's reading
    assert m["controls"] == 0, "the tab is a view: no button, field or form in it (its Reload is in the page head)"
    assert "runner" not in browser.evaluate("document.querySelector('#ov-machines').textContent").lower()   # no runner section is drawn
    screenshot(browser, "machines-1280.png")


def test_a_renamed_machine_is_one_card_under_its_old_and_new_name(served, browser, monkeypatch):
    """A machine halfway through a rename: an ssh block names it both ways, and a candidates line still has a
    former name that only the tailnet node (by its address) ties to it. The page's cards are the same six,
    with its follow line."""
    node = {"Peer": {"n": {"HostName": "eps-os", "DNSName": "eps-host.example.invalid.",
                           "TailscaleIPs": ["192.0.2.7"]}}}
    with fleet(served, monkeypatch) as w:
        hub = w.names.parent
        (hub / "ssh").mkdir()
        (hub / "ssh" / "fleet.conf").write_text("Host eps-new eps-host\n  HostName eps.example.invalid\n")
        (hub / "claude" / "tailnet-route").mkdir()
        candidates = hub / "claude" / "tailnet-route" / "candidates.conf"
        candidates.write_text("host eps-former 192.0.2.7 2001:db8::7\n")
        (w.root / "ts.json").write_text(json.dumps(node))
        stub = w.root / "bin" / "tailscale"
        stub.parent.mkdir()
        stub.write_text(f"#!/bin/sh\nexec cat '{w.root / 'ts.json'}'\n")
        stub.chmod(0o755)
        monkeypatch.setenv("PATH", f"{stub.parent}{os.pathsep}{os.environ['PATH']}")
        open_tab(served, browser, DESKTOP)
        m = browser.evaluate(SHOWN)
        screenshot(browser, "machines-renamed-1280.png")
    cards = {c["name"]: c for c in m["cards"]}
    assert list(cards) == ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"], m
    assert m["count"] == "6" and len(m["cards"]) == 6, m
    assert cards["eps-host"]["last"] == "follows alpha-box · last 10:43", m


@pytest.mark.parametrize("size,name", [(DESKTOP, "desktop"), (PHONE, "phone")])
def test_the_layout_is_one_card_to_a_row_and_never_scrolls_sideways(served, browser, monkeypatch, size, name):
    with fleet(served, monkeypatch):
        open_tab(served, browser, size)
        m = browser.evaluate("""(() => { const vw = document.documentElement.clientWidth, cs = (s) => getComputedStyle(document.querySelector(s));
          const tracks = (s) => cs(s).gridTemplateColumns.split(" ").length;
          const top = (n) => Math.round(n.getBoundingClientRect().top);
          const over = [...document.querySelectorAll("#ov-machines *")].filter((n) => n.getBoundingClientRect().right > vw + 0.5 && n.getClientRects().length).map((n) => n.className || n.tagName);
          return { vw, doc: document.documentElement.scrollWidth, body: document.body.scrollWidth, pane: document.querySelector("#overview-pane").scrollWidth,
                   paneClient: document.querySelector("#overview-pane").clientWidth, panel: document.querySelector("#ov-machines").scrollWidth,
                   panelClient: document.querySelector("#ov-machines").clientWidth, over,
                   heights: Object.fromEntries([...document.querySelectorAll("#mc-grid .mc-card")].map((c) => [c.dataset.machine, c.getBoundingClientRect().height])),
                   cardCols: tracks("#mc-grid"), cardsAcross: new Set([...document.querySelectorAll("#mc-grid .mc-card")].map((c) => top(c))).size }; })()""")
    assert m["doc"] <= m["vw"] and m["body"] <= m["vw"] + 1 and m["pane"] <= m["paneClient"] and m["panel"] <= m["panelClient"], m   # no sideways scroll
    assert m["over"] == [], m["over"]
    assert m["cardCols"] == 1 and m["cardsAcross"] == 6, m                                                                     # six cards, one to a row
    if name == "desktop":   # gamma-box has no version, no alert and no history: its words run along one row
        short, full = m["heights"]["gamma-box"], m["heights"]["alpha-box"]
        assert short < 56 and short < full / 2, m["heights"]
    if SHOTS:
        browser.send("Emulation.setDeviceMetricsOverride", {**size, "height": 2400})   # the whole tab in one picture
    screenshot(browser, f"machines-{size['width']}.png")


def test_a_phone_shows_the_reload_in_the_page_head_at_a_comfortable_size(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, PHONE)
        m = browser.evaluate("""(() => { const b = document.querySelector("#mc-reload"), r = b.getBoundingClientRect();
          return { inHead: !!b.closest("#overview-pane .sp-head"), right: Math.round(r.right), width: Math.round(r.width), height: Math.round(r.height), vw: document.documentElement.clientWidth }; })()""")
    assert m["inHead"] and m["right"] <= m["vw"] and m["width"] >= 44 and m["height"] >= 44, m


def test_the_page_reads_when_it_opens_and_on_reload_and_never_by_itself(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP, "#sessions", cards=False)
        wait(browser, '!!document.querySelector("#sp-table")', "the Agents page")
        assert browser.evaluate("window.__mcFetches") == 0 and browser.evaluate("document.querySelector('#ov-machines').offsetParent") is None   # not read, not shown
        browser.evaluate("go('#machines'); ''")
        wait(browser, f'document.querySelectorAll("{CARD}").length === 6', "the cards after the page opened")
        assert browser.evaluate("SalaAddress.here()") == "#machines" and browser.evaluate("window.__mcFetches") == 1
        browser.evaluate("document.querySelector('#mc-reload').click(); ''")
        wait(browser, "window.__mcFetches === 2", "Reload reads again")
        browser.evaluate("go('#sessions'); ''")
        wait(browser, "document.querySelector('#overview-pane').dataset.tab === 'sessions'", "the Agents page again")
        assert browser.evaluate("document.querySelector('#ov-machines').offsetParent") is None
        browser.evaluate("history.back(); ''")
        wait(browser, 'SalaAddress.here() === "#machines" && window.__mcFetches === 3', "Back returns to the Machines page, which reads again")
        browser.evaluate("new Promise((r) => setTimeout(r, 1500))")
        assert browser.evaluate("window.__mcFetches") == 3                                               # and at no other time


def test_a_missing_versions_file_is_a_line_in_the_tab_never_an_error_and_the_footer_goes_blank(served, browser, monkeypatch):
    with fleet(served, monkeypatch) as w:
        open_tab(served, browser, DESKTOP)
        m = browser.evaluate(SHOWN)
        assert m["cards"] and m["none"] == "" and m["note"] == "" and m["footer"].startswith("updated "), m
        (w.state / "site" / "versions.json").unlink()
        browser.evaluate("document.querySelector('#mc-reload').click(); ''")
        wait(browser, 'document.querySelectorAll("#mc-grid .mc-card").length === 0', "the cards are gone")
        m = browser.evaluate(SHOWN)
        assert m["none"] == "No reading yet. stackshot has not written the machines' versions yet.", m
        assert m["count"] == "" and m["footer"] == "", m
        screenshot(browser, "machines-no-reading.png")


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_an_unread_machine_list_is_an_error_line_above_the_cards(served, browser, monkeypatch, size):
    line = """(() => { const n = document.querySelector("#mc-list"); if (!n) return null;
      const r = n.getBoundingClientRect(), c = document.querySelector("#mc-grid .mc-card").getBoundingClientRect();
      return { text: n.textContent, shown: n.getClientRects().length > 0, above: r.bottom <= c.top, right: r.right,
               vw: document.documentElement.clientWidth, doc: document.documentElement.scrollWidth }; })()"""
    with fleet(served, monkeypatch) as w:
        open_tab(served, browser, size)
        m = browser.evaluate(line)
        assert m and m["text"] == "" and not m["shown"], m
        w.names.unlink()
        browser.evaluate("document.querySelector('#mc-reload').click(); ''")
        wait(browser, 'document.querySelector("#mc-list").textContent', "the line about the list file")
        m = browser.evaluate(line)
        screenshot(browser, f"machines-list-unread-{size['width']}.png")
    assert m["text"] == "Could not read the machine list file. Machines may be missing.", m
    assert m["shown"] and m["above"] and m["right"] <= m["vw"] and m["doc"] <= m["vw"], m


def test_a_failed_read_keeps_the_last_answer_and_says_so(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP)
        browser.evaluate("""(() => { const real = window.fetch.bind(window);
          window.fetch = (url, opts) => String(url).startsWith("api/machines") ? Promise.resolve(new Response("nope", { status: 500 })) : real(url, opts); })(); ''""")
        browser.evaluate("document.querySelector('#mc-reload').click(); ''")
        wait(browser, 'document.querySelector("#mc-note").textContent.startsWith("Could not read the machines")', "the note")
        m = browser.evaluate(SHOWN)
        assert len(m["cards"]) == 6 and "the server answered 500" in m["note"], m


def test_names_from_the_files_are_text_never_markup(served, browser, monkeypatch):
    evil = '<img src=x onerror="window.__pwned=1">'
    with fleet(served, monkeypatch) as w:
        (w.state / "clients" / "fleet" / "d" / "machine.json").write_text(json.dumps({"letter": "d", "fleet": evil}))
        open_tab(served, browser, DESKTOP)
        wait(browser, 'document.querySelectorAll("#mc-grid .mc-card").length === 6', "the cards")
        m = browser.evaluate("""({ pwned: window.__pwned || 0, imgs: document.querySelectorAll("#ov-machines img").length,
          names: [...document.querySelectorAll("#mc-grid .mc-name")].map((n) => n.textContent) })""")
    assert m["pwned"] == 0 and m["imgs"] == 0 and evil in m["names"], m


def test_the_footer_words():
    pytest.importorskip("starlette")
    # the two small formatters machines.js exposes, evaluated on their own source in node when it is installed
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("no node on PATH")
    src = (Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static" / "machines.js").read_text()
    body = src[src.index("function agoText("):src.index("/* ---------- the machine cards")]
    from i18n_node import prelude
    js = prelude("en") + body + "\nconsole.log(JSON.stringify([agoText(0), agoText(59), agoText(240), agoText(3599), agoText(3 * 3600), agoText(47 * 3600), agoText(3 * 86400)]));"
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, timeout=30, check=True).stdout
    assert json.loads(out) == ["1 min ago", "1 min ago", "4 min ago", "59 min ago", "3 h ago", "47 h ago", "3 d ago"]


def test_a_retired_machine_is_no_card_and_is_counted_nowhere(served, browser, monkeypatch):
    with fleet(served, monkeypatch) as w:
        w.names.write_text(w.names.read_text() + "# g = ghost-box, retired (its letter stays reserved)\n")
        open_tab(served, browser, DESKTOP)
        wait(browser, 'document.querySelector("#v3-go-machines") && /\\d/.test(document.querySelector("#v3-go-machines").textContent)', "the menu row's count")
        m = browser.evaluate("""({ names: [...document.querySelectorAll("#mc-grid .mc-card")].map((c) => c.dataset.machine),
          badge: document.querySelector("#v3-go-machines").textContent.replace(/\\D/g, "") })""")
    assert m == {"names": ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"], "badge": "6"}, m


def test_a_korean_page_has_no_english_of_the_apps_own_in_a_card(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP)
        browser.evaluate("SalaI18n.setLang('ko'); ''")
        wait(browser, 'document.documentElement.lang === "ko" && !!document.querySelector("#mc-grid .mc-fl")', "the page in Korean")
        text = browser.evaluate("""[...document.querySelectorAll("#mc-grid .mc-vs, #mc-grid .mc-nr, #mc-grid .mc-fl, #mc-grid .mc-failw, #mc-grid .mc-fail, #mc-grid [title], #mc-grid .mc-unknown")]
          .map((n) => [n.textContent, n.getAttribute("title") || "", n.getAttribute("aria-label") || ""].join(" | ")).join(" || ")""")
    for reason in ("the step failed", "network down"):   # the machine's own words for why a step failed, not the app's
        text = text.replace(reason, "")
    english = ("latest", "offline", "online", "updates itself", "the machine the others follow", "follows", "not reported", "last ", "setup", "update", "failed", "step", " ago", "no record")
    assert [w for w in english if w in text] == [], text


# every card's dot and name: the dot is the element just before the name, its text is the state, and on screen it is
# left of the name on the same line
DOTS = """[...document.querySelectorAll("#ov-machines .mc-card")].map((c) => {
  const n = c.querySelector(".mc-name"), d = n.previousElementSibling, head = c.querySelector(".mc-head");
  const a = d.getBoundingClientRect(), b = n.getBoundingClientRect();
  return { name: n.textContent, at: c.parentElement.id, dots: c.querySelectorAll(".mc-dot").length,
    dot: d.classList.contains("mc-dot"), role: d.getAttribute("role"),
    word: d.getAttribute("aria-label"), head: head.getAttribute("aria-label") || "", gap: b.left - a.right,
    level: a.top >= b.top && a.bottom <= b.bottom };
})"""


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_dot_stands_directly_before_the_name_on_every_card_and_says_the_state(served, browser, monkeypatch, size):
    from sala_web import machines as M
    with fleet(served, monkeypatch):
        gone = {"HostName": "gamma-box", "DNSName": "gamma-box.example.invalid.", "OS": "linux",
                "Online": False, "LastSeen": "2020-01-01T00:00:00Z"}
        new = {"HostName": "new-box", "DNSName": "new-box.example.invalid.", "OS": "linux", "Online": True}
        monkeypatch.setattr(M._machines_lib(), "tailnet_status", lambda *a, **k: {"Peer": {"1": gone, "2": new}})
        open_tab(served, browser, size)
        cards = browser.evaluate(DOTS)
        browser.evaluate("SalaI18n.setLang('ko'); ''")
        wait(browser, 'document.documentElement.lang === "ko"', "the page in Korean")
        korean = browser.evaluate(DOTS)
    assert {c["at"] for c in cards} == {"mc-grid", "mc-new", "mc-old-grid"}, cards   # the machine cards, a new device and a folded one
    for c in cards:
        assert c["dots"] == 1 and c["dot"] and c["role"] == "img" and c["word"] in ("online", "offline", "unknown"), c
        if c["at"] != "mc-old-grid":   # a closed fold draws nothing to measure
            assert 0 <= c["gap"] <= 10 and c["level"], c
        if c["head"]:
            assert f"({c['word']})" in c["head"], c
    assert all(c["word"] not in ("online", "offline", "unknown") and c["word"] for c in korean), korean


# ── the owner's order of the cards ──────────

NAMES_NOW = 'JSON.stringify([...document.querySelectorAll("#mc-grid .mc-card")].map((c) => c.dataset.machine))'
FIRST = ["alpha-box", "beta-box", "gamma-box", "delta-box", "eps-host", "zeta-host"]
SWAPPED = ["beta-box", "alpha-box", *FIRST[2:]]


def shown(browser) -> list[str]:
    return json.loads(browser.evaluate(NAMES_NOW))


def saved(served, want: list[str]) -> None:
    path = served["settings"].state_dir / "prefs.json"
    for _ in range(100):
        with contextlib.suppress(OSError, ValueError):
            if json.loads(path.read_text()).get("machineOrder") == want:
                return
        time.sleep(0.1)
    raise AssertionError(f"not saved: {path.read_text()}")


def at(browser, selector: str) -> tuple[float, float]:
    return tuple(browser.evaluate(f"""(() => {{ const r = document.querySelector('{selector}').getBoundingClientRect();
      return [r.left + Math.min(20, r.width / 2), r.top + r.height / 2]; }})()"""))


def head(name: str) -> str:
    return f'#mc-grid .mc-card[data-machine="{name}"] .mc-head'


def mouse_drag(browser, start: str, dy: float) -> None:
    x, y = at(browser, start)
    browser.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1})
    for k in range(1, 6):
        browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y + dy * k / 5, "button": "left", "buttons": 1})
    browser.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y + dy, "button": "left", "buttons": 0, "clickCount": 1})


def past(browser, name: str) -> float:
    """How far down from the middle of the first card's title row the pointer is past the middle of `name`'s card."""
    return browser.evaluate(f"""(() => {{ const c = document.querySelector('#mc-grid .mc-card[data-machine="{name}"]').getBoundingClientRect(),
      h = document.querySelector('#mc-grid .mc-head').getBoundingClientRect(); return c.top + c.height / 2 + 4 - (h.top + h.height / 2); }})()""")


def test_the_title_row_drags_a_card_by_mouse_the_order_outlives_a_reload_and_text_drags_nothing(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP)
        for elsewhere in (".mc-vr", ".mc-fl", ".mc-hl"):
            mouse_drag(browser, f'#mc-grid .mc-card {elsewhere}', 300)
        assert shown(browser) == FIRST
        mouse_drag(browser, head("alpha-box"), past(browser, "beta-box"))
        assert shown(browser) == SWAPPED
        saved(served, SWAPPED)
        browser.reload()
        wait(browser, f'document.querySelectorAll("{CARD}").length === 6', "the cards after a reload", 60000)
        assert shown(browser) == SWAPPED


def test_the_arrow_keys_on_the_title_row_move_a_card_up_and_down(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP)
        browser.evaluate(f"document.querySelector('{head('beta-box')}').focus(); ''")
        for key in ("ArrowUp", "ArrowDown", "ArrowUp"):
            for kind in ("keyDown", "keyUp"):
                browser.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key})
        assert shown(browser) == SWAPPED
        assert browser.evaluate("document.activeElement.textContent").startswith("beta-box")
        saved(served, SWAPPED)


def test_a_phone_drags_a_card_after_a_long_press_and_a_swipe_drags_nothing(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, PHONE)
        browser.touch()

        def touch(start: str, dy: float, hold: float) -> None:
            x, y = at(browser, start)
            browser.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            time.sleep(hold)
            for k in range(1, 6):
                browser.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y + dy * k / 5}]})
            browser.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

        # zeta-host has nothing recorded: two short cards fit a phone's height
        browser.evaluate(f"document.querySelector('{head('gamma-box')}').scrollIntoView(); ''")
        touch(head("gamma-box"), -60, 0.0)
        time.sleep(0.8)
        assert shown(browser) == FIRST
        browser.evaluate(f"document.querySelector('{head('beta-box')}').scrollIntoView(); ''")
        # the card above is taller than the screen: the finger held at the top edge scrolls the page under the drag
        x, y = at(browser, head("beta-box"))
        browser.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        time.sleep(0.8)
        browser.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": 60}]})
        wait(browser, f'{NAMES_NOW} !== JSON.stringify({json.dumps(FIRST)})', "beta-box moved up")
        browser.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        dropped = shown(browser)
        assert dropped[:2] == ["beta-box", "alpha-box"], dropped
        saved(served, dropped)
        browser.reload()
        wait(browser, f'document.querySelectorAll("{CARD}").length === 6', "the cards after a reload", 60000)
        assert shown(browser) == dropped


def test_another_open_tab_redraws_in_the_saved_order(served, browser, monkeypatch):
    with fleet(served, monkeypatch):
        open_tab(served, browser, DESKTOP)
        # the other tab's part: it saves an order and says so, as saveOrder does
        browser.evaluate("""(async () => { await fetch("api/prefs", { method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ machineOrder: ["beta-box", "alpha-box"] }) }); new BroadcastChannel("sala-machine-order").postMessage("saved"); return ""; })()""")
        wait(browser, f'{NAMES_NOW} === JSON.stringify({json.dumps(SWAPPED)})', "the other tab's order")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_new_devices_show_and_long_unseen_ones_are_folded(served, browser, monkeypatch, size):
    from sala_web import machines as M
    with fleet(served, monkeypatch):
        def node(name, **more):
            return {"HostName": name, "DNSName": name + ".example.invalid.", "OS": "linux", "Online": True, **more}
        gone = {"Online": False, "LastSeen": "2020-01-01T00:00:00Z"}
        status = {"Peer": {"1": node("new-box"), "2": node("gamma-box", **gone), "3": node("a-phone", OS="iOS")}}
        monkeypatch.setattr(M._machines_lib(), "tailnet_status", lambda *a, **k: status)
        open_tab(served, browser, size)
        got = browser.evaluate("""({
          grid: [...document.querySelectorAll("#mc-grid .mc-name")].map((n) => n.textContent),
          fresh: [...document.querySelectorAll("#mc-new .mc-card")].map((c) => [c.querySelector(".mc-name").textContent, c.querySelector(".mc-nr").textContent]),
          open: document.querySelector("#mc-old").open,
          old: [...document.querySelectorAll("#mc-old-grid .mc-name")].map((n) => n.textContent),
          wide: document.documentElement.scrollWidth > window.innerWidth,
        })""")
    assert "gamma-box" not in got["grid"] and "beta-box" in got["grid"]
    assert got["fresh"] == [["a-phone", "new, not set up"], ["new-box", "new, not set up"]]
    assert got["open"] is False and got["old"] == ["gamma-box"] and not got["wide"]
