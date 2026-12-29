#!/usr/bin/env bash
# A setting that names a session, by REGISTRY ID (lib/sessions.py setting_row, lib/common.sh setting_has/setting_name): the whole id or a unique prefix
# of 8+ characters follows the session through a rename, in every reader; a retired session's id names nobody. `sala rename` turns an entry that is the
# old name into the id (rename_config_move). In an isolated HOME with no tmux and no claude. Usage: bash tests/settingids.sh (exit 0 = pass)
# shellcheck disable=SC1090,SC2034  # the lib/ files are sourced from "$LIB_<NAME>"; the settings are read by them
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_CHAT_SESSION SALA_PSET_TARGET SALA_HELP_SESSION SALA_NO_RELAUNCH SALA_MEMBER_AGENTS SALA_AGENT_KEY_PANES SALA_AGENT_KEY_MCP_URL SALA_IDLE_COMPACT
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
HOME=$(mktemp -d); export HOME SALA_TZ=Etc/UTC
trap 'rm -rf "$HOME" 2>/dev/null; true' EXIT
export SALA_CONFIG="$HOME/cfg/config"; mkdir -p "$HOME/cfg"
. "$LIB_COMMON"
mkdir -p "$SALA_STATE_DIR"
sessions_py dual add demo-a 11111111-1111-4111-8111-111111111111 demo-a /tmp
sessions_py dual add demo-gone 22222222-2222-4222-8222-222222222222 demo-gone /tmp
id=$(sessions_py live-id demo-a); gone=$(sessions_py live-id demo-gone); short=${id:0:8}
sessions_py dual retire demo-gone demo-gone
[ -n "$id" ] && [ -n "$gone" ] && ok "two rows, one retired" || bad "no ids"

echo "== an id follows a rename"
sessions_py dual rename demo-a demo-b 11111111-1111-4111-8111-111111111111 demo-b /tmp
[ "$(setting_name "$id")" = demo-b ] && [ "$(setting_name "$short")" = demo-b ] && [ "$(setting_name demo-a)" = demo-a ] && [ "$(setting_name "$gone")" = "$gone" ] \
    && ok "setting_name: id and prefix give the name now; a name and a retired id stay" || bad "setting_name: $(setting_name "$id") $(setting_name "$gone")"
