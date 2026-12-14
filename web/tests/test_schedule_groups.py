"""The Schedules tab in groups: `job-groups.tsv` in sala's config folder names the groups, their order and which job names go in
each (schedules.py `job_groups`), and the page lists the jobs under a heading per group.

What a wrong answer costs: a job that no rule matches dropping off the page, the list looking hidden because its groups start
folded (every group starts open; a reader's click folds one), or a machine without the file losing the flat table it had.

The groups and jobs here are invented. The browser tests need a headless Chromium, else they are skipped; api/schedules is
answered by a stub installed before the page loads.
"""

from __future__ import annotations

import pytest

from sala_web import schedules as SCH
from helpers_schedules import _at, _job, FAKE
from test_schedules import NEXT, Box, by_name, open_with_answers, screenshot, wait_for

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


# ---- the page -------------------------------------------------------------------------------------------------------------

def grouped_job(name, group, *, failed=False, flags=(), desc=""):
    job = _job(name, "projects/demo", desc=desc or f"Run {name}", last=_at(-1, 8, 15), flags=("failed",) if failed else flags,
               state="failed" if failed else "ok", rtext="exit status 1" if failed else "success")
    return {**job, "group": group}


def reading(*jobs, groups=None, **extra) -> dict:
    flagged = [j for j in jobs if j["flags"]]
    return {**FAKE, "timers": list(jobs), "fetchedAt": 1_000,
            "groups": [{"title": "Website", "title_ko": KO_SITE}, {"title": "Backups", "title_ko": None},
                       {"title": "Garden", "title_ko": None}, {"title": "Empty", "title_ko": None}] if groups is None else groups,
            "counts": {"timers": len(jobs), "cron": 0, "packaged": 0, "flagged": len(flagged), "byReason": {}}, **extra}


JOBS = [grouped_job("site-build", "Website", desc="Build the demo site"), grouped_job("site-check", "Website"),
        grouped_job("photo-backup", "Backups", failed=True, desc="Copy the photos to the second disk"),
        grouped_job("disk-backup", "Backups"), grouped_job("mail-backup", "Backups", failed=True),
        grouped_job("water-plants", "Garden", flags=("no-lane",)), grouped_job("stray-job", None)]

# every heading as [title, jobs counted, the failure mark or "", open], and the jobs listed under it
GROUPS_JS = """(() => { const out = []; for (const tr of document.querySelectorAll("#sc-body tr")) {
  if (tr.classList.contains("sc-gh")) { const b = tr.querySelector("button");
    out.push([b.querySelector(".sc-gh-name").innerText, b.querySelector(".sc-gh-n").innerText,
              b.querySelector(".sc-gh-failed")?.innerText || "", b.getAttribute("aria-expanded"), []]); }
  else if (tr.classList.contains("sc-row")) out.at(-1)[4].push(tr.dataset.job.replace(/\\.timer$/, "")); }
  return out; })()"""
DRAWN = "document.querySelector('#sc-body .sc-gh')"
FIRST_LOOK = [["Website", "2", "", "true", ["site-build", "site-check"]],
              ["Backups", "3", "2 failed", "true", ["mail-backup", "photo-backup", "disk-backup"]],
              ["Garden", "1", "", "true", ["water-plants"]],
              ["Other", "1", "", "true", ["stray-job"]]]


def click_group(browser, title: str) -> None:
    browser.evaluate("""[...document.querySelectorAll("#sc-body .sc-gh button")]
      .find((b) => b.querySelector(".sc-gh-name").innerText === %r).click(); ''""" % title)


def open_grouped(served, browser, *answers) -> None:
    open_with_answers(served, browser, list(answers) or [reading(*JOBS)])
    assert wait_for(browser, DRAWN)


def test_jobs_are_listed_under_their_groups_and_every_group_starts_open(served, browser, advanced):
    open_grouped(served, browser)
    # the file's order, a group with no job left out, the unmatched job in a last group; failed jobs lead their group and the
    # group that holds them keeps its failure mark
    assert browser.evaluate(GROUPS_JS) == FIRST_LOOK


