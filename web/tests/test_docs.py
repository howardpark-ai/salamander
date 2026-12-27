"""The web app's documentation: web/README.md is a short guide made from web/readme/, and web/docs/ holds the rest.

The README is read from its parts, since the committed copy may lag them (CONTRIBUTING.md, *Generated files*).
"""
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parent.parent
PARTS = sorted((WEB / "readme").glob("*.md"))
DOCS = sorted((WEB / "docs").rglob("*.md"))
SPECS = sorted((WEB / "docs" / "spec").glob("*.md"))
CODE = re.compile(r"^```.*?^```|(`+).+?\1", re.M | re.S)
LINK = re.compile(r"\]\(([^)\s]+)\)")


def links(path):
    """The relative link targets of a page, those written inside code left out."""
    return [t for t in LINK.findall(CODE.sub("", path.read_text(encoding="utf-8"))) if not re.match(r"[a-z]+:", t)]


def test_the_readme_is_under_20_kb():
    assert sum(p.stat().st_size for p in PARTS) < 20 * 1024


@pytest.mark.parametrize("page", PARTS + DOCS, ids=lambda p: p.relative_to(WEB).as_posix())
def test_every_relative_link_names_a_file(page):
    base = WEB if page in PARTS else page.parent          # a part's links are read where the README stands
    broken = [t for t in links(page) if t.startswith("#") or not (base / t.split("#")[0]).is_file()]
    assert broken == []


def test_the_readme_links_every_page():
    listed = {(WEB / t).resolve() for p in PARTS for t in links(p)}
    assert [p.relative_to(WEB).as_posix() for p in DOCS if p not in listed] == []


@pytest.mark.parametrize("page", SPECS, ids=lambda p: p.stem)
def test_a_spec_page_says_its_status_and_the_tests_that_hold_it(page):
    lines = page.read_text(encoding="utf-8").split("\n")[:5]
    assert any(line.startswith("Status: ") for line in lines)
    named = [t for line in lines if line.startswith("Tests: ") for t in re.findall(r"`(test_\w+\.py)`", line)]
    assert named and [t for t in named if not (WEB / "tests" / t).is_file()] == []
