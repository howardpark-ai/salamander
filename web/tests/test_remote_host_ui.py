"""A session of another machine in the list (a row with `host`), in headless Chromium: the same name, pid and agent id
as this machine's session never mix, its requests say ?host=, and its strings are drawn as text. The other machine is a
stub of fetch and EventSource in the page; all values are invented."""

from __future__ import annotations

import json
import pytest

from conftest import advanced_on
from helpers_board_items_ui import wait_for
from sala_web import owner as OW

HOST = "box-b"
STUB = """
(() => {
  window.__far = [];
  const real = window.fetch;
  const json = (o) => Promise.resolve(new Response(JSON.stringify(o),
    { headers: { "Content-Type": "application/json" } }));
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (u.includes("host=HOST")) { window.__far.push(u); return json({ ok: true }); }
    const r = await real(url, opts);
    const overview = u.startsWith("api/overview");
    if (u !== "api/sessions" && !overview) return r;
    const d = await r.json();
    const rows = overview ? d.sessions : d.scopes[0].groups[0].sessions;
    rows.push({ ...rows[0], host: "HOST", role: "<img src=x onerror=window.pwned=1>" });
    return json(d);
  };
  window.EventSource = class {
    static OPEN = 1; static CLOSED = 2; readyState = 1;
    constructor(url) { this.url = String(url); this.on = {}; }
    addEventListener(type, fn) {
      if (type !== "reset" || !this.url.includes("host=HOST")) return;
      window.__far.push(this.url);
      const blocks = [{ kind: "text", text: "words from the other machine" }];
      const messages = [{ role: "assistant", uuid: "f1", blocks }];
      const doc = { session: { sessionId: "far" }, start: true, before: 0, messages };
      setTimeout(() => fn({ data: JSON.stringify(doc) }), 0);
    }
    close() {}
  };
})();
""".replace("HOST", HOST)


def test_the_same_session_name_on_two_machines_never_mixes(served, browser):
    advanced_on(served)
    name = served["name"]
    key = f"{name}@{HOST}"
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.width = 1280
    browser.open(f"{served['url']}/s/{name}")
    browser.wait_ready()
    assert wait_for(browser, f"state.byName.has({key!r}) && state.byName.has({name!r})")
    local, far = browser.evaluate(f"[state.byName.get({name!r}).pid, state.byName.get({key!r}).pid]")
    assert local != far

    def type_(text):
        browser.evaluate(f"setText({text!r}); saveDraft()")

    type_("for this machine")
    browser.evaluate(f"selectSession({key!r})")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('words from the other machine')")
    assert browser.evaluate("getText()") == ""
    title = browser.evaluate("document.querySelector('#title .name').textContent")
    assert title == name + HOST
    assert browser.evaluate("getComputedStyle(document.querySelector('#shell-btn')).display") == "none"
    assert browser.evaluate("!document.querySelector('#top-session img') && !window.pwned")

    type_("for the other one")
    browser.evaluate("send()")
    assert wait_for(browser, "window.__far.some((r) => r.startsWith('api/outbox/') || r.includes('/send'))")
    asked = browser.evaluate("window.__far")
    assert all(f"host={HOST}" in u and "%40" not in u and "@" not in u for u in asked), asked

    browser.evaluate(f"selectSession({name!r})")
    assert browser.evaluate("getText()") == "for this machine"
    assert "words from the other machine" not in browser.evaluate("document.querySelector('#chat').textContent")

    browser.open(f"{served['url']}/s/{name}%40{HOST}")
    browser.wait_ready()
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('words from the other machine')")


