#!/usr/bin/env bash
# after-release.sh: what this repository does after a release's deploy. The release engine starts it ([deploy] after_cmd in release.toml), detached, with
# RELEASE_PR, RELEASE_COMMIT (the commit the release deployed: the PR's merge commit, or a later tested one that holds it) and RELEASE_CHANGED (the deploy's
# `changed:` line); its output is ~/.local/state/salamander/releases/after-<pr>.log. The release does not wait for it, and nothing here can fail or undo it.
# When the deploy changed something (RELEASE_CHANGED is not `nothing`):
#   1. THE LIVE GUARD (CONTRIBUTING.md, *The fast lane*). A fast-lane change skips the heavy test shards, so after its deploy the live page is asked whether it
#      really serves the change: each touched .css / i18n-*.js file is fetched from the running sala-web over its unix socket and compared byte for byte with the
#      production checkout's HEAD copy (read at every look: a later release may have moved the file), and GET / must answer 200. When it does not match (after
#      SALA_LIVE_GUARD_TRIES looks, 10, SALA_LIVE_GUARD_SLEEP s apart, 3: sala-web restarts after a deploy) the deploy lock is taken (SALA_LIVE_GUARD_LOCK_WAIT s
#      at most, 300), the page is looked at once more under it, and only a second failure opens a revert PR, never merged: `Release: auto` on it is the only
#      hand-off. It never runs deploy.sh --rollback, and opens nothing when the branch or an open PR from it exists. SALA_LIVE_GUARD=off skips it.
#      It looks at the PR's merge commit and at every merge after it up to RELEASE_COMMIT: those PRs' own releases find them live and deploy nothing.
#   2. .github/scripts/regen-pr.sh: ONE pull request that regenerates the generated files when main's differ (CONTRIBUTING.md, *Generated files*).
# When the script stops before the live check is done (an error of its own, a TERM or INT), it sends one message that says so; a SIGKILL leaves none.
# By hand, to rehearse the guard on the production machine: ./release.sh --live-guard [--dry-run] <merge commit> [<pr>]
set -uo pipefail
HERE="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$HERE" || exit 1
REPO="$(git remote get-url origin | sed -E 's#(git@github.com:|https://github.com/|ssh://git@github.com/)##; s#\.git$##')"
LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/salamander/releases"; mkdir -p "$LOGDIR"
# stackshot's client, for the guard's messages: STACKSHOT_CLIENT, else the program under SALA_STACKSHOT_DIR (unset: ~/stackshot; set empty: each message is only logged)
SS_DIR="${SALA_STACKSHOT_DIR-$HOME/stackshot}"
. "$HERE/lib/stackshot-path.sh"
stackshot_prog_r _SS_CLIENT "$SS_DIR" client
CLIENT="${STACKSHOT_CLIENT:-$_SS_CLIENT}"

# where the guard's messages go: where the release's own report goes, [report] to in release.toml
REPORT_TO="$(python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["report"]["to"])' "$HERE/release.toml" 2>/dev/null)"

say() { echo "$(date -u +%FT%TZ) $*"; }
tell() {  # one message to the project; never fails the run
    [ -n "$CLIENT" ] && [ -n "$REPORT_TO" ] && python3 "$CLIENT" message "$REPORT_TO" "$1" --sender release >/dev/null 2>&1 || say "message not sent: $1"
}
mgit() { GIT_TERMINAL_PROMPT=0 timeout 120 git "$@"; }

