#!/usr/bin/env bash
# release.sh is a thin wrapper over stackshot's release engine (stackshot's release.sh --repo), and release.toml says how
# this repository is released. This suite runs the REAL engine, through the wrapper, with this repository's release.toml
# and its REAL deploy.sh, in a throwaway checkout with a local bare origin. gh, systemd-run, systemctl, salamander, uv
# and the engine's stackshot client are fakes; no network beyond fetching the engine, no real merge, unit or deploy.
#
# The engine: SALA_TEST_ENGINE_DIR names a stackshot checkout; unset, the commit in tests/release-engine.ref is fetched
# from GitHub (a public repository, no sign-in) into the temp folder, so CI and a test machine need nothing set up.
#
# What follows the deploy (.github/scripts/after-release.sh) is checked here as far as the engine starts it;
# tests/afterrelease.sh holds what it does.
#
# A check marked GAP pins what the engine does NOT do the way this repository's earlier release script did. When the
# engine gains it and the ref is moved forward, that check fails: rewrite it to what the engine does then.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
. "$ROOT/tests/lib.sh"
lib_r screen.sh; export LIB_SCREEN=$LIB_FILE
lib_r stackshot-path.sh; export LIB_STACKSHOT_PATH=$LIB_FILE
lib_r webunits.sh; export LIB_WEBUNITS=$LIB_FILE
ENGINE_FROM="${SALA_TEST_ENGINE_DIR:-}"
for v in $(compgen -e | grep -E '^(RELEASE_|DEPLOY_|REGEN_|STACKSHOT_|SALA_(DEPLOY|RELEASE|CODEX|LIVE_GUARD|LOG_DIR|CONFIG|STACKSHOT_DIR))'); do unset "$v"; done
T="$(mktemp -d)"
HOLDER=""
trap '[ -z "$HOLDER" ] || kill "$HOLDER" 2>/dev/null; rm -rf "$T"' EXIT
exec {TLOCK}<"$T"; flock -s "$TLOCK"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid
REAL_GIT="$(command -v git)"; REAL_FLOCK="$(command -v flock)"; export REAL_GIT REAL_FLOCK
export SALA_WEB_SOCKET="$T/no-web.sock"   # the live check must never reach a real page

# --- the engine ---------------------------------------------------------------------------------------------------------
if [ -z "$ENGINE_FROM" ]; then
    REF="$(cat "$ROOT/tests/release-engine.ref")"
    ENGINE_FROM="$T/engine-src"
    git init -q "$ENGINE_FROM" && git -C "$ENGINE_FROM" fetch -q --depth 1 https://github.com/howardpark-ai/stackshot "$REF" && git -C "$ENGINE_FROM" checkout -q FETCH_HEAD \
        || { echo "  FAIL could not fetch the release engine at $REF (set SALA_TEST_ENGINE_DIR to a stackshot checkout)"; exit 1; }
fi
ENGINE="$T/engine"; mkdir -p "$ENGINE"
cp -R "$ENGINE_FROM/release.sh" "$ENGINE_FROM/tools" "$ENGINE_FROM/stackshot" "$ENGINE/"
cp "$ENGINE_FROM"/stackshot*.toml "$ENGINE/" 2>/dev/null
cat > "$ENGINE/stackshot/fleet/client.py" <<'PY'
import os, sys
open(os.environ["FAKE_DIR"] + "/client.log", "a").write(" ".join(a.replace("\n", " ") for a in sys.argv[1:]) + "\n")
PY

# --- the fakes ----------------------------------------------------------------------------------------------------------
BIN="$T/bin"; mkdir -p "$BIN"
cat > "$BIN/gh" <<'PY'
#!/usr/bin/env python3
import json, os, subprocess, sys, time
F = os.environ["FAKE_DIR"]; a = sys.argv[1:]; s = " ".join(a).replace("\n", " ")
open(F + "/gh.log", "a").write(s + "\n")
w = json.load(open(F + "/world.json"))
merged = lambda: os.path.exists(F + "/merged")
def origin(*c):
    return subprocess.run([os.environ["REAL_GIT"], "-C", w["origin"], *c], check=True, capture_output=True, text=True).stdout.strip()
def head():   # moving_head: the PR's branch on origin, which the conflict mend pushes to
    return origin("rev-parse", "refs/heads/pr") if w.get("moving_head") else w["head"]
def merge():
    if w.get("moving_head"):   # the head as it stands, merged into main as it stands
        h = head()
        w["merge"] = origin("commit-tree", h + "^{tree}", "-p", origin("rev-parse", "refs/heads/main"), "-p", h, "-m", "Merge pull request #7 from o/pr")
        json.dump(w, open(F + "/world.json", "w"))
    origin("update-ref", "refs/heads/main", w["merge"])
    open(F + "/merged", "w").close()
def out(x):
    print(json.dumps(x)); sys.exit(0)
def pr_state(entry=None):
    out({"data": {"repository": {"pullRequest": {"state": "MERGED" if merged() else "OPEN", "mergeCommit": {"oid": w["merge"]} if merged() else None, "mergeQueueEntry": entry}}}})
