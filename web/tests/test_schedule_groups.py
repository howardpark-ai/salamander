"""Job groups: `job-groups.tsv` in sala's config folder names the groups, their order and which job names go in
each (schedules.py `job_groups`), and the Jobs page lists the jobs under a heading per group.

What a wrong answer costs: a job that no rule matches dropping off the page, the list looking hidden because its groups start
folded (every group starts open; a reader's click folds one), or a machine without the file losing the flat table it had.

The groups and jobs here are invented.
"""

from __future__ import annotations

import pytest

from sala_web import schedules as SCH
from test_schedules import NEXT, Box, by_name

KO_SITE = "".join(map(chr, (0xC6F9, 0xC0AC, 0xC774, 0xD2B8)))   # "web site" in Korean


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / "xdg" / "salamander").mkdir(parents=True)
    return Box(tmp_path)


def write_groups(box, text: str) -> None:
    (box.tmp / "xdg" / "salamander" / "job-groups.tsv").write_text(text, encoding="utf-8")


# ---- the file -------------------------------------------------------------------------------------------------------------

def test_a_job_goes_to_the_group_of_the_first_rule_its_name_matches(box):
    write_groups(box, "# a comment\n"
                      f"@group\tWebsite\t{KO_SITE}\n"
                      "@group\tBackups\n"
                      "\n"
                      "site-backup\tBackups\n"       # the exception stands above the pattern that would also take it
                      "site-*\tWebsite\n"
                      "*-backup.timer\tBackups\n"    # .timer on a pattern is allowed
                      "a line with no tab\n")
    for name in ("site-build", "site-backup", "photo-backup", "stray"):
        box.add(name)
    data = SCH.collect(box, now=NEXT)
    assert data["groups"] == [{"title": "Website", "title_ko": KO_SITE}, {"title": "Backups", "title_ko": None}]
    assert {n: by_name(data, n + ".timer")["group"] for n in ("site-build", "site-backup", "photo-backup", "stray")} == {
        "site-build": "Website", "site-backup": "Backups", "photo-backup": "Backups", "stray": None}


def test_a_group_no_group_line_names_comes_after_those_that_are_named(box):
    write_groups(box, "lamp-*\tLights\n@group\tWebsite\nsite-*\tWebsite\n@group\tGarden\n")
    data = SCH.collect(box, now=NEXT)
    assert [g["title"] for g in data["groups"]] == ["Website", "Garden", "Lights"]


@pytest.mark.parametrize("content", [None, "", "# only a comment\n"], ids=["no file", "empty", "comments"])
def test_without_rules_there_are_no_groups(box, content):
    if content is not None:
        write_groups(box, content)
    box.add("site-build")
    data = SCH.collect(box, now=NEXT)
    assert data["groups"] == [] and by_name(data, "site-build.timer")["group"] is None
