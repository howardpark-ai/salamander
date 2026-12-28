#!/usr/bin/env bash
# A pane's own stackshot agent key (lib/agent_key.py, lib/agent-key.sh, common.sh "agent keys", docs/agent-keys.md).
# Everything runs with a fake `ssh` first on PATH (it logs its arguments and prints a FAKE key; the real issue and revoke are never run) in a temporary
# HOME with a temporary config. The fake key is looked for in every output, log and argument the suite kept: it is only ever in the key file and in `header`'s output.
#   the files     key folder 0700, key file 0600, config file with no secret; `ensure` says ok, then already there and does not call issue a second time
#   header        {"Authorization": "Bearer <key>"} by default, the name and the format from config, extra literal lines beside it; no key = exit 1 and a short text
#   revoke        the ssh call, the files gone; a missing key is fine; a failed revoke keeps the file
#   list, path    names only; the config file's path
#   session id    the issue command carries the registry id of the live session, only when it has a session id's shape
#   off           the address empty or the session not matched: ensure refuses, the launch line has no flag, no ssh call
#   launch line   lane_args and resume_cmd carry --mcp-config <pane file> exactly once on every lane but sdk, beside the api lane's shared file, never --strict-mcp-config
#   no block      a failing ensure costs one lanes.log line (no key in it) and the line has no flag; retire's drop calls revoke and survives a failed one
# Usage: bash tests/agentkey.sh   (exit 0 = pass; seconds)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_LANE_API_MCP_CONFIG SALA_LANE_API_KEY_FILE SALA_LANE_API_WORKSPACE_FILE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r retire.sh; export LIB_RETIRE=$LIB_FILE
lib_r spawn.sh; export LIB_SPAWN=$LIB_FILE
export HOME; HOME=$(mktemp -d "${TMPDIR:-/tmp}/sala-agentkey.XXXXXX")
exec 8< "$HOME"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
cleanup() { rm -rf "$HOME"; }; trap cleanup EXIT
FAKEKEY="ssk_FAKEFAKEFAKE"
mkdir -p "$HOME/bin" "$HOME/.claude" "$HOME/.local/bin"
SSHLOG="$HOME/ssh.log"
cat > "$HOME/bin/ssh" <<'EOF'
#!/bin/sh
# a stand-in for ssh: logs its arguments (never a key), answers like the issue and revoke commands
echo "$*" >> "$SSHLOG"
[ "${FAKE_SSH_FAIL:-}" = 1 ] && { echo "Permission denied (fake)" >&2; exit 255; }
case "$*" in
    *" issue "*) echo "issued a key (fake message)" >&2; echo "ssk_FAKEFAKEFAKE${FAKE_SUFFIX:-}" ;;
    *" revoke "*) [ "${FAKE_REVOKE_FAIL:-}" = 1 ] && exit 1; echo "revoked (fake message)" >&2 ;;
esac
EOF
chmod +x "$HOME/bin/ssh"
export PATH="$HOME/bin:$PATH" SSHLOG
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/claude"; chmod +x "$HOME/.local/bin/claude"
export SALA_CONFIG="$HOME/config" SALA_ROOT="$ROOT" SALA_BIN="$ROOT/bin/salamander" SALA_STATE_DIR="$HOME/.local/state/salamander" SALA_LOG_DIR="$HOME/.claude" SALA_TZ=Etc/UTC
export SALA_RECORD_LIVE=off SALA_ROSTER_FILE="$HOME/roster.json" SALA_AUTO_UPDATE=off
SALA="$ROOT/bin/salamander"; KD="$SALA_STATE_DIR/agent-keys"
printf '{"schema":1,"generated":"%s","board":"alpha","agents":{"agent-one":{"board":"alpha"},"agent-two":{"board":"alpha"},"agent-other":{"board":"beta"}},"projects":{}}\n' "$(date -u +%FT%TZ)" > "$SALA_ROSTER_FILE"
writecfg() {  # <panes> → a config with the feature on for those sessions
    cat > "$SALA_CONFIG" <<EOF
SALA_AGENT_KEY_MCP_URL=https://stackshot.example.test/mcp
SALA_AGENT_KEY_PANES='$1'
SALA_AGENT_KEY_BOARD_HOST=board-host.example.test
SALA_AGENT_KEY_ISSUE_CMD='cd /srv/example && EXAMPLE_CONFIG={board_config} run tools/agent_keys.py issue {agent} --board {board}'
SALA_AGENT_KEY_REVOKE_CMD='cd /srv/example && EXAMPLE_CONFIG={board_config} run tools/agent_keys.py revoke {agent}'
SALA_AGENT_KEY_BOARD_CONFIGS='alpha=/etc/example/alpha.toml beta=/etc/example/beta.toml'
EOF
}
mode() { stat -c %a "$1" 2>/dev/null; }
leak() { grep -rqF "$FAKEKEY" "$@" 2>/dev/null; }   # the fake key is in a file
fail=0

