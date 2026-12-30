"""The last view is drawn from the browser's own storage while the server is asked (static/lastview.js).

A headless Chromium (conftest.py: `served`, `browser`; skipped when none is installed). "Held" is a load whose api/
requests (or app.js) are not answered until released. All names are invented."""

from __future__ import annotations

import json
import re
import time

import pytest
from conftest import NAME, SAMPLE_TRANSCRIPT, transcript_file, transcript_line
from helpers_chat_boot_ui import until
from helpers_v3_bar_ui import put_advanced
from sala_web import owner as OW
from sala_web import timingdebug as TD
from sala_web.app import STATIC
from test_first_load_ui import put_lang
from test_overview_columns import STUB as AGENTS

COPY = "#main > .lastview"
KEY = "salaweb.lastShown"
SAID = "bold link"   # in the sample transcript's reply
SHOWN = f"(document.querySelector('{COPY} #chat')?.innerText || '').includes('{SAID}')"
REAL = f"(document.querySelector('#chat').innerText || '').includes('{SAID}') && !document.querySelector('{COPY}')"
API, APP_JS = "*/api/*", "*/static/app.js\\?*"
# where the last message is on screen: of the copy, or of the real thread
LAST = """(() => { const all = [...document.querySelectorAll('%s > .msg')]
  .filter((e) => e.getBoundingClientRect().height);
  const r = all[all.length - 1].getBoundingClientRect();
  return [Math.round(r.left), Math.round(r.bottom), Math.round(r.width), Math.round(r.height)]; })()"""


@pytest.fixture
def who(monkeypatch):
    """The account the server names for each request; None: no account."""
    now = {"email": "alex@example.test"}
    monkeypatch.setattr(OW.Owner, "email_of", lambda self, request: now["email"])
    return now


@pytest.fixture
def long_thread(served):
    """Enough typed turns and replies ahead of the sample that the thread scrolls."""
    def turn(n):
        reply = [{"type": "text", "text": f"answer {n}\n\nand a second paragraph of it"}]
        return (transcript_line("user", [{"type": "text", "text": f"question {n}"}], f"q-{n}", human=True)
                + transcript_line("assistant", reply, f"r-{n}", model="claude-opus-5-5"))

    turns = "".join(turn(n) for n in range(12))
    # the last turn is a typed one: the chat view keeps back what the session says to itself
    last = transcript_line("user", [{"type": "text", "text": f"and the {SAID} again"}], "q-last", human=True)
    transcript_file(served).write_text(turns + SAMPLE_TRANSCRIPT + last)


def stored(browser):
    return json.loads(browser.evaluate(f"localStorage.getItem('{KEY}') || 'null'"))


def seen(served, browser, path):
    """A first visit of `path`, then left, which keeps the copy."""
    browser.open(served["url"] + "/" + path)
    browser.wait_ready(REAL)


def load_held(browser, served, path, *patterns):
    browser.send("Page.enable")
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": p} for p in patterns]})
    browser.evaluate("window.__stale = true; ''")
    browser.send("Page.navigate", {"url": served["url"] + "/" + path})
    until(browser, "!window.__stale && !!document.querySelector('#composer')")
    time.sleep(0.5)


def go_on(browser, part):
    """The held requests whose address has `part` go on; the rest stay held."""
    browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
    paused = [e for e in browser.events if e.get("method") == "Fetch.requestPaused"]
    for e in [e for e in paused if part in e["params"]["request"]["url"]]:
        browser.events.remove(e)
        browser.send("Fetch.continueRequest", {"requestId": e["params"]["requestId"]})


@pytest.mark.parametrize("path", ["chat", "s/" + NAME])
def test_the_thread_is_on_screen_before_the_server_answers_and_is_then_replaced_in_place(
        who, served, browser, long_thread, monkeypatch, path):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    seen(served, browser, path)
    load_held(browser, served, path, API)
    try:
        assert browser.evaluate(SHOWN), "drawn with no answer from the server"
        assert browser.evaluate("performance.getEntriesByName('history:rendered').length") == 0
        acting = ", ".join(f"{COPY} {s}" for s in ("a[href]", "button:not([disabled])", "[data-uuid]", "textarea"))
        assert browser.evaluate(f"document.querySelectorAll('{acting}').length") == 0, "nothing in the copy acts"
        mark = f"getComputedStyle(document.querySelector('{COPY}'), '::before')"
        assert browser.evaluate(f"{mark}.animationDelay") == "1.5s", "the refreshing mark comes only after a while"
        before = browser.evaluate(LAST % f"{COPY} #chat")
    finally:
        browser.send("Fetch.disable")
    until(browser, REAL)
    browser.settle()
    after = browser.evaluate(LAST % "#chat")
    moved = max(abs(a - b) for a, b in zip(before, after, strict=True))
    assert moved <= 2, ("no jump as the fresh thread lands", before, after)


