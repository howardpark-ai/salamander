#!/usr/bin/env bash
# release.legacy.sh (release.sh before the shared engine): two ways to a deploy (Tue Oct 27th 2026): an open PR is merged and deployed as before; a PR that is
# ALREADY MERGED (by hand or by a merge script, so main moved but the production checkout was not deployed) is not merged again:
# the check runs on its merge commit on main are waited for, and only when all passed does the deploy run. Kept because
# the gate is what stands between a merge and a deploy under every live session's feet: a wrong verdict deploys a main whose
# own checks failed, or merges twice. release.sh --run is run against a copy of the script in a throwaway git checkout (its
# origin url names a made-up repo), with a fake `gh` on PATH serving canned JSON and logging every call, a fake `systemd-run` (the start path; no unit is started), a fake deploy.sh
# that only logs, and a fake stackshot client that logs the message; the waits are shortened by SALA_RELEASE_POLL /
# _WAIT / _GRACE. No network, no real merge or deploy. Checks: an open PR (merged, then deployed, as before); a merged PR
# (no `gh pr merge`, the check runs on main's commit asked for and waited through while pending, deployed, one message that
# says it was already merged); a failing check on main (exit 1, the deploy never run, the message names the step); no
# check run and no workflow run on main (goes on after the grace) but a workflow run still queued (keeps waiting, fails at the
# wait's end); --merged on an open PR (refused, nothing merged); a drifted checkout (nothing merged or deployed either way);
# the usage lines. GitHub's API budget (Wed Oct 28th 2026): the poll defaults to 60 s (SALA_RELEASE_POLL overrides it, checked
# through a fake `sleep`); the checks are read with `gh api -i` and an ETag (a 304 answers from the kept body; `gh pr checks` and
# `gh run list` are never called, the fake fails the run if they are); an open PR's checks follow its head commit when it moves;
# two releases waiting on one commit make one read between them (SALA_RELEASE_GH_TTL), and a TTL of 0 reads every time.
# The CI-run poller's file: while a fresh <state>/ci-runs/o__r.json shows a workflow run of the commit not completed, the wait asks GitHub for
# no check runs (and fails at its end like a pending check); a completed run, no run of the sha, a stale file, SALA_RELEASE_CIFILE_MAX_AGE=0, a missing
# file or a checkout with no lib/cipoll.py all take the check-runs read as before; the file turning completed while a release waits gives the
# check-runs read, and that alone decides pass or fail (a stale 'completed' file never passes a release whose check runs fail).
# A check is judged by its newest run: an old failed run + a newer pass of the same check passes (in either list order), an old pass + a newer
# fail fails with nothing merged, an old pass + a newer run in progress keeps waiting, an old fail + a newer queued run (no start time) waits, and a failed run of a different check is not hidden.
# A canceled row named by an unexpanded matrix template is ignored once a later run of the same workflow and event reported the shards; with no such run, another app's, workflow's or
# event's,an earlier one, unreadable workflow runs, or only a static job sharing the prefix, it still fails, and so do any other canceled check and a failed shard.
# The live release is reported to stackshot (client.py released --pr <PR url> --sha <merge commit>; the fake client logs it apart from the messages) after
# a successful deploy and before the final message: the merge commit is the open PR's from `gh pr view --json mergeCommit` after the merge, else the first-parent
# merge in the checkout, else a log line and no call; an already merged PR passes the merge commit its checks ran on; the client's lines are logged as 'items of PR #n: …';
# a failing client (cut to 300 characters), no client at all, or no merge commit never fails the release; a failed release (deploy, checks) never calls it.
# The Codex trial review (docs/codex-review.md) is started from an open PR with a stub bin/salamander in the checkout copy: a transient unit of its own named
# salamander-codex-review-<pr>-<time> (the fake systemd-run logs it) before the merge, with its output apart from the release's; no unit: `setsid nohup`; an already merged PR
# or --merged, or no bin/salamander: one line saying it was not started; a stub that exits 1 or runs 3 s never changes the release's result or is waited for.
# The one retry of GitHub's merge queue: a removal for failed required checks queues the same head once more (the log names the failed run and jobs, the final
# report says it was queued twice), a second such removal fails naming both runs, the second pass never reads the first removal as its own, a later failure
# still names the first run; never retried: any other removal reason or none, never shown, closed, the wait running out, a refused enqueue, a deploy failure,
# a head that moved, a PR closed, merged, draft, conflicting, of unknown mergeability or unreadable, head checks not green, the queue off or unreadable, a merge
# group not built from the head or showing no failed job; no line before the last holds 'done:' or 'FAILED', which log waiters stop at.
# The conflict mend (docs/merge-queues.md, docs/test-coverage/2026-12-06-release-conflict-mend.md), against a local bare repository as origin: a conflict only in generated files (main's
# .github/single-writer-files) is mended once per release and pushed plainly, at the first look or after a queue removal for merge_conflict; a hand-written file in the conflict, a fork,
# a rejected push, the switch off, and a second conflict are refused with nothing pushed.
# The live guard (Sun Dec 6th 2026, release.sh header): after a deploy of a FAST-LANE change, the touched .css / i18n-*.js files are compared with what the live page serves (a fake curl) and GET / must answer 200;
# on a mismatch one revert PR is opened through a fake gh against a local bare origin and never merged. Cases: bytes match (no PR); bytes differ (branch pushed, one gh pr create, one message, body shape); the same failure
# twice and an open PR already there (nothing opened); a .py change and a docs-only change (skipped); SALA_LIVE_GUARD=off; curl failing and GET / answering 500 (failed checks); a deploy that changed nothing; a revert that
# conflicts (aborted, no PR); gh pr create failing; --live-guard --dry-run. HEAD of the checkout is the reference (a later commit moved the file; the file gone; the merge commit no longer in the checkout), the deploy-lock look (second look passes; lock held for the whole wait; the lock free again). Every case: exit 0, the temporary worktree and folder gone.
# Not checked: the systemd-run start (a real user unit), the real gh and deploy.sh.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); mkdir -p "$HOME/bin"; export PATH="$HOME/bin:$PATH"
unset SALA_CONFIG SALA_LOG_DIR
export SALA_STACKSHOT_DIR= XDG_STATE_HOME="$HOME/state"   # empty: nothing is sent to the board, only logged; the state dir is the temp HOME (never ~/.local/state/salamander/releases)
trap 'rm -rf "$HOME"' EXIT
export FAKE_DIR="$HOME/fake"; mkdir -p "$FAKE_DIR"
export STACKSHOT_CLIENT="$HOME/client.py"
export SALA_LIVE_GUARD=off SALA_WEB_SOCKET="$HOME/sala-web.sock"   # the live guard asks the live page (a fake curl here): only its own cases below turn it on
export SALA_RELEASE_MEND=off   # the conflict mend talks to git's origin (a made-up url here): only its own cases below turn it on, against a local bare repository
export SALA_RELEASE_POLL=1 SALA_RELEASE_WAIT=3 SALA_RELEASE_GRACE=1 SALA_RELEASE_GH_TTL=0  # TTL 0: every look asks GitHub (the fake); the cache cases below set their own

cat > "$HOME/bin/gh" <<'FAKE'
#!/bin/bash
echo "gh $*" >> "$FAKE_DIR/calls"
nth() { local n=$(( $(cat "$FAKE_DIR/$1.count" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_DIR/$1.count"; echo "$n"; }   # this ask's number of a kind
last() { local n="$2"; while [ "$n" -gt 0 ] && [ ! -f "$FAKE_DIR/$1.$n.json" ]; do n=$((n - 1)); done; echo "$n"; }           # the newest <kind>.<m>.json with m <= n
case "$1 $2" in
    "pr view") if [[ "$*" == *--jq* ]]; then cat "$FAKE_DIR/mergeoid" 2>/dev/null; exit 0; fi   # the merge commit asked for by itself: what the test put in mergeoid (nothing: GitHub names none)
               if [[ "$*" == *isDraft* ]]; then n=$(nth view2); [ -f "$FAKE_DIR/view2.$n.json" ] || n=$(last view2 "$n"); cat "$FAKE_DIR/view2.$n.json"; exit; fi   # the re-read before the one retry of the queue
               if [[ "$*" == *"--json headRefOid,state"* ]]; then printf '{"state":"OPEN","headRefOid":"%s"}\n' "$(git -C "${FAKE_BARE:-/nonexistent}" rev-parse refs/heads/b 2>/dev/null)"; exit; fi   # the conflict mend's wait for the PR head to move: the head of branch b in the fake origin (FAKE_BARE)
               cat "$FAKE_DIR/view.json"; [ ! -f "$FAKE_DIR/view.next.json" ] || mv "$FAKE_DIR/view.next.json" "$FAKE_DIR/view.json"; exit ;;   # view.next.json: what every later ask gets
    "run list") if [[ "$*" == *"--event merge_group "* ]]; then   # the sweep's reads: runs.queued.json / runs.in_progress.json (default []); only the merge_group event is ever asked for
                    st="$*"; st="${st#*--status }"; st="${st%% *}"; [ -e "$FAKE_DIR/runsfail" ] && exit 1; cat "$FAKE_DIR/runs.$st.json" 2>/dev/null || echo '[]'; exit 0; fi
                echo "gh $1 $2 must not be used" >> "$FAKE_DIR/bad"; exit 1 ;;
    "pr checks") echo "gh $1 $2 must not be used" >> "$FAKE_DIR/bad"; exit 1 ;;
    "api -X") [[ "$*" == *"/force-cancel" ]] || { echo "unexpected: $*" >> "$FAKE_DIR/bad"; exit 1; }   # the sweep's cancel
              [ -e "$FAKE_DIR/hangcancel" ] && exec sleep 30   # a cancel that never answers (the sweep's timeout must cut it)
              [ -e "$FAKE_DIR/cancelfail" ] && exit 1; exit 0 ;;
    "pr merge") exit 0 ;;
    "pr list") cat "$FAKE_DIR/prlist" 2>/dev/null; exit 0 ;;   # the live guard's look for an open revert PR: the urls in prlist (default none)
    "pr create") [ -e "$FAKE_DIR/createfail" ] && { echo "gh: boom" >&2; exit 1; }
                 while [ $# -gt 0 ]; do [ "$1" = --body-file ] && cp "$2" "$FAKE_DIR/prbody"; shift; done
                 echo "https://github.com/o/r/pull/900"; exit 0 ;;
esac
if [ "$1" = api ]; then   # gh api <path> -i [-H "If-None-Match: <etag>"]: headers, a blank line, the body; a matching ETag answers 304 and exit 1, as gh does
    path="$2"; inm=; allargs="$*"
    while [ $# -gt 0 ]; do [ "$1" = -H ] && inm="${2#If-None-Match: }"; shift; done
    if [ "$path" = graphql ]; then   # GitHub's merge queue: main's queue (mq: 1 or 0), the enqueue mutation, the PR's state and queue entry (gq.<n>.json, the n-th read or the last), the removal reason
        [ -e "$FAKE_DIR/gqfail" ] && { echo "gh: HTTP 502" >&2; exit 1; }
        case "$allargs" in
            *"entries(first:50)"*)  [ -e "$FAKE_DIR/hangq" ] && exec sleep 30   # a queue read that never answers
                                    [ -e "$FAKE_DIR/qentfail" ] && { echo "gh: HTTP 502" >&2; exit 1; }   # the sweep's read of the queue: qent.json (default: no queue data)
                                    cat "$FAKE_DIR/qent.json" 2>/dev/null || echo '{"data":{"repository":{"mergeQueue":null}}}'; exit 0 ;;
            *"mergeQueue(branch"*) n=$(nth mq); on="$(cat "$FAKE_DIR/mq.$n" 2>/dev/null || cat "$FAKE_DIR/mq" 2>/dev/null)"   # mq.<n>: what the n-th ask alone gets (1, 0 or err)
                                    [ "$on" = err ] && { echo "gh: HTTP 502" >&2; exit 1; }
                                    echo "{\"data\":{\"repository\":{\"mergeQueue\":$([ "$on" = 1 ] && echo '{"id":"MQ_1"}' || echo null),\"pullRequest\":{\"id\":\"PR_node_1\"}}}}"; exit 0 ;;
            *"enqueuePullRequest"*) n=$(nth enq)   # enqfail refuses every call, enqfail.<n> the n-th
                                    [ -x "$FAKE_DIR/on-enq-$n" ] && "$FAKE_DIR/on-enq-$n"   # a hook for the n-th enqueue call (the marker cases look at the marker before GitHub accepts)
                                    if [ -e "$FAKE_DIR/enqfail" ] || [ -e "$FAKE_DIR/enqfail.$n" ]; then echo '{"errors":[{"message":"Required status check missing"}]}'; echo "gh: GraphQL error" >&2; exit 1; fi
                                    echo '{"data":{"enqueuePullRequest":{"mergeQueueEntry":{"state":"QUEUED","position":1}}}}'; exit 0 ;;
            *"REMOVED_FROM_MERGE_QUEUE_EVENT"*) n=$(nth reason); [ -f "$FAKE_DIR/reason.$n.json" ] || n=$(last reason "$n")   # reason.<n>.json (the n-th removal looked up, or the last), else reason.json, else none
                                    cat "$FAKE_DIR/reason.$n.json" 2>/dev/null || cat "$FAKE_DIR/reason.json" 2>/dev/null || echo '{"data":{"repository":{"pullRequest":{"timelineItems":{"nodes":[]}}}}}'; exit 0 ;;
            *"mergeQueueEntry{state position}"*) n=$(( $(cat "$FAKE_DIR/gq.count" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_DIR/gq.count"
                                    [ -x "$FAKE_DIR/on-gq-$n" ] && "$FAKE_DIR/on-gq-$n"   # a hook for the n-th read of the PR's queue entry
                                    while [ "$n" -gt 0 ] && [ ! -f "$FAKE_DIR/gq.$n.json" ]; do n=$((n - 1)); done
                                    cat "$FAKE_DIR/gq.$n.json"; exit 0 ;;
        esac
        echo "unexpected graphql: $allargs" >> "$FAKE_DIR/bad"; exit 1
    fi
    case "$path" in
        */git/ref/heads/*) b="${path#*/git/ref/heads/}"   # the sweep's branch check: ref500 fails every read, a branch listed in gone answers 404, any other exists
                           [ -e "$FAKE_DIR/ref500" ] && { echo "gh: Server Error (HTTP 500)" >&2; exit 1; }
                           grep -qxF -- "$b" "$FAKE_DIR/gone" 2>/dev/null && { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
                           echo '{"ref":"refs/heads/x"}'; exit 0 ;;
        */git/refs/heads/*) [ -e "$FAKE_DIR/delfail" ] && exit 1; exit 0 ;;   # the head branch deleted after a queue merge (the call is logged above)
        */pulls/*) k=pr ;;
        */check-runs*) k=cr ;;
        */actions/runs*) k=wr ;;
        *) echo "unexpected: $path" >> "$FAKE_DIR/bad"; exit 1 ;;
    esac
    sha="${path#*/commits/}"; sha="${sha%%/*}"
    if [ "$k" = cr ] && [ -f "$FAKE_DIR/mgcr.$sha.json" ]; then body=$(cat "$FAKE_DIR/mgcr.$sha.json")   # a merge group's commit has check runs of its own, outside the count below
    else
        # the n-th ask of a kind gets <kind>.<n>.json, or the last one there is
        n=$(nth "$k")
        [ -x "$FAKE_DIR/on-$k-$n" ] && "$FAKE_DIR/on-$k-$n"     # a hook for the n-th ask of a kind: the poller's file changes while a release waits
        n=$(last "$k" "$n")
        if [ "$n" -gt 0 ]; then body=$(cat "$FAKE_DIR/$k.$n.json"); else body='{"total_count":0,"check_runs":[]}'; fi
    fi
    etag="\"$(printf '%s' "$body" | md5sum | cut -c1-32)\""
    if [ -n "$inm" ] && [ "$inm" = "$etag" ]; then
        echo "$path" >> "$FAKE_DIR/c304"
        printf 'HTTP/2.0 304 Not Modified\r\nEtag: %s\r\n\r\n' "$etag"; echo "gh: HTTP 304" >&2; exit 1
    fi
    echo "$path" >> "$FAKE_DIR/c200"
    printf 'HTTP/2.0 200 OK\r\nContent-Type: application/json\r\nEtag: %s\r\n\r\n%s\n' "$etag" "$body"
fi
FAKE
cat > "$HOME/client.py" <<'FAKE'
import os, sys
d, a = os.environ["FAKE_DIR"], sys.argv[1:]
open(os.path.join(d, "all"), "a").write(" ".join(a) + "\n")     # every call, in order
if a[:1] == ["released"]:                                        # client.py released --pr <PR url> --sha <merge commit>: its own file, so "messages" stays the messages
    open(os.path.join(d, "released"), "a").write(" ".join(a[1:]) + "\n")
    f = os.environ.get("FAKE_RELEASED_FAIL")
    if f:                                                        # a refusal or an unreachable server: one line on stdout, exit 1, as the real client does
        print("stackshot: items not settled [403] repo not accepted" if f == "1" else "E" * 400); sys.exit(1)
    n = a[2].rsplit("/", 1)[1]
    print("stackshot: PR #" + n + ": closed item-a (outcome done: shipped) — Fix the thing")
    print("stackshot: PR #" + n + ": left item-b alone: another step is open")
    sys.exit(0)
open(os.path.join(d, "messages"), "a").write(" ".join(a) + "\n")
FAKE
cat > "$HOME/bin/systemd-run" <<'FAKE'
#!/bin/bash
echo "systemd-run $*" >> "$FAKE_DIR/calls"
FAKE
printf '#!/bin/bash\nexit 3\n' > "$HOME/bin/systemctl"   # no unit is active
cat > "$HOME/bin/curl" <<'FAKE'
#!/bin/bash
# the live page over its socket: GET / and /static/<name> answer with $FAKE_DIR/served.ROOT and served.<name> (404 when absent; status.<name> overrides it); curlfail makes curl itself fail
echo "curl $*" >> "$FAKE_DIR/curlcalls"
[ -e "$FAKE_DIR/curlfail" ] && exit 7
out=/dev/null; url=
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift ;; --max-time|--unix-socket|-w) shift ;; http*) url="$1" ;; esac; shift; done
p="${url#http://localhost}"; if [ "$p" = / ]; then n=ROOT; else n="${p#/static/}"; fi
src="$FAKE_DIR/served.$n"   # first.<name> is served instead for the first firstn.<name> asks (a page that is wrong for a while, then right)
if [ -f "$FAKE_DIR/firstn.$n" ] && [ "$(cat "$FAKE_DIR/firstn.$n")" -gt 0 ]; then echo $(( $(cat "$FAKE_DIR/firstn.$n") - 1 )) > "$FAKE_DIR/firstn.$n"; src="$FAKE_DIR/first.$n"; fi
code=200; [ -f "$src" ] && cat "$src" > "$out" || { : > "$out"; code=404; }
[ -f "$FAKE_DIR/status.$n" ] && code="$(cat "$FAKE_DIR/status.$n")"
printf '%s' "$code"
FAKE
chmod +x "$HOME/bin/gh" "$HOME/bin/systemd-run" "$HOME/bin/systemctl" "$HOME/bin/curl"

