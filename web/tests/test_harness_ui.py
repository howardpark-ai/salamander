"""The Harness page in a browser (static/harness.js, harness.css, the sidebar entry and #harness-pane in index.html, app.js's routing), at a desktop's
width (1280) and a phone's (390), in the light and the dark palette. The page reads the real api/harness, which reads the sample file
(tests/fixtures/harness-catalog-sample.json) or a file the test writes to a temporary folder.

What a wrong answer costs: no way to the page from the sidebar (the entry missing, or another page left half shown under it), a lead made up in
the page, a chip that hides the wrong rows, a legend that opens on a mouse resting on it (the owner's rule: a tip opens on a click only) or that
cannot be shut again, a missing file drawn as a blank page or an error, text that cannot be read in one palette, a phone that scrolls sideways.

The page runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else skipped. Set SALA_HARNESS_SHOTS to a folder to
leave a screenshot of each width and palette there.
"""

from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path

import pytest

from helpers_board_items_ui import wait_for
from test_composer_editable import key

SAMPLE = Path(__file__).parent / "fixtures" / "harness-catalog-sample.json"
SHOTS = os.environ.get("SALA_HARNESS_SHOTS")
DESKTOP = {"width": 1280, "height": 1000, "deviceScaleFactor": 1, "mobile": False}
PHONE = {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True}
ROWS = "#hx-rows .hx-row"


def open_page(served, browser, size: dict, scheme: str = "dark", via_sidebar: bool = False, path=SAMPLE) -> None:
    served["settings"].harness_catalog = str(path)
    browser.send("Page.enable")
    browser.open(f"{served['url']}/{'overview' if via_sidebar else 'harness'}", dark=scheme == "dark")
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    browser.send("Emulation.setDeviceMetricsOverride", size)
    browser.wait_ready()
    if via_sidebar:
        assert wait_for(browser, 'document.body.classList.contains("overview-open")', 60.0), "the Overview"
        browser.evaluate('document.querySelector("#side-harness").click(); 1')
    assert wait_for(browser, 'document.body.classList.contains("harness-open")', 60.0), "the Harness page did not open"
    assert wait_for(browser, 'document.querySelector("#hx-rows").children.length > 0 || !document.querySelector("#hx-empty").hidden', 30.0), "nothing drawn"


def shot(browser, name: str) -> None:
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, name), "wb") as f:
            f.write(base64.b64decode(browser.send("Page.captureScreenshot", {"format": "png"})["data"]))


SHOWN = """(() => {
  const t = (n) => n.textContent.replace(/\\s+/g, " ").trim();
  return {
    line: t(document.querySelector("#hx-line")),
    rows: [...document.querySelectorAll("#hx-rows .hx-row")].map((r) => ({ name: t(r.querySelector(".hx-name")),
      fields: [...r.querySelectorAll(".hx-f")].map((f) => [t(f.children[0]), t(f.children[1])]) })),
    pressed: [...document.querySelectorAll("#hx-chips .hx-chip")].filter((c) => c.getAttribute("aria-pressed") === "true").map((c) => c.dataset.f),
    empty: document.querySelector("#hx-empty").hidden ? "" : t(document.querySelector("#hx-empty")),
    href: location.pathname, title: t(document.querySelector("#title .name")),
  };
})()"""


def names(shown: dict) -> list[str]:
    return [r["name"] for r in shown["rows"]]


def chip(browser, f: str) -> None:
    browser.evaluate(f'document.querySelector("#hx-chips [data-f=\\"{f}\\"]").click(); 1')


