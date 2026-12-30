#!/usr/bin/env bash
# The connector check before a lane move (lib/laneconn.sh, lib/lane.sh): a switch, --all, `lane default` and `lane fallback`
# compare what `claude mcp list` names under the new lane and under each session's lane; a missing or unreadable list stops the
# move with nothing recorded, except off a lane that is out of use. Offline: a temporary HOME, a private tmux server whose panes
# only sleep, a stub claude that answers `mcp list` from a file in the config directory it was given.
# Usage: bash tests/laneconnectors.sh   (exit 0 = pass; ~40 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset CLAUDE_CONFIG_DIR CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_CUSTOM_HEADERS
for v in $(compgen -e | grep -E '^(SALA_|CLAUDE_CODE_USE_)'); do unset "$v"; done
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export SALA_LANE_CONNECTOR_CHECK=on   # this suite is about it
sandbox_init --tmux
export SALA_LANE_CONNECTORS_TIMEOUT=10
TEAM="$HOME/.claude-team"; U3="$HOME/.claude-ultra-2"
mkdir -p "$TEAM" "$U3" "$HOME/proj"; printf '{"fake":true}\n' > "$TEAM/.credentials.json"; printf '{"fake":true}\n' > "$U3/.credentials.json"
export SALA_CLAUDE="$HOME/stub-claude" CALLS="$HOME/mcp.calls"
# the stub: <config dir>/mcp.txt is the listing, mcp.rc the exit code, mcp.sleep a delay; each call logs the directory, the
# mark and whether a token reached it
cat > "$SALA_CLAUDE" <<'STUB'
#!/bin/bash
[ "$1 $2" = "mcp list" ] || exit 0
d=${CLAUDE_CONFIG_DIR:-$HOME/.claude}
echo "dir=$d mark=${SALA_LANE_MARK:--} tok=${CLAUDE_CODE_OAUTH_TOKEN:+y} key=${ANTHROPIC_API_KEY:+y}" >> "$CALLS"
[ ! -e "$d/mcp.sleep" ] || sleep "$(cat "$d/mcp.sleep")"
cat "$d/mcp.txt" 2>/dev/null
exit "$(cat "$d/mcp.rc" 2>/dev/null || echo 0)"
STUB
chmod +x "$SALA_CLAUDE"
# listing <dir> <name>…: what `claude mcp list` prints there; every URL carries a marker that no output may repeat
listing() {
    local d=$1 n; shift
    if [ $# -eq 0 ]; then echo "No MCP servers configured. Use \`claude mcp add\` to add a server." > "$d/mcp.txt"; return; fi
    { echo "Checking MCP server health…"; echo
      for n in "$@"; do echo "$n: https://example.invalid/SECRETMARK (HTTP) - ✔ Connected"; done; } > "$d/mcp.txt"
}
SALA="$ROOT/bin/salamander"
lib_r common.sh; export LIB_FILE
. "$LIB_FILE"
as_op_unit
mkdir -p "$SALA_STATE_DIR"
for s in a b c; do tmux new-session -d -s "sala-test-$s" -c "$HOME/proj" "sleep 600"; done
printf 'sala-test-%s\t%s\n' a "$(uuid 1)" b "$(uuid 2)" c "$(uuid 3)" > "$SALA_SIDECAR"
records() { cat "$SALA_LANES" "$SALA_LANE_DEFAULT_FILE" "$SALA_LANE_HOME" "$SALA_STATE_DIR/models.tsv" 2>/dev/null | cksum; }
run() { : > "$CALLS"; before=$(records); out=$("$SALA" lane "$@" 2>&1); rc=$?; }
ncalls() { grep -c . "$CALLS"; }
refused() {  # <what the output must hold>…: non-zero, each word there, nothing recorded
    [ "$rc" != 0 ] && [ "$(records)" = "$before" ] || return 1
    local w; for w in "$@"; do [[ $out == *"$w"* ]] || return 1; done
}
check() { if "${@:2}"; then ok "$1"; else bad "$1 (rc $rc): $out"; fi; }

listing "$HOME/.claude" "Portal One" "plugin:x:two"
listing "$TEAM" "Portal One" "plugin:x:two" "extra"
echo "== the same list, and more on the new lane"
run subscription-2 sala-test-a
check "the move goes through: the lane is recorded" [ "$(lane_row sala-test-a)" = subscription-2 ]
check "one listing per lane" [ "$(ncalls)" = 2 ]
check "no warning" [ "${out/connector/}" = "$out" ]

echo "== a connector missing on the new lane"
listing "$TEAM" "plugin:x:two"
run subscription-2 sala-test-b
check "refused, naming the lane and the connector, nothing recorded" refused "Portal One" "$(lane_shown subscription-2)" "nothing recorded"
check "the listing's URL is never printed" [ "${out/SECRETMARK/}" = "$out" ]
run subscription-2 sala-test-b --dry-run
check "a dry run says the same" refused "Portal One" "$(lane_shown subscription-2)"
run subscription-2 sala-test-b --rescue --dry-run
check "a rescue off a lane in use is held to it too" refused "Portal One"
run subscription-2 --all
check "--all: refused, naming the sessions and the default" refused "Portal One" sala-test-b sala-test-c "(default)"
check "--all: still one listing per lane" [ "$(ncalls)" = 2 ]
run default subscription-2
check "lane default: refused" refused "Portal One"
run default subscription-2 --dry-run
check "lane default --dry-run: the same" refused "Portal One"

echo "== a server that still needs a sign-in is missing; one that fails to connect is there"
listing "$TEAM" "plugin:x:two"; echo "Portal One: https://example.invalid/x (HTTP) - ! Needs authentication" >> "$TEAM/mcp.txt"
run subscription-2 sala-test-b
check "needs authentication: refused" refused "Portal One"
listing "$TEAM" "plugin:x:two"; echo "Portal One: https://example.invalid/x (HTTP) - ✘ Failed to connect" >> "$TEAM/mcp.txt"
run subscription-2 sala-test-b --dry-run
check "failed to connect: allowed" [ "$rc" = 0 ]

echo "== a list that cannot be read"
listing "$TEAM" "Portal One" "plugin:x:two"
echo 3 > "$TEAM/mcp.rc"
run subscription-2 sala-test-b
check "the new lane's command fails: refused and said" refused "cannot be read" "exit 3"
rm "$TEAM/mcp.rc"; echo "something else" > "$TEAM/mcp.txt"
run subscription-2 sala-test-b
check "output that is no list: refused" refused "printed no list"
listing "$TEAM" "Portal One" "plugin:x:two"; echo 3 > "$HOME/.claude/mcp.rc"
run subscription-2 sala-test-b
check "the current lane's list: refused too" refused "cannot be read"
rm "$HOME/.claude/mcp.rc"; echo 30 > "$TEAM/mcp.sleep"
export SALA_LANE_CONNECTORS_TIMEOUT=2
run subscription-2 sala-test-b
check "no answer in time: refused and said" refused "gave no answer in 2s"
export SALA_LANE_CONNECTORS_TIMEOUT=10; rm "$TEAM/mcp.sleep"
listing "$HOME/.claude"; listing "$TEAM"
run subscription-2 sala-test-b --dry-run
check "no servers on either is a list, not an error" [ "$rc" = 0 ]

echo "== a server added for the session's project alone"
printf '{"projects":{"%s":{"mcpServers":{"proj-only":{"command":"x"}}}}}' "$HOME/proj" > "$HOME/.claude.json"
run subscription-2 sala-test-b
check "missing from the new lane's config: refused" refused proj-only sala-test-b
cp "$HOME/.claude.json" "$TEAM/.claude.json"
run subscription-2 sala-test-b --dry-run
check "there too: allowed" [ "$rc" = 0 ]
rm "$HOME/.claude.json" "$TEAM/.claude.json"

echo "== the way past it is a flag, which the queue carries"
listing "$TEAM" "plugin:x:two"; listing "$HOME/.claude" "Portal One" "plugin:x:two"
run subscription-2 sala-test-b
check "the refusal names the flag and exits 8" refused "--skip-connector-check"
check "exit 8" [ "$rc" = 8 ]
run subscription-2 sala-test-b --skip-connector-check --dry-run
check "--skip-connector-check: no listing, no refusal, said" [ "$rc/$(ncalls)/$(grep -c 'connector check: skipped' <<< "$out")" = 0/0/1 ]
run fallback subscription-2 --skip-connector-check
check "the flag goes with a move only" [ "$rc" != 0 ]
: > "$CALLS"; out=$("$SALA" op --plan lane subscription-2 sala-test-b --skip-connector-check 2>&1); rc=$?
check "and its plan lists nothing" [ "$rc/$(ncalls)" = 0/0 ]
check "the plan names the flag" grep -q -- '--skip-connector-check' <<< "$out"

echo "== a queued move: one listing per lane, and a refusal ends it with no second try"
queue() { : > "$CALLS"; out=$("$SALA" op lane subscription-2 sala-test-b --words "move it" 2>&1); rc=$?; id=$(sed -n 's/^queued op \([0-9-]*\):.*/\1/p' <<< "$out" | head -1); }
opf() { local f; for f in "$SALA_STATE_DIR/ops/$id.op" "$SALA_STATE_DIR/ops/done/$id.op"; do [ ! -r "$f" ] || { sed -n "s/^$1=//p" "$f" | head -1; return; }; done; }
listing "$TEAM" "Portal One" "plugin:x:two"
queue
check "queued" [ -n "$id" ]
listing "$TEAM" "plugin:x:two"
SALA_OP_STUCK=on "$SALA" op --run "$id" > "$HOME/run.out" 2>&1
check "the run takes the plan's listings: two calls in all" [ "$(ncalls)" = 2 ]
lane_write sala-test-b subscription-1
listing "$TEAM" "Portal One" "plugin:x:two"
queue
rm -rf "$SALA_STATE_DIR/ops/$id.lists"; listing "$TEAM" "plugin:x:two"; before=$(records)
SALA_OP_STUCK=on "$SALA" op --run "$id" > "$HOME/run.out" 2>&1
out="$(opf state): $(opf result)"; rc=0
check "a refusal at the run: ended as refused, nothing recorded" [ "$(opf state)/$(records)" = "stuck/$before" ]
check "the result says so" grep -q '^stuck: refused' <<< "$out"
check "no second try was started" [ -z "$(opf helper)" ]
check "the listings are not left behind" [ ! -e "$SALA_STATE_DIR/ops/$id.lists" ]

echo "== off"
listing "$HOME/.claude" "Portal One"
: > "$CALLS"; out=$(SALA_LANE_CONNECTOR_CHECK=off "$SALA" lane subscription-2 sala-test-b --dry-run 2>&1); rc=$?
check "SALA_LANE_CONNECTOR_CHECK=off: no listing, no refusal" [ "$rc/$(ncalls)" = 0/0 ]

echo "== the directory and the account are the launch line's"
mkdir -p "$HOME/.claude/projects"; ln -s "$HOME/.claude/projects" "$U3/projects"
(umask 077; echo dummy-NOT-REAL > "$HOME/.claude/oauth-token-subscription-1")
listing "$U3" "Portal One"; listing "$TEAM" "Portal One"
: > "$CALLS"
out=$(CLAUDE_CONFIG_DIR="$HOME/elsewhere" SALA_LANE_MARK=subscription-1 ANTHROPIC_API_KEY=stray "$SALA" lane subscription-1 sala-test-a --dry-run 2>&1); rc=$?
check "subscription-1 is listed in the directory its line sets, with its token" grep -qx "dir=$U3 mark=subscription-1 tok=y key=" "$CALLS"
check "the other lane without what the caller's shell held" grep -qx "dir=$TEAM mark=- tok= key=" "$CALLS"
plan() { out=$("$SALA" op --plan lane subscription-1 sala-test-a 2>&1); rc=$?; }
listing "$HOME/.claude" "Portal One"
TF="$HOME/.claude/oauth-token-subscription-1"
plan
check "the plan names the folder and the token file of the line" \
    grep -q "on the launch line: CLAUDE_CONFIG_DIR=$U3 .*token file $TF" <<< "$out"
rm "$U3/projects"; plan
check "apart: ~/.claude, signed in by the file" grep -q "on the launch line:.*$HOME/.claude .*token file $TF" <<< "$out"
mv "$TF" "$HOME/tf"; plan
check "no file: ~/.claude and its own login, the missing file named" \
    grep -q "on the launch line:.*$HOME/.claude .*login.*no token file at $TF" <<< "$out"
for how in without with; do
    [ "$how" = without ] || mv "$HOME/tf" "$TF"
    out=$("$SALA" lane --help --full 2>&1); rc=$?
    if [ "$how" = with ]; then check "the full help, with a file: it is named" grep -q "shown as $(lane_label subscription-1): the token file $TF" <<< "$out"
    else check "without one: the login in ~/.claude" grep -q "shown as $(lane_label subscription-1): the login in $HOME/.claude" <<< "$out"; fi
done
rm "$HOME/.claude/oauth-token-subscription-1"

echo "== nothing of the caller's own lane reaches a listing"
listing "$TEAM" "Portal One"; listing "$HOME/.claude" "Portal One"
: > "$CALLS"
out=$(CLAUDE_CONFIG_DIR="$HOME/elsewhere" CLAUDE_CODE_OAUTH_TOKEN=stray "$SALA" lane subscription-2 sala-test-c --dry-run 2>&1); rc=$?
check "the default lane is listed in ~/.claude with no token" grep -qx "dir=$HOME/.claude mark=- tok= key=" "$CALLS"

echo "== a sleeping session is held to the check too"
listing "$TEAM" "plugin:x:two"; listing "$HOME/.claude" "Portal One"
sleeping_mark "$(uuid 2)" sala-test-b
run subscription-2 sala-test-b
check "refused, naming it" refused "Portal One" sala-test-b
sleeping_clear "$(uuid 2)"

echo "== a session stopped by its own model limit is let through with a warning"
printf '{"panes":{"p1":{"s":"sala-test-b","lane":"subscription-1","lim":"seven_day_opus","since":%s}}}' "$(date +%s)" > "$SALA_LIMIT_STATE"
run subscription-2 sala-test-b --dry-run
check "warned, not refused" [ "$rc/$(grep -c '⚠.*Portal One' <<< "$out")" = 0/1 ]
run subscription-2 sala-test-c --dry-run
check "another session on the lane is still held to it" refused "Portal One"
rm "$SALA_LIMIT_STATE"

echo "== the back agents' rule does not ask again at once"
printf '#!/bin/sh\necho x >> "%s"\necho "$REFUSAL"; exit 1\n' "$HOME/asked" > "$HOME/stub-sala"; chmod +x "$HOME/stub-sala"
ask() { : > "$HOME/asked"; rm -f "$SALA_BACK_LANE_STATE"; for _ in 1 2; do SALA_BIN="$HOME/stub-sala" back_lane_op subscription-2 sala-test-b >/dev/null; done; grep -c . "$HOME/asked"; }
check "a move the connector check stopped: asked once in the cooldown" [ "$(export REFUSAL='stopped by the connector check'; ask)" = 1 ]
check "asked again after it" [ "$(export REFUSAL='stopped by the connector check'; SALA_WATCH_COOLDOWN=0; ask)" = 2 ]
check "another refusal is asked again at the next pass" [ "$(export REFUSAL='the lock is held'; ask)" = 2 ]
: > "$HOME/systemd-run.txt"
SALA_BACK_LANE_RULE=on "$SALA" watch >/dev/null 2>&1
check "the watch runs the rule, which lists connectors, in a unit of its own" grep -q 'sala-auto-backlanes.*watch --back-lanes' "$HOME/systemd-run.txt"

echo "== the lanes that take a --mcp-config file count it"
echo k > "$HOME/key"; printf '{"mcpServers":{"Portal One":{"type":"http","url":"https://example.invalid/x"}}}' > "$HOME/lane-mcp.json"
listing "$HOME/.claude"
. "$ROOT/lib/laneconn.sh"
for l in api bedrock aws-platform; do
    got=$(SALA_LANE_API_KEY_FILE="$HOME/key" SALA_LANE_API_MCP_CONFIG="$HOME/lane-mcp.json" SALA_ROOT="$ROOT" bash -c '. "$LIB_FILE"; . "$SALA_ROOT/lib/laneconn.sh"; lane_connectors_read "$1"' _ "$l")
    check "$l" [ "$got" = "Portal One" ]
done

echo "== the api lane's --mcp-config file counts"
echo k > "$HOME/key"; printf '{"mcpServers":{"Portal One":{"type":"http","url":"https://example.invalid/x"}}}' > "$HOME/api-mcp.json"
export SALA_LANE_API_KEY_FILE="$HOME/key" SALA_LANE_API_MCP_CONFIG="$HOME/api-mcp.json"
listing "$HOME/.claude" "Portal One"
run api sala-test-b --dry-run
check "a server its file names is there" [ "$rc" = 0 ]
unset SALA_LANE_API_KEY_FILE SALA_LANE_API_MCP_CONFIG

echo "== off a lane that is out of use: warnings, and the move goes on"
listing "$TEAM" "team-only"; listing "$HOME/.claude"
"$SALA" lane dormant subscription-2 --no-fallback >/dev/null 2>&1
run subscription-1 sala-test-a
check "a move by hand off the dormant lane: warned and recorded" [ "$rc/$(lane_row sala-test-a)" = 0/subscription-1 ]
check "the warning names the connector" grep -q '⚠.*team-only' <<< "$out"
lane_write sala-test-a subscription-2
export SALA_LANE_FALLBACK="subscription-2=subscription-1"
run fallback subscription-2 --dry-run
check "the fallback's dry run says so and records nothing" [ "$(records)" = "$before" ]
check "naming the connector" grep -q '⚠.*team-only' <<< "$out"
run fallback subscription-2
check "the fallback moves the session anyway" [ "$rc/$(lane_row sala-test-a)" = 0/subscription-1 ]
check "its post names what is lost" grep -q '^RESULT connectors: .*team-only' <<< "$out"
check "each lane listed once, the nested switch included" [ "$(ncalls)" = 2 ]

[ "$fail" = 0 ] && echo "laneconnectors: pass" || echo "laneconnectors: FAIL"
exit $fail
