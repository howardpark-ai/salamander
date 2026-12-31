# shellcheck shell=bash
# lib/laneconn.sh — the connector check before a lane move (lib/lane.sh; docs/lanes.md "The connector check"). A lane is an
# account, but the MCP servers a claude lists can depend on the account and on the config directory, so a session moved to
# another lane could lose one without a word. Before a move, the servers `claude mcp list` names under the new lane are compared
# with those under the lane each session is on. Only names are read: the rest of each line (a URL, a command) may hold a secret.
# Needs common.sh. No model call: `mcp list` only lists and health-checks servers.

# lane_connector_names → stdin: `claude mcp list` output; stdout: the names, one per line. A server that still needs a sign-in is
# left out (it cannot be used). Exit 1 when the output is not a listing.
lane_connector_names() {
    python3 -I -c '
import re, sys
names, listing = set(), False
for line in sys.stdin.read().splitlines():
    if line.startswith("No MCP servers configured"):
        listing = True
        continue
    m = re.match(r"(\S.*?): .* - (.*)$", line)
    if m:
        listing = True
        if "Needs authentication" not in m.group(2):
            names.add(m.group(1))
if not listing:
    sys.exit(1)
print("".join(n + "\n" for n in sorted(names)), end="")'
}
# lane_connectors_read <lane> → the names on stdout; exit 1 with the reason on stdout when they cannot be read. The command runs
# behind the lane's own launch prefix (lane_env_prefix: the account, the config directory), in a shell that holds none of the
# variables sala's caller may carry from its own lane, from the home directory (no project's servers).
lane_connectors_read() {
    local l line out rc names n u=(); _lane_norm_r l "$1"
    [ "$l" != sdk ] || l=api   # the sdk pane's driver hands its CLI the api lane's key and --mcp-config
    line=$(lane_env_prefix "$l")
    for n in $(lane_job_unset) CLAUDE_CODE_OAUTH_TOKEN SALA_LANE_MARK; do u+=(-u "$n"); done
    out=$(cd "$HOME" && env "${u[@]}" timeout --kill-after=5 "$SALA_LANE_CONNECTORS_TIMEOUT" \
          bash -c "$line\"\$1\" mcp list" _ "$SALA_CLAUDE" </dev/null 2>/dev/null); rc=$?
    case "$rc" in
        0) ;;
        124|137) echo "claude mcp list gave no answer in ${SALA_LANE_CONNECTORS_TIMEOUT}s"; return 1 ;;
        *) echo "claude mcp list failed (exit $rc)"; return 1 ;;
    esac
    names=$(lane_connector_names <<< "$out") || { echo "claude mcp list printed no list"; return 1; }
    # a lane whose line adds a file of servers of its own (_lane_mcp_config_r)
    local mc; _lane_mcp_config_r mc "$l"
    if [ -n "$mc" ]; then
        n=$(python3 -I -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1])).get("mcpServers", {})))' \
            "$mc" 2>/dev/null) || { echo "its --mcp-config file cannot be read ($mc)"; return 1; }
        names+=$'\n'$n
    fi
    [ -z "$names" ] || LC_ALL=C sort -u <<< "$names" | sed '/^$/d'
    return 0
}
# lane_local_names <lane> <directory> → the servers added for that project alone (`claude mcp add`'s default scope), which live
# in the lane's own .claude.json and so are not in the listing from the home directory
lane_local_names() {
    local d f top; d=$(lane_config_dir "$1"); f="${d:-$HOME}/.claude.json"
    [ -n "$2" ] && [ -r "$f" ] || return 0
    top=$(git -C "$2" rev-parse --show-toplevel 2>/dev/null) || top=$2
    python3 -I -c 'import json,sys
p = json.load(open(sys.argv[1])).get("projects", {})
print("\n".join(sorted({n for k in sys.argv[2:] for n in p.get(k, {}).get("mcpServers", {})})))' "$f" "$2" "$top" 2>/dev/null |
        sed '/^$/d'
}
# lane_connectors_listed <lane> → lane_connectors_read, once per lane for a queued move: SALA_LANE_CONNECTORS_DIR (set by
# `sala op` for its plan and its run) keeps each list that was read, for SALA_WATCH_COOLDOWN. Names only.
lane_connectors_listed() {
    local f=${SALA_LANE_CONNECTORS_DIR:+$SALA_LANE_CONNECTORS_DIR/$1} out now
    if [ -n "$f" ] && [ -f "$f" ]; then _now_r now; [ $(( now - $(stat -c %Y "$f") )) -ge "$SALA_WATCH_COOLDOWN" ] || { cat "$f"; return 0; }; fi
    out=$(lane_connectors_read "$1") || { printf '%s\n' "$out"; return 1; }
    [ -z "$f" ] || { mkdir -p "$SALA_LANE_CONNECTORS_DIR" && printf '%s' "${out:+$out$'\n'}" > "$f"; } 2>/dev/null
    printf '%s' "${out:+$out$'\n'}"
}
# lane_connector_gate <new lane> <from lane>:<session>… (an empty session: the default lane itself) → one line per finding:
# "refuse<TAB>words" stops the move, "warn<TAB>words" does not. It stops when a server the from-lane lists is missing from the
# new one, or when either list cannot be read. It only warns when the from-lane is out of use (lane_out: dormant, signed out,
# stopped at a limit, not ready), judged for each session, since a model limit stops only the sessions on that model: a session
# stuck there does no work, which is worse than working without a connector.
# Each lane is listed once, all at the same time, whatever the number of sessions. SALA_LANE_CONNECTOR_CHECK=off: no check.
lane_connector_gate() {
    [ "$SALA_LANE_CONNECTOR_CHECK" != off ] || return 0
    local new pair from s; _lane_norm_r new "$1"; shift
    local -A who=()
    for pair in "$@"; do
        _lane_norm_r from "${pair%%:*}"; s=${pair#*:}
        [ "$from" = "$new" ] || who[$from]+="${s:-(default)} "
    done
    [ "${#who[@]}" -gt 0 ] || return 0
    ( d=$(mktemp -d "${TMPDIR:-/tmp}/sala-connectors.XXXXXX") || { printf 'refuse\tno temporary folder to read the connectors into\n'; exit 0; }
      trap 'rm -rf "$d"' EXIT
      for l in "$new" "${!who[@]}"; do
          { lane_connectors_listed "$l" > "$d/$l"; echo $? > "$d/$l.rc"; } &
      done
      wait
      for from in $(printf '%s\n' "${!who[@]}" | LC_ALL=C sort); do
          out_s=""; in_s=""
          for s in ${who[$from]}; do
              w=$s; [ "$s" != "(default)" ] || w=""
              if lane_out "$from" "$w" >/dev/null; then out_s+="$s "; else in_s+="$s "; fi
          done
          for kind in refuse warn; do
              sess=$in_s; [ "$kind" = refuse ] || sess=$out_s
              sess=${sess% }; [ -n "$sess" ] || continue
              bad=""
              for l in "$new" "$from"; do
                  [ "$(cat "$d/$l.rc")" = 0 ] || bad+="the connectors of the $(lane_shown "$l") lane cannot be read ($(cat "$d/$l")); "
              done
              if [ -n "$bad" ]; then printf '%s\t%s\n' "$kind" "${bad%; } — moving $sess from the $(lane_shown "$from") lane"; continue; fi
              miss=$(LC_ALL=C comm -23 "$d/$from" "$d/$new" | paste -sd, - | sed 's/,/, /g')
              [ -z "$miss" ] || printf '%s\tthe %s lane lacks %s, which the %s lane has (%s)\n' \
                  "$kind" "$(lane_shown "$new")" "$miss" "$(lane_shown "$from")" "$sess"
              for s in $sess; do
                  [ "$s" != "(default)" ] && tmux has-session -t "=$s" 2>/dev/null || continue
                  cwd=$(tmux display-message -p -t "$(tmux_win_t "$s")" '#{pane_current_path}' 2>/dev/null)
                  miss=$(LC_ALL=C comm -23 <(lane_local_names "$from" "$cwd") <({ lane_local_names "$new" "$cwd"; cat "$d/$new"; } | LC_ALL=C sort -u) |
                         paste -sd, - | sed 's/,/, /g')
                  [ -z "$miss" ] || printf '%s\tthe %s lane lacks %s, added for the project of %s on the %s lane\n' \
                      "$kind" "$(lane_shown "$new")" "$miss" "$s" "$(lane_shown "$from")"
              done
          done
      done )
}
