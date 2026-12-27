"""lib/machinehealth.py (the readings, the gap rule, the overload rule, whom it asks) and what GET /api/machines says of them.

What a wrong answer costs: a sleeping machine drawn as idle, a restart drawn as a spike, a busy machine called overloaded, an overloaded
one called fine, or a figure from WSL read as the whole Windows machine's. Every name here is made up and lives in a temporary folder.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from machines_world import settings, world

LIB = Path(__file__).resolve().parents[2] / "lib" / "machinehealth.py"


def load():
    spec = importlib.util.spec_from_file_location("sala_lib_machinehealth", LIB)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sala_lib_machinehealth"] = mod
    spec.loader.exec_module(mod)
    return mod


H = load()
MEMINFO = "MemTotal: 1000 kB\nMemAvailable: 250 kB\n"


def reading(busy=0, idle=0, cpu_us=0, mem_us=0, boot="boot-1", release="6.0.0-generic", psi=True):
    text = f"{boot}\n{release}\ncpu {busy} 0 0 {idle} 0 0 0 0 0 0\n{MEMINFO}"
    if psi:
        text += f"psi-cpu some avg10=0.00 avg60=0.00 avg300=0.00 total={cpu_us}\npsi-cpu full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
        text += f"psi-mem some avg10=0.00 avg60=0.00 avg300=0.00 total=999999999\npsi-mem full avg10=0.00 avg60=0.00 avg300=0.00 total={mem_us}\n"
    return text


def test_a_point_is_the_interval_between_two_readings():
    a = H.parse(reading(busy=100, idle=100), 1000)
    b = H.parse(reading(busy=190, idle=110, cpu_us=180_000_000, mem_us=30_000_000), 1300)
    assert H.point(a, b) == [1300, 90.0, 60.0, 75.0, 10.0]


def test_no_point_where_there_is_nothing_to_say():
    a = H.parse(reading(busy=100, idle=100), 1000)
    assert H.point(None, a) is None                                                          # the first reading
    assert H.point(a, H.parse(reading(busy=200, idle=200, boot="boot-2"), 1300)) is None      # restarted
    assert H.point(a, H.parse(reading(busy=200, idle=200), 1000 + H.MAX_STEP_S + 1)) is None  # asleep or not reached
    bare = H.parse(reading(busy=200, idle=200, psi=False), 1300)
    assert H.point(a, bare)[2::2] == [None, None]                                            # no PSI: not measured, not zero


def test_the_side_is_wsl_on_a_wsl_kernel_and_a_non_linux_answer_is_nothing():
    assert H.parse(reading(release="5.15.0-microsoft-standard-WSL2"), 1)["side"] == "wsl"
    assert H.parse(reading(), 1)["side"] == "linux"
    assert H.parse("'cat' is not recognized as a command\n", 1) is None


def test_the_probe_reads_this_box():
    raw = H.parse(H.probe(""), 1)
    if raw is None:
        pytest.skip("no /proc here")
    assert raw["total"] > raw["busy"] > 0 and 0 < raw["mem"] < 100


def test_record_adds_points_and_drops_old_ones(tmp_path):
    H.record(tmp_path, "Alpha-Box", H.parse(reading(busy=1, idle=1), 1000))
    H.record(tmp_path, "Alpha-Box", H.parse(reading(busy=2, idle=2), 1300))
    doc = H.read_doc(tmp_path / "alpha-box.json")
    assert [p[0] for p in doc["points"]] == [1300]
    H.record(tmp_path, "Alpha-Box", H.parse(reading(busy=3, idle=3), 1300 + H.KEEP_S))
    assert H.read_doc(tmp_path / "alpha-box.json")["points"] == []                             # old ones gone, no point over the long gap
    H.record(tmp_path, "../x", H.parse(reading(), 1))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["alpha-box.json"]


def doc(points, side="linux"):
    return {"schema": 1, "side": side, "points": points}


def test_high_use_is_not_overload_and_waiting_is():
    now = 100_000
    busy = H.view(doc([[now - 600, 99.0, 20.0, 92.0, 0.0], [now - 300, 40.0, 10.0, 50.0, 0.0]]), now)
    assert busy["cpu"] == {"limit": 50.0, "use": [now - 600, 99.0, False], "wait": [now - 600, 20.0], "overS": 0}
    assert busy["mem"]["overS"] == 0 and busy["mem"]["use"] == [now - 600, 92.0, False]
    over = H.view(doc([[now - 600, 80.0, 50.0, 60.0, 10.0], [now - 300, 95.0, 70.0, 55.0, 2.0]]), now)
    assert over["cpu"]["use"] == [now - 300, 95.0, True] and over["cpu"]["overS"] == 600 and over["mem"]["overS"] == 300


def test_a_view_holds_the_last_day_only_and_none_is_no_view():
    now = 200_000
    assert H.view(doc([[now - H.WINDOW_S - 1, 1, 1, 1, 1]]), now) is None and H.view({}, now) is None
    got = H.view(doc([[now - 60, 1.0, None, 2.0, None]], side="wsl"), now)
    assert got["side"] == "wsl" and got["cpu"]["wait"] is None and got["from"] == now - H.WINDOW_S


def test_it_asks_the_listed_machines_and_no_retired_one(tmp_path):
    (tmp_path / "fleet-names.tsv").write_text("alpha-os\talpha-box\ta\nbeta-os\tbeta-box\tb\nold-os\told-box\tc\tretired\n"
                                              "host-os\thost-box\td\tactive\tsala-fleet-host\n")
    (tmp_path / "ssh").mkdir()
    (tmp_path / "ssh" / "fleet.conf").write_text("Host alpha-box\n")
    got = dict(H.targets({"SALA_FLEET_NAMES": str(tmp_path / "fleet-names.tsv")}.get))
    assert got == {"alpha-box": "alpha-box", "beta-box": None, "host-box": "host-box"}


def test_the_machines_answer_carries_each_cards_day_and_none_where_there_is_no_reading():
    with world() as w:
        folder = w.root / "health"
        folder.mkdir()
        (folder / "alpha-box.json").write_text(json.dumps(doc([[int(w.now) - 300, 10.0, 1.0, 20.0, 0.0]])))
        from sala_web import machines as M
        cards = {c["name"]: c for c in M.collect(settings(w), toml={}, now=w.now)["machines"]["cards"]}
    assert cards["alpha-box"]["health"]["points"] == [[int(w.now) - 300, 10.0, 1.0, 20.0, 0.0]]
    assert cards["beta-box"]["health"] is None
