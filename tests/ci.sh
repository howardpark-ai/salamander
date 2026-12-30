#!/usr/bin/env bash
# The CI gate's helpers (.github/scripts/, Wed Oct 14th 2026), which decide what the runners run. They stay tested
# because a wrong `sala=false` merges a sala change with no suite run (release.sh reads a skipped job as a verdict).
# changed.sh against a throwaway repo with a tests/suites.map of its own:
# a sala-only change, the CI's own files without and with web/, web/ created, a web-only change, both, docs (no suite), web/
# removed, an empty diff, no range: `sala=`, `web=` and `suites=` exactly.
# tests/suitemap.sh (Tue Oct 27th 2026), which names the suites a pull request runs, against another throwaway repo
# with a hand-made map of three suites: --select for each rule (a suite file, a mapped file, a full file, comments only in a
# full file, a code line beside the comments, a shebang, a mode change, docs, an unmapped file, a changed suite line, a changed
# full line, a deleted mapped file, .github/, web/, no range, no map) and --check clean and for each kind of problem.
# gate.sh (the decision of tests.yml's `gate` job) over a table of result mixes: all success, a skip by design, a skip that
# is not by design, a failure, a cancel, `changes` failed with the rest skipped, a missing or unknown result; and for the fast lane
# the same table with `fast-check` and `fast` (passed, failed, cancelled, skipped, missing; a skipped need on the full path still fails).
# fastlane.py (the fast-lane qualifier) against a throwaway repo: css, i18n and docs alone, 40 and 41 lines, added plus deleted lines,
# a .py file, a file under tests/, .github/, pyproject.toml, web/README.md, a rename, a delete, a binary, a mode change, a symlink, a
# path with a space, an empty diff, a missing base or head, bad arguments, and garbage bytes for the judgment: all fast=false but the
# allowed ones. css_balance.py (the brace check of the fast-check job) over balanced and unbalanced text.
# tests.yml's own line that sets `-j` for a suites-shard job, run with a stand-in nproc: two per CPU, never more than 8.
# suite-slot.sh (how many suites-shard jobs run their suites at once on one machine), with a stand-in nproc and a slot folder of its
# own: one slot per 10 CPUs and at least one; more jobs than slots never run together; a killed holder and a process a job leaves behind
# free the slot; past the wait limit a job runs anyway; the exit status is the command's; tests.yml runs its suites through it. A waiting
# merge-queue job gets the next slot ahead of a pull-request job that waited longer, and holds nobody back once it has one or is gone.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); mkdir -p "$HOME/bin"; export PATH="$HOME/bin:$PATH"
exec 8< "$HOME"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
SLOT_PIDS=()   # what the suite-slot.sh checks start, by PID: ended here when a check failed before ending it itself
trap 'for p in ${SLOT_PIDS[@]+"${SLOT_PIDS[@]}"}; do kill "$p" 2>/dev/null; done; rm -rf "$HOME"' EXIT
CHANGED="$ROOT/.github/scripts/changed.sh"