if a[:2] == ["pr", "view"]:
    mergeable = "CONFLICTING" if w.get("moving_head") and head() == w["head"] else "MERGEABLE"
    out({"state": "MERGED" if merged() else "OPEN", "mergeable": mergeable, "title": "a change", "headRefName": "pr", "isCrossRepository": False, "headRefOid": head(), "isDraft": False,
         "mergeCommit": {"oid": w["merge"]} if merged() else None})
if a[:2] == ["pr", "checks"]:
    out(w.get("checks", [{"name": "gate", "bucket": "pass"}]))
if a[:2] == ["pr", "merge"]:
    merge(); sys.exit(0)
if a[:2] == ["pr", "list"]:
    out([])
if a[:2] == ["api", "graphql"]:
    if "enqueuePullRequest" in s:
        open(F + "/enqueued", "a").write("x")
        if w.get("removal") and len(open(F + "/enqueued").read()) <= w.get("removals", 99):   # the queue drops it: seen in it once more first
            if os.path.exists(F + "/seen-in-queue"): os.remove(F + "/seen-in-queue")
        else: merge()
        out({"data": {"enqueuePullRequest": {"mergeQueueEntry": {"state": "QUEUED", "position": 1}}}})
    if "timelineItems" in s:
        group = {"oid": "a" * 40, "parents": {"nodes": [{"oid": w["head"]}]}}   # the merge group GitHub built from the head
        out({"data": {"repository": {"pullRequest": {"timelineItems": {"nodes": [{"reason": w["removal"], "createdAt": "2099-01-01T00:00:00Z", "beforeCommit": group}]}}}}})
    if 'mergeQueue(branch:"main"){id}' in s:
        out({"data": {"repository": {"mergeQueue": {"id": "Q"} if w.get("queue", True) else None, "pullRequest": {"id": "PR_1"}}}})
    if w.get("removal") and not os.path.exists(F + "/seen-in-queue"):   # in the queue at the first read, gone after it
        open(F + "/seen-in-queue", "w").close()
        pr_state({"state": "QUEUED", "position": 1, "enqueuedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    pr_state()
if a[:2] == ["run", "list"]:
    if "--branch main" in s and merged() and not w.get("no_main_run"):
        out([{"databaseId": 1, "headSha": w["merge"], "status": "completed", "conclusion": w.get("main", "success"), "attempt": 1}])
    out([])
if a[:2] == ["run", "view"]:
    c = w.get("main", "success")
    out({"status": "completed", "conclusion": c, "jobs": [{"databaseId": 11, "name": "changes", "steps": [{"name": n, "conclusion": c} for n in w.get("steps", ["paths"])]}]})
if a and a[0] == "api":
    if "annotations" in s: out([])
    if "/commits/" + "a" * 40 + "/check-runs" in s:
        out({"check_runs": [{"name": "suites-shard (1)", "status": "completed", "conclusion": "failure", "details_url": "https://github.com/o/r/actions/runs/555/job/1"}]})
    if "check-runs" in s:
        mended = w.get("moving_head") and "/commits/" + head() + "/" in s
        out({"check_runs": [{"name": "gate", "status": "completed", "conclusion": "success"}] if mended else []})
    if "actions/runs?head_sha=" in s: out({"total_count": 0})
    if "matching-refs" in s: out([[]])
    if "git/ref" in s: out({})
open(F + "/gh.unknown", "a").write(s + "\n"); sys.exit(1)
PY
cat > "$BIN/git" <<'SH'
#!/bin/bash
# the checkout's origin is a local folder; the engine is told it is a GitHub repository
[ "$*" = "remote get-url origin" ] && { echo https://github.com/o/r.git; exit 0; }
exec "$REAL_GIT" "$@"
SH
cat > "$BIN/systemd-run" <<'SH'
#!/bin/bash
echo "$*" >> "$FAKE_DIR/systemd-run.log"
case "$*" in *"--unit after-deploy-"*) printf '%s\0' "$@" > "$FAKE_DIR/after.args" ;; esac
SH
cat > "$BIN/systemctl" <<'SH'
#!/bin/bash
exit 3
SH
cat > "$BIN/salamander" <<'SH'
#!/bin/bash
echo "$*" >> "$FAKE_DIR/salamander.log"
if [ "$1" = ci-runs ] && [ -f "$FAKE_DIR/ciruns" ]; then cat "$FAKE_DIR/ciruns"; rm -f "$FAKE_DIR/ciruns"; exit 0; fi
exit 3
SH
cat > "$BIN/flock" <<'SH'
#!/bin/bash
[ -z "${FAKE_DIR:-}" ] || echo "$*" >> "$FAKE_DIR/flock.log"
exec "$REAL_FLOCK" "$@"
SH
cat > "$BIN/uv" <<'SH'
#!/bin/bash
while [ $# -gt 0 ] && [ "$1" != python ]; do shift; done
shift; exec python3 "$@"
SH
printf '#!/bin/bash\nexec /bin/sleep 0.05\n' > "$BIN/sleep"
chmod +x "$BIN"/*
export PATH="$BIN:$PATH"

# --- one world: an origin, the production checkout at the base commit, a PR with one commit and its merge --------------
N=0
world() {  # [file the PR changes] [its content]
    N=$((N + 1)); W="$T/w$N"; export HOME="$W/home" FAKE_DIR="$W/fake"; mkdir -p "$HOME" "$FAKE_DIR"
    CO="$W/co"; ORIGIN="$W/origin.git"; LOGS="$HOME/.local/state/salamander/releases"
    "$REAL_GIT" init -q --bare -b main "$ORIGIN"
    "$REAL_GIT" clone -q "$ORIGIN" "$CO" 2>/dev/null
    mkdir -p "$CO/lib" "$CO/.github/scripts"
    cp "$ROOT/release.sh" "$ROOT/release.toml" "$ROOT/deploy.sh" "$CO/"; cp "$LIB_WEBUNITS" "$LIB_SCREEN" "$LIB_STACKSHOT_PATH" "$CO/lib/"
    cp "$ROOT/.github/scripts/after-release.sh" "$ROOT/.github/scripts/fastlane.py" "$CO/.github/scripts/"; cp "$ROOT/.github/single-writer-files" "$CO/.github/"
    printf '#!/usr/bin/env bash\ntouch "$FAKE_DIR/regen-ran"\n' > "$CO/.github/scripts/regen-pr.sh"; chmod +x "$CO/.github/scripts/regen-pr.sh"
    "$REAL_GIT" -C "$CO" add -A; "$REAL_GIT" -C "$CO" commit -qm base; "$REAL_GIT" -C "$CO" push -q origin HEAD:main
    BASE="$("$REAL_GIT" -C "$CO" rev-parse HEAD)"
    "$REAL_GIT" -C "$CO" checkout -q -b pr
    mkdir -p "$(dirname "$CO/${1:-note.txt}")"; printf '%s\n' "${2:-a change}" > "$CO/${1:-note.txt}"; chmod +x "$CO/${1:-note.txt}"
    "$REAL_GIT" -C "$CO" add -A; "$REAL_GIT" -C "$CO" commit -qm change
    HEADSHA="$("$REAL_GIT" -C "$CO" rev-parse HEAD)"
    "$REAL_GIT" -C "$CO" checkout -q main; "$REAL_GIT" -C "$CO" merge -q --no-ff pr -m "Merge pull request #7 from o/pr"
    MERGE="$("$REAL_GIT" -C "$CO" rev-parse HEAD)"
    "$REAL_GIT" -C "$CO" push -q origin HEAD:refs/heads/held; "$REAL_GIT" -C "$CO" reset -q --hard "$BASE"
    set_world '{}'
}
set_world() {  # <json of what differs>
    python3 - "$1" "$ORIGIN" "$HEADSHA" "$MERGE" <<'PY' > "$FAKE_DIR/world.json"
import json, sys
print(json.dumps({"origin": sys.argv[2], "head": sys.argv[3], "merge": sys.argv[4], **json.loads(sys.argv[1])}))
PY
}
release() {  # arguments of ./release.sh → $out, $rc
    out="$(env SALA_STACKSHOT_DIR="$ENGINE" RELEASE_POLL_PR=1 RELEASE_POLL_MAIN=1 RELEASE_POLL_QUEUE=1 RELEASE_WAIT_CHECKS=3 RELEASE_WAIT_STEPS=1 \
        RELEASE_GH_TTL=0 RELEASE_QUEUE_GRACE=2 RELEASE_SWEEP_QUEUE="${SWEEP-}" bash "$CO/release.sh" "$@" 2>&1)"; rc=$?
}
conflict() {  # <file>: a world where the PR and a later commit on main both write <file>; the PR's branch is on origin, where a mend pushes
    world "$1" "from the pr"
    "$REAL_GIT" -C "$CO" push -q origin "$HEADSHA:refs/heads/pr" "$HEADSHA:refs/pull/7/head"
    "$REAL_GIT" -C "$CO" checkout -q -b moved "$BASE"; mkdir -p "$(dirname "$CO/$1")"; printf 'from main\n' > "$CO/$1"
    "$REAL_GIT" -C "$CO" add -A; "$REAL_GIT" -C "$CO" commit -qm moved; "$REAL_GIT" -C "$CO" push -q origin moved:main; "$REAL_GIT" -C "$CO" checkout -q main
    set_world '{"moving_head": true}'
}
run_after() {  # the unit the engine asked systemd-run for after the deploy, run as systemd would run it → $out, $rc
    local -a args=() envs=(); local i
    mapfile -d '' -t args < "$FAKE_DIR/after.args"
    for i in "${!args[@]}"; do
        case "${args[i]}" in --setenv=*=*) envs+=("${args[i]#--setenv=}") ;; */release.sh) break ;; esac
    done
    out="$(cd "$CO" && env "${envs[@]}" SALA_STACKSHOT_DIR="$ENGINE" "${args[@]:i}" 2>&1)"; rc=$?
}
head_of() { "$REAL_GIT" -C "$CO" rev-parse HEAD; }
log() { cat "$FAKE_DIR/$1.log" 2>/dev/null; }
enqueues() { grep -c enqueuePullRequest "$FAKE_DIR/gh.log" 2>/dev/null || true; }

echo "== the wrapper: the engine it cannot find is one plain line, and nothing happens"
world
for d in "$T/nowhere" ""; do
    out="$(SALA_STACKSHOT_DIR="$d" bash "$CO/release.sh" queue --list 2>&1)"; rc=$?
    [ "$rc" = 1 ] && [ "$(wc -l <<<"$out")" = 1 ] && has "$out" "no release engine in '$d'" && has "$out" "nothing was released" && [ ! -e "$FAKE_DIR/systemd-run.log" ] && [ ! -e "$FAKE_DIR/gh.log" ] \
        && ok "SALA_STACKSHOT_DIR='${d##*/}': one line, exit 1, no unit, no GitHub call" || bad "no engine '$d': rc=$rc $out"
done
# the engine missing or not runnable: nothing is released. A command that releases a PR writes the failure into that PR's
# release log too, as a failed release does; any other command writes nothing
failed_line() {  # <pr> <SALA_STACKSHOT_DIR> → 0 when the PR's log is that one line
    [ "$(wc -l < "$LOGS/pr-$1.log" 2>/dev/null)" = 1 ] \
        && grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z FAILED at engine: ' "$LOGS/pr-$1.log" \
        && grep -qF "no release engine in '$2'" "$LOGS/pr-$1.log" && grep -q ': nothing was released$' "$LOGS/pr-$1.log"
}
untouched() { [ ! -e "$FAKE_DIR/systemd-run.log" ] && [ ! -e "$FAKE_DIR/gh.log" ] && [ "$(head_of)" = "$BASE" ]; }
for d in "$T/nowhere" ""; do
    rm -rf "${LOGS:?}"
    out="$(SALA_STACKSHOT_DIR="$d" bash "$CO/release.sh" 7 2>&1)"; rc=$?
    [ "$rc" = 1 ] && [ "$(wc -l <<<"$out")" = 1 ] && has "$out" "no release engine in '$d'" && has "$out" "nothing was released (written in $LOGS/pr-7.log)" && untouched \
        && failed_line 7 "$d" && ok "SALA_STACKSHOT_DIR='${d##*/}': release 7 says nothing was released, exit 1, and pr-7.log says FAILED" || bad "no engine '$d': rc=$rc $out $(cat "$LOGS/pr-7.log" 2>&1)"
done
mkdir -p "$T/noexec/tools"; : > "$T/noexec/release.sh"; : > "$T/noexec/tools/release_config.py"   # a release.sh that is not executable
for c in "--merged 7" "--run 7" "queue 7 9"; do
    rm -rf "${LOGS:?}"
    read -ra a <<<"$c"
    out="$(SALA_STACKSHOT_DIR="$T/noexec" bash "$CO/release.sh" "${a[@]}" 2>&1)"; rc=$?
    want=0; for n in "${a[@]}"; do [[ "$n" =~ ^[0-9]+$ ]] || continue; failed_line "$n" "$T/noexec" || want=1; done
    [ "$rc" = 1 ] && has "$out" "nothing was released" && untouched && [ "$want" = 0 ] \
        && ok "an engine that is not executable: $c releases nothing, and each PR's log says FAILED" || bad "no engine, $c: rc=$rc $out $(ls "$LOGS" 2>&1)"
done
for c in "--status" "--status 7" "--sweep-queue" "deploy --resume" "queue --drop 7"; do
    rm -rf "${LOGS:?}"
    read -ra a <<<"$c"
    out="$(SALA_STACKSHOT_DIR="$T/nowhere" bash "$CO/release.sh" "${a[@]}" 2>&1)"; rc=$?
    [ "$rc" = 1 ] && [ "$(wc -l <<<"$out")" = 1 ] && has "$out" "nothing was released" && untouched && [ ! -e "$LOGS" ] \
        && ok "no engine: $c is one line, exit 1, no log" || bad "no engine, $c: rc=$rc $out $(ls "$LOGS" 2>&1)"
done
# a release that started and failed is the engine's to report: the wrapper adds nothing
mkdir -p "$T/failing/tools"; printf '#!/usr/bin/env bash\necho engine failed\nexit 1\n' > "$T/failing/release.sh"; chmod +x "$T/failing/release.sh"; : > "$T/failing/tools/release_config.py"
rm -rf "${LOGS:?}"
out="$(SALA_STACKSHOT_DIR="$T/failing" bash "$CO/release.sh" 7 2>&1)"; rc=$?
[ "$rc" = 1 ] && [ "$out" = "engine failed" ] && [ ! -e "$LOGS" ] && ok "an engine that ran and failed: exit 1, its own words only" || bad "failed engine: rc=$rc $out"
cp -R "$ENGINE" "$HOME/stackshot"
out="$(bash "$CO/release.sh" --status 2>&1)"; rc=$?
[ "$rc" = 0 ] && has "$out" "no release yet" && ok "SALA_STACKSHOT_DIR unset: the engine in ~/stackshot" || bad "default engine dir: rc=$rc $out"

echo "== release.toml: the engine reads it, with this repository's names and numbers"
cfg="$(python3 -I "$ENGINE/tools/release_config.py" "$ROOT" 2>&1)"; rc=$?
for want in repo.unit_prefix=salamander-release- repo.tests_check=gate repo.main_step= report.to=projects/salamander wait.checks_s=2700 wait.queue_s=7200 wait.lock_s=10800 review.codex=true deploy.check_cmd= \
    "deploy.rollback_cmd=./deploy.sh --rollback" "deploy.env=SALA_DEPLOY_LOCK_WAIT=900 SALA_RELEASE_RUN=1 SALA_DEPLOY_LOCK_HELD=1" deploy.hold_until_resume=true \
    merge.retry_failed_checks=true snapshot_mend.enabled=true snapshot_mend.list=.github/single-writer-files "deploy.after_cmd=bash .github/scripts/after-release.sh" \
    wait.no_checks_grace_s=120 report.quiet_unchanged=true; do
    grep -qxF -- "$want" <<<"$cfg" && ok "release.toml: $want" || bad "release.toml lacks $want: rc=$rc $cfg"
done
required="$(sed -n '/^  gate:/,$p' "$ROOT/.github/workflows/tests.yml" | head -1)"
[ -n "$required" ] && ok "tests.yml has the job the release waits for (gate)" || bad "no gate job in tests.yml"

echo "== release.sh <pr>: one unit, named as before, running a copy of the engine"
world; release 7
U="$LOGS/engine/salamander-release-7/release.sh"
[ "$rc" = 0 ] && has "$out" "started salamander-release-7" && [ -x "$U" ] && ok "release.sh 7: started, the engine copied into the state folder" || bad "start: rc=$rc $out"
has "$(log systemd-run)" "--unit salamander-release-7 -p WorkingDirectory=$CO" && has "$(log systemd-run)" "$U --repo $CO --run 7" && has "$(log systemd-run)" "--setenv=RELEASE_ENGINE_LIVE=$ENGINE" \
    && ok "the unit runs the copy with --repo <checkout> --run 7" || bad "unit: $(log systemd-run)"

echo "== an open PR: checks, the merge queue, deploy.sh, the report (run from the unit's copy)"
export SALA_STACKSHOT_DIR="$ENGINE"
out="$(env RELEASE_ENGINE_LIVE="$ENGINE" RELEASE_POLL_PR=1 RELEASE_POLL_MAIN=1 RELEASE_POLL_QUEUE=1 RELEASE_WAIT_STEPS=1 RELEASE_GH_TTL=0 RELEASE_SWEEP_QUEUE= "$U" --repo "$CO" --run 7 2>&1)"; rc=$?
unset SALA_STACKSHOT_DIR
[ "$rc" = 0 ] && [ "$(head_of)" = "$MERGE" ] && ok "released: the checkout is at the PR's merge commit" || bad "happy path: rc=$rc head=$(head_of) $out"
has "$(log gh)" "enqueuePullRequest" && has "$(log gh)" "h=$HEADSHA" && ok "enqueued, pinned to the head the checks ran on" || bad "enqueue: $(log gh)"
has "$out" "changed: ${BASE:0:7}..${MERGE:0:7}" && ok "the real deploy.sh ran and deployed that commit" || bad "deploy output: $out"
has "$(log client)" "message projects/salamander [release] PR #7 merged and deployed" && has "$(log client)" "--sender release" && ok "one report to projects/salamander, sender release" || bad "report: $(log client)"
has "$(log client)" "released --pr https://github.com/o/r/pull/7 --sha $MERGE" && ok "the live release is reported to the board" || bad "released: $(log client)"
has "$(log gh)" "api -X DELETE repos/o/r/git/refs/heads/pr" && ok "the head branch is deleted" || bad "branch delete: $(log gh)"
has "$(log systemd-run)" "--unit salamander-codex-review-7-" && has "$(log systemd-run)" "codex-review o/r 7" && ok "the second-model review starts in its own unit" || bad "codex review: $(log systemd-run)"
[ "$(cat "$LOGS/last-good" 2>/dev/null)" = "$MERGE" ] && [ -s "$LOGS/pr-7.log" ] && ok "log pr-7.log and the last good commit in the state folder" || bad "state: $(ls "$LOGS")"
! has "$(log client)" "step results never arrived" && ! has "$out" "filled in its step results" && ok "main's green run is the verdict: no wait for a named step, nothing reported as unread" || bad "main watch: $(log client) $out"
has "$(log systemd-run)" "--unit after-deploy-salamander-release-7-" && has "$(log systemd-run)" "--setenv=RELEASE_PR=7 --setenv=RELEASE_COMMIT=$MERGE --setenv=RELEASE_CHANGED=${BASE:0:7}..${MERGE:0:7}" \
    && [ ! -e "$FAKE_DIR/regen-ran" ] && ok "after the deploy: a unit of its own, told the PR, the commit and what changed; the release does not run it itself" || bad "after unit: $(log systemd-run)"
release --status 7
[ "$rc" = 0 ] && has "$out" "unit salamander-release-7: finished" && has "$out" "done:" && ok "--status 7: the unit's state and the log's tail" || bad "status: rc=$rc $out"
run_after
[ "$rc" = 0 ] && has "$out" "live guard:" && [ -e "$FAKE_DIR/regen-ran" ] && ok "that unit runs after-release.sh in the checkout: the live check, then regen-pr.sh" || bad "after run: rc=$rc $out"

echo "== the checks"
world; set_world '{"checks": [{"name": "gate", "bucket": "fail"}]}'; release --run 7
[ "$rc" = 1 ] && has "$out" "FAILED at checks: a check failed: gate=fail" && [ "$(enqueues)" = 0 ] && [ "$(head_of)" = "$BASE" ] && ok "a failed check: nothing enqueued, nothing deployed" || bad "check fail: rc=$rc $out"
has "$(log client)" "[release] PR #7 FAILED at checks" && ok "the failure is reported" || bad "fail report: $(log client)"
world; set_world '{"checks": [{"name": "changes", "bucket": "pass"}]}'; release --run 7
[ "$rc" = 1 ] && has "$out" "still pending" && [ "$(enqueues)" = 0 ] && ok "no gate check reported: waited for, then failed; nothing enqueued" || bad "no gate: rc=$rc $out"
world; printf '{"updated": %s, "runs": [{"id": 5, "name": "tests", "event": "pull_request", "status": "in_progress", "created_at": "2026-01-01T00:00:00Z", "head_sha": "%s"}]}\n' "$(date +%s)" "$HEADSHA" > "$FAKE_DIR/ciruns"
release --run 7
[ "$rc" = 0 ] && has "$out" "waiting on the ci-runs file, no GitHub call" && has "$(log salamander)" "ci-runs o/r --sha $HEADSHA" && ok "the CI-run poller's file is asked first" || bad "poller: rc=$rc $out"

echo "== the merge queue"
world; set_world '{"queue": false}'; release --run 7
[ "$rc" = 0 ] && has "$(log gh)" "pr merge 7 --repo o/r --merge --admin --match-head-commit $HEADSHA" && [ "$(enqueues)" = 0 ] && ok "no merge queue on main: a plain merge, pinned to the head" || bad "plain merge: rc=$rc $out"
printf '#!/usr/bin/env python3\nimport os, sys\nopen(os.environ["FAKE_DIR"] + "/sweep.log", "a").write(" ".join(sys.argv[1:]) + "\\n")\n' > "$T/sweep.py"; chmod +x "$T/sweep.py"
world; SWEEP="$T/sweep.py" release --run 7
[ "$rc" = 0 ] && [ -s "$FAKE_DIR/sweep.log" ] && ok "runs the queue has dropped are swept after the enqueue" || bad "sweep: rc=$rc $out"

echo "== a PR the queue drops for failed checks is queued once more"
world; set_world '{"removal": "failed_checks", "removals": 1}'; release --run 7
[ "$rc" = 0 ] && [ "$(enqueues)" = 2 ] && [ "$(head_of)" = "$MERGE" ] && ok "dropped once: queued again, merged and deployed" || bad "retry: rc=$rc enqueues=$(enqueues) $out"
has "$(log client)" "queued twice: the first merge group failed its required checks (run 555, failed jobs: suites-shard (1))" && ok "the report names the run that failed the first time" || bad "retry report: $(log client)"
world; set_world '{"removal": "failed_checks"}'; release --run 7
[ "$rc" = 1 ] && [ "$(enqueues)" = 2 ] && has "$out" "twice, the second time after the one retry" && [ "$(head_of)" = "$BASE" ] && ok "dropped again: the release fails, never a third enqueue" || bad "twice: rc=$rc enqueues=$(enqueues) $out"
world; set_world '{"removal": "manual"}'; release --run 7
[ "$rc" = 1 ] && [ "$(enqueues)" = 1 ] && has "$out" "FAILED at merge queue" && ok "dropped for any other reason: not queued again" || bad "other removal: rc=$rc enqueues=$(enqueues) $out"

echo "== a conflict with main"
conflict docs/subcommands.md; release --run 7; pushed="$("$REAL_GIT" -C "$ORIGIN" rev-parse refs/heads/pr)"
[ "$rc" = 0 ] && [ "$pushed" != "$HEADSHA" ] && [ "$("$REAL_GIT" -C "$ORIGIN" show "$pushed:docs/subcommands.md")" = "from main" ] && ok "in a generated file alone: a merge of main with main's copy is pushed to the PR branch" || bad "mend: rc=$rc $out"
[ "$(cat "$CO/docs/subcommands.md" 2>/dev/null)" = "from main" ] && has "$(log client)" "a merge conflict in generated files was mended" && ok "the release goes on: merged, deployed, and the report says it was mended" || bad "mended release: $(log client) $out"
conflict note.txt; release --run 7
[ "$rc" = 1 ] && has "$out" "the conflict is not only generated files: note.txt" && has "$out" "FAILED at mergeable" && [ "$(enqueues)" = 0 ] && [ "$("$REAL_GIT" -C "$ORIGIN" rev-parse refs/heads/pr)" = "$HEADSHA" ] \
    && ok "in a hand-written file: the release fails, the file is named in the log, nothing is pushed" || bad "conflict: rc=$rc $out"

echo "== an already merged PR"
world; "$REAL_GIT" -C "$ORIGIN" update-ref refs/heads/main "$MERGE"; touch "$FAKE_DIR/merged"; release --run 7
[ "$rc" = 0 ] && [ "$(enqueues)" = 0 ] && ! has "$(log gh)" "pr merge" && [ "$(head_of)" = "$MERGE" ] && ok "merged already: not merged again, deployed" || bad "merged: rc=$rc $out"
: > "$FAKE_DIR/client.log"; rm -f "$FAKE_DIR/after.args" "$FAKE_DIR/regen-ran"; release --run 7
[ "$rc" = 0 ] && has "$out" "no message: the deploy changed nothing" && ! has "$(log client)" "message projects/salamander" && ok "a release that changes nothing sends no message" || bad "already live: rc=$rc $(log client) $out"
run_after
[ "$rc" = 0 ] && has "$out" "no live check, no regeneration" && [ ! -e "$FAKE_DIR/regen-ran" ] && ok "and what follows a deploy does nothing then" || bad "after nothing: rc=$rc $out $(log systemd-run)"

echo "== --merged <pr>"
world; release --merged 7
[ "$rc" = 0 ] && has "$(log systemd-run)" "--unit salamander-release-7 " && has "$(log systemd-run)" "--repo $CO --run --merged 7" && ok "--merged 7 starts the release's unit" || bad "--merged: rc=$rc $out"
release --run --merged 7
[ "$rc" = 1 ] && has "$out" "the PR is OPEN, not merged" && [ "$(enqueues)" = 0 ] && [ "$(head_of)" = "$BASE" ] && ok "an open PR is refused: nothing merged or deployed" || bad "--merged open: rc=$rc $out"
world; "$REAL_GIT" -C "$ORIGIN" update-ref refs/heads/main "$MERGE"; touch "$FAKE_DIR/merged"; release --run --merged 7
[ "$rc" = 0 ] && [ "$(enqueues)" = 0 ] && [ "$(head_of)" = "$MERGE" ] && ok "a merged one is deployed" || bad "--merged merged: rc=$rc $out"

echo "== a merge commit no workflow ran on"
world; "$REAL_GIT" -C "$ORIGIN" update-ref refs/heads/main "$MERGE"; touch "$FAKE_DIR/merged"; set_world '{"no_main_run": true}'
# the test cannot wait the 120 s: its copy of release.toml says 2, hidden from deploy.sh's drift check
sed -i 's/^no_checks_grace_s = 120/no_checks_grace_s = 2/' "$CO/release.toml"; "$REAL_GIT" -C "$CO" update-index --assume-unchanged release.toml
release --run 7
[ "$rc" = 0 ] && has "$(log client)" "no workflow ran on the merge commit ${MERGE:0:7}" && [ "$(head_of)" = "$MERGE" ] && ok "after the grace there is nothing to wait for: deployed, and the report says no test ran" || bad "no run: rc=$rc $(log client) $out"

echo "== the commands the engine does not have"
world; release --sweep-queue --dry-run
[ "$rc" = 0 ] && has "$(log gh)" "run list --repo o/r --event merge_group" && [ ! -e "$FAKE_DIR/systemd-run.log" ] && ok "--sweep-queue --dry-run: the engine's sweep tool, on this repository" || bad "sweep verb: rc=$rc $out"
release --live-guard --dry-run "$MERGE"
[ "$rc" = 0 ] && has "$out" "live guard: the checkout no longer contains ${MERGE:0:7}, skipped" && [ ! -e "$FAKE_DIR/systemd-run.log" ] && ok "--live-guard: this repository's live check, no unit" || bad "live-guard verb: rc=$rc $out"
release --help
has "$out" "./release.sh --merged <pr>" && has "$out" "./release.sh --sweep-queue [--dry-run]" && has "$out" "./release.sh --live-guard [--dry-run] <merge commit> [<pr>]" && has "$out" "the engine, stackshot release.sh" \
    && [ ! -e "$FAKE_DIR/systemd-run.log" ] && ok "--help: this repository's commands, then the engine's help" || bad "help: rc=$rc $out"

echo "== the deploy waits for a recycle to let go of its lock"
world install.sh $'#!/usr/bin/env bash\necho "${SALA_RELEASE_RUN-unset}" > "$FAKE_DIR/release-run"'
mkdir -p "$HOME/.claude"; RLOCK="$HOME/.claude/salamander-recycle.lock"
( exec 8>"$RLOCK"; flock 8; exec /bin/sleep 120 ) & HOLDER=$!
for _ in $(seq 200); do [ -e "$RLOCK" ] && ! flock -n "$RLOCK" true && break; /bin/sleep 0.05; done
( release --run 7; printf '%s' "$out" > "$W/out"; echo "$rc" > "$W/rc" ) & RUN=$!
for _ in $(seq 600); do grep -qF -- "-w 900 $RLOCK" "$FAKE_DIR/flock.log" 2>/dev/null || [ -e "$W/rc" ] && break; /bin/sleep 0.1; done
/bin/sleep 0.5
grep -qF -- "-w 900 $RLOCK" "$FAKE_DIR/flock.log" 2>/dev/null && [ ! -e "$W/rc" ] && [ "$(head_of)" = "$BASE" ] \
    && ok "while a recycle holds its lock, deploy.sh waits up to 900 s and nothing is deployed" || bad "not waiting: $(cat "$W/out" 2>/dev/null)"
kill "$HOLDER" 2>/dev/null; wait "$HOLDER" 2>/dev/null; HOLDER=""; wait "$RUN"
[ "$(cat "$W/rc")" = 0 ] && [ "$(head_of)" = "$MERGE" ] && ok "the lock let go: the same release deploys" || bad "after the lock: rc=$(cat "$W/rc") $(cat "$W/out")"
[ "$(cat "$FAKE_DIR/release-run" 2>/dev/null)" = 1 ] && ok "the deploy has SALA_RELEASE_RUN=1" || bad "SALA_RELEASE_RUN: $(cat "$FAKE_DIR/release-run" 2>&1)"

echo "== a deploy that refuses and changes nothing"
world; echo "# local edit" >> "$CO/lib/webunits.sh"; release --run 7
[ "$rc" = 1 ] && [ "$(enqueues)" = 1 ] && has "$out" "has drifted" && [ "$(head_of)" = "$BASE" ] && ok "a drifted checkout does not stop the merge; deploy.sh refuses it" || bad "drift: rc=$rc $out"
[ ! -e "$LOGS/deploy.paused" ] && has "$out" "deploys are not paused" && ok "the checkout never moved, so deploys are not paused" || bad "paused after a refusal: $(ls "$LOGS") $out"
has "$(log client)" "FAILED at deploy" && ok "GAP report: it is a FAILED release (it was 'merged, not deployed', exit 0)" || bad "drift report: $(log client)"

echo "== a deploy that fails after it moved the checkout, with nothing for deploy.sh to go back to by itself"
world install.sh $'#!/usr/bin/env bash\nexit 1'; release --run 7
[ "$rc" = 1 ] && has "$out" "install.sh failed after the fast-forward" && ok "the deploy fails and is reported" || bad "failing deploy: rc=$rc $out"
has "$out" "rolled back to ${BASE:0:7}" && [ "$(head_of)" = "$BASE" ] && ok "release.sh rolls it back: the checkout is at the commit the report names" || bad "rollback: head=$(head_of) base=$BASE $out"
[ -f "$LOGS/deploy.paused" ] && ok "deploys are paused" || bad "no pause: $(ls "$LOGS")"

echo "== main's run fails after the merge"
world; set_world '{"main": "failure"}'; release --run 7
[ "$rc" = 1 ] && [ "$(enqueues)" = 1 ] && [ "$(head_of)" = "$BASE" ] && ok "merged, but main's run failed: nothing deployed" || bad "main red: rc=$rc head=$(head_of) $out"

echo "== a deploy pause that is already there"
world; mkdir -p "$LOGS"; echo "PR #3 failed at deploy after its merge" > "$LOGS/deploy.paused"; release --run 7
[ "$rc" = 1 ] && [ "$(enqueues)" = 1 ] && has "$out" "FAILED at deploy paused" && [ "$(head_of)" = "$BASE" ] && [ -f "$LOGS/deploy.paused" ] \
    && ok "a pause from an earlier failed deploy holds: the next release merges, deploys nothing and leaves the pause" || bad "paused: rc=$rc head=$(head_of) $out"
release deploy --resume
[ "$rc" = 0 ] && [ ! -e "$LOGS/deploy.paused" ] && [ "$(head_of)" = "$BASE" ] && ok "deploy --resume lifts the pause and deploys nothing itself" || bad "resume: rc=$rc $out"
release --run 7
[ "$rc" = 0 ] && [ "$(head_of)" = "$MERGE" ] && ok "after it, releasing the merged PR deploys it" || bad "after resume: rc=$rc head=$(head_of) $out"

echo "== the SALA_RELEASE_* settings and XDG_STATE_HOME"
world; SALA_RELEASE_MERGE=direct XDG_STATE_HOME="$W/xdg" release --run 7
[ "$rc" = 0 ] && [ "$(enqueues)" = 1 ] && ! has "$(log gh)" "pr merge" && ok "GAP settings: SALA_RELEASE_MERGE=direct is not read (the PR went to the queue)" || bad "env: rc=$rc $out"
[ -s "$LOGS/pr-7.log" ] && [ ! -e "$W/xdg/salamander" ] && ok "GAP settings: the state folder is release.toml's, XDG_STATE_HOME does not move it" || bad "state dir: $(ls "$LOGS" "$W/xdg" 2>&1)"

echo "== a state folder that already holds a queue/ directory, as the earlier release script left it"
world; mkdir -p "$LOGS/queue"; release queue 7
[ "$rc" = 0 ] && has "$out" "queued PR #7" && has "$(log systemd-run)" "--unit salamander-release-7" && ok "queue 7 starts the release's unit" || bad "queue: rc=$rc $out"
[ "$(cat "$LOGS/release-queue" 2>/dev/null)" = 7 ] && [ -d "$LOGS/queue" ] && ok "the queue's list is release-queue, and the old directory is left alone" || bad "queue list: $(ls "$LOGS")"

unknown="$(cat "$T"/w*/fake/gh.unknown 2>/dev/null | head -3)"
[ -z "$unknown" ] && ok "every gh call the engine made is one the fake knows" || bad "gh calls the fake does not know: $unknown"
[ "$fail" = 0 ]
