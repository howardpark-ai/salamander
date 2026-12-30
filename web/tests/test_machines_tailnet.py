"""The Machines tab against the tailnet (lib/machines.py `unlisted_nodes`, web machines.py): a device the machine files
do not name is listed as new, a machine or new device not seen for long is marked for the folded line, a retired machine
is on neither. The tailnet reading is a made-up `tailscale status --json` put in place of the
real one; the fleet is machines_world.py's (no real machine is named, nothing is run).

What a wrong answer costs: a new machine the owner never sees, a retired one that comes back, a machine that silently
leaves the page.
"""

from __future__ import annotations

from datetime import UTC, datetime

from machines_world import TOML, settings, world
from sala_web import machines as M

DAY = 86400
SUFFIX = "made-up.example.invalid"


def node(label: str, n: int, *, host: str = "", os: str = "linux", online: bool = True, seen: float | None = None,
         **more) -> dict:
    """One node of `tailscale status --json`; `seen` is when an offline one was last online."""
    at = "0001-01-01T00:00:00Z" if seen is None else datetime.fromtimestamp(seen, UTC).isoformat()
    return {"HostName": host or label, "DNSName": f"{label}.{SUFFIX}.", "OS": os, "TailscaleIPs": [f"100.64.0.{n}"],
            "Online": online, "LastSeen": at, **more}


def tailnet(*peers: dict, me: dict | None = None) -> dict:
    return {"MagicDNSSuffix": SUFFIX, "Self": me or node("alpha-box", 1, host="alpha-os"),
            "Peer": {str(i): p for i, p in enumerate(peers)}}


def collect(w, monkeypatch, status, **over) -> dict:
    monkeypatch.setattr(M._machines_lib(), "tailnet_status", lambda *a, **k: status)
    return M.collect(settings(w, **over), toml=TOML, now=w.now)["machines"]


def new_names(m: dict) -> list[str]:
    return [d["name"] for d in m["new"]]


def card(m: dict, name: str) -> dict:
    return next(c for c in m["cards"] if c["name"] == name)


def test_a_device_the_files_do_not_name_is_new_and_a_named_one_is_not(monkeypatch):
    with world() as w:
        status = tailnet(node("beta-box", 2, host="BETA-OS"), node("new-box", 9))
        m = collect(w, monkeypatch, status)
    assert m["new"] == [{"name": "new-box", "os": "linux", "tags": [], "shared": False, "online": True,
                         "unseen": None}]
    assert "new-box" not in [c["name"] for c in m["cards"]]


def test_this_machine_is_new_when_the_files_do_not_name_it(monkeypatch):
    with world() as w:
        m = collect(w, monkeypatch, tailnet(me=node("unnamed-self", 7)))
    assert new_names(m) == ["unnamed-self"]


def test_a_phone_or_tablet_is_a_device_like_any_other(monkeypatch):
    with world() as w:
        status = tailnet(node("a-phone", 20, os="iOS"), node("other-phone", 21, os="android"),
                         node("a-desktop", 22, os="windows"))
        m = collect(w, monkeypatch, status)
    got = [(d["name"], d["os"]) for d in m["new"]]
    assert got == [("a-desktop", "windows"), ("a-phone", "iOS"), ("other-phone", "android")]


def test_a_shared_or_tagged_device_is_new_and_says_so(monkeypatch):
    with world() as w:
        theirs = node("their-box", 30)
        theirs["DNSName"] = "their-box.other.example.invalid."
        status = tailnet(theirs, node("sharee-box", 31, ShareeNode=True), node("ci-runner", 32, Tags=["tag:ci"]))
        m = collect(w, monkeypatch, status)
    assert {d["name"]: (d["shared"], d["tags"]) for d in m["new"]} == {
        "ci-runner": (False, ["tag:ci"]), "sharee-box": (True, []), "their-box": (True, [])}


def test_a_retired_machine_is_nowhere_even_when_the_tailnet_still_has_it(monkeypatch):
    with world() as w:
        w.names.write_text(w.names.read_text() + "old-os\told-box\tx\tretired\n# y = gone-box, retired\n")
        status = tailnet(node("old-box", 40, host="old-os", online=False, seen=w.now - 90 * DAY),
                         node("gone-box", 41),
                         node("gone-box-1", 42, host="gone-box", online=False, seen=w.now - DAY),
                         node("former-box", 43))
        (w.state / "clients" / "fleet" / "x").mkdir(parents=True)      # the retired letter's state still names it
        (w.state / "clients" / "fleet" / "x" / "machine.json").write_text('{"fleet": "former-box"}')
        m = collect(w, monkeypatch, status)
    assert m["new"] == []
    assert not {"old-box", "gone-box"} & {c["name"] for c in m["cards"]}


def test_a_second_online_machine_with_a_listed_hostname_is_new(monkeypatch):
    with world() as w:
        status = tailnet(node("beta-box", 2, host="beta-os"), node("beta-os-1", 50, host="beta-os"),
                         node("beta-os-2", 51, host="beta-os", online=False, seen=w.now - DAY))
        m = collect(w, monkeypatch, status)
    assert new_names(m) == ["beta-os-1"]      # the offline one is an old registration of the listed machine


def test_long_unseen_machines_and_devices_are_marked_and_stay(monkeypatch):
    with world() as w:
        long_ago, yesterday = w.now - 40 * DAY, w.now - DAY
        status = tailnet(node("gamma-box", 3, host="gamma-os", online=False, seen=long_ago),
                         node("eps-host", 5, host="eps-os", online=False, seen=yesterday),
                         node("dusty-box", 60, online=False, seen=long_ago),
                         node("fresh-box", 61, online=False, seen=yesterday))
        m = collect(w, monkeypatch, status)
    assert card(m, "gamma-box")["unseen"] == int(long_ago)
    assert card(m, "eps-host")["unseen"] is None and card(m, "beta-box")["unseen"] is None
    assert {d["name"]: d["unseen"] for d in m["new"]} == {"dusty-box": int(long_ago), "fresh-box": None}
    assert m["foldDays"] == 30


def test_a_card_its_puller_reads_online_is_not_folded(monkeypatch):
    with world() as w:
        status = tailnet(node("beta-box", 2, host="beta-os", online=False, seen=w.now - 40 * DAY))
        m = collect(w, monkeypatch, status)
    assert card(m, "beta-box")["online"] is True and card(m, "beta-box")["unseen"] is None


def test_with_no_tailnet_reading_nothing_is_new_or_folded(monkeypatch):
    with world() as w:
        m = collect(w, monkeypatch, None)
    assert m["new"] == [] and all(c["unseen"] is None for c in m["cards"])


def test_an_unreadable_names_file_lists_nothing_as_new(monkeypatch):
    """Which machines are retired is in that file: without it a retired one would come back as new."""
    with world() as w:
        status = tailnet(node("old-box", 40))
        assert collect(w, monkeypatch, status, fleet_names_file=w.root / "no-such-file")["new"] == []
        w.names.write_bytes(b"\xff\xfe not text")
        assert collect(w, monkeypatch, status)["new"] == []