LG="${SALA_LIVE_GUARD:-on}"; LG_TRIES="${SALA_LIVE_GUARD_TRIES:-10}"; LG_SLEEP="${SALA_LIVE_GUARD_SLEEP:-3}"; LG_DRY=0; LG_TMP=""; LG_TMP_FD=""
LG_LOCK_WAIT="${SALA_LIVE_GUARD_LOCK_WAIT:-900}"; [[ "$LG_LOCK_WAIT" =~ ^[0-9]+$ ]] || LG_LOCK_WAIT=900
# the deploy lock is deploy.sh's own: <state>/deploy.lock, state = SALA_DEPLOY_STATE, else the log dir (SALA_LOG_DIR, the config file's SALA_LOG_DIR, else ~/.claude); same derivation as deploy.sh
LG_STATE="$( (grep -E '^SALA_LOG_DIR=' "${SALA_CONFIG:-$HOME/.config/salamander/config}" 2>/dev/null || true) | tail -1 | cut -d= -f2- | tr -d '"' )"
LG_STATE="${SALA_LOG_DIR:-${LG_STATE:-$HOME/.claude}}"; LG_STATE="${LG_STATE/#\~/$HOME}"; LG_STATE="${SALA_DEPLOY_STATE:-$LG_STATE}"
LG_SOCK="${SALA_WEB_SOCKET:-${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/sala-web/sala-web.sock}"
[[ "$LG_TRIES" =~ ^[0-9]+$ ]] && [ "$LG_TRIES" -ge 1 ] || LG_TRIES=10
[[ "$LG_SLEEP" =~ ^[0-9]+$ ]] || LG_SLEEP=3
lg_clean() {  # the temporary worktree and its folder, on every way out
    [ -n "$LG_TMP" ] || return 0
    git -C "$HERE" worktree remove --force "$LG_TMP/wt" >/dev/null 2>&1; git -C "$HERE" worktree prune >/dev/null 2>&1
    rm -rf "$LG_TMP"; LG_TMP=""
    [ -z "$LG_TMP_FD" ] || exec {LG_TMP_FD}>&-
    LG_TMP_FD=""
}
# the PR whose live check this run still owes: set for a release, emptied once the check is done. An exit while it is set is one nobody planned.
OWED=""
on_exit() {
    local rc=$?
    lg_clean
    [ -z "$OWED" ] || tell "[release] PR #$OWED: the step after its deploy stopped unexpectedly (exit $rc) before the live check was done, so the live page may not serve it and no revert PR may have been opened; check it with ./release.sh --live-guard <merge commit> $OWED · log $LOGDIR/after-$OWED.log"
}
trap on_exit EXIT; trap 'exit 143' TERM; trap 'exit 130' INT
lg_get() { curl -s --max-time 10 --unix-socket "$LG_SOCK" -H @<(python3 -I "$HERE/lib/web-identity.py" --headers 2>/dev/null) -o "$2" -w '%{http_code}' "http://localhost$1" 2>/dev/null; }   # <path> <outfile>: the HTTP status ("000" or nothing when curl failed)
# lg_look <path>…: one look at the live page against the checkout's HEAD copy of each path, read now (HEAD can move between looks; a path gone at HEAD is not asked); $lg_bad = one line per mismatch, empty when all matches. Returns 0 when it all matches.
lg_look() {
    local f="$LG_TMP/served" code got want p
    lg_bad=""
    code="$(lg_get / "$f")"; [ "$code" = 200 ] || lg_bad+="GET / answered ${code:-nothing} (expected 200)"$'\n'
    for p in "$@"; do
        git -C "$HERE" cat-file -e "HEAD:$p" 2>/dev/null || continue
        want="$(git -C "$HERE" show "HEAD:$p" | sha256sum | cut -c1-64)"
        code="$(lg_get "/static/${p##*/}" "$f")"
        if [ "$code" != 200 ]; then lg_bad+="$p: GET answered ${code:-nothing} (expected 200); expected sha256 ${want:0:12}"$'\n'
        else got="$(sha256sum < "$f" | cut -c1-64)"; [ "$got" = "$want" ] || lg_bad+="$p: expected sha256 ${want:0:12}, served ${got:0:12}"$'\n'; fi
    done
    [ -z "$lg_bad" ]
}
# lg_lock_look <path>…: the deploy lock (deploy.sh's, same file, same flock), waiting at most $LG_LOCK_WAIT s, one more look under it, then the lock is let go (the fd closed) before the caller goes on.
# Returns 0 when that look matches, 1 when it does not ($lg_bad), 2 when the lock could not be had in time.
lg_lock_look() {
    local fd rc
    if command -v flock >/dev/null 2>&1; then
        mkdir -p "$LG_STATE" 2>/dev/null; exec {fd}>"$LG_STATE/deploy.lock" || return 2
        flock -w "$LG_LOCK_WAIT" "$fd" || { exec {fd}>&-; return 2; }
    else fd=""; fi
    lg_look "$@"; rc=$?
    [ -z "$fd" ] || exec {fd}>&-
    return $rc
}
# lg_added <sha> <path>: up to 5 i18n keys or hex colors the change added to <path>, for a human reader of the log
lg_added() {
    local d; d="$(git -C "$HERE" diff -U0 "$1^1" "$1" -- "$2" 2>/dev/null | grep '^+' | grep -v '^+++')"
    case "$2" in
        *.css) printf '%s\n' "$d" | grep -oE '#[0-9A-Fa-f]{3,8}\b' | awk '!s[$0]++' | head -5 | paste -sd, - | sed 's/,/, /g' ;;
        *) printf '%s\n' "$d" | sed -n 's/^+ *"\([^"]*\)":.*/\1/p' | awk '!s[$0]++' | head -5 | paste -sd, - | sed 's/,/, /g' ;;
    esac
}
# lg_revert <pr> <sha> <title> <what did not match>: the revert PR, once ($LG_TMP exists). Returns 0 whatever happens; every outcome is a log line and at most one message.
lg_revert() {
    local pr="$1" sha="$2" title="$3" why="$(printf '%s' "$4" | tr '\n' ';' | sed 's/;$//')" detail="$4" branch="revert/pr-$1" wt="$LG_TMP/wt" body="$LG_TMP/body.md" ptitle="revert: PR #$1 failed the live check" out url base np rc
    local -a mflag=()
    out="$(mgit -C "$HERE" ls-remote --heads origin "refs/heads/$branch" 2>&1)" || { say "live guard: cannot look for $branch on origin, no revert PR opened: ${out:0:200}"; return 0; }
    [ -z "$out" ] || { say "live guard: $branch already exists on origin, no second revert PR opened"; return 0; }
    url="$(timeout 60 gh pr list --repo "$REPO" --head "$branch" --state open --json url --jq '.[].url' 2>&1)" || { say "live guard: cannot list the open PRs of $branch, no revert PR opened: ${url:0:200}"; return 0; }
    [ -z "$url" ] || { say "live guard: an open PR from $branch exists already ($(echo "$url" | head -1)), no second revert PR opened"; return 0; }
    mgit -C "$HERE" fetch -q origin main >/dev/null 2>&1 && base="$(git -C "$HERE" rev-parse --verify -q 'FETCH_HEAD^{commit}')" \
        || { say "live guard: cannot fetch main from origin, no revert PR opened"; [ "$LG_DRY" = 1 ] || tell "[release] PR #$pr failed the live check after its fast-lane deploy; no revert PR could be opened (cannot fetch main); nothing was merged: $why"; return 0; }
    git -C "$HERE" worktree add -q --detach "$wt" "$base" >/dev/null 2>&1 || { say "live guard: cannot make a temporary worktree, no revert PR opened"; return 0; }
    np="$(git -C "$HERE" rev-list --parents -n1 "$sha" 2>/dev/null | wc -w)"; [ "$np" -gt 2 ] && mflag=(-m 1)
    # no default message: it names the merged branch and its owner, which a push check on a public repo refuses; the commit carries the PR number only
    if ! out="$(git -C "$wt" revert --no-commit "${mflag[@]}" "$sha" 2>&1 && git -C "$wt" commit -q -m "$ptitle" -m "Reverts the merge of PR #$pr." 2>&1)"; then
        git -C "$wt" revert --abort >/dev/null 2>&1
        say "live guard: the revert of ${sha:0:7} does not apply cleanly on main ${base:0:7}, aborted, no revert PR opened: $(echo "$out" | tail -n 1 | cut -c1-200)"
        [ "$LG_DRY" = 1 ] || tell "[release] PR #$pr failed the live check after its fast-lane deploy, and its revert does not apply cleanly on main (${base:0:7}); no revert PR opened, nothing was merged: $why"
        return 0
    fi
    {   printf '## Why\n\nPR #%s was deployed through the fast lane (the heavy test shards were skipped) and the live page does not serve it: %s\n\n' "$pr" "$(echo "$title" | cut -c1-120)"
        printf '## What changed\n\nReverts merge commit %s of PR #%s on top of main %s (`git revert -m 1`).\n\n' "${sha:0:7}" "$pr" "${base:0:7}"
        printf '## Verification\n\nThe step after the deploy looked at the live page %s time(s), %s s apart, over the sala-web socket. What did not match:\n\n' "$LG_TRIES" "$LG_SLEEP"
        printf '%s' "$detail" | head -n 20 | sed 's/^/- /'
        printf '\nOpened by .github/scripts/after-release.sh; it merged, queued and released nothing.\n\nRelease: auto\n'
    } > "$body"
    if [ "$LG_DRY" = 1 ]; then
        say "live guard: dry run: would push $branch (the revert of ${sha:0:7} on main ${base:0:7}) to origin and open a PR in $REPO titled \"$ptitle\" (last body line: Release: auto); nothing pushed or created"
        return 0
    fi
    mgit -C "$wt" push -q origin "HEAD:refs/heads/$branch" >/dev/null 2>"$LG_TMP/push.log" \
        || { say "live guard: the push of $branch was rejected, no revert PR opened ($(tail -n 1 "$LG_TMP/push.log" | cut -c1-200))"; return 0; }
    url="$(timeout 120 gh pr create --repo "$REPO" --base main --head "$branch" --title "$ptitle" --body-file "$body" 2>&1)"; rc=$?
    if [ $rc -ne 0 ] || [ -z "$url" ]; then
        say "live guard: $branch is pushed but the PR was not created (exit $rc): ${url:0:200}"
        tell "[release] PR #$pr failed the live check after its fast-lane deploy; branch $branch is pushed on $REPO but opening its revert PR failed; nothing was merged: $why"; return 0
    fi
    url="$(echo "$url" | tail -n 1)"; say "live guard: opened the revert PR $url (nothing merged)"
    tell "[release] PR #$pr failed the live check after its fast-lane deploy: the page does not serve it. Revert PR $url opened; nothing was merged or released"
    return 0
}
# lg_work <pr> <sha> <title>: the guard's steps; always returns 0
lg_work() {
    local pr="$1" sha="$2" title="$3" fl p n=0 ok=0 added
    local -a files=() kept=()
    git -C "$HERE" merge-base --is-ancestor "$sha" HEAD 2>/dev/null || { say "live guard: the checkout no longer contains ${sha:0:7}, skipped"; return 0; }
    fl="$(python3 "$HERE/.github/scripts/fastlane.py" "$sha^1" "$sha" 2>&1)" || { say "live guard: fastlane.py could not run, skipped: $(printf '%s' "$fl" | tail -n 1 | cut -c1-200)"; return 0; }
    # not a pipe: under pipefail, grep -q leaving early kills the writer and a match reads as none
    grep -qx 'fast=true' <<<"$fl" || { say "live guard: PR #$pr is not a fast-lane change, skipped"; return 0; }
    mapfile -t files < <(git -C "$HERE" diff --name-only "$sha^1" "$sha" 2>/dev/null | grep -E '^web/src/sala_web/static/([^/]+\.css|i18n-[A-Za-z0-9_-]+\.js)$')
    [ "${#files[@]}" -gt 0 ] || { say "live guard: the fast-lane change touches no stylesheet or i18n file, so nothing live to check"; return 0; }
    for p in "${files[@]}"; do
        added="$(lg_added "$sha" "$p")"; [ -z "$added" ] || say "live guard: ${p##*/} adds: $added"
        if git -C "$HERE" cat-file -e "HEAD:$p" 2>/dev/null; then kept+=("$p"); else say "live guard: ${p##*/} no longer exists at the checkout's HEAD, left out of the check"; fi
    done
    files=("${kept[@]}")
    [ "${#files[@]}" -gt 0 ] || { say "live guard: none of the touched files is left at the checkout's HEAD, skipped"; return 0; }
    LG_TMP="$(mktemp -d "$LOGDIR/live-guard-$pr.XXXXXX")" || { LG_TMP=""; say "live guard: cannot make a temporary folder, skipped"; return 0; }
    exec {LG_TMP_FD}<"$LG_TMP" && flock -n "$LG_TMP_FD"   # in use while this runs
    while [ "$n" -lt "$LG_TRIES" ]; do
        n=$((n + 1))
        if lg_look "${files[@]}"; then ok=1; break; fi
        [ "$n" -ge "$LG_TRIES" ] || sleep "$LG_SLEEP"
    done
    if [ "$ok" = 1 ]; then say "live guard: ok: ${#files[@]} file(s) served as the checkout's HEAD has them (${files[*]##*/}) and GET / answered 200 (look $n of $LG_TRIES)"; return 0; fi
    say "live guard: the live page does not serve PR #$pr after $n look(s): $(printf '%s' "$lg_bad" | tr '\n' ';' | sed 's/;$//')"
    lg_lock_look "${files[@]}"; ok=$?
    if [ "$ok" = 0 ]; then say "live guard: ok after a second look under the deploy lock"; return 0; fi
    if [ "$ok" = 2 ]; then
        say "live guard: the deploy lock ($LG_STATE/deploy.lock) was not free within $LG_LOCK_WAIT s, so a deploy is running: no revert PR opened"
        [ "$LG_DRY" = 1 ] || tell "[release] PR #$pr failed the live check after its fast-lane deploy, but a deploy was running (the deploy lock was held for $LG_LOCK_WAIT s), so no revert PR was opened; nothing was merged: $(printf '%s' "$lg_bad" | tr '\n' ';' | sed 's/;$//')"
        return 0
    fi
    say "live guard: still failing under the deploy lock: $(printf '%s' "$lg_bad" | tr '\n' ';' | sed 's/;$//')"
    lg_revert "$pr" "$sha" "$title" "$lg_bad"
    return 0
}
# live_guard <pr> <merge commit>: always returns 0, and removes its temporary folder on every way out
live_guard() {
    [ "$LG" = off ] && { say "live guard: skipped (SALA_LIVE_GUARD=off)"; return 0; }
    lg_work "$1" "$2" "$(git -C "$HERE" log -1 --format=%b "$2" 2>/dev/null | sed -n 1p)" || say "live guard: stopped by an error"
    lg_clean
    return 0
}
pr_of() { git -C "$HERE" log -1 --format=%s "$1" | sed -nE 's/^Merge pull request #([0-9]+) .*/\1/p'; }   # <merge commit>: its PR number, from GitHub's subject
# guard_release <pr> <deployed commit>: the guard for the PR's merge commit, then for every PR merged after it that the same deploy carried
guard_release() {
    local pr="$1" live="$2" merge="" try m n
    local -a later=()
    for try in 1 2 3; do
        merge="$(timeout 60 gh pr view "$pr" --repo "$REPO" --json mergeCommit 2>/dev/null | python3 -c 'import json,sys; print((json.load(sys.stdin).get("mergeCommit") or {}).get("oid") or "")' 2>/dev/null)"
        [ -z "$merge" ] || break
        [ "$try" = 3 ] || sleep 3
    done
    [ -n "$merge" ] || merge="$(git -C "$HERE" log --first-parent --merges --format=%H --grep "Merge pull request #$pr from" -n1 HEAD 2>/dev/null)"
    [ -n "$merge" ] || { say "live guard: neither GitHub nor this checkout names the merge commit of PR #$pr, skipped"; return 0; }
    live_guard "$pr" "$merge"
    [ -n "$live" ] || return 0
    mapfile -t later < <(git -C "$HERE" log --first-parent --merges --reverse --format=%H "$merge..$live" 2>/dev/null)
    for m in "${later[@]}"; do
        n="$(pr_of "$m")"; [ -z "$n" ] || live_guard "$n" "$m"
    done
}

