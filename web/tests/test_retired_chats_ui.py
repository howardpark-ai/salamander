"""A retired session's page at /s/<value> draws its conversation, read only (app.js showRetired):
test_retired_chats.py holds the routes.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs
it. All names are invented."""

from __future__ import annotations

import json
import uuid

import pytest

from conftest import transcript_line
from helpers_board_items_ui import wait_for
from sala_web import retired as RT
from test_session_ref_ui import open_at, no_overlap

GONE = str(uuid.uuid4())
NEW = str(uuid.uuid4())
OLD = str(uuid.uuid4())

NO_ACTIONS = """(() => ({ composer: [...document.querySelectorAll(
  '#composer textarea, #composer button, #composer [contenteditable], .tabs')]
  .filter((n) => n.id !== 'jump' && n.getClientRects().length).map((n) => n.id || n.className) }))()"""


def archive(served, texts: dict[str, list[str]]) -> None:
    folder = served["settings"].sala_state_dir / RT.FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    talks = [{"id": c, "at": f"2026-0{2 - i}-01T00:00:00Z"} for i, c in enumerate((NEW, OLD))]
    (folder / "index.json").write_text(
        json.dumps(
            [
                {
                    "id": GONE,
                    "name": "demo-gone",
                    "aliases": [],
                    "project": "projects/demo-a",
                    "retired_at": "2026-03-01T12:00:00Z",
                    "transcripts": talks,
                }
            ]
        )
    )
    for cid, lines in texts.items():
        (folder / f"{cid}.jsonl").write_text(
            "".join(
                transcript_line("user" if i % 2 == 0 else "assistant", [{"type": "text", "text": t}], f"m-{i}")
                for i, t in enumerate(lines)
            )
        )


def text(browser) -> str:
    return browser.evaluate("document.querySelector('#chat').textContent")


def test_the_conversation_is_drawn_with_nothing_to_act_with(served, browser):
    archive(served, {NEW: ["the newest question", "the newest answer"], OLD: ["an earlier question"]})
    open_at(browser, served, 390, "demo-gone", "document.querySelectorAll('#chat > .msg').length === 2")
    assert (
        "was retired" in text(browser)
        and "the newest answer" in text(browser)
        and "an earlier question" not in text(browser)
    )
    assert browser.evaluate(NO_ACTIONS)["composer"] == []
    no_overlap(browser, "retired with a chat")
    browser.evaluate("document.querySelector('#chat .ref-conv').click()")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('an earlier question')", 10.0)
    assert browser.evaluate("document.querySelectorAll('#chat > .msg').length") == 1
    assert browser.evaluate("document.querySelectorAll('#chat .ref-conv').length") == 1  # the way back


def test_older_messages_load_above_the_shown_ones(served, browser):
    archive(served, {NEW: [f"line number {i}" for i in range(450)]})
    open_at(browser, served, 390, "demo-gone", "document.querySelectorAll('#chat > .msg').length >= 200")
    assert wait_for(browser, "(pane().scrollTop = 0, document.querySelectorAll('#chat > .msg').length === 450)", 20.0)
    assert browser.evaluate("document.querySelector('#chat').firstElementChild.classList.contains('ref-page')") is True


def test_a_chat_that_is_not_kept_says_so(served, browser):
    archive(served, {})
    open_at(browser, served, 390, "demo-gone", "!!document.querySelector('#chat .ref-nochat')")
    assert browser.evaluate("document.querySelector('#chat .ref-nochat').textContent") == "This chat is not kept here."
    assert browser.evaluate("document.querySelectorAll('#chat > .msg').length") == 0
    assert browser.evaluate(NO_ACTIONS)["composer"] == []


# the VMs' answers are stubbed in the page: the route itself is test_retired_chats.py's
FAR = """(() => { const real = window.fetch; document.documentElement.dataset.peers = "1";
  window.fetch = (u, o) => String(u).includes("api/peers/retired/") ? Promise.resolve(
    new Response(JSON.stringify(%s), { status: 200 })) : real(u, o);
  retiredDraw++; refAsked.delete(state.selected); selectSession(state.selected, { force: true }); return true; })()"""


def far_page(browser, served, ref: str, answer: dict, ready: str) -> None:
    archive(served, {})
    open_at(browser, served, 390, ref, "!!document.querySelector('#chat .ref-page .ref-line')")
    assert browser.evaluate(FAR % json.dumps(answer)) is True
    assert wait_for(browser, ready, 10.0)