def test_the_sidebar_entry_sits_between_overview_and_unread_and_opens_the_page_with_the_files_rows(served, browser):
    open_page(served, browser, DESKTOP, via_sidebar=True)
    order = browser.evaluate('[...document.querySelectorAll("nav.side-top > *")].map((n) => n.id)')
    assert order.index("side-harness") == order.index("side-ovw") + 1 and order.index("side-harness") < order.index("side-unread"), order
    s = browser.evaluate(SHOWN)
    assert s["href"].endswith("/harness") and s["title"] == "Harness" and s["pressed"] == ["all"]
    assert s["line"] == "generated from sources · Mon Nov 30th 17:30 · 8 rows shown", s["line"]
    assert names(s)[:2] == ["reply-check.py", "test-routing-guard.py"] and len(s["rows"]) == 8
    first = dict(s["rows"][0]["fields"])
    assert first == {"Rule": "Answer in the language the owner wrote in.", "Kind": "hook", "Lead": "infra-lead",
                     "Where": "scripts/ (Stop, PreToolUse, UserPromptSubmit)", "Strength": "block"}, first
    nolead = next(r for r in s["rows"] if r["name"] == "RULES.md:32")
    assert dict(nolead["fields"])["Lead"] == "—" and dict(nolead["fields"])["Strength"] == "text only"   # the file gave no lead: a dash, nothing inferred
    assert browser.evaluate('document.querySelector("#side-harness").getAttribute("aria-current")') == "page"
    assert browser.evaluate('getComputedStyle(document.querySelector("#chat-pane")).display') == "none"


def test_the_chips_filter_the_rows_and_the_count_follows(served, browser):
    open_page(served, browser, DESKTOP)
    counts = {}
    for f in ("text", "code", "text-only", "all"):
        chip(browser, f)
        assert wait_for(browser, f'document.querySelector("#hx-chips [data-f=\\"{f}\\"]").getAttribute("aria-pressed") === "true"', 5.0)
        s = browser.evaluate(SHOWN)
        counts[f] = len(s["rows"])
        assert s["pressed"] == [f] and s["line"].endswith(f"{len(s['rows'])} rows shown"), s
        kinds = {dict(r["fields"])["Kind"] for r in s["rows"]}
        strengths = {dict(r["fields"])["Strength"] for r in s["rows"]}
        if f == "text":          # is_code false, whatever the kind is called
            assert kinds == {"rulebook", "skill"}
        elif f == "code":        # is_code true
            assert kinds == {"hook", "mod", "job", "server-check"}
        elif f == "text-only":
            assert strengths == {"text only"} and names(s) == ["RULES.md:32", "rules skill"]
    assert counts == {"text": 3, "code": 5, "text-only": 2, "all": 8}


def schip(browser, v: str) -> None:
    browser.evaluate(f'document.querySelector("#hx-schips [data-s=\\"{v}\\"]").click(); 1')


def spressed(browser) -> list[str]:
    return browser.evaluate('[...document.querySelectorAll("#hx-schips .hx-chip")].filter((c) => c.getAttribute("aria-pressed") === "true").map((c) => c.dataset.s)')


def test_the_chips_are_worded_by_what_a_row_is(served, browser):
    open_page(served, browser, DESKTOP)
    assert browser.evaluate('[...document.querySelectorAll("#hx-chips .hx-chip")].map((c) => c.textContent)') == ["All", "Rules", "Mechanisms", "Rules with no code"]