@pytest.mark.parametrize("email", ["sam@example.test", None])
def test_another_account_or_none_sees_nothing_of_it_and_it_is_removed(who, served, browser, email):
    path = "s/" + NAME
    seen(served, browser, path)
    load_held(browser, served, path, API)   # leaving the first page kept its copy; this load is still alex's
    browser.send("Fetch.disable")
    until(browser, REAL)
    who["email"] = email
    load_held(browser, served, path, API)
    try:
        assert browser.evaluate(f"!document.querySelector('{COPY}')")
        assert stored(browser) is None
    finally:
        browser.send("Fetch.disable")


def test_what_is_kept_is_keyed_by_the_account_and_sign_out_removes_it(who, served, browser):
    seen(served, browser, "s/" + NAME)
    browser.evaluate("dispatchEvent(new Event('pagehide')); ''")
    kept = stored(browser)
    assert re.fullmatch(r"[0-9a-f]{24}", kept["viewer"]) and "@" not in json.dumps(kept["viewer"])
    (view,), = [list(kept["views"])]
    entry = kept["views"][view]
    assert view.startswith("#s=") and "please look at" in entry["html"] and entry["session"] == NAME
    browser.evaluate("""(() => { const a = document.createElement('a'); a.href = 'app-signin/signout';
      a.addEventListener('click', (e) => e.preventDefault()); document.body.append(a); a.click();
      dispatchEvent(new Event('pagehide')); return ''; })()""")
    assert stored(browser) is None, "removed, and leaving the page does not bring it back"


def test_typing_works_before_app_js_and_the_message_goes_out(who, served, browser):
    path = "s/" + NAME
    seen(served, browser, path)
    load_held(browser, served, path, API, APP_JS)
    try:
        assert browser.evaluate(f"{SHOWN} && typeof loadSessions === 'undefined'")
        browser.evaluate("document.querySelector('#lastview-input').focus(); ''")
        browser.send("Input.insertText", {"text": "typed while it loads"})
    finally:
        go_on(browser, "/static/app.js")   # app.js runs, the server still does not answer
    until(browser, "typeof loadSessions === 'function' && !!document.querySelector('#input')")
    typed = "document.querySelector('#input').innerText.trim()"
    assert browser.evaluate(typed) == "typed while it loads"
    assert browser.evaluate("!document.querySelector('#lastview-input')")
    assert browser.evaluate("document.activeElement.id") == "input"
    browser.send("Input.insertText", {"text": ", then more"})
    browser.send("Fetch.disable")
    until(browser, REAL + " && !document.querySelector('#send').disabled")
    assert browser.evaluate(typed) == "typed while it loads, then more"
    browser.evaluate("""(() => { window.__sent = []; const real = window.fetch;
      window.fetch = (u, o) => {
        if (/\\/send$|api\\/outbox/.test(String(u))) window.__sent.push(String(o && o.body));
        return real(u, o); };
      document.querySelector('#send').click(); return ''; })()""")
    until(browser, "window.__sent.length > 0")
    assert "typed while it loads, then more" in browser.evaluate("window.__sent[0]")


def test_the_page_names_no_account_where_there_is_none(who, served, browser):
    who["email"] = None
    seen(served, browser, "s/" + NAME)
    browser.evaluate("dispatchEvent(new Event('pagehide')); ''")
    assert stored(browser) is None and browser.evaluate("!document.documentElement.dataset.viewer")


def test_the_module_and_the_app_agree_on_their_keys():
    module, app = (STATIC / "lastview.js").read_text(), (STATIC / "app.js").read_text()
    assert "salaweb.lastView3" in module and "salaweb.lastView3" in app
    assert "salaweb.sessionDraft." in module, "drafts are read and written in one place"
    assert "salaweb.sessionDraft." not in app and "salaweb.draft." not in app
    pages = re.search(r"const PAGE_HASHES = (\[[^\]]*\]);", app).group(1)
    assert f"const PAGES = {pages};" in module, "a saved page opens the same view in both"
    index = (STATIC / "index.html").read_text()
    assert index.index("static/lastview.js") < index.index("static/vendor/")
    assert "lastview.js?v={{v}}\" data-late" not in index


