"""lib/machinehealth.py (the readings, the gap rule, the overload rule, whom it asks) and what /api/machines says.

What a wrong answer costs: a sleeping machine drawn as idle, a restart drawn as a spike, a busy machine called
overloaded, an overloaded one called fine, or a figure from WSL read as the whole Windows machine's. Every
name here is made up and lives in a temporary folder.
"""

from __future__ import annotations

import importlib.util
import json
import os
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
AVG = "avg10=0.00 avg60=0.00 avg300=0.00"


def reading(busy=0, idle=0, cpu_us=0, mem_us=0, boot="boot-1", release="6.0.0-generic", psi=True):
    text = f"{boot}\n{release}\ncpu {busy} 0 0 {idle} 0 0 0 0 0 0\n{MEMINFO}"
    if psi:
        text += f"psi-cpu some {AVG} total={cpu_us}\npsi-cpu full {AVG} total=0\n"
        text += f"psi-mem some {AVG} total=999999999\npsi-mem full {AVG} total={mem_us}\n"
    return text


def test_a_point_is_the_interval_between_two_readings():
    a = H.parse(reading(busy=100, idle=100), 1000)
    b = H.parse(reading(busy=190, idle=110, cpu_us=180_000_000, mem_us=30_000_000), 1300)
    assert H.point(a, b) == [1300, 90.0, 60.0, 75.0, 10.0, 300]


def test_no_point_where_there_is_nothing_to_say():
    a = H.parse(reading(busy=100, idle=100), 1000)
    assert H.point(None, a) is None                                                          # the first reading
    assert H.point(a, H.parse(reading(busy=200, idle=200, boot="boot-2"), 1300)) is None      # restarted
    assert H.point(a, H.parse(reading(busy=200, idle=200), 1000 + H.MAX_STEP_S + 1)) is None  # asleep or not reached
    bare = H.parse(reading(busy=200, idle=200, psi=False), 1300)
    assert H.point(a, bare)[2::2] == [None, None]  # no PSI: not measured, not zero


def test_the_side_is_wsl_on_a_wsl_kernel_and_a_non_linux_answer_is_nothing():
    assert H.parse(reading(release="5.15.0-microsoft-standard-WSL2"), 1)["side"] == "wsl"
    assert H.parse(reading(), 1)["side"] == "linux"
    assert H.parse("'cat' is not recognized as a command\n", 1) is None


def test_the_probe_reads_this_box():
    raw = H.parse(H.probe(""), 1)
    if raw is None:
        pytest.skip("no /proc here")
    assert raw["total"] > raw["busy"] > 0 and 0 < raw["mem"] < 100


def fake_ssh(tmp_path, monkeypatch, body):
    """An `ssh` first on PATH that logs the remote command (its last argument) and then runs `body` with it in $last."""
    log = tmp_path / "asked"
    exe = tmp_path / "ssh"
    exe.write_text(f'#!/bin/sh\nfor last; do :; done\necho "$last" >> "{log}"\n{body}\n')
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return log


def fake_windows(tmp_path, monkeypatch, running):
    """A machine whose ssh login has no `sh`; `wsl.exe --list --running` names `running`,
    in UTF-16 as wsl.exe writes it."""
    (tmp_path / "running").write_bytes("".join(f"{n}\r\n" for n in running).encode("utf-16-le"))
    (tmp_path / "answer").write_text(reading(release="6.0.0-microsoft-standard-WSL2"))
    return fake_ssh(tmp_path, monkeypatch, f'''case "$last" in
"wsl.exe --list --running --quiet") cat "{tmp_path}/running";;
"wsl.exe -d "*" -e sh -s") cat "{tmp_path}/answer";;
*) exit 1;;
esac''')


def test_a_windows_machine_is_read_inside_its_running_wsl(tmp_path, monkeypatch):
    log = fake_windows(tmp_path, monkeypatch, ["Some-Distro-1.0"])
    assert H.parse(H.probe("alpha-box"), 1)["side"] == "wsl"
    assert log.read_text().splitlines()[-1] == "wsl.exe -d Some-Distro-1.0 -e sh -s"


def test_a_stopped_wsl_is_not_started(tmp_path, monkeypatch):
    log = fake_windows(tmp_path, monkeypatch, [])
    assert H.probe("alpha-box") == ""
    assert log.read_text().splitlines() == ["sh -s", "wsl.exe --list --running --quiet"]