def test_the_strength_chips_filter_the_rows_combine_with_the_top_chips_and_clear_on_a_second_click(served, browser):
    open_page(served, browser, DESKTOP)
    assert browser.evaluate('[...document.querySelectorAll("#hx-schips .hx-chip")].map((c) => c.textContent)') == ["block", "notify", "report", "text only"]
    assert spressed(browser) == []                                  # none pressed: every strength
    for v, label in (("block", "block"), ("notify", "notify"), ("report", "report"), ("text-only", "text only")):
        schip(browser, v)
        assert wait_for(browser, f'document.querySelector("#hx-schips [data-s=\\"{v}\\"]").getAttribute("aria-pressed") === "true"', 5.0)
        s = browser.evaluate(SHOWN)
        assert spressed(browser) == [v] and s["pressed"] == ["all"]
        assert len(s["rows"]) == 2 and s["line"].endswith("2 rows shown"), s
        assert {dict(r["fields"])["Strength"] for r in s["rows"]} == {label}
    schip(browser, "notify")                                        # combined with a top chip: both must match
    chip(browser, "text")
    assert wait_for(browser, 'document.querySelector("#hx-chips [data-f=\\"text\\"]").getAttribute("aria-pressed") === "true"', 5.0)
    s = browser.evaluate(SHOWN)
    assert spressed(browser) == ["notify"] and names(s) == ["RULES.md:72"] and s["line"].endswith("1 row shown"), s
    chip(browser, "code")
    s = browser.evaluate(SHOWN)
    assert names(s) == ["write-up-check"] and s["line"].endswith("1 row shown"), s
    schip(browser, "block")                                         # another strength replaces it; no rule row has it
    chip(browser, "text")
    s = browser.evaluate(SHOWN)
    assert spressed(browser) == ["block"] and s["rows"] == [] and s["empty"] and s["line"].endswith("0 rows shown"), s
    schip(browser, "block")                                         # a second click clears it: all strengths again
    assert spressed(browser) == []
    s = browser.evaluate(SHOWN)
    assert len(s["rows"]) == 3 and s["pressed"] == ["text"], s
    chip(browser, "all")
    assert len(browser.evaluate(SHOWN)["rows"]) == 8


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_chip_meanings_open_on_a_click_only(served, browser, size):
    open_page(served, browser, size)
    pos = """(() => { const b = document.querySelector("#hx-ctip-btn"), p = document.querySelector("#hx-ctip"), br = b.getBoundingClientRect(), r = p.getBoundingClientRect();
      return { open: !p.hidden, x: br.left + br.width / 2, y: br.top + br.height / 2, left: r.left, right: r.right, vw: document.documentElement.clientWidth,
        text: p.textContent.replace(/\\s+/g, " ").trim() }; })()"""
    t = browser.evaluate(pos)
    assert not t["open"]
    mouse(browser, t["x"], t["y"])
    time.sleep(0.7)
    assert not browser.evaluate(pos)["open"], "hover alone must not open the meanings"
    click(browser, t["x"], t["y"])
    t = browser.evaluate(pos)
    assert t["open"] and all(w in t["text"] for w in ("Rules:", "Mechanisms:", "Rules with no code:")) and t["left"] >= 0 and t["right"] <= t["vw"], t
    click(browser, t["x"], t["y"])
    assert wait_for(browser, 'document.querySelector("#hx-ctip").hidden', 5.0)
    click(browser, t["x"], t["y"])
    assert browser.evaluate(pos)["open"]
    click(browser, t["vw"] - 6, t["y"] + 300)
    assert not browser.evaluate(pos)["open"]


DETAIL = """((i) => { const li = document.querySelectorAll("#hx-rows .hx-row")[i], b = li.querySelector(".hx-more"), _s = b.scrollIntoView({ block: "center" }), p = document.getElementById(b.getAttribute("aria-controls")),
  r = p.getBoundingClientRect(), br = b.getBoundingClientRect();
  return { open: !p.hidden, expanded: b.getAttribute("aria-expanded"), x: br.left + br.width / 2, y: br.top + br.height / 2, left: r.left, right: r.right,
    vw: document.documentElement.clientWidth, values: [...p.querySelectorAll(".hx-vl:not(.hx-x)")].map((l) => [l.children[0].textContent, l.children[1].textContent]) }; })"""

TIP = """(() => { const b = document.querySelector("#hx-tip-btn"), p = document.querySelector("#hx-tip"), r = p.getBoundingClientRect(), br = b.getBoundingClientRect();
  return { open: !p.hidden, expanded: b.getAttribute("aria-expanded"), x: br.left + br.width / 2, y: br.top + br.height / 2, left: r.left, right: r.right,
    vw: document.documentElement.clientWidth, text: p.textContent.replace(/\\s+/g, " ").trim() }; })()"""