def test_the_agents_rows_are_on_screen_before_the_server_answers(who, served, browser):
    put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": AGENTS})
    browser.open(served["url"] + "/agents")
    rows = "#sp-table tbody td:not(.sp-empty)"
    browser.wait_ready(f"!!document.querySelector('{rows}')")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": "window.fetch = () => new Promise(() => {});"})
    load_held(browser, served, "agents", API, APP_JS)
    try:
        assert browser.evaluate(f"document.querySelectorAll('{COPY} {rows}').length > 0")
        assert browser.evaluate("typeof loadSessions === 'undefined'")
        # the lane cards are not the Agents page's
        assert browser.evaluate(f"getComputedStyle(document.querySelector('{COPY} #quota')).display") == "none"
    finally:
        browser.send("Fetch.disable")


def test_the_first_rows_that_beat_the_modules_file_are_not_covered(who, served, browser):
    put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": AGENTS})
    browser.open(served["url"] + "/agents")
    rows = "#sp-table tbody td:not(.sp-empty)"
    browser.wait_ready(f"!!document.querySelector('{rows}')")
    load_held(browser, served, "agents", "*/static/lastview.js\\?*", APP_JS)
    try:
        until(browser, "performance.getEntriesByName('overview:rows').length === 1")
        go_on(browser, "/static/lastview.js")
        until(browser, "!!window.SalaLastView")
        assert stored(browser)["views"], "there was a copy to draw"
        assert browser.evaluate(f"!document.querySelector('{COPY}')")
    finally:
        browser.send("Fetch.disable")


def test_an_open_record_says_what_the_server_knew(served):
    events = TD.with_server([{"name": "open"}, {"name": "hello"}])
    assert events[0]["server"]["up"] >= 0 and "server" not in events[1]


def drafted(browser, name, text, sid, days=0):
    """`text` kept as the draft of the session `sid` called `name`, saved `days` ago, by the copy's account."""
    browser.evaluate(f"""(() => {{ const of = JSON.parse(localStorage.getItem('salaweb.draftOf') || '{{}}');
      localStorage.setItem('salaweb.sessionDraft.{name}', {json.dumps(text)});
      const viewer = document.documentElement.dataset.viewer || JSON.parse(localStorage.getItem('{KEY}')).viewer;
      of['salaweb.sessionDraft.{name}'] = {{ id: {json.dumps(sid)}, viewer, at: Date.now() - {days} * 86400000 }};
      localStorage.setItem('salaweb.draftOf', JSON.stringify(of)); return ''; }})()""")


def away(browser, served):
    """On a plain file of the same site: the page's copy is kept, and nothing there writes storage again."""
    browser.evaluate("window.__stale = true; ''")
    browser.send("Page.navigate", {"url": served["url"] + "/static/style.css"})
    until(browser, "!window.__stale && document.readyState === 'complete'")


def kept_as(browser, served, view, session, draft, **entry):
    """The copy just kept, put under `view` as the session "id-gone" called `session`, with its draft: an ended one."""
    away(browser, served)
    change = json.dumps({"session": session, "id": "id-gone", **entry})
    name = json.dumps(view)
    browser.evaluate(f"""(() => {{ const k = JSON.parse(localStorage.getItem('{KEY}'));
      k.views[{name}] = {{ ...Object.values(k.views)[0], ...{change} }};
      localStorage.setItem('{KEY}', JSON.stringify(k));
      localStorage.setItem('salaweb.lastView3', {name}); return ''; }})()""")
    drafted(browser, session, draft, "id-gone")


@pytest.mark.parametrize("path, view, session", [
    ("", "#s=gone", "gone"), ("chat", "#chat", "gone"), ("s/" + NAME, "#s=" + NAME, NAME)],
    ids=["ended", "chat-changed", "same-name"])
