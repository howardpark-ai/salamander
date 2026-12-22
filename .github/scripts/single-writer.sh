#!/usr/bin/env bash
# single-writer.sh: a pull request does not commit the generated files (CONTRIBUTING.md, *Generated files*). The files in .github/single-writer-files
# are written by the generator (.github/scripts/regen-generated.sh) and by nothing else; after a release the bot pull request that .github/scripts/regen-pr.sh
# opens brings main's copy up to date. CI regenerates them in its own checkout before the tests that read them, so a pull request's tests see a fresh copy
# whatever the committed one holds. This check refuses a pull request whose diff edits a listed path:
#   - the diff is the merge base of <base> and <head> against <head> (what the pull request changes; a copy that main changed on its own is not the pull request's);
#   - a listed path is a file, or a folder standing for every file under it; the list is read from <base> and from <head> (both, so a pull request cannot
#     unlist a file in the same change that edits it);
#   - added, modified or type-changed is an edit; DELETED is not, and a rename is read as a delete of the old path plus an add of the new one, so a listed file
#     renamed away passes and one renamed onto a listed path is refused;
#   - the one pull request that may edit them is the regen pull request: a branch named bot/regen-* of THIS repository (a fork cannot use the name; only a
#     writer can push one), and it may touch listed paths only: anything else in it is refused.
# Usage: bash .github/scripts/single-writer.sh <base> <head>    two commits of the checkout it runs in (tests.yml passes origin/<base branch> and the PR head sha)
#   SW_HEAD_REF   the pull request's head branch name (tests.yml: github.head_ref); empty or unset: not the regen branch
#   SW_FORK       `true` when the head is in another repository (a fork is never the regen pull request)
#   exit 0: nothing listed is edited (or it is the regen pull request); 1: refused (the files, the reason and what to do are printed); 2: no list, no commit, or no usable range
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT" || exit 2
LIST=.github/single-writer-files
REGEN="bash .github/scripts/regen-generated.sh"
base=${1:-}; head=${2:-}
[ -n "$base" ] && [ -n "$head" ] || { echo "usage: single-writer.sh <base> <head>" >&2; exit 2; }
for c in "$base" "$head"; do
    git rev-parse --verify -q "$c^{commit}" >/dev/null || { echo "single-writer: $c is not a commit here" >&2; exit 2; }
done
mb=$(git merge-base "$base" "$head" 2>/dev/null) || { echo "single-writer: no merge base of $base and $head" >&2; exit 2; }

paths=()
for rev in "$base" "$head"; do   # both sides' lists: a base without the file (the first pull request that adds it) is fine
    while IFS= read -r line; do
        line=${line%%#*}; line=${line//[[:space:]]/}; line=${line%/}
        [ -z "$line" ] || paths+=("$line")
    done < <(git show "$rev:$LIST" 2>/dev/null)
done
[ "${#paths[@]}" -gt 0 ] || { echo "single-writer: neither $base nor $head has a $LIST that names a path" >&2; exit 2; }

listed() {  # <path>: 0 when it is a listed file or under a listed folder
    local p=$1 e
    for e in "${paths[@]}"; do [ "$p" = "$e" ] || [[ "$p" == "$e"/* ]] && return 0; done
    return 1
}

edited=(); other=()
while IFS= read -r -d '' st && IFS= read -r -d '' f; do
    if listed "$f"; then [ "$st" = D ] || edited+=("$f"); else other+=("$f"); fi
done < <(git diff --name-status -z --no-renames "$mb" "$head")

if [[ "${SW_HEAD_REF:-}" == bot/regen-* ]] && [ "${SW_FORK:-false}" != true ]; then
    if [ "${#other[@]}" -gt 0 ]; then
        echo "single-writer: FAIL, the regen pull request (${SW_HEAD_REF}) holds files that are not generated:"
        printf '    %s\n' "${other[@]:0:20}"
        echo "  A bot/regen-* pull request may touch only the paths in $LIST; the generator ($REGEN) writes nothing else."
        exit 1
    fi
    echo "single-writer: ok, the regen pull request (${SW_HEAD_REF}): ${#edited[@]} generated file(s), all listed"
    exit 0
fi

if [ "${#edited[@]}" -eq 0 ]; then
    echo "single-writer: ok, the pull request edits none of the ${#paths[@]} listed path(s)"
    exit 0
fi
echo "single-writer: FAIL, this pull request edits generated files:"
printf '    %s\n' "${edited[@]:0:30}"
[ "${#edited[@]}" -le 30 ] || echo "    and $(( ${#edited[@]} - 30 )) more"
echo "  Drop them from the pull request: they are made by $REGEN (from the part files in docs/subcommands/, web/readme/ and sala's own help),"
echo "  and the bot pull request that .github/scripts/regen-pr.sh opens after the next release brings main's copy up to date. CI regenerates them"
echo "  in its own checkout before the tests, so nothing needs them committed. To change what they say, edit or add the part file instead."
echo "  To drop one:   git checkout ${mb:0:12} -- <file>   (the merge base; or  git rm <file>  for one the pull request added), then commit."
echo "  (Deleting or renaming a listed file is allowed.) See CONTRIBUTING.md, *Generated files*."
exit 1
