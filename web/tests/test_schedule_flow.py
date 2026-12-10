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
from helpers_schedules import _at, _job, FAKE
from test_schedules import NEXT, Box, by_name, open_with_answers, screenshot, wait_for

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


# ---- the page -------------------------------------------------------------------------------------------------------------

def flow_job(name, flow, project="projects/demo"):
    return {**_job(name, project, desc=f"Run {name}", last=_at(-1, 8, 15)), "flow": flow}


WHY = "A second run would send the same message twice."
NO_RETRY = {"alert": True, "retry": False, "why": WHY, "why_ko": KO_WHY}
JOBS = [flow_job("build-site", DEFAULT), flow_job("check-links", {"alert": False}), flow_job("read-nothing", None),
        flow_job("send-digest", NO_RETRY, "projects/newsletter")]
READING = {**FAKE, "timers": JOBS, "fetchedAt": 1_000, "groups": [],
           "counts": {"timers": len(JOBS), "cron": 0, "packaged": 0, "flagged": 0, "byReason": {}}}

# each job's failure line as the page shows it, "" for none; the (?) is not part of the words
LINES_JS = """Object.fromEntries([...document.querySelectorAll("#sc-body .sc-row")].map((r) =>
  [r.dataset.job.replace(/\\.timer$/, ""), r.querySelector(".sc-c-cat .sc-flow > span:first-child")?.innerText || ""]))"""
BTN = """document.querySelector('[data-job="send-digest.timer"] .exp-help')"""
# the reason's box: is it on screen, and what it says
POP_JS = """(() => { const p = document.querySelector('[data-job="send-digest.timer"] .exp-pop'); return [!p.hidden, p.textContent]; })()"""


def open_flows(served, browser, width: int, scheme: str = "light") -> None:
    open_with_answers(served, browser, [READING], wide=False)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": width < 760})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    assert wait_for(browser, "document.querySelectorAll('#sc-body .sc-row').length === 4")


def test_each_row_says_how_its_failure_is_handled_and_only_no_retry_has_a_reason(served, browser, advanced):
    open_flows(served, browser, 1280)
    assert browser.evaluate(LINES_JS) == {"build-site": "On failure: default", "check-links": "No failure alert", "read-nothing": "",
                                          "send-digest": "On failure: default, no retry"}
    assert browser.evaluate("[...document.querySelectorAll('#sc-body .exp-help')].map((b) => b.closest('tr').dataset.job)") == ["send-digest.timer"]
    assert browser.evaluate(POP_JS)[0] is False and WHY not in browser.evaluate("document.querySelector('#sc-body').innerText")


@pytest.mark.parametrize("cause", ["system", "type", "table", "watch"])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_a_built_in_reason_for_no_retry_is_said_behind_the_help_button(served, browser, advanced, cause, lang):
    job = flow_job("send-digest", no_retry(cause))
    open_with_answers(served, browser, [{**READING, "timers": [job]}], wide=False)
    assert wait_for(browser, "document.querySelectorAll('#sc-body .sc-row').length === 1")
    browser.evaluate(f"SalaI18n.setLang('{lang}'); ''")
    words = browser.evaluate(f"tl('sch.flow.cause.{cause}')")
    assert words != f"sch.flow.cause.{cause}" and words not in browser.evaluate("document.querySelector('#sc-body').innerText")
    assert browser.evaluate(LINES_JS)["send-digest"] == browser.evaluate("tl('sch.flow.noRetry')")
    browser.evaluate(BTN + ".click(); ''")
    assert browser.evaluate(POP_JS) == [True, words]


@pytest.mark.parametrize("close", [BTN + ".click()", "document.querySelector('#sc-count').click()",
                                   "document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))"],
                         ids=["second click", "outside click", "escape"])
def test_the_reason_opens_on_a_click_and_closes_again(served, browser, advanced, close):
    open_flows(served, browser, 390)
    browser.evaluate(BTN + ".click(); ''")
    assert browser.evaluate(POP_JS) == [True, WHY]
    browser.evaluate(close + "; ''")
    assert browser.evaluate(POP_JS)[0] is False


def test_in_korean_the_reason_is_the_korean_one(served, browser, advanced):
    open_flows(served, browser, 390)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    assert "On failure" not in browser.evaluate(LINES_JS)["send-digest"]
    browser.evaluate(BTN + ".click(); ''")
    assert browser.evaluate(POP_JS) == [True, KO_WHY]


@pytest.mark.parametrize("width", [1280, 390], ids=["desktop", "phone"])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_open_reason_of_the_last_row_is_not_clipped_and_nothing_scrolls_sideways(served, browser, advanced, width, scheme):
    open_flows(served, browser, width, scheme)
    screenshot(browser, f"flow-{width}-{scheme}.png")
    browser.evaluate(BTN + ".scrollIntoView({ block: 'center' }); " + BTN + ".click(); ''")
    # the pixel at each corner of the box (just inside its rounding) is the box itself: nothing cuts it off or covers it
    hits = browser.evaluate("""(() => { const p = document.querySelector('[data-job="send-digest.timer"] .exp-pop'), r = p.getBoundingClientRect();
      return [[r.left + 6, r.top + 6], [r.right - 6, r.top + 6], [r.left + 6, r.bottom - 6], [r.right - 6, r.bottom - 6]]
        .map(([x, y]) => p.contains(document.elementFromPoint(x, y))); })()""")
    assert hits == [True] * 4
    assert browser.evaluate("document.documentElement.scrollWidth") <= width
    screenshot(browser, f"flow-{width}-{scheme}-open.png")
