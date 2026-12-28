#!/usr/bin/env bash
# A pane starts with its own lane's model variables only (lib/common.sh lane_pin_json, lane_unset_names, lane_settings_check):
# the bedrock and aws-platform launch lines give their pins by --settings too (the user settings.json env block would replace the
# shell's), the subscription lines unset what another lane sets, `sala lane check` names a lane variable found in settings, and a
# job-lane claude -p with its own --settings carries the pins inside it. Offline: a temporary HOME, a stub claude, no tmux.
# Usage: bash tests/lanesettings.sh   (exit 0 = pass)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX TMUX_PANE CLAUDE_CONFIG_DIR ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS
for v in $(compgen -e | grep -E '^(SALA_|AWS_|CLAUDE_CODE_USE_|ANTHROPIC_|ENABLE_PROMPT_)'); do unset "$v"; done
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r question.sh; export LIB_QUESTION=$LIB_FILE
export HOME=$(mktemp -d); export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC
trap 'rm -rf "$HOME"' EXIT
mkdir -p "$HOME/.claude" "$HOME/.local/bin" "$HOME/.claude-team"
printf '#!/bin/sh\nenv | cut -d= -f1\nprintf "arg %%s\\n" "$@"\n' > "$HOME/.local/bin/claude"; chmod +x "$HOME/.local/bin/claude"
export PATH="$HOME/.local/bin:$PATH" SALA_BIN="$ROOT/bin/salamander" SALA_ROOT="$ROOT" SALA_LANE_TEAM_DIR="$HOME/.claude-team"
export SALA_LANE_BEDROCK_PROFILE=example-bedrock SALA_LANE_BEDROCK_REGION=us-east-1
export SALA_LANE_BEDROCK_OPUS_MODEL=b-opus SALA_LANE_BEDROCK_SONNET_MODEL=b-sonnet SALA_LANE_BEDROCK_HAIKU_MODEL=b-haiku:0
export SALA_LANE_AWSPLATFORM_PROFILE=example-bedrock SALA_LANE_AWSPLATFORM_REGION=us-east-1 SALA_LANE_AWSPLATFORM_WORKSPACE_ID=wrkspc_EXAMPLE
export SALA_LANE_AWSPLATFORM_OPUS_MODEL=p-opus SALA_LANE_AWSPLATFORM_SONNET_MODEL=p-sonnet SALA_LANE_AWSPLATFORM_HAIKU_MODEL=p-haiku
. "$LIB_COMMON"
U=$(uuid 1)
pins() { printf '{"env":{"ANTHROPIC_DEFAULT_OPUS_MODEL":"%s","ANTHROPIC_DEFAULT_SONNET_MODEL":"%s","ANTHROPIC_DEFAULT_HAIKU_MODEL":"%s"}}' "$@"; }
# the arguments and the variable names the stub claude got when a shell ran the lane's resume line
line_run() { lane_write sala-test-x "$1"; bash -c "$(resume_cmd "$U" sala-test-x)"; }
settings_arg() { grep -A1 '^arg --settings$' | sed -n '2s/^arg //p'; }

echo "== the lanes that pin give the pins by --settings, once, and keep the env prefix"
for row in "bedrock b-opus b-sonnet b-haiku:0" "aws-platform p-opus p-sonnet p-haiku"; do
    read -r lane o s h <<< "$row"; out=$(line_run "$lane")
    [ "$(settings_arg <<< "$out")" = "$(pins "$o" "$s" "$h")" ] && [ "$(grep -c '^arg --settings$' <<< "$out")" = 1 ] && grep -qx ANTHROPIC_DEFAULT_OPUS_MODEL <<< "$out" \
        && ok "$lane: one --settings with its three pins, and the variables on the line too" || bad "$lane: $(grep '^arg ' <<< "$out" | tr '\n' ' ')"
done
for lane in subscription-1 subscription-2 api; do
    [ "$(lane_args "$lane" | grep -c -- --settings)" = 0 ] && ok "$lane pins nothing: no --settings" || bad "$lane: $(lane_args "$lane")"
done