def test_a_vm_s_chat_is_drawn_as_plain_text(served, browser):
    far_page(
        browser,
        served,
        "demo-far",
        {
            "found": True,
            "unreached": [],
            "machine": "vm-a",
            "name": "demo-far",
            "project": "",
            "retired_at": None,
            "chats": 1,
            "conv": 0,
            "before": 0,
            "start": True,
            "messages": [
                {"role": "assistant", "ts": "", "blocks": [{"kind": "text", "text": "**not bold** <b>x</b>"}]}
            ],
        },
        "document.querySelectorAll('#chat > .msg').length === 1",
    )
    assert (
        "**not bold** <b>x</b>" in text(browser)
        and browser.evaluate("document.querySelectorAll('#chat .msg b, #chat .msg strong').length") == 0
    )
    assert browser.evaluate(NO_ACTIONS)["composer"] == []


def said(browser, css: str) -> list[str]:
    return browser.evaluate(f"[...document.querySelectorAll('#chat {css}')].map((n) => n.textContent)")


# each request for the far chat takes the next answer of the list (the last one stays). retiredDraw++ first: the page's
# own draw may still be waiting for this machine's copy, and must not go on to take one of these answers
def stub(browser, answers: list[dict], denied: bool = False) -> None:
    attr = "peersDenied" if denied else "peers"
    browser.evaluate(
        """(() => { const real = window.__real || (window.__real = window.fetch), answers = ANSWERS;
      let n = 0; window.__asked = [];
      document.documentElement.dataset.ATTR = "1";
      window.fetch = (u, o) => { if (!String(u).includes("api/peers/retired/")) return real(u, o);
        window.__asked.push(String(u)); const a = answers[Math.min(n++, answers.length - 1)];
        return Promise.resolve(new Response(JSON.stringify(a.body), { status: a.status || 200 })); };
      retiredDraw++; refAsked.delete(state.selected); selectSession(state.selected, { force: true });
      return true; })()""".replace(
            "ANSWERS", json.dumps(answers)
        ).replace("ATTR", attr)
    )


def silent(*names, unsupported=()) -> dict:
    return {"body": {"found": False, "unreached": list(names), "unsupported": list(unsupported)}}


def far_answer(**over) -> dict:
    return {
        "body": {
            "found": True,
            "unreached": [],
            "unsupported": [],
            "machine": "vm-a",
            "name": "demo-far",
            "project": "",
            "retired_at": None,
            "chats": 1,
            "conv": 0,
            "before": 0,
            "start": True,
            "messages": [{"role": "assistant", "ts": "", "blocks": [{"kind": "text", "text": "far words"}]}],
            **over,
        }
    }


def no_chat_here(browser, served, ref: str = "demo-gone") -> None:
    archive(served, {})
    open_at(browser, served, 390, ref, "!!document.querySelector('#chat .ref-page .ref-line')")


def nothing_to_act_with(browser) -> None:
    assert browser.evaluate(NO_ACTIONS)["composer"] == []


def press(browser, css: str) -> None:
    browser.evaluate(f"document.querySelector('#chat {css}').click()")


@pytest.mark.parametrize("ref", ["demo-gone", "demo-far"])
def test_a_silent_machine_is_named_with_a_retry_and_nothing_says_there_is_no_session(served, browser, ref):
    no_chat_here(browser, served, ref)
    stub(browser, [silent("blue-box"), silent("blue-box"), far_answer()])
    assert wait_for(browser, "!!document.querySelector('#chat .ref-retry')", 10.0)
    assert said(browser, ".ref-unreached span") == ["The chat could not be reached on blue-box."]
    assert said(browser, ".ref-nochat") == [] and "There is no such session." not in text(browser)
    press(browser, ".ref-retry")
    assert wait_for(
        browser, "window.__asked.length === 2 && !!document.querySelector('#chat .ref-retry:not([disabled])')", 10.0
    )
    assert len(said(browser, ".ref-trouble")) == 1
    press(browser, ".ref-retry")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('far words')", 10.0)
    assert said(browser, ".ref-trouble") == []
    nothing_to_act_with(browser)


def test_a_machine_that_lists_the_session_but_not_its_chat_is_said_so(served, browser):
    no_chat_here(browser, served, "demo-far")
    stub(browser, [far_answer(chats=0, messages=[])])
    assert wait_for(browser, "!!document.querySelector('#chat .ref-nochat')", 10.0)
    assert said(browser, ".ref-nochat") == ["vm-a has this session, but its chat is not kept there."]
    assert "There is no such session." not in text(browser) and "demo-far" in said(browser, ".ref-retired")[0]
    nothing_to_act_with(browser)


def test_an_older_machine_is_not_called_silent(served, browser):
    no_chat_here(browser, served)
    stub(browser, [silent(unsupported=["vm-a"])])
    assert wait_for(browser, "!!document.querySelector('#chat .ref-unsupported')", 10.0)
    assert (
        said(browser, ".ref-unsupported")
        == ["vm-a did not let this page read retired chats (an older version, or not allowed)."]
        and said(browser, ".ref-trouble") == []
    )
    nothing_to_act_with(browser)


