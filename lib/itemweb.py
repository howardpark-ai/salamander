#!/usr/bin/env python3
"""itemweb.py: where a board item's page is, by the board the item is on (web/src/sala_web/itemref.py is the one reader of an item reference).

    itemweb.py page <ref>    the item's page address on stdout (<web>/items/<id>), or nothing: no board address is known for it
    itemweb.py map           one line per board of the boards file: <name> TAB <web address>  (the address is empty when the file gives none)

A reference is `7`, `s7`, `<board name>#7` or `<board name>#s7`. A board of the boards file (SALA_WEB_BOARDS, else
$XDG_CONFIG_HOME/stackshot/boards.toml) is linked under its own `web` address; every other reference is this board's, under SALA_STACKSHOT_WEB.
Never fails: any problem prints nothing and exits 0, so a caller falls back to its plain text. Run as `python3 -I -S`."""
from __future__ import annotations

import importlib.util
import os
import sys


def _itemref():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "..", "web", "src", "sala_web", "itemref.py")
    spec = importlib.util.spec_from_file_location("sala_itemref", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sala_itemref"] = mod      # a dataclass module looks itself up here
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str]) -> int:
    try:
        ir = _itemref()
        if argv[:1] == ["page"] and len(argv) == 2:
            ref = ir.parse(argv[1])
            route = ir.boards(os.environ.get("SALA_STACKSHOT_WEB", "").strip()).route(ref) if ref else None
            url = route.page_url() if route else ""
            if url and not any(c in url for c in " \t\r\n<>|"):
                print(url)
        elif argv == ["map"]:
            for name, b in sorted(ir.other_boards().items()):
                print(f"{name}\t{b.web}")
    except Exception:       # noqa: BLE001 - this helper only ever adds a link
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