# the production checkout stand-in: a copy of release.sh next to a deploy.sh that only logs
CO="$HOME/co"; mkdir -p "$CO/lib"; cp "$ROOT/release.legacy.sh" "$CO/release.legacy.sh"; cp "$ROOT/lib/cipoll.py" "$CO/lib/cipoll.py"; cp "$ROOT/lib/stackshot-path.sh" "$CO/lib/stackshot-path.sh"
cat > "$CO/deploy.sh" <<'FAKE'
#!/bin/bash
echo "deploy.sh $*" >> "$FAKE_DIR/calls"; [ "${1:-}" = --check ] || echo "${DEPLOY_TO:-}" >> "$FAKE_DIR/deployto"   # the commit a deploy was pinned to
[ "${1:-}" = --check ] && exit "${FAKE_DRIFT:-0}"
[ -n "${FAKE_DEPLOY_REFUSE:-}" ] && { echo "deploy refused: the production checkout has drifted"; exit 1; }
[ -n "${FAKE_DEPLOY_FAIL:-}" ] && { echo "deploy boom"; exit 1; }
[ -n "${FAKE_DEPLOY_NOCHANGE:-}" ] && { echo "already at origin/main (0123456); nothing to deploy"; echo "changed: nothing"; exit 0; }
echo "changed: lib/common.sh"
FAKE
chmod +x "$CO/deploy.sh" "$CO/release.legacy.sh"
git -C "$CO" init -q -b main; git -C "$CO" config user.email t@t; git -C "$CO" config user.name t
git -C "$CO" remote add origin https://github.com/o/r.git; git -C "$CO" add -A; git -C "$CO" commit -q -m base
SHA=0123456789abcdef0123456789abcdef01234567