def test_a_login_that_gave_no_reading_is_left_alone_for_a_while(tmp_path, monkeypatch):
    log = fake_windows(tmp_path, monkeypatch, [])
    hold = tmp_path / ".alpha-box.hold"
    assert H.probe("alpha-box", hold) == "" and H.probe("alpha-box", hold) == ""
    assert len(log.read_text().splitlines()) == 2
    os.utime(hold, (0, 0))
    (tmp_path / "running").write_bytes("Distro\r\n".encode("utf-16-le"))
    assert H.probe("alpha-box", hold) and not hold.exists()


def test_a_machine_ssh_cannot_reach_is_asked_once(tmp_path, monkeypatch):
    log = fake_ssh(tmp_path, monkeypatch, "exit 255")
    assert H.probe("alpha-box") == ""
    assert log.read_text().splitlines() == ["sh -s"]


def test_a_machine_ssh_cannot_reach_is_not_held(tmp_path, monkeypatch):
    fake_ssh(tmp_path, monkeypatch, "exit 255")
    H.probe("alpha-box", tmp_path / "hold")
    assert not (tmp_path / "hold").exists()


def test_record_adds_points_and_drops_old_ones(tmp_path):
    H.record(tmp_path, "Alpha-Box", H.parse(reading(busy=1, idle=1), 1000))
    H.record(tmp_path, "Alpha-Box", H.parse(reading(busy=2, idle=2), 1300))
    doc = H.read_doc(tmp_path / "alpha-box.json")
    assert [p[0] for p in doc["points"]] == [1300]
    H.record(tmp_path, "Alpha-Box", H.parse(reading(busy=3, idle=3), 1300 + H.KEEP_S))
    assert H.read_doc(tmp_path / "alpha-box.json")["points"] == []  # old ones gone, none over the gap
    H.record(tmp_path, "../x", H.parse(reading(), 1))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["alpha-box.json"]


def test_what_is_malformed_in_a_file_is_skipped_and_the_machine_recovers(tmp_path):
    good = [1000, 1.0, None, 2.0, None, 300]
    bad = [[], "x", [1, 2], [None, 1, 1, 1, 1, 300], [1000, "9", 1, 1, 1, 300], good]
    last = {"boot": "boot-1", "t": "x"}
    (tmp_path / "alpha-box.json").write_text(json.dumps({"schema": 1, "points": bad, "last": last}))
    assert H.view(H.read_doc(tmp_path / "alpha-box.json"), 1000)["points"] == [good]
    H.record(tmp_path, "alpha-box", H.parse(reading(busy=1, idle=1), 1300))
    H.record(tmp_path, "alpha-box", H.parse(reading(busy=2, idle=2), 1600))
    assert [p[0] for p in H.read_doc(tmp_path / "alpha-box.json")["points"]] == [1000, 1600]


def test_one_machines_failed_write_does_not_stop_the_others(tmp_path, monkeypatch, capsys):
    (tmp_path / "alpha-box.json").mkdir()                                                    # its write fails
    values = {"SALA_MACHINE_HEALTH_DIR": str(tmp_path)}
    monkeypatch.setattr(H, "_lib", lambda *a: type("F", (), {"sala_setting": values.get}))
    monkeypatch.setattr(H, "targets", lambda setting: [("alpha-box", ""), ("beta-box", "")])
    monkeypatch.setattr(H, "probe", lambda target, hold=None: reading(busy=1, idle=1))
    assert H.sample() == 0
    assert H.read_doc(tmp_path / "beta-box.json")["side"] == "linux"
    assert "1 of 2 read; not read: alpha-box" in capsys.readouterr().out


def doc(points, side="linux"):
    return {"schema": 1, "side": side, "points": points}


def test_high_use_is_not_overload_and_waiting_is():
    now = 100_000
    busy = H.view(doc([[now - 600, 99.0, 20.0, 92.0, 0.0, 300], [now - 300, 40.0, 10.0, 50.0, 0.0, 300]]), now)
    assert busy["cpu"] == {"limit": 50.0, "use": [now - 600, 99.0, False], "wait": [now - 600, 20.0], "overS": 0}
    assert busy["mem"]["overS"] == 0 and busy["mem"]["use"] == [now - 600, 92.0, False]
    over = H.view(doc([[now - 600, 80.0, 50.0, 60.0, 10.0, 420], [now - 300, 95.0, 70.0, 55.0, 2.0, 300]]), now)
    assert over["cpu"]["use"] == [now - 300, 95.0, True] and over["cpu"]["overS"] == 720 and over["mem"]["overS"] == 420


