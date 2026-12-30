#!/usr/bin/env bash
# A pane's own stackshot agent key (lib/agent_key.py, lib/agent-key.sh, common.sh "agent keys", docs/agent-keys.md).
# Everything runs with a fake `ssh` first on PATH (it logs its arguments and prints a FAKE key; the real issue and revoke are never run) in a temporary
# HOME with a temporary config. The fake key is looked for in every output, log and argument the suite kept: it is only ever in the key file and in `header`'s output.
#   by id         the files are named by the session's registry id; files named by a session name are moved there (0600); an unreadable registry refuses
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
row() {  # <id> <name> <state> <created day> [alias] → one registry row
    printf '"%s":{"id":"%s","name":"%s","state":"%s","created":"2026-01-0%sT00:00:00Z","aliases":[%s],"transcripts":[]}' "$1" "$1" "$2" "$3" "$4" "${5:+\"$5\"}"
}
registry() { local IFS=,; printf '{"schema":1,"sessions":{%s}}\n' "$*" > "$SALA_STATE_DIR/sessions.json"; }
ONE=$(uuid 1); TWO=$(uuid 2); OTHER=$(uuid 3)
mkdir -p "$SALA_STATE_DIR"
registry "$(row "$ONE" agent-one live 1)" "$(row "$TWO" agent-two live 1)" "$(row "$OTHER" agent-other live 1)" "$(row "$(uuid 4)" no-such-agent live 1)"
kept() { local f; for f in "$KD"/*; do if [[ -e $f && $f != *.lock ]]; then echo "${f##*/}"; fi; done; }   # the key folder's files, locks aside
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
[ "$(mode "$KD/alpha-$ONE.key")" = 600 ] && ok "key file 0600" || bad "key mode $(mode "$KD/alpha-$ONE.key")"
[ "$(mode "$KD/alpha-$ONE.mcp.json")" = 600 ] && ok "config file 0600" || bad "config mode"
[ "$(tr -d '\n' < "$KD/alpha-$ONE.key")" = "$FAKEKEY" ] && ok "the file holds the key" || bad "key file content"
! grep -qF "$FAKEKEY" <<< "$out" && ok "the key is not in ensure's output" || bad "key in ensure output"
! leak "$KD/alpha-$ONE.mcp.json" "$SSHLOG" && ok "the key is in neither the config file nor the ssh arguments" || bad "key leaked into config or ssh log"
grep -q -e "-o BatchMode=yes.* board-host.example.test export STACKSHOT_KEY_MARK=ordinary; export STACKSHOT_KEY_SESSION=$ONE; cd /srv/example && EXAMPLE_CONFIG=/etc/example/alpha.toml run tools/agent_keys.py issue agent-one --board alpha" "$SSHLOG" && ok "ssh got the template with agent, board and the board's config path" || bad "ssh log: $(cat "$SSHLOG")"
python3 - "$KD/alpha-$ONE.mcp.json" "$SALA" "$ONE" <<'PY' && ok "the config file has the url and the headersHelper command" || bad "config file shape"
import json, sys
d = json.load(open(sys.argv[1]))
s = d["mcpServers"]["stackshot"]
assert list(d) == ["mcpServers"] and set(s) == {"type", "url", "headersHelper"}, s
assert s["type"] == "http" and s["url"] == "https://stackshot.example.test/mcp"
assert s["headersHelper"] == sys.argv[2] + " agent-key header " + sys.argv[3], s["headersHelper"]
PY
out=$("$SALA" agent-key ensure agent-one 2>&1)
[ "$out" = "already there" ] && [ "$(grep -c ' issue ' "$SSHLOG")" = 1 ] && ok "a second ensure: already there, issue not called again" || bad "second ensure: '$out' issues=$(grep -c ' issue ' "$SSHLOG")"
! grep -qF "$FAKEKEY" <<< "$out" && ok "nor in the second ensure" || bad "key in second ensure"
[ "$("$SALA" agent-key path agent-one)" = "$KD/alpha-$ONE.mcp.json" ] && ok "path" || bad "path: $("$SALA" agent-key path agent-one)"
writecfg '*'; : > "$SSHLOG"
( for i in 1 2 3 4; do "$SALA" agent-key ensure agent-two >/dev/null 2>&1 & done; wait )
[ "$(grep -c ' issue ' "$SSHLOG")" = 1 ] && ok "four ensures at once issue one key" || bad "concurrent issues: $(grep -c ' issue ' "$SSHLOG")"
"$SALA" agent-key list | tr '\n' ' ' | grep -q '^agent-one agent-two $' && ok "list: names only" || bad "list: $("$SALA" agent-key list)"
! "$SALA" agent-key list | grep -qF "$FAKEKEY" && ok "list shows no key" || bad "list leaked"
ls "$KD" | grep -q tmp && bad "a temporary file is left in $KD" || ok "no temporary file left"

