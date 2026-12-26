"""The schedules data (schedules.py, GET /api/schedules): every timer and cron line on the machine, read live
from systemd and cron, with the model lane and the project (X-Project=, the Category) of each, the GitHub link of its script and
unit file, and a flag (with its reason) on a job that failed, has no lane, has no project, or is not a symlink into a git repo.

What a wrong answer costs: a job that failed or has no model lane shown as healthy (the page exists to find those), a unit
that stackshot rendered from a template flagged as loose (a flag nobody can clear), a time shown in the box's UTC where the owner
reads the configured zone, a link to a file that is not in the repo, or a secret on a crontab line printed on the page.

Nothing here needs systemd, cron or the network: the collector takes the command runner as an argument, and the tests hand it
recorded output (list-timers JSON, `systemctl show` and `systemctl cat` text, crontab text). The git calls are real, against
repositories made in tmp_path with an `origin` remote that is only a URL.

The Overview no longer has a Schedules tab: the Jobs page draws these rows, and its tests (test_jobs_board.py,
test_jobs_page_ui.py, test_jobs_replace_schedules_ui.py) hold what the page shows.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta, timezone

from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

from sala_web import schedules as SCH
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_schedules import DXB_ZONE

NEXT = datetime(2026, 10, 28, 0, 0, tzinfo=timezone.utc).timestamp()    # 04:00 +04 the same day
LAST = datetime(2026, 10, 27, 20, 30, tzinfo=timezone.utc).timestamp()  # 00:30 +04 the next day: the date changes
MARKER = "# Rendered by install.sh from units/stackshot-x.service.in — edit the template, not this file.\n"


def git_repo(path, remote):
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
    return path


def service_text(lane: str | None, comment: bool = True, note: str | None = None, project: str | None = None) -> str:
    head = "[Unit]\nDescription=x\n"
    if project is not None:
        head += f"X-Project={project}\n"
    if lane is not None:
        head += ("# which model lane this job bills to\n" if comment else "") + f"X-Model-Lane={lane}\n"
    if note is not None:
        head += f"X-Model-Note={note}\n"
    return head + "\n[Service]\nType=oneshot\nExecStart=/bin/true\n"


def timer_text(sched: str = "OnCalendar=*-*-* 09:00:00") -> str:
    return f"[Unit]\nDescription=t\n\n[Timer]\n# a comment\n{sched}\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n"


class Box:
    """A fake machine: units laid out in tmp_path, and a runner that answers systemctl and crontab from them."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.user = tmp_path / "config" / "systemd" / "user"
        self.user.mkdir(parents=True)
        self.repo = git_repo(tmp_path / "config-repo", "git@github.com:example-org/config-repo.git")
        (self.repo / "units").mkdir()
        (self.repo / "bin").mkdir()
        self.timers: list[dict] = []
        self.cron = ""
        self.system: str | None = None   # list-timers JSON for the system scope; None = not readable without sudo
        self.calls: list[list[str]] = []
        self.trigger: dict[str, float] = {}   # timer name -> LastTriggerUSec (epoch s) the timer reports
        self.journal: dict[str, float] = {}   # service name -> time of its newest journal entry (epoch s)
        self.entries: dict[str, list[tuple[str, str, str]]] = {}   # service name -> its journal lines: (invocation, identifier, message)
        self.missing: set[str] = set()        # units `systemctl cat` does not find (it skips them and exits 1)
        self.dropin: dict[str, str] = {}      # unit -> the text of a drop-in file, printed after the unit
        self.types: dict[str, str] = {}       # service name -> its Type=, "oneshot" when not named
        self.watched = True                   # is the user's sala-watch.timer active
        self.condition: dict[str, str] = {}   # timer name -> "unmet" (a start condition failed), "unchecked" (never tried); else the condition passed

    def script(self, name="job.sh") -> str:
        p = self.repo / "bin" / name
        p.write_text("#!/bin/bash\ntrue\n")
        return str(p)

    def add(self, name, *, lane="subscription-1", link=True, rendered=None, result="success", active="inactive", status="0",
            script=None, nxt=NEXT, last=LAST, sched="OnCalendar=*-*-* 09:00:00", description="a job", started=True, note=None, project="projects/demo"):
        """One timer + service pair. link: both unit files are symlinks into the repo; else plain files. rendered: the plain
        files' first line names this template."""
        script = script or self.script(f"{name}.sh")
        svc, tmr = f"{name}.service", f"{name}.timer"
        s_txt, t_txt = service_text(lane, note=note, project=project), timer_text(sched)
        if link:
            for fn, txt in ((svc, s_txt), (tmr, t_txt)):
                (self.repo / "units" / fn).write_text(txt)
                (self.user / fn).symlink_to(self.repo / "units" / fn)
        else:
            first = rendered or ""
            (self.user / svc).write_text(first + s_txt)
            (self.user / tmr).write_text(first + t_txt)
        self.timers.append({"name": name, "svc": svc, "tmr": tmr, "s_txt": s_txt, "t_txt": t_txt, "script": script, "result": result,
                            "active": active, "status": status, "next": nxt, "last": last, "description": description,
                            "started": started, "first": rendered or ""})

    def listing(self, scope="user") -> str:
        rows = [{"next": int(t["next"] * 1e6) if t["next"] else 0, "left": 1, "last": int(t["last"] * 1e6) if t["last"] else 0,
                 "passed": 1, "unit": t["tmr"], "activates": t["svc"]} for t in self.timers]
        return json.dumps(rows)

    def show(self, argv: list[str]) -> str:
        props = argv[argv.index("-p") + 1]
        blocks = []
        for u in argv[argv.index("-p") + 2:]:
            t = next(x for x in self.timers if u in (x["svc"], x["tmr"]))
            if u.endswith(".timer"):
                blocks.append(f"Id={u}\nLoadState=loaded\nFragmentPath={self.user / u}\nUnit={t['svc']}\nDescription={t['description']}\n"
                              f"TimersCalendar={{ OnCalendar=*-*-* 09:00:00 ; next_elapse=x }}\n"
                              + (f"LastTriggerUSec=@{int(self.trigger[u])}\n" if u in self.trigger else "LastTriggerUSec=\n")
                              + self.condition_lines(u))
            else:
                ts = f"@{int(t['last'])}" if t["started"] else ""
                blocks.append(f"Id={u}\nLoadState=loaded\nType={self.types.get(u, 'oneshot')}\n"
                              f"ActiveState={t['active']}\nSubState=dead\nResult={t['result']}\nInvocationID={'now' if t['active'] == 'activating' else ''}\n"
                              f"ExecMainStatus={t['status']}\nExecMainStartTimestamp={ts}\nExecMainExitTimestamp={ts}\n"
                              f"FragmentPath={self.user / u}\nDescription={t['description']}\n"
                              f"ExecStart={{ path=/bin/bash ; argv[]=/bin/bash {t['script']} --flag ; ignore_errors=no ; start_time=[n/a] }}\n")
        assert props.startswith("Id,")
        return "\n".join(blocks)

    def condition_lines(self, unit: str) -> str:
        """What systemd says of a timer's start condition: a unit whose condition failed is inactive with ConditionResult=no and the time it was tried;
        one never tried also says no, with no time; one that started says yes."""
        how = self.condition.get(unit)
        if how == "unmet":
            return "ActiveState=inactive\nConditionResult=no\nConditionTimestamp=@1790000000\nNextElapseUSecRealtime=\n"
        if how == "unchecked":
            return "ActiveState=inactive\nConditionResult=no\nConditionTimestamp=\nNextElapseUSecRealtime=\n"
        return "ActiveState=active\nConditionResult=yes\nConditionTimestamp=@1790000000\nNextElapseUSecRealtime=@1790003600\n"

    def cat(self, unit: str) -> str:
        """One unit as `systemctl cat` prints it: the `# <file>` header (`# <file> -> <target>` for a symlink), the text, then the
        drop-in `dropin[unit]` under its own header when there is one."""
        t = next(x for x in self.timers if unit in (x["svc"], x["tmr"]))
        path = self.user / unit
        head = f"# {path} -> {path.resolve()}\n" if path.is_symlink() else f"# {path}\n"
        text = head + (t["first"] + (t["s_txt"] if unit.endswith(".service") else t["t_txt"]))
        if unit in self.dropin:
            text += f"\n# {path}.d/10-extra.conf\n{self.dropin[unit]}"
        return text

    def cat_many(self, units: list[str]) -> tuple[int, str]:
        """`systemctl cat a b c`: the units one after another with a blank line between; one that is not found is skipped (the message
        goes to stderr) and the exit status is 1; a unit named twice is printed twice."""
        known = [u for u in units if u not in self.missing and any(u in (x["svc"], x["tmr"]) for x in self.timers)]
        return (0 if len(known) == len(units) else 1), "\n".join(self.cat(u) for u in known)

    def __call__(self, argv: list[str]):
        self.calls.append(argv)
        if argv[0] == "git":
            return SCH.run_cmd(argv)
        if argv[0] == "crontab":
            return (0, self.cron) if self.cron else (1, "")
        if argv[0] == "journalctl":
            unit = argv[argv.index("-u") + 1]
            if unit in self.entries:
                return 0, "".join(json.dumps({"USER_INVOCATION_ID": i, "SYSLOG_IDENTIFIER": who, "MESSAGE": m, "__REALTIME_TIMESTAMP": str(int((LAST + n) * 1e6))}) + "\n"
                                  for n, (i, who, m) in enumerate(self.entries[unit]))
            when = self.journal.get(unit)
            return 0, (json.dumps({"MESSAGE": "x", "__REALTIME_TIMESTAMP": str(int(when * 1e6))}) + "\n" if when else "")
        assert argv[0] == "systemctl"
        user = "--user" in argv
        verb = next(a for a in argv[1:] if not a.startswith("-"))
        if verb == "list-timers":
            if user:
                return 0, self.listing()
            return (0, self.system) if self.system is not None else (1, "")
        if verb == "show":
            return 0, self.show(argv)
        if verb == "is-active":
            assert user and argv[-1] == "sala-watch.timer"
            return (0 if self.watched else 3), ""
        if verb == "cat":
            return self.cat_many([a for a in argv[argv.index("cat") + 1:] if not a.startswith("-")])
        raise AssertionError(argv)


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))   # nothing of the real home is read
    # ~/config-repo is a known repo through sala's unit-repo table (SALA_JOB_REPOS), as a box that lists its repos there has it
    (tmp_path / "unit-repos.tsv").write_text("# made-up table\nconfig-repo\t~/config-repo\tunits/{name}\t-\tmain\tteam/demo\tdemo-builder\t-\texample-org/config-repo\n")
    monkeypatch.setenv("SALA_JOB_REPOS", str(tmp_path / "unit-repos.tsv"))
    return Box(tmp_path)