echo "== off by default: nothing is asked, nothing is written"
: > "$SALA_CONFIG"
out=$("$SALA" agent-key ensure agent-one 2>&1); rc=$?
[ "$rc" = 1 ] && grep -q 'off for agent-one' <<< "$out" && ok "ensure with no address: refused with a short text" || bad "ensure off: rc=$rc $out"
[ ! -e "$SSHLOG" ] && [ ! -e "$KD" ] && ok "no ssh call, no folder" || bad "off wrote something"
[ "$("$SALA" agent-key list)" = "" ] && ok "list: nothing" || bad "list off"
writecfg 'agent-one'
out=$("$SALA" agent-key ensure agent-two 2>&1); rc=$?
[ "$rc" = 1 ] && [ ! -e "$SSHLOG" ] && ok "a session the panes list does not match: refused, no ssh call" || bad "unmatched: rc=$rc $out"
"$SALA" agent-key >/dev/null 2>&1; [ $? = 2 ] && ok "no verb: exit 2" || bad "no verb exit"
"$SALA" agent-key bogus x >/dev/null 2>&1; [ $? = 2 ] && ok "unknown verb: exit 2" || bad "unknown verb exit"
"$SALA" agent-key ensure 'bad name' >/dev/null 2>&1; [ $? = 1 ] && ok "a session name with a space is refused" || bad "bad name"
"$SALA" agent-key --help 2>&1 | grep -q 'ensure <session>' && ok "--help names the verbs" || bad "help"