echo "== ensure that fails: nothing is kept, no key text in the message"
FAKE_SSH_FAIL=1 "$SALA" agent-key ensure agent-other >"$HOME/o.txt" 2>&1; rc=$?
[ "$rc" = 1 ] && grep -q 'issue failed (exit 255): Permission denied' "$HOME/o.txt" && ok "a failed ssh: exit 1 and a short text" || bad "failed ensure: rc=$rc $(cat "$HOME/o.txt")"
[ ! -e "$KD/$OTHER.key" ] && [[ $(kept) != *"$OTHER"* ]] && ok "no key file, no leftover" || bad "files after a failed issue: $(ls "$KD")"
"$SALA" agent-key ensure no-such-agent >"$HOME/o.txt" 2>&1; rc=$?
[ "$rc" = 1 ] && grep -q 'roster does not place' "$HOME/o.txt" && ok "an agent the roster has no board for: refused" || bad "no board: rc=$rc $(cat "$HOME/o.txt")"
"$SALA" agent-key ensure agent-other >/dev/null 2>&1
grep -q 'EXAMPLE_CONFIG=/etc/example/beta.toml.*issue agent-other --board beta' "$SSHLOG" && ok "another board's agent takes its own board and config path" || bad "beta ssh line"

agent_key_file_of() { ( . "$ROOT/lib/common.sh"; agent_key_file "$1" ); }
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
[ "$rc" = 1 ] && [ -e "$KD/alpha-$TWO.key" ] && grep -q 'the key file stays' "$HOME/o.txt" && ok "a failed revoke: exit 1, the file stays (a repeat is possible)" || bad "failed revoke: rc=$rc"
out=$("$SALA" agent-key revoke agent-two 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -e "$KD/alpha-$TWO.key" ] && [ ! -e "$KD/alpha-$TWO.mcp.json" ] && ok "revoke: the key and config files are gone" || bad "revoke: rc=$rc $out $(ls "$KD")"
grep -q 'revoke agent-two' "$SSHLOG" && ok "the ssh call was the revoke command" || bad "ssh log: $(cat "$SSHLOG")"
: > "$SSHLOG"; out=$("$SALA" agent-key revoke agent-two 2>&1); rc=$?
[ "$rc" = 0 ] && [ ! -s "$SSHLOG" ] && ok "a missing key is fine: exit 0, no ssh call" || bad "second revoke: rc=$rc"
rm -f "$KD/$OTHER.key" "$KD/$OTHER.mcp.json" "$KD/$OTHER.board" "$KD/$OTHER.agent"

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
F="$KD/alpha-$ONE.mcp.json"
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
[ "$rc" = 0 ] && grep -q 'revoke agent-one' "$SSHLOG" && [ ! -e "$KD/alpha-$ONE.key" ] && ok "agent_key_drop: the revoke ran and the files are gone" || bad "drop: rc=$rc $(ls "$KD" 2>&1)"
agent_key_prepare agent-one; : > "$SALA_LANE_LOG"; : > "$SSHLOG"
FAKE_SSH_FAIL=1 agent_key_drop agent-one; rc=$?
[ "$rc" = 0 ] && [ -e "$KD/alpha-$ONE.key" ] && grep -q 'agent-key	agent-one	revoke failed' "$SALA_LANE_LOG" && ok "a failed revoke: rc 0, one log line, the file stays" || bad "failed drop: rc=$rc"
: > "$SSHLOG"; agent_key_drop never-had-a-key; [ ! -s "$SSHLOG" ] && ok "a session with no key: no call" || bad "drop with no key called ssh"
grep -q '^agent_key_drop "\$akid" "\$name"' "$LIB_RETIRE" && ok "lib/retire.sh calls agent_key_drop after the pane is closed" || bad "retire.sh does not call agent_key_drop"
grep -q 'agent_key_prepare "\$NAME"' "$LIB_SPAWN" && grep -q 'lane_args "\$LANE" "\$NAME"' "$LIB_SPAWN" && ok "lib/spawn.sh prepares the key and passes the session to lane_args" || bad "spawn.sh wiring"
leak "$HOME/.claude" "$SALA_LANE_LOG" && bad "the key is in a log" || ok "the key is in no log"

