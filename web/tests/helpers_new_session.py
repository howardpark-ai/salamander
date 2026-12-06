"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import os
import pytest
import re
import sys
from sala_web.app import STATIC, create_app
from sala_web.config import Settings
from starlette.testclient import TestClient

from conftest import CHAT_READY
from fake_stackshot import FakeStackshot
from helpers_board_items_ui import wait_for, wait_side

ROOT = STATIC.parent.parent.parent    # web/

INDEX = (STATIC / "index.html").read_text()

APP_JS = (STATIC / "app.js").read_text()

README = (ROOT / "README.md").read_text()

FAKE = "pytest-fake"

OP = "1760500000-4242"

PAGES = {   # key -> (title, kept in the list)
    "projects/gamma-harbor": ("Harbor planning", True),
    "projects/beta-web": ("BETA web", True),
    "projects/stackshot/demo-guide": ("Sessions per project", True),
    "projects/demo": ("demo", True),
}

WORDS_RE = re.compile(r"^Rowan, via the sala web form: new (front|back) ([a-z0-9-]+) in (\S+), "
                      r"\d\d:\d\d (Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} \d{1,2}(st|nd|rd|th) \+04$")

STUB = r'''#!@@PY@@
"""pytest's stand-in for sala (web/tests/test_new_session.py): records its argv and the mandate file's text next to
itself, answers as sala's queue does in the mode the test set, and queues nothing."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
def ctl(name, default):
    try:
        with open(os.path.join(HERE, "newsess-" + name), encoding="utf-8") as f:
            return f.read().strip() or default
    except OSError:
        return default
def record(**kw):
    with open(os.path.join(HERE, "newsess-record.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(kw, ensure_ascii=False) + "\n")
argv = sys.argv[1:]
def opt(flag):
    return argv[argv.index(flag) + 1] if flag in argv else None
if argv[:2] == ["lane", "--json"]:   # the lane a spawn with no --lane gets: read by api/spawn/options, not recorded
    time.sleep(float(ctl("lane-sleep", "0")))   # a slow sala
    print(json.dumps({"default": ctl("lane-default", "subscription-1"), "lanes": []}))
    sys.exit(0)
if argv[:2] == ["spawn", "--suggest-name"]:
    record(argv=argv)
    seq = os.path.join(HERE, "newsess-suggest-seq")   # a test's own answers, one per call (a name that is taken, then a free one)
    if os.path.exists(seq):
        with open(seq, encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines() if l.strip()]
        if lines:
            with open(seq, "w", encoding="utf-8") as f:
                f.write("\n".join(lines[1:]) + "\n")
            print(lines[0].strip())
            sys.exit(0)
    if "--side" in argv:   # a side conversation: <the agent forked from | the project's prefix>-side-<word><nn>
        d, _, slug = (opt("--project") or "").partition("/")
        print((opt("--fork-of") or ("example-" + slug if d == "example" else slug)) + "-side-wren42")
        sys.exit(0)
    d, _, slug = (opt("--project") or "").partition("/")
    prefix = opt("--prefix") or ("example-" + slug if d == "example" else slug).replace("/", "-")
    # as sala's suggestion: -main only for a front agent of a project with no agent yet; else a random word (here the
    # first of four that is not taken). The project's agents are what the fixture wrote from the fake stackshot's rows.
    try:
        with open(os.path.join(HERE, "newsess-agents.json"), encoding="utf-8") as f:
            agents = json.load(f)
    except (OSError, ValueError):
        agents = {}
    mine = agents.get(opt("--project"), [])
    taken = {a for names in agents.values() for a in names}
    if opt("--role") == "front" and not mine and prefix + "-main" not in taken:
        print(prefix + "-main")
    else:
        print(next(prefix + "-" + w for w in ("pink", "plum", "reed", "rust") if prefix + "-" + w not in taken))
    sys.exit(0)
if argv[:2] != ["op", "spawn"]:
    record(argv=argv, unexpected=True)
    sys.stderr.write("stub: unexpected call\n")
    sys.exit(2)
mode = ctl("mode", "ok")
name, project, role = argv[2], opt("--project"), opt("--role")
mandate = None
if opt("--mandate"):
    with open(opt("--mandate"), encoding="utf-8") as f:
        mandate = f.read()
    st = os.stat(opt("--mandate"))
    record(argv=argv, mode=mode, mandate=mandate, mandate_mode=st.st_mode & 0o777)
else:
    record(argv=argv, mode=mode, mandate=None)
if mode == "slow":
    time.sleep(float(ctl("slow", "2.5")))
    mode = "ok"
if mode == "ok":
    ops = os.path.join(HERE, "sala-state", "ops")
    os.makedirs(ops, exist_ok=True)
    with open(os.path.join(ops, "@@OP@@.op"), "w", encoding="utf-8") as f:
        f.write("verb=spawn\nstate=queued\nfrom=sala-web\ntime=1760500000\n" + "".join("arg=%s\n" % a for a in argv[2:]))
    print("plan for spawn %s: all checks passed" % name)
    print("queued op @@OP@@: salamander spawn %s --project %s --role %s" % (name, project, role))
    sys.exit(0)
if mode == "nothing":
    sys.exit(0)
if mode == "exit3":
    print("plan for spawn %s:" % name)
    print("   ✓ page %s exists" % project)
    print("   ✗ %s is not on the page's agents map" % name)
    print("   REGISTER: %s" % project)
    sys.stderr.write("✗ refused: the plan for spawn %s did not pass (exit 3) — nothing queued\n" % name)
    sys.stderr.write("   the project's keeper was asked to register it in one stackshot message (to %s)\n" % project)
    print("REGISTER: %s" % project)
    print("python3 ~/stackshot/stackshot/fleet/client.py post project-agent %s %s --role main %s --mandate \"<one line>\"   # \"quoted\" & <tagged>" % (project, name, "--back" if role == "back" else "--front"))
    sys.exit(3)
if mode == "norecord":   # stackshot's project record cannot answer: the plan exits 6, and the queue (lib/op.sh) answers 1 with the plan's lines
    print("plan for spawn %s:" % name)
    print("   ✗ stackshot's project record cannot answer (no such project %s): retry when it is fresh" % project)
    sys.stderr.write("✗ refused: the plan for spawn %s did not pass (exit 6) — nothing queued\n" % name)
    sys.exit(1)
print("plan for spawn %s:" % name)
print("   ✓ page %s exists" % project)
print("   ✗ a tmux session named %s is live already <script>alert(1)</script>" % name)
sys.stderr.write("✗ refused: the plan for spawn %s did not pass (exit 1) — nothing queued\n" % name)
sys.exit(1)
'''.replace("@@PY@@", sys.executable).replace("@@OP@@", OP)


