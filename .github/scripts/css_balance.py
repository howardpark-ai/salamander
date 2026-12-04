#!/usr/bin/env python3
"""css_balance.py: every `{` of a stylesheet has its `}` (the `fast-check` job of tests.yml, for the css a fast-lane change touches).

Usage: css_balance.py <file.css>...
Comments and quoted strings are skipped, so a brace inside either does not count. A file fails when a `}` has no `{` before it, or
when `{` is left open at the end, or when a comment or a string is left open. Prints one line per problem; exit 1 on any problem
(an unreadable file too), 0 when every file balances. It checks braces only: the look and contrast tests are web/tests/test_theme_contrast.py.
"""
from __future__ import annotations

import sys


def problem(text: str) -> str | None:
    depth = 0
    i, n = 0, len(text)
    line = 1
    while i < n:
        c = text[i]
        if c == "\n":
            line += 1
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                return f"line {line}: a comment is never closed"
            line += text.count("\n", i, end)
            i = end + 2
            continue
        if c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\\":
                    j += 1
                if j < n and text[j] == "\n":
                    return f"line {line}: a string is not closed at the end of its line"
                j += 1
            if j >= n:
                return f"line {line}: a string is never closed"
            i = j + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return f"line {line}: a `}}` with no `{{` before it"
        i += 1
    return f"{depth} `{{` left open at the end" if depth else None


def main(paths: list[str]) -> int:
    if not paths:
        print("usage: css_balance.py <file.css>...", file=sys.stderr)
        return 2
    bad = 0
    for p in paths:
        try:
            with open(p, encoding="utf-8") as f:
                msg = problem(f.read())
        except (OSError, UnicodeDecodeError) as e:
            msg = f"unreadable: {e}"
        if msg:
            print(f"{p}: {msg}")
            bad = 1
        else:
            print(f"{p}: balanced")
    return bad


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
