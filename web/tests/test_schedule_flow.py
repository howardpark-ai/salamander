"""What happens when a scheduled job fails, as the Schedules tab says it per job: the default, the default with no second run
(`job-flow.tsv` in sala's config folder, schedules.py `job_flows`), or no failure alert at all (the unit has no `OnFailure=` for it).

What a wrong answer costs: a job that nothing watches shown as handled, a job that must not run twice shown as one that is run
again, or a reason that only a mouse can read.

The jobs here are invented. The browser tests need a headless Chromium, else they are skipped; api/schedules is answered by a stub
installed before the page loads.
"""

from __future__ import annotations

import pytest

from sala_web import schedules as SCH
from test_schedules import NEXT, Box, by_name

KO_WHY = "".join(map(chr, (0xB450, 0x20, 0xBC88, 0x20, 0xBCF4, 0xB0C4)))   # "sent twice" in Korean
ALERT = "[Unit]\nOnFailure=sala-job-failed@%n.service\n"
DEFAULT = {"alert": True, "retry": True, "why": None, "why_ko": None}


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / "xdg" / "salamander").mkdir(parents=True)
    return Box(tmp_path)


def add(box, name: str, unit_lines: str | None = ALERT) -> None:
    box.add(name)
    if unit_lines:
        box.dropin[name + ".service"] = unit_lines


def flows(box) -> dict:
    return {t["name"].removesuffix(".timer"): t["flow"] for t in SCH.collect(box, now=NEXT)["timers"]}


def write_flows(box, text: str) -> None:
    (box.tmp / "xdg" / "salamander" / "job-flow.tsv").write_text(text, encoding="utf-8")


# ---- the row data ---------------------------------------------------------------------------------------------------------

def test_with_no_file_a_job_with_the_alert_has_the_default_flow(box):
    add(box, "site-build")
    assert flows(box) == {"site-build": DEFAULT}


def test_the_first_rule_that_matches_the_unit_name_wins(box):
    write_flows(box, "# a comment\n"
                     "send-digest.service\t1\n"                                   # the exception stands above the pattern
                     f"send-*\t0\tit would send twice\t{KO_WHY}\n"
                     "send-report.service\t1\n"                                   # never reached
                     "publish-*.service\t0\tit would publish twice\n")
    for name in ("send-digest", "send-report", "publish-notes", "site-build"):
        add(box, name)
    assert flows(box) == {
        "send-digest": DEFAULT,
        "send-report": {"alert": True, "retry": False, "why": "it would send twice", "why_ko": KO_WHY},
        "publish-notes": {"alert": True, "retry": False, "why": "it would publish twice", "why_ko": None},
        "site-build": DEFAULT}


def no_retry(cause):
    """The flow of a job that is not run again for a reason that is not a line of the table."""
    return {"alert": True, "retry": False, "why": None, "why_ko": None, "cause": cause}


@pytest.mark.parametrize("line", ["site-build.service", "site-build.service 0 spaces for tabs", "site-build.service\tno\twhy",
                                  "site-build.service\t\twhy", "\t0\twhy", "two words\t0\twhy"],
                         ids=["no tab", "spaces for tabs", "not 0 or 1", "empty flag", "empty pattern", "space in pattern"])
def test_one_malformed_line_anywhere_stops_every_retry(box, line):
    write_flows(box, "site-build.service\t1\n*\t1\n" + line + "\n")   # the lines above it match and say "run again"
    add(box, "site-build")
    add(box, "other")
    assert flows(box) == {"site-build": no_retry("table"), "other": no_retry("table")}


@pytest.mark.parametrize("break_it", [lambda p: p.write_bytes(b"*\t1\t\xff\n"), lambda p: p.mkdir(),
                                      lambda p: p.symlink_to(p.parent / "gone")],
                         ids=["not UTF-8", "a folder", "a link to nothing"])
def test_a_table_that_cannot_be_read_stops_every_retry(box, break_it):
    break_it(box.tmp / "xdg" / "salamander" / "job-flow.tsv")
    add(box, "site-build")
    assert flows(box) == {"site-build": no_retry("table")}


def test_blank_lines_and_comments_are_not_malformed(box):
    write_flows(box, "\n   \n\t\n  # indented comment\n#site-build.service\t0\n")
    add(box, "site-build")
    assert flows(box) == {"site-build": DEFAULT}


@pytest.mark.parametrize("pattern", ["site-build.service", "site-build", "site-build.timer", "site-*"])
def test_a_pattern_names_a_job_by_its_unit_its_bare_name_or_its_timer(box, pattern):
    write_flows(box, f"{pattern}\t0\twhy\n")
    add(box, "site-build")
    assert flows(box)["site-build"] == {"alert": True, "retry": False, "why": "why", "why_ko": None}


def test_a_pattern_is_case_sensitive(box):
    write_flows(box, "Site-Build\t0\n")
    add(box, "site-build")
    assert flows(box) == {"site-build": DEFAULT}


@pytest.mark.parametrize("separator", [chr(0x0C), chr(0x2028)], ids=["form feed", "line separator"])
def test_only_a_newline_ends_a_line_of_the_table(box, separator):
    write_flows(box, f"# note{separator}a second thought\nsite-build\t0\twhy{separator}more\n")
    add(box, "site-build")
    assert flows(box)["site-build"] == {"alert": True, "retry": False, "why": f"why{separator}more", "why_ko": None}


@pytest.mark.parametrize("service_type", ["simple", "notify", "forking"])
def test_a_service_that_is_not_oneshot_is_never_run_again(box, service_type):
    write_flows(box, "*\t1\n")
    add(box, "site-build")
    box.types["site-build.service"] = service_type
    assert flows(box) == {"site-build": no_retry("type")}


def test_a_system_unit_is_never_run_again(box):
    write_flows(box, "*\t1\n")
    add(box, "site-build")
    box.system = box.listing()
    got = SCH.collect(box, now=NEXT)["timers"]
    assert {t["scope"]: t["flow"] for t in got} == {"user": DEFAULT, "system": no_retry("system")}


def test_with_the_watch_timer_inactive_no_job_is_run_again(box):
    write_flows(box, "send-digest\t0\tit would send twice\n")
    add(box, "site-build")
    add(box, "send-digest")
    box.watched = False
    assert flows(box) == {"site-build": no_retry("watch"),
                          "send-digest": {"alert": True, "retry": False, "why": "it would send twice", "why_ko": None}}


@pytest.mark.parametrize("unit_lines", [None, "[Unit]\nOnFailure=page-someone.service\n", "[Service]\nOnFailure=sala-job-failed@%n.service\n",
                                        "[Unit]\n# OnFailure=sala-job-failed@%n.service\n"],
                         ids=["none", "another unit", "wrong section", "commented out"])
def test_a_unit_without_the_alert_says_so_whatever_the_file_holds(box, unit_lines):
    write_flows(box, "*\t0\twhy\n")
    add(box, "site-build", unit_lines)
    assert flows(box) == {"site-build": {"alert": False}}


def test_the_alert_is_found_among_other_units_on_the_same_line(box):
    add(box, "site-build", "[Unit]\nOnFailure=page-someone.service sala-job-failed@%n.service\n")
    assert flows(box) == {"site-build": DEFAULT}


def test_a_unit_whose_text_cannot_be_read_claims_nothing(box):
    add(box, "site-build")
    box.missing.add("site-build.service")
    assert by_name(SCH.collect(box, now=NEXT), "site-build.timer")["flow"] is None