class Sala:
    """The stand-in and its files: `mode(m)` picks the answer, `records()` reads what it was called with."""

    def __init__(self, tmp_path):
        self.dir = tmp_path
        self.cmd = tmp_path / "newsess-sala"
        self.cmd.write_text(STUB, encoding="utf-8")
        self.cmd.chmod(0o755)
        self.state = tmp_path / "sala-state"
        self.brain = tmp_path / "brain"
        for k, (title, _) in PAGES.items():
            p = self.brain / f"{k}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"---\ntitle: {title}\ntype: project\n---\n# {title}\n", encoding="utf-8")
        (self.brain / "projects" / "README.md").write_text("# not a page\n")
        (self.brain / "example").mkdir(exist_ok=True)
        (self.brain / "example" / "README.md").write_text("---\ntitle: Example\n---\n")
        (self.brain / "projects" / "old-name.md").write_text("---\ntitle: Old\ntype: redirect\nto: projects/gamma-harbor\n---\n")
        (self.brain / "projects" / "gone.md").write_text("---\ntitle: Gone\ntype: archive\n---\n")
        (self.brain / "projects" / "Bad Name.md").write_text("---\ntitle: Bad\n---\n")
        (self.brain / "notes").mkdir()
        (self.brain / "notes" / "scratch.md").write_text("---\ntitle: Scratch\n---\n")

    def mode(self, m: str, slow: float | None = None) -> None:
        (self.dir / "newsess-mode").write_text(m)
        if slow is not None:
            (self.dir / "newsess-slow").write_text(str(slow))

    def sync_agents(self) -> None:
        """What the stand-in knows of the projects' agents (the fake stackshot's rows), for its `-main` only for a new project rule."""
        (self.dir / "newsess-agents.json").write_text(json.dumps({r["key"]: sorted(r["agents"]) for r in self.ss.rows}))

    def lane_sleep(self, seconds: float) -> None:
        (self.dir / "newsess-lane-sleep").write_text(str(seconds))

    def lane_default(self, lane: str) -> None:
        (self.dir / "newsess-lane-default").write_text(lane)

    def suggestions(self, *names: str) -> None:
        """The next answers of `spawn --suggest-name`, one per call, before the stand-in falls back to <prefix>-main/-helper."""
        (self.dir / "newsess-suggest-seq").write_text("\n".join(names) + "\n")

    def records(self) -> list[dict]:
        p = self.dir / "newsess-record.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    def spawns(self) -> list[dict]:
        return [r for r in self.records() if r["argv"][:2] == ["op", "spawn"]]

    def marker(self, state: str, result: str = "", done: bool = False) -> None:
        d = self.state / "ops" / ("done" if done else "")
        d.mkdir(parents=True, exist_ok=True)
        if done:
            (self.state / "ops" / f"{OP}.op").unlink(missing_ok=True)
        (d / f"{OP}.op").write_text(f"verb=spawn\nstate={state}\nresult={result}\nfrom=sala-web\ntime=1760500000\narg=x\n")

    def settings_kw(self) -> dict:
        return {"sala_cmd": [str(self.cmd)], "sala_state_dir": self.state, "brain_dir": self.brain, "page_dirs": ["projects", "example"]}


