# bot-pr.sh: what the scripts that open a bot pull request share (.github/scripts/regen-pr.sh and timings-pr.sh); sourced, never run. It needs the bot's `gh`,
# and it works on the repository the caller has cd'ed into, touching only .git (the fetch, a temporary worktree, the one commit).
# The caller sets: BOT_TAG (the word every line it prints starts with), BOT_PREFIX (the branches that are its own, "bot/<kind>-"), STALE (hours an open pull
# request of its kind waits before it is replaced), PUSH_PAUSE (seconds between the tries of a refused push), SUBJECT (the commit and pull request title),
# OPEN_WHY (why a young open one is left alone), CLOSE_NEXT (what replaces a stale one), BOT_REPO (owner/name; empty: from the remote's url).
#   bot_setup <remote> [<main sha>]  fetches the remote's main; sets REMOTE, REPO, BASE, SHORT, BRANCH
#   bot_sweep                        lists the open pull requests of its kind, and deletes its branches whose pull request is closed or merged (each looked up)
#   bot_one_open                     at most one open: a young one ends the run (exit 0), a stale one is closed
#   bot_worktree                     sets W (a locked temporary folder, removed when the caller exits) and WT, a detached worktree of BASE
#   bot_commit <message body> <path>...   commits exactly these paths of WT by the neutral identity
#   bot_push                         pushes WT's HEAD as BRANCH, plainly, up to PUSH_TRIES times
#   bot_open_pr <body file>          opens the pull request and ends the run with its one line
PUSH_TRIES=3
NAME="salamander contributors"; EMAIL="noreply@example.invalid"

say() { echo "$(date -u +%FT%TZ) $BOT_TAG: $*"; }
stop() {  # <exit code> <message>: the one line, then out
    local rc=$1; shift; say "$*"; exit "$rc"
}

W=
cleanup() { [ -n "$W" ] || return 0; git worktree remove --force "$W/t" >/dev/null 2>&1; rm -rf "$W"; rm -f "$W.lock"; git worktree prune >/dev/null 2>&1; }
trap cleanup EXIT

bot_setup() {  # <remote> [<main sha>]
    REMOTE=$1
    REPO=${BOT_REPO:-$(git remote get-url "$REMOTE" 2>/dev/null | sed -E 's#(git@github.com:|https://github.com/|ssh://git@github.com/)##; s#\.git$##')}
    [ -n "$REPO" ] || stop 1 "skipped: cannot tell the repository from remote $REMOTE"
    git fetch -q "$REMOTE" main || stop 1 "skipped: cannot fetch $REMOTE main"
    if [ -n "${2:-}" ]; then BASE=$(git rev-parse --verify --quiet "$2^{commit}") || stop 1 "skipped: $2 is not a commit here"
    else BASE=$(git rev-parse FETCH_HEAD); fi
    SHORT=$(git rev-parse --short "$BASE"); BRANCH="$BOT_PREFIX$SHORT"
}