def test_a_view_holds_the_last_day_only_and_none_is_no_view():
    now = 200_000
    assert H.view(doc([[now - H.WINDOW_S - 1, 1, 1, 1, 1, 300]]), now) is None and H.view({}, now) is None
    got = H.view(doc([[now - 60, 1.0, None, 2.0, None, 300]], side="wsl"), now)
    assert got["side"] == "wsl" and got["cpu"]["wait"] is None and got["from"] == now - H.WINDOW_S


def test_it_asks_the_listed_machines_and_no_retired_one(tmp_path):
    rows = ["alpha-os\talpha-box\ta", "beta-os\tbeta-box\tb", "old-os\told-box\tc\tretired",
            "host-os\thost-box\td\tactive\tsala-fleet-host"]
    (tmp_path / "fleet-names.tsv").write_text("".join(r + "\n" for r in rows))
    (tmp_path / "ssh").mkdir()
    (tmp_path / "ssh" / "fleet.conf").write_text("Host alpha-box\n")
    got = dict(H.targets({"SALA_FLEET_NAMES": str(tmp_path / "fleet-names.tsv")}.get))
    assert got == {"alpha-box": "alpha-box", "beta-box": None, "host-box": "host-box"}


def test_the_machines_answer_carries_each_cards_day_and_none_where_there_is_no_reading():
    with world() as w:
        folder = w.root / "health"
        folder.mkdir()
        (folder / "alpha-box.json").write_text(json.dumps(doc([[int(w.now) - 300, 10.0, 1.0, 20.0, 0.0, 300]])))
        from sala_web import machines as M
        cards = {c["name"]: c for c in M.collect(settings(w), toml={}, now=w.now)["machines"]["cards"]}
    assert cards["alpha-box"]["health"]["points"] == [[int(w.now) - 300, 10.0, 1.0, 20.0, 0.0, 300]]
    assert cards["beta-box"]["health"] is None


def test_a_card_named_by_the_fleet_state_still_finds_the_lists_file():
    with world() as w:
        folder = w.root / "health"
        folder.mkdir()
        (folder / "alpha-box.json").write_text(json.dumps(doc([[int(w.now) - 300, 10.0, 1.0, 20.0, 0.0, 300]])))
        from sala_web import machines as M
        s = settings(w)
        letter = next(m["letter"] for m in M.machine_list(s) if m["name"] == "alpha-box")
        state = s.stackshot_state / "clients" / "fleet" / letter
        state.mkdir(parents=True, exist_ok=True)
        (state / "machine.json").write_text(json.dumps({"fleet": "other-name"}))
        cards = {c["name"]: c for c in M.collect(s, toml={}, now=w.now)["machines"]["cards"]}
    assert cards["other-name"]["health"]["points"]


def test_a_renamed_machine_keeps_its_history_by_the_install_s_own_id(tmp_path):
    def raw(at, mid="id-one"):
        return H.parse(reading(busy=at, idle=at) + f"mid {mid}\n", at)

    H.record(tmp_path, "sample-old", raw(1000), {"sample-old"})
    H.record(tmp_path, "sample-old", raw(1300), {"sample-old"})
    # a clone's equal id takes nothing from a listed machine
    H.record(tmp_path, "sample-twin", raw(1300), {"sample-old", "sample-twin"})
    H.record(tmp_path, "sample-new", raw(1600), {"sample-new", "sample-twin"})
    assert [p[0] for p in H.read_doc(tmp_path / "sample-new.json")["points"]] == [1300, 1600]
    assert not (tmp_path / "sample-old.json").exists()
    assert "id-one" not in (tmp_path / "sample-new.json").read_text()             # only a digest is kept
    H.record(tmp_path, "sample-elsewhere", raw(1600, "id-two"), {"sample-new", "sample-elsewhere"})
    assert H.read_doc(tmp_path / "sample-elsewhere.json")["points"] == [] and (tmp_path / "sample-new.json").exists()