usage() { echo "usage: release.sh --live-guard [--dry-run] <merge commit> [<pr>]" >&2; exit 2; }
if [ "${1:-}" = --live-guard ]; then
    shift; [ "${1:-}" = --dry-run ] && { LG_DRY=1; shift; }
    sha="$(git -C "$HERE" rev-parse --verify -q "${1:-}^{commit}" 2>/dev/null)" || usage
    pr="${2:-$(pr_of "$sha")}"
    [[ "$pr" =~ ^[0-9]+$ ]] || { echo "release.sh --live-guard: no PR number in the subject of ${sha:0:7}; give it: release.sh --live-guard [--dry-run] <merge commit> <pr>" >&2; exit 2; }
    live_guard "$pr" "$sha"
    exit 0
fi
[ $# = 0 ] || usage
pr="${RELEASE_PR:-}"
[[ "$pr" =~ ^[0-9]+$ ]] || { say "after the release: RELEASE_PR is not a pull request number ('$pr'): nothing done"; exit 2; }
if [ "${RELEASE_CHANGED:-}" = nothing ]; then say "after the release of PR #$pr: the deploy changed nothing: no live check, no regeneration"; exit 0; fi
OWED="$pr"
guard_release "$pr" "${RELEASE_COMMIT:-}"
OWED=""
# the regeneration pull request: best effort, one `regen:` line
bash "$HERE/.github/scripts/regen-pr.sh" origin
