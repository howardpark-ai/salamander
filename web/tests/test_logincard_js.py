"""The login card's page script, held in its source: a code that is refused leaves the card usable.

sendCode clears the field and disables it and its button while the code is on its way. A refused code (badcode, gone) leaves the card in the
`opened` state, so the page does not redraw it; the field and the button must therefore come back on their own, or the owner cannot try again.
An opened card also carries a button that asks for a new link, for the link whose answer never arrived.

Pure text: no server, no browser.
"""

from __future__ import annotations

import re

from sala_web.app import STATIC

JS = (STATIC / "logincard.js").read_text(encoding="utf-8")


def _body(name: str) -> str:
    m = re.search(r"async function " + name + r"\([^)]*\) \{\n(.*?)\n  \}\n", JS, re.S)
    assert m, name
    return m.group(1)


def test_a_refused_code_gives_the_field_and_the_button_back():
    failure = re.search(r"if \(!res\.ok\) \{([^\n]*)\}", _body("sendCode"))
    assert failure, "sendCode has no failure branch"
    assert "btn.disabled = false" in failure.group(1)
    assert "input.disabled = false" in failure.group(1)


def test_an_opened_card_can_ask_for_a_new_link():
    opened = JS.split('card.state === "opened"', 1)[1].split('card.state === "typed"', 1)[0]
    assert 'tl("app.login.renew")' in opened and "renew(node" in opened
