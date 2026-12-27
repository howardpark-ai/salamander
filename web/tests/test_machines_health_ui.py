"""A machine card's last 24 hours in a browser (static/machines.js, machines.css), at a phone's width (390) and a desktop's (1280), dark
and light: the graphs, the verdicts, the peaks, a gap drawn as a gap, the WSL tag, the explanation that opens only on a press, and no
sideways scroll. The page reads the real api/machines over a made-up fleet (machines_world.py); nothing here reaches a real machine.
"""

from __future__ import annotations

import json

import pytest

from test_machines_ui import DESKTOP, PHONE, fleet, open_tab, screenshot, wait

pytestmark = pytest.mark.usefixtures("advanced")


def readings(now: float) -> dict[str, dict]:
    start = int(now) - 20 * 3600
    calm = [[start + i * 300, 30.0, 5.0, 40.0, 0.0, 300] for i in range(100)]
    hot = [[start + i * 300, 97.0, 75.0, 60.0, 0.0, 300] for i in range(150, 156)]          # after a gap of four hours
    busy = [[start + i * 300, 95.0, 20.0, 93.0, 1.0, 300] for i in range(100)]
    return {"alpha-box": {"schema": 1, "side": "linux", "points": calm + hot}, "beta-box": {"schema": 1, "side": "wsl", "points": busy}}


def write(w) -> None:
    folder = w.root / "health"
    folder.mkdir()
    for name, doc in readings(w.now).items():
        (folder / f"{name}.json").write_text(json.dumps(doc))


SEEN = """(() => {
  const t = (n) => n.textContent.replace(/\\s+/g, " ").trim();
  const card = (name) => document.querySelector(`#mc-grid .mc-card[data-machine="${name}"]`);
  const m = (name, k) => card(name).querySelector(`[data-metric="${k}"]`);
  return {
    aCpu: t(m("alpha-box", "cpu")), aMem: t(m("alpha-box", "mem")), bCpu: t(m("beta-box", "cpu")),
    none: t(card("delta-box").querySelector(".mc-hl")), graphs: card("delta-box").querySelectorAll("svg.mc-graph").length,
    wsl: [!!card("alpha-box").querySelector(".mc-side"), !!card("beta-box").querySelector(".mc-side")],
    segments: card("alpha-box").querySelector('[data-metric="cpu"] .mc-use').getAttribute("d").split("M").length - 1,
    shaded: card("alpha-box").querySelectorAll('[data-metric="cpu"] rect.mc-over').length,
    pops: [...document.querySelectorAll("#mc-grid .exp-pop")].map((p) => p.hidden),
    wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    spill: [...document.querySelectorAll("#mc-grid .mc-card")].filter((c) => c.scrollWidth > c.clientWidth + 1).map((c) => c.dataset.machine),
  };
})()"""


@pytest.mark.parametrize("size,tag", [(PHONE, "phone"), (DESKTOP, "desktop")])
def test_the_last_day_of_each_machine(served, browser, monkeypatch, size, tag):
    with fleet(served, monkeypatch) as w:
        write(w)
        open_tab(served, browser, size)
        wait(browser, '!!document.querySelector("#mc-grid svg.mc-graph")', "the graphs")
        m = browser.evaluate(SEEN)
        assert "overloaded 30 min" in m["aCpu"] and "Peak use 97% at" in m["aCpu"] and "overloaded then" in m["aCpu"] and "Peak waiting 75%" in m["aCpu"], m
        assert "not overloaded" in m["aMem"] and "busy, keeping up" in m["bCpu"] and "keeping up then" in m["bCpu"], m
        assert m["none"] == "No CPU or memory history yet" and m["graphs"] == 0, m
        assert m["wsl"] == [False, True] and m["segments"] == 2 and m["shaded"] == 6, m
        assert m["pops"] and all(m["pops"]) and m["wide"] <= 0 and m["spill"] == [], m
        screenshot(browser, f"machines-health-{tag}-dark.png")
        browser.evaluate("document.querySelector('#mc-grid .mc-card[data-machine=\"beta-box\"] .exp-help').click(); ''")
        text = wait(browser, "(() => { const p = [...document.querySelectorAll('#mc-grid .exp-pop')].find((x) => !x.hidden); return p && p.textContent; })()", "the explanation")
        assert "CPU waiting 50% or more" in text and "WSL" in text, text
        box = browser.evaluate("(() => { const r = [...document.querySelectorAll('#mc-grid .exp-pop')].find((x) => !x.hidden).getBoundingClientRect(); return [r.left, r.right, innerWidth]; })()")
        assert box[0] >= 0 and box[1] <= box[2], box
        browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "light"}]})
        screenshot(browser, f"machines-health-{tag}-light.png")
