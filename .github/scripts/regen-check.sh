#!/usr/bin/env bash
# Check a bot/regen-* pull request (regen-pr.sh) by making its commit again:
#   .github/scripts/regen-check.sh <main> <head>
# The base is the merge base of the two. regen-generated.sh as it is in the base runs on the
# base's tree, so the generator is never the pull request's own, and the result must be the
# head's tree byte for byte. The head may change only paths the base lists in
# .github/single-writer-files. Exit 0 when it holds, 1 when it does not, 2 on a bad call.
# In CI this script and the workflow that runs it come from the pull request's tree, so a
# passing run proves nothing about a head that edits .github/: whoever accepts the result
# also checks that the head changes only the listed paths.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 2

[ "$#" = 2 ] || { echo "usage: $0 <main> <head>" >&2; exit 2; }
main=$(git rev-parse --verify --quiet "$1^{commit}") || { echo "regen-check: no commit $1" >&2; exit 2; }
head=$(git rev-parse --verify --quiet "$2^{commit}") || { echo "regen-check: no commit $2" >&2; exit 2; }
base=$(git merge-base "$main" "$head") || { echo "regen-check: $1 and $2 share no history" >&2; exit 2; }

tmp=$(mktemp -d "${TMPDIR:-/tmp}/regen-check.XXXXXX") || exit 2
cleanup() {
  git worktree remove --force "$tmp/tree" >/dev/null 2>&1
  rm -rf "$tmp"
  git worktree prune
}
trap cleanup EXIT
trap 'exit 130' INT TERM
# Locked while in use, so systemd-tmpfiles ageing leaves it alone (flock is not on macOS).
exec 9>"$tmp/.lock"
command -v flock >/dev/null && flock 9

git worktree add --quiet --detach "$tmp/tree" "$base" || { echo "regen-check: cannot check out $base" >&2; exit 2; }
if ! (cd "$tmp/tree" && bash .github/scripts/regen-generated.sh) >"$tmp/log" 2>&1; then
  echo "regen-check: FAIL, the generator failed on ${base:0:9}" >&2
  tail -n 40 "$tmp/log" >&2
  exit 1
fi
git -C "$tmp/tree" add -A || exit 2
made=$(git -C "$tmp/tree" write-tree) || exit 2

failed=0
differs=$(git -c core.quotePath=false diff --name-status --no-renames "$made" "$head") || exit 2
if [ -n "$differs" ]; then
  echo "regen-check: FAIL, the head is not what ${base:0:9}'s generator makes (regenerated -> head):" >&2
  printf '%s\n' "$differs" >&2
  failed=1
fi

# The list is read from the base, never from the head.
listed=$(git show "$base:.github/single-writer-files" | sed -e 's/#.*//' -e 's/[[:space:]]*$//' -e 's:/$::' -e '/^$/d') || exit 2
is_listed() {
  local entry
  while IFS= read -r entry; do
    [[ "$1" = "$entry" || "$1" = "$entry"/* ]] && return 0
  done <<<"$listed"
  return 1
}
git diff --name-only --no-renames -z "$base" "$head" >"$tmp/changed" || exit 2
while IFS= read -r -d '' path; do
  is_listed "$path" && continue
  echo "regen-check: FAIL, $path is not in .github/single-writer-files" >&2
  failed=1
done <"$tmp/changed"

[ "$failed" = 0 ] || exit 1
echo "regen-check: ok, ${head:0:9} is what ${base:0:9}'s generator makes"