view() { printf '{"state":"%s","mergeable":"%s","title":"Fix the thing","headRefName":"b","mergeCommit":%s}\n' "$1" "$2" "$3" > "$FAKE_DIR/view.json"; }
cruns() {  # <n> <name:status:conclusion>… → cr.<n>.json, the check runs GitHub lists for main's commit
    local n="$1" body="" r; shift
    for r in "$@"; do IFS=: read -r a b c <<< "$r"; body="$body${body:+,}{\"name\":\"$a\",\"status\":\"$b\",\"conclusion\":$([ "$c" = - ] && echo null || echo "\"$c\"")}"; done
    echo "{\"total_count\":$#,\"check_runs\":[$body]}" > "$FAKE_DIR/cr.$n.json"
}
prhead() { echo "{\"head\":{\"sha\":\"$2\"}}" > "$FAKE_DIR/pr.$1.json"; }   # <n> <sha> → pr.<n>.json, the PR's n-th read
wruns() { echo "{\"total_count\":$1,\"workflow_runs\":[]}" > "$FAKE_DIR/wr.1.json"; }   # the workflow runs GitHub lists for main's commit
n200() { grep -c -- "$1" "$FAKE_DIR/c200" 2>/dev/null || true; }
n304() { grep -c -- "$1" "$FAKE_DIR/c304" 2>/dev/null || true; }
reset() { rm -f "$FAKE_DIR"/*; : > "$FAKE_DIR/calls"; wruns 0; echo "$SHA" > "$FAKE_DIR/mergeoid"; rm -rf "$HOME/state"; unset FAKE_DEPLOY_REFUSE FAKE_DRIFT FAKE_DEPLOY_FAIL FAKE_DEPLOY_NOCHANGE FAKE_RELEASED_FAIL; }
release() { out=$(bash "$CO/release.legacy.sh" "$@" 2>&1); rc=$?; }
calls() { cat "$FAKE_DIR/calls"; }
called() { calls | grep -q -- "$1"; }
msgs() { cat "$FAKE_DIR/messages" 2>/dev/null; }
MERGED_C="{\"oid\":\"$SHA\"}"
PASS3=("changes:completed:success" "suites:completed:success" "web:completed:skipped")

echo "== an open PR: merged, then deployed (as before)"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 12
[ "$rc" = 0 ] && called "gh pr merge 12 --repo o/r --merge --delete-branch --admin" && called "^deploy.sh $" && [[ "$(msgs)" == *"[release] PR #12 merged and deployed — Fix the thing"* ]] && [[ "$(msgs)" != *"already merged"* ]] \
    && ok "open: gh pr merge ran, then deploy.sh, one plain 'merged and deployed' message" || bad "open: rc=$rc calls=$(calls) msgs=$(msgs) $out"
called "gh api repos/o/r/pulls/12 " && called "gh api repos/o/r/commits/$SHA/check-runs" && [ ! -e "$FAKE_DIR/bad" ] \
    && ok "open: the PR's head commit and that commit's check runs are read through gh api (no gh pr checks)" || bad "open: calls=$(calls) bad=$(cat "$FAKE_DIR/bad" 2>/dev/null)"

echo "== a long pr view answer that says UNKNOWN early: still asked again"
reset; view OPEN MERGEABLE null; mv "$FAKE_DIR/view.json" "$FAKE_DIR/view.next.json"; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
{ echo '{"state":"OPEN","mergeable":"UNKNOWN",'; yes ' ' | head -n 200000; echo '"title":"Fix the thing","headRefName":"b","mergeCommit":null}'; } > "$FAKE_DIR/view.json"   # far more than a pipe holds
release --run 12
[ "$rc" = 0 ] && called "gh pr merge 12 " && ok "UNKNOWN is seen however much follows it: asked again, then merged" || bad "long view: rc=$rc ${out:0:600}"

echo "== a deploy that changed nothing sends no message"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_NOCHANGE=1
release --run 12
[ "$rc" = 0 ] && called "^deploy.sh $" && [ -z "$(msgs)" ] && [[ "$out" == *"no message: the deploy changed nothing"* ]] \
    && ok "changed: nothing -> exit 0, no message to the project, one log line" || bad "no-change: rc=$rc msgs=$(msgs) $out"
unset FAKE_DEPLOY_NOCHANGE

echo "== an already merged PR: no merge, the checks on main waited for, then deployed"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-" "web:queued:-"; cruns 2 "${PASS3[@]}"
release --run 13
[ "$rc" = 0 ] && ! called "pr merge" && ! called "pr checks" && called "gh api repos/o/r/commits/$SHA/check-runs" && [ "$(grep -c check-runs "$FAKE_DIR/calls")" -ge 2 ] && [ ! -e "$FAKE_DIR/bad" ] \
    && ok "merged: no gh pr merge, no PR checks; main's check runs asked for twice (pending, then green)" || bad "merged: rc=$rc calls=$(calls) $out"
called "^deploy.sh $" && [[ "$out" == *"checks on main (0123456) pass: changes, suites; skipped, not needed by this change: web"* ]] \
    && ok "merged: deploy.sh ran after the checks on main passed" || bad "merged: no deploy or no verdict line: $out"
[ "$(msgs | wc -l)" = 1 ] && [[ "$(msgs)" == *"[release] PR #13 merged and deployed (it was already merged; the checks on main passed) — Fix the thing"* ]] \
    && ok "merged: one message, saying it was already merged" || bad "merged: messages=$(msgs)"

echo "== an already merged PR whose check fails on main: no deploy"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:completed:failure"
release --run 14
[ "$rc" = 1 ] && ! called "^deploy.sh $" && ! called "pr merge" && [[ "$(msgs)" == *"[release] PR #14 FAILED at checks: a check failed on main (0123456), so nothing was deployed: changes=pass, suites=fail"* ]] \
    && ok "failing check on main: exit 1, deploy never run, the message names the step and the checks" || bad "failing: rc=$rc calls=$(calls) msgs=$(msgs) $out"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:completed:cancelled"
release --run 14; [ "$rc" = 1 ] && ! called "^deploy.sh $" && ok "a cancelled check run counts as a failure too" || bad "cancelled: rc=$rc $out"

reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}" "runner-guard-selftest:completed:failure"
release --run 14; [ "$rc" = 0 ] && called "^deploy.sh $" && ok "the runner guard self-test, which fails by design, is not read as a failed check" || bad "guard selftest: rc=$rc $out"

echo "== an already merged PR with nothing on main"
reset; view MERGED "" "$MERGED_C"
release --run 15
[ "$rc" = 0 ] && called "gh api repos/o/r/actions/runs?head_sha=$SHA" && [ ! -e "$FAKE_DIR/bad" ] && called "^deploy.sh $" && [[ "$out" == *"no workflow run on 0123456 either: nothing to wait for"* ]] \
    && ok "no check run and no workflow run on main's commit: goes on after the grace" || bad "none: rc=$rc calls=$(calls) $out"
reset; view MERGED "" "$MERGED_C"; wruns 1
release --run 15
[ "$rc" = 1 ] && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at checks: still pending after 0 min on main (0123456), so nothing was deployed"* ]] \
    && ok "no check run yet but a workflow run is listed: keeps waiting, fails at the end of the wait, no deploy" || bad "queued: rc=$rc calls=$(calls) msgs=$(msgs) $out"

echo "== --merged"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "suites:completed:success"
release --run --merged 16
[ "$rc" = 1 ] && ! called "pr merge" && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at pr state: the PR is OPEN, not merged"* ]] \
    && ok "--merged on an open PR: refused, nothing merged or deployed" || bad "--merged open: rc=$rc calls=$(calls) msgs=$(msgs) $out"
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
release --run --merged 17
[ "$rc" = 0 ] && ! called "pr merge" && called "^deploy.sh $" && ok "--merged on a merged PR: deployed like the plain form" || bad "--merged merged: rc=$rc $out"

echo "== a drifted checkout"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "suites:completed:success"; export FAKE_DRIFT=1
release --run 18
[ "$rc" = 0 ] && called "pr merge 18" && [ "$(grep -c '^deploy.sh' "$FAKE_DIR/calls")" = 1 ] && [ ! -e "$FAKE_DIR/deployto" ] && [[ "$out" == *"merged, not deployed: the production checkout has drifted"* ]] \
    && [[ "$(msgs)" == *"[release] PR #18 merged, not deployed: the production checkout has drifted"* ]] && [ ! -e "$HOME/state/salamander/releases/deploy.paused" ] \
    && ok "open + a dirty checkout: still merged (the drift check runs after the merge), the real deploy never ran, 'merged, not deployed' is the message, exit 0, nothing paused" || bad "drift open: rc=$rc calls=$(calls) msgs=$(msgs) $out"
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"; export FAKE_DRIFT=1
release --run 18
[ "$rc" = 0 ] && [ "$(grep -c '^deploy.sh' "$FAKE_DIR/calls")" = 1 ] && [[ "$(msgs)" == *"[release] PR #18 merged, not deployed: the production checkout has drifted"* ]] \
    && ok "merged + drift: the real deploy never ran, the message says merged, not deployed" || bad "drift merged: rc=$rc calls=$(calls) msgs=$(msgs) $out"

echo "== the live release is reported to stackshot (client.py released), before the final message, never failing the release"
MSHA=89abcdef0123456789abcdef0123456789abcdef
released_of() { cat "$FAKE_DIR/released" 2>/dev/null; }
lineno() { grep -n -- "$1" "$FAKE_DIR/calls" | head -1 | cut -d: -f1; }
# an open PR: the merge commit is read from GitHub after our merge
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$MSHA" > "$FAKE_DIR/mergeoid"
release --run 12
[ "$rc" = 0 ] && [ "$(released_of)" = "--pr https://github.com/o/r/pull/12 --sha $MSHA" ] \
    && ok "open: the fake client got released --pr https://github.com/o/r/pull/12 --sha <the merge sha>, once" || bad "open released: rc=$rc released=$(released_of) $out"
[[ "$out" == *"items of PR #12: PR #12: closed item-a (outcome done: shipped) — Fix the thing;PR #12: left item-b alone: another step is open"* ]] \
    && ok "open: the log carries the client's lines as 'items of PR #12: …', joined with ';'" || bad "open items line: $out"
[ "$(sed -n 1p "$FAKE_DIR/all" | cut -d' ' -f1)" = released ] && [[ "$(sed -n 2p "$FAKE_DIR/all")" == "message projects/salamander [release] PR #12 merged and deployed — Fix the thing"* ]] && [ "$(wc -l < "$FAKE_DIR/all")" = 2 ] \
    && ok "open: released first, then the final message (still sent, exactly one)" || bad "open order: $(cat "$FAKE_DIR/all")"
[ "$(lineno 'pr merge 12')" -lt "$(lineno 'json mergeCommit --jq')" ] \
    && ok "open: the merge commit is asked for only after the merge" || bad "open: the merge commit was read out of order: $(calls)"
# an already merged PR: main's merge commit, no extra read
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
release --run 13
[ "$rc" = 0 ] && [ "$(released_of)" = "--pr https://github.com/o/r/pull/13 --sha $SHA" ] && ! called "--jq" && [[ "$(msgs)" == *"[release] PR #13 merged and deployed (it was already merged"* ]] \
    && ok "merged: released with main's merge commit (the one the checks ran on); GitHub is not asked for it again" || bad "merged released: rc=$rc released=$(released_of) calls=$(calls) $out"
# a client that fails: the release goes on
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$MSHA" > "$FAKE_DIR/mergeoid"; export FAKE_RELEASED_FAIL=1
release --run 12
[ "$rc" = 0 ] && called "^deploy.sh $" && [[ "$out" == *"live release not reported to stackshot: stackshot: items not settled [403] repo not accepted"* ]] && [[ "$out" != *"items of PR #12"* ]] \
    && [[ "$(msgs)" == *"[release] PR #12 merged and deployed"* ]] && ok "a refused report: exit 0, deployed, 'live release not reported to stackshot: …' in the log, the final message still sent" || bad "refused: rc=$rc msgs=$(msgs) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$MSHA" > "$FAKE_DIR/mergeoid"; export FAKE_RELEASED_FAIL=long
release --run 12
[ "$rc" = 0 ] && printf '%s\n' "$out" | grep -Eq 'live release not reported to stackshot: E{300}$' && ok "a long error is cut to its first 300 characters" || bad "long error: rc=$rc $out"
# no client configured (SALA_STACKSHOT_DIR is empty in this suite): nothing sent, one line
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$MSHA" > "$FAKE_DIR/mergeoid"
out=$(STACKSHOT_CLIENT= bash "$CO/release.legacy.sh" --run 12 2>&1); rc=$?
[ "$rc" = 0 ] && called "^deploy.sh $" && [ ! -e "$FAKE_DIR/all" ] && [ "$(printf '%s\n' "$out" | grep -c 'stackshot not configured: live release not reported')" = 1 ] && [[ "$out" == *"message not sent: [release] PR #12 merged and deployed"* ]] \
    && ok "no client (STACKSHOT_CLIENT and SALA_STACKSHOT_DIR empty): nothing sent, one 'stackshot not configured' line, the release goes on" || bad "no client: rc=$rc all=$(cat "$FAKE_DIR/all" 2>/dev/null) $out"
# the client from the stackshot checkout (STACKSHOT_CLIENT unset): the package path of a new checkout, the root path of an old one, the package path when both are there
for lay in new old both; do
    SST="$HOME/sstree-$lay"; rm -rf "$SST"; mkdir -p "$SST/stackshot/fleet"
    case "$lay" in new|both) cp "$HOME/client.py" "$SST/stackshot/fleet/client.py" ;; esac
    case "$lay" in old) cp "$HOME/client.py" "$SST/client.py" ;; both) printf 'import sys; sys.exit(9)\n' > "$SST/client.py" ;; esac   # the old root file of "both" is a forwarder: it must not be the one called
    reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$MSHA" > "$FAKE_DIR/mergeoid"
    out=$(env -u STACKSHOT_CLIENT SALA_STACKSHOT_DIR="$SST" bash "$CO/release.legacy.sh" --run 12 2>&1); rc=$?
    [ "$rc" = 0 ] && [ "$(released_of)" = "--pr https://github.com/o/r/pull/12 --sha $MSHA" ] \
        && ok "SALA_STACKSHOT_DIR with a $lay checkout: the release was reported through the client the probe found" || bad "dir $lay: rc=$rc released=$(released_of) $out"
done
# a failed release never reports
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$MSHA" > "$FAKE_DIR/mergeoid"; export FAKE_DEPLOY_FAIL=1
release --run 12
[ "$rc" = 1 ] && [ ! -e "$FAKE_DIR/released" ] && [[ "$(msgs)" == *"FAILED at deploy"* ]] && [[ "$out" != *"live release"* ]] && ok "deploy fails: exit 1, released never called, only the FAILED message" || bad "deploy fail: rc=$rc released=$(released_of) msgs=$(msgs) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "changes:completed:success" "suites:completed:failure"
release --run 12
[ "$rc" = 1 ] && [ ! -e "$FAKE_DIR/released" ] && ok "a failing check: released never called" || bad "check fail: rc=$rc $(released_of)"
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_FAIL=1
release --run 13
[ "$rc" = 1 ] && [ ! -e "$FAKE_DIR/released" ] && ok "merged mode, deploy fails: released never called" || bad "merged deploy fail: rc=$rc $(released_of)"
# GitHub names no merge commit: the first-parent merge of this checkout is used; with neither, a line and no call
git -C "$CO" checkout -q -b side; echo x > "$CO/x"; git -C "$CO" add x; git -C "$CO" commit -q -m side; git -C "$CO" checkout -q main
git -C "$CO" merge -q --no-ff side -m "Merge pull request #70 from o/side"; GITSHA=$(git -C "$CO" rev-parse HEAD)
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; rm -f "$FAKE_DIR/mergeoid"
release --run 70
[ "$rc" = 0 ] && [ "$(released_of)" = "--pr https://github.com/o/r/pull/70 --sha $GITSHA" ] && [ "$(cat "$FAKE_DIR/deployto")" = "$GITSHA" ] && ok "GitHub names none: the PR's merge in the checkout's first-parent history is reported, and the deploy is pinned to it" || bad "git fallback: rc=$rc released=$(released_of) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; rm -f "$FAKE_DIR/mergeoid"
release --run 71
[ "$rc" = 0 ] && [ ! -e "$FAKE_DIR/released" ] && ! called "^deploy.sh $" && [[ "$out" == *"merged, not deployed: neither GitHub nor this checkout names the merge commit of PR #71"* ]] && [[ "$(msgs)" == *"[release] PR #71 merged, not deployed: neither GitHub"* ]] \
    && ok "no merge commit anywhere: merged, not deployed (nothing to pin the deploy to), nothing reported, exit 0" || bad "no sha: rc=$rc released=$(released_of) $out"

echo "== GitHub's API budget: the poll interval"
# a fake sleep that logs its argument and returns at once, so the real default (60 s) can be observed without waiting; the wait is 3 s, so the first sleep ends it
printf '#!/bin/bash\necho "$*" >> "$FAKE_DIR/sleeps"\n' > "$HOME/bin/sleep"; chmod +x "$HOME/bin/sleep"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-"
out=$(env -u SALA_RELEASE_POLL bash "$CO/release.legacy.sh" --run 30 2>&1); rc=$?
[ "$rc" = 1 ] && [ "$(cat "$FAKE_DIR/sleeps" 2>/dev/null)" = 60 ] && ok "no SALA_RELEASE_POLL: the checks are looked at every 60 s" || bad "default poll: rc=$rc sleeps=$(cat "$FAKE_DIR/sleeps" 2>/dev/null) $out"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-"
out=$(SALA_RELEASE_POLL=7 bash "$CO/release.legacy.sh" --run 30 2>&1); rc=$?
[ "$rc" = 1 ] && [ "$(cat "$FAKE_DIR/sleeps" 2>/dev/null)" = 7 ] && ok "SALA_RELEASE_POLL still overrides it" || bad "override poll: rc=$rc sleeps=$(cat "$FAKE_DIR/sleeps" 2>/dev/null) $out"
rm -f "$HOME/bin/sleep"

echo "== a read repeated on a timer sends its ETag; a 304 gives the kept answer"
# pending, pending, pending, then green: 4 looks = a 200, two 304s (nothing changed), a 200 (it changed)
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-"; cp "$FAKE_DIR/cr.1.json" "$FAKE_DIR/cr.2.json"; cp "$FAKE_DIR/cr.1.json" "$FAKE_DIR/cr.3.json"; cruns 4 "${PASS3[@]}"
release --run 31
[ "$rc" = 0 ] && called "^deploy.sh $" && [ "$(n200 check-runs)" = 2 ] && [ "$(n304 check-runs)" = 2 ] && [ "$(grep -c 'If-None-Match' "$FAKE_DIR/calls")" = 3 ] \
    && ok "check runs: first look 200, two unchanged looks 304 (If-None-Match sent), a changed one 200; the verdict followed the kept body, then the new one" \
    || bad "etag: rc=$rc 200=$(n200 check-runs) 304=$(n304 check-runs) calls=$(calls) $out"
first=$(grep -m1 check-runs "$FAKE_DIR/calls")
[[ "$first" != *"If-None-Match"* ]] && ok "the first look sends no ETag" || bad "first look sent one: $first"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-"
release --run 31
[ "$rc" = 1 ] && [[ "$(msgs)" == *"still pending after 0 min on main (0123456)"* ]] && [ "$(n304 check-runs)" -ge 2 ] \
    && ok "a 304 on a pending run keeps the wait going to its end (the kept body is the verdict)" || bad "304 pending: rc=$rc msgs=$(msgs) $out"

echo "== an open PR follows its head commit when it moves"
OTHER=fedcba9876543210fedcba9876543210fedcba98
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; prhead 2 "$OTHER"; cruns 1 "suites:in_progress:-"; cruns 2 "suites:completed:success"
release --run 32
[ "$rc" = 0 ] && called "commits/$SHA/check-runs" && called "commits/$OTHER/check-runs" && called "pr merge 32" \
    && ok "a push while it waits: the new head's check runs decide, then it is merged" || bad "head moves: rc=$rc calls=$(calls) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "changes:completed:success" "suites:completed:failure"
release --run 32
[ "$rc" = 1 ] && ! called "pr merge" && [[ "$(msgs)" == *"FAILED at checks: a check failed: changes=pass, suites=fail"* ]] && ok "open PR with a failing check: not merged" || bad "open fail: rc=$rc msgs=$(msgs) $out"

echo "== shared reads: releases waiting on one commit read it once between them"
# TTL far longer than the test: the first look asks GitHub, every other look of either release reuses it
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-"
( export SALA_RELEASE_GH_TTL=1000; bash "$CO/release.legacy.sh" --run 40 > "$HOME/r40.out" 2>&1 ) & p1=$!
( export SALA_RELEASE_GH_TTL=1000; bash "$CO/release.legacy.sh" --run 41 > "$HOME/r41.out" 2>&1 ) & p2=$!
wait $p1; r1=$?; wait $p2; r2=$?
[ "$r1" = 1 ] && [ "$r2" = 1 ] && [ "$(grep -c "gh api repos/o/r/commits/$SHA/check-runs" "$FAKE_DIR/calls")" = 1 ] \
    && ok "two releases, four looks each: one call to GitHub in all" || bad "shared: r1=$r1 r2=$r2 calls=$(calls)"
ls "$HOME/state/salamander/releases/gh-cache" 2>/dev/null | grep -q '\.body$' && ok "the answer is kept under <state>/gh-cache" || bad "no cache folder: $(ls -R "$HOME/state" 2>&1 | head)"
reset; view MERGED "" "$MERGED_C"; cruns 1 "changes:completed:success" "suites:in_progress:-"
release --run 40
[ "$rc" = 1 ] && [ "$(grep -c "gh api repos/o/r/commits/$SHA/check-runs" "$FAKE_DIR/calls")" = 4 ] && ok "TTL 0: every look asks (4 looks, 4 calls), the rest of the suite's setting" || bad "ttl 0: rc=$rc calls=$(calls)"
# a cached answer is reused across releases only while it is younger than the TTL; an old one is asked again, with its ETag
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
SALA_RELEASE_GH_TTL=1000 release --run 42; first_calls=$(grep -c check-runs "$FAKE_DIR/calls")
touch -d '2 hours ago' "$HOME"/state/salamander/releases/gh-cache/*.body
SALA_RELEASE_GH_TTL=1000 release --run 43
[ "$first_calls" = 1 ] && [ "$(grep -c check-runs "$FAKE_DIR/calls")" = 2 ] && [ "$(n304 check-runs)" = 1 ] && [ "$rc" = 0 ] \
    && ok "an answer older than the TTL is asked again with its ETag (304), and used" || bad "stale: first=$first_calls calls=$(calls) $out"

echo "== the CI-run poller's file"
CIF="$HOME/state/salamander/ci-runs/o__r.json"
cifile() {  # <age seconds> <sha:status>… → the poller's file for o/r, last refreshed <age> s ago, one workflow run per spec
    local age="$1"; shift
    mkdir -p "$(dirname "$CIF")"
    python3 - "$CIF" "$age" "$@" <<'PY'
import json, os, sys, time
f, age, specs = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
runs = [{"id": 900 + i, "name": "tests", "head_sha": sp.split(":")[0], "head_branch": "b", "event": "pull_request", "status": sp.split(":")[1],
         "conclusion": None if sp.split(":")[1] != "completed" else "success", "created_at": "t", "updated_at": "t", "html_url": "u", "run_attempt": 1} for i, sp in enumerate(specs)]
t = int(time.time()) - age
json.dump({"repo": "o/r", "updated": t, "updated_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)), "runs": runs}, open(f + ".tmp", "w"))
os.replace(f + ".tmp", f)
PY
}
ncr() { grep -c "check-runs" "$FAKE_DIR/calls" 2>/dev/null || true; }
# a fresh file shows the head commit's run going: no check-runs call at all; the wait runs to its end like a pending check
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:in_progress"
release --run 50
[ "$rc" = 1 ] && [ "$(ncr)" = 0 ] && ! called "pr merge" && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at checks: still pending after 0 min"* ]] && [[ "$out" == *"1 of 1 run(s) of 0123456 not completed"* ]] \
    && ok "fresh file, run in progress: no check-runs call, waited to the end of the wait, not merged (even though the check runs would have passed: the file only ever says 'going')" || bad "going: rc=$rc cr=$(ncr) calls=$(calls) msgs=$(msgs) $out"
# the same file, merged mode (the commit is main's merge commit)
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:queued"
release --run 51
[ "$rc" = 1 ] && [ "$(ncr)" = 0 ] && ! called "^deploy.sh $" && ok "merged mode: the same, nothing deployed while the file shows the run going" || bad "merged going: rc=$rc cr=$(ncr) $out"
# the run completed: the check-runs read decides (pass here)
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:completed"
release --run 52
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && called "pr merge 52" && ok "file says completed: the check-runs read before the merge passes (and one more on main after it); merged and deployed" || bad "completed: rc=$rc cr=$(ncr) $out"
# a completed file never passes what the check runs fail
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "changes:completed:success" "suites:completed:failure"; cifile 5 "$SHA:completed"
release --run 53
[ "$rc" = 1 ] && [ "$(ncr)" = 1 ] && ! called "pr merge" && [[ "$(msgs)" == *"FAILED at checks: a check failed: changes=pass, suites=fail"* ]] && ok "file says completed, check runs fail: not merged (the file cannot pass a release)" || bad "completed+fail: rc=$rc msgs=$(msgs) $out"
# a stale file is not believed: the check-runs read as before
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 600 "$SHA:in_progress"
release --run 54
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && called "pr merge 54" && ok "a 600 s old file (limit 120): ignored, the check-runs read passes" || bad "stale: rc=$rc cr=$(ncr) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 100 "$SHA:in_progress"
SALA_RELEASE_CIFILE_MAX_AGE=60 release --run 54
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && ok "SALA_RELEASE_CIFILE_MAX_AGE=60 turns a 100 s old file away" || bad "max-age knob: rc=$rc cr=$(ncr) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:in_progress"
SALA_RELEASE_CIFILE_MAX_AGE=0 release --run 54
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && ok "SALA_RELEASE_CIFILE_MAX_AGE=0: the file is never used" || bad "max-age 0: rc=$rc cr=$(ncr) $out"
# no run of this sha in the file, no file, a corrupt file, no poller code: all fall back
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$OTHER:in_progress"
release --run 55
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && ok "a fresh file with no run of this commit: absence is not believed (it lists only the latest 30 runs), the check-runs read" || bad "other sha: rc=$rc cr=$(ncr) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 56
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && ok "no file: the check-runs read, as before" || bad "no file: rc=$rc cr=$(ncr) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:in_progress"; printf '{"repo":"o/r","updated":' > "$CIF"
release --run 56
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && ok "a torn or corrupt file: the check-runs read" || bad "corrupt: rc=$rc cr=$(ncr) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:in_progress"; mv "$CO/lib/cipoll.py" "$CO/lib/cipoll.py.off"
release --run 56
mv "$CO/lib/cipoll.py.off" "$CO/lib/cipoll.py"
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && ok "a checkout with no lib/cipoll.py: the check-runs read" || bad "no code: rc=$rc cr=$(ncr) $out"
# the file turns completed while the release waits (the poller saw the run finish): going → one check-runs read → pass
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; cifile 5 "$SHA:in_progress"
cat > "$FAKE_DIR/on-pr-2" <<FLIP
#!/bin/bash
python3 - "$CIF" <<'PY'
import json, os, sys, time
f = sys.argv[1]
d = json.load(open(f)); d["updated"] = int(time.time())
for r in d["runs"]: r["status"], r["conclusion"] = "completed", "success"
json.dump(d, open(f + ".tmp", "w")); os.replace(f + ".tmp", f)
PY
FLIP
chmod +x "$FAKE_DIR/on-pr-2"
SALA_RELEASE_WAIT=30 release --run 57
[ "$rc" = 0 ] && [ "$(ncr)" = 2 ] && called "pr merge 57" && [[ "$out" == *"waiting on the ci-runs file, no GitHub call"* ]] && ok "the file turns completed during the wait: the going look made no check-runs call, the next one made one and passed" || bad "flip: rc=$rc cr=$(ncr) calls=$(calls) $out"

echo "== a check is judged by its newest run (same check, several runs on one commit)"
# <n> <name|status|conclusion|started_at|id>… → cr.<n>.json with start times, ids and the app, as GitHub lists them (in any order)
cruns_t() {
    local n="$1" body="" r; shift
    for r in "$@"; do IFS='|' read -r a b c d e <<< "$r"; body="$body${body:+,}{\"id\":$e,\"name\":\"$a\",\"status\":\"$b\",\"conclusion\":$([ "$c" = - ] && echo null || echo "\"$c\""),\"started_at\":$([ "$d" = - ] && echo null || echo "\"$d\""),\"app\":{\"id\":15368}}"; done
    echo "{\"total_count\":$#,\"check_runs\":[$body]}" > "$FAKE_DIR/cr.$n.json"
}
OLD=2026-11-02T01:32:35Z; NEW=2026-11-02T01:33:24Z
# an old failed run + a newer passing run of the same check: the newer one counts, the PR is merged and deployed
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"
cruns_t 1 "clean-text|completed|failure|$OLD|1" "changes|completed|success|$OLD|2" "clean-text|completed|success|$NEW|3"
release --run 61
[ "$rc" = 0 ] && called "pr merge 61" && called "^deploy.sh $" && [[ "$out" != *"clean-text=fail"* ]] && ok "old failed + newer passing run of one check: passes, merged and deployed" || bad "old fail/new pass: rc=$rc calls=$(calls) $out"
# the same, listed newest first (the order does not matter)
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"
cruns_t 1 "clean-text|completed|success|$NEW|3" "clean-text|completed|failure|$OLD|1" "changes|completed|success|$OLD|2"
release --run 62
[ "$rc" = 0 ] && called "pr merge 62" && ok "the same listed newest first: passes" || bad "order: rc=$rc $out"
# an old passing run + a newer failed run: the newer one counts, the release fails and merges nothing
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"
cruns_t 1 "clean-text|completed|success|$OLD|1" "changes|completed|success|$OLD|2" "clean-text|completed|failure|$NEW|3"
release --run 63
[ "$rc" = 1 ] && ! called "pr merge" && ! called "^deploy.sh $" && [[ "$out" == *"a check failed"* ]] && [[ "$out" == *"clean-text=fail"* ]] && [[ "$out" != *"clean-text=pass"* ]] && ok "old passing + newer failed run: fails, nothing merged or deployed" || bad "old pass/new fail: rc=$rc calls=$(calls) $out"
# an old passing run + a newer run still going: the release waits (to the end of the wait here), never passes on the old run
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"
cruns_t 1 "clean-text|completed|success|$OLD|1" "changes|completed|success|$OLD|2" "clean-text|in_progress|-|$NEW|3"
release --run 64
[ "$rc" = 1 ] && ! called "pr merge" && [[ "$out" == *"still pending after 0 min"* ]] && ok "old passing + newer run in progress: waits (still pending at the end), not merged" || bad "old pass/new pending: rc=$rc calls=$(calls) $out"
# an old failed run + a newer run still queued (started_at null): the queued one is the newest, so the release waits rather than failing on the old run
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"
cruns_t 1 "clean-text|completed|failure|$OLD|1" "changes|completed|success|$OLD|2" "clean-text|queued|-|-|3"
release --run 66
[ "$rc" = 1 ] && ! called "pr merge" && [[ "$out" == *"still pending after 0 min"* ]] && [[ "$out" != *"a check failed"* ]] && ok "old failed + newer queued run (started_at null): waits, does not fail on the old run" || bad "old fail/new queued: rc=$rc calls=$(calls) $out"
# runs of two different checks are never folded into one: a failed run of another check still fails
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"
cruns_t 1 "clean-text|completed|success|$NEW|3" "suites|completed|failure|$OLD|1"
release --run 65
[ "$rc" = 1 ] && ! called "pr merge" && [[ "$out" == *"suites=fail"* ]] && ok "a failed run of a different check is not superseded by another check's newer pass" || bad "other check: rc=$rc $out"

echo "== a run canceled before its matrix expanded: the row left named by the template"
# mxcr <id|check suite|conclusion|name>… → cr.1.json; mxwr <run id|check suite|workflow id|event>… → wr.1.json, the commit's workflow runs
mxcr() {
    local body="" r a s c d
    for r in "$@"; do IFS='|' read -r a s c d <<< "$r"; body="$body${body:+,}{\"id\":$a,\"name\":\"$d\",\"status\":\"completed\",\"conclusion\":\"$c\",\"app\":{\"id\":15368},\"check_suite\":{\"id\":$s}}"; done
    echo "{\"total_count\":$#,\"check_runs\":[$body]}" > "$FAKE_DIR/cr.1.json"
}
mxwr() {
    local body="" r a s w e
    for r in "$@"; do IFS='|' read -r a s w e <<< "$r"; body="$body${body:+,}{\"id\":$a,\"check_suite_id\":$s,\"workflow_id\":$w,\"event\":\"$e\"}"; done
    echo "{\"total_count\":$#,\"workflow_runs\":[$body]}" > "$FAKE_DIR/wr.1.json"
}
TPL='web-shard (${{ matrix.shard }})'
LATER=("21|902|success|changes" "22|902|success|web-shard (1)" "23|902|success|web-shard (2)" "24|902|success|web")
mxopen() { reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; }
mxblocked() {  # <pr> <the row that must still count> <case>
    release --run "$1"
    [ "$rc" = 1 ] && ! called "pr merge" && ! called "^deploy.sh $" && [[ "$out" == *"a check failed"* ]] && [[ "$out" == *"$2"* ]] && ok "$3: still fails, nothing merged" || bad "$3: rc=$rc calls=$(calls) $out"
}
mxopen; mxcr "11|901|cancelled|changes" "12|901|cancelled|$TPL" "13|901|cancelled|web" "${LATER[@]}"; mxwr "501|901|7|pull_request" "502|902|7|pull_request"
release --run 70
[ "$rc" = 0 ] && called "pr merge 70" && called "^deploy.sh $" && called "gh api repos/o/r/actions/runs?head_sha=$SHA" && [ ! -e "$FAKE_DIR/bad" ] \
    && ok "a later run of the same workflow and event reported the shards: the canceled template row is ignored, merged and deployed" || bad "placeholder: rc=$rc calls=$(calls) $out"
mxopen; mxcr "12|901|cancelled|$TPL" "21|902|success|changes" "24|902|success|web"; mxwr "501|901|7|pull_request" "502|902|7|pull_request"
mxblocked 71 "$TPL=cancel" "a template row with no later expansion"
mxopen; mxcr "11|901|success|web-shard plan" "12|901|cancelled|web-shard \${{ matrix.shard }}" "21|902|success|web-shard plan" "22|902|success|changes"; mxwr "501|901|7|pull_request" "502|902|7|pull_request"
mxblocked 72 'web-shard ${{ matrix.shard }}=cancel' "a static job that only shares the prefix is no expansion"
mxopen; mxcr "12|901|cancelled|$TPL" "${LATER[@]}"; mxwr "501|901|7|pull_request" "502|902|8|pull_request"
mxblocked 73 "$TPL=cancel" "the expansion is another workflow's"
mxopen; mxcr "12|901|cancelled|$TPL" "${LATER[@]}"; mxwr "501|901|7|pull_request" "502|902|7|push"
mxblocked 74 "$TPL=cancel" "the expansion is another event's"
mxopen; mxcr "12|901|cancelled|$TPL" "${LATER[@]}"; mxwr "501|901|7|pull_request" "502|902|7|pull_request"
sed -i 's/"app":{"id":15368}/"app":{"id":99}/' "$FAKE_DIR/cr.1.json"   # no g: only the first row, the template's
mxblocked 79 "$TPL=cancel" "the expansion is another app's"
mxopen; mxcr "31|903|cancelled|$TPL" "${LATER[@]}"; mxwr "503|903|7|pull_request" "502|902|7|pull_request"
mxblocked 75 "$TPL=cancel" "the expansion is an earlier run's"
mxopen; mxcr "12|901|cancelled|$TPL" "${LATER[@]}"
mxblocked 76 "$TPL=cancel" "the workflow runs cannot be read"
mxopen; mxcr "12|901|cancelled|$TPL" "${LATER[@]}" "25|902|cancelled|fast-check"; mxwr "501|901|7|pull_request" "502|902|7|pull_request"
mxblocked 77 "fast-check=cancel" "another canceled check beside a replaced template row"
mxopen; mxcr "12|901|cancelled|$TPL" "21|902|success|changes" "22|902|failure|web-shard (1)"; mxwr "501|901|7|pull_request" "502|902|7|pull_request"
mxblocked 78 "web-shard (1)=fail" "the expansion itself failed"

echo "== GitHub's merge queue on main: the PR is put in the queue, GitHub merges it, the merge commit is deployed"
# mq=1 in the fake's folder: main has a merge queue. gq <n> <STATE> <merge oid|-> [entry state] [position] → the n-th read of the PR (the last one repeats)
gq() { printf '{"data":{"repository":{"pullRequest":{"state":"%s","mergeCommit":%s,"mergeQueueEntry":%s}}}}\n' "$2" "$([ "$3" = - ] && echo null || echo "{\"oid\":\"$3\"}")" "$([ -n "${4:-}" ] && echo "{\"state\":\"$4\",\"position\":${5:-1}}" || echo null)" > "$FAKE_DIR/gq.$1.json"; }
mqon() { echo 1 > "$FAKE_DIR/mq"; }
QSHA=76543210fedcba9876543210fedcba9876543210
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 OPEN - AWAITING_CHECKS 1; gq 3 MERGED "$QSHA"
release --run 80
[ "$rc" = 0 ] && ! called "pr merge" && called "^deploy.sh $" && [ ! -e "$FAKE_DIR/bad" ] && called "enqueuePullRequest" && called "-f id=PR_node_1" && called "-f h=$SHA" \
    && ok "queue on: the PR is enqueued with the node id and pinned to the head the checks passed on (expectedHeadOid), no gh pr merge, deployed after GitHub merged it" || bad "queue on: rc=$rc calls=$(calls) bad=$(cat "$FAKE_DIR/bad" 2>/dev/null) $out"
[[ "$out" == *"enqueued: the merge queue accepted the head 0123456"* ]] && [[ "$out" == *"in the merge queue (QUEUED position 1)"* ]] && [[ "$out" == *"merged by GitHub's merge queue as 7654321"* ]] \
    && ok "queue on: the log says enqueued, where the PR is in the queue, and the merge commit GitHub made" || bad "queue log: $out"
[ "$(released_of)" = "--pr https://github.com/o/r/pull/80 --sha $QSHA" ] && [[ "$(msgs)" == *"[release] PR #80 merged and deployed through GitHub's merge queue — Fix the thing"* ]] \
    && ok "queue on: stackshot is told the merge commit GitHub made (no extra read), and the message says it went through the merge queue" || bad "queue report: released=$(released_of) msgs=$(msgs)"
called "gh api repos/o/r/git/refs/heads/b -X DELETE" && [[ "$out" == *"deleted the head branch b"* ]] && ok "queue on: the head branch is deleted after the merge, as --delete-branch does" || bad "queue branch: calls=$(calls) $out"
called "commits/$QSHA/check-runs" && [ "$(lineno "commits/$QSHA/check-runs")" -lt "$(lineno '^deploy.sh $')" ] && [ "$(cat "$FAKE_DIR/deployto")" = "$QSHA" ] \
    && ok "queue on: the merge commit's own check runs (the merge group's) are read after the merge and before the deploy, which is pinned to that commit" || bad "queue main read: $(calls) deployto=$(cat "$FAKE_DIR/deployto" 2>/dev/null)"
# the branch of a fork is never deleted; a refused delete is only a log line
reset; mqon; printf '{"state":"OPEN","mergeable":"MERGEABLE","title":"Fix the thing","headRefName":"b","isCrossRepository":true,"mergeCommit":null}\n' > "$FAKE_DIR/view.json"; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 MERGED "$QSHA"
release --run 80
[ "$rc" = 0 ] && ! called "-X DELETE" && called "^deploy.sh $" && ok "a PR from a fork: merged by the queue, deployed, its branch not touched" || bad "fork: rc=$rc calls=$(calls) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 MERGED "$QSHA"; : > "$FAKE_DIR/delfail"
release --run 80
[ "$rc" = 0 ] && called "^deploy.sh $" && [[ "$out" == *"head branch b not deleted"* ]] && ok "a refused branch delete: one log line, the release goes on" || bad "delfail: rc=$rc $out"

echo "== GitHub's merge queue: a PR the queue removes, closes or keeps"
# removed after it was seen: believed on the second look without the entry, with GitHub's reason from the timeline
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 OPEN -
nq() { grep -c 'enqueuePullRequest' "$FAKE_DIR/calls" || true; }   # how many times the PR was put in the queue
echo '{"data":{"repository":{"pullRequest":{"timelineItems":{"nodes":[{"reason":"FAILED_CHECKS","createdAt":"2099-01-01T00:00:00Z"}]}}}}}' > "$FAKE_DIR/reason.json"
release --run 81
[ "$rc" = 1 ] && ! called "^deploy.sh $" && ! called "pr merge" && ! called "-X DELETE" && [ "$(nq)" = 1 ] \
    && [[ "$(msgs)" == *"[release] PR #81 FAILED at merge queue: removed from the merge queue: the merge group failed its required checks; nothing was merged or deployed; not queued again: GitHub does not show the removed merge group as built from the queued head 0123456"* ]] \
    && ok "removed from the queue, no merge group named: exit 1, the reason GitHub gave and why it was not queued again, nothing deployed or deleted" || bad "removed: rc=$rc calls=$(calls) msgs=$(msgs) $out"
# an entry that never showed: three looks
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN -
release --run 82
[ "$rc" = 1 ] && ! called "^deploy.sh $" && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at merge queue: the PR did not show in the merge queue after the enqueue call and is not merged; nothing was merged or deployed · log "* ]] \
    && ok "an entry that never shows: failed after three looks, queued once, nothing deployed" || bad "never showed: rc=$rc msgs=$(msgs) $out"
# a PR merged a moment after its entry was gone is merged, not removed
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 OPEN -; gq 3 MERGED "$QSHA"
release --run 83
[ "$rc" = 0 ] && called "^deploy.sh $" && ok "the entry gone for one look and then MERGED: carried on and deployed" || bad "vanish then merged: rc=$rc msgs=$(msgs) $out"
# closed while waiting
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 CLOSED -
release --run 84
[ "$rc" = 1 ] && ! called "^deploy.sh $" && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at pr state: the PR was closed while it waited for the merge queue"* ]] && ok "closed while waiting: failed at pr state, not queued again" || bad "closed: rc=$rc msgs=$(msgs) $out"
# still in the queue at the end of the wait: it may merge later; --merged deploys it
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1
SALA_RELEASE_QUEUE_WAIT=2 release --run 85
[ "$rc" = 1 ] && ! called "^deploy.sh $" && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at merge queue: still in the queue or not merged 0 min after the enqueue"* ]] && [[ "$(msgs)" == *"release.sh --merged 85 deploys it"* ]] \
    && ok "still queued at the end of the wait: failed, queued once, nothing deployed, the message names release.sh --merged" || bad "queue wait: rc=$rc msgs=$(msgs) $out"
# GitHub merged it after all: the merged mode deploys it, no queue call at all
reset; mqon; view MERGED "" "{\"oid\":\"$QSHA\"}"; cruns 1 "${PASS3[@]}"
release --run --merged 85
[ "$rc" = 0 ] && called "^deploy.sh $" && ! called "graphql" && ok "an already merged PR is deployed as before and never asks GitHub about the queue" || bad "merged after the wait: rc=$rc calls=$(calls) $out"

echo "== GitHub's merge queue: the enqueue call"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN -; : > "$FAKE_DIR/enqfail"
release --run 86
[ "$rc" = 1 ] && ! called "^deploy.sh $" && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at merge: the merge queue refused the PR: Required status check missing · log "* ]] && ok "the enqueue refused and the PR not in the queue: failed with GitHub's message, not tried again" || bad "enq refused: rc=$rc msgs=$(msgs) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 2; gq 2 MERGED "$QSHA"; : > "$FAKE_DIR/enqfail"
release --run 86
[ "$rc" = 0 ] && called "^deploy.sh $" && [[ "$out" == *"the enqueue call errored (Required status check missing) but the PR is OPEN, in the merge queue (QUEUED position 2): carrying on"* ]] \
    && ok "the enqueue errored but the PR is in the queue already (an earlier run, a 504): carried on and deployed" || bad "enq errored, queued: rc=$rc msgs=$(msgs) $out"

echo "== the way back and the switch: no queue on main, SALA_RELEASE_MERGE"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 87
[ "$rc" = 0 ] && called "gh pr merge 87 --repo o/r --merge --delete-branch --admin" && ! called "enqueuePullRequest" && called "mergeQueue(branch" && [[ "$(msgs)" != *"merge queue"* ]] \
    && ok "no merge queue on main (the ruleset is off): merged at once with --admin, as before, the queue never entered" || bad "no queue: rc=$rc calls=$(calls) msgs=$(msgs) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
SALA_RELEASE_MERGE=direct release --run 88
[ "$rc" = 0 ] && called "gh pr merge 88 --repo o/r --merge --delete-branch --admin" && ! called "graphql" && ok "SALA_RELEASE_MERGE=direct: GitHub is not asked about the queue, the PR is merged at once" || bad "direct: rc=$rc calls=$(calls) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
SALA_RELEASE_MERGE=queue release --run 89
[ "$rc" = 1 ] && ! called "pr merge" && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at merge queue: SALA_RELEASE_MERGE=queue, and main has no merge queue"* ]] && ok "SALA_RELEASE_MERGE=queue with no queue on main: failed, nothing merged" || bad "queue-only: rc=$rc msgs=$(msgs) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 MERGED "$QSHA"
SALA_RELEASE_MERGE=queue release --run 89
[ "$rc" = 0 ] && ! called "pr merge" && called "^deploy.sh $" && ok "SALA_RELEASE_MERGE=queue with a queue on main: the queue path" || bad "queue-only ok: rc=$rc $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; : > "$FAKE_DIR/gqfail"
release --run 90
[ "$rc" = 1 ] && ! called "pr merge" && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at merge: GitHub's answer about main's merge queue and the PR cannot be read"* ]] && [[ "$(msgs)" == *"SALA_RELEASE_MERGE=direct merges at once"* ]] \
    && ok "GitHub's queue answer unreadable: failed before any merge, the message names the direct switch" || bad "gq unreadable: rc=$rc msgs=$(msgs) $out"
out=$(SALA_RELEASE_MERGE=sideways bash "$CO/release.legacy.sh" --status 2>&1); rc=$?
[ "$rc" = 2 ] && [[ "$out" == *"SALA_RELEASE_MERGE is 'sideways': auto, direct or queue"* ]] && ok "a bad SALA_RELEASE_MERGE: exit 2 with the three values" || bad "bad mode: rc=$rc $out"

echo "== GitHub's merge queue: the one retry after the merge group failed its required checks"
MG1=1111111111111111111111111111111111111111; MG2=2222222222222222222222222222222222222222; BASE=3333333333333333333333333333333333333333
RUN1="https://github.com/o/r/actions/runs/501"; RUN2="https://github.com/o/r/actions/runs/502"
ev() {  # <minute> <reason> <merge group commit|-> [the PR head among its parents] → one RemovedFromMergeQueueEvent, dated in 2099
    local group=null; [ "$3" = - ] || group="{\"oid\":\"$3\",\"parents\":{\"nodes\":[{\"oid\":\"$BASE\"},{\"oid\":\"${4:-$SHA}\"}]}}"
    printf '{"reason":"%s","createdAt":"2099-01-01T00:%s:00Z","beforeCommit":%s}' "$2" "$1" "$group"
}
reasons() { local n="$1" IFS=,; shift; echo "{\"data\":{\"repository\":{\"pullRequest\":{\"timelineItems\":{\"nodes\":[$*]}}}}}" > "$FAKE_DIR/reason.$n.json"; }   # <n> <ev>… → reason.<n>.json
mgcr() {  # <commit> <run id> <name:status:conclusion>… → the check runs of a merge group's commit
    local sha="$1" run="$2" body="" r i=0; shift 2
    for r in "$@"; do IFS=: read -r a b c <<< "$r"; i=$((i + 1)); body="$body${body:+,}{\"id\":$i,\"name\":\"$a\",\"status\":\"$b\",\"conclusion\":$([ "$c" = - ] && echo null || echo "\"$c\""),\"app\":{\"id\":15368},\"details_url\":\"https://github.com/o/r/actions/runs/$run/job/$i\"}"; done
    echo "{\"total_count\":$i,\"check_runs\":[$body]}" > "$FAKE_DIR/mgcr.$sha.json"
}
view2() { printf '{"state":"%s","mergeable":"%s","isDraft":%s,"headRefOid":"%s"}\n' "$2" "$3" "$4" "$5" > "$FAKE_DIR/view2.$1.json"; }   # <n> <state> <mergeable> <draft> <head>: the n-th re-read before a retry
FAILED1=("changes:completed:success" "suites-shard (1):completed:failure" "suites:completed:failure" "web:completed:success" "gate:in_progress:-")
# an open PR on a queue, seen in the queue, then removed: <reason> of the first removal; everything the retry reads is in order unless a case changes it
dropped() {
    reset; mqon; view OPEN MERGEABLE null; view2 1 OPEN MERGEABLE false "$SHA"; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
    gq 1 OPEN - QUEUED 1; gq 2 OPEN -
    reasons 1 "$(ev 00 "${1:-failed_checks}" "$MG1")"; mgcr "$MG1" 501 "${FAILED1[@]}"
}
again() { gq 4 OPEN - QUEUED 1; gq 5 "$@"; }   # the second pass: seen in the queue, then what the 5th read says
waiter_lines() { printf '%s\n' "$out" | grep -cE 'done:|FAILED' || true; }   # the lines a builder's log waiter stops at
before_done() { printf '%s\n' "$out" | sed -n '/ done: [0-9a-f]* — /q;p' | grep -cE 'done:|FAILED' || true; }   # the same, among the lines before the release's own 'done:' line
# from here to the Codex section a fake sleep returns at once: only the number of looks and re-reads matters, and each pass and re-read still counts its wait
printf '#!/bin/bash\n:\n' > "$HOME/bin/sleep"; chmod +x "$HOME/bin/sleep"

dropped; again MERGED "$QSHA"
release --run 100
[ "$rc" = 0 ] && [ "$(nq)" = 2 ] && [ "$(grep 'enqueuePullRequest' "$FAKE_DIR/calls" | grep -c -- "-f h=$SHA")" = 2 ] && called "^deploy.sh $" && ! called "pr merge" && [ ! -e "$FAKE_DIR/bad" ] \
    && ok "dropped for failed checks, then merged: queued twice, both pinned to the same head, deployed" || bad "retry ok: rc=$rc nq=$(nq) bad=$(cat "$FAKE_DIR/bad" 2>/dev/null) $out"
[[ "$out" == *"queuing PR #100 again, the one retry of this release, because the merge group failed its required checks (run 501 $RUN1, failed jobs: suites, suites-shard (1) (1 still running when read)); the head is still 0123456"* ]] \
    && ok "the log says it queues again and why, with the failed run's id and url and the failed job names" || bad "retry log: $out"
[[ "$(msgs)" == *"[release] PR #100 merged and deployed through GitHub's merge queue — Fix the thing — main at "*"; changed: lib/common.sh · queued twice: the first merge group failed its required checks (run 501 $RUN1, failed jobs: suites, suites-shard (1) (1 still running when read)) · log "* ]] \
    && [ "$(msgs | wc -l)" = 1 ] && ok "one final report, in the usual form, saying it was queued twice and which run failed" || bad "retry report: $(msgs)"
[ "$(before_done)" = 0 ] && printf '%s\n' "$out" | grep -q ' done: .* — lib/common.sh$' && ok "no line before the final 'done:' one matches a log waiter ('done:' or 'FAILED')" || bad "retry waiter: $(before_done) $out"

dropped FAILED_CHECKS; again OPEN -
reasons 2 "$(ev 00 failed_checks "$MG1")" "$(ev 30 failed_checks "$MG2")"; mgcr "$MG2" 502 "web:completed:failure" "gate:completed:failure"
release --run 101
[ "$rc" = 1 ] && [ "$(nq)" = 2 ] && ! called "^deploy.sh $" && ! called "pr merge" && ! called "-X DELETE" && [ "$(msgs | wc -l)" = 1 ] \
    && [[ "$(msgs)" == *"[release] PR #101 FAILED at merge queue: removed from the merge queue: the merge group failed its required checks twice, the second time after the one retry (first: run 501 $RUN1, failed jobs: suites, suites-shard (1) (1 still running when read); second: run 502 $RUN2, failed jobs: gate, web); nothing was merged or deployed · log "* ]] \
    && ok "a second drop for failed checks: no third try; the final line says it failed twice, with both run ids, urls and failed jobs" || bad "twice: rc=$rc nq=$(nq) msgs=$(msgs) $out"
[ "$(waiter_lines)" = 1 ] && [[ "$(printf '%s\n' "$out" | tail -1)" == *" FAILED at merge queue: "*" twice, "* ]] && ok "twice: only the last line matches a log waiter" || bad "twice waiter: $(waiter_lines) $out"
# the second pass never takes the first pass's removal for its own
dropped; gq 4 OPEN -; reasons 2 "$(ev 00 failed_checks "$MG1")"
release --run 102
[ "$rc" = 1 ] && [ "$(nq)" = 2 ] && [[ "$(msgs)" == *"FAILED at merge queue: the PR did not show in the merge queue after the enqueue call and is not merged; nothing was merged or deployed (this release queued the PR a second time, after the first merge group failed its required checks: run 501 $RUN1"* ]] \
    && ok "the retried entry never shows and the timeline holds only the first removal: that one is not read again; the line still names the first failed run" || bad "stale reason: rc=$rc nq=$(nq) msgs=$(msgs) $out"
dropped; again OPEN -; reasons 2 "$(ev 00 failed_checks "$MG1")" "$(ev 30 merge_conflict "$MG2")"
release --run 103
[ "$rc" = 1 ] && [ "$(nq)" = 2 ] && [[ "$(msgs)" == *"FAILED at merge queue: removed from the merge queue: a merge conflict with main; nothing was merged or deployed (this release queued the PR a second time"*"$RUN1"* ]] && [[ "$(msgs)" != *" twice"* ]] \
    && ok "a second removal for another reason fails with that reason, and says there was a retry and why" || bad "second other: rc=$rc msgs=$(msgs) $out"
dropped; : > "$FAKE_DIR/enqfail.2"
release --run 104
[ "$rc" = 1 ] && [ "$(nq)" = 2 ] && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at merge: the merge queue refused the PR: Required status check missing (this release queued the PR a second time"*"$RUN1"* ]] \
    && ok "the retry's enqueue refused: fails as a refused enqueue does, naming the first failed run, no further try" || bad "retry refused: rc=$rc nq=$(nq) msgs=$(msgs) $out"
dropped; gq 4 CLOSED -
release --run 105
[ "$rc" = 1 ] && [ "$(nq)" = 2 ] && [[ "$(msgs)" == *"FAILED at pr state: the PR was closed while it waited for the merge queue (this release queued the PR a second time"* ]] && ok "closed during the second pass: failed at pr state, with the retry noted" || bad "retry closed: rc=$rc msgs=$(msgs) $out"
dropped; again MERGED "$QSHA"; export FAKE_DEPLOY_FAIL=1
release --run 106
[ "$rc" = 1 ] && [ "$(nq)" = 2 ] && [[ "$(msgs)" == *"FAILED at deploy: deploy boom (main is merged;"*"(this release queued the PR a second time"*"$RUN1"* ]] && ok "a deploy failure after a retried merge: fails at deploy, no further queueing, the retry still named" || bad "retry deploy: rc=$rc msgs=$(msgs) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 MERGED "$QSHA"; export FAKE_DEPLOY_FAIL=1
release --run 107
[ "$rc" = 1 ] && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at deploy"* ]] && [[ "$(msgs)" != *"a second time"* ]] && ok "a deploy failure after a queue merge queues nothing again" || bad "deploy no retry: rc=$rc nq=$(nq) msgs=$(msgs) $out"
# mergeability being computed after main moved is waited out
dropped; again MERGED "$QSHA"; view2 1 OPEN UNKNOWN false "$SHA"; view2 2 OPEN MERGEABLE false "$SHA"
release --run 108
[ "$rc" = 0 ] && [ "$(nq)" = 2 ] && [ "$(grep -c 'isDraft' "$FAKE_DIR/calls")" = 2 ] && ok "mergeable UNKNOWN, then MERGEABLE: asked again, then queued again" || bad "unknown: rc=$rc nq=$(nq) $out"

echo "== GitHub's merge queue: removals and states that are never retried"
for r in "merge_conflict|a merge conflict with main" "manual|removed from the queue by hand" "branch_protection_failure|branch protection failed for the merge group" "ci_timeout|ci_timeout" "failed_checks_other|failed_checks_other"; do
    dropped "${r%%|*}"; again MERGED "$QSHA"
    release --run 110
    [ "$rc" = 1 ] && [ "$(nq)" = 1 ] && ! called "^deploy.sh $" && ! called "isDraft" && [[ "$(msgs)" == *"FAILED at merge queue: removed from the merge queue: ${r#*|}; nothing was merged or deployed · log "* ]] \
        && ok "removal reason ${r%%|*}: not retried, the failure line as before" || bad "reason ${r%%|*}: rc=$rc nq=$(nq) msgs=$(msgs) $out"
done
dropped; rm "$FAKE_DIR/reason.1.json"; again MERGED "$QSHA"
release --run 111
[ "$rc" = 1 ] && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at merge queue: left the merge queue, and GitHub's timeline gives no reason; nothing was merged or deployed · log "* ]] && ok "no removal event in the timeline: not retried" || bad "no event: rc=$rc nq=$(nq) msgs=$(msgs) $out"
# no_retry <label> <why, as the line ends>: the case is set up by the caller after `dropped`
no_retry() {
    again MERGED "$QSHA"
    release --run 112
    [ "$rc" = 1 ] && [ "$(nq)" = 1 ] && ! called "^deploy.sh $" && ! called "pr merge" && [ "$(waiter_lines)" = 1 ] \
        && [[ "$(msgs)" == *"FAILED at merge queue: removed from the merge queue: the merge group failed its required checks; nothing was merged or deployed; not queued again: $2"*" · log "* ]] \
        && ok "not retried: $1" || bad "$1: rc=$rc nq=$(nq) msgs=$(msgs) $out"
}
dropped; view2 1 OPEN MERGEABLE false "$OTHER"; no_retry "the PR head moved" "the PR head is now fedcba9, not the queued 0123456"
dropped; view2 1 CLOSED UNKNOWN false "$SHA"; no_retry "the PR is closed" "the PR is CLOSED"
dropped; view2 1 MERGED UNKNOWN false "$SHA"; no_retry "the PR reads merged" "the PR is MERGED"
dropped; view2 1 OPEN MERGEABLE true "$SHA"; no_retry "the PR is a draft" "the PR is a draft"
dropped; view2 1 OPEN CONFLICTING false "$SHA"; no_retry "the PR conflicts with main" "GitHub says CONFLICTING"
dropped; echo 'not json' > "$FAKE_DIR/view2.1.json"; no_retry "the PR cannot be read again" "the PR cannot be read again"
dropped; cruns 2 "changes:completed:success" "suites:completed:failure"; no_retry "a check of the PR head fails now" "the PR's own checks are not green now (suites=fail)"
dropped; cruns 2 "changes:completed:success" "suites:in_progress:-"; no_retry "a check of the PR head is running again" "the PR's own checks are not green now (suites=pending)"
dropped; cruns 2 "changes:completed:cancelled"; no_retry "a check of the PR head is cancelled" "the PR's own checks are not green now (changes=cancel)"
dropped; echo '{"total_count":0,"check_runs":[]}' > "$FAKE_DIR/cr.2.json"; no_retry "the PR head shows no check" "the PR's own checks are not green now (none with a verdict, or they cannot be read)"
dropped; echo 0 > "$FAKE_DIR/mq.2"; no_retry "main's merge queue was switched off" "main's merge queue is off, or GitHub's answer about it cannot be read"
dropped; for n in 2 3 4; do echo err > "$FAKE_DIR/mq.$n"; done; no_retry "GitHub's answer about the queue cannot be read" "main's merge queue is off, or GitHub's answer about it cannot be read"
dropped; reasons 1 "$(ev 00 failed_checks "$MG1" "$OTHER")"; no_retry "the removed merge group was built from another head" "GitHub does not show the removed merge group as built from the queued head 0123456"
dropped; reasons 1 "$(ev 00 failed_checks -)"; no_retry "the removal names no merge group" "GitHub does not show the removed merge group as built from the queued head 0123456"
dropped; mgcr "$MG1" 501 "suites:completed:success" "gate:completed:cancelled"; no_retry "no failed job on the merge group's commit" "no failed job of a workflow run can be read on the merge group's commit"
dropped; echo 'not json' > "$FAKE_DIR/mgcr.$MG1.json"; no_retry "the merge group's check runs cannot be read" "no failed job of a workflow run can be read on the merge group's commit"
# a mergeability that stays unknown is a no, after 12 re-reads
dropped; view2 1 OPEN UNKNOWN false "$SHA"; no_retry "mergeable stays UNKNOWN" "GitHub says UNKNOWN"
[ "$(grep -c 'isDraft' "$FAKE_DIR/calls")" = 13 ] && ok "an unknown mergeability is asked 13 times in all, then given up" || bad "unknown count: $(grep -c isDraft "$FAKE_DIR/calls")"
# a job name comes from GitHub: the words a log waiter looks for are softened
dropped; echo "{\"check_runs\":[{\"id\":1,\"name\":\"x FAILED done: y\",\"status\":\"completed\",\"conclusion\":\"failure\",\"app\":{\"id\":15368},\"details_url\":\"$RUN1/job/1\"}]}" > "$FAKE_DIR/mgcr.$MG1.json"; again MERGED "$QSHA"
release --run 113
[ "$rc" = 0 ] && [ "$(before_done)" = 0 ] && [[ "$out" == *"failed jobs: x failed done y"* ]] && ok "a job named with 'FAILED' and 'done:' is softened: it never ends a log waiter's wait" || bad "soften: rc=$rc $(before_done) $out"
rm -f "$HOME/bin/sleep"

echo "== the queue marker: <state>/releases/queue/pr-<n> says a release is waiting on the PR (docs/merge-queues.md)"
QM="$XDG_STATE_HOME/salamander/releases/queue"; export QM TESTPID=$$
mval() { sed -n "s/^$2=//p" "$1" 2>/dev/null | head -1; }   # <file> <key>
# hook <kind> <n> <name> <pr>: at that ask, the release copies the marker to snap.<name> and its process's command line to cmd.<name>
hook() { printf '#!/bin/bash\ncp "$QM/pr-%s" "$FAKE_DIR/snap.%s" 2>/dev/null; p=$(sed -n "s/^pid=//p" "$FAKE_DIR/snap.%s" 2>/dev/null); tr "\\0" " " < /proc/$p/cmdline > "$FAKE_DIR/cmd.%s" 2>/dev/null; exit 0\n' "$4" "$3" "$3" "$3" > "$FAKE_DIR/on-$1-$2"; chmod +x "$FAKE_DIR/on-$1-$2"; }
leftover() { ls -A "$QM" 2>/dev/null | wc -l; }
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "changes:completed:success" "suites:in_progress:-"; cruns 2 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 MERGED "$QSHA"
hook cr 1 wait 90; hook enq 1 preenq 90; hook gq 1 queued 90
release --run 90
S="$FAKE_DIR/snap.wait"
[ "$rc" = 0 ] && [ "$(mval "$S" pr)" = 90 ] && [ "$(mval "$S" head)" = "$SHA" ] && [ "$(mval "$S" state)" = checks ] && [[ "$(mval "$S" since)" =~ ^[0-9]+$ ]] && [[ "$(mval "$S" updated)" =~ ^[0-9]+$ ]] && [ "$(mval "$S" since)" -le "$(mval "$S" updated)" ] \
    && ok "while the checks are pending: pr-90 holds pr, head, state=checks, since and updated" || bad "marker checks: rc=$rc $(cat "$S" 2>/dev/null) $out"
[[ "$(cat "$FAKE_DIR/cmd.wait" 2>/dev/null)" == *"release.legacy.sh --run 90"* ]] && ok "its pid= is the release.sh process" || bad "pid: $(cat "$FAKE_DIR/snap.wait" 2>/dev/null) cmd=$(cat "$FAKE_DIR/cmd.wait" 2>/dev/null)"
[ "$(mval "$FAKE_DIR/snap.preenq" state)" = checks ] && [ "$(mval "$FAKE_DIR/snap.queued" state)" = queued ] && [ "$(mval "$FAKE_DIR/snap.queued" head)" = "$SHA" ] && [ "$(mval "$FAKE_DIR/snap.queued" pid)" = "$(mval "$S" pid)" ] && [ "$(mval "$FAKE_DIR/snap.queued" since)" = "$(mval "$S" since)" ] \
    && ok "state=checks until GitHub accepts the enqueue, state=queued after it (same pid and since)" || bad "marker queued: pre=$(cat "$FAKE_DIR/snap.preenq" 2>/dev/null) q=$(cat "$FAKE_DIR/snap.queued" 2>/dev/null)"
[ "$(leftover)" = 0 ] && ok "after a pass the queue folder holds nothing (no marker, no temp file)" || bad "left after pass: $(ls -A "$QM")"
# a failure removes it: a failed check, a refused enqueue, a deploy failure
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "changes:completed:success" "suites:completed:failure"; hook cr 1 wait 91
release --run 91
[ "$rc" = 1 ] && [ "$(mval "$FAKE_DIR/snap.wait" state)" = checks ] && [ "$(leftover)" = 0 ] && ok "a failed check: marker gone" || bad "fail checks: rc=$rc left=$(ls -A "$QM") $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN -; : > "$FAKE_DIR/enqfail"; hook enq 1 preenq 92
release --run 92
[ "$rc" = 1 ] && [ "$(mval "$FAKE_DIR/snap.preenq" state)" = checks ] && [ "$(leftover)" = 0 ] && ok "a refused enqueue: still state=checks when refused, marker gone" || bad "fail enq: rc=$rc left=$(ls -A "$QM") $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_FAIL=1
release --run 93
[ "$rc" = 1 ] && [ "$(leftover)" = 0 ] && ok "a deploy failure: marker gone" || bad "fail deploy: rc=$rc left=$(ls -A "$QM") $out"
unset FAKE_DEPLOY_FAIL
# SIGTERM while waiting: the hook holds the release in its first check read until the test has sent the signal
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "suites:in_progress:-"
printf '#!/bin/bash\ncp "$QM/pr-94" "$FAKE_DIR/snap.wait"; : > "$FAKE_DIR/ready"; command -p sleep 3; exit 0\n' > "$FAKE_DIR/on-cr-1"; chmod +x "$FAKE_DIR/on-cr-1"
bash "$CO/release.legacy.sh" --run 94 >/dev/null 2>&1 & RPID=$!
for _ in $(seq 1 100); do [ -e "$FAKE_DIR/ready" ] && break; command -p sleep 0.1; done
[ "$(mval "$FAKE_DIR/snap.wait" pid)" = "$RPID" ] && ok "the marker's pid= is the process the test started" || bad "sigterm pid: $(cat "$FAKE_DIR/snap.wait" 2>/dev/null) vs $RPID"
kill -TERM "$RPID"; wait "$RPID"; rc=$?
[ "$rc" != 0 ] && [ "$(leftover)" = 0 ] && ! called "^deploy.sh $" && ok "SIGTERM: the release ends and the marker is gone" || bad "sigterm: rc=$rc left=$(ls -A "$QM")"
# a marker that is not this release's is left alone, at the end and at every update
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "suites:in_progress:-"; cruns 2 "${PASS3[@]}"
printf '#!/bin/bash\nprintf "pr=95\\nhead=other\\nstate=checks\\npid=%%s\\nsince=1\\nupdated=1\\n" "$TESTPID" > "$QM/pr-95"\nexit 0\n' > "$FAKE_DIR/on-cr-1"; chmod +x "$FAKE_DIR/on-cr-1"
release --run 95
[ "$rc" = 0 ] && [ "$(mval "$QM/pr-95" pid)" = "$$" ] && [ "$(mval "$QM/pr-95" head)" = other ] && ok "a marker another live process took over: not rewritten, not removed" || bad "foreign: rc=$rc $(cat "$QM/pr-95" 2>/dev/null)"
rm -f "$QM/pr-95"
# a marker whose pid is dead (a release that was killed hard) is replaced by the new release
reset; mkdir -p "$QM"; printf 'pr=96\nhead=old\nstate=queued\npid=2147483000\nsince=1\nupdated=1\n' > "$QM/pr-96"
view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; hook cr 1 wait 96
release --run 96
[ "$rc" = 0 ] && [ "$(mval "$FAKE_DIR/snap.wait" head)" = "$SHA" ] && [ "$(mval "$FAKE_DIR/snap.wait" state)" = checks ] && [ "$(leftover)" = 0 ] && ok "a stale marker (dead pid) is overwritten, then removed at the end" || bad "stale: rc=$rc $(cat "$FAKE_DIR/snap.wait" 2>/dev/null)"
# the head moves while the checks wait: head= follows, since is kept
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; prhead 2 "$MSHA"; cruns 1 "suites:in_progress:-"; cruns 2 "${PASS3[@]}"; hook cr 1 first 97; hook cr 2 second 97
release --run 97
[ "$rc" = 0 ] && [ "$(mval "$FAKE_DIR/snap.first" head)" = "$SHA" ] && [ "$(mval "$FAKE_DIR/snap.second" head)" = "$MSHA" ] && [ "$(mval "$FAKE_DIR/snap.second" state)" = checks ] && [ "$(mval "$FAKE_DIR/snap.second" since)" = "$(mval "$FAKE_DIR/snap.first" since)" ] \
    && [ "$(mval "$FAKE_DIR/snap.second" updated)" -ge "$(mval "$FAKE_DIR/snap.first" updated)" ] && ok "a new head: head= rewritten, since kept" || bad "new head: rc=$rc first=$(cat "$FAKE_DIR/snap.first" 2>/dev/null) second=$(cat "$FAKE_DIR/snap.second" 2>/dev/null)"
# an already merged PR waits on main's checks, not on a queue: no marker
reset; view MERGED "" "$MERGED_C"; cruns 1 "suites:in_progress:-"; cruns 2 "${PASS3[@]}"; hook cr 1 wait 99
release --run 99
[ "$rc" = 0 ] && [ ! -e "$FAKE_DIR/snap.wait" ] && ok "an already merged PR writes no marker" || bad "merged marker: rc=$rc"
# the one retry: the second enqueue keeps state=queued
printf '#!/bin/bash\n:\n' > "$HOME/bin/sleep"; chmod +x "$HOME/bin/sleep"
dropped; again MERGED "$QSHA"; view2 2 OPEN MERGEABLE false "$SHA"; hook enq 2 enq2 98; hook gq 4 q2 98
release --run 98
[ "$rc" = 0 ] && [ "$(nq)" = 2 ] && [ "$(mval "$FAKE_DIR/snap.enq2" state)" = queued ] && [ "$(mval "$FAKE_DIR/snap.q2" state)" = queued ] && [ "$(leftover)" = 0 ] && ok "the retry: the marker stays state=queued through the second enqueue, gone at the end" || bad "retry marker: rc=$rc enq2=$(cat "$FAKE_DIR/snap.enq2" 2>/dev/null) q2=$(cat "$FAKE_DIR/snap.q2" 2>/dev/null) left=$(ls -A "$QM") $out"
rm -f "$HOME/bin/sleep"

echo "== the Codex trial review: started detached for an open PR, never for a merged one, never able to change the result"
mkdir -p "$CO/bin"
cat > "$CO/bin/salamander" <<'FAKE'
#!/bin/bash
echo "salamander $*" >> "$FAKE_DIR/crcalls"
case "${FAKE_CR:-ok}" in
    fail) exit 1 ;;
    slow) for _ in $(seq 1 1200); do [ -e "$FAKE_DIR/crgo" ] && break; sleep 0.1; done; echo slow-done >> "$FAKE_DIR/crdone" ;;   # runs until the test lets it go (120 s at most)
esac
FAKE
chmod +x "$CO/bin/salamander"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 12
[ "$rc" = 0 ] && [[ "$out" == *"codex-review started for PR #12 (unit salamander-codex-review-12-"* ]] && called "systemd-run .*--unit salamander-codex-review-12-[0-9]* .*$CO/bin/salamander codex-review o/r 12\$" \
    && ok "an open PR: one transient unit starts 'salamander codex-review o/r 12' and one release-log line says so" || bad "codex open: rc=$rc calls=$(calls) $out"
[ "$(grep -n 'salamander-codex-review' "$FAKE_DIR/calls" | head -1 | cut -d: -f1)" -lt "$(grep -n 'gh pr merge' "$FAKE_DIR/calls" | head -1 | cut -d: -f1)" ] && called "^deploy.sh $" \
    && ok "it is started before the merge, and the merge and the deploy go on as before" || bad "codex order: $(calls)"
called "systemd-run .*StandardOutput=append:$HOME/state/salamander/releases/codex-review-pr-12.log" && ok "its output goes to its own log, apart from the release's" || bad "codex log: $(calls)"
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
release --run 13
[ "$rc" = 0 ] && ! called "salamander-codex-review" && [[ "$out" == *"codex-review not started: the PR is already merged"* ]] && ok "an already merged PR: no review started, the line says why" || bad "codex merged: rc=$rc calls=$(calls) $out"
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
release --run --merged 13
[ "$rc" = 0 ] && ! called "salamander-codex-review" && [[ "$out" == *"codex-review not started"* ]] && ok "--merged: no review started" || bad "codex --merged: rc=$rc calls=$(calls) $out"
# a failing systemd-run: the fallback detaches the command with setsid nohup, and the stub runs
printf '#!/bin/bash\necho "systemd-run $*" >> "$FAKE_DIR/calls"\nexit 1\n' > "$HOME/bin/systemd-run"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 12
waitfor '[ -e "$FAKE_DIR/crcalls" ]' 50 
[ "$rc" = 0 ] && [[ "$out" == *"codex-review started for PR #12 (detached, no user unit"* ]] && grep -q "^salamander codex-review o/r 12\$" "$FAKE_DIR/crcalls" && ok "no user unit: setsid nohup starts it, the stub ran with the repo and the PR" || bad "codex fallback: rc=$rc crcalls=$(cat "$FAKE_DIR/crcalls" 2>/dev/null) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_CR=fail
release --run 12
waitfor '[ -e "$FAKE_DIR/crcalls" ]' 50
[ "$rc" = 0 ] && called "gh pr merge 12" && called "^deploy.sh $" && [[ "$(msgs)" == *"merged and deployed"* ]] && ok "a review start that exits 1 never changes the release: merged, deployed, rc 0" || bad "codex fail: rc=$rc calls=$(calls) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_CR=slow
rm -f "$FAKE_DIR/crgo" "$FAKE_DIR/crdone"
release --run 12   # the review holds until crgo exists: if the release waited for it, this call would not return before the 120 s hold ran out
[ "$rc" = 0 ] && [ ! -e "$FAKE_DIR/crdone" ] && ok "a review that is still running is not waited for: the release was over before it was" || bad "codex slow: rc=$rc done=$(cat "$FAKE_DIR/crdone" 2>/dev/null)"
touch "$FAKE_DIR/crgo"
waitfor '[ -e "$FAKE_DIR/crdone" ]' 80 && ok "(and the detached run finished on its own)" || bad "codex slow: never finished"
unset FAKE_CR
printf '#!/bin/bash\necho "systemd-run $*" >> "$FAKE_DIR/calls"\n' > "$HOME/bin/systemd-run"
rm -f "$CO/bin/salamander"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 12
[ "$rc" = 0 ] && ! called "salamander-codex-review" && [[ "$out" == *"codex-review not started: no bin/salamander in $CO"* ]] && called "^deploy.sh $" && ok "no bin/salamander next to release.sh: not started, the line says why, the release goes on" || bad "codex nobin: rc=$rc calls=$(calls) $out"
rmdir "$CO/bin"

echo "== the regeneration after a release (CONTRIBUTING.md, Generated files): started detached once a release is done, best effort, never able to change the result"
mkdir -p "$CO/.github/scripts"
cat > "$CO/.github/scripts/regen-pr.sh" <<'FAKE'
#!/bin/bash
echo "regen-pr $*" >> "$FAKE_DIR/regencalls"
case "${FAKE_REGEN:-ok}" in
    fail) echo "regen: skipped: the generator failed"; exit 1 ;;
    slow) for _ in $(seq 1 1200); do [ -e "$FAKE_DIR/regengo" ] && break; sleep 0.1; done; echo slow-done >> "$FAKE_DIR/regendone" ;;   # runs until the test lets it go (120 s at most)
esac
echo "regen: nothing to regenerate"
FAKE
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 12
[ "$rc" = 0 ] && [[ "$out" == *"regen: started (unit salamander-regen-12-"* ]] && called "systemd-run .*--unit salamander-regen-12-[0-9]* .*bash $CO/.github/scripts/regen-pr.sh origin\$" \
    && called "systemd-run .*StandardOutput=append:$HOME/state/salamander/releases/pr-12.log" && ok "a done release: one transient unit runs regen-pr.sh with the remote, its output appended to the release's own log" || bad "regen open: rc=$rc calls=$(calls) $out"
[ "$(grep -n '^deploy.sh $' "$FAKE_DIR/calls" | head -1 | cut -d: -f1)" -lt "$(grep -n 'salamander-regen' "$FAKE_DIR/calls" | head -1 | cut -d: -f1)" ] && ok "it is started after the deploy, not before" || bad "regen order: $(calls)"
reset; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
release --run 13
[ "$rc" = 0 ] && called "salamander-regen-13-" && ok "an already merged PR that was deployed starts it too" || bad "regen merged: rc=$rc calls=$(calls) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_FAIL=1
release --run 12
[ "$rc" = 1 ] && ! called "salamander-regen" && ok "a deploy that failed starts nothing" || bad "regen deploy-fail: rc=$rc calls=$(calls) $out"
unset FAKE_DEPLOY_FAIL
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_REFUSE=1
release --run 12
[ "$rc" = 1 ] && ! called "salamander-regen" && ok "a deploy that was refused starts nothing" || bad "regen deploy-refuse: rc=$rc calls=$(calls) $out"
unset FAKE_DEPLOY_REFUSE
# no user unit: setsid nohup runs the script; one that exits 1 changes nothing about the release, and one that runs 8 s is not waited for
printf '#!/bin/bash\necho "systemd-run $*" >> "$FAKE_DIR/calls"\nexit 1\n' > "$HOME/bin/systemd-run"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_REGEN=fail
release --run 12
waitfor '[ -e "$FAKE_DIR/regencalls" ]' 50
[ "$rc" = 0 ] && [[ "$out" == *"regen: started (detached, no user unit)"* ]] && called "gh pr merge 12" && called "^deploy.sh $" && [[ "$(msgs)" == *"[release] PR #12 merged and deployed — Fix the thing"* ]] && grep -q "^regen-pr origin\$" "$FAKE_DIR/regencalls" \
    && ok "a script that exits 1 never changes the release: merged, deployed, rc 0, the same message" || bad "regen fail: rc=$rc calls=$(calls) msgs=$(msgs) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_REGEN=slow
rm -f "$FAKE_DIR/regengo" "$FAKE_DIR/regendone"
release --run 12   # the script holds until regengo exists
[ "$rc" = 0 ] && [ ! -e "$FAKE_DIR/regendone" ] && ok "a script that is still running is not waited for: the release was over before it was" || bad "regen slow: rc=$rc done=$(cat "$FAKE_DIR/regendone" 2>/dev/null)"
touch "$FAKE_DIR/regengo"
waitfor '[ -e "$FAKE_DIR/regendone" ]' 100 && ok "(and the detached run finished on its own)" || bad "regen slow: never finished"
unset FAKE_REGEN
printf '#!/bin/bash\necho "systemd-run $*" >> "$FAKE_DIR/calls"\n' > "$HOME/bin/systemd-run"
rm -f "$CO/.github/scripts/regen-pr.sh"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
release --run 12
[ "$rc" = 0 ] && ! called "salamander-regen" && [[ "$out" == *"regen: skipped: no .github/scripts/regen-pr.sh in $CO"* ]] && called "^deploy.sh $" && ok "no regen-pr.sh in the checkout: one line saying so, the release as before" || bad "regen none: rc=$rc calls=$(calls) $out"
rm -rf "$CO/.github"

echo "== the merge never waits on the deploy side: the deploy is pinned to the merge commit and runs only when that commit's run on main passed"
PINSHA=1111111111111111111111111111111111111111; LATER=2222222222222222222222222222222222222222
PF="$HOME/state/salamander/releases/deploy.paused"
mgcr() { echo "{\"total_count\":$#,\"check_runs\":[$(for r in "${@:2}"; do IFS=: read -r a b c <<< "$r"; printf '{"name":"%s","status":"%s","conclusion":%s},' "$a" "$b" "$([ "$c" = - ] && echo null || echo "\"$c\"")"; done | sed 's/,$//')]}" > "$FAKE_DIR/mgcr.$1.json"; }   # <sha> <name:status:conclusion>… → the checks of that one commit on main
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$PINSHA" > "$FAKE_DIR/mergeoid"; mgcr "$PINSHA" "changes:completed:success" "suites:completed:success"
release --run 100
[ "$rc" = 0 ] && [ "$(cat "$FAKE_DIR/deployto")" = "$PINSHA" ] && [ "$(wc -l < "$FAKE_DIR/deployto")" = 1 ] && [ "$(released_of)" = "--pr https://github.com/o/r/pull/100 --sha $PINSHA" ] \
    && ok "the deploy is pinned: deploy.sh got DEPLOY_TO=<the PR's merge commit>, once (a later tip of main is not what it is told to deploy)" || bad "pinned: rc=$rc deployto=$(cat "$FAKE_DIR/deployto" 2>/dev/null) $out"
[ "$(lineno 'pr merge 100')" -lt "$(lineno "commits/$PINSHA/check-runs")" ] && [ "$(lineno "commits/$PINSHA/check-runs")" -lt "$(lineno '^deploy.sh $')" ] \
    && ok "order: merge, then the merge commit's own check runs on main, then the deploy" || bad "order: $(calls)"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$PINSHA" > "$FAKE_DIR/mergeoid"; mgcr "$PINSHA" "changes:completed:success" "suites:completed:failure"
release --run 101
[ "$rc" = 1 ] && called "pr merge 101" && ! called "^deploy.sh $" && [ ! -e "$PF" ] && [[ "$(msgs)" == *"[release] PR #101 FAILED at checks: a check failed on main (1111111), so nothing was deployed: changes=pass, suites=fail"* ]] \
    && ok "the merge commit's run failed on main: merged, no deploy, exit 1, and no pause (a red main is the revert's business, not the deploy lane's)" || bad "red main: rc=$rc calls=$(calls) msgs=$(msgs) $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; echo "$PINSHA" > "$FAKE_DIR/mergeoid"; mgcr "$PINSHA" "changes:completed:success" "suites:in_progress:-"
release --run 102
[ "$rc" = 1 ] && called "pr merge 102" && ! called "^deploy.sh $" && [[ "$(msgs)" == *"FAILED at checks: still pending after 0 min on main (1111111), so nothing was deployed"* ]] \
    && ok "the merge commit's run still going when the wait ends: no deploy (it waits like the PR's own checks do)" || bad "pending main: rc=$rc msgs=$(msgs) $out"

echo "== a failed deploy pauses deploys, the next release still merges and says so, and the pause is lifted two ways"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_FAIL=1
release --run 110
[ "$rc" = 1 ] && [[ "$(msgs)" == *"[release] PR #110 FAILED at deploy: deploy boom"* ]] && [ -f "$PF" ] && [ "$(sed -n 2p "$PF")" = pr=110 ] && [ "$(sed -n 3p "$PF")" = "reason=deploy boom" ] \
    && [[ "$(sed -n 1p "$PF")" =~ ^when=20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9:]+Z$ ]] && [ "$(wc -l < "$PF")" = 3 ] \
    && ok "a deploy that failed: exit 1, <state>/releases/deploy.paused holds when=, pr=110, reason=deploy boom (one per line)" || bad "pause written: rc=$rc msgs=$(msgs) pf=$(cat "$PF" 2>/dev/null) $out"
unset FAKE_DEPLOY_FAIL; rm -f "$FAKE_DIR/deployto"; : > "$FAKE_DIR/calls"; rm -f "$FAKE_DIR/messages" "$FAKE_DIR/released"
view OPEN MERGEABLE null; release --run 111
[ "$rc" = 0 ] && called "pr merge 111" && ! called "^deploy.sh $" && [ ! -e "$FAKE_DIR/deployto" ] && [ ! -e "$FAKE_DIR/released" ] && [ -f "$PF" ] \
    && [[ "$out" == *"merged, not deployed: deploys paused (since 20"*"after PR #110 failed to deploy: deploy boom)"* ]] && [[ "$(msgs)" == *"[release] PR #111 merged, not deployed: deploys paused"* ]] \
    && ok "the next release, while paused: merged, the real deploy never ran, 'merged, not deployed: deploys paused', exit 0, the pause stays" || bad "next release: rc=$rc calls=$(calls) msgs=$(msgs) $out"
release --run 111; [ "$rc" = 0 ] && ! called "^deploy.sh $" && ok "and again: still merged and not deployed" || bad "again: rc=$rc $out"
# an already merged PR is the by-hand way past the pause: it deploys (its checks on main passed) and the successful deploy lifts the pause
mkpause() { mkdir -p "$(dirname "$PF")"; printf 'when=2026-12-04T00:00:00Z\npr=110\nreason=deploy boom\n' > "$PF"; }
reset; mkpause; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"
release --run --merged 112
[ "$rc" = 0 ] && called "^deploy.sh $" && [ "$(cat "$FAKE_DIR/deployto")" = "$SHA" ] && [ ! -e "$PF" ] && [[ "$out" == *"this deploy succeeded: the deploy pause is lifted"* ]] && [[ "$(msgs)" == *"[release] PR #112 merged and deployed"* ]] \
    && ok "release.sh --merged <pr> through the pause: deployed (pinned to its commit), the pause lifted by the deploy that succeeded" || bad "merged through: rc=$rc pf=$(ls "$PF" 2>&1) msgs=$(msgs) $out"
# a failed deploy of that kind keeps the pause (and refreshes it)
reset; mkpause; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_FAIL=1
release --run --merged 113
[ "$rc" = 1 ] && [ "$(sed -n 2p "$PF")" = pr=113 ] && ok "a failed deploy through the pause: the pause stays, now naming that PR" || bad "merged fail: rc=$rc pf=$(cat "$PF" 2>&1)"
unset FAKE_DEPLOY_FAIL
release deploy --resume
[ "$rc" = 0 ] && [ ! -e "$PF" ] && [[ "$out" == *"deploys resumed: removed "*"deploy.paused (when="*"pr=113"*"reason=deploy boom)"* ]] && ok "release.sh deploy --resume: the file is removed, what it held is printed" || bad "resume: rc=$rc pf=$(ls "$PF" 2>&1) $out"
release deploy --resume; [ "$rc" = 0 ] && [[ "$out" == *"deploys were not paused"* ]] && ok "release.sh deploy --resume with no pause: a line, exit 0" || bad "resume none: rc=$rc $out"
# a deploy that changed nothing (the checkout was already at or past that commit) says nothing about the failure that wrote the pause: it stays
reset; mkpause; view MERGED "" "$MERGED_C"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_NOCHANGE=1
release --run --merged 115
[ "$rc" = 0 ] && called "^deploy.sh $" && [ -f "$PF" ] && [ "$(sed -n 2p "$PF")" = pr=110 ] && [[ "$out" != *"the deploy pause is lifted"* ]] \
    && ok "a deploy through the pause that changed nothing: exit 0, the earlier pause stays untouched" || bad "nochange through pause: rc=$rc pf=$(cat "$PF" 2>&1) $out"
unset FAKE_DEPLOY_NOCHANGE
release deploy; [ "$rc" = 2 ] && [[ "$out" == *"usage: release.sh deploy --resume"* ]] && ok "release.sh deploy with no flag: its usage line, exit 2" || bad "deploy usage: rc=$rc $out"
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_FAIL=1; release --run 114; unset FAKE_DEPLOY_FAIL
[ -f "$PF" ] || bad "no pause after the failed deploy of 114"
release deploy --resume; : > "$FAKE_DIR/calls"; rm -f "$FAKE_DIR/deployto" "$FAKE_DIR/messages"; release --run 115
[ "$rc" = 0 ] && called "^deploy.sh $" && [ "$(cat "$FAKE_DIR/deployto")" = "$SHA" ] && [[ "$(msgs)" == *"[release] PR #115 merged and deployed"* ]] && ok "after --resume the next release deploys again" || bad "after resume: rc=$rc $out"
# a deploy that refused before it touched the checkout (drift, a lock) pauses nothing
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; export FAKE_DEPLOY_REFUSE=1
release --run 116
[ "$rc" = 1 ] && [ ! -e "$PF" ] && [[ "$(msgs)" == *"FAILED at deploy: deploy refused: the production checkout has drifted (main is merged; the production checkout is unchanged"* ]] \
    && ok "a deploy.sh refusal (nothing was touched): exit 1, merged, no pause file" || bad "refusal: rc=$rc pf=$(ls "$PF" 2>&1) msgs=$(msgs) $out"
unset FAKE_DEPLOY_REFUSE
# a pause that appears while this release waits for main's run (another deploy failed meanwhile) is honored before the deploy
reset; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"
printf '#!/bin/bash\nmkdir -p "$(dirname "%s")"; printf "when=t\\npr=9\\nreason=late\\n" > "%s"\n' "$PF" "$PF" > "$FAKE_DIR/on-cr-2"; chmod +x "$FAKE_DIR/on-cr-2"
release --run 117
[ "$rc" = 0 ] && called "pr merge 117" && ! called "^deploy.sh $" && [[ "$out" == *"merged, not deployed: deploys paused (since t, after PR #9 failed to deploy: late)"* ]] \
    && ok "a pause written while this release waited for main's run: merged, not deployed (read again just before the deploy)" || bad "late pause: rc=$rc calls=$(calls) $out"

echo "== the start: a transient unit that runs the steps (systemd-run is a fake; nothing starts)"
reset; release 20
[ "$rc" = 0 ] && called "systemd-run .*--unit salamander-release-20 .*release\.legacy\.sh --run 20\$" && ok "release.sh <pr>: one unit running --run <pr> (it finds a merged PR itself)" || bad "start: rc=$rc calls=$(calls) $out"
reset; release --merged 21
[ "$rc" = 0 ] && called "release\.legacy\.sh --run --merged 21\$" && [[ "$out" == *"deploys the already merged PR #21"* ]] && ok "release.sh --merged <pr>: the unit runs --run --merged <pr>" || bad "start --merged: rc=$rc calls=$(calls) $out"

echo "== the sweep of dropped merge-queue runs (release.sh --sweep-queue, and after each enqueue)"
# qent <headCommit oid or null[:pr number, 1 by default]>…: the queue's entries; runs <status> <id:sha:minutes old[:pr number, 1 by default]>…: the merge_group runs GitHub lists in that status
qent() { local b="" o n; for o in "$@"; do n="${o#*:}"; [ "$n" = "$o" ] && n=1; o="${o%%:*}"; b="$b${b:+,}{\"headCommit\":$([ "$o" = null ] && echo null || echo "{\"oid\":\"$o\"}"),\"pullRequest\":{\"number\":$n}}"; done
         echo "{\"data\":{\"repository\":{\"mergeQueue\":{\"entries\":{\"nodes\":[$b]}}}}}" > "$FAKE_DIR/qent.json"; }
runs() { local st="$1" b="" r id sha m pr at; shift
         for r in "$@"; do pr=1; IFS=: read -r id sha m pr <<< "$r"; pr="${pr:-1}"; at=$(date -u -d "$m minutes ago" +%FT%TZ); b="$b${b:+,}{\"databaseId\":$id,\"headSha\":\"$sha\",\"headBranch\":\"gh-readonly-queue/main/pr-$pr-$sha\",\"createdAt\":\"$at\"}"; done
         echo "[$b]" > "$FAKE_DIR/runs.$st.json"; }
cancelled() { grep -c -- "-X POST repos/o/r/actions/runs/$1/force-cancel" "$FAKE_DIR/calls" || true; }
LIVE=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; DROP=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
reset; qent "$LIVE"; runs queued "101:$LIVE:30" "102:$DROP:30"; runs in_progress "103:$DROP:45"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 101)" = 0 ] && [ "$(cancelled 102)" = 1 ] && [ "$(cancelled 103)" = 1 ] && [[ "$out" == *"swept dropped merge-queue run 102 (bbbbbbb, 30 min old)"* ]] && [[ "$out" == *"run 103 (bbbbbbb, 45 min old)"* ]] \
    && ok "sweep: a live run is kept; dropped old runs, queued and in progress, are cancelled by force-cancel, one log line each" || bad "sweep: rc=$rc calls=$(calls) $out"
called "run list --repo o/r --event merge_group --status queued " && called "run list --repo o/r --event merge_group --status in_progress " && [ ! -e "$FAKE_DIR/bad" ] \
    && ok "sweep: only merge_group runs are listed (no run of another event is read or touched)" || bad "sweep events: calls=$(calls) bad=$(cat "$FAKE_DIR/bad" 2>/dev/null)"
reset; qent "$LIVE"; runs queued "104:$DROP:3"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 104)" = 0 ] && ok "sweep: a dropped run younger than the grace is kept" || bad "young: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE" null; runs queued "105:$DROP:60"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 105)" = 0 ] && ok "sweep: an entry with no head commit yet: nothing cancelled" || bad "null head: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "106:$DROP:60"; : > "$FAKE_DIR/qentfail"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 106)" = 0 ] && ok "sweep: the queue read fails: nothing cancelled" || bad "queue fail: rc=$rc calls=$(calls) $out"
reset; runs queued "107:$DROP:60"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 107)" = 0 ] && ok "sweep: the answer has no queue data: nothing cancelled" || bad "no data: rc=$rc calls=$(calls) $out"
reset; qent; runs queued "108:$DROP:60" "109:$DROP:2"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 108)" = 0 ] && [ "$(cancelled 109)" = 0 ] && ok "sweep: an empty queue alone cancels nothing while the run's branch still exists" || bad "empty queue: rc=$rc calls=$(calls) $out"
reset; qent; runs queued "108:$DROP:60" "109:$DROP:2" "125:$LIVE:60"; printf '%s\n' "gh-readonly-queue/main/pr-1-$DROP" "gh-readonly-queue/main/pr-1-$LIVE" > "$FAKE_DIR/gone"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 108)" = 1 ] && [ "$(cancelled 125)" = 1 ] && [ "$(cancelled 109)" = 0 ] && ok "sweep: an empty queue: an old run whose branch is confirmed gone (404) is cancelled, a young one still kept" || bad "empty queue gone: rc=$rc calls=$(calls) $out"
reset; qent; runs queued "126:$DROP:60"; : > "$FAKE_DIR/ref500"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 126)" = 0 ] && ok "sweep: an empty queue and a 500 on the branch read: nothing cancelled" || bad "empty queue 500: rc=$rc calls=$(calls) $out"
reset; runs queued "127:$DROP:60"; echo '{"data":{"repository":{"mergeQueue":{"entries":{}}}}}' > "$FAKE_DIR/qent.json"; echo "gh-readonly-queue/main/pr-1-$DROP" > "$FAKE_DIR/gone"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 127)" = 0 ] && ok "sweep: a malformed queue answer cancels nothing even when a branch is gone" || bad "malformed: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "110:$DROP:60"; : > "$FAKE_DIR/runsfail"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 110)" = 0 ] && ok "sweep: the run list fails: nothing cancelled" || bad "runs fail: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "111:$DROP:60" "112:$DROP:60"
SALA_SWEEP_GRACE=7200 release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 111)" = 0 ] && ok "sweep: SALA_SWEEP_GRACE sets the grace in seconds" || bad "grace: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "113:$DROP:60"
release --sweep-queue --dry-run
[ "$rc" = 0 ] && [ "$(cancelled 113)" = 0 ] && [[ "$out" == *"would sweep dropped merge-queue run 113"* ]] && ok "sweep --dry-run: says what it would cancel and cancels nothing" || bad "dry run: rc=$rc calls=$(calls) $out"
release --sweep-queue --nope; [ "$rc" = 2 ] && ok "sweep: an unknown flag is a usage error" || bad "sweep usage: rc=$rc $out"
release --help; [ "$rc" = 2 ] && [[ "$out" == *"--sweep-queue [--dry-run]"* ]] && ok "--help lists --sweep-queue" || bad "help sweep: $out"
# the branch-gone signal: a run of a live sha whose branch answers a clean 404 is dropped; a 500 on the ref read keeps it
reset; qent "$LIVE"; runs queued "120:$LIVE:60"; echo "gh-readonly-queue/main/pr-1-$LIVE" > "$FAKE_DIR/gone"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 120)" = 1 ] && called "gh api repos/o/r/git/ref/heads/gh-readonly-queue/main/pr-1-$LIVE" && ok "sweep: a live sha whose branch is gone (404) is cancelled" || bad "branch gone: rc=$rc calls=$(calls) $out"
: > "$FAKE_DIR/ref500"; : > "$FAKE_DIR/calls"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 120)" = 0 ] && ok "sweep: a 500 on the branch read cancels nothing" || bad "branch 500: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "121:$LIVE:60" "122:$LIVE:1"; echo "gh-readonly-queue/main/pr-1-$LIVE" > "$FAKE_DIR/gone"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 121)" = 1 ] && [ "$(cancelled 122)" = 0 ] && ok "sweep: the grace holds for the branch signal too" || bad "branch grace: rc=$rc calls=$(calls) $out"
# an entry with no head commit counts as live: its pull request's runs are kept, the other dropped runs are still swept
reset; qent "$LIVE" null:2; runs queued "130:$DROP:60:2" "131:$DROP:60:3" "132:$DROP:60:1"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 130)" = 0 ] && [ "$(cancelled 131)" = 1 ] && [ "$(cancelled 132)" = 1 ] && ok "sweep: an entry with no head commit is live: its run is kept and the sweep goes on for the dropped ones" || bad "null live: rc=$rc calls=$(calls) $out"
reset; qent null:2; runs queued "133:$DROP:60:2" "134:$DROP:60:3"; echo "gh-readonly-queue/main/pr-2-$DROP" > "$FAKE_DIR/gone"
release --sweep-queue
[ "$rc" = 0 ] && [ "$(cancelled 133)" = 0 ] && [ "$(cancelled 134)" = 1 ] && ok "sweep: only an entry with no head commit: its run is kept, a run of another pull request is still swept" || bad "null only: rc=$rc calls=$(calls) $out"
reset; qent "$LIVE" null; runs queued "123:$LIVE:60"; echo "gh-readonly-queue/main/pr-1-$LIVE" > "$FAKE_DIR/gone"
release --sweep-queue
[ "$(cancelled 123)" = 0 ] && ok "sweep: a null head commit cancels nothing even when a branch is gone" || bad "branch+null: $(calls)"
reset; qent "$LIVE"; runs queued "124:$LIVE:60"
release --sweep-queue
[ "$(cancelled 124)" = 0 ] && ok "sweep: a live run with its branch is never cancelled" || bad "live: $(calls)"
# timeouts: every gh call of the sweep is cut after SALA_SWEEP_GH_TIMEOUT s and the sweep after SALA_SWEEP_TIMEOUT s; a timeout stops it quietly (one line), never cancels on a partial read
reset; qent "$LIVE"; runs queued "140:$DROP:60"; : > "$FAKE_DIR/hangq"
t0=$SECONDS; SALA_SWEEP_GH_TIMEOUT=1 release --sweep-queue; el=$((SECONDS - t0))
[ "$rc" = 0 ] && [ "$el" -lt 15 ] && [ "$(cancelled 140)" = 0 ] && ! called "run list" && [[ "$out" == *"timed out"* ]] && ok "sweep: a queue read that hangs is cut by the timeout: one line, nothing cancelled, rc 0" || bad "hang read: rc=$rc el=$el calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "141:$DROP:60" "142:$DROP:60"; : > "$FAKE_DIR/hangcancel"
t0=$SECONDS; SALA_SWEEP_GH_TIMEOUT=1 release --sweep-queue; el=$((SECONDS - t0))
[ "$rc" = 0 ] && [ "$el" -lt 15 ] && [ "$(cancelled 141)" = 1 ] && [ "$(cancelled 142)" = 0 ] && [[ "$out" == *"timed out"* ]] && ok "sweep: a cancel that hangs is cut by the timeout and the sweep stops (the next run is not tried)" || bad "hang cancel: rc=$rc el=$el calls=$(calls) $out"
reset; qent "$LIVE"; runs queued "143:$DROP:60"
SALA_SWEEP_TIMEOUT=0 release --sweep-queue
[ "$rc" = 0 ] && ! called "^gh " && [[ "$out" == *"timed out"* ]] && ok "sweep: a spent deadline stops it before any gh call" || bad "deadline: rc=$rc calls=$(calls) $out"
# the cadence: the fake sleep returns at once, so 600 s of queue wait at a 60 s poll is 10 looks: one sweep after the enqueue, then at 180, 360 and 540 s
printf '#!/bin/bash\nexit 0\n' > "$HOME/bin/sleep"; chmod +x "$HOME/bin/sleep"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; qent "$LIVE"
SALA_RELEASE_POLL=60 SALA_RELEASE_QUEUE_WAIT=600 release --run 83
[ "$(grep -c 'entries(first:50)' "$FAKE_DIR/calls")" = 4 ] && ok "a queue wait sweeps right after the enqueue, then every 3 minutes (4 sweeps in 10 min)" || bad "cadence: $(grep -c 'entries(first:50)' "$FAKE_DIR/calls") $out"
rm -f "$HOME/bin/sleep"

# inside a release: once right after the enqueue; a failing cancel or an unreadable queue never fails the release
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 MERGED "$QSHA"; qent "$LIVE"; runs queued "114:$DROP:60"
release --run 82
[ "$rc" = 0 ] && [ "$(cancelled 114)" = 1 ] && called "^deploy.sh $" && [ ! -e "$FAKE_DIR/bad" ] && ok "a release sweeps once after its enqueue and goes on to the deploy" || bad "release sweep: rc=$rc calls=$(calls) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 MERGED "$QSHA"; qent "$LIVE"; runs queued "114:$DROP:60"; : > "$FAKE_DIR/cancelfail"
release --run 82
[ "$rc" = 0 ] && called "force-cancel" && called "^deploy.sh $" && [[ "$out" == *"cancelling merge-queue run 114 failed"* ]] && ok "a cancel that fails is logged and ignored: the release still deploys" || bad "cancel fail: rc=$rc calls=$(calls) $out"
reset; mqon; view OPEN MERGEABLE null; prhead 1 "$SHA"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 MERGED "$QSHA"; qent "$LIVE"; runs queued "144:$DROP:60"; : > "$FAKE_DIR/hangq"
SALA_SWEEP_GH_TIMEOUT=1 release --run 82
[ "$rc" = 0 ] && called "^deploy.sh $" && ok "a hanging sweep never hangs the release: it deploys" || bad "release hang: rc=$rc calls=$(calls) $out"

echo "== a merge conflict: mended when every conflicted path is a generated file, refused (nothing pushed) otherwise"
# A local bare repository stands for origin (the checkout copy gets a second remote, SALA_RELEASE_REMOTE, that points at it: no network). Branch b and
# refs/pull/<n>/head are the PR; main moved on. A stub .github/scripts/regen-generated.sh in the PR's tree writes docs/subcommands.md and
# tests/help-snapshots/count.txt from docs/subcommands/*.md, so both sides of the conflict are generated files; web/src/app.py is the hand-written one.
BARE="$HOME/bare.git"; export FAKE_BARE="$BARE" SALA_RELEASE_MEND=on SALA_RELEASE_REMOTE=mendorigin TMPDIR="$HOME/tmp"; mkdir -p "$TMPDIR"
git -C "$CO" remote add mendorigin "$BARE"
gsd() { git -C "$HOME/seed" "$@"; }
sw() { mkdir -p "$(dirname "$HOME/seed/$1")"; printf '%s' "$2" > "$HOME/seed/$1"; }   # <path> <content> in the seed clone
mkmend() {  # <gen|mixed> <pr>: main and branch b conflict on the generated files (gen) and on web/src/app.py as well (mixed); sets OLDB (b) and OLDMAIN (main)
    local kind="$1" n="$2"
    rm -rf "$BARE" "$HOME/seed" "$HOME/pushes" "$HOME/reject"
    git init -q --bare -b main "$BARE"
    printf '#!/bin/bash\necho "$*" >> "%s/pushes"\n' "$HOME" > "$BARE/hooks/post-update"      # one line per accepted push
    printf '#!/bin/bash\n[ ! -e "%s/reject" ]\n' "$HOME" > "$BARE/hooks/pre-receive"           # a push is refused while $HOME/reject exists
    chmod +x "$BARE/hooks/post-update" "$BARE/hooks/pre-receive"
    git init -q -b main "$HOME/seed"; export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
    sw .github/single-writer-files $'# generated files\ndocs/subcommands.md\ntests/help-snapshots/\n'
    sw .github/scripts/regen-generated.sh $'#!/usr/bin/env bash\nset -euo pipefail\ncd "$(dirname "$0")/../.."\n[ -z "${FAKE_REGEN_FAIL:-}" ] || exit 1\ncat docs/subcommands/*.md > docs/subcommands.md\nmkdir -p tests/help-snapshots\nls docs/subcommands | wc -l > tests/help-snapshots/count.txt\n[ -z "${FAKE_REGEN_TOUCH:-}" ] || echo touched > web/src/app.py\n'
    sw docs/subcommands/a.md $'a1\n'; sw web/src/app.py $'l1\nl2\nl3\n'
    bash "$HOME/seed/.github/scripts/regen-generated.sh"; gsd add -A; gsd commit -q -m base
    gsd checkout -q -b b; sw docs/subcommands/b.md $'b1\n'; [ "$kind" = mixed ] && sw web/src/app.py $'l1\npr\nl3\n'
    bash "$HOME/seed/.github/scripts/regen-generated.sh"; gsd add -A; gsd commit -q -m "the PR"
    gsd checkout -q main; sw docs/subcommands/c.md $'c1\n'; sw docs/subcommands/d.md $'d1\n'; [ "$kind" = mixed ] && sw web/src/app.py $'l1\nmain\nl3\n'
    bash "$HOME/seed/.github/scripts/regen-generated.sh"; gsd add -A; gsd commit -q -m "main moved"
    gsd push -q "$BARE" main b "b:refs/pull/$n/head"; rm -f "$HOME/pushes"
    OLDB="$(git -C "$BARE" rev-parse refs/heads/b)"; OLDMAIN="$(git -C "$BARE" rev-parse refs/heads/main)"
}
cview() { printf '{"state":"OPEN","mergeable":"%s","title":"Fix the thing","headRefName":"b","isCrossRepository":%s,"mergeCommit":null}\n' "$1" "$2" > "$FAKE_DIR/view.json"; }   # <mergeable> <fork: true|false>
bnhook() { printf '#!/bin/bash\nprintf '"'"'{"head":{"sha":"%%s"}}\\n'"'"' "$(git -C %s rev-parse refs/heads/b)" > %s/pr.%s.json\n' "$BARE" "$FAKE_DIR" "$1" > "$FAKE_DIR/on-pr-$1"; chmod +x "$FAKE_DIR/on-pr-$1"; }   # the <n>-th read of the PR shows branch b's head as it is then
pushes() { wc -l < "$HOME/pushes" 2>/dev/null || echo 0; }
mend_left() { echo "$(git -C "$CO" worktree list | wc -l) $(ls "$TMPDIR" | wc -l)"; }   # worktrees of the checkout and entries in the temp folder: "1 0" once the mend cleaned up

mkmend gen 120; reset; mqon; cview CONFLICTING false; prhead 1 "$OLDB"; bnhook 2; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 MERGED "$QSHA"
release --run 120
NEWB="$(git -C "$BARE" rev-parse refs/heads/b)"
[ "$rc" = 0 ] && [ "$NEWB" != "$OLDB" ] && git -C "$BARE" merge-base --is-ancestor "$OLDB" "$NEWB" && git -C "$BARE" merge-base --is-ancestor "$OLDMAIN" "$NEWB" \
    && [ "$(git -C "$BARE" rev-list --parents -n1 "$NEWB" | wc -w)" = 3 ] && [ "$(pushes)" = 1 ] && [ "$(git -C "$BARE" rev-parse refs/heads/main)" = "$OLDMAIN" ] \
    && ok "generated-only conflict (GitHub says CONFLICTING): one plain push of a merge of main into b, main untouched" || bad "mend gen: rc=$rc old=$OLDB new=$NEWB pushes=$(pushes) $out"
[ "$(git -C "$BARE" show "$NEWB:docs/subcommands.md" | paste -sd,)" = "a1,c1,d1" ] && [ "$(git -C "$BARE" show "$NEWB:tests/help-snapshots/count.txt")" = 3 ] \
    && git -C "$BARE" cat-file -e "$NEWB:docs/subcommands/b.md" && git -C "$BARE" cat-file -e "$NEWB:docs/subcommands/c.md" \
    && ok "the generated files in the pushed merge are main's copy (not regenerated: a PR does not commit them), both sides' part files are kept" || bad "mend gen content: $(git -C "$BARE" show "$NEWB:docs/subcommands.md")"
[[ "$out" == *"mend: PR #120 conflicted with main only in generated files (docs/subcommands.md, tests/help-snapshots/count.txt): took main's, pushed the merge ${NEWB:0:7} to b"* ]] \
    && [ "$(printf '%s\n' "$out" | grep -c 'mend: PR #120')" = 1 ] && ok "the mend writes one plain line to the release log" || bad "mend line: $out"
[ "$(grep 'enqueuePullRequest' "$FAKE_DIR/calls" | grep -c -- "-f h=$NEWB")" = 1 ] && [ "$(nq)" = 1 ] && called "^deploy.sh $" && ! called "pr merge" \
    && ok "the new head is waited for and the PR is queued pinned to it, then deployed" || bad "mend new head: nq=$(nq) calls=$(calls) $out"
[ "$(mend_left)" = "1 0" ] && ok "the temporary worktree and its folder are gone" || bad "mend leftovers: $(mend_left)"

mkmend gen 121; reset; mqon; cview MERGEABLE false; prhead 1 "$OLDB"; bnhook 2; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 OPEN -; reasons 1 "$(ev 00 merge_conflict -)"; again MERGED "$QSHA"
release --run 121
NEWB="$(git -C "$BARE" rev-parse refs/heads/b)"
[ "$rc" = 0 ] && [ "$NEWB" != "$OLDB" ] && [ "$(pushes)" = 1 ] && [ "$(nq)" = 2 ] && [ "$(grep 'enqueuePullRequest' "$FAKE_DIR/calls" | grep -c -- "-f h=$NEWB")" = 1 ] && called "^deploy.sh $" \
    && [[ "$out" == *"mend: PR #121 conflicted with main only in generated files"* ]] && [ "$(mend_left)" = "1 0" ] \
    && ok "the queue removed the PR for a merge conflict (generated files only): mended, queued again on the new head, deployed" || bad "mend queue: rc=$rc nq=$(nq) pushes=$(pushes) $out"

mkmend mixed 122; reset; mqon; cview CONFLICTING false; prhead 1 "$OLDB"; cruns 1 "${PASS3[@]}"
release --run 122
[ "$rc" = 1 ] && [ "$(git -C "$BARE" rev-parse refs/heads/b)" = "$OLDB" ] && [ "$(pushes)" = 0 ] && ! called "enqueuePullRequest" && ! called "^deploy.sh $" \
    && [[ "$(msgs)" == *"[release] PR #122 FAILED at mergeable: merge conflict in hand-written files: web/src/app.py; the PR author merges main and resolves them · log "* ]] \
    && [[ "$(msgs)" != *"docs/subcommands.md"* ]] && [ "$(mend_left)" = "1 0" ] \
    && ok "a conflict in a hand-written file too: nothing pushed, the failure names the hand-written file (not the generated ones), worktree cleaned" || bad "mixed: rc=$rc pushes=$(pushes) msgs=$(msgs) $out"
mkmend mixed 123; reset; mqon; cview MERGEABLE false; prhead 1 "$OLDB"; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 OPEN -; reasons 1 "$(ev 00 merge_conflict -)"
release --run 123
[ "$rc" = 1 ] && [ "$(pushes)" = 0 ] && [ "$(nq)" = 1 ] && [[ "$(msgs)" == *"FAILED at merge queue: merge conflict in hand-written files: web/src/app.py; the PR author merges main and resolves them"* ]] \
    && ok "removed by the queue for a conflict with a hand-written file: not mended, named, nothing pushed" || bad "mixed queue: rc=$rc pushes=$(pushes) msgs=$(msgs) $out"

mkmend gen 124; reset; mqon; cview CONFLICTING true; prhead 1 "$OLDB"; cruns 1 "${PASS3[@]}"
release --run 124
[ "$rc" = 1 ] && [ "$(pushes)" = 0 ] && [ "$(git -C "$BARE" rev-parse refs/heads/b)" = "$OLDB" ] && [[ "$out" == *"mend refused: the PR comes from a fork"* ]] \
    && [[ "$(msgs)" == *"FAILED at mergeable: GitHub says CONFLICTING (a conflict with main, or still computing)"* ]] && ! called "enqueuePullRequest" \
    && ok "a PR from a fork is not mended: one refusal line, nothing pushed, the usual failure" || bad "fork: rc=$rc pushes=$(pushes) $out"

mkmend gen 125; reset; mqon; cview CONFLICTING false; prhead 1 "$OLDB"; cruns 1 "${PASS3[@]}"
SALA_RELEASE_MEND=off release --run 125
[ "$rc" = 1 ] && [ "$(pushes)" = 0 ] && [ "$(git -C "$BARE" rev-parse refs/heads/b)" = "$OLDB" ] && [[ "$out" != *"mend"* ]] && [[ "$(msgs)" == *"FAILED at mergeable: GitHub says CONFLICTING"* ]] \
    && ok "SALA_RELEASE_MEND=off: no mend, no line about it, the usual failure" || bad "off: rc=$rc pushes=$(pushes) $out"
out=$(SALA_RELEASE_MEND=sideways bash "$CO/release.legacy.sh" --status 2>&1); rc=$?
[ "$rc" = 2 ] && [[ "$out" == *"SALA_RELEASE_MEND is 'sideways': on or off"* ]] && ok "a bad SALA_RELEASE_MEND: exit 2 with the two values" || bad "bad mend switch: rc=$rc $out"

mkmend gen 126; reset; mqon; cview CONFLICTING false; prhead 1 "$OLDB"; bnhook 2; cruns 1 "${PASS3[@]}"; gq 1 OPEN - QUEUED 1; gq 2 OPEN -; reasons 1 "$(ev 00 merge_conflict -)"
release --run 126
[ "$rc" = 1 ] && [ "$(pushes)" = 1 ] && [ "$(nq)" = 1 ] && [ "$(printf '%s\n' "$out" | grep -c 'mend: PR #126')" = 1 ] && [[ "$out" == *"mend refused: a conflict was mended 1 time(s) in this release already (SALA_RELEASE_MEND_MAX=1)"* ]] \
    && [[ "$(msgs)" == *"FAILED at merge queue: removed from the merge queue: a merge conflict with main; nothing was merged or deployed"* ]] && ! called "^deploy.sh $" \
    && ok "the mend runs once per release: a second conflict after it is refused (one push in all) and fails as before" || bad "once: rc=$rc pushes=$(pushes) nq=$(nq) $out"

mkmend gen 127; reset; mqon; cview CONFLICTING false; prhead 1 "$OLDB"; cruns 1 "${PASS3[@]}"; : > "$HOME/reject"
release --run 127
[ "$rc" = 1 ] && [ "$(pushes)" = 0 ] && [ "$(git -C "$BARE" rev-parse refs/heads/b)" = "$OLDB" ] && [[ "$out" == *"mend refused: the push to b was rejected"* ]] && [[ "$(msgs)" == *"FAILED at mergeable: GitHub says CONFLICTING"* ]] && [ "$(mend_left)" = "1 0" ] \
    && ok "a rejected push (never forced): refused with one line, the usual failure, cleaned up" || bad "rejected: rc=$rc $out"
export SALA_RELEASE_MEND=off; unset FAKE_BARE SALA_RELEASE_REMOTE TMPDIR GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL

echo "== the live guard: a fast-lane change must show on the live page, else a revert PR is opened (never merged)"
# The checkout copy gets a third remote, lgorigin, a local bare repository (SALA_RELEASE_REMOTE for these cases). Each case merges a PR into the checkout's main with a merge commit and pushes main
# there; the fake curl serves what the case puts in $FAKE_DIR/served.<name>. The PRs are already merged (release --run <pr> finds MERGED), so any `gh pr merge` call is the guard's, and must not happen.
LGB="$HOME/lg.git"; LGSM=web/src/sala_web/static/style.css; LGI=web/src/sala_web/static/i18n-en.js
git -C "$CO" remote add lgorigin "$LGB"
mkdir -p "$CO/.github/scripts" "$CO/tests"; cp "$ROOT/.github/scripts/fastlane.py" "$CO/.github/scripts/fastlane.py"   # fastlane.py reads tests/suites.map at the merge base
printf 'suite destination docs/note.md\nnone web/src/sala_web/static/*.css web/src/sala_web/static/i18n-*.js\n' > "$CO/tests/suites.map"
mkdir -p "$CO/web/src/sala_web/static" "$CO/docs"; printf 'a{color:#000}\n' > "$CO/$LGSM"; printf 'window.X = {\n  "a.b": "one"\n};\n' > "$CO/$LGI"; printf 'note\n' > "$CO/docs/note.md"; printf 'x = 1\n' > "$CO/web/src/sala_web/app.py"
git -C "$CO" add -A; git -C "$CO" commit -q -m "static files"
mkchange() {  # <css|i18n|py|docs> <pr>: merge a change of that kind into main with a merge commit "Merge pull request #<pr>", push main to lgorigin (fresh); sets LGF (the file) and LIVE (the merge commit)
    local kind="$1" n="$2" from="${3:-o/b$n}"
    case "$kind" in css) LGF=$LGSM; LGBODY="a{color:#$n}" ;; i18n) LGF=$LGI; LGBODY=$'window.X = {\n  "a.b": "one",\n  "n.'"$n"'": "two"\n};' ;; py) LGF=web/src/sala_web/app.py; LGBODY="x = $n" ;; docs) LGF=docs/note.md; LGBODY="note $n" ;; esac
    git -C "$CO" checkout -q -b "b$n" main; printf '%s\n' "$LGBODY" > "$CO/$LGF"; git -C "$CO" commit -q -am "change $n"
    git -C "$CO" checkout -q main; git -C "$CO" merge -q --no-ff -m "Merge pull request #$n from $from" "b$n"
    LIVE="$(git -C "$CO" rev-parse HEAD)"; rm -rf "$LGB"; git init -q --bare -b main "$LGB"; git -C "$CO" push -q lgorigin main
}
lgsetup() {  # <pr>: reset, and the release of the already merged PR at $LIVE finds its checks green; the live page serves the merged copy of $LGF unless a case changes that
    reset; view MERGED "" "{\"oid\":\"$LIVE\"}"; cruns 1 "${PASS3[@]}"; echo "$LIVE" > "$FAKE_DIR/mergeoid"
    printf '<html>\n' > "$FAKE_DIR/served.ROOT"; git -C "$CO" show "$LIVE:$LGF" > "$FAKE_DIR/served.${LGF##*/}"
}
lgrun() { SALA_LIVE_GUARD="${LGG:-on}" SALA_LIVE_GUARD_TRIES=2 SALA_LIVE_GUARD_SLEEP=0 SALA_RELEASE_REMOTE=lgorigin release "$@"; }
lg_left() { echo "$(git -C "$CO" worktree list | wc -l) $(ls "$HOME/state/salamander/releases" 2>/dev/null | grep -c '^live-guard-')"; }   # "1 0" once the guard cleaned up
lgb() { git -C "$LGB" "$@"; }
nlines() { printf '%s' "$1" | grep -c . || true; }