def track(box, name, same=True):
    """Put a unit file of `name` into the Box's repo as a tracked file, byte-identical to the installed copy (or different)."""
    for fn in (f"{name}.service", f"{name}.timer"):
        text = (box.user / fn).read_text()
        (box.repo / "units" / fn).write_text(text if same else text + "# edited in git\n")
    subprocess.run(["git", "-C", str(box.repo), "add", "units"], check=True)


def by_name(data, name):
    return next(t for t in data["timers"] if t["name"] == name)


def codes(t):
    return sorted(f["code"] for f in t["flags"])


# ---- the pieces -------------------------------------------------------------------------------------------------------

def test_list_timers_json_is_microseconds_and_zero_is_none():
    rows = SCH.parse_list_timers(json.dumps([
        {"next": 1793145600000000, "left": 5, "last": 0, "passed": 0, "unit": "a.timer", "activates": "a.service"},
        {"next": None, "unit": "b.timer", "activates": "b.service"}, {"nope": 1}]))
    assert rows == [{"unit": "a.timer", "activates": "a.service", "next": 1793145600.0, "last": None},
                    {"unit": "b.timer", "activates": "b.service", "next": None, "last": None}]
    assert SCH.parse_list_timers("not json") == []


def test_zone_conversion_of_a_utc_timestamp():
    t = SCH.zone_time(NEXT)   # 2026-10-28 00:00 UTC
    assert t["iso"] == "2026-10-28T04:00:00+04:00"
    assert t["text"] == "Wed Oct 28th 04:00 +04"
    # the date changes across the zone: 20:30 UTC on the 27th is 00:30 on the 28th in Dubai
    assert SCH.zone_time(LAST)["iso"] == "2026-10-28T00:30:00+04:00"
    assert SCH.zone_time(LAST)["text"].startswith("Wed Oct 28th 00:30")
    assert SCH.zone_time(0) is None and SCH.zone_time(None) is None
    assert SCH.zone_time(NEXT, now_s=NEXT)["when"] == "today 04:00" and "+04" not in SCH.zone_time(NEXT)["when"]
    assert [SCH.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 31)] == ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "31st"]


def _ts(y, mo, d, h, mi, tz=timezone.utc) -> float:
    return datetime(y, mo, d, h, mi, tzinfo=tz).timestamp()


DXB = ZoneInfo("Asia/Dubai")
NOW_DXB = _ts(2026, 11, 1, 12, 0, DXB)   # Sun Nov 1st 2026 12:00 in Dubai


@pytest.mark.parametrize("when_local, words", [
    ((2026, 11, 1, 8, 45), "today 08:45"),
    ((2026, 11, 1, 23, 59), "today 23:59"),
    ((2026, 11, 1, 0, 0), "today 00:00"),
    ((2026, 11, 2, 8, 45), "tomorrow 08:45"),
    ((2026, 11, 2, 23, 59), "tomorrow 23:59"),
    ((2026, 10, 31, 15, 30), "yesterday 15:30"),
    ((2026, 10, 31, 0, 0), "yesterday 00:00"),
    ((2026, 11, 3, 8, 45), "Tue Nov 3rd 08:45"),            # two days on is a date, not "tomorrow"
    ((2026, 10, 30, 8, 45), "Fri Oct 30th 08:45"),           # two days back too
    ((2026, 11, 8, 5, 17), "Sun Nov 8th 05:17"),
    ((2026, 12, 25, 18, 5), "Fri Dec 25th 18:05"),
])
def test_when_text_names_today_tomorrow_yesterday_and_dates_otherwise(when_local, words):
    assert SCH.when_text(_ts(*when_local, DXB), NOW_DXB) == words


@pytest.mark.parametrize("day, suffix", [(1, "st"), (2, "nd"), (3, "rd"), (4, "th"), (10, "th"), (11, "th"), (12, "th"), (13, "th"),
                                         (14, "th"), (20, "th"), (21, "st"), (22, "nd"), (23, "rd"), (24, "th"), (30, "th"), (31, "st")])
def test_when_text_ordinals_including_the_teens(day, suffix):
    # every day of a 31-day month, a fortnight or more from "today": always a date
    now = _ts(2026, 12, 15, 12, 0, DXB)
    target = _ts(2027, 1, day, 9, 30, DXB)
    want_day = datetime(2027, 1, day).strftime("%a")
    assert SCH.when_text(target, now) == f"{want_day} Jan {day}{suffix} 09:30"


def test_when_text_counts_the_day_in_the_SALA_TZ_zone_not_the_boxs_or_the_browsers(monkeypatch):
    # 2026-11-01 20:10 UTC is 00:10 on Mon Nov 2nd in Dubai; the box's (UTC) date is still Nov 1st
    now = _ts(2026, 11, 1, 20, 10)
    monkeypatch.setenv("SALA_TZ", "Asia/Dubai")
    assert SCH.when_text(_ts(2026, 11, 1, 19, 50), now) == "yesterday 23:50"      # 19:50 UTC: the same UTC day as now, the day before in Dubai
    assert SCH.when_text(_ts(2026, 11, 1, 20, 30), now) == "today 00:30"
    assert SCH.when_text(_ts(2026, 11, 2, 19, 59), now) == "today 23:59"          # 19:59 UTC on the 2nd is still the 2nd in Dubai ...
    assert SCH.when_text(_ts(2026, 11, 2, 20, 0), now) == "tomorrow 00:00"        # ... and 20:00 UTC is the 3rd there
    # the same instants in a zone behind UTC: 03:00 UTC on Nov 2nd is 19:00 on Sun Nov 1st in Los Angeles (PST)
    monkeypatch.setenv("SALA_TZ", "America/Los_Angeles")
    now = _ts(2026, 11, 2, 3, 0)
    assert SCH.when_text(_ts(2026, 11, 2, 8, 0), now) == "tomorrow 00:00"         # 08:00 UTC is Nov 2nd 00:00 in LA; "today" is the 1st there
    assert SCH.when_text(_ts(2026, 11, 2, 7, 59), now) == "today 23:59"
    assert SCH.when_text(_ts(2026, 11, 1, 6, 59), now) == "yesterday 23:59"       # 06:59 UTC on Nov 1st is Oct 31st 23:59 in LA (PDT)
    # a zone that is a day ahead of Los Angeles gives the other day for the very same instants
    monkeypatch.setenv("SALA_TZ", "Pacific/Auckland")
    assert SCH.when_text(_ts(2026, 11, 2, 8, 0), now) == "today 21:00"            # NZDT, UTC+13: Nov 2nd 21:00, and "now" is Nov 2nd 16:00 there


