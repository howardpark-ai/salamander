#!/usr/bin/env bash
# subscription-1's token file and the shared directory (lib/common.sh lane_config_dir, _lane_token_file_r, proc_lane): with no
# file nothing changes; with one, the line reads it; with subscription-3's directory sharing ~/.claude/projects the lane runs
# there under SALA_LANE_MARK, which every reader of a process's environment reports as subscription-1 and no other lane keeps.
# Offline: a temporary HOME, a stub claude, no tmux, a made-up token.
# Usage: bash tests/lanetokenfile.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE CLAUDE_CONFIG_DIR CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS
for v in $(compgen -e | grep -E '^(SALA_|AWS_|CLAUDE_CODE_USE_|ANTHROPIC_|ENABLE_PROMPT_)'); do unset "$v"; done
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
trap 'rm -rf "$HOME"' EXIT
U3="$HOME/.claude-ultra-2"; TF="$HOME/.claude/oauth-token-subscription-1"; TOK="dummy-token-NOT-REAL"
mkdir -p "$HOME/.claude/projects" "$HOME/.local/bin" "$U3" "$HOME/.claude-team"
# the stub claude prints what reached it: the config directory, the mark, and whether the token is the file's
cat > "$HOME/.local/bin/claude" <<EOF
#!/bin/bash
t=none; [ -z "\${CLAUDE_CODE_OAUTH_TOKEN-}" ] || t=other; [ "\${CLAUDE_CODE_OAUTH_TOKEN-}" != "$TOK" ] || t=file
echo "dir=\${CLAUDE_CONFIG_DIR:--} mark=\${SALA_LANE_MARK:--} tok=\$t"
EOF
chmod +x "$HOME/.local/bin/claude"
export PATH="$HOME/.local/bin:$PATH" SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT"
. "$LIB_COMMON"
# a shell that runs the lane's typed line, holding whatever the caller exported
typed() { bash -c "$(lane_env_prefix "$1") claude" 2>&1; }
# proc_lane of a process started with that environment: the reader reads its own
running() { env "$@" bash -c '. "$LIB_COMMON"; proc_lane $$'; }
web_running() {  # the web reader of the same
    env "$@" python3 -c 'import os, sys; sys.path.insert(0, os.environ["SALA_ROOT"] + "/web/src")
from sala_web.sessions import proc_lane
print(proc_lane(os.getpid()))'
}
is() { [ "$2" = "$3" ] && ok "$1" || bad "$1: got [$2], want [$3]"; }
BASE="env $(tr -s ' ' '\n' <<< "$SALA_SUBSCRIPTION_UNSET" | sed 's/^/-u /' | paste -sd' ' -) "

# subscription-1 also drops a directory that came with an inherited mark, decided by the shell the line is typed into
BASE="${BASE}-u SALA_LANE_MARK "; BASE1="env \${SALA_LANE_MARK:+-uCLAUDE_CONFIG_DIR} ${BASE#env }"

echo "== no token file: nothing set on any line"
is "subscription-1's line" "$(lane_env_prefix subscription-1)" "$BASE1"
is "subscription-3's line" "$(lane_env_prefix subscription-3)" "${BASE}CLAUDE_CONFIG_DIR=$U3 "
is "no names on subscription-1" "$(lane_env_names subscription-1)" ""
is "no directory of its own" "$(lane_config_dir subscription-1)" ""
ln -s "$HOME/.claude/projects" "$U3/projects"
is "shared projects alone change nothing" "$(lane_env_prefix subscription-1)" "$BASE1"

(umask 077; printf '%s\n' "$TOK" > "$TF")
rm "$U3/projects"; mkdir "$U3/projects"
echo "== a token file, the projects folders apart: signed in by the file, in ~/.claude"
is "the line reads the file" "$(typed subscription-1)" "dir=- mark=- tok=file"
[[ $(lane_env_prefix subscription-1) != *"$TOK"* ]] && ok "the value is in no typed line" || bad "the line carries the value"
is "no directory of its own" "$(lane_config_dir subscription-1)" ""

rmdir "$U3/projects"; ln -s "$HOME/.claude/projects" "$U3/projects"
echo "== a token file and a shared projects folder: subscription-1 runs in subscription-3's directory"
is "the line" "$(typed subscription-1)" "dir=$U3 mark=subscription-1 tok=file"
is "the names a dry run shows" "$(lane_env_names subscription-1)" "CLAUDE_CODE_OAUTH_TOKEN CLAUDE_CONFIG_DIR SALA_LANE_MARK"
is "proc_lane reads it as subscription-1" "$(running CLAUDE_CONFIG_DIR="$U3" SALA_LANE_MARK=subscription-1)" subscription-1
is "and the web reader" "$(web_running CLAUDE_CONFIG_DIR="$U3" SALA_LANE_MARK=subscription-1)" subscription-1
is "without the mark the directory is subscription-3's" "$(running CLAUDE_CONFIG_DIR="$U3")" subscription-3
is "and on the web" "$(web_running CLAUDE_CONFIG_DIR="$U3")" subscription-3
is "a mark beside another directory says nothing" "$(running CLAUDE_CONFIG_DIR="$HOME/.claude-team" SALA_LANE_MARK=subscription-1)" subscription-2
is "nor on the web" "$(web_running CLAUDE_CONFIG_DIR="$HOME/.claude-team" SALA_LANE_MARK=subscription-1)" subscription-2
printf 'x\n' > "$U3/.credentials.json"
for l in subscription-2 subscription-3; do
    out=$(export SALA_LANE_MARK=subscription-1; export CLAUDE_CODE_OAUTH_TOKEN="stale"; typed "$l")
    [[ $out == *"mark=- tok=none" ]] && ok "$l's line drops the mark and the token a marked shell holds" || bad "$l keeps: $out"