mkchange css 201; lgsetup; lgrun --run 201
[ "$rc" = 0 ] && called "^deploy.sh $" && [ "$(printf '%s\n' "$out" | grep -c 'live guard: ok')" = 1 ] && ! called "pr create" && ! called "pr merge" && [ -z "$(lgb for-each-ref refs/heads/revert)" ] \
    && [ "$(nlines "$(msgs)")" = 1 ] && grep -q -- '--unix-socket '"$HOME/sala-web.sock" "$FAKE_DIR/curlcalls" && grep -q -- '--max-time 10' "$FAKE_DIR/curlcalls" && [ "$(lg_left)" = "1 0" ] \
    && ok "a fast css change whose served bytes match: one 'live guard: ok' line, no PR, only the usual message, exit 0, nothing left behind" || bad "match: rc=$rc left=$(lg_left) calls=$(calls) $out"
[[ "$out" == *"style.css adds: #201"* ]] && ok "the log lists the hex color the change added" || bad "added: $out"

mkchange i18n 202; lgsetup; lgrun --run 202
[ "$rc" = 0 ] && [ "$(printf '%s\n' "$out" | grep -c 'live guard: ok')" = 1 ] && [[ "$out" == *"i18n-en.js adds: "*"n.202"* ]] && ! called "pr create" \
    && ok "an i18n change whose served file matches: ok, and the log lists the added key" || bad "i18n: rc=$rc $out"