echo "== changed.sh"
R="$HOME/repo"; git init -q -b main "$R"; git -C "$R" config user.email t@t; git -C "$R" config user.name t
commit() {  # <message> <file>… → the commit; each file written with the message as its content
    local m="$1"; shift; local f
    for f in "$@"; do mkdir -p "$R/$(dirname "$f")"; echo "$m $f" > "$R/$f"; done
    git -C "$R" add -A; git -C "$R" commit -q -m "$m"; git -C "$R" rev-parse HEAD
}
remove() { git -C "$R" rm -q -r "$1"; git -C "$R" commit -q -m "rm $1"; git -C "$R" rev-parse HEAD; }
expect() {  # <from> <to> <sala> <web> <suites> <label> [<webtests>]: the four output lines, exactly (webtests: `all` when web is true, unless given)
    local out rc wt=${7-}; [ -n "${7+x}" ] || { [ "$4" = true ] && wt=all || wt=; }
    out=$(cd "$R" && bash "$CHANGED" "$1" "$2" 2>"$HOME/changed.err"); rc=$?
    [ "$rc" = 0 ] && [ "$out" = "sala=$3"$'\n'"web=$4"$'\n'"suites=$5"$'\n'"webtests=$wt" ] && ok "$6: sala=$3 web=$4 suites=${5:-<none>} webtests=${wt:-<none>}" \
        || bad "$6: rc=$rc out=$(echo "$out" | paste -sd' ') log=$(paste -sd' ' "$HOME/changed.err")"
}
mkdir -p "$R/tests"; cat > "$R/tests/suites.map" <<'MAP'
full tests/lib.sh
none docs/* *.md
text gamma
suite alpha lib/a.sh
suite beta lib/a.sh lib/b.sh
suite gamma lib/c.sh
MAP
c0=$(commit base lib/a.sh lib/b.sh lib/c.sh README.md tests/alpha.sh tests/beta.sh tests/gamma.sh tests/lib.sh)
c1=$(commit sala lib/a.sh)
c2=$(commit ci .github/workflows/tests.yml)
c3=$(commit webadd web/pyproject.toml web/src/x.py)
c4=$(commit webonly web/src/x.py)
c5=$(commit both lib/a.sh web/src/x.py)
c6=$(commit ci2 .github/scripts/changed.sh)
c7=$(commit docs README.md CONTRIBUTING.md)
c8=$(remove web)
expect "$c0" "$c1" true false "alpha beta" "a sala change: the suites that open the file"
expect "$c1" "$c2" true false all "the CI's own files, no web/ yet: every suite"
expect "$c2" "$c3" false true "" "web/ created: the web tests alone, no suite names it"
expect "$c3" "$c4" false true "" "a web-only change: the web tests alone"
expect "$c4" "$c5" true true "alpha beta" "a change to both: both"
expect "$c5" "$c6" true true all "the CI's own files with web/ present: both, every suite"
expect "$c6" "$c7" false false "" "docs: no suite, no web test"
expect "$c7" "$c8" false false "" "web/ removed: nothing to test"
expect "$c0" "$c0" false false "" "an empty diff: nothing to test"
expect 0000000000000000000000000000000000000000 "$c7" true true all "no range (a zero sha), web/ present: everything"
expect none "$c8" true false all "no range, web/ absent: every suite"
expect "$c0" "$c7" true true all "the whole range: both"
expect HEAD^1 HEAD false false "" "HEAD^1 HEAD, the form tests.yml passes for a PR's merge commit (here web/ removed): resolved"

echo "== changed.sh: a lib/ or bin/ file that a web test names (webtests)"
# web/ comes back with three test files: test_a.py names lib/a.sh by its path, test_c.py names c.sh by its basename, test_x.py names no file of lib/
mkdir -p "$R/web/tests"; echo '[project]' > "$R/web/pyproject.toml"
printf 'import subprocess\nsubprocess.run(["bash", "-c", ". lib/a.sh"])\n' > "$R/web/tests/test_a.py"
printf 'SCRIPT = "c.sh"\n' > "$R/web/tests/test_c.py"; printf 'print("no file named here")\n' > "$R/web/tests/test_x.py"
git -C "$R" add -A; git -C "$R" commit -q -m "web tests"; w0=$(git -C "$R" rev-parse HEAD)
w1=$(commit t1 lib/a.sh); w2=$(commit t2 lib/b.sh); w3=$(commit t3 lib/c.sh); w4=$(commit t4 lib/a.sh lib/c.sh)
w5=$(commit t5 lib/a.sh web/src/x.py)
echo '# only a comment' >> "$R/lib/a.sh"; git -C "$R" add -A; git -C "$R" commit -q -m comment; w6=$(git -C "$R" rev-parse HEAD)
expect "$w0" "$w1" true true "alpha beta" "a lib file a web test names by its path: that test file, and web is on" tests/test_a.py
expect "$w1" "$w2" true false "beta" "a lib file no web test names: no web test (the suites as before)" ""
expect "$w2" "$w3" true true "gamma" "a lib file a web test names by its basename: that test file" tests/test_c.py
expect "$w3" "$w4" true true all "two files naming two of three web tests (more than half): every web test" all
expect "$w4" "$w5" true true "alpha beta" "a lib file and a file under web/: the web tests in full" all
expect "$w5" "$w6" true false "gamma" "a comment-only change to a file a web test names: no web test" ""
expect "$w0" "$w0" false false "" "no change: no web test" ""

echo "== changed.sh: a merge-queue entry (suites in full on 'none HEAD', the web decision on the entry's own base_sha..head_sha)"
qexpect() {  # <webfrom> <webto> <web> <webtests> <label>: changed.sh none HEAD <webfrom> <webto>; sala=true suites=all always
    local out rc; out=$(cd "$R" && bash "$CHANGED" none HEAD "$1" "$2" 2>"$HOME/changed.err"); rc=$?
    [ "$rc" = 0 ] && [ "$out" = "sala=true"$'\n'"web=$3"$'\n'"suites=all"$'\n'"webtests=$4" ] && ok "queue: $5: web=$3 webtests=${4:-<none>}, suites=all" \
        || bad "queue: $5: rc=$rc out=$(echo "$out" | paste -sd' ') log=$(paste -sd' ' "$HOME/changed.err")"
}
printf 'DOC = "docs/web-endpoints.md"\nREADME = "README.md"\n' > "$R/web/tests/test_docs.py"; git -C "$R" add -A; git -C "$R" commit -q -m "web test reading docs"
q0=$(git -C "$R" rev-parse HEAD)
q1=$(commit qdocs docs/zz-unnamed-note.md); q2=$(commit qweb web/src/x.py); q3=$(commit qci .github/workflows/tests.yml)
q4=$(commit qlibnamed lib/a.sh); q5=$(commit qlibfree lib/b.sh)
q6=$(commit qplan .github/scripts/web-shard.sh); q7=$(commit qselect tests/suitemap.sh); q8=$(commit qmap tests/suites.map)   # the map goes last: this commit overwrites the fixture's own
qexpect "$q0" "$q1" false "" "a docs-only entry whose basename no web test names: the web shards are skipped"
qexpect "$q1" "$q2" true all "a web/ file: the web shards run"
qexpect "$q2" "$q3" true all "tests.yml: the web shards run"
qexpect "$q3" "$q4" true tests/test_a.py "a lib/ file a web test names: that web test runs"
qexpect "$q4" "$q5" false "" "a lib/ file no web test names: skipped"
qexpect "$q5" "$q6" true all "the shard plan script: the web shards run"
qexpect "$q6" "$q7" true all "tests/suitemap.sh: the web shards run"
qexpect "$q7" "$q8" true all "tests/suites.map: the web shards run"
qexpect "$q0" "$q8" true all "a range holding several of the above: the web shards run"
q9=$(commit qendpoints docs/web-endpoints.md); q10=$(commit qreadme README.md); q11=$(remove docs/zz-unnamed-note.md); q12=$(commit qmoved docs/zz-other.md)
qexpect "$q8" "$q9" true all "docs/web-endpoints.md, a file a web test names: the web shards run"
qexpect "$q9" "$q10" true all "the root README.md, named by a web test: the web shards run"
qexpect "$q10" "$q11" false "" "a deleted docs file no web test names: skipped"
qexpect "$q11" "$q12" false "" "another docs file no web test names: skipped"
git -C "$R" mv docs/web-endpoints.md docs/zz-renamed.md; git -C "$R" commit -q -m "rename"; q13=$(git -C "$R" rev-parse HEAD)
qexpect "$q12" "$q13" true all "a docs file a web test names, renamed to an unnamed one: the old name counts, the web shards run"
mv "$R/web/tests" "$R/web/tests.off"
qexpect "$q11" "$q12" true all "web/tests absent (the name search cannot run): the web shards run"
mv "$R/web/tests.off" "$R/web/tests"
qexpect "" "$q1" true all "an empty base_sha: the web shards run"
qexpect "$q0" "" true all "an empty head_sha: the web shards run"
qexpect 0000000000000000000000000000000000000000 "$q1" true all "an unresolvable base: the web shards run"
qexpect "$q0" deadbeefdeadbeefdeadbeefdeadbeefdeadbeef true all "an unresolvable head: the web shards run"
out=$(cd "$R" && bash "$CHANGED" none HEAD 2>/dev/null); [ "$out" = "sala=true"$'\n'"web=true"$'\n'"suites=all"$'\n'"webtests=all" ] \
    && ok "queue: no web range given (a push to queue/**): everything, as before" || bad "queue: no web range given: $(echo "$out" | paste -sd' ')"
out=$(cd "$R" && bash "$CHANGED" "$q0" "$q1" 2>/dev/null); [ "$out" = "sala=false"$'\n'"web=false"$'\n'"suites="$'\n'"webtests=" ] \
    && ok "pull request form (two arguments): unchanged by the web range" || bad "pull request form: $(echo "$out" | paste -sd' ')"
grep -q 'changed.sh "\$from" "\$to" \${wargs\[@\]+"\${wargs\[@\]}"}' "$ROOT/.github/workflows/tests.yml" \
    && grep -q 'wargs=("\$QUEUE_BASE" "\$QUEUE_HEAD")' "$ROOT/.github/workflows/tests.yml" \
    && grep -q 'QUEUE_BASE: \${{ github.event.merge_group.base_sha }}' "$ROOT/.github/workflows/tests.yml" \
    && ok "tests.yml gives changed.sh the merge_group base_sha and head_sha" || bad "tests.yml does not pass the merge_group shas to changed.sh"

echo "== suitemap.sh"
TOOL="$ROOT/tests/suitemap.sh"
S="$HOME/sm"; git init -q -b main "$S"; git -C "$S" config user.email t@t; git -C "$S" config user.name t
put() { mkdir -p "$S/$(dirname "$1")"; cat > "$S/$1"; }   # <file>: the content on stdin
mkdir -p "$S/docs"; echo x > "$S/docs/root.txt"; git -C "$S" add -A; git -C "$S" commit -q -m root; root=$(git -C "$S" rev-parse HEAD)   # a commit with no map
for f in lib/a.sh lib/b.sh lib/c.sh lib/d.sh lib/e.sh bin/salamander tests/alpha.sh tests/beta.sh tests/gamma.sh tests/lib.sh; do
    printf '#!/usr/bin/env bash\n# a comment\n\necho %s\n' "$f" | put "$f"
done
# NAMING: what the TEXT of a test names (not on the map's lines): alpha sources lib/d.sh; beta only has look-alikes of it
printf '#!/usr/bin/env bash\n. "$ROOT/lib/d.sh"\n' | put tests/alpha.sh
printf '#!/usr/bin/env bash\necho xd.sh "$X/d.sh" mod-d.sh tests/d.sh\n' | put tests/beta.sh
printf 'x = "lib/b.sh"; y = "lib/d.sh"\n' | put web/tests/test_w.py; printf 'y = "d.sh"\n' | put web/tests/test_z.py; printf 'y = ("d.sh")\n' | put web/tests/test_q.py
printf 'import helperw\n' | put web/tests/test_y.py; printf 'E = "lib/e.sh"\n' | put web/tests/helperw.py
echo "print('x')" | put web/src/x.py; echo "# docs" | put docs/x.md; echo "# readme" | put README.md; echo "# notes" | put NOTES.md; echo "name: w" | put .github/workflows/w.yml
put tests/suites.map <<'MAP'
# a hand-made map of three suites
full bin/salamander tests/lib.sh
none docs/* NOTES.md
text gamma
firstline beta
suite alpha lib/a.sh
suite beta lib/a.sh lib/b.sh
suite gamma lib/c.sh lib/d.sh lib/e.sh web/src/x.py README.md
MAP
git -C "$S" add -A; git -C "$S" commit -q -m base; B=$(git -C "$S" rev-parse HEAD)
variant() {  # <commands run inside the repo, on top of base> → the commit they make (additions, changes and deletions)
    git -C "$S" checkout -q -f "$B"; git -C "$S" clean -fdq
    ( cd "$S" && eval "$1" ) >/dev/null 2>&1; git -C "$S" add -A; git -C "$S" commit -q --allow-empty -m v; git -C "$S" rev-parse HEAD
}
sel() { SUITEMAP_ROOT="$S" bash "$TOOL" --select "$1" "$2" 2>"$HOME/sel.err"; }
want() {  # <label> <expected stdout> <commands>: --select base..variant prints the expected line and exits 0
    local v out rc; v=$(variant "$3"); out=$(sel "$B" "$v"); rc=$?
    [ "$rc" = 0 ] && [ "$out" = "$2" ] && ok "select: $1 → ${2:-<none>}" || bad "select: $1: rc=$rc out='$out' want '$2' log=$(paste -sd'|' "$HOME/sel.err")"
}
want "a suite file (tests/beta.sh, code added)" "beta" 'echo "echo more" >> tests/beta.sh'
want "a mapped lib file (lib/b.sh)" "beta" 'echo "echo more" >> lib/b.sh'
want "a lib file two suites open (lib/a.sh)" "alpha beta" 'echo "echo more" >> lib/a.sh'
want "a full file (bin/salamander)" "all" 'echo "echo more" >> bin/salamander'
want "a full file, comments and blank lines only: the text suites" "gamma" 'printf "\n# a note\n   # another\n" >> bin/salamander'
want "comments and a code line together: the normal rule (full → all)" "all" 'printf "# a note\necho more\n" >> bin/salamander'
want "a comment line removed from a mapped file: the text suites" "gamma" "sed -i '/^# a comment/d' lib/b.sh"
want "the shebang changed: not a comment, the normal rule" "alpha beta" "sed -i '1s|.*|#!/bin/bash|' lib/a.sh"
want "a mode change alone is not a comment" "alpha beta" 'chmod +x lib/a.sh'
want "a code line changed beside a comment line" "beta" "sed -i 's/^echo lib.b.sh/echo changed/; s/^# a comment/# another/' lib/b.sh"
want "a comment-only change to a suite file: the text suites" "gamma" 'echo "# note" >> tests/beta.sh'
want "docs (none): no suite" "" 'echo more >> docs/x.md; echo more >> NOTES.md'
want "a README-like file a text suite reads as content: that suite" "gamma" 'echo more >> README.md'
want "a new unmapped file: everything" "all" 'echo "echo n" > lib/new.sh'
want "a new file that matches none: nothing" "" 'echo n > docs/new.md'
want "a suite line changed in the map: that suite" "alpha" "sed -i 's|^suite alpha .*|suite alpha lib/a.sh lib/b.sh|' tests/suites.map"
want "a suite line added for a new suite: that suite" "delta" "echo 'echo d' > tests/delta.sh; echo 'suite delta lib/c.sh' >> tests/suites.map"
want "the map's header changed: nothing" "" "sed -i '1s/.*/# another header/' tests/suites.map"
want "a full line changed in the map: everything" "all" "sed -i 's|^full .*|full bin/salamander|' tests/suites.map"
want "a none line changed in the map: everything" "all" "sed -i 's|^none .*|none docs/*|' tests/suites.map"
want "a text line changed in the map: everything" "all" "sed -i 's|^text .*|text alpha|' tests/suites.map"
want "a firstline line changed in the map: everything" "all" "sed -i 's|^firstline .*|firstline alpha|' tests/suites.map"
want "a mapped file deleted and dropped from the map (named only at the from end)" "beta" "git rm -q lib/b.sh; sed -i 's|^suite beta .*|suite beta lib/a.sh|' tests/suites.map"
want "a mapped file deleted, the map unchanged" "beta" 'git rm -q lib/b.sh'
want "a mapped file renamed is both names: the old one selects its suites, the new one is unmapped" "all" 'git mv lib/b.sh lib/b2.sh'
want "a change under .github/: everything" "all" 'echo more >> .github/workflows/w.yml'
want "a web file a suite names: that suite" "gamma" 'echo "print(2)" >> web/src/x.py'
want "a web file no suite names: nothing" "" 'echo "print(3)" > web/src/y.py'
want "two files whose union is every suite" "all" 'echo more >> lib/a.sh; echo more >> lib/c.sh'
want "two files, a union of two" "alpha beta" 'echo more >> lib/a.sh; echo more >> lib/b.sh'
want "a deleted suite file, named by no line: everything" "all" 'git rm -q tests/gamma.sh'
# NAMING: a changed lib/ file also reaches the suites whose text names it (lib/d.sh: gamma's line, alpha's text; beta only has look-alikes)
want "a lib file a suite's text names but the map does not: the map's suite and the naming one" "alpha gamma" 'echo "echo more" >> lib/d.sh'
want "… a change that is comments only: the text suites, as before" "gamma" 'echo "# a note" >> lib/d.sh'
want "a lib file no test text names: the map's suites only, as before" "gamma" 'echo "echo more" >> lib/c.sh'
want "a lib file the text of a suite names, unmapped (a new file): everything, as before" "all" 'echo "echo n" > lib/new.sh; echo ". lib/new.sh" >> tests/beta.sh'
v=$(variant 'echo more >> lib/a.sh')
out=$(sel "$root" "$v"); [ "$out" = all ] && ok "select: no map at the from end → all" || bad "no map at from: '$out'"
out=$(sel "$B" "$root"); [ "$out" = all ] && ok "select: no map at the to end → all" || bad "no map at to: '$out'"
out=$(sel 0000000000000000000000000000000000000000 "$v"); [ "$out" = all ] && ok "select: a from that does not resolve → all" || bad "bad from: '$out'"
out=$(sel "$B" nonsense); [ "$out" = all ] && ok "select: a to that does not resolve → all" || bad "bad to: '$out'"
out=$(sel "$B" "$B"); [ -z "$out" ] && ok "select: an empty diff → none" || bad "empty diff: '$out'"
v=$(variant 'echo more >> lib/b.sh'); sel "$B" "$v" >/dev/null
grep -q 'lib/b.sh: named by the suites beta' "$HOME/sel.err" && ok "select: the reason for each file goes to stderr" || bad "stderr: $(paste -sd'|' "$HOME/sel.err")"

