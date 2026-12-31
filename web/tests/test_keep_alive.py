"""sala-web keeps an idle connection longer than the proxy in front does, so the proxy is the side that gives it up: a
proxy that reuses a connection sala-web is closing answers a POST with a 502. All values are invented."""

from __future__ import annotations

from pathlib import Path

import uvicorn

from sala_web import app as A
from sala_web import split as SP

CADDYFILE = Path(__file__).resolve().parents[2] / "contrib" / "member" / "Caddyfile"
CADDY_IDLE_S = 120   # reverse_proxy's default for an idle upstream connection


def test_server_keeps_an_idle_connection_longer_than_caddy(tmp_path, monkeypatch):
    served = []
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: served.append(self.config))
    monkeypatch.setattr(A, "create_app", lambda settings: type("App", (), {"state": type("State", (), {
        "signin_gate": type("Gate", (), {})()})()})())
    monkeypatch.setattr(A, "link_compat_sockets", lambda settings, sock: None)
    monkeypatch.setattr(A.log, "handlers", [])
    monkeypatch.setattr(A.log, "propagate", A.log.propagate)
    monkeypatch.setattr(A.log, "level", A.log.level)
    monkeypatch.delenv("LISTEN_FDS", raising=False)
    monkeypatch.setattr("sys.argv", ["sala-web", "--socket", str(tmp_path / "w.sock")])
    A.main()
    assert served[0].timeout_keep_alive > CADDY_IDLE_S
    # the premise: neither configuration that puts Caddy in front of sala-web sets an idle time of its own
    door = SP.Door(name="screens.example", port=8443, bind="192.0.2.1", cert="/c.pem", tls_key="/k.pem",
                   key_file="/key", socket="/w.sock", session_address="192.0.2.2:8443", session_name="sessions.example",
                   relay_address="192.0.2.3")
    for text in (CADDYFILE.read_text(), SP.caddyfile(door)):
        assert "keepalive" not in text