mkchange css 203; lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 203; B="$(lgb rev-parse refs/heads/revert/pr-203 2>/dev/null)"
[ "$rc" = 0 ] && [ -n "$B" ] && [ "$(grep -c 'gh pr create' "$FAKE_DIR/calls")" = 1 ] && called "gh pr create --repo o/r --base main --head revert/pr-203 --title revert: PR #203 failed the live check" && ! called "pr merge" \
    && [ "$(nlines "$(msgs)")" = 2 ] && [[ "$(msgs)" == *"[release] PR #203 failed the live check after its fast-lane deploy: the page does not serve it. Revert PR https://github.com/o/r/pull/900 opened; nothing was merged or released"* ]] \
    && ! called "rollback" && [ "$(lg_left)" = "1 0" ] \
    && ok "served bytes differ: revert branch pushed, one gh pr create with the title, one message with the PR url, no merge, exit 0, worktree gone" || bad "differ: rc=$rc left=$(lg_left) calls=$(calls) msgs=$(msgs) $out"
[ "$(lgb show "$B:$LGF")" = "$(git -C "$CO" show "$LIVE^1:$LGF")" ] && [ "$(lgb rev-parse refs/heads/main)" = "$LIVE" ] && [ "$(lgb rev-list --count "$LIVE..$B")" = 1 ] \
    && ok "the pushed branch is main plus one revert of the merge commit (main itself untouched)" || bad "revert content: $(lgb log --oneline -3 "$B")"