echo "== suitemap.sh --select-web"
# four web test files: test_w names lib/b.sh and lib/d.sh, test_z and test_q name d.sh, test_y imports helperw.py, which names lib/e.sh
selw() { SUITEMAP_ROOT="$S" bash "$TOOL" --select-web "$1" "$2" 2>"$HOME/sel.err"; }
wantw() {  # <label> <expected stdout> <commands>
    local v out rc; v=$(variant "$3"); out=$(selw "$B" "$v"); rc=$?
    [ "$rc" = 0 ] && [ "$out" = "$2" ] && ok "select-web: $1 → ${2:-<none>}" || bad "select-web: $1: rc=$rc out='$out' want '$2' log=$(paste -sd'|' "$HOME/sel.err")"
}
wantw "a lib file one test names by its path (lib/b.sh)" "tests/test_w.py" 'echo "echo more" >> lib/b.sh'
wantw "a lib file three of four tests name (lib/d.sh, by path and by basename): most, so all" "all" 'echo "echo more" >> lib/d.sh'
grep -q '3 of 4 web test files name the change' "$HOME/sel.err" && ok "select-web: the log says most of the web tests name it" || bad "select-web log: $(paste -sd'|' "$HOME/sel.err")"
wantw "a lib file only a helper module names: the test that imports the helper" "tests/test_y.py" 'echo "echo more" >> lib/e.sh'
wantw "a lib file no test names (lib/a.sh)" "" 'echo "echo more" >> lib/a.sh'
wantw "a change that is comments only" "" 'echo "# a note" >> lib/b.sh'
wantw "a deleted lib file a test names" "tests/test_w.py" 'git rm -q lib/b.sh'
wantw "bin/salamander (a name with no dot counts by its path alone; no test has it)" "" 'echo "echo more" >> bin/salamander'
wantw "a change outside lib/ and bin/ (docs, a suite, web/): none (changed.sh runs the web tests for web/)" "" 'echo more >> docs/x.md; echo "echo more" >> tests/beta.sh; echo "print(2)" >> web/src/x.py'
wantw "two files, the web tests of both" "tests/test_w.py tests/test_y.py" 'echo "echo more" >> lib/b.sh; echo "echo more" >> lib/e.sh'
wantw "a conftest.py that names the file: every web test" "all" 'echo "# lib/a.sh" > web/tests/conftest.py; echo "echo more" >> lib/a.sh'
out=$(selw "$B" "$B"); [ -z "$out" ] && ok "select-web: an empty diff → none" || bad "select-web empty diff: '$out'"
out=$(selw "$B" nonsense); [ "$out" = all ] && ok "select-web: a range that does not resolve → all" || bad "select-web bad range: '$out'"
out=$(selw "$B" "$root"); [ -z "$out" ] && ok "select-web: a tree with no web/tests at the to end → none" || bad "select-web no tests: '$out'"

echo "== suitemap.sh --check"
chk() {  # <label> <expected line, as a substring> <commands run inside the repo, on the base tree>: exit 1 and that line
    local out rc; git -C "$S" checkout -q -f "$B"; git -C "$S" clean -fdq; ( cd "$S" && eval "$3" ) >/dev/null 2>&1; git -C "$S" add -A
    out=$(SUITEMAP_ROOT="$S" bash "$TOOL" --check 2>&1); rc=$?
    [ "$rc" = 1 ] && [[ $out == *"$2"* ]] && ok "check: $1" || bad "check: $1: rc=$rc want '$2' got '$out'"
}
git -C "$S" checkout -q -f "$B"; out=$(SUITEMAP_ROOT="$S" bash "$TOOL" --check 2>&1); rc=$?
[ "$rc" = 0 ] && [[ $out == "suitemap: ok (3 suites,"* ]] && ok "check: a clean map passes" || bad "check clean: rc=$rc $out"
chk "a suite with no line" "missing: no suite line for gamma: measure it (bash tests/suitemap.sh --measure gamma)" "sed -i '/^suite gamma/d' tests/suites.map"
chk "a suite line twice" "duplicate: alpha has more than one suite line" "echo 'suite alpha lib/a.sh' >> tests/suites.map"
chk "a suite line for a suite that is gone" "extra: a suite line for delta but no tests/delta.sh: delete the line" "echo 'suite delta lib/c.sh' >> tests/suites.map"
chk "a tracked file no line or glob covers" "unmapped: lib/new.sh: measure the suites that use it" "echo n > lib/new.sh"
chk "a file a line names that is not tracked" "stale: lib/gone.sh on alpha's line: re-measure (bash tests/suitemap.sh --measure alpha)" "sed -i 's|^suite alpha .*|suite alpha lib/a.sh lib/gone.sh|' tests/suites.map"
chk "a file removed while a line still names it" "stale: lib/b.sh on beta's line" "git rm -q lib/b.sh"
chk "a text name that is not a suite" "bad text name: nosuch is not a suite" "sed -i 's|^text .*|text gamma nosuch|' tests/suites.map"
chk "a non-text suite whose line names a none file" "none but used: docs/x.md is on alpha's line and matches a none pattern" "sed -i 's|^suite alpha .*|suite alpha lib/a.sh docs/x.md|' tests/suites.map"
chk "a text suite that is not firstline names a none file" "none but used: docs/x.md is on gamma's line and matches a none pattern" "sed -i 's|^suite gamma .*|suite gamma lib/c.sh web/src/x.py README.md docs/x.md|' tests/suites.map"
chk "a firstline name that is not a suite" "bad firstline name: nosuch is not a suite" "sed -i 's|^firstline .*|firstline beta nosuch|' tests/suites.map"
chk "a line that is none of the four kinds" "unknown line: 'nope lib/a.sh'" "echo 'nope lib/a.sh' >> tests/suites.map"
chk "a new suite file with no line" "missing: no suite line for delta" "echo 'echo d' > tests/delta.sh"
git -C "$S" checkout -q -f "$B"; git -C "$S" clean -fdq; sed -i 's|^suite beta .*|suite beta lib/a.sh lib/b.sh docs/x.md|' "$S/tests/suites.map"
out=$(SUITEMAP_ROOT="$S" bash "$TOOL" --check 2>&1); rc=$?
[ "$rc" = 0 ] && ok "check: a firstline suite may name a none file (it opens everything for line 1)" || bad "text suite none: rc=$rc $out"
git -C "$S" checkout -q -f "$B"; SUITEMAP_ROOT="$S" bash "$TOOL" --bogus >/dev/null 2>&1; [ $? = 2 ] && ok "an unknown subcommand: usage, exit 2" || bad "usage exit"