def test_when_text_has_no_zone_label_whatever_the_zone(monkeypatch):
    for zone in ("Asia/Dubai", "Europe/Berlin", "America/New_York", "Etc/UTC"):
        monkeypatch.setenv("SALA_TZ", zone)
        for ts in (_ts(2026, 11, 1, 3, 0), _ts(2026, 11, 8, 3, 0)):
            words = SCH.when_text(ts, _ts(2026, 11, 1, 3, 0))
            assert re.fullmatch(r"(today|tomorrow|yesterday) \d\d:\d\d|[A-Z][a-z]{2} [A-Z][a-z]{2} \d{1,2}(st|nd|rd|th) \d\d:\d\d", words), words


def test_the_lane_is_read_from_the_unit_section_only():
    assert SCH.model_lane(service_text("subscription-1")) == "subscription-1"
    assert SCH.model_lane(service_text("Bedrock", comment=False)) == "bedrock"
    assert SCH.model_lane(service_text("none")) == "none"
    assert SCH.model_lane(service_text(None)) is None
    # an X- key in another section is not the lane; a drop-in's later value wins
    assert SCH.model_lane("[Unit]\nDescription=x\n[Service]\nX-Model-Lane=max\n") is None
    assert SCH.model_lane("[Unit]\nX-Model-Lane=max\n\n# /etc/x.service.d/o.conf\n[Unit]\nX-Model-Lane=api\n") == "api"


def test_github_remote_forms():
    for url in ("git@github.com:example-org/stackshot.git", "https://github.com/example-org/stackshot",
                "https://x-access-token@github.com/example-org/stackshot.git", "ssh://git@github.com/example-org/stackshot.git",
                "git@github.com-work:example-org/stackshot.git"):
        assert SCH.github_repo(url) == ("example-org", "stackshot"), url
    assert SCH.github_repo("git@gitlab.invalid:a/b.git") is None and SCH.github_repo("") is None


def test_the_schedule_is_shown_as_written():
    assert SCH.timer_schedule(timer_text("OnBootSec=2min"), {}) == ["OnBootSec=2min"]
    assert SCH.timer_schedule("[Timer]\nOnBootSec=5min\nOnUnitActiveSec=1h\n", {}) == ["OnBootSec=5min", "OnUnitActiveSec=1h"]
    # a unit file that cannot be read: what `show` lists
    assert SCH.timer_schedule("", {"TimersCalendar": "{ OnCalendar=*-*-* 09:00:00 ; next_elapse=x }"}) == ["OnCalendar=*-*-* 09:00:00"]


def test_execstart_argv():
    v = "{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 /x/check.py -v ; ignore_errors=no ; start_time=[n/a] }"
    assert SCH.parse_execstart(v) == ["/usr/bin/python3", "/x/check.py", "-v"]
    assert SCH.parse_execstart("") == []


# ---- a schedule in plain words ----------------------------------------------------------------------------------------

UTC = ZoneInfo("Etc/UTC")


@pytest.mark.parametrize("lines, words", [
    (["OnUnitActiveSec=5min"], "every 5 min"),
    (["OnUnitActiveSec=1h"], "every hour"),
    (["OnUnitActiveSec=2h"], "every 2 hours"),
    (["OnUnitActiveSec=90min"], "every 90 min"),
    (["OnUnitActiveSec=1d"], "every day"),
    (["OnUnitActiveSec=30s"], "every 30 sec"),
    (["OnUnitActiveSec=1h 30min"], "every 90 min"),
    (["OnCalendar=*:0/10"], "every 10 min"),
    (["OnCalendar=*-*-* *:0/15:00"], "every 15 min"),
    (["OnCalendar=*-*-* *:00,30:00"], "every 30 min, at :00 and :30"),
    (["OnCalendar=*-*-* *:07/30:00"], "every 30 min, at :07 and :37"),
    (["OnCalendar=*-*-* *:00,20:00"], "every hour, at :00 and :20"),
    (["OnCalendar=*-*-* *:15:00"], "every hour at :15"),
    (["OnCalendar=minutely"], "every minute"),
    (["OnCalendar=hourly"], "every hour"),
    (["OnCalendar=daily"], "every day at 04:00"),            # 00:00 in the box's UTC is 04:00 in Dubai
    (["OnCalendar=*-*-* 20:30:00"], "every day at 00:30"),
    (["OnCalendar=*-*-* 03,06:00:00"], "every day at 07:00 and 10:00"),
    (["OnCalendar=*-*-* 0/6:00:00"], "every 6 hours"),
    (["OnCalendar=weekly"], "every Monday at 04:00"),
    (["OnCalendar=Sun *-*-* 22:00:00"], "every Monday at 02:00"),   # the weekday moves with the clock across midnight
    (["OnCalendar=Mon..Fri *-*-* 03:30:00"], "every weekday at 07:30"),
    (["OnCalendar=Mon,Wed *-*-* 21:00"], "every Tue and Thu at 01:00"),
    (["OnCalendar=monthly"], "on the 1st of every month at 04:00"),
    (["OnCalendar=*-*-15 21:00:00"], "on the 16th of every month at 01:00"),
    (["OnCalendar=*-*-* 09:00:00 Asia/Dubai"], "every day at 09:00"),
    # a seconds field (wind-probe's `*-*-* *:*:07` read "OnCalendar=*-*-* *:*:07" on the page)
    (["OnCalendar=*-*-* *:*:07"], "every minute, at :07"),
    (["OnCalendar=*:*:07"], "every minute, at :07"),
    (["OnCalendar=*-*-* *:*:00"], "every minute"),
    (["OnCalendar=*-*-* *:*:0/20"], "every 20 sec"),
    (["OnCalendar=*-*-* *:*:*/30"], "every 30 sec"),
    (["OnCalendar=*-*-* *:*:07/30"], "every 30 sec, at :07 and :37"),
    (["OnCalendar=*-*-* *:*:05,10"], "every minute, at :05 and :10"),
    (["OnCalendar=*-*-* *:*:*"], "every second"),
    (["OnCalendar=*-*-* 20:30:45"], "every day at 00:30:45"),
    (["OnBootSec=5min"], "once, 5 min after boot"),
    (["OnBootSec=1min", "OnUnitActiveSec=5min"], "every 5 min, first 1 min after boot"),
    (["OnBootSec=2h", "OnUnitActiveSec=1d"], "every day, first 2 hours after boot"),
    (["OnBootSec=1min", "OnUnitInactiveSec=30s"], "30 sec after each run ends, first 1 min after boot"),
    # a one-off date, with the day and year moved by the zone change
    (["OnCalendar=2026-12-22 12:00:00 UTC"], "once, on Dec 22nd 2026 at 16:00"),
    (["OnCalendar=2026-12-31 22:00"], "once, on Jan 1st 2027 at 02:00"),
    (["OnCalendar=*-*-* 09..10:00,30:00"], "every day at 13:00, 13:30, 14:00 and 14:30"),
    (["OnCalendar=*-*-* 03,20:00:00"], "every day at 00:00 and 07:00"),   # one time crosses midnight, the job runs every day
    (["OnCalendar=*-*-03/3 08:40:00"], "every 3 days of the month from the 3rd at 12:40"),
    (["OnStartupSec=1h"], "once, 1 hour after start"),
    (["OnActiveSec=10min", "OnUnitActiveSec=1h"], "every hour, first 10 min after start"),
    (["OnStartupSec=1min", "OnUnitInactiveSec=30s"], "30 sec after each run ends, first 1 min after start"),
])
def test_a_schedule_in_plain_words(lines, words):
    assert SCH.plain_schedule(lines, tz=UTC, now=NEXT) == words


