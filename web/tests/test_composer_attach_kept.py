"""What is attached is not lost with the page: a phone closes the page while the camera is open and restores it (a
back_forward load), a reload, a failed upload. All data here is made up; headless Chromium at a phone's
width (conftest.py).

The app around the page reads `#file-input` inside `.compose-row`, `window.SalaHost.nowName` and `#send-status`."""

from __future__ import annotations

import json
import time

import pytest

from conftest import CHAT_READY, NAME
from helpers_i18n_browser import choose
from helpers_question_card_ui import choice
from send_stub import spy_send
from test_i18n import KO
from test_remote_dialog_card_ui import HOST, stub


def ko(key: str, **values: object) -> str:
    text = KO[key]
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text

CHIPS = """[...document.querySelectorAll('#chips .chip')].map((c) => ({
  failed: c.classList.contains('failed'), text: c.textContent, retry: !!c.querySelector('.fc-retry') }))"""
NAMES = "attach.getUploads().map((u) => u.name)"
STATUS = "document.querySelector('#send-status').textContent"
ADD = """attach.add([new File([new Uint8Array(32)], 'photo.png', { type: 'image/png' }),
                     new File(['made up'], 'notes.txt', { type: 'text/plain' })]); ''"""
UP = "attach.getUploads().length === %d && attach.getUploads().every((u) => u.name)"


def until(browser, js: str, secs: float = 20) -> None:
    end = time.time() + secs
    while time.time() < end:
        try:
            if browser.evaluate(js):
                return
        except RuntimeError:   # a navigation replaced the page under the call
            pass
        time.sleep(0.1)
    raise AssertionError(f"not reached: {js}; chips: {browser.evaluate(CHIPS)}")


def open_session(served, browser) -> None:
    browser.open(f"{served['url']}/s/{NAME}")
    browser.wait_ready(CHAT_READY)


# Chromium keeps at most six documents in the back/forward cache: after this many more, the page left first is gone
BEYOND_CACHE = 7


def leave_and_come_back(served, browser, cached: bool = False) -> None:
    """The page is left, then restored from history. `cached`: from the back/forward cache (`pageshow` with
    persisted); else the page is gone and a new document is made (a back_forward load)."""
    browser.evaluate("window.__stale = true; ''")
    away = 1 if cached else BEYOND_CACHE
    for n in range(away):
        browser.send("Page.navigate", {"url": f"{served['url']}/api/config?n={n}"})
        until_url(browser, f"/api/config?n={n}")
    browser.evaluate(f"history.go({-away}); ''")
    until_url(browser, f"/s/{NAME}")
    if cached:
        assert browser.evaluate("window.__stale") is True
        return
    browser.wait_ready(CHAT_READY)
    assert browser.evaluate("performance.getEntriesByType('navigation')[0].type") == "back_forward"


def until_url(browser, path: str) -> None:
    end = time.time() + 30
    while time.time() < end:
        try:
            here = "location.pathname + location.search"
            if browser.evaluate(f"{here} === {json.dumps(path)} && document.readyState === 'complete'"):
                return
        except RuntimeError:
            pass
        time.sleep(0.1)
    raise AssertionError(f"never at {path}")


def test_a_restored_load_has_the_draft_and_every_chip_and_send_takes_them_once(served, browser):
    open_session(served, browser)
    browser.evaluate("setText('about this photo'); " + ADD)
    until(browser, UP % 2)
    names = browser.evaluate(NAMES)
    leave_and_come_back(served, browser)
    until(browser, UP % 2)
    assert browser.evaluate(NAMES) == names and browser.evaluate("getText()") == "about this photo"
    assert browser.evaluate("state.selected") == NAME and not any(c["failed"] for c in browser.evaluate(CHIPS))
    browser.evaluate(spy_send())
    browser.evaluate("send(); ''")
    until(browser, "__sent.length === 1")
    assert browser.evaluate("__sent[0].uploads") == names
    browser.reload(CHAT_READY)
    assert browser.evaluate(CHIPS) == []
    assert browser.evaluate("localStorage.getItem('salaweb.draft.files:' + state.selected)") is None


