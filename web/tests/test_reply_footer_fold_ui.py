"""The footer of a reply (the Write-up and Board notes, `splitFooter` in shared.js) hidden in the default mode.

Held, in a headless Chromium against the real server (a reply with a body and a footer, one that is only a footer, one with a footer and a closing ask,
one with no footer):
  - Advanced off (the default): the footer is not drawn and there is no toggle button anywhere in the chat (no `.foot-toggle` element); the reply takes no
    extra height for it (its bottom edge is its body's bottom edge, as for a reply with no footer); the body, and a closing ask after the footer, stay; the
    footer's text is still in the page, the copy button stays;
  - Advanced on: the footer is drawn as it always was, with no toggle;
  - the switch at run time (the page's prefs and the menu's change event) follows at once on a reply already drawn, both ways, and the gap goes and
    comes back with it;
  - nothing of the old "Notes" word is left in the page's strings.
"""

from __future__ import annotations

import json

from conftest import NAME, SID, register_session, transcript_file, transcript_line

BODY = "Merged and deployed. The details are above."
FOOT = "Write-up: none, the PR body holds the record.\nBoard:\n- the item: no change"
ASK = "Drop both items? Answer on the item."
CASES = {"both": BODY + "\n\n" + FOOT, "only": FOOT, "ask": BODY + "\n\n" + FOOT + "\n\n" + ASK, "plain": BODY}
TRANSCRIPT = transcript_line("user", [{"type": "text", "text": "report"}], "n-u") + "".join(
    transcript_line("assistant", [{"type": "text", "text": t}], f"n-{k}", model="claude-opus-5-5") for k, t in CASES.items())

PROBE = r"""
new Promise((res) => { const t0 = Date.now(); (function poll() {
  const msgs = [...document.querySelectorAll("#chat > .msg.assistant")];
  if (msgs.length < %d && Date.now() - t0 < 20000) return setTimeout(poll, 100);
  const vis = (n) => !!n && getComputedStyle(n).display !== "none" && n.getBoundingClientRect().height > 0;
  const out = {};
  for (const m of msgs) {
    const f = m.querySelector(":scope > .md.footer"), b = m.querySelector(":scope > .md:not(.footer):not(.tail)"), tail = m.querySelector(":scope > .md.tail");
    out[m.dataset.uuid.slice(2)] = { footer: vis(f), footerText: f ? f.textContent : null, tail: vis(tail), body: vis(b),
      copy: !!m.querySelector(".copy-btn"), toggles: m.querySelectorAll(".foot-toggle, button[aria-expanded]").length,
      gap: b ? m.getBoundingClientRect().bottom - b.getBoundingClientRect().bottom : null, height: m.getBoundingClientRect().height };
  }
  res({ msgs: out, toggles: document.querySelectorAll(".foot-toggle").length, adv: document.documentElement.classList.contains("adv-on") });
})(); })
"""


def open_chat(served, browser):
    transcript_file(served).write_text(TRANSCRIPT)
    register_session(served, NAME, SID)   # outside Advanced the session's address is its id, which the page reads from the registry
    browser.open(f"{served['url']}/#s={NAME}", keep_advanced=True)   # these tests set Advanced themselves


def probe(browser) -> dict:
    return browser.evaluate(PROBE % len(CASES))


def switch(browser, on: bool) -> None:
    """The menu's Advanced switch tapped as it is (v3-menu.js saves the prefs, then the change event reaches the page)."""
    browser.evaluate(f"(() => {{ const s = document.getElementById('v3-advanced'); if (s.checked !== {json.dumps(on)}) s.click(); return true; }})()")


def test_the_footer_is_hidden_in_the_default_mode_with_no_toggle_and_no_gap(served, browser):
    open_chat(served, browser)
    got = probe(browser)
    assert got["toggles"] == 0 and not got["adv"], got
    m = got["msgs"]
    for name in ("both", "only", "ask"):
        assert not m[name]["footer"] and m[name]["toggles"] == 0, (name, m[name])
        assert "Write-up" in m[name]["footerText"], name   # the text is still in the page: rendering only
        assert m[name]["copy"], name
    assert m["both"]["body"] and m["both"]["tail"] is False and m["ask"]["tail"] and m["ask"]["body"] and m["only"]["body"] is False
    assert m["plain"]["footerText"] is None and m["plain"]["body"]
    # no gap: the reply ends where its body ends, as a reply with no footer does
    assert abs(m["both"]["gap"] - m["plain"]["gap"]) < 0.5, (m["both"]["gap"], m["plain"]["gap"])
    assert abs(m["both"]["height"] - m["plain"]["height"]) < 0.5, (m["both"]["height"], m["plain"]["height"])


def test_advanced_shows_the_footer_as_before_with_no_toggle(served, advanced, browser):
    open_chat(served, browser)
    got = probe(browser)
    assert got["toggles"] == 0 and got["adv"], got
    for name in ("both", "only", "ask"):
        assert got["msgs"][name]["footer"] and got["msgs"][name]["toggles"] == 0, (name, got["msgs"][name])
    assert got["msgs"]["both"]["height"] > got["msgs"]["plain"]["height"]


def test_the_advanced_switch_at_run_time_follows_on_a_reply_already_drawn(served, browser):
    open_chat(served, browser)
    hidden = probe(browser)["msgs"]["both"]
    assert not hidden["footer"]
    switch(browser, True)
    got = probe(browser)
    assert got["msgs"]["both"]["footer"] and got["toggles"] == 0 and got["msgs"]["both"]["height"] > hidden["height"], got
    switch(browser, False)
    got = probe(browser)
    m = got["msgs"]["both"]
    assert not m["footer"] and got["toggles"] == 0 and abs(m["height"] - hidden["height"]) < 0.5 and abs(m["gap"] - got["msgs"]["plain"]["gap"]) < 0.5, got


def test_the_notes_word_is_gone_from_the_page_strings(served, browser):
    open_chat(served, browser)
    probe(browser)
    assert browser.evaluate("""typeof SalaI18n !== 'undefined' && ['en', 'ko'].every((l) => { SalaI18n.setLang(l); return SalaI18n.t('app.notes') === 'app.notes'; })""")
