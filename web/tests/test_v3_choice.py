"""The /v3 page's choice card (static/v3-choice.js, v3-choice.css), the part that needs no browser (test_v3_choice_ui.py holds the rest). Names are invented.

Held:
  - the page at /v3 loads the script after dialogcard.js and the rail's and before app.js, and the sheet after the rail's; the page at `/` loads
    neither; both files are served;
  - every rule of the sheet sits under html[data-ui="v3"], the media queries' too; every rule of the card's own sheet still names #chat first, so the
    card at the end of the thread (the page at `/`) is styled as it was, and names #v3-choice beside it;
  - dialogcard.js draws the card in a box a page gives it (`mount`) and at the end of #chat when none was given, and does not scroll the thread to a
    card it put elsewhere; the card's polling and its answer are the file's own (the script makes no request and no timer of its own);
  - `node --check` passes; the script has no fetch, no timer and no copy of the card's markup;
  - the words the script names are in both tables, the Korean escaped.

What a wrong answer costs: a card that stays at the foot of the thread where a long thread hides it, a second poll beside the card's own, a change in
the page the owner uses every day."""

from __future__ import annotations

import re
import subprocess

import pytest

from sala_web import app as A
from test_i18n import EN, KO
from helpers_v3_shell import NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

JS = A.STATIC / "v3-choice.js"
CSS = A.STATIC / "v3-choice.css"
CARD_JS = A.STATIC / "dialogcard.js"
CARD_CSS = A.STATIC / "dialogcard.css"


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def test_the_page_at_v3_loads_the_script_after_the_card_and_the_rail_and_before_app_js_and_the_old_page_loads_neither(client):
    page = client.get("/v3").text
    for a, b in (("static/dialogcard.js", "static/v3-choice.js"), ("static/v3-rail.js", "static/v3-choice.js"), ("static/v3-choice.js", "static/app.js")):
        assert page.index(a) < page.index(b), (a, b)
    assert page.index("static/dialogcard.css") < page.index("static/v3-choice.css") and page.index("static/v3-rail.css") < page.index("static/v3-choice.css")
    for path in ("/old/", "/old/s/x", "/old/overview"):
        assert "v3-choice" not in client.get(path).text, path
    for name in ("v3-choice.js", "v3-choice.css"):
        assert client.get("/static/" + name).status_code == 200, name


def test_every_rule_of_the_sheet_sits_under_the_v3_attribute_the_media_query_s_too():
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)
    flat = re.sub(r"@media[^{]*\{", "", css)
    flat = re.sub(r"\}\s*\}", "}", flat)
    rules = re.findall(r"([^{}]+)\{[^{}]*\}", flat)
    assert len(rules) >= 6
    for selectors in rules:
        for s in selectors.split(","):
            assert s.strip().startswith('html[data-ui="v3"]'), s.strip()


def test_the_cards_own_rules_name_the_end_of_the_thread_as_before_and_the_v3_box_beside_it():
    css = re.sub(r"/\*.*?\*/", "", CARD_CSS.read_text(), flags=re.S)
    heads = [h.strip() for h in re.findall(r"([^{}]+)\{", css)]
    assert len(heads) >= 15
    for h in heads:
        assert h.startswith(":is(#chat, #v3-choice) > .q-card"), h


def test_the_card_is_drawn_in_the_box_a_page_gives_it_and_at_the_end_of_the_thread_otherwise():
    src = CARD_JS.read_text()
    assert "mount: (fn) => { boxOf = fn; }" in src and "let boxOf = null;" in src
    place = src[src.index("function place("):src.index("function show(")]
    assert "box.append(cur.node)" in place and "chat.append(cur.node)" in place and place.index("if (box)") < place.index("chat.append")
    show = src[src.index("function show("):src.index("async function poll()")]
    assert "if (!box && chatScroll.pinned" in show, "a card that is not in the thread does not scroll the thread to its end"


@needs_node
def test_the_script_passes_node_check_and_makes_no_request_timer_or_copy_of_the_card():
    subprocess.run([NODE, "--check", str(JS)], check=True, capture_output=True)
    src = re.sub(r"/\*.*?\*/", "", JS.read_text(), flags=re.S)
    assert not re.search(r"fetch\(|setInterval|setTimeout|XMLHttpRequest|EventSource|q-opt|q-title|q-send|q-esc|createElement\(\"button\"\)", src)
    assert "SalaQuestionCard.mount(() => box)" in src
    assert re.search(r"[^\x00-\x7f]", JS.read_text()) is None


def test_every_word_the_script_names_is_in_both_tables_and_the_korean_is_escaped():
    keys = set(re.findall(r"""["'](v3\.choice\.[A-Za-z0-9_.]*[A-Za-z0-9_])["']""", JS.read_text()))
    assert keys == {"v3.choice.from"}, keys
    for k in keys:
        assert EN[k].strip() and KO[k].strip() and EN[k] != KO[k], k
        assert "{name}" in EN[k] and "{name}" in KO[k], k
    assert re.search(r"[^\x00-\x7f]", (A.STATIC / "i18n-ko.js").read_text()) is None