def test_older_messages_and_an_earlier_conversation_of_a_silent_machine_say_so_once(served, browser):
    no_chat_here(browser, served)
    stub(browser, [far_answer(chats=2, start=False, before=100), silent("vm-a")])
    assert wait_for(browser, "!!document.querySelector('#chat .peer-older')", 10.0)
    for _ in range(2):
        press(browser, ".peer-older")
        assert wait_for(
            browser,
            "!!document.querySelector('#chat .ref-trouble') && !document.querySelector('#chat .peer-older').disabled",
            10.0,
        )
    press(browser, ".ref-conv")
    assert wait_for(browser, "window.__asked.length === 4", 10.0)
    assert wait_for(browser, "!!document.querySelector('#chat .ref-trouble')", 10.0)
    assert said(browser, ".ref-trouble span") == ["The chat could not be reached on vm-a."] and said(
        browser, "> .msg .peer-text"
    ) == ["far words"]
    assert said(browser, ".ref-retry") == ["Try again"]
    nothing_to_act_with(browser)


def test_a_silent_machine_beside_one_that_has_the_chat_gets_one_quiet_line(served, browser):
    no_chat_here(browser, served)
    stub(browser, [far_answer(unreached=["blue-box"])])
    assert wait_for(browser, "!!document.querySelector('#chat > .msg')", 10.0)
    assert said(browser, ".ref-quiet") == ["Not reached: blue-box."] and said(browser, ".ref-trouble") == []
    nothing_to_act_with(browser)


@pytest.mark.parametrize("ref", ["demo-gone", "demo-far"])
def test_an_account_that_may_not_ask_is_told_so(served, browser, ref):
    no_chat_here(browser, served, ref)
    stub(browser, [silent()], denied=True)
    assert wait_for(browser, "!!document.querySelector('#chat .ref-denied')", 10.0)
    assert said(browser, ".ref-denied") == [
        "This chat is not on this machine, and your account can't open it on another one."
    ]
    assert "not kept here" not in text(browser) and "There is no such session." not in text(browser)
    nothing_to_act_with(browser)


def test_a_server_that_was_not_heard_is_asked_again_on_a_press(served, browser):
    archive(served, {NEW: ["a question", "an answer"]})
    browser.send("Page.enable")
    browser.send(
        "Page.addScriptToEvaluateOnNewDocument",
        {
            "source": """(() => { const real = window.fetch.bind(window); window.__failed = false;
      window.fetch = (u, o) => String(u).includes("api/resolve/") && !window.__failed
        ? (window.__failed = true, Promise.resolve(new Response("", { status: 500 }))) : real(u, o); })();"""
        },
    )
    open_at(browser, served, 390, "demo-gone", "!!document.querySelector('#chat .ref-retry')")
    assert said(browser, ".ref-trouble span") == ["Could not load the chat."]
    press(browser, ".ref-retry")
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg').length === 2", 10.0)
    nothing_to_act_with(browser)


def test_a_search_hit_opens_the_conversation_it_was_found_in(served, browser):
    archive(served, {NEW: ["the newest question"], OLD: ["a needle said earlier", "and answered"]})
    open_at(browser, served, 390, "demo-gone", "document.querySelectorAll('#chat > .msg').length === 1")
    browser.evaluate(
        "(() => { const at = '#search?q=needle&from=2026-01-01T00:00&front=1&messages=1';"
        " search.show(at); go(at); return true; })()"
    )
    assert wait_for(browser, "!!document.querySelector('#se-hits .se-hit.open a')", 10.0)
    assert browser.evaluate("document.querySelector('#se-hits .se-gone').textContent") == "retired"
    browser.evaluate("document.querySelector('#se-hits .se-hit.open a').click()")
    assert wait_for(
        browser,
        "document.querySelectorAll('#chat > .msg').length === 2"
        " && document.querySelector('#chat').textContent.includes('a needle said earlier')",
        10.0,
    )
    assert browser.evaluate(NO_ACTIONS)["composer"] == []


def test_a_chat_held_by_another_machine_offers_its_older_messages_until_its_start(served, browser):
    no_chat_here(browser, served)
    older = far_answer(
        start=True,
        before=0,
        messages=[{"role": "user", "ts": "", "blocks": [{"kind": "text", "text": "the first words"}]}],
    )
    stub(browser, [far_answer(start=False, before=100), older])
    assert wait_for(browser, "!!document.querySelector('#chat .peer-older')", 10.0)
    press(browser, ".peer-older")
    assert wait_for(browser, "document.querySelector('#chat').textContent.includes('the first words')", 10.0)
    assert said(browser, ".peer-older") == [] and "&machine=vm-a&before=100" in browser.evaluate("window.__asked[1]")
    nothing_to_act_with(browser)


