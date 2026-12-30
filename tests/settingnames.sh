#!/usr/bin/env bash
# A setting that names a session, by NAME (lib/common.sh): the name means whoever holds it now, and an alias names nobody. The readers checked are the
# ones a test can ask without a pane: no_relaunch, the agent-key pane list (names and globs), member_agent_side and the chat session's gates.
# Its counterpart for a registry id is tests/settingids.sh. In an isolated HOME with no tmux and no claude. Usage: bash tests/settingnames.sh (exit 0 = pass)
# shellcheck disable=SC1090,SC2034  # the lib/ files are sourced from "$LIB_<NAME>"; the settings are read by them
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_CHAT_SESSION SALA_PSET_TARGET SALA_HELP_SESSION SALA_NO_RELAUNCH SALA_MEMBER_AGENTS SALA_AGENT_KEY_PANES SALA_AGENT_KEY_MCP_URL
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
HOME=$(mktemp -d); export HOME SALA_TZ=Etc/UTC
trap 'rm -rf "$HOME" 2>/dev/null; true' EXIT
export SALA_CONFIG="$HOME/cfg/config"; mkdir -p "$HOME/cfg"
. "$LIB_COMMON"
mkdir -p "$SALA_STATE_DIR"
sessions_py dual add demo-a 11111111-1111-4111-8111-111111111111 demo-a /tmp
sessions_py dual rename demo-a demo-b 11111111-1111-4111-8111-111111111111 demo-b /tmp

SALA_NO_RELAUNCH="other demo-b"
no_relaunch demo-b && ! no_relaunch demo-c && ok "no_relaunch: a listed name, not another" || bad "no_relaunch by name"
SALA_NO_RELAUNCH="demo-a"
! no_relaunch demo-b && ok "no_relaunch: an alias names nobody" || bad "an old name still matched"
SALA_AGENT_KEY_MCP_URL=http://example.invalid SALA_AGENT_KEY_PANES="x-*,demo-b"
agent_key_on demo-b && agent_key_on x-1 && ! agent_key_on demo-c && ok "agent key: a name and a glob" || bad "agent key"
SALA_AGENT_KEY_PANES='*'; agent_key_on anything && ok "agent key: * is every pane" || bad "agent key *"
SALA_MEMBER_AGENTS="demo-b"
member_agent_side demo-c >/dev/null 2>&1; [ $? = 3 ] && ok "member agents: another name is not one" || bad "member other"
member_agent_side demo-b >/dev/null 2>&1; [ $? != 3 ] && ok "member agents: a listed name is one" || bad "member listed"
SALA_CHAT_SESSION=demo-b
one_front_refuse demo-b && ! one_front_refuse demo-c 2>/dev/null && ok "one front agent: the chat session by name" || bad "one front"
. "$ROOT/lib/wrapup.sh"
sleep_is_front demo-b && ok "the chat session by name is a front agent" || bad "sleep_is_front"

[ "$fail" = 0 ] && echo "settingnames: pass" || echo "settingnames: FAIL"
exit $fail
