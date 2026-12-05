"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json

WORD = "w" * 200

URL = "https://example.com/" + "a-very-long-path-segment/" * 10 + "end"


def choice(n: int = 3, long: bool = False) -> dict:
    return {"kind": "choice", "text": "Pick one\n" + "\n".join(f"{i}. Option {i}" for i in range(1, n + 1)), "focus": None,
            "title": ("Which one should it be? " + WORD + " " + URL) if long else "Which one should it be?",
            "options": [{"n": i, "label": f"Option {i}" + (" " + WORD if long else ""), "description": ("It is described at length. " + URL) if long else f"About {i}", "checked": False}
                        for i in range(1, n + 1)]}


def multi(n: int = 4, long: bool = False) -> dict:
    return {**choice(n, long), "kind": "multi", "text": "Pick any\n" + "\n".join(f"{i}. [ ] Option {i}" for i in range(1, n + 1)), "focus": 1}


def serve_card(browser, card) -> None:
    """api/s/<pid>/dialog answers `window.__card` (a test changes it live); the posts are kept in `window.__posts`."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """(() => {
  const real = window.fetch.bind(window), json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
  window.__card = %s; window.__posts = [];
  window.fetch = (url, opts) => {
    if (/^api\\/s\\/\\d+\\/dialog$/.test(String(url))) {
      if (opts && opts.method === "POST") { window.__posts.push(JSON.parse(opts.body)); window.__card = null; return Promise.resolve(json({ ok: true, sent: [] })); }
      return Promise.resolve(json({ card: window.__card }));
    }
    return real(url, opts);
  };
})()""" % json.dumps(card)})

MEASURE = r"""(() => {
  const vw = document.documentElement.clientWidth, root = document.scrollingElement, card = document.querySelector('#v3-choice > .q-card, #chat > .q-card'), out = [], scrollers = [], small = [];
  for (const n of [card, ...card.querySelectorAll('*')]) {
    const r = n.getBoundingClientRect(), cs = getComputedStyle(n);
    if (r.width && (r.right > vw + 0.5 || r.left < -0.5)) out.push((n.className || n.tagName) + ' ' + Math.round(r.left) + '-' + Math.round(r.right));
    if ((cs.overflowX === 'auto' || cs.overflowX === 'scroll') && n.scrollWidth > n.clientWidth + 0.5) scrollers.push(n.tagName + '.' + n.className);
    if (n.matches('button, label.q-opt') && r.height < 43.5) small.push(n.className + ' ' + Math.round(r.height));
  }
  const pane = document.getElementById('chat-pane'), chat = document.getElementById('chat');
  return { vw, page: [root.scrollWidth, root.clientWidth], body: [document.body.scrollWidth, document.body.clientWidth], pane: [pane.scrollWidth, pane.clientWidth],
           chat: [chat.scrollWidth, chat.clientWidth], card: [card.scrollWidth, card.clientWidth], out: out.slice(0, 8), scrollers, small,
           last: card.parentElement.id === 'v3-choice' ? pane.firstElementChild === card.parentElement && !chat.querySelector('.q-card') : chat.lastElementChild === card, buttons: card.querySelectorAll('button.q-opt').length, boxes: card.querySelectorAll('input[type=checkbox]').length,
           numbered: card.querySelectorAll('ol, li').length }; })()"""


def check(m: dict, where: str) -> None:
    assert m["page"][0] <= m["page"][1] and m["body"][0] <= m["body"][1], f"{where}: the page scrolls sideways: {m}"
    assert m["pane"][0] <= m["pane"][1] and m["chat"][0] <= m["chat"][1], f"{where}: the pane or the thread scrolls sideways: {m}"
    assert m["card"][0] <= m["card"][1], f"{where}: the card is wider than its box: {m}"
    assert m["out"] == [] and m["scrollers"] == [], f"{where}: something ends outside the window or scrolls by itself: {m}"
    assert m["small"] == [], f"{where}: a tap target is under 44 px: {m}"