echo "== gate.sh"
GATE="$ROOT/.github/scripts/gate.sh"
gate() {  # <label> <want: pass|fail> <changes> <suites-shard> <suites> <web-shard> <web> <sala> <web needed> [<fast-check: default skipped> [<fast: default false> [<regen-check: default skipped> [<regen needed: default false>]]]]]; an empty result is passed as unset
    local label=$1 want=$2 rc; shift 2
    local fc=${8-skipped} fast=${9-false} regen=${10-skipped} regenneeded=${11-false}
    env -u GATE_CHANGES -u GATE_LINT -u GATE_SUITES_SHARD -u GATE_SUITES -u GATE_WEB_SHARD -u GATE_WEB -u GATE_SALA -u GATE_WEB_NEEDED -u GATE_FAST_CHECK -u GATE_FAST -u GATE_REGEN -u GATE_REGEN_NEEDED -u GATE_DRAFT \
        ${1:+GATE_CHANGES=$1} GATE_LINT=${LINT-success} ${2:+GATE_SUITES_SHARD=$2} ${3:+GATE_SUITES=$3} ${4:+GATE_WEB_SHARD=$4} ${5:+GATE_WEB=$5} \
        ${6:+GATE_SALA=$6} ${7:+GATE_WEB_NEEDED=$7} ${fc:+GATE_FAST_CHECK=$fc} ${fast:+GATE_FAST=$fast} ${regen:+GATE_REGEN=$regen} ${regenneeded:+GATE_REGEN_NEEDED=$regenneeded} ${DRAFT:+GATE_DRAFT=$DRAFT} bash "$GATE" >"$HOME/gate.out" 2>&1; rc=$?
    if { [ "$want" = pass ] && [ "$rc" = 0 ]; } || { [ "$want" = fail ] && [ "$rc" = 1 ]; }; then ok "gate: $label → $want"
    else bad "gate: $label: wanted $want, rc=$rc: $(paste -sd'|' "$HOME/gate.out")"; fi
}
#    label                                                     want  changes suitesS suites  webS    web     sala  webneeded
gate "all success, both needed"                                 pass  success success success success success true  true
gate "suites skipped, sala=false (web needed)"                  pass  success skipped skipped success success false true
gate "web skipped, web=false (suites needed)"                   pass  success success success skipped skipped true  false
gate "everything skipped but changes (docs only)"               pass  success skipped skipped skipped skipped false false
gate "suites skipped although sala=true"                        fail  success skipped skipped success success true  true
gate "only the suites gate skipped although sala=true"          fail  success success skipped success success true  true
gate "web skipped although web=true"                            fail  success success success skipped skipped true  true
gate "suites-shard failure"                                     fail  success failure success success success true  true
gate "suites failure"                                           fail  success success failure success success true  true
gate "web-shard failure"                                        fail  success success success failure success true  true
gate "web failure"                                              fail  success success success success failure true  true
gate "changes failure"                                          fail  failure success success success success true  true
gate "suites cancelled"                                         fail  success success cancelled success success true  true
gate "web-shard cancelled"                                      fail  success success success cancelled success true  true
gate "changes cancelled, the rest skipped"                      fail  cancelled skipped skipped skipped skipped false false
gate "changes failure, suites and web skipped"                  fail  failure skipped skipped skipped skipped "" ""
gate "changes failure, suites and web skipped, outputs false"   fail  failure skipped skipped skipped skipped false false
gate "changes skipped"                                          fail  skipped success success success success true  true
gate "a job ran though not needed (sala=false, suites success)" fail  success success success skipped skipped false false
gate "suites missing from the inputs"                           fail  success success ""      success success true  true
gate "web missing from the inputs"                              fail  success success success success ""      true  true
gate "changes missing from the inputs"                          fail  ""      skipped skipped skipped skipped false false
gate "an unknown result"                                        fail  success success weird   success success true  true
LINT=failure gate "lint failure"                                 fail  success success success success success true  true
LINT=skipped gate "lint skipped"                                 fail  success success success success success true  true
LINT= gate "lint missing from the inputs"                        fail  success success success success success true  true
gate "no input at all"                                          fail  ""      ""      ""      ""      ""      ""    ""
# the fast lane: columns after webneeded are fast-check and fast (default skipped, false: every row above is the full path)
gate "fast: fast-check passed, the four test jobs skipped"      pass  success skipped skipped skipped skipped false false success true
gate "fast: fast-check failed"                                  fail  success skipped skipped skipped skipped false false failure true
gate "fast: fast-check cancelled"                               fail  success skipped skipped skipped skipped false false cancelled true
gate "fast: fast-check skipped (it never ran)"                  fail  success skipped skipped skipped skipped false false skipped true
gate "fast: fast-check result missing"                          fail  success skipped skipped skipped skipped false false ""      true
gate "fast: changes failed, fast-check skipped"                 fail  failure skipped skipped skipped skipped "" ""       skipped ""
gate "fast: changes failed though fast-check passed"            fail  failure skipped skipped skipped skipped false false success true
gate "fast: a test job ran as well (sala=true)"                 fail  success success success skipped skipped true  false success true
gate "fast: web ran as well (web=true)"                         fail  success skipped skipped success success false true  success true
gate "fast: suites failed beside a passed fast-check"           fail  success failure failure skipped skipped true  false success true
gate "full: fast-check ran though fast is false"                fail  success success success success success true  true  success false
gate "full: fast-check ran though fast is empty"                fail  success success success success success true  true  success ""
gate "full: fast empty, a skipped need still fails (sala=true)" fail  success skipped skipped success success true  true  skipped ""
gate "full: fast=false, a skipped need still fails (web=true)"  fail  success success success skipped skipped true  true  skipped false
gate "full: fast=false, everything passed"                      pass  success success success success success true  true  skipped false
gate "full: fast is garbage, read as false"                     pass  success success success success success true  true  skipped yes
gate "full: fast garbage and fast-check passed (fails)"         fail  success skipped skipped skipped skipped false false success yes

# the regen pull request: the last two columns are regen-check and whether it was needed (default skipped, false)
gate "regen: the check passed"                                  pass  success success success skipped skipped true  false skipped false success true
gate "regen: the check failed"                                  fail  success success success skipped skipped true  false skipped false failure true
gate "regen: the check skipped although needed"                 fail  success success success skipped skipped true  false skipped false skipped true
gate "regen: the check result missing"                          fail  success success success skipped skipped true  false skipped false ""      true
gate "regen: the check missing from an ordinary run"            fail  success success success success success true  true  skipped false ""      false
gate "regen: the check ran though not needed"                   fail  success success success success success true  true  skipped false success false
# a draft: no test job runs, whatever `changes` says it touched; lint and changes are still judged
DRAFT=true gate "draft: the test jobs skipped"                  pass  success skipped skipped skipped skipped true  true
DRAFT=true gate "draft: a fast change, fast-check skipped"      pass  success skipped skipped skipped skipped false false skipped true
DRAFT=true gate "draft: a test job ran"                        fail  success success success skipped skipped true  false
DRAFT=true gate "draft: changes failed"                        fail  failure skipped skipped skipped skipped true  true
DRAFT=true LINT=failure gate "draft: lint failed"              fail  success skipped skipped skipped skipped true  true
# the job's condition and the gate's "was it needed" are one expression
cond="github.event_name == 'pull_request' && startsWith(github.head_ref, 'bot/regen-') && github.event.pull_request.head.repo.full_name == github.repository"
Y="$ROOT/.github/workflows/tests.yml"
{ grep -qF "    if: $cond" "$Y" && grep -qF "GATE_REGEN_NEEDED: \${{ $cond }}" "$Y" && grep -qE '^    needs: \[.*regen-check.*\]' "$Y" \
    && grep -qF 'bash .github/scripts/regen-check.sh origin/main "$PR_HEAD"' "$Y"; } \
    && ok "tests.yml: regen-check runs against main on the bot's branch, and gate needs it on the same condition" || bad "tests.yml: regen-check is not wired to gate"

