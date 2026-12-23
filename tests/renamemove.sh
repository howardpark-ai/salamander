#!/usr/bin/env bash
# `sala rename` moves what is keyed by the session's name outside the state tables (lib/common.sh, "A RENAME MOVES THE SETTINGS AND THE HISTORY"): the config values
# SALA_CHAT_SESSION, SALA_PSET_TARGET and SALA_HELP_SESSION equal to OLD become NEW, and the rows of lanes.log, models.log and sleep.log (and sleep.log.1) whose session
# column is exactly OLD become NEW; the web page's profile/OLD.json and avatars/OLD.* move to NEW, never over a file there. Checked on the two helpers, in an isolated HOME with no tmux and no claude: a count run writes nothing and names what it would move;
# the apply moves only exact matches (OLD=a leaves a-b and xa alone, a value that merely contains OLD, a commented line and an unrelated setting); quotes, a trailing comment,
# the file mode and a symlinked config survive; the settings are named, their values never printed; a second run moves nothing and rewrites nothing; no file at all is no error.
# The end-to-end rename (a sleeper with no tmux session, and a dry run) is in tests/renamesleeper.sh. Usage: bash tests/renamemove.sh (exit 0 = pass; ~3 s)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_CHAT_SESSION SALA_PSET_TARGET SALA_HELP_SESSION
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
export HOME=$(mktemp -d); export SALA_TZ=Etc/UTC
trap 'rm -rf "$HOME" 2>/dev/null; true' EXIT
export SALA_CONFIG="$HOME/cfg/config"; mkdir -p "$HOME/cfg"
. "$ROOT/lib/common.sh"
mkdir -p "$SALA_STATE_DIR"
T=$'\t'
cat > "$SALA_CONFIG" <<'CFG'
# a comment: SALA_CHAT_SESSION=demo-a
SALA_CHAT_SESSION=demo-a
export SALA_PSET_TARGET="demo-a"   # the pset
SALA_HELP_SESSION='demo-a-b'
SALA_OTHER=demo-a
#SALA_HELP_SESSION=demo-a
SALA_SLEEP_QUIET=100
CFG
chmod 640 "$SALA_CONFIG"
for l in "$SALA_LANE_LOG" "$SALA_MODEL_LOG" "$SALA_SLEEP_LOG" "$SALA_SLEEP_LOG.1"; do
    printf '2026-01-01T00:00:00+00:00\tset\tdemo-a\tteam\twho\n2026-01-01T00:00:01+00:00\tset\tdemo-a-b\tteam\twho\n2026-01-01T00:00:02+00:00\tset\txdemo-a\tdemo-a\twho\n' > "$l"
done
chmod 600 "$SALA_LANE_LOG"
cfg0=$(slurp "$SALA_CONFIG"); logs0=$(slurp "$SALA_LANE_LOG")

echo "== a count run names what it would move and writes nothing"
out=$(rename_config_move demo-a demo-new count); echo "$out" | tr '\n' ' '; echo
[ "$out" = "$(printf 'SALA_CHAT_SESSION\nSALA_PSET_TARGET')" ] && ok "the two settings equal to OLD are named" || bad "count settings: $out"
out=$(rename_history_move demo-a demo-new count)
[ "$(printf '%s\n' "$out" | grep -c ': 1$')" = 4 ] && ok "one row a log, four logs" || bad "count rows: $out"
[ "$(slurp "$SALA_CONFIG")" = "$cfg0" ] && [ "$(slurp "$SALA_LANE_LOG")" = "$logs0" ] && ok "nothing was written" || bad "a count run wrote"

echo "== apply moves exact matches only"
out=$(rename_config_move demo-a demo-new apply); rc=$?
[ "$rc" = 0 ] && has "$(slurp "$SALA_CONFIG")" "SALA_CHAT_SESSION=demo-new" && has "$(slurp "$SALA_CONFIG")" 'export SALA_PSET_TARGET="demo-new"   # the pset' \
    && ok "values moved, quotes and the trailing comment kept" || bad "config: $(slurp "$SALA_CONFIG")"