def test_the_retry_is_drawn_as_the_page_s_small_button(served, browser):
    no_chat_here(browser, served)
    stub(browser, [silent("vm-a")])
    assert wait_for(browser, "!!document.querySelector('#chat .ref-retry')", 10.0)
    look = browser.evaluate("""(() => { const c = getComputedStyle(document.querySelector('#chat .ref-retry'));
      return [c.backgroundColor, c.borderTopStyle, c.borderTopWidth,
        c.color === getComputedStyle(document.body).color]; })()""")
    assert look == ["rgba(0, 0, 0, 0)", "solid", "1px", True]


def search_stub(browser, answers: dict) -> None:
    """api/search answered from `answers` by "<host or here>[+archive]"; an archive's answer waits for window.__go()."""
    script = """(() => { const real = window.fetch, answers = ANSWERS; window.__asked = []; let go;
      const held = new Promise((r) => { go = r; }); window.__go = () => go();
      const reply = (b) => new Response(JSON.stringify(b), { status: 200 });
      const meta = document.createElement("meta"); meta.name = "sala-forward"; document.head.append(meta);
      window.fetch = async (u, o) => { const url = String(u);
        if (url.startsWith("api/peers")) return reply({ peers: [{ name: "vm-a", chat: true }] });
        if (!url.includes("api/search")) return real(u, o);
        const q = new URLSearchParams(url.split("?")[1]);
        const key = (q.get("host") || "here") + (q.get("archive") ? "+archive" : "");
        window.__asked.push(key); if (q.get("archive")) await held; return reply(answers[key]); };
      return true; })()"""
    browser.evaluate(script.replace("ANSWERS", json.dumps(answers)))


def search_answer(*hits, **over) -> dict:
    n = len(hits)
    counts = {
        "agents": {"front": n, "back": 0, "sub": 0, "unknown": 0},
        "content": {"messages": n, "tools": 0, "output": 0, "thinking": 0},
    }
    base = {
        "words": ["needle"],
        "from": 0,
        "to": 0,
        "fromText": "a",
        "toText": "b",
        "matches": n,
        "shown": n,
        "cap": 200,
        "capped": False,
    }
    return {
        **base,
        "timedOut": False,
        "deadlineS": 20,
        "elapsedMs": 1,
        "files": {},
        "results": list(hits),
        "counts": counts,
        **over,
    }


def hit(uid: str, words: str, ts: int, **over) -> dict:
    row = {
        "agent": GONE,
        "name": "demo-gone",
        "role": "front",
        "sub": False,
        "kind": "messages",
        "tool": "",
        "session": NEW,
        "uuid": uid,
    }
    return {**row, "ts": ts, "when": "now", "at": "now", "pos": 0, "target": uid, "snippet": [[words, 0]], **over}


def test_search_shows_the_rest_at_once_then_adds_the_retired_chats_and_lists_a_message_once(served, browser):
    archive(served, {})
    open_at(browser, served, 390, "demo-gone", "!!document.querySelector('#chat .ref-page')")
    there = {"host": "vm-a"}
    search_stub(
        browser,
        {
            "here": search_answer(hit("m-1", "held here", 3), archived=True),
            "here+archive": search_answer(hit("m-2", "archived here", 2, retired=True), archive=True),
            "vm-a": search_answer(hit("m-1", "held there", 3, **there), archived=True),
            "vm-a+archive": search_answer(
                hit("m-2", "archived there", 2, retired=True, **there),
                hit("m-3", "only there", 1, retired=True, **there),
                archive=True,
            ),
        },
    )
    browser.evaluate(
        "(() => { const at = '#search?q=needle&hours=6&front=1&messages=1&in=chat';"
        " search.show(at); go(at); return true; })()"
    )
    rows = "[...document.querySelectorAll('#se-hits .se-x')].map((n) => n.textContent)"
    assert wait_for(
        browser, "window.__asked.length === 4 && document.querySelectorAll('#se-hits .se-hit').length === 1", 10.0
    )
    assert browser.evaluate(rows) == ["held here"]
    assert (
        browser.evaluate("document.querySelector('#se-summary .se-note').textContent")
        == "Also searching the chats of retired sessions\u2026"
    )
    browser.evaluate("window.__go()")
    assert wait_for(
        browser,
        "document.querySelectorAll('#se-hits .se-hit').length === 3 && !document.querySelector('#se-summary .se-note')",
        10.0,
    )
    assert browser.evaluate(rows) == ["held here", "archived here", "only there"]
    assert (
        browser.evaluate("document.querySelector('#se-front').parentElement.querySelector('small').textContent")
        == "(3)"
    )