@pytest.fixture
def sala(tmp_path, monkeypatch) -> Sala:
    """The stand-in, and the environment that makes conftest's `served` (which builds its own Settings) use it. Stackshot's
    project API is a fake on 127.0.0.1 (fake_stackshot.py; `sala.ss`), reached through the token and address files the app
    reads, so no test touches the real stackshot or a gbrain."""
    s = Sala(tmp_path)
    s.ss = FakeStackshot(tmp_path / "stackshot-cfg")
    s.sync_agents()
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(s.cmd))
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(s.state))
    monkeypatch.setenv("SALA_WEB_BRAIN_DIR", str(s.brain))
    monkeypatch.setenv("SALA_WEB_PAGE_DIRS", "projects example")
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(s.ss.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(s.ss.url_file))
    yield s
    s.ss.close()


@pytest.fixture
def env(sala, tmp_path):
    """A TestClient on the app with the stand-in (no browser)."""
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], **sala.settings_kw())
    return {"client": TestClient(create_app(settings)), "settings": settings, "sala": sala, "ss": sala.ss}

GOOD = {"project": "projects/gamma-harbor", "role": "none", "name": "gamma-harbor-main"}


def stub(pid: int) -> str:
    """api/sessions: the fake session plus whatever names the test puts in window.__names (a session the queue "made");
    api/board-items: nothing; the clipboard: window.__copied."""
    return """(() => {
  const real = window.fetch.bind(window), json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  window.__names = []; window.__copied = null; window.__items = {};   // __items: api/board-items' sessions ({name: {items: [{id, subject}]}})
  const sess = (n, pid) => ({ pid, sessionId: n, name: n, cwd: "/x", status: "idle", tmux: "x:@0.%%0", tmuxSession: n, paneId: "%%0",
                              role: "front", project: "projects/demo", lane: "subscription-1", updatedAt: null, startedAt: null });
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/sessions")) {
      const groups = [{ key: "projects/demo", title: "demo", scope: "example", sessions: [sess(%r, %d), ...window.__names.map((n) => sess(n, 1))] }];
      return Promise.resolve(json({ scopes: [{ key: "example", title: "example", groups }], groups, rolesError: null }));
    }
    if (u.startsWith("api/board-items")) return Promise.resolve(json({ sessions: window.__items, fetchedAt: Date.now() }));
    return real(url, opts);
  };
  Object.defineProperty(navigator, "clipboard", { value: { writeText: (t) => { window.__copied = t; return Promise.resolve(); } }, configurable: true });
})();""" % (FAKE, pid)

