"""static/signin.js with a sign-in that is not a 401: an edge that answers a page's fetch of api/... with a redirect to a sign-in on another origin.

A followed fetch then fails with a bare TypeError, the same as a dropped connection, so the page must ask with a read that does not follow
redirects, reload once when that read shows the redirect, and never reload again while the sign-in still refuses. The script runs in node with a
scripted fetch and stand-ins for the few browser objects it touches (no browser needed).

What a wrong answer costs: a page that sits dead until it is reloaded by hand; a page that reloads for ever."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"

HARNESS = r"""
const store = () => { const m = new Map(); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) }; };
const sc = JSON.parse(process.env.SCENARIO);
globalThis.window = globalThis;
globalThis.sessionStorage = store();
globalThis.localStorage = store();
globalThis.document = { baseURI: "https://sala.test/", addEventListener() {}, querySelectorAll: () => [] };
globalThis.HTMLIFrameElement = class {};
let reloads = 0;
globalThis.location = { reload() { reloads++; } };
globalThis.window.top = { location: { reload() { reloads++; } } };
const calls = [];
// the edge: while `refusing`, a followed fetch of api/ fails with a TypeError and a manual one answers an opaque redirect
let refusing = true;
globalThis.fetch = async (url, init = {}) => {
  calls.push({ url: String(url), redirect: init.redirect || "follow" });
  if (!refusing) return { status: 200, ok: true, type: "basic" };
  if (init.redirect === "manual") return { status: 0, ok: false, type: "opaqueredirect" };
  throw new TypeError("Failed to fetch");
};
require(process.env.SIGNIN);
const tick = () => new Promise((r) => setTimeout(r, 20));
(async () => {
  const out = {};
  for (const step of sc.steps) {
    if (step === "fetch") { try { await window.fetch("api/send"); out.rejected = false; } catch (e) { out.rejected = e instanceof TypeError; } }
    if (step === "check") window.SalaSignin.check();
    if (step === "signed-in") { refusing = false; await window.fetch("api/config"); }
    if (step === "refuse") refusing = true;
    if (step === "forget-rearm") { const k = JSON.parse(sessionStorage.getItem("salaweb.signin.reload")); if (k) { k.at -= 120000; sessionStorage.setItem("salaweb.signin.reload", JSON.stringify(k)); } }
    await tick();
  }
  out.reloads = reloads;
  out.probes = calls.filter((c) => c.url === "api/config" && c.redirect === "manual").length;
  console.log(JSON.stringify(out));
})();
"""


def run(*steps: str) -> dict:
    # the script goes in on stdin and the scenario in the environment; node's `require` needs a file path for signin.js, so it is read from STATIC
    import os
    env = {**os.environ, "SCENARIO": json.dumps({"steps": list(steps)}), "SIGNIN": str(STATIC / "signin.js")}
    done = subprocess.run(["node", "-"], input=HARNESS, text=True, capture_output=True, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_fetch_that_fails_with_a_type_error_asks_and_reloads_once_when_the_sign_in_redirects():
    out = run("fetch")
    assert out["rejected"] is True   # the caller still gets its failure
    assert out["probes"] == 1
    assert out["reloads"] == 1


def test_a_sign_in_that_still_refuses_after_the_reload_never_reloads_again():
    # the reload happened; the page comes back, a fetch fails again and the sign-in still redirects: no second reload, however often it asks
    out = run("fetch", "fetch", "check", "fetch", "forget-rearm", "check")
    assert out["reloads"] == 1

