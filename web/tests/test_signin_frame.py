"""static/signin.js and a terminal frame that turns cross-origin: a sign-in or gate page in the frame makes the read of its contentWindow throw.

The frame loader then asks the page's sign-in check once, so a lapsed sign-in reloads the page and a healthy session does not. A same-origin
frame that came up with its terminal never asks. The script runs in node with a scripted fetch and stand-ins for the few browser objects it
touches (no browser needed).

What a wrong answer costs: a lapsed sign-in that leaves an empty frame and a page that is never reloaded; a page that reloads while signed in."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"

HARNESS = r"""
const store = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
const sc = JSON.parse(process.env.SCENARIO);
globalThis.window = globalThis;
globalThis.sessionStorage = store();
globalThis.localStorage = store();
const listeners = {};
globalThis.document = { baseURI: "https://sala.test/", addEventListener(type, fn) { listeners[type] = fn; }, querySelectorAll: () => [] };
globalThis.HTMLIFrameElement = class {};
let reloads = 0;
globalThis.location = { reload() { reloads++; } };
globalThis.window.top = { location: { reload() { reloads++; } } };
const calls = [];
// the edge: while `lapsed`, api/config answers an opaque redirect to a sign-in on another origin to a manual read
const lapsed = sc.lapsed;
globalThis.fetch = async (url, init = {}) => {
  calls.push({ url: String(url), redirect: init.redirect || "follow" });
  if (lapsed && init.redirect === "manual") return { status: 0, ok: false, type: "opaqueredirect" };
  if (lapsed) throw new TypeError("Failed to fetch");
  return { status: 200, ok: true, type: "basic" };
};
require(process.env.SIGNIN);
const Frame = class extends globalThis.HTMLIFrameElement {};
const frame = new Frame();
frame.isConnected = true;
if (sc.frame === "cross-origin") {
  Object.defineProperty(frame, "contentWindow", { get() { throw new DOMException("Blocked a frame with another origin", "SecurityError"); } });
} else {
  frame.contentWindow = { fetch: async () => ({ status: 200 }), term: {} };   // ttyd on this origin, its terminal up
}
const tick = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  listeners.load({ target: frame });
  await tick(sc.frame === "cross-origin" ? 50 : 3300);   // the same-origin case also waits out the loader's own 3 s look at the terminal
  console.log(JSON.stringify({
    reloads,
    probes: calls.filter((c) => c.url === "api/config" && c.redirect === "manual").length,
  }));
})();
"""


def run(frame: str, lapsed: bool) -> dict:
    env = {**os.environ, "SCENARIO": json.dumps({"frame": frame, "lapsed": lapsed}), "SIGNIN": str(STATIC / "signin.js")}
    done = subprocess.run(["node", "-"], input=HARNESS, text=True, capture_output=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_frame_that_turned_cross_origin_asks_the_check_once_and_a_healthy_session_stays():
    out = run("cross-origin", lapsed=False)
    assert out["probes"] == 1
    assert out["reloads"] == 0


def test_a_frame_that_turned_cross_origin_reloads_once_when_the_sign_in_lapsed():
    out = run("cross-origin", lapsed=True)
    assert out["probes"] == 1
    assert out["reloads"] == 1


def test_a_healthy_same_origin_frame_does_not_ask_the_check():
    out = run("same-origin", lapsed=False)
    assert out["probes"] == 0
    assert out["reloads"] == 0
