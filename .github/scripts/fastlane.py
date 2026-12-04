#!/usr/bin/env python3
"""fastlane.py: may this change skip the heavy test shards? The `changes` job of tests.yml asks (CONTRIBUTING.md, *The fast lane*).

Usage: fastlane.py <base> <head>      two commits of the checkout it runs in

The diff is the merge base of <base> and <head> against <head>, so a base that moved on does not count the other side's changes.
Prints `key=value` lines on stdout, in $GITHUB_OUTPUT's form, and the reason on stderr:
  fast=true|false   true only when every rule below holds
  css=<files>       the touched .css files, space separated (the fast-check job checks their braces)
  i18n=true|false   an i18n-*.js file is touched
  docs=true|false   a docs/ file is touched
FAILS CLOSED: any error (a missing commit, no merge base, git failing, output that does not parse, an exception) prints fast=false
and exits 0, so the workflow step never fails on its own and the full path is the only thing an error can lead to.

THE RULES. A change is fast when, in its diff, ALL of these hold:
  - at least one file changed (an empty diff is not fast: there is nothing to judge);
  - every file is added or modified as a plain file (mode 100644 before and after; a rename, copy, delete, type change, mode change
    or symlink is not fast), and none is binary (git shows a binary file's counts as `-`);
  - every file is on the allow list below, and a path with any character outside letters, digits and `._/-` is not (so no quoting
    or option-looking name can slip past a pattern);
  - added plus deleted lines, over all files, are at most MAX_LINES (40).
THE ALLOW LIST: web/src/sala_web/static/*.css, web/src/sala_web/static/i18n-*.js, and docs/**/*.md. Everything else is off it, which
covers tests/, web/tests/, .github/, pyproject.toml, uv.lock and every .py, .sh and .html file without naming them. A docs file
that a suite other than `destination` (the one suite fast-check runs) reads stays on the full path too: tests/suites.map, read at the
merge base, names it on a `suite` line, a `full` glob matches it, or it does not name it at all; a map that cannot be read or parsed
is not fast. web/README.md and
web/readme/*.md are NOT docs here: the web tests read them (web/tests names README in many files), and changed.sh runs those tests
for anything under web/, so they stay on the full path.
"""
from __future__ import annotations

import fnmatch
import re
import subprocess
import sys

MAX_LINES = 40
STATIC = "web/src/sala_web/static/"
SAFE_PATH = re.compile(r"^[A-Za-z0-9._/-]+$")
REGULAR = "100644"
ABSENT = "000000"


def allowed(path: str) -> str | None:
    """The kind of an allow-listed path (css, i18n, docs), or None."""
    if not SAFE_PATH.match(path) or ".." in path.split("/") or path.startswith("/"):
        return None
    if path.startswith(STATIC) and "/" not in path[len(STATIC):]:
        name = path[len(STATIC):]
        if name.endswith(".css") and len(name) > 4:
            return "css"
        if re.fullmatch(r"i18n-[A-Za-z0-9_-]+\.js", name):
            return "i18n"
        return None
    if path.startswith("docs/") and path.endswith(".md") and len(path) > len("docs/.md"):
        return "docs"
    return None


def parse_raw(raw: bytes) -> dict[str, tuple[str, str, str]]:
    """`git diff --raw -z -M` output → {path: (old mode, new mode, status)}. Raises ValueError on anything it does not understand."""
    fields = raw.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    out: dict[str, tuple[str, str, str]] = {}
    i = 0
    while i < len(fields):
        head = fields[i].decode("utf-8", "strict")
        m = re.fullmatch(r":(\d{6}) (\d{6}) [0-9a-f]+ [0-9a-f]+ ([A-Z])(\d*)", head)
        if not m:
            raise ValueError(f"unreadable raw entry {head[:60]!r}")
        old, new, status, score = m.groups()
        if status in "RC":    # two paths follow; the entry is not fast, and its new path is the one named
            if i + 2 >= len(fields):
                raise ValueError("truncated rename entry")
            path = fields[i + 2].decode("utf-8", "strict")
            i += 3
        else:
            if i + 1 >= len(fields):
                raise ValueError("truncated entry")
            path = fields[i + 1].decode("utf-8", "strict")
            i += 2
        out[path] = (old, new, status)
    return out


def parse_numstat(numstat: bytes) -> dict[str, int | None]:
    """`git diff --numstat -z --no-renames` output → {path: added + deleted, or None for a binary file}."""
    fields = numstat.split(b"\0")
    if fields and fields[-1] == b"":
        fields.pop()
    out: dict[str, int | None] = {}
    for f in fields:
        m = re.fullmatch(r"(\d+|-)\t(\d+|-)\t(.+)", f.decode("utf-8", "strict"), re.DOTALL)
        if not m:
            raise ValueError(f"unreadable numstat entry {f[:60]!r}")
        a, d, path = m.groups()
        out[path] = None if "-" in (a, d) else int(a) + int(d)
    return out