BODY="$(cat "$FAKE_DIR/prbody")"; HW="$(git -C "$CO" show "$LIVE:$LGF" | sha256sum | cut -c1-12)"
[ "$(nlines "$BODY")" -le 40 ] && [ "$(printf '%s\n' "$BODY" | tail -n 1)" = "Release: auto" ] && [ "$(printf '%s\n' "$BODY" | grep '^## ' | paste -sd,)" = "## Why,## What changed,## Verification" ] \
    && [[ "$BODY" == *"$LGF: expected sha256 $HW, served "* ]] && [[ "$BODY" != *"Co-Authored-By"* ]] && [[ "$BODY" != *"Generated with"* ]] \
    && ok "the PR body: at most 40 lines, Why / What changed / Verification, names the file and the sha256 prefixes, ends with 'Release: auto', no attribution" || bad "body: $BODY"
[ "$(git -C "$CO" config --get user.name)" = t ] && ok "the repo's identity was not touched" || bad "identity"

lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 203
[ "$rc" = 0 ] && ! called "pr create" && [ "$(lgb for-each-ref refs/heads/revert | wc -l)" = 1 ] && [[ "$out" == *"live guard: revert/pr-203 already exists on lgorigin, no second revert PR opened"* ]] && [ "$(nlines "$(msgs)")" = 1 ] && [ "$(lg_left)" = "1 0" ] \
    && ok "the same failure again: the branch exists, nothing opened, one log line, only the usual message" || bad "twice: rc=$rc msgs=$(msgs) $out"