SALA_NO_RELAUNCH="other $id"
no_relaunch demo-b && ! no_relaunch demo-a && ! no_relaunch demo-c && ok "no_relaunch by id" || bad "no_relaunch by id"
SALA_NO_RELAUNCH="$gone"; ! no_relaunch demo-gone && ok "a retired session's id names nobody" || bad "retired id matched"
SALA_AGENT_KEY_MCP_URL=http://example.invalid SALA_AGENT_KEY_PANES="x-*,$short"
agent_key_on demo-b && ! agent_key_on demo-c && ok "agent key: shell, by id prefix" || bad "agent key shell"
py=$(SALA_AGENT_KEY_MCP_URL=$SALA_AGENT_KEY_MCP_URL SALA_AGENT_KEY_PANES=$SALA_AGENT_KEY_PANES SALA_STATE_DIR=$SALA_STATE_DIR SALA_SESSIONS_FILE=$SALA_SESSIONS_FILE \
    python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import agent_key as k; print(k.enabled("demo-b"), k.enabled("demo-c"), k.enabled("x-1"))' "$ROOT/lib")
[ "$py" = "True False True" ] && ok "agent key: python, by id prefix, beside a glob" || bad "agent key python: $py"
SALA_MEMBER_AGENTS="$id"
member_agent_side demo-b >/dev/null 2>&1; [ $? != 3 ] && ok "member agents by id" || bad "member by id"
SALA_CHAT_SESSION=$id
[ "$(chat_session_name)" = demo-b ] && one_front_refuse demo-b && ! one_front_refuse demo-c 2>/dev/null && ok "one front agent: the chat session by id" || bad "one front by id"
. "$ROOT/lib/wrapup.sh"
sleep_is_front demo-b && ok "the chat session by id is a front agent" || bad "sleep_is_front by id"
pushed=""; _inbox_push() { pushed=$1; }; set_vals() { echo x; }; _set_locked() { [ "$1" = _pset_tell_text ] && echo text; return 0; }; pset_log() { :; }
SALA_PSET_TARGET=$id; pset_tell demo-set
[ "$pushed" = demo-b ] && ok "the provision target by id gets the push under its name now" || bad "pset push to '$pushed'"

echo "== a registry that cannot be read: a protective setting protects and says so, a granting one grants nothing"
cp "$SALA_SESSIONS_FILE" "$HOME/sessions.good"
for broken in '{not json' ''; do
    printf '%s' "$broken" > "$SALA_SESSIONS_FILE"
    SALA_NO_RELAUNCH="$id"; said=$( (no_relaunch demo-any && no_relaunch_line demo-any) 2>&1 )
    [[ $said == *"demo-any: not relaunched"*"cannot be read"* ]] && ok "no_relaunch leaves every session alone, and says why (${broken:-empty file})" || bad "unreadable registry (${broken:-empty}): $said"
    SALA_NO_RELAUNCH="other"; ! no_relaunch demo-any && ok "a list with no id in it is read as before" || bad "name list with an unreadable registry"
    SALA_AGENT_KEY_PANES="$short"; SALA_MEMBER_AGENTS="$id"
    ! agent_key_on demo-b 2>/dev/null && { member_agent_side demo-b >/dev/null 2>&1; [ $? = 3 ]; } && ok "key panes and member agents grant nothing" || bad "granted on an unreadable registry"
    SALA_CHAT_SESSION=$id; ! one_front_refuse demo-b 2>/dev/null && ok "the chat setting grants nothing" || bad "chat granted"
done
cp "$HOME/sessions.good" "$SALA_SESSIONS_FILE"

echo "== the roster reads a chat session set as an id"
got=$(SALA_CHAT_SESSION=$id SALA_SESSIONS_FILE=$SALA_SESSIONS_FILE python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import roster; print(roster.Seats("t").chat)' "$ROOT/lib")
[ "$got" = demo-b ] && ok "roster: the name the id's session has now" || bad "roster chat: $got"

echo "== a rename turns a name entry into the id"
cat > "$SALA_CONFIG" <<CFG
SALA_CHAT_SESSION=demo-b
export SALA_PSET_TARGET="demo-b"   # the pset
SALA_HELP_SESSION='demo-b-x'
SALA_NO_RELAUNCH="other demo-b"
SALA_AGENT_KEY_PANES=x-*,demo-b,*
SALA_IDLE_COMPACT="demo-b, demo-b-x"
SALA_MEMBER_AGENTS="demo-b other"
SALA_OTHER=demo-b
#SALA_NO_RELAUNCH=demo-b
CFG
before=$(slurp "$SALA_CONFIG")
out=$(rename_config_move demo-b demo-new count | tr '\n' ' ')
[ "$out" = "SALA_CHAT_SESSION SALA_PSET_TARGET SALA_NO_RELAUNCH SALA_AGENT_KEY_PANES SALA_IDLE_COMPACT SALA_MEMBER_AGENTS " ] && [ "$(slurp "$SALA_CONFIG")" = "$before" ] \
    && ok "a count run names the settings and writes nothing" || bad "count: $out"
sessions_py dual rename demo-b demo-new 11111111-1111-4111-8111-111111111111 demo-new /tmp   # the apply runs after the registry took the name
rename_config_move demo-b demo-new apply >/dev/null || bad "apply failed"
want=$(cat <<CFG
SALA_CHAT_SESSION=demo-new
export SALA_PSET_TARGET="$id"   # the pset
SALA_HELP_SESSION='demo-b-x'
SALA_NO_RELAUNCH="other $id"
SALA_AGENT_KEY_PANES=x-*,$id,*
SALA_IDLE_COMPACT="$id, demo-b-x"
SALA_MEMBER_AGENTS="$id other"
SALA_OTHER=demo-b
#SALA_NO_RELAUNCH=demo-b
CFG
)
[ "$(slurp "$SALA_CONFIG")" = "$want" ] && ok "each entry equal to OLD is the id; the rest is untouched" || bad "config: $(slurp "$SALA_CONFIG")"
( . "$SALA_CONFIG"; no_relaunch demo-new && ! no_relaunch demo-b ) && ok "the converted setting holds the renamed session" || bad "converted setting"
[ "$(rename_config_move demo-new demo-c apply)" = SALA_CHAT_SESSION ] && grep -qx SALA_CHAT_SESSION=demo-c "$SALA_CONFIG" && ok "a later rename moves only the chat session, which holds a name" || bad "second rename: $(slurp "$SALA_CONFIG")"

echo "== a quoted list over two lines, and two rewrites at once"
printf 'SALA_NO_RELAUNCH="other\n  demo-new"   # two lines\nSALA_OTHER="demo-new"\n' > "$SALA_CONFIG"
out=$(rename_config_move demo-new demo-c apply | tr '\n' ' ')
[ "$out" = "SALA_NO_RELAUNCH " ] && [ "$(slurp "$SALA_CONFIG")" = "$(printf 'SALA_NO_RELAUNCH="other\n  %s"   # two lines\nSALA_OTHER="demo-new"' "$id")" ] \
    && ok "a list over two lines is rewritten" || bad "two lines: $out / $(slurp "$SALA_CONFIG")"
echo 'SALA_NO_RELAUNCH=demo-new' > "$SALA_CONFIG"
exec {held}>>"$SALA_STATE_DIR/config-rewrite.lock" && flock -n "$held"
rename_config_move demo-new demo-c apply >/dev/null {held}>&- & mover=$!
sleep 2; [ "$(slurp "$SALA_CONFIG")" = SALA_NO_RELAUNCH=demo-new ] && ok "a rewrite waits while another holds the config's lock" || bad "rewrote under a held lock"
flock -u "$held"; wait "$mover" && [ "$(slurp "$SALA_CONFIG")" = "SALA_NO_RELAUNCH=$id" ] && ok "and does its work once the lock is free" || bad "after the lock: $(slurp "$SALA_CONFIG")"
exec {held}>&-

[ "$fail" = 0 ] && echo "settingids: pass" || echo "settingids: FAIL"
exit $fail
