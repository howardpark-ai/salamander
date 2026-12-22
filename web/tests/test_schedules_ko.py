"""The Schedules tab in Korean: the time column and the description column.

The server sends each schedule as English words (`plain`) and as data (`plain_parts`); static/schedules-words.js words the data in
Korean. What a wrong answer costs: a schedule that reads as another one, English left in the Korean table, or the English page
changed. Every shape of timer a live list holds is read by the server here and worded in node by the page's own script. The Korean
expected is built from the table, so this file holds none.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from i18n_node import STATIC, prelude
from sala_web import schedules as SCH

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
REPO = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 10, 6, 0, tzinfo=timezone.utc).timestamp()
_SRC = (STATIC / "i18n-ko.js").read_text()
KO = json.loads(_SRC[_SRC.index("{", _SRC.index("window.")):_SRC.rindex("}") + 1])


def ko(key: str, **values) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values[m.group(1)]), KO["sch." + key])


def day(*numbers: int) -> str:
    """The short Korean weekday names, 0 = Monday, joined as the page joins them."""
    names = [chr(c) for c in (0xC6D4, 0xD654, 0xC218, 0xBAA9, 0xAE08, 0xD1A0, 0xC77C)]
    return chr(0xB7).join(names[n] for n in numbers)


def weekday(n: int) -> str:
    """The full name, for a job of one day a week."""
    return day(n) + chr(0xC694) + chr(0xC77C)


def run_words(program: str, lang: str = "ko"):
    src = prelude(lang) + (STATIC / "schedules-words.js").read_text() + "\n" + program
    return json.loads(subprocess.run([NODE, "-"], input=src, capture_output=True, text=True, check=True, timeout=60).stdout)


def at(words: str, marks: str) -> str:
    return f"{words} ({marks})"


def minutes(n):
    return ko("p.span.min", n=n)


def boot(every_key, n, first_min):
    return ko("p.first", words=ko(every_key, n=n), span=minutes(first_min))


def korean_date(year: int, month: int, mday: int) -> str:
    """"2026\uB144 12\uC6D4 22\uC77C", as Intl writes a long date."""
    return f"{year}{chr(0xB144)} {month}{chr(0xC6D4)} {mday}{chr(0xC77C)}"


# (the timer's On... lines, the English the server has always sent, the Korean the page shows)
SHAPES = [
    (["OnBootSec=5min", "OnUnitActiveSec=3min"], "every 3 min, first 5 min after boot", boot("p.every.min", 3, 5)),
    (["OnBootSec=2min", "OnUnitActiveSec=1min"], "every minute, first 2 min after boot", boot("p.every.min", 1, 2)),
    (["OnBootSec=20s", "OnUnitActiveSec=20s"], "every 20 sec, first 20 sec after boot",
     ko("p.first", words=ko("p.every.sec", n=20), span=ko("p.span.sec", n=20))),
    (["OnBootSec=10min", "OnUnitActiveSec=3d"], "every 3 days, first 10 min after boot", boot("p.every.day", 3, 10)),
    (["OnCalendar=*-*-* *:*:00"], "every minute", ko("p.every.min", n=1)),
    (["OnCalendar=*-*-* *:*:07"], "every minute, at :07", at(ko("p.every.min", n=1), ":07")),
    (["OnCalendar=*:0/5"], "every 5 min", ko("p.every.min", n=5)),
    (["OnCalendar=*:0/10"], "every 10 min", ko("p.every.min", n=10)),
    (["OnCalendar=*-*-* *:00,30:00"], "every 30 min, at :00 and :30", at(ko("p.every.min", n=30), ":00, :30")),
    (["OnCalendar=hourly"], "every hour", ko("p.hourly")),
    (["OnCalendar=hourly Asia/Seoul"], "every hour", ko("p.hourly")),
    (["OnCalendar=*-*-* *:15:00"], "every hour at :15", ko("p.hourlyAt", at=":15")),
    (["OnCalendar=*-*-* 04:00:00 Asia/Seoul"], "every day at 04:00", ko("p.daily", times="04:00")),
    (["OnCalendar=*-*-* 20:20:00 UTC"], "every day at 05:20", ko("p.daily", times="05:20")),
    ([f"OnCalendar=*-*-* {h}:00:00 Asia/Seoul" for h in (10, 12, 14)],
     "every day at 10:00; every day at 12:00; every day at 14:00", ko("p.daily", times="10:00, 12:00, 14:00")),
    (["OnCalendar=*-*-* 06:00:00 UTC", "OnCalendar=*-*-* 08:00:00 Asia/Seoul"],
     "every day at 15:00; every day at 08:00", ko("p.daily", times="08:00, 15:00")),
    (["OnCalendar=*-*-* 20:30:00 UTC", "OnCalendar=Wed *-*-* 22:00:00 UTC"],
     "every day at 05:30; every Thursday at 07:00", ko("p.daily", times="05:30") + "; " + ko("p.weekly", days=weekday(3), times="07:00")),
    (["OnCalendar=Sat *-*-* 19:10:00 UTC"], "every Sunday at 04:10", ko("p.weekly", days=weekday(6), times="04:10")),
    (["OnCalendar=Mon *-*-* 09:00:00 Asia/Seoul"], "every Monday at 09:00", ko("p.weekly", days=weekday(0), times="09:00")),
    (["OnCalendar=Mon,Thu *-*-* 09:00:00 Asia/Seoul"], "every Mon and Thu at 09:00", ko("p.weekly", days=day(0, 3), times="09:00")),
    (["OnCalendar=Mon..Fri *-*-* 09:00:00 Asia/Seoul"], "every weekday at 09:00", ko("p.weekdays", times="09:00")),
    (["OnCalendar=Sat,Sun *-*-* 09:00:00 Asia/Seoul"], "every Saturday and Sunday at 09:00", ko("p.weekend", times="09:00")),
    (["OnCalendar=*-*-01 01:00:00 UTC"], "on the 1st of every month at 10:00", ko("p.monthly", day=1, times="10:00")),
    (["OnCalendar=*-*-* 02,08,14,20:10:00 UTC"], "every day at 05:10, 11:10, 17:10 and 23:10",
     ko("p.daily", times="05:10, 11:10, 17:10, 23:10")),
    (["OnCalendar=*-*-03/3 08:40:00 Asia/Seoul"], "every 3 days of the month from the 3rd at 08:40",
     ko("p.monthStep", day=3, n=3, times="08:40")),
    (["OnCalendar=*-*-* 0/6:15:00"], "every 6 hours at :15", at(ko("p.every.hour", n=6), ":15")),
    (["OnBootSec=5min"], "once, 5 min after boot", ko("p.once", span=minutes(5))),
    (["OnUnitInactiveSec=30s"], "30 sec after each run ends", ko("p.afterRun", span=ko("p.span.sec", n=30))),
    (["OnCalendar=2026-12-22 12:00:00 UTC"], "once, on Dec 22nd 2026 at 21:00",
     ko("p.date", date=korean_date(2026, 12, 22), time="21:00")),
    (["OnStartupSec=5min"], "once, 5 min after start", ko("p.onceStart", span=minutes(5))),
    (["OnActiveSec=10min", "OnUnitActiveSec=3d"], "every 3 days, first 10 min after start",
     ko("p.firstStart", words=ko("p.every.day", n=3), span=minutes(10))),
    (["OnCalendar=quarterly"], "OnCalendar=quarterly", "OnCalendar=quarterly"),
]


def rows(monkeypatch) -> list[dict]:
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    out = []
    for lines, _, _ in SHAPES:
        plain, parts = SCH.read_schedule(lines, tz=timezone.utc, now=NOW)
        out.append({"plain": plain, "plain_parts": parts})
    return out


@needs_node
def test_every_shape_of_timer_reads_in_korean_and_the_english_is_unchanged(monkeypatch):
    data = rows(monkeypatch)
    assert [r["plain"] for r in data] == [english for _, english, _ in SHAPES]
    call = f"console.log(JSON.stringify({json.dumps(data)}.map(scheduleWords.schedule)));"
    assert run_words(call) == [korean for _, _, korean in SHAPES]
    assert run_words(call, "en") == [english for _, english, _ in SHAPES]


@needs_node
def test_a_run_time_and_a_result_read_in_korean(monkeypatch):
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    times = [SCH.zone_time(NOW + days * 86400, NOW) for days in (0, 1, -1, 30)]
    results = [{"state": "running", "text": "running now"}, {"state": "never", "text": SCH.NEVER_TEXT},
               {"state": "failed", "text": "failed: exit-code, exit status 1"}]
    got = run_words(f"console.log(JSON.stringify([{json.dumps(times)}.map(scheduleWords.time), {json.dumps(results)}.map(scheduleWords.result)]));")
    saturday = "1" + chr(0xC6D4) + " 9" + chr(0xC77C) + " (" + day(5) + ") 15:00"
    assert got[0] == [ko("t.today", time="15:00"), ko("t.tomorrow", time="15:00"), ko("t.yesterday", time="15:00"), saturday]
    assert got[1] == [ko("res.running"), ko("when.never"), ko("res.failed", reason="exit-code, " + ko("res.exit", n=1))]


@needs_node
def test_the_description_is_the_owners_korean_else_the_shipped_jobs_else_the_english():
    jobs = [{"name": "sala-watch.timer", "summary": "english", "summary_ko": "the owner's words"},
            {"name": "sala-watch.timer", "summary": "english", "summary_ko": None},
            {"name": "somebody-elses.timer", "summary": "english", "summary_ko": None},
            {"name": "constructor.timer", "summary": "english"}]
    call = f"console.log(JSON.stringify({json.dumps(jobs)}.map(scheduleWords.description)));"
    assert run_words(call) == ["the owner's words", ko("job.watch"), "english", "english"]
    assert run_words(call, "en") == ["english"] * 4


@needs_node
def test_every_timer_this_repo_ships_has_a_korean_description():
    shipped = sorted(p.stem for d in ("systemd", "contrib/briefing/systemd") for p in (REPO / d).glob("*.timer"))
    assert shipped
    jobs = [{"name": n + ".timer", "summary": ""} for n in shipped]
    got = run_words(f"console.log(JSON.stringify({json.dumps(jobs)}.map(scheduleWords.description)));")
    assert [n for n, words in zip(shipped, got) if not words] == []


def test_the_owners_korean_descriptions_are_read_from_sala_s_config_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert SCH.ko_descriptions() == {}   # no file
    (tmp_path / "salamander").mkdir()
    path = tmp_path / "salamander" / "job-descriptions.ko.tsv"
    path.write_text("# a comment\nfirst-job\tone\r\nsecond-job.timer\t two \n\nno-text\t\nno-tab here\n", encoding="utf-8")
    assert SCH.ko_descriptions() == {"first-job": "one", "second-job": "two"}
    path.write_bytes(b"first-job\t\xff\n")
    assert SCH.ko_descriptions() == {}