echo "== a reused name: a key issued to an earlier session is replaced, never handed on"
rm -rf "${KD:?}"; : > "$SSHLOG"; writecfg 'agent-one'; . "$SALA_CONFIG"
A=$(uuid 10); B=$(uuid 11); C=$(uuid 12); D=$(uuid 13)
verbs() { grep -oE ' (issue|revoke) ' "$SSHLOG" | tr -d ' ' | tr '\n' ' '; }
keyis() { local f="$KD/alpha-$1.key"; [ -e "$f" ] || f="$KD/$1.key"; [ "$(cat "$f" 2>/dev/null)" = "ssk_FAKEFAKEFAKE$2" ]; }   # <id, or the name of a placed key> <suffix>
hdr() { SALA_SESSION_ID="$1" "$SALA" agent-key header "$2" 2>/dev/null; }   # <caller's id> <what the config names>

registry "$(row $A agent-one live 1)"
FAKE_SUFFIX=A "$SALA" agent-key ensure agent-one >/dev/null 2>&1
: > "$SSHLOG"; out=$("$SALA" agent-key ensure "$A" 2>&1)
[ "$out" = "already there" ] && [ -z "$(verbs)" ] && keyis $A A && ok "the same session again, named by id: its key stays, no call" || bad "same session: '$out' $(verbs)"

registry "$(row $A agent-one retired 1)" "$(row $B agent-one live 2)"
: > "$SSHLOG"; export FAKE_SUFFIX=B; agent_key_prepare agent-one; unset FAKE_SUFFIX
[ "$(verbs)" = "issue " ] && keyis $B B && [ ! -e "$KD/alpha-$A.key" ] && ok "a new session under the name: the launch issues its own, which replaces the old, then drops the old files" || bad "new holder: '$(verbs)' $(ls "$KD")"
: > "$SSHLOG"; agent_key_prepare agent-one; [ -z "$(verbs)" ] && ok "and keeps the new one from then on" || bad "after replace: $(verbs)"

registry "$(row $B agent-one retired 2)" "$(row $C agent-one live 3)"
echo "agent-one beta" > "$KD/alpha-$B.agent"   # the old one is on another board, where the issue replaces nothing
: > "$SSHLOG"; FAKE_REVOKE_FAIL=1 FAKE_SUFFIX=C "$SALA" agent-key ensure agent-one >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && [ "$(verbs)" = "issue revoke " ] && keyis $C C && ok "a key on another board is revoked after the issue, and a failed revoke does not stop the new key" || bad "revoke fails: rc=$rc '$(verbs)'"

registry "$(row $C agent-one retired 3)" "$(row $D agent-one live 4)"
export FAKE_SSH_FAIL=1; : > "$SALA_LANE_LOG"
r=$(resume_cmd "$UX" agent-one); rc=$?; unset FAKE_SSH_FAIL
[ "$rc" = 0 ] && [ "$(grep -c -- '--mcp-config' <<< "$r")" = 0 ] && [ -e "$KD/alpha-$C.key" ] && [ ! -e "$KD/alpha-$D.key" ] && ok "the server unreachable: the session starts without a key, the old files stay until an issue succeeds" || bad "unreachable: rc=$rc $(ls "$KD")"

