# lib/agent-key.sh — `sala agent-key`: a pane's own stackshot agent key for a direct MCP connection (docs/agent-keys.md). Sourced by bin/salamander after the
# config file is read; the work is lib/agent_key.py (standard library). It never prints a key except `header`, whose standard output Claude Code reads.
agent_key_usage() {
    cat <<'USAGE'
usage: sala agent-key ensure <session>
       sala agent-key header <session>
       sala agent-key revoke <session>
       sala agent-key list
       sala agent-key orphans
       sala agent-key path <session>
       sala agent-key migrate
       sala agent-key unmigrate [--dry-run]

  <session> is a registry id or the name of a live session. The files are named by the board and the id, so a rename moves nothing and a later session of the name never
  finds the key; files still named by a session name are moved to its id by any of these. A registry that cannot be read refuses (with SALA_SESSIONS=off, revoke alone runs).

  ensure  the session's own stackshot agent key: when it has none, or the one it has was issued under an earlier name, asks the board host (over ssh, the issue command of agent_key.issue_cmd) and keeps the
          answer in $SALA_STATE_DIR/agent-keys/<board>-<id>.key (folder 700, file 600); then writes the session's MCP config file (no secret in it). Prints ok or
          already there, never the key. A session keeps its own key across relaunches (issue replaces the earlier key). Refused with a short text when the
          feature is off for the session or the roster places the agent on no board.
  header  one JSON object of request headers, for Claude Code's `headersHelper` (the MCP config file names this command): {"Authorization": "Bearer <key>"} by
          default (agent_key.header_name, agent_key.header_format), plus the literal lines of agent_key.extra_headers. Exit 1 and a short text when there is no key.
  revoke  asks the board host to revoke the key (agent_key.revoke_cmd), then deletes the key file and the config file. No key file is fine; a failed revoke
          keeps the file and exits 1. `sala retire` calls this and goes on when it fails.
  list    the sessions that have a key file: names only.
  orphans the names a key was issued under that its session was renamed away from (its registry row; for a file still named so, the rename log), that no session row
          here (retired rows aside) and no fleet state (SALA_HEARTBEAT_STATE_DIR) carries and no claude runs on. `sala watch` revokes one once no tmux session, pane-map row or spawn has it either.
  path    the session's MCP config file, <state>/agent-keys/<board>-<id>.mcp.json.

  migrate / unmigrate [--dry-run]  before a rollback, unmigrate puts the files back under session names (placed keys never leave them) and keeps them there, with no
          key issued, until migrate moves them to ids again.
  The feature is off until agent_key.mcp_url (SALA_AGENT_KEY_MCP_URL in the config file) is set, and is on for a session that matches agent_key.panes
  (SALA_AGENT_KEY_PANES: session names or globs, or *). A pane it is on for launches with --mcp-config <its file> beside the lane's own, on every lane that
  runs the claude CLI (not the sdk lane); a failed ensure costs one line in the lanes log and the pane launches without the flag. No default address, host or
  command is built in: config.example shows each one, docs/agent-keys.md the whole contract. Exit 2 for a wrong argument.
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) agent_key_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
esac
# the config file's variables are not exported: hand the feature's settings (and the state folder) to the Python, with the roster's own environment (roster_run)
for _ak in PLACED MCP_URL PANES BOARD_HOST ISSUE_CMD REVOKE_CMD BOARD_CONFIGS HEADER_NAME HEADER_FORMAT EXTRA_HEADERS TIMEOUT; do export "SALA_AGENT_KEY_$_ak"; done
export SALA_BIN SALA_LOG_DIR SALA_STATE_DIR SALA_SESSIONS SALA_SESSIONS_FILE SALA_HEARTBEAT_STATE_DIR
roster_run python3 -I "$SALA_ROOT/lib/agent_key.py" "$@"
exit $?
