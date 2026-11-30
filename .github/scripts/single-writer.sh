#!/usr/bin/env bash
# single-writer.sh: the files in .github/single-writer-files are written by the generator and by nothing else (CONTRIBUTING.md,
# *Generated files*). The rule: on the pull request's tree each listed path must be exactly what the generator makes from the
# parts. The check runs the generator (regen-generated.sh) on the checkout and fails when it changed any listed path. So a hand
# edit of a listed file fails, a part edited or added without regenerating fails, and a part edited with the file regenerated
# passes; no diff is read, so nothing is let through by how the change was made. A conflict in a listed file is resolved the
# same way: take either side, run the command, commit.
# Usage: bash .github/scripts/single-writer.sh      from anywhere; it works on (and rewrites) the checkout it sits in, so run it on a clean one in CI
#        exit 0: every listed path is what the generator makes; 1: not (the files, and the command, are printed); 2: the list is wrong
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
LIST=.github/single-writer-files
REGEN="bash .github/scripts/regen-generated.sh"
[ -f "$LIST" ] || { echo "single-writer: no $LIST" >&2; exit 2; }
paths=()
while IFS= read -r line; do
    line=${line%%#*}; line=${line//[[:space:]]/}
    [ -z "$line" ] || paths+=("$line")
done < "$LIST"
[ "${#paths[@]}" -gt 0 ] || { echo "single-writer: $LIST names no path" >&2; exit 2; }

state() {  # one line per file under the listed paths: its hash and name (a path that is not there has no line: the generator may make it)
    { find "${paths[@]}" -type f -print0 2>/dev/null || true; } | LC_ALL=C sort -z | xargs -0 -r sha256sum
}

before=$(state) || exit 2
out=$($REGEN 2>&1) || { echo "single-writer: the generator failed:"; echo "$out" | sed 's/^/    /'; exit 1; }
after=$(state) || exit 2
for p in "${paths[@]}"; do
    [ -e "$p" ] || { echo "single-writer: $LIST names $p, which the generator does not make" >&2; exit 2; }
done

if [ "$before" = "$after" ]; then
    echo "single-writer: ok, ${#paths[@]} listed path(s) are what the generator makes"
    exit 0
fi
echo "single-writer: FAIL, these files are not what the generator makes from the parts:"
diff <(echo "$before") <(echo "$after") | awk '/^[<>]/ { print $3 }' | LC_ALL=C sort -u | sed 's/^/    /'
echo "  These files are written by the generator only (.github/single-writer-files). Do not edit one by hand: edit or add the part"
echo "  file it is made from (docs/subcommands/, web/readme/; a help screen's text comes from the code), then run"
echo "      $REGEN"
echo "  and commit the parts and the regenerated files together. After a merge conflict in one, run the same command."
exit 1