def test_text_for_the_copys_session_never_lands_in_another(
        who, served, browser, long_thread, monkeypatch, path, view, session):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    seen(served, browser, "chat")
    kept_as(browser, served, view, session, "old words")
    load_held(browser, served, path, API, APP_JS)
    try:
        assert browser.evaluate("document.querySelector('#lastview-input').value") == "old words"
        browser.evaluate("document.querySelector('#lastview-input').focus(); ''")
        browser.send("Input.insertText", {"text": " and more"})
        assert browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{session}')") == "old words and more"
    finally:
        browser.send("Fetch.disable")
    until(browser, REAL + " && state.selected === " + json.dumps(NAME) + " && !!state.current")
    assert browser.evaluate("getText()") == "", "the composer of the selected session holds none of it"
    if session != NAME:
        assert browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{session}')") == "old words and more"
        assert not browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{NAME}')")
    else:
        assert view not in stored(browser)["views"] or stored(browser)["views"][view]["id"] != "id-gone"


def open_session(browser, served):
    seen(served, browser, "s/" + NAME)
    until(browser, "!!state.current && !!document.querySelector('#input')")


def type_in(browser, text):
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": text})
    until(browser, f"localStorage.getItem('salaweb.sessionDraft.{NAME}') === {json.dumps(text)}")


def test_a_saved_draft_is_not_restored_into_a_later_session_of_the_same_name(who, served, browser):
    open_session(browser, served)
    away(browser, served)
    drafted(browser, NAME, "for the session before", "id-gone")
    open_session(browser, served)
    assert browser.evaluate("getText()") == ""


def test_the_box_lets_go_when_its_name_becomes_another_sessions(who, served, browser):
    open_session(browser, served)
    type_in(browser, "for this one only")
    browser.evaluate(f"""(() => {{ const s = state.byName.get({json.dumps(NAME)});
      sessionsRead([{{ ...s, agentId: "id-new", sessionId: "conversation-new" }}], new Set([s.name]));
      return ''; }})()""")
    assert browser.evaluate("getText()") == ""


@pytest.mark.parametrize("days, kept", [(6, True), (8, False), (None, False)], ids=["6-days", "8-days", "no-id"])
def test_a_draft_past_a_week_or_of_no_known_session_is_deleted(who, served, browser, days, kept):
    open_session(browser, served)
    away(browser, served)
    if days is None:
        browser.evaluate("localStorage.setItem('salaweb.sessionDraft.other', 'words'); ''")
    else:
        drafted(browser, "other", "words", "id-other", days)
    open_session(browser, served)
    assert browser.evaluate("localStorage.getItem('salaweb.sessionDraft.other')") == ("words" if kept else None)


def test_the_drafts_of_the_app_before_this_one_stay_as_stored_and_reach_no_session(who, served, browser):
    old = {f"salaweb.draft.{NAME}": "  old words\n", "salaweb.draft.other": "other old words"}
    left = f"Object.fromEntries({json.dumps(list(old))}.map((k) => [k, localStorage.getItem(k)]))"
    open_session(browser, served)
    away(browser, served)
    browser.evaluate(f"for (const [k, v] of Object.entries({json.dumps(old)})) localStorage.setItem(k, v); ''")
    open_session(browser, served)
    assert browser.evaluate("getText()") == "" and browser.evaluate(left) == old, "at load"
    type_in(browser, "new words")
    assert browser.evaluate(left) == old, "a new draft under the same name"
    browser.evaluate(f"clearDraft({json.dumps(NAME)}); ''")   # sent
    assert browser.evaluate(left) == old, "sent"
    away(browser, served)
    drafted(browser, NAME, "a week old", "id-gone", 8)
    open_session(browser, served)
    assert browser.evaluate(left) == old, "expiry"
    away(browser, served)
    who["email"] = None
    seen(served, browser, "s/" + NAME)
    assert browser.evaluate(left) == old, "a page that names no account"