# the OPEN pull requests of this kind: "<number> <state> <hours old> <branch>" a line; ours only: into main, from this repository. Open ones only, because a list
# of every state is cut at its limit within days, and an old open one would drop out of it
# (anybody can open a pull request from a fork with a branch name of this kind)
list_prs() { prs=$(gh pr list --repo "$REPO" --base main --state open --limit 200 --json number,state,headRefName,createdAt,isCrossRepository 2>/dev/null | python3 -c '
import json, sys, datetime
try: rows = json.load(sys.stdin)
except Exception: sys.exit(1)
now = datetime.datetime.now(datetime.timezone.utc)
for r in rows:
    b = r.get("headRefName", "")
    if b.startswith(sys.argv[1]) and r.get("isCrossRepository") is False:
        t = datetime.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
        print(r["number"], r["state"], int((now - t).total_seconds() // 3600), b)' "$BOT_PREFIX") || stop 1 "skipped: cannot list the pull requests of $REPO"; }

# a branch of this kind whose pull request is closed or merged (and has none open) is deleted
bot_sweep() {
    local b gone
    list_prs
    while read -r b; do
        [ -n "$b" ] || continue
        # asked by the branch's name: gone when it has a pull request of ours and none open; none at all (a push whose PR call failed) is kept
        gone=$(gh pr list --repo "$REPO" --base main --head "$b" --state all --limit 100 --json state,isCrossRepository </dev/null 2>/dev/null | python3 -c '
import json, sys
try: ours = [r for r in json.load(sys.stdin) if r.get("isCrossRepository") is False]
except Exception: sys.exit(1)
print("yes" if ours and all(r["state"] != "OPEN" for r in ours) else "no")') || stop 1 "skipped: cannot list the pull requests of $b"
        [ "$gone" = yes ] || continue
        git push -q "$REMOTE" --delete "$b" >/dev/null 2>&1 || true
    done < <(git ls-remote --heads "$REMOTE" "$BOT_PREFIX*" 2>/dev/null | sed -n 's#.*\trefs/heads/##p')
}

# one open pull request of a kind at a time
bot_one_open() {
    local num state hours b
    while read -r num state hours b; do
        [ "$state" = OPEN ] || continue
        if [ "$hours" -lt "$STALE" ]; then stop 0 "skipped: PR #$num ($b) is already open; $OPEN_WHY"; fi
        gh pr close "$num" --repo "$REPO" --delete-branch --comment "Closed: it sat open for $hours hours without merging (the queue dropped it or it was forgotten), so $CLOSE_NEXT replaces it." >/dev/null 2>&1 \
            || stop 1 "skipped: PR #$num has been open $hours hours and could not be closed"
    done <<< "$prs"
}

bot_worktree() {
    W=$(mktemp -d "${TMPDIR:-/tmp}/$BOT_TAG-pr.XXXXXX") || stop 1 "skipped: no temporary folder"
    exec 9>"$W.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
    git worktree add -q --detach "$W/t" "$BASE" >/dev/null 2>&1 || stop 1 "skipped: cannot make a worktree of ${BASE:0:9}"
    WT=$W/t
}

bot_commit() {  # <message body> <path>...
    local body=$1; shift
    git -C "$WT" add -A -- "$@" || stop 1 "skipped: cannot stage the changed files"
    GIT_AUTHOR_NAME=$NAME GIT_AUTHOR_EMAIL=$EMAIL GIT_COMMITTER_NAME=$NAME GIT_COMMITTER_EMAIL=$EMAIL \
        git -C "$WT" commit -q -m "$SUBJECT" -m "$body" || stop 1 "skipped: cannot commit"
}

# a branch of this name with no pull request (an earlier run pushed it and the PR call failed) is reused when it holds exactly this tree; else it is pushed, plainly.
# The pre-push scan gate can refuse a push after a long wait (a busy scan lane), so a refused push is tried again, PUSH_TRIES in all with PUSH_PAUSE seconds between;
# before each new try the open pull requests and the remote branch are looked at again (the refused push may have landed, or another run opened the pull request).
bot_push() {
    local push_err= attempt=1
    while :; do
        if git ls-remote --exit-code --heads "$REMOTE" "$BRANCH" >/dev/null 2>&1; then
            git fetch -q "$REMOTE" "$BRANCH" || stop 1 "skipped: cannot fetch $BRANCH"
            [ "$(git rev-parse 'FETCH_HEAD^{tree}')" = "$(git -C "$WT" rev-parse 'HEAD^{tree}')" ] || stop 1 "skipped: $BRANCH exists on $REMOTE with other content and no pull request"
            break
        fi
        push_err=$(git -C "$WT" push -q "$REMOTE" "HEAD:refs/heads/$BRANCH" 2>&1 >/dev/null) && break
        if [ "$attempt" -ge "$PUSH_TRIES" ]; then
            # the gate's last lines go to stderr, each cut to 300 characters; stdout keeps the one line
            printf '%s\n' "$push_err" | tail -n 8 | cut -c1-300 | sed "s/^/$BOT_TAG: push refused: /" >&2
            stop 1 "skipped: the push of $BRANCH was refused"
        fi
        sleep "$PUSH_PAUSE"
        attempt=$((attempt + 1))
        list_prs; bot_one_open
    done
}

bot_open_pr() {  # <body file>
    local url err num
    if ! url=$(gh pr create --repo "$REPO" --base main --head "$BRANCH" --title "$SUBJECT" --body-file "$1" 2>"$W/gh.err"); then
        # gh's text on one line, at most 200 characters, tokens and URL credentials masked
        err=$(grep -v '^gh-as-bot:' "$W/gh.err" | tr '[:cntrl:]' ' ' \
            | sed -E 's/(gh[a-z]_|github_pat_)[A-Za-z0-9_.-]+/***/g; s#(bearer) +[A-Za-z0-9._~+/=-]+#\1 ***#gI; s#(https?://)[^/@ ]+@#\1***@#g; s/ +/ /g; s/^ //; s/ $//' | cut -c1-200)
        # another run of this script can push the same branch and open its pull request between our look at the open ones and this call
        # (`--head` matches the branch name alone, so a fork's pull request is filtered out here)
        num=$(gh pr list --repo "$REPO" --head "$BRANCH" --base main --state open --json number,isCrossRepository 2>/dev/null \
            | python3 -c 'import json, sys; print(next(r["number"] for r in json.load(sys.stdin) if r["isCrossRepository"] is False))' 2>/dev/null)
        [[ $num =~ ^[0-9]+$ ]] || stop 1 "skipped: gh pr create failed (branch $BRANCH is pushed): ${err:-no error text}"
        stop 0 "opened PR #$num (gh pr create failed: ${err:-no error text})"
    fi
    num=${url##*/}
    [[ $num =~ ^[0-9]+$ ]] || stop 1 "skipped: gh pr create answered no pull request number"
    stop 0 "opened PR #$num"
}