echo "== rename: the key follows the session, and a config that still names the session reaches only that session"
rm -rf "${KD:?}"; registry "$(row $A agent-one live 1)"
FAKE_SUFFIX=A "$SALA" agent-key ensure agent-one >/dev/null 2>&1
registry "$(row $A agent-two live 1 agent-one)"
: > "$SSHLOG"
[[ $(hdr $A agent-one) == *FAKEFAKEFAKEA\"* ]] && [[ $(hdr "" "$A") == *FAKEFAKEFAKEA\"* ]] && ok "renamed: its pane still gets its key, by the old name or by id" || bad "renamed session refused"
registry "$(row $A agent-two live 1 agent-one)" "$(row $B agent-one live 5)" "$(row $C agent-other live 3)"
FAKE_SUFFIX=B2 "$SALA" agent-key ensure agent-one >/dev/null 2>&1
keyis $B B2 && ok "the new holder of the old name gets its own key" || bad "rename replace"
[ ! -e "$KD/alpha-$A.key" ] && [ -z "$(hdr $A agent-one)" ] && ok "the renamed session never gets the holder's key" || bad "header gave the renamed session a key"
[[ $(hdr $B agent-one) == *B2* ]] && [ -z "$(hdr "" agent-one)" ] && ok "a name two sessions can claim: only the caller whose own row says which gets a key" || bad "ambiguous name"
"$SALA" agent-key revoke agent-one >/dev/null 2>&1
[ -z "$(kept)" ] && ok "revoke removes every file of the key" || bad "left: $(ls "$KD")"

echo "== files named by a session name are moved to its id, mode 0600, and nobody else's key is taken"
old_files() {  # <name> <owner id or ""> <suffix> → files as the layout before wrote them
    mkdir -p "$KD"; chmod 700 "$KD"
    (umask 077; printf 'ssk_FAKEFAKEFAKE%s\n' "$3" > "$KD/$1.key"; printf '{}\n' > "$KD/$1.mcp.json"; printf 'alpha\n' > "$KD/$1.board"; [ -z "$2" ] || printf '%s\n' "$2" > "$KD/$1.owner")
}
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $A agent-one live 1)"
old_files agent-one $A M; ino=$(stat -c %i "$KD/agent-one.key")
[ "$("$SALA" agent-key list)" = agent-one ] && ok "list says the session's name" || bad "list after move: $("$SALA" agent-key list)"
keyis $A M && [ "$(stat -c %i "$KD/alpha-$A.key")" = "$ino" ] && [ "$(mode "$KD/alpha-$A.key")" = 600 ] && ok "the key file was renamed to the id, not copied, still 0600" || bad "move: $(ls -li "$KD")"
[ ! -e "$KD/agent-one.key" ] && [ ! -e "$KD/agent-one.mcp.json" ] && [ ! -e "$KD/agent-one.owner" ] && [ ! -e "$KD/agent-one.board" ] && grep -q "header $A\"" "$KD/alpha-$A.mcp.json" && ok "nothing is left under the name, the config names the id" || bad "leftovers: $(ls "$KD")"
[[ $(hdr $A agent-one) == *FAKEFAKEFAKEM\"* ]] && ok "a claude started with the old config still gets it" || bad "old config"
[ "$("$SALA" agent-key ensure agent-one 2>&1)" = "already there" ] && [ -z "$(verbs)" ] && ok "no issue, no revoke" || bad "after move: $(verbs)"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $A agent-two live 1 agent-one)" "$(row $B agent-one live 2)"
old_files agent-one $A M; "$SALA" agent-key list >/dev/null
keyis $A M && [ ! -e "$KD/alpha-$B.key" ] && ok "the owner noted decides, not the holder of the name" || bad "owner: $(ls "$KD")"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $B agent-one live 2)"
old_files agent-one "" M
FAKE_SUFFIX=N "$SALA" agent-key ensure agent-one >/dev/null 2>&1
[ "$(verbs)" = "issue " ] && keyis $B N && [ ! -e "$KD/agent-one.key" ] && ok "a key with no recorded session is replaced, never taken over" || bad "no owner: '$(verbs)' $(ls "$KD")"
SALA_AGENT_KEY_PLACED=on; rm -rf "${KD:?}"; old_files agent-one "" P
echo SALA_AGENT_KEY_PLACED=on >> "$SALA_CONFIG"
[ "$("$SALA" agent-key ensure agent-one 2>&1)" = "already there" ] && keyis agent-one P && [ "$(cat "$KD/agent-one.owner")" = "$B" ] && [[ $(hdr $B agent-one) == *FAKEFAKEFAKEP* ]] && ok "a placed key keeps its name and goes to the live session of it" || bad "placed claim: $(ls "$KD")"
registry "$(row $B agent-one retired 2)" "$(row $C agent-one live 3)"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && keyis agent-one P && [ "$(cat "$KD/agent-one.owner")" = "$C" ] && ok "once that session is retired the placed key is the next one's of the name" || bad "placed reuse: rc=$rc $(ls "$KD")"
unset SALA_AGENT_KEY_PLACED; writecfg 'agent-one'; . "$SALA_CONFIG"

echo "== a key placed at the id's own file is that session's"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $B agent-one live 2)"; mkdir -m 700 "$KD"; printf 'ssk_FAKEFAKEFAKEP\n' > "$KD/$B.key"; chmod 600 "$KD/$B.key"
SALA_AGENT_KEY_PLACED=on; echo SALA_AGENT_KEY_PLACED=on >> "$SALA_CONFIG"
out=$("$SALA" agent-key ensure agent-one 2>&1)
[ "$out" = "already there" ] && keyis $B P && [ -e "$KD/$B.mcp.json" ] && [[ $(hdr "" agent-one) == *FAKEFAKEFAKEP* ]] && [ ! -s "$SSHLOG" ] && ok "accepted, nothing issued" || bad "placed by id: $out $(ls "$KD")"
unset SALA_AGENT_KEY_PLACED; writecfg 'agent-one'; . "$SALA_CONFIG"

