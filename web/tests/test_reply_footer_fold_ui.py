"""The footer of a reply (the Write-up and Board notes, `splitFooter` in shared.js) folded behind one quiet "Notes" line in the default mode.

Held, in a headless Chromium against the real server (a reply with a body and a footer, one that is only a footer, one with a footer and a closing ask,
one with no footer):
  - Advanced off (the default): the footer is not drawn; one toggle line stands where it was ("Notes", in the page's language, with a chevron), in the muted
    colour at the footer's size; the body, and a closing ask after the footer, stay; a reply with no footer has no toggle; the footer's text is still in the page;
  - a tap on the toggle opens the footer in place (aria-expanded true, the footer drawn under the toggle), a second tap shuts it;
  - Advanced on: no toggle, the footer drawn as it always was; the switch at run time (the page's prefs and the menu's change event) follows at once on a
    reply already drawn, both ways;
  - the words of the line come from the page's language (Korean on a Korean page);
  - the toggle fits at 360, 412 and 1280 px with no sideways scroll, and takes the muted colour in the light and the dark palette;
  - the message keeps its copy button, which copies the text as written (test_reply_footer.py holds the copied text).
"""

from __future__ import annotations

import json
import time

from conftest import NAME, transcript_file, transcript_line

BODY = "Merged and deployed. The details are above."
FOOT = "Write-up: none, the PR body holds the record.\nBoard:\n- the item: no change"
ASK = "Drop both items? Answer on the item."
CASES = {"both": BODY + "\n\n" + FOOT, "only": FOOT, "ask": BODY + "\n\n" + FOOT + "\n\n" + ASK, "plain": "Nothing to note here, just text."}
TRANSCRIPT = transcript_line("user", [{"type": "text", "text": "report"}], "n-u") + "".join(
    transcript_line("assistant", [{"type": "text", "text": t}], f"n-{k}", model="claude-opus-5-5") for k, t in CASES.items())

PROBE = r"""
new Promise((res) => { const t0 = Date.now(); (function poll() {
  const msgs = [...document.querySelectorAll("#chat > .msg.assistant")];
  if (msgs.length < %d && Date.now() - t0 < 20000) return setTimeout(poll, 100);
  const vis = (n) => !!n && getComputedStyle(n).display !== "none" && n.getBoundingClientRect().height > 0;
  const out = {};
  for (const m of msgs) {
    const t = m.querySelector(":scope > .foot-toggle"), f = m.querySelector(":scope > .md.footer");
    const cs = t && getComputedStyle(t);
    out[m.dataset.uuid.slice(2)] = { toggle: vis(t), text: t ? t.textContent : null, expanded: t ? t.getAttribute("aria-expanded") : null, footer: vis(f),
      footerText: f ? f.textContent : null, tail: vis(m.querySelector(":scope > .md.tail")),
      body: vis(m.querySelector(":scope > .md:not(.footer):not(.tail)")), color: cs && cs.color, size: cs && parseFloat(cs.fontSize),
      copy: !!m.querySelector(".copy-btn"), order: [...m.children].map((c) => c.className.split(" ")[0]).join(","),
      box: t && vis(t) ? (({ left, right, top, bottom }) => ({ left, right, top, bottom }))(t.getBoundingClientRect()) : null };
  }
  const probe = document.createElement("i"); probe.style.color = "var(--muted)"; document.body.append(probe);
  const muted = getComputedStyle(probe).color; probe.remove();
  res({ msgs: out, docScroll: document.documentElement.scrollWidth, width: innerWidth, muted });
})(); })
"""


def open_chat(served, browser, width=None):
    transcript_file(served).write_text(TRANSCRIPT)
    browser.open(f"{served['url']}/#s={NAME}")
    if width:
        browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": width <= 760})


def probe(browser) -> dict:
    return browser.evaluate(PROBE % len(CASES))