has "$(slurp "$SALA_CONFIG")" "SALA_HELP_SESSION='demo-a-b'" && has "$(slurp "$SALA_CONFIG")" "SALA_OTHER=demo-a" && has "$(slurp "$SALA_CONFIG")" "#SALA_HELP_SESSION=demo-a" && has "$(slurp "$SALA_CONFIG")" "# a comment: SALA_CHAT_SESSION=demo-a" \
    && ok "a-b, another setting, a commented line and a comment are untouched" || bad "config over-matched: $(slurp "$SALA_CONFIG")"
[ "$(stat -c %a "$SALA_CONFIG")" = 640 ] && ok "the config keeps its mode" || bad "mode $(stat -c %a "$SALA_CONFIG")"
rename_history_move demo-a demo-new apply >/dev/null; rc=$?
[ "$rc" = 0 ] && [ "$(cut -f3 "$SALA_MODEL_LOG" | paste -sd,)" = "demo-new,demo-a-b,xdemo-a" ] && [ "$(cut -f3 "$SALA_SLEEP_LOG.1" | paste -sd,)" = "demo-new,demo-a-b,xdemo-a" ] \
    && [ "$(cut -f4 "$SALA_MODEL_LOG" | paste -sd,)" = "team,team,demo-a" ] && ok "column 3 moved in every log; a-b, xa and a value in another column stayed" || bad "logs: $(slurp "$SALA_MODEL_LOG")"
[ "$(stat -c %a "$SALA_LANE_LOG")" = 600 ] && ok "a log keeps its mode" || bad "log mode"

echo "== a second run moves nothing and rewrites nothing"
cfg1=$(slurp "$SALA_CONFIG"); ino=$(stat -c %i "$SALA_CONFIG" "$SALA_LANE_LOG")
[ -z "$(rename_config_move demo-a demo-new apply)" ] && [ -z "$(rename_history_move demo-a demo-new apply)" ] && [ "$(slurp "$SALA_CONFIG")" = "$cfg1" ] && [ "$(stat -c %i "$SALA_CONFIG" "$SALA_LANE_LOG")" = "$ino" ] \
    && ok "idempotent: no output, same files" || bad "second run changed something"

echo "== a symlinked config is followed, and a missing file is no error"
mv "$SALA_CONFIG" "$HOME/cfg/real"; ln -s real "$SALA_CONFIG"
out=$(rename_config_move demo-new demo-b apply)
[ -L "$SALA_CONFIG" ] && has "$(slurp "$HOME/cfg/real")" "SALA_CHAT_SESSION=demo-b" && ok "the link stays and its target moved" || bad "symlink: $out"
rm -f "${SALA_CONFIG:?}" "${SALA_LANE_LOG:?}" "${SALA_SLEEP_LOG:?}.1"
rename_config_move a b apply >/dev/null && rename_history_move a b apply >/dev/null && ok "no config and missing logs: rc 0" || bad "missing files"

echo "== the web page's picture and name follow the rename, and nothing under the new name is overwritten"
export SALA_CONFIG="$HOME/cfg/config"; mkdir -p "$HOME/cfg/profile" "$HOME/cfg/avatars"
echo '{"name":"Ada"}' > "$HOME/cfg/profile/demo-a.json"; echo art > "$HOME/cfg/avatars/demo-a.svg"; echo other > "$HOME/cfg/profile/demo-a-b.json"
profile_rename demo-a demo-new && [ -f "$HOME/cfg/profile/demo-new.json" ] && [ -f "$HOME/cfg/avatars/demo-new.svg" ] && [ ! -e "$HOME/cfg/profile/demo-a.json" ] \
    && [ ! -e "$HOME/cfg/avatars/demo-a.svg" ] && [ -f "$HOME/cfg/profile/demo-a-b.json" ] && ok "both moved, a longer name's file stays" || bad "profile move"
echo mine > "$HOME/cfg/profile/demo-a.json"
! profile_rename demo-a demo-new && has "$(slurp "$HOME/cfg/profile/demo-new.json")" Ada && [ -f "$HOME/cfg/profile/demo-a.json" ] && ok "a taken name keeps its file" || bad "profile overwrite"
profile_rename nobody somebody && ok "nothing to move: rc 0" || bad "profile empty"

[ "$fail" = 0 ] && echo "renamemove: pass" || echo "renamemove: FAIL"
exit $fail