echo "== every key's files begin with its board, so a rule that matches paths can tell one board's keys from another's"
cp "$SALA_ROSTER_FILE" "$HOME/roster.bak"
printf '{"schema":1,"generated":"%s","board":"alpha","agents":{"agent-one":{"board":"alpha"},"alpha-one":{"board":"alpha"},"agent-other":{"board":"beta"}},"projects":{}}\n' "$(date -u +%FT%TZ)" > "$SALA_ROSTER_FILE"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $A agent-other live 1)"; writecfg '*'; . "$SALA_CONFIG"
FAKE_SUFFIX=O "$SALA" agent-key ensure agent-other >/dev/null 2>&1
others() { find "$KD" -mindepth 1 -name "*$1*" ! -name '*.lock' ! -name "$2-*" -printf '%f '; }   # <id> <board> → files of the id that lack the board's prefix
[ -s "$KD/beta-$A.key" ] && [ -z "$(others $A beta)" ] && [[ $("$SALA" agent-key path agent-other) == */beta-$A.mcp.json ]] && ok "issued as <board>-<id>.*" || bad "prefix: $(ls "$KD")"
[ "$(agent_key_file_of agent-other)" = "$KD/beta-$A.mcp.json" ] && ok "the launch line's file is the prefixed one" || bad "shell file: $(agent_key_file_of agent-other)"
rm -rf "${KD:?}"; registry "$(row $A agent-other live 1)"; old_files agent-other $A M; printf 'beta\n' > "$KD/agent-other.board"; "$SALA" agent-key list >/dev/null
[ -s "$KD/beta-$A.key" ] && [ -z "$(others $A beta)" ] && ok "a moved key takes the board of its board file" || bad "migrated prefix: $(ls "$KD")"

echo "== a newer key under the id is never overwritten by an older one under a name"
rm -rf "${KD:?}"; registry "$(row $A agent-one live 1)"; old_files agent-one $A OLD; touch -d '2 hours ago' "$KD/agent-one.key"
(umask 077; printf 'ssk_FAKEFAKEFAKENEW\n' > "$KD/alpha-$A.key"; printf 'agent-one alpha\n' > "$KD/alpha-$A.agent")
"$SALA" agent-key list >/dev/null
keyis $A NEW && [ ! -e "$KD/agent-one.key" ] && ok "the newer key stays, the older files go" || bad "older over newer: $(ls "$KD")"

echo "== unmigrate puts the files back under names for a rollback, and migrate moves them to ids again"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $A agent-one live 1)"; writecfg '*'; . "$SALA_CONFIG"
FAKE_SUFFIX=U "$SALA" agent-key ensure agent-one >/dev/null 2>&1
before=$(ls "$KD"); out=$("$SALA" agent-key unmigrate --dry-run 2>&1)
[[ $out == "would move alpha-$A -> agent-one (linked)" ]] && [ "$(ls "$KD")" = "$before" ] && ok "a dry run says what would move and writes nothing" || bad "dry: $out"
"$SALA" agent-key unmigrate >/dev/null 2>&1
[ -L "$KD/agent-one.key" ] && [ "$(cat "$KD/agent-one.key")" = ssk_FAKEFAKEFAKEU ] && [ "$(cat "$KD/agent-one.owner")" = $A ] && [ -z "$(find "$KD" -type f -name 'agent-one.*')" ] \
    && ok "a name without the board's prefix gets links, no file of its own" || bad "unmigrate: $(ls -l "$KD")"
"$SALA" agent-key list >/dev/null; [ -L "$KD/agent-one.key" ] && [[ $(hdr $A agent-one) == *FAKEFAKEFAKEU* ]] && ! "$SALA" agent-key ensure agent-one >/dev/null 2>&1 && ok "nothing moves back or is issued meanwhile; the old config still gets the key" || bad "marker: $(ls -l "$KD")"
"$SALA" agent-key migrate >/dev/null 2>&1
[ ! -e "$KD/agent-one.key" ] && [ ! -L "$KD/agent-one.key" ] && keyis $A U && [ -z "$(find "$KD" -name '*agent-one*')" ] && ok "migrate takes the links away, the key never moved" || bad "re-migrate: $(ls -l "$KD")"
rm -rf "${KD:?}"; registry "$(row $A alpha-one live 1)"; FAKE_SUFFIX=V "$SALA" agent-key ensure alpha-one >/dev/null 2>&1; "$SALA" agent-key unmigrate >/dev/null 2>&1
[ -f "$KD/alpha-one.key" ] && [ ! -L "$KD/alpha-one.key" ] && [ ! -e "$KD/alpha-$A.key" ] && [ "$(mode "$KD/alpha-one.key")" = 600 ] && ok "a name that begins with the prefix is renamed back" || bad "rename back: $(ls -l "$KD")"
"$SALA" agent-key migrate >/dev/null 2>&1; keyis $A V && [ ! -e "$KD/alpha-one.key" ] && ok "and moves to its id again" || bad "again: $(ls "$KD")"
cp "$HOME/roster.bak" "$SALA_ROSTER_FILE"; writecfg 'agent-one'; . "$SALA_CONFIG"