@pytest.mark.parametrize("lines", [
    ["OnCalendar=*-*-* *:15:07"],             # a seconds field next to a fixed minute: not a shape handled
    ["OnCalendar=*-*-* 09..17:*:07"],         # ... or next to an hour range
    ["OnCalendar=*-*-* 15:30:10,20"],          # a fixed time with more than one second
    ["OnCalendar=quarterly"],
    ["OnCalendar=Mon 2026-12-25 10:00:00"],    # a date with a weekday may never fire
    ["OnCalendar=2026-12-25 09,10:00"],
    ["OnCalendar=2026-02-30 10:00"],
    ["OnCalendar=*-*-* 09..10:00,15,30"],       # more than two minute values
    ["OnCalendar=*-*-03/3 22:00:00"],           # a month step whose day moves with the zone
    ["OnBootSec=1min", "OnStartupSec=1min"],
    ["OnCalendar=*-*-31 10:00"],
    ["OnCalendar=Mon *-*-* 03,20:00:00"],     # one time crosses midnight in Dubai and the other does not, on one weekday
    ["OnCalendar=Mon *-*-* 03:00", "OnBootSec=5min"],
    ["OnBootSec=soon"],
    ["OnUnitActiveSec=5min", "OnUnitInactiveSec=5min"],
    ["OnCalendar=not a calendar"],
    ["OnCalendar=*-*-* 09:00:00 Nowhere/Land"],
])
def test_anything_not_recognized_falls_back_to_the_raw_lines(lines):
    assert SCH.plain_schedule(lines, tz=UTC, now=NEXT) == "; ".join(lines)


def test_calendar_times_follow_the_zone_they_are_written_in():
    # the box runs UTC; a unit that names its own zone is read in that zone; both end up in the configured zone
    assert SCH.plain_schedule(["OnCalendar=*-*-* 00:00:00"], tz=UTC, now=NEXT) == "every day at 04:00"
    assert SCH.plain_schedule(["OnCalendar=*-*-* 00:00:00"], tz=DXB_ZONE, now=NEXT) == "every day at 00:00"
    assert SCH.plain_schedule(["OnCalendar=*-*-* 00:00:00 America/New_York"], tz=UTC, now=NEXT) == "every day at 08:00"
    assert SCH.plain_schedule([], tz=UTC, now=NEXT) == ""


def test_the_api_row_carries_the_plain_words_and_keeps_the_raw_lines(box):
    box.add("t", sched="OnCalendar=*-*-* 09:00:00")
    t = by_name(SCH.collect(box, now=NEXT), "t.timer")
    assert t["schedule"] == ["OnCalendar=*-*-* 09:00:00"] and t["plain"].startswith("every day at ") and t["plain"][-5:-3].isdigit()
    assert "+04" not in t["plain"]   # no zone label: the tab's header names the zone


# ---- a job held back by a start condition ---------------------------------------------------------------------------------

def test_a_timer_whose_start_condition_is_unmet_is_held_and_one_that_started_is_not(box):
    box.add("standby-job")
    box.add("plain-job")
    box.condition["standby-job.timer"] = "unmet"
    data = SCH.collect(box, now=NEXT)
    assert by_name(data, "standby-job.timer")["held"] is True
    assert by_name(data, "plain-job.timer")["held"] is False


def test_a_timer_never_tried_is_not_held_even_though_systemd_says_no_to_its_condition(box):
    box.add("fresh-job")
    box.condition["fresh-job.timer"] = "unchecked"   # ConditionResult=no with no time: the condition was never evaluated
    assert by_name(SCH.collect(box, now=NEXT), "fresh-job.timer")["held"] is False


# ---- the category: the job's own project ---------------------------------------------------------------------------------

def test_the_project_is_read_from_the_service_units_unit_section_only():
    assert SCH.model_project("[Unit]\nDescription=x\nX-Project=projects/lamp\n\n[Service]\nExecStart=/bin/true\n") == "projects/lamp"
    assert SCH.model_project("[Unit]\nDescription=x\n\n[Service]\nX-Project=projects/lamp\n") is None   # not in [Unit]: not the job's
    assert SCH.model_project("[Unit]\n# X-Project=projects/lamp\nDescription=x\n") is None                  # a comment is not a setting
    assert SCH.model_project("[Unit]\nX-Project=\n") is None                                                # empty: no project


def test_the_api_carries_each_timers_own_project(box):
    box.add("dusk-run", project="projects/lamp")
    box.add("beta-feed-watch", project="beta/docs")
    box.add("brand-new", project=None)
    data = SCH.collect(box, now=NEXT)
    assert [by_name(data, n)["project"] for n in ("dusk-run.timer", "beta-feed-watch.timer", "brand-new.timer")] == ["projects/lamp", "beta/docs", None]
    assert data["groups"] == [] and by_name(data, "dusk-run.timer")["group"] is None   # no fixed list of groups: only a job-groups file makes any


def test_the_project_map_shows_a_units_project_as_another_and_unset_changes_nothing(box, monkeypatch):
    box.add("mapped", project="sala/salamander")
    box.add("other", project="projects/lamp")
    box.add("none", project=None)
    monkeypatch.delenv("SALA_UNIT_PROJECT_MAP", raising=False)
    data = SCH.collect(box, now=NEXT)
    assert [by_name(data, n)["project"] for n in ("mapped.timer", "other.timer", "none.timer")] == ["sala/salamander", "projects/lamp", None]
    monkeypatch.setenv("SALA_UNIT_PROJECT_MAP", "sala/salamander=team/demo")
    data = SCH.collect(box, now=NEXT)
    assert [by_name(data, n)["project"] for n in ("mapped.timer", "other.timer", "none.timer")] == ["team/demo", "projects/lamp", None]
    assert "no-project" not in codes(by_name(data, "mapped.timer")) and "no-project" in codes(by_name(data, "none.timer"))   # the gap flag still follows the unit


def test_a_malformed_project_map_is_ignored_without_error(box, monkeypatch):
    box.add("mapped", project="sala/salamander")
    for bad in ("", "   ", "sala/salamander", "sala/salamander=", "=team/demo", "x==y"):
        monkeypatch.setenv("SALA_UNIT_PROJECT_MAP", bad)
        assert by_name(SCH.collect(box, now=NEXT), "mapped.timer")["project"] == "sala/salamander", bad
    monkeypatch.setenv("SALA_UNIT_PROJECT_MAP", "junk sala/salamander=team/demo =z")   # a good pair among bad ones still applies
    assert by_name(SCH.collect(box, now=NEXT), "mapped.timer")["project"] == "team/demo"
    assert SCH.project_map() == {"sala/salamander": "team/demo"}


def test_a_job_with_no_project_is_flagged_with_the_command_that_sets_it(box):
    box.add("brand-new", project=None)
    row = by_name(SCH.collect(box, now=NEXT), "brand-new.timer")
    assert codes(row) == ["no-project"]
    assert "X-Project=" in row["flags"][0]["text"] and "sala job set-project brand-new" in row["flags"][0]["text"]


def test_a_job_with_a_project_is_not_flagged_for_it(box):
    box.add("dusk-run", project="projects/lamp")
    assert "no-project" not in codes(by_name(SCH.collect(box, now=NEXT), "dusk-run.timer"))


def test_the_code_holds_no_table_that_places_a_job():
    import inspect
    src = inspect.getsource(SCH)
    assert "GROUP_RULES" not in src   # the groups and their patterns come from the machine's own job-groups.tsv, never from here


@pytest.mark.parametrize("desc, name, want", [
    ("wind-probe — One probe of the test link", "wind-probe.timer", "One probe of the test link"),
    ("wind-probe - One probe", "wind-probe.timer", "One probe"),
    ("Wind-Probe: One probe", "wind-probe.service", "One probe"),
    ("Relay cache: board items", "relay-cache.timer", "Relay cache: board items"),   # not the job's name: left alone
    ("wind-probe", "wind-probe.timer", "wind-probe"),                                                   # nothing left: as it is
    ("", "x.timer", ""),
])
def test_the_description_loses_its_name_prefix(desc, name, want):
    assert SCH.summary_of(desc, name) == want