def test_a_page_restored_from_the_cache_keeps_the_draft_and_the_chips(served, browser):
    open_session(served, browser)
    browser.evaluate("setText('kept in the cache'); " + ADD)
    until(browser, UP % 2)
    leave_and_come_back(served, browser, cached=True)
    until(browser, UP % 2)
    assert browser.evaluate("getText()") == "kept in the cache"
    assert not any(c["failed"] for c in browser.evaluate(CHIPS))


def test_chips_stay_with_their_session_and_a_far_one_keeps_its_host(served, browser):
    open_session(served, browser)
    browser.evaluate(ADD)
    until(browser, UP % 2)
    browser.evaluate("selectSession('another-made-up'); ''")
    assert browser.evaluate(CHIPS) == []
    browser.evaluate(f"selectSession({json.dumps(NAME)}); ''")
    until(browser, UP % 2)
    got = browser.evaluate("""(() => {
      localStorage.setItem('salaweb.draft.files:far@vm-made-up',
        JSON.stringify([{ key: 'k1', at: Date.now(), kind: 'image', name: 'a.png', fileName: 'a.png',
          host: 'vm-made-up' }]));
      window.fetch = () => Promise.resolve(new Response('', { status: 200 }));
      attach.show('far@vm-made-up');
      return attach.getUploads().map((u) => [u.host, u.session, u.url]); })()""")
    assert got == [["vm-made-up", "far", "api/upload-image/a.png?host=vm-made-up"]]


