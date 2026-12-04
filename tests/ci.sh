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
# is not by design, a failure, a cancel, `changes` failed with the rest skipped, a missing or unknown result.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); mkdir -p "$HOME/bin"; export PATH="$HOME/bin:$PATH"
trap 'rm -rf "$HOME"' EXIT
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
gate() {  # <label> <want: pass|fail> <changes> <suites-shard> <suites> <web-shard> <web> <sala> <web needed>; an empty result is passed as unset
    local label=$1 want=$2 rc; shift 2
    env -u GATE_CHANGES -u GATE_SUITES_SHARD -u GATE_SUITES -u GATE_WEB_SHARD -u GATE_WEB -u GATE_SALA -u GATE_WEB_NEEDED \
        ${1:+GATE_CHANGES=$1} ${2:+GATE_SUITES_SHARD=$2} ${3:+GATE_SUITES=$3} ${4:+GATE_WEB_SHARD=$4} ${5:+GATE_WEB=$5} \
        ${6:+GATE_SALA=$6} ${7:+GATE_WEB_NEEDED=$7} bash "$GATE" >"$HOME/gate.out" 2>&1; rc=$?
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
gate "no input at all"                                          fail  ""      ""      ""      ""      ""      ""    ""

[ "$fail" = 0 ] && echo "ci: pass" || echo "ci: FAIL"
exit $fail