echo "== ensure: the key goes straight into a 0600 file"
out=$("$SALA" agent-key ensure agent-one 2>&1); rc=$?
[ "$rc" = 0 ] && [ "$out" = ok ] && ok "ensure prints ok" || bad "ensure: rc=$rc '$out'"
[ "$(mode "$KD")" = 700 ] && ok "folder 0700" || bad "folder mode $(mode "$KD")"
[ "$(mode "$KD/agent-one.key")" = 600 ] && ok "key file 0600" || bad "key mode $(mode "$KD/agent-one.key")"
[ "$(mode "$KD/agent-one.mcp.json")" = 600 ] && ok "config file 0600" || bad "config mode"
[ "$(tr -d '\n' < "$KD/agent-one.key")" = "$FAKEKEY" ] && ok "the file holds the key" || bad "key file content"
! grep -qF "$FAKEKEY" <<< "$out" && ok "the key is not in ensure's output" || bad "key in ensure output"
! leak "$KD/agent-one.mcp.json" "$SSHLOG" && ok "the key is in neither the config file nor the ssh arguments" || bad "key leaked into config or ssh log"
grep -q -e '-o BatchMode=yes.* board-host.example.test export STACKSHOT_KEY_MARK=ordinary; cd /srv/example && EXAMPLE_CONFIG=/etc/example/alpha.toml run tools/agent_keys.py issue agent-one --board alpha' "$SSHLOG" && ok "ssh got the template with agent, board and the board's config path" || bad "ssh log: $(cat "$SSHLOG")"
python3 - "$KD/agent-one.mcp.json" "$SALA" <<'PY' && ok "the config file has the url and the headersHelper command" || bad "config file shape"
import json, sys
d = json.load(open(sys.argv[1]))
s = d["mcpServers"]["stackshot"]
assert list(d) == ["mcpServers"] and set(s) == {"type", "url", "headersHelper"}, s
assert s["type"] == "http" and s["url"] == "https://stackshot.example.test/mcp"
assert s["headersHelper"] == sys.argv[2] + " agent-key header agent-one", s["headersHelper"]
PY
out=$("$SALA" agent-key ensure agent-one 2>&1)
[ "$out" = "already there" ] && [ "$(grep -c ' issue ' "$SSHLOG")" = 1 ] && ok "a second ensure: already there, issue not called again" || bad "second ensure: '$out' issues=$(grep -c ' issue ' "$SSHLOG")"
! grep -qF "$FAKEKEY" <<< "$out" && ok "nor in the second ensure" || bad "key in second ensure"
[ "$("$SALA" agent-key path agent-one)" = "$KD/agent-one.mcp.json" ] && ok "path" || bad "path: $("$SALA" agent-key path agent-one)"
writecfg '*'; : > "$SSHLOG"
( for i in 1 2 3 4; do "$SALA" agent-key ensure agent-two >/dev/null 2>&1 & done; wait )
[ "$(grep -c ' issue ' "$SSHLOG")" = 1 ] && ok "four ensures at once issue one key" || bad "concurrent issues: $(grep -c ' issue ' "$SSHLOG")"
"$SALA" agent-key list | tr '\n' ' ' | grep -q '^agent-one agent-two $' && ok "list: names only" || bad "list: $("$SALA" agent-key list)"
! "$SALA" agent-key list | grep -qF "$FAKEKEY" && ok "list shows no key" || bad "list leaked"
ls "$KD" | grep -q tmp && bad "a temporary file is left in $KD" || ok "no temporary file left"

echo "== ensure that fails: nothing is kept, no key text in the message"
FAKE_SSH_FAIL=1 "$SALA" agent-key ensure agent-other >"$HOME/o.txt" 2>&1; rc=$?
[ "$rc" = 1 ] && grep -q 'issue failed (exit 255): Permission denied' "$HOME/o.txt" && ok "a failed ssh: exit 1 and a short text" || bad "failed ensure: rc=$rc $(cat "$HOME/o.txt")"
[ ! -e "$KD/agent-other.key" ] && ! ls "$KD" | grep -v '\.lock$' | grep -q agent-other && ok "no key file, no leftover" || bad "files after a failed issue: $(ls "$KD")"
"$SALA" agent-key ensure no-such-agent >"$HOME/o.txt" 2>&1; rc=$?
[ "$rc" = 1 ] && grep -q 'roster does not place' "$HOME/o.txt" && ok "an agent the roster has no board for: refused" || bad "no board: rc=$rc $(cat "$HOME/o.txt")"
"$SALA" agent-key ensure agent-other >/dev/null 2>&1
grep -q 'EXAMPLE_CONFIG=/etc/example/beta.toml.*issue agent-other --board beta' "$SSHLOG" && ok "another board's agent takes its own board and config path" || bad "beta ssh line"