def test_a_kept_upload_the_server_lost_and_one_cut_short_come_back_failed(served, browser):
    open_session(served, browser)
    browser.evaluate("attach.add([new File(['gone'], 'gone.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    (served["settings"].uploads_dir / browser.evaluate(NAMES)[0]).unlink()
    # a second one that never finishes going up
    browser.evaluate("""XMLHttpRequest.prototype.send = () => {};
      attach.add([new File(['half'], 'half.txt', { type: 'text/plain' })]); ''""")
    browser.reload(CHAT_READY)
    until(browser, "document.querySelectorAll('#chips .chip.failed').length === 2")
    gone, half = browser.evaluate(CHIPS)
    assert "gone.txt" in gone["text"] and "no longer has this upload" in gone["text"]
    assert "half.txt" in half["text"] and not half["retry"]
    assert "upload was interrupted, attach it again" in half["text"]


def test_a_failed_picture_stays_says_why_stops_the_send_and_can_go_again(served, browser):
    open_session(served, browser)
    browser.evaluate(spy_send())
    browser.evaluate("""window.__real = window.fetch;
      window.fetch = (u, o) => (String(u).startsWith('api/upload')
        ? Promise.resolve(new Response('{}', { status: 507 })) : __real(u, o));
      setText('look'); attach.add([new File([new Uint8Array(32)], 'photo.png', { type: 'image/png' })]); ''""")
    until(browser, "!!document.querySelector('#chips .chip.failed')")
    (chip,) = browser.evaluate(CHIPS)
    assert "photo.png" in chip["text"] and "out of disk space" in chip["text"] and chip["retry"], chip
    browser.evaluate("send(); ''")
    assert browser.evaluate("__sent.length") == 0 and browser.evaluate("getText()") == "look"
    assert browser.evaluate(STATUS) == "Not sent: an attachment failed. Try it again or remove it."
    browser.evaluate("window.fetch = __real; document.querySelector('#chips .fc-retry').click(); ''")
    until(browser, UP % 1)
    assert not browser.evaluate(CHIPS)[0]["failed"]
    # one still going up: the send says so
    browser.evaluate("""XMLHttpRequest.prototype.send = () => {};
      attach.add([new File(['x'], 'slow.txt', { type: 'text/plain' })]); send(); ''""")
    assert browser.evaluate(STATUS) == "Not sent yet: an attachment is still uploading."
    assert browser.evaluate("getText()") == "look"
    # too large: nothing to try again; in Korean the reason and the held send are Korean
    choose(browser, "ko")
    browser.evaluate("""attach.clear(); attach.limits.perFile = 4;
      attach.add([new File(['too big'], 'big.txt', { type: 'text/plain' })]); send(); ''""")
    (chip,) = browser.evaluate(CHIPS)
    assert chip["failed"] and ko("app.up.tooLarge", size="7 B", max="4 B") in chip["text"] and not chip["retry"], chip
    assert browser.evaluate(STATUS) == ko("app.up.failedHold")


def test_no_reload_of_its_own_with_a_chooser_open_or_a_chip(served, browser):
    open_session(served, browser)
    browser.evaluate("Object.defineProperty(document, 'hidden', { get: () => true }); ''")
    safe = "safeToAutoReload()"
    assert browser.evaluate(safe)
    browser.evaluate("document.querySelector('#file-input').click(); ''")
    assert not browser.evaluate(safe)
    assert browser.evaluate("(() => { try { keptForSignIn(); return false; } catch (e) { return true; } })()")
    browser.evaluate("document.querySelector('#file-input').dispatchEvent(new Event('cancel')); ''")
    assert browser.evaluate(safe)
    # a chooser that never answers holds it for a limited time
    browser.evaluate("""document.querySelector('#file-input').click();
      window.__now = Date.now; Date.now = () => __now() + 16 * 60 * 1000; ''""")
    assert browser.evaluate(safe)
    browser.evaluate("Date.now = __now; document.querySelector('#file-input').dispatchEvent(new Event('change')); ''")
    browser.evaluate("attach.add([new File(['x'], 'n.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    assert not browser.evaluate(safe)
    browser.evaluate("selectSession('another-made-up'); ''")
    assert not browser.evaluate(safe)   # another session's chip too
    # asked for, it goes
    browser.evaluate("window.__stale = true; reloadPage('menu'); ''")
    until(browser, "!window.__stale")


HAND_OVER = """(() => {
  const seen = new MutationObserver(() => {
    const fi = document.querySelector('.compose-row #file-input');
    if (!fi) return;
    seen.disconnect();
    queueMicrotask(function give() {
      if (typeof attach === 'undefined') return setTimeout(give, 0);
      window.__selectedThen = state.selected;
      const dt = new DataTransfer(); dt.items.add(new File([new Uint8Array(32)], 'camera.jpg', { type: 'image/png' }));
      fi.files = dt.files; fi.dispatchEvent(new Event('change', { bubbles: true }));
    });
  });
  seen.observe(document, { childList: true, subtree: true });
})();"""


def test_a_picture_handed_to_the_restored_page_before_its_session_is_drawn_is_taken(served, browser):
    open_session(served, browser)
    browser.evaluate("document.querySelector('#file-input').click(); ''")   # the camera: the page is gone under it
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HAND_OVER})
    leave_and_come_back(served, browser)
    until(browser, UP % 1)
    assert browser.evaluate("window.__selectedThen") is None and browser.evaluate("state.selected") == NAME


def test_a_handed_picture_goes_to_the_session_the_camera_was_opened_in(served, browser):
    open_session(served, browser)
    browser.evaluate("""sessionStorage.setItem('salaweb.draftpick',
      JSON.stringify({ session: 'another-made-up', at: Date.now() })); ''""")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HAND_OVER})
    browser.reload(CHAT_READY)
    until(browser, "!!localStorage.getItem('salaweb.draft.files:another-made-up')")
    assert browser.evaluate(CHIPS) == []
    until(browser, "(localStorage.getItem('salaweb.draft.files:another-made-up') || '')"
          ".includes('\"uploading\":false')")


def test_what_the_app_reads_is_there(served, browser):
    # the app around the page reads these three: keep them
    open_session(served, browser)
    assert browser.evaluate("!!document.querySelector('.compose-row > #file-input')")
    assert browser.evaluate("!!document.querySelector('#send-status')")
    assert browser.evaluate("window.SalaHost.nowName") == NAME


LOST = """(() => { const n = document.querySelector('#pick-lost');
  return n && !n.hidden ? n.querySelector('.pick-words span').textContent : ''; })()"""
WORDS = "The page was closed while you were choosing a file, so nothing was attached. Please attach it again."
CHOOSE = "document.querySelector('#file-input').click(); ''"
WAITED = 6.0   # past the few seconds a restored page waits for the app's file


