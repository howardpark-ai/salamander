#!/usr/bin/env bash
# deploy.sh's web step (Wed Oct 14th 2026): a file under web/ (the web app; sala-web, once it lives there) is deployed by a
# `uv sync --frozen` in web/ and a restart of sala-web.service, nothing of that runs for a change elsewhere, and sala's own
# path is as it was. It stays tested because a deploy lands under every live session's feet, and a wrong detection would
# restart a real unit for nothing or leave the web app on old code. Against a throwaway origin and a clone standing in
# for the production checkout (SALA_DEPLOY_CHECKOUT), with a fake `uv` and a fake `systemctl` on PATH that only log what
# they were asked, so no real unit, venv or checkout is touched. Checks: web/ without a pyproject (a line, nothing run),
# a web-only change (its dry run says it and runs nothing; for real: synced, restarted, nothing of sala's install), a
# lib-only change (neither; sala's note as before), a change under web/ that only holds tests or documents (nothing synced or
# restarted: deploy.sh web_file_inert; any other file under web/ still restarts, and so does a change that mixes the two), install.sh changed (re-run as before), both, the web step failing
# after the fast-forward (rolled back to the last good commit, which a deploy that passed every step records under the deploy lock; with no
# record: exit 1, the sala side landed, the last line names --web; --rollback by hand and its refusal with no record, and with DEPLOY_TO; two deploys serialize on the lock), --web by hand, nothing to deploy; and the drift check's
# fetch time, written in SALA_TZ's zone (the environment or sala's config file) with the zone's own label, else in this machine's local time;
# and an install whose web units still have their old name (lib/webunits.sh): its dry run says so, the deploy migrates them
# (old units stopped and aliased, their drop-ins copied to the new units, new ones started, the state moved, the old socket path in a
# drop-in, the old command linked to sala-web in the venv), the next web step restarts and makes the link again when it is gone.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); mkdir -p "$HOME/bin"; export PATH="$HOME/bin:$PATH"
export XDG_RUNTIME_DIR="$HOME/run" SALA_WEB_RUN_USER="$HOME/run-user"   # never this machine's own records
unset TMUX SALA_STATE_DIR SALA_DEPLOY_QUIET_CAP_S SALA_DEPLOY_LOCK_HELD SALA_WEB_SOCKET SALA_CONFIG SALA_LOG_DIR SALA_DEPLOY_LOCK_WAIT SALA_DEPLOY_CHECKOUT SALA_SCREEN_SSH XDG_CONFIG_HOME XDG_STATE_HOME
trap 'rm -rf "$HOME"' EXIT
export FAKE_LOG="$HOME/calls"
cat > "$HOME/bin/uv" <<'FAKE'
#!/bin/bash
echo "uv $* (in $PWD)" >> "$FAKE_LOG"
[ -z "${FAKE_UV_FAIL:-}" ] && [ ! -e BAD ] || { echo "error: the lockfile needs to be updated" >&2; exit 1; }
echo "Audited 3 packages"
FAKE
cat > "$HOME/bin/systemctl" <<'FAKE'
#!/bin/bash
echo "systemctl $*" >> "$FAKE_LOG"
[ -z "${FAKE_RESTART_FAIL:-}" ] || [[ "$*" != *" restart "* ]]
FAKE
printf '#!/bin/sh\ncat "$HOME/tmux-activity" 2>/dev/null\n' > "$HOME/bin/tmux"   # never this machine's own clients: they would hold these deploys
chmod +x "$HOME/bin/uv" "$HOME/bin/systemctl" "$HOME/bin/tmux"