echo "== header"
h=$("$SALA" agent-key header agent-one 2>"$HOME/e.txt"); rc=$?
[ "$rc" = 0 ] && [ "$h" = "{\"Authorization\": \"Bearer $FAKEKEY\"}" ] && ok "header: {\"Authorization\": \"Bearer <key>\"}" || bad "header rc=$rc"
[ ! -s "$HOME/e.txt" ] && ok "nothing on standard error" || bad "stderr: $(cat "$HOME/e.txt")"
h=$(SALA_AGENT_KEY_HEADER_NAME=X-Test SALA_AGENT_KEY_HEADER_FORMAT='Key {key}' SALA_CONFIG=/dev/null SALA_AGENT_KEY_MCP_URL= "$SALA" agent-key header agent-one)
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); assert d=={"X-Test":"Key ssk_FAKEFAKEFAKE"}, d' "$h" && ok "name and format come from the settings (header works with the feature off, the key file is there)" || bad "custom header: not json of the shape"
printf '%s\n' "SALA_AGENT_KEY_HEADER_NAME=Authorization" "SALA_AGENT_KEY_EXTRA_HEADERS='X-One: a
X-Two: b'" >> "$SALA_CONFIG"
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); assert d=={"X-One":"a","X-Two":"b","Authorization":"Bearer ssk_FAKEFAKEFAKE"}, d' "$("$SALA" agent-key header agent-one)" && ok "extra literal header lines come with it" || bad "extra headers"
out=$("$SALA" agent-key header agent-nokey 2>&1); rc=$?
[ "$rc" = 1 ] && grep -q 'no agent key for agent-nokey' <<< "$out" && ok "no key file: exit 1 and a short text" || bad "header no key: rc=$rc $out"
! grep -qF "$FAKEKEY" <<< "$out" && ok "the refusal holds no key" || bad "refusal leaked"

echo "== revoke"
: > "$SSHLOG"
FAKE_SSH_FAIL=1 "$SALA" agent-key revoke agent-two >"$HOME/o.txt" 2>&1; rc=$?
[ "$rc" = 1 ] && [ -e "$KD/agent-two.key" ] && grep -q 'the key file stays' "$HOME/o.txt" && ok "a failed revoke: exit 1, the file stays (a repeat is possible)" || bad "failed revoke: rc=$rc"
out=$("$SALA" agent-key revoke agent-two 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$KD/agent-two.key" ] && [ ! -e "$KD/agent-two.mcp.json" ] && ok "revoke: the key and config files are gone" || bad "revoke: rc=$rc $out $(ls "$KD")"
grep -q 'revoke agent-two' "$SSHLOG" && ok "the ssh call was the revoke command" || bad "ssh log: $(cat "$SSHLOG")"
: > "$SSHLOG"; out=$("$SALA" agent-key revoke agent-two 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$SSHLOG" ] && ok "a missing key is fine: exit 0, no ssh call" || bad "second revoke: rc=$rc"
rm -f "$KD/agent-other.key" "$KD/agent-other.mcp.json" "$KD/agent-other.board"

echo "== revoke of a retired agent the roster no longer lists: the board noted at issue time answers"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1
printf '{"schema":1,"generated":"%s","board":"alpha","agents":{},"projects":{}}\n' "$(date -u +%FT%TZ)" > "$SALA_ROSTER_FILE"
: > "$SSHLOG"; "$SALA" agent-key revoke agent-one >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && grep -q 'alpha.toml run tools/agent_keys.py revoke agent-one' "$SSHLOG" && ok "revoke uses the noted board" || bad "retired revoke: rc=$rc"

echo "== the launch line (common.sh: lane_args, resume_cmd) and the launch's failures"
printf '{"schema":1,"generated":"%s","board":"alpha","agents":{"agent-one":{"board":"alpha"},"agent-two":{"board":"alpha"}},"projects":{}}\n' "$(date -u +%FT%TZ)" > "$SALA_ROSTER_FILE"
rm -rf "$KD"; : > "$SSHLOG"
# the library functions, with the suite's own config read the way every sala command reads it
. "$LIB_COMMON"
UX=$(uuid 9); mkdir -p "$HOME/.config/claude-lanes"; echo '{"mcpServers":{}}' > "$HOME/.config/claude-lanes/api-mcp.json"
writecfg 'agent-one'; . "$SALA_CONFIG"
[ "$(lane_args subscription-1 agent-one)" = "" ] && ok "feature on, no files yet: lane_args adds nothing (the line is built after ensure)" || bad "lane_args before ensure: $(lane_args subscription-1 agent-one)"
agent_key_prepare agent-one
F="$KD/agent-one.mcp.json"
[ -r "$F" ] && [ "$(grep -c ' issue ' "$SSHLOG")" = 1 ] && ok "agent_key_prepare ran ensure once" || bad "prepare did not make the files"
agent_key_prepare agent-one; [ "$(grep -c ' issue ' "$SSHLOG")" = 1 ] && ok "prepare with the files there asks nothing" || bad "prepare asked again"
for lane in subscription-1 subscription-2 team api bedrock aws-platform; do
    case "$(lane_args "$lane" agent-one)" in *" --mcp-config $F") ok "$lane: lane_args ends with --mcp-config <the pane's file>" ;; *) bad "$lane: '$(lane_args "$lane" agent-one)'" ;; esac