def test_a_page_closed_under_the_chooser_says_nothing_was_attached_and_keeps_the_draft(served, browser):
    open_session(served, browser)
    browser.evaluate("""setText('with the photo');
      attach.add([new File(['x'], 'earlier.txt', { type: 'text/plain' })]); ''""")
    until(browser, UP % 1)
    assert browser.evaluate(LOST) == ""
    browser.evaluate(CHOOSE)
    browser.reload(CHAT_READY)   # the tab is gone under the camera: no change, no cancel
    until(browser, f"{LOST} !== ''")
    assert browser.evaluate(LOST) == WORDS
    assert browser.evaluate("getText()") == "with the photo" and "earlier.txt" in browser.evaluate(CHIPS)[0]["text"]
    browser.reload(CHAT_READY)
    assert browser.evaluate(LOST) == WORDS   # kept until something is done about it
    choose(browser, "ko")
    assert browser.evaluate(LOST) == ko("app.up.pickLost")
    # another session does not wear them
    browser.evaluate("selectSession('another-made-up'); ''")
    assert browser.evaluate(LOST) == ""
    browser.evaluate(f"selectSession({json.dumps(NAME)}); ''")
    # a send is held: the text stays, and two choices
    browser.evaluate(spy_send())
    assert browser.evaluate(HELD) == []
    browser.evaluate("document.querySelector('#send').click(); ''")
    assert browser.evaluate("__sent.length") == 0 and browser.evaluate("getText()") == "with the photo"
    assert browser.evaluate(HELD) == [ko("app.up.pickAgain"), ko("app.up.pickAnyway")]
    browser.evaluate("send(); ''")   # Enter's way, again: still held
    assert browser.evaluate("__sent.length") == 0
    browser.evaluate("document.querySelector('#pick-send').click(); ''")
    until(browser, "__sent.length === 1")
    assert browser.evaluate(LOST) == "" and browser.evaluate("__sent[0].text") == "with the photo"


def test_the_words_go_when_closed_or_when_something_is_attached(served, browser):
    open_session(served, browser)
    for act in ("document.querySelector('#pick-lost-close').click()",
                "attach.add([new File(['x'], 'now.txt', { type: 'text/plain' })])"):
        browser.evaluate(CHOOSE)
        browser.reload(CHAT_READY)
        # nothing typed or attached: the open note alone holds the page's own reload
        browser.evaluate("Object.defineProperty(document, 'hidden', { get: () => true }); ''")
        assert not browser.evaluate("safeToAutoReload()")
        until(browser, f"{LOST} !== ''")
        browser.evaluate(act + "; ''")
        assert browser.evaluate(LOST) == ""
    browser.reload(CHAT_READY)
    time.sleep(WAITED)
    assert browser.evaluate(LOST) == ""


LATE_FILE = """addEventListener('load', () => setTimeout(() => {
  const fi = document.querySelector('#file-input'), dt = new DataTransfer();
  dt.items.add(new File([new Uint8Array(32)], 'camera.png', { type: 'image/png' }));
  fi.files = dt.files; fi.dispatchEvent(new Event('change', { bubbles: true }));
}, 1000));"""


def test_a_file_that_comes_a_second_after_the_load_leaves_no_words(served, browser):
    open_session(served, browser)
    browser.evaluate(CHOOSE)
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": LATE_FILE})
    browser.reload(CHAT_READY)
    until(browser, UP % 1)
    time.sleep(WAITED)
    assert browser.evaluate(LOST) == ""


def test_a_chooser_that_was_cancelled_or_left_leaves_no_words(served, browser):
    open_session(served, browser)
    # cancelled
    browser.evaluate(CHOOSE + "; document.querySelector('#file-input').dispatchEvent(new Event('cancel'))")
    browser.reload(CHAT_READY)
    time.sleep(WAITED)
    assert browser.evaluate(LOST) == ""
    # the page back in front with nothing chosen
    browser.evaluate(CHOOSE + "; document.dispatchEvent(new Event('visibilitychange'))")
    until(browser, "!attach.choosing()")
    browser.reload(CHAT_READY)
    time.sleep(WAITED)
    assert browser.evaluate(LOST) == ""


