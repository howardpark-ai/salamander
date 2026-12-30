"""A machine tag has one look wherever it stands (Agents table, drawer, title, search): the drawer's pill."""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"
LOOK = {"font-size", "font-weight", "color", "opacity", "border", "border-radius", "padding", "line-height"}


def looks():
    """(selector, the look it sets) of every rule of every sheet that styles a machine tag."""
    for sheet in sorted(STATIC.glob("*.css")):
        text = re.sub(r"/\*.*?\*/", "", sheet.read_text(), flags=re.S)
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            set_here = LOOK & {line.split(":")[0].strip() for line in body.split(";")}
            if ".hosttag" in selectors and set_here:
                yield " ".join(selectors.split()), set_here


def test_one_rule_that_no_place_narrows_gives_a_machine_tag_its_pill():
    rules = list(looks())
    assert len(rules) == 1, rules
    selectors, set_here = rules[0]
    assert ".hosttag" in [s.strip() for s in selectors.split(",")]
    assert {"border", "border-radius", "padding", "color"} <= set_here