echo "== a registry that cannot be read refuses (off: all but revoke)"
rm -rf "${KD:?}"; : > "$SSHLOG"; old_files agent-one $A M
for broken in missing garbage off; do
    rm -f "$SALA_STATE_DIR/sessions.json"; sw="write"
    case $broken in garbage) echo '{' > "$SALA_STATE_DIR/sessions.json" ;; off) registry "$(row $A agent-one live 1)"; sw=off ;; esac
    out="$(SALA_SESSIONS=$sw "$SALA" agent-key header agent-one 2>/dev/null)"; r1=$?
    SALA_SESSIONS=$sw "$SALA" agent-key ensure agent-one >/dev/null 2>&1; r2=$?
    if [ $broken = off ]; then
        [ -z "$out" ] && [ "$r1$r2" = 11 ] && [ -e "$KD/agent-one.key" ] && [ ! -s "$SSHLOG" ] && ok "registry off: header and ensure refuse, nothing moves" || bad "registry off: $r1$r2 $(ls "$KD")"
        SALA_SESSIONS=off "$SALA" agent-key revoke agent-one >/dev/null 2>&1; r3=$?
        [ "$r3" = 0 ] && [ ! -e "$KD/agent-one.key" ] && grep -q 'revoke agent-one' "$SSHLOG" && ok "registry off: revoke still removes the key" || bad "off revoke: $r3 $(ls "$KD")"
        continue
    fi
    SALA_SESSIONS=$sw "$SALA" agent-key revoke agent-one >/dev/null 2>&1; r3=$?
    [ -z "$out" ] && [ "$r1$r2$r3" = 111 ] && [ -e "$KD/agent-one.key" ] && [ ! -s "$SSHLOG" ] && ok "registry $broken: header, ensure and revoke refuse, nothing moves" || bad "registry $broken: $r1$r2$r3 $(ls "$KD")"
done

echo "== an adopted session: its claude name differs from its tmux name, which sala calls it by"
adopted() { printf '{"schema":1,"sessions":{"%s":{"id":"%s","name":"claude label","pane":"agent-one","state":"live","created":"2026","aliases":[],"transcripts":[]}}}\n' "$A" "$A" > "$SALA_STATE_DIR/sessions.json"; }
rm -rf "${KD:?}"; : > "$SSHLOG"; adopted
"$SALA" agent-key ensure agent-one >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && [ -e "$KD/alpha-$A.key" ] && grep -q 'issue agent-one ' "$SSHLOG" && ok "ensure by the tmux name issues under it" || bad "adopted ensure: rc=$rc $(cat "$SSHLOG")"
[[ $(hdr "" agent-one) == *FAKEFAKEFAKE* ]] && ok "and header gives it" || bad "adopted header"
[ -z "$("$SALA" agent-key orphans 2>&1)" ] && ok "and it is no orphan" || bad "adopted orphan: $("$SALA" agent-key orphans 2>&1)"
[ "$(agent_key_id agent-one)" = "$A" ] && ok "sala's launch and retire find its id" || bad "adopted id: '$(agent_key_id agent-one)'"
: > "$SSHLOG"; agent_key_drop "$(agent_key_id agent-one || echo agent-one)" agent-one
[ ! -e "$KD/alpha-$A.key" ] && grep -q 'revoke agent-one' "$SSHLOG" && ok "retire revokes it" || bad "adopted retire: $(ls "$KD") $(cat "$SSHLOG")"

echo "== a placed key whose noted owner is retired goes to the live session of the name"
rm -rf "${KD:?}"; registry "$(row $A agent-one retired 1)" "$(row $B agent-one live 2)"; old_files agent-one $A P
SALA_AGENT_KEY_PLACED=on; echo SALA_AGENT_KEY_PLACED=on >> "$SALA_CONFIG"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1
keyis agent-one P && [ "$(cat "$KD/agent-one.owner")" = "$B" ] && ok "the live session has it" || bad "stale owner: $(ls "$KD")"
unset SALA_AGENT_KEY_PLACED; writecfg 'agent-one'; . "$SALA_CONFIG"

