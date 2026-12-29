#!/usr/bin/env bash
# A rename and the pane's agent key (lib/watch.sh agent_key_tick, docs/agent-keys.md). A `sala rename` and a hand /rename, then `sala watch` ticks: the pane
# moves to a key of its new name (issued first, relaunched only when idle, the old one revoked after), and a key is revoked only on evidence from this machine that its session was renamed.
# A fake `ssh` stands for the key service (it logs its arguments and prints a FAKE key; the real issue and revoke are never run). Isolated HOME, a private tmux
# socket, the compiled fake claude (tests/fake-claude.c).
# Usage: bash tests/agentkey-rename.sh   (exit 0 = pass; ~40 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_POST_RECYCLE_CMD SALA_RECYCLE SALA_RETRY_WORKER SALA_NO_RELAUNCH SALA_CHAT_SESSION
unset ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS CLAUDE_CONFIG_DIR SALA_LANE_API_KEY_FILE SALA_LANE_API_WORKSPACE_FILE SALA_LANE_API_MCP_CONFIG
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
export HOME; HOME=$(mktemp -d "${TMPDIR:-/tmp}/sala-agentkey-rename.XXXXXX")
exec 8< "$HOME"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
FBIN="$HOME/.local/share/claude/versions/9.9.9"
SOCK="sala-agentkey-rename-$$"; T="tmux -L $SOCK -f /dev/null"
cleanup() {
    local f; for f in "$HOME"/.claude/salamander-retry*.pid; do [ -s "$f" ] && kill "$(<"$f")" 2>/dev/null; done
    $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1
    [ -x "$FBIN" ] && kill_fake_claude "$FBIN"
    rm -rf "$HOME" 2>/dev/null; true
}; trap cleanup EXIT
as_op_unit
mkdir -p "$HOME/bin" "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/.local/share/claude/versions"
touch "$HOME/.claude/salamander-rc.stopped"
fake_claude "$FBIN" || exit 1
ln -s "$FBIN" "$HOME/.local/bin/claude"
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/systemd-run"; chmod +x "$HOME/.local/bin/systemd-run"   # watch launches nothing
cat > "$HOME/bin/ssh" <<'EOF'
#!/bin/sh
echo "$*" >> "$SSHLOG"
[ "${FAKE_SSH_FAIL:-}" = 1 ] && { echo "Permission denied (fake)" >&2; exit 255; }
case "$*" in *" issue "*) echo "ssk_FAKEFAKEFAKE" ;; esac
EOF
chmod +x "$HOME/bin/ssh"
export PATH="$HOME/bin:$HOME/.local/bin:$PATH" SSHLOG="$HOME/ssh.log" FAKE_LOG="$HOME/fake.log" FAKE_TYPED_LOG="$HOME/typed.log"
export SALA_CONFIG="$HOME/config" SALA_ROOT="$ROOT" SALA_BIN="$ROOT/bin/salamander" SALA_TZ=Etc/UTC SALA_ROSTER_FILE="$HOME/roster.json"
export SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off SALA_AGENT_CHECK=off SALA_RECORD_LIVE=off SALA_NOTIFY_CMD="cat >> $HOME/posts.txt"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
SALA="$ROOT/bin/salamander"; KD="$HOME/.local/state/salamander/agent-keys"; FLEET="$HOME/fleet"
cat > "$SALA_CONFIG" <<EOF
SALA_AGENT_KEY_MCP_URL=https://stackshot.example.test/mcp
SALA_AGENT_KEY_PANES='*'
SALA_AGENT_KEY_BOARD_HOST=board-host.example.test
SALA_AGENT_KEY_ISSUE_CMD='run tools/agent_keys.py issue {agent} --board {board}'
SALA_AGENT_KEY_REVOKE_CMD='run tools/agent_keys.py revoke {agent}'
SALA_AGENT_KEY_RETRY=0
SALA_HEARTBEAT_STATE_DIR=$FLEET
SALA_HEARTBEAT_LETTER=a
EOF
printf '{"schema":1,"generated":"%s","board":"alpha","agents":{%s},"projects":{}}\n' "$(date -u +%FT%TZ)" \
    "$(for n in queued-old queued-new hand-old hand-new gone-agent far-agent earlier-name; do printf '"%s":{"board":"alpha"},' "$n"; done | sed 's/,$//')" > "$SALA_ROSTER_FILE"
