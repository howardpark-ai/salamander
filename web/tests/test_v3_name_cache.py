"""The display name the /v3 header keeps in the browser (static/v3-menu.js keepName writes it, static/v3-rail.js reads it at start), the part that needs no
browser: both marked blocks are run in node against a stand-in for localStorage. Addresses are invented.

Held: a name is kept under its own address and read back for the address that is signed in; a second account's name never lands on the first's key; leaving
the account (the sign-out and switch links) leaves nothing to show the next person; the older single key is dropped and never read.

What a wrong answer costs: the header of one account showing another account's name until the answer comes, or for good when the account source is down."""

from __future__ import annotations

import json
import re
import subprocess

from sala_web import app as A
from helpers_v3_shell import NODE, needs_node

MENU_JS = A.STATIC / "v3-menu.js"
RAIL_JS = A.STATIC / "v3-rail.js"


def block(path, tag):
    m = re.search(r"// <" + tag + r">[^\n]*\n([\s\S]*?)// </" + tag + ">", path.read_text())
    assert m, f"the marked block {tag} is gone"
    return m.group(1)


def run(steps):
    """Run `steps` (JS, using `store`, keepName and keptNameOf) against a fake localStorage; its final `out` as JSON, with the store's entries."""
    prog = ("const data = new Map(); const store = { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), removeItem: (k) => data.delete(k) };\n"
            + block(MENU_JS, "name-cache") + block(RAIL_JS, "kept-name") + steps
            + "\nconsole.log(JSON.stringify({ out, keys: [...data.keys()].sort() }));\n")
    return json.loads(subprocess.run([NODE, "-e", prog], check=True, capture_output=True, text=True).stdout)


@needs_node
def test_a_name_is_kept_under_its_address_and_read_back_for_the_signed_in_account():
    got = run("keepName(store, 'a@example.com', 'Ada'); const out = keptNameOf(store);")
    assert got["out"] == "Ada" and "sala-v3-name:a@example.com" in got["keys"] and "sala-v3-name" not in got["keys"]


@needs_node
def test_a_second_accounts_name_never_sits_on_the_first_accounts_key():
    got = run("keepName(store, 'a@example.com', 'Ada'); keepName(store, 'b@example.com', 'Bo'); const out = [keptNameOf(store), store.getItem('sala-v3-name:a@example.com')];")
    assert got["out"] == ["Bo", None] and got["keys"] == ["sala-v3-name:b@example.com", "sala-v3-who"]


@needs_node
def test_leaving_the_account_leaves_no_name_for_the_next_person_to_see():
    got = run("keepName(store, 'a@example.com', 'Ada'); keepName(store, '', ''); const out = keptNameOf(store);")
    assert got["out"] == "" and got["keys"] == []
    got = run("keepName(store, 'a@example.com', 'Ada'); keepName(store, 'a@example.com', ''); const out = keptNameOf(store);")   # an empty name takes it away
    assert got["out"] == "" and got["keys"] == []


@needs_node
def test_the_older_single_key_is_dropped_and_never_shown():
    got = run("store.setItem('sala-v3-name', 'Old'); const before = keptNameOf(store); keepName(store, 'a@example.com', 'Ada'); const out = [before, keptNameOf(store)];")
    assert got["out"] == ["", "Ada"] and "sala-v3-name" not in got["keys"]
