#!/usr/bin/env bash
# tests/singlewriter.sh: the single-writer check (.github/scripts/single-writer.sh, the list .github/single-writer-files, the generator
# .github/scripts/regen-generated.sh with combine_parts.py and tests/help-snapshot.sh --update; CONTRIBUTING.md, *Generated files*).
# A pull request does not commit the generated files: the check refuses a diff that edits one, and lets through the regen pull request
# (a bot/regen-* branch of this repository) and a pull request that deletes or renames a listed file. Everything runs in a locked temporary
# folder, on a throwaway git repository for the check and a throwaway copy of the files involved for the generator; nothing of this checkout is written.
#   1. this checkout: the list names only real paths, and the generator makes the combined files from the parts (on the copy)
#   2. the check on fixture pull requests: a part alone passes; an edit, an add (a file, or one under a listed folder) or a mode change of a listed file is
#      refused, names the file, the generator and "drop"; a delete and a rename away pass; a rename onto a listed path is refused; main changing a listed file
#      on its own is not the pull request's edit; unlisting a file in the same change is refused (the list is read from both sides)
#   3. the regen pull request: a bot/regen-* branch of this repository may edit listed files and nothing else; the same branch from a fork, or any other
#      branch name, is refused
#   4. a bad call: no list, an unknown commit, no arguments exit 2
#   5. the generator on the copy: a part added or edited and the command run puts the text in the combined file at the part's place; a hand edit is undone
#   6. wrong inputs of the generator: a part with no final newline, a file in a parts folder not named NNN-<words>.md
#   7. .githooks/pre-push: a linked worktree's push is refused for a generated file, the command it names fixes it, the regen branch pushes
# Usage: bash tests/singlewriter.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d) || exit 1
exec 9>"$T/.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
trap 'rm -rf "$T"' EXIT
export HOME=$T/home; mkdir -p "$HOME"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
REGEN="bash .github/scripts/regen-generated.sh"