def test_a_discarded_tab_of_another_machines_session_comes_back_with_its_draft_and_chip(served, browser):
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(choice(3))})
    browser.send("Page.addScriptToEvaluateOnNewDocument",
                 {"source": "Object.defineProperty(document, 'wasDiscarded', { get: () => true });"})
    far = f"{NAME}@{HOST}"
    browser.open(f"{served['url']}/s/{NAME}%40{HOST}")
    browser.wait_ready(f"state.selected === {json.dumps(far)}")
    kept = json.dumps([{"kind": "file", "name": "abc/far.txt", "fileName": "far.txt", "size": 1, "host": HOST}])
    browser.evaluate(f"setText('for the far one'); attach.restore({kept}); ''")
    browser.evaluate(CHOOSE)
    browser.reload(f"state.selected === {json.dumps(far)}")
    until(browser, f"{LOST} !== ''")
    assert browser.evaluate("getText()") == "for the far one"
    assert browser.evaluate("attach.getUploads().map((u) => [u.fileName, u.host, u.error])") == [["far.txt", HOST, ""]]


HELD = """(() => { const n = document.querySelector('#pick-held');
  return n && !n.hidden ? [...n.querySelectorAll('button')].map((b) => b.textContent) : []; })()"""
PICK = "sessionStorage.getItem('salaweb.draftpick')"
ROWS = f"JSON.parse(localStorage.getItem('salaweb.draft.files:{NAME}') || '[]')"
HANDED = """(() => { const fi = document.querySelector('#file-input'), dt = new DataTransfer();
  dt.items.add(new File([new Uint8Array(32)], 'handed.png', { type: 'image/png' }));
  fi.files = dt.files; fi.dispatchEvent(new Event('change', { bubbles: true })); })()"""
OTHER = "another-made-up"


def test_a_file_that_comes_after_the_words_takes_them_and_the_held_send_away(served, browser):
    open_session(served, browser)
    browser.evaluate(CHOOSE)
    browser.reload(CHAT_READY)
    until(browser, f"{LOST} !== ''")
    browser.evaluate(spy_send())
    browser.evaluate("setText('see this'); send(); ''")
    assert browser.evaluate("__sent.length") == 0 and len(browser.evaluate(HELD)) == 2
    browser.evaluate("window.__now = Date.now; Date.now = () => __now() + 30000; " + HANDED)   # the app's file, late
    until(browser, UP % 1)
    assert browser.evaluate(LOST) == "" and browser.evaluate(HELD) == []
    assert browser.evaluate("__sent.length") == 0   # not sent by itself
    browser.evaluate("send(); ''")
    until(browser, "__sent.length === 1")
    assert len(browser.evaluate("__sent[0].uploads")) == 1


def test_the_note_is_the_tabs_in_a_browser_and_outlives_that_storage_in_the_app(served, browser):
    open_session(served, browser)
    browser.evaluate(CHOOSE)
    browser.evaluate("sessionStorage.clear(); ''")   # as another tab has it
    browser.reload(CHAT_READY)
    time.sleep(WAITED)
    assert browser.evaluate(LOST) == ""
    ua = browser.evaluate("navigator.userAgent") + " salaapp/9.9"
    browser.send("Emulation.setUserAgentOverride", {"userAgent": ua})
    browser.reload(CHAT_READY)
    browser.evaluate(CHOOSE)
    browser.evaluate("sessionStorage.clear(); ''")   # as a web view whose process ended
    browser.reload(CHAT_READY)
    until(browser, f"{LOST} !== ''")


def test_a_file_handed_over_once_a_session_is_drawn_lands_where_the_reader_is(served, browser):
    open_session(served, browser)
    # written in both stores, so that the test reads the same against an older page
    browser.evaluate("""const n = JSON.stringify({ session: 'noted-made-up', at: Date.now(), open: true });
      sessionStorage.setItem('salaweb.draftpick', n); localStorage.setItem('salaweb.draftpick', n); ''""")
    browser.evaluate(HANDED)
    until(browser, UP % 1)
    browser.evaluate(f"selectSession('{OTHER}'); ''")
    browser.evaluate(HANDED)
    until(browser, UP % 1)   # in view, in the session the reader went to
    # no session on screen: held, then the next one shown
    browser.evaluate("leaveSession(); " + HANDED)
    assert browser.evaluate("attach.working()")
    browser.evaluate(f"selectSession({json.dumps(NAME)}); ''")
    until(browser, UP % 2)
    assert browser.evaluate("localStorage.getItem('salaweb.draft.files:noted-made-up')") is None


