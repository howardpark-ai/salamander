"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import sys
from sala_web.app import STATIC
from starlette.testclient import TestClient

from helpers_board_items_ui import wait_for
from helpers_lane_dormant import page, world

INDEX = (STATIC / "index.html").read_text()

SESSIONS_JS = (STATIC / "sessions.js").read_text()

KEY_FILE, WS_FILE = "~/.config/anthropic/api-key-secret-name", "~/.config/anthropic/workspace-id"

TABLE = {
    "default": "subscription-1",
    "lanes": [
        {"id": "subscription-1", "label": "Ultra", "provider": "anthropic", "client": "claude-code", "org": "Example Org", "project": None,
         "billing": "subscription", "payment": None, "plan": "max_20x", "account": "alex@example.com", "credential": "login",
         "region": None, "status": "active"},
        {"id": "subscription-2", "label": "Team", "provider": "anthropic", "client": "claude-code", "org": "ExampleOrg", "project": None,
         "billing": "subscription", "payment": None, "plan": None, "account": "alex@example.com", "credential": "login",
         "region": None, "status": "inactive"},
        {"id": "api", "label": "API", "provider": "anthropic", "client": "claude-code", "org": "unconfirmed", "project": None,
         "billing": "usage", "payment": "prepaid", "plan": None, "account": "alex@example.com",
         "credential": f"key file {KEY_FILE} + workspace id file {WS_FILE}", "region": None, "status": "inactive"},
        {"id": "bedrock", "label": "Bedrock", "provider": "amazon-bedrock", "client": "claude-code", "org": "AWS account",
         "project": None, "billing": "usage", "payment": "postpaid", "plan": None, "account": "alex+bedrock@example.com",
         "credential": "AWS profile", "region": "us-east-1", "status": "not set up"},
        {"id": "aws-platform", "label": "Claude Platform on AWS", "provider": "anthropic", "client": "claude-code",
         "org": "AWS-linked Anthropic organization", "project": "wrkspc_01EXAMPLE", "billing": "usage", "payment": "postpaid",
         "plan": None, "account": "alex+bedrock@example.com", "credential": "AWS profile", "region": "us-east-1",
         "status": "not set up"},
    ],
    "aliases": {"sdk": {"lane": "api", "client": "claude-agent-sdk"}},
}

# what `sala lane names --json` prints (sala's display names; the page reads them through GET /api/lane-names)
NAMES = {"lanes": [{"code": "subscription-1", "display": "Ultra", "aliases": ["max"]}, {"code": "subscription-2", "display": "Team", "aliases": ["team"]},
                   {"code": "api", "display": "API", "aliases": []}, {"code": "bedrock", "display": "Bedrock", "aliases": []},
                   {"code": "aws-platform", "display": "Claude Platform on AWS", "aliases": ["awsplatform"]}]}

STUB = r'''#!@@PY@@
"""pytest's stand-in for sala (web/tests/test_lane_details.py): records its argv next to itself and prints the lane table as
`sala lane --json` does, in the mode the test set."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
def ctl(name, default):
    try:
        with open(os.path.join(HERE, "lanes-" + name), encoding="utf-8") as f:
            return f.read().strip() or default
    except OSError:
        return default
if sys.argv[1:] == ["lane", "names", "--json"]:   # sala's display names: asked by every page load, not a call of the lane table, so not recorded
    print(json.dumps(@@NAMES@@))
    sys.exit(0)
with open(os.path.join(HERE, "lanes-record.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
if sys.argv[1:] != ["lane", "--json"]:
    sys.stderr.write("stub: unexpected call\n")
    sys.exit(2)
mode = ctl("mode", "ok")
table = json.dumps(@@TABLE@@, indent=2)
if mode == "fail":
    sys.stderr.write("lane table broken\n")
    sys.exit(1)
if mode == "garbage":
    print("this is not a lane table")
elif mode == "nolanes":
    print('{"default": "subscription-1"}')
elif mode == "noise":
    print("a notice before the table\n" + table)
else:
    print(table)
'''


class Stub:
    def __init__(self, tmp_path):
        self.cmd = tmp_path / "lanes-sala"
        self.cmd.write_text(STUB.replace("@@PY@@", sys.executable).replace("@@TABLE@@", repr(TABLE)).replace("@@NAMES@@", repr(NAMES)), encoding="utf-8")
        self.cmd.chmod(0o755)
        self.dir = tmp_path

    def mode(self, m: str) -> None:
        (self.dir / "lanes-mode").write_text(m)

    def calls(self) -> list[list[str]]:
        p = self.dir / "lanes-record.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture
def stub_sala(tmp_path, monkeypatch):
    """The stand-in, set as the sala command of every Settings made after it (list it before `world` or `served`)."""
    s = Stub(tmp_path)
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(s.cmd))
    return s


def get(world, lane):
    with TestClient(world["app"]) as c:
        return c.get(f"/api/lanes/{lane}")

PHONE_ROWS = [
    {"name": n, "pid": 1, "sessionId": n, "scope": "example", "project": "projects/demo", "projectTitle": "demo", "role": "front",
     "status": st, "lane": lane, "model": "claude-opus-5-5", "effort": "high", "modelSource": "launch", "effortSource": "launch", "modelAlias": None}
    for n, st, lane in (("on-max-a", "working", "subscription-1"), ("on-max-b", "idle", "subscription-1"), ("on-team", "idle", "subscription-2"),
                        ("on-api", "idle", "api"), ("on-sdk", "working", "sdk"))
]