def click(browser, uuid: str) -> None:
    assert browser.evaluate(f"""(() => {{ const t = document.querySelector('#chat > .msg[data-uuid="n-{uuid}"] > .foot-toggle'); if (!t) return false; t.click(); return true; }})()""")


def switch(browser, on: bool) -> None:
    """The menu's Advanced switch tapped as it is (v3-menu.js saves the prefs, then the change event reaches the page)."""
    browser.evaluate(f"(() => {{ const s = document.getElementById('v3-advanced'); if (s.checked !== {json.dumps(on)}) s.click(); return true; }})()")


def test_the_footer_is_folded_behind_one_notes_line_in_the_default_mode(served, browser):
    open_chat(served, browser)
    got = probe(browser)["msgs"]
    for name in ("both", "only", "ask"):
        m = got[name]
        assert m["toggle"] and m["text"] == "Notes" and m["expanded"] == "false" and not m["footer"], (name, m)
        assert "Write-up" in m["footerText"], name   # the text is still in the page: rendering only
        assert m["copy"], name
    assert got["both"]["body"] and got["both"]["tail"] is False and got["ask"]["tail"] and got["ask"]["body"]
    assert got["only"]["body"] is False
    assert got["plain"]["toggle"] is False and got["plain"]["text"] is None and got["plain"]["body"]


def test_the_toggle_opens_the_footer_in_place_and_a_second_tap_shuts_it(served, browser):
    open_chat(served, browser)
    probe(browser)
    click(browser, "both")
    m = probe(browser)["msgs"]["both"]
    assert m["expanded"] == "true" and m["footer"] and m["toggle"], m
    assert m["order"].startswith("md,foot-toggle,md"), m["order"]   # it opens under the toggle
    click(browser, "both")
    m = probe(browser)["msgs"]["both"]
    assert m["expanded"] == "false" and not m["footer"] and m["toggle"], m


def test_advanced_shows_the_footer_as_before_with_no_toggle(served, advanced, browser):
    open_chat(served, browser)
    got = probe(browser)["msgs"]
    for name in ("both", "only", "ask"):
        assert got[name]["footer"] and got[name]["toggle"] is False, (name, got[name])


def test_the_advanced_switch_at_run_time_follows_on_a_reply_already_drawn(served, browser):
    open_chat(served, browser)
    assert probe(browser)["msgs"]["both"]["toggle"]
    switch(browser, True)
    m = probe(browser)["msgs"]["both"]
    assert m["footer"] and m["toggle"] is False, m
    switch(browser, False)
    m = probe(browser)["msgs"]["both"]
    assert m["toggle"] and not m["footer"], m


def test_the_word_follows_the_page_language(served, browser):
    open_chat(served, browser)
    probe(browser)
    browser.evaluate("SalaI18n.setLang('ko'); true")
    end = time.time() + 5
    text = ""
    want = chr(0xAE30) + chr(0xB85D)   # the Korean word for a record (Hangul is written as escapes only: test_i18n.py)
    while time.time() < end and text != want:
        text = browser.evaluate("""document.querySelector('#chat > .msg[data-uuid="n-both"] > .foot-toggle').textContent""")
        time.sleep(0.1)
    assert text == want


def test_the_line_fits_phone_and_desktop_widths_in_both_palettes(served, browser):
    for width in (360, 412, 1280):
        open_chat(served, browser, width)
        got = probe(browser)
        assert got["width"] == width and got["docScroll"] <= width, (width, got["docScroll"])
        m = got["msgs"]["both"]
        assert m["toggle"] and 0 <= m["box"]["left"] and m["box"]["right"] <= width and m["size"] <= 13 and m["color"] == got["muted"], (width, m)
        assert m["box"]["bottom"] - m["box"]["top"] <= 48, (width, m["box"])
    for dark in (True, False):
        browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
        time.sleep(0.3)
        got = probe(browser)
        assert got["msgs"]["both"]["color"] == got["muted"], (dark, got["msgs"]["both"]["color"], got["muted"])
