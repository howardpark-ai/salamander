#!/usr/bin/env bash
# regen-main.sh: after a merge, make main's generated files what the generator makes (CONTRIBUTING.md, *Generated files*). The post-merge
# job of .github/workflows/regen-main.yml calls it; it holds all the logic so tests/regenmain.sh can run it against a local bare repository.
# On the tip of <remote>/<branch> it runs the generator (.github/scripts/regen-generated.sh) and looks at what changed:
#   - nothing listed in .github/single-writer-files changed: it commits nothing and exits 0 (the case while pull requests commit the files themselves)
#   - the tip is already the commit this script makes: it skips, without running the generator (the job never answers its own commit)
#   - a path outside the list changed (the generator touched something it should not): it commits nothing, names the paths, exits 1
#   - listed paths changed: ONE commit "chore: regenerate the generated files" with exactly those paths, authored by the neutral identity
#     (the one docs/merge-queues.md names), then a plain `git push` (never forced)
# A push the remote refuses (the branch moved while the generator ran) is retried: fetch, regenerate on the new tip, commit, push, up to 3 attempts
# in all; after the third the script exits 1 with a message and the remote is as the others left it. A local commit never outlives an attempt.
# It works on the checkout it sits in and rewrites it (reset to the fetched tip, listed paths cleaned), so run it on a clean one, as CI does.
# Usage: bash .github/scripts/regen-main.sh <remote> <branch>
#   REGEN_CMD  the generator command (default `bash .github/scripts/regen-generated.sh`); tests/regenmain.sh sets a stub
#        exit 0: nothing to do, or committed and pushed; 1: not done (the message says why); 2: bad use or no list
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT" || exit 2
[ "$#" = 2 ] || { echo "usage: regen-main.sh <remote> <branch>" >&2; exit 2; }
REMOTE=$1; BRANCH=$2
REGEN_CMD=${REGEN_CMD:-bash .github/scripts/regen-generated.sh}
LIST=.github/single-writer-files
SUBJECT="chore: regenerate the generated files"
NAME="salamander contributors"; EMAIL="noreply@example.invalid"
TRIES=3

paths=()
while IFS= read -r line; do
    line=${line%%#*}; line=${line//[[:space:]]/}; line=${line%/}
    [ -z "$line" ] || paths+=("$line")
done < "$LIST" 2>/dev/null
[ "${#paths[@]}" -gt 0 ] || { echo "regen-main: no path in $LIST" >&2; exit 2; }

listed() {  # <path> → 0 when it is a listed path or under a listed folder
    local p
    for p in "${paths[@]}"; do [ "$1" = "$p" ] || [[ $1 == "$p"/* ]] && return 0; done
    return 1
}

attempt=1
while [ "$attempt" -le "$TRIES" ]; do
    git fetch -q "$REMOTE" "$BRANCH" || { echo "regen-main: cannot fetch $REMOTE $BRANCH" >&2; exit 1; }
    git reset -q --hard FETCH_HEAD && git clean -fdq -- "${paths[@]}" || { echo "regen-main: cannot check out the tip of $REMOTE/$BRANCH" >&2; exit 1; }
    if [ "$(git log -1 --format='%ae%n%s')" = "$(printf '%s\n%s' "$EMAIL" "$SUBJECT")" ]; then
        echo "regen-main: the tip $(git rev-parse --short HEAD) is this job's own commit; skipped"
        exit 0
    fi
    out=$($REGEN_CMD 2>&1) || { echo "regen-main: the generator failed:"; echo "$out" | sed 's/^/    /'; exit 1; }
    changed=(); stray=()
    while IFS= read -r -d '' rec; do
        f=${rec:3}
        if listed "$f"; then changed+=("$f"); else stray+=("$f"); fi
    done < <(git status --porcelain -z --untracked-files=all)
    if [ "${#stray[@]}" -gt 0 ]; then
        echo "regen-main: FAIL, the generator changed paths that are not in $LIST; nothing was committed:"
        printf '    %s\n' "${stray[@]}"
        exit 1
    fi
    if [ "${#changed[@]}" = 0 ]; then
        echo "regen-main: ok, the generated files are what the generator makes; no commit"
        exit 0
    fi
    git add -A -- "${changed[@]}" || exit 1   # only what changed: a listed path the generator did not make is no pathspec
    GIT_AUTHOR_NAME=$NAME GIT_AUTHOR_EMAIL=$EMAIL GIT_COMMITTER_NAME=$NAME GIT_COMMITTER_EMAIL=$EMAIL \
        git commit -q -m "$SUBJECT" || { echo "regen-main: the commit failed" >&2; exit 1; }
    if git push -q "$REMOTE" "HEAD:refs/heads/$BRANCH"; then
        echo "regen-main: pushed $(git rev-parse --short HEAD) to $REMOTE/$BRANCH (${#changed[@]} file(s))"
        exit 0
    fi
    echo "regen-main: the push was refused (attempt $attempt of $TRIES); fetching the new tip"
    attempt=$((attempt + 1))
done
git reset -q --hard FETCH_HEAD 2>/dev/null
echo "regen-main: FAIL, $TRIES pushes were refused; main was not changed by this job. A later push to main runs it again." >&2
exit 1