def tip(browser) -> dict:
    return browser.evaluate(TIP)


def mouse(browser, x: float, y: float, kind: str = "mouseMoved") -> None:
    p = {"type": kind, "x": x, "y": y}
    if kind != "mouseMoved":
        p.update({"button": "left", "clickCount": 1})
    browser.send("Input.dispatchMouseEvent", p)


def click(browser, x: float, y: float) -> None:
    mouse(browser, x, y)
    mouse(browser, x, y, "mousePressed")
    mouse(browser, x, y, "mouseReleased")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_the_strength_legend_opens_on_a_click_only_and_shuts_on_a_second_click_a_press_elsewhere_or_escape(served, browser, size):
    open_page(served, browser, size)
    t = tip(browser)
    assert not t["open"] and t["expanded"] == "false"
    mouse(browser, t["x"], t["y"])                                   # a mouse resting on it opens nothing
    time.sleep(0.7)
    assert not tip(browser)["open"], "hover alone must not open the legend"
    click(browser, t["x"], t["y"])
    t = tip(browser)
    assert t["open"] and t["expanded"] == "true"
    assert all(w in t["text"] for w in ("Block:", "Notify:", "Report:", "Text only:"))
    assert t["left"] >= 0 and t["right"] <= t["vw"], t                 # inside the window, a phone's too
    mouse(browser, 5, 5)                                              # leaving does not shut it either
    time.sleep(0.5)
    assert tip(browser)["open"]
    click(browser, t["x"], t["y"])                                    # a second click shuts it
    assert wait_for(browser, 'document.querySelector("#hx-tip").hidden', 5.0) and tip(browser)["expanded"] == "false"
    click(browser, t["x"], t["y"])
    assert tip(browser)["open"]
    click(browser, t["vw"] - 6, t["y"] + 300)                       # a press elsewhere (the empty margin of the page)
    assert not tip(browser)["open"]
    click(browser, t["x"], t["y"])
    assert tip(browser)["open"]
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, 'document.querySelector("#hx-tip").hidden', 5.0) and tip(browser)["expanded"] == "false"


def test_a_missing_file_is_an_honest_empty_state_with_the_path_and_a_broken_one_is_too(served, browser, tmp_path):
    gone = tmp_path / "no" / "catalog.json"
    open_page(served, browser, DESKTOP, path=gone)
    s = browser.evaluate(SHOWN)
    assert s["rows"] == [] and s["empty"] == f"No catalog file yet. Looked for it at {gone}", s
    bad = tmp_path / "bad.json"
    bad.write_text("{oops")
    served["settings"].harness_catalog = str(bad)
    browser.evaluate('location.reload(); 1')
    time.sleep(0.5)
    browser.wait_ready()
    assert wait_for(browser, '!document.querySelector("#hx-empty").hidden', 30.0)
    s = browser.evaluate(SHOWN)
    assert s["rows"] == [] and s["empty"].startswith("The catalog file is not usable (the catalog file is not valid JSON)") and str(bad) in s["empty"], s


def test_the_page_follows_the_language(served, browser):
    open_page(served, browser, DESKTOP)
    browser.evaluate('SalaI18n.setLang("ko"); 1')
    assert wait_for(browser, 'document.querySelector("#hx-line").textContent.includes("8\uc904 \ubcf4\uc784")', 10.0), browser.evaluate(SHOWN)
    s = browser.evaluate(SHOWN)
    assert [f[0] for f in s["rows"][0]["fields"]] == ["\uc9c0\ud0a4\uac8c \ud558\ub294 \uaddc\uce59", "\uc885\ub958", "\ub9e1\uc740 lead", "\uc704\uce58", "\uac15\ub3c4"], s["rows"][0]["fields"]
    assert s["rows"][0]["fields"][1][1] == "hook" and s["rows"][0]["fields"][4][1] == "\ub9c9\uc74c"


