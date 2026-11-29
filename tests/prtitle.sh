#!/usr/bin/env bash
# The advisory PR-title version check (.github/scripts/pr-title-version.sh): which bump a title implies, and that it never fails.
# Checks: `type: x` and `type(scope): x` are conventional patches; a `!` before the colon, with or without a scope, and the words
# BREAKING CHANGE / BREAKING-CHANGE are minor; a title that is not `type: subject` is a patch, not conventional, and under
# GITHUB_ACTIONS gets one ::warning:: line (a conventional title gets none); an empty title is handled; a title with a newline cannot
# start a second workflow command; the step summary file gets one line and a backtick in the title does not break it; every case exits 0.
# Cleanup: the temporary folder is locked with flock while the suite runs and removed on exit, pass or fail. No process is started
# beyond bash and the script, none is killed.
# Usage: bash tests/prtitle.sh   (exit 0 = pass; seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
S=$ROOT/.github/scripts/pr-title-version.sh
T=""
cleanup() { [ -z "$T" ] || { exec 8<&-; rm -rf "$T" 2>/dev/null; }; true; }; trap cleanup EXIT
T=$(mktemp -d "${TMPDIR:-/tmp}/prtitle-XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null
unset GITHUB_ACTIONS GITHUB_STEP_SUMMARY

# first-line verdict of a title, from the environment variable the workflow uses
v() { out=$(PR_TITLE=$1 bash "$S" 2>&1); rc=$?; first=${out%%$'\n'*}; }

echo "== the bump a title implies"
while IFS='|' read -r title want; do
    v "$title"
    [ "$first" = "$want" ] && [ "$rc" = 0 ] && ok "$title -> $want" || bad "$title: rc=$rc got '$first' want '$want'"
done <<'EOF'
fix: a bug|bump=patch breaking=no conventional=yes
feat(web): a screen|bump=patch breaking=no conventional=yes
feat!: drop a verb|bump=minor breaking=yes conventional=yes
refactor(lib)!: rename a flag|bump=minor breaking=yes conventional=yes
feat: change X (BREAKING CHANGE)|bump=minor breaking=yes conventional=yes
fix: BREAKING-CHANGE in the config|bump=minor breaking=yes conventional=yes
Update the readme|bump=patch breaking=no conventional=no
Feat: capital type|bump=patch breaking=no conventional=no
feat:no space|bump=patch breaking=no conventional=no
feat(): empty scope|bump=patch breaking=no conventional=no
EOF
v "a change! of mind: really"; [ "$first" = "bump=patch breaking=no conventional=no" ] && ok "a '!' that is not before the type's colon is not a marker" || bad "mid-title bang: $first"
v "breaking change: lower case"; [ "$first" = "bump=patch breaking=no conventional=no" ] && ok "lower-case 'breaking change' is not a marker" || bad "lower case: $first"

echo "== the title as the first argument"
out=$(env -u PR_TITLE bash "$S" 'feat!: x' 2>&1); rc=$?; [ "${out%%$'\n'*}" = "bump=minor breaking=yes conventional=yes" ] && [ "$rc" = 0 ] && ok "argument form" || bad "argument: rc=$rc $out"

echo "== never fails"
v ""; [ "$rc" = 0 ] && [ "$first" = "bump=patch breaking=no conventional=no" ] && ok "an empty title: patch, not conventional, exit 0" || bad "empty: rc=$rc $first"
out=$(env -u PR_TITLE bash "$S" 2>&1); [ $? = 0 ] && ok "no title at all: exit 0" || bad "no title"

echo "== workflow annotations"
out=$(GITHUB_ACTIONS=true PR_TITLE='Update the readme' bash "$S" 2>&1)
[ "$(grep -c '^::warning' <<<"$out")" = 1 ] && ok "a non-conventional title: one ::warning::" || bad "warning count: $out"
out=$(GITHUB_ACTIONS=true PR_TITLE='fix: ok' bash "$S" 2>&1)
[ "$(grep -c '^::' <<<"$out")" = 0 ] && ok "a conventional title: no annotation" || bad "unexpected annotation: $out"
out=$(GITHUB_ACTIONS=true PR_TITLE=$'fix: ok\n::error::pwned' bash "$S" 2>&1)
[ "$(grep -c '^::' <<<"$out")" = 0 ] && ok "a newline in the title cannot start a workflow command" || bad "injection: $out"
out=$(GITHUB_ACTIONS=true PR_TITLE=$'bad\n::error::pwned' bash "$S" 2>&1)
[ "$(grep -c '^::error' <<<"$out")" = 0 ] && [ "$(grep -c '^::warning' <<<"$out")" = 1 ] && ok "a non-conventional title with a newline: still one warning, no error" || bad "injection 2: $out"

echo "== job summary"
sum=$T/summary
GITHUB_STEP_SUMMARY=$sum PR_TITLE='feat!: use `x`' bash "$S" >/dev/null 2>&1
[ "$(wc -l < "$sum")" = 1 ] && grep -q '\*\*minor\*\* bump' "$sum" && ! grep -q 'use `x`' "$sum" && ok "one summary line, the bump named, the backtick replaced" || bad "summary: $(cat "$sum")"
sum2=$T/summary2
GITHUB_STEP_SUMMARY=$sum2 PR_TITLE=$'fix: ok\n::error::pwned' bash "$S" >/dev/null 2>&1
[ "$(wc -l < "$sum2")" = 1 ] && ! grep -q '^::' "$sum2" && ok "a newline and '::error::' in the title: one summary line, none starting with '::'" || bad "summary injection: $(cat "$sum2")"

[ "$fail" = 0 ] && echo "prtitle: pass" || echo "prtitle: FAIL"
exit $fail