. "$LIB_COMMON"
fail=0
pane_args() { local p; p=$(claude_pid_under "$(tmux display -p -t "=$1:" '#{pane_pid}')"); [ -n "$p" ] && tr '\0' ' ' < "/proc/$p/cmdline"; }
on_key() { [[ "$(pane_args "$1") " == *"--mcp-config $(kf "$2").mcp.json "* ]]; }   # <session> <first name of the session whose file it is>
issued() { local n; read -r n _ < "$(kf "$1").agent" 2>/dev/null; [ "$n" = "$2" ]; }   # <first name> <name> → the key is now one issued under <name>
asked() { grep -cE " $1 $2( |\$)" "$SSHLOG" 2>/dev/null; }                    # <issue|revoke> <name> → how many times
line_of() { grep -nE " $1 $2( |\$)" "$SSHLOG" | head -1 | cut -d: -f1; }
row() {  # <session> <field> <value> → one field of the fake claude's registry row, written as the CLI would
    local p; p=$(claude_pid_under "$(tmux display -p -t "=$1:" '#{pane_pid}')")
    python3 -I -c 'import json,sys
d=json.load(open(sys.argv[1])); d[sys.argv[2]]=sys.argv[3]; d["statusUpdatedAt"]-=1000; json.dump(d,open(sys.argv[1],"w"),separators=(",",":"))' "$HOME/.claude/sessions/$p.json" "$2" "$3"
}
declare -A ID
kf() { printf '%s/alpha-%s' "$KD" "${ID[$1]}"; }   # <the session's first name> → its files' stem
mk() {  # <session> <n> → a pane launched as sala launches one with a key, and in the pane map
    ID[$1]=$(sessions_prepare "$1" "$1" "$HOME")
    "$SALA" agent-key ensure "$1" >/dev/null 2>&1
    tmux new-session -d -s "$1" -c "$HOME" -e FAKE_SESSION_ID="$(uuid "$2")" -e FAKE_STARTED_AT="$(($(date +%s) - 300))" -e FAKE_NAME="$1" -e FAKE_LOG="$FAKE_LOG" -e FAKE_TYPED_LOG="$FAKE_TYPED_LOG"
    tmux send-keys -t "=$1:" "claude --mcp-config $(kf "$1").mcp.json" Enter
}

echo "== setup: two panes, each on the key of its name"
mk queued-old 1; mk hand-old 2; fake_up queued-old hand-old
"$SALA" adopt queued-old >/dev/null 2>&1; "$SALA" adopt hand-old >/dev/null 2>&1
on_key queued-old queued-old && on_key hand-old hand-old && issued queued-old queued-old && ok "both run on their own key" || bad "setup: $(pane_args queued-old) / $(pane_args hand-old)"
# each claude has its new name, as after a /rename typed in it: `sala rename` brings the records of one in line, the tick's sync those of the other
row hand-old nameSource user; row hand-old name hand-new
row queued-old nameSource user; row queued-old name queued-new
out=$("$SALA" rename queued-old queued-new 2>&1) || bad "rename: $out"
: > "$SSHLOG"; row queued-new status busy

echo "== the key service fails: the panes stay on the old keys, nothing is revoked"
FAKE_SSH_FAIL=1 "$SALA" watch >/dev/null 2>&1
[ "$(asked issue queued-new)" -ge 1 ] && ok "a key for the new name was asked for" || bad "no issue for queued-new: $(cat "$SSHLOG")"
on_key queued-new queued-old && [ -e "$(kf queued-old).key" ] && issued queued-old queued-old && [ "$(asked revoke queued-old)" = 0 ] && ok "still on the old key, which is kept" || bad "after a failed issue: $(pane_args queued-new)"
tmux has-session -t "=hand-new:" 2>/dev/null && ok "the tick followed the hand rename" || bad "hand rename not followed"

echo "== a busy pane: its new key is made, it is not relaunched, the old key stays"
"$SALA" watch >/dev/null 2>&1
issued queued-old queued-new && ok "the session has a key of its new name, in its own file" || bad "no key for queued-new"
on_key queued-new queued-old && [ -e "$(kf queued-old).key" ] && [ "$(asked revoke queued-old)" = 0 ] && ok "busy: untouched" || bad "busy pane: $(pane_args queued-new)"

echo "== the freed name is taken again while the renamed pane is busy: its key is neither replaced nor revoked"
REG="$HOME/.local/state/salamander/sessions.json"; cp "$REG" "$HOME/sessions.bak"
python3 -I -c 'import json,sys
d=json.load(open(sys.argv[1])); d["sessions"]["new-holder"]={"id":"new-holder","name":"queued-old","state":"live","created":"9999"}; json.dump(d,open(sys.argv[1],"w"))' "$REG"
n=$(wc -l < "$SSHLOG")
"$SALA" agent-key ensure queued-old >/dev/null 2>&1; rc1=$?
"$SALA" agent-key revoke queued-old >/dev/null 2>&1; rc2=$?
[ "$rc1" = 3 ] && [ "$rc2" = 3 ] && [ "$(wc -l < "$SSHLOG")" = "$n" ] && [ -e "$(kf queued-old).key" ] && ok "refused, the key stays" || bad "reused name: exit $rc1 $rc2"
cp "$HOME/sessions.bak" "$REG"