def test_another_tabs_rows_are_left_alone_and_what_it_sent_goes_here_too(served, browser):
    open_session(served, browser)
    browser.evaluate("attach.add([new File(['1'], 'mine.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    key = f"salaweb.draft.files:{NAME}"
    # the other tab adds a chip (no storage event reaches this page yet), and this one writes
    browser.evaluate(f"""localStorage.setItem('{key}', JSON.stringify({ROWS}.concat(
      [{{ key: 'theirs', at: Date.now(), kind: 'file', name: null, fileName: 'theirs.txt',
         error: 'made up' }}]))); ''""")
    browser.evaluate("attach.add([new File(['2'], 'second.txt', { type: 'text/plain' })]); ''")
    until(browser, f"{ROWS}.filter((r) => r.name).length === 2")
    assert browser.evaluate(f"{ROWS}.map((r) => r.fileName)") == ["mine.txt", "theirs.txt", "second.txt"]
    browser.evaluate(f"window.dispatchEvent(new StorageEvent('storage', {{ key: '{key}' }})); ''")
    assert len(browser.evaluate(CHIPS)) == 3
    # the other tab sends the first: gone here, and a send from here does not carry it
    only = f"JSON.stringify({ROWS}.filter((r) => r.fileName === 'second.txt'))"
    browser.evaluate(f"""localStorage.setItem('{key}', {only});
      window.dispatchEvent(new StorageEvent('storage', {{ key: '{key}' }})); ''""")
    assert [c["text"].split(".")[0] for c in browser.evaluate(CHIPS)] == ["second"]
    # and without the event: the send reads the store first
    browser.evaluate("attach.add([new File(['3'], 'third.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 2)
    browser.evaluate(spy_send())
    only = f"JSON.stringify({ROWS}.filter((r) => r.fileName === 'third.txt'))"
    browser.evaluate(f"""localStorage.setItem('{key}', {only});
      setText('one'); send(); ''""")
    until(browser, "__sent.length === 1")
    assert [u.rsplit("/", 1)[1] for u in browser.evaluate("__sent[0].uploads")] == ["third.txt"]


def test_a_failed_chip_stays_failed_across_another_tabs_write_until_that_tab_finishes_it(served, browser):
    open_session(served, browser)
    browser.evaluate("""XMLHttpRequest.prototype.send = () => {};
      attach.add(['half.txt', 'other.txt'].map((n) => new File(['x'], n, { type: 'text/plain' }))); ''""")
    browser.reload(CHAT_READY)
    until(browser, "document.querySelectorAll('#chips .chip.failed').length === 2")
    key = f"salaweb.draft.files:{NAME}"
    wrote = f"window.dispatchEvent(new StorageEvent('storage', {{ key: '{key}' }})); ''"
    state = "attach.getUploads().map((u) => [u.uploading, !!u.error])"
    # the rows still say uploading: another tab's write changes nothing here
    assert browser.evaluate(f"{ROWS}.map((r) => r.uploading)") == [True, True]
    browser.evaluate(wrote)
    assert browser.evaluate(state) == [[False, True], [False, True]]
    # a tab that really was uploading them ends: one finished, one refused
    browser.evaluate(f"""const rows = {ROWS};
      Object.assign(rows[0], {{ name: 'ab/half.txt', uploading: false }});
      Object.assign(rows[1], {{ error: 'made up', uploading: false }});
      localStorage.setItem('{key}', JSON.stringify(rows)); {wrote}""")
    assert browser.evaluate(state) == [[False, False], [False, True]]
    done, refused = browser.evaluate(CHIPS)
    assert not done["failed"] and "interrupted" not in done["text"], done
    assert refused["failed"] and "made up" in refused["text"], refused
    # the server's "no" stands where the store refused it and the row still reads as good
    key = "salaweb.draft.files:lost-made-up"
    browser.evaluate(f"""localStorage.setItem('{key}', JSON.stringify(
        [{{ key: 'k1', at: Date.now(), kind: 'file', name: 'ab/lost.txt', fileName: 'lost.txt' }}]));
      Storage.prototype.setItem = () => {{ throw new DOMException('full', 'QuotaExceededError'); }};
      window.fetch = () => Promise.resolve(new Response('{{}}', {{ status: 404 }}));
      attach.show('lost-made-up'); ''""")
    until(browser, "!!document.querySelector('#chips .chip.failed')")
    browser.evaluate(f"window.dispatchEvent(new StorageEvent('storage', {{ key: '{key}' }})); ''")
    assert browser.evaluate(state) == [[False, True]]


def test_a_store_that_refuses_says_so_and_brings_nothing_removed_back(served, browser):
    open_session(served, browser)
    browser.evaluate("""attach.add([new File(['1'], 'one.txt', { type: 'text/plain' }),
      new File(['2'], 'two.txt', { type: 'text/plain' })]); ''""")
    until(browser, UP % 2)
    browser.evaluate("""const real = Storage.prototype.setItem;
      Storage.prototype.setItem = function (k, v) {
        if (String(k).startsWith('salaweb.draft.files:')) throw new DOMException('full', 'QuotaExceededError');
        return real.call(this, k, v); };
      document.querySelector('#chips .chip button[aria-label="Remove one.txt"]').click(); ''""")
    assert "will not survive a reload" in browser.evaluate(STATUS)
    browser.reload(CHAT_READY)
    assert not any("one.txt" in c["text"] for c in browser.evaluate(CHIPS))


def test_a_rename_takes_the_note_along(served, browser):
    open_session(served, browser)
    browser.evaluate(CHOOSE)
    browser.evaluate(f"carryDraft(state.selected, '{OTHER}'); ''")
    assert json.loads(browser.evaluate(PICK))["session"] == OTHER


def test_the_sign_in_reload_waits_for_an_upload_and_a_held_file(served, browser):
    open_session(served, browser)
    kept = "(() => { try { keptForSignIn(); return true; } catch (e) { return false; } })()"
    assert browser.evaluate(kept)
    browser.evaluate("""XMLHttpRequest.prototype.send = () => {};
      attach.add([new File(['x'], 'slow.txt', { type: 'text/plain' })]); ''""")
    assert not browser.evaluate(kept)
    browser.evaluate("attach.clear(); leaveSession(); " + HANDED)
    assert not browser.evaluate(kept)


def test_old_rows_are_dropped_and_signing_out_drops_all(served, browser):
    open_session(served, browser)
    browser.evaluate("""localStorage.setItem('salaweb.draft.files:old-made-up', JSON.stringify(
      [{ key: 'o', at: Date.now() - 8 * 86400000, kind: 'file', name: 'ab/o.txt', fileName: 'o.txt' }])); ''""")
    browser.reload(CHAT_READY)
    assert browser.evaluate("localStorage.getItem('salaweb.draft.files:old-made-up')") is None
    browser.evaluate("attach.add([new File(['1'], 'one.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    browser.evaluate("""addEventListener('click', (e) => e.preventDefault(), true);
      document.querySelector('.v3-acc-link').click(); ''""")
    assert browser.evaluate(CHIPS) == []
    assert browser.evaluate("Object.keys(localStorage).filter((k) => k.startsWith('salaweb.draft.files:'))") == []


@pytest.mark.parametrize("listed", [False, True])
def test_a_rename_a_waiting_list_answers_takes_the_words_and_chips_along(served, browser, listed):
    open_session(served, browser)
    new = "renamed-made-up"
    browser.evaluate("setText('kept words'); attach.add([new File(['1'], 'one.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    names = browser.evaluate(NAMES)
    if listed:
        browser.evaluate(f"state.byName.set('{new}', {{ ...state.current, name: '{new}' }}); ''")
    browser.evaluate(f"""const real = window.fetch;
      window.fetch = (u, o) => (String(u).startsWith('api/outbox/')
        ? Promise.resolve(new Response(JSON.stringify({{ renamedTo: '{new}', messages: [] }}))) : real(u, o));
      SalaWaiting.unsent(state.selected).then(() => {{ window.__followed = true; }}); ''""")
    until(browser, "window.__followed === true")
    here = f"[state.selected, getText(), {NAMES}]"
    assert browser.evaluate(here) == [new, "kept words", names]
    browser.evaluate(f"selectSession('{OTHER}'); ''")
    assert browser.evaluate(CHIPS) == [] and browser.evaluate("getText()") == ""
    browser.evaluate(f"selectSession('{new}'); ''")
    assert browser.evaluate(here) == [new, "kept words", names]
    open_session(served, browser)   # a page loaded anew (the made-up new name has no thread of its own to wait for)
    browser.evaluate(f"selectSession('{new}'); ''")
    until(browser, UP % 1)
    assert browser.evaluate(here) == [new, "kept words", names]
    assert browser.evaluate(ROWS) == []


def test_a_chip_on_screen_outlives_its_age_and_is_sent(served, browser):
    open_session(served, browser)
    browser.evaluate("attach.add([new File(['1'], 'one.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    names = browser.evaluate(NAMES)
    key = f"salaweb.draft.files:{NAME}"
    wrote = f"window.dispatchEvent(new StorageEvent('storage', {{ key: '{key}' }})); ''"
    # the page stays open for eight days
    browser.evaluate("window.__now = Date.now; Date.now = () => __now() + 8 * 86400000; " + wrote)
    assert browser.evaluate(NAMES) == names
    # a page opened anew then clears the old row
    browser.evaluate(f"localStorage.removeItem('{key}'); {wrote}")
    assert browser.evaluate(NAMES) == names
    # a session opened anew here does not bring an old row back
    browser.evaluate(f"""localStorage.setItem('salaweb.draft.files:{OTHER}', JSON.stringify(
        [{{ key: 'o', at: __now(), kind: 'file', name: 'ab/o.txt', fileName: 'o.txt' }}]));
      selectSession('{OTHER}'); ''""")
    assert browser.evaluate(CHIPS) == []
    browser.evaluate(f"selectSession({json.dumps(NAME)}); ''")
    browser.evaluate(spy_send())
    browser.evaluate("setText('with it'); send(); ''")
    until(browser, "__sent.length === 1")
    assert browser.evaluate("__sent[0].uploads") == names


def test_a_send_waits_for_the_answer_on_a_kept_file(served, browser):
    open_session(served, browser)
    browser.evaluate("setText('with it'); attach.add([new File(['1'], 'lost.txt', { type: 'text/plain' })]); ''")
    until(browser, UP % 1)
    (served["settings"].uploads_dir / browser.evaluate(NAMES)[0]).unlink()
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """(() => { const real = window.fetch;
      window.fetch = (u, o) => (o && o.method === 'HEAD'
        ? new Promise((done) => { window.__answer = () => done(real(u, o)); }) : real(u, o)); })();"""})
    browser.reload(CHAT_READY)
    browser.evaluate(spy_send())
    browser.evaluate("send(); ''")
    assert browser.evaluate("__sent.length") == 0
    browser.evaluate("__answer(); ''")
    until(browser, "!!document.querySelector('#chips .chip.failed')")
    assert browser.evaluate("__sent.length") == 0 and browser.evaluate("getText()") == "with it"


def test_a_chooser_left_without_a_cancel_event_clears_on_focus_but_not_on_the_way_to_the_camera(served, browser):
    open_session(served, browser)
    browser.evaluate(CHOOSE + "; window.dispatchEvent(new Event('focus')); window.dispatchEvent(new Event('blur'))")
    time.sleep(4.5)
    assert browser.evaluate(PICK) is not None and browser.evaluate("attach.choosing()")
    browser.evaluate("window.dispatchEvent(new Event('focus')); ''")
    until(browser, "!attach.choosing()")
    assert browser.evaluate(PICK) is None