echo "== 1. this checkout"
paths_ok=1
while IFS= read -r line; do line=${line%%#*}; line=${line//[[:space:]]/}; [ -z "$line" ] || [ -e "$ROOT/$line" ] || paths_ok=0; done < "$ROOT/.github/single-writer-files"
[ "$paths_ok" = 1 ] && ok "the list names only paths that exist" || bad "the list names a path that is not there"
[ -f "$ROOT/.github/scripts/regen-generated.sh" ] && ok "the generator the failure text names exists" || bad "no .github/scripts/regen-generated.sh"

# ---- the fixture repository: a main with the list, the four listed paths and parts; each pull request is a branch off it
R=$T/repo; git init -q -b main "$R"; mkdir -p "$R/.github/scripts"
cp "$ROOT/.github/scripts/single-writer.sh" "$R/.github/scripts/"
g() { git -C "$R" "$@"; }
w() { mkdir -p "$(dirname "$R/$1")"; printf '%s\n' "$2" > "$R/$1"; }   # <path> <one line>
w .github/single-writer-files $'# generated\ndocs/subcommands.md\nweb/README.md\ntests/help-snapshot.txt\ntests/help-snapshots'
w docs/subcommands.md "page"; w web/README.md "readme"; w tests/help-snapshot.txt "snapshot"; w tests/help-snapshots/top.txt "top"; w tests/help-snapshots/lane.txt "lane"
w docs/subcommands/010-a.md "part a"; w web/readme/010-a.md "part a"; w lib/code.sh "code"; w CONTRIBUTING.md "contributing"
g add -A; g commit -q -m base
BASE=$(g rev-parse HEAD)
pr() {  # <branch> <command...>: a branch off the base; the command edits the work tree; one commit; back on main
    local b=$1; shift
    g checkout -q -b "$b" "$BASE"; "$@"; g add -A; g commit -q -m "$b"; g checkout -q main
}
chk() {  # <head branch name of the PR> <fork> <PR branch>: runs the check on main..<branch>; sets rc and out
    out=$(cd "$R" && SW_HEAD_REF="$1" SW_FORK="$2" bash .github/scripts/single-writer.sh main "$3" 2>&1); rc=$?
}
refused() {  # <label> <pr branch> <file the message must name>
    chk "$2" false "$2"
    if [ "$rc" = 1 ] && has "$out" "$3" && has "$out" "regen-generated.sh" && has "$out" "Drop"; then ok "$1: refused, names $3, the generator and what to do"
    else bad "$1: rc=$rc $out"; fi
}
passes() {  # <label> <head branch name> <fork> <pr branch>
    chk "$2" "$3" "$4"
    if [ "$rc" = 0 ] && has "$out" "single-writer: ok"; then ok "$1: passes"; else bad "$1: rc=$rc $out"; fi
}

echo "== 2. a pull request and the generated files"
pr part-only sh -c 'cd "$0" && echo "part b" > docs/subcommands/020-b.md && echo "new" > web/readme/020-b.md && echo "x" >> lib/code.sh' "$R"
passes "parts and code only (the combined files left alone)" feature false part-only
pr edit-page sh -c 'cd "$0" && echo "hand" >> docs/subcommands.md && echo "part b" > docs/subcommands/020-b.md' "$R"
refused "an edit of docs/subcommands.md with its part" edit-page docs/subcommands.md
pr edit-readme sh -c 'cd "$0" && echo "hand" >> web/README.md' "$R"
refused "an edit of web/README.md" edit-readme web/README.md
pr edit-snap sh -c 'cd "$0" && echo "hand" >> tests/help-snapshot.txt' "$R"
refused "an edit of tests/help-snapshot.txt" edit-snap tests/help-snapshot.txt
pr edit-screen sh -c 'cd "$0" && echo "hand" >> tests/help-snapshots/top.txt' "$R"
refused "an edit of a file under the listed folder tests/help-snapshots" edit-screen tests/help-snapshots/top.txt
pr add-screen sh -c 'cd "$0" && echo "new" > tests/help-snapshots/newverb.txt' "$R"
refused "a file added under the listed folder" add-screen tests/help-snapshots/newverb.txt
pr mode sh -c 'cd "$0" && chmod +x web/README.md' "$R"
refused "a mode change of a listed file" mode web/README.md
pr two sh -c 'cd "$0" && echo "h" >> web/README.md && echo "h" >> docs/subcommands.md' "$R"
chk feature false two
{ [ "$rc" = 1 ] && has "$out" "web/README.md" && has "$out" "docs/subcommands.md"; } && ok "two edited files: both are named" || bad "two: rc=$rc $out"

pr del sh -c 'cd "$0" && git rm -q web/README.md tests/help-snapshots/lane.txt' "$R"
passes "a delete of listed files" feature false del
pr ren sh -c 'cd "$0" && git mv docs/subcommands.md docs/old-subcommands.md' "$R"
passes "a listed file renamed away" feature false ren
pr ren-onto sh -c 'cd "$0" && git mv CONTRIBUTING.md tests/help-snapshots/moved.txt' "$R"
refused "a file renamed onto a listed path" ren-onto tests/help-snapshots/moved.txt

# main changes a listed file on its own after the pull request branched: the merge base keeps it out of the pull request's diff
g checkout -q -b main-moved "$BASE"; echo "bot copy" >> "$R/docs/subcommands.md"; g commit -q -am "regen on main"; g checkout -q main; g reset -q --hard main-moved
pr late sh -c 'cd "$0" && echo "p" > docs/subcommands/030-c.md' "$R"
g checkout -q -b late-merged late; g merge -q --no-edit main-moved >/dev/null 2>&1; g checkout -q main
passes "main changed a listed file since the branch point (the pull request did not)" feature false late
passes "  and after main is merged into the pull request" feature false late-merged
g reset -q --hard "$BASE"

pr unlist sh -c 'cd "$0" && printf "# generated\ndocs/subcommands.md\n" > .github/single-writer-files && echo "h" >> web/README.md' "$R"
refused "the entry dropped from the list in the same change (the list is read from main too)" unlist web/README.md

echo "== 3. the regen pull request"
pr regen sh -c 'cd "$0" && echo "regenerated" > docs/subcommands.md && echo "regenerated" > web/README.md && echo "n" > tests/help-snapshots/newverb.txt' "$R"
passes "bot/regen-<sha> of this repository, listed files only" bot/regen-1a2b3c4 false regen
chk bot/regen-1a2b3c4 true regen
{ [ "$rc" = 1 ] && has "$out" "docs/subcommands.md"; } && ok "the same branch name from a fork: refused" || bad "fork: rc=$rc $out"
chk regen-1a2b3c4 false regen
[ "$rc" = 1 ] && ok "a branch not named bot/regen-*: refused" || bad "other name: rc=$rc $out"
chk feature false regen
[ "$rc" = 1 ] && ok "an ordinary branch with the same edits: refused" || bad "ordinary: rc=$rc $out"
pr regen-stray sh -c 'cd "$0" && echo "regenerated" > docs/subcommands.md && echo "oops" >> lib/code.sh' "$R"
chk bot/regen-9f9f9f9 false regen-stray
{ [ "$rc" = 1 ] && has "$out" "lib/code.sh" && has "$out" "not generated"; } && ok "a regen branch that also touches a hand-written file: refused, the file named" || bad "regen stray: rc=$rc $out"
pr regen-del sh -c 'cd "$0" && git rm -q web/README.md' "$R"
passes "a regen branch that deletes a listed file" bot/regen-1a2b3c4 false regen-del

echo "== 4. a bad call"
out=$(cd "$R" && bash .github/scripts/single-writer.sh 2>&1); rc=$?
[ "$rc" = 2 ] && has "$out" "usage" && ok "no arguments: usage, exit 2" || bad "no args: rc=$rc $out"
out=$(cd "$R" && bash .github/scripts/single-writer.sh main no-such-branch 2>&1); rc=$?
[ "$rc" = 2 ] && has "$out" "no-such-branch" && ok "an unknown commit: named, exit 2" || bad "unknown: rc=$rc $out"
g checkout -q -b nolist "$BASE"; git -C "$R" rm -q .github/single-writer-files; g commit -q -m "no list"
out=$(cd "$R" && bash .github/scripts/single-writer.sh nolist nolist 2>&1); rc=$?
[ "$rc" = 2 ] && has "$out" "single-writer-files" && ok "no list on either side: exit 2" || bad "no list: rc=$rc $out"
g checkout -q main

echo "== 5. the generator, on a throwaway copy"
C=$T/copy; mkdir -p "$C/.github" "$C/tests" "$C/docs" "$C/web"
cp -r "$ROOT/.github/scripts" "$C/.github/"; cp "$ROOT/.github/single-writer-files" "$C/.github/"
cp -r "$ROOT/bin" "$ROOT/lib" "$C/"
cp "$ROOT/tests/help-snapshot.sh" "$C/tests/"
# the parts and the generated files come from git, not from this checkout's files: the suite map keeps part files off a suite line (they are `none` files)
git -C "$ROOT" archive HEAD tests/help-snapshot.txt tests/help-snapshots docs/subcommands docs/subcommands.md web/readme web/README.md | tar -x -C "$C"
regen() { (cd "$C" && bash .github/scripts/regen-generated.sh) >/dev/null 2>&1; }
regen && ok "the generator runs on the copy" || bad "the generator failed on the copy"
for pair in "docs/subcommands.md:docs/subcommands" "web/README.md:web/readme"; do
    f=${pair%%:*}; d=${pair#*:}
    if cmp -s "$C/$f" <(cd "$C/$d" && LC_ALL=C cat $(LC_ALL=C ls *.md)); then ok "$f is its parts one after the other"; else bad "$f is not what $d/ makes"; fi
done
printf 'a line written by hand\n' >> "$C/docs/subcommands.md"; printf 'x\n' > "$C/tests/help-snapshots/not-a-screen.txt"
regen
{ ! grep -q 'a line written by hand' "$C/docs/subcommands.md" && [ ! -e "$C/tests/help-snapshots/not-a-screen.txt" ]; } && ok "the generator undoes a hand edit and removes a stray help file" || bad "hand edit survived the generator"
p=$(ls "$C/docs/subcommands"/*.md | sed -n 3p)
printf 'one more line in the part\n' >> "$p"; regen
has "$(cat "$C/docs/subcommands.md")" "one more line in the part" && ok "an edited part: the page holds the text" || bad "edited part missing from the page"
printf '## A new section\n\nAdded as its own file.\n' > "$C/web/readme/015-new-section.md"; regen
n=$(grep -n '^## A new section$' "$C/web/README.md" | cut -d: -f1); pre=$(grep -n '^## The composer$' "$C/web/README.md" | cut -d: -f1)
{ [ -n "$n" ] && [ -n "$pre" ] && [ "$n" -lt "$pre" ]; } && ok "a new part: its section sits at its number (before 020)" || bad "new part: n=$n pre=$pre"
rm -f "$C/web/readme/015-new-section.md"

echo "== 6. wrong inputs of the generator"
printf 'no newline at the end' > "$C/docs/subcommands/999-bad.md"
out=$(python3 -I "$C/.github/scripts/combine_parts.py" 2>&1); rc=$?
[ "$rc" != 0 ] && has "$out" "newline" && ok "a part with no final newline stops the generator" || bad "bad part: rc=$rc $out"
rm -f "$C/docs/subcommands/999-bad.md"
for d in docs/subcommands web/readme; do
    printf '# stray\n' > "$C/$d/README.md"
    out=$(python3 -I "$C/.github/scripts/combine_parts.py" 2>&1); rc=$?
    [ "$rc" != 0 ] && has "$out" "$d/README.md" && ok "a stray README.md in $d/ stops the generator and is named" || bad "stray $d/README.md: rc=$rc $out"
    rm -f "$C/$d/README.md"
done

echo "== 7. the pre-push hook: a builder's linked worktree, the hooks read from another checkout by an absolute core.hooksPath"
H=$T/hooks-checkout; git init -q -b main "$H"; mkdir -p "$H/.github/scripts"
cp -R "$ROOT/.githooks" "$H/.githooks"; cp "$ROOT/.github/scripts/single-writer.sh" "$ROOT/.github/scripts/clean_text.py" "$H/.github/scripts/"
cp -R "$R/.github/single-writer-files" "$H/.github/"; mkdir -p "$H/docs" "$H/web"; echo "page" > "$H/docs/subcommands.md"; echo "readme" > "$H/web/README.md"
git -C "$H" add -A; git -C "$H" commit -q -m base
git init -q --bare -b main "$T/remote.git"; git -C "$H" remote add origin "$T/remote.git"; git -C "$H" push -q origin main; git -C "$H" fetch -q origin
git -C "$H" config core.hooksPath "$H/.githooks"
W=$T/builder; git -C "$H" worktree add -q -b feature "$W" main
export CLEAN_TEXT_DENY="quill"; unset XDG_CONFIG_HOME
push() { out=$(git -C "$W" push origin "$@" 2>&1); rc=$?; }
there() { git -C "$T/remote.git" rev-parse --verify -q "refs/heads/$1" >/dev/null; }

echo "code" > "$W/code.sh"; git -C "$W" add -A; git -C "$W" commit -q -m "add code"
push feature
[ "$rc" = 0 ] && there feature && ok "a push that edits no generated file goes through" || bad "clean push: rc=$rc $out"
echo "hand" >> "$W/web/README.md"; git -C "$W" commit -q -am "edit the page by hand"
push feature:edited
{ [ "$rc" != 0 ] && ! there edited && has "$out" "web/README.md" && has "$out" "git checkout"; } && ok "a hand edit of web/README.md is refused before it leaves, with the file and the fix named" || bad "hand edit: rc=$rc $out"
push feature:bot/regen-1a2b3c4
{ [ "$rc" != 0 ] && has "$out" "code.sh" && has "$out" "not generated"; } && ok "a bot/regen-* push that holds hand-written files is refused" || bad "regen stray: rc=$rc $out"

# main's copy moves on after the branch point; the command the refusal names must still put the file back
echo "bot copy" >> "$H/web/README.md"; git -C "$H" commit -q -am "regen on main"; git -C "$H" push -q origin main
push feature:edited
fix=$(sed -n 's/.*To drop one: *\(git checkout [^ ]*\) -- <file>.*/\1/p' <<< "$out")
[ -n "$fix" ] && (cd "$W" && $fix -- web/README.md) && git -C "$W" commit -q -m "put the page back"
push feature:edited
[ "$rc" = 0 ] && there edited && ok "after the named fix the push goes through, although main's copy has moved on" || bad "named fix ($fix): rc=$rc $out"

git -C "$W" checkout -q -b bot/regen-5d6e7f8 origin/main; echo "regenerated" >> "$W/web/README.md"; git -C "$W" commit -q -am regen
push bot/regen-5d6e7f8
[ "$rc" = 0 ] && there bot/regen-5d6e7f8 && ok "the regen branch pushes its generated files" || bad "regen push: rc=$rc $out"
git -C "$W" tag edited-tag feature~1
push edited-tag
[ "$rc" = 0 ] && ok "a tag is not judged" || bad "tag: rc=$rc $out"
push :edited
[ "$rc" = 0 ] && ! there edited && ok "a branch deletion passes" || bad "delete: rc=$rc $out"

echo "== 8. the regen check: the regen pull request is what the base commit's generator makes"
K=$T/regen; git init -q -b main "$K"; mkdir -p "$K/.github/scripts" "$K/parts" "$K/docs" "$K/lib" "$T/tmp"
[ ! -f "$ROOT/.github/scripts/regen-check.sh" ] || cp "$ROOT/.github/scripts/regen-check.sh" "$K/.github/scripts/"
k() { git -C "$K" "$@"; }
printf '%s\n' docs/page.md docs/screens > "$K/.github/single-writer-files"
# a stand-in generator: the page is its parts, and there is one screen per part
printf '%s\n' 'cd "$(dirname "$0")/../.." && cat parts/* > docs/page.md && rm -rf docs/screens && mkdir docs/screens && cp parts/* docs/screens/' > "$K/.github/scripts/regen-generated.sh"
echo one > "$K/parts/010"; echo code > "$K/lib/code.sh"; bash "$K/.github/scripts/regen-generated.sh"
k add -A; k commit -q -m base
echo two > "$K/parts/020"; k add -A; k commit -q -m "a part, the generated files left alone"
KB=$(k rev-parse HEAD)
made() {  # <branch> [<command run in the fixture after the generator>]: the bot's pull request, one commit on $KB
    k checkout -q -b "$1" "$KB"; (cd "$K" && bash .github/scripts/regen-generated.sh && eval "${2:-:}"); k add -A; k commit -q -m "$1"; k checkout -q main
}
kchk() {  # <branch>: runs the check on main and <branch>; sets rc and out
    out=$(cd "$K" && TMPDIR="$T/tmp" bash .github/scripts/regen-check.sh main "$1" 2>&1); rc=$?
}
kfails() {  # <label> <branch> <text the message must name>
    kchk "$2"
    { [ "$rc" = 1 ] && has "$out" "regen-check: FAIL" && has "$out" "$3"; } && ok "$1: fails, names $3" || bad "$1: rc=$rc $out"
}
made faithful
kchk faithful
{ [ "$rc" = 0 ] && has "$out" "regen-check: ok"; } && ok "a faithful regeneration passes" || bad "faithful: rc=$rc $out"
made byte 'printf x >> docs/page.md'
kfails "one tampered byte" byte docs/page.md
made mode 'chmod +x docs/page.md'
kfails "a changed file mode" mode docs/page.md
made missing 'git checkout -q -- docs/page.md'
kfails "a path the generator changes that the pull request lacks" missing docs/page.md
made gone 'rm docs/screens/020'
kfails "a generated file left out" gone docs/screens/020
made extra 'echo stray > docs/screens/999'
kfails "a file under a listed folder that the generator does not make" extra docs/screens/999
made stray 'echo oops >> lib/code.sh'
kfails "a hand-written file" stray lib/code.sh
made own-generator 'printf "%s\n" "echo tampered > docs/page.md" > .github/scripts/regen-generated.sh; echo tampered > docs/page.md'
kfails "a head that brings its own generator (the base commit's runs)" own-generator docs/page.md
k checkout -q main; echo three > "$K/parts/030"; k add -A; k commit -q -m "main moved on"
kchk faithful
[ "$rc" = 0 ] && ok "main moved on after the branch point: still compared against its own base" || bad "moved: rc=$rc $out"
k checkout -q -b broken-base "$KB"; echo 'exit 3' > "$K/.github/scripts/regen-generated.sh"; k commit -q -am "broken generator"; k checkout -q -b on-broken; echo x > "$K/docs/page.md"; k commit -q -am made; k checkout -q main
out=$(cd "$K" && TMPDIR="$T/tmp" bash .github/scripts/regen-check.sh broken-base on-broken 2>&1); rc=$?
{ [ "$rc" = 1 ] && has "$out" "generator failed"; } && ok "a generator that fails: fails" || bad "broken generator: rc=$rc $out"
kchk no-such-branch
[ "$rc" = 2 ] && ok "an unknown commit: exit 2" || bad "unknown: rc=$rc $out"
{ [ -z "$(ls -A "$T/tmp")" ] && [ "$(k worktree list | wc -l)" = 1 ]; } && ok "no worktree and no temporary folder is left, pass or fail" || bad "left behind: $(ls -A "$T/tmp") $(k worktree list)"

[ "$fail" = 0 ] && echo "singlewriter: pass" || echo "singlewriter: FAIL"
exit "$fail"