def test_the_agents_table_opens_the_remote_row_on_its_own_machine(served, browser):
    advanced_on(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.width = 1280
    browser.open(f"{served['url']}/overview")
    browser.wait_ready()
    link = "[...document.querySelectorAll('#sp-table tr')].find((r) => r.querySelector('.hosttag'))?.querySelector('a')"
    assert wait_for(browser, f"!!{link}")
    assert browser.evaluate(f"{link}.textContent") == served["name"]
    browser.evaluate(f"{link}.click()")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('words from the other machine')")


def test_what_is_kept_of_another_machines_session_is_its_own_and_its_403_removes_nothing(
        served, browser, monkeypatch):
    monkeypatch.setattr(OW.Owner, "email_of", lambda self, request: "alex@example.test")
    advanced_on(served)
    name = served["name"]
    key = f"{name}@{HOST}"
    refusing = """const under = window.fetch; window.fetch = (u, o) => String(u).includes("api/search")
      ? Promise.resolve(new Response("{}", { status: 403 })) : under(u, o);"""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB + refusing})
    browser.width = 1280
    browser.open(f"{served['url']}/s/{name}")
    browser.wait_ready()
    assert wait_for(browser, f"state.byName.has({key!r}) && !!composerOwner?.id")
    browser.evaluate("setText('for this machine'); saveDraft()")
    browser.evaluate(f"selectSession({key!r})")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('words from the other machine')")
    browser.evaluate("setText('for the other one'); saveDraft(); dispatchEvent(new Event('pagehide'))")

    views = json.loads(browser.evaluate("localStorage.getItem('salaweb.lastShown')"))["views"]
    far = [v for v in views.values() if v["session"] == key]
    assert far and all(v["id"].endswith(f"@{HOST}") for v in far), views
    assert all(not v["id"].endswith(f"@{HOST}") for v in views.values() if v["session"] == name), views
    records = json.loads(browser.evaluate("localStorage.getItem('salaweb.draftOf')"))
    local, other = (records[f"salaweb.sessionDraft.{n}"]["id"] for n in (name, key))
    assert other.endswith(f"@{HOST}") and not local.endswith(f"@{HOST}")
    assert browser.evaluate(f"SalaDrafts.read({name!r}, [{other!r}])") is None
    assert browser.evaluate(f"SalaDrafts.read({key!r}, [{local!r}])") is None

    browser.evaluate(f"fetch('api/search?q=a&host={HOST}').then(() => '')")
    assert browser.evaluate(f"SalaDrafts.read({name!r}, [{local!r}])") == "for this machine"
    assert browser.evaluate("!!localStorage.getItem('salaweb.lastShown')")
    browser.evaluate("fetch('api/search?q=a').then(() => '')")
    assert browser.evaluate("!localStorage.getItem('salaweb.draftOf') && !localStorage.getItem('salaweb.lastShown')")


NOTES = """
(() => {
  const real = window.fetch;
  window.fetch = async (url, opts) => {
    const r = await real(url, opts);
    if (!String(url).startsWith("api/overview")) return r;
    const d = { ...await r.json(), hostErrors: { "box-b": "older", "box-c": "unreachable" } };
    return new Response(JSON.stringify(d), { headers: { "Content-Type": "application/json" } });
  };
  window.EventSource = class { addEventListener() {} close() {} };
})();
"""


def test_the_agents_table_names_a_machine_that_is_behind_or_cannot_be_read(served, browser):
    advanced_on(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NOTES})
    browser.width = 1280
    browser.open(f"{served['url']}/overview")
    browser.wait_ready()
    assert wait_for(browser, "document.querySelectorAll('#sp-hosts details').length === 2")
    assert browser.evaluate("[...document.querySelectorAll('#sp-hosts summary')].map((s) => s.textContent)") == [
        "box-b: other version", "box-c: can't be read"]
    tip = "document.querySelector('#sp-hosts details span')"
    assert browser.evaluate(f"{tip}.checkVisibility()") is False
    browser.evaluate("document.querySelector('#sp-hosts summary').click()")
    assert browser.evaluate(f"{tip}.checkVisibility()") is True


MOVED = """
(() => {
  const real = window.fetch;
  window.fetch = async (url, opts) => {
    const r = await real(url, opts);
    if (url === "api/resolve/AGENT") {   // the server's answer for a sleeper's permanent id
      return new Response(JSON.stringify({ found: true, state: "live", name: "gone" }));
    }
    if (url !== "api/sessions") return r;
    const d = await r.json();
    const rows = d.scopes[0].groups[0].sessions;
    const gone = { ...rows[0], name: "gone", pid: 0, sessionId: "moved-1", agentId: "AGENT", status: "sleeping",
      sleeping: "2026-11-26T01:00:00Z", opensIn: "HOST" };
    rows.push(gone, { ...rows[0], name: "THERE", sessionId: "moved-1", agentId: null, host: "HOST" });
    return new Response(JSON.stringify(d), { headers: { "Content-Type": "application/json" } });
  };
})();
""".replace("HOST", HOST).replace("AGENT", "0f0f0f0f-1111-2222-3333-444444444444")


@pytest.mark.parametrize("ref,there", [("gone", "gone"), ("0f0f0f0f-1111-2222-3333-444444444444", "gone"),
                                       ("gone", "gone-there")], ids=["name", "id", "other-name-there"])
def test_the_old_address_of_a_moved_session_opens_it_where_it_lives(served, browser, ref, there):
    advanced_on(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": MOVED.replace("THERE", there)})
    browser.width = 1280
    browser.open(f"{served['url']}/s/{ref}")
    browser.wait_ready()
    assert wait_for(browser, f"state.selected === '{there}@{HOST}'"), browser.evaluate("state.selected")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('words from the other machine')")