@pytest.mark.parametrize("status", [401, 403, "sign-out"])
def test_a_refusal_or_sign_out_deletes_every_kept_draft(who, served, browser, status):
    open_session(browser, served)
    type_in(browser, "on screen")
    drafted(browser, "other", "words", "id-other")
    browser.evaluate("localStorage.setItem('salaweb.draft.other', 'of the app before'); ''")
    if status == "sign-out":
        browser.evaluate("""(() => { const a = document.createElement('a'); a.href = 'app-signin/signout';
          a.addEventListener('click', (e) => e.preventDefault());
          document.body.append(a); a.click(); return ''; })()""")
    else:
        browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*/api/prefs*"}]})
        try:
            browser.evaluate("fetch('api/prefs?probe'); ''")
            deadline, probe = time.time() + 10, []
            while not probe and time.time() < deadline:
                browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
                probe = [e["params"] for e in browser.events
                         if e.get("method") == "Fetch.requestPaused" and "probe" in e["params"]["request"]["url"]]
            answer = {"requestId": probe[-1]["requestId"], "responseCode": status, "body": ""}
            browser.send("Fetch.fulfillRequest", answer)
        finally:
            browser.send("Fetch.disable")
    until(browser, "!localStorage.getItem('salaweb.sessionDraft.other')", 10)
    browser.evaluate("dispatchEvent(new Event('pagehide')); ''")
    assert browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{NAME}')") is None, "nor the one on screen"
    assert browser.evaluate("localStorage.getItem('salaweb.draft.other')") is None, "the app before's too"
    assert stored(browser) is None


def test_a_copy_older_than_a_week_is_deleted_when_seen(who, served, browser):
    seen(served, browser, "s/" + NAME)
    kept_as(browser, served, "#s=old", "old", "", at=int((time.time() - 8 * 86400) * 1000))
    load_held(browser, served, "s/" + NAME, API)
    try:
        assert "#s=old" not in stored(browser)["views"]
    finally:
        browser.send("Fetch.disable")


def answer_held(browser, address, status):
    """The last held request whose address has `address` is answered `status`."""
    browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
    paused = [e["params"] for e in browser.events if e.get("method") == "Fetch.requestPaused"]
    paused = [p for p in paused if address in p["request"]["url"]]
    browser.send("Fetch.fulfillRequest", {"requestId": paused[-1]["requestId"], "responseCode": status, "body": ""})


def probed(browser, path, status, method="GET"):
    """The page asks `path`, and is answered `status`."""
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*probe*"}]})
    try:
        ask = f"fetch('{path}?probe', {{ method: '{method}' }}).then(() => window.__probe = 1)"
        browser.evaluate(f"window.__probe = 0; {ask}; ''")
        deadline = time.time() + 10
        while not any(e.get("method") == "Fetch.requestPaused" for e in browser.events) and time.time() < deadline:
            browser.send("Browser.getVersion")
        answer_held(browser, "probe", status)
        until(browser, "window.__probe === 1", 10)
        browser.events.clear()
    finally:
        browser.send("Fetch.disable")


@pytest.mark.parametrize("path, method", [
    ("api/quota", "GET"), ("api/credit", "GET"), ("api/spend", "GET"), ("api/bedrock-key", "GET"),
    ("api/lanes/a", "GET"),
    ("api/colors/combos", "GET"), ("api/s/1/send", "POST")])
def test_a_403_that_is_not_of_the_account_deletes_nothing(who, served, browser, path, method):
    open_session(browser, served)
    type_in(browser, "on screen")
    browser.evaluate("dispatchEvent(new Event('pagehide')); ''")
    browser.events.clear()
    probed(browser, path, 403, method)
    assert browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{NAME}')") == "on screen"
    assert stored(browser) is not None


def test_a_tab_whose_sign_in_changed_keeps_nothing_of_the_other_account(who, served, browser):
    open_session(browser, served)
    away(browser, served)
    browser.evaluate(f"localStorage.removeItem('{KEY}'); ''")
    open_session(browser, served)
    who["email"] = "sam@example.test"
    browser.evaluate("fetch('api/config').then(() => window.__asked = 1); ''")
    until(browser, "window.__asked === 1")
    browser.evaluate(f"localStorage.removeItem('{KEY}'); dispatchEvent(new Event('pagehide')); ''")
    assert stored(browser) is None, "the thread is not kept under the first account"
    browser.evaluate("window.SalaDrafts.write('other', 'id-other', 'words'); ''")
    assert browser.evaluate("localStorage.getItem('salaweb.sessionDraft.other')") is None


def test_sign_out_in_another_tab_reaches_one_with_nothing_kept(who, served, browser):
    open_session(browser, served)
    # another tab's press on Sign out, with salaweb.lastShown already absent here: only the clearing's time changes
    told = "new StorageEvent('storage', { key: 'salaweb.draftsCleared', newValue: Date.now() + ' out' })"
    browser.evaluate(f"localStorage.removeItem('{KEY}'); dispatchEvent({told}); ''")
    browser.evaluate("dispatchEvent(new Event('pagehide')); ''")
    assert stored(browser) is None