echo "== lint.py (the ratchet; ruff and shellcheck stand-ins on PATH)"
L="$HOME/lint"; git init -q -b main "$L"; mkdir -p "$L/.github" "$HOME/lintbin"
printf 'x = 1\n' > "$L/a.py"; printf '#!/bin/sh\n' > "$L/a.sh"; git -C "$L" add a.py a.sh
printf '#!/bin/sh\ncat "%s/ruff.json"\nexit 1\n' "$HOME" > "$HOME/lintbin/ruff"
printf '#!/bin/sh\necho %s\n' "'{\"comments\":[]}'" > "$HOME/lintbin/shellcheck"; chmod +x "$HOME/lintbin/ruff" "$HOME/lintbin/shellcheck"
lint() {  # <findings of F401 in a.py> <want rc> <label>
    local i sep=; { printf '['; for i in $(seq 1 "$1"); do printf '%s{"filename":"%s/a.py","code":"F401","message":"m","location":{"row":%s}}' "$sep" "$L" "$i"; sep=,; done; printf ']'; } > "$HOME/ruff.json"
    (cd "$L" && PATH="$HOME/lintbin:$PATH" python3 "$ROOT/.github/scripts/lint.py" ${4-}) >"$HOME/lint.out" 2>&1; local rc=$?
    [ "$rc" = "$2" ] && ok "lint.py: $3" || bad "lint.py: $3: rc=$rc: $(paste -sd'|' "$HOME/lint.out")"
}
lint 1 0 "--update records what is there" --update
lint 1 0 "the recorded finding passes"
lint 0 0 "fewer than recorded passes"
lint 2 1 "one more than recorded fails"
git -C "$L" add .github; git -C "$L" -c user.email=t@t -c user.name=t commit -qm base
lint 2 0 "--update takes a raised count" --update
lint 2 1 "a new finding with its count raised fails against the base" "--base HEAD"
grep -q '^RAISED ruff F401: the baseline allows 2, the base branch 1' "$HOME/lint.out" && ok "lint.py: the raised rule is named" || bad "lint.py: the raised rule is not named: $(paste -sd'|' "$HOME/lint.out")"
lint 1 0 "back to the recorded count" --update
sed -i 's/\ta\.py\t/\tgone.py\t/' "$L/.github/lint-baseline.tsv"; git -C "$L" -c user.email=t@t -c user.name=t commit -qam moved-from
lint 1 0 "--update after a move" --update
lint 1 0 "findings moved to another file pass against the base" "--base HEAD"
lint 4 0 "--update takes three more" --update
printf 'ruff\tnofile.py\tF401\t-3\n' >> "$L/.github/lint-baseline.tsv"
lint 4 1 "a negative line does not offset a raised count" "--base HEAD"
grep -q 'has the count -3' "$HOME/lint.out" && ok "lint.py: the negative line is named" || bad "lint.py: the negative line is not named: $(paste -sd'|' "$HOME/lint.out")"

echo "== fastlane.py (the fast lane's qualifier; every error and every doubt is fast=false)"
FL="$ROOT/.github/scripts/fastlane.py"
F="$HOME/fl"; git init -q -b main "$F"; git -C "$F" config user.email t@t; git -C "$F" config user.name t
ST=web/src/sala_web/static
mkdir -p "$F/$ST" "$F/docs/sub" "$F/tests" "$F/web/tests" "$F/.github" "$F/lib"
seq 1 100 > "$F/$ST/style.css"; seq 1 100 > "$F/$ST/i18n-en.js"; seq 1 100 > "$F/$ST/i18n-ko.js"; seq 1 100 > "$F/docs/a.md"
seq 1 100 > "$F/docs/sub/b.md"; seq 1 100 > "$F/tests/x.sh"; seq 1 100 > "$F/web/tests/test_x.py"; seq 1 100 > "$F/lib/y.py"
mkdir -p "$F/docs/free"; seq 1 100 > "$F/docs/lanes.md"; seq 1 100 > "$F/docs/shared.md"; seq 1 100 > "$F/docs/full.md"; seq 1 100 > "$F/docs/free/f.md"
printf '%s\n' '# a map in the format of tests/suites.map' 'full docs/full.md' 'none docs/free/*' 'text syntax' 'suite destination docs/a.md docs/sub/b.md docs/shared.md' \
    'suite lanefields docs/lanes.md docs/shared.md' > "$F/tests/suites.map"