done
[ "$(lane_args api agent-one)" = " --mcp-config $HOME/.config/claude-lanes/api-mcp.json --mcp-config $F" ] && ok "api: the shared file first, the pane's beside it" || bad "api line: $(lane_args api agent-one)"
[ "$(lane_args sdk agent-one)" = "" ] && ok "sdk: no flag (its pane program is no claude line)" || bad "sdk line: $(lane_args sdk agent-one)"
[ -z "$(lane_args subscription-1 agent-two)" ] && [ -z "$(lane_args subscription-1)" ] && ok "a session the feature is not on for, or none: no flag" || bad "unmatched line"
r=$(resume_cmd "$UX" agent-one)
[ "$(grep -o -- '--mcp-config' <<< "$r" | wc -l)" = 1 ] && case "$r" in *"claude --resume $UX"*" --mcp-config $F") ok "resume_cmd: the flag once, after the resume" ;; *) bad "resume line: $r" ;; esac
r2=$(resume_cmd "$UX" agent-one); [ "$r" = "$r2" ] && ok "built twice, the same line (a relaunch never stacks the flag)" || bad "the line changed between builds"
! grep -q 'strict-mcp-config' <<< "$r" && ok "never --strict-mcp-config" || bad "strict"
! grep -qF "$FAKEKEY" <<< "$r" && ok "the launch line holds no key" || bad "key on the launch line"
[ "$(resume_cmd "$UX" agent-two | grep -c -- '--mcp-config')" = 0 ] && ok "resume_cmd for an unmatched session: no flag" || bad "unmatched resume"
SALA_AGENT_KEY_MCP_URL= ; [ "$(resume_cmd "$UX" agent-one | grep -c -- '--mcp-config')" = 0 ] && ok "the address empty: the line is the old line" || bad "off line"
writecfg 'agent-one'; . "$SALA_CONFIG"
rm -rf "$KD"; : > "$SSHLOG"; export FAKE_SSH_FAIL=1; : > "$SALA_LANE_LOG"
r=$(resume_cmd "$UX" agent-one); rc=$?
[ "$rc" = 0 ] && [ "$(grep -c -- '--mcp-config' <<< "$r")" = 0 ] && case "$r" in *"claude --resume $UX"*) ok "ensure fails: the line is built, without the flag" ;; *) bad "no line: $r" ;; esac
[ "$(grep -c "agent-key	agent-one	ensure failed" "$SALA_LANE_LOG")" = 1 ] && ok "one lanes.log line says so" || bad "lanes.log: $(cat "$SALA_LANE_LOG")"
! leak "$SALA_LANE_LOG" && ok "the log line holds no key" || bad "log leaked"
unset FAKE_SSH_FAIL

