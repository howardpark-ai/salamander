"""A row's title in the chat page's panel (Your move / In progress) has no underline; the result link keeps its line.

Held (no browser, the stylesheets' text): the title of a row (`.wait-subj .wait-link`) is set to no text decoration, at rest and on hover, after the
panel's general `.wait-link` rule; that general rule still draws the line for the other links of the panel (the result link); the title of a row that
is open under the strip (`.ans-under .wait-link`) has no underline either; the title stays a link (colour inherited, no rule hides it).

Not held here: how it draws (a browser; test_chat_answer_ui.py reads the computed line of an opened row's title).
"""

from __future__ import annotations

import re

from sala_web.app import STATIC

# the panel's rules also serve the band above the input (`:is(#chat-strip-wait, #chat-wait-band)`): one name for that pair, so a selector list splits on its commas
PANEL = ":is(#chat-strip-wait, #chat-wait-band)"
STYLE = (STATIC / "style.css").read_text().replace(PANEL, "#PANEL")
ANSWER = (STATIC / "chatanswer.css").read_text()


def rules(css: str, selector: str) -> list[str]:
    """The bodies of every rule whose selector list holds `selector` as one of its selectors."""
    found = []
    for sel, body in re.findall(r"(?m)^\s*([^{}/@][^{}]*)\{([^}]*)\}", css):
        if selector in [s.strip() for s in sel.split(",")]:
            found.append(body)
    return found


def test_a_row_title_in_the_panel_has_no_underline_at_rest_or_on_hover():
    general = STYLE.index("#PANEL .wait-link {")
    for sel in ("#PANEL .wait-subj .wait-link", "#PANEL .wait-subj .wait-link:hover"):
        bodies = rules(STYLE, sel)
        assert bodies and all("text-decoration: none" in b for b in bodies), (sel, bodies)
        assert STYLE.index(sel) > general, "the title's rule comes after the general one, as it must win"


def test_the_panels_other_links_keep_their_underline():
    (body,) = rules(STYLE, "#PANEL .wait-link")
    assert "text-decoration: underline" in body and "color: inherit" in body, body


def test_the_title_of_a_row_opened_under_the_strip_has_no_underline_and_stays_a_link():
    # a card under a reply is the panel's own row: its title takes the row's rules, written again in chatanswer.css
    body = rules(ANSWER, "body.chat-session #chat > .ans-under .wait-subj .wait-link")[0]
    assert "underline" not in body and "text-decoration: none" in body, body
    (general,) = rules(ANSWER, "body.chat-session #chat > .ans-under .wait-link")
    assert "color: inherit" in general, general