lgb branch -q -D revert/pr-203; lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; echo "https://github.com/o/r/pull/77" > "$FAKE_DIR/prlist"; lgrun --run 203
[ "$rc" = 0 ] && ! called "pr create" && [[ "$out" == *"an open PR from revert/pr-203 exists already (https://github.com/o/r/pull/77)"* ]] && [ -z "$(lgb for-each-ref refs/heads/revert)" ] \
    && ok "an open PR from the revert branch already exists: nothing pushed or opened" || bad "open pr: rc=$rc $out"

mkchange css 230; lgsetup; cp "$CO/.github/scripts/fastlane.py" "$HOME/fastlane.real.py"
printf 'print("fast=true")\nprint("css=x\\n" * 200000)\n' > "$CO/.github/scripts/fastlane.py"   # far more than a pipe holds
lgrun --run 230
cp "$HOME/fastlane.real.py" "$CO/.github/scripts/fastlane.py"
[ "$rc" = 0 ] && [[ "$out" == *"live guard: ok"* ]] && [ -e "$FAKE_DIR/curlcalls" ] && ok "a long answer from fastlane.py is still read as fast-lane: the page is checked" || bad "long answer: rc=$rc ${out:0:600}"

mkchange py 204; lgsetup; printf 'stale\n' > "$FAKE_DIR/served.app.py"; lgrun --run 204
[ "$rc" = 0 ] && [[ "$out" == *"live guard: not a fast-lane change, skipped"* ]] && [ ! -e "$FAKE_DIR/curlcalls" ] && ! called "pr create" && [ "$(nlines "$(msgs)")" = 1 ] && [ "$(lg_left)" = "1 0" ] \
    && ok "a .py change is not fast-lane: skipped with one line, the page never asked" || bad "py: rc=$rc $out"