ORIGIN="$HOME/origin.git"; WORK="$HOME/work"; PROD="$HOME/prod"
git init -q --bare -b main "$ORIGIN"
git init -q -b main "$WORK"; git -C "$WORK" config user.email t@t; git -C "$WORK" config user.name t; git -C "$WORK" remote add origin "$ORIGIN"
push() { git -C "$WORK" add -A; git -C "$WORK" commit -q -m "$1"; git -C "$WORK" push -q origin main; }
commit() {  # <message> <file>… → each file written as one comment line (a shell file parses), committed and pushed
    local m="$1"; shift; local f
    for f in "$@"; do mkdir -p "$WORK/$(dirname "$f")"; echo "# $m $f" > "$WORK/$f"; done
    push "$m"
}
commit base lib/common.sh README.md
printf '#!/bin/bash\necho installed\n' > "$WORK/install.sh"; chmod +x "$WORK/install.sh"; push install
git clone -q "$ORIGIN" "$PROD"
deploy() { out=$(SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" "$@" 2>&1); rc=$?; }
calls() { cat "$FAKE_LOG" 2>/dev/null; }
landed() { [ "$(git -C "$PROD" rev-parse HEAD)" = "$(git -C "$WORK" rev-parse HEAD)" ]; }
WEB_CALLS="uv sync --frozen (in $PROD/web)"$'\n'"systemctl --user restart sala-web.service"

echo "== the drift check names the time origin/main was last fetched in SALA_TZ's zone, else this machine's local time"
git -C "$PROD" fetch -q origin
out=$(SALA_CONFIG=/dev/null SALA_TZ=Asia/Kolkata SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" --check 2>&1)
[[ $out == *"origin/main as last fetched ("*" IST)"* ]] && ok "SALA_TZ=Asia/Kolkata: the fetch time is labelled IST" || bad "zone set: $out"
out=$(env -u SALA_TZ TZ=America/New_York SALA_CONFIG=/dev/null SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" --check 2>&1)
[[ $out == *"origin/main as last fetched ("*" E"[SD]"T)"* ]] && ok "SALA_TZ unset: the machine's local zone and its own label (no fixed label)" || bad "zone unset: $out"
printf 'SALA_TZ=Europe/Berlin   # a note\n' > "$HOME/tz-config"
out=$(env -u SALA_TZ SALA_CONFIG="$HOME/tz-config" SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" --check 2>&1); rm -f "$HOME/tz-config"
[[ $out == *"origin/main as last fetched ("*" CE"[ST]")"* ]] && ok "SALA_TZ only in sala's config file: read from there" || bad "zone in config: $out"

echo "== web/ without a pyproject"
commit webpre web/src/pre.py; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [[ $out == *"web: no web/pyproject.toml"* ]] && [ ! -s "$FAKE_LOG" ] && landed \
    && ok "a web/ file with no pyproject: landed, said, nothing synced or restarted" || bad "no pyproject: rc=$rc calls=$(calls) $out"

echo "== a web-only change"
commit webadd web/pyproject.toml web/src/app.py; : > "$FAKE_LOG"; deploy --dry-run
[ "$rc" = 0 ] && [[ $out == *"web/: a file under web/ changed"* ]] && [[ $out == *"web: sala-web synced and restarted"* ]] && [ ! -s "$FAKE_LOG" ] && ! landed \
    && ok "dry run: the web step said, nothing run, nothing landed" || bad "dry run: rc=$rc calls=$(calls) $out"
deploy
[ "$rc" = 0 ] && [ "$(calls)" = "$WEB_CALLS" ] && [[ $out == *"web: venv synced"* ]] && [[ $out == *"changed: "*"install.sh not needed; web: sala-web synced and restarted"* ]] \
    && [[ $out != *"install: "* ]] && landed \
    && ok "for real: landed, uv sync --frozen in web/, then the restart, nothing of sala's install" || bad "web-only: rc=$rc calls=$(calls) $out"
# the release engine's `restarted:` list is every `  restarted <name>` line of the deploy's output, read by this sed
restarted() { echo "$out" | sed -n 's/^  restarted //p' | tr '\n' ' '; }
[ "$(restarted)" = "sala-web.service " ] && ok "the restart is named in a line the release report reads" || bad "restarted line: '$(restarted)' $out"

echo "== no restart, no restarted line: a dry run, a change elsewhere, a restart that fails"
commit norestart web/src/app.py; deploy --dry-run; dry="$(restarted)"
FAKE_RESTART_FAIL=1 deploy --web; failed="$(restarted)"; frc=$rc
[ -z "$dry" ] && [ "$frc" = 1 ] && [ -z "$failed" ] && ok "a dry run and a failed restart name nothing" || bad "not restarted: dry='$dry' rc=$frc failed='$failed' $out"
deploy; [ "$rc" = 0 ] && landed || bad "catch up 0: rc=$rc $out"
commit libquiet lib/common.sh; deploy
[ "$rc" = 0 ] && [ -z "$(restarted)" ] && ok "a change elsewhere names nothing" || bad "lib restarted: '$(restarted)' $out"

echo "== a change elsewhere"
commit lib lib/common.sh; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [ ! -s "$FAKE_LOG" ] && [[ $out != *web* ]] && [[ $out == *"note: lib/common.sh changed"* ]] && [[ $out == *"install.sh not needed"* ]] && landed \
    && ok "lib only: nothing synced or restarted, no web line, sala's note as before" || bad "lib: rc=$rc calls=$(calls) $out"
echo 'echo again' >> "$WORK/install.sh"; push install2; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [[ $out == *"install.sh: re-run"* ]] && [[ $out == *"install: installed"* ]] && [ ! -s "$FAKE_LOG" ] && landed \
    && ok "install.sh changed: re-run as before, nothing of the web's" || bad "install: rc=$rc calls=$(calls) $out"

echo "== a file with a null byte in its first line, and release.sh's mark for install.sh"
printf 'bin\0ary\nrest\n' > "$WORK/blob"; printf '#!/bin/bash\0x\n' > "$WORK/blob2"; echo 'echo "rel=${SALA_RELEASE_RUN-unset}"' >> "$WORK/install.sh"; push nul; : > "$FAKE_LOG"; SALA_RELEASE_RUN=1 deploy
[ "$rc" = 0 ] && [[ $out != *"null byte"* ]] && [[ $out != *warning* ]] && [[ $out == *"install: rel=1"* ]] && landed \
    && ok "a null byte in a tracked file's first line: no 'ignored null byte' warning; the deploy passes SALA_RELEASE_RUN on to install.sh" || bad "nul: rc=$rc $out"

echo "== both"
commit both lib/common.sh web/src/app.py; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [ "$(calls)" = "$WEB_CALLS" ] && [[ $out == *"note: lib/common.sh changed"* ]] && [[ $out == *"web: sala-web synced and restarted"* ]] && landed \
    && ok "both: sala's path as before and the web step after it" || bad "both: rc=$rc calls=$(calls) $out"

echo "== a change under web/ that only holds tests or documents leaves sala-web alone; any other file there restarts it"
# deploy.sh's web_file_inert is the one place that lists them: web/tests/, web/docs/, *.md, web/LICENSE*, web/.gitignore
web_case() {  # <file> <inert|restarts>: the file committed alone, its dry run, then a real deploy
    commit "case $1" "$1"; : > "$FAKE_LOG"; deploy --dry-run; local dry="$out" drc=$rc
    deploy
    if [ "$2" = inert ]; then
        [ "$drc" = 0 ] && [[ $dry == *"only tests or documents under web/ changed: sala-web is not restarted"* ]] && [[ $dry != *"sala-web synced and restarted"* ]] \
            && [ "$rc" = 0 ] && [[ $out != *"web: venv"* ]] && [[ $out != *"sala-web synced"* ]] && [ ! -s "$FAKE_LOG" ] && landed \
            && ok "$1: landed, no uv sync, no restart" || bad "$1 (inert): drc=$drc rc=$rc calls=$(calls) dry=$dry out=$out"
    else
        [ "$drc" = 0 ] && [[ $dry == *"web: sala-web synced and restarted"* ]] && [[ $dry != *"only tests or documents"* ]] \
            && [ "$rc" = 0 ] && [ "$(calls)" = "$WEB_CALLS" ] && landed \
            && ok "$1: landed, uv sync --frozen, then the restart" || bad "$1 (restarts): drc=$drc rc=$rc calls=$(calls) dry=$dry out=$out"
    fi
}
for f in web/tests/test_x.py web/tests/deep/more/helper.py web/tests/fixtures/capture.txt web/docs/notes.md web/NOTES.md web/vendor-src/cm6-composer/README.md web/LICENSE web/.gitignore; do
    web_case "$f" inert
done
for f in web/src/sala_web/app.py web/src/sala_web/static/app.js web/src/sala_web/static/style.css web/src/sala_web/static/index.html web/uv.lock web/tools/make_icons.py web/testsupport.py; do
    web_case "$f" restarts
done
commit mixed web/tests/test_y.py web/src/sala_web/app.py; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [ "$(calls)" = "$WEB_CALLS" ] && [[ $out == *"web: sala-web synced and restarted"* ]] && [[ $out != *"only tests or documents"* ]] && landed \
    && ok "tests and code in one change: the code decides, the restart runs" || bad "mixed: rc=$rc calls=$(calls) $out"
commit docsonly README.md docs/guide.md tests/other.sh web/README.md; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [ ! -s "$FAKE_LOG" ] && [[ $out != *"web: venv"* ]] && [[ $out != *"sala-web synced"* ]] && landed \
    && ok "documents and tests outside and under web/: nothing synced or restarted" || bad "docs only: rc=$rc calls=$(calls) $out"

echo "== the last-good record: written after a deploy that passed every step, never before"
LG="$HOME/.claude/last-good"
[ "$(cat "$LG" 2>/dev/null)" = "$(git -C "$PROD" rev-parse HEAD)" ] && [[ "$(cat "$LG")" =~ ^[0-9a-f]{40}$ ]] && ok "after the deploys above: last-good is the checkout's commit, one 40-hex line" || bad "record: $(cat "$LG" 2>/dev/null)"
GOOD=$(git -C "$PROD" rev-parse HEAD)
: > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && [[ $out == *"already at origin/main"* ]] && [ "$(cat "$LG")" = "$GOOD" ] && ok "nothing to deploy: the record is left alone" || bad "noop record: rc=$rc $out"

echo "== the web step failing: the deploy rolls back to last-good and says so"
commit webfail web/src/app.py web/BAD; : > "$FAKE_LOG"; deploy
[ "$rc" = 1 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && ! landed && [ "$(cat "$LG")" = "$GOOD" ] && [[ $out == *"rolled back to $GOOD"* ]] && ! echo "$out" | grep -q '^changed: ' \
    && [ "$(calls)" = "uv sync --frozen (in $PROD/web)"$'\n'"uv sync --frozen (in $PROD/web)"$'\n'"systemctl --user restart sala-web.service" ] && [ ! -e "$PROD/web/BAD" ] \
    && ok "uv failing: exit 1, the checkout back at last-good, the web step run again on the old tree and sala-web restarted, the record unchanged" || bad "fail: rc=$rc calls=$(calls) $out"
: > "$FAKE_LOG"; deploy --rollback
[ "$rc" = 0 ] && [[ $out == *"rolled back to $GOOD"* ]] && [ ! -s "$FAKE_LOG" ] && ok "--rollback at last-good: nothing to move, nothing run" || bad "rollback noop: rc=$rc calls=$(calls) $out"
git -C "$WORK" revert --no-edit HEAD >/dev/null; git -C "$WORK" push -q origin main
: > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && landed && [ "$(cat "$LG")" = "$(git -C "$PROD" rev-parse HEAD)" ] && ok "after the fix the next deploy lands and moves the record" || bad "after fix: rc=$rc $out"
: > "$FAKE_LOG"; deploy --web
[ "$rc" = 0 ] && [ "$(calls)" = "$WEB_CALLS" ] && [[ $out == *"web: venv synced"* ]] && ok "--web by hand: the sync and the restart, nothing else" || bad "--web: rc=$rc calls=$(calls) $out"

echo "== --rollback by hand: back to last-good, the web step only when web files differ"
GOOD=$(git -C "$PROD" rev-parse HEAD)
commit rbdocs docs/rb.md; git -C "$PROD" fetch -q origin; git -C "$PROD" merge -q --ff-only origin/main; : > "$FAKE_LOG"; deploy --rollback
[ "$rc" = 0 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && [ ! -s "$FAKE_LOG" ] && [[ $out == *"rolled back to $GOOD"* ]] && ok "a docs-only difference: reset, no web step" || bad "rb docs: rc=$rc calls=$(calls) $out"
commit rbweb web/src/app.py; git -C "$PROD" fetch -q origin; git -C "$PROD" merge -q --ff-only origin/main; : > "$FAKE_LOG"; deploy --rollback
[ "$rc" = 0 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && [ "$(calls)" = "$WEB_CALLS" ] && ok "a web difference: reset, then the sync and the restart" || bad "rb web: rc=$rc calls=$(calls) $out"
deploy; [ "$rc" = 0 ] && landed || bad "catch up: rc=$rc $out"

echo "== --rollback runs the drift check first, and the record must be HEAD or an ancestor of it; a refusal changes nothing"
GOOD=$(git -C "$PROD" rev-parse HEAD)
commit rbahead lib/rbahead.sh; git -C "$PROD" fetch -q origin; git -C "$PROD" merge -q --ff-only origin/main   # HEAD is one past the record
AHEAD=$(git -C "$PROD" rev-parse HEAD)
snap() { printf '%s\n%s\n%s\n' "$(git -C "$PROD" rev-parse HEAD)" "$(git -C "$PROD" symbolic-ref --quiet HEAD)" "$(git -C "$PROD" status --porcelain --untracked-files=no)"; }
refused() {  # <name> <text the refusal holds>: exit 1, that text, the checkout and the record exactly as before, nothing run
    [ "$rc" = 1 ] && [[ $out == *"$2"* ]] && [ "$(snap)" = "$before" ] && [ -f "$PROD/lib/rbahead.sh" ] && [ "$(cat "$LG")" = "$GOOD" ] && [ ! -s "$FAKE_LOG" ] \
        && ok "$1: refused, nothing changed" || bad "$1: rc=$rc snap=$(snap) calls=$(calls) $out"
}
git -C "$PROD" checkout -q -b feature; before=$(snap); : > "$FAKE_LOG"; deploy --rollback
refused "--rollback on a branch that is not main" "not on main (feature)"
git -C "$PROD" checkout -q main
echo '# edited' >> "$PROD/lib/common.sh"; before=$(snap); deploy --rollback
refused "--rollback with a tracked file edited" "uncommitted changes to tracked files"
git -C "$PROD" checkout -q -- lib/common.sh
git -C "$PROD" -c user.name=t -c user.email=t@t commit -q --allow-empty -m local; before=$(snap); deploy --rollback
refused "--rollback with a commit that is not on origin/main" "not on origin/main"
git -C "$PROD" reset -q --hard "$AHEAD"
side=$(GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t git -C "$PROD" commit-tree -m side -p "$GOOD~1" "$GOOD^{tree}")
printf '%s\n' "$side" > "$LG"; GOOD_SAVED=$GOOD; GOOD=$side; before=$(snap); deploy --rollback
refused "--rollback to a record that is not an ancestor of HEAD" "nor an ancestor"
GOOD=$GOOD_SAVED; printf '%s\n' "$GOOD" > "$LG"
: > "$FAKE_LOG"; deploy --rollback
[ "$rc" = 0 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && ok "a clean main with the record an ancestor: the rollback goes through" || bad "rollback ok: rc=$rc $out"
git -C "$PROD" merge -q --ff-only origin/main

echo "== a rollback whose own web step fails says what is true: the checkout was reset, the step did not run"
commit rbwebfail web/src/app.py; git -C "$PROD" fetch -q origin; git -C "$PROD" merge -q --ff-only origin/main; : > "$FAKE_LOG"
FAKE_UV_FAIL=1 deploy --rollback
[ "$rc" = 1 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && [ "$(cat "$LG")" = "$GOOD" ] && [[ $out == *"the checkout is back at ${GOOD:0:7}, but the web step of the rollback failed"* ]] \
    && [[ $out == *"run ./deploy.sh --web"* ]] && [[ $out != *"rolled back to"* ]] && [[ $out != *"not rolled back"* ]] \
    && ok "--rollback, web step failing: exit 1, the checkout at the record, the message names --web, the record kept" || bad "rollback web fail: rc=$rc $out"
: > "$FAKE_LOG"; FAKE_UV_FAIL=1 deploy
[ "$rc" = 1 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && [ "$(cat "$LG")" = "$GOOD" ] && [[ $out == *"the checkout was reset to last-good (${GOOD:0:7}), but the web step of the rollback failed"* ]] \
    && [[ $out != *"not rolled back"* ]] && [[ $out != *"sala's side is deployed"* ]] \
    && ok "a deploy whose web step and whose rollback's web step both fail: says the checkout was reset, never 'not rolled back'" || bad "both fail: rc=$rc $out"
deploy; [ "$rc" = 0 ] && landed || bad "catch up 2: rc=$rc $out"

echo "== install.sh failing after the fast-forward rolls back as well"
GOOD=$(git -C "$PROD" rev-parse HEAD)
echo 'exit 1' >> "$WORK/install.sh"; push installfail; : > "$FAKE_LOG"; deploy
[ "$rc" = 1 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$GOOD" ] && [ "$(cat "$LG")" = "$GOOD" ] && [[ $out == *"install.sh failed after the fast-forward"* ]] && [[ $out == *"rolled back to $GOOD"* ]] \
    && [[ $out == *"the checkout is at last-good"* ]] && ok "install.sh failing: exit 1, rolled back to the record, the record unchanged" || bad "install fail: rc=$rc $out"
git -C "$WORK" revert --no-edit HEAD >/dev/null; git -C "$WORK" push -q origin main; deploy; [ "$rc" = 0 ] && landed || bad "catch up 3: rc=$rc $out"

echo "== --rollback with DEPLOY_TO: back to that commit, not to the record's"
at() { git -C "$PROD" rev-parse HEAD; }
BASE=$(at)
commit to1 docs/to1.md; deploy; TO1=$(at)
commit to2 web/src/app.py; deploy; TO2=$(at)
: > "$FAKE_LOG"; DEPLOY_TO="$BASE" deploy --rollback
[ "$rc" = 0 ] && [ "$(at)" = "$BASE" ] && [[ $out == *"rolled back to $BASE"* ]] && [ "$(calls)" = "$WEB_CALLS" ] && [ "$(cat "$LG")" = "$BASE" ] \
    && ok "two behind the record: the checkout at DEPLOY_TO, the web step run, the record moved back with it" || bad "to base: rc=$rc head=$(at) record=$(cat "$LG") $out"
deploy; printf '%s\n' "$BASE" > "$LG"; : > "$FAKE_LOG"; DEPLOY_TO="$TO1" deploy --rollback
[ "$rc" = 0 ] && [ "$(at)" = "$TO1" ] && [ "$(cat "$LG")" = "$BASE" ] && ok "a record older than DEPLOY_TO: the checkout at DEPLOY_TO, the record left alone" || bad "to one: rc=$rc head=$(at) record=$(cat "$LG") $out"
deploy; mv "$LG" "$LG.keep"; DEPLOY_TO="$TO1" deploy --rollback
[ "$rc" = 0 ] && [ "$(at)" = "$TO1" ] && [ ! -e "$LG" ] && ok "no record: DEPLOY_TO is enough, and none is written" || bad "to, no record: rc=$rc head=$(at) $out"
mv "$LG.keep" "$LG"; record=$(cat "$LG")
for t in "${BASE:0:12}" "$TO2"; do
    : > "$FAKE_LOG"; DEPLOY_TO="$t" deploy --rollback
    [ "$rc" = 1 ] && [[ $out == *"nothing rolled back"* ]] && [ "$(at)" = "$TO1" ] && [ "$(cat "$LG")" = "$record" ] && [ ! -s "$FAKE_LOG" ] \
        && ok "DEPLOY_TO of ${#t} characters (${t:0:7}), not a full commit at or behind HEAD: refused, nothing changed" || bad "to refused $t: rc=$rc head=$(at) $out"
done
deploy; GOOD=$(at)
commit tofail web/BAD; : > "$FAKE_LOG"; DEPLOY_TO=$(git -C "$WORK" rev-parse HEAD) deploy
[ "$rc" = 1 ] && [ "$(at)" = "$GOOD" ] && [ "$(cat "$LG")" = "$GOOD" ] && ok "a failed deploy of DEPLOY_TO still rolls itself back to the record, not to DEPLOY_TO" || bad "failed DEPLOY_TO: rc=$rc head=$(at) $out"
git -C "$WORK" revert --no-edit HEAD >/dev/null; git -C "$WORK" push -q origin main; deploy; [ "$rc" = 0 ] && landed || bad "catch up 4: rc=$rc $out"

echo "== the deploy lock is not inherited by what a deploy runs (install.sh, uv, systemctl)"
cat > "$HOME/bin/fdcheck" <<'FAKE'
#!/bin/bash
for f in /proc/$$/fd/*; do case "$(readlink "$f" 2>/dev/null)" in *deploy.lock) echo "$1 holds the deploy lock" >> "$FAKE_FD" ;; esac; done
FAKE
chmod +x "$HOME/bin/fdcheck"; export FAKE_FD="$HOME/fdleak"; : > "$FAKE_FD"
sed -i 's|^echo "uv |fdcheck uv; echo "uv |' "$HOME/bin/uv"; sed -i 's|^echo "systemctl |fdcheck systemctl; echo "systemctl |' "$HOME/bin/systemctl"
echo 'fdcheck install' >> "$WORK/install.sh"; commit lockfd web/src/app.py; : > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && landed && [ "$(calls)" = "$WEB_CALLS" ] && [ ! -s "$FAKE_FD" ] && ok "install.sh, uv and systemctl ran without the lock's fd" || bad "fd leak: rc=$rc leaks=$(cat "$FAKE_FD") $out"

echo "== no record: --rollback refuses, and a failed deploy says it rolled nothing back"
mv "$LG" "$LG.keep"; : > "$FAKE_LOG"; before=$(git -C "$PROD" rev-parse HEAD); deploy --rollback
[ "$rc" = 1 ] && [[ $out == *"no last-good record"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$before" ] && [ ! -s "$FAKE_LOG" ] && ok "--rollback with no record: exit 1, the checkout untouched" || bad "no record: rc=$rc $out"
commit webfail2 web/BAD; : > "$FAKE_LOG"; deploy
[ "$rc" = 1 ] && landed && [[ $out == *"not rolled back"* ]] && [[ "$(echo "$out" | tail -1)" == *"run ./deploy.sh --web in $PROD"* ]] && [ ! -e "$LG" ] && ok "a failed deploy with no record: exit 1, sala's side landed, the last line names --web, no record written" || bad "fail no record: rc=$rc $out"
git -C "$WORK" revert --no-edit HEAD >/dev/null; git -C "$WORK" push -q origin main; deploy
[ "$rc" = 0 ] && landed && [ "$(cat "$LG")" = "$(git -C "$PROD" rev-parse HEAD)" ] && ok "the next deploy writes the record" || bad "record again: rc=$rc $out"
rm -f "$LG.keep"

echo "== two deploys never run at once: the deploy lock"
commit locked lib/locked.sh
flock "$HOME/.claude/deploy.lock" sleep 4 & holder=$!; sleep 0.5
deploy
[ "$rc" = 1 ] && [[ $out == *"holds the deploy lock"* ]] && ! landed && ok "a deploy while the lock is held: refused, nothing landed" || bad "lock refuse: rc=$rc $out"
t0=$SECONDS; SALA_DEPLOY_LOCK_WAIT=30 deploy
[ "$rc" = 0 ] && landed && [ $((SECONDS - t0)) -ge 2 ] && ok "with SALA_DEPLOY_LOCK_WAIT it waited for the holder, then landed" || bad "lock wait: rc=$rc after $((SECONDS - t0)) s $out"
wait "$holder"
flock "$HOME/.claude/deploy.lock" sleep 2 & holder=$!; sleep 0.5
deploy --rollback
[ "$rc" = 1 ] && [[ $out == *"holds the deploy lock"* ]] && ok "--rollback takes the same lock" || bad "lock rollback: rc=$rc $out"
wait "$holder"

echo "== the release engine's deploy lock is a second file; a deploy by hand takes it too"
EL="$HOME/.local/state/salamander/releases/deploy.lock"; mkdir -p "$(dirname "$EL")"
[ "$EL" != "$HOME/.claude/deploy.lock" ] && ok "on this install the engine's lock ($EL) is not deploy.sh's own ($HOME/.claude/deploy.lock)" || bad "same lock path"
commit enginelock lib/enginelock.sh
flock "$EL" sleep 4 & holder=$!; sleep 0.5
deploy
[ "$rc" = 1 ] && [[ $out == *"release engine's deploy lock"* ]] && ! landed && ok "a deploy by hand while a release holds the engine's lock: refused, nothing landed" || bad "engine lock refuse: rc=$rc $out"
: > "$FAKE_LOG"; SALA_DEPLOY_LOCK_HELD=1 deploy
[ "$rc" = 0 ] && landed && ok "SALA_DEPLOY_LOCK_HELD=1 (the engine holds it): the deploy does not wait for its caller's lock" || bad "engine lock held by the caller: rc=$rc $out"
wait "$holder"
commit enginelock2 lib/enginelock2.sh
flock "$EL" sleep 2 & holder=$!; sleep 0.5
deploy --rollback
[ "$rc" = 1 ] && [[ $out == *"release engine's deploy lock"* ]] && ok "--rollback by hand takes the engine's lock too" || bad "engine lock rollback: rc=$rc $out"
wait "$holder"
deploy; [ "$rc" = 0 ] && landed && ok "with both locks free the deploy lands" || bad "both free: rc=$rc $out"

echo "== a web change on an install whose web units still have their old name: migrated instead of restarted"
# the real units in the incoming tree (web_units_install copies them); the old ones under a neutral stand-in name, as an
# install.sh --web of the old name wrote them for this checkout; the venv already has the new command (the fake uv makes none)
mkdir -p "$WORK/web/contrib"; cp "$ROOT"/web/contrib/sala-web* "$WORK/web/contrib/"; push "web units"
U="$HOME/.config/systemd/user"; X=legacy-ui; mkdir -p "$U" "$HOME/.local/state/$X" "$PROD/web/.venv/bin"
printf '#!/bin/sh\n' > "$PROD/web/.venv/bin/sala-web"; chmod +x "$PROD/web/.venv/bin/sala-web"
printf '[Unit]\nRequires=%s.socket\n[Service]\nExecStart=%%h/prod/web/.venv/bin/%s\n' "$X" "$X" > "$U/$X.service"
printf '[Socket]\nListenStream=%%t/%s/%s.sock\n' "$X" "$X" > "$U/$X.socket"
echo state > "$HOME/.local/state/$X/f"
mkdir -p "$U/$X.service.d" "$U/$X.socket.d"; printf '[Unit]\nAssertPathExists=/srv/lease/ok\n' | tee "$U/$X.service.d/10-lease-guard.conf" > "$U/$X.socket.d/10-lease-guard.conf"
: > "$FAKE_LOG"; deploy --dry-run
[ "$rc" = 0 ] && [[ $out == *"installed under their old name ($X.*): the web step migrates them"* ]] && [ ! -s "$FAKE_LOG" ] && [ ! -L "$U/$X.service" ] \
    && ok "dry run: the migration said, nothing run" || bad "dry run: rc=$rc calls=$(calls) $out"
: > "$FAKE_LOG"; deploy
[ "$rc" = 0 ] && landed && [[ $out == *"units migrated to sala-web"* ]] && ! grep -q 'restart' "$FAKE_LOG" \
    && grep -qx "systemctl --user stop $X.service" "$FAKE_LOG" && grep -qx "systemctl --user stop $X.socket" "$FAKE_LOG" \
    && grep -qx "systemctl --user start sala-web.service sala-web.socket" "$FAKE_LOG" \
    && ok "for real: landed, the old units stopped, the new ones started, no restart" || bad "migrate: rc=$rc calls=$(calls) $out"
[ "$(restarted)" = "sala-web.service " ] && ok "the migration names the service it stopped and started again, not the socket" || bad "migrate restarted line: '$(restarted)' $out"
[ "$(readlink "$U/$X.service")" = sala-web.service ] && [ "$(readlink "$U/$X.socket")" = sala-web.socket ] && [ -f "$U/sala-web.service" ] \
    && [ "$(cat "$HOME/.local/state/sala-web/f")" = state ] && grep -qx "Environment=SALA_WEB_COMPAT_SOCKET=%t/$X/$X.sock" "$U/sala-web.service.d/old-socket-path.conf" \
    && ! grep -q TTYD "$U/sala-web.service.d/old-socket-path.conf" \
    && ok "aliases in place, the state moved, the old app socket path in the drop-in (no ttyd unit, no ttyd path)" || bad "after: $(ls -l "$U") $(ls "$HOME/.local/state")"
for k in service socket; do cmp -s "$U/$X.$k.d/10-lease-guard.conf" "$U/sala-web.$k.d/10-lease-guard.conf" || cdrop=bad; done
[ -z "${cdrop:-}" ] && [ -f "$U/$X.service.d/10-lease-guard.conf" ] && grep -qx 'AssertPathExists=/srv/lease/ok' "$U/sala-web.service.d/10-lease-guard.conf" \
    && ok "the old drop-ins carried over to the new service and socket, the old ones kept" || bad "drop-ins: $(ls -R "$U" | grep -v migrated)"
[ -L "$PROD/web/.venv/bin/$X" ] && [ "$(readlink "$PROD/web/.venv/bin/$X")" = sala-web ] && ok "the old command linked to sala-web in the venv" || bad "old command: $(ls -l "$PROD/web/.venv/bin")"
rm -f "$PROD/web/.venv/bin/$X"   # a rebuilt venv has no link; the units are aliases now
: > "$FAKE_LOG"; deploy --web
[ -L "$PROD/web/.venv/bin/$X" ] && [ "$(readlink "$PROD/web/.venv/bin/$X")" = sala-web ] && ok "the next web step: the old command's link made again" || bad "link not remade: $(ls -l "$PROD/web/.venv/bin")"
[ "$rc" = 0 ] && [ "$(calls)" = "$WEB_CALLS" ] && ok "the next web step: the plain restart of sala-web.service" || bad "after migration: rc=$rc calls=$(calls) $out"
rm -rf "$U" "$HOME/.local/state" "$PROD/web/.venv"

echo "== a tag on a commit the checkout already has comes with the deploy (sala version reads it)"
old=$(git -C "$PROD" rev-parse HEAD)
git -C "$WORK" tag v9.9.9 "$old"; git -C "$WORK" push -q origin v9.9.9
commit tagged lib/after-tag.sh
deploy
git -C "$PROD" describe --tags --match 'v9.9.9' >/dev/null 2>&1 && landed && ok "the tag on an older commit was fetched and the deploy landed" || bad "tag fetch: rc=$rc out=$out"

echo "== a local tag of the same name as an upstream tag, at another commit, does not fail the deploy"
git -C "$PROD" tag v8.8.8 "$(git -C "$PROD" rev-parse HEAD)"
commit clobber lib/after-clobber.sh
git -C "$WORK" tag v8.8.8; git -C "$WORK" push -q origin v8.8.8
deploy
[ "$rc" = 0 ] && landed && ok "the tag fetch was refused (would clobber), main still fast-forwarded" || bad "clobbering tag: rc=$rc out=$out"
echo "== DEPLOY_TO: a deploy pinned to one commit of main, never a later tip"
commit pinA lib/pinA.sh; PIN_A=$(git -C "$WORK" rev-parse HEAD); commit pinB lib/pinB.sh; PIN_B=$(git -C "$WORK" rev-parse HEAD)
before=$(git -C "$PROD" rev-parse HEAD); : > "$FAKE_LOG"; DEPLOY_TO=$PIN_B deploy --dry-run
[ "$rc" = 0 ] && [[ $out == *"pinB"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$before" ] && ok "dry run with DEPLOY_TO: plans the pinned commit, changes nothing" || bad "pin dry run: rc=$rc $out"
DEPLOY_TO=$PIN_A deploy
[ "$rc" = 0 ] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$PIN_A" ] && [ "$(git -C "$PROD" rev-parse origin/main)" = "$PIN_B" ] && [ "$(cat "$LG")" = "$PIN_A" ] && [[ $out == *"pinA"* ]] && [[ $out != *"pinB"* ]] \
    && ok "DEPLOY_TO=<older commit>: the checkout is at exactly that commit though origin/main is one ahead; the record is that commit" || bad "pin A: rc=$rc head=$(git -C "$PROD" rev-parse HEAD) $out"
DEPLOY_TO=$PIN_A deploy
[ "$rc" = 0 ] && [[ $out == *"changed: nothing"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$PIN_A" ] && ok "DEPLOY_TO at the commit already deployed: changed: nothing" || bad "pin again: rc=$rc $out"
DEPLOY_TO=$PIN_B deploy
[ "$rc" = 0 ] && landed && [ "$(cat "$LG")" = "$PIN_B" ] && ok "DEPLOY_TO=<the tip>: lands it" || bad "pin B: rc=$rc $out"
DEPLOY_TO=$PIN_A deploy
[ "$rc" = 0 ] && [[ $out == *"already at or past"* ]] && [[ $out == *"changed: nothing"* ]] && landed && [ "$(cat "$LG")" = "$PIN_B" ] \
    && ok "DEPLOY_TO an ancestor of HEAD: nothing to deploy, the checkout is not moved back and the record is kept" || bad "pin past: rc=$rc $out"
commit pinC lib/pinC.sh; before=$(git -C "$PROD" rev-parse HEAD)
DEPLOY_TO=main deploy;       [ "$rc" = 1 ] && [[ $out == *"40-hex"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$before" ] && ok "DEPLOY_TO=main: refused (a full commit is required), nothing changed" || bad "pin name: rc=$rc $out"
DEPLOY_TO=0000000000000000000000000000000000000000 deploy
[ "$rc" = 1 ] && [[ $out == *"is not a commit of"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$before" ] && ok "DEPLOY_TO an unknown commit: refused, nothing changed" || bad "pin unknown: rc=$rc $out"
git -C "$WORK" checkout -q -b side; echo '# side' > "$WORK/lib/side.sh"; git -C "$WORK" add -A; git -C "$WORK" commit -q -m side; git -C "$WORK" push -q origin side; SIDE=$(git -C "$WORK" rev-parse HEAD); git -C "$WORK" checkout -q main
DEPLOY_TO=$SIDE deploy
[ "$rc" = 1 ] && [[ $out == *"is not on origin/main"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$before" ] && ok "DEPLOY_TO a commit that is not on origin/main: refused, nothing changed" || bad "pin side: rc=$rc $out"
deploy; [ "$rc" = 0 ] && landed && ok "no DEPLOY_TO: the tip, as before" || bad "pin none: rc=$rc $out"

echo "== the quiet wait: a restart waits while sala is in use"
Q="$HOME/.local/state/salamander/quiet"; R="$XDG_RUNTIME_DIR/sala-web"; mkdir -p "$Q" "$R"   # R: where the web app keeps its records
web_change() { commit "$1" "web/src/$1.py"; : > "$FAKE_LOG"; }
ago() { touch -d "@$(( $(date +%s) - $2 ))" "$1"; }   # <file> <seconds ago>
idle() { rm -f "$R/typed" "$R/answering" "$Q/since" "$Q/urgent" "$HOME/tmux-activity"; }
timed() { local t0=$SECONDS; deploy "$@"; took=$((SECONDS - t0)); }
waited() { [ "$rc" = 0 ] && landed && [ "$took" -ge 1 ] && [ "$took" -lt 20 ] && [[ $out == *"$1: waiting for quiet"*"for quiet"*"sala-web.service restarted"* ]]; }
went() { [ "$rc" = 0 ] && landed && [[ $out != *"waiting for quiet"* ]]; }

idle; web_change typed; ago "$R/typed" 297; timed
waited "someone typed in the last 5 minutes" && ok "typed under 300 s ago: waits, then restarts" || bad "typed: rc=$rc took=$took $out"
idle; web_change answering; ago "$R/answering" 57; timed
waited "an answer is being produced" && ok "an answer seen under 60 s ago: waits" || bad "answering: rc=$rc took=$took $out"
idle; web_change tmuxuse; echo "$(( $(date +%s) - 297 ))" > "$HOME/tmux-activity"; timed
waited "a tmux client was used in the last 5 minutes" && ok "a tmux client used under 300 s ago: waits" || bad "tmux: rc=$rc took=$took $out"
idle; web_change norecord; deploy
went && ok "no record: no wait" || bad "no record: rc=$rc $out"
idle; web_change old; ago "$R/typed" 400; ago "$R/answering" 90; echo "$(( $(date +%s) - 400 ))" > "$HOME/tmux-activity"; deploy
went && ok "old records: no wait" || bad "old: rc=$rc $out"

idle; export SALA_DEPLOY_QUIET_CAP_S=2
web_change cap; touch "$R/typed"; timed
[ "$rc" = 0 ] && landed && [[ $out == *"at most 2 s"*"restarting sala-web anyway"* ]] && [ "$took" -lt 20 ] && [ "$(calls | grep -c restart)" = 1 ] \
    && ok "the cap: restarted anyway, and says so" || bad "cap: rc=$rc took=$took $out"
unset SALA_DEPLOY_QUIET_CAP_S
idle; web_change carried; touch "$R/typed"; echo "$(( $(date +%s) - 7300 ))" > "$Q/since"; deploy
went && ok "7200 s counted from an earlier release's first wait: goes at once" || bad "carried: rc=$rc $out"
idle; web_change lapsed; ago "$R/typed" 297; echo "$(( $(date +%s) - 7300 ))" > "$Q/since"; ago "$Q/since" 1900; timed
waited "someone typed in the last 5 minutes" && ok "no look for 1800 s: the count starts again" || bad "lapsed: rc=$rc took=$took $out"

idle; web_change unset-run; mkdir -p "$SALA_WEB_RUN_USER/sala-web"; ago "$SALA_WEB_RUN_USER/sala-web/typed" 297
t0=$SECONDS; out=$(env -u XDG_RUNTIME_DIR SALA_DEPLOY_CHECKOUT="$PROD" bash "$ROOT/deploy.sh" 2>&1); rc=$?; took=$((SECONDS - t0))
waited "someone typed in the last 5 minutes" && ok "a deploy with no XDG_RUNTIME_DIR reads the user's runtime folder" || bad "no runtime dir: rc=$rc took=$took $out"
rm -f "$SALA_WEB_RUN_USER/sala-web/typed"
idle; web_change pinned; mkdir -p "$HOME/sock"; ago "$HOME/sock/typed" 297; export SALA_WEB_SOCKET="$HOME/sock/web.sock"; timed; unset SALA_WEB_SOCKET
waited "someone typed in the last 5 minutes" && ok "SALA_WEB_SOCKET set: the records beside that socket" || bad "pinned socket: rc=$rc took=$took $out"

idle; web_change urgent1; touch "$R/typed"
bash "$ROOT/lib/webunits.sh" check "$(git -C "$WORK" rev-parse HEAD)"; c1=$?
bash "$ROOT/lib/webunits.sh" urgent "$(git -C "$WORK" rev-parse --short=12 HEAD)"; c2=$?
bash "$ROOT/lib/webunits.sh" check "$(git -C "$WORK" rev-parse HEAD)"; c3=$?
bash "$ROOT/lib/webunits.sh" urgent nothex 2>/dev/null; c4=$?
[ "$c1 $c2 $c3 $c4" = "75 0 0 2" ] && ok "check is 75 while in use, 0 once the commit is named urgent; a bad name is refused" || bad "commands: $c1 $c2 $c3 $c4"
commit after-urgent web/src/after.py; deploy
went && ok "a deploy that brings a commit named urgent goes at once" || bad "urgent: rc=$rc $out"
! grep -q . "$Q/urgent" && ok "a deployed commit's urgent name is dropped" || bad "urgent left: $(cat "$Q/urgent")"
idle; bash "$ROOT/lib/webunits.sh" check; c1=$?
[ "$c1" = 0 ] && ok "check with no one there: 0" || bad "idle check: $c1"
idle; web_change ahead; touch "$R/typed"
git -C "$WORK" checkout -q -b later; commit queued lib/queued.sh >/dev/null 2>&1; LATER=$(git -C "$WORK" rev-parse HEAD); git -C "$WORK" checkout -q main
(sleep 2; bash "$ROOT/lib/webunits.sh" urgent "$LATER") & timed; wait
[ "$rc" = 0 ] && landed && [[ $out == *"waiting for quiet"*"sala-web.service restarted"* ]] && [ "$took" -lt 20 ] \
    && ok "a commit named urgent that is not in this deploy ends its wait: it is queued behind" || bad "urgent behind: rc=$rc took=$took $out"

idle; web_change now; touch "$R/typed"; deploy --now
went && ok "--now: no wait" || bad "--now: rc=$rc $out"
web_change hurry; touch "$R/typed" "$HOME/.claude/restart-now"; deploy
[ "$rc" = 0 ] && landed && [[ $out == *"restarting without waiting"* ]] && [ ! -e "$HOME/.claude/restart-now" ] && ok "the restart-now file: no wait, used up" || bad "hurry file: rc=$rc $out"
idle; web_change midway; touch "$R/typed"
(sleep 3; flock -n "$HOME/.claude/deploy.lock" true && : > "$HOME/lock-free"; touch "$HOME/.claude/restart-now") & deploy; wait
[ "$rc" = 0 ] && landed && [[ $out == *"waiting for quiet"*"restarting without waiting"* ]] && ok "the restart-now file ends a wait already running" || bad "hurry midway: rc=$rc $out"
[ -e "$HOME/lock-free" ] && ok "the deploy lock is free while it waits" || bad "the lock was held during the wait"
idle; web_change recheck
( exec 8>"$HOME/.claude/deploy.lock"; flock 8; sleep 2; ago "$R/typed" 295; ) &
sleep 1; SALA_DEPLOY_LOCK_WAIT=20 timed; wait
[ "$rc" = 0 ] && landed && [[ $out == *"waiting for quiet"* ]] && ok "in use by the time it had the lock: it looks again and waits" || bad "recheck: rc=$rc took=$took $out"

idle; commit webunits lib/webunits.sh; touch "$R/typed" "$HOME/.claude/restart-now"; deploy
[ "$rc" = 0 ] && landed && [[ $out == *"restarting without waiting"* ]] && ok "a change to lib/webunits.sh is one that waits" || bad "webunits: rc=$rc $out"
idle; commit libonly lib/common.sh; touch "$R/typed"; deploy
went && ok "no restart to come: no wait" || bad "lib only: rc=$rc $out"
commit docsonly web/docs/note.md; deploy
went && ok "only documents under web/: no wait" || bad "inert: rc=$rc $out"
: > "$FAKE_LOG"; deploy --web
[ "$rc" = 0 ] && [[ $out != *"waiting for quiet"* ]] && ok "--web never waits" || bad "--web: rc=$rc $out"

idle; web_change before-rollback; deploy; back=$(git -C "$PROD" rev-parse HEAD~1); here=$(git -C "$PROD" rev-parse HEAD)
web_change held; touch "$R/typed"; rm -f "$HOME/elock"
( exec 8>"$HOME/elock"; flock 8
  SALA_RELEASE_LOCK="$HOME/elock" SALA_DEPLOY_LOCK_HELD=1 SALA_DEPLOY_CHECKOUT="$PROD" timeout 60 bash "$ROOT/deploy.sh" > "$HOME/held.out" 2>&1; echo $? > "$HOME/held.rc" ) &
for _ in $(seq 100); do grep -q "waiting for quiet" "$HOME/held.out" 2>/dev/null && break; sleep 0.1; done
out=$(DEPLOY_TO="$back" SALA_RELEASE_LOCK="$HOME/elock" SALA_DEPLOY_CHECKOUT="$PROD" timeout 20 bash "$ROOT/deploy.sh" --rollback 2>&1); rc=$?; wait
[ "$rc" = 0 ] && [[ $out == *"going on beside it"*"rolled back to $back"* ]] && ok "a rollback by hand goes on while a release waits, its engine holding the release lock" || bad "rollback beside a wait: rc=$rc $out"
[ "$(cat "$HOME/held.rc")" = 1 ] && grep -q "a rollback ran while this deploy waited" "$HOME/held.out" && [ "$(git -C "$PROD" rev-parse HEAD)" = "$back" ] \
    && ok "the waiting deploy then refuses and deploys nothing" || bad "held deploy: rc=$(cat "$HOME/held.rc") $(cat "$HOME/held.out")"

idle; deploy; web_change paused; touch "$R/typed"; rm -rf "$HOME/releases"; mkdir -p "$HOME/releases"; before=$(git -C "$PROD" rev-parse HEAD)
(sleep 2; echo "PR #1 failed" > "$HOME/releases/queue.paused") &
t0=$SECONDS; out=$(SALA_RELEASE_LOCK="$HOME/releases/deploy.lock" SALA_DEPLOY_LOCK_HELD=1 SALA_DEPLOY_CHECKOUT="$PROD" timeout 60 bash "$ROOT/deploy.sh" 2>&1); rc=$?; wait
[ "$rc" = 1 ] && [[ $out == *"the release queue was paused"* ]] && [ "$(git -C "$PROD" rev-parse HEAD)" = "$before" ] && [ $((SECONDS - t0)) -lt 20 ] \
    && ok "the engine pauses its queue (its rollback is coming): the waiting release refuses and lets go" || bad "paused: rc=$rc $out"
idle; web_change beside; touch "$R/typed"; rm -f "$HOME/elock" "$HOME/held.out"
( exec 8>"$HOME/elock"; flock 8
  SALA_RELEASE_LOCK="$HOME/elock" SALA_DEPLOY_LOCK_HELD=1 SALA_DEPLOY_CHECKOUT="$PROD" timeout 60 bash "$ROOT/deploy.sh" > "$HOME/held.out" 2>&1; echo $? > "$HOME/held.rc" ) &
for _ in $(seq 100); do grep -q "waiting for quiet" "$HOME/held.out" 2>/dev/null && break; sleep 0.1; done
SALA_RELEASE_LOCK="$HOME/elock" deploy --now; now_rc=$rc; now_out=$out; touch "$HOME/.claude/restart-now"; wait
[ "$now_rc" = 0 ] && [[ $now_out == *"going on beside it"* ]] && [ "$(cat "$HOME/held.rc")" = 0 ] && landed \
    && ok "--now by hand goes on beside a waiting release" || bad "--now beside: rc=$now_rc $now_out / $(cat "$HOME/held.out")"
rm -f "$HOME/.claude/restart-now"

idle; deploy; web_change down; touch "$R/typed"
printf '#!/bin/bash\necho "systemctl $*" >> "$FAKE_LOG"\n[[ "$*" != *is-active* ]]\n' > "$HOME/bin/systemctl"; deploy
went && ok "sala-web not running: no wait" || bad "down: rc=$rc $out"

[ "$fail" = 0 ] && echo "deploy: pass" || echo "deploy: FAIL"
exit $fail