def test_the_api_row_carries_the_trimmed_description(box):
    box.add("t", description="t — Does a thing")
    row = by_name(SCH.collect(box, now=NEXT), "t.timer")
    assert row["summary"] == "Does a thing" and row["description"] == "t — Does a thing"


# ---- the collector ----------------------------------------------------------------------------------------------------

def test_a_linked_unit_with_a_lane_is_clean_and_links_to_github(box):
    box.add("good", lane="subscription-1")
    data = SCH.collect(box, now=NEXT)
    t = by_name(data, "good.timer")
    assert t["lane"] == "subscription-1" and t["flags"] == []
    assert t["runs"]["command"] == "bash" and t["runs"]["script"].endswith("/config-repo/bin/good.sh")
    assert t["links"]["script"] == "https://github.com/example-org/config-repo/blob/main/bin/good.sh"
    assert t["links"]["service"] == "https://github.com/example-org/config-repo/blob/main/units/good.service"
    assert t["links"]["timer"] == "https://github.com/example-org/config-repo/blob/main/units/good.timer"
    assert t["schedule"] == ["OnCalendar=*-*-* 09:00:00"]
    assert t["scope"] == "user" and t["result"] == {"state": "ok", "text": "success"}


def test_times_are_in_the_configured_zone_in_the_answer(box):
    box.add("t")
    data = SCH.collect(box, now=NEXT)
    t = by_name(data, "t.timer")
    assert t["next"]["iso"] == "2026-10-28T04:00:00+04:00" and t["next"]["text"] == "Wed Oct 28th 04:00 +04"
    assert t["last"]["iso"] == "2026-10-28T00:30:00+04:00"
    assert t["next"]["when"] == "today 04:00" and t["last"]["when"] == "today 00:30"   # the day counted at `now`, in the zone; no label
    assert data["generated"]["iso"] == "2026-10-28T04:00:00+04:00" and data["timezone"] == "Asia/Dubai"


def test_a_missing_lane_is_flagged_with_its_reason(box):
    box.add("nolane", lane=None)
    t = by_name(SCH.collect(box), "nolane.timer")
    assert codes(t) == ["no-lane"] and t["lane"] is None
    assert "X-Model-Lane" in t["flags"][0]["text"]


def test_the_lane_note_is_read_and_never_flagged(box):
    box.add("noted", lane="subscription-1", note="+ api key check when an api/sdk session runs")
    box.add("plain", lane="subscription-1")
    box.add("only-note", lane=None, note="why there is no lane")
    data = SCH.collect(box)
    assert by_name(data, "noted.timer")["lane_note"] == "+ api key check when an api/sdk session runs"
    assert by_name(data, "noted.timer")["flags"] == []
    assert by_name(data, "plain.timer")["lane_note"] is None
    assert codes(by_name(data, "only-note.timer")) == ["no-lane"]   # a note does not stand in for the lane
    assert SCH.model_note(service_text("subscription-1", note="  ")) is None
    assert SCH.model_note("[Service]\nX-Model-Note=elsewhere\n") is None
    assert len(SCH.model_note(service_text("subscription-1", note="x" * 1000))) == SCH.NOTE_MAX


def test_an_unknown_lane_is_flagged(box):
    box.add("odd", lane="opus")
    t = by_name(SCH.collect(box), "odd.timer")
    assert codes(t) == ["bad-lane"] and "opus" in t["flags"][0]["text"]


def test_a_walled_job_s_system_unit_is_marked_and_not_compared_with_git(box):
    box.add("in-wall", link=False)
    box.timers[-1]["s_txt"] = box.timers[-1]["s_txt"].replace("[Unit]\n", "[Unit]\nX-Sala-Wall=job-ann-demo\n")
    box.system, box.listing = box.listing(), lambda scope="user": "[]"   # listed by the system manager only
    t = by_name(SCH.collect(box), "in-wall.timer")
    assert (t["scope"], t["walled"], codes(t)) == ("system", True, [])


def test_a_plain_file_is_flagged_not_a_symlink_into_git(box):
    box.add("loose", link=False)
    t = by_name(SCH.collect(box), "loose.timer")
    assert codes(t) == ["not-git", "not-git"]   # the service unit and the timer unit
    assert all("not a symlink into a git repo" in f["text"] for f in t["flags"])


def test_a_copy_identical_to_a_tracked_file_counts_as_in_git_and_links_it(box):
    # a provision script installs a table repo's unit files as byte-identical copies, not symlinks
    box.add("copied", link=False)
    track(box, "copied")
    t = by_name(SCH.collect(box), "copied.timer")
    assert t["flags"] == []
    assert t["links"]["service"] == "https://github.com/example-org/config-repo/blob/main/units/copied.service"
    assert t["links"]["timer"] == "https://github.com/example-org/config-repo/blob/main/units/copied.timer"


def test_a_repo_in_no_unit_repo_table_is_not_a_known_repo(box, monkeypatch):
    # no table (SALA_JOB_REPOS unset, no ~/.config/salamander/unit-repos.tsv): only ~/salamander and ~/stackshot are known,
    # so the same byte-identical copy (its script outside the repo) has no git source
    monkeypatch.delenv("SALA_JOB_REPOS")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(box.tmp / "config"))
    (box.tmp / "elsewhere.sh").write_text("#!/bin/sh\n")
    box.add("copied", link=False, script=str(box.tmp / "elsewhere.sh"))
    track(box, "copied")
    t = by_name(SCH.collect(box), "copied.timer")
    assert codes(t) == ["not-git", "not-git"]


def test_a_copy_that_differs_from_its_git_file_is_flagged_differs_from_git(box):
    box.add("drifted", link=False)
    track(box, "drifted", same=False)
    t = by_name(SCH.collect(box), "drifted.timer")
    assert codes(t) == ["git-differs", "git-differs"]   # the service unit and the timer unit
    assert all("differs from" in f["text"] and "units/drifted." in f["text"] for f in t["flags"])
    assert t["links"]["service"].endswith("/units/drifted.service")   # the row still links the file it was copied from
    assert SCH.collect(box)["counts"]["byReason"] == {"git-differs": 1}


def test_one_identical_source_among_several_same_named_files_is_enough(box):
    other = git_repo(box.tmp / "salamander", "git@github.com:example-org/salamander.git")
    box.add("twice", link=False)
    track(box, "twice")
    (other / "twice.timer").write_text("[Timer]\nOnBootSec=1\n")   # another repo has a different file of that name
    subprocess.run(["git", "-C", str(other), "add", "."], check=True)
    assert by_name(SCH.collect(box), "twice.timer")["flags"] == []


def test_a_copy_is_looked_up_in_the_repo_of_the_units_script_too(box):
    other = git_repo(box.tmp / "elsewhere-repo", "git@github.com:example-org/other.git")
    (other / "bin").mkdir()
    script = other / "bin" / "o.sh"
    script.write_text("#!/bin/bash\ntrue\n")
    box.add("scripted", link=False, script=str(script))
    for fn in ("scripted.service", "scripted.timer"):
        (other / fn).write_text((box.user / fn).read_text())
    subprocess.run(["git", "-C", str(other), "add", "."], check=True)
    t = by_name(SCH.collect(box), "scripted.timer")
    assert t["flags"] == [] and t["links"]["timer"] == "https://github.com/example-org/other/blob/main/scripted.timer"


def test_a_plain_file_with_no_git_source_keeps_not_in_git(box):
    box.add("orphan", link=False)
    (box.repo / "units" / "unrelated.service").write_text("x")   # a tracked file of another name is no source
    subprocess.run(["git", "-C", str(box.repo), "add", "units"], check=True)
    assert codes(by_name(SCH.collect(box), "orphan.timer")) == ["not-git", "not-git"]


def test_a_symlink_to_a_file_outside_git_is_flagged(box):
    target = box.tmp / "elsewhere"
    target.mkdir()
    (target / "o.service").write_text(service_text("subscription-1"))
    (target / "o.timer").write_text(timer_text())
    for n in ("o.service", "o.timer"):
        (box.user / n).symlink_to(target / n)
    box.timers.append({"name": "o", "svc": "o.service", "tmr": "o.timer", "s_txt": service_text("subscription-1", project="projects/demo"), "t_txt": timer_text(), "script": box.script("o.sh"),
                       "result": "success", "active": "inactive", "status": "0", "next": NEXT, "last": LAST, "description": "", "started": True, "first": ""})
    t = by_name(SCH.collect(box), "o.timer")
    assert codes(t) == ["not-git", "not-git"] and "not in a git repo" in t["flags"][0]["text"]


