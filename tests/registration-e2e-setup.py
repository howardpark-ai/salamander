#!/usr/bin/env python3
"""tests/registration-e2e-setup.py: the throwaway stackshot instance tests/registration-e2e.sh starts a REAL stackshot server on.

    python3 registration-e2e-setup.py <stackshot checkout> <instance folder> <port> [<an agent the page lists besides demo-main>]

Writes, under <instance folder> only (never the owner's board folder, never a live store): a stackshot.toml built from stackshot's own test fixture (tests/_instance.py of the
checkout, the same base its suites use) with every path inside the folder and the server on <port>, a page store with one project (projects/demo, its -main agent a
front agent), a fleet folder, and this machine's token (stackshot's own client.mint, which also writes <secrets>/client.url). Prints nothing on success.
It runs under the interpreter of a `server`-extra environment of the checkout (tests/registration-e2e.sh makes it with `uv sync`)."""
import json, os, pathlib, re, socket, sys

stack, root, port = sys.argv[1], pathlib.Path(sys.argv[2]), int(sys.argv[3])
extra = sys.argv[4] if len(sys.argv) > 4 else ""
sys.path[:0] = [stack, os.path.join(stack, "tests")]
import _instance

toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"),
                 ("project_touch", root / "touch"), ("rules", root / "RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^session_links = ".*"', 'session_links = ""'), (r"(?m)^git = true", "git = false"), (r"(?m)^latest_lookups = true", "latest_lookups = false"),
                 (r"(?m)^port = 8020", f"port = {port}"), (r"(?m)^every_minutes = 10", "every_minutes = 1440"), (r"(?m)^panel = true", "panel = false"),
                 (r'(?m)^board_url = ".*"', f'board_url = "http://127.0.0.1:{port}"'), (r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]')):
    toml, n = re.subn(pat, rep, toml, count=1); assert n == 1, pat
(root / "stackshot.toml").write_text(toml, encoding="utf-8")
(root / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True, exist_ok=True)
(root / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(root / "fleet/a/sessions.json").write_text("{}")
(root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
page = root / "brain/projects/demo.md"
page.write_text("---\ntype: project\ntitle: Demo\ndisplay-name: demo\nagents:\n  demo-main: talks to the owner\n" + (f"  background:\n    {extra}: works on the other board\n" if extra else "") + "status: active\n---\n\n# Demo\n", encoding="utf-8")

os.environ["STACKSHOT_CONFIG"] = str(root / "stackshot.toml")
from stackshot.fleet import client
client.mint(socket.gethostname())
os.environ.update(STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(root / "fleet"))
from stackshot.projects import pages
pages.cmd_registry(quiet=True)   # the registry the server's project verbs resolve a page key in (the scenarios build it the same way)
