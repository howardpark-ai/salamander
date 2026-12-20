"""Scenario test for docs/principles.md, the goal-and-why principles kept as source in this repo: stdlib only, no browser, no network.

Held here:

  - the page exists and is short, and the README lists it;
  - the codes SA-01 to SA-20 each head one section, once, in order; a Note may refer to a code but only to one that exists;
  - each principle holds exactly one `Test:` line, which is either `no test yet` or a comma-separated list of file stems that each name a
    web/tests/<stem>.py that exists (a name is never a path and never listed twice);
  - the page holds no Hangul (syllables and Jamo), no board reference, no `#<digits>` reference, no person, session or machine name, no
    session URL, no UUID-shaped string and no attribution line.

The forbidden Hangul ranges are built with chr() and the forbidden names are kept reversed, so this file holds neither. Mutants run on the page's
text in memory (a code deleted, duplicated or out of order, a Test: line pointed at a missing file or deleted, a Hangul letter, a `#<digits>`
reference, a machine name, a session URL, a UUID, an attribution line): the checks must refuse each one, so a check that cannot fail is caught here."""

from __future__ import annotations

import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent.parent
PAGE = ROOT / "docs" / "principles.md"
README = ROOT / "README.md"
CODES = [f"SA-{n:02d}" for n in range(1, 21)]

# Hangul: syllables, Jamo, compatibility Jamo, Jamo extended A and B (built from numbers, so this file holds none)
HANGUL = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in (
    (0xAC00, 0xD7A3), (0x1100, 0x11FF), (0x3130, 0x318F), (0xA960, 0xA97F), (0xD7B0, 0xD7FF))) + "]")


def rev(s: str) -> str:
    return s[::-1]


# words a public page must not hold, kept reversed so that this file does not hold them either
PERSON = [rev(w) for w in ("drawoh", "noraa")]
MACHINES = [rev(m) for m in ("sira-ph", "oid-ph", "newg-olised", "duab-ph", "c1x-ph", "elime-ph", "buh-ia-ph")]
BOARD_REF = rev("#draob")
FORBIDDEN = {
    "board reference": re.compile(re.escape(BOARD_REF), re.I),
    "#<digits> reference": re.compile(r"#\d"),
    "person or session name": re.compile("|".join(PERSON) + r"|" + "-" + r"main\b|\bcos\b|" + rev("olised"), re.I),
    "machine name": re.compile("|".join(re.escape(m) for m in MACHINES), re.I),
    "session URL": re.compile(r"claude\.ai/|/session_|https?://\S*session", re.I),
    "UUID-shaped string": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I),
    "attribution line": re.compile(r"co-authored-by|generated with", re.I),
}


def problems(text: str, tests_dir: Path = TESTS) -> list[str]:
    """Every way `text` fails to be a principles page, as short strings; empty when it is one."""
    out: list[str] = []
    found = re.findall(r"(?m)^## (SA-\d+)\b", text)
    if found != CODES:
        out.append(f"codes: {found}")
    stray = sorted(set(re.findall(r"\bSA-\d+\b", text)) - set(CODES))
    if stray:
        out.append(f"references to codes that do not exist: {stray}")
    if HANGUL.search(text):
        out.append("Hangul")
    for name, rx in FORBIDDEN.items():
        if rx.search(text):
            out.append(name)
    parts = re.split(r"(?m)^## (?=SA-)", text)[1:]
    for part in parts:
        code = part[:5]
        tl = re.findall(r"(?m)^Test: (.+)$", part)
        if len(tl) != 1:
            out.append(f"{code}: {len(tl)} Test: lines")
            continue
        if tl[0].strip() == "no test yet":
            continue
        names = [n.strip() for n in tl[0].split(",")]
        if len(set(names)) != len(names):
            out.append(f"{code}: a test listed twice")
        for n in names:
            if not re.fullmatch(r"[A-Za-z0-9_]+", n) or not (tests_dir / (n + ".py")).is_file():
                out.append(f"{code}: no tests/{n}.py")
    if len(parts) != len(CODES):
        out.append(f"{len(parts)} principle sections")
    return out


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_the_page_exists_and_is_short():
    assert PAGE.is_file()
    assert 0 < len(page_text().encode("utf-8")) < 16384


def test_the_page_is_a_principles_page():
    assert problems(page_text()) == []


def test_the_page_opens_with_a_heading_and_a_cover_sentence():
    assert page_text().startswith("# Principles\n\nWhat this page covers:")


def test_the_readme_lists_the_page():
    assert "](docs/principles.md)" in README.read_text(encoding="utf-8")


def test_this_test_file_holds_no_hangul_and_no_forbidden_word():
    me = Path(__file__).read_text(encoding="utf-8")
    assert not HANGUL.search(me)
    for name, rx in FORBIDDEN.items():
        if name in ("#<digits> reference", "session URL", "attribution line"):
            continue  # this file names those patterns in its own regexes and mutants
        assert not rx.search(me), name


def _mutants(text: str) -> dict[str, str]:
    first_test = re.search(r"(?m)^Test: (?!no test yet).+$", text)
    return {
        "a code deleted": text.replace("## SA-05 ", "## ", 1),
        "a code duplicated": text.replace("## SA-06 ", "## SA-05 ", 1),
        "a code out of order": text.replace("## SA-03 ", "## SA-@@ ", 1).replace("## SA-04 ", "## SA-03 ", 1).replace("## SA-@@ ", "## SA-04 ", 1),
        "a reference to a missing code": text + "see SA-99\n",
        "a Test: line at a missing file": text.replace(first_test.group(0), "Test: no_such_suite_anywhere", 1) if first_test else "",
        "a Test: line deleted": text.replace("Test: no test yet\n", "", 1),
        "a Test: name listed twice": text.replace(first_test.group(0), first_test.group(0) + ", " + first_test.group(0)[6:].split(",")[0], 1) if first_test else "",
        "a Hangul letter": text + chr(0xD55C) + "\n",
        "a Jamo letter": text + chr(0x1112) + "\n",
        "a board reference": text + f"see {BOARD_REF}12\n",
        "an item reference": text + "see #123\n",
        "a person name": text + f"the {PERSON[0]} rule\n",
        "a machine name": text + f"run on {MACHINES[1]}\n",
        "a session URL": text + "see https://" + "claude" + ".ai/" + "code/" + "session" + "_abc\n",
        "a UUID": text + "id " + "-".join(("1" * 8, "2" * 4, "3" * 4, "4" * 4, "5" * 12)) + "\n",
        "an attribution line": text + "Co-Authored-By: someone\n",
    }


def test_every_mutant_is_refused():
    text = page_text()
    for name, mutant in _mutants(text).items():
        assert mutant != text, f"the mutation changed nothing: {name}"
        assert problems(mutant), f"not refused: {name}"