# the contrast of the text a person reads on the page, in the palette the browser is set to: the link-like legend button and the muted labels
CONTRAST = """(() => {
  const num = (s) => (s.match(/[\\d.]+/g) || []).map(Number);
  const back = (n) => { for (; n; n = n.parentElement) { const c = num(getComputedStyle(n).backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] > 0.99)) return c; } return [255, 255, 255]; };
  const lum = (c) => { const f = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const of = (sel) => { const n = document.querySelector(sel); return +ratio(num(getComputedStyle(n).color).slice(0, 3), back(n)).toFixed(2); };
  return { tip: of("#hx-tip-btn"), line: of("#hx-line"), label: of("#hx-rows .hx-l"), name: of("#hx-rows .hx-name"), value: of("#hx-rows .hx-v"),
    chip: of('#hx-chips [data-f="text"]'), scheme: matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
    sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth || document.querySelector("#harness-pane").scrollWidth > document.querySelector("#harness-pane").clientWidth };
})()"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size,name", [(DESKTOP, "1280"), (PHONE, "390")])
def test_the_text_is_readable_in_both_palettes_and_a_phone_never_scrolls_sideways(served, browser, size, name, scheme):
    open_page(served, browser, size, scheme=scheme)
    c = browser.evaluate(CONTRAST)
    assert c["scheme"] == scheme
    for k in ("tip", "line", "label", "name", "value", "chip"):
        assert c[k] >= 4.5, (k, c)
    assert c["sideways"] is False, c
    click_at = tip(browser)
    click(browser, click_at["x"], click_at["y"])
    assert tip(browser)["open"]
    shot(browser, f"harness-{name}-{scheme}.png")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_rows_details_hold_its_virtues_and_open_on_a_click_only(served, browser, size):
    open_page(served, browser, size)
    d = browser.evaluate(f"{DETAIL}(0)")
    assert not d["open"] and d["expanded"] == "false"
    mouse(browser, d["x"], d["y"])                                   # resting on it opens nothing
    time.sleep(0.7)
    assert not browser.evaluate(f"{DETAIL}(0)")["open"], "hover alone must not open the details"
    click(browser, d["x"], d["y"])
    d = browser.evaluate(f"{DETAIL}(0)")
    assert d["open"] and d["values"] == [["Strength", "stops the step"], ["Token", "0"], ["Speed", "~20 ms per turn"], ["Compute", "0"],
                                         ["Availability", "every session"], ["Coherence", "agrees with 2 others"]], d
    assert d["left"] >= 0 and d["right"] <= d["vw"], d
    other = browser.evaluate(f"{DETAIL}(7)")
    click(browser, other["x"], other["y"])                           # (a row far enough down that the first one's longer box does not cover it) opening another row's details shuts the first
    assert browser.evaluate(f"{DETAIL}(7)")["open"] and not browser.evaluate(f"{DETAIL}(0)")["open"]
    click(browser, other["x"], other["y"])                           # a second click shuts it
    assert not browser.evaluate(f"{DETAIL}(7)")["open"]
    d = browser.evaluate(f"{DETAIL}(0)")                             # scrolled to it again: its place is new
    click(browser, d["x"], d["y"])
    assert browser.evaluate(f"{DETAIL}(0)")["open"]
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, "document.querySelector('#hx-d-0').hidden", 5.0)


def test_a_row_with_no_virtues_shows_blank_values_and_no_error(served, browser):
    open_page(served, browser, DESKTOP)
    i = browser.evaluate('[...document.querySelectorAll("#hx-rows .hx-name")].findIndex((n) => n.textContent === "RULES.md:32")')
    d = browser.evaluate(f"{DETAIL}({i})")
    click(browser, d["x"], d["y"])
    d = browser.evaluate(f"{DETAIL}({i})")
    assert d["open"] and [v[1] for v in d["values"]] == [""] * 6 and [v[0] for v in d["values"]][-1] == "Coherence", d


@pytest.mark.skipif(not os.environ.get("SALA_HARNESS_REAL"), reason="set SALA_HARNESS_REAL to a real catalog file to look at it read-only")
def test_a_real_catalog_file_draws_every_row(served, browser):
    p = Path(os.environ["SALA_HARNESS_REAL"])
    n = len(json.loads(p.read_text())["rows"])
    open_page(served, browser, PHONE, path=p)
    assert wait_for(browser, f'document.querySelectorAll("#hx-rows .hx-row").length === {n}', 30.0)
    shot(browser, "harness-real-390.png")


def test_a_file_of_340_rows_with_the_newer_keys_draws_every_row_and_the_details_are_blank(served, browser, tmp_path):
    from test_harness import big_catalog
    p = tmp_path / "big.json"
    p.write_text(json.dumps(big_catalog(340)))
    open_page(served, browser, PHONE, path=p)
    assert wait_for(browser, 'document.querySelectorAll("#hx-rows .hx-row").length === 340', 30.0)
    assert browser.evaluate(SHOWN)["line"].endswith("340 rows shown")
    chip(browser, "code")
    assert wait_for(browser, 'document.querySelectorAll("#hx-rows .hx-row").length === 255', 10.0)
    d = browser.evaluate(f"{DETAIL}(0)")
    click(browser, d["x"], d["y"])
    d = browser.evaluate(f"{DETAIL}(0)")
    assert d["open"] and [v[1] for v in d["values"]] == [""] * 6


# the optional fields of a row's Details (after the virtues): label, then each value line; the contrast of what is drawn, in the palette set
EXTRA = """((i) => { const li = document.querySelectorAll("#hx-rows .hx-row")[i], p = document.getElementById(li.querySelector(".hx-more").getAttribute("aria-controls"));
  const num = (s) => (s.match(/[\\d.]+/g) || []).map(Number);
  const back = (n) => { for (; n; n = n.parentElement) { const c = num(getComputedStyle(n).backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] > 0.99)) return c; } return [255, 255, 255]; };
  const lum = (c) => { const f = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const of = (n) => +ratio(num(getComputedStyle(n).color).slice(0, 3), back(n)).toFixed(2);
  const xs = [...p.querySelectorAll(".hx-vl.hx-x")];
  return { open: !p.hidden, virtues: p.querySelectorAll(".hx-vl:not(.hx-x)").length,
    extras: xs.map((l) => [l.children[0].textContent, [...l.children].slice(1).map((c) => c.textContent)]),
    contrast: [...p.querySelectorAll(".hx-x .hx-l, .hx-x .hx-vv, .hx-x .hx-xid")].map(of),
    sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth }; })"""


def open_details(browser, i: int) -> dict:
    d = browser.evaluate(f"{DETAIL}({i})")
    click(browser, d["x"], d["y"])
    return browser.evaluate(f"{EXTRA}({i})")


def row_index(browser, name: str) -> int:
    return browser.evaluate(f'[...document.querySelectorAll("#hx-rows .hx-name")].findIndex((n) => n.textContent === "{name}")')


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["desktop", "phone"])
def test_a_rows_details_show_when_it_fired_its_misfires_its_owner_and_the_evidence(served, browser, size, scheme):
    open_page(served, browser, size, scheme=scheme)
    e = open_details(browser, row_index(browser, "reply-check.py"))
    assert e["open"] and e["virtues"] == 6, e
    assert e["extras"] == [["Last fired", ["2026-11-29T21:39:39+09:00"]], ["Misfires", ["2"]], ["Owner", ["rules-team"]],
                           ["Enforced by", ["hook-reply-check", "hook-reply-check-stop"]],
                           ["Evidence", ["hook-reply-check: named: reply-check.py", "hook-reply-check-stop: note: the Stop entry of reply-check.py"]]], e
    assert e["contrast"] and min(e["contrast"]) >= 4.5 and e["sideways"] is False, e
    shot(browser, f"harness-details-{size['width']}-{scheme}.png")


def test_a_row_shows_its_path_once_broken_at_slashes_and_the_header_time_is_kst(served, browser, tmp_path):
    path = "projects/a-long-directory-name/scripts/another-long-directory-name/some-quite-long-file-name.py"
    rows = [{"harness": path, "rule": "Keep it short.", "kind": "hook", "is_code": True, "where": path, "strength": "block"},
            {"harness": "write-up-check", "rule": "Another.", "kind": "mod", "is_code": True, "where": "session mod", "strength": "notify"}]
    f = tmp_path / "catalog.json"
    f.write_text(json.dumps({"generated_at": "2026-11-30T19:59:48+09:00", "rows": rows}))
    open_page(served, browser, PHONE, path=f)
    s = browser.evaluate(SHOWN)
    assert s["line"] == "generated from sources · Mon Nov 30th 19:59 · 2 rows shown", s["line"]
    first, second = s["rows"]
    assert first["name"] == path and "Where" not in dict(first["fields"]), first       # the path is the title only
    assert dict(second["fields"])["Where"] == "session mod"                              # a different location is kept
    got = browser.evaluate('(() => { const n = document.querySelector("#hx-rows .hx-name"); return { wbr: n.querySelectorAll("wbr").length, html: n.innerHTML.replace(/<wbr>/g, "|") }; })()')
    assert got["wbr"] == path.count("/") and got["html"] == path.replace("/", "/|"), got
    assert browser.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert browser.evaluate("document.querySelector('#hx-rows .hx-row').textContent.split(" + json.dumps(path) + ").length - 1") == 1


def test_a_zero_count_is_shown_and_an_absent_or_null_field_shows_nothing(served, browser):
    open_page(served, browser, DESKTOP)
    e = open_details(browser, row_index(browser, "test-routing-guard.py"))
    assert e["extras"] == [["Misfires", ["0"]], ["Owner", ["projects/tools"]]], e      # last_fired is null: no line
    e = open_details(browser, row_index(browser, "RULES.md:32"))
    assert e["open"] and e["virtues"] == 6 and e["extras"] == [], e


def test_the_details_fields_follow_the_language(served, browser):
    open_page(served, browser, DESKTOP)
    browser.evaluate('SalaI18n.setLang("ko"); 1')
    assert wait_for(browser, 'document.querySelector("#hx-line").textContent.includes("8\uc904 \ubcf4\uc784")', 10.0)
    e = open_details(browser, row_index(browser, "reply-check.py"))
    assert [x[0] for x in e["extras"]] == ["\ub9c8\uc9c0\ub9c9 \ubc1c\ub3d9", "\uc624\ubc1c\ub3d9 \ud69f\uc218", "\ub2f4\ub2f9",
                                           "\uc9d1\ud589\ud558\ub294 \ud558\ub124\uc2a4", "\uadfc\uac70"], e


# the rule line of each row: the Korean line (rule_ko) and the English rule, their sizes, order, colours and whether they stay inside the window
RULE_LINES = """(() => {
  const num = (s) => (s.match(/[\\d.]+/g) || []).map(Number);
  const back = (n) => { for (; n; n = n.parentElement) { const c = num(getComputedStyle(n).backgroundColor); if (c.length === 3 || (c.length === 4 && c[3] > 0.99)) return c; } return [255, 255, 255]; };
  const lum = (c) => { const f = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const t = (n) => n.textContent.replace(/\\s+/g, " ").trim();
  const info = (n) => { const r = n.getBoundingClientRect(); return { text: t(n), size: parseFloat(getComputedStyle(n).fontSize), top: r.top, right: r.right, left: r.left,
    contrast: +ratio(num(getComputedStyle(n).color).slice(0, 3), back(n)).toFixed(2) }; };
  return [...document.querySelectorAll("#hx-rows .hx-row")].map((row) => ({ name: t(row.querySelector(".hx-name")),
    ko: row.querySelector(".hx-ko") ? info(row.querySelector(".hx-ko")) : null, en: row.querySelector(".hx-en") ? info(row.querySelector(".hx-en")) : null,
    rule: t(row.querySelector(".hx-f").children[1]), width: document.documentElement.clientWidth,
    sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth || document.querySelector("#harness-pane").scrollWidth > document.querySelector("#harness-pane").clientWidth }));
})()"""
KO_RULE = ("\uba54\ubaa8\ub294 \uc9e7\uac8c \uc4f0\uace0 \ub0a0\uc9dc\ub97c \ubd99\uc774\uba70, \uc624\ub798\ub418\uc5b4 \ub354\ub294 \uc4f0\uc774\uc9c0 \uc54a\ub294 \uae30\ub85d\uc740 "
           "\uaddc\uce59 \ub2f4\ub2f9\uc790\uac00 \uc815\ub9ac\ud55c \ub4a4\uc5d0 \uc9c0\uc6c1\ub2c8\ub2e4.")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size,name", [(DESKTOP, "1280"), (PHONE, "390")])
def test_a_rule_row_shows_its_korean_line_as_the_main_line_and_the_english_rule_under_it_smaller(served, browser, size, name, scheme):
    open_page(served, browser, size, scheme=scheme)
    by = {r["name"]: r for r in browser.evaluate(RULE_LINES)}
    ko = by["RULES.md:72"]
    assert ko["ko"]["text"] == KO_RULE and ko["en"]["text"] == "Keep the notes short and dated.", ko
    assert ko["en"]["size"] < ko["ko"]["size"] and ko["en"]["top"] > ko["ko"]["top"], ko     # smaller, and under the Korean line
    assert min(ko["ko"]["contrast"], ko["en"]["contrast"]) >= 4.5, ko                          # readable in this palette
    assert ko["ko"]["right"] <= ko["width"] and ko["en"]["right"] <= ko["width"] and ko["ko"]["left"] >= 0 and ko["sideways"] is False, ko
    # rule_ko null: the English rule alone, as before; a code row has no rule_ko key at all: unchanged
    for n, rule in (("RULES.md:32", "Write only what the owner needs in a reply to the owner."), ("reply-check.py", "Answer in the language the owner wrote in.")):
        assert by[n]["ko"] is None and by[n]["en"] is None and by[n]["rule"] == rule, by[n]
    shot(browser, f"harness-rule-second-line-{name}-{scheme}.png")


def test_a_row_with_no_korean_line_or_an_empty_one_shows_the_english_rule_alone_and_the_chips_still_filter(served, browser, tmp_path):
    rows = [{"harness": "a.md:1", "rule": "English only.", "rule_ko": "", "kind": "rulebook", "is_code": False, "where": "w", "strength": "text-only"},
            {"harness": "b.md:2", "rule": "Both.", "rule_ko": KO_RULE, "kind": "rulebook", "is_code": False, "where": "w", "strength": "notify"},
            {"harness": "c.py", "rule": "Code.", "kind": "hook", "is_code": True, "where": "w", "strength": "block"}]
    f = tmp_path / "catalog.json"
    f.write_text(json.dumps({"generated_at": "2026-11-30T19:59:48+09:00", "rows": rows}))
    open_page(served, browser, PHONE, path=f)
    by = {r["name"]: r for r in browser.evaluate(RULE_LINES)}
    assert by["a.md:1"]["ko"] is None and by["a.md:1"]["rule"] == "English only." and by["b.md:2"]["ko"]["text"] == KO_RULE
    chip(browser, "text-only")
    assert wait_for(browser, 'document.querySelectorAll("#hx-rows .hx-row").length === 1', 5.0)
    assert [r["name"] for r in browser.evaluate(RULE_LINES)] == ["a.md:1"]
