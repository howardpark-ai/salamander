"""The chat commands and hooks run as `python3 -I -S lib/...`, where no installed package can be imported (lib/chat.sh,
lib/hook.sh). A web-framework import anywhere on their way, a late one inside a function too, fails the command: with a
tapped prompt in the transcript every `sala chat send` once did.

Held here: each kind of send, `--tapped`, `--to`, `settle`, `remove` and the hooks with a tap open in the transcript,
and every module those paths import late, loaded in one `-I -S` process. Names and words are invented; every temporary
folder is removed as the test ends."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from sala_web import chatrendered as RN
from sala_web import chatsuperseded as SUP
from sala_web import promises as PM
from test_chat_send import NAME, ROOT, SID, _rm_tmp, box, hook, ok, sent  # noqa: F401 - _rm_tmp and box are fixtures

TAG = "[open-reply demo-tap]"


def sala(box, verb, *args, body=""):
    """`sala chat <verb>` as a user runs it: bin/salamander, lib/chat.sh, `python3 -I -S`."""
    state, env = box
    env = {**os.environ, **env}
    cmd = ["bash", str(ROOT / "bin" / "salamander"), "chat", verb, *args]
    return subprocess.run(cmd, input=body, capture_output=True, text=True, env=env, timeout=60)


def send(box, body, *args):
    """A send that names every earlier message as another topic (nothing here is read by the owner, and an unnamed
    unread one refuses the send). A tapped draft may not be named."""
    tapped = {i for _, drafts, ids, _ in SUP.taps(box[0]) for i in (*drafts, *ids)}
    earlier = ",".join(str(r["seq"]) for r in sent(box) if r["id"] not in tapped)
    return ok(sala(box, "send", *args, *(["--other-topic", earlier] if earlier else []), body=body))


def stamp(t: float) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def open_tap(box) -> dict:
    """A stored draft the owner tapped, and a transcript in which the session has read the tap's prompt and is working
    on it. Returns the draft's line."""
    send(box, "A draft.", "--kind", "news")
    draft = sent(box)[-1]
    now = time.time()
    SUP.add_tap(box[0], [draft["id"]], [draft["id"]], TAG, now=now - 2)
    folder = Path(box[1]["HOME"]) / ".claude" / "projects" / "demo-project"  # lib/common.sh SALA_PROJECTS
    folder.mkdir(parents=True)
    prompt = {"role": "user", "content": f"{TAG} write it afresh"}
    reply = {"role": "assistant", "content": [{"type": "text", "text": "Working."}]}
    lines = [{"type": "user", "uuid": "u-1", "timestamp": stamp(now), "origin": {"kind": "human"}, "message": prompt},
             {"type": "assistant", "uuid": "a-1", "timestamp": stamp(now), "message": reply}]
    (folder / f"{SID}.jsonl").write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")
    return draft


def test_every_kind_of_send_goes_through_with_a_tap_open(box):
    open_tap(box)
    send(box, "The answer.", "--kind", "answer")
    send(box, "Looking into it.", "--kind", "answer", "--interim")
    send(box, "The disk is full.", "--kind", "urgent", "--reason", "writes fail now")
    send(box, "A release went out.", "--kind", "news", "--soon")
    send(box, "The day so far.", "--kind", "news", "--briefing")
    assert [r["send"] for r in sent(box)][1:] == ["answer", "answer", "urgent", "news", "news"]


def test_the_tapped_draft_is_written_afresh(box):
    draft = open_tap(box)
    send(box, "The draft, written afresh.", "--kind", "answer", "--tapped", str(draft["seq"]))
    assert sent(box)[-1]["tapped"] == draft["seq"]


def test_a_promise_is_answered_settled_and_removed_with_a_tap_open(box):
    open_tap(box)
    words = ("one", "two", "three")
    promised = [send(box, f"I will look at {what}.", "--kind", "answer", "--interim") for what in words]
    opened = [r.stdout.split()[1] for r in promised]
    send(box, "One is done.", "--kind", "answer", "--to", f"q:{opened[0]}")
    send(box, "Two is done.", "--kind", "answer", "--no-promise")
    answer = sent(box)[-1]["id"]
    RN.record(box[0], NAME, [{"id": answer, "kind": "assistant", "text": "shown"}])
    records = {r["id"].removeprefix("q:"): r for r in PM.all_records(box[0])}
    assert set(opened) <= set(records), records
    ok(sala(box, "settle", opened[1], answer))
    ok(sala(box, "remove", opened[2]))
    after = {r["id"]: r["state"] for r in PM.all_records(box[0])}
    assert after[opened[1]] != PM.OPEN and after[opened[2]] != PM.OPEN


def test_the_hooks_run_with_a_tap_open(box):
    open_tap(box)
    hook(box, "prompt", prompt="Is it done?")
    hook(box, "stop", last_assistant_message="It is done.")


# Walks every import of the commands and hooks, the ones inside functions too, and loads each. Left out: the sessions
# table's reader (it needs h11; none of these commands lists sessions) and the signing of a key claim (it needs
# cryptography and says so when that is missing).
WALK = r"""
import ast, importlib, sys
from pathlib import Path
root = Path(sys.argv[1])
web, lib = root / "web" / "src" / "sala_web", root / "lib"
sys.path[:0] = [str(web.parent), str(lib)]
OFF_PATH = {("sala_web.sessions", "read_sleeping_sessions"), ("stackshot_key", "_crypto")}
todo, seen = ["chatsend", "chatsettle", "chatlog", "chatstore", "chatdelivered"], set()


def file_of(name):
    path = web / (name.split(".", 1)[1] + ".py") if name.startswith("sala_web.") else lib / (name + ".py")
    return path if path.is_file() else None


def imports(module, node):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and (module, child.name) in OFF_PATH:
            continue
        if isinstance(child, ast.Import):
            yield from (a.name for a in child.names)
        elif isinstance(child, ast.ImportFrom):
            base = ".".join(x for x in (("sala_web" if child.level else ""), child.module or "") if x)
            yield base
            if base == "sala_web":
                yield from (f"sala_web.{a.name}" for a in child.names if file_of(f"sala_web.{a.name}"))
        yield from imports(module, child)


while todo:
    name = todo.pop()
    if name in seen:
        continue
    seen.add(name)
    if name != "__future__":
        try:
            importlib.import_module(name)
        except ImportError as e:
            sys.exit(f"{name} does not load: {e}")
    if path := file_of(name):
        todo += imports(name, ast.parse(path.read_text(encoding="utf-8")))
loaded = sorted(m for m in sys.modules if m.split(".")[0] in ("starlette", "anyio"))
assert not loaded, loaded
print(" ".join(sorted(seen)))
"""


def test_every_late_import_of_these_paths_loads_without_the_web_framework():
    r = subprocess.run([sys.executable, "-I", "-S", "-c", WALK, str(ROOT)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert {"sala_web.chatstore", "sala_web.chatreturns", "sala_web.sessionref"} <= set(r.stdout.split()), r.stdout


def test_a_missing_module_is_named_in_the_error_line(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(ROOT / "lib"))
    import chatsend

    def fail(opts):
        raise ModuleNotFoundError("No module named 'demo_dep' at /some/path", name="demo_dep")

    monkeypatch.setattr(chatsend, "send", fail)
    monkeypatch.setattr(sys, "stdin", io.StringIO("Words."))
    assert chatsend.main(["--kind", "answer"]) == 1
    assert capsys.readouterr().err == "sala chat send: failed, nothing stored: ModuleNotFoundError: demo_dep\n"