echo "== retire: the drop revokes, a failure does not stop it"
agent_key_prepare agent-one; : > "$SSHLOG"
agent_key_drop agent-one; rc=$?
[ "$rc" = 0 ] && grep -q 'revoke agent-one' "$SSHLOG" && [ ! -e "$KD/agent-one.key" ] && ok "agent_key_drop: the revoke ran and the files are gone" || bad "drop: rc=$rc $(ls "$KD" 2>&1)"
agent_key_prepare agent-one; : > "$SALA_LANE_LOG"; : > "$SSHLOG"
FAKE_SSH_FAIL=1 agent_key_drop agent-one; rc=$?
[ "$rc" = 0 ] && [ -e "$KD/agent-one.key" ] && grep -q 'agent-key	agent-one	revoke failed' "$SALA_LANE_LOG" && ok "a failed revoke: rc 0, one log line, the file stays" || bad "failed drop: rc=$rc"
: > "$SSHLOG"; agent_key_drop never-had-a-key; [ ! -s "$SSHLOG" ] && ok "a session with no key: no call" || bad "drop with no key called ssh"
grep -q '^agent_key_drop "\$name"' "$LIB_RETIRE" && ok "lib/retire.sh calls agent_key_drop after the pane is closed" || bad "retire.sh does not call agent_key_drop"
grep -q 'agent_key_prepare "\$NAME"' "$LIB_SPAWN" && grep -q 'lane_args "\$LANE" "\$NAME"' "$LIB_SPAWN" && ok "lib/spawn.sh prepares the key and passes the session to lane_args" || bad "spawn.sh wiring"
leak "$HOME/.claude" "$SALA_LANE_LOG" && bad "the key is in a log" || ok "the key is in no log"

echo "== a reused name: a key issued to an earlier session is replaced, never handed on"
rm -rf "${KD:?}"; : > "$SSHLOG"; writecfg 'agent-one'; . "$SALA_CONFIG"
A=row-a; B=row-b; C=row-c
row() {  # <id> <name> <state> <created day> [alias] → one registry row
    printf '"%s":{"id":"%s","name":"%s","state":"%s","created":"2026-01-0%sT00:00:00Z","aliases":[%s],"transcripts":[]}' "$1" "$1" "$2" "$3" "$4" "${5:+\"$5\"}"
}
registry() { local IFS=,; printf '{"schema":1,"sessions":{%s}}\n' "$*" > "$SALA_STATE_DIR/sessions.json"; }
verbs() { grep -oE ' (issue|revoke) ' "$SSHLOG" | tr -d ' ' | tr '\n' ' '; }
keyis() { [ "$(cat "$KD/agent-one.key" 2>/dev/null)" = "ssk_FAKEFAKEFAKE$1" ]; }
hdr() { SALA_SESSION_ID="$1" "$SALA" agent-key header agent-one >/dev/null 2>&1; }   # the key goes to /dev/null

registry "$(row $A agent-one live 1)"
FAKE_SUFFIX=A "$SALA" agent-key ensure agent-one >/dev/null 2>&1
: > "$SSHLOG"; out=$("$SALA" agent-key ensure agent-one 2>&1)
[ "$out" = "already there" ] && [ -z "$(verbs)" ] && keyis A && ok "the same session again (a relaunch or a resume): its key stays, no call" || bad "same session: '$out' $(verbs)"

registry "$(row $A agent-one retired 1)" "$(row $B agent-one live 2)"
: > "$SSHLOG"; export FAKE_SUFFIX=B; agent_key_prepare agent-one; unset FAKE_SUFFIX
[ "$(verbs)" = "revoke issue " ] && keyis B && ok "a new session under the name: the launch revokes the old key, then issues" || bad "new holder: '$(verbs)'"
: > "$SSHLOG"; agent_key_prepare agent-one; [ -z "$(verbs)" ] && ok "and keeps the new one from then on" || bad "after replace: $(verbs)"

registry "$(row $B agent-one retired 2)" "$(row $C agent-one live 3)"
: > "$SSHLOG"; FAKE_REVOKE_FAIL=1 FAKE_SUFFIX=C "$SALA" agent-key ensure agent-one >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && keyis C && ok "a failed revoke does not stop the new key" || bad "revoke fails: rc=$rc '$(verbs)'"

registry "$(row $C agent-one retired 3)" "$(row $A agent-one live 4)"
export FAKE_SSH_FAIL=1; : > "$SALA_LANE_LOG"
r=$(resume_cmd "$UX" agent-one); rc=$?; unset FAKE_SSH_FAIL
[ "$rc" = 0 ] && [ "$(grep -c -- '--mcp-config' <<< "$r")" = 0 ] && [ ! -e "$KD/agent-one.key" ] && ok "the server unreachable: the session starts without a key, the old one is gone" || bad "unreachable: rc=$rc $(ls "$KD")"
: > "$SSHLOG"; FAKE_SUFFIX=A2 "$SALA" agent-key ensure agent-one >/dev/null 2>&1
keyis A2 && ok "the next launch gets its own key" || bad "after unreachable: $(verbs)"