mkchange docs 205; lgsetup; lgrun --run 205
[ "$rc" = 0 ] && [[ "$out" == *"touches no stylesheet or i18n file, so nothing live to check"* ]] && [ ! -e "$FAKE_DIR/curlcalls" ] && ! called "pr create" \
    && ok "a docs-only fast-lane change: nothing live to check, logged, the page never asked" || bad "docs: rc=$rc $out"

mkchange css 206; lgsetup; printf 'stale\n' > "$FAKE_DIR/served.style.css"; LGG=off lgrun --run 206
[ "$rc" = 0 ] && [[ "$out" == *"live guard: skipped (SALA_LIVE_GUARD=off)"* ]] && [ "$(printf '%s\n' "$out" | grep -c 'live guard')" = 1 ] && [ ! -e "$FAKE_DIR/curlcalls" ] && ! called "pr create" \
    && ok "SALA_LIVE_GUARD=off: one log line, nothing asked or opened, exit 0" || bad "off: rc=$rc $out"

mkchange css 207; lgsetup; : > "$FAKE_DIR/curlfail"; lgrun --run 207
[ "$rc" = 0 ] && [ "$(grep -c '^curl' "$FAKE_DIR/curlcalls")" = 6 ] && [ "$(lgb for-each-ref refs/heads/revert | wc -l)" = 1 ] && [ "$(grep -c 'gh pr create' "$FAKE_DIR/calls")" = 1 ] && [[ "$out" == *"after 2 look(s)"* ]] && [[ "$out" == *"GET / answered nothing"* ]] \
    && ok "curl failing every time: two looks and one more under the deploy lock, then it counts as a failed check and the revert PR is opened" || bad "curlfail: rc=$rc curls=$(grep -c '^curl' "$FAKE_DIR/curlcalls") $out"
mkchange css 208; lgsetup; echo 500 > "$FAKE_DIR/status.ROOT"; lgrun --run 208
[ "$rc" = 0 ] && [[ "$out" == *"GET / answered 500 (expected 200)"* ]] && [ "$(grep -c 'gh pr create' "$FAKE_DIR/calls")" = 1 ] \
    && ok "GET / answering 500 is a failed check even when the file matches" || bad "root 500: rc=$rc $out"

mkchange css 209; lgsetup; FAKE_DEPLOY_NOCHANGE=1 lgrun --run 209
[ "$rc" = 0 ] && [[ "$out" != *"live guard"* ]] && [ ! -e "$FAKE_DIR/curlcalls" ] && ok "a deploy that changed nothing: the guard does not run" || bad "nochange: rc=$rc $out"

mkchange css 210; git -C "$CO" checkout -q -b later main; printf 'a{color:#later}\n' > "$CO/$LGSM"; git -C "$CO" commit -q -am "later change to the same line"; git -C "$CO" checkout -q main; git -C "$CO" merge -q --ff-only later; git -C "$CO" push -q lgorigin main
lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 210
[ "$rc" = 0 ] && [ -z "$(lgb for-each-ref refs/heads/revert)" ] && ! called "pr create" && [[ "$out" == *"does not apply cleanly on main"* ]] && [ "$(nlines "$(msgs)")" = 2 ] && [[ "$(msgs)" == *"PR #210 failed the live check"*"does not apply cleanly"* ]] \
    && [ "$(lg_left)" = "1 0" ] && [ -z "$(git -C "$CO" status --porcelain | grep -v '^??')" ] \
    && ok "a revert that conflicts: aborted, no branch, no PR, one message, worktree gone, exit 0" || bad "conflict: rc=$rc left=$(lg_left) msgs=$(msgs) $out"

mkchange css 216 some-owner/some-branch; lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 216; B="$(lgb rev-parse refs/heads/revert/pr-216 2>/dev/null)"
RMSG="$(lgb log -1 --format=%B "$B" 2>/dev/null)"
[ "$rc" = 0 ] && [ -n "$B" ] && [ "$(lgb log -1 --format=%s "$B")" = "revert: PR #216 failed the live check" ] && [[ "$RMSG" != *some-owner* ]] && [[ "$RMSG" != *some-branch* ]] && [[ "$RMSG" != *"$LIVE"* ]] \
    && [[ "$RMSG" == *"Reverts the merge of PR #216."* ]] && [ "$(lgb rev-list --count "$LIVE..$B")" = 1 ] \
    && ok "the pushed revert commit has a neutral message: the PR number only, no owner, branch name or merge sha" || bad "revert message: rc=$rc [$RMSG] $out"

mkchange css 211; lgsetup; : > "$FAKE_DIR/createfail"; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 211
[ "$rc" = 0 ] && [[ "$out" == *"revert/pr-211 is pushed but the PR was not created"* ]] && [ "$(nlines "$(msgs)")" = 2 ] && [ "$(lg_left)" = "1 0" ] \
    && ok "gh pr create failing: logged, one message names the pushed branch, exit 0" || bad "createfail: rc=$rc $out"

# the reference is the checkout's HEAD, and a revert PR waits for the deploy lock and looks once more under it (the lock is deploy.sh's: <state>/deploy.lock, state = the log dir, $HOME/.claude here)
LK="$HOME/.claude/deploy.lock"; mkdir -p "$HOME/.claude"
lock_free() { flock -n "$LK" true; }   # true when nobody holds the lock any more
mkchange css 214; printf 'a{color:#moved214}\n' > "$CO/$LGSM"; git -C "$CO" commit -q -am "a later release moved the same stylesheet"; git -C "$CO" push -q lgorigin main
lgsetup; git -C "$CO" show "HEAD:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 214
[ "$rc" = 0 ] && [ "$(printf '%s\n' "$out" | grep -c 'live guard: ok')" = 1 ] && [ -z "$(lgb for-each-ref refs/heads/revert)" ] && ! called "pr create" && [ "$(nlines "$(msgs)")" = 1 ] && [ "$(lg_left)" = "1 0" ] \
    && ok "a later commit moved the file and the page serves the later version: ok, no PR (HEAD is the reference, not the merge commit)" || bad "moved: rc=$rc msgs=$(msgs) $out"
lgsetup; git -C "$CO" show "HEAD:$LGF" > "$FAKE_DIR/served.style.css"; git -C "$CO" show "$LIVE:$LGF" > "$FAKE_DIR/first.style.css"; echo 2 > "$FAKE_DIR/firstn.style.css"; lgrun --run 214
[ "$rc" = 0 ] && [[ "$out" == *"live guard: ok after a second look under the deploy lock"* ]] && [ "$(grep -c '^curl' "$FAKE_DIR/curlcalls")" = 6 ] && [ -z "$(lgb for-each-ref refs/heads/revert)" ] && ! called "pr create" && [ "$(nlines "$(msgs)")" = 1 ] && lock_free \
    && ok "the two looks fail, the look under the deploy lock passes: no PR, one log line, the lock is free again" || bad "second look: rc=$rc curls=$(grep -c '^curl' "$FAKE_DIR/curlcalls") $out"

mkchange css 215; lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; HOLD="$(git -C "$CO" rev-parse HEAD)"
flock -x "$LK" sleep 5 & HP=$!; sleep 0.5
SALA_LIVE_GUARD_LOCK_WAIT=1 lgrun --run 215; wait "$HP"
[ "$rc" = 0 ] && [[ "$out" == *"was not free within 1 s, so a deploy is running: no revert PR opened"* ]] && [ -z "$(lgb for-each-ref refs/heads/revert)" ] && ! called "pr create" && [ "$(nlines "$(msgs)")" = 2 ] \
    && [[ "$(msgs)" == *"PR #215 failed the live check after its fast-lane deploy, but a deploy was running"*"no revert PR was opened"* ]] && [ "$(lg_left)" = "1 0" ] && lock_free \
    && ok "the deploy lock held for the whole wait: no PR, one message, and the holder's lock is untouched until it ends" || bad "lock held: rc=$rc msgs=$(msgs) $out"
mkchange css 216; lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --run 216
[ "$rc" = 0 ] && [ "$(grep -c 'gh pr create' "$FAKE_DIR/calls")" = 1 ] && [[ "$out" == *"still failing under the deploy lock"* ]] && lock_free \
    && ok "a failure that stays under the lock opens the revert PR, and the lock is free by then and afterwards" || bad "still failing: rc=$rc $out"

mkchange css 217; git -C "$CO" rm -q "$LGSM"; git -C "$CO" commit -q -m "a later commit removes the stylesheet"; lgsetup; lgrun --run 217
[ "$rc" = 0 ] && [[ "$out" == *"style.css no longer exists at the checkout's HEAD, left out of the check"* ]] && [[ "$out" == *"none of the touched files is left at the checkout's HEAD, skipped"* ]] && [ ! -e "$FAKE_DIR/curlcalls" ] && ! called "pr create" \
    && ok "a file gone at HEAD is dropped with a log line; none left: skipped, the page never asked" || bad "gone: rc=$rc $out"

mkchange css 218; lgsetup; git -C "$CO" reset -q --hard "$LIVE^1"; lgrun --run 218
[ "$rc" = 0 ] && [[ "$out" == *"live guard: the checkout no longer contains ${LIVE:0:7}, skipped"* ]] && [ ! -e "$FAKE_DIR/curlcalls" ] && ! called "pr create" && [ "$(lg_left)" = "1 0" ] \
    && ok "the checkout was moved off the merge commit (a rollback): skipped with one line, the page never asked" || bad "not ancestor: rc=$rc $out"

# the manual rehearsal
mkchange css 212; lgsetup; git -C "$CO" show "$LIVE^1:$LGF" > "$FAKE_DIR/served.style.css"; lgrun --live-guard --dry-run "$LIVE"
[ "$rc" = 0 ] && [[ "$out" == *"dry run: would push revert/pr-212 "*"titled \"revert: PR #212 failed the live check\" (last body line: Release: auto); nothing pushed or created"* ]] && [ -z "$(lgb for-each-ref refs/heads/revert)" ] \
    && ! called "pr create" && [ -z "$(msgs)" ] && [ "$(lg_left)" = "1 0" ] && ok "--live-guard --dry-run: prints what it would push and open, pushes and creates nothing, sends nothing" || bad "dry: rc=$rc $out"
lgsetup; lgrun --live-guard --dry-run "$LIVE" 212
[ "$rc" = 0 ] && [[ "$out" == *"live guard: ok"* ]] && ! called "pr create" && ok "--live-guard on a change that is live: ok" || bad "manual ok: rc=$rc $out"
release --live-guard no-such-commit; [ "$rc" = 2 ] && [[ "$out" == *"usage: release.sh --live-guard [--dry-run] <merge commit> [<pr>]"* ]] && ok "--live-guard with an unknown commit: its usage line, exit 2" || bad "live-guard usage: rc=$rc $out"
release; [[ "$out" == *"--live-guard [--dry-run] <merge commit> [<pr>]"* ]] && [ "$(printf '%s\n' "$out" | tail -n 1)" = "#" ] && ok "the header in --help lists --live-guard and still ends at its closing line" || bad "help: $out"

echo "== usage"
release;[ "$rc" = 2 ] && [[ "$out" == *"--merged <pr>"* ]] && [[ "$out" == *"ALREADY MERGED"* ]] && ok "no argument: the header with the merged mode, exit 2" || bad "help: rc=$rc $out"
release --merged; [ "$rc" = 2 ] && [[ "$out" == *"usage: release.sh [--merged] <pr>"* ]] && ok "--merged without a pr: the usage line, exit 2" || bad "usage: rc=$rc $out"
release --run --merged; [ "$rc" = 2 ] && [[ "$out" == *"usage: release.sh --run [--merged] <pr>"* ]] && ok "--run --merged without a pr: its usage line, exit 2" || bad "run usage: rc=$rc $out"

[ "$fail" = 0 ]
