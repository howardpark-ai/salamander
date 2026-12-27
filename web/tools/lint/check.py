"""Type check and lint of the web app as a ratchet: the findings in baseline.json pass, a new one fails.

Run from web/, after `npm ci` in tools/lint:
    uv run --frozen --with ruff==0.17.8 --with mypy==2.5.0 python tools/lint/check.py [ruff mypy tsc eslint] [--update]

A finding is counted per (tool, file, rule), so a line that only moves inside its file changes nothing. A count
above the baseline fails and lists every place of that rule in that file; a count below it passes and says to record
the gain. --update rewrites the baseline and refuses when the total of any rule grew, so code may move between files
but the baseline only shrinks.
"""

import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

WEB = Path(__file__).resolve().parents[2]
BASELINE = Path(__file__).with_name("baseline.json")
BIN = Path(__file__).with_name("node_modules") / ".bin"
TSC_LINE = re.compile(r"^(?P<file>[^(]+)\((?P<line>\d+),\d+\): error (?P<rule>TS\d+): (?P<text>.*)$")


def run(argv):
    """The tool's stdout. Exit 0 is clean, 1 or 2 is findings (tsc uses 2); anything else is a tool that did not run."""
    done = subprocess.run(argv, cwd=WEB, capture_output=True, text=True)
    if done.returncode not in (0, 1, 2) or (done.returncode and not done.stdout.strip()):
        sys.exit(f"{argv[0]} did not run (exit {done.returncode}):\n{done.stdout}{done.stderr}")
    return done.stdout


def relative(path):
    return Path(path).resolve().relative_to(WEB).as_posix() if Path(path).is_absolute() else Path(path).as_posix()


def ruff():
    out = run([sys.executable, "-m", "ruff", "check", "--output-format", "json", "src", "tests", "tools"])
    for f in json.loads(out):
        yield relative(f["filename"]), f["code"] or "syntax", f["location"]["row"], f["message"]


def mypy():
    out = run([sys.executable, "-m", "mypy", "--output", "json"])
    for line in out.splitlines():
        f = json.loads(line)
        if f["severity"] == "error":
            yield relative(f["file"]), f["code"] or "syntax", f["line"], f["message"]


def tsc():
    for line in run([str(BIN / "tsc"), "-p", "jsconfig.json", "--pretty", "false"]).splitlines():
        if found := TSC_LINE.match(line):
            yield relative(found["file"]), found["rule"], int(found["line"]), found["text"]
        elif line and not line.startswith(" "):
            sys.exit(f"tsc: {line}")


def eslint():
    out = run([str(BIN / "eslint"), "-c", "tools/lint/eslint.config.mjs", "-f", "json", "src/sala_web/static"])
    for result in json.loads(out):
        for f in result["messages"]:
            yield relative(result["filePath"]), f["ruleId"] or "syntax", f.get("line", 0), f["message"]


TOOLS = {"ruff": ruff, "mypy": mypy, "tsc": tsc, "eslint": eslint}


def totals(files):
    total = Counter()
    for rules in files.values():
        total.update(rules)
    return total


def main(argv):
    update = "--update" in argv
    names = [a for a in argv if a != "--update"] or list(TOOLS)
    if unknown := [n for n in names if n not in TOOLS]:
        sys.exit(f"unknown: {' '.join(unknown)} (the tools: {' '.join(TOOLS)})")
    baseline = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    failed = False
    for name in names:
        places = defaultdict(list)
        for file, rule, line, text in TOOLS[name]():
            places[file, rule].append((line, text))
        now = defaultdict(dict)
        for (file, rule), found in sorted(places.items()):
            now[file][rule] = len(found)
        known = baseline.get(name)
        if update:
            grown = totals(now) - totals(known) if known is not None else Counter()
            if grown:
                failed = True
                print(f"{name}: baseline kept, these rules have more findings than it records: {dict(grown)}")
            else:
                baseline[name] = now
            continue
        known = known or {}
        new = [((file, rule), found) for (file, rule), found in sorted(places.items())
               if len(found) > known.get(file, {}).get(rule, 0)]
        for (file, rule), found in new:
            failed = True
            print(f"{name}: {file}: {rule}: {len(found)} now, {known.get(file, {}).get(rule, 0)} in the baseline")
            for line, text in sorted(found):
                print(f"    {file}:{line}: {text}")
        gone = sum(max(0, n - now.get(file, {}).get(rule, 0))
                   for file, rules in known.items() for rule, n in rules.items())
        print(f"{name}: {sum(totals(now).values())} findings, {'NEW ones above' if new else 'none new'}"
              + (f", {gone} fewer than the baseline (record it: check.py {name} --update)" if gone else ""))
    if update:
        BASELINE.write_text(json.dumps(baseline, indent=1, sort_keys=True) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