rm -f "${KD:?}/agent-one.owner"
: > "$SSHLOG"; FAKE_SUFFIX=A3 "$SALA" agent-key ensure agent-one >/dev/null 2>&1
[ "$(verbs)" = "revoke issue " ] && keyis A3 && ok "a key with no recorded session is replaced" || bad "no owner: '$(verbs)'"

echo "== rename: the renamed session never reads the key of the next holder of its old name"
registry "$(row $A agent-two live 4 agent-one)"
hdr $A && ok "renamed, the old name still free: its running pane still gets its own key" || bad "renamed session refused"
registry "$(row $A agent-two live 4 agent-one)" "$(row $B agent-one live 5)" "$(row $C agent-other live 3)"
FAKE_SUFFIX=B2 "$SALA" agent-key ensure agent-one >/dev/null 2>&1
keyis B2 && ok "the new holder of the old name gets its own key" || bad "rename replace"
hdr $A; rc=$?; [ "$rc" = 1 ] && ok "header refuses the renamed session" || bad "header gave the renamed session the new key: rc=$rc"
hdr $B && hdr "" && hdr $C && ok "header answers the holder, a pane with no id and an id that never had the name" || bad "header refused the holder"
"$SALA" agent-key revoke agent-one >/dev/null 2>&1
[ -z "$(ls "$KD" | grep -v '\.lock$')" ] && ok "revoke removes every file of the key" || bad "left: $(ls "$KD")"

echo "== the issue command names the session, so the board host need not wait for the published registry"
U=00000000-0000-4000-8000-00000000000a
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $U agent-one live 6)"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1
grep -q "board-host.example.test export STACKSHOT_KEY_MARK=ordinary; export STACKSHOT_KEY_SESSION=$U; cd /srv/example .* issue agent-one " "$SSHLOG" && ok "issue carries the session id" || bad "no session id: $(cat "$SSHLOG")"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row 'x; false' agent-one live 6)"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1
grep -q 'board-host.example.test export STACKSHOT_KEY_MARK=ordinary; cd /srv/example .* issue agent-one ' "$SSHLOG" && ok "an id that is no session id is not put in the command" || bad "bad id: $(cat "$SSHLOG")"

echo "== the issue command marks which kind of key it asks for, inside the command the board host runs"
# the far side: a fake ssh that runs the remote command in an empty environment, as ssh forwards none of this machine's variables
mkdir -p "$HOME/far"
printf '#!/bin/sh\nfor a; do c=$a; done\nexec env -i PATH="%s/far:/usr/bin:/bin" /bin/sh -c "$c"\n' "$HOME" > "$HOME/far/ssh"
printf '#!/bin/sh\nprintf %%s "${STACKSHOT_KEY_MARK-unset}" > %s/far/mark\necho ssk_FAKEFAKEFAKE\n' "$HOME" > "$HOME/far/far-issue"
chmod +x "$HOME/far/ssh" "$HOME/far/far-issue"
echo "SALA_AGENT_KEY_ISSUE_CMD='far-issue {agent}'" >> "$SALA_CONFIG"
for id in $U 'x; false'; do
    rm -rf "${KD:?}" "$HOME/far/mark"; registry "$(row "$id" agent-one live 6)"
    env -u STACKSHOT_KEY_MARK PATH="$HOME/far:$PATH" "$SALA" agent-key ensure agent-one >/dev/null 2>&1
    got=$(cat "$HOME/far/mark" 2>/dev/null)
    [ "$got" = ordinary ] && ok "the board host's issue command sees the mark (session $id)" || bad "mark on the board host: '$got' (session $id)"
done

[ "$fail" = 0 ] && echo "agentkey: pass" || echo "agentkey: FAIL"
exit $fail