echo "== idle: relaunched on the new key, then the old key is revoked"
row queued-new status idle
"$SALA" watch >/dev/null 2>&1; "$SALA" watch >/dev/null 2>&1
for n in queued hand; do
    on_key "$n-new" "$n-old" && issued "$n-old" "$n-new" && ok "$n-new runs on its own key" || bad "$n-new: $(pane_args "$n-new")"
    [ "$(wc -l < "$(kf "$n-old").agent")" = 1 ] && [ "$(asked revoke "$n-old")" = 1 ] && ok "$n-old's key is revoked, once" || bad "$n-old: revokes $(asked revoke "$n-old"), files $(ls "$KD")"
    a=$(line_of issue "$n-new"); b=$(line_of revoke "$n-old"); [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ] && ok "issued before revoked" || bad "order for $n: issue line $a, revoke line $b"
    grep -q "agent-key	$n-new	issued" "$SALA_LANE_LOG" && grep -q "agent-key	$n-new	relaunched" "$SALA_LANE_LOG" && grep -q "agent-key	$n-old	revoked" "$SALA_LANE_LOG" \
        && ok "issue, relaunch and revoke are each logged" || bad "log for $n: $(grep agent-key "$SALA_LANE_LOG")"
done
[ "$(starts "$(uuid 1)")" = 2 ] && ok "the same conversation, relaunched once" || bad "starts: $(starts "$(uuid 1)")"

echo "== keys left behind: revoked on evidence from this machine only"
REG="$HOME/.local/state/salamander/sessions.json"
for n in far-agent gone-agent earlier-name; do ID[$n]=$(sessions_prepare "$n" "$n" "$HOME"); "$SALA" agent-key ensure "$n" >/dev/null 2>&1; done
none() { local o; o=$("$SALA" agent-key orphans 2>&1); [ -z "$o" ] && ok "$1: no orphan" || bad "$1: $o"; }   # <case>
none "the other machine absent"
mkdir -p "$FLEET/b"; echo '{}' > "$FLEET/b/sessions.json"; none "the other machine {}"
mv "$FLEET" "$FLEET.away"; none "no fleet state"; mv "$FLEET.away" "$FLEET"
printf '{"schema":1,"sessions":{"x":{"name":"far-agent","state":"sleeping"}}}\n' > "$FLEET/b/session-registry.json"; none "a stopped session elsewhere"
printf '{"%s":{"name":"earlier-name"}}\n' "$(uuid 9)" > "$FLEET/b/sessions.json"
python3 -I -c 'import json,sys
d=json.load(open(sys.argv[1])); d["sessions"][sys.argv[2]].update(name="later-name", pane="later-name", aliases=["earlier-name"]); json.dump(d,open(sys.argv[1],"w"))' "$REG" "${ID[earlier-name]}"
none "an earlier rename, the name carried elsewhere"
echo '{}' > "$FLEET/b/sessions.json"
: > "$SSHLOG"; "$SALA" watch >/dev/null 2>&1
[ ! -e "$(kf earlier-name).key" ] && [ "$(asked revoke earlier-name)" = 1 ] && ok "an earlier rename's key is revoked" || bad "earlier-name: $(ls "$KD")"
[ -e "$(kf far-agent).key" ] && [ -e "$(kf gone-agent).key" ] && [ -e "$(kf queued-old).key" ] && [ -e "$(kf hand-old).key" ] && [ "$(grep -c ' revoke ' "$SSHLOG")" = 1 ] && ok "no other key is touched" || bad "revokes: $(grep ' revoke ' "$SSHLOG")"

echo "== a claude from before, running on files named by the session name: they move to its id, and it is not relaunched"
n=$(starts "$(uuid 1)")
for x in key mcp.json board; do mv "$(kf queued-old).$x" "$KD/queued-new.$x"; done; printf '%s\n' "${ID[queued-old]}" > "$KD/queued-new.owner"; rm "$(kf queued-old).agent"
: > "$SSHLOG"; "$SALA" watch >/dev/null 2>&1
[ -e "$(kf queued-old).key" ] && [ ! -e "$KD/queued-new.key" ] && [ "$(stat -c %a "$(kf queued-old).key")" = 600 ] && [ "$(starts "$(uuid 1)")" = "$n" ] && [ ! -s "$SSHLOG" ] && ok "moved, no call, no relaunch" || bad "move: starts $(starts "$(uuid 1)") was $n; $(cat "$SSHLOG"); $(ls "$KD")"

[ "$fail" = 0 ] && { echo "agentkey-rename: pass"; exit 0; }
echo "agentkey-rename: FAIL"; exit 1