FAST_SUITE = "destination"   # the one suite fast-check runs, so a docs file only it reads may take the fast lane


def parse_map(text: str) -> tuple[list[str], list[str], dict[str, set[str]]]:
    """tests/suites.map → (full globs, none globs, {path: suites that name it on a `suite` line}). Raises ValueError on a line it cannot read."""
    full: list[str] = []
    none: list[str] = []
    named: dict[str, set[str]] = {}
    for line in text.splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        kind, rest = words[0], words[1:]
        if kind == "full":
            full += rest
        elif kind == "none":
            none += rest
        elif kind == "suite" and rest:
            for path in rest[1:]:
                named.setdefault(path, set()).add(rest[0])
        elif kind in ("text", "firstline") and rest:
            pass
        else:
            raise ValueError(f"unreadable line in tests/suites.map: {line[:60]!r}")
    return full, none, named


def read_by_suite(path: str, suitemap: tuple[list[str], list[str], dict[str, set[str]]]) -> str | None:
    """Why a docs file is not fast-lane material: a `full` glob matches it, a suite other than FAST_SUITE opens it, or the map does not know it. None when only fast-check's suite reads it or no suite does."""
    full, none, named = suitemap
    if any(fnmatch.fnmatchcase(path, g) for g in full):
        return "a `full` line of tests/suites.map matches it"
    others = sorted(named.get(path, set()) - {FAST_SUITE})
    if others:
        return "suite " + ", ".join(others) + " reads it"
    if path in named or any(fnmatch.fnmatchcase(path, g) for g in none):
        return None
    return "tests/suites.map does not name it"


def judge(raw: bytes, numstat: bytes, suitemap: str | None) -> tuple[bool, str, dict[str, object]]:
    """(fast?, reason, outputs) for the two git outputs and the text of tests/suites.map. Pure: no git, so the table of cases runs on bytes."""
    try:
        files = parse_raw(raw)
        counts = parse_numstat(numstat)
        if suitemap is None:
            raise ValueError("tests/suites.map could not be read")
        mapped = parse_map(suitemap)
    except (ValueError, UnicodeDecodeError) as e:
        return False, f"cannot read the diff: {e}", {}
    if not files:
        return False, "no file changed", {}
    if set(files) != set(counts):
        return False, "the two views of the diff name different files", {}
    kinds: set[str] = set()
    css: list[str] = []
    total = 0
    for path in sorted(files):
        old, new, status = files[path]
        if status not in ("A", "M"):
            return False, f"{path}: status {status} (a rename, copy, delete or type change)", {}
        if new != REGULAR or old not in (ABSENT, REGULAR):
            return False, f"{path}: mode {old} -> {new} (not a plain file, or its mode changed)", {}
        kind = allowed(path)
        if kind is None:
            return False, f"{path}: not on the allow list", {}
        if kind == "docs":
            why = read_by_suite(path, mapped)
            if why:
                return False, f"{path}: {why}", {}
        n = counts[path]
        if n is None:
            return False, f"{path}: binary", {}
        total += n
        kinds.add(kind)
        if kind == "css":
            css.append(path)
    if total > MAX_LINES:
        return False, f"{total} added plus deleted lines (the limit is {MAX_LINES})", {}
    outs = {"css": " ".join(css), "i18n": "i18n" in kinds, "docs": "docs" in kinds}
    return True, f"{len(files)} file(s), {total} line(s), all on the allow list", outs


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def decide(base: str, head: str) -> tuple[bool, str, dict[str, object]]:
    for rev in (base, head):
        if not rev or rev.startswith("-"):
            return False, f"not a revision: {rev!r}", {}
        git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    mb = git("merge-base", base, head).decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40,64}", mb):
        return False, "no merge base", {}
    common = ["--no-ext-diff", "--no-textconv", "-z", mb, head]
    raw = git("diff", "--raw", "--no-abbrev", "-M", "-C", *common)
    numstat = git("diff", "--numstat", "--no-renames", *common)
    try:
        suitemap = git("show", f"{mb}:tests/suites.map").decode("utf-8", "strict")
    except (subprocess.CalledProcessError, UnicodeDecodeError):
        suitemap = None
    return judge(raw, numstat, suitemap)


def main(argv: list[str]) -> int:
    try:
        if len(argv) != 3:
            raise ValueError("usage: fastlane.py <base> <head>")
        fast, reason, outs = decide(argv[1], argv[2])
    except Exception as e:    # fail closed, whatever it was
        fast, reason, outs = False, f"error: {type(e).__name__}: {str(e)[:200]}", {}
    print(f"fastlane: {'fast' if fast else 'full path'}: {reason}", file=sys.stderr)
    print(f"fast={'true' if fast else 'false'}")
    print(f"css={outs.get('css', '')}")
    print(f"i18n={'true' if outs.get('i18n') else 'false'}")
    print(f"docs={'true' if outs.get('docs') else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
