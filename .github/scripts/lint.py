#!/usr/bin/env python3
"""ruff and ShellCheck over the shell and library code, against a ratchet (tests.yml's `lint` job; CONTRIBUTING.md, *Lint*).

.github/lint-baseline.tsv records how many findings of each rule each file had when the checks came in. A run fails when a file has
more findings of a rule than recorded (a file or rule with no line has none); fewer is fine and is said, so the line can be lowered.
web/ is not covered here. Run it from the checkout with the two tools on PATH, at the versions the `lint` job pins:

    uv run --no-project --with ruff==0.17.8 --with shellcheck-py==0.11.0.1 python .github/scripts/lint.py [--update | --base <commit>]

--update rewrites the baseline from this run's findings. --base (CI) also holds the baseline to the one at <commit>: no rule's
total over all files may be higher than there, so a raised count does not let a new finding in. It is a total per rule, not per
file, so that code moved or split into other files keeps passing once the baseline is rewritten."""
import collections
import concurrent.futures
import json
import os
import re
import subprocess
import sys

BASELINE = os.path.join(".github", "lint-baseline.tsv")
# SC2034 (a variable unused here) and SC2154 (a variable not assigned here) are wrong as often as right in sourced files,
# where one file sets what another reads.
SHELLCHECK = ["shellcheck", "--severity=warning", "--exclude=SC2034,SC2154", "--format=json1"]
SHELL_SHEBANG = re.compile(rb"^#!.*[/ ](ba)?sh( |$)")


def tracked():
    out = subprocess.run(["git", "ls-files", "-z"], check=True, capture_output=True, text=True).stdout
    return [f for f in out.split("\0") if f and not f.startswith("web/") and os.path.isfile(f)]


def is_shell(path):
    if path.endswith(".sh"):
        return True
    if "." in os.path.basename(path):
        return False
    with open(path, "rb") as f:
        return bool(SHELL_SHEBANG.match(f.readline().rstrip()))


def ruff(files):
    p = subprocess.run(["ruff", "check", "--no-cache", "--output-format=json", *files], capture_output=True, text=True)
    if p.returncode not in (0, 1):
        sys.exit("lint: ruff failed (exit %s): %s" % (p.returncode, p.stderr.strip()))
    return [("ruff", os.path.relpath(c["filename"]), c["code"] or "syntax",
             "%s: %s" % (c["location"]["row"], c["message"])) for c in json.loads(p.stdout)]


def shellcheck_one(path):
    # One file a process: all of them in one needs more than 16 GB.
    p = subprocess.run([*SHELLCHECK, path], capture_output=True, text=True)
    if p.returncode not in (0, 1):
        sys.exit("lint: shellcheck failed on %s (exit %s): %s" % (path, p.returncode, p.stderr.strip()))
    return [("shellcheck", path, "SC%s" % c["code"], "%s: %s" % (c["line"], c["message"])) for c in json.loads(p.stdout)["comments"]]


def shellcheck(files):
    with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        return [f for found in pool.map(shellcheck_one, files) for f in found]


def parse_baseline(text):
    rows = (line.split("\t") for line in text.splitlines() if line.strip() and not line.startswith("#"))
    counts = {(tool, path, code): int(n) for tool, path, code, n in rows}
    for key, n in counts.items():
        if n < 1:   # a negative line would offset a raised one in the rule's total
            sys.exit("lint: the baseline line for %s %s %s has the count %d; a count is 1 or more" % (*key, n))
    return counts


def read_baseline():
    with open(BASELINE, encoding="utf-8") as f:
        return parse_baseline(f.read())


def rule_totals(baseline):
    totals = collections.Counter()
    for (tool, _, code), n in baseline.items():
        totals[tool, code] += n
    return totals


def raised_since(base, allowed):
    """The rules whose total in the baseline is higher than at <base>: (tool, code, there, here)."""
    def git(*args):
        p = subprocess.run(["git", *args], capture_output=True, text=True)
        if p.returncode:
            sys.exit("lint: the base %s could not be read: %s" % (base, p.stderr.strip()))
        return p.stdout
    if not git("ls-tree", base, "--", BASELINE):
        print("lint: %s has no baseline (the change that brings it in), so there is nothing to hold it to" % base)
        return []
    was = rule_totals(parse_baseline(git("show", "%s:%s" % (base, BASELINE))))
    return [(*rule, was[rule], n) for rule, n in sorted(rule_totals(allowed).items()) if n > was[rule]]


def write_baseline(counts):
    with open(BASELINE, "w", encoding="utf-8") as f:
        f.write("# tool, file, rule, findings allowed. Written by .github/scripts/lint.py --update; a number only goes down.\n")
        f.writelines("%s\t%s\t%s\t%d\n" % (*key, counts[key]) for key in sorted(counts))


def main(argv):
    base = argv[1] if len(argv) == 2 and argv[0] == "--base" else None
    if base is None and argv not in ([], ["--update"]):
        sys.exit("usage: lint.py [--update | --base <commit>]")
    files = tracked()
    found = ruff([f for f in files if f.endswith(".py")]) + shellcheck([f for f in files if is_shell(f)])
    counts = collections.Counter(f[:3] for f in found)
    if argv == ["--update"]:
        write_baseline(counts)
        print("lint: %s written, %d findings" % (BASELINE, len(found)))
        return 0
    allowed = read_baseline()
    over = sorted(k for k in counts if counts[k] > allowed.get(k, 0))
    for tool, path, code in over:
        key = (tool, path, code)
        print("NEW %s %s %s: %d findings, %d allowed. All of them:" % (tool, path, code, counts[key], allowed.get(key, 0)))
        for f in found:
            if f[:3] == key:
                print("    %s:%s" % (path, f[3]))
    raised = raised_since(base, allowed) if base else []
    for tool, code, was, now in raised:
        print("RAISED %s %s: the baseline allows %d, the base branch %d. A count only goes down: fix the finding or disable it on its line." % (tool, code, now, was))
    under = sum(1 for k in allowed if counts[k] < allowed[k])
    if under:
        print("lint: %d baseline lines are above what is there now; lower them with --update" % under)
    print("lint: %d findings, %s" % (len(found), "%d rules in files went over the baseline" % len(over) if over else "none new"))
    return 1 if over or raised else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
