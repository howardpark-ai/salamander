#!/usr/bin/env bash
# changed.sh — what a change touches, for the `changes` job of tests.yml: three lines in $GITHUB_OUTPUT's
# form, `sala=<true|false>` (a suite has to run), `web=<true|false>` (the web app's tests run: something under web/ changed, or a lib/ or
# bin/ file that a web test names did, and web/pyproject.toml exists at <to>), `suites=<all|names…|>` (which suites: below) and
# `webtests=<all|files…|>` (which web test files: below).
# A change under .github/ counts for both: the gate itself changed, and running everything is what catches a wrong gate.
# THE SUITES. `sala` used to be "something outside web/ changed", which ran all ~46 suites for a one-line docs fix.
# tests/suitemap.sh --select now answers from tests/suites.map (the tracked files each suite opens, measured): `all`, the names of
# the suites whose files the change touches, or nothing (a docs change, a file no suite opens). `sala` is true exactly when that
# answer is not empty. tests.yml runs the named suites on a pull request and EVERY suite in a merge-queue entry (changed.sh is given a range it cannot resolve), so a file the map
# does not know about is caught there, before the merge. A range it cannot resolve is `all`, as for the web tests below.
# THE WEB TESTS. A change under web/ or .github/ runs every web test file (`webtests=all`), as before. A change to a lib/ or bin/ file
# also runs the web test files whose text names it (tests/suitemap.sh --select-web, NAMING in its header): PR 487 changed lib/op.sh,
# which web/tests/test_oplog.py sources, and no web test ran on the PR while every queue entry failed. `web` is true then, and
# `webtests` names the files (paths relative to web/, space-separated; `all` when most web tests name the file). tests.yml's
# `web-shard` jobs deal only those files to the shards (.github/scripts/web-shard.sh, WEB_TESTS). A range it cannot resolve is `all`.
# A MERGE-QUEUE ENTRY'S WEB TESTS. tests.yml gives a queue entry the range `none HEAD` (every suite, in full) plus a second range, <webfrom> <webto>:
# the entry's base_sha and head_sha, that is its own change on top of what the queue already tested. Only the web decision (`web`, `webtests`) is
# made on that range, and the web tests are skipped (web=false) when it touches nothing they read: nothing under web/ or .github/ (the shard plan
# scripts live there), not tests/suites.map or tests/suitemap.sh, no lib/ or bin/ file a web test names, and no other file (docs, README.md, tests/*.sh, install.sh…) whose basename appears
# anywhere in web/tests/ (grep -rlF; a docstring mention over-triggers, which errs toward running them; a grep that fails, or no web/tests, runs them; a deleted or moved file counts by both names). A <webfrom> or <webto> that is empty or
# cannot be resolved, or a failed selection, runs them in full, as before. The suites are never touched by it.
# Usage: changed.sh <from> <to> [<webfrom> <webto>]   two commits of the checkout it runs in. A <from> it cannot resolve (a new branch's zero
# sha, a shallow clone, `none`) counts as everything changed. The file list and the verdict go to stderr, for the log.
set -euo pipefail
from="${1:?usage: changed.sh <from> <to> [<webfrom> <webto>]}"; to="${2:?usage: changed.sh <from> <to> [<webfrom> <webto>]}"
queueweb=false; wfrom="$from"; wto="$to"
if [ "$#" -ge 4 ]; then queueweb=true; wfrom="${3:-none}"; wto="${4:-none}"; fi   # an empty <webfrom> or <webto> is a range that cannot be resolved: the web tests run
has() { git cat-file -e "$1^{commit}" 2>/dev/null; }
sala=false; web=false; suites=; webtests=
if has "$from" && has "$to"; then
    files="$(git diff --name-only --no-renames "$from" "$to")"   # --no-renames: a moved file is both names (a lib/ file moved into web/ is still a sala change)
    echo "changed: $(git rev-parse --short "$from")..$(git rev-parse --short "$to"), $(echo "$files" | grep -c . || true) file(s)" >&2
    [ -z "$files" ] || echo "$files" | sed 's/^/  /' >&2
    # the tool reads this checkout (the one changed.sh runs in); any failure of it counts as everything, never as nothing
    suites="$(SUITEMAP_ROOT="$(git rev-parse --show-toplevel)" bash "$(dirname "$0")/../../tests/suitemap.sh" --select "$from" "$to")" \
        || { echo "changed: tests/suitemap.sh --select failed: every suite runs" >&2; suites=all; }
else
    echo "changed: no range $from..$to in this checkout: every suite counts as changed" >&2
    suites=all
fi
# the web decision reads <wfrom>..<wto>: the range above, except for a queue entry's own
if has "$wfrom" && has "$wto" && wfiles="$(git diff --name-only --no-renames "$wfrom" "$wto")"; then
    [ "$queueweb" = false ] || echo "changed: web range $(git rev-parse --short "$wfrom")..$(git rev-parse --short "$wto"), $(echo "$wfiles" | grep -c . || true) file(s)" >&2
    while IFS= read -r f; do
        case "$f" in '') ;; web/*|.github/*) web=true; webtests=all ;; esac
        if [ "$queueweb" = true ]; then case "$f" in tests/suites.map|tests/suitemap.sh) web=true; webtests=all ;; esac; fi
    done <<< "$wfiles"
    if [ "$queueweb" = true ] && [ "$web" != true ]; then   # any other file (docs, README, tests/, install.sh…) that a web test reads, often by a path built from pieces: its basename in web/tests/
        wtd="$(git rev-parse --show-toplevel)/web/tests"
        while IFS= read -r f; do
            case "$f" in ''|web/*|.github/*|lib/*|bin/*) continue ;; esac
            rc=0; grep -rlF -e "$(basename "$f")" "$wtd" >/dev/null 2>&1 || rc=$?
            [ "$rc" = 1 ] || { [ "$rc" = 0 ] || echo "changed: grep of web/tests failed (exit $rc): the web tests run" >&2; web=true; webtests=all; break; }
        done <<< "$wfiles"
    fi
    if [ "$web" != true ]; then   # nothing under web/ or .github/: only the web tests that name a changed lib/ or bin/ file
        webtests="$(SUITEMAP_ROOT="$(git rev-parse --show-toplevel)" bash "$(dirname "$0")/../../tests/suitemap.sh" --select-web "$wfrom" "$wto")" \
            || { echo "changed: tests/suitemap.sh --select-web failed: every web test runs" >&2; webtests=all; }
        [ -z "$webtests" ] || web=true
    fi
else
    echo "changed: no web range $wfrom..$wto in this checkout: the web tests count as changed" >&2
    web=true; webtests=all
fi
[ -z "$suites" ] || sala=true
at="$(has "$to" && echo "$to" || echo HEAD)"
if [ "$web" = true ] && ! git cat-file -e "$at:web/pyproject.toml" 2>/dev/null; then
    echo "changed: no web/pyproject.toml at $at: no web tests to run" >&2; web=false
fi
[ "$web" = true ] || webtests=
echo "changed: sala=$sala web=$web suites=${suites:-<none>} webtests=${webtests:-<none>}" >&2
echo "sala=$sala"; echo "web=$web"; echo "suites=$suites"; echo "webtests=$webtests"