OVERVIEW_STUB = """(() => { const real = window.fetch.bind(window);
  window.fetch = (url, opts) => String(url).startsWith("api/overview")
    ? Promise.resolve(new Response(JSON.stringify({ sessions: %s, rolesError: null }), { headers: { "Content-Type": "application/json" } }))
    : real(url, opts); })();""" % json.dumps(PHONE_ROWS)

LANE_PAGE = """(() => {
  const q = (s) => document.querySelector(s), all = (s) => [...document.querySelectorAll(s)];
  const vw = document.documentElement.clientWidth, pane = q("#overview-pane");
  const dl = q("#ld-record dl");
  return { hash: SalaAddress.here(), laneOpen: document.body.classList.contains("lane-open"), overviewOpen: document.body.classList.contains("overview-open"),
    shown: getComputedStyle(q("#ld")).display !== "none", listHidden: getComputedStyle(q("#overview-pane > .sp:not(.ld)")).display === "none",
    title: q("#ld-title .sp-pill:not(.lane-chip)").textContent + q("#ld-title .ld-name").textContent, name: q("#title .name").textContent, docTitle: document.title, count: q("#ld-count").textContent,
    note: q("#ld-note").textContent,
    headPills: all("#ld-title .lane-chip").length,
    chip: q("#ld-title .lane-chip") ? q("#ld-title .lane-chip").textContent : null, chipCls: q("#ld-title .lane-chip") ? q("#ld-title .lane-chip").className : "",
    line: q("#ld-line").textContent, lineShown: getComputedStyle(q("#ld-line")).display !== "none" && q("#ld-line").getBoundingClientRect().height > 0,
    statusCard: !!q("#ld-status, #ld-h-status") || all("#ld .ld-h").map((h) => h.textContent).includes("Status"),
    headOrder: [...q("#ld-title").children].map((e) => e.className.split(" ")[0] === "sp-pill" && !e.classList.contains("lane-chip") ? "label" : e.classList.contains("lane-chip") ? "chip" : "name"),
    recordText: q("#ld-record").textContent.trim(),
    record: dl ? Object.fromEntries([...dl.querySelectorAll("dt")].map((t) => [t.textContent, t.nextElementSibling.textContent])) : null,
    usage: { cards: all("#ld-usage .q-card").length, text: q("#ld-usage").textContent.trim(), bars: all("#ld-usage [role=progressbar]").length,
             details: all("#ld-usage .q-details").length, bill: all("#ld-usage .c-bill").map((a) => a.href), dormant: all("#ld-usage .q-dormant-line").map((x) => x.textContent),
             chips: all("#ld-usage .lane-chip").map((x) => x.textContent), headEnds: all("#ld-usage .q-head-end").length,
             emptyHeadKids: all("#ld-usage .q-head > *").filter((e) => !e.textContent.trim() && !e.children.length).length,
             headKinds: all("#ld-usage .q-head > *").map((e) => e.className.split(" ")[0] + (e.classList.contains("lane-chip") ? "!chip" : "")),
             pills: all("#ld-usage .q-head .sp-pill:not(.lane-chip)").map((x) => x.textContent),
             figs: all("#ld-usage .c-v").map((x) => x.textContent) },
    sessions: all("#ld-table tbody tr").map((tr) => ({ text: tr.textContent.trim(), link: tr.querySelector("a") ? tr.querySelector("a").getAttribute("href") : null,
                                                       lane: tr.querySelector("td:nth-child(7) .sp-pill") ? tr.querySelector("td:nth-child(7) .sp-pill").textContent : null })),
    back: { href: q("#ld-back").getAttribute("href"), text: q("#ld-back").textContent.trim(), h: q("#ld-back").getBoundingClientRect().height },
    cols: ["#ld-record", "#ld-usage"].map((id) => { const r = q(id).closest(".ld-sec").getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; }),
    headRects: { title: q("#ld-title").getBoundingClientRect().toJSON(), chip: q("#ld-title .lane-chip") ? q("#ld-title .lane-chip").getBoundingClientRect().toJSON() : null,
                 name: q("#ld-title .ld-name").getBoundingClientRect().toJSON(), count: q("#ld-count").getBoundingClientRect().toJSON(), line: q("#ld-line").getBoundingClientRect().toJSON(),
                 head: q("#ld .sp-head").getBoundingClientRect().toJSON() },
    vw, docScroll: document.documentElement.scrollWidth, paneScroll: pane.scrollWidth, paneClient: pane.clientWidth,
    right: Math.max(...all("#ld *").filter((e) => !e.closest(".sp-wrap") && e.getBoundingClientRect().width).map((e) => e.getBoundingClientRect().right)) };   // the table scrolls inside its box
})()"""


def open_lane(browser, url, hash_="#lane=subscription-1", width=390, ready="true"):
    """The lane's page opened by its address, once the record has been answered (or failed), the usage has an answer and
    the sessions are listed; `ready` is one more condition."""
    browser.width, browser.height = width, 844
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": OVERVIEW_STUB})
    browser.open(f"{url}/{hash_}")
    assert wait_for(browser, "!!document.body && document.body.classList.contains('lane-open') && "
                             "!/Loading/.test(document.querySelector('#ld-record').textContent) && "
                             f"!document.querySelector('#ld-usage .q-pending') && document.querySelectorAll('#ld-table tbody tr').length > 0 && !!({ready})")
    return browser.evaluate(LANE_PAGE)