def test_the_stand_in_box_is_named_from_the_catalog(who, served, browser):
    path = "s/" + NAME
    put_lang(served, "ko")
    seen(served, browser, path)
    label = browser.evaluate("SalaI18n.t('app.composer.label')")
    load_held(browser, served, path, API, APP_JS)
    try:
        named = browser.evaluate("document.querySelector('#lastview-input').getAttribute('aria-label')")
        assert named == label != "Message the session"
    finally:
        browser.send("Fetch.disable")


@pytest.mark.parametrize("path, address, status", [
    ("s/" + NAME, "/api/", 401), ("s/" + NAME, "/api/", 403), ("chat", "/api/chat/thread", 500)])
def test_a_refused_read_deletes_the_copy(who, served, browser, long_thread, monkeypatch, path, address, status):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    seen(served, browser, path)
    load_held(browser, served, path, API)
    try:
        assert browser.evaluate(f"!!document.querySelector('{COPY}')")
        browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
        paused = [e["params"] for e in browser.events if e.get("method") == "Fetch.requestPaused"]
        paused = [p for p in paused if address in p["request"]["url"]]
        browser.send("Fetch.fulfillRequest", {"requestId": paused[-1]["requestId"], "responseCode": status, "body": ""})
        until(browser, f"!document.querySelector('{COPY}') && !localStorage.getItem('{KEY}')", 10)
        browser.evaluate("dispatchEvent(new Event('pagehide')); ''")
        assert stored(browser) is None, "nothing is kept after that"
    finally:
        browser.send("Fetch.disable")


FILE = "{ kind: 'file', name: 'u/a.txt', fileName: 'a.txt', size: 1 }"
FILES = "attach.getUploads().length"


def rows_read(browser, **change):
    """The sessions list read again, the open session's row changed by `change` (None: the field is absent)."""
    browser.evaluate(f"""(() => {{ const s = {{ ...state.byName.get(state.selected), ...{json.dumps(change)} }};
      for (const k of Object.keys(s)) if (s[k] === null) delete s[k];
      sessionsRead([s], null); return ''; }})()""")


def test_a_renamed_session_keeps_its_text_and_files(who, served, browser):
    open_session(browser, served)
    rows_read(browser, agentId="id-kept")
    type_in(browser, "still mine")
    browser.evaluate(f"attach.restore([{FILE}]); ''")
    rows_read(browser, name="renamed")
    browser.evaluate("selectSession('renamed', { force: true }); ''")   # the page follows the new name
    assert browser.evaluate("getText()") == "still mine" and browser.evaluate(FILES) == 1
    assert browser.evaluate("localStorage.getItem('salaweb.sessionDraft.renamed')") == "still mine"
    assert browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{NAME}')") is None


@pytest.mark.parametrize("pid, stays", [(4242, True), (4343, False)], ids=["clear", "another-process"])
def test_a_session_with_no_permanent_id_keeps_its_text_over_a_clear(who, served, browser, pid, stays):
    open_session(browser, served)
    rows_read(browser, agentId=None, pid=4242)
    type_in(browser, "over a clear")
    browser.evaluate(f"attach.restore([{FILE}]); ''")
    rows_read(browser, sessionId="conversation-new", pid=pid)
    assert browser.evaluate("getText()") == ("over a clear" if stays else "")
    assert browser.evaluate(FILES) == (1 if stays else 0)


def test_the_files_leave_the_box_when_its_name_becomes_another_sessions(who, served, browser):
    open_session(browser, served)
    browser.evaluate(f"attach.restore([{FILE}]); ''")
    rows_read(browser, agentId="id-new", sessionId="conversation-new", pid=4343)
    assert browser.evaluate(FILES) == 0


def test_a_cleared_draft_is_not_written_back_until_it_is_typed_in_again(who, served, browser):
    open_session(browser, served)
    type_in(browser, "gone with the sign-in")
    browser.evaluate("window.SalaDrafts.clear(); dispatchEvent(new Event('pagehide')); ''")   # a refusal or another tab
    assert browser.evaluate(f"localStorage.getItem('salaweb.sessionDraft.{NAME}')") is None
    browser.send("Input.insertText", {"text": "!"})
    until(browser, f"localStorage.getItem('salaweb.sessionDraft.{NAME}') === 'gone with the sign-in!'")