echo "== a claude from before with no SALA_SESSION_ID, on a name a renamed session once had: its tmux session says which row it is"
rm -rf "${KD:?}"; registry "$(row $B agent-one live 2)"; FAKE_SUFFIX=B "$SALA" agent-key ensure agent-one >/dev/null 2>&1
registry "$(row $A agent-two live 1 agent-one)" "$(row $B agent-one live 2)"
mkdir -p "$HOME/faketmux"; printf '#!/bin/sh\necho agent-one\n' > "$HOME/faketmux/tmux"; chmod +x "$HOME/faketmux/tmux"
out=$(env -u SALA_SESSION_ID TMUX=/nowhere,1,0 TMUX_PANE=%1 PATH="$HOME/faketmux:$PATH" bash -c 'unset -f tmux; exec "$0" agent-key header agent-one' "$SALA" 2>&1)
[[ $out == *FAKEFAKEFAKEB* ]] && ok "it gets its own key" || bad "no SALA_SESSION_ID: $out"

echo "== an issue cut off before .agent is written: neither orphans nor revoke of the earlier name deletes the new key"
rm -rf "${KD:?}"; registry "$(row $A agent-one live 1)"; "$SALA" agent-key ensure agent-one >/dev/null 2>&1
registry "$(row $A agent-two live 1 agent-one)"; writecfg '*'; . "$SALA_CONFIG"
( set -a; . "$SALA_CONFIG"; FAKE_SUFFIX=NEW exec python3 -c 'import os, sys
sys.path.insert(0, sys.argv[1]); import agent_key
agent_key.write_agent = lambda *a, **k: os._exit(9)
agent_key.main(["ensure", "agent-two"])' "$ROOT/lib" ) >/dev/null 2>&1; rc=$?
[ "$rc" = 9 ] && keyis $A NEW && ok "cut off with the new key in place" || bad "cut: rc=$rc"
: > "$SSHLOG"; for n in $("$SALA" agent-key orphans 2>/dev/null); do "$SALA" agent-key revoke "$n" >/dev/null 2>&1; done
keyis $A NEW && ! grep -q 'revoke agent-two' "$SSHLOG" && ok "the new key stays" || bad "cut then orphans: $(ls "$KD") $(cat "$SSHLOG")"
"$SALA" agent-key ensure agent-two >/dev/null 2>&1
[ "$("$SALA" agent-key ensure agent-two 2>&1)" = "already there" ] && [ ! -e "$KD/alpha-$A.pending" ] && ok "the next ensure finishes it" || bad "after cut: $(ls "$KD")"
writecfg 'agent-one'; . "$SALA_CONFIG"

echo "== the issue command names the session, so the board host need not wait for the published registry"
U=00000000-0000-4000-8000-00000000000a
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row $U agent-one live 6)"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1
grep -q "board-host.example.test export STACKSHOT_KEY_MARK=ordinary; export STACKSHOT_KEY_SESSION=$U; cd /srv/example .* issue agent-one " "$SSHLOG" && ok "issue carries the session id" || bad "no session id: $(cat "$SSHLOG")"
rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$(row 'x; false' agent-one live 6)"
"$SALA" agent-key ensure agent-one >/dev/null 2>&1
[ ! -s "$SSHLOG" ] && [ -z "$(kept)" ] && ok "an id that is no session id names no file and reaches no command" || bad "bad id: $(cat "$SSHLOG") $(ls "$KD")"

echo "== the issue command marks which kind of key it asks for, inside the command the board host runs"
# the far side: a fake ssh that runs the remote command in an empty environment, as ssh forwards none of this machine's variables
mkdir -p "$HOME/far"
printf '#!/bin/sh\nfor a; do c=$a; done\nexec env -i PATH="%s/far:/usr/bin:/bin" /bin/sh -c "$c"\n' "$HOME" > "$HOME/far/ssh"
printf '#!/bin/sh\nprintf %%s "${STACKSHOT_KEY_MARK-unset}" > %s/far/mark\necho ssk_FAKEFAKEFAKE\n' "$HOME" > "$HOME/far/far-issue"
chmod +x "$HOME/far/ssh" "$HOME/far/far-issue"
echo "SALA_AGENT_KEY_ISSUE_CMD='far-issue {agent}'" >> "$SALA_CONFIG"
for id in $U; do
    rm -rf "${KD:?}" "$HOME/far/mark"; registry "$(row "$id" agent-one live 6)"
    env -u STACKSHOT_KEY_MARK PATH="$HOME/far:$PATH" "$SALA" agent-key ensure agent-one >/dev/null 2>&1
    got=$(cat "$HOME/far/mark" 2>/dev/null)
    [ "$got" = ordinary ] && ok "the board host's issue command sees the mark (session $id)" || bad "mark on the board host: '$got' (session $id)"