NS = """(() => {
  const q = (s) => document.querySelector(s), d = q("#new-pane"), f = q("#ns-form"), r = d.getBoundingClientRect(), t = (e) => (e ? e.textContent : null);
  const vw = document.documentElement.clientWidth, vh = (visualViewport && visualViewport.height) || innerHeight;
  const open = document.body.classList.contains("new-open") && getComputedStyle(d).display !== "none";
  return { hidden: !open, open, box: r.toJSON(), vw, vh,
    docScroll: document.documentElement.scrollWidth, bodyScroll: document.body.scrollWidth, formScroll: f.scrollWidth, formClient: f.clientWidth,
    formScrollH: f.scrollHeight, formClientH: f.clientHeight, docScrollH: document.documentElement.scrollHeight, docClientH: document.documentElement.clientHeight,
    current: q("#side-new").getAttribute("aria-current"), active: document.activeElement && document.activeElement.id,
    newBox: q("#side-new").getBoundingClientRect().toJSON(), ovwBox: q("#side-ovw").getBoundingClientRect().toJSON(),
    rows: [...q("#ns-projects").querySelectorAll(".ns-opt")].map((b) => ({ key: b.dataset.key, text: b.textContent, sel: b.getAttribute("aria-selected"),
      isNew: b.classList.contains("ns-new"), h: b.getBoundingClientRect().height })),
    empty: t(q("#ns-projects .ns-empty")), name: q("#ns-name").value, nameErr: t(q("#ns-name-err")),
    role: (q('input[name="ns-role"]:checked') || {}).value, mandate: q("#ns-mandate").value, mandateHint: t(q("#ns-mandate-hint")),
    mandateErr: t(q("#ns-mandate-err")), submitDisabled: q("#ns-submit").disabled, submitText: t(q("#ns-submit")), pending: !q("#ns-pending").hidden,
    status: q("#ns-status").innerText, scriptInStatus: !!q("#ns-status script"), state: t(q("#ns-status .ns-state")) || "",
    pre: t(q("#ns-status pre")), link: q("#ns-status a.ns-link") ? q("#ns-status a.ns-link").getAttribute("href") : null,
    picked: t(q("#ns-picked")), scopes: [...document.querySelectorAll("#ns-scopes .ns-chip")].map((b) => ({ scope: b.dataset.scope, on: b.getAttribute("aria-checked"), h: b.getBoundingClientRect().height })),
    divider: t(q("#ns-projects .ns-divider")), busy: q("#ns-projects").getAttribute("aria-busy"),
    order: [...q("#ns-projects").children].map((c) => (c.classList.contains("ns-divider") ? "--divider--" : c.dataset.key || "(empty)")),
    disabledRows: [...q("#ns-projects").querySelectorAll(".ns-opt[disabled]")].map((b) => b.dataset.key),
    steps: [...document.querySelectorAll("#ns-status .ns-step")].map((s) => s.textContent),
    lanes: [...q("#ns-lane").options].map((o) => o.value + "=" + o.textContent), efforts: [...q("#ns-effort").options].map((o) => o.value + "=" + o.textContent),
    models: [...q("#ns-model").options].map((o) => o.value + "=" + o.textContent), modelOtherHidden: q("#ns-model-other").hidden,
    hash: SalaAddress.here(), sideOpen: document.body.classList.contains("side-open") };
})()"""