def test_a_unit_rendered_from_a_template_is_not_loose(box):
    # stackshot's install.sh writes the unit and says so on line 1; the template lives in the stackshot checkout
    ss = git_repo(box.tmp / "stackshot", "git@github.com:example-org/stackshot.git")
    (ss / "units").mkdir()
    (ss / "units" / "stackshot-x.service.in").write_text("tmpl")
    box.add("stackshot-x", link=False, rendered=MARKER, lane="subscription-1")
    t = by_name(SCH.collect(box, render_roots=[str(ss)]), "stackshot-x.timer")
    assert t["flags"] == []
    assert t["rendered"]["service"] == {"template": "units/stackshot-x.service.in",
                                        "link": "https://github.com/example-org/stackshot/blob/main/units/stackshot-x.service.in"}


def test_a_rendered_marker_with_no_template_found_is_still_not_loose(box):
    box.add("stackshot-y", link=False, rendered=MARKER.replace("x.service", "y.service"))
    t = by_name(SCH.collect(box, render_roots=[str(box.tmp / "nowhere")]), "stackshot-y.timer")
    assert "not-git" not in codes(t)
    assert t["rendered"]["service"] == {"template": "units/stackshot-y.service.in", "link": None}


def test_only_the_first_line_counts_as_the_marker(box):
    box.add("fake", link=False, rendered="# just a comment\n" + MARKER)
    assert codes(by_name(SCH.collect(box), "fake.timer")) == ["not-git", "not-git"]


def test_a_failed_last_run_is_flagged(box):
    box.add("bad", result="exit-code", status="2", active="failed")
    t = by_name(SCH.collect(box), "bad.timer")
    assert codes(t) == ["failed"]
    assert t["result"]["state"] == "failed" and "exit-code" in t["flags"][0]["text"] and "2" in t["flags"][0]["text"]


def test_a_service_that_never_ran_or_runs_now_is_not_failed(box):
    box.add("fresh", started=False, last=0)
    box.add("busy", active="activating")
    data = SCH.collect(box)
    assert by_name(data, "fresh.timer")["result"]["state"] == "never" and by_name(data, "fresh.timer")["flags"] == []
    assert by_name(data, "fresh.timer")["last"] is None
    assert by_name(data, "busy.timer")["result"]["state"] == "running"


@pytest.mark.parametrize("lines,result", [
    ([("old", "systemd", "Finished a.service."), ("prior", "systemd", "busy.service: Failed with result 'exit-code'."), ("now", "systemd", "Starting busy.service...")], "failed"),
    ([("prior", "systemd", "Finished a.service."), ("now", "systemd", "Starting busy.service...")], "ok"),
    ([("now", "systemd", "Starting busy.service...")], None),
    ([("old", "systemd", "Finished a.service."), ("prior", "sh", "a line with no end")], None),   # an end the journal does not show: no older run stands for it
])
def test_a_running_service_carries_its_last_finished_run_from_the_journal(box, lines, result):
    box.add("busy", active="activating")
    box.entries["busy.service"] = lines
    t = by_name(SCH.collect(box), "busy.timer")
    assert t["result"]["state"] == "running"
    assert (t["previous"] and t["previous"]["result"]) == result


def test_a_timer_with_no_last_run_on_record_is_never_failed_and_says_so(box):
    box.add("weekly", started=False, last=0)
    t = by_name(SCH.collect(box), "weekly.timer")
    assert t["result"] == {"state": "never", "text": "not yet run since boot"}
    assert t["last"] is None and t["flags"] == []   # never a failed flag, never counted as failed
    assert SCH.NEVER_TEXT == "not yet run since boot"


def test_the_last_run_of_a_timer_a_boot_cleared_comes_from_its_last_trigger_or_the_journal(box):
    box.add("persistent", started=False, last=0)
    box.add("journaled", started=False, last=0)
    box.add("neither", started=False, last=0)
    box.trigger["persistent.timer"] = LAST
    box.journal["journaled.service"] = LAST - 3600
    data = SCH.collect(box)
    p, j, n = (by_name(data, f"{x}.timer") for x in ("persistent", "journaled", "neither"))
    assert p["last"]["epoch"] == int(LAST) and p["result"]["state"] == "ok" and p["flags"] == []
    assert j["last"]["epoch"] == int(LAST - 3600) and j["result"] == {"state": "ok", "text": "success"} and j["flags"] == []
    assert n["last"] is None and n["result"]["state"] == "never"
    asked = [c for c in box.calls if c[0] == "journalctl"]
    assert {c[c.index("-u") + 1] for c in asked} == {"journaled.service", "neither.service"}   # the journal only for a job with no other time
    assert all("--user" in c for c in asked)


def test_a_service_that_ran_since_boot_does_not_ask_the_journal(box):
    box.add("fresh")
    SCH.collect(box)
    assert not [c for c in box.calls if c[0] == "journalctl"]


def test_a_failed_timer_stays_failed_whatever_its_last_run(box):
    box.add("bad", result="exit-code", status="1", active="failed", started=False, last=0)
    box.trigger["bad.timer"] = LAST
    t = by_name(SCH.collect(box), "bad.timer")
    assert t["result"]["state"] == "failed" and codes(t) == ["failed"]


def test_journal_last_reads_the_newest_entry_time():
    def ok(argv):
        return 0, '{"MESSAGE":"x","__REALTIME_TIMESTAMP":"1793131204432065"}\n'
    assert SCH.journal_last("system", ok, "a.service") == 1793131204.432065
    assert SCH.journal_last("system", lambda argv: (0, ""), "a.service") is None
    assert SCH.journal_last("system", lambda argv: (1, ""), "a.service") is None
    assert SCH.journal_last("system", lambda argv: (0, "not json"), "a.service") is None
    assert SCH.journal_last("system", ok, "") is None
    seen = []
    SCH.journal_last("user", lambda argv: seen.append(argv) or (0, ""), "a.service")
    SCH.journal_last("system", lambda argv: seen.append(argv) or (0, ""), "a.service")
    assert "--user" in seen[0] and "--user" not in seen[1]


def test_packaged_units_in_either_scope_are_left_out_and_counted(box):
    # two of ours with no lane (one per scope: the system one lives in /etc, which no package ships) and one package unit per scope
    for n in ("ours", "pkg-user", "ours-sys", "pkg-sys"):
        box.add(n, lane=None)
    box.system = box.listing()

    def run(argv):
        rc, out = box(argv)
        user = "--user" in argv
        if "list-timers" in argv and rc == 0:
            keep = {"ours.timer", "pkg-user.timer"} if user else {"ours-sys.timer", "pkg-sys.timer"}
            return rc, json.dumps([r for r in json.loads(out) if r["unit"] in keep])
        if "show" in argv:
            out = (out.replace(f"{box.user}/pkg-user", "/usr/lib/systemd/user/pkg-user")
                      .replace(f"{box.user}/pkg-sys", "/lib/systemd/system/pkg-sys")
                      .replace(f"{box.user}/ours-sys", "/etc/systemd/system/ours-sys"))
        return rc, out
    data = SCH.collect(run)
    assert sorted((t["scope"], t["name"]) for t in data["timers"]) == [("system", "ours-sys.timer"), ("user", "ours.timer")]
    assert all("no-lane" in codes(t) for t in data["timers"]) and not any("packaged" in t for t in data["timers"])
    assert data["counts"]["packaged"] == 2   # the page says "2 packaged system timers hidden"
    assert data["counts"]["timers"] == 2 and data["counts"]["flagged"] == 2 and data["counts"]["byReason"]["no-lane"] == 2   # only our own jobs are counted
    assert not [c for c in box.calls if c[0] == "systemctl" and "cat" in c and any(u.startswith("pkg-") for u in c)]   # a hidden unit is not read further


def test_counts_by_reason(box):
    box.add("ok1")
    box.add("nolane", lane=None)
    box.add("bad", result="signal", active="failed", status="9")
    box.add("loose", link=False)
    box.cron = "0 5 * * * /usr/bin/true\n"
    c = SCH.collect(box)["counts"]
    assert c["timers"] == 4 and c["cron"] == 1 and c["flagged"] == 4
    assert c["byReason"] == {"cron": 1, "failed": 1, "no-lane": 1, "not-git": 1}   # a timer counts once per reason, though loose has two loose unit files