done

echo "== retire: an old name-keyed key with no owner note is revoked and removed, never another session's"
writecfg 'agent-one'; . "$SALA_CONFIG"
loose() {  # <owner id or ""> <registry rows…> → a name-keyed key of agent-one, then a retire of $A
    local o=$1; shift; rm -rf "${KD:?}"; : > "$SSHLOG"; registry "$@"; old_files agent-one "$o" M
}
gone() { [ -z "$(kept)" ] && grep -q 'revoke agent-one' "$SSHLOG"; }
left() { [ -e "$KD/agent-one.key" ] && [ -e "$KD/agent-one.board" ] && ! grep -q ' revoke ' "$SSHLOG"; }
for st in live retired; do
    loose "" "$(row $A agent-one $st 1)"; agent_key_drop $A agent-one
    gone && ok "its own name's key ($st row): revoked, every file gone" || bad "loose $st: $(ls "$KD") $(cat "$SSHLOG")"
done
loose "" "$(row $A agent-one retired 3)" "$(row $B agent-one retired 1)"; agent_key_drop $A agent-one
gone && ok "a key issued since this session began, the name once another's: revoked" || bad "reused, newer key: $(ls "$KD")"
loose "" "$(row $A agent-one retired 3)" "$(row $B agent-one retired 1)"; touch -d 2026-01-02T00:00:00Z "$KD/agent-one.key"; agent_key_drop $A agent-one
left && ok "a key older than this session, the name once another's: left" || bad "reused, older key: $(ls "$KD") $(cat "$SSHLOG")"
loose "" "$(row $A agent-one retired 1)" "$(row $B agent-one live 2)"; agent_key_drop $A agent-one
left && ok "another session goes by the name now: left" || bad "name taken: $(ls "$KD") $(cat "$SSHLOG")"
loose "" "$(row $A agent-one retired 1)" "$(row $B agent-two live 1 agent-one)"; agent_key_drop $A agent-one
left && ok "a session renamed away from the name: left" || bad "renamed away: $(ls "$KD") $(cat "$SSHLOG")"
loose $C "$(row $A agent-one retired 1)"; agent_key_drop $A agent-one
[ -e "$KD/alpha-$C.key" ] && ! grep -q ' revoke ' "$SSHLOG" && ok "a key noted as another session's: moved to that id, not revoked" || bad "owner: $(ls "$KD") $(cat "$SSHLOG")"
loose "" "$(row $A agent-one retired 1)"; printf 'beta\n' > "$KD/agent-one.board"; agent_key_drop $A agent-one
left && ok "a key of another board than the session's: left" || bad "board: $(ls "$KD") $(cat "$SSHLOG")"
loose "" "$(row $A agent-two retired 1)"; agent_key_drop $A agent-two
left && ok "a key under a name the session does not go by: left" || bad "other name: $(ls "$KD") $(cat "$SSHLOG")"
loose "" "$(row $A agent-one retired 1)"; mkdir -p "$HOME/fleet/far"
printf '{"schema":1,"sessions":{%s}}\n' "$(row $B agent-one live 1)" > "$HOME/fleet/far/sessions.json"
SALA_HEARTBEAT_STATE_DIR="$HOME/fleet" agent_key_drop $A agent-one
left && ok "another machine runs a session of the name: left" || bad "fleet: $(ls "$KD") $(cat "$SSHLOG")"
loose "" "$(row $A agent-one retired 1)"; SALA_AGENT_KEY_PLACED=on; echo SALA_AGENT_KEY_PLACED=on >> "$SALA_CONFIG"; agent_key_drop $A agent-one
left && ok "a placed key: left" || bad "placed: $(ls "$KD") $(cat "$SSHLOG")"
unset SALA_AGENT_KEY_PLACED; writecfg 'agent-one'; . "$SALA_CONFIG"
loose "" "$(row $A agent-one live 1)"; "$SALA" agent-key list >/dev/null; printf '%s\n' $A > "$KD/agent-one.owner"
"$SALA" agent-key unmigrate >/dev/null 2>&1; registry "$(row $A agent-one retired 1)"; agent_key_drop $A agent-one
[ ! -e "$KD/agent-one.key" ] && grep -q 'revoke agent-one' "$SSHLOG" && ok "a key put back under its name (unmigrate) is revoked on retire" || bad "unmigrated: $(ls "$KD") $(cat "$SSHLOG")"

[ "$fail" = 0 ] && echo "agentkey: pass" || echo "agentkey: FAIL"
exit $fail