done
is "a session moved to subscription-3 reads as it" \
    "$(SALA_LANE_MARK=subscription-1 bash -c "$(lane_env_prefix subscription-3) bash -c '. \"\$LIB_COMMON\"; proc_lane \$\$'")" subscription-3
[[ " $(lane_job_unset) " == *" SALA_LANE_MARK "* ]] && ok "a job starts without the mark" || bad "job unset: $(lane_job_unset)"

echo "== what reads the lane's directory reads the one the line sets"
printf '{"permissions":{"defaultMode":"plan"}}' > "$U3/settings.json"
printf '{"permissions":{"defaultMode":"acceptEdits"}}' > "$HOME/.claude/settings.json"
is "the permission mode" "$(permission_mode_args subscription-1)" " --permission-mode plan"
is "the settings file of an unreadable pid" "$(model_config_dir 0 "")" "$U3"

echo "== a job: no directory, no mark; a token only through exec"
is "lane env sets nothing" "$(lane_job_env subscription-1 exec)" ""
is "exec is handed the file's token" "$(job_env_args subscription-1 exec && env "${JOB_ENV[@]}" claude)" "dir=- mark=- tok=file"
out=$(lane_job_env subscription-1); rc=$?
[ "$rc" = 1 ] && [[ $out == *"$HOME/.claude holds no sign-in"* ]] && ok "no login in ~/.claude: a job without the token is refused" || bad "job ($rc): $out"
printf 'x\n' > "$HOME/.claude/.credentials.json"
lane_job_env subscription-1 >/dev/null && ok "a login there: the job runs" || bad "job refused: $(lane_job_env subscription-1)"

echo "== the lane's readiness and the setting"
lane_check subscription-1 >/dev/null && ok "ready" || bad "$(lane_check subscription-1)"
cp "$TF" "$HOME/a b"
why=$(SALA_LANE_SUBSCRIPTION1_TOKEN_FILE="$HOME/a b"; lane_check subscription-1); rc=$?
[ "$rc" = 1 ] && [[ $why == *"needs shell quoting"* ]] && ok "a path the typed line cannot carry is refused" || bad "quoting ($rc): $why"
is "an empty setting turns it off" "$(SALA_LANE_SUBSCRIPTION1_TOKEN_FILE="" bash -c '. "$LIB_COMMON"; lane_env_prefix subscription-1')" "$BASE1"
cp "$TF" "$HOME/elsewhere"
[[ $(SALA_LANE_SUBSCRIPTION1_TOKEN_FILE="$HOME/elsewhere" bash -c '. "$LIB_COMMON"; lane_env_prefix subscription-1') == *"$HOME/elsewhere"* ]] \
    && ok "the setting names another file" || bad "the setting was not read"

echo "== a token file that is there but bad starts no claude, whatever built the line"
printf 'sk-team-NOT-REAL\n' > "$HOME/.claude-team/token"; printf 'sk-three-NOT-REAL\n' > "$U3/token"
export SALA_LANE_SUBSCRIPTION2_TOKEN_FILE="$HOME/.claude-team/token" SALA_LANE_SUBSCRIPTION3_TOKEN_FILE="$U3/token"
. "$LIB_COMMON"
for l in subscription-1 subscription-2 subscription-3; do
    _lane_token_file_r f "$l"; line=$(lane_env_prefix "$l"); cp "$f" "$HOME/keep"
    for how in blank spaces zero unreadable removed; do
        case "$how" in
            blank) echo > "$f" ;;
            spaces) printf ' \t\n' > "$f" ;;
            zero) : > "$f" ;;
            unreadable) chmod 000 "$f" ;;
            removed) rm -f "$f" ;;
        esac
        out=$(bash -c "$line claude" 2>&1); rc=$?
        [ "$rc" != 0 ] && [[ $out != *"dir="* && $out == *"no claude started"*"$f"* && $out != *NOT-REAL* ]] \
            && ok "$l, $how after the line was built: no claude" || bad "$l, $how: rc=$rc $out"
        if [ "$how" != removed ]; then
            out=$(bash -c "$(lane_env_prefix "$l") claude" 2>&1)
            [[ $out != *"dir="* && $out == *"no claude started"* ]] && ok "$l, $how when the line is built: no claude" || bad "$l, $how built: $out"
            why=$(lane_check "$l"); [ $? = 1 ] && [[ $why == *"$f"* ]] && ok "$l, $how: lane_check refuses" || bad "$l, $how: lane_check said $why"
        fi
        rm -f "$f"; cp "$HOME/keep" "$f"; chmod 600 "$f"
    done