def test_unreadable_system_scope_is_left_out_and_said(box):
    box.add("u")
    data = SCH.collect(box)
    assert data["scopes"] == {"user": True, "system": False}
    assert all(t["scope"] == "user" for t in data["timers"])


def test_system_timers_are_read_when_readable_and_a_packaged_one_is_left_out(box):
    box.add("u")
    box.add("pkg")
    box.add("ours-sys")
    box.system = box.listing()

    def run(argv):
        rc, out = box(argv)
        user = "--user" in argv
        if "list-timers" in argv and rc == 0:
            keep = {"u.timer"} if user else {"pkg.timer", "ours-sys.timer"}
            return rc, json.dumps([r for r in json.loads(out) if r["unit"] in keep])
        if "show" in argv and not user:   # the system scope's pkg is a package file, ours-sys lives in /etc
            out = out.replace(f"{box.user}/pkg", "/usr/lib/systemd/system/pkg").replace(f"{box.user}/ours-sys", "/etc/systemd/system/ours-sys")
        return rc, out
    data = SCH.collect(run)
    assert data["scopes"]["system"] is True
    assert [(t["scope"], t["name"]) for t in data["timers"]] == [("user", "u.timer"), ("system", "ours-sys.timer")]
    assert data["counts"]["packaged"] == 1 and data["counts"]["timers"] == 2
    assert next(c for c in box.calls if c[:2] == ["systemctl", "list-timers"] and "--user" not in c)   # asked without --user


# ---- cron -------------------------------------------------------------------------------------------------------------

def test_cron_lines_are_flagged_and_environment_lines_skipped():
    text = ("# a comment\nMAILTO=\n\nPATH=/usr/bin\n* * * * * GIT_SSH_COMMAND='ssh -o BatchMode=yes' /usr/bin/git -C /x fetch\n"
            "@reboot /home/alex/boot.sh\n7 3 * * 1  /bin/echo hi  # c\n")
    jobs = SCH.parse_crontab(text)
    assert [j["schedule"] for j in jobs] == ["* * * * *", "@reboot", "7 3 * * 1"]
    assert jobs[0]["command"].startswith("GIT_SSH_COMMAND=")
    assert all(j["flags"] == [{"code": "cron", "text": "cron: move to a timer"}] for j in jobs)


def test_a_secret_on_a_cron_line_is_starred():
    jobs = SCH.parse_crontab("0 * * * * GH_TOKEN=ghp_abc123 API_KEY=sk-live-1 /usr/bin/job --user me\n")
    assert "ghp_abc123" not in jobs[0]["command"] and "sk-live-1" not in jobs[0]["command"]
    assert "GH_TOKEN=***" in jobs[0]["command"] and "/usr/bin/job --user me" in jobs[0]["command"]


@pytest.mark.parametrize("text", ["DB_PASS=zz-pass-1", "MYSQL_PWD=zz-pwd-2 mysqldump", "smtp_pass='zz quoted 3'",
                                  'export APP.DB_PWD="zz quoted 4"', "run --env=DB_PASS=zz-pass-5"])
def test_a_pass_or_pwd_variable_is_starred(text):
    out = SCH.redact(text)
    assert "zz" not in out and "***" in out, out


@pytest.mark.parametrize("text", ["PWD=/srv/demo OLDPWD=/srv/old make", "BYPASS_CACHE=1 COMPASS=north run", "BY_PASSES=2 run"])
def test_a_working_directory_or_a_word_holding_pass_is_left_as_it_is(text):
    assert SCH.redact(text) == text


def test_no_crontab_is_an_empty_list(box):
    box.add("u")
    data = SCH.collect(box)
    assert data["cron"] == []


def test_the_crontab_is_part_of_the_collection(box):
    box.cron = "# c\n*/5 * * * * /usr/bin/true\n"
    data = SCH.collect(box)
    assert len(data["cron"]) == 1 and data["cron"][0]["flags"][0]["code"] == "cron"
    assert data["counts"]["byReason"] == {"cron": 1}


# ---- the route and the page -------------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings))


def wait_reading(client, path="/api/schedules"):
    """The answer once no background read is running (swr.py serves the last reading at once and reads behind it)."""
    for _ in range(250):
        got = client.get(path).json()
        if not got.get("refreshing"):
            return got
        time.sleep(0.02)
    raise AssertionError("the read never landed")


def test_the_api_returns_what_the_collector_returns(client, monkeypatch):
    answer = {"generated": SCH.zone_time(NEXT), "timezone": "Asia/Dubai", "timers": [], "cron": [],
              "counts": {"timers": 0, "cron": 0, "flagged": 0, "byReason": {}}, "scopes": {"user": True, "system": False}}
    monkeypatch.setattr(SCH, "collect", lambda *a, **k: answer)
    with client:
        r = client.get("/api/schedules")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        got = wait_reading(client)
    assert {k: v for k, v in got.items() if k != "fetchedAt"} == answer and isinstance(got["fetchedAt"], int)   # the reading carries its age
    assert set(got) >= {"generated", "timers", "cron", "counts"}


# ---- one `systemctl cat` for all the units --------------------------------------------------------------------------------

def cat_calls(box):
    return [c for c in box.calls if c[0] == "systemctl" and "cat" in c]


def solo(box):
    """A runner that answers a `cat` of several units with a failure, so that every unit is asked alone (what the collector did before)."""
    def run(argv):
        if argv[0] == "systemctl" and "cat" in argv and len([a for a in argv[argv.index("cat") + 1:] if not a.startswith("-")]) > 1:
            return 1, ""
        return box(argv)
    return run


def test_the_unit_files_are_read_with_one_cat_per_scope_not_one_per_unit(box):
    for n in ("a", "b", "c", "d"):
        box.add(n)
    data = SCH.collect(box, now=NEXT)
    asked = cat_calls(box)
    assert len(data["timers"]) == 4 and len(asked) == 1, asked   # eight unit files, one call
    assert asked[0][:4] == ["systemctl", "--user", "cat", "--no-pager"] and sorted(asked[0][4:]) == \
        ["a.service", "a.timer", "b.service", "b.timer", "c.service", "c.timer", "d.service", "d.timer"]


