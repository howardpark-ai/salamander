#!/usr/bin/env bash
# tests/singlewriter.sh: the single-writer check (.github/scripts/single-writer.sh, the list .github/single-writer-files, the generator
# .github/scripts/regen-generated.sh with combine_parts.py and tests/help-snapshot.sh --update; CONTRIBUTING.md, *Generated files*).
# Everything runs on a throwaway copy of the files involved, in a locked temporary folder; nothing of this checkout is written.
#   1. this checkout: each combined file is the bytes of its parts one after the other, the list names only real paths, and the
#      check passes on the copy
#   2. a hand edit of each generated file (the three combined files, one per-screen help file) fails the check, names the file and
#      the command, and the command makes it pass again
#   3. a part edited, or a part added, without regenerating fails (the combined file is stale); with the command run it passes,
#      and the combined file holds the new text at the new part's place
#   4. a part with no final newline, or a file in a parts folder not named NNN-<words>.md, stops the generator; a list that names a path that is not there exits 2
# Usage: bash tests/singlewriter.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d) || exit 1
exec 9>"$T/.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
trap 'rm -rf "$T"' EXIT
export HOME=$T/home; mkdir -p "$HOME"

C=$T/copy; mkdir -p "$C/.github" "$C/tests" "$C/docs" "$C/web"
cp -r "$ROOT/.github/scripts" "$C/.github/"; cp "$ROOT/.github/single-writer-files" "$C/.github/"
cp -r "$ROOT/bin" "$ROOT/lib" "$C/"
cp -r "$ROOT/tests/help-snapshot.sh" "$ROOT/tests/help-snapshot.txt" "$ROOT/tests/help-snapshots" "$C/tests/"
cp -r "$ROOT/docs/subcommands" "$ROOT/docs/subcommands.md" "$C/docs/"
cp -r "$ROOT/web/readme" "$ROOT/web/README.md" "$C/web/"
CHECK="$C/.github/scripts/single-writer.sh"
REGEN="bash .github/scripts/regen-generated.sh"

check() { out=$(bash "$CHECK" 2>&1); rc=$?; }
expect_fail() {  # <label> <file the message must name>
    check
    if [ "$rc" = 1 ] && has "$out" "$2" && has "$out" "$REGEN"; then ok "$1: fails, names $2 and the command"
    else bad "$1: rc=$rc, $out"; fi
}
regen() { bash "$C/.github/scripts/regen-generated.sh" >/dev/null 2>&1; }
reset() { cp "$ROOT/docs/subcommands.md" "$C/docs/"; cp "$ROOT/web/README.md" "$C/web/"; cp "$ROOT/tests/help-snapshot.txt" "$C/tests/"
          rm -rf "$C/docs/subcommands" "$C/web/readme" "$C/tests/help-snapshots"
          cp -r "$ROOT/docs/subcommands" "$C/docs/"; cp -r "$ROOT/web/readme" "$C/web/"; cp -r "$ROOT/tests/help-snapshots" "$C/tests/"; }

echo "== 1. this checkout"
for pair in "docs/subcommands.md:docs/subcommands" "web/README.md:web/readme"; do
    f=${pair%%:*}; d=${pair#*:}
    if python3 -I "$ROOT/.github/scripts/combine_parts.py" --check >/dev/null 2>&1 && cmp -s "$ROOT/$f" <(cd "$ROOT/$d" && LC_ALL=C cat $(LC_ALL=C ls *.md)); then
        ok "$f is its parts one after the other"
    else bad "$f is not what $d/ makes"; fi
done
paths_ok=1
while IFS= read -r line; do line=${line%%#*}; line=${line//[[:space:]]/}; [ -z "$line" ] || [ -e "$ROOT/$line" ] || paths_ok=0; done < "$ROOT/.github/single-writer-files"
[ "$paths_ok" = 1 ] && ok "the list names only paths that exist" || bad "the list names a path that is not there"
check; [ "$rc" = 0 ] && ok "the check passes on the copy" || bad "the check fails on a clean copy: $out"

echo "== 2. a hand edit of a generated file"
for f in docs/subcommands.md web/README.md tests/help-snapshot.txt tests/help-snapshots/top.txt; do
    printf 'a line written by hand\n' >> "$C/$f"
    expect_fail "hand edit of $f" "$f"
    regen; check; [ "$rc" = 0 ] && ok "  the command puts $f back and the check passes" || bad "  after the command: rc=$rc $out"
done
rm -f "$C/web/README.md"; expect_fail "web/README.md deleted" "web/README.md"; regen
printf 'x\n' > "$C/tests/help-snapshots/not-a-screen.txt"; expect_fail "a help file added by hand" "not-a-screen.txt"; regen

echo "== 3. a part changed"
reset
p=$(ls "$C/docs/subcommands"/*.md | sed -n 3p)
printf 'one more line in the part\n' >> "$p"
expect_fail "a subcommand part edited, the page not regenerated" "docs/subcommands.md"
regen; check
if [ "$rc" = 0 ] && has "$(cat "$C/docs/subcommands.md")" "one more line in the part"; then ok "regenerated: passes and the page holds the text"; else bad "regenerated: rc=$rc"; fi
reset
printf '## A new section\n\nAdded as its own file.\n' > "$C/web/readme/015-new-section.md"
expect_fail "a new web part, the page not regenerated" "web/README.md"
regen; check
n=$(grep -n '^## A new section$' "$C/web/README.md" | cut -d: -f1); pre=$(grep -n '^## The composer$' "$C/web/README.md" | cut -d: -f1)
if [ "$rc" = 0 ] && [ -n "$n" ] && [ -n "$pre" ] && [ "$n" -lt "$pre" ]; then ok "regenerated: passes and the section sits at its number (before 020)"; else bad "regenerated: rc=$rc n=$n pre=$pre"; fi

echo "== 4. wrong inputs"
reset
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
printf 'no/such/file\n' >> "$C/.github/single-writer-files"
check; [ "$rc" = 2 ] && has "$out" "no/such/file" && ok "a listed path that is not there exits 2" || bad "bad list: rc=$rc $out"

[ "$fail" = 0 ] && echo "singlewriter: pass" || echo "singlewriter: FAIL"
exit "$fail"
