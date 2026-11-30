#!/usr/bin/env python3
"""combine_parts.py: write each combined file from the part files that make it (CONTRIBUTING.md, *Generated files*).

A page that many pull requests edit is kept as one file per part, so two pull requests that each add or change a part never
conflict, and the page itself is made here: the bytes of the parts, in the order of their names, one after the other.

    python3 .github/scripts/combine_parts.py            rewrite every combined file from its parts
    python3 .github/scripts/combine_parts.py --check    change nothing; exit 1, one line per combined file that is not what its parts make

A part is `NNN-<words>.md`: the three digits set its place (010, 020, ... leave room: a new part takes a free number between two
others, or the next one at the end), the words say what it is. Any other file in a parts folder (a README.md, say) stops the generator. A part holds whole lines and the last one ends with a newline.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
# combined file -> the folder of its parts
PAGES = {
    "docs/subcommands.md": "docs/subcommands",
    "web/README.md": "web/readme",
}


def made_from(parts_dir):
    for p in sorted((ROOT / parts_dir).iterdir()):
        if not re.fullmatch(r"[0-9]{3}-.+\.md", p.name):
            sys.exit(f"combine_parts: {p.relative_to(ROOT)} is not named NNN-<words>.md; rename it or move it out of {parts_dir}/")
    parts = sorted(p for p in (ROOT / parts_dir).glob("*.md") if p.is_file())
    if not parts:
        sys.exit(f"combine_parts: no part in {parts_dir}/")
    data = b""
    for p in parts:
        b = p.read_bytes()
        if not b.endswith(b"\n"):
            sys.exit(f"combine_parts: {p.relative_to(ROOT)} does not end with a newline")
        data += b
    return data


def main(argv):
    if argv not in ([], ["--check"]):
        sys.exit(__doc__)
    stale = []
    for page, parts_dir in PAGES.items():
        want = made_from(parts_dir)
        path = ROOT / page
        if path.exists() and path.read_bytes() == want:
            continue
        stale.append(page)
        if not argv:
            path.write_bytes(want)
    if argv and stale:
        for page in stale:
            print(f"combine_parts: {page} is not what the parts in {PAGES[page]}/ make")
        return 1
    for page in stale:
        print(f"combine_parts: wrote {page}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