done
unset SALA_LANE_SUBSCRIPTION2_TOKEN_FILE SALA_LANE_SUBSCRIPTION3_TOKEN_FILE; . "$LIB_COMMON"
mv "$TF" "$HOME/keep"
is "no file when the line is built: the login in ~/.claude, as before" "$(typed subscription-1)" "dir=- mark=- tok=none"

echo "== an inherited mark"
marked() { ( export SALA_LANE_MARK=subscription-1 CLAUDE_CONFIG_DIR="$U3"; typed "$1" ); }
is "subscription-1 without a token file drops it and its directory" "$(marked subscription-1)" "dir=- mark=- tok=none"
is "and keeps a directory that came with no mark" "$(export CLAUDE_CONFIG_DIR="$HOME/own"; typed subscription-1)" "dir=$HOME/own mark=- tok=none"
is "a job's environment takes none of the line's shell expansion" "$(lane_job_env subscription-1)" ""
for l in subscription-2 subscription-3; do
    printf 'x\n' > "$HOME/.claude-team/.credentials.json"
    [[ $(marked "$l") == *"mark=- tok=none" ]] && ok "$l drops it with no token file anywhere" || bad "$l: $(marked "$l")"
done
printf 'k\n' > "$HOME/key"
for l in api bedrock aws-platform; do
    got=$(SALA_LANE_API_KEY_FILE="$HOME/key" bash -c '. "$LIB_COMMON"; export SALA_LANE_MARK=subscription-1; bash -c "$(lane_env_prefix "$1") claude"' _ "$l" 2>&1)
    [[ $got == *"mark=- "* ]] && ok "$l drops it" || bad "$l: $got"
done
mv "$HOME/keep" "$TF"

echo "== no secret is ever an argument of env, whatever the lane"
mkdir -p "$HOME/spy"
printf '#!/bin/sh\nprintf "%%s\\n" "$@" >> "%s/env.args"\nexec /usr/bin/env "$@"\n' "$HOME" > "$HOME/spy/env"; chmod +x "$HOME/spy/env"
printf 'sk-key-NOT-REAL\n' > "$HOME/key"; printf 'wrkspc_NOT-REAL\n' > "$HOME/wsid"
printf 'sk-team-NOT-REAL\n' > "$HOME/.claude-team/token"; printf 'sk-three-NOT-REAL\n' > "$U3/token"
(
    export SALA_LANE_SUBSCRIPTION2_TOKEN_FILE="$HOME/.claude-team/token" SALA_LANE_SUBSCRIPTION3_TOKEN_FILE="$U3/token"
    export SALA_LANE_API_KEY_FILE="$HOME/key" SALA_LANE_API_WORKSPACE_FILE="$HOME/wsid" SALA_CLAUDE="$HOME/.local/bin/claude"
    . "$LIB_COMMON"; . "$SALA_ROOT/lib/laneconn.sh"
    for l in subscription-1 subscription-2 subscription-3 api bedrock aws-platform; do
        : > "$HOME/env.args"
        PATH="$HOME/spy:$PATH" bash -c "$(lane_env_prefix "$l") claude" >/dev/null 2>&1
        [ -s "$HOME/env.args" ] && ! grep -q 'NOT-REAL' "$HOME/env.args" && echo "ok $l" || echo "bad $l"
    done
    got=$(bash -c "$(lane_env_prefix api) sh -c 'echo \"\$ANTHROPIC_API_KEY|\$ANTHROPIC_CUSTOM_HEADERS\"'")
    [ "$got" = "sk-key-NOT-REAL|anthropic-workspace-id: wrkspc_NOT-REAL" ] && echo "ok the api claude still gets both" || echo "bad the api claude still gets both"
    : > "$HOME/env.args"
    PATH="$HOME/spy:$PATH" lane_connectors_read api >/dev/null 2>&1
    [ -s "$HOME/env.args" ] && ! grep -q 'NOT-REAL' "$HOME/env.args" && echo "ok the connector listing of api" || echo "bad the connector listing of api"
) > "$HOME/argv.out"
while read -r r what; do if [ "$r" = ok ]; then ok "env's arguments: $what"; else bad "env's arguments: $what"; fi; done < "$HOME/argv.out"
[ "$(grep -c . "$HOME/argv.out")" = 8 ] && ok "every case ran" || bad "argv cases: $(cat "$HOME/argv.out")"

echo "== the pull-request watcher cleanup keeps to the account's own sign-in"
got=$(CLAUDE_CONFIG_DIR="$U3" SALA_LANE_MARK=subscription-1 python3 -c 'import os, sys; sys.path.insert(0, os.environ["SALA_ROOT"] + "/lib")
import pr_watcher_cleanup as p
print(p.creds_path()); print(p.account_path())')
is "under the mark" "$got" "$HOME/.claude/.credentials.json"$'\n'"$HOME/.claude.json"

[ "$fail" = 0 ] && echo "lanetokenfile: pass" || echo "lanetokenfile: FAIL"
exit $fail
