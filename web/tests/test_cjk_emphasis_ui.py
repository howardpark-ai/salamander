"""Bold next to Korean text in a reply.

Plain CommonMark says a `**` with punctuation inside it and a letter outside it cannot close (or open), so `**"x"**` with a
Korean particle right after showed as literal asterisks. The page reads emphasis with the CJK-friendly amendment
(static/vendor/marked-cjk-friendly.js, taken by app.js). Held here, in the page's own md() in a headless Chromium
(conftest.py: `served`, `browser`; skipped without one). Korean characters are built from code points.
"""

from __future__ import annotations

import json

from conftest import CHAT_READY, NAME, advanced_on, transcript_file, transcript_line

W, K = chr(0xB2E8), chr(0xC774)   # a word, and the particle after it


def b(inner: str) -> str:
    return f"<strong>{inner}</strong>"


# the text of a reply -> what its drawing holds
FIXED = {
    f'**"{W}"**{K}': b(f'"{W}"') + K,
    f"**'{W}'**{K}": b(f"'{W}'") + K,
    f"**({W})**{K}": b(f"({W})") + K,
    f"**[{W}]**{K}": b(f"[{W}]") + K,
    f"**{W}.**{K}": b(f"{W}.") + K,
    f'{K}**"{W}"**': K + b(f'"{W}"'),
    f"{K}**({W})**{K}": K + b(f"({W})") + K,
    f'*"{W}"*{K}': f'<em>"{W}"</em>{K}',
    f'- **"{W}"**{K}': "<ul><li>" + b(f'"{W}"') + K + "</li></ul>",
    f"|a|\n|-|\n|**({W})**{K}|": "<td>" + b(f"({W})") + K + "</td>",
}
# drawn right without the amendment: the same with it
KEPT = {
    f'`**"{W}"**{K}`': f'<code>**"{W}"**{K}</code>',
    f'```\n**"{W}"**{K}\n```': f'<code>**"{W}"**{K}\n</code>',
    f'\\**"{W}"**{K}': f'**"{W}"**{K}',
    f"** {W} **{K}": f"** {W} **{K}",
    f"**{W}**{K}": b(W) + K,
    '**"x"**y': '**"x"**y',            # no CJK letter beside it: CommonMark's own answer
    'a**(x)**': 'a**(x)**',
    '**"x"** y and *z*': b('"x"') + " y and <em>z</em>",
    f"~{W} and {W}~{K}": f"~{W} and {W}~{K}",   # a lone ~ still strikes nothing
}

DRAWN = """(texts) => texts.map((t) => md(t).innerHTML)"""


def draw(browser, texts: list[str]) -> list[str]:
    return browser.evaluate(f"({DRAWN})({json.dumps(texts)})")


def open_chat(served, browser, reply: str) -> None:
    transcript_file(served).write_text(transcript_line("assistant", [{"type": "text", "text": reply}], "a-1", model="claude-opus-5-5"))
    advanced_on(served)   # the page is opened by the session's name, an address in Advanced only
    browser.open(f"{served['url']}/#s={NAME}")
    browser.wait_ready(CHAT_READY)


def test_bold_beside_a_korean_letter_and_punctuation_is_drawn(served, browser):
    open_chat(served, browser, f'**"{W}"**{K}')
    said = browser.evaluate("(() => { const m = document.querySelector('#chat > .msg.assistant .md'); "
                            "return [m.textContent.trim(), [...m.querySelectorAll('strong')].map((s) => s.textContent)]; })()")
    assert said == [f'"{W}"{K}', [f'"{W}"']]
    for (text, want), got in zip(FIXED.items(), draw(browser, list(FIXED))):
        assert want in got.replace("\n", ""), (text, got)


def test_what_was_drawn_right_is_drawn_the_same(served, browser):
    open_chat(served, browser, "words")
    for (text, want), got in zip(KEPT.items(), draw(browser, list(KEPT))):
        assert want in got, (text, got)