def test_a_heading_opens_and_closes_its_group_and_a_new_reading_keeps_that(served, browser, advanced):
    later = reading(*JOBS, grouped_job("site-new", "Website"), fetchedAt=2_000)
    open_grouped(served, browser, reading(*JOBS), later)
    click_group(browser, "Backups")
    click_group(browser, "Garden")
    assert [g[3] for g in browser.evaluate(GROUPS_JS)] == ["true", "false", "false", "true"]
    browser.evaluate("document.getElementById('sc-reload').click(); ''")
    assert wait_for(browser, "document.querySelector('[data-job=\"site-new.timer\"]')")
    got = browser.evaluate(GROUPS_JS)
    assert [g[3] for g in got] == ["true", "false", "false", "true"]
    assert got[0][4] == ["site-build", "site-check", "site-new"]


def test_one_button_closes_every_group_and_then_opens_every_group(served, browser, advanced):
    open_grouped(served, browser)
    label = "document.getElementById('sc-all').innerText"
    assert browser.evaluate(label) == "Collapse all"   # every group starts open, so the button offers to close them
    browser.evaluate("document.getElementById('sc-all').click(); ''")
    assert [g[3] for g in browser.evaluate(GROUPS_JS)] == ["false"] * 4
    assert browser.evaluate(label) == "Expand all"
    browser.evaluate("document.getElementById('sc-all').click(); ''")
    assert [g[3] for g in browser.evaluate(GROUPS_JS)] == ["true"] * 4
    assert browser.evaluate(label) == "Collapse all"
    click_group(browser, "Garden")   # one group closed by hand: the label follows the real state
    assert browser.evaluate(label) == "Expand all"


def test_a_heading_sorts_inside_each_group(served, browser, advanced):
    open_grouped(served, browser)
    browser.evaluate("document.querySelector('#sc-table th[data-key=\"name\"] button').click(); ''")   # reverses the name order
    assert browser.evaluate(GROUPS_JS)[1][4] == ["photo-backup", "mail-backup", "disk-backup"]
    browser.evaluate("document.querySelector('#sc-table th[data-key=\"name\"] button').click(); ''")
    assert browser.evaluate(GROUPS_JS)[1][4] == ["disk-backup", "mail-backup", "photo-backup"]


def test_flagged_only_shows_the_flagged_jobs_without_a_further_click(served, browser, advanced):
    open_grouped(served, browser)
    browser.evaluate("document.getElementById('sc-flagged').click(); ''")
    assert browser.evaluate(GROUPS_JS) == [["Backups", "2", "2 failed", "true", ["mail-backup", "photo-backup"]],
                                           ["Garden", "1", "", "true", ["water-plants"]]]


def test_in_korean_a_group_shows_its_korean_title_when_the_file_has_one(served, browser, advanced):
    open_grouped(served, browser)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    titles = [g[0] for g in browser.evaluate(GROUPS_JS)]
    assert titles[:3] == [KO_SITE, "Backups", "Garden"] and titles[3] != "Other"
    assert browser.evaluate(GROUPS_JS)[1][3] == "true"


def test_with_no_groups_in_the_answer_the_table_is_flat(served, browser, advanced):
    open_with_answers(served, browser, [reading(*JOBS, groups=[])])
    assert wait_for(browser, "document.querySelectorAll('#sc-body .sc-row').length === 7")
    assert browser.evaluate("document.querySelectorAll('#sc-body .sc-gh').length") == 0
    assert browser.evaluate("document.getElementById('sc-all').offsetParent") is None


@pytest.mark.parametrize("width, height", [(1280, 1700), (390, 1700)], ids=["desktop", "phone"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_grouped_table_never_scrolls_sideways(served, browser, advanced, width, height, scheme):
    open_with_answers(served, browser, [reading(*JOBS)], wide=False)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 760})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    assert wait_for(browser, DRAWN)
    assert browser.evaluate("document.documentElement.scrollWidth") <= width
    screenshot(browser, f"groups-{width}-{scheme}.png")