seq 1 100 > "$F/web/README.md"; seq 1 100 > "$F/$ST/page.html"; seq 1 100 > "$F/pyproject.toml"; seq 1 100 > "$F/$ST/app.js"
printf '\000\001\002' > "$F/$ST/logo.bin"; printf 'x\n' > "$F/run.sh"; chmod 755 "$F/run.sh"
git -C "$F" add -A; git -C "$F" commit -q -m base; FB=$(git -C "$F" rev-parse HEAD)
fl_edit() {  # <file> <lines to append>: the file gets that many new lines
    local f=$1 n=$2 i; for i in $(seq 1 "$n"); do echo "new $i" >> "$F/$f"; done
}
fl_head() { git -C "$F" add -A; git -C "$F" commit -q --allow-empty -m c; git -C "$F" rev-parse HEAD; }
fl_reset() { git -C "$F" checkout -q -f "$FB"; git -C "$F" clean -q -fdx; }
fl_expect() {  # <label> <want fast: true|false> [<extra lines wanted in the output>] ; runs fastlane.py FB..HEAD in $F
    local out head; head=$(fl_head); out=$(cd "$F" && python3 "$FL" "$FB" "$head" 2>"$HOME/fl.err"); local rc=$?
    if [ "$rc" = 0 ] && [ "$(echo "$out" | head -1)" = "fast=$2" ] && { [ -z "${3:-}" ] || echo "$out" | grep -qx -- "$3"; }; then ok "fastlane: $1 → fast=$2 ($(cut -c1-90 "$HOME/fl.err"))"
    else bad "fastlane: $1: wanted fast=$2, rc=$rc out=$(echo "$out" | paste -sd' ') err=$(cut -c1-150 "$HOME/fl.err")"; fi
    fl_reset
}
fl_edit $ST/style.css 5;                                   fl_expect "css only" true "css=$ST/style.css"
fl_edit $ST/i18n-en.js 3; fl_edit $ST/i18n-ko.js 3;        fl_expect "i18n only (both tables)" true "i18n=true"
fl_edit docs/a.md 10; fl_edit docs/sub/b.md 2;             fl_expect "docs only (a folder below docs/ too)" true "docs=true"
fl_edit docs/a.md 40;                                      fl_expect "exactly 40 lines" true
fl_edit docs/a.md 41;                                      fl_expect "41 lines" false
fl_edit docs/a.md 20; sed -i '1,21d' "$F/docs/a.md";       fl_expect "added plus deleted counts (20 + 21 = 41)" false
fl_edit docs/a.md 20; sed -i '1,20d' "$F/docs/a.md";       fl_expect "added plus deleted counts (20 + 20 = 40)" true
fl_edit lib/y.py 1;                                        fl_expect "a .py file" false
fl_edit tests/x.sh 1;                                      fl_expect "a file under tests/" false
fl_edit web/tests/test_x.py 1;                             fl_expect "a file under web/tests/" false
fl_edit pyproject.toml 1;                                  fl_expect "pyproject.toml" false
fl_edit web/README.md 1;                                   fl_expect "web/README.md (the web tests read it: not docs)" false
fl_edit $ST/page.html 1;                                   fl_expect "a .html file" false
fl_edit $ST/app.js 1;                                      fl_expect "a .js file that is not i18n-*.js" false
mkdir -p "$F/.github/workflows"; echo x > "$F/.github/workflows/w.yml";   fl_expect "a file under .github/" false
fl_edit $ST/style.css 1; fl_edit lib/y.py 1;               fl_expect "one allowed file and one not" false
git -C "$F" mv docs/a.md docs/renamed.md;                  fl_expect "a rename" false
git -C "$F" mv docs/a.md docs/renamed.md; fl_edit docs/renamed.md 1;   fl_expect "a rename with an edit" false
git -C "$F" rm -q docs/a.md;                               fl_expect "a delete" false
echo "# new" > "$F/docs/new.md";                           fl_expect "a new docs file the map does not name" false
echo "# new" > "$F/docs/free/new.md";                      fl_expect "a new docs file under a none glob of the map" true "docs=true"
fl_edit docs/free/f.md 2;                                  fl_expect "a docs file on a none glob" true
fl_edit docs/lanes.md 2;                                   fl_expect "a mapped doc (a suite other than destination reads it)" false
fl_edit docs/shared.md 2;                                  fl_expect "a doc that destination and another suite read" false
fl_edit docs/full.md 2;                                    fl_expect "a doc a full line matches" false
fl_edit docs/a.md 2; fl_edit docs/lanes.md 1;              fl_expect "a destination-only doc beside a mapped one" false
fl_with_map() {  # <label> <want> <command that changes the map>: the map at the MERGE BASE is what counts, so the change goes into a new base
    local keep=$FB; ( cd "$F" && eval "$3" ); git -C "$F" add -A; git -C "$F" commit -q --allow-empty -m map; FB=$(git -C "$F" rev-parse HEAD)
    fl_edit docs/a.md 1; fl_expect "$1" "$2"; FB=$keep; fl_reset
}
fl_with_map "a docs file with the map at its base fine" true ':'
fl_with_map "a map line it cannot parse (at the base)" false "printf 'bogus line here\n' >> tests/suites.map"
fl_with_map "a map that is gone (at the base)" false 'git rm -q tests/suites.map'
head -c 20000 /dev/urandom > "$F/docs/blob.md";            fl_expect "a binary file named .md" false
chmod 755 "$F/docs/a.md";                                  fl_expect "a mode change" false
rm "$F/docs/a.md"; ln -s b.md "$F/docs/a.md";              fl_expect "a symlink in place of a file" false
echo "x" > "$F/docs/a b.md";                               fl_expect "a path with a space" false
echo "x" > "$F/docs/notes.txt";                            fl_expect "a non-.md file under docs/" false
echo "x" > "$F/$ST/sub.css";  mkdir -p "$F/$ST/fonts"; echo x > "$F/$ST/fonts/f.css"; fl_expect "a css below static/ (not directly in it)" false
fl_expect "an empty diff" false
cd "$F" || exit 1
head=$(git rev-parse HEAD)
flo() { python3 "$FL" "$@" 2>/dev/null | paste -sd' '; }
[ "$(flo no-such-base "$head")" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: a missing base → fast=false" || bad "missing base: $(flo no-such-base "$head")"
[ "$(flo "$head" no-such-head)" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: a missing head → fast=false" || bad "missing head"
[ "$(flo garbage)" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: one argument → fast=false" || bad "one argument"
[ "$(flo)" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: no argument → fast=false" || bad "no argument"
[ "$(flo -- --help "$head")" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: an option-looking base → fast=false" || bad "option base"
[ "$(flo '' "$head")" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: an empty base → fast=false" || bad "empty base"
[ "$(cd "$HOME" && python3 "$FL" HEAD~1 HEAD 2>/dev/null | head -1)" = "fast=false" ] && ok "fastlane: outside a repository → fast=false" || bad "outside a repo"
[ "$(flo "$head" "$head")" = "fast=false css= i18n=false docs=false" ] && ok "fastlane: base equal to head (nothing changed) → fast=false" || bad "same commit"
cd "$ROOT" || exit 1
# the pure judgment over bytes git never wrote: garbage in, fast=false out
fl_judge() {  # <raw> <numstat> → true|false
    python3 -I -c 'import importlib.util,sys; s=importlib.util.spec_from_file_location("fl", sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(str(m.judge(sys.argv[2].encode().replace(b"@",b"\0"), sys.argv[3].encode().replace(b"@",b"\0"), None if sys.argv[4] == "NONE" else sys.argv[4])[0]).lower())' "$FL" "$1" "$2" "${3-suite destination docs/a.md}"
}
M=':100644 100644 aaaa bbbb M@docs/a.md@'; N=$'3\t4\tdocs/a.md@'
[ "$(fl_judge "$M" "$N")" = true ] && ok "fastlane.judge: a well-formed diff is fast" || bad "judge: well-formed"
[ "$(fl_judge "$M" "$N" NONE)" = false ] && ok "fastlane.judge: no map (unreadable) → false" || bad "judge: no map"
[ "$(fl_judge "$M" "$N" 'bogus')" = false ] && ok "fastlane.judge: a map line it cannot parse → false" || bad "judge: bad map"
[ "$(fl_judge "garbage" "$N")" = false ] && ok "fastlane.judge: garbage raw output → false" || bad "judge: garbage raw"
[ "$(fl_judge "$M" "garbage")" = false ] && ok "fastlane.judge: garbage numstat → false" || bad "judge: garbage numstat"
[ "$(fl_judge "" "")" = false ] && ok "fastlane.judge: nothing → false" || bad "judge: nothing"
[ "$(fl_judge "$M" $'-\t-\tdocs/a.md@')" = false ] && ok "fastlane.judge: a binary count → false" || bad "judge: binary"
[ "$(fl_judge "$M" $'3\t4\tdocs/other.md@')" = false ] && ok "fastlane.judge: the two views name different files → false" || bad "judge: mismatch"
[ "$(fl_judge ':100644 100644 aaaa bbbb M@docs/../tests/x.sh@' $'1\t1\tdocs/../tests/x.sh@')" = false ] && ok "fastlane.judge: a path that climbs out of docs/ → false" || bad "judge: dotdot"
[ "$(fl_judge ':100644 100644 aaaa bbbb M@' "$N")" = false ] && ok "fastlane.judge: a truncated entry → false" || bad "judge: truncated"

echo "== css_balance.py (fast-check's brace check)"
CB="$ROOT/.github/scripts/css_balance.py"
cb() {  # <label> <want: 0|1> <css text>
    printf '%s' "$3" > "$HOME/t.css"; python3 "$CB" "$HOME/t.css" >"$HOME/cb.out" 2>&1; local rc=$?
    [ "$rc" = "$2" ] && ok "css_balance: $1 → exit $2" || bad "css_balance: $1: rc=$rc $(cat "$HOME/cb.out")"
}
cb "balanced rules"                 0 'a { color: red; } @media (x) { b { margin: 0; } }'
cb "a missing close"                1 'a { color: red;'
cb "an extra close"                 1 'a { color: red; } }'
cb "a brace in a comment"           0 '/* } { */ a { color: red; }'
cb "a brace in a string"            0 'a::before { content: "}"; }'
cb "an unclosed comment"            1 'a { color: red; } /* oops'
cb "an unclosed string"             1 'a { content: "x; }'
cb "an empty file"                  0 ''
python3 "$CB" "$HOME/no-such.css" >/dev/null 2>&1; [ $? = 1 ] && ok "css_balance: an unreadable file → exit 1" || bad "css_balance: unreadable"
python3 "$CB" >/dev/null 2>&1; [ $? = 2 ] && ok "css_balance: no argument → usage, exit 2" || bad "css_balance: usage"
python3 "$CB" "$ROOT"/web/src/sala_web/static/*.css >"$HOME/cb.out" 2>&1 && ok "css_balance: every shipped stylesheet balances" || bad "css_balance: a shipped stylesheet: $(grep -v balanced "$HOME/cb.out")"

echo "== tests.yml: how many suites one suites-shard job runs at once"
jline=$(grep -E '^ +(n=.*; )?j=\(-j ' "$ROOT/.github/workflows/tests.yml")
for c in "2 4" "4 8" "21 8"; do
    read -r cpus want <<<"$c"
    got=$(nproc() { echo "$cpus"; }; eval "$jline" >/dev/null; echo "${j[1]-}")
    [ "$got" = "$want" ] && ok "suites-shard: $cpus CPUs → -j $want" || bad "suites-shard: $cpus CPUs → -j ${got:-<none>}, want $want"
done

echo "== suite-slot.sh: how many suites-shard jobs run their suites at once on one machine"
SLOT="$ROOT/.github/scripts/suite-slot.sh"
SL="$HOME/slot"; mkdir -p "$SL/bin"
printf '#!/bin/sh\necho "${FAKE_NPROC:?}"\n' > "$SL/bin/nproc"; chmod +x "$SL/bin/nproc"
# <cpus> <slot folder> <command…>: the script as a job runs it, with a stand-in nproc and never the machine's own slot folder (this job holds a slot there).
# The job is a pull request's unless EVENT (and REF) say otherwise, whatever event runs this suite; POLL is the pause between its tries.
slot() { local cpus=$1 dir=$2; shift 2; PATH="$SL/bin:$PATH" FAKE_NPROC=$cpus SUITE_SLOT_DIR=$dir SUITE_SLOT_POLL_S=${POLL:-0.1} \
    GITHUB_EVENT_NAME=${EVENT:-pull_request} GITHUB_REF=${REF:-refs/pull/1/merge} bash "$SLOT" "$@"; }
# a job that marks itself in <folder> and stays until <folder>/go exists (90 s at most, so a failed run leaves nothing spinning)
cat > "$SL/job.sh" <<'JOB'
: > "$1/in.$$"
for _ in $(seq 1800); do [ -e "$1/go" ] && break; sleep 0.05; done
rm -f "$1/in.$$"; : > "$1/done.$$"
JOB
count() { find "$1" -maxdepth 1 -name "$2.*" 2>/dev/null | wc -l; }

for c in "4 1" "6 1" "19 1" "20 2" "21 2" "40 4"; do
    read -r cpus want <<<"$c"
    sd="$SL/cpus$cpus"; mkdir -p "$sd"
    for i in $(seq 1 $((want + 2))); do slot "$cpus" "$sd/locks" bash "$SL/job.sh" "$sd" > "$sd/out$i" 2>&1 & SLOT_PIDS+=("$!"); done
    # every job has either started or said it waits
    waitfor '[ $(( $(count "$sd" in) + $(grep -l "waiting" "$sd"/out* 2>/dev/null | wc -l) )) -ge $((want + 2)) ]' 10
    got=$(count "$sd" in)
    [ "$got" = "$want" ] && ok "suite-slot: $cpus CPUs → $want of $((want + 2)) jobs run, the rest wait" || bad "suite-slot: $cpus CPUs → $got jobs run at once, want $want: $(cat "$sd"/out* | paste -sd'|')"
    : > "$sd/go"
    waitfor '[ "$(count "$sd" done)" = $((want + 2)) ]' 10
    [ "$(count "$sd" done)" = $((want + 2)) ] && ok "suite-slot: $cpus CPUs → every waiting job ran once a slot was free" || bad "suite-slot: $cpus CPUs → $(count "$sd" done) of $((want + 2)) jobs ran: $(cat "$sd"/out* | paste -sd'|')"
    cat "$sd"/out* | grep -qE 'after waiting [0-9]+s' && ok "suite-slot: $cpus CPUs → a job that waited says for how long" || bad "suite-slot: no waited time: $(cat "$sd"/out* | paste -sd'|')"
done

# 8 jobs for 2 slots, each counting who is inside while it is: the count never passes 2
sd="$SL/many"; mkdir -p "$sd"
cat > "$SL/count.sh" <<'JOB'
: > "$1/in.$$"
find "$1" -maxdepth 1 -name 'in.*' | wc -l >> "$1/seen"
sleep 0.2
rm -f "$1/in.$$"
JOB
many=()
for i in $(seq 1 8); do slot 21 "$sd/locks" bash "$SL/count.sh" "$sd" > "$sd/out$i" 2>&1 & many+=("$!"); SLOT_PIDS+=("$!"); done
for p in "${many[@]}"; do wait "$p"; done
peak=$(sort -n "$sd/seen" 2>/dev/null | tail -1); ran=$(grep -c . "$sd/seen" 2>/dev/null)
[ "$ran" = 8 ] && [ "${peak:-9}" -le 2 ] && ok "suite-slot: 8 jobs, 2 slots: all ran, never more than 2 at once" || bad "suite-slot: 8 jobs, 2 slots: ran=$ran peak=$peak"

slot 4 "$SL/rc" bash -c 'exit 7' >/dev/null 2>&1; rc=$?
[ "$rc" = 7 ] && ok "suite-slot: the command's exit status is the job's" || bad "suite-slot: exit status $rc, want 7"

# the next job on a one-slot machine: it must get the slot itself, not run because its wait ran out
free_at_once() {  # <slot folder> <label>
    local out; out=$(SUITE_SLOT_WAIT_S=8 slot 4 "$1" echo ran 2>&1)
    [[ $out == *ran* && $out != *"running anyway"* && $out != *waiting* ]] && ok "suite-slot: $2" || bad "suite-slot: $2: $(paste -sd'|' <<<"$out")"
}

sd="$SL/killed"; mkdir -p "$sd"
slot 4 "$sd/locks" bash -c 'echo $$ > "$1/child"; exec sleep 30' _ "$sd" >/dev/null 2>&1 & holder=$!; SLOT_PIDS+=("$holder")
waitfor '[ -s "$sd/child" ]' 10; child=$(cat "$sd/child"); SLOT_PIDS+=("$child")
# `slot` is a shell function, so $! is the subshell around the script; the script is the command's parent
script=$(ps -o ppid= -p "$child" | tr -d ' '); SLOT_PIDS+=("$script")
out=$(SUITE_SLOT_WAIT_S=1 slot 4 "$sd/locks" echo ran 2>&1)
[[ $out == *waiting* && $out == *"running anyway"* && $out == *ran* ]] && kill -0 "$child" 2>/dev/null \
    && ok "suite-slot: past the wait limit the job runs anyway, and says so" || bad "suite-slot: wait limit: $(paste -sd'|' <<<"$out")"
kill -9 "$script"; wait "$holder" 2>/dev/null
free_at_once "$sd/locks" "a holder killed with SIGKILL frees its slot, while the command it left behind still runs"
kill "$child" 2>/dev/null

sd="$SL/leftover"; mkdir -p "$sd"
slot 4 "$sd/locks" bash -c 'sleep 30 >/dev/null 2>&1 & echo $! > "$1/child"' _ "$sd" >/dev/null 2>&1
child=$(cat "$sd/child"); SLOT_PIDS+=("$child")
free_at_once "$sd/locks" "a process the command leaves behind does not keep the slot"
kill -0 "$child" 2>/dev/null && ok "suite-slot: (that process was still running)" || bad "suite-slot: the leftover process had ended, so the check above proved nothing"
kill "$child" 2>/dev/null

# the default slot folder (no SUITE_SLOT_DIR) is state, not cache: under XDG_STATE_HOME, else ~/.local/state; nothing under ~/.cache
for xdg in "" set; do
    dh=$(mktemp -d); xs=$(mktemp -d); exec 7< "$dh"; flock -n 7 2>/dev/null
    if [ -n "$xdg" ]; then want="$xs/salamander-ci/suite-slots/slot-1"; label="XDG_STATE_HOME set"; else want="$dh/.local/state/salamander-ci/suite-slots/slot-1"; label="XDG_STATE_HOME unset"; fi
    env -u SUITE_SLOT_DIR -u XDG_STATE_HOME ${xdg:+XDG_STATE_HOME=$xs} HOME=$dh PATH="$SL/bin:$PATH" FAKE_NPROC=4 \
        GITHUB_EVENT_NAME=pull_request GITHUB_REF=refs/pull/1/merge bash "$SLOT" true >/dev/null 2>&1
    [ -e "$want" ] && [ ! -e "$dh/.cache" ] && ok "suite-slot: default folder, $label: slot-1 under the state folder, nothing under ~/.cache" \
        || bad "suite-slot: default folder, $label: want $want and no ~/.cache; got $(cd "$dh" && find . "$xs" -name 'slot-*' -o -name .cache | paste -sd' ')"
    exec 7<&-; rm -rf "$dh" "$xs"
done

# one slot, held; a pull-request job waits first, then a merge-queue job. The queue job tries ten times less often, so only its priority can put it first.
for c in "merge_group refs/heads/gh-readonly-queue/main/pr-1" "push refs/heads/queue/pr-1"; do
    read -r event ref <<<"$c"
    sd="$SL/prio-$event"; mkdir -p "$sd"
    slot 4 "$sd/locks" bash "$SL/job.sh" "$sd" > "$sd/holder" 2>&1 & holder=$!; SLOT_PIDS+=("$holder")
    waitfor '[ "$(count "$sd" in)" = 1 ]' 10
    slot 4 "$sd/locks" bash -c 'echo pr >> "$1/order"' _ "$sd" > "$sd/pr" 2>&1 & pr=$!; SLOT_PIDS+=("$pr")
    waitfor 'grep -q waiting "$sd/pr"' 10
    EVENT=$event REF=$ref POLL=1 slot 4 "$sd/locks" bash -c 'echo queue >> "$1/order"' _ "$sd" > "$sd/queue" 2>&1 & q=$!; SLOT_PIDS+=("$q")
    waitfor 'grep -q waiting "$sd/queue"' 10
    : > "$sd/go"
    wait "$holder" "$q" "$pr"
    got=$(paste -sd' ' "$sd/order")
    [ "$got" = "queue pr" ] && ok "suite-slot: a waiting merge-queue job ($event) runs before a pull-request job that waited longer" || bad "suite-slot: $event: ran in the order '$got', want 'queue pr'"
done

# two slots, both held, and a merge-queue job waiting. Once it has the first free one and is still running, it holds nobody back from the second.
sd="$SL/qholds"; mkdir -p "$sd/a" "$sd/b" "$sd/q"
slot 20 "$sd/locks" bash "$SL/job.sh" "$sd/a" >/dev/null 2>&1 & SLOT_PIDS+=("$!")
slot 20 "$sd/locks" bash "$SL/job.sh" "$sd/b" >/dev/null 2>&1 & SLOT_PIDS+=("$!")
waitfor '[ "$(count "$sd/a" in)$(count "$sd/b" in)" = 11 ]' 10
EVENT=merge_group slot 20 "$sd/locks" bash "$SL/job.sh" "$sd/q" > "$sd/queue" 2>&1 & SLOT_PIDS+=("$!")
waitfor 'grep -q waiting "$sd/queue"' 10
: > "$sd/a/go"
waitfor '[ "$(count "$sd/q" in)" = 1 ]' 10
: > "$sd/b/go"
waitfor '[ "$(count "$sd/b" done)" = 1 ]' 10
out=$(SUITE_SLOT_WAIT_S=3 slot 20 "$sd/locks" echo ran 2>&1)
[[ $out == *ran* && $out != *"running anyway"* ]] && [ "$(count "$sd/q" in)" = 1 ] \
    && ok "suite-slot: a merge-queue job that has its slot does not keep others from a free one" || bad "suite-slot: beside a running queue job: $(paste -sd'|' <<<"$out")"
: > "$sd/q/go"

# a merge-queue job killed while it waits: its pause between tries (30 s here) outlives it, and must not keep its place for it
sd="$SL/qkilled"; mkdir -p "$sd"
slot 4 "$sd/locks" bash "$SL/job.sh" "$sd" >/dev/null 2>&1 & holder=$!; SLOT_PIDS+=("$holder")
waitfor '[ "$(count "$sd" in)" = 1 ]' 10
# not through `slot`: $! must be the script itself
PATH="$SL/bin:$PATH" FAKE_NPROC=4 SUITE_SLOT_DIR="$sd/locks" SUITE_SLOT_POLL_S=30 GITHUB_EVENT_NAME=merge_group bash "$SLOT" echo ran > "$sd/queue" 2>&1 & q=$!; SLOT_PIDS+=("$q")
pause=""
waitfor 'pause=$(ps -o pid=,comm= --ppid "$q" | awk "\$2 == \"sleep\" {print \$1}"); [ -n "$pause" ]' 10
SLOT_PIDS+=($pause)
kill -9 "$q"; wait "$q" 2>/dev/null
: > "$sd/go"; wait "$holder"
[ -n "$pause" ] && kill -0 "$pause" 2>/dev/null && ok "suite-slot: (the killed queue job's pause was still running)" || bad "suite-slot: the killed queue job left no pause behind, so the next check proves less: $(cat "$sd/queue")"
free_at_once "$sd/locks" "a merge-queue job killed while it waits does not keep pull-request jobs waiting"
[ -z "$pause" ] || kill "$pause" 2>/dev/null

n=$(grep -cE '^ +.*bash tests/run\.sh "\$\{j\[@\]\}"' "$ROOT/.github/workflows/tests.yml")
held=$(grep -cE 'bash \.github/scripts/suite-slot\.sh bash tests/run\.sh "\$\{j\[@\]\}"' "$ROOT/.github/workflows/tests.yml")
[ "$n" = 2 ] && [ "$held" = 2 ] && ok "tests.yml: both ways a suites-shard job runs its suites go through suite-slot.sh" || bad "tests.yml: $held of $n suite runs go through suite-slot.sh"

echo "== tests.yml: where the gate job runs"
# a queue entry's gate runs where its other jobs run; a pull request and a push to main stay hosted
want="    runs-on: \${{ needs.route.outputs.self_hosted != 'true' && fromJSON('[\"ubuntu-latest\"]') || (github.event_name == 'merge_group' || github.event_name == 'push' && startsWith(github.ref, 'refs/heads/queue/')) && fromJSON(vars.QUEUE_RUNNER || '[\"ubuntu-latest\"]') || fromJSON('[\"ubuntu-latest\"]') }}"
got=$(sed -n '/^  gate:$/,$p' "$ROOT/.github/workflows/tests.yml" | grep -m1 -E '^    runs-on:' | sed 's/ *#.*//')
[ "$got" = "$want" ] && ok "gate: a merge-queue entry runs on QUEUE_RUNNER, every other event hosted" || bad "gate: ${got:-<no runs-on>}"

echo "== tests.yml: where the regen-check job runs"
# nobody reads a bot/regen-* pull request, so no runner variable may send its check to a runner that keeps state between jobs
got=$(sed -n '/^  regen-check:$/,$p' "$ROOT/.github/workflows/tests.yml" | grep -m1 -E '^    runs-on:' | sed 's/ *#.*//')
[ "$got" = "    runs-on: ubuntu-latest" ] && ok "regen-check: always a hosted runner" || bad "regen-check: ${got:-<no runs-on>}"

echo "== tests.yml: where the web-shard jobs run"
# a queue entry's web shards read QUEUE_WEB_RUNNER first, so the queue's own routing rule decides them, not the pull requests' WEB_RUNNER
want="    runs-on: \${{ needs.route.outputs.self_hosted != 'true' && fromJSON('[\"ubuntu-latest\"]') || (github.event_name == 'merge_group' || github.event_name == 'push' && startsWith(github.ref, 'refs/heads/queue/')) && fromJSON(vars.QUEUE_WEB_RUNNER || vars.WEB_RUNNER || '[\"ubuntu-latest\"]') || github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name != github.repository && fromJSON('[\"ubuntu-latest\"]') || fromJSON(vars.WEB_RUNNER || '[\"ubuntu-latest\"]') }}"
got=$(sed -n '/^  web-shard:$/,$p' "$ROOT/.github/workflows/tests.yml" | grep -m1 -E '^    runs-on:' | sed 's/ *#.*//')
[ "$got" = "$want" ] && ok "web-shard: a merge-queue entry runs on QUEUE_WEB_RUNNER, else WEB_RUNNER" || bad "web-shard: ${got:-<no runs-on>}"

echo "== hosted-tools (a run that installs nothing must not fail at cleanup)"
# a docs-only fast-check never runs `uv sync`, so setup-uv's post step finds no cache folder and, without this input, fails the job
uvstep=$(awk '/^    - /{f=0} /uses: astral-sh\/setup-uv@/{f=1} f' "$ROOT/.github/actions/hosted-tools/action.yml")
grep -qE '^ +ignore-nothing-to-cache: true( +#.*)?$' <<<"$uvstep" && ok "hosted-tools: setup-uv ignores an empty cache" || bad "hosted-tools: setup-uv needs ignore-nothing-to-cache: true"

echo "== review_name.py (no workflow job named review, and no step that posts that status)"
RN="$HOME/reviewname"; mkdir -p "$RN/.github/workflows" "$RN/.github/scripts"; git init -q "$RN"
rn() { git -C "$RN" add -A; uv run --no-project --with pyyaml==6.0.2 python "$ROOT/.github/scripts/review_name.py" --repo "$RN" > "$RN.out" 2>&1; }
rnwant() {   # <exit> <label>: the workflow is read from stdin
    cat > "$RN/.github/workflows/w.yml"; rn; local got=$?
    [ "$got" = "$1" ] && ok "review_name: $2" || bad "review_name: $2: exit $got: $(cat "$RN.out")"
}
uv run --no-project --with pyyaml==6.0.2 python "$ROOT/.github/scripts/review_name.py" --repo "$ROOT" > "$RN.out" 2>&1
[ $? = 0 ] && ok "review_name: this checkout passes" || bad "review_name: this checkout: $(cat "$RN.out")"
# the name goes in as a printf argument, so this file itself holds no posting the run above would refuse
W=review
printf 'on: pull_request\njobs:\n  advisory:\n    steps:\n      - id: %s\n        run: echo %s\n' $W $W | rnwant 0 "a step id and a word are not the name"
printf 'on: pull_request\njobs:\n  %s:\n    runs-on: x\n' $W | rnwant 1 "a job id"
printf 'on: pull_request\njobs:\n  a:\n    name: %s\n' ${W^} | rnwant 1 "a job name, any case"
printf 'on: pull_request\njobs: {%s: {runs-on: x}}\n' $W | rnwant 1 "a job in flow style"
printf 'on: pull_request\njobs:\n  a:\n    name: ${{ matrix.n }}\n    strategy:\n      matrix:\n        n: [%s]\n' $W | rnwant 1 "a matrix value in the name"
printf 'on: pull_request\njobs:\n  a:\n    name: ${{ format(%s, %s) }}\n' "'{0}'" "'$W'" | rnwant 1 "a name that formats the word"
printf 'on: pull_request\njobs:\n  a: [\n' | rnwant 1 "a workflow that cannot be read"
STEPS='on: pull_request\njobs:\n  a:\n    steps:\n      '
printf "$STEPS"'- run: gh api repos/o/r/statuses/$SHA -f state=success -f context=%s\n' $W | rnwant 1 "a step that posts the status"
printf "$STEPS"'- run: gh api repos/o/r/statuses/$SHA -f context=%s-size\n' $W | rnwant 0 "another context"
printf "$STEPS"'- uses: o/commit-status@v1\n        with:\n          context: %s\n' $W | rnwant 1 "a status action given the context"
printf "$STEPS"'- uses: o/checks-action@v1\n        with:\n          name: %s\n' $W | rnwant 1 "a check action given the name"
printf "$STEPS"'- uses: actions/upload-artifact@v4\n        with:\n          name: %s\n' $W | rnwant 0 "an artifact of that name"
printf "$STEPS"'- name: %s\n        run: gh api repos/o/r/check-runs\n' $W | rnwant 0 "a step of that name beside a read of check runs"
printf 'on: pull_request\njobs:\n  a:\n    runs-on: x\n' > "$RN/.github/workflows/w.yml"
rnscript() {   # <label> <file name> <printf format> <args>: a tracked script that must be refused
    local label=$1 file="$RN/.github/scripts/$2"; shift 2
    printf "$@" > "$file"; rn; local got=$?
    [ "$got" = 1 ] && ok "review_name: $label" || bad "review_name: $label: exit $got: $(cat "$RN.out")"
    rm "$file"
}
rnscript "a JSON body that posts the status" post.sh 'curl -d '\''{"context": "%s"}'\'' "$API/statuses/$1"\n' $W
rnscript "a context held in a variable" post.sh 'CTX=%s\ngh api repos/o/r/statuses/$1 -f context="$CTX"\n' $W
rnscript "a context held in a JS constant" post.js 'const R = "%s";\ngithub.rest.repos.createCommitStatus({context: R});\n' $W
rnscript "a context in backticks" post.js 'github.rest.repos.createCommitStatus({context: `%s`});\n' $W
rnscript "a PyGithub status" post.py 'commit.create_status("success", context="%s")\n' $W
rnscript "a check run made with a field" post.sh 'gh api repos/o/r/check-runs -f name=%s\n' $W
uv run --no-project --with pyyaml==6.0.2 python "$ROOT/.github/scripts/review_name.py" --repo "$ROOT/no-such" > "$RN.out" 2>&1
[ $? = 2 ] && ok "review_name: a checkout it cannot read is not a pass" || bad "review_name: no checkout: $(cat "$RN.out")"
grep -qF 'python .github/scripts/review_name.py' "$ROOT/.github/workflows/tests.yml" && ok "review_name: the lint job runs it" || bad "review_name: tests.yml does not run it"

[ "$fail" = 0 ] && echo "ci: pass" || echo "ci: FAIL"
exit $fail