@pytest.fixture
def pinned_zone():
    """The box's own zone is Etc/UTC and the shown zone is Asia/Dubai, whatever the machine running the test is set to: a timer's
    OnCalendar time is read in the box's zone (plain_schedule asks libc, which TZ steers after tzset) and shown in SALA_TZ's."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SALA_TZ", "Asia/Dubai")
        mp.setenv("TZ", "Etc/UTC")
        time.tzset()
        try:
            yield
        finally:
            mp.undo()
            time.tzset()


def test_a_batched_cat_gives_the_same_rows_as_one_cat_per_unit(box, pinned_zone):
    box.add("lane-a", lane="bedrock", note="a note", project="projects/x", sched="OnCalendar=Mon *-*-* 04:40:00")
    box.add("lane-b", lane="none", sched="OnUnitActiveSec=5min")
    box.add("loose", link=False, lane=None, project=None)
    box.add("rendered", link=False, rendered=MARKER)
    box.dropin["lane-a.service"] = "[Service]\nEnvironment=X=1\n"
    box.dropin["loose.timer"] = "[Timer]\nOnCalendar=*-*-* 11:11:11\n"
    batched = SCH.collect(box, now=NEXT)
    box.calls.clear()
    alone = SCH.collect(solo(box), now=NEXT)
    assert batched == alone and len(batched["timers"]) == 4
    assert len(cat_calls(box)) == 8   # each unit alone (the batch was refused before it reached the box): what ran before
    assert by_name(batched, "lane-a.timer")["lane"] == "bedrock" and by_name(batched, "lane-a.timer")["lane_note"] == "a note"
    assert by_name(batched, "lane-b.timer")["plain"] == "every 5 min" and by_name(batched, "loose.timer")["lane"] is None
    assert by_name(batched, "lane-a.timer")["plain"] == "every Monday at 08:40"   # 04:40 UTC in the pinned zone


def test_a_unit_the_batch_does_not_return_is_asked_alone_and_the_others_keep_their_text(box):
    for n in ("a", "b", "c"):
        box.add(n, lane="bedrock", project=f"projects/{n}")
    box.missing = {"b.service"}   # systemctl skips it, exits 1, and prints the others
    data = SCH.collect(box, now=NEXT)
    asked = cat_calls(box)
    assert [len(c) - 4 for c in asked] == [6, 1] and asked[1][-1] == "b.service", asked   # the batch of six, then the one missing
    assert [by_name(data, f"{n}.timer")["lane"] for n in "abc"] == ["bedrock", None, "bedrock"]
    assert [by_name(data, f"{n}.timer")["project"] for n in "abc"] == ["projects/a", None, "projects/c"]
    assert "no-lane" in codes(by_name(data, "b.timer")) and "no-lane" not in codes(by_name(data, "a.timer"))


def test_split_cat_cuts_the_output_at_each_units_own_header():
    out = ("# /u/a.service\n[Unit]\nX-Model-Lane=api\n\n[Service]\nExecStart=/bin/a\n"
           "\n# /u/a.service.d/10-x.conf\n[Service]\nEnvironment=A=1\n"                    # a drop-in's header is not a new unit
           "\n# /u/b.timer -> /repo/b.timer\n[Timer]\nOnCalendar=daily\n"                  # a symlink's header says where it goes
           "\n# /u/c.service\n[Unit]\n# /u/b.timer\nX-Model-Lane=none\n")                 # a comment in a unit that looks like another header
    got = SCH.split_cat(out, [("a.service", "/u/a.service"), ("b.timer", "/u/b.timer"), ("c.service", "/u/c.service")])
    assert list(got) == ["a.service", "b.timer", "c.service"]
    assert got["a.service"] == "# /u/a.service\n[Unit]\nX-Model-Lane=api\n\n[Service]\nExecStart=/bin/a\n\n# /u/a.service.d/10-x.conf\n[Service]\nEnvironment=A=1\n"
    assert got["b.timer"] == "# /u/b.timer -> /repo/b.timer\n[Timer]\nOnCalendar=daily\n"
    assert got["c.service"] == "# /u/c.service\n[Unit]\n# /u/b.timer\nX-Model-Lane=none\n"
    assert SCH.model_lane(got["a.service"]) == "api" and SCH.timer_schedule(got["b.timer"], {}) == ["OnCalendar=daily"]
    assert SCH.model_lane(got["c.service"]) == "none"


def test_split_cat_leaves_out_a_unit_with_no_header():
    out = "# /u/a.service\n[Unit]\nX-Model-Lane=api\n\n# /u/c.service\n[Unit]\nX-Model-Lane=none\n"
    got = SCH.split_cat(out, [("a.service", "/u/a.service"), ("b.service", "/u/b.service"), ("c.service", "/u/c.service")])
    assert sorted(got) == ["a.service", "c.service"] and "b.service" not in got
    assert SCH.split_cat("", [("a.service", "/u/a.service")]) == {}


def test_cat_units_asks_alone_for_a_unit_without_a_file_or_sharing_one():
    calls = []

    def run(argv):
        calls.append(argv)
        names = argv[argv.index("cat") + 2:]
        if len(names) > 1:
            return 0, "\n".join(f"# /u/{n}\n[Unit]\nDescription={n}\n" for n in names)
        return 0, f"text of {names[0]}"
    wanted = [("a.service", "/u/a.service"), ("b.service", "/u/a.service"), ("c.service", ""), ("d.service", "/u/d.service"), ("a.service", "/u/a.service")]
    got = SCH.cat_units(["systemctl"], wanted, run)
    assert got == {"a.service": "# /u/a.service\n[Unit]\nDescription=a.service\n", "d.service": "# /u/d.service\n[Unit]\nDescription=d.service\n",
                   "b.service": "text of b.service", "c.service": "text of c.service"}
    # one batch for the units that have a file of their own (a unit named twice once); b shares a's file and c has none: alone
    assert calls == [["systemctl", "cat", "--no-pager", "a.service", "d.service"], ["systemctl", "cat", "--no-pager", "b.service"],
                     ["systemctl", "cat", "--no-pager", "c.service"]]


def test_a_box_without_systemd_or_cron_gives_empty_lists():
    data = SCH.collect(lambda argv: (127, ""))
    assert data["timers"] == [] and data["cron"] == [] and data["scopes"] == {"user": False, "system": False}
    assert data["counts"] == {"timers": 0, "cron": 0, "packaged": 0, "flagged": 0, "byReason": {}}


def test_the_prefs_no_longer_know_the_schedule_keys(client):
    got = client.get("/api/prefs").json()
    assert "scheduleOrder" not in got and "scheduleFolded" not in got   # the table is sorted by heading; nothing of it is saved
    assert client.put("/api/prefs", json={"scheduleOrder": ["sala"]}).status_code == 400


def test_times_are_in_the_zone_of_SALA_TZ_and_in_local_time_when_it_is_unset(monkeypatch):
    """No zone is built in. conftest sets Asia/Dubai; another zone gives its own times and label; with none set the machine's own zone
    (TZ here) is used and the label is that zone's."""
    monkeypatch.setenv("SALA_TZ", "Europe/Berlin")
    t = SCH.zone_time(NEXT)   # 2026-10-28 00:00 UTC
    assert t["iso"] == "2026-10-28T01:00:00+01:00" and t["text"] == "Wed Oct 28th 01:00 CET"
    assert SCH.plain_schedule(["OnCalendar=*-*-* 00:00:00"], tz=UTC, now=NEXT) == "every day at 01:00"
    monkeypatch.delenv("SALA_TZ")
    monkeypatch.setenv("TZ", "America/New_York")
    t = SCH.zone_time(NEXT)
    assert t["iso"] == "2026-10-27T20:00:00-04:00" and t["text"] == "Tue Oct 27th 20:00 EDT"
    assert SCH.plain_schedule(["OnCalendar=*-*-* 00:00:00"], tz=UTC, now=NEXT) == "every day at 20:00"
    assert "+04" not in json.dumps(t)


# ---- the two languages --------------------------------------------------------------------------------------------------

def test_the_api_row_carries_the_schedule_as_data_and_the_owners_korean_description(box, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(box.tmp / "xdg"))
    (box.tmp / "xdg" / "salamander").mkdir(parents=True)
    (box.tmp / "xdg" / "salamander" / "job-descriptions.ko.tsv").write_text("told\tin korean\n", encoding="utf-8")
    box.add("told")
    box.add("untold")
    data = SCH.collect(box, now=NEXT)
    assert [by_name(data, n)["summary_ko"] for n in ("told.timer", "untold.timer")] == ["in korean", None]
    assert by_name(data, "told.timer")["plain_parts"][0]["kind"] == "days"


# ---- one failed run between good ones -----------------------------------------------------------------------------------------

def _runs(path, *results, at):
    """The job's record file: `results` oldest first, five minutes apart, the last one ending at `at`."""
    path.mkdir(exist_ok=True)
    rows = [{"v": 1, "job": "flaky", "start": at - 300 * (len(results) - i), "end": at - 300 * (len(results) - i) + 2, "result": r, "exit": int(r == "failed")}
            for i, r in enumerate(results)]
    (path / "flaky.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


@pytest.mark.parametrize("marker, retrying", [
    ("retrying", True),
    (None, False),                      # no retry was scheduled, or it failed too and the failure is posted
    ("", False),                        # posted: the marker stays, without `retrying`
    ("unsent\trefused", False),
], ids=["waiting", "no marker", "posted", "unsent"])
def test_a_failed_run_reads_as_a_retry_only_while_its_retry_waits(box, tmp_path, marker, retrying):
    box.add("flaky", result="exit-code", status="1", active="failed")
    _runs(tmp_path / "job-runs", "ok", "failed", at=float(NEXT - 300))
    if marker is not None:
        (tmp_path / "failed").mkdir()
        (tmp_path / "failed" / "flaky.service").write_text("\t".join(f for f in ("2026-01-01T00:00:00Z", "team/demo", marker) if f) + "\n")
    t = by_name(SCH.collect(box, now=float(NEXT - 300), runs_dir=tmp_path / "job-runs"), "flaky.timer")
    assert t["record"]["result"] == ("retry" if retrying else "failed")
    assert ("failed" in codes(t)) is not retrying