echo "== a subscription line starts clean of what another lane set, in a shell that exported it"
foreign="ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_ANTHROPIC_AWS CLAUDE_CODE_USE_FOUNDRY ANTHROPIC_BEDROCK_REGION_PREFIX ANTHROPIC_AWS_WORKSPACE_ID ANTHROPIC_AWS_API_KEY ANTHROPIC_DEFAULT_OPUS_MODEL ANTHROPIC_DEFAULT_SONNET_MODEL ANTHROPIC_DEFAULT_HAIKU_MODEL ENABLE_PROMPT_CACHING_1H ENABLE_PROMPT_CACHING_1H_BEDROCK"
re="^($(tr ' ' '|' <<< "$foreign"))\$"
for lane in subscription-1 subscription-2; do
    out=$(for v in $foreign AWS_PROFILE AWS_REGION; do export "$v=stale"; done; line_run "$lane")
    left=$(grep -E "$re" <<< "$out" | tr '\n' ' ')
    [ -z "$left" ] && grep -qx "arg $U" <<< "$out" && ok "$lane: none of the other lanes' variables reach claude" || bad "$lane keeps: $left"
    grep -qx AWS_PROFILE <<< "$out" && grep -qx AWS_REGION <<< "$out" && ok "$lane: the user's own AWS_PROFILE and AWS_REGION stay" || bad "$lane dropped the AWS variables"
done
out=$(export CLAUDE_CONFIG_DIR="$HOME/mine"; line_run subscription-1)
grep -qx CLAUDE_CONFIG_DIR <<< "$out" && ok "subscription-1: a config directory of the user's own stays" || bad "subscription-1 dropped CLAUDE_CONFIG_DIR"
missed=""
for l in $SALA_LANES_KNOWN; do for n in $(lane_env_names "$l"); do
    case " $foreign AWS_PROFILE AWS_REGION CLAUDE_CONFIG_DIR " in *" $n "*) ;; *) missed="$missed $n" ;; esac
done; done
[ -z "$missed" ] && ok "every name any lane sets is in the list above, or deliberately kept" || bad "a lane sets names a subscription line keeps:$missed"

echo "== sala lane check names a lane variable in the user settings env block, never its value"
printf '{"env":{"SOMETHING_ELSE":"1"}}' > "$HOME/.claude/settings.json"
out=$("$SALA_BIN" lane check 2>&1); rc=$?
[ "$rc" = 0 ] && grep -q '^no lane variable' <<< "$out" && ok "none set: exit 0, says so" || bad "clean check ($rc): $out"
printf '{"env":{"ANTHROPIC_DEFAULT_OPUS_MODEL":"stray-model-id"}}' > "$HOME/.claude/settings.json"
printf '{"env":{"CLAUDE_CODE_USE_BEDROCK":"1"}}' > "$HOME/.claude-team/settings.json"
out=$("$SALA_BIN" lane check 2>&1); rc=$?
[ "$rc" = 1 ] && grep -qF "$HOME/.claude/settings.json: its env block sets ANTHROPIC_DEFAULT_OPUS_MODEL" <<< "$out" \
    && grep -qF "$HOME/.claude-team/settings.json: its env block sets CLAUDE_CODE_USE_BEDROCK" <<< "$out" && ok "both config directories' files: exit 1, file and name" || bad "check ($rc): $out"
grep -q stray-model-id <<< "$out" && bad "the check printed a value: $out" || ok "no value in its output"
printf 'not json' > "$HOME/.claude/settings.json"; rm -f "$HOME/.claude-team/settings.json"
out=$("$SALA_BIN" lane check 2>&1); rc=$?
[ "$rc" = 1 ] && grep -q 'cannot be read as JSON' <<< "$out" && ok "an unparseable file: exit 1, not reported as clean" || bad "bad json ($rc): $out"
rm -f "$HOME/.claude/settings.json"

echo "== a job-lane run that passes its own --settings carries the pins inside it (only the last --settings counts)"
. "$LIB_QUESTION"
qs_json() { qs_flags; local i; for i in "${!QS_FLAGS[@]}"; do [ "${QS_FLAGS[$i]}" != --settings ] || printf '%s' "${QS_FLAGS[$((i+1))]}"; done; }
j=$(QS_ON_JOB_LANE=1 SALA_JOB_LANE=bedrock qs_json)
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); assert d["env"]==json.loads(sys.argv[2])["env"] and d["hooks"]["PreToolUse"]' "$j" "$(pins b-opus b-sonnet b-haiku:0)" 2>/dev/null \
    && ok "the question sweep on bedrock: the hook and the pins in one value" || bad "settings: $j"
j=$(SALA_JOB_LANE=bedrock qs_json)
python3 -c 'import json,sys; d=json.loads(sys.argv[1]); assert "env" not in d and d["hooks"]' "$j" 2>/dev/null && ok "a run that is not on the job lane: the hook alone" || bad "settings off the job lane: $j"

[ "$fail" = 0 ] && echo "lanesettings: pass" || echo "lanesettings: FAIL"
exit $fail