ROWS_LOADED = "document.querySelector('#ns-projects').getAttribute('aria-busy') === 'false'"

# The lanes, models and efforts (and what "use default" resolves to) come from api/spawn/options, a request of its own that
# also waits for `sala lane --json`; the project list does not wait for it, so the rows can be in a while before it. The page
# draws the options when they arrive (nsLoadOptions -> nsFillFixed); until then the three selects hold "use default" alone.
OPTIONS_LOADED = "document.querySelector('#ns-lane').options.length > 1"


def open_page(browser, served, width=390, height=844, dark=True, drawer=True) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(os.getpid())})
    browser.width, browser.height = width, height
    browser.open(f"{served['url']}/#s={FAKE}", dark=dark)
    browser.wait_ready(CHAT_READY)
    if width <= 760 and drawer:
        click(browser, "#side-open")
        wait_side(browser)


def click(browser, sel: str) -> None:
    browser.evaluate(f"document.querySelector({json.dumps(sel)}).click(); ''")


def ns(browser) -> dict:
    return browser.evaluate(NS)


def open_form(browser, served, width=1280, height=800, dark=True, scope="gamma") -> dict:
    """The form open on `scope` (the fake session is in example, so that is what it opens on; another scope is a chip click)."""
    open_page(browser, served, width, height, dark)
    click(browser, "#side-new")
    assert wait_for(browser, ROWS_LOADED, 10.0), ns(browser)
    assert wait_for(browser, OPTIONS_LOADED, 10.0), ns(browser)
    if scope:
        set_scope(browser, scope)
    return ns(browser)


def set_scope(browser, scope: str) -> None:
    if not browser.evaluate(f"document.querySelector('#ns-scopes .ns-chip[data-scope={scope}]').getAttribute('aria-checked') === 'true'"):
        click(browser, f"#ns-scopes .ns-chip[data-scope={scope}]")
    assert wait_for(browser, ROWS_LOADED, 10.0), ns(browser)


def pick(browser, key_: str) -> None:
    click(browser, f'#ns-projects .ns-opt[data-key="{key_}"]')


def unfold(browser) -> None:
    """The project box open: once a project is chosen it folds to one line, and the arrow opens it, as a person does."""
    browser.evaluate("(() => { const s = document.querySelector('#ns-summary'); if (!s.hidden && s.getAttribute('aria-expanded') === 'false') s.click(); return '' })()")


def set_value(browser, sel: str, value: str) -> None:
    """Typed text through the browser's own insertion (a focus, then Input.insertText), so the page's input handlers run."""
    browser.evaluate(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); e.focus(); e.select && e.select(); return '' }})()")
    browser.send("Input.insertText", {"text": value})

STATE_WORDS = {"queued": "Queued", "starting": "Starting the session", "ready": "Ready", "failed": "Did not start"}   # the headline of a queued session


def wait_state(browser, prefix: str, timeout: float = 10.0) -> dict:
    """Wait for the status headline to end with `prefix`; a queued session's stage may be given as queued, starting, ready or failed."""
    head, sep, last = prefix.rpartition(": ")
    prefix = head + sep + STATE_WORDS.get(last, last)
    assert wait_for(browser, f"(document.querySelector('#ns-status .ns-state') || {{}}).textContent?.endsWith({json.dumps(prefix)})", timeout), ns(browser)
    return ns(browser)


def open_more(browser) -> None:
    """Unfold "Lane, model, effort" (a closed <details> cannot take the focus or typed text)."""
    browser.evaluate("document.querySelector('#ns-form details').open = true; ''")
