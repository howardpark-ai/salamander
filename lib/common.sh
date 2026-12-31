# lib/common.sh — configuration, Claude Code registry/transcript access, tmux helpers.
# Sourced by bin/salamander before the subcommand. Everything Claude-Code-internal that
# the tool depends on is pinned HERE, so a CLI change is a one-file fix:
#   - live registry  ~/.claude/sessions/<pid>.json   fields: pid sessionId name status
#                    statusUpdatedAt tmux bridgeSessionId version
#   - transcripts    ~/.claude/projects/<cwd-slug>/<sessionId>.jsonl   (slug: / and . → -)
#   - task scratch   /tmp/claude-<uid>/<cwd-slug>/<sessionId>/{tasks,subagents}
#   - feedback drafts ~/.claude/feedback/drafts/<id>.json  field status: queued|submitted|discarded|expired
#   - launcher       `claude` on PATH; `claude update` moves a symlink, live processes keep
#                    the old binary → compare the registry's `version` (or the exe's basename)
#                    with the launcher target's basename
# Process inspection goes through the proc_* helpers below (ps/lsof) — no /proc reads elsewhere,
# so the same code runs on Linux and macOS.

SALA_CONFIG="${SALA_CONFIG:-$HOME/.config/salamander/config}"
unset SALA_NOTICE_VMS SALA_NOTICE_VMS_FROM   # from the config file alone, never the caller's environment
[ -r "$SALA_CONFIG" ] && . "$SALA_CONFIG"
: "${SALA_RC_SESSION:=claude-rc}"                 # tmux session hosting `claude remote-control`
: "${SALA_SHELL_SESSION:=sala-shell}"             # tmux session of the web UI's shell drawer: a plain login bash, never a Claude pane;
                                                  # the web app reads this same setting from the config file and tells the page the name
: "${SALA_RC_NAME:=rc-scratch}"                   # the server's pre-created session title
: "${SALA_RC_CAPACITY:=32}"                       # served sessions (CLI default 32)
: "${SALA_RC_RESTART_DELAY:=30}"                  # seconds between server relaunches
: "${SALA_TZ:=}"                                  # timezone for names/logs and every time sala shows (an IANA name); empty = this machine's local time
: "${SALA_BACK_CWD:=}"                            # the background brief's folder: `spawn --role back` starts there without --cwd (empty = $HOME), and every wake and relaunch of a back agent runs there (empty = it keeps its folder; back_cwd_r; the exception is under THE FOLDER OF A BACK AGENT)
: "${SALA_SPAWN_CWD:=}"                           # where `spawn` starts a session given no --cwd and no folder of its role below (empty = $HOME)
: "${SALA_SLACK_CWD:=}"                           # where `spawn --role front --surface slack` starts without --cwd (the directory of the Slack brief); empty = the spawn is refused (no fallback)
: "${SALA_SCOPES:=}"                              # the scopes sessions are named by (<scope>-<project>-…), space-separated; empty = none. The web UI takes them from this first, and from stackshot's own settings file only when this is empty or unset
: "${SALA_DEFAULT_SCOPE:=}"                       # the scope a page outside every scope's directory is named in; empty = the first of SALA_SCOPES
: "${SALA_HELP_SESSION:=}"                       # web UI only: the session the overview's Get Help chip opens; empty = no chip
: "${SALA_CHAT_SESSION:=}"                       # the one session that is the owner's chat (web UI: its sidebar entry and strip, /chat opens it); set, it is the one front agent (chat_session_set); empty = none is configured
: "${SALA_CHAT_NAME:=}"                          # web UI only: what the chat session's entry calls it; empty = the part of the session name after its last hyphen, capitalized
: "${SALA_BRAND_SUFFIX:=}"                        # web UI only: what follows "salamander" in its title bar (salamander : <suffix>); empty = "salamander" alone
: "${SALA_OWNER_NAME:=the owner}"                # what runtime text calls the human running this machine ("the owner" reads naturally in "<name>'s words"); it is also the name in the `[for <name>]` line-1 marker, so it must equal stackshot's [instance] owner. The web app reads it the same way
# cleaned once, here: the name lands inside double-quoted strings, a remote shell's -p "..." and sed/awk programs, so only letters, digits, space . _ ' - stay
SALA_OWNER_NAME=$(printf '%s' "$SALA_OWNER_NAME" | tr -cd "[:alnum:] ._'-")
SALA_OWNER_NAME="${SALA_OWNER_NAME:0:40}"; [ -n "${SALA_OWNER_NAME//[[:space:]]/}" ] || SALA_OWNER_NAME="the owner"
export SALA_OWNER_NAME                            # python helpers (guard, question, permissions) read it from the environment
: "${SALA_OWNER_LANG:=}"                           # the language the owner reads the one-off helper's stuck sentence in (op_brief): ko = Korean; empty or anything else = English, as before
SALA_OWNER_LANG=$(printf '%s' "$SALA_OWNER_LANG" | tr -cd '[:alpha:]' | tr '[:upper:]' '[:lower:]')
: "${SALA_LOG_DIR:=$HOME/.claude}"                # revive/rc logs + rc stop marker
case $SALA_LOG_DIR in /*) ;; *) SALA_LOG_DIR=$HOME/$SALA_LOG_DIR;; esac   # a relative folder is under $HOME, as sala-web reads it (web/src/sala_web/config.py): never under a process's own working directory
: "${SALA_RESURRECT_DIR:=$HOME/.local/share/tmux/resurrect}"   # tmux-resurrect saves (the pane map lived here once; a symlink stays)
: "${SALA_RESURRECT_SAVE:=$HOME/.tmux/plugins/tmux-resurrect/scripts/save.sh}"   # full snapshot (spawn runs it)
: "${SALA_CLAUDE:=$(command -v claude 2>/dev/null || echo "$HOME/.local/bin/claude")}"
: "${SALA_SPAWN_PREFIX:=scratch}"                 # auto-generated name prefix
: "${SALA_SNAPSHOT_CMD:=}"                        # replaces the direct save.sh call in `snapshot` (e.g. a systemd user service)
: "${SALA_SNAPSHOT_DELAY:=4}"                     # seconds a `snapshot` waits to coalesce a burst of events
# ssh aliases `update --fleet` also updates (CLI only, no panes). Unset or empty: none. The word `@fleet-names` in the value (alone or beside plain hosts) is replaced in place
# by the fleet names file's rows tagged `sala-fleet-host` that are not retired (lib/machines.py fleet-hosts); no readable names file or no tagged row: nothing, no error.
: "${SALA_FLEET_HOSTS:=}"
case " $SALA_FLEET_HOSTS " in *" @fleet-names "*)
    _sala_exp=""; _sala_fn="${SALA_FLEET_NAMES:-}"; _sala_fn="${_sala_fn/#\~/$HOME}"
    if [ -n "$_sala_fn" ] && [ -f "$_sala_fn" ] && [ -r "$_sala_fn" ] && [[ "$(<"$_sala_fn")" == *sala-fleet-host* ]]; then
        _sala_exp=$(SALA_FLEET_NAMES="$_sala_fn" SALA_MACHINE_FOLLOW_MACHINES="${SALA_MACHINE_FOLLOW_MACHINES:-}" python3 "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/lib/machines.py" fleet-hosts 2>/dev/null | tr '\n' ' ') || _sala_exp=""
    fi
    _sala_new=""
    case $- in *f*) _sala_noglob=1;; *) _sala_noglob=0; set -f;; esac   # a `*` in the setting stays a word, not the folder's file names
    for _sala_w in $SALA_FLEET_HOSTS; do
        if [ "$_sala_w" = "@fleet-names" ]; then _sala_new+="$_sala_exp"; else _sala_new+="$_sala_w "; fi
    done
    [ "$_sala_noglob" = 1 ] || set +f
    SALA_FLEET_HOSTS="${_sala_new% }"
    unset _sala_fn _sala_exp _sala_new _sala_w _sala_noglob ;;
esac
: "${SALA_FLEET_POST_CMD:=}"                      # (older name; SALA_POST_UPDATE_CMD supersedes it)
: "${SALA_POST_UPDATE_CMD:=$SALA_FLEET_POST_CMD}"  # run after ANY CLI update attempt (local recycle --update, update --fleet, provision): e.g. bump a version dashboard
: "${SALA_POST_RECYCLE_CMD:=}"                    # run once at the end of every recycle and clean reboot of THIS box (see post_recycle_hook)
: "${SALA_WATCH_COOLDOWN:=600}"                   # seconds before `watch` repeats the same heal
: "${SALA_WATCH_NOTIFY_CMD:=}"                    # `watch` pipes each heal/alert message into this (sh -c)
: "${SALA_NEVER_START_FILE:=}"                     # a file of session names another machine owns: never started or taken here (name_start_ok)
: "${SALA_ONLY_START_FILE:=}"                      # set: a file of the only session names this machine starts or takes (name_start_ok)
: "${SALA_NO_RELAUNCH:=}"                         # tmux sessions sala never relaunches or restores (space-separated; see no_relaunch)
: "${SALA_RETRY_EVERY:=300}"                      # recycle: seconds between retries of transiently skipped panes
: "${SALA_RETRY_WINDOW:=7200}"                     # recycle: how long the retry worker keeps trying
: "${SALA_PAUSE_AFTER:=60}"                        # relaunch: seconds a pane may hold a relaunch, after the stop notice it is sent, before it is paused (its claude stopped by pid, resumed, left a note: docs/recycle.md); 0 or off = wait for idle, as before (THE PAUSE, below)
: "${SALA_PAUSE_SCOPE:=all}"                       # pause: whose turn may be paused: all (every session, front agents included; the default) | background (back agents only; a front agent waits for its turn to end) | off
: "${SALA_STOP_NOTICE:=on}"                        # pause: on = a busy pane a relaunch must take down is first sent a one-time stop notice (stop, leave a note, end with sala ready); off = no notice
: "${SALA_PAUSE_QUIET:=120}"                       # pause: a pane with a client attached that was active this recently is somebody's, never interrupted
: "${SALA_PAUSE_GAP:=1800}"                        # pause: the busy clock restarts when the pane was last seen busy longer ago than this (busy continuously, not on and off)
: "${SALA_PAUSE_TTL:=900}"                         # pause: seconds a paused pane's marker holds (the relaunch must follow within it)
: "${SALA_PAUSE_RETRY:=120}"                       # pause: seconds before a pause that did not take (its turn may not be cut, or the pane was not idle once its turn was over) is tried again, for the first SALA_PAUSE_TRIES tries
: "${SALA_PAUSE_TRIES:=5}"                         # pause: how many failed tries are retried at SALA_PAUSE_RETRY; later ones are SALA_PAUSE_AFTER apart (the clock is never cleared by a failure)
: "${SALA_NO_PAUSE:=}"                             # tmux sessions whose turn is never interrupted (space-separated): they hold work that cannot be redone; they wait for idle as before
: "${SALA_HOLD_MAX:=1800}"                         # relaunch: the longest a session is held (refused new background work) for one relaunch, in seconds from the first time its waiting flag went up; past it the refusal is lifted, the session is told, no pause is tried, and the relaunch waits for the pane to be free; 0 or off = held as long as the relaunch waits; a reboot's drain is never capped (THE CAP, below)
: "${SALA_LATER_RETELL:=3600}"                     # watch, deferred list: seconds a held pane waits before it is told again
: "${SALA_LATER_RETELL_MAX:=3}"                    # watch, deferred list: how many times it is told again, at most
: "${SALA_LATER_LIMIT:=10800}"                     # watch, deferred list: seconds held before one post names the pane and its stuck commands
# the flag, the job and the waits (Wed Oct 28th 2026; "recycle sets" below). 0 turns a wait off.
: "${SALA_RECYCLE_GATHER:=600}"                    # watch: a flag raised while a job is unfinished waits until this many seconds pass with no newer flag ...
: "${SALA_RECYCLE_GATHER_MAX:=1800}"               # ... and never longer than this after the first flag gathered, then the job resets ONCE (lib/watch.sh, recycle_job_gate)
: "${SALA_RECYCLE_REST:=1800}"                     # a pane relaunched less than this long ago is not relaunched again for a routine flag (recycle_rest_left)
: "${SALA_SELF_WAIT:=900}"                         # recycle: how long the self-worker waits for the invoking pane to go idle
: "${SALA_EXIT_WAIT:=30}"                          # relaunch: seconds to wait for a typed /exit to land (the pane back at its shell)
: "${SALA_RESUME_WAIT:=30}"                        # relaunch: seconds to wait for the resumed claude to come up in its pane
: "${SALA_RESUME_DIALOG_WAIT:=10}"                 # relaunch: seconds the resumed claude is watched for "Resume this conversation?", which is answered Resume
: "${SALA_PANE_SHELL_WAIT:=10}"                    # restore, revive --cwd: seconds a pane just created gets to finish starting its shell before revive reads it (0 = no wait)
: "${SALA_RESUME_LOOK:=5}"                        # relaunch: looks (0.2 s apart) at the pane after the resume line's Enter before asking whether the line is still unsent
: "${SALA_RESUME_SEND_RETRIES:=2}"                 # relaunch: how many times a resume line found unsent at the prompt gets another Enter / C-j
: "${SALA_IDLE_SETTLE:=10}"                        # is_idle: a registry row idle for less than this many seconds still counts as busy
: "${SALA_HOLD_SETTLE:=3}"                         # revive: seconds between the inbox holds (every pane of the sweep) and the first /exit: a line handed out just before the hold becomes a turn the idle re-check sees
: "${SALA_SPAWN_SETTLE:=3}"                        # spawn: seconds after claude starts before /rename is typed (the composer ready)
: "${SALA_RENAME_SETTLE:=5}"                       # spawn: seconds after /rename before the registry is read for the new name
: "${SALA_HEARTBEAT_REPO:=}"                      # `heartbeat` publishes into this git checkout (empty = off); see lib/heartbeat.sh
: "${SALA_HEARTBEAT_DIR:=}"                       # store path inside that repo
: "${SALA_FLEET_NAMES:=}"                         # TSV hostname → fleet name → letter (heartbeat)
SALA_REG_DIR="$HOME/.claude/sessions"
SALA_PROJECTS="$HOME/.claude/projects"
# sala's own state lives in the XDG state dir (convention): the pane map (a ledger, see below) with its log,
# freeze files and map-history/. It was $SALA_RESURRECT_DIR/claude-pane-map.tsv until then; ledger_migrate (the end of
# this file) moves it once and leaves a symlink there, so tmux-resurrect-era tooling still finds it.
SALA_STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/salamander"
: "${SALA_SIDECAR:=$SALA_STATE_DIR/pane-map.tsv}"
SALA_SIDECAR_OLD="$SALA_RESURRECT_DIR/claude-pane-map.tsv"
SALA_DRAFTS_DIR="$HOME/.claude/feedback/drafts"
SALA_READY_DIR="$HOME/.claude/salamander-ready"     # `ready` markers, one per conversation uuid
: "${SALA_READY_TTL:=3600}"                          # a ready marker older than this is ignored
: "${SALA_READY_WAIT:=90}"                           # retry worker: how long to wait for a `ready` pane's turn to end
: "${SALA_BOOT_GRACE:=900}"                          # post-boot report: wait this long after boot for revive's summary …
: "${SALA_BOOT_DEADLINE:=1800}"                      # … and this long for a clean reboot's boot half, then deliver anyway
SALA_BOOT_REC="$SALA_LOG_DIR/salamander-boot-revive" # the first full revive of each boot: boot id, time, summary
# THE BUSY RECORD and THE WAITING FLAG (lib/hook.sh): two Claude Code
# settings hooks give the busy check an exact answer and give a session word of a relaunch waiting for it. Their state:
SALA_BUSY_DIR="$SALA_STATE_DIR/busy"         # busy/<uuid>: what the Stop hook found in flight when the session's last turn ended
SALA_WAITING_DIR="$SALA_STATE_DIR/waiting"   # waiting/<uuid>: a relaunch sala started waits for this pane (+ <uuid>.told once its hook said so)
SALA_HELD_DIR="$SALA_STATE_DIR/held"         # held/<uuid>: this session was told it is held; kept until that hold ends (hold_ended)
SALA_CAP_DIR="$SALA_STATE_DIR/holdcap"       # holdcap/<uuid>: the clock of the relaunch holding it (THE CAP), <uuid>.run: the process relaunching it right now
SALA_HOLD_CAP_WHY="the longest sala holds one"   # the cap's note says it; lib/note.sh tells that note from the other "[hold] " ones by it
# the line the PostToolUse hook adds to a waiting session's context, once per relaunch;
# <what> becomes the relaunch's kind in words (relaunch_what below), <cap> the longest the hold lasts (hold_cap_words_r; empty when it
# has none). One place for the text: here, or the config's override.
# DRAIN MODE (SALA_DRAIN, default on; docs/recycle.md): while the flag stands, for SALA_HOLD_MAX at most (THE CAP), the session's own PreToolUse
# hook (`hook pre-tool`) refuses a new background subagent, monitor or background shell, so the line says so; with SALA_DRAIN=off nothing is
# refused and it keeps the older request.
: "${SALA_DRAIN:=on}"   # set, so `sala config` (which prints it under set -u) finds a value
case "$SALA_DRAIN" in 0|off|no|false) _sala_drain_words="start no new subagent, monitor or background task until you are relaunched, or sala tells you the wait ended without a relaunch<cap>";; *) _sala_drain_words="from now on a new background subagent, monitor or background shell is refused until the relaunch, or until sala tells you the wait ended without one<cap>";; esac
[ -n "${SALA_RELAUNCH_WAITING_TEXT:-}" ] || SALA_RELAUNCH_WAITING_TEXT='[sala] A <what> is waiting for this session. Bring your work to a checkpoint: finish this turn; '"$_sala_drain_words"' (each one still running holds the relaunch up). Stop your own background watches (TaskStop) and put what they were waiting for in a `sala note "<step>"` before `sala ready`. If a step must wait until after the relaunch, or work is half done, leave it with `sala note "<step>"` (or set the board item'\''s recycle flag), then run `sala ready` as the turn'\''s last call.'
unset _sala_drain_words
# the reason a drained session's PreToolUse hook gives for a refused call: <call> = a background subagent | a monitor | a background shell command, <what> = the relaunch's kind in words
[ -n "${SALA_DRAIN_DENY_TEXT:-}" ] || SALA_DRAIN_DENY_TEXT='[sala] Refused: <call> would outlive this turn, and a <what> is waiting for this session (anything still running holds the relaunch up). Finish this turn without starting it. Leave `sala note "<next step>"` for anything that must continue after the relaunch, and run `sala ready` as the turn'\''s last call. This refusal ends with the relaunch, or when the wait ends without one<cap> (sala then tells you).'

# THE OWNER RECORD AND THE START GATE (lib/owner.py; docs/stackshot-contracts.md, "The owner record"). Stackshot keeps which machine may run each session. With SALA_OWNER_GATE on,
# every path that starts a claude asks first (owner_start_ok): spawn, revive (and --self), restore, wake, unpark, the watch's deferred and bare-pane heals, the sdk pane, rename
# (the record goes with the name). A session whose record does not name this machine, or that has no record, is not started. Off (the default): nothing is asked.
# The one way round is a person's, while stackshot does not answer: `salamander owner start` (lib/owner.sh), whose own children alone owner.py lets through (by_hand).
: "${SALA_OWNER_GATE:=off}"
# THE MOVE'S TRANSPORT (lib/move.sh): the command that reaches another machine; empty (the default) = `salamander move` refuses
: "${SALA_MOVE_TRANSPORT:=}"

cs_print_config() {
    for v in SALA_CONFIG SALA_RC_SESSION SALA_SHELL_SESSION SALA_RC_NAME SALA_RC_CAPACITY SALA_RC_RESTART_DELAY SALA_TZ SALA_BACK_CWD SALA_SLACK_CWD SALA_SPAWN_CWD SALA_SCOPES SALA_DEFAULT_SCOPE SALA_BRAND_SUFFIX SALA_HELP_SESSION SALA_CHAT_SESSION SALA_CHAT_NAME SALA_OWNER_NAME SALA_OWNER_LANG SALA_LOG_DIR \
             SALA_RESURRECT_DIR SALA_RESURRECT_SAVE SALA_CLAUDE SALA_SPAWN_PREFIX SALA_SNAPSHOT_CMD SALA_SNAPSHOT_DELAY SALA_FLEET_HOSTS SALA_POST_UPDATE_CMD SALA_POST_RECYCLE_CMD SALA_WATCH_COOLDOWN SALA_WATCH_NOTIFY_CMD SALA_RETRY_EVERY SALA_RETRY_WINDOW SALA_READY_TTL SALA_READY_WAIT SALA_RELAUNCH_WAITING_TEXT SALA_DRAIN SALA_DRAIN_DENY_TEXT SALA_HOLD_MAX SALA_BOOT_GRACE SALA_BOOT_DEADLINE SALA_HEARTBEAT_REPO SALA_HEARTBEAT_DIR SALA_FLEET_NAMES SALA_REG_DIR SALA_PROJECTS SALA_STATE_DIR SALA_SIDECAR SALA_LEDGER_LOG SALA_SESSIONS SALA_SESSIONS_FILE SALA_MOD_DIR SALA_MOD_WAIT \
             SALA_LANES SALA_LANE_API_KEY_FILE SALA_LANE_API_WORKSPACE_FILE SALA_LANE_API_MCP_CONFIG SALA_LANE_TEAM_DIR SALA_LANE_SUBSCRIPTION3_DIR SALA_LANE_SDK_PIN SALA_LANE_SDK_CMD \
             SALA_LANE_CONNECTOR_CHECK SALA_LANE_CONNECTORS_TIMEOUT \
             SALA_LANE_SUBSCRIPTION1_TOKEN_FILE SALA_LANE_SUBSCRIPTION2_TOKEN_FILE SALA_LANE_SUBSCRIPTION3_TOKEN_FILE \
             SALA_LANE_BEDROCK_PROFILE SALA_LANE_BEDROCK_CREDENTIALS_FILE SALA_LANE_BEDROCK_PREFIX SALA_LANE_BEDROCK_OPUS_MODEL SALA_LANE_BEDROCK_SONNET_MODEL SALA_LANE_BEDROCK_HAIKU_MODEL \
             SALA_LANE_AWSPLATFORM_PROFILE SALA_LANE_AWSPLATFORM_CREDENTIALS_FILE SALA_LANE_AWSPLATFORM_WORKSPACE_ID SALA_LANE_AWSPLATFORM_OPUS_MODEL SALA_LANE_AWSPLATFORM_SONNET_MODEL SALA_LANE_AWSPLATFORM_HAIKU_MODEL \
             SALA_LANE_MAX_SUBSCRIPTION SALA_LANE_MAX_ORG SALA_LANE_TEAM_SUBSCRIPTION SALA_LANE_TEAM_ORG SALA_MODELS SALA_JOB_LANE SALA_STACKSHOT_WEB SALA_IDLE_SLEEP SALA_SLEEP_QUIET SALA_SLEEP_AFTER SALA_SLEEP_PER_TICK SALA_AGENT_SLEEP SALA_AGENT_SLEEP_AFTER SALA_AGENT_SLEEP_PER_TICK SALA_AGENT_SLEEP_QUIET SALA_AGENT_SLEEP_RETRY SALA_ACTIVITY_CMD SALA_OWNER_GATE SALA_MOVE_TRANSPORT SALA_NEVER_START_FILE SALA_ONLY_START_FILE \
             SALA_NOTICE_VMS SALA_NOTICE_VMS_FROM; do
        printf '%-20s %s\n' "$v" "${!v}"
    done
    printf '%-20s %s\n' "lane default" "$(lane_default)"   # state, not config (sala lane default <lane>; lanes above)
    printf '%-20s %s\n' SALA_SESSION_URL "$(session_url_template)"   # the template in force (unset → a default; SESSION LINKS below)
    printf '%-20s %s\n' SALA_OP_URL "${SALA_OP_URL:-}"   # the operation log page's address, when it is not /op/<id> on that template's origin
}

# cs_date <fmt> [date-args…] — date in SALA_TZ (or local)
cs_date() { if [ -n "$SALA_TZ" ]; then TZ="$SALA_TZ" date "$@"; else date "$@"; fi; }
cs_tzlabel() { [ -n "$SALA_TZ" ] && cs_date '+%Z' || date '+%Z'; }

die() { SALA_DIE_MSG="$*"; echo "✗ $*" >&2; exit 1; }   # SALA_DIE_MSG: what `sala op` logs when it refuses at queue time (op_refused_exit)
# _hostname_r <var> → this box's hostname as `hostname` gives it (the kernel's, /proc/sys/kernel/hostname; the hostname process only without /proc).
# $HOSTNAME is not used: bash honours one exported into the environment, which can be stale. _SALA_HN holds it for the whole run.
_hostname_r() { local _hn_=""; { read -r _hn_ < /proc/sys/kernel/hostname; } 2>/dev/null || :; [ -n "$_hn_" ] || _hn_=$(hostname 2>/dev/null); printf -v "$1" '%s' "$_hn_"; }
_hostname_r _SALA_HN
# date: the two forms sala asks for 170 times in its code (`date +%s`, `date -Is`) answered by the shell's own clock, everything else by the real
# date (a process per call, thousands per test run). The output is the same, TZ= in front of the call included.
_iso_tz_r() { local _iz _it; TZ="$2" printf -v _it '%(%Y-%m-%dT%H:%M:%S)T' -1; TZ="$2" printf -v _iz '%(%z)T' -1; printf -v "$1" '%s%s:%s' "$_it" "${_iz%??}" "${_iz: -2}"; }   # <var> <zone> → `TZ=<zone> date -Is` in it
_iso_now_r() { local _iz _it; printf -v _it '%(%Y-%m-%dT%H:%M:%S)T' -1; printf -v _iz '%(%z)T' -1; printf -v "$1" '%s%s:%s' "$_it" "${_iz%??}" "${_iz: -2}"; }   # <var> → `date -Is` in it, no process
_DATE_FMT_RE='^\+[%A-Za-z0-9 :,._/-]+$'
# _epoch_utc_r <var> <YYYY-MM-DDTHH:MM:SSZ> → the epoch of that UTC instant, by days-from-civil arithmetic; 1 for any other form and for any
# value the real date would refuse or that is outside 1970..2999 (month 13, Feb 30, hour 24, second 60, a year beyond the range): the caller asks date then
_epoch_utc_r() {
    [[ $2 =~ ^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z$ ]] || return 1
    local y=$((10#${BASH_REMATCH[1]})) m=$((10#${BASH_REMATCH[2]})) d=$((10#${BASH_REMATCH[3]})) era doy yoe doe dim
    [ "$y" -ge 1970 ] && [ "$y" -le 2999 ] && [ "$m" -ge 1 ] && [ "$m" -le 12 ] && [ "$d" -ge 1 ] || return 1
    [ "$((10#${BASH_REMATCH[4]}))" -le 23 ] && [ "$((10#${BASH_REMATCH[5]}))" -le 59 ] && [ "$((10#${BASH_REMATCH[6]}))" -le 59 ] || return 1
    case $m in 1|3|5|7|8|10|12) dim=31 ;; 4|6|9|11) dim=30 ;; *) dim=28; (( y % 4 == 0 && (y % 100 != 0 || y % 400 == 0) )) && dim=29 ;; esac
    [ "$d" -le "$dim" ] || return 1
    [ "$m" -le 2 ] && y=$((y - 1))
    era=$((y / 400)); yoe=$((y - era * 400))
    doy=$(( (153 * (m > 2 ? m - 3 : m + 9) + 2) / 5 + d - 1 )); doe=$((yoe * 365 + yoe / 4 - yoe / 100 + doy))
    printf -v "$1" '%s' $(( (era * 146097 + doe - 719468) * 86400 + 10#${BASH_REMATCH[4]} * 3600 + 10#${BASH_REMATCH[5]} * 60 + 10#${BASH_REMATCH[6]} ))
}
# date: the forms sala asks for thousands of times a test run are answered by the shell: now as epoch or ISO, `+FORMAT` of now, of
# `-d @EPOCH` (with -u: in UTC) and the epoch of an ISO `…Z` instant. A format with GNU's own %N or %:z, and every other form, goes to the real date.
date() {
    local _e _f _u=""
    case "$*" in
        +%s) printf '%(%s)T\n' -1; return ;;
        -Is) local _i; _iso_now_r _i; printf '%s\n' "$_i"; return ;;
    esac
    if [ $# -eq 1 ] && [[ $1 =~ $_DATE_FMT_RE && $1 != *%N* && $1 != *%:* ]]; then printf "%(${1#+})T\n" -1; return; fi
    if [ "${1:-}" = -u ] && [ $# -ge 3 ]; then _u=1; shift; fi
    if [ $# -eq 3 ] && [ "$1" = -d ]; then
        _f=$3
        if [[ $2 =~ ^@[0-9]{1,11}$ ]] && [[ $_f =~ $_DATE_FMT_RE && $_f != *%N* && $_f != *%:* ]] && [ "$_WHEN_TZ" = 1 ]; then
            _e=$((10#${2#@}))   # base 10: printf would read @012 as octal
            if [ -n "$_u" ]; then TZ=UTC printf "%(${_f#+})T\n" "$_e"; else printf "%(${_f#+})T\n" "$_e"; fi; return
        fi
        if [ "$_f" = +%s ] && _epoch_utc_r _e "$2"; then printf '%s\n' "$_e"; return; fi
    fi
    if [ -n "$_u" ]; then command date -u "$@"; else command date "$@"; fi
}
# mkdir: `mkdir -p` of directories that exist is answered by the shell (1700 processes in a test run, one on nearly every state write);
# anything else, and every other form, goes to the real mkdir.
mkdir() {
    if [ "${1:-}" = -p ] && [ $# -gt 1 ]; then
        local _m _all=1
        for _m in "${@:2}"; do [ -d "$_m" ] || { _all=0; break; }; done
        [ "$_all" = 0 ] || return 0
    fi
    command mkdir "$@"
}
# _when_r <var> <epoch> [day] → "Mon Oct 12th 21:22" ("Mon Oct 12th" with `day`) in SALA_TZ (this machine's local time when unset), by the shell's own
# strftime (bash's printf '%(…)T' honours a TZ set for the one call): no `date` process. A word that is no epoch goes to the real date, as it always did.
# (a bash whose printf does not follow a TZ set for the one call, as some before 5.0, gets the date process: probed once, with a fixed POSIX zone one hour ahead)
_WHEN_TZ=0; TZ=UTC-1 printf -v _p '%(%H)T' 0 2>/dev/null && [ "$_p" = 01 ] && _WHEN_TZ=1; unset _p
_when_p() {  # <var> <strftime format> <epoch> → the shell's strftime in SALA_TZ; with none set, no TZ is given (TZ="" would be UTC), so the machine's own zone applies
    if [ -n "$SALA_TZ" ]; then TZ="$SALA_TZ" printf -v "$1" "%($2)T" "$3"; else printf -v "$1" "%($2)T" "$3"; fi
}
_when_d() {  # <var> <date format> <epoch> → the real date, the same way
    local _o
    if [ -n "$SALA_TZ" ]; then _o=$(TZ="$SALA_TZ" command date -d "@$3" "$2" 2>/dev/null || TZ="$SALA_TZ" command date -r "$3" "$2")
    else _o=$(command date -d "@$3" "$2" 2>/dev/null || command date -r "$3" "$2"); fi
    printf -v "$1" '%s' "$_o"
}
_when_r() {
    local d suf o="" e="${2:-}" fmt
    if [ "$_WHEN_TZ" = 1 ] && [[ $e =~ ^[0-9]+$ ]] && _when_p d '%-d' "$e" 2>/dev/null; then
        case "$d" in 1|21|31) suf=st;; 2|22) suf=nd;; 3|23) suf=rd;; *) suf=th;; esac
        fmt="%a %b $d$suf"; [ "${3:-}" = day ] || fmt="$fmt %H:%M"
        _when_p o "$fmt" "$e"
    else
        _when_d d '+%-d' "$e"
        case "$d" in 1|21|31) suf=st;; 2|22) suf=nd;; 3|23) suf=rd;; *) suf=th;; esac
        fmt="+%a %b $d$suf"; [ "${3:-}" = day ] || fmt="$fmt %H:%M"
        _when_d o "$fmt" "$e"
    fi
    printf -v "$1" '%s' "$o"
}

# _nap <seconds> → a sleep with no process (a sleep per poll): a read with a timeout on a pipe nothing writes to. Falls back to sleep
# where the shell cannot make that pipe (bash before 4.1).
_nap() {
    if [ -z "${_NAP_FD:-}" ]; then { exec {_NAP_FD}<> <(:); } 2>/dev/null || _NAP_FD=sleep; fi
    if [ "$_NAP_FD" = sleep ]; then sleep "$1"; else read -r -t "$1" -u "$_NAP_FD" _ 2>/dev/null || :; fi
}
_now_r() { printf -v "$1" '%(%s)T' -1; }   # <var> → the epoch second in <var>, no process (a $(date +%s) is a subshell even with the function above)
_stamp_age_r() {  # <var> <stamp> → seconds since the first 10 digits of a stamp (a registry statusUpdatedAt in ms), 0-based as `cut -c1-10 | grep -E '^[0-9]+$' || echo 0`
    local _s=${2:0:10} _n; [[ $_s =~ ^[0-9]+$ ]] || _s=0
    printf -v _n '%(%s)T' -1; printf -v "$1" '%s' "$(( _n - _s ))"
}
# The "key=value" state files (the watch's state, sets, operations, the sign-in record…) were read with an awk per lookup and rewritten with a
# grep (the biggest single source of processes in a `watch` run); the shell reads them itself. Same answers as
# awk -F= '$1==k {print substr($0, length(k)+2); exit}': the text after "key=" of the first line that starts so (a line that is the bare key: an empty value).
_kv_first() {  # <file> <key> → that value; nothing for a file that cannot be read
    local line
    { while IFS= read -r line || [ -n "$line" ]; do
          case $line in "$2="*) printf '%s\n' "${line#"$2="}"; return 0 ;; "$2") echo; return 0 ;; esac
      done < "$1"; } 2>/dev/null
    return 0
}
_kv_first_r() {  # <var> <file> <key> → that value in <var> (empty for a missing file, key or value); the shell's own, no subshell
    local _line; printf -v "$1" '%s' ""
    { while IFS= read -r _line || [ -n "$_line" ]; do
          case $_line in "$3="*) printf -v "$1" '%s' "${_line#"$3="}"; return 0 ;; "$3") return 0 ;; esac
      done < "$2"; } 2>/dev/null
    return 0
}
# (a write that changes nothing is skipped, so the file's mtime is the last REAL change: set_prune ages a set by that, not by the last time something re-wrote it —)
_kv_set() {  # <file> <key> <value> [temp tag] → the file's other lines, then "key=value" last, through a temp file and mv; no write at all when it already holds that key exactly once with that value
    local _line _n=0 _same=0 _t="$1.${4:-tmp}.${BASHPID:-$$}"
    { while IFS= read -r _line || [ -n "$_line" ]; do
          if [[ $_line == "$2="* ]]; then _n=$((_n + 1)); [ "${_line#"$2="}" = "$3" ] && _same=1; fi
      done < "$1"; } 2>/dev/null
    [ "$_n" = 1 ] && [ "$_same" = 1 ] && return 0
    { _kv_without "$1" "$2"; printf '%s=%s\n' "$2" "$3"; } > "$_t" && mv -f "$_t" "$1"
}
_key_r() {  # <var> <text> → the text with every byte but A-Za-z0-9_- turned to _ (tr -c 'A-Za-z0-9_-' '_'), for a state key
    local LC_ALL=C; printf -v "$1" '%s' "${2//[^A-Za-z0-9_-]/_}"
}
# _claude_panes_r <var> → "session|pane id|claude pid" for every claude under a tmux pane, one per line (one tmux call and one ps pass, walked here: unmapped_report's walk)
_claude_panes_r() {
    local p pp comm q rest id sess panes ptab d line o=""
    local -A pane=() par=(); local -a claudes=()
    panes=$(tmux list-panes -a -F '#{pane_pid} #{pane_id} #{session_name}' 2>/dev/null)
    while read -r p id sess; do [ -n "$p" ] && pane[$p]="$id|$sess"; done <<< "$panes"
    if [ -r /proc/self/stat ]; then   # the walk read from /proc by the shell: no ps
        _claude_pids_r ptab || ptab=""
        for p in $ptab; do
            q=$p; d=0
            while [ -n "$q" ] && [ "$q" -gt 1 ] 2>/dev/null && [ "$d" -lt 4096 ]; do
                if [ -n "${pane[$q]+x}" ]; then rest=${pane[$q]}; o+="${rest#*|}|${rest%%|*}|$p"$'\n'; break; fi
                line=""; { read -r line < "/proc/$q/stat"; } 2>/dev/null || break
                line=${line##*) }; q=""; read -r _ q _ <<< "$line"
                d=$((d + 1))
            done
        done
        printf -v "$1" '%s' "$o"; return 0
    fi
    ptab=$(ps -e -o pid=,ppid=,comm=)
    while read -r p pp comm; do [ -n "$p" ] || continue; par[$p]=$pp; [ "${comm%% *}" = claude ] && claudes+=("$p"); done <<< "$ptab"
    for p in ${claudes[@]+"${claudes[@]}"}; do
        q=$p
        while [ -n "$q" ] && [ "$q" -gt 1 ] 2>/dev/null; do
            if [ -n "${pane[$q]+x}" ]; then rest=${pane[$q]}; o+="${rest#*|}|${rest%%|*}|$p"$'\n'; break; fi
            q=${par[$q]:-}
        done
    done
    printf -v "$1" '%s' "$o"
}
# _panes_get_r <var> [id] → "session|claude pid" lines ("session|pane id|claude pid" with id); the watch tick's own table when it took one for its scans (_TICK_PANES_SET), else read now
_panes_get_r() {
    local _pgt="" _pgs _pgi _pgp _pgo=""
    if [ -n "${_TICK_PANES_SET:-}" ]; then _pgt=$_TICK_PANES; else _claude_panes_r _pgt; fi
    if [ "${2:-}" = id ]; then printf -v "$1" '%s' "$_pgt"; return 0; fi
    while IFS='|' read -r _pgs _pgi _pgp; do [ -n "$_pgs" ] && _pgo+="$_pgs|$_pgp"$'\n'; done <<< "$_pgt"
    printf -v "$1" '%s' "$_pgo"
}
_kv_all() {  # <file> <key> → the value of every such line
    local line
    { while IFS= read -r line || [ -n "$line" ]; do
          case $line in "$2="*) printf '%s\n' "${line#"$2="}" ;; "$2") echo ;; esac
      done < "$1"; } 2>/dev/null
    return 0
}
_kv_has() {  # <file> <key> → 0 when a line starts "key="
    local _l
    { while IFS= read -r _l || [ -n "$_l" ]; do [[ $_l == "$2="* ]] && return 0; done < "$1"; } 2>/dev/null
    return 1
}
_kv_without() {  # <file> <key> → the file's lines but those starting "key=" (grep -v "^key=")
    local line
    { while IFS= read -r line || [ -n "$line" ]; do
          [[ $line == "$2="* ]] || printf '%s\n' "$line"
      done < "$1"; } 2>/dev/null
    return 0
}
# The tab-separated tables (pane map, lanes.tsv, models.tsv): the first row whose first column is the key, read by the shell (what
# awk -F'\t' '$1==s {…; exit}' gave), into a variable so that a caller needs no subshell either.
_tsv_row_r() {  # <var> <file> <key> → the whole row in <var> (empty when there is none)
    local line t=$'\t'
    printf -v "$1" %s ""
    { while IFS= read -r line || [ -n "$line" ]; do
          [ "${line%%"$t"*}" = "$3" ] && { printf -v "$1" %s "$line"; return 0; }
      done < "$2"; } 2>/dev/null
    return 0
}
_tsv_col_r() {  # <var> <file> <key> <column> → that column of the row ("" for a missing column or row)
    local row k="$4" t=$'\t'
    _tsv_row_r row "$2" "$3"
    while [ "$k" -gt 1 ]; do [[ $row == *"$t"* ]] || { row=""; break; }; row=${row#*"$t"}; k=$((k - 1)); done
    printf -v "$1" %s "${row%%"$t"*}"
}
# THE SESSION TABLES' WRITES (lanes, lane pins, lane homes, the dormant record, models, compact windows).
# tsv_locked <file> <whose> <command…> → the command under <file>.lock (30 s; bare where there is no flock); <whose> heads the
# message printed when the lock is held.
tsv_locked() {
    local f=$1 whose=$2 d; shift 2; _dir "$f" d; mkdir -p "$SALA_STATE_DIR" "$d" 2>/dev/null
    command -v flock >/dev/null 2>&1 || { "$@"; return; }
    ( flock -w 30 3 || { echo "$whose lock is held — not written" >&2; exit 1; }; "$@" ) 3>>"$f.lock"
}
# tsv_table <file> put <key> <row> [sort|keep] [fix] | del <key> [fix] | mv <old> <new>: rewrite the table through a temp file and
# mv, so a reader sees the old file or the new one; rc 1 leaves the old one. Call it under the table's lock. put drops the key's
# rows and appends <row> (sort: then the whole table, in C order); mv renames the key in place, <new>'s own row giving way; <fix>
# is an awk action run on every row first.
tsv_table() {
    local f=$1 op=$2 k=$3 t="$1.t.${BASHPID:-$$}"
    case "$op" in
        put) { [ -r "$f" ] && awk -F'\t' -v OFS='\t' -v s="$k" "${6:-} \$1!=s" "$f"; printf '%s\n' "$4"; } | if [ "${5:-}" = sort ]; then LC_ALL=C sort; else cat; fi > "$t" ;;
        del) awk -F'\t' -v OFS='\t' -v s="$k" "${4:-} \$1!=s" "$f" > "$t" ;;
        mv)  awk -F'\t' -v OFS='\t' -v o="$k" -v n="$4" '$1==n {next} $1==o {$1=n} {print}' "$f" > "$t" ;;
    esac && mv -f "$t" "$f" || { rm -f "$t"; return 1; }
}
# _dir <path> <var> → dirname(path) in <var>, without a fork (every `salamander` call used to start seven dirnames while it loaded this file)
_dir() { local p=$1; while [[ $p == ?*/ ]]; do p=${p%/}; done; case $p in /) ;; */*) p=${p%/*}; while [[ $p == ?*/ ]]; do p=${p%/}; done; p=${p:-/} ;; *) p=. ;; esac; printf -v "$2" %s "$p"; }
# _step_lines <text> → its lines that start with STEP| (printf '%s\n' "$text" | grep '^STEP|', with no process); 1 when there is none
_step_lines() { local _l _n=1; while IFS= read -r _l || [ -n "$_l" ]; do [[ $_l == 'STEP|'* ]] && { printf '%s\n' "$_l" 2>/dev/null; _n=0; }; done <<< "$1"; return "$_n"; }
# _nlines <text> → how many of its lines are not empty (grep -c . over the text, which prints 0 and fails for none; this always succeeds), with no process
_nlines() { local _n=0 _l; while IFS= read -r _l || [ -n "$_l" ]; do [ -n "$_l" ] && _n=$((_n + 1)); done <<< "$1"; echo "$_n"; }
# claude_ver → the version the launcher symlink (SALA_CLAUDE) points at: basename "$(readlink -f …)", one process fewer
claude_ver() { local _p; _p=$(readlink -f "$SALA_CLAUDE" 2>/dev/null); printf '%s\n' "${_p##*/}"; }
# _lastline <text> → its last line (printf '%s\n' "$text" | tail -1 for a text out of $(…), which has no trailing newline), with no process
_lastline() { local _t=$1; printf '%s\n' "${_t##*$'\n'}"; }
# _mkparent <path> → the directory the path lives in exists afterwards (no fork when it already does); mkdir -p's status otherwise
_mkparent() { local d; _dir "$1" d; [ -d "$d" ] || mkdir -p "$d" 2>/dev/null; }
# SESSION LINKS (Tue Oct 13th 2026: term links replace the remote-control links, and the link comes from sala): sala's heartbeat is the one source of session links. The link for a
# session on THIS box — the url of the heartbeat's own rows (lib/heartbeat.sh) and the rename notice (lib/rename.sh) — is
# SALA_SESSION_URL with {name} replaced by the session's name, percent-encoded exactly as JavaScript's encodeURIComponent
# does: sala-web reads its link as /s/<encodeURIComponent(name)> (and the older #s=<encodeURIComponent(name)>) and matches it against the registry name (the /rename label,
# which sala keeps equal to the tmux session name and the pane map's first column). sala-web reaches only the panes of the
# box it runs on, so the link is never given to another box's rows: the heartbeat's swept rows keep their claude.ai link.
#   unset         SALA_SESSION_URL_DEFAULT on the box that drives the fleet (SALA_FLEET_HOSTS set); that default is empty, so the
#                 claude.ai link; nothing on any other box (a standalone install keeps the claude.ai link)
#   set, empty    the claude.ai Remote Control link, as before
# A session with no name, under an empty template, gets the claude.ai link ("" while its bridge is down). The Python body
# is one definition for both callers: session_url below runs it, the heartbeat's Python execs it (HB_URL_PY).
#   The default names no web UI (empty): set SALA_SESSION_URL to your sala web UI's link, with {id} where the session's permanent id goes (for
#   example 'https://sala.example.com/s/{id}': a name is renamed and reused, an id is not; outside Advanced the page does not take a name as
#   an address) or {name} for its name (the page redirects such a link to the id; a session the registry does not know gets its name in {id} too). The heartbeat rewrites a row whose url changed, so a change of this setting reaches the
#   fleet file at its next run: tell the board's engineer, as the contract in lib/heartbeat.sh says.
SALA_SESSION_URL_DEFAULT=''
# The board's web address, for the link a side conversation's mandate carries to its item (<this>/items/<n>). Empty (the default): the
# mandate says how to read the item with the stackshot connector instead. Example: https://board.example.com
: "${SALA_STACKSHOT_WEB:=}"
# The VMs that run their own sala and get this machine's `sala notice` lines too (lib/noticerelay.py): space separated `[board:]machine`. Empty: none.
: "${SALA_NOTICE_VMS:=}"
# The tmux sessions whose `sala notice add` goes to those VMs, space separated (lib/notice.sh). Empty: nobody's does.
: "${SALA_NOTICE_VMS_FROM:=}"
SALA_SESSION_URL_PY='def session_id(name):   # the registry id of the live session called name ("" when there is none): {id} in the template
    import json, os
    p = os.environ.get("SALA_SESSIONS_FILE") or os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "salamander", "sessions.json")
    try: rows = (json.load(open(p, encoding="utf-8")) or {}).get("sessions") or {}
    except Exception: return ""
    ids = sorted(r["id"] for r in rows.values() if isinstance(r, dict) and r.get("name") == name and r.get("state") != "retired" and isinstance(r.get("id"), str))
    return ids[0] if ids else ""
def session_url(name, bridge, tpl):
    from urllib.parse import quote
    enc = lambda v: quote(v, safe="-_.!~*\x27()")   # encodeURIComponent unreserved set
    # {id}: the permanent id of the session (a name is renamed and reused, an id is not); a session the registry does not know gets its name there
    if tpl and name: return tpl.replace("{id}", enc(session_id(name) or name) if "{id}" in tpl else "").replace("{name}", enc(name))
    bridge = bridge or ""
    return ("https://claude.ai/code/session_" + bridge.split("_", 1)[1]) if "_" in bridge else ""'
session_url_template() {  # → the template in force on this box (see SESSION LINKS), or nothing
    if [ -n "${SALA_SESSION_URL+x}" ]; then printf '%s' "$SALA_SESSION_URL"
    elif [ -n "${SALA_FLEET_HOSTS:-}" ]; then printf '%s' "$SALA_SESSION_URL_DEFAULT"; fi
}
session_url() {  # <name> [bridgeSessionId] → the link for that session on this box, or nothing
    SALA_SESSIONS_FILE="${SALA_SESSIONS_FILE:-}" python3 -c "$SALA_SESSION_URL_PY"$'\nimport sys\nprint(session_url(sys.argv[1], sys.argv[2], sys.argv[3]))' "${1:-}" "${2:-}" "$(session_url_template)"
}
# inbox_hold <uuid> <name> / inbox_release <uuid> <name> [wait] — hold stackshot's inbox for a pane across its relaunch
# (the board's main session: a line the puller writes into a pane's socket while sala relaunches that pane is
# accepted and dropped, and nothing can tell). The keys go into stackshot's held-msg.txt and held-hub.txt (inbox.take
# skips held keys, reading the union of these two files and of held-resume-msg.txt / held-resume-hub.txt, which stackshot's
# reboot resume writes and sala never reads, writes or frees; the next poll after the release delivers them) and into a ledger of our own, so `watch` drops a hold
# a dead relaunch left behind (inbox_release_stale, after 10 min). release with "wait" first waits up to 30 s for the
# resumed conversation to be registered with its socket. A missing stackshot is no error: nothing is held.
# WHEN: a sweep holds EVERY pane it is about to close before it exits ANY of them
# (lib/revive.sh, phase 2), waits SALA_HOLD_SETTLE s, and re-checks each pane just before its /exit. Until then each pane was held
# alone, right before its own /exit: a notice the puller handed out and the pane acked in that second was off stackshot's queue,
# and the /exit typed by keys (no mod to refuse a running turn) killed the turn before the pane acted on it.
: "${SALA_INBOX_HOLD_DIR:=$HOME/.local/state/stackshot/anchor-hub}"
SALA_INBOX_LEDGER="$SALA_LOG_DIR/salamander-inbox-holds.tsv"
# EVERY BOARD: a machine can keep more than one stackshot board, and the files above are the own board's only. Each place that looks at the inbox (the hold and its release, the sweep for
# keys no row accounts for, the rename of a held key, the retire's open-items question, the pause note, the background-agent want list) asks every other board through the client as
# well (`--board NAME`, lib/inboxhold.py), and a board that cannot be asked is no answer, never "nothing there".
# WHERE THE HOLD IS MADE: SALA_INBOX_MODE = files | server | auto (default auto). `files` is what the text above describes (the server's own box: the keys go into the held
# files). `server` makes the same hold, release and "does a line wait" check as calls to stackshot's client API (lib/inboxhold.py: `client.py post inbox-hold`,
# `post inbox-release`, `get inbox-holds`, `get inbox-waiting`), for a box that is not the server's, where those folders are nobody's. `auto` leaves it to the stackshot client's own
# setting, so there is one setting for a box and not two: `[client] push_mode` of its config ($ANCHOR_PUSH_MODE overrides it): local = files, server = server, auto = server when the
# client's URL ($STACKSHOT_URL, else <secrets>/client.url, else [client] url) names another machine (a host that is not loopback and not this box's own name), else files (also when
# no URL is known, or the client's settings cannot be read). A push_mode nobody wrote (unset, or only the shipped example's line on a box with no config file, a VM) counts as auto.
# When auto takes files against a URL that names another machine, or with no URL to judge by, it says why on stderr. `files` and `server` here are an override of that. Resolved once per process. A hold made through the server lasts
# SALA_INBOX_HOLD_MINUTES (10; the server takes at most 1440 and refuses 0, so sala sends 1440 for a 0) from its last touch, then the server takes it out itself; the ledger and
# inbox_release_stale work as in files mode.
# THE FAIL-SAFE: a server that cannot be reached within SALA_INBOX_TIMEOUT (5) s, or that answers an error, is NO ANSWER: never "nothing waits", never "held". inbox_hold then
# returns 1 (INBOX_WHY says why) and `sala sleep` refuses; a relaunch goes on only through its own idle re-check after the hold (lib/revive.sh); the waiting check says a line waits.
# After a no answer the shell does not ask again for SALA_INBOX_BREAKER (30) s, so a dead server costs one timeout, not one for each pane. A call the client could not deliver just
# now (its exit 4, retried once by the helper) is no answer too, without that pause: the next turn asks again.
: "${SALA_INBOX_MODE:=auto}"
: "${SALA_INBOX_HOLD_MINUTES:=10}"
: "${SALA_INBOX_BREAKER:=30}"
SALA_INBOXHOLD_PY="${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/inboxhold.py"
INBOX_WHY=""; INBOX_OUT=""; INBOX_ELSEWHERE=(); _INBOX_DOWN=0; _INBOX_MODE_KEY=""; _INBOX_MODE_VAL=files
_inbox_call() {  # <verb> [args…] → lib/inboxhold.py's exit code (0 answered · 1 answered, nothing waits · 2 no answer · 3 the server has no such call · 4 not delivered just now, a later try can); INBOX_OUT = its stdout (the data on 0 and 1, the reason on 2, 3 and 4)
    local c rc now; c=$(stackshot_client 2>/dev/null) || c=""
    # mode, has-others and boards read the settings and the board list on this box, never the server: they neither wait behind the breaker nor trip it (a list that cannot be read is no sign the server is down)
    if [ "$1" != mode ] && [ "$1" != has-others ] && [ "$1" != boards ] && [ "$SALA_INBOX_BREAKER" -gt 0 ] 2>/dev/null && [ "$_INBOX_DOWN" -gt 0 ]; then
        _now_r now; if [ $((now - _INBOX_DOWN)) -lt "$SALA_INBOX_BREAKER" ]; then INBOX_OUT="the stackshot server did not answer a moment ago (not asked again for ${SALA_INBOX_BREAKER}s)"; return 2; fi
    fi
    INBOX_OUT=$(SALA_INBOX_CLIENT=$c SALA_INBOX_MODE=$SALA_INBOX_MODE timeout 60 python3 -I -S "$SALA_INBOXHOLD_PY" "$@" 2>/dev/null </dev/null); rc=$?
    case $rc in 0|1|3|4) ;; *) rc=2; [ -n "$INBOX_OUT" ] || INBOX_OUT="the stackshot client did not run to an answer" ;; esac
    if [ "$rc" = 2 ] && [ "$1" != mode ] && [ "$1" != has-others ] && [ "$1" != boards ]; then _now_r _INBOX_DOWN; fi
    return $rc
}
inbox_mode_r() {  # <var> → files | server (SALA_INBOX_MODE; auto asks lib/inboxhold.py once what the stackshot client's push_mode and URL say)
    local _m=${SALA_INBOX_MODE:-auto} _k
    case $_m in files|server) printf -v "$1" '%s' "$_m"; return 0 ;; esac
    _k="$_m|${STACKSHOT_URL:-}|${ANCHOR_PUSH_MODE:-}|${STACKSHOT_CONFIG:-}|${SALA_STACKSHOT_CLIENT:-}|${SALA_STACKSHOT_DIR-}|${HOME:-}"
    if [ "$_k" != "$_INBOX_MODE_KEY" ]; then
        _inbox_call mode; _INBOX_MODE_VAL=files; [ "${INBOX_OUT%%$'\n'*}" = server ] && _INBOX_MODE_VAL=server; _INBOX_MODE_KEY=$_k
        [[ $INBOX_OUT != *$'\n'* ]] || echo "salamander: ${INBOX_OUT#*$'\n'}" >&2
    fi
    printf -v "$1" '%s' "$_INBOX_MODE_VAL"
}
inbox_has_others() {  # → 0 when this machine keeps another board, or the list of them cannot be read (inbox_hold then says so), 1 when it keeps none (lib/inboxhold.py has-others; the list is cached 60 s)
    _inbox_call has-others >/dev/null; [ $? != 1 ]
}
inbox_holding() {  # → 0 when a hold can be made on this box (server mode, the hold folder exists, or another board is kept: it is held through the client), 1 when inbox_hold would do nothing
    local m; inbox_mode_r m; [ "$m" = server ] || [ -d "$SALA_INBOX_HOLD_DIR" ] || inbox_has_others
}
SALA_DEFERRED="$SALA_LOG_DIR/salamander-deferred.tsv"  # panes a relaunch left because they hold scheduled work:
                                                       # session \t since \t why \t claude pid then \t force (1: relaunch even if current)
                                                       # \t set id (the recycle set the pane counts in, see below; empty: none)
defer_add() {  # <tmux session> <why> [force] [set id] — `watch` relaunches it once its scheduled work is done (lib/watch.sh deferred_revive)
    # the list's one writer lock (salamander-deferred.tsv.lock, the rename's too): the row is added through a temp file and an atomic mv, so a rename or the watch's rewrite
    # of the list never loses it, and it never loses theirs
    _rename_locked "$SALA_DEFERRED.lock" _defer_add_locked "$@"
}
_defer_add_locked() {
    # a pane already listed stays one row (one job, one list); the row's set id moves to the newest flag's set, so the
    # job that holds the pane now is the one watch settles it in (the older flags clear by the rule, set_sync)
    local _t="$SALA_DEFERRED.t.${BASHPID:-$$}"
    if grep -q "^$1"$'\t' "$SALA_DEFERRED" 2>/dev/null; then
        local _ns="${4:-${SALA_SET:-}}"
        [ -n "$_ns" ] && awk -F'\t' -v OFS='\t' -v s="$1" -v n="$_ns" '$1 == s && NF >= 6 {$6 = n} {print}' "$SALA_DEFERRED" > "$_t" && mv -f "$_t" "$SALA_DEFERRED"
        rm -f "$_t"; return 0
    fi
    local pp c; pp=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1); c=$(claude_pid_registered "$pp" 2>/dev/null)
    { cat "$SALA_DEFERRED" 2>/dev/null; printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$1" "$(date +%s)" "$2" "${c:-0}" "${3:-0}" "${4:-${SALA_SET:-}}"; } > "$_t" && mv -f "$_t" "$SALA_DEFERRED" || { rm -f "$_t"; return 1; }
}

# the watch's pass over the list (lib/watch.sh deferred_revive) reads it, works through the rows for minutes, then settles it here, in one step under the same lock: the rows it
# read are replaced by the ones it kept (the set id a defer_add moved meanwhile stands), a row it never read (a defer_add, or a rename that moved one) stands as it is
_deferred_settle_mv() {  # <file of the sessions read, one per line> <file of the rows kept>
    local t="$SALA_DEFERRED.t.${BASHPID:-$$}"
    awk -F'\t' -v OFS='\t' '
        FILENAME == ARGV[1] { seen[$0] = 1; next }
        FILENAME == ARGV[2] { if ($1 != "") kept[$1] = $0; next }
        $1 == "" { next }
        !($1 in seen) { print; next }
        !($1 in kept) { next }
        { c6 = (NF >= 6 ? $6 : ""); n = split(kept[$1], k, "\t"); if (c6 != "") k[6] = c6; l = k[1]; for (i = 2; i <= n; i++) l = l OFS k[i]; print l }' "$1" "$2" "$SALA_DEFERRED" > "$t" && mv -f "$t" "$SALA_DEFERRED" || { rm -f "$t"; return 1; }
}
deferred_settle() { _rename_locked "$SALA_DEFERRED.lock" _deferred_settle_mv "$1" "$2"; }   # <seen file> <kept file>

# ── recycle sets ──────────────────────────────────────────────────────────────
# A SET is one recycle, or one `revive --only` / `revive --self` that left a pane to come back
# for (kind Revive). Every notice after its first post links back to it by its LABEL — its start, "2030-01-02 09:12 UTC",
# the same on every post — and carries a running count: n of the N panes it meant to relaunch (the invoking pane and
# deferred panes included). One bullet per pane, but panes held for the same reason are one line with a count once more than 5
# share it (post_group_bullets); every retry post the same shape (count in the headline,
# panes just back as bullets, the CLI version they came back on, and — while the set is open — one bullet per pane still out with
# its reason); the last one says "· set closed", or, when any pane was given up,
# "closed at n/N", once. The retry workers, the self-worker and watch's deferred relaunch all settle panes in ONE state file
# per set, under one flock, so two workers on a set count right. State, not log: under SALA_STATE_DIR (the XDG
# convention). File sets/<id>, id = <start epoch>-<pid>, key=value lines — id kind (Recycle|Revive) scope (recycle |
# only.<session> | worker.<pid>) t0 label ver total done reported (the first post is out) closed created took timing hook
# (the recycle driver has reported through this set: from then on its clear fires the post-recycle hook; below, set_recycled)
# hookfired (the hook has fired, once) src fscope (the flag, below), and
# repeated: out=<session> (outstanding) · skip=<bullet> (the first post's left-behind bullets) · gave=<bullet> (given up)
# · note=<text> (the first post's retry note) · back=<session> (settled before the first post; a guard, it is made at once)
# · later=<session> (given up only at the later list's limit: watch still relaunches it, set_giveup_pane).
# FLAGS AND THE JOB: a Recycle or Revive set is a FLAG, what called for a relaunch, with the
# time it was raised (t0), its source (src: recycle · op-recycle · update · auto · provision · reboot · revive · lane · model) and its
# scope (fscope: `all` for every live pane, or the one pane, or the --only list, of a revive, lane or model switch). A flag clears when
# EVERY live pane of its scope has relaunched at least once since t0, judged by the pane's own last relaunch: `startedAt` of its
# claude process in the CLI's registry (a relaunch is a new process, so revive, lane, model and the self-worker all refresh it; a
# pane spawned after the flag counts as relaunched). A retired or gone pane does not count (the set's N drops by one); a pane with no
# readable startedAt has not relaunched. `out=` stays the record of what a flag still waits for (the 🔄 post's bullets read it), but
# no one worker settles it alone any more: set_sync judges every open flag by the rule on any pane's relaunch and on every watch
# tick, so a pane two recycles skipped clears both flags when it finally comes back, one ✅ post each. The JOB is the relaunching
# itself: the driver's sweep, the ONE retry worker and the deferred list of the newest flag of its scope (sets/current.<scope> names
# it; a newer flag moves it and the older flag's worker stops, set_superseded). The relaunch counter (n/N) belongs to the job, judged
# against the newest flag: a flag raised at 30/40 reads 0/40 and the same job relaunches the panes again; only the job's flag posts
# 🔄 progress, an older open flag posts when it clears. The deferred list holds one row per pane, pointing at the newest flag's set
# (defer_add). A pane held past the later list's limit (SALA_LATER_LIMIT, lib/watch.sh) is given up in every flag still waiting for
# it, which then closes "at n/N" (set_giveup_pane). The post-recycle hook fires once per cleared flag (_set_cleared_hook).
# TAKEOVER: sets/current.<scope> names the newest set of a scope (the recycle driver writes current.recycle, a direct
# `revive --only X` current.only.X; a list too long for a file name is shortened to its first 40 characters + a 12-hex hash, _set_scope_file); a worker whose set an equal or newer one replaced stops (set_superseded). Never pid-file
# identity: the self-worker's retry worker once overwrote the driver's worker's pid file, and the driver's
# worker stopped at its next tick, dropping its panes' closures. Each worker has its own pid file now
# (salamander-retry.<pid>.pid), which `sala ready` still finds to wake it.
SALA_SET_DIR="$SALA_STATE_DIR/sets"
set_has() { [ -n "${1:-}" ] && [ -s "$SALA_SET_DIR/$1" ]; }
set_val() { _kv_first "$SALA_SET_DIR/$1" "$2"; }   # <id> <key> → the first value
set_vals() { _kv_all "$SALA_SET_DIR/$1" "$2"; }          # <id> <key> → every value
set_count() { local _v; _v=$(set_vals "$1" "$2"); _nlines "$_v"; }
_set_scope_file() {   # <scope> → sets/current.<scope>; a scope too long for a file name (a revive --only list of two dozen sessions) is its first 40 characters + . + 12 hex of the sha256 of the whole, for the writer and every reader alike
    local _s=$1 LC_ALL=C _h; _s=${_s//[^A-Za-z0-9_.-]/_}   # (tr -c 'A-Za-z0-9_.-' '_' without the process)
    if [ "${#_s}" -gt 100 ]; then _h=$(printf '%s' "$_s" | sha256sum); _s="${_s:0:40}.${_h:0:12}"; fi
    echo "$SALA_SET_DIR/current.$_s"
}
set_point() { mkdir -p "$SALA_SET_DIR" && echo "$2" > "$(_set_scope_file "$1")"; }   # <scope> <id> — the newest set of that scope
set_superseded() {  # <id> → 0 when another set of its scope, as new or newer, is current
    local p; p=$(cat "$(_set_scope_file "$(set_val "$1" scope)")" 2>/dev/null)
    [ -n "$p" ] && [ "$p" != "$1" ] && [ "${p%%-*}" -ge "${1%%-*}" ] 2>/dev/null
}
set_label() { cs_date -d "@$1" '+%Y-%m-%d %H:%M %Z' 2>/dev/null || cs_date -r "$1" '+%Y-%m-%d %H:%M %Z'; }   # <epoch> → "2030-01-02 09:12 UTC"
set_after() { local t0 k; t0=$(set_val "$1" t0); [ -n "$t0" ] || return 0; k=$(set_val "$1" kind); echo "$(( ($(date +%s) - t0) / 60 )) min after the ${k,,}"; }
set_bullet() { sed -E 's/^([^: ]+):[0-9]+/\1/' <<< "$1"; }   # a sweep row "sess:0: why" → "sess: why"
dur_words() { if [ $(( $1 % 86400 )) -eq 0 ]; then plural $(( $1 / 86400 )) day; elif [ $(( $1 % 3600 )) -eq 0 ]; then echo "$(( $1 / 3600 )) h"; else echo "$(( $1 / 60 )) min"; fi; }
plural() { if [ "$1" = 1 ]; then echo "$1 $2"; else echo "$1 ${2}s"; fi; }   # <n> <noun>
# set_create <id> <kind> <scope> <total> <done> <ver> <reported> [key=value…] — written whole, before anyone is told its id
set_create() {
    set_has "$1" && return 0
    local id="$1" t0="${1%%-*}" kv f; mkdir -p "$SALA_SET_DIR"; f="$SALA_SET_DIR/$1"
    { printf 'id=%s\nkind=%s\nscope=%s\nt0=%s\nlabel=%s\nver=%s\ntotal=%s\ndone=%s\nreported=%s\nclosed=0\ncreated=%s\n' \
        "$id" "$2" "$3" "$t0" "$(set_label "$t0")" "$6" "$4" "$5" "$7" "$(date +%s)"
      shift 7; for kv in "$@"; do [ -n "$kv" ] && printf '%s\n' "$kv"; done; } > "$f.t.${BASHPID:-$$}" && mv -f "$f.t.${BASHPID:-$$}" "$f"
}
# one editor at a time: flock on fd 5 (6 is the map, 8 the inbox, 9 the recycle lock); unserialized where flock is missing
_set_locked() {
    mkdir -p "$SALA_SET_DIR"
    command -v flock >/dev/null 2>&1 || { "$@"; return; }
    ( flock -w 60 5 || true; "$@" ) 5>>"$SALA_SET_DIR/.lock"
}
_set_put() { _kv_set "$SALA_SET_DIR/$1" "$2" "$3" t; }   # (the shell's own rewrite, and none when the value stands)
_set_add() { printf '%s=%s\n' "$2" "$3" >> "$SALA_SET_DIR/$1"; }
_set_drop() { local f="$SALA_SET_DIR/$1" t="$SALA_SET_DIR/$1.t.${BASHPID:-$$}"; grep -vxF -- "$2=$3" "$f" > "$t"; mv -f "$t" "$f"; }
_set_out() { grep -qxF -- "out=$2" "$SALA_SET_DIR/$1" 2>/dev/null; }
# set_resolve <id> [ok|rule|gone|gave <session> <bullet>]… — settle panes of a set: ok = back (done+1), rule = back by the flag rule
# (set_sync: done+1 too), gone = retired or gone (N-1), gave = given up. A pane no longer outstanding is ignored (two workers, or a
# worker and watch, may see the same relaunch). Then, once the set's first post is out: one post for every settle of this call
# (🔄 "· n/N"; ✅ "· set closed" when that emptied the set and nothing was given up), and, the moment nothing is outstanding and
# something was given up, the "closed at n/N" post, once. Every public settle then judges the OTHER open flags by the rule (set_sync):
# the pane that just came back may be the last one they wait for too.
set_resolve() { local _rc=0; _set_locked _set_resolve "$@" || _rc=$?; set_sync >/dev/null 2>&1 || true; return $_rc; }
_set_resolve() {
    local id="$1"; shift; set_has "$id" && [ "$(set_val "$id" closed)" != 1 ] || return 0
    local oks=() how s b
    while [ $# -ge 3 ]; do
        how="$1" s="$2" b="$3"; shift 3
        _set_out "$id" "$s" || continue
        _set_drop "$id" out "$s"
        case "$how" in
            ok|rule) _set_put "$id" done $(( $(set_val "$id" done) + 1 )); oks+=("$b"); [ "$(set_val "$id" reported)" = 1 ] || _set_add "$id" back "$s";;
            gone) _set_put "$id" total $(( $(set_val "$id" total) - 1 )); oks+=("$b");;   # retired or gone: it no longer counts, in N too
            *) _set_add "$id" gave "$b"; [ "$(set_val "$id" reported)" = 1 ] || _set_add "$id" skip "$b";;   # before the first post: one of its bullets
        esac
    done
    [ "$(set_val "$id" reported)" = 1 ] || return 0   # before the first post: its count carries these (set_report)
    local sb; if sb=$(_set_short_pane "$id"); then _set_short_close "$id" "$sb" ${oks[@]+"${oks[@]}"}; return 0; fi   # a routine flag one pane short of clearing
    _set_close_posts "$id" ${oks[@]+"${oks[@]}"}
}
# CLOSING ONE SHORT: a ROUTINE flag (src auto, or a CLI update the watchdog raised: routine=1 in the set) with N panes in scope, N at
# least 3, closes when exactly one pane is still outstanding and nothing was given up (N-1 of N relaunched): one pane that never goes
# idle must not hold the flag, its result post, the next flag and the panes' rest open for hours. The straggler goes onto the deferred
# list, as the retry window's end puts a pane that stays busy (watch relaunches it once it is free and tells it again), and is named
# in the closing post and, as skipped, in the post-recycle hook. NOT closed one short: a flag from the owner's words (op-recycle, an
# `sala op update`), revive, lane, model, provision, reboot; N below 3; a flag that already gave a pane up; the invoking pane (no
# left-behind bullet: its self-worker relaunches it next); a pane resting after a relaunch (the deferred list applies no rest).
# _set_short_pane <id> → the straggler's bullet "<session>: <why>" when the set closes one short now, else nothing and 1
_set_short_pane() {
    local id="$1" N n s b why
    [ "$(set_val "$id" closed)" != 1 ] && [ "$(set_val "$id" reported)" = 1 ] || return 1
    case "$(set_val "$id" kind)" in Recycle|Revive) ;; *) return 1;; esac
    [ "$(set_val "$id" routine)" = 1 ] || [ "$(set_val "$id" src)" = auto ] || return 1
    N=$(set_val "$id" total); n=$(set_val "$id" done)
    case "$N$n" in ''|*[!0-9]*) return 1;; esac
    [ "$N" -ge 3 ] && [ "$n" -eq $((N - 1)) ] && [ "$(set_count "$id" out)" = 1 ] && [ "$(set_count "$id" gave)" = 0 ] || return 1
    s=$(set_val "$id" out); b=""
    while IFS= read -r why; do case "$why" in "$s: "*) b="$why";; esac; done < <(set_vals "$id" skip)   # the pane's newest bullet
    [ -n "$b" ] || return 1
    case "$b" in *"resting until"*) return 1;; esac
    printf '%s\n' "$b"
}
# _set_short_close <id> <straggler's bullet> [post line…] — under the lock: the straggler leaves out= for short=, the flag closes with
# its one post (the lines go under the headline, then the straggler's bullet) and its hook call, and the pane joins the deferred list
# unless a row names it already (that row is left as it is: it keeps its time, its force and its place in the later list's limit).
_set_short_close() {
    local id="$1" b="$2" s why; shift 2
    s="${b%%[: ]*}"; why="${b#"$s"}"; why="${why#:}"; why="${why# }"
    _set_drop "$id" out "$s"; _set_add "$id" short "$b"; _set_put "$id" closed 1
    grep -q "^$s"$'\t' "$SALA_DEFERRED" 2>/dev/null || defer_add "$s" "${why:-still busy}" "$(set_val "$id" force)" "$id"
    _set_cleared_hook "$id"   # once per cleared flag, the straggler as skipped
    case "$why" in *"sala relaunches it"*) ;; *) why="$why; sala relaunches it once it is free";; esac
    _set_post "✅ *$(set_val "$id" kind) $(set_val "$id" label) · $(set_val "$id" done)/$(set_val "$id" total) relaunched · set closed*" "$@" "$s still holds, $why"
}
# THE BOARD AFTER A LATE RELAUNCH (Mon Oct 12th 2026; reshaped by Wed Oct 28th 2026): the post-recycle hook
# (below, post_recycle_hook) tells stackshot which panes a recycle left behind, so it keeps their owners' items flagged ("its owner
# was not relaunched") and clears the rest. It used to fire when the driver's sweep ended and again for every pane a
# worker or watch brought back later. Now it fires ONCE PER CLEARED FLAG (stackshot's answer): the flag's time as
# `started` and as `flag_at` (SALA_RECYCLE_STARTED, SALA_RECYCLE_FLAG_AT), and the panes the flag did not get back as `skipped` -
# none for a full clear, the given-up panes for a partial one (a pane held past SALA_LATER_LIMIT, or a pane gone). So a flag that
# stays open, because a busy pane has not relaunched, fires nothing yet. Only a recycle driver's set fires it (hook=1, set by
# set_recycled when the driver's sweep and self-worker are done): a Revive set (`revive --only`, `--self`) and a Provision set never
# report, as before. Without a set (a sweep that died before writing one) the driver's own skipped file stands in, as before.
# set_recycled <id> <log> <started> [skipped session…] — the recycle driver's end: from now on the set's clear fires the hook (at
# once when the set is closed already: a clean recycle, or one that gave everything up in its sweep)
set_recycled() {
    local id="$1" log="$2" started="$3"; shift 3
    if set_has "$id"; then _set_locked _set_recycled "$id" "$log"; else post_recycle_hook "$log" recycle "$started" "$@"; fi
}
_set_recycled() { _set_put "$1" hook 1; [ "$(set_val "$1" closed)" = 1 ] && _set_cleared_hook "$1" "${2:-}"; return 0; }
_set_cleared_hook() {   # <id> [log] — under the lock, once per flag: started = flag_at = the set's t0, skipped = the panes it gave up
    [ "$(set_val "$1" hook)" = 1 ] && [ "$(set_val "$1" hookfired)" != 1 ] || return 0
    _set_put "$1" hookfired 1
    [ "${_SET_QUIET:-0}" != 1 ] || return 0   # the one-time reconcile of old sets: they were reported by the old calls
    local sk=(); mapfile -t sk < <({ set_vals "$1" gave; set_vals "$1" short; } | sed -E 's/^([^: ]*)[: ].*/\1/' | grep .)   # given up, or left behind by a close one short
    post_recycle_hook "${2:-$SALA_LOG_DIR/salamander-revive.log}" recycle "$(set_val "$1" t0)" ${sk[@]+"${sk[@]}"}
}
# post_group_bullets <"session: reason" bullet…> → the bullets on stdout, panes held for the SAME reason as one line with a count once
# more than 5 share it (5 or fewer keep one bullet each, the session named). The reason is compared with its per-pane numbers left
# out: a rest ("relaunched only 15 min ago (on 2.1.317) — resting until 10:59 UTC; …") by its version and rule, giving the range of
# minutes; a busy pane, or one held by background tasks, by the kind alone (the ages stay in a small group's bullets); any other
# reason by its text. A leading "still waiting, " or "given up, " is part of the key. The group's line stands where its first bullet
# stood; a bullet that is not "<session>: <reason>" passes through. "all N sessions" when the group is every bullet.
post_group_bullets() {
    [ $# -gt 0 ] || return 0
    printf '%s\n' "$@" | awk -v max=5 '
    { line[NR] = $0; why = $0; lead = ""
      if (why !~ /^[^: ]+: /) { key[NR] = ""; next }
      sub(/^[^: ]+: /, "", why)
      if (why ~ /^still waiting, /) { lead = "still waiting"; sub(/^still waiting, /, "", why) }
      else if (why ~ /^given up, /) { lead = "given up"; sub(/^given up, /, "", why) }
      if (why ~ /^relaunched only [0-9]+ min ago \(on [^)]*\) / && why ~ /resting until/ && why ~ /sala relaunches it then \(SALA_RECYCLE_REST [^)]*\)$/) {
        s = why; sub(/^relaunched only /, "", s); m = s + 0
        v = why; sub(/^[^(]*\(on /, "", v); sub(/\).*$/, "", v)
        r = why; sub(/.*\(SALA_RECYCLE_REST /, "", r); sub(/\)$/, "", r)
        k = "rest|" lead "|" v "|" r; ver[k] = v; rule[k] = r
        if (!(k in n) || m < lo[k]) lo[k] = m
        if (!(k in n) || m > hi[k]) hi[k] = m
      } else if (why ~ /^busy( [^;]*)?; sala relaunches it once it is free$/) k = "busy|" lead
      else if (why ~ /^its [0-9]+ background tasks? ran for .*; sala relaunches it once they finish$/) k = "tasks|" lead
      else { k = "same|" lead "|" why; text[k] = why }
      key[NR] = k; led[k] = lead; n[k]++; tot++ }
    END {
      for (i = 1; i <= NR; i++) {
        k = key[i]
        if (k == "" || n[k] <= max) { print line[i]; continue }
        if (k in done) continue
        done[k] = 1; all = (n[k] == tot) ? "all " : ""; who = all n[k] " sessions" (led[k] != "" ? " " led[k] : "")
        if (k ~ /^rest\|/) {
          mins = (lo[k] == hi[k]) ? lo[k] : lo[k] "-" hi[k]
          body = "relaunched " mins " min ago on " ver[k] (led[k] != "" ? "; " : ": ") "each rests " rule[k] ", then sala relaunches it"
          print (led[k] != "" ? who ": " body : who " were " body)
        } else if (k ~ /^busy\|/) print (led[k] != "" ? who ": busy; " : all n[k] " sessions are busy; ") "sala relaunches each once it is free"
        else if (k ~ /^tasks\|/) print (led[k] != "" ? who ": " : all n[k] " sessions are held by ") "background tasks" (led[k] != "" ? " running" : "") "; sala relaunches each once they finish"
        else print who ": " text[k]
      }
    }'
}
# _set_pending_bullets <id> — a 🔄 post's tail (one bullet per pane): the panes the set still waits for,
# from the set's own record, no new state. Each outstanding pane (out=) carries the reason of the first post's left-behind
# bullet (skip=, "<session>: <why>") as "<session>: still waiting, <why>" ("not relaunched yet" when the first post named none: the
# invoking pane), except a held pane's bullet (hold_bullet: "<session>: busy for 2 h; sala relaunches it once it is free"),
# which is the whole line, as the first post and the deferred post worded it, but made again from the pane for this post
# (hold_bullet_fresh: its age is what it is now, never the first post's); each given-up
# pane (gave=) as "<session>: given up, <why>". Nothing outstanding prints nothing (the closing posts carry the given-up
# panes themselves). Capped at SALA_SET_PENDING_MAX (12) bullets, then "…and N more"; a reason longer than 240 characters is
# cut, so a post stays well under Slack's size limit.
: "${SALA_SET_PENDING_MAX:=12}"
_set_pending_bullets() {
    local id="$1" s b why all=() n r
    [ "$(set_count "$id" out)" -gt 0 ] || return 0
    while IFS= read -r s; do
        [ -n "$s" ] || continue; why=""
        while IFS= read -r b; do case "$b" in "$s: "*) why="${b#"$s: "}";; esac; done < <(set_vals "$id" skip)   # the newest bullet of the pane (the deferred post adds a fresher one)
        case "$why" in   # a held pane's bullet (hold_bullet) is already the whole line, the same words as in the first post and the deferred post
            *"; sala relaunches it once it is free"|*"; sala relaunches it once they finish") all+=("$(hold_bullet_fresh "$s" "$s: $why")");;   # made again from the pane now: the age is the one of this post, not of the first
            *) all+=("$s: still waiting, ${why:-not relaunched yet}");;
        esac
    done < <(set_vals "$id" out)
    while IFS= read -r b; do
        [ -n "$b" ] || continue
        if [[ $b =~ ^([^:\ ]+):\ (.*)$ ]]; then all+=("${BASH_REMATCH[1]}: given up, ${BASH_REMATCH[2]}"); else all+=("given up: $b"); fi
    done < <(set_vals "$id" gave)
    [ ${#all[@]} -eq 0 ] || mapfile -t all < <(post_group_bullets "${all[@]}")   # panes held for one reason: one line with a count (post_group_bullets)
    n=${#all[@]}
    for r in "${all[@]:0:SALA_SET_PENDING_MAX}"; do if [ ${#r} -le 240 ]; then printf '%s\n' "$r"; else printf '%s…\n' "${r:0:239}"; fi; done
    [ "$n" -le "$SALA_SET_PENDING_MAX" ] || printf '…and %s more\n' $(( n - SALA_SET_PENDING_MAX ))
}
# _set_close_posts <id> [ok bullet…] [-- other bullet…] — under the lock. A post that leaves the set open is 🔄, in progress;
# only the one that closes it ("· set closed") is ✅. The bullets after "--" (a Provision set: a box
# whose leftovers joined the set in this pass) go into the same post. A Provision set counts boxes OK ("n/N OK").
_set_post() { [ "${_SET_QUIET:-0}" = 1 ] && return 0; sala_post "$@"; }   # the one-time reconcile of old sets closes them without a post (set_sync)
_set_close_posts() {
    local id="$1"; shift; local hd n N left ng g=() it k ok="" a sep=0 oks=() ex=() pend=()
    for a in "$@"; do if [ "$sep" = 0 ] && [ "$a" = -- ]; then sep=1; elif [ "$sep" = 0 ]; then oks+=("$a"); else ex+=("$a"); fi; done
    k=$(set_val "$id" kind); hd="$k $(set_val "$id" label)"; n=$(set_val "$id" done); N=$(set_val "$id" total)
    [ "$k" = Provision ] && ok=" OK"
    left=$(set_count "$id" out); ng=$(set_count "$id" gave)
    if [ ${#oks[@]} -gt 0 ] || [ ${#ex[@]} -gt 0 ]; then
        if [ "$left" = 0 ] && [ "$ng" = 0 ]; then _set_post "✅ *$hd · $n/$N$ok · set closed*" ${oks[@]+"${oks[@]}"} ${ex[@]+"${ex[@]}"}
        elif [ "$k" != Provision ] && set_superseded "$id"; then :   # a newer flag took the job over: its 🔄 posts carry the count; this one posts when it clears
        else
            [ "$k" = Provision ] || mapfile -t pend < <(_set_pending_bullets "$id")   # one bullet per pane still out
            _set_post "🔄 *$hd · $n/$N$ok*" ${oks[@]+"${oks[@]}"} ${ex[@]+"${ex[@]}"} ${pend[@]+"${pend[@]}"}; fi
    fi
    [ "$left" = 0 ] || return 0
    _set_put "$id" closed 1
    [ "$k" = Provision ] || _set_cleared_hook "$id"   # once per cleared flag, the given-up panes as skipped
    [ "$ng" -gt 0 ] || return 0
    _set_op_posts "$id" && return 0
    mapfile -t g < <(set_vals "$id" gave); it=$([ "$ng" = 1 ] && echo it || echo them)
    mapfile -t g < <(post_group_bullets ${g[@]+"${g[@]}"})
    if [ "$k" = Provision ]; then _set_post "⚠️ *$hd closed at $n/$N*" "${g[@]}"; return 0; fi
    _set_post "⚠️ *$hd closed at $n/$N*" "${g[@]}" "open $it on claude.ai and check $it" "Details: ~/.claude/salamander-revive.log"
}
# set_left <id> <bullet> [note] — a pane left behind before the set's first post: its bullet, and its retry note
set_left() { _set_locked _set_left "$@"; }
_set_left() { set_has "$1" && [ "$(set_val "$1" reported)" != 1 ] || return 0; _set_add "$1" skip "$2"; [ -n "${3:-}" ] && _set_add "$1" note "$3"; return 0; }
# set_deferred <id> <bullet>… — panes a retry worker put on the deferred list (revive.sh retry_worker): they stay
# outstanding in the set and watch settles them when it relaunches them, so nothing is given up. Their bullets say they are
# deferred and why: in a post of their own once the set's first post is out, else among the first post's left-behind bullets.
set_deferred() { _set_locked _set_deferred "$@"; }
_set_deferred() {
    local id="$1" b; shift; set_has "$id" && [ "$(set_val "$id" closed)" != 1 ] || return 0
    for b in "$@"; do _set_add "$id" skip "$b"; done   # kept as the pane's bullet: the 🔄 follow-ups name it with the same words
    [ "$(set_val "$id" reported)" != 1 ] && return 0
    local gb=(); mapfile -t gb < <(post_group_bullets "$@")   # the post groups panes held for one reason; the record above keeps each
    ALERT_KIND=recycle-deferred ALERT_CAUSE="$id" sala_post "⚠️ *$(set_val "$id" kind) $(set_val "$id" label) · $(set_val "$id" done)/$(set_val "$id" total) relaunched · $# deferred*" ${gb[@]+"${gb[@]}"}
}
# set_paused <id> <line> — a pane whose turn the relaunch paused (THE PAUSE, below): `paused=<session>: paused at 13:12 …`, which `sala op`'s result
# (lib/op.sh op_finish) and the set's closure say in words; no set, no line
set_paused() { _set_locked _set_paused "$@"; }
_set_paused() { set_has "$1" || return 0; _set_add "$1" paused "$2"; return 0; }
# set_report <id> — the set's first post (the recycle's own: at the end of its sweep, or — the invoking pane the only one
# outstanding — by the self-worker once that pane is settled), once: nothing left behind →
# "✅ *Recycle done*" as before; panes left behind → "⚠️ *Recycle <label> · n/N relaunched*": how many came back and on
# which version, one bullet per pane left behind (one outstanding with no bullet of its own — the invoking pane, which the
# self-worker relaunches next — says "not relaunched yet"; a pane settled before the post drops out), then the retry and
# deferred notes; nothing left to wait for → that same post headed "closed at n/N", which closes the set.
set_report() { _set_locked _set_report "$1"; }
# _set_op_posts <id> → 0 a queued recycle or revive made this set and has not ended: its one post (lib/op.sh, THE OP POST) names the panes given up, so the set's
# "closed at n/N" would send the same failures a second time
_set_op_posts() {
    local o; o=$(set_val "$1" op)
    [ -n "$o" ] && grep -qxE 'verb=(recycle|revive)' "$SALA_STATE_DIR/ops/$o.op" 2>/dev/null
}
_set_report() {
    local id="$1"; set_has "$id" && [ "$(set_val "$id" reported)" != 1 ] || return 0
    _set_put "$id" reported 1
    local hd n N ver left ng b s bl=() bg=() nt=() it tot
    hd="$(set_val "$id" kind) $(set_val "$id" label)"; n=$(set_val "$id" done); N=$(set_val "$id" total); ver=$(set_val "$id" ver)
    left=$(set_count "$id" out); ng=$(set_count "$id" gave)
    if [ "$left" -gt 0 ] && b=$(_set_short_pane "$id"); then   # routine, one pane short of clearing: closed at once, the straggler on the deferred list
        _set_short_close "$id" "$b" "$([ "$n" -gt 0 ] && echo "$(plural "$n" pane) relaunched on $ver")"; return 0
    fi
    while IFS= read -r b; do
        [ -n "$b" ] || continue; s="${b%%[: ]*}"
        grep -qxF -- "back=$s" "$SALA_SET_DIR/$id" || bl+=("$b")
    done < <(set_vals "$id" skip)
    while IFS= read -r s; do
        [ -n "$s" ] || continue; printf '%s\n' ${bl[@]+"${bl[@]}"} | grep -q "^$s[: ]" || bl+=("$s: not relaunched yet")
    done < <(set_vals "$id" out)
    if [ ${#bl[@]} -eq 0 ] && [ "$left" = 0 ]; then
        _set_put "$id" closed 1; _set_cleared_hook "$id"
        if [ "$n" -gt 0 ]; then tot=$(set_val "$id" took); tot=${tot:-0}
            sala_post "✅ *Recycle done* · $(plural "$n" pane) on $ver" "relaunched in $((tot/60))m $((tot%60))s" "$(set_val "$id" timing)"
        else sala_post "✅ *Recycle done* · nothing to relaunch" "every pane already on $ver"; fi
        return 0
    fi
    mapfile -t bg < <(post_group_bullets ${bl[@]+"${bl[@]}"})   # panes left behind for one reason: one line with a count (post_group_bullets)
    if [ "$left" = 0 ]; then
        _set_put "$id" closed 1; _set_cleared_hook "$id"; it=$([ ${#bl[@]} = 1 ] && echo it || echo them)
        _set_op_posts "$id" && return 0
        sala_post "⚠️ *$hd closed at $n/$N*" "$([ "$n" -gt 0 ] && echo "$(plural "$n" pane) relaunched on $ver")" ${bg[@]+"${bg[@]}"} "open $it on claude.ai and check $it" "Details: ~/.claude/salamander-revive.log"
        return 0
    fi
    mapfile -t nt < <(set_vals "$id" note)
    sala_post "⚠️ *$hd · $n/$N relaunched*" "$([ "$n" -gt 0 ] && echo "$(plural "$n" pane) relaunched on $ver")" ${bg[@]+"${bg[@]}"} ${nt[@]+"${nt[@]}"}
}
# ── the flag rule: set_sync ────────────────────────────────────────
# _set_pane_read <session> → one line: `live <startedAt ms> <version>` (the pane's claude, with the start of that PROCESS from the
# CLI's registry row: a relaunch is a new process and a new row), `wait` (the session is there but there is nothing to read: no claude
# right now, as between /exit and the resume, a row without startedAt, or tmux itself not answering, as in a reboot), or `gone` (tmux
# answers and has no such session). The one place the rule reads a pane; a suite redefines it to stand a fleet of any size in.
_set_pane_read() {
    local pp c sa
    tmux list-sessions >/dev/null 2>&1 || { echo wait; return 0; }
    tmux has-session -t "=$1" 2>/dev/null || { echo gone; return 0; }
    pp=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1)
    c=$(claude_pid_registered "$pp" 2>/dev/null) || { echo wait; return 0; }
    registry_field_r sa "$c" startedAt
    case "$sa" in ''|*[!0-9]*) echo wait; return 0;; esac
    echo "live $sa $(proc_version "$c")"
}
# pane_last_relaunch <session> → the epoch second its claude process started (its last relaunch), empty when it cannot be read: the
# per-pane read the rest wait (SALA_RECYCLE_REST, below) and the flag rule are built on
pane_last_relaunch() { local st sa; read -r st sa _ <<< "$(_set_pane_read "$1")"; [ "$st" = live ] && echo $(( sa / 1000 )); return 0; }
# THE REST: a pane whose claude started less than SALA_RECYCLE_REST seconds ago is not relaunched again for a ROUTINE flag
# (a board item, a --when-idle request, the CLI's auto-update, provision, a plain `sala recycle`); it is waited for (a transient skip,
# so the retry worker brings it back once its rest is over). Not for a flag from the owner's words (`sala op recycle`, src op-recycle) and
# not for an explicit one-pane relaunch (revive, lane, model, reboot), which keep their behaviour. A resting pane still counts as
# relaunched for a flag whose time is before its start; for an older flag it stays out until the rest ends and it is relaunched.
# recycle_rest_left <claude pid> → the seconds its rest has left, nothing when it is not resting (or the rest is off)
recycle_rest_left() {
    local sa left; [ "${SALA_RECYCLE_REST:-0}" -gt 0 ] 2>/dev/null || return 0
    registry_field_r sa "$1" startedAt; case "$sa" in ''|*[!0-9]*) return 0;; esac
    left=$(( SALA_RECYCLE_REST - ($(date +%s) - sa / 1000) ))
    [ "$left" -gt 0 ] && echo "$left"; return 0
}
# flag_src → the source word of the flag this run raises: recycle · op-recycle · update · auto · provision · reboot (a recycle's
# SALA_RELAUNCH_KIND, or SALA_FLAG_SRC when the starter names one: op sets op-recycle, lane and model set lane and model), else revive
flag_src() { if [ -n "${SALA_FLAG_SRC:-}" ]; then echo "$SALA_FLAG_SRC"; elif [ -n "${SALA_RECYCLE:-}" ]; then relaunch_kind; else echo revive; fi; }
local_clock() { cs_date -d "@$1" '+%H:%M %Z' 2>/dev/null || cs_date -r "$1" '+%H:%M %Z'; }   # <epoch> → "16:23 UTC"
# _set_retired <session> → 0 when the pane map is there and has no row for it: sala retire drops the row, so a session that is gone
# from tmux and from the map is retired; one that is gone from tmux but still mapped is lost, which the workers give up as before
_set_retired() { [ -s "$SALA_SIDECAR" ] && [ -z "$(ledger_row "$1")" ]; }
: "${SALA_SET_QUIET_AFTER:=172800}"   # the one-time reconcile closes a set older than this (48 h) without a post
_set_sync_log() { local _t; _iso_now_r _t; echo "[$_t] sets: $*" >> "$SALA_LOG_DIR/salamander-revive.log"; }
# set_sync [--dry-run] — every open, reported Recycle or Revive flag judged by the rule: each pane it still waits for (out=) that has
# relaunched since the flag's t0 is settled (`rule`), each that is retired or gone dropped (`gone`); a flag left with nothing out
# closes, with its post (✅, or ⚠️ when a pane was given up earlier), and its hook call. Called after every set_resolve and on each
# watch tick, so one pane's relaunch clears every flag it was the last wait of, one post per flag. It prints (and logs) one line per
# flag it touched; --dry-run prints what it would do and writes nothing. THE ONE-TIME RECONCILE: the first pass on a box that
# has no sets/.reconciled yet closes the old-format flags the same way; those older than SALA_SET_QUIET_AFTER close without a post
# or a hook call (they were reported long ago), the others post as any clear does. A pane it cannot read, and a pane that has
# not relaunched, keep their flag open: it never closes a flag with a live pane that has not relaunched.
set_sync() {
    [ -d "$SALA_SET_DIR" ] || return 0
    if [ "${1:-}" = --dry-run ]; then _set_sync 1; else _set_locked _set_sync 0; fi
}
_set_sync() {
    local dry="$1" f id k t0 s st sa ver now first=0 quiet n left args line
    local -A rd=()
    _now_r now; [ -e "$SALA_SET_DIR/.reconciled" ] || first=1
    for f in "$SALA_SET_DIR"/*; do
        id=${f##*/}; [[ $id =~ ^[0-9]+-[0-9]+$ ]] || continue
        k=$(set_val "$id" kind); case "$k" in Recycle|Revive) ;; *) continue;; esac
        [ "$(set_val "$id" closed)" != 1 ] && [ "$(set_val "$id" reported)" = 1 ] || continue
        t0=$(set_val "$id" t0); case "$t0" in ''|*[!0-9]*) continue;; esac
        args=(); n=0; left=0
        while IFS= read -r s; do
            [ -n "$s" ] || continue; left=$((left + 1))
            # a sleeping pane has no claude to relaunch, so it no longer counts (THE SLEEPING SESSIONS); it settles as gone, in N too
            if is_sleeping "$s"; then args+=(gone "$s" "$s is sleeping, so it no longer counts"); n=$((n + 1)); continue; fi
            [ -n "${rd[$s]+x}" ] || rd[$s]=$(_set_pane_read "$s")
            read -r st sa ver <<< "${rd[$s]}"
            case "$st" in
                live) if [ "$sa" -ge $(( (t0 + 1) * 1000 )) ]; then   # after the flag's whole second: t0 has no fraction, and a pane that started a moment before the flag in that second has not relaunched for it
                 args+=(rule "$s" "$s relaunched on $ver, $(( (sa / 1000 - t0) / 60 )) min after the ${k,,}"); n=$((n + 1)); fi;;
                gone) if _set_retired "$s"; then args+=(gone "$s" "$s is retired or gone, so it no longer counts"); n=$((n + 1)); fi;;
            esac
        done < <(set_vals "$id" out)
        [ "$n" -gt 0 ] || continue
        quiet=0; [ "$first" = 1 ] && [ $((now - t0)) -ge "$SALA_SET_QUIET_AFTER" ] && quiet=1
        line="$k $(set_val "$id" label) ($id): $n of $left pane(s) judged by the rule$( [ "$n" = "$left" ] && echo ", the flag clears")$( [ "$quiet" = 1 ] && echo " (reconcile, no post)")"
        if [ "$dry" = 1 ]; then echo "would settle $line"; continue; fi
        echo "settled $line"; _set_sync_log "settled $line"
        _SET_QUIET=$quiet _set_resolve "$id" "${args[@]}"
    done
    [ "$dry" = 1 ] || [ "$first" = 0 ] || : > "$SALA_SET_DIR/.reconciled"
    return 0
}
# set_giveup_pane <session> <why> — watch's later-list limit (SALA_LATER_LIMIT): a pane held that long no longer holds a flag open.
# It is given up in every open Recycle or Revive flag still waiting for it; a flag with nothing else out closes "at n/N" (the
# given-up wording), and fires the post-recycle hook with the pane as skipped: the flag clears PARTLY. The pane stays on the
# deferred list; watch still relaunches it once it is free (later= says so, so an operation raises no alarm for it).
set_giveup_pane() { _set_locked _set_giveup_pane "$@"; }
_set_giveup_pane() {
    local s="$1" why="$2" f id k
    for f in "$SALA_SET_DIR"/*; do
        id=${f##*/}; [[ $id =~ ^[0-9]+-[0-9]+$ ]] || continue
        k=$(set_val "$id" kind); case "$k" in Recycle|Revive) ;; *) continue;; esac
        [ "$(set_val "$id" closed)" != 1 ] && _set_out "$id" "$s" || continue
        _set_sync_log "gave up $s in $k $(set_val "$id" label) ($id): $why"
        _set_add "$id" later "$s"   # before the settle, which may close the flag: whoever judges a closed flag finds the mark (lib/op.sh, op_pane_later)
        _set_resolve "$id" gave "$s" "$s: $why"
    done
    return 0
}
# THE JOB RECORD AND ITS GATE (Wed Oct 28th 2026): the job of a scope is its newest flag (sets/current.<scope>),
# its one retry worker and the deferred list; sets/job.recycle holds what the gate needs between two watch ticks: gather_first (when
# the first flag of this gathering came in), gather_last (the newest), gather_keys (the flags seen, by key) and gather_posted (the
# gathering the one short post went out for). recycle_job_gate is the ONE place where "start the job now, or later" is decided for the
# flags watch turns into a recycle (a board item, a --when-idle request, the CLI's auto-update). With no unfinished job a flag starts
# it at once. While the job is unfinished (its newest flag is still open) a new flag does not reset the counter at once: flags are
# GATHERED until SALA_RECYCLE_GATHER seconds pass with no newer flag (10 min), and never longer than SALA_RECYCLE_GATHER_MAX after
# the first flag gathered (30 min); then the job starts ONCE: the recycle's sweep opens one new flag, the counter reads 0/N against
# it, and the older flag's worker stops (one job). A flag from the owner's words (source op-recycle) waits for nothing, and a knob at 0
# turns the gathering off. What calls `sala recycle` directly (op recycle, provision, update) does not pass here: it
# starts at once, as before. The panes' own rest (SALA_RECYCLE_REST) is the sweep's: lib/revive.sh, rest_applies.
_job_file() { echo "$SALA_SET_DIR/job.${1:-recycle}"; }
_job_get() { _kv_first "$(_job_file recycle)" "$1"; }
_job_set() { mkdir -p "$SALA_SET_DIR"; _kv_set "$(_job_file recycle)" "$1" "$2" j; }
_job_del() { local f; f=$(_job_file recycle); [ -e "$f" ] || return 0; _kv_without "$f" "$1" > "$f.j.${BASHPID:-$$}" 2>/dev/null; mv -f "$f.j.${BASHPID:-$$}" "$f"; }
recycle_job_cur() {   # → the id of the job's newest flag while it is open, else nothing
    local p; p=$(cat "$(_set_scope_file recycle)" 2>/dev/null)
    if [ -n "$p" ] && set_has "$p" && [ "$(set_val "$p" closed)" != 1 ]; then echo "$p"; fi
    return 0
}
gather_clear() { local k; for k in gather_first gather_last gather_keys gather_posted; do _job_del "$k"; done; }
recycle_job_gate() {   # <source> <flag key…> → 0: start now · 1: later (one line on stdout says why and when)
    local src="$1"; shift
    [ "$src" = op-recycle ] && return 0
    { [ "${SALA_RECYCLE_GATHER:-0}" -gt 0 ] && [ "${SALA_RECYCLE_GATHER_MAX:-0}" -gt 0 ]; } 2>/dev/null || return 0
    local cur now first last known k new=0 due due2
    cur=$(recycle_job_cur)
    if [ -z "$cur" ]; then gather_clear; return 0; fi
    _now_r now; first=$(_job_get gather_first); known=" $(_job_get gather_keys) "
    if [ -z "$first" ]; then
        first=$now; last=$now; _job_set gather_first "$first"; _job_set gather_last "$last"; _job_set gather_keys "$*"
    else
        last=$(_job_get gather_last); : "${last:=$first}"
        for k in "$@"; do case "$known" in *" $k "*) ;; *) new=1; known="$known$k ";; esac; done
        if [ "$new" = 1 ]; then last=$now; _job_set gather_last "$last"; known=${known# }; _job_set gather_keys "${known% }"; fi
    fi
    due=$((last + SALA_RECYCLE_GATHER)); due2=$((first + SALA_RECYCLE_GATHER_MAX)); [ "$due2" -lt "$due" ] && due=$due2
    [ "$now" -ge "$due" ] && return 0
    echo "the job of $(set_val "$cur" kind) $(set_val "$cur" label) is unfinished: waiting for flags to settle, it resets at $(local_clock "$due") (later while more come, at the latest $(local_clock "$due2"))"
    return 1
}
gather_note() {   # <line> — the one short post of a gathering: the job's own 🔄 headline, the line as its bullet; not repeated until the next gathering
    local cur first; cur=$(recycle_job_cur); first=$(_job_get gather_first)
    [ -n "$cur" ] && [ -n "$first" ] && [ "$(_job_get gather_posted)" != "$first" ] || return 0
    _job_set gather_posted "$first"
    sala_post "🔄 *$(set_val "$cur" kind) $(set_val "$cur" label) · $(set_val "$cur" done)/$(set_val "$cur" total)*" "$1"
}
set_prune() {  # watch: closed sets after 3 days, any set after 9 (a deferred pane may wait 8), pointers after 3
    [ -d "$SALA_SET_DIR" ] || return 0
    local f
    find "$SALA_SET_DIR" -maxdepth 1 -type f ! -name .lock ! -name .reconciled ! -name 'job.*' -mmin +4320 2>/dev/null | while IFS= read -r f; do
        case "${f##*/}" in
            current.*|*.t.*) rm -f "$f";;
            *) if grep -qx 'closed=1' "$f" || [ -n "$(find "$f" -mmin +12960 2>/dev/null)" ]; then rm -f "$f"; fi;;
        esac
    done
}

# ── provision sets ────────────────────────────────────────────────────────────
# A PROVISION SET is one `sala provision` run that left something on a box: the recycle set's
# machinery above with kind Provision, scope provision, its boxes as the set's units (N = boxes in the run, n = boxes OK; a
# box is OK when it has nothing left) and the box's leftover ITEMS under it. A clean run (every box OK, nothing left) is
# no set: provision's single fleet post, as before. Items, one per step that reported `failed` or `manual`:
#   failed  → provision's retry worker re-runs `provision --no-recycle <host…>` every SALA_RETRY_EVERY for SALA_RETRY_WINDOW
#             (the recycle retry worker's settings); a step that comes back ok/fixed settles its item
#   session → a session can fix it: the front agent is told (one inbox message per batch, the settle command in it); it fixes
#             the item and settles it (`sala provision --settle`)
#   owner   → the owner decides: the front agent files a board item (needs: decision), records "<id> is waiting on your OK in
#             <session>" (`sala provision --waiting`; that text replaces the item's detail in later posts), runs the step
#             once the answer is in and settles it. sala itself never calls stackshot: the text is opaque to it.
# The kind is the step line's optional 5th field, STEP|manual|<name>|<detail>|<session|owner> (none = owner). A box OFFLINE at run
# time is outstanding with no item and no worker: `watch` provisions it once the heartbeat store says it answers ssh again, and any later named run of it settles it into
# the SAME open set (provision routes a box outstanding in an open set to that set instead of a new one). Give-up: a
# failed item at the end of the worker's window; any other item, and an offline box, SALA_PROVISION_SET_WINDOW (7 days)
# after it appeared — a board decision can take days, and set_prune drops any set after 9, so the "closed at n/N" post
# comes out before the state is gone. Posts: the first (⚠️ · n/N OK, one bullet per box with leftovers, its items as ◦
# sub-bullets; the OK boxes in one bullet); then one per pass that changes a box (🔄 · n/N OK, ✅ … · set closed when it
# empties the set); "⚠️ … closed at n/N" once, when nothing is outstanding and something was given up.
# State keys besides the recycle set's: item=<host>|<step>|<kind>|<since>|<word>|<detail> · wait=<host>|<step>|<text> ·
# fix=<host>|<note> (what settled an item, for the box's ✅ bullet) · okn=<host>|<steps OK> · offline=<host> ·
# tell=<host>|<step> (a session/owner item the front agent has not been told yet; `watch` redelivers).
: "${SALA_PSET_TARGET:=}"                         # a front agent that takes a provision set's items (see pset_tell)
: "${SALA_PROVISION_SET_WINDOW:=604800}"
SALA_STEP_WORDS="${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/step-words.tsv"
# the box's own rows (a spec's own steps, same columns), read before the tracked table: a row there wins (config.example)
SALA_STEP_WORDS_MINE="${XDG_CONFIG_HOME:-$HOME/.config}/salamander/step-words.tsv"
SALA_PSET_LOG="$SALA_LOG_DIR/salamander-provision-sets.log"
pset_log() { local _t; [ -d "$SALA_LOG_DIR" ] || mkdir -p "$SALA_LOG_DIR"; _iso_now_r _t; echo "[$_t] $*" >> "$SALA_PSET_LOG"; }
step_word() { local w="" f fs=(); for f in "$SALA_STEP_WORDS_MINE" "$SALA_STEP_WORDS"; do [ -r "$f" ] && fs+=("$f"); done
    [ ${#fs[@]} -gt 0 ] && w=$(awk -F'\t' -v k="$1" '$1==k && !/^#/ {print $2; exit}' "${fs[@]}"); echo "${w:-$1}"; }
# pstep_parse <STEP line> → "<status>\t<name>\t<detail>\t<kind>"; the 5th field split off any line; kind: failed for a
# failed step, session|owner for a manual one (none given = owner), empty otherwise
_pstep_row_r() {  # <var> <STEP line> → the row pstep_parse prints, in <var> (no subshell and no tr)
    local l="${2#STEP|}" st name detail="" kind=""
    l=${l//[$'\t\r']/ }; st="${l%%|*}"; l="${l#*|}"; name="${l%%|*}"; [ "$l" != "$name" ] && detail="${l#*|}"
    case "$detail" in *'|session') kind=session; detail="${detail%|session}";; *'|owner') kind=owner; detail="${detail%|owner}";; esac
    case "$st" in failed) kind=failed;; manual) kind=${kind:-owner};; *) kind="";; esac
    printf -v "$1" '%s\t%s\t%s\t%s' "$st" "$name" "$detail" "$kind"
}
pstep_parse() { local _r; _pstep_row_r _r "$1"; printf '%s\n' "$_r"; }
pset_open() {  # (the two greps and the basename are the shell's own)
    local f l k=0 c=0; for f in "$SALA_SET_DIR"/[0-9]*; do
        [ -f "$f" ] || continue; case "$f" in *.t.*) continue;; esac
        k=0; c=0; { while IFS= read -r l || [ -n "$l" ]; do [ "$l" = kind=Provision ] && k=1; [ "$l" = closed=0 ] && c=1; done < "$f"; } 2>/dev/null
        [ "$k" = 1 ] && [ "$c" = 1 ] && printf '%s\n' "${f##*/}" 2>/dev/null   # (silent when the reader has left: a builtin's EPIPE message)
    done; return 0
}
pset_open_for() { local id; for id in $(pset_open); do grep -qxF "out=$1" "$SALA_SET_DIR/$id" && echo "$id"; done; return 0; }   # <host> → the open sets it is outstanding in
_pset_items() { set_vals "$1" item | awk -F'|' -v h="${2:-}" 'h == "" || $1 == h'; }   # <id> [host] → item values
_pset_item() { set_vals "$1" item | awk -F'|' -v h="$2" -v s="$3" '$1 == h && $2 == s {print; exit}'; }   # <id> <host> <step>
_pset_wait() { set_vals "$1" wait | awk -F'|' -v h="$2" -v s="$3" '$1 == h && $2 == s {print substr($0, length(h) + length(s) + 3); exit}'; }
_set_dropp() { local f="$SALA_SET_DIR/$1" t="$SALA_SET_DIR/$1.t.${BASHPID:-$$}"; awk -v p="$2=$3" 'index($0, p) != 1' "$f" > "$t"; mv -f "$t" "$f"; }   # <id> <key> <value prefix>
_pset_has_gave() { set_vals "$1" gave | grep -q "^$2[ :]"; }
pset_worker_live() { local f="$SALA_LOG_DIR/salamander-pretry.$1.pid"; [ -s "$f" ] && kill -0 "$(cat "$f")" 2>/dev/null; }
boxes() { if [ "$1" = 1 ]; then echo "1 box"; else echo "$1 boxes"; fi; }
# _pset_box <id> <host> → the box's bullet and its items as "◦ " sub-bullets, one per line
_pset_box() {
    local id="$1" h="$2" k okn it st w
    if grep -qxF "offline=$h" "$SALA_SET_DIR/$id"; then echo "$h: offline, sala provisions it when it's back"; return; fi
    k=$(_nlines "$(_pset_items "$id" "$h")"); okn=$(set_vals "$id" okn | awk -F'|' -v h="$h" '$1 == h {print $2; exit}')
    echo "$h: $([ "${okn:-0}" = 1 ] && echo "1 step OK" || echo "${okn:-0} steps OK"), $k left"
    _pset_items "$id" "$h" | while IFS='|' read -r _ st _ _ w it; do
        echo "◦ $w: $(_pset_wait "$id" "$h" "$st" | grep . || echo "$it")"
    done
}
_pset_drop_item() {  # <id> <host> <step> — the item and what hangs on it (wait, tell)
    local it; it=$(_pset_item "$1" "$2" "$3"); [ -n "$it" ] && _set_drop "$1" item "$it"
    _set_dropp "$1" wait "$2|$3|"; _set_drop "$1" tell "$2|$3"
}
_pset_box_ok() { _set_drop "$1" out "$2"; _set_put "$1" done $(( $(set_val "$1" done) + 1 )); }
# _pset_box_check <id> <host> [back] → prints the box's ✅ bullet when it just became OK (nothing left, nothing given up);
# a box with nothing left but something given up stops being outstanding, uncounted
_pset_box_check() {
    local id="$1" h="$2" notes okn
    _set_out "$id" "$h" || return 0
    grep -qxF "offline=$h" "$SALA_SET_DIR/$id" && return 0
    [ -z "$(_pset_items "$id" "$h")" ] || return 0
    if _pset_has_gave "$id" "$h"; then _set_drop "$id" out "$h"; return 0; fi
    notes=$(set_vals "$id" fix | awk -F'|' -v h="$h" '$1 == h {print substr($0, length(h) + 2)}' | paste -sd, - | sed 's/,/, /g')
    okn=$(set_vals "$id" okn | awk -F'|' -v h="$h" '$1 == h {print $2; exit}')
    [ -z "$notes" ] && [ "${3:-}" = back ] && notes="back online, ${okn:-0} steps OK"
    _pset_box_ok "$id" "$h"; echo "$h: ${notes:-provisioned}, $(set_after "$id")"
}
_pset_settle_item() {  # <id> <host> <step> ok|gave <note> — the item's end (under the lock); the box's ✅ bullet, if any, on stdout
    local id="$1" h="$2" s="$3" how="$4" note="$5" it w
    it=$(_pset_item "$id" "$h" "$s"); [ -n "$it" ] || return 0
    w=$(printf '%s' "$it" | cut -d'|' -f5)
    if [ "$how" = ok ]; then _set_add "$id" fix "$h|${note:-$w done}"; else _set_add "$id" gave "$h $w: ${note:-given up}"; fi
    _pset_drop_item "$id" "$h" "$s"
}
# pset_create <id> <result dir> <host…> — a run's new set (the run left something): written whole, then its first post
pset_create() {
    local id="$1" d="$2"; shift 2; local h N=$# nok=0 kv=() line st name detail kind okn left now b=() off=() bx
    now=$(date +%s)
    for h in "$@"; do
        if [ "$(cat "$d/$h.mark" 2>/dev/null)" = "⏭️" ]; then kv+=("out=$h" "offline=$h"); continue; fi
        okn=0; left=0
        [ -f "$d/$h.steps" ] || { kv+=("item=$h|run|failed|$now|$(step_word run)|no result, see the log"); left=1; }
        _stepf=$d/$h.steps; [ -f "$_stepf" ] || _stepf=/dev/null
        while IFS= read -r line; do
            [[ $line == 'STEP|'* ]] || continue
            _pstep_row_r _psr "$line"; IFS=$'\t' read -r st name detail kind <<< "$_psr"
            case "$st" in
                ok|fixed) okn=$((okn+1)) ;;
                failed|manual) left=$((left+1)); kv+=("item=$h|$name|$kind|$now|$(step_word "$name")|$detail"); [ "$kind" = failed ] || kv+=("tell=$h|$name") ;;
            esac
        done < "$_stepf"
        kv+=("okn=$h|$okn")
        if [ "$left" = 0 ]; then nok=$((nok+1)); else kv+=("out=$h"); fi
    done
    set_create "$id" Provision provision "$N" "$nok" - 1 "${kv[@]}"
    [ "$nok" -gt 0 ] && b+=("$(boxes "$nok") provisioned")
    for h in $(set_vals "$id" out); do
        mapfile -t bx < <(_pset_box "$id" "$h")
        if grep -qxF "offline=$h" "$SALA_SET_DIR/$id"; then off+=("${bx[@]}"); else b+=("${bx[@]}"); fi
    done
    pset_log "set $id: $nok/$N OK, $(set_count "$id" item) item(s), $(set_count "$id" offline) offline"
    _set_post "⚠️ *Provision $(set_val "$id" label) · $nok/$N OK*" ${b[@]+"${b[@]}"} ${off[@]+"${off[@]}"}
}
# _pset_apply <id> <result dir> <host…> — a later run of boxes outstanding in this set (a retry, watch's provision of a box
# back online, any named run): steps back ok/fixed settle their items; new leftovers join the set (a session/owner one
# to be told); one post for the pass when a box became OK or new leftovers joined (under the lock)
_pset_apply() {
    local id="$1" d="$2"; shift 2; local h oks=() ex=() now line st name detail kind okn back joined it b bx
    set_has "$id" && [ "$(set_val "$id" closed)" != 1 ] || return 0
    now=$(date +%s)
    for h in "$@"; do
        _set_out "$id" "$h" || continue
        [ "$(cat "$d/$h.mark" 2>/dev/null)" = "⏭️" ] && continue   # still asleep: nothing changes
        [ -f "$d/$h.steps" ] || continue
        back=""; grep -qxF "offline=$h" "$SALA_SET_DIR/$id" && { back=back; _set_drop "$id" offline "$h"; }
        okn=0; joined=0
        while IFS= read -r line; do
            [[ $line == 'STEP|'* ]] || continue
            _pstep_row_r _psr "$line"; IFS=$'\t' read -r st name detail kind <<< "$_psr"
            it=$(_pset_item "$id" "$h" "$name")
            case "$st" in
                ok|fixed) okn=$((okn+1)); [ -n "$it" ] && _pset_settle_item "$id" "$h" "$name" ok "$(step_word "$name") $([ "$st" = fixed ] && echo fixed || echo "OK now")" ;;
                failed|manual) [ -n "$it" ] && continue
                    _set_add "$id" item "$h|$name|$kind|$now|$(step_word "$name")|$detail"; [ "$kind" = failed ] || _set_add "$id" tell "$h|$name"; joined=1 ;;
            esac
        done < "$d/$h.steps"
        _set_dropp "$id" okn "$h|"; _set_add "$id" okn "$h|$okn"
        b=$(_pset_box_check "$id" "$h" "$back")
        if [ -n "$b" ]; then oks+=("$b")
        elif _set_out "$id" "$h" && { [ "$joined" = 1 ] || [ -n "$back" ]; }; then mapfile -t bx < <(_pset_box "$id" "$h"); ex+=("${bx[@]}"); fi
    done
    pset_log "set $id: a run of $* — $(set_val "$id" done)/$(set_val "$id" total) OK, $(set_count "$id" item) item(s) open"
    _set_close_posts "$id" ${oks[@]+"${oks[@]}"} -- ${ex[@]+"${ex[@]}"}
}
# _pset_settle <id> <host> <step> ok|gave [note] — `sala provision --settle` (under the lock)
_pset_settle() {
    local id="$1" h="$2" s="$3" how="$4" note="${5:-}" b
    set_has "$id" && [ "$(set_val "$id" kind)" = Provision ] || { echo "✗ no provision set $id (open ones: $(pset_open | tr '\n' ' '))"; return 1; }
    [ "$(set_val "$id" closed)" != 1 ] || { echo "✗ provision set $id is closed already"; return 1; }
    [ -n "$(_pset_item "$id" "$h" "$s")" ] || { echo "✗ set $id has no open item $s on $h (open: $(_pset_items "$id" | cut -d'|' -f1,2 | tr '\n' ' '))"; return 1; }
    _pset_settle_item "$id" "$h" "$s" "$how" "$note"
    b=$(_pset_box_check "$id" "$h")
    pset_log "set $id: $h $s settled $how${note:+ ($note)}"
    _set_close_posts "$id" ${b:+"$b"}
    echo "✓ $h $s settled ($how) in Provision $(set_val "$id" label): $(set_val "$id" done)/$(set_val "$id" total) OK, $(_nlines "$(_pset_items "$id")") item(s) still open$([ "$(set_val "$id" closed)" = 1 ] && echo ', set closed')"
}
# _pset_waiting <id> <host> <step> <text> — `sala provision --waiting`: the text stands in for the item's detail from now on
_pset_waiting() {
    local id="$1" h="$2" s="$3" t="$4"
    set_has "$id" && [ "$(set_val "$id" kind)" = Provision ] && [ "$(set_val "$id" closed)" != 1 ] || { echo "✗ no open provision set $id (open ones: $(pset_open | tr '\n' ' '))"; return 1; }
    [ -n "$(_pset_item "$id" "$h" "$s")" ] || { echo "✗ set $id has no open item $s on $h"; return 1; }
    _set_dropp "$id" wait "$h|$s|"; _set_add "$id" wait "$h|$s|$t"; pset_log "set $id: $h $s waiting — $t"
    echo "✓ $h $s in Provision $(set_val "$id" label): \"$t\" (later posts show it in place of the detail)"
}
# _pset_expire <id> [worker-end] — the give-ups (under the lock): a failed item once no worker is left and its window
# (SALA_RETRY_WINDOW) has passed, or at once at the worker's end; any other item and an offline box after
# SALA_PROVISION_SET_WINDOW. Then the "closed at n/N" post, once, if that left nothing outstanding.
_pset_expire() {
    local id="$1" end="${2:-}" now h s kind since w det wt gb live=0 touched=() t0
    set_has "$id" && [ "$(set_val "$id" closed)" != 1 ] || return 0
    now=$(date +%s); pset_worker_live "$id" && live=1
    while IFS='|' read -r h s kind since w det; do
        [ -n "$h" ] || continue
        if [ "$kind" = failed ]; then
            if [ "$end" != worker-end ]; then [ "$live" = 0 ] && [ "$now" -ge $(( since + SALA_RETRY_WINDOW + SALA_RETRY_EVERY )) ] || continue; fi
            gb="$h $w: still failing after $(dur_words "$SALA_RETRY_WINDOW") ($det)"
        else
            [ "$now" -ge $(( since + SALA_PROVISION_SET_WINDOW )) ] || continue
            wt=$(_pset_wait "$id" "$h" "$s")
            if [ -n "$wt" ]; then gb="$h $w: ${wt/ is waiting / is still waiting }"; else gb="$h $w: still open after $(dur_words "$SALA_PROVISION_SET_WINDOW") ($det)"; fi
        fi
        _set_add "$id" gave "$gb"; _pset_drop_item "$id" "$h" "$s"; touched+=("$h")
    done < <(_pset_items "$id")
    t0=$(set_val "$id" t0)
    if [ "$end" != worker-end ] && [ "$now" -ge $(( t0 + SALA_PROVISION_SET_WINDOW )) ]; then
        for h in $(set_vals "$id" offline); do _set_add "$id" gave "$h: still offline after $(dur_words "$SALA_PROVISION_SET_WINDOW")"; _set_drop "$id" offline "$h"; touched+=("$h"); done
    fi
    [ ${#touched[@]} -gt 0 ] || return 0
    pset_log "set $id: gave up on ${touched[*]}"
    for h in "${touched[@]}"; do _pset_box_check "$id" "$h" >/dev/null; done   # nothing left but something given up: no longer outstanding
    _set_close_posts "$id"
}
pset_expire() { _set_locked _pset_expire "$@"; }
_pset_tell_text() {  # <id> → the message for the items not told yet (empty: nothing to tell)
    local id="$1" e h s it w det kind ss="" hw="" n=0
    for e in $(set_vals "$id" tell); do
        h="${e%%|*}"; s="${e#*|}"; it=$(_pset_item "$id" "$h" "$s"); [ -n "$it" ] || continue
        kind=$(printf '%s' "$it" | cut -d'|' -f3); w=$(printf '%s' "$it" | cut -d'|' -f5); det=$(printf '%s' "$it" | cut -d'|' -f6-); n=$((n+1))
        if [ "$kind" = session ]; then
            ss="$ss"$'\n'"• $h · $s$([ "$w" != "$s" ] && echo " ($w)"): $det"$'\n'"  sala provision --settle $id $h $s ok \"<what was done, in plain words>\""
        else
            hw="$hw"$'\n'"• $h · $s$([ "$w" != "$s" ] && echo " ($w)"): $det"$'\n'"  sala provision --waiting $id $h $s \"<item id> is waiting on your OK in <your session>\""$'\n'"  sala provision --settle $id $h $s ok \"<what was done, in plain words>\""
        fi
    done
    [ "$n" -gt 0 ] || return 0
    printf '%s\n' "[sala provision] Provision $(set_val "$id" label) (set $id) left $n item(s) for you. Each command below is one plain call: run them one at a time."
    [ -n "$ss" ] && printf '\n%s%s\n' "A session can fix these: fix each (you, or hand it to the session that owns it), then settle it:" "$ss"
    [ -n "$hw" ] && printf '\n%s%s\n' "These need ${SALA_OWNER_NAME}: file a board item for each (needs: decision) and record it with --waiting; once the answer is in, run the step and settle it:" "$hw"
    printf '\n%s\n' "An item that cannot be done: sala provision --settle $id <host> <step> gave \"<why, in plain words>\". sala makes the set's Slack posts from these calls; post nothing yourself. Open items: sala provision --sets"
}
_pset_told() { local id="$1" e; shift; for e in "$@"; do _set_drop "$id" tell "$e"; done; _set_dropp "$id" tellfail ""; }
# _inbox_push <session> <text> → 0 delivered into that session's inbox as a turn (the pane,
# its claude, its messaging socket); 2 not live, 4 no socket or the push failed
_inbox_push() {
    local target="$1" pane mpid="" sock
    pane=$(tmux list-panes -t "$(tmux_win_t "$target")" -F '#{pane_id}' 2>/dev/null | head -1)
    [ -n "$pane" ] && mpid=$(claude_pid_pushable "$(tmux display -p -t "$pane" '#{pane_pid}')" 2>/dev/null)
    [ -n "$mpid" ] || return 2
    sock=$(session_socket "$mpid"); [ -n "$sock" ] || return 4
    session_push "$sock" "$2" >/dev/null 2>&1 || return 4
}
# alert_message <session the alert is about> <text> [question|promise] → sends <text> as a stackshot board message to a
# session of SALA_ALERT_MESSAGE_TO other than that
# one, and prints its name. 0 = delivered, or possibly delivered (no answer after the send: it is not sent again, to anyone). 1 = none took it: each
# clear refusal tries the next name. For a machine whose alerts reach nobody otherwise (a VM with no Slack key and no local lead). It uses this
# machine's own board credential and types nothing into a pane. Every refusal and unanswered send is in the watch log with the client's reason.
# Where EVERY name was refused because a VM's board token may send no message, and a kind is given, it is filed as a job
# alert instead (alert_job).
: "${SALA_ALERT_MESSAGE_TO:=}"
: "${SALA_ALERT_SEND_TIMEOUT:=180}"   # above `client.py message`'s own 130 s wait for delivery: a shorter cut would leave a delivered message looking unsent
_alert_log() { mkdir -p "$SALA_LOG_DIR" 2>/dev/null; echo "[$(date -Is)] $*" >> "$SALA_LOG_DIR/salamander-watch.log"; }
_alert_refused() {  # <exit code> <the client's status line> → 0 when the message certainly did not arrive
    [ "$1" != 124 ] && [ "$1" -lt 128 ] || return 1   # cut off
    case "$2" in
        "[4"[0-9][0-9]"]"*|*"Connection refused"*|*"Name or service not known"*|*"name resolution"*|*"Network is unreachable"*|*"No route to host"*|*"Cloudflare Access refused"*) return 0 ;;
        "["[0-9]*) return 1 ;;
    esac
    return 0   # no status line: the client stopped before it sent
}
# THE JOB ALERT. `client.py job-failed <unit> <host> <time> <project>` files a board item for the project; `job-ok`
# closes it. No text goes into it: the unit says the kind and the session. The server keeps ONE open item per kind,
# session and host (the epoch is no part of it), and a later alert joins it with nobody told again, so every end of a
# question or a promise sends its job-ok. $SALA_STATE_DIR/alert-jobs/<kind>.<session> holds the unit while the thing
# is open; alert_job_over renames it to *.<epoch>.over (no call, so it is safe under a lock) and alert_job_flush
# sends the job-ok, with the time of the end: the server holds a job-ok older than the item's latest alert.
_alert_iso_r() { TZ=UTC0 printf -v "$1" '%(%Y-%m-%dT%H:%M:%SZ)T' "$2"; }   # <var> <epoch>
_alert_job_call() {  # <job-failed|job-ok> <args…> → the client's exit code, ALERT_OUT = what it said
    local c; c=$(stackshot_client) || { ALERT_OUT="no stackshot client on this machine"; return 1; }
    ALERT_OUT=$(timeout -k 5 "$SALA_ALERT_SEND_TIMEOUT" python3 -I "$c" "$@" </dev/null 2>&1)
}
alert_job() {  # <kind> <session or name> [<project>] → 0 filed (ALERT_UNIT), 1 not (logged)
    local key f unit="" now at host project="${3:-}" rc
    _key_r key "$2"; f="$SALA_STATE_DIR/alert-jobs/$1.${key:0:60}"
    { IFS= read -r unit < "$f"; } 2>/dev/null || :
    _now_r now; [ -n "$unit" ] || unit=${ALERT_FIXED:-sala-$1.${key:0:60}.$now}
    ALERT_UNIT=$unit
    # written before the call: one that is cut off may have arrived, and must still be closed
    mkdir -p "${f%/*}" && printf '%s\n' "$unit" > "$f" ||
        { _alert_log "job alert about $2 not filed: ${f%/*} cannot be written"; return 1; }
    [ -n "$project" ] || { retire_project_of "$2"; project=$RETIRE_PROJ; }
    local word='[A-Za-z0-9][A-Za-z0-9._-]{0,59}'   # the server's own shape of a project
    [[ $project =~ ^$word(/$word){0,2}$ ]] || project=${SALA_JOB_ALERT_FALLBACK:--}
    _hostname_r host
    _alert_iso_r at "$now"
    _alert_job_call job-failed "$unit" "$host" "$at" "$project"; rc=$?
    [ "$rc" = 0 ] ||
        { _alert_log "job alert about $2 not filed (exit $rc): $(_lastline "${ALERT_OUT:0:300}")"; return 1; }
    _alert_log "job alert about $2 filed as $unit (project $project): $(_lastline "${ALERT_OUT:0:200}")"
}
alert_job_over() {  # <kind> <session or name> — what the alert was about has ended; nothing when none was filed
    local key f now; _key_r key "$2"; f="$SALA_STATE_DIR/alert-jobs/$1.${key:0:60}"
    [ -e "$f" ] || return 0; _now_r now; mv -f "$f" "$f.$now.over"
}
# A job-ok is not sent while its item still stands for something: a newer alert of the session holds it (the .over
# file goes), or the session waits at a newer question, not told yet (the alert is open again, and that question's
# end closes it).
_alert_job_held() {  # <.over file> <unit> → 0 held
    local m kind u other
    m=${1%.over}; m=${m%.*}; kind=${m##*/}; kind=${kind%%.*}
    for u in "${m%/*}/$kind".*; do
        [[ $u != *.over ]] && { IFS= read -r other < "$u"; } 2>/dev/null && [ "${other%.*}" = "${2%.*}" ] || continue
        rm -f "$1"; return 0
    done
    [ "$kind" = question ] && _alert_waits "${m##*/question.}" && mv -f "$1" "$m"
}
_alert_waits() {  # <session key, 60 characters at most> → 0 when the stuck watch has a question of it up
    awk -F= -v p="s.$1" 'index($1, p) == 1 && $1 ~ /\.hash$/ && $2 != "" && (length(p) == 62 || $1 == p ".hash") {f = 1}
        END {exit !f}' "$SALA_STATE_DIR/stuck.state" 2>/dev/null
}
alert_job_drop() {  # <session> — retired or gone from this machine: nothing here will see its question or promise end
    alert_job_over question "$1"; alert_job_over promise "$1"
}
alert_job_flush() {  # [<kind> <session or name>] → job-ok for what is over (all, or that one's); 1: not all sent
    local f unit at host now iso rc=0 key="" glob="*"
    if [ $# = 2 ]; then _key_r key "$2"; glob="$1.${key:0:60}.*"; fi
    for f in "$SALA_STATE_DIR"/alert-jobs/$glob.over; do
        [ -e "$f" ] || continue
        { IFS= read -r unit < "$f"; } 2>/dev/null || continue
        ! _alert_job_held "$f" "$unit" || continue
        at=${f%.over}; at=${at##*.}; _now_r now; _hostname_r host; _alert_iso_r iso "$at"
        if _alert_job_call job-ok "$unit" "$host" "$iso"; then rm -f "$f"; _alert_log "job alert $unit closed"
        elif [ $(( now - at )) -gt 86400 ]; then
            rm -f "$f"
            _alert_log "job alert $unit not closed in a day: close its item by hand: $(_lastline "${ALERT_OUT:0:300}")"
        else rc=1; _alert_log "job alert $unit not closed, tried again: $(_lastline "${ALERT_OUT:0:300}")"; fi
    done
    return $rc
}
alert_job_rename() {  # <old> <new> — an open alert follows its session (its unit keeps the old name)
    local k d="$SALA_STATE_DIR/alert-jobs" old new f from; _key_r old "$1"; _key_r new "$2"
    for k in question promise; do
        from="$d/$k.${old:0:60}"
        for f in "$from" "$from".*.over; do
            [ ! -e "$f" ] || mv -f "$f" "$d/$k.${new:0:60}${f#"$from"}"
        done
    done
}
alert_message() {
    local to c out rc why tried=0 vm=0; local -a names=()
    [ -n "$SALA_ALERT_MESSAGE_TO" ] || return 1
    c=$(stackshot_client) || { _alert_log "message about $1 not sent: no stackshot client on this machine"; return 1; }
    IFS=$' \t\n,' read -r -d '' -a names <<<"$SALA_ALERT_MESSAGE_TO"   # read, not an unquoted expansion: no filename expansion
    for to in ${names[@]+"${names[@]}"}; do
        [ "$to" != "$1" ] || continue
        out=$(printf '%s\n' "$2" | timeout -k 5 "$SALA_ALERT_SEND_TIMEOUT" python3 -I "$c" message "$to" - --sender sala-watch 2>&1); rc=$?
        [ "$rc" != 0 ] || { printf '%s\n' "$to"; return 0; }
        why=$(grep -m1 '^\[[0-9]' <<<"$out" || tail -n 1 <<<"$out"); why=${why:0:200}
        tried=$((tried + 1)); case "$why" in "[403]"*"not open to a VM's board token"*) vm=$((vm + 1)) ;; esac
        if _alert_refused "$rc" "$why"; then _alert_log "message to $to about $1 was refused (exit $rc): $why"; continue; fi
        _alert_log "message to $to about $1 got no answer (exit $rc): possibly delivered, not sent again: $why"
        printf '%s\n' "$to"; return 0
    done
    [ -n "${3:-}" ] && [ "$tried" -gt 0 ] && [ "$vm" = "$tried" ] || return 1
    alert_job "$3" "$1" || return 1
    printf 'job alert %s\n' "$ALERT_UNIT"
}
# A POST THAT CANNOT GO OUT. Where the notify command is absent or fails and SALA_ALERT_MESSAGE_TO is set, a warning is
# written to salamander-unposted.log and queued in $SALA_STATE_DIR/alert-post/<kind>.<cause> ("state tries epoch").
# `sala watch --tell` sends fixed words as the board message (alert_message; a VM's token gets the job alert, unit
# sala-alert-<kind>); no word of the post leaves the machine. One entry a cause: a repeat only dates it anew. A cause
# with a visible end is named by ALERT_KIND and ALERT_CAUSE (one a line) and ends at alert_ended; "once", the cause of a
# post that names none, ends after a day with no repeat (alert_post_expire, the watch's tick).
alert_unposted() {  # <the post's text>
    [ -n "$SALA_ALERT_MESSAGE_TO" ] && [ -z "${SALA_ALERT_NO_FALLBACK:-}" ] || return 0
    local kind="${ALERT_KIND:-}" d="$SALA_STATE_DIR/alert-post" s c key f now state tries
    if [ -z "$kind" ]; then   # named for the file that posted
        for s in "${BASH_SOURCE[@]}"; do s=${s##*/}; s=${s%.sh}; [ "$s" = common ] || break; done
        case "$s" in common|salamander) kind=fleet ;; barepane) kind=panes ;; op) kind=operation ;; *) kind=$s ;; esac
    fi
    mkdir -p "$d" "$SALA_LOG_DIR" 2>/dev/null || return 0
    _now_r now
    ( umask 077; printf '[%s] %s\n%s\n' "$(date -Is)" "$kind" "$1" >> "$SALA_LOG_DIR/salamander-unposted.log" )
    while IFS= read -r c; do
        [ -n "$c" ] || continue
        _key_r key "$c"; f="$d/$kind.${key:0:60}"; state=queued tries=0
        [ ! -r "$f" ] || read -r state tries _ < "$f" || :
        printf '%s %s %s\n' "$state" "$tries" "$now" > "$f"
    done <<< "${ALERT_CAUSE:-once}"
}
alert_ended() {  # <kind> <cause…> — what was posted about has ended
    local kind=$1 c key f; shift
    [ -d "$SALA_STATE_DIR/alert-post" ] || return 0
    for c in "$@"; do
        _key_r key "$c"; key=${key:0:60}; f="$SALA_STATE_DIR/alert-post/$kind.$key"
        [ -e "$f" ] || continue
        rm -f "$f"; alert_job_over "$kind" "$key"
    done
}
alert_post_expire() {  # the one-offs with no repeat for a day are over
    local f now at
    _now_r now
    for f in "$SALA_STATE_DIR"/alert-post/*.once; do
        [ -r "$f" ] && read -r _ _ at < "$f" || continue
        [ $(( now - at )) -lt 86400 ] || { f=${f##*/}; alert_ended "${f%.once}" once; }
    done
}
alert_post_send() {  # `sala watch --tell`: what is queued, told once
    local f name kind key state tries at to host text ALERT_FIXED
    _hostname_r host
    for f in "$SALA_STATE_DIR"/alert-post/*; do
        [ -r "$f" ] && read -r state tries at < "$f" && [ "$state" = queued ] || continue
        name=${f##*/}; kind=${name%%.*}; key=${name#*.}; ALERT_FIXED="sala-alert-$kind"
        text="[sala watch] an alert of kind $kind on $host could not be posted there. Read it on $host in "
        text+="salamander-unposted.log, in sala's log folder, and mend the notify command."
        if to=$(alert_message "$key" "$text" "$kind"); then
            state=message; [[ $to != "job alert "* ]] || state=job
        else tries=$((tries + 1)); fi
        if [ ! -e "$f" ]; then alert_job_over "$kind" "$key"    # it ended while the send ran
        elif [ "$state" = queued ] && [ "$tries" -ge "${SALA_ALERT_MESSAGE_TRIES:-12}" ]; then
            rm -f "$f"; alert_job_over "$kind" "$key"
            _alert_log "alert of kind $kind told to nobody after $tries tries: see salamander-unposted.log"
        else
            read -r _ _ at < "$f" || :   # a repeat during the send dated it anew
            printf '%s %s %s\n' "$state" "$tries" "$at" > "$f"
        fi
    done
}
# pset_tell <id> — tell SALA_PSET_TARGET (a session name, unset = none: a front agent) about the set's session/owner items
# not told yet, `[for <owner>]` on the first line of the text. A target that is not live changes
# nothing: the items go out as one post to sala's alert destination (config BRIEFING_BOT_*) naming `sala provision --sets`, and count as told (nothing to retry against). A live target whose push fails (exit 4) keeps its items open: the one post, retried each tick.
pset_tell() {
    local id="$1" txt tells trc=0
    # the list first, then the text: an item added in between is sent and told again later, never marked told unsent
    mapfile -t tells < <(set_vals "$id" tell)
    txt=$(_set_locked _pset_tell_text "$id"); [ -n "$txt" ] || return 0
    if [ -n "${SALA_PSET_TARGET:-}" ]; then
        _inbox_push "$SALA_PSET_TARGET" "[for ${SALA_OWNER_NAME}]"$'\n'"$txt" || trc=$?
        if [ "$trc" = 0 ]; then
            _set_locked _pset_told "$id" "${tells[@]}"; pset_log "set $id: told $SALA_PSET_TARGET about ${#tells[@]} item(s)"; return 0
        fi
        pset_log "set $id: $SALA_PSET_TARGET (SALA_PSET_TARGET) could not be told (exit $trc)"
        if [ "$trc" = 4 ]; then   # the session is live but nothing reached it: not told; the Slack post goes out once, the tick retries the push
            [ "$(set_val "$id" tellfail)" = 1 ] || ALERT_KIND=provision-items ALERT_CAUSE="$id" sala_post "⚠️ *Provision $(set_val "$id" label) left $(plural "${#tells[@]}" item) that $SALA_PSET_TARGET did not receive*" "the push to its inbox failed, so the items stay open and are retried" "the items and the commands that settle them: sala provision --sets (set $id)" "Details: $SALA_PSET_LOG"
            _set_locked _set_put "$id" tellfail 1; pset_log "set $id: ${#tells[@]} item(s) NOT delivered, kept open (not counted as told)"; return 0
        fi
    fi
    ALERT_KIND=provision-items ALERT_CAUSE="$id" sala_post "⚠️ *Provision $(set_val "$id" label) left $(plural "${#tells[@]}" item) with nobody to hand them to*" "no session is set to take them (SALA_PSET_TARGET), so they are posted here instead of a session's inbox" "the items and the commands that settle them: sala provision --sets (set $id)" "Details: $SALA_PSET_LOG"
    _set_locked _pset_told "$id" "${tells[@]}"; pset_log "set $id: ${#tells[@]} item(s) posted to Slack instead"
}
# pset_worker <id> — the set's retry worker for its failed items, detached, one per set
pset_worker() {
    pset_worker_live "$1" && return 0
    local detach=setsid; command -v setsid >/dev/null 2>&1 || detach=nohup
    $detach "$SALA_BIN" provision --retry-worker "$1" </dev/null >>"$SALA_PSET_LOG" 2>&1 9>&- &
}
_pset_failed_hosts() { _pset_items "$1" | awk -F'|' '$3 == "failed" {print $1}' | sort -u; }
pset_followup() { pset_tell "$1"; [ -n "$(_pset_failed_hosts "$1")" ] && [ "${SALA_PSET_WORKER:-}" != "$1" ] && pset_worker "$1"; return 0; }
# one writer at a time: a recycle holds and releases from parallel jobs since the first release, and the lists are edited by
# read-modify-write, so two unserialized holds would lose one key (a mkdir lock, portable; the section is milliseconds
# long, so a lock older than 10 s belongs to a dead holder and is taken over)
# one editor at a time, blocking: flock (kernel-released, never broken by a waiter) on fd 8 (fd 9 is the recycle lock);
# the mkdir lock only where flock is missing (macOS). Why: the old mkdir lock broke itself after 10 s under the
# three-phase recycle's many parallel releases, and two holds were left behind (one with no ledger row, so never freed).
_hold_lock() {
    if command -v flock >/dev/null 2>&1; then exec 8>"$SALA_INBOX_LEDGER.lock"; flock -w 60 8 || true; return 0; fi
    local d="$SALA_INBOX_LEDGER.lock.d" i; for ((i=0; i<200; i++)); do mkdir "$d" 2>/dev/null && return 0; sleep 0.05; done; rm -rf "$d"; mkdir "$d" 2>/dev/null || true
}
_hold_unlock() { if command -v flock >/dev/null 2>&1; then flock -u 8 2>/dev/null; exec 8>&-; else rmdir "$SALA_INBOX_LEDGER.lock.d" 2>/dev/null; fi; }
_hold_edit() {  # <add|del> <key…> — on both held lists, atomically per file, only the keys given
    local op="$1"; shift; local f k tmp
    [ -d "$SALA_INBOX_HOLD_DIR" ] || return 0
    for f in "$SALA_INBOX_HOLD_DIR/held-msg.txt" "$SALA_INBOX_HOLD_DIR/held-hub.txt"; do
        tmp="$f.sala.${BASHPID:-$$}.$RANDOM"; { [ -f "$f" ] && cat "$f"; } > "$tmp" 2>/dev/null
        for k in "$@"; do
            [ -n "$k" ] || continue
            if [ "$op" = add ]; then grep -qxF -- "$k" "$tmp" || printf '%s\n' "$k" >> "$tmp"
            else grep -vxF -- "$k" "$tmp" > "$tmp.2"; mv -f "$tmp.2" "$tmp"; fi
        done
        mv -f "$tmp" "$f"
    done
}
# _inbox_edit <add|del> <uuid> <name> → 0 done (the server answered, or the files were edited) · 1 not done, INBOX_WHY says why. Server mode only; it runs outside the hold lock (a call takes up to
# SALA_INBOX_TIMEOUT s). A server that has no such call (an older stackshot) falls back to the files when this box has the hold folder, and is no answer when it has not.
# A release the server took may name keys that another tool's file still holds (the answer's held_elsewhere: a reboot's resume, a tool on the server's box): they are left to the tool that wrote
# them, are no failure of the release, and are listed in INBOX_ELSEWHERE.
_inbox_edit() {
    local op=$1 rc l k; shift; INBOX_WHY=""; INBOX_ELSEWHERE=()
    if [ "$op" = add ]; then _inbox_call hold "$SALA_INBOX_HOLD_MINUTES" "$@"; else _inbox_call release "$@"; fi; rc=$?
    if [ "$rc" = 0 ]; then
        [ "$op" = del ] && while IFS=$'\t' read -r l k; do [ "$l" = elsewhere ] && [ -n "$k" ] && INBOX_ELSEWHERE+=("$k"); done <<< "$INBOX_OUT"
        return 0
    fi
    if [ "$rc" = 3 ] && [ -d "$SALA_INBOX_HOLD_DIR" ]; then _hold_lock; _hold_edit "$op" "$@"; _hold_unlock; return 0; fi
    INBOX_WHY=$INBOX_OUT; [ "$rc" != 3 ] || INBOX_WHY="$INBOX_OUT, and this box has no hold folder to use instead"
    return 1
}
_inbox_row_drop() {  # <uuid> — the ledger row of a hold taken off (under the hold lock)
    local lt="$SALA_INBOX_LEDGER.${BASHPID:-$$}.$RANDOM"   # named once: in a redirect $BASHPID is the forked grep's pid
    [ -f "$SALA_INBOX_LEDGER" ] && { grep -vF -- "	$1	" "$SALA_INBOX_LEDGER" > "$lt"; mv -f "$lt" "$SALA_INBOX_LEDGER"; }
    return 0
}
# _inbox_others <add|del> <uuid> <name> → 0 done · 1 not done, INBOX_WHY says why. Files mode keeps the own board's hold in the files above; every OTHER board this machine keeps is held and released
# through the client (`--board`: lib/inboxhold.py hold-others / release-others). A machine with one board has no other board and the call does nothing; a board that cannot be asked is not held.
_inbox_others() {
    local rc; INBOX_WHY=""
    if [ "$1" = add ]; then _inbox_call hold-others "$SALA_INBOX_HOLD_MINUTES" "$2" "$3"; else _inbox_call release-others "$2" "$3"; fi; rc=$?
    [ "$rc" = 0 ] && return 0
    INBOX_WHY=$INBOX_OUT; return 1
}
inbox_hold() {  # <uuid> <name> → 0 held (in files mode also when there is no hold folder: nothing to hold) · 1 server mode and the hold was NOT made (INBOX_WHY; one line on stderr)
    local m rc=0 k; local -a fresh=(); inbox_mode_r m
    if [ "$m" = server ]; then
        _hold_lock; printf '%s\t%s\t%s\n' "$(date +%s)" "$1" "$2" >> "$SALA_INBOX_LEDGER"; _hold_unlock   # the row first: a hold the server took and we never heard of is still freed by inbox_release_stale
        _inbox_edit add "$1" "$2" || { rc=1; echo "inbox: the hold of ${2:-$1} was not made: $INBOX_WHY" >&2; }
        return $rc
    fi
    if [ -d "$SALA_INBOX_HOLD_DIR" ]; then
        _hold_lock
        for k in "$1" "$2"; do [ -n "$k" ] && ! grep -qxF -- "$k" "$SALA_INBOX_HOLD_DIR"/held-msg.txt "$SALA_INBOX_HOLD_DIR"/held-hub.txt 2>/dev/null && fresh+=("$k"); done   # a key already held (by another tool) stays on a rollback
        _hold_edit add "$1" "$2"; printf '%s\t%s\t%s\n' "$(date +%s)" "$1" "$2" >> "$SALA_INBOX_LEDGER"; _hold_unlock
    fi   # no hold folder: the own board has nothing to hold, the other boards are reached through the client all the same
    if ! _inbox_others add "$1" "$2"; then
        local why=$INBOX_WHY
        # a hold that is not made on every board is no hold: take back the own board's (held entry and ledger row) so a caller that stops leaves nothing that blocks delivery
        if [ -d "$SALA_INBOX_HOLD_DIR" ]; then _hold_lock; [ ${#fresh[@]} -eq 0 ] || _hold_edit del "${fresh[@]}"; _inbox_row_drop "$1"; _hold_unlock; fi
        INBOX_WHY=$why; echo "inbox: the hold of ${2:-$1} was not made on every board: $INBOX_WHY" >&2; return 1
    fi
    return 0
}
inbox_touch() {  # <uuid> <name> — a hold still wanted is written again with the time now, so inbox_release_stale (10 min by the ledger row) does not drop it from under a pane that waits longer (a long sweep, the --self re-check wait); in server mode it is the same hold call again, which refreshes the server's time
    local m; inbox_mode_r m
    if [ "$m" = server ]; then
        _hold_lock; _inbox_row_drop "$1"; printf '%s\t%s\t%s\n' "$(date +%s)" "$1" "$2" >> "$SALA_INBOX_LEDGER"; _hold_unlock
        _inbox_edit add "$1" "$2" || echo "inbox: the hold of ${2:-$1} was not refreshed: $INBOX_WHY" >&2
        return 0
    fi
    if [ -d "$SALA_INBOX_HOLD_DIR" ]; then
        _hold_lock
        _inbox_row_drop "$1"
        _hold_edit add "$1" "$2"; printf '%s\t%s\t%s\n' "$(date +%s)" "$1" "$2" >> "$SALA_INBOX_LEDGER"
        _hold_unlock
    fi
    _inbox_others add "$1" "$2" || echo "inbox: the hold of ${2:-$1} was not refreshed on every board: $INBOX_WHY" >&2
    return 0
}
inbox_release() {  # <uuid> <name> [wait] → always 0: a release the server did not take keeps its ledger row (inbox_release_stale asks again) and the server drops the hold itself after SALA_INBOX_HOLD_MINUTES
    local m; inbox_mode_r m
    # the wait is for every hold this call lifts: the server's, the own folder's, and the other boards' (files mode with no hold folder still lifts those; has-others reads the cached board list, and a
    # machine with one board has none, so it neither asks nor waits)
    if [ "${3:-}" = wait ] && { [ "$m" = server ] || [ -d "$SALA_INBOX_HOLD_DIR" ] || inbox_has_others; }; then   # the new process must own a socket before lines may flow again
        local i lp; for i in $(seq 1 30); do lp=$(live_pane_for_uuid "$1" 2>/dev/null) && [ -n "$(session_socket "${lp%% *}")" ] && break; sleep 1; done
    fi
    if [ "$m" = server ]; then
        if _inbox_edit del "$1" "$2"; then _hold_lock; _inbox_row_drop "$1"; _hold_unlock
            [ ${#INBOX_ELSEWHERE[@]} -eq 0 ] || echo "inbox: ${2:-$1} is still held by another tool (${INBOX_ELSEWHERE[*]}): sala's hold is lifted, the tool that wrote the other lifts it" >&2
        else echo "inbox: the hold of ${2:-$1} was not released: $INBOX_WHY (it ends on its own within ${SALA_INBOX_HOLD_MINUTES} min of its last refresh; the watch asks again)" >&2; fi
        return 0
    fi
    _hold_lock; _hold_edit del "$1" "$2"; _hold_unlock
    if _inbox_others del "$1" "$2"; then _hold_lock; _inbox_row_drop "$1"; _hold_unlock
    else echo "inbox: the hold of ${2:-$1} was not released on every board: $INBOX_WHY (the watch asks again)" >&2; fi
    return 0
}
inbox_release_stale() {  # holds a relaunch never released (it died): drop those older than 10 min, then the held keys no ledger row accounts for
    INBOX_ORPHANS_FREED=()
    if [ -s "$SALA_INBOX_LEDGER" ]; then
        local now t u n; now=$(date +%s)
        while IFS=$'\t' read -r t u n; do [ $((now - ${t:-0})) -ge 600 ] && inbox_release "$u" "$n"; done < <(cat "$SALA_INBOX_LEDGER")
    fi
    inbox_release_orphans
}
# HELD KEYS NO LEDGER ROW ACCOUNTS FOR. inbox_hold writes the keys and the ledger row under one lock, but the ledger lives under
# sala's log dir and the held files under stackshot's state dir, so a move to another host, a restore from backup or a half-failed
# release can leave a key in held-msg.txt / held-hub.txt with no row: inbox_release_stale frees by row only, so such a key held its
# session's inbox for good (one box: 16 keys, an empty ledger, about 97 queued lines undelivered for hours). Stackshot's reboot
# resume writes its own files, held-resume-msg.txt and held-resume-hub.txt (rewritten whole, for the sessions it did not verify),
# and never touches these two; sala never reads, writes or frees those, so a resume hold has no expiry on sala's side and is not
# an orphan here, whatever the ledger says. The held files carry no times, so sala keeps
# the first time it saw each such key ($SALA_INBOX_ORPHANS, `epoch TAB key`) and frees the key once it has been seen
# unaccounted for SALA_INBOX_ORPHAN_SECS (600, as a row's age). A row accounts for its uuid and its name, any age (a row's own
# path is inbox_release_stale's first half and is untouched). Under the hold lock, so a sweep that is holding right now has
# written its row before this reads: a key without one, seen under the lock, is an orphan. A key that left the files, or that a
# row now accounts for, is dropped from the first-seen file. INBOX_ORPHANS_FREED lists what was freed (watch logs it).
# IN SERVER MODE the held keys are what `client.py get inbox-holds` lists (one call a tick; no answer: nothing is freed and the first-seen file is left as it is). Only a hold the server's
# own call made (origin api) and that has NO time of its own (made until released: the server's setting, not sala's calls, which always carry one) is a candidate: a hold made through the
# server with a time is taken out by the server itself, and may be another box's relaunch that this box's ledger knows nothing about. A key in another tool's file (origin file) is not
# one the calls can lift (the release names it in held_elsewhere and leaves it), and a reboot's resume hold (origin resume) is never listed here, as the files are never read.
# The keys are freed with `post inbox-release` after the lock is let go; a release that is not answered puts them back in the first-seen file with their first time, so the next tick asks again.
: "${SALA_INBOX_ORPHAN_SECS:=600}"
INBOX_ORPHANS_FREED=()
inbox_release_orphans() {
    local of="${SALA_INBOX_ORPHANS:-$SALA_STATE_DIR/inbox-held-unaccounted.tsv}" hm="$SALA_INBOX_HOLD_DIR/held-msg.txt" hh="$SALA_INBOX_HOLD_DIR/held-hub.txt"
    local m srv=0 kk kv ko ke kb rc; local -a cand=() ocand=()
    INBOX_ORPHANS_FREED=()
    inbox_mode_r m
    if [ "$m" = server ]; then
        _inbox_call holds; rc=$?   # every board this machine keeps (lib/inboxhold.py holds)
        case $rc in
            0) srv=1; while IFS=$'\t' read -r kk kv ko ke kb; do [ "$ko" = api ] && [ "$ke" = - ] && [ -n "$kv" ] && cand+=("$kv"); done <<< "$INBOX_OUT" ;;
            3) [ -d "$SALA_INBOX_HOLD_DIR" ] || return 0 ;;   # an older server: the files, when this box has them
            *) return 0 ;;                                    # no answer: nothing is known, nothing is freed
        esac
        [ "$srv" = 0 ] || [ ${#cand[@]} -gt 0 ] || [ -e "$of" ] || return 0
    else
        # files mode: the own board's holds are the files; every OTHER board this machine keeps is asked through the client. A board that cannot be asked adds no candidate (nothing is freed there this
        # tick: no answer is never "nothing held"; a key held there only starts its wait over once the board answers again)
        if inbox_has_others; then
            _inbox_call holds-others; rc=$?
            [ "$rc" != 0 ] || while IFS=$'\t' read -r kk kv ko ke kb; do [ "$ko" = api ] && [ "$ke" = - ] && [ -n "$kv" ] && ocand+=("$kv"); done <<< "$INBOX_OUT"
        fi
        [ -d "$SALA_INBOX_HOLD_DIR" ] || [ ${#ocand[@]} -gt 0 ] || [ -e "$of" ] || return 0
    fi
    [ "$srv" = 1 ] || [ ${#ocand[@]} -gt 0 ] || [ -s "$hm" ] || [ -s "$hh" ] || [ -e "$of" ] || return 0   # nothing held, nothing remembered: the common tick costs two tests
    local now f k t u n out="" old="" tmp; local -a free=() ofree=(); now=$(date +%s)
    local -A acc=() first=() seen=() onb=() infile=()
    _hold_lock
    if [ -f "$SALA_INBOX_LEDGER" ]; then
        while IFS=$'\t' read -r t u n || [ -n "$u" ]; do [ -z "$u" ] || acc[$u]=1; [ -z "$n" ] || acc[$n]=1; done < "$SALA_INBOX_LEDGER"
    fi
    if [ -f "$of" ]; then
        while IFS=$'\t' read -r t k || [ -n "$k" ]; do [ -z "$k" ] || first[$k]=$t; done < "$of"
        old=$(<"$of")
    fi
    if [ "$srv" = 0 ]; then
        for f in "$hm" "$hh"; do
            [ -f "$f" ] || continue
            while IFS= read -r k || [ -n "$k" ]; do cand+=("$k"); infile[$k]=1; done < "$f"
        done
        for k in ${ocand[@]+"${ocand[@]}"}; do cand+=("$k"); onb[$k]=1; done
    fi
    for k in ${cand[@]+"${cand[@]}"}; do
        [ -n "$k" ] || continue
        [ -z "${acc[$k]:-}" ] || continue
        [ -z "${seen[$k]:-}" ] || continue
        t=${first[$k]:-$now}; case $t in ''|*[!0-9]*) t=$now;; esac; [ "$t" -le "$now" ] || t=$now
        seen[$k]=$t
        if [ $((now - t)) -ge "$SALA_INBOX_ORPHAN_SECS" ]; then free+=("$k"); else out+="$t"$'\t'"$k"$'\n'; fi
    done
    if [ ${#free[@]} -gt 0 ] && [ "$srv" = 0 ]; then
        _hold_edit del "${free[@]}"
        for k in "${free[@]}"; do
            [ -z "${onb[$k]:-}" ] || ofree+=("$k")
            [ -z "${infile[$k]:-}" ] || INBOX_ORPHANS_FREED+=("$k")
        done
    fi
    if [ -z "$out" ]; then rm -f "$of"
    elif [ "${out%$'\n'}" != "$old" ]; then
        mkdir -p "${of%/*}" 2>/dev/null; tmp="$of.${BASHPID:-$$}.$RANDOM"
        printf '%s' "$out" > "$tmp" && mv -f "$tmp" "$of" || rm -f "$tmp"
    fi
    _hold_unlock
    if [ "$srv" = 1 ] && [ ${#free[@]} -gt 0 ]; then
        if _inbox_call release "${free[@]}"; then INBOX_ORPHANS_FREED=("${free[@]}")
        else   # not answered: remembered again with the first time each was seen, so the next tick asks again
            _hold_lock; mkdir -p "${of%/*}" 2>/dev/null
            for k in "${free[@]}"; do printf '%s\t%s\n' "${seen[$k]}" "$k" >> "$of"; done
            _hold_unlock
        fi
    fi
    if [ ${#ofree[@]} -gt 0 ]; then   # files mode: what another board holds with no time of its own and no ledger row
        if _inbox_call release-others "${ofree[@]}"; then
            for k in "${ofree[@]}"; do [ -n "${infile[$k]:-}" ] || INBOX_ORPHANS_FREED+=("$k"); done
        else   # not answered: remembered again with the first time each was seen, so the next tick asks again
            _hold_lock; mkdir -p "${of%/*}" 2>/dev/null
            for k in "${ofree[@]}"; do printf '%s\t%s\n' "${seen[$k]}" "$k" >> "$of"; done
            _hold_unlock
        fi
    fi
    return 0
}

# THE RENAME RENAMES ITS ENTRY ON THE PROJECT'S PAGE (Tue Oct 27th 2026; lib/rename.sh): `rename OLD NEW` used to refuse a NEW its
# project's page does not list, so only the page's keeper could unblock it (each time a trip to the project's -main).
# Now the rename asks stackshot for the in-place rename of OLD's entry: `client.py post project-agent-rename <project> OLD NEW --sender
# sala-rename` (the New session form's gate: the label in stackshot's [project_agent] form_senders, honored from this box only, form_machines).
# The server keeps the entry's mandate, line, place in the map and front/background side, and writes the page through gbrain; sala keeps
# none of that and copies nothing. The project is the key the project record gives for OLD (rename_record_plan, below; since the record decides, the
# pages.py refusal text it was once read from is no longer asked). Outcomes of the call: exit 0 with JSON `result` "renamed" (done) or "already renamed" (OLD gone, NEW listed:
# done only for a rename sala itself started, a retry after a lost reply; the server keeps no record of OLD, so a mistyped OLD with an existing
# NEW answers the same; sala remembers what it started in $SALA_RENAME_MARK and refuses an "already renamed" it cannot match to one); exit 1
# with the reason on stderr (409 NEW already listed or another project's, 404 OLD not listed, 403 not the form, 400 prefix / ambiguous slug /
# not a hub, 422, 502, [0] stackshot not reached) is a refusal: nothing renamed. SALA_RENAME_SENDER overrides the label.
: "${SALA_RENAME_SENDER:=sala-rename}"
: "${SALA_RENAME_MARK:=$SALA_STATE_DIR/rename-listed.tsv}"   # epoch TAB OLD TAB NEW: the renames sala started on a page (kept 3 days)
# THE NAMES THIS MACHINE STARTS (two machines that each run sala): SALA_NEVER_START_FILE lists names another machine owns; SALA_ONLY_START_FILE, when set, lists the
# only names this machine starts. Each is a file of names separated by blanks, newlines (LF, CRLF or CR), commas or quotes, `#` to the end of a line a comment, a
# byte order mark skipped; a relative path is beside the config file. The never-start list is matched whatever the capitals, the only-these list exactly. Both unset:
# nothing is refused. A never-start file that cannot be read, or holds a word that cannot be a session name, is reported (stderr, and one watchdog notice) and refuses
# only the names read from it; an only-these file in either state refuses every name.
name_list_path_r() {  # <var> <setting> → the file it names: `~` is HOME, a relative path is beside the config file, never in the current directory
    local _p=${2/#\~/$HOME}
    case $_p in /*) ;; *) _p="$(dirname "$SALA_CONFIG")/$_p" ;; esac
    printf -v "$1" '%s' "$_p"
}
name_list_scan() {  # <file> <name> <1: whatever the capitals> → NL_HIT=1 when the file lists the name; NL_WHY = why the file is not wholly read (empty: it is)
    local out bad; NL_HIT=0 NL_WHY="cannot be read"
    case $1 in /*) ;; *) return 0 ;; esac
    [ -f "$1" ] && [ -r "$1" ] || return 0
    out=$(set -o pipefail; LC_ALL=C tr '\000' '\001' < "$1" 2>/dev/null | LC_ALL=C awk -v n="$2" -v fold="$3" '
        BEGIN { if (fold) n = tolower(n) }
        { sub(/\r$/, ""); m = split($0, part, "\r"); if (!m) line++
          for (j = 1; j <= m; j++) {
              line++; s = part[j]; sub(/^\357\273\277/, "", s); sub(/#.*/, "", s); gsub(/[,"\047]/, " ", s)
              k = split(s, word)
              for (i = 1; i <= k; i++) {
                  if (word[i] !~ /^[A-Za-z0-9_-]+$/) { if (!bad) bad = line }
                  else if ((fold ? tolower(word[i]) : word[i]) == n) hit = 1 } } }
        END { print hit + 0, bad + 0 }' 2>/dev/null) || return 0
    read -r NL_HIT bad <<< "$out"; NL_WHY=""
    [ "$bad" = 0 ] || NL_WHY="has a line that is not a list of names (line $bad)"
}
name_start_ok() {  # <session> → 0 this machine may start or take the name · 1 refused, NAME_WHY = which list and why
    local f; NAME_WHY=""; NAME_LISTED=0   # 1 = a list that was read leaves the name to another machine; 0 on a refusal = the list itself is broken
    [ "$1" != "${SALA_RC_SESSION:-}" ] || return 0   # the Remote Control server is each machine's own, not a session anyone owns
    if [ -n "${SALA_ONLY_START_FILE:-}" ]; then
        name_list_path_r f "$SALA_ONLY_START_FILE"; name_list_scan "$f" "$1" 0
        [ -z "$NL_WHY" ] || { NAME_WHY="this machine's only-these-names list (SALA_ONLY_START_FILE, $f) $NL_WHY, so no name is started until it can be read"; return 1; }
        [ "$NL_HIT" = 1 ] || { NAME_LISTED=1; NAME_WHY="'$1' is not on this machine's only-these-names list (SALA_ONLY_START_FILE, $f): this machine starts only the names listed there"; return 1; }
    fi
    [ -n "${SALA_NEVER_START_FILE:-}" ] || return 0
    name_list_path_r f "$SALA_NEVER_START_FILE"; name_list_scan "$f" "$1" 1
    [ "$NL_HIT" != 1 ] || { NAME_LISTED=1; NAME_WHY="'$1' is on this machine's never-start list (SALA_NEVER_START_FILE, $f): another machine owns the name"; return 1; }
    [ -n "$NL_WHY" ] && [ -z "${_NAME_NEVER_SAID:-}" ] || return 0
    _NAME_NEVER_SAID=1
    if [ "$NL_WHY" = "cannot be read" ]; then echo "⚠ the never-start list (SALA_NEVER_START_FILE, $f) cannot be read: no name on it is refused until it can" >&2
    else echo "⚠ the never-start list (SALA_NEVER_START_FILE, $f) $NL_WHY: only the names read from it are refused until that line is fixed" >&2; fi
    return 0
}
# name_left_out <session> → 0 the lists give the name to another machine, so a sweep, a recycle or the roster compare passes it over in silence: not a target,
# not counted, no notice. A list that cannot be read is not that: its refusal stays a failure. Naming the session (`revive --only`) still refuses out loud.
name_left_out() { ! name_start_ok "$1" && [ "$NAME_LISTED" = 1 ]; }
owner_gate_on() { case "${SALA_OWNER_GATE:-off}" in ''|off|0|no|false) return 1 ;; esac; return 0; }
owner_py() {  # <lib/owner.py's verb and arguments>
    local c b; c=$(stackshot_client 2>/dev/null) || c=""; b=$(boot_id 2>/dev/null) || b=""
    SALA_OWNER_CLIENT=$c SALA_OWNER_BOOT=$b SALA_OWNER_CACHE="$SALA_STATE_DIR/owners.cache.json" python3 -I "$SALA_ROOT/lib/owner.py" "$@"
}
owner_start_ok() {  # <session> → 0 this machine may start it (or the gate is off, and no move of it here is half done) · 3 another machine's, or moving · other: no record or no answer. OWNER_WHY = the reason
    name_start_ok "$1" || { OWNER_WHY=$NAME_WHY; return 1; }
    OWNER_WHY=$(move_in_unready "$1") && return 3
    OWNER_WHY=""; owner_gate_on || return 0
    local out rc
    out=$(owner_py check "$1" 2>&1); rc=$?
    [ "$rc" = 0 ] && return 0
    OWNER_WHY=${out##*$'\n'}; [ -n "$OWNER_WHY" ] || OWNER_WHY="owner record: the check failed (exit $rc)"
    return "$rc"
}
stackshot_client() {  # → the path of stackshot's client (SALA_STACKSHOT_CLIENT, else stackshot/fleet/client.py under SALA_STACKSHOT_DIR, or client.py there on an older checkout), or 1 with nothing
    local c="${SALA_STACKSHOT_CLIENT:-}"
    [ -n "$c" ] || stackshot_prog_r c "${SALA_STACKSHOT_DIR:-}" client
    [ -n "$c" ] && [ -f "$c" ] || return 1
    echo "$c"
}
# NO STACKSHOT KEY ON THIS MACHINE (lib/op.sh THE SHELL DOOR, lib/retire.sh, lib/spawn.sh): decided from what is on this machine alone, never from a call that failed or was slow.
# → 0 only when no credential for this machine's own board is there: no client.token in the default secrets folder or in a folder a settings file names under [paths]
# secrets (stackshot's client reads it there), no pane's agent key, no STACKSHOT_CLIENT_PASS* value, and no items command of the operator's. A server address alone
# (client.url, [client] url) is no credential. Every settings file the client could read is looked at, the ones the environment names added to the usual ones and
# never in their place, and both homes ($HOME and the account's own), so a changed environment hides no key. A settings file that cannot be read or parsed, one the
# environment names that is not there, and a path that cannot be told absent (a link to nothing anywhere on it, no permission) count as keyed.
stackshot_keyless() {
    local h c; h=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6); c=$(stackshot_client 2>/dev/null) || c=""
    python3 -I - "${SALA_STATE_DIR:-}" "${SALA_STACKSHOT_DIR:-}" "$c" "${SALA_RETIRE_ITEMS_CMD:-}" "$HOME" "$h" <<'PY'
import os, stat, sys, tomllib
state, checkout, client, items_cmd, *homes = sys.argv[1:]
homes = [h for h in homes if h]
def keyed():
    sys.exit(1)
def absent(path):
    at = "/"
    for part in filter(None, os.path.abspath(path).split("/")):
        at = os.path.join(at, part)
        try:
            link = stat.S_ISLNK(os.lstat(at).st_mode)
        except FileNotFoundError:
            return True
        except OSError:
            return False
        if link:
            try: os.stat(at)
            except OSError: return False
    return False
def expand(path):   # "~" is each home in turn: the client expands it with its own HOME
    if path == "~" or path.startswith("~/"):
        return [h + path[1:] for h in homes]
    return [os.path.expanduser(path)]
def table(path):
    try:
        if not stat.S_ISREG(os.stat(path).st_mode): keyed()
        with open(path, "rb") as f: return tomllib.load(f)
    except (OSError, ValueError):
        keyed()
def secrets_in(doc):
    paths = doc.get("paths", {})
    if not isinstance(paths, dict): keyed()
    if "secrets" not in paths: return []
    v = paths["secrets"]
    if not isinstance(v, str) or not v.strip() or v.startswith("host:"): keyed()
    folders = expand(v)
    if not all(map(os.path.isabs, folders)): keyed()   # a relative folder is read from whatever folder the client runs in
    return folders
def configured(path):   # the folders this settings file and the base it includes name
    doc = table(path)
    found = secrets_in(doc)
    if "include" in doc:
        inc = doc["include"]
        if not isinstance(inc, str) or not inc.strip(): keyed()
        for q in expand(inc.strip()):
            q = q if os.path.isabs(q) else os.path.join(os.path.dirname(os.path.abspath(path)), q)
            base = table(q)
            if "include" in base: keyed()
            found += secrets_in(base)
    return found
roots = [checkout] if checkout else []
if client:
    up = os.path.dirname(os.path.abspath(client))
    if client.endswith("/stackshot/fleet/client.py"): roots.append(os.path.dirname(os.path.dirname(up)))
    elif client.endswith("/client.py"): roots.append(up)
settings = [os.path.join(r, "stackshot.toml") for r in roots]
secrets, keys = [], []
if state: keys.append(os.path.join(state, "agent-keys"))
for h in homes:
    settings += [os.path.join(h, ".config/stackshot/stackshot.toml"), os.path.join(h, "stackshot/stackshot.toml")]
    secrets.append(os.path.join(h, ".config/stackshot"))
    keys.append(os.path.join(h, ".local/state/salamander/agent-keys"))
for name in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG"):
    if os.environ.get(name):
        for q in expand(os.environ[name]):
            secrets += configured(q)
for q in settings:
    if not absent(q):
        secrets += configured(q)
if items_cmd or any(v.strip() and k.startswith("STACKSHOT_CLIENT_PASS") for k, v in os.environ.items()): keyed()
if not all(absent(os.path.join(f, "client.token")) for f in secrets): keyed()
for folder in keys:
    if absent(folder): continue
    try:
        if any(n.endswith(".key") for n in os.listdir(folder)): keyed()
    except OSError:
        keyed()
PY
}
# THE NEW SESSION FORM'S CALLS GO WITH A PASS WHEN SALA HAS ONE (docs/stackshot-contracts.md, "sala's own key"): `post project-agent`, `post project-agent-rename` and
# `post project-agent-retire` are run as `python3 "$SALA_FORM_PY" run <client.py> post …` instead of `python3 <client.py> post …`. The wrapper (lib/stackshot_form.py) gets a pass
# from the key sala made (`sala stackshot-key enroll`; lib/stackshot_key.py) and execs the client with it in STACKSHOT_CLIENT_PASS for that child only; with no key, a key still waiting,
# no server or any refusal it execs the client plainly (the machine token, as before) and logs one line per five minutes in $SALA_LOG_DIR/salamander-stackshot-key.log. Its exit
# code, output and input are the client's own. A setting that names the command itself (SALA_BGAGENTS_POST_CMD) is used as written. Reads, notices and every other call keep the machine token.
: "${SALA_FORM_PY:=$(if [ -n "${SALA_ROOT:-}" ]; then echo "$SALA_ROOT/lib"; else cd "$(dirname "${BASH_SOURCE[0]}")" && pwd; fi)/stackshot_form.py}"
export SALA_LOG_DIR   # the wrapper's log line goes where sala's other logs do, also when the config file (not the environment) set the folder
rename_mark_has() {  # <OLD> <NEW> → rc 0 when sala started that rename on a page in the last 3 days
    [ -r "$SALA_RENAME_MARK" ] && awk -F'\t' -v o="$1" -v n="$2" -v min="$(( $(date +%s) - 259200 ))" '$1+0 >= min && $2 == o && $3 == n { f = 1 } END { exit !f }' "$SALA_RENAME_MARK"
}
rename_mark_add() {  # <OLD> <NEW> → remember that sala started this rename (older lines dropped)
    local t="$SALA_RENAME_MARK.$$"; mkdir -p "$(dirname "$SALA_RENAME_MARK")" 2>/dev/null
    { [ -r "$SALA_RENAME_MARK" ] && awk -F'\t' -v min="$(( $(date +%s) - 259200 ))" '$1+0 >= min' "$SALA_RENAME_MARK"; printf '%s\t%s\t%s\n' "$(date +%s)" "$1" "$2"; } > "$t" 2>/dev/null \
        && mv -f "$t" "$SALA_RENAME_MARK" 2>/dev/null || rm -f "$t"; true
}
# rename_list_run <OLD> <NEW> → rc 0: RL_RESULT ("renamed" | "already renamed") and RL_DETAIL (side, role and line the server answered) · rc 1: RL_WHY, nothing renamed
rename_list_run() {
    local old=$1 new=$2 c rc parsed; RL_RESULT="" RL_DETAIL="" RL_WHY=""
    c=$(stackshot_client) || { RL_WHY="no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR/stackshot/fleet/client.py)"; return 1; }
    RL_OUT=$(timeout 330 python3 "$SALA_FORM_PY" run "$c" post project-agent-rename "$RL_HUB" "$old" "$new" --sender "$SALA_RENAME_SENDER" 2>&1 </dev/null); rc=$?
    if [ "$rc" = 124 ]; then   # the outcome is unknown: remembered, so that running the rename again recognizes it
        rename_mark_add "$old" "$new"
        RL_WHY="stackshot did not answer within 330 s: the page may or may not be renamed; run the rename again (a retry of this one is recognized)"; return 1
    fi
    if [ "$rc" != 0 ]; then
        case "$RL_OUT" in *"[0]"*) rename_mark_add "$old" "$new" ;; esac   # not reached: the server may still have seen it
        RL_WHY="stackshot refused or did not answer (exit $rc): $(_lastline "$RL_OUT")"; return 1
    fi
    parsed=$(printf '%s\n' "$RL_OUT" | python3 -I -c '
import json, sys
try:
    d = json.loads([l for l in sys.stdin.read().splitlines() if l.strip()][-1])
    r = d["result"]
    if r not in ("renamed", "already renamed"): raise ValueError("result " + repr(r))
    print(r + "\t" + ("front" if d.get("front") else "background") + " agent, role " + str(d.get("role") or "?") + ", line: " + " ".join(str(d.get("mandate") or "").split())[:200])
except Exception as e:
    print("unreadable answer (%s)" % e); sys.exit(1)
' 2>&1) || { RL_WHY="stackshot answered exit 0 with $parsed"; return 1; }
    RL_RESULT=${parsed%%$'\t'*}; RL_DETAIL=${parsed#*$'\t'}
    if [ "$RL_RESULT" = renamed ]; then rename_mark_add "$old" "$new"; return 0; fi
    rename_mark_has "$old" "$new" && return 0
    RL_WHY="stackshot says '$old' is already gone from the page and '$new' is listed ($RL_DETAIL), but this machine did not start that rename: nothing was renamed here; if it is yours, the page's keeper confirms it"; return 1
}
# RETIRE DROPS THE AGENT ENTRY (Wed Oct 28th 2026; lib/retire.sh; since the spawn gate it asks BEFORE the pane is closed, retire_ask_first below): a retired session must not stay an agent on its
# project, so once a retire has succeeded sala tells stackshot: `client.py post project-agent-retire <project> <name> --sender sala-retire`
# (SALA_RETIRE_SENDER overrides the label). Since Sat Oct 31st 2026 stackshot does the whole job itself: it removes the agent's line (and the lines
# below it) from the project page's `agents:` map, adds a timeline line, and drops a pending entry of the name. Answers: 200 with `result` "line removed"
# (the page's line is gone), "dropped" (the agent was only pending; no page written) or "not listed" (on no page, not pending: a repeat after a lost
# reply is this); refused, exit 1 with "[status] reason" on stderr: 502 gbrain did not give the page, refused the write twice, a read back does not show
# the removal, or the line is gone but the timeline line was not written (the reason says which: ask again if the line is still on the page; if only the timeline line is missing, add it by hand, since a repeat answers "not listed") · 422 the agents block cannot
# be edited in place (remove the line by hand) · 409 a rename or retire of the page is in progress · 404 unknown project · 400/403 a bad call. (client.py
# exits 0 on 200, 1 on the rest.) Nothing is an error for the retire, and neither is a failure or a timeout (90 s, stdin closed): the outcome is one
# line in $SALA_LOG_DIR/salamander-retire.log and one "ℹ" line in the retire's output, and the retire's exit and result are what they were; a 502 is
# said as its own line (ask again if the agent is still on the page; add the timeline line by hand if the reason says only that is missing), a 422 or 409 as "stackshot refused (status): reason", and a timeout adds that an immediate retry may get a 409 while stackshot finishes. The 90 s: stackshot reads the page, writes it back, reads it back and adds the
# timeline line, four gbrain calls in turn (more when a refused write is tried again); the old 45 s was sized for one read. The project is the registry row's
# `project` (read BEFORE the retire marks the row retired), else a side session's record project or its origin's, else the one stackshot's roles list
# gives the name (THE PROJECT FALLBACK, below); none known, or not a hub page key = no call, one log line. A dry run never calls.
: "${SALA_RETIRE_SENDER:=sala-retire}"
_row_project() {  # <session|id> → the `project` of its live registry row (stdout; empty when none)
    sessions_py resolve "$1" --live --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("project") or "")
except Exception: pass' 2>/dev/null
}
_row_no_role() {  # <session|id> → 1 when its live registry row is a session with no agent role (spawn --role none), else 0 (stdout)
    sessions_py resolve "$1" --live --json 2>/dev/null | python3 -c 'import json,sys
try: print("1" if json.load(sys.stdin).get("no_role") else "0")
except Exception: print("0")' 2>/dev/null
}
# THE PROJECT FALLBACK (rows `migrate` imported carry `project: None`, and half the retires logged "no project known"): with no project on the row or a
# side record, the project is the one stackshot's roles list gives the agent's name: `client.py get roles` ({"sessions": {name: {project, role}}}, under
# `timeout`, stdin closed: record_file_r, below), else, ONLY when stackshot did not answer, the file stackshot's puller writes from the same list (SALA_ROLES_FILE, default ~/.local/state/stackshot/roles.json), its age in the source line.
# A missing file, bad JSON, a client failure or a name the list lacks is "no project", never an error. The source is logged (retire_drop_agent).
: "${SALA_ROLES_FILE:=$HOME/.local/state/stackshot/roles.json}"
_roles_project() {  # <name> (roles JSON on stdin) → the project the roles list gives <name> (stdout; empty when none or unreadable)
    python3 -c 'import json,sys
try:
    p = json.load(sys.stdin)["sessions"][sys.argv[1]]["project"]
    print(p if isinstance(p, str) else "")
except Exception: pass' "$1" 2>/dev/null
}
RETIRE_PROJ="" RETIRE_PROJ_SRC="" RETIRE_PROJ_WHY="" RETIRE_PROJ_BLIND=""   # RETIRE_PROJ_BLIND: set (with the record's reason) when no project was found AND stackshot's project record could not answer, so "no project" is a guess
retire_project_of() {  # <session> [<conversation id>] → sets RETIRE_PROJ (the project page key its registry row, else side record, else the roles list gives; empty when none) and RETIRE_PROJ_SRC (where from); no stdout
    local n=$1 u=${2:-} p="" src="" origin rf
    RETIRE_PROJ_WHY="" RETIRE_PROJ_BLIND=""
    p=$(_row_project "$n")
    [ -n "$p" ] || [ -z "$u" ] || p=$(_row_project "$u")
    [ -z "$p" ] || src="its registry row"
    if [ -z "$p" ] && side_is "$n"; then
        p=$(side_val "$n" project); origin=$(side_val "$n" origin)
        [ -n "$p" ] || { [ -z "$origin" ] || p=$(side_origin_project "$origin"); }
        [ -z "$p" ] || src="its side record"
    fi
    if [ -z "$p" ] && record_file_r rf roles; then   # stackshot's own list first (client.py get roles); the file copy only when stackshot did not answer, with its age said
        p=$(_roles_project "$n" < "$rf")
        if [ -n "$p" ]; then
            if [ "$REC_SRC" = live ]; then src="stackshot's roles list (client.py get roles)"; else src="stackshot's roles list (the file copy: $REC_NOTE)"; fi
        fi
    fi
    if [ -z "$p" ]; then
        # a plain spawn registered by name (THE SPAWN GATE): its registry row has no project until `sessions tag --auto` ran, and the roles list may not have it yet.
        # The project record's agents maps do: the one project that lists the name is its project. Two projects listing it are not guessed between.
        local rec rrc; rec=$(project_record_agent "" "$n" "" unique); rrc=$?
        case "$rrc" in
            0) p=$(sed -n 1p <<< "$rec"); p=${p#listed on }; src="stackshot's project record (the name is on its agents map)" ;;
            4) RETIRE_PROJ_WHY=$(sed -n 1p <<< "$rec") ;;
            1) RETIRE_PROJ_WHY="stackshot's project record cannot say which project lists it ($(_lastline "$rec"))"; stackshot_present && RETIRE_PROJ_BLIND=$RETIRE_PROJ_WHY ;;   # a box with no stackshot at all (no record, no client) has nothing to be blind to   # no answer is not "no project": the caller says so
        esac
    fi
    RETIRE_PROJ=$p; RETIRE_PROJ_SRC=$src
}
retire_log() { local _t; _iso_now_r _t; echo "[$_t] $*" >> "$SALA_LOG_DIR/salamander-retire.log" 2>/dev/null; true; }
_retire_call() {  # <session> <project> [<where the project came from>] → the one `post project-agent-retire` call and its log line. rc 0 the call was made (RD_RC its exit, RD_FULL its output, RD_OUT the last line, RD_SHOWN that line cut in the middle, RD_STATUS and RD_WHY the "[status] reason" of a refusal, RD_C the client) · rc 2 no call was made (RD_WHY says why: no project, not a hub page key, no client.py)
    local n=$1 proj=$2 src=${3:-}
    RD_RC="" RD_FULL="" RD_OUT="" RD_SHOWN="" RD_STATUS="" RD_WHY="" RD_C="" RD_PROJ=$proj
    if [ -z "$proj" ]; then RD_WHY="no project known for it"; retire_log "$n: no project known for it, so stackshot was not asked to drop an agent entry"; return 2; fi
    [ -z "$src" ] || retire_log "$n: its project $proj came from $src"
    if ! page_key_ok "$proj"; then RD_WHY="its project '$proj' is not a hub page key"; retire_log "$n: its project '$proj' is not a hub page key, so stackshot was not asked to drop an agent entry"; return 2; fi
    if ! RD_C=$(stackshot_client); then RD_WHY="no stackshot client.py on this box"; retire_log "$n: no stackshot client.py on this box, so $proj was not asked to drop its agent entry"; return 2; fi
    # 90 s, not the 45 s of the old read-only call: stackshot may read the page, write it back, read it back and add a timeline line (RETIRE DROPS THE AGENT ENTRY, above)
    RD_FULL=$(timeout "${SALA_RETIRE_ASK_TIMEOUT:-90}" python3 "$SALA_FORM_PY" run "$RD_C" post project-agent-retire "$proj" "$n" --sender "$SALA_RETIRE_SENDER" 2>&1 </dev/null); RD_RC=$?
    if [ "$RD_RC" = 124 ]; then RD_FULL="stackshot did not answer within ${SALA_RETIRE_ASK_TIMEOUT:-90} s (the record may or may not be changed; an immediate retry may get a 409 \"in progress\" while stackshot finishes: ask again a little later)"; fi
    RD_OUT=$(_lastline "$RD_FULL")
    # a long answer is cut in the MIDDLE, never at the end: a 502's reason ends with what is left to do (whether the timeline line was written)
    RD_SHOWN=$RD_OUT; [ "${#RD_SHOWN}" -le 600 ] || RD_SHOWN="${RD_OUT:0:100}…${RD_OUT: -500}"
    if [[ $RD_OUT =~ \[([0-9]{3})\]\ (.*)$ ]]; then RD_STATUS=${BASH_REMATCH[1]}; RD_WHY=${BASH_REMATCH[2]}; [ "${#RD_WHY}" -le 600 ] || RD_WHY="${RD_WHY:0:100}…${RD_WHY: -500}"; fi
    retire_log "$n: project-agent-retire $proj (label $SALA_RETIRE_SENDER) → exit $RD_RC${RD_SHOWN:+: $RD_SHOWN}"
    return 0
}
# THE RECORD'S PROJECT WINS OVER A STALE ROW: a registry row's `project` is written when the session is spawned or tagged and is not moved when the agent's entry later
# moves to another project (a rename and a move on stackshot's side leave the row on the old one), so stackshot's "not listed" for the row's project is not yet "the session is
# on no record". _retire_call_follow asks again when the answer is "not listed" or a 404 (a key stackshot does not have): once for each other project whose agents map names the
# session in stackshot's project record (project_record_agent, no page key), else, only when that record cannot answer, once for the project of stackshot's roles list. It stops at the
# first answer that is not "not listed" or a 404; that call's answer is the answer (RD_*, RD_PROJ the project it was for, RD_FOLLOWED the extra projects asked). A session no
# record names stays "not listed", and a 404 with no other project to ask stays a 404 (the callers refuse on it).
RD_FOLLOWED=""
_retire_other_projects() {  # <session> <project already asked> → stdout the other project keys that list <session>, one per line (empty when none, or when the record cannot say)
    local n=$1 asked=$2 rec rrc p k rf
    rec=$(project_record_agent "" "$n" "" unique); rrc=$?
    case "$rrc" in
        0|4) p=$(sed -n 1p <<< "$rec"); p=${p#listed on }; p=${p// and /, }
             while IFS= read -r k; do [ -z "$k" ] || [ "$k" = "$asked" ] || echo "$k"; done < <(tr ',' '\n' <<< "$p" | sed 's/^ *//; s/ *$//') ;;
        1) if record_file_r rf roles; then p=$(_roles_project "$n" < "$rf"); [ -z "$p" ] || [ "$p" = "$asked" ] || echo "$p"; fi ;;
    esac
}
_retire_stale() {  # → 0 when the last call's answer is "not listed" or a 404: no record of the project that was asked has the session
    if [ "$RD_RC" = 0 ]; then case $RD_FULL in *'"result": "not listed"'*) return 0 ;; esac
    elif [ "$RD_RC" != 124 ] && [ "$RD_STATUS" = 404 ]; then return 0; fi
    return 1
}
_retire_call_follow() {  # same arguments and returns as _retire_call
    local n=$1 key0=$2 k hub_re='is not a hub page: the agents map is kept on ([a-z0-9/-]+);'
    RD_FOLLOWED=""
    _retire_call "$@" || return $?
    # a session filed on a sub-page: stackshot refuses that key and names the hub page the agent is listed on. A key sala would not ask about leaves the refusal standing
    if [ "$RD_RC" != 0 ] && [ "$RD_STATUS" = 400 ] && [[ $RD_FULL =~ $hub_re ]] && page_key_ok "${BASH_REMATCH[1]}"; then
        key0=${BASH_REMATCH[1]}
        _retire_call "$n" "$key0" "stackshot's answer (its project $2 is not a hub page)" || return $?
    fi
    _retire_stale || return 0
    while IFS= read -r k; do
        page_key_ok "$k" || continue
        retire_log "$n: $RD_PROJ does not have it ($(if [ "$RD_RC" = 0 ]; then echo 'not listed'; else echo '404'; fi)), but stackshot's records name it on $k: asking $k too"
        RD_FOLLOWED="${RD_FOLLOWED:+$RD_FOLLOWED }$k"
        _retire_call "$n" "$k" "stackshot's records (its registry row's project $key0 does not list it)" || return $?
        _retire_stale || return 0
    done < <(_retire_other_projects "$n" "$key0")
    return 0
}
retire_drop_agent() {  # <session> <project> [<where the project came from>] → asks stackshot to take the agent off its project AFTER the fact (forget-row: its pane is already gone, so there is none to protect); ALWAYS 0: the outcome is a log line and an "ℹ" line, never an error. A retire of a live pane asks FIRST instead (retire_ask_first, below)
    local n=$1 proj=$2 said
    _retire_call_follow "$@" || return 0
    proj=$RD_PROJ   # the project the answer is for: the record's, when the row's did not list the session
    local rc=$RD_RC full=$RD_FULL status=$RD_STATUS why=$RD_WHY shown=$RD_SHOWN c=$RD_C
    if [ "$rc" = 0 ]; then
        case $full in   # the client prints stackshot's JSON on one line: {"result": "line removed" | "dropped" | "not listed", ...}
            *'"result": "line removed"'*) said="stackshot removed '$n' from $proj's agents (it is off the project record)" ;;
            *'"result": "dropped"'*)      said="stackshot dropped '$n' from $proj (it was only pending: nothing else to remove)" ;;
            *'"result": "not listed"'*)   said="'$n' is not on $proj's agents and not pending in stackshot: nothing to remove" ;;
            *)                            said="stackshot told to drop '$n' from $proj's agents${shown:+: $shown}" ;;
        esac
        [ -z "$RD_FOLLOWED" ] || said="$said (its registry row named another project, which does not list it: $proj is the one the project record names)"
        echo "ℹ $said"
    elif [ "$rc" != 124 ] && [ "$status" = 502 ]; then   # gbrain did not give or take the page: the line may or may not be off it (the reason says which); the retire is done
        echo "ℹ stackshot could not finish taking '$n' off $proj's agents (502: $why): the retire itself is done; if the line is still on the page, ask again: python3 $SALA_FORM_PY run $c post project-agent-retire $proj $n --sender $SALA_RETIRE_SENDER; if the reason says the timeline line was not written, the line is gone (asking again then answers \"not listed\"): add the timeline line by hand"
    elif [ "$rc" != 124 ] && { [ "$status" = 422 ] || [ "$status" = 409 ]; }; then   # stackshot was told and refused (422 the agents block cannot be edited in place, 409 a rename or retire of the page is in progress)
        echo "ℹ stackshot refused ($status): $why; the retire itself is done"
    else echo "ℹ stackshot was not told to drop '$n' from $proj's agents (exit $rc${shown:+: $shown}; see $SALA_LOG_DIR/salamander-retire.log): the retire itself is done"; fi
    return 0
}
# THE RETIRE ASKS STACKSHOT FIRST (lib/retire.sh): a session that is on a project's record is taken off it BEFORE its pane is closed, so a refusal leaves the pane alone
# and a retire that went through is never left half done on the record. retire_ask_first <session> <project> [<where from>] → rc 0 go on with the retire: stackshot took the
# agent off ("line removed", "dropped"), said it was not listed (a repeat after a lost reply, or a session that never was), the project is unknown to it (404), or there is
# nothing to ask (no project known, not a hub page key, no client.py: a box without stackshot, as before); RETIRE_ASKED says which, in words (printed by the caller as an "ℹ" line)
# · rc 1 stackshot refused or could not be asked (a 409 rename or retire running on the page, 403, 400, 422, 502, a timeout, not reached): RETIRE_ASKED_WHY is the reason; the caller
# refuses the retire and leaves the pane as it is. Idempotent on stackshot's side, so asking again is the way out of any refusal.
RETIRE_ASKED="" RETIRE_ASKED_WHY=""
retire_ask_first() {
    local n=$1 proj=$2
    RETIRE_ASKED="" RETIRE_ASKED_WHY=""
    if ! _retire_call_follow "$@"; then RETIRE_ASKED="stackshot was not asked about '$n' ($RD_WHY): it is on no project's record from here"; return 0; fi
    proj=$RD_PROJ   # the project the answer is for: the record's, when the row's did not list the session
    if [ "$RD_RC" = 0 ]; then
        case $RD_FULL in
            *'"result": "line removed"'*) RETIRE_ASKED="stackshot removed '$n' from $proj's agents (it is off the project record)" ;;
            *'"result": "dropped"'*)      RETIRE_ASKED="stackshot dropped '$n' from $proj (it was only pending: nothing else to remove)" ;;
            *'"result": "not listed"'*)   RETIRE_ASKED="'$n' is not on $proj's agents and not pending in stackshot: nothing to remove" ;;
            *)                            RETIRE_ASKED_WHY="stackshot answered exit 0 with an answer sala cannot read (${RD_SHOWN:-nothing}): the record may or may not be changed"; return 1 ;;
        esac
        [ -z "$RD_FOLLOWED" ] || RETIRE_ASKED="$RETIRE_ASKED (its registry row named another project, which does not list it: $proj is the one the project record names)"
        return 0
    fi
    if [ "$RD_RC" != 124 ] && [ "$RD_STATUS" = 404 ]; then   # a project key stackshot does not have is no "not listed": the row names a project that is not there, and the record names no other for the session
        RETIRE_ASKED_WHY="stackshot has no project $proj (404: $RD_WHY), and no project record names '$n' on another: the row's project is wrong; set the right one with: sala sessions tag $n --project <page key> (or --project-key), then retire again"; return 1
    fi
    if [ "$RD_RC" = 124 ]; then RETIRE_ASKED_WHY=$RD_FULL
    elif [ -n "$RD_STATUS" ]; then RETIRE_ASKED_WHY="stackshot refused to take '$n' off $proj ($RD_STATUS): $RD_WHY"
    else RETIRE_ASKED_WHY="stackshot could not be asked to take '$n' off $proj (exit $RD_RC${RD_SHOWN:+: $RD_SHOWN})"; fi
    return 1
}
# RETIRE ASKS FOR OPEN ITEMS FIRST (lib/retire.sh): a Claude session that moves an open board item is not ended from under it. Before a retire acts,
# sala asks stackshot's client what the session moves: `client.py get items <session>` answers {"items": [{"shown": "board#N", "roles": ["mover"|"then"|"needs"], "held": bool, …}]},
# the open items the asking session has a part in. Those whose `roles` hold "mover" and that are not held (a held item waits for a wake or for another item and is nobody's
# move now) are the session's. The key is the tmux session's name, and the conversation id when the pane's claude is known (the server takes either, and a session answering to one of them
# is the same session). The command is SALA_RETIRE_ITEMS_CMD (a string word-split as side.sh's knobs are, the key appended; the tests stub it), else
# `python3 <stackshot_client> get items`, and for another board `uv run --project <checkout> --extra server python <stackshot_client> get items` (another board's items are read from
# the registry database, a driver only the checkout's own environment has; SALA_STACKSHOT_UV names the uv). Result: 0 with RETIRE_ITEMS empty (none); 1 with RETIRE_ITEMS the ids, one line ("board#N, board#M"); 2 with RETIRE_ITEMS_WHY
# the reason stackshot could not be asked or its answer not read (no client.py, a failing client, a timeout, an answer that is not the items JSON): the retire is refused
# on that too, since it cannot tell, and --leave-items overrides both.
: "${SALA_RETIRE_ITEMS_CMD=}"
: "${SALA_RETIRE_ITEMS_TIMEOUT:=30}"
RETIRE_ITEMS="" RETIRE_ITEMS_WHY=""
retire_open_items() {  # <session> [<conversation id>] → 0 none · 1 some (RETIRE_ITEMS) · 2 cannot tell (RETIRE_ITEMS_WHY)
    local cmd="$SALA_RETIRE_ITEMS_CMD" ocmd="" run c key out rc ids="" parsed bd own=0
    RETIRE_ITEMS=""; RETIRE_ITEMS_WHY=""
    if [ -z "$cmd" ]; then
        own=1
        c=$(stackshot_client) || { RETIRE_ITEMS_WHY="no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR/stackshot/fleet/client.py), so sala cannot ask what '$1' moves"; return 2; }
        cmd="python3 $c get items"
        # another board's items are read from its registry database, whose driver (psycopg) only the stackshot checkout's own environment holds: the client answers
        # "registry database: not readable (the database driver is not installed …)" under the plain python3. That call goes the documented way instead (`uv run --project <checkout> --extra server python <client>`).
        local pdir=${c%/stackshot/fleet/client.py}; [ "$pdir" != "$c" ] || pdir=$(dirname "$c")
        ocmd="${SALA_STACKSHOT_UV:-uv} run --quiet --frozen --project $pdir --extra server python $c get items"
    fi
    # the own board, then every other board this machine keeps (`--board NAME` appended): an item on any of them is the session's. A board list that cannot be read is "cannot tell".
    # Only beside the client's own call, never beside a command SALA_RETIRE_ITEMS_CMD names (it is asked once, with no board list and no --board).
    local -a bds=("")
    if [ "$own" = 1 ]; then
        _inbox_call boards; rc=$?
        case $rc in
            0) while IFS= read -r bd; do [ -z "$bd" ] || bds+=("$bd"); done <<< "$INBOX_OUT" ;;
            *) RETIRE_ITEMS_WHY="sala cannot tell which boards this machine keeps, so cannot ask what '$1' moves on all of them: $(_lastline "$INBOX_OUT" | cut -c1-300)"; return 2 ;;
        esac
    fi
    for key in "$1" ${2:+"$2"}; do
      for bd in "${bds[@]}"; do
        run=$cmd; [ -z "$bd" ] || run=${ocmd:-$cmd}
        out=$(timeout --kill-after=5 "$SALA_RETIRE_ITEMS_TIMEOUT" sh -c "$run \"\$@\"" retire-items "$key" ${bd:+--board "$bd"} </dev/null 2>&1); rc=$?
        if [ "$rc" != 0 ]; then
            if [ "$rc" = 124 ] || [ "$rc" = 137 ]; then RETIRE_ITEMS_WHY="stackshot did not answer within ${SALA_RETIRE_ITEMS_TIMEOUT} s when asked what '$key' moves${bd:+ on board $bd}"
            else RETIRE_ITEMS_WHY="stackshot's client failed (exit $rc) when asked what '$key' moves${bd:+ on board $bd}: $(_lastline "$out" | cut -c1-300)"; fi
            return 2
        fi
        parsed=$(python3 -c 'import json, sys
try:
    items = json.load(sys.stdin)["items"]
    assert isinstance(items, list)
except Exception:
    sys.exit(3)
print(",".join(str(i.get("shown") or i.get("gid")) for i in items if isinstance(i, dict) and "mover" in (i.get("roles") or []) and not i.get("held")))' <<< "$out" 2>/dev/null); rc=$?
        [ "$rc" = 0 ] || { RETIRE_ITEMS_WHY="stackshot's answer about '$key'${bd:+ on board $bd} is not the open-items list: $(printf '%s' "$out" | tr '\n' ' ' | cut -c1-200)"; return 2; }
        [ -z "$parsed" ] || ids="${ids:+$ids,}$parsed"
      done
    done
    [ -n "$ids" ] || return 0
    RETIRE_ITEMS=$(tr ',' '\n' <<< "$ids" | awk '!s[$0]++' | paste -sd, - | sed 's/,/, /g'); return 1
}
# A SIDE SESSION RENAMED TO AN AGENT NAME (Wed Oct 28th 2026; lib/rename.sh): a side session (THE SIDE SESSIONS, below) is on no
# page's agents map, so a rename to a real agent name its project does not list reached the refusal above, and a session must not go down a route
# that ends in a rename refusal. With a side record for OLD, the rename lists NEW as a new agent itself: `client.py post project-agent <hub> NEW --role R
# --front --mandate "<line>" --sender sala-web` (the New session form's label, honored from this box: form_senders/form_machines), which records a PENDING
# agent in stackshot's project record (stackshot writes the record directly and answers page_owed: false: nothing is owed on the page), then
# the rename goes on and the side record ends (rename_side_end): the session is an ordinary agent from then on. The project is the record's `project`,
# else the one its origin agent has; neither = a refusal, said in the plan. The call is idempotent (the same role and line again answers "already
# recorded … as it stands"), which a busy pane's retry worker relies on. SALA_RENAME_LIST_SENDER overrides the label.
# WITH SALA_CHAT_SESSION SET (that session is the installation's one front agent) NO agent is listed: the rename takes no stackshot call, the side
# record ends the same way, and the row gets the project (rename_side_hub) and no_role=1, a session the owner works with that is on no agents map.
: "${SALA_RENAME_LIST_SENDER:=sala-web}"
side_origin_project() {  # <agent> → the page key the agent's registry row carries (stdout; empty when none)
    sessions_py resolve "$1" --live --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("project") or "")
except Exception: pass' 2>/dev/null
}
# rename_side_plan <OLD> <NEW> → rc 0: RL_HUB (the project's hub page), RL_ROLE (NEW's part after the project's name: the server wants that suffix, letters, digits, . _ -, at most 32),
# RL_LINE (the mandate line, one line cut at 200 characters: the first line of the owner's own instructions for the session when its mandate file has them,
# else where the session came from) · rc 1: RL_WHY says why sala cannot list it
chat_session_set() { [[ ${SALA_CHAT_SESSION:-} =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; }   # → 0 when SALA_CHAT_SESSION names a session (an invalid name counts as empty, as the web UI reads it)
one_front_refuse() {  # <session name or empty> [<page key>] → rc 1 and the reason on stderr when SALA_CHAT_SESSION is set and the name is neither that session nor the front agent the roster gives the project's board (no page key: the default board's): a board has one front agent, a project's lead is --role back. A roster that cannot say leaves the setting alone to decide
    chat_session_set || return 0
    [ "${1:-}" = "$SALA_CHAT_SESSION" ] && return 0
    [ -n "${1:-}" ] && [ "$(roster_run python3 -I "$SALA_ROSTER_PY" board-front ${2:+"$2"} 2>/dev/null)" = "$1" ] && return 0
    echo "refused: SALA_CHAT_SESSION=$SALA_CHAT_SESSION is set, so only $SALA_CHAT_SESSION or the board's front agent may take --role front; a project's lead is --role back" >&2
    return 1
}
rename_side_hub() {  # <OLD> <NEW> → rc 0: RL_HUB (the side record's project, else its origin agent's) · rc 1: RL_WHY says why not. Reads no stackshot record.
    local old=$1 new=$2 origin; RL_HUB=$(side_val "$old" project); RL_WHY=""
    origin=$(side_val "$old" origin)
    [ -n "$RL_HUB" ] || { [ -z "$origin" ] || RL_HUB=$(side_origin_project "$origin"); }
    if [ -z "$RL_HUB" ]; then
        RL_WHY="'$old' is a side session with no project on its record${origin:+ (nor has its origin '$origin' one)}, so sala cannot tell which project would list '$new': ask that project's lead to list '$new' first, or tag the project (sala sessions tag)"; return 1
    fi
    page_key_ok "$RL_HUB" || { RL_WHY="'$old' is a side session whose project '$RL_HUB' is not a hub page key (<dir>/<slug>, the dir one of ${SALA_PAGE_DIRS// /, }), so sala cannot list '$new' there"; return 1; }
}
rename_side_plan() {
    local old=$1 new=$2 origin item mf namer pstem rec
    RL_ROLE="" RL_LINE=""
    origin=$(side_val "$old" origin); item=$(side_val "$old" item); mf=$(side_val "$old" mandate)
    rename_side_hub "$old" "$new" || return 1
    rec=$(project_record_agent "$RL_HUB" "side-probe-nobody" 2>/dev/null)
    namer=$(sed -n 4p <<< "$rec"); pstem=$(sed -n 5p <<< "$rec")
    RL_ROLE=$(agent_role_word "$new" "$namer" "$pstem")
    [[ $RL_ROLE =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$ ]] || { RL_WHY="no role for '$new' on $RL_HUB (its part after the project's name is not letters, digits, . _ - of at most 32 characters)"; return 1; }
    if [ -n "$mf" ] && [ -r "$mf" ]; then RL_LINE=$(awk '/^## (.*[ ])?[Ii]nstructions for this conversation/ {f=1; next} f && NF {print; exit}' "$mf" 2>/dev/null); fi
    [ -n "$RL_LINE" ] || RL_LINE="was the side session $old${origin:+, a fork of $origin}${item:+, about $item}"
    RL_LINE=$(printf '%s' "$RL_LINE" | tr -d '\000-\010\013-\037\177' | tr -s ' \t' ' ' | sed 's/^ //; s/ $//'); RL_LINE=${RL_LINE:0:200}
    return 0
}
rename_side_run() {  # <NEW> → lists what rename_side_plan planned: rc 0 (RL_OUT: stackshot's note) · rc 1 (RL_WHY: why not; nothing renamed)
    local c rc; RL_OUT=""
    c=$(stackshot_client) || { RL_WHY="no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR/stackshot/fleet/client.py)"; return 1; }
    RL_OUT=$(timeout 45 python3 "$SALA_FORM_PY" run "$c" post project-agent "$RL_HUB" "$1" --role "$RL_ROLE" --front --mandate "$RL_LINE" --sender "$SALA_RENAME_LIST_SENDER" 2>&1 </dev/null); rc=$?
    [ "$rc" = 0 ] && return 0
    [ "$rc" != 124 ] || RL_OUT="stackshot did not answer within 45 s (the call is safe to repeat)"
    RL_WHY="stackshot's project-agent call failed (exit $rc): $(_lastline "$RL_OUT")"; return 1
}
# rename_side_end <OLD> <NEW> [<hub>] → OLD's side record ends, as a retire leaves a finished one: the record (and a write-up marker, if any) moves to
# side/retired/ (history, with renamed_to/renamed_at added), the registry row's side fields are cleared and, when <hub> is given, the row is tagged
# project=<hub> role=front like a project spawn's (or the 4th argument, no_role=1: a session that lists no agent). Nothing is owed any more: no `side done`, no summary. rc 1: the record could not be moved.
rename_side_end() {
    local old=$1 new=$2 hub=${3:-} mark=${4:-role=front} rc=0
    if side_is "$old"; then
        printf 'renamed_to=%s\nrenamed_at=%s\n' "$new" "$(date +%s)" >> "$(side_file "$old")" 2>/dev/null || :
        mkdir -p "$SALA_SIDE_DIR/retired" && mv -f "$(side_file "$old")" "$SALA_SIDE_DIR/retired/" || rc=1
        [ ! -f "$(side_done_file "$old")" ] || mv -f "$(side_done_file "$old")" "$SALA_SIDE_DIR/retired/" || rc=1
    fi
    sessions_set "$new" side= side_origin= side_item= side_at= ${hub:+"project=$hub" "$mark"}
    return $rc
}
# THE SIDE SESSIONS (quick side conversations; docs/side-sessions.md; lib/spawn.sh --side, lib/side.sh, lib/retire.sh).
# A side session is a short-lived session of the owner's, started in one step: forked from a running agent (`spawn --side --fork-of
# AGENT`, named <agent>-side-<word><nn>) or a fresh one about a board item (`spawn --side --project KEY --item NAME#N (or board#N)`, named
# <project prefix>-side-<word><nn>). It is on no page's agents map (the spawn gate lets any *-side-* name pass: agent_gate_exempt), has no quiet watch,
# no auto-retire and no cap, and retires only on the owner's word, through `sala op retire`. Its record is one file under
# $SALA_STATE_DIR/side/: <name>.side (key=value, written by spawn once the session is up) and, once `sala side done` found the
# write-up in place, <name>.done (the marker retire asks for). The registry row carries side/side_origin/side_item/side_at too, for
# `sala sessions` (a copy for display; the file is the gate, so SALA_SESSIONS=off changes nothing here).
SALA_SIDE_DIR="$SALA_STATE_DIR/side"
side_file() { echo "$SALA_SIDE_DIR/$1.side"; }
side_done_file() { echo "$SALA_SIDE_DIR/$1.done"; }
side_val() {  # <session> <key> → the first value in its .side record (empty: no record or no key)
    awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$(side_file "$1")" 2>/dev/null
}
item_id_ok() {  # <id> → 0 for a board item id in the forms stackshot shows: <board name>#N (ops#9023, or the older board#N), a temporary board-tmp-box#N, an older sN / aN (the web's Discuss link carries any of them)
    [[ "$1" =~ ^[A-Za-z][A-Za-z0-9_-]*#[a-z]?[0-9]+$ || "$1" =~ ^[a-z][0-9]+$ ]]
}
side_is() { [ -f "$(side_file "$1")" ]; }   # <session> → 0 when it is a side session (spawn --side made its record)
# THE PROJECT SPAWN'S CHECKS (Thu Oct 15th 2026; lib/spawn.sh, `spawn NAME --project <page key> --role front|back`).
# A project agent is registered with stackshot (`client.py post project-agent`) and sala reads who is registered from stackshot's project
# RECORD alone (THE PROJECT RECORD below); the page's own `agents:` block is no longer asked, and no pages.py call is made anywhere. A spawn
# whose record cannot answer (missing, stale, unreadable, no such project) FAILS CLOSED for a name the closed exception list does not cover
# (agent_gate_exempt): exit 6, no pane, retry when the record is fresh; SALA_AGENT_CHECK=off skips the check.
: "${SALA_AGENT_NAME_MAX:=48}"       # an agent name's length cap (sala's rule: tmux's session name, the /rename typed, the heartbeat's rows and
                                     #   sala-web's sidebar carry it; stackshot asks only that it is a key of the page's agents map)
: "${SALA_PAGE_DIRS:=projects}"   # the page directories a --project key may start with (stackshot.toml [pages] dirs on this instance; config.example)
# SALA_STACKSHOT_DIR (contract version 11): where stackshot's checkout is, the one place sala's default stackshot commands
# come from (client.py in spawn.sh, side.sh, after-release.sh and the parked-question board scripts; sala-web's roles command).
# Unset: ~/stackshot, as every default was before. Set EMPTY: this box has no stackshot, and each of those defaults is empty at once
# (a plain spawn is then not checked: there is nothing to ask). An explicit knob (SALA_SIDE_*_CMD, SALA_STACKSHOT_CLIENT, STACKSHOT_CLIENT,
# SALA_WEB_ROLES_CMD) still wins over the directory.
# Where a program is inside that directory is lib/stackshot-path.sh's one answer (stackshot's package path, else the old root path of a
# checkout from before the package); every default below and in spawn.sh, side.sh and after-release.sh asks it.
. "${BASH_SOURCE[0]%/*}/stackshot-path.sh"
: "${SALA_STACKSHOT_DIR=$HOME/stackshot}"
agent_name_ok() {  # <name> → 0 when it is an agent name by sala's rule: lowercase letters, digits and dashes, no dash at either end, at most SALA_AGENT_NAME_MAX
    local n="${1:-}"
    [ -n "$n" ] && [ "${#n}" -le "$SALA_AGENT_NAME_MAX" ] || return 1
    case "$n" in *[!a-z0-9-]*|-*|*-) return 1;; esac
    return 0
}
page_key_ok() {  # <key> → 0 when it has a hub page key's shape: <dir>/<slug>[/<sub>…], a SALA_PAGE_DIRS dir, lowercase letters, digits and dashes
    local k="${1:-}" d
    case "$k" in */*) ;; *) return 1;; esac
    case " $SALA_PAGE_DIRS " in *" ${k%%/*} "*) ;; *) return 1;; esac
    case "${k#*/}" in ''|*[!a-z0-9/-]*|-*|*-|*/|*//*|/*) return 1;; esac
    for d in ${k//\// }; do case "$d" in -*|*-) return 1;; esac; done
    return 0
}
# THE PROJECT RECORD (docs/stackshot-contracts.md, interface 20). stackshot publishes the project record at
# ~/.local/state/stackshot/projects.json (schema 1: {"schema": 1, "generated": "<ISO Z>", "projects": {<prj_xxxxxxxx>: {id, key,
# keeper, agents: {<name>: {front, role, mandate_line[, page_owed][, keeper]}}}}, "by_key": {<page key>: <id>}}), rewritten every few minutes
# (`keeper` stays an agent name; the keeper is a mark on one agent, `keeper: true` on its entry, and a project record may also carry keeper_agent and
# keeper_source, optional fields sala does not require), so a spawn on the coordinator machine reads a file: no token, no HTTP. It is the ONLY source of the spawn gate's agents-map check, of a rename's
# decision (rename_record_plan) and of a retire's project (retire_project_of): a record that cannot answer (missing, unreadable, another schema, older than
# SALA_PROJECT_RECORD_MAX_AGE, no such project) is no answer, and each caller says what it does then (a spawn fails closed, a retire says so and goes on). An agent with `page_owed: true` was registered
# through `client.py post project-agent` and its page line is still owed: for a spawn that registration is the point, so it
# counts as listed (the note says the line is owed).
: "${SALA_PROJECT_RECORD:=$HOME/.local/state/stackshot/projects.json}"
: "${SALA_PROJECT_RECORD_MAX_AGE:=600}"    # seconds: the contract says a reader treats an older file as stale (stackshot rewrites it every 5 minutes)
: "${SALA_ROLES_FILE_MAX_AGE:=1800}"       # seconds: an older file answers nothing (stackshot rewrites it every few minutes)
# WHERE THE RECORD AND THE ROLES LIST ARE READ FROM (Mon Nov 23rd 2026; lib/stackshot_record.py, the one reader the shell and Python sides share): stackshot is asked FIRST, by its address, through its client
# (`client.py get projects-record` for the project record, `client.py get roles` for the list; under `timeout`, stdin closed), and the file copy (SALA_PROJECT_RECORD, SALA_ROLES_FILE) is read ONLY
# when stackshot cannot be reached, with the copy's age said (one line in $SALA_LOG_DIR/salamander-record.log, and in the refusal or the source line of the caller that has one). Why: the file is a copy
# that only a puller writes; after stackshot's server moved it sat 18 hours old while the truth had not moved. The *_MAX_AGE settings still bound the copy: an older one answers nothing.
# A live answer is kept for SALA_RECORD_LIVE_TTL seconds (20) under $SALA_STATE_DIR/record-live/, so one command or one watch tick that reads the record many times asks once; a failed ask is kept as
# long, so a dead server costs one wait (SALA_RECORD_LIVE_TIMEOUT, 15 s), not one per reader. SALA_RECORD_LIVE=off reads the copy alone.
# record_file_r <var> <projects|roles> [--file-only] → <var> is the path to read as the file always was; rc 0 an answer exists (REC_SRC live | file), rc 1 none (<var> is the file copy's path, so "no record at <path>" stays true).
# REC_NOTE says in words why the copy was read and how old it is (empty for a live answer); REC_WHY is why stackshot did not answer. SALA_RECORD_PIN (a path) is read as it is, nothing asked: a caller that must read
# ONE copy for several questions (rename_record_plan) pins its snapshot. --file-only never asks (the read-back, which asked `get project` itself just before).
: "${SALA_RECORD_PY:=$(if [ -n "${SALA_ROOT:-}" ]; then echo "$SALA_ROOT/lib"; else cd "$(dirname "${BASH_SOURCE[0]}")" && pwd; fi)/stackshot_record.py}"
REC_SRC="" REC_NOTE="" REC_WHY=""
record_file_r() {
    local _v=$1 kind=$2 fb max c line p src note why rc=0 a=()
    REC_SRC="" REC_NOTE="" REC_WHY=""
    case "$kind" in projects) fb=$SALA_PROJECT_RECORD max=$SALA_PROJECT_RECORD_MAX_AGE ;; roles) fb=$SALA_ROLES_FILE max=$SALA_ROLES_FILE_MAX_AGE ;; *) return 1 ;; esac
    if [ -n "${SALA_RECORD_PIN:-}" ] && [ "$kind" = projects ]; then printf -v "$_v" '%s' "$SALA_RECORD_PIN"; REC_SRC=file; REC_NOTE="the one copy this command took"; [ -r "$SALA_RECORD_PIN" ]; return; fi
    printf -v "$_v" '%s' "$fb"
    command -v python3 >/dev/null 2>&1 && [ -r "$SALA_RECORD_PY" ] || { REC_SRC=file; [ -r "$fb" ]; return; }
    c=$(stackshot_client 2>/dev/null) || c=""
    [ "${3:-}" != --file-only ] || a=(--file-only)
    line=$(python3 -I "$SALA_RECORD_PY" resolve "$kind" --fallback "$fb" --max-age "$max" ${c:+--client "$c"} --state-dir "$SALA_STATE_DIR" --log-dir "$SALA_LOG_DIR" ${a[@]+"${a[@]}"} 2>/dev/null) || rc=$?
    if [ -z "$line" ]; then REC_SRC=file; [ -r "$fb" ]; return; fi   # the helper itself failed: the file copy as before
    IFS=$'\t' read -r p src note why <<< "$line"
    printf -v "$_v" '%s' "$p"; REC_SRC=$src REC_NOTE=$note REC_WHY=$why
    [ "$src" = live ] || [ "$src" = file ]
}
: "${SALA_ROSTER_PY:=${SALA_RECORD_PY%/*}/roster.py}"
export SALA_ROSTER_FILE SALA_ROSTER_MAX_AGE   # lib/roster.py reads them from its environment, and the config file may set them without export
roster_run() {  # <command ...> → runs it with the settings lib/roster.py reads, which this shell does not all export
    local c chat=""; c=$(stackshot_client 2>/dev/null) || c=""
    ! chat_session_set || chat=$SALA_CHAT_SESSION   # an invalid value counts as empty
    SALA_STACKSHOT_CLIENT=$c SALA_STATE_DIR=$SALA_STATE_DIR SALA_LOG_DIR=$SALA_LOG_DIR SALA_ROLES_FILE=$SALA_ROLES_FILE SALA_CHAT_SESSION=$chat "$@"
}
record_file() {  # <projects|roles> [--file-only] → stdout the path (see record_file_r); the rc is its rc
    local _p rc=0; record_file_r _p "$@" || rc=$?; printf '%s\n' "$_p"; return "$rc"
}
record_note() {  # <projects|roles> → stdout the one line that says why the file copy is read and how old it is (empty when stackshot answered); the memo makes this one no second ask
    local _rn_p; record_file_r _rn_p "$1" >/dev/null 2>&1; printf '%s\n' "$REC_NOTE"
}
_record_stat() {  # <path> → rc 0 it can be stat'ed · 10 it is absent (stat says ENOENT or ENOTDIR) · 11 any other stat error (stdout: the reason). `[ -e ]` is false for both an absent file and one behind a directory that denies traversal (EACCES), so it cannot tell "no record" from "a record sala cannot reach"; without python3 it falls back on `[ -e ]`
    local out rc
    out=$(python3 -I -c 'import errno, os, sys
try: os.stat(sys.argv[1])
except OSError as e:
    if e.errno in (errno.ENOENT, errno.ENOTDIR): sys.exit(10)
    print(os.strerror(e.errno) if e.errno else str(e)); sys.exit(11)' "$1" 2>&1); rc=$?
    case "$rc" in 0|10) return "$rc" ;; 11) printf '%s\n' "$out"; return 11 ;; esac
    if [ -e "$1" ]; then return 0; else return 10; fi
}
# THE LEAD AND THE CONTACT (docs/subcommands.md, spawn). Who is a project's front, lead and contact is decided in one place, lib/roster.py, from the
# roster of the project's own board, with the project record as the logged fallback. Its CONTACT is its own front agent, else its board's front agent, else
# its lead. Its NAMER is its -main front agent, else its lead (never the board's front agent): a -main or -engineer ending is cut off that name to get
# the project's name (contact_stem, roster.stem_of); a namer named otherwise names no project. A project whose record holds an `agent_prefix` is named by it
# instead (roster.Seat.stem, project_record_agent's line 5): an agent's rename then changes no answer. The callers that turn a name into a role word pass that line.
contact_stem() {  # <agent name, or empty> → the name without its -main or -engineer ending; nothing for any other name
    case "$1" in ?*-main) printf '%s\n' "${1%-main}" ;; ?*-engineer) printf '%s\n' "${1%-engineer}" ;; esac
}
project_record_agent() {  # <page key, or empty for any project> <name> [front|back to check] [unique] → rc 0 listed (stdout line 1: the mandate line, line 2: the project's contact (lib/roster.py), or empty) · 3 the project is in the record and the name is not on its agents map, or (no page key given) the name is on no project of a fresh record (line 1 the why, line 2 the contact, empty for no key; line 3 `board` when the contact is the board's front agent, `lead` when it is the lead, else empty; line 4 the project's namer, line 5 the name its agents start with: the record's agent_prefix, else the namer's name without its ending) · 4 (only with `unique` as the fourth argument, no page key) the name is on the agents maps of two or more projects: line 1 names their keys · 5 listed with the other role (the why) · 1 the record cannot answer (the why)
    local rf note out rc
    record_file_r rf projects; rc=$?; note=$REC_NOTE
    if [ "$rc" != 0 ]; then   # stackshot did not answer and the file copy is missing: absent only when stat says so (a parent that denies traversal makes `-e` false for a file that is there)
        _record_stat "$rf" >/dev/null; case $? in 10) echo "no project record at $rf${REC_WHY:+ ($note)}" ;; *) echo "the project record at $rf is not readable${REC_WHY:+ ($note)}" ;; esac; return 1
    fi
    out=$(roster_run python3 -I - "$rf" "$SALA_PROJECT_RECORD_MAX_AGE" "$1" "$2" "${3:-}" "${4:-}" "${SALA_ROSTER_PY%/*}" 2>&1 <<'PY'
import datetime, json, sys
path, max_age, key, name, role, uniq = sys.argv[1:7]
sys.path.insert(0, sys.argv[7])
import roster
def no(why): print(why); sys.exit(1)
try:
    d = json.load(open(path, encoding="utf-8"))
    if not isinstance(d, dict) or d.get("schema") != 1: no("the project record is not schema 1")
    age = datetime.datetime.now(datetime.timezone.utc).timestamp() - datetime.datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
    if age > float(max_age) or age < -60: no("the project record is stale (written %d s ago)" % age)
    projects = d["projects"]
    if not isinstance(projects, dict): no("the project record has no projects")
    def agents_of(p): return p["agents"] if isinstance(p, dict) and isinstance(p.get("agents"), dict) else {}
    def seat_of(p): return roster.Seats("project_record_agent").of(key, p)
    if not key:  # any project: is the name listed anywhere
        hits = [projects[k].get("key", k) for k in sorted(projects) if isinstance(agents_of(projects[k]).get(name), dict)]
        if len(hits) > 1 and uniq == "unique": hits.sort(); print("listed on %s and %s" % (", ".join(hits[:-1]), hits[-1])); print(""); sys.exit(4)   # the first of them is no answer for a caller that must pick one
        if hits: print("listed on %s" % hits[0]); print(""); sys.exit(0)
        print("the name is on no project of the record"); print(""); sys.exit(3)   # a fresh record that lists it nowhere is an answer: rc 3, not "cannot answer" (op_own_unlisted needs the difference)
    pid = (d.get("by_key") or {}).get(key)
    p = projects.get(pid) if pid else None
    if p is None: p = next((v for v in projects.values() if isinstance(v, dict) and v.get("key") == key), None)
    if p is None: no("the project record has no project %s" % key)
    a = agents_of(p).get(name)
    if not isinstance(a, dict):
        seat = seat_of(p); contact, kind = seat.contact()
        print("not on the agents map of %s in stackshot's project record (%s)" % (key, p.get("id", pid))); print(contact)
        print("" if kind == "front" else kind); print(seat.namer()); print(seat.stem())
        sys.exit(3)
    front = a.get("front")
    if not isinstance(front, bool): no("the project record gives no front/back for %s" % name)
    if role and (role == "front") != front:
        print("the project record lists '%s' on %s as a %s agent (front: %s), not a %s agent" % (name, key, "front" if front else "back", str(front).lower(), role)); sys.exit(5)
    print(str(a.get("mandate_line") or "") + (" (the page's line is still owed: registered through client.py post project-agent)" if a.get("page_owed") else "")); print(seat_of(p).contact()[0]); sys.exit(0)
except SystemExit: raise
except Exception as e: no("the project record is unreadable (%s)" % e)
PY
); rc=$?
    case "$rc" in 0|3|4|5) printf '%s\n' "$out"; return "$rc" ;; esac
    _lastline "$out${note:+ ($note)}"; return 1   # a copy that cannot answer says how old it is and that stackshot was asked first
}
# REGISTERED ON ANY BOARD. A session counts as registered when ANY board's project record lists it. The project record sala reads (`get projects-record`) is the first board's alone;
# stackshot's merged roles list (`client.py get roles`: {generated, ids, sessions}, merged from every board's roles-own.json, an entry older than an hour dropped by the server; it has no board
# field) holds every board's sessions. roles_list_has asks it with the same bound the list is read under everywhere else here (SALA_ROLES_FILE_MAX_AGE): a list that is missing, unreadable,
# has no `generated` stamp or is older than that bound CANNOT ANSWER (rc 1), and a cannot-answer is never read as "not registered".
roles_list_has() {  # <name> → rc 0 the fresh list names it (a key of `sessions` or of `ids`) · 3 a fresh list does not · 1 the list cannot answer (stdout: why)
    local rr rc note
    record_file_r rr roles; rc=$?; note=$REC_NOTE
    if [ "$rc" != 0 ]; then echo "the roles list is missing or unreadable${REC_WHY:+ ($note)}"; return 1; fi
    python3 -I - "$rr" "$SALA_ROLES_FILE_MAX_AGE" "$1" <<'PY'
import datetime, json, sys
path, max_age, name = sys.argv[1:4]
def no(why): print(why); sys.exit(1)
try:
    d = json.load(open(path, encoding="utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get("sessions"), dict): no("the roles list has no sessions")
    age = datetime.datetime.now(datetime.timezone.utc).timestamp() - datetime.datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
    if age > float(max_age) or age < -60: no("the roles list is stale (written %d s ago)" % age)
    ids = d.get("ids")
    sys.exit(0 if name in d["sessions"] or (isinstance(ids, dict) and name in ids) else 3)
except SystemExit: raise
except KeyError: no("the roles list has no generated stamp")
except Exception as e: no("the roles list is unreadable (%s)" % e)
PY
}
project_listing_r() {  # <page key> <name> [role] → the rc of project_record_agent for NAME on the page it is listed on, its stdout in LIST_REC and that page in LIST_KEY: KEY when KEY's own map lists NAME, else KEY's hub page (project_hub_key; stackshot's rule: a sub-page's map counts only where it holds the name)
    local rc hub
    LIST_KEY=$1
    LIST_REC=$(project_record_agent "$1" "$2" "${3:-}"); rc=$?
    case "$rc" in 0|5) return "$rc" ;; esac
    hub=$(project_hub_key "$1") && [ -n "$hub" ] || return "$rc"
    LIST_KEY=$hub
    LIST_REC=$(project_record_agent "$hub" "$2" "${3:-}")
}
project_hub_key() {  # <page key> → stdout the hub page the agents map of KEY is kept on, when KEY is not one itself (a sub-page, or a page with a `hub:` line): the record's `hub` of KEY (followed once more when that page has one), else the first two parts of the key (stackshot's rule, hub_refusal); nothing when KEY is a hub page. Reads the record's copy when there is one, else only the key's shape
    local k="${1:-}" rf="" top out
    IFS=/ read -r top out _ <<< "$k"; top="$top/$out"
    case "$k" in */*) ;; *) return 0;; esac
    record_file_r rf projects >/dev/null 2>&1 || rf=""
    out=$(python3 -I - "$rf" "$k" "$top" 2>/dev/null <<'PY'
import json, sys
path, key, top = sys.argv[1:4]
hubs = {}
try:
    d = json.load(open(path, encoding="utf-8")) if path else {}
    for p in (d.get("projects") or {}).values():
        if isinstance(p, dict) and p.get("key"): hubs[p["key"]] = str(p.get("hub") or "")
except Exception: pass
cur = key
for _ in range(2):
    t = "/".join(cur.split("/")[:2]); nxt = hubs.get(cur) or (t if cur != t else "")
    if not nxt or nxt == cur: break
    cur = nxt
if cur != key: print(cur)
PY
    ) || out=""
    [ -n "$out" ] || { [ "$k" != "$top" ] && out=$top; }
    [ -z "$out" ] || printf '%s\n' "$out"
}
project_record_agent_any() {  # <name> → project_record_agent "" <name> with the merged roles list (any board) also asked: rc 0 listed on any board (stdout as project_record_agent's) · 3 a fresh record AND a fresh roles list list it nowhere · 1 either cannot answer (the why), never 3. Only the unregistered watch and the spawn name check use it; the other callers of project_record_agent keep the first board's record alone
    local out rc rout rrc
    out=$(project_record_agent "" "$1"); rc=$?
    if [ "$rc" != 3 ] && [ "$rc" != 1 ]; then printf '%s\n' "$out"; return "$rc"; fi
    rout=$(roles_list_has "$1"); rrc=$?
    case "$rrc" in
        0) echo "listed on another board's record (stackshot's roles list)"; echo ""; return 0 ;;
        3) printf '%s\n' "$out"; return "$rc" ;;
    esac
    if [ "$rc" = 1 ]; then printf '%s\n' "$out"; return 1; fi
    echo "$rout"; return 1   # the project record says "on no project" but the roles list could not be read: that is no answer
}
# THE SPAWN GATE (lib/spawn.sh; docs/stackshot-contracts.md, interface 34): every agent session sala creates is on stackshot's project record BEFORE its pane
# exists. stackshot answers first (the record, then the register call `client.py post project-agent … --sender sala-spawn`); the pane starts only on its yes. Rename and
# retire are requests to stackshot too (rename_list_run above, retire_ask_first above). Every change is read back (agent_record_read_back below).
# THE EXCEPTIONS are a CLOSED list, kept in this one function (tests/spawn.sh covers each class): sala's own shell session (SALA_SHELL_SESSION), a side session (spawn --side, or a
# *-side-* name), a spawn's auto-generated throwaway name, and a throwaway's name (scratch-*, *-check-*, *-test-*, *-probe-*). Everything else that is not on the record is refused
# with the reason and the register command. Revive, recycle, adopt, restore and the relaunch paths never come here: they resume a session that already exists.
throwaway_name_p() { case "$1" in scratch-*|*-check-*|*-test-*|*-probe-*) return 0 ;; esac; return 1; }   # <name> → 0 for a name a throwaway carries by habit (op.sh's no-words retire door shares this list)
# No restart brings back a session whose name holds "throwaway" (`restore NAME` does). throwaway_name_p has no such word
no_restore_name_p() { case "$1" in *throwaway*) return 0 ;; esac; return 1; }   # <name>
# …nor one the registry PROVES a throwaway: the one live row of its conversation is under this very name, has no project, role or
# side, and its name is scratch-* (what an unnamed spawn gets), or is *-check-*, *-test-* or *-probe-* AND the row carries
# throwaway=1. The tag alone or such a name alone proves nothing: a bare spawn is tagged wherever no record lists it. A row under
# this name with a project, role or side restores it, the word included. Anything unclear restores it, save that the word still
# counts with no row to ask. The registry is read once per shell.
no_restore_p() {  # <name> <conversation uuid, or "" for the name rule alone>
    local u n owned sole tag
    if sessions_on && [ -n "${2:-}" ]; then
        [ -n "${_NOREST_ROWS+x}" ] || _NOREST_ROWS=$(sessions_py list --json </dev/null 2>/dev/null | python3 -c 'import json,sys
rows={}
for r in json.load(sys.stdin)["sessions"]:
    for u in {t.get("id") for t in r.get("transcripts") or []}: rows.setdefault(u,[]).append(r)
for u,rs in rows.items():
    for n in {r.get("name") for r in rs}:
        named=[r for r in rs if r.get("name")==n]
        owned=any(r.get(k) for r in named for k in ("project","role","side"))
        print(u,n,int(owned),int(len(rs)==1),named[0].get("throwaway") or "-",sep="\t")' 2>/dev/null)
        while IFS=$'\t' read -r u n owned sole tag; do
            [ "$u" = "$2" ] && [ "$n" = "$1" ] || continue
            [ "$owned" = 0 ] || return 1
            no_restore_name_p "$1" && return 0
            [ "$sole" = 1 ] || return 1
            case "$1" in
                scratch-*) ;;
                *) throwaway_name_p "$1" && [ "$tag" = 1 ] || return 1 ;;
            esac
            ! side_is "$1"; return
        done <<< "$_NOREST_ROWS"
    fi
    no_restore_name_p "$1"
}
# …for a BARE PANE (the heal, the whole sweep) both rules are a restart's only: a conversation whose transcript was written since
# this boot died or was stopped in it, and is brought back. No transcript or no time to read: brought back too.
no_restore_bare_p() {  # <name> <conversation uuid>
    local t m b
    t=$(transcript_for_uuid "$2"); [ -n "$t" ] || return 1
    m=$(stat -c %Y "$t" 2>/dev/null || stat -f %m "$t" 2>/dev/null); b=$(boot_epoch)
    [[ $m =~ ^[0-9]+$ && $b =~ ^[0-9]+$ ]] && [ "$m" -lt "$b" ] && no_restore_p "$1" "$2"
}
agent_gate_exempt() {  # <name> <side 0|1> <generated 0|1> [<no role 0|1>] → rc 0 exempt (stdout: the class, in words) · rc 1 the gate applies
    local n=$1
    if is_shell_session "$n"; then echo "sala's own shell session"; return 0; fi
    if [ "${2:-0}" = 1 ] || [[ $n == *-side-?* ]]; then echo "a side session"; return 0; fi
    if [ "${3:-0}" = 1 ]; then echo "an auto-generated throwaway"; return 0; fi
    if [ "${4:-0}" = 1 ]; then echo "a session with no agent role"; return 0; fi
    if throwaway_name_p "$n"; then echo "a throwaway's name (scratch-*, *-check-*, *-test-*, *-probe-*)"; return 0; fi
    return 1
}
# A MEMBER'S OWN TWO AGENTS (contrib/member): SALA_MEMBER_AGENTS holds the names the member install gave them; unset everywhere else. Such a name is an agent only when the board's own
# record names it as its front or back (the roster's `fields`): they are on no project's agents map. The spawn gate and the unregistered-agent watch ask here.
: "${SALA_MEMBER_AGENTS:=}"
member_agent_side() {  # <name> → rc 0: stdout front|back · 3 not one of the member's agents · 1 the record cannot answer (stdout: why)
    [ -n "${1:-}" ] && [[ " $SALA_MEMBER_AGENTS " == *" $1 "* ]] || return 3
    roster_run python3 -I "$SALA_ROSTER_PY" board-side "$1"
}
# THE BOARD'S OWN AGENTS ON NO PROJECT: the board's record names a front and a back agent (the roster's `fields`), and either may be on no project's agents map. Such an agent
# is still an agent: the spawn gate and the unregistered-agent watch ask here once the project record has said it lists the name nowhere (lib/roster.py own_side).
board_own_side() {  # <name> → rc 0: stdout front|back · 3 not one of them, on a project, or the roster cannot answer and nothing kept here names it so · 1 the roster cannot answer (stdout: why) and the last one kept here names it as one of them
    roster_run python3 -I "$SALA_ROSTER_PY" board-own "$1"
}
stackshot_present() { [ -r "$SALA_PROJECT_RECORD" ] || stackshot_client >/dev/null 2>&1; }   # → 0 when this box has stackshot (a record file or a client); a box without it has nothing to ask (docs/running-without-stackshot.md)
agent_role_word() {  # <name> <the project's namer, or empty> [the project's name, project_record_agent's line 5] → the role word stackshot's register call takes: the part of NAME after the project's name, else its last dash-part. With the third argument the project's name is that one (empty: none), else the namer's without its ending
    local pre; if [ $# -ge 3 ]; then pre=$3; else pre=$(contact_stem "$2"); fi
    if [ -n "$pre" ] && [[ $1 == "$pre"-?* ]]; then printf '%s\n' "${1#"$pre"-}"; else printf '%s\n' "${1##*-}"; fi
}
project_for_name() {  # <name> → rc 0: the page key of the one project whose name (its -main front agent's without -main; with none, its lead's, contact_stem: lib/roster.py) is the longest prefix of NAME (stdout) · rc 1: none or ambiguous, or the record cannot say (stdout: why)
    local rf out rc
    record_file_r rf projects || { echo "no readable project record at $rf${REC_WHY:+ ($REC_NOTE)}"; return 1; }
    out=$(roster_run python3 -I - "$rf" "$SALA_PROJECT_RECORD_MAX_AGE" "$1" "${SALA_ROSTER_PY%/*}" 2>&1 <<'PY'
import datetime, json, sys
path, max_age, name = sys.argv[1:4]
sys.path.insert(0, sys.argv[4])
import roster
seats = roster.Seats("project_for_name")
def no(why): print(why); sys.exit(1)
try:
    d = json.load(open(path, encoding="utf-8"))
    if not isinstance(d, dict) or d.get("schema") != 1: no("the project record is not schema 1")
    age = datetime.datetime.now(datetime.timezone.utc).timestamp() - datetime.datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
    if age > float(max_age) or age < -60: no("the project record is stale (written %d s ago)" % age)
    best, hits = -1, []
    for p in d["projects"].values():
        if not isinstance(p, dict) or p.get("retired") is True: continue
        for stem in seats.of(p.get("key") or "", p).stems():
            if name.startswith(stem + "-"):
                n = len(stem)
                if n > best: best, hits = n, [p.get("key") or ""]
                elif n == best and (p.get("key") or "") not in hits: hits.append(p.get("key") or "")
    hits = [h for h in hits if h]
    if len(hits) == 1: print(hits[0]); sys.exit(0)
    no("no project of the record has a name that '%s' starts with" % name if not hits else "more than one project could own '%s': %s" % (name, ", ".join(sorted(hits))))
except SystemExit: raise
except Exception as e: no("the project record is unreadable (%s)" % e)
PY
); rc=$?
    printf '%s\n' "$out"; return "$rc"
}
project_front_of_prefix() {  # <prefix> → rc 0: the front agent (as lib/roster.py gives it, whatever it is called) of the one project whose record holds `agent_prefix` = PREFIX (stdout) · rc 1: no such project, more than one, it has no front agent, or the record cannot say. A project whose record has no agent_prefix is never answered: its callers keep the name they build from the prefix
    local rf out rc
    record_file_r rf projects || return 1
    out=$(roster_run python3 -I - "$rf" "$SALA_PROJECT_RECORD_MAX_AGE" "$1" "${SALA_ROSTER_PY%/*}" 2>/dev/null <<'PY'
import datetime, json, sys
path, max_age, pre = sys.argv[1:4]
sys.path.insert(0, sys.argv[4])
import roster
seats = roster.Seats("project_front_of_prefix")
try:
    d = json.load(open(path, encoding="utf-8"))
    if not isinstance(d, dict) or d.get("schema") != 1: sys.exit(1)
    age = datetime.datetime.now(datetime.timezone.utc).timestamp() - datetime.datetime.fromisoformat(str(d["generated"]).replace("Z", "+00:00")).timestamp()
    if age > float(max_age) or age < -60: sys.exit(1)
    fronts = {p.get("key") or "": seats.of(p.get("key") or "", p).front for p in d["projects"].values()
              if isinstance(p, dict) and p.get("retired") is not True and roster.prefix_of(p) == pre}
    got = {f for f in fronts.values() if f}
    if len(fronts) == 1 and len(got) == 1: print(got.pop()); sys.exit(0)
    sys.exit(1)
except SystemExit: raise
except Exception: sys.exit(1)
PY
); rc=$?
    [ "$rc" = 0 ] && [ -n "$out" ] && { printf '%s\n' "$out"; return 0; }
    return 1
}
: "${SALA_SPAWN_SENDER:=sala-spawn}"      # the label of the register call (stackshot's [project_agent] form_senders)
# agent_register <project> <name> <role word> <front|back> <one-line mandate> [<surface>] → rc 0: stackshot listed the agent (AR_NOTE: its note; 200 is also the answer for a repeat with the same side and mandate) · rc 1: it refused or could not be reached (AR_WHY: stackshot's reason: 400 a bad field, name or missing project prefix, 403 not allowed or a hub/retired page, 409 the name taken or on the other side, [0] not reached)
agent_register() {
    local c out rc; AR_NOTE="" AR_WHY=""
    c=$(stackshot_client) || { AR_WHY="no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR/stackshot/fleet/client.py), so sala cannot register '$2' with stackshot"; return 1; }
    out=$(timeout 90 python3 "$SALA_FORM_PY" run "$c" post project-agent "$1" "$2" --role "$3" "--$4" ${6:+--surface "$6"} --mandate "$5" --sender "$SALA_SPAWN_SENDER" 2>&1 </dev/null); rc=$?
    if [ "$rc" = 0 ]; then AR_NOTE=$(_lastline "$out"); return 0; fi
    if [ "$rc" = 124 ]; then AR_WHY="stackshot did not answer within 90 s (the registration may or may not have gone through: asking again is safe, a repeat with the same side and mandate answers 200)"; return 1; fi
    AR_WHY=$(_lastline "${out:-the stackshot client exited $rc with no output}"); return 1
}
# agent_record_read_back <project> <name that must be listed> [<name that must be gone>] [front|back] → rc 0 the record shows it (checked right after a change; every change is read back) · rc 1 it does not within
# SALA_READBACK_WAIT seconds (ARB_WHY says what the record shows). The live read first (`client.py get project <key>`, stackshot's own answer), else the published file (SALA_PROJECT_RECORD, which stackshot rewrites after
# every verb); a live answer that is definite decides, an unreadable one (not reached, not JSON) falls to the file.
# The default is 90 s: stackshot's record takes 20-60 s to show a rename (seen on 7 of 7 dev-board renames), and a wait that ends first made the first try end `stuck`.
: "${SALA_READBACK_WAIT:=90}" "${SALA_READBACK_POLL:=2}"
agent_record_read_back() {
    local key=$1 want=$2 gone=${3:-} side=${4:-} c out verdict why="" deadline=$((SECONDS + SALA_READBACK_WAIT)) src rf
    ARB_WHY=""
    while :; do
        verdict=""; src=""
        if c=$(stackshot_client 2>/dev/null) && out=$(timeout 20 python3 "$c" get project "$key" 2>/dev/null </dev/null); then
            verdict=$(_agents_verdict "$key" "$want" "$gone" "$side" <<< "$out"); src="stackshot's live answer"
            case "$verdict" in unreadable*) verdict="" ;; esac
        fi
        if [ -z "$verdict" ] && record_file_r rf projects --file-only; then verdict=$(_agents_verdict "$key" "$want" "$gone" "$side" < "$rf"); src="the project record's file copy ($REC_NOTE)"; fi
        [ -n "$verdict" ] || { verdict="unreadable: neither stackshot's live answer nor the project record could be read"; src="nothing"; }
        case "$verdict" in
            ok) return 0 ;;
            side*) ARB_WHY="$src lists '$want' on $key as ${verdict#side }"; return 1 ;;   # the other side is no lag: it will not heal by waiting
        esac
        why="$src: ${verdict#* }"
        [ "$SECONDS" -lt "$deadline" ] || { ARB_WHY="the read-back failed: $why"; return 1; }
        sleep "$SALA_READBACK_POLL"
    done
}
_agents_verdict() {  # <key> <want listed> <want gone> <front|back|empty> (a project's JSON, or the whole record file, on stdin) → "ok" | "absent <why>" | "present <why>" | "side <front|back>" | "unreadable <why>"
    python3 -I -c '
import json, sys
key, want, gone, side = sys.argv[1:5]
try:
    d = json.load(sys.stdin)
    if "projects" in d and "schema" in d:   # the published record file: find the project
        pid = (d.get("by_key") or {}).get(key)
        p = d["projects"].get(pid) if pid else None
        if p is None: p = next((v for v in d["projects"].values() if isinstance(v, dict) and v.get("key") == key), None)
        if p is None: print("absent the record has no project " + key); sys.exit(0)
    else: p = d
    ag = p.get("agents") if isinstance(p.get("agents"), dict) else {}
    a = ag.get(want)
    if not isinstance(a, dict): print("absent it does not list \x27%s\x27 on %s" % (want, key)); sys.exit(0)
    if side and isinstance(a.get("front"), bool) and (side == "front") != a["front"]: print("side " + ("front" if a["front"] else "back")); sys.exit(0)
    if gone and isinstance(ag.get(gone), dict): print("present it still lists \x27%s\x27 on %s" % (gone, key)); sys.exit(0)
    print("ok")
except SystemExit: raise
except Exception as e: print("unreadable %s" % e)
' "$@"
}
# THE NAME CHECK (spawn --suggest-name): stackshot's `GET /client/agent-name?key=<project page key>&names=a,b,c` (live since stackshot c554182a; machine-token bearer auth like the other client reads; the CLI is
# `client.py get agent-name <project> <name> [<name> ...]`, at most 20 names) answers {"results": [{name, valid, code, reason}], "first_free", "prefixes"} against the project's rules. code is one of
# prefix, format, listed, pending, retired, hidden, hub, limit. It takes no lock and registers nothing, and exits 0 whenever it answers, even when every name is invalid: `valid` in the JSON is the answer, never the exit code.
# valid=true means the register will not refuse the name NOW (a name can be taken between the read and the register: the register call is still the real yes, and its refusal is handled there).
# Differences from the register that matter here: a name already `listed` reads valid=false even where the register would answer 200 "nothing changed": that is "already ours", not a refusal, so the gate
# decides "listed" from the project record FIRST (project_record_agent) and this check only suggests names; a name `pending` for any sender (our own included) reads pending; a bad-shape name on a hub, hidden or
# retired project reads hub/hidden/retired. For a project whose id is not in stackshot's id file the read may write that id (as `get project` does).
# agent_name_check is the one place that asks it. A 404, no client, a connection error, a non-JSON answer or a timeout is "unavailable": the suggestion falls back to sala's own (a free tmux name, a free word),
# silently. stackshot's check does not see tmux, live sessions or retired names of other machines: sala's own check stays.
# SALA_AGENT_NAME_CMD is the command (the key, then the names as separate words, are appended; default `python3 <client.py> get agent-name`; set empty: never asked; the suites stub it, never the real endpoint).
# agent_name_check <project key> <name>… → rc 0: the first of the names stackshot calls valid (stdout) · rc 1: unavailable · rc 2: asked, and none is valid (stdout: one line a name, "<name>: <stackshot's reason> [<code>]",
# so a prefix refusal's text reaches the caller) · rc 3: asked, none is valid, and at least one is `listed` (already ours: stdout the same lines, the listed ones marked "already on the record")
agent_name_check() {
    local key=$1 cmd c out; shift
    [ $# -gt 0 ] || return 1
    [ $# -le 20 ] || set -- "${@:1:20}"     # stackshot takes 20 names at most
    cmd="${SALA_AGENT_NAME_CMD-unset}"
    if [ "$cmd" = unset ]; then c=$(stackshot_client 2>/dev/null) || return 1; cmd="python3 $c get agent-name"; fi
    [ -n "$cmd" ] || return 1
    out=$(timeout --kill-after=2 "${SALA_AGENT_NAME_TIMEOUT:-10}" sh -c "$cmd \"\$@\"" agent-name "$key" "$@" </dev/null 2>/dev/null) || return 1
    printf '%s\n' "$out" | python3 -I -c '
import json, sys
order = sys.argv[1:]
try:
    res = json.loads(sys.stdin.read())["results"]
    if not isinstance(res, list): raise ValueError
    by = {r["name"]: r for r in res if isinstance(r, dict) and isinstance(r.get("name"), str)}
except Exception: sys.exit(1)
for n in order:
    if n in by and by[n].get("valid") is True: print(n); sys.exit(0)
listed = False
for n in order:
    r = by.get(n)
    if r is None: continue
    code = r.get("code") or ""
    if code == "listed": listed = True
    print("%s: %s%s" % (n, ("already on the record: " if code == "listed" else "") + str(r.get("reason") or code or "not valid"), " [%s]" % code if code else ""))
sys.exit(3 if listed else 2)' "$@"
}
# A RENAME MOVES THE SETTINGS AND THE HISTORY THAT NAME THE SESSION (`sala rename`, step 3; lib/rename.sh). Two things outside the state tables still carry OLD after the tables followed:
# (1) the config values SALA_CHAT_SESSION, SALA_PSET_TARGET and SALA_HELP_SESSION: a session that is one of them keeps its role only if the value follows, else the chat/pset/help
# routes point at a name no pane has; (2) the history logs lanes.log, models.log and sleep.log (and sleep.log.1), whose third column is the session: "what happened to this session" read by NEW
# must find OLD's rows. Only a value equal to OLD, and only rows whose column 3 is exactly OLD, move (OLD=a never touches a-b). Each file is rewritten through a temp file beside it and `mv` (the
# config keeps its mode, a symlinked config is followed to its target); a file with nothing to move is not touched, so a second run is a no-op. Appends that land during the rewrite can be lost
# (the logs are appended without a lock): the rewrite is one pass over a small file. A watch or web process that has the setting exported in its environment follows at its next start, not now.
# rename_history_move <OLD> <NEW> <count|apply> → one line "<file>: <n>" a file with rows for OLD (stdout; count writes nothing); rc 1 when a file could not be rewritten
rename_history_move() {
    local f rc=0
    for f in "$SALA_LANE_LOG" "$SALA_MODEL_LOG" "$SALA_SLEEP_LOG" "$SALA_SLEEP_LOG.1"; do
        [ -f "$f" ] || continue
        python3 -I -c '
import os, sys, tempfile
old, new, mode, path = sys.argv[1:5]
path = os.path.realpath(path); n = 0; out = []
with open(path, newline="") as fh:
    for line in fh:
        parts = line.split("\t", 3)
        if len(parts) >= 3 and parts[2] == old:
            n += 1; parts[2] = new; line = "\t".join(parts)
        out.append(line)
if n and mode == "apply":
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    try:
        with os.fdopen(fd, "w", newline="") as o: o.write("".join(out))
        os.chmod(tmp, os.stat(path).st_mode & 0o7777); os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        sys.exit(1)
if n: print("%s: %d" % (os.path.basename(path), n))' "$1" "$2" "$3" "$f" || rc=1
    done
    return "$rc"
}
# rename_config_move <OLD> <NEW> <count|apply> → the NAMES (never the values) of the settings it moves, one a line; rc 1 when the config could not be rewritten
rename_config_move() {
    local c=${SALA_CONFIG:-$HOME/.config/salamander/config}
    [ -f "$c" ] || return 0
    python3 -I -c '
import os, re, sys, tempfile
old, new, mode, path = sys.argv[1:5]
path = os.path.realpath(path); names = ("SALA_CHAT_SESSION", "SALA_PSET_TARGET", "SALA_HELP_SESSION"); hit = []; out = []
with open(path, newline="") as fh:
    for line in fh:
        for nm in names:
            m = re.match(r"^(\s*(?:export\s+)?" + nm + r"=)([\"\x27]?)" + re.escape(old) + r"\2(\s+#.*|\s*)$", line.rstrip("\n"))
            if m:
                nl = "\n" if line.endswith("\n") else ""
                line = m.group(1) + m.group(2) + new + m.group(2) + m.group(3) + nl; hit.append(nm); break
        out.append(line)
if hit and mode == "apply":
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    try:
        with os.fdopen(fd, "w", newline="") as o: o.write("".join(out))
        os.chmod(tmp, os.stat(path).st_mode & 0o7777); os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        sys.exit(1)
for nm in hit: print(nm)' "$1" "$2" "$3" "$c"
}
# THE RENAME'S NAME CHECK (`sala rename`, its dry run and so `sala op --plan rename`): stackshot's `post project-agent-rename` refuses a NEW whose form or prefix the project does not take, or that clashes
# with another project's agent, with a 400 or 409 only AFTER the operation was queued and the pane typed into. The same three checks are in `get agent-name` (codes format, prefix, clash), a pure read,
# so the plan asks it for NEW on OLD's project (RL_HUB) and refuses at queue time with stackshot's own reason. It is judged by code, never by `valid` alone: `listed` (NEW is on no map here, or the
# plan stopped before), `pending` (a pending entry of NEW: the register refuses it, the in-place rename does not) and `hub` / `hidden` / `retired` (the rename has its own, wider rule for a sub-page entry and a
# retired project) are answers the rename itself decides differently, so a legitimate rename is never refused on them. Stackshot not reached, no client, or an answer not understood: NOT refused, said in the plan.
# rename_name_check <project key> <NEW> → rc 0 judged (or an answer that is no refusal of the rename's) · rc 1 refused, RL_WHY = stackshot's reason · rc 2 not checked, RN_NOTE says why
rename_name_check() {
    local key=$1 new=$2 out rc line code reason
    RL_WHY=""; RN_NOTE=""
    out=$(agent_name_check "$key" "$new" 2>/dev/null); rc=$?
    case "$rc" in
        0) return 0 ;;
        2|3) line=$(printf '%s\n' "$out" | sed -n 1p)
             case "$line" in "$new: "*" ["*"]") ;; *) RN_NOTE="stackshot's answer about '$new' was not understood"; return 2 ;; esac
             code=${line##* \[}; code=${code%\]}; reason=${line#"$new: "}; reason=${reason%" [$code]"}
             case "$code" in format|prefix|clash) RL_WHY=$reason; return 1 ;; esac
             return 0 ;;
        *) RN_NOTE="stackshot's name check could not be reached"; return 2 ;;
    esac
}
record_name_unlisted() {  # <name> → rc 0 stackshot's project record says the name is on NO project's agents map · rc 1 it is listed, or the gate does not apply to it (a throwaway's name, SALA_AGENT_CHECK=off) · rc 2 the record cannot answer (RL_WHY says why). No page is asked.
    RL_WHY=""
    [ "${SALA_AGENT_CHECK:-on}" = off ] && return 1
    agent_gate_exempt "$1" 0 0 >/dev/null && return 1
    local rec rrc; rec=$(project_record_agent "" "$1" 2>/dev/null); rrc=$?
    case "$rrc" in 0|4) return 1 ;; 3) return 0 ;; esac
    RL_WHY=$(_lastline "$rec"); return 2
}
# rename_record_plan <OLD> <NEW> → what `sala rename` does about OLD's entry on its project, decided from the project record ALONE (no pages.py:
# its "no project page for this name" answer, exit 0, read as "listed", is how a rename of a listed agent once left its entry under the old name).
# Asks `project_record_agent "" OLD` and `project_record_agent "" NEW`, both of ONE copy of the record (stackshot rewrites the file every few minutes: two reads
# of it could mix two snapshots):
#   rc 0  OLD is on a project's agents map and NEW is on none of a fresh record: RL_HUB is that project's key, as the record gives it (the hub page
#         `post project-agent-rename` takes); the rename asks stackshot to rename the entry
#   rc 2  nothing to rename, RL_WHY says why: NEW is already listed (the entry is there), OLD is on no project (a scratch pane has no entry), NEW is
#         exempt from the check (a sala-test-* or *-side-* name, SALA_AGENT_CHECK=off), or there is no stackshot on this box (the record is ABSENT, stat says no such
#         file or directory, AND no client.py: sala runs without it, docs/running-without-stackshot.md)
#   rc 1  the record cannot answer (missing with a client, a file or a parent directory that cannot be reached or read, another schema, stale, or a readable record
#         that could not be copied for the one snapshot): RL_WHY is the reason; the caller refuses, nothing renamed
#   rc 3  OLD is on the agents maps of two or more projects, so no one project is its entry's: RL_WHY names their keys; the caller refuses, nothing renamed
# A side session's rename (OLD a side session, NEW an agent name) is decided elsewhere (lib/rename.sh, rename_side_plan) and never comes here.
rename_record_plan() {
    local old=$1 new=$2 snap rc st why
    RL_HUB="" RL_WHY=""
    [ "${SALA_AGENT_CHECK:-on}" = off ] && { RL_WHY="SALA_AGENT_CHECK=off"; return 2; }
    case "$new" in sala-test-*|*-side-*) RL_WHY="'$new' is never checked (a test or side session name)"; return 2 ;; esac
    # no stackshot on this box = the record is ABSENT (stat says no such file or directory) AND there is no client. A record that exists but cannot be reached (a parent
    # directory that denies traversal, a file that cannot be read) is the record's own refusal, never "no stackshot": the pane rename must not go on over an entry it cannot see.
    local rf; record_file_r rf projects || true
    why=$(_record_stat "$rf"); st=$?
    if [ "$st" = 11 ]; then RL_WHY="the project record at $rf cannot be reached ($why)"; return 1; fi
    if [ "$st" = 10 ] && ! stackshot_client >/dev/null; then RL_WHY="no stackshot on this box (no project record, no client.py)"; return 2; fi
    # ONE copy of the record for both names: stackshot rewrites the file every few minutes, and two reads of it could straddle a rewrite
    # (OLD from one snapshot, NEW from the next) and plan a rename neither snapshot supports. A readable record that cannot be copied is no answer (the file is
    # never read twice instead); a record that cannot be read is read as it is, whose own refusal then gives the reason.
    if [ -r "$rf" ]; then   # stackshot's answer, else the file copy (record_file_r): the snapshot is pinned, so the two names are read from the one copy and stackshot is not asked again
        snap=$(mktemp "${TMPDIR:-/tmp}/sala-rename-record.XXXXXX" 2>/dev/null) || snap=""
        if [ -n "$snap" ] && cp -- "$rf" "$snap" 2>/dev/null; then
            SALA_RECORD_PIN=$snap _rename_record_plan_read "$old" "$new"; rc=$?
        else
            RL_WHY="could not take a snapshot of the project record"; rc=1
        fi
        [ -z "$snap" ] || rm -f -- "$snap"
    else
        _rename_record_plan_read "$old" "$new"; rc=$?
    fi
    return "$rc"
}
_rename_record_plan_read() {  # <OLD> <NEW> → rename_record_plan's answer from the record SALA_PROJECT_RECORD names (one file, so one snapshot)
    local old=$1 new=$2 o orc n nrc
    o=$(project_record_agent "" "$old" "" unique); orc=$?
    n=$(project_record_agent "" "$new"); nrc=$?
    if [ "$orc" = 1 ] || [ "$nrc" = 1 ]; then RL_WHY=$(_lastline "$([ "$orc" = 1 ] && echo "$o" || echo "$n")"); return 1; fi
    n=$(printf '%s\n' "$n" | sed -n 1p)   # line 1 only: "listed on <key>"
    o=$(printf '%s\n' "$o" | sed -n 1p)
    [ "$nrc" != 0 ] || { RL_WHY="'$new' is already on the agents map of ${n#listed on }"; return 2; }
    [ "$orc" != 4 ] || { RL_WHY="'$old' is on the agents maps of more than one project ($(printf '%s\n' "$o" | sed -n 1p | sed 's/^listed on //')): sala cannot tell which entry to rename"; return 3; }
    [ "$orc" = 0 ] || { RL_WHY="'$old' is on no project's agents map: there is no entry to rename"; return 2; }
    RL_HUB=${o#listed on }
    [ -n "$RL_HUB" ] && [ "$RL_HUB" != "$o" ] || { RL_HUB=""; RL_WHY="the project record gave no project key for '$old' ($o)"; return 1; }
    return 0
}
# sala_notify <message> — out-of-band word to the human (Slack, etc). Every unattended failure uses
# it: a driver that only writes its log is a failure nobody sees.
# Every post leaves through sala_send_post: each bare board#N becomes a link to its item (lib/boardlinks.sh, the one
# implementation the briefings' post_slack runs too; SALA_STACKSHOT_WEB unset: the text goes as it is).
_bl=${BASH_SOURCE[0]}; [[ $_bl == */* ]] || _bl=./$_bl; . "${_bl%/*}/boardlinks.sh"; . "${_bl%/*}/slacksafe.sh"; unset _bl   # beside this file, no process
# After the links, on the final text, every post also goes through sala_slack_safe_send (sala_slack_safe, lib/slacksafe.sh, the one implementation `sala dm` and the
# briefings' post_slack run too): a digit run between colons, as in "<link|session>:0:", would be drawn by Slack as an emoji code (a gray box).
# The message reaches the notify command only on its stdin, as data: the command string is the owner's config and nothing of the message
# is ever put into it. The command is bounded (SALA_NOTIFY_TIMEOUT s, 60 by default, killed 5 s later): a post that hangs must not hold
# the watch's tick, which also does the revives, the queue runs and the recycles.
# A post may name a Slack channel (`sala alert --channel`): the optional second argument reaches the command as SALA_NOTIFY_CHANNEL in its
# environment, for this one call; without one the variable is unset for the command, so sala's own posts never carry a channel.
sala_send_post() {   # <cmd> [<channel>]  — stdin, board ids linked, digit runs between colons made safe, into the notify command; its exit code (124 = it ran out of time)
    local ch="${2:-}"
    sala_board_links "${SALA_STACKSHOT_WEB:-}" | sala_slack_safe_send | {
        if [ -n "$ch" ]; then export SALA_NOTIFY_CHANNEL="$ch"; else unset SALA_NOTIFY_CHANNEL; fi
        timeout -k 5 "${SALA_NOTIFY_TIMEOUT:-60}" sh -c "$1"
    }
}
sala_notify_raw() {   # the message exactly as given (a formatted post that must start with its own header)
    local cmd="${SALA_NOTIFY_CMD:-${SALA_WATCH_NOTIFY_CMD:-}}"
    if [ -n "$cmd" ] && printf '%s\n' "$*" | sala_send_post "$cmd" >/dev/null 2>&1; then return 0; fi
    case "$*" in   # a warning, or the fleet provision report with a box not OK; good news is no alert
        "⚠"*|"🚨"*|"🛑"*|"*fleet provision*"*$'\n'"❌ "*|"*fleet provision*"*$'\n'"⚠"*) alert_unposted "$*" ;;
    esac
    return 0
}
# sala_post_destination — where sala's own posts go, in words, resolved from the config now (never a literal channel name): "Slack: the
# <app> app's DM" from the same BRIEFING_BOT_* mapping the post path reads (bot_destination in contrib/briefing/lib.sh, run in a
# subshell: nothing is sent), "Slack: not configured" when no notify command is set or no app is mapped, and a plain line when a
# notify command of the owner's own does the posting (sala cannot know where that one delivers).
sala_post_destination() {
    local cmd="${SALA_NOTIFY_CMD:-${SALA_WATCH_NOTIFY_CMD:-}}" lib="${SALA_ROOT:-}/contrib/briefing/lib.sh" d
    [ -n "$cmd" ] || { echo "Slack: not configured"; return 0; }
    case "$cmd" in
        *post-stdin.sh*) [ -r "$lib" ] && d=$(env -u SALA_NOTIFY_CHANNEL bash -c '. "$1" >/dev/null 2>&1; bot_destination' _ "$lib" 2>/dev/null) && [ -n "$d" ] && { echo "$d"; return 0; }
            echo "Slack: not configured" ;;
        *) echo "Slack: posted by the notify command (SALA_NOTIFY_CMD)" ;;
    esac
}
# sala_post <headline> [bullet…] — every Slack notice in one shape: line 1
# an emoji and a bold headline that says what happened, then one "    • " bullet per host or item — problems and
# anything that needs the owner first (the caller orders them), plain words, no raw ids or keys, no "; "-joined lists — and
# a path only on a last "Details: …" bullet. No "salamander (host):" prefix.
# A bullet that starts with "◦ " is a sub-bullet of the bullet before it (a box's leftover items), indented under it.
sala_post() { sala_notify_raw "$(sala_post_text "$@")"; }
sala_post_text() {   # <headline> [bullet…] → the post's text (sala_post sends it; `sala alert` sends it and keeps the exit code)
    local out="$1" b; shift
    for b in "$@"; do
        [ -n "$b" ] || continue
        case "$b" in Details:*) out="$out"$'\n'"$b";; "◦ "*) out="$out"$'\n'"        $b";; *) out="$out"$'\n'"    • $b";; esac
    done
    printf '%s\n' "$out"
}
sala_notify() { sala_post "$*"; }   # a caller not yet in the shape: at least no prefix

# ── registry ──────────────────────────────────────────────────────────────────
# registry_field <pid> <field> → value or empty
# A row the CLI writes is one flat JSON object. Read by python3 each time it was a 20 ms process start per call, thousands per
# test run, so the shell reads it itself when it can answer exactly as json.load would: a row with exactly one
# object (one `{`), the field named once, its value a string with no escape, an integer, true, false or null. Anything else
# (a nested object, a repeated name, an escape, a float) goes to python3 as before.
registry_field_r() {  # <var> <pid> <key> → the field in <var> (no subshell on the fast path); 1 for a registry row that cannot be read
    local f="$SALA_REG_DIR/$2.json" c="" k="${3:-}" b e t v re
    printf -v "$1" '%s' ""
    [ -r "$f" ] || return 1
    { IFS= read -r -d '' c < "$f"; } 2>/dev/null || :
    b=${c//[^\{]/}; e=${c//[^\}]/}
    # the whole content must be one complete object: a truncated row, trailing text or a top-level array is not one, and python3 answers those (empty)
    if [ "${#b}" = 1 ] && [ "${#e}" = 1 ] && [[ $c =~ ^[[:space:]]*\{.*\}[[:space:]]*$ ]] && [[ $k =~ ^[A-Za-z0-9_]+$ ]]; then
        t=${c//\"$k\"/}
        case $(( (${#c} - ${#t}) / (${#k} + 2) )) in
            0) return 0 ;;
            1) re='"'"$k"'"[[:space:]]*:[[:space:]]*("[^"\\]*"|-?(0|[1-9][0-9]*)|true|false|null)[[:space:]]*[,}]'
               if [[ $c =~ $re ]]; then
                   v=${BASH_REMATCH[1]}
                   case $v in \"*) printf -v "$1" '%s' "${v:1:${#v}-2}" ;; -0) printf -v "$1" '%s' 0 ;; *) printf -v "$1" '%s' "$v" ;; esac
                   return 0
               fi ;;
        esac
    fi
    v=$(python3 -c 'import json,sys
try:
    d=json.load(open(sys.argv[1])); v=d.get(sys.argv[2],"")
    print(v if isinstance(v,str) else json.dumps(v))
except Exception: pass' "$f" "$3" 2>/dev/null)
    printf -v "$1" '%s' "$v"
    return 0
}
registry_field() { local _rf; registry_field_r _rf "$@" || return 1; printf '%s\n' "$_rf"; }
# live_pane_for_uuid <uuid> → "pid tmux" of a LIVE process hosting it, or empty
live_pane_for_uuid() {
    local f pid sid
    for f in "$SALA_REG_DIR"/*.json; do
        [ -r "$f" ] || continue
        pid=${f##*/}; pid=${pid%.json}; case "$pid" in ''|*[!0-9]*) continue;; esac
        kill -0 "$pid" 2>/dev/null || continue
        sid=$(registry_field "$pid" sessionId)
        [ "$sid" = "$1" ] && { echo "$pid $(registry_field "$pid" tmux)"; return 0; }
    done
    return 1
}
# ── a pane parked on a background job (Wed Oct 28th 2026) ─────────────────────────────────────────────────────
# The CLI's "← for agents" view moves a session's conversation into a background job. Two registry rows then carry one name
# (CLI 2.1.312, a builder):
#   the PANE'S row   kind interactive, tmux "<session>:@w.%p", status always "shell" (the viewer), sessionId = the conversation as
#                    it stood BEFORE the move, parkedJobId = the job's short id (8 characters; older CLIs: the fork's whole uuid)
#   the JOB'S row    kind bg, no tmux, jobId = that id, sessionId = the job's conversation (the live one), status idle/busy/waiting
# The pane map still holds the old uuid and the viewer never reads idle, so a recycle skipped the pane for ever and a revive would
# have resumed the conversation as it stood before the move. These readers resolve the pane to its job; every user of a pane's
# conversation or idleness goes through them. The web app folds the two rows the same way (web/src/sala_web/sessions.py job_row).
# parked_job_r <var> <claude-pid> → the pane's parkedJobId in <var>; 1 (and empty) when the pane is not parked
parked_job_r() {
    local _pjv; registry_field_r _pjv "$2" parkedJobId
    if [ -n "$_pjv" ] && [ "$_pjv" != null ]; then printf -v "$1" "%s" "$_pjv"; return 0; fi
    printf -v "$1" '%s' ""; return 1
}
# parked_job_pid_r <var> <claude-pid> → the pid of the live process holding the job the pane is parked on: the registry row whose
# jobId is the pane's parkedJobId, else the row whose sessionId is it or starts with it (a short id; the older CLIs' whole uuid).
# 1 (and empty) when the pane is not parked or the job's process is gone. Never the pane's own row.
parked_job_pid_r() {
    local _job _f _p _v _alt=""
    printf -v "$1" '%s' ""
    parked_job_r _job "$2" || return 1
    for _f in "$SALA_REG_DIR"/*.json; do
        [ -r "$_f" ] || continue
        _p=${_f##*/}; _p=${_p%.json}; case "$_p" in ''|*[!0-9]*) continue;; esac
        [ "$_p" = "$2" ] && continue; kill -0 "$_p" 2>/dev/null || continue
        registry_field_r _v "$_p" jobId; [ "$_v" = "$_job" ] && { printf -v "$1" '%s' "$_p"; return 0; }
        if [ -z "$_alt" ]; then
            registry_field_r _v "$_p" sessionId
            if [ -n "$_v" ] && { [ "$_v" = "$_job" ] || { [ "${#_job}" -ge 8 ] && [ "${_v:0:${#_job}}" = "$_job" ]; }; }; then _alt=$_p; fi
        fi
    done
    [ -n "$_alt" ] || return 1
    printf -v "$1" '%s' "$_alt"
}
# registry_conv_r <var> <claude-pid> → the conversation the pane is in: its row's sessionId, or, for a parked pane, the job's
# (the live row's sessionId; with the job's process gone, the one transcript on disk that carries the job's id). Empty for a row
# that cannot be read. This is what a relaunch resumes, the pane map follows and a ready marker or a waiting flag is keyed by.
registry_conv_r() {
    local _own _jp _pj _t _h _n _u
    registry_field_r _own "$2" sessionId
    if parked_job_pid_r _jp "$2"; then registry_field_r _u "$_jp" sessionId; [ -n "$_u" ] && [ "$_u" != null ] && _own=$_u
    elif parked_job_r _pj "$2"; then
        _u=""; _n=0   # the job's process is gone: its transcript is still the conversation (a short id matches one file, or none)
        for _t in "$SALA_PROJECTS"/*/"$_pj"*.jsonl; do [ -e "$_t" ] || continue; _h=${_t##*/}; _h=${_h%.jsonl}; [ "$_h" = "$_u" ] || { _u=$_h; _n=$((_n+1)); }; done
        [ "$_n" = 1 ] && _own=$_u
    fi
    printf -v "$1" '%s' "$_own"
}
# the job's wait for its own end, and the pause after the Esc that leaves the viewer's list view (parked_close)
: "${SALA_PARKED_EXIT_WAIT:=20}" "${SALA_PARKED_ESC_WAIT:=3}"
# parked_close <pane> <viewer-claude-pid> <job-pid> → 0 the job ended and the pane is back at its shell; 4 the job is not idle now
# (it started a turn after the idle check); 1 a step failed, the reason on stdout. THE CHOICE: relaunching a parked pane
# RESUMES THE JOB'S CONVERSATION IN THE PANE, as an ordinary session, the job ended first, never a second viewer (no CLI verb
# re-attaches a viewer to a job by id; and a transcript has one writer, so the job must be gone before anyone resumes it). It is
# the steps `sala unpark` takes, verified once on 2.1.282: SIGTERM the job's process and its bg-pty-host (a bg session ignores
# /exit; its transcript is flushed per turn, and the job is idle), Esc (the viewer notices the ended job and stays in its list
# view), then Ctrl-C twice (the list view's own quit) until the pane is a shell. Reversible: the conversation is whole in its
# transcript, and "← for agents" parks it again.
parked_close() {
    local pane="$1" jpid="$3" hpid i
    is_idle "$jpid" || return 4
    hpid=$(proc_ppid "$jpid")
    kill -TERM "$jpid" 2>/dev/null
    for ((i=0; i<SALA_PARKED_EXIT_WAIT*2; i++)); do proc_alive "$jpid" || break; _nap 0.5; done
    proc_alive "$jpid" && { echo "the background job (pid $jpid) did not end within ${SALA_PARKED_EXIT_WAIT}s — not forced"; return 1; }
    if [ -n "$hpid" ] && proc_args "$hpid" | grep -q -- '--bg-pty-host'; then kill -TERM "$hpid" 2>/dev/null; _nap 1; fi
    unmode "$pane"; tmux send-keys -t "$pane" Escape; _nap "$SALA_PARKED_ESC_WAIT"
    for ((i=0; i<3; i++)); do
        tmux send-keys -t "$pane" C-c; _nap 0.7; tmux send-keys -t "$pane" C-c
        wait_for "$pane" shell 10 && break
    done
    wait_for "$pane" shell 5 || { echo "the pane did not return to a shell after the job ended — screen: $(tmux capture-pane -p -t "$pane" 2>/dev/null | grep -v '^ *$' | tail -2 | tr '\n' ' ')"; return 1; }
    return 0
}
# _nul_read <file> → the NUL-separated fields of the file in the array _NUL (/proc/<pid>/cmdline and environ), read by the shell.
# mapfile -d is bash 4.4; older shells read the fields in a loop. Expand it as ${_NUL[@]+"${_NUL[@]}"} (empty, set -u).
if (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4) )); then
    _nul_read() { _NUL=(); { mapfile -d '' -t _NUL < "$1"; } 2>/dev/null || :; }
else
    _nul_read() { _NUL=(); local _x; { while IFS= read -r -d '' _x || [ -n "$_x" ]; do _NUL+=("$_x"); done < "$1"; } 2>/dev/null || :; }
fi
# is_rc_child <pid> — a Remote Control server child (`--print --sdk-url …`), not a pane
_args_has() {  # <pid> <text> → 0 when the process's command line holds the text (Linux: /proc/<pid>/cmdline read by the shell; elsewhere ps)
    if [ -r /proc/self/stat ]; then _nul_read "/proc/$1/cmdline"; [[ "${_NUL[*]-}" == *"$2"* ]]; return; fi
    proc_args "$1" | grep -q -- "$2"
}
is_rc_child() { _args_has "$1" '--sdk-url'; }
is_rc_server() { _args_has "$1" ' remote-control'; }

# rc_served → one TSV line per session the Remote Control server serves (registry rows on its tmux session, pid alive):
# sessionId \t status \t web id \t version \t first user message (60 chars). Served sessions are the server's
# `--print --sdk-url` children, not panes; the server re-dispatches them itself when it relaunches (same web id,
# its new binary) — revive verifies and reports them.
rc_served() {
    REG="$SALA_REG_DIR" PROJ="$SALA_PROJECTS" python3 - "$SALA_RC_SESSION" <<'PYRC'
import json, sys, os, glob
for f in glob.glob(os.path.join(os.environ["REG"], "*.json")):
    try: d = json.load(open(f))
    except Exception: continue
    pid = os.path.basename(f)[:-5]
    try: os.kill(int(pid), 0)
    except PermissionError: pass
    except Exception: continue
    if not str(d.get("tmux", "")).startswith(sys.argv[1] + ":"): continue
    sid = d.get("sessionId", ""); first = ""
    if not sid: continue
    try:
        hits = glob.glob(os.path.join(os.environ["PROJ"], "*", sid + ".jsonl"))
        for line in open(max(hits, key=os.path.getmtime)):
            r = json.loads(line)
            if r.get("type") == "user" and not r.get("isMeta"):
                c = r["message"]["content"]; first = c if isinstance(c, str) else next((x.get("text", "") for x in c if x.get("type") == "text"), "")
                break
    except Exception: pass
    first = " ".join(first.split())[:60]
    print("\t".join([sid, str(d.get("status") or "?"), str(d.get("bridgeSessionId") or ""), str(d.get("version") or "?"), first]))
PYRC
}
# rc_served_snapshot — remember the served set, so a boot can tell which ones came back
SALA_RC_SERVED="$SALA_LOG_DIR/salamander-rc-served.tsv"
rc_served_snapshot() { local out; out=$(rc_served 2>/dev/null) || return 0; [ -n "$out" ] || { tmux has-session -t "=$SALA_RC_SESSION" 2>/dev/null && : > "$SALA_RC_SERVED"; return 0; }; printf '%s\n' "$out" > "$SALA_RC_SERVED"; }

# ── transcripts ───────────────────────────────────────────────────────────────
# slug_for_cwd <dir> → Claude Code's project-dir slug
slug_for_cwd() { local _s=$1; printf '%s\n' "${_s//[\/.]/-}"; }
# transcript_for_uuid <uuid> → path of the transcript (newest if several slugs hold one)
transcript_for_uuid() { local f best=""; for f in "$SALA_PROJECTS"/*/"$1.jsonl"; do [ -e "$f" ] || continue; { [ -z "$best" ] || [ "$f" -nt "$best" ]; } && best=$f; done; [ -z "$best" ] || printf '%s\n' "$best"; }   # the newest by mtime, as ls -t | head -1 (two processes fewer)
# transcript_dir <uuid> <cwd> → the folder under SALA_PROJECTS that holds the conversation's transcript and its subagents': <cwd>'s own when
# the transcript is there or nowhere, else the one it is in (a conversation resumed from another folder keeps writing where it started)
transcript_dir() {
    local d t
    d="$SALA_PROJECTS/$(slug_for_cwd "$2")"
    if [ ! -e "$d/$1.jsonl" ]; then t=$(transcript_for_uuid "$1"); [ -z "$t" ] || d=${t%/*}; fi
    printf '%s\n' "$d"
}
# session_scratch_dirs <pid> <uuid> → dirs whose recent writes mean "background work in flight"
session_scratch_dirs() {
    local cwd slug; cwd=$(proc_cwd "$1") || return 0; [ -n "$cwd" ] || return 0
    slug=$(slug_for_cwd "$cwd")
    echo "/tmp/claude-$EUID/$slug/$2/tasks"
    echo "$(transcript_dir "$2" "$cwd")/$2/subagents"
}

# effort_for_uuid <uuid> → the effort to pass on --resume, or empty.
# `claude --resume` restores the MODEL but NOT the effort (falls back to settings.json
# effortLevel; verified on a real CLI). A revived session must come back on what it was on, so
# read it off the transcript's per-turn `effort` field and pass --effort explicitly. Reads the
# tail only (files reach tens of MB); a format change degrades to "no --effort", never fails.
# A skill with its own model/effort pin runs ONE turn on that pair; if it is the last turn
# before a relaunch its effort must not become the session default — so take the
# last turn whose model is the session's prevailing model and which no skill attributed.
#
# model_family_for_uuid <uuid> → the conversation's model FAMILY to pass as --model on --resume (opus, sonnet, haiku,
# fable), or empty. Why (Tue Oct 13th 2026): `claude --resume` keeps a model the conversation pinned with /model as a full
# id (claude-opus-5), so a relaunch never moves a pane off an old version: several panes stayed on claude-opus-5 after the lane
# moves that day. The family rule: take message.model of the newest assistant record that
# is not "<synthetic>" (the CLI's own notices), not an API error (isApiErrorMessage) and not a skill's own pinned turn
# (attributionSkill, as for the effort above), and map it by prefix: claude-opus-* / opus* → opus, claude-sonnet-* →
# sonnet, claude-haiku-* → haiku, claude-fable-* → fable. The alias resolves to the family's latest version, so an old
# version pin moves up while a family picked on purpose stays (a sonnet pane stays sonnet). Unknown or unreadable → empty,
# and the line carries no --model (the line as before).
#
# _resume_flags_for_uuid <uuid> → "<effort>\t<family>", both from ONE bounded read of the transcript's tail.
_resume_flags_for_uuid() {
    local t; t=$(transcript_for_uuid "$1")
    [ -n "$t" ] && [ -r "$t" ] || { printf '\t\n'; return 0; }
    tail -c 2000000 "$t" 2>/dev/null | python3 -c '
import io,json,sys,collections
# tail -c can slice mid-UTF-8; strict decoding would drop --effort for any non-ASCII transcript
turns=[]; model=None
for line in io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace"):
    line=line.strip()
    if not line or "\"assistant\"" not in line: continue
    try: r=json.loads(line)
    except Exception: continue
    if not isinstance(r,dict) or r.get("type")!="assistant": continue
    m=(r.get("message") or {}).get("model")
    skill=bool(r.get("attributionSkill"))
    if isinstance(r.get("effort"),str):
        turns.append((m, r["effort"], skill))
    if isinstance(m,str) and m and m!="<synthetic>" and not r.get("isApiErrorMessage") and not skill:
        model=m
eff=""
if turns:
    main=collections.Counter(m for m,_,_ in turns[-60:] if m).most_common(1)
    main=main[0][0] if main else None
    for m,e,skill in reversed(turns):
        if (main is None or m==main) and not skill: eff=e; break
    if not eff: eff=turns[-1][1]
fam=""
if model:
    for pre,f in (("claude-opus-","opus"),("opus","opus"),("claude-sonnet-","sonnet"),("claude-haiku-","haiku"),("claude-fable-","fable")):
        if model.startswith(pre): fam=f; break
print(eff+"\t"+fam)' 2>/dev/null || printf '\t\n'
}
effort_for_uuid() { _resume_flags_for_uuid "$1" | cut -f1; }
model_family_for_uuid() { _resume_flags_for_uuid "$1" | cut -f2; }

# drafts_queued → 0 when at least one Claude-drafted feedback draft is queued on this machine (the queue
# is machine-wide, not per session). Lets `feedback drain` skip opening /feedback in the panes that have
# nothing to send — every open leaves a "/feedback" turn in that session's transcript.
drafts_queued() {  # [uuid] → 0 when a queued draft exists (for that conversation only, when given: drafts carry source_session_id)
    local f
    for f in "$SALA_DRAFTS_DIR"/*.json; do
        [ -r "$f" ] || continue
        grep -q '"status" *: *"queued"' "$f" 2>/dev/null || continue
        [ -z "${1:-}" ] && return 0
        grep -q "\"source_session_id\" *: *\"$1\"" "$f" 2>/dev/null && return 0
    done
    return 1
}
# bridge_for_uuid <uuid> → the claude.ai session id this conversation is bridged to: the registry field
# when set, else the last `remote_session_change` record in the transcript (the registry field is not
# rewritten when a relaunched pane RE-attaches its bridge, so it reads null exactly after a recycle).
bridge_for_uuid() {
    local t; t=$(transcript_for_uuid "$1"); [ -n "$t" ] || return 1
    # whole file, not a tail: the record is written when the bridge is (re)established, which can be megabytes
    # back in a long transcript (one session's last record once sat 5 MB+ before the end → guard blind)
    grep -o '"type":"remote_session_change","url":"https://claude.ai/code/[A-Za-z0-9_]*' "$t" 2>/dev/null | tail -1 | sed 's#.*/##'
}
# live_pane_for_bridge <session_…|cse_…> → "name tmux" of a LIVE pane bridged to that claude.ai session
live_pane_for_bridge() {
    local key="${1#*_}" f pid b sid
    for f in "$SALA_REG_DIR"/*.json; do
        [ -r "$f" ] || continue; pid=${f##*/}; pid=${pid%.json}; case "$pid" in ''|*[!0-9]*) continue;; esac
        kill -0 "$pid" 2>/dev/null || continue
        [ -n "$(registry_field "$pid" tmux)" ] || continue
        is_rc_child "$pid" && continue
        b=$(registry_field "$pid" bridgeSessionId); [ -n "$b" ] && [ "$b" != null ] || { sid=$(registry_field "$pid" sessionId); b=$(bridge_for_uuid "$sid"); }
        [ -n "$b" ] && [ "${b#*_}" = "$key" ] && { echo "$(registry_field "$pid" name) $(registry_field "$pid" tmux)"; return 0; }
    done
    return 1
}
# ── processes ─────────────────────────────────────────────────────────────────
# Portable process inspection (Linux + macOS). ps/lsof only; /proc is never read outside here.
proc_alive() { kill -0 "$1" 2>/dev/null; }
proc_ppid()  {
    [ -n "${1:-}" ] || return 0   # no pid: nothing (an empty one made /proc//stat = /proc/stat, the machine's cpu line, answer for it)
    if [ -r /proc/self/stat ]; then   # read from /proc by the shell; ps and tr where there is no /proc
        local line s p; { read -r line < "/proc/$1/stat"; } 2>/dev/null || return 0
        line=${line##*) }; read -r s p _ <<< "$line"; printf '%s\n' "$p"; return 0
    fi
    ps -o ppid= -p "$1" 2>/dev/null | tr -d ' '
}
proc_args()  { ps -o args= -ww -p "$1" 2>/dev/null; }            # full command line, one line
proc_etime() {  # seconds since the process started ([[dd-]hh:]mm:ss → s)
    if [ -r /proc/self/stat ] && [ -r /proc/uptime ]; then   # the uptime less the start tick (stat field 22, 100 ticks a second), read by the shell
        local line up _u st; { read -r line < "/proc/$1/stat"; } 2>/dev/null || { echo 0; return; }
        read -r up _u < /proc/uptime; up=${up%%.*}
        line=${line##*) }; read -r -a st <<< "$line"
        [[ ${st[19]:-} =~ ^[0-9]+$ ]] && [[ $up =~ ^[0-9]+$ ]] || { echo 0; return; }
        echo $(( up > st[19] / 100 ? up - st[19] / 100 : 0 )); return
    fi
    local e; e=$(ps -o etime= -p "$1" 2>/dev/null | tr -d ' '); [ -n "$e" ] || { echo 0; return; }
    local d=0 h=0 m=0 sec=0
    case "$e" in *-*) d=${e%%-*}; e=${e#*-};; esac
    case "$e" in *:*:*) h=${e%%:*}; e=${e#*:};; esac
    m=${e%%:*}; sec=${e#*:}
    echo $(( (10#$d*24 + 10#$h)*3600 + 10#$m*60 + 10#$sec ))
}
proc_cwd() {  # working directory of a process (Linux: /proc; macOS: lsof)
    [ -n "${1:-}" ] || return 1   # no pid: lsof -p "" lists every process and the first line would answer (a pid whose readlink is denied lists "(readlink: Permission denied)")
    if [ -e "/proc/$1/cwd" ]; then readlink "/proc/$1/cwd" 2>/dev/null; return; fi
    command -v lsof >/dev/null 2>&1 || return 1
    lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1
}
proc_exe() {  # path of the running executable (Linux: /proc; macOS: lsof txt = the binary itself)
    [ -n "${1:-}" ] || return 1   # no pid: as proc_cwd
    if [ -e "/proc/$1/exe" ]; then readlink "/proc/$1/exe" 2>/dev/null; return; fi
    command -v lsof >/dev/null 2>&1 || return 1
    lsof -a -p "$1" -d txt -Fn 2>/dev/null | sed -n 's/^n//p' | head -1
}
proc_table() { ps -axo pid=,ppid= 2>/dev/null; }                   # "pid ppid" for every process
# proc_version <claude-pid> → the CLI version that process runs: the registry says so for a pane
# session; otherwise the basename of the executable (versions live at …/claude/versions/<ver>)
proc_version() { local v; v=$(registry_field "$1" version); [ -n "$v" ] && [ "$v" != null ] && { echo "$v"; return; }; basename "$(proc_exe "$1")" 2>/dev/null; }
# stale_panes <version> → the name of every pane session (spawn --list) whose claude runs another version, one a line:
# what a relaunch without --force would move. update.sh counts them after its CLI update; watch's idle-gated relaunch
# (auto_relaunch) asks the same question of the installed CLI. A SALA_NO_RELAUNCH session is never one (below).
stale_panes() {
    local s; "$SALA_BIN" spawn --list 2>/dev/null | awk -v v="$1" 'NR>1 && $2 ~ /^[0-9]/ && $2 != v {print $1}' \
        | while IFS= read -r s; do no_relaunch "$s" || ! name_start_ok "$s" || printf '%s\n' "$s"; done
}
# NOT RELAUNCHED (until the lane verb records each pane's lane): a tmux session named in
# SALA_NO_RELAUNCH is managed outside sala (a session launched by hand with its own API key; sala's own
# launch line would bring it back on the default login without that key). Every path that relaunches or restores panes leaves
# it alone and says so: the revive sweep (recycle, the boot hook, `revive --all`), `revive --only`/`--self`, the recycle
# driver's own pane, the retry workers, watch's deferred relaunch and auto-relaunch (stale_panes), compare-and-restore,
# `sala restore` and the reboot's boot-half check. Such a pane is excluded, not pending: never in a set's count, its
# outstanding panes, a skipped list or the post-recycle hook's `skipped`. retire, rename, map and list keep working on it.
# THE SHELL SESSION: the web UI's shell drawer runs a plain login bash in the tmux session SALA_SHELL_SESSION
# (default sala-shell). It is not a Claude pane and no sala verb brings it back: the web app makes it on demand. is_shell_session
# names it once; no_relaunch treats it as managed outside sala (so revive, restore, the lane move, watch's deferred relaunch
# and the reboot leave it alone), the revive sweep drops it without a summary row, `spawn --list` and the lane lists leave it
# out, and `adopt` refuses it.
is_shell_session() { [ -n "$1" ] && [ "$1" = "${SALA_SHELL_SESSION:-}" ]; }   # <tmux session>
no_relaunch() { [ -n "$1" ] || return 1; is_shell_session "$1" && return 0; case " ${SALA_NO_RELAUNCH//[$'\t\n']/ } " in *" $1 "*) return 0;; esac; is_sleeping "$1"; }   # <tmux session> (a sleeping session counts: its claude ended on purpose, THE SLEEPING SESSIONS below)
# no_relaunch_fix <tmux session> <advice for a session in SALA_NO_RELAUNCH>: the closing words of a refusal. The shell session is not
# in SALA_NO_RELAUNCH (it is sala's own), so "take it out of SALA_NO_RELAUNCH" would send the reader to a list it is not on.
no_relaunch_fix() { if is_shell_session "$1"; then echo "it is sala's own shell session (SALA_SHELL_SESSION), not a Claude session"; elif is_sleeping "$1"; then echo "it is sleeping: its claude ended on purpose, so there is nothing to relaunch"; else echo "$2"; fi; }   # <tmux session> <advice>
no_relaunch_line() { if is_shell_session "$1"; then echo "$1: not relaunched — the web UI's shell, not a Claude session"; elif is_sleeping "$1"; then sleeping_line "$1"; else echo "$1: not relaunched — SALA_NO_RELAUNCH (managed outside sala)"; fi; }   # <tmux session>
# THE SLEEPING SESSIONS (stage 1: the predicate and every exclusion; nothing yet puts a session to sleep or wakes one, a marker is made by hand).
# A session that has been idle a long time may SLEEP: its claude process ends, its tmux session and its pane-map row stay, and a later wake
# resumes the conversation by its id. The record is one marker file per conversation, $SALA_SLEEP_DIR/<conversation uuid>, holding one line,
# `<ISO-Z time> <name>`. It is NOT a column of the pane map (the map's four columns are read by readers outside this repo), and no file
# sala publishes (the heartbeat's sessions.json, session-registry.json, machine.json) carries it. is_sleeping resolves a tmux session
# name, or a session name, to its pane-map conversation id and asks for the marker. no_relaunch is true for a sleeping session, so every
# path that revives, restores, relaunches, moves a lane or a model, fails or counts a pane leaves it alone without a summary row
# (the call sites of no_relaunch); the few places where "left alone" is wrong for a sleeper (retire, rename, forget-row, the bare-pane
# heal's state, lane and model rows that are only written, the plan lines) ask is_sleeping themselves.
# SALA_SLEEP_DIR: the knob, so a test uses a private directory. SALA_SLEEP_AFTER: the idle age at which sleep_ready (lib/wrapup.sh) says yes.
: "${SALA_SLEEP_DIR:=$SALA_STATE_DIR/sleeping}"
: "${SALA_SLEEP_AFTER:=3600}"
# sleep.log, beside lanes.log and models.log: one tab-separated line per sleep and per wake (time, sleep|wake, session, the reason if one was given, who), 1 MB x 2.
# The reason is the queue marker's (SALA_OP_REASON: its --why, else its --item, else the owner's words); who is the asking session (SALA_OP_FROM), else lock_who.
SALA_SLEEP_LOG="$SALA_STATE_DIR/sleep.log"
sleep_log() {  # <sleep|wake> <session> → one line in sleep.log; never fails the caller
    local why="${SALA_OP_REASON:-}" who="${SALA_OP_FROM:-}"
    why=${why//[[:cntrl:]]/ }; why=${why:0:120}; [ -n "$who" ] || who=$(lock_who 2>/dev/null)   # every control character (tab, CR, newline, ESC) is a space
    mkdir -p "$SALA_STATE_DIR" 2>/dev/null
    who=${who//[[:cntrl:]]/ }; local sess=${2//[[:cntrl:]]/ }
    [ "$(stat -c %s "$SALA_SLEEP_LOG" 2>/dev/null || echo 0)" -lt 1048576 ] || mv -f "$SALA_SLEEP_LOG" "$SALA_SLEEP_LOG.1" 2>/dev/null
    { ( umask 077; printf '%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$1" "$sess" "$why" "$who" >> "$SALA_SLEEP_LOG" ); } 2>/dev/null || true
}
# The watch's two sleep passes (lib/wrapup.sh sleep_tick, wake_tick). SALA_IDLE_SLEEP: OFF by default, on|1|yes|true turns the idle sleep tick on (the wake tick
# below is always on). The tick sleeps INACTIVE PROJECTS, never one session: SALA_SLEEP_QUIET is how long a project must have had no external anchor notice and no
# input from its owner (2 days); SALA_SLEEP_PER_TICK is the number of PROJECTS put to sleep per watch run; SALA_SLEEP_AFTER is the settle time each session of
# the project must have been idle, and the time a woken session is left alone. SALA_ACTIVITY_CMD: the command that prints the projects' last activity
# (stackshot's `client.py project-activity --json`; unset = that client when this box has one). SALA_SLEEP_PIN_DIR: one file per project held off the tick.
# SALA_WAKE_PER_RUN: sleepers woken per run for a waiting message line.
: "${SALA_IDLE_SLEEP:=off}" "${SALA_SLEEP_PER_TICK:=1}" "${SALA_WAKE_PER_RUN:=5}" "${SALA_SLEEP_RETRY:=1800}" "${SALA_WAKE_RETRY:=600}" "${SALA_SLEEP_QUIET:=172800}"
# SALA_SLEEP_ASKER_WAIT: seconds the queue's runner waits, for a sleep the owner asked for in words (lib/sleep.sh, THE ASKED SLEEP), for the ASKING session to end the turn that queued
# it, before the sleep is refused (the way SALA_MODEL_INPLACE_ASKER_WAIT waits for the asker of a model switch).
: "${SALA_SLEEP_ASKER_WAIT:=90}"
# THE SLEEP OF IDLE BACK AGENTS (lib/wrapup.sh, agent_sleep_tick): a background agent of a project that has rested SALA_AGENT_SLEEP_AFTER seconds (12 h) falls asleep by itself and wakes into the same
# conversation when a message line waits for it (wake_tick). SALA_AGENT_SLEEP: OFF by default (on|1|yes|true turns it on). SALA_AGENT_SLEEP_PER_TICK: agents put to sleep per watch run (0 = none).
# SALA_AGENT_SLEEP_QUIET: seconds a woken agent is left alone. SALA_AGENT_SLEEP_RETRY: seconds before an agent whose sleep was refused or failed is asked again. It supersedes the whole-project tick for back agents.
: "${SALA_AGENT_SLEEP:=off}" "${SALA_AGENT_SLEEP_AFTER:=43200}" "${SALA_AGENT_SLEEP_PER_TICK:=1}" "${SALA_AGENT_SLEEP_QUIET:=3600}" "${SALA_AGENT_SLEEP_RETRY:=1800}"
: "${SALA_ACTIVITY_CMD:=}" "${SALA_ACTIVITY_TIMEOUT:=30}"
: "${SALA_SLEEP_PIN_DIR:=$SALA_SLEEP_DIR.pins}"
_sleep_uuid_ok() { [[ ${1:-} =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; }   # a marker's file name: one path component, never a path (no slash, no leading dot)
# sleeping_uuid_r <var> <session or name> → (the var is not one of its own locals: _su _by _l _r _s _u _n t) the conversation id of the pane-map row whose tmux session (else whose name) is that, in <var>; 1 when the map has none
sleeping_uuid_r() {
    local _su="" _by="" _l _r _s _u _n t=$'\t'   # the row is cut at its tabs by hand: `read` with a tab in IFS folds an empty name away
    printf -v "$1" %s ""
    [ -n "${2:-}" ] && [ -r "$SALA_SIDECAR" ] || return 1
    { while IFS= read -r _l || [ -n "$_l" ]; do
          [[ $_l == *"$t"* ]] || continue
          _s=${_l%%"$t"*}; _r=${_l#*"$t"}; _u=${_r%%"$t"*}; _n=""
          [[ $_r == *"$t"* ]] && { _r=${_r#*"$t"}; _n=${_r%%"$t"*}; }
          [ "$_s" = "$2" ] && { _su=$_u; break; }
          [ -n "$_by" ] || { [ -n "$_n" ] && [ "$_n" = "$2" ] && _by=$_u; }
      done < "$SALA_SIDECAR"; } 2>/dev/null
    [ -n "$_su" ] || _su=$_by
    [ -n "$_su" ] || return 1
    printf -v "$1" %s "$_su"
}
is_sleeping() {  # <tmux session or name> → 0 when its conversation has a marker. Cheap when nothing sleeps (no marker, no map read)
    [ -n "${1:-}" ] && [ -d "$SALA_SLEEP_DIR" ] || return 1
    compgen -G "$SALA_SLEEP_DIR/*" >/dev/null 2>&1 || return 1
    local _sid; sleeping_uuid_r _sid "$1" && _sleep_uuid_ok "$_sid" && [ -f "$SALA_SLEEP_DIR/$_sid" ]
}
sleeping_mark() {  # <conversation uuid> <name> → writes the marker (one line, `<ISO-Z time> <name>`), atomically; the stage that puts a session to sleep calls it
    _sleep_uuid_ok "${1:-}" || { echo "sleeping_mark: '${1:-}' is not a conversation id" >&2; return 1; }
    local tmp t; mkdir -p "$SALA_SLEEP_DIR" 2>/dev/null || return 1
    tmp=$(mktemp "$SALA_SLEEP_DIR/.mark.XXXXXX") || return 1
    t=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    printf '%s %s\n' "$t" "${2:-}" > "$tmp" && mv -f "$tmp" "$SALA_SLEEP_DIR/$1" || { rm -f "$tmp"; return 1; }
}
sleeping_clear() {  # <conversation uuid> → removes the marker (none: nothing to do)
    _sleep_uuid_ok "${1:-}" || return 0
    rm -f "$SALA_SLEEP_DIR/$1" "$SALA_SLEEP_DIR.moving/$1" 2>/dev/null; return 0
}
# THE MOVE MARK, $SALA_SLEEP_DIR.moving/<uuid> (the VM's name): a sleeper on its way into a VM, or gone there. The watch
# never wakes it for a waiting line, so the line waits. sala-web sends nothing it holds on to the VM: it keeps the message
# and shows it as not sent, to be cancelled. A wake by hand takes the mark off with the marker (sleeping_clear).
sleeping_moving_mark() {  # <conversation uuid> <vm>
    _sleep_uuid_ok "${1:-}" || return 1
    mkdir -p "$SALA_SLEEP_DIR.moving" 2>/dev/null && printf '%s\n' "${2:-}" > "$SALA_SLEEP_DIR.moving/$1"
}
sleeping_moving() { _sleep_uuid_ok "${1:-}" && [ -f "$SALA_SLEEP_DIR.moving/$1" ]; }
sleeping_rename() {  # <conversation uuid> <new name> → the marker keeps its time and takes the new name (a rename of a sleeping session); no marker: nothing to do
    _sleep_uuid_ok "${1:-}" && [ -f "$SALA_SLEEP_DIR/$1" ] || return 0
    local t="" n tmp; read -r t n < "$SALA_SLEEP_DIR/$1" 2>/dev/null || true
    tmp=$(mktemp "$SALA_SLEEP_DIR/.mark.XXXXXX") || return 1
    printf '%s %s\n' "$t" "${2:-}" > "$tmp" && mv -f "$tmp" "$SALA_SLEEP_DIR/$1" || { rm -f "$tmp"; return 1; }
}
sleeping_list() {  # → one line per marker: `<uuid> TAB <time> TAB <name>`
    local f u t n
    for f in "$SALA_SLEEP_DIR"/*; do
        [ -f "$f" ] || continue; u=${f##*/}; _sleep_uuid_ok "$u" || continue
        t=""; n=""; read -r t n < "$f" 2>/dev/null || true
        printf '%s\t%s\t%s\n' "$u" "$t" "$n"
    done
}
# THE WAKE STAMP: a woken session reads active for SALA_SLEEP_AFTER, whatever its registry row says. `sala wake` writes the epoch second of the wake to
# $SALA_SLEEP_DIR.woke/<conversation uuid> (a folder beside the marker folder, not in it: the marker folder holds markers only); the idle sleep tick
# (sleep_candidates, lib/wrapup.sh) never puts a session to sleep again inside that time. Stamps older than SALA_SLEEP_AFTER are dropped at the next wake.
sleeping_woke_mark() {  # <conversation uuid> → writes the stamp; best effort (a stamp that cannot be written only costs a session its protection)
    _sleep_uuid_ok "${1:-}" || return 0
    local d="$SALA_SLEEP_DIR.woke" now; mkdir -p "$d" 2>/dev/null || return 0
    find "$d" -maxdepth 1 -type f -mmin "+$(( ${SALA_SLEEP_AFTER:-3600} / 60 + 1 ))" -delete 2>/dev/null
    _now_r now; printf '%s\n' "$now" > "$d/$1.tmp.$" 2>/dev/null && mv -f "$d/$1.tmp.$" "$d/$1" 2>/dev/null || rm -f "$d/$1.tmp.$" 2>/dev/null
    return 0
}
sleeping_woke_age_r() {  # <var> <conversation uuid> → seconds since its wake in <var>; 1 (var empty) when it has no stamp
    printf -v "$1" %s ""
    _sleep_uuid_ok "${2:-}" && [ -r "$SALA_SLEEP_DIR.woke/$2" ] || return 1
    local _w="" _n; read -r _w < "$SALA_SLEEP_DIR.woke/$2" 2>/dev/null || true
    [[ $_w =~ ^[0-9]+$ ]] || return 1
    _now_r _n; printf -v "$1" %s $(( _n - _w ))
}
sleeping_line() { echo "$1: sleeping — its claude ended on purpose and its pane stays; not resumed, not relaunched, not counted"; }   # <tmux session>
# is_under <pid> <root-pid> → 0 when root is an ancestor of (or is) pid
is_under() {
    local q="$1"
    while [ -n "$q" ] && [ "$q" != 1 ] && [ "$q" != 0 ]; do
        [ "$q" = "$2" ] && return 0
        q=$(proc_ppid "$q")
    done
    return 1
}
# claude_pid_under <root-pid> → pid of the pane's own `claude` process: the one nearest that root (the root itself or below a shell; _own_claude_under)
# pids_under <root-pid> <pid>… → those pids (in the order given) that root is an ancestor of (or is): is_under for many
# pids against ONE process-table snapshot. claude_pid_under used to walk each `pgrep -x claude` pid up with one `ps` per
# step; with many claude processes on a machine that was hundreds of ps calls, 5–20 s a lookup.
pids_under() {
    local root="$1"; shift; [ $# -gt 0 ] || return 1
    if [ -r /proc/self/stat ]; then
        # the same walk read from /proc by the shell (it was a ps and an awk per call, and this is asked for every pane of every sweep)
        local w q d line hit=1
        for w in "$@"; do
            q=$w; d=0
            while [ -n "$q" ] && [ "$q" != 1 ] && [ "$q" != 0 ] && [ "$d" -lt 4096 ]; do
                if [ "$q" = "$root" ]; then printf '%s\n' "$w" 2>/dev/null; hit=0; break; fi   # (silent when the reader has left)
                line=""; { read -r line < "/proc/$q/stat"; } 2>/dev/null || break
                line=${line##*) }; q=""; read -r _ q _ <<< "$line"   # "<state> <ppid> …" after the command name
                d=$((d + 1))
            done
        done
        return $hit
    fi
    proc_table | awk -v root="$root" -v want="$*" '{ pp[$1] = $2 }
        END { n = split(want, w, " "); hit = 1
              for (i = 1; i <= n; i++) { q = w[i]; d = 0
                  while (q != "" && q != 1 && q != 0 && d < 4096) { if (q == root) { print w[i]; hit = 0; break }; q = pp[q]; d++ } }
              exit hit }'
}
# _claude_pids_r <var> → the pids of the processes named claude (pgrep -x claude), one per line, ascending, in <var>; 1 when there are none.
# Read from /proc by the shell where there is one (a pgrep per lookup, and the sweeps ask for every pane).
_claude_pids_r() {
    local _d _c _p _i _o="" _hit=1
    local -a _a=() _s=()
    if [ ! -r /proc/self/stat ]; then _o=$(pgrep -x claude 2>/dev/null) && _hit=0; printf -v "$1" '%s' "$_o"; return $_hit; fi
    for _d in /proc/[0-9]*; do _c=""; { read -r _c < "$_d/comm"; } 2>/dev/null || continue; [ "$_c" = claude ] && _a+=("${_d#/proc/}"); done
    for _p in ${_a[@]+"${_a[@]}"}; do
        _i=${#_s[@]}
        while [ "$_i" -gt 0 ] && [ "${_s[_i-1]}" -gt "$_p" ]; do _s[_i]=${_s[_i-1]}; _i=$((_i - 1)); done
        _s[_i]=$_p
    done
    for _p in ${_s[@]+"${_s[@]}"}; do _o+="$_p"$'\n'; _hit=0; done
    printf -v "$1" '%s' "${_o%$'\n'}"; return $_hit
}
claude_pid_under() {
    local pids; _claude_pids_r pids || return 1
    _own_claude_under "$1" $pids
}
# _own_claude_under <root-pid> <claude pid>… → THE PANE'S OWN claude: of those pids under root, the one the fewest parent steps from it
# (root itself, when it is one of them, before any other). So a claude that a claude started (a fork before its exec, a nested `claude -p`) is never chosen over its
# parent, whatever its number: pids wrap, so a younger one can be the lowest. Two at the same depth: the one whose process started first
# (/proc/<pid>/stat's start time), then the lower pid (the only tie rule where there is no /proc).
_own_claude_under() {
    local root="$1"; shift; [ $# -gt 0 ] || return 1
    if [ -r /proc/self/stat ]; then
        local w q d s line best="" bd=0 bs=0; local -a f
        for w in "$@"; do
            q=$w; d=0; s=0
            while [ -n "$q" ] && [ "$q" != 1 ] && [ "$q" != 0 ] && [ "$d" -lt 4096 ]; do
                [ "$q" != "$root" ] || break
                line=""; { read -r line < "/proc/$q/stat"; } 2>/dev/null || break
                line=${line##*) }; read -r -a f <<< "$line"   # "<state> <ppid> …" after the command name; the start time is the 20th
                [ "$d" != 0 ] || s=${f[19]:-0}
                q=${f[1]:-}; d=$((d + 1))
            done
            [ "$q" = "$root" ] || continue
            [ "$d" != 0 ] || { printf '%s\n' "$w"; return 0; }
            if [ -z "$best" ] || [ "$d" -lt "$bd" ] || { [ "$d" = "$bd" ] && { [ "$s" -lt "$bs" ] || { [ "$s" = "$bs" ] && [ "$w" -lt "$best" ]; }; }; }; then
                best=$w; bd=$d; bs=$s
            fi
        done
        [ -n "$best" ] && printf '%s\n' "$best"
        return
    fi
    proc_table | awk -v root="$root" -v want="$*" '{ pp[$1] = $2 }
        END { n = split(want, w, " "); best = ""
              for (i = 1; i <= n; i++) { q = w[i]; d = 0
                  while (q != "" && q != 1 && q != 0 && d < 4096) {
                      if (q == root) { if (best == "" || d < bd || (d == bd && w[i] + 0 < best + 0)) { best = w[i]; bd = d }; break }
                      q = pp[q]; d++ } }
              if (best == "") exit 1
              print best }'
}
# _claude_pid_having <row|socket> <root-pid> → the claude under root that has what is asked: of several (an outer launcher claude with no
# registry row above the session's own), the nearest one that has a registry row (row) or a row with a messaging socket that exists (socket)
# (_own_claude_under's rule among those only, so a nested helper without a row stays ignored); none has one: claude_pid_under's pick, as before.
_claude_pid_having() {
    local pids reg="" p c; _claude_pids_r pids || return 1
    for p in $pids; do
        if [ "$1" = socket ]; then [ -n "$(session_socket "$p")" ] && reg+="$p "; else [ -r "$SALA_REG_DIR/$p.json" ] && reg+="$p "; fi
    done
    if [ -n "$reg" ]; then c=$(_own_claude_under "$2" $reg) && [ -n "$c" ] && { printf '%s\n' "$c"; return 0; }; fi
    _own_claude_under "$2" $pids
}
# claude_pid_pushable <root-pid> → the claude under root a message can be pushed to (has a row and a socket that exists)
claude_pid_pushable() { _claude_pid_having socket "$1"; }
# claude_pid_registered <root-pid> → the claude under root whose registry row holds the session's state: what a caller that READS state
# (idle, status, model, conversation id, lane) asks. Callers that stop, kill or test "does the pane run a claude" keep claude_pid_under.
claude_pid_registered() { _claude_pid_having row "$1"; }
claude_alive() {  # <pid> → 0 while that pid is a process named claude (a number reused by another program is not)
    local _c=""
    [ -n "${1:-}" ] || return 1
    if [ -r /proc/self/stat ]; then { read -r _c < "/proc/$1/comm"; } 2>/dev/null || return 1
    else _c=$(ps -o comm= -p "$1" 2>/dev/null); _c=${_c##*/}; fi
    [ "$_c" = claude ]
}
# relaunched_from <old claude pid> <the pane's claude now> → 0 only when the pane has another claude AND the old one is gone: a different
# number alone proves nothing
relaunched_from() { [ -n "${2:-}" ] && [ "$2" != "$1" ] && ! claude_alive "$1"; }
# rc_server_pid_under <root-pid> → pid of a `claude remote-control` process under that root.
# The server runs from a non-interactive bash loop, so the pane's #{pane_current_command}
# reads "bash" even while the server is up — never key the server pane on that.
rc_server_pid_under() {
    local pid
    local cp; _claude_pids_r cp || return 1
    for pid in $(pids_under "$1" $cp); do is_rc_server "$pid" && { echo "$pid"; return 0; }; done
    return 1
}
# re_escape_r <var> <text> → <text> as an ERE that matches exactly itself, in <var>. For a name, comm or command line that goes INTO
# a pattern (pgrep_mine, grep -E): a pid 1 can be named like `init(Distro-1.0)`, and its `(` unescaped is "Unmatched ( or \(" from
# [[ =~ ]] for every process scanned. Escapes only the ERE metacharacters (\ . [ ] ( ) { } * + ? | ^ $), never a character
# GNU regex reads as an operator behind a backslash (\< \> \b …).
re_escape_r() { local _s=$2; _s=${_s//\\/\\\\}; _s=${_s//[.\[\]\(\)\{\}*+?|^\$]/\\&}; printf -v "$1" '%s' "$_s"; }
# pgrep_mine <pattern> → `pgrep -af <pattern>`, kept to this sala instance: processes whose HOME (/proc/<pid>/environ,
# same user) is this $HOME; 0 when one matched. A machine-wide match made a sandboxed watch skip its whole run whenever
# any other sala on the box (the fleet's, another worktree's test suite) ran a revive (a flake of tests/ledger.sh).
# No /proc environ (macOS): machine-wide, as before.
pgrep_mine() {
    local out pid cmd hit=1 kv h d rx IFS=$' \t\n'
    if [ -r /proc/self/stat ]; then   # the scan pgrep does, by the shell (a pgrep process per call, three on every watch tick)
        { [[ "" =~ $1 ]]; } 2>/dev/null && rx=0 || rx=$?; [ "$rx" -ne 2 ] || { echo "pgrep_mine: not a regular expression: $1" >&2; return 2; }   # said once, not once per process; a literal name goes through re_escape_r
        for d in /proc/[0-9]*; do
            pid=${d#/proc/}; _nul_read "$d/cmdline"; [ ${#_NUL[@]} -gt 0 ] || continue
            cmd="${_NUL[*]}"; [[ $cmd =~ $1 ]] || continue
            h=""; _nul_read "$d/environ"
            for kv in ${_NUL[@]+"${_NUL[@]}"}; do [[ $kv == HOME=* ]] && { h=${kv#HOME=}; break; }; done
            [ "$h" = "$HOME" ] || continue
            printf '%s %s\n' "$pid" "$cmd" 2>/dev/null; hit=0   # (silent when the reader has left)
        done
        return $hit
    fi
    out=$(pgrep -af "$1" 2>/dev/null) || return 1
    [ -r "/proc/$$/environ" ] || { printf '%s\n' "$out"; return 0; }
    while read -r pid cmd; do
        h=""; _nul_read "/proc/$pid/environ"   # was tr | sed | head per process
        for kv in ${_NUL[@]+"${_NUL[@]}"}; do [[ $kv == HOME=* ]] && { h=${kv#HOME=}; break; }; done
        [ "$h" = "$HOME" ] || continue
        printf '%s %s\n' "$pid" "$cmd" 2>/dev/null; hit=0
    done <<< "$out"
    return $hit
}

# ready_for <uuid> → 0 when the session left a live `ready` marker (lib/ready.sh): its own word that
# background work may be cut, so the child/scratch checks below are waived for it.
ready_for() { local f="$SALA_READY_DIR/$1" t="" now; [ -r "$f" ] || return 1; { IFS= read -r -d '' t < "$f"; } 2>/dev/null || :; t=${t%%$'\n'*}; _now_r now; [ "$(( now - ${t:-0} ))" -le "$SALA_READY_TTL" ] || { rm -f "$f"; return 1; }; }
ready_clear() { rm -f "$SALA_READY_DIR/$1" 2>/dev/null; }
ready_wake() {  # → 0 when a pending relaunch's retry worker was woken (SIGUSR1; each worker has its own pid file, salamander-retry.<pid>.pid)
    local f rp woke=1
    for f in "$SALA_LOG_DIR"/salamander-retry*.pid; do rp=$(cat "$f" 2>/dev/null); [ -n "$rp" ] && kill -USR1 "$rp" 2>/dev/null && woke=0; done
    return $woke
}
# ready_shell_hold <claude-pid> → 0 when the session said `ready` and the registry still says 'shell': its turn is over and only
# background shells hold it (Thu Oct 22nd 2026: a builder said ready ~20 times in a recycle and sat
# at 'shell' behind two Bash loops, `gh pr checks` under a timeout and an until-loop on a file, until the window ended and it
# was given up). The shells do not end by themselves in minutes, so waiting for the registry to turn idle is no retry: the
# pane goes on the deferred list (defer_add) and watch relaunches it once they are done. Never a reason to relaunch it earlier.
ready_shell_hold() { local sid st; registry_field_r sid "$1" sessionId; [ -n "$sid" ] && ready_for "$sid" && { registry_field_r st "$1" status; [ "$st" = shell ]; }; }
# ── the Stop hook's busy record (lib/hook.sh) ───────────────────────────
# busy_state <claude-pid> <uuid> [statusUpdatedAt] → what the session's own Stop hook recorded in flight when its last turn
# ended (busy/<uuid>), when that record is for THIS idle stretch: its flip stamp is the registry row's statusUpdatedAt now.
# Returns 0 and prints the reason: work in flight → busy. Returns 1, prints nothing: nothing in flight → idle, no guessing.
# Returns 2: no record for this stretch (the hook not registered, a CLI without the field, the flip not stamped yet, or a turn
# ended since without the hook — an interrupted one) → the caller falls back to its guesses. A job started with `setsid nohup`
# has left claude's process tree and its task registry alike: neither the record nor the guesses see it.
busy_state() {
    local f st="${3:-}" n real w=0 tl="" l pr="" pw="" re="^task=monitor [^:]*: ${SALA_ARTIFACT_WATCH_DESC}( \\([^()]*\\))?\$"
    _busy_current_r f "$1" "$2" "$st" || return 2
    _kv_first_r n "$f" tasks; n=${n%%=*}; case "$n" in ''|*[!0-9]*) return 2;; esac
    [ "$n" -gt 0 ] || return 1
    # an artifact watch is not work in flight (THE ARTIFACT WATCH below): only the other tasks count. The record's task lines are
    # read here with _busy_split's own rule, in this shell (it was a subshell, a grep and an awk per call)
    while IFS= read -r l; do
        case "$l" in task=*) ;; *) continue;; esac
        if [[ $l =~ $re ]]; then w=$((w + 1)); else tl+="${tl:+; }${l#task=}"; fi
    done < "$f"
    real=$(( n - w ))
    [ "$real" -gt 0 ] || return 1
    if [ "$real" = 1 ]; then pr="1 task"; else pr="$real tasks"; fi
    if [ "$w" -gt 0 ]; then if [ "$w" = 1 ]; then pw=" (and 1 artifact watch, not counted)"; else pw=" (and $w artifact watchs, not counted)"; fi; fi
    echo "background work in flight when its last turn ended ($pr, by the Stop hook's record): $tl$pw"
}
_busy_current() {  # <claude-pid> <uuid> [statusUpdatedAt] → the record's path when it is for THIS idle stretch (busy_state), else 2
    local f="$SALA_BUSY_DIR/$2" st="${3:-}" flip
    [ -r "$f" ] || return 2
    [ -n "$st" ] || registry_field_r st "$1" statusUpdatedAt; [ -n "$st" ] || return 2
    _kv_first_r flip "$f" flip; flip=${flip%%=*}; [ -n "$flip" ] && [ "$flip" = "$st" ] || return 2
    echo "$f"
}
_busy_current_r() {  # <var> <claude-pid> <uuid> [statusUpdatedAt] → as _busy_current, the path in <var>, no subshell
    local _bf="$SALA_BUSY_DIR/$3" _bs="${4:-}" _bl
    printf -v "$1" '%s' ""
    [ -r "$_bf" ] || return 2
    [ -n "$_bs" ] || registry_field_r _bs "$2" statusUpdatedAt; [ -n "$_bs" ] || return 2
    _kv_first_r _bl "$_bf" flip; _bl=${_bl%%=*}; [ -n "$_bl" ] && [ "$_bl" = "$_bs" ] || return 2
    printf -v "$1" '%s' "$_bf"
}
# THE ARTIFACT WATCH. When a session
# publishes an artifact, Claude Code arms a watch for the artifact's new versions and comments by itself; a session also
# arms one when asked to watch an artifact. The Stop hook's background_tasks carries it as type "monitor" with this
# description, for example:
#     live updates for artifact https://claude.ai/artifact/EXAMPLEARTIFACTID (auto-armed on publish)
# where the label in brackets says how it was armed. Claude Code 2.1.296 (zjt) writes one of seven:
#     auto-armed on publish · attached via /artifacts · watch requested · resume requested · re-armed on session resume ·
#     presence while editing via MCP · watch requested; auto-replies since stopped
# The busy check read such a pane busy for as long as the watch ran (a recycle once skipped
# two project agents for it alone); with only "auto-armed on publish" exempt, a watch armed on
# request kept its pane busy for ever, and an auto-armed watch came back after the relaunch as "re-armed on session
# resume" and blocked the next recycle. No artifact watch is work in flight, whatever its label:
# busy_state leaves it out, the mod's exit check too (mod/hooks/register.ts, ARTIFACT_WATCH: the mod's own copy of this
# wording, in its own language), and the CLI's own exit dialog lists none (2.1.296: an ambient monitor_ws is skipped).
# The relaunch leaves the watch as it is: the CLI arms it again when the session comes back (`claude --resume`; 2.1.296,
# rearmArtifactLiveOnMount; its label is then "re-armed on session resume"), while a watch the session itself stopped
# comes back only on the owner's own message, so sala never asks a session to stop or re-arm one. Matched narrowly, on the
# exact wording, one of those labels and the type: any other monitor, another label, or this wording with anything more
# in the description, counts as before. SALA_ARTIFACT_WATCH_DESC is the description (ERE, group 1 the URL); a record
# line is "task=<type> <status>: <description>" plus " (<server/tool, command, agent or name>)" when the task has one
# (lib/hook.sh).
SALA_ARTIFACT_WATCH_DESC='live updates for artifact (https://claude\.ai/(code/)?artifact/[A-Za-z0-9_-]+) \((auto-armed on publish|attached via /artifacts|watch requested|resume requested|re-armed on session resume|presence while editing via MCP|watch requested; auto-replies since stopped)\)'
_busy_split() {  # <record> → one line per task line: "W<tab><url>" for an artifact watch, "T<tab><the task>" for any other
    local l re="^task=monitor [^:]*: ${SALA_ARTIFACT_WATCH_DESC}( \\([^()]*\\))?\$"
    while IFS= read -r l; do
        case "$l" in task=*) ;; *) continue;; esac
        if [[ $l =~ $re ]]; then printf 'W\t%s\n' "${BASH_REMATCH[1]}"; else printf 'T\t%s\n' "${l#task=}"; fi
    done < "$1"
}
# later_commands <claude-pid> <uuid> — the commands holding a deferred pane, one per line, at most 3, each cut and scrubbed
# The tasks the Stop hook's record lists for this idle stretch (a background shell with its command line; an
# artifact watch is not one), else the command lines of the claude's own work children. The text goes into a post, so
# scrub_text masks anything that looks like a secret.
later_commands() {
    local f k out=""
    if f=$(_busy_current "$1" "$2" 2>/dev/null); then out=$(_busy_split "$f" | awk -F'\t' '$1=="T" {print substr($0, 3)}'); fi
    if [ -z "$out" ]; then for k in $(work_children "$1"); do out+="$(tr '\0' ' ' < "/proc/$k/cmdline" 2>/dev/null | sed 's/ *$//')"$'\n'; done; fi
    printf '%s\n' "$out" | grep . | head -3 | cut -c1-240 | scrub_text
}
busy_watches() {  # <claude-pid> <uuid> [statusUpdatedAt] → the URLs of the artifact watches in this stretch's record, one per line
    local f; f=$(_busy_current "$@") || return 0
    _busy_split "$f" | awk -F'\t' '$1=="W" && !s[$2]++ {print $2}'
}
busy_hook_idle() { local rc=0; busy_state "$1" "$2" >/dev/null 2>&1 || rc=$?; [ "$rc" = 1 ]; }   # <claude-pid> <uuid> → 0 when the record says nothing is in flight
busy_stamp() {  # <uuid> <record id> <stamp> → add the idle flip that followed the turn to the record, if it is still that record
    local f="$SALA_BUSY_DIR/$1" t; [ -r "$f" ] && grep -qx "id=$2" "$f" 2>/dev/null || return 1
    t="$f.s.${BASHPID:-$$}"; { grep -v '^flip=' "$f"; echo "flip=$3"; } > "$t" && mv -f "$t" "$f"
}
busy_prune() { [ -d "$SALA_BUSY_DIR" ] && find "$SALA_BUSY_DIR" -maxdepth 1 -type f -mtime +3 -delete 2>/dev/null; return 0; }   # watch: records of sessions long gone
# ── the relaunch-waiting flag (the hook also covers every other relaunch scenario) ──
# Every relaunch sala starts and has to wait for a pane raises waiting/<uuid> for it: a recycle's retry worker (whatever
# started the recycle: `update`, `provision`, watch's auto-recycle or its relaunch onto a new CLI) and the
# reboot drain. The session's PostToolUse hook then tells it once (relaunch_text), and its Stop hook, ending a turn with
# nothing in flight, counts as `sala ready` (lib/hook.sh). A crash revive warns nobody: there is no relaunch to wait for.
# relaunch_kind [kind] → recycle · reboot · update · provision · auto, from the argument or SALA_RELAUNCH_KIND (the starter
# exports it; `update` update, `provision` provision, watch auto / update); anything else is a recycle.
relaunch_kind() { case "${1:-${SALA_RELAUNCH_KIND:-}}" in reboot|update|provision|auto) echo "${1:-$SALA_RELAUNCH_KIND}";; *) echo recycle;; esac; }
relaunch_what() {  # <kind> → the words the waiting line calls it
    case "$1" in reboot) echo "reboot of $(hostname)";; update) echo "CLI update relaunch";; provision) echo "provision relaunch";; auto) echo "automatic relaunch";; *) echo recycle;; esac
}
relaunch_text() {  # <what words> [claude-pid] [over] [tmux session] → the line the hook gives the session; with the pid, the holders of the pane appended; `over`: the line for a hold past its cap (THE CAP), which refuses nothing
    local t c
    if [ "${3:-}" = over ]; then
        hold_max_r c
        t="[sala] A $1 is still waiting for this session. It has waited over $(hold_span "$c"), so sala refuses nothing for it any more: you may start background subagents, monitors and background shells (each one still running holds the relaunch up). When your work is at a checkpoint, run \`sala ready\` as the turn's last call; sala relaunches this session once it is free."
    else
        hold_cap_words_r c "$1"; t=${SALA_RELAUNCH_WAITING_TEXT//<what>/$1}; t=${t//<cap>/$c}
    fi
    printf '%s\n' "$t" 2>/dev/null   # (silent when the reader has left)
    [ -n "${2:-}" ] && holders_block "$2" "Still running under this pane right now, <n> that the relaunch will cut or that hold it:" "$SALA_HOLDERS_HOWTO"
    [ -n "${2:-}" ] && subagents_block "$2" "${3:-}" "${4:-}"
    return 0
}
# subagents_block <claude-pid> [over] [tmux session] -> what a running subagent means for the relaunch, one line each; nothing when none run.
# THE ONE PLACE that says whether a pause will stop a running subagent for this pane and this relaunch (docs/recycle.md has the rules; every other
# text points there or says less). The relaunch waits for the subagent in every case. The words add the pause only when one is to come: SALA_PAUSE_AFTER
# above 0 and below SALA_HOLD_MAX (pause_within_cap), this relaunch not past the cap (`over`, or hold_over), the session in SALA_PAUSE_SCOPE (the
# session is the argument, else the caller's own pane; none found with a scope that is not `all` counts as not in scope), the session not one that
# is never paused (SALA_NO_PAUSE). The refusals that depend on the pane or the caller (the pane the recycle runs from, the pane that asked for the
# relaunch, a person attached, unsent text, a dialog) are one clause in the pause sentence, because the callers do not know them; docs/recycle.md lists them all. With SALA_STOP_NOTICE off
# there is no notice to count from, so the clock is the wait itself.
subagents_block() {
    local l n=0 out="" a w pause=1 sess="${3:-}" u="" unk=0
    while IFS= read -r l; do [ -n "$l" ] && { out+="  $l"$'\n'; n=$((n + 1)); }; done < <(subagent_holders "$1")
    [ "$n" -gt 0 ] || return 0
    pause_after_r a
    [ "$a" -gt 0 ] || pause=0
    [ "$pause" = 0 ] || pause_within_cap "$a" || pause=0
    if [ "$pause" = 1 ]; then
        if [ "${2:-}" = over ]; then pause=0
        else registry_conv_r u "$1" 2>/dev/null; [ -z "$u" ] || [ "$u" = null ] || ! hold_over "$u" || pause=0; fi
    fi
    if [ "$pause" = 1 ]; then
        [ -n "$sess" ] || sess=$(ancestry_session 2>/dev/null) || sess=""
        if [ "${SALA_PAUSE_SCOPE:-all}" != all ]; then [ -n "$sess" ] || unk=1; [ -n "$sess" ] && pause_scope_ok "$sess" || pause=0; fi
    fi
    [ "$pause" = 0 ] || [ -z "$sess" ] || ! pause_no "$sess" || pause=0   # SALA_NO_PAUSE: never paused
    if [ "$pause" = 1 ]; then
        if pause_notice_off; then w="the relaunch follows once it ends; if it still runs $(hold_span "$a") into the wait, the pause stops it with the exit"
        else w="the relaunch follows once it ends; if it still runs $(hold_span "$a") after the notice, the pause stops it with the exit"; fi
        w+=" unless this is the pane the recycle runs from or the pane that asked for the relaunch, a person is at the pane, the pane holds unsent text or a dialog is open, or a \`sala op\` of its own is running"
    elif [ "$unk" = 1 ]; then w="the relaunch follows once it ends; whether a pause stops it depends on the session's kind, which is not known here"
    else w="no pause is tried for it, so the relaunch follows once it ends"; fi
    { printf 'Holding the relaunch: %s running in this session (%s):\n%s' "$(plural "$n" subagent)" "$w" "$out"
      printf '%s\n' "End one you do not need from this session (TaskStop <its id> when the CLI lists it, or let it finish); a subagent no task list shows ends only with its work."; } 2>/dev/null
    return 0
}
waiting_raise() {  # <uuid> <kind> <set id> [owner pid] — raised again for the same set it keeps its "told"; a new set tells the session again
    [ -n "${1:-}" ] || return 0; local f="$SALA_WAITING_DIR/$1" t="$SALA_WAITING_DIR/$1.t.${BASHPID:-$$}"
    mkdir -p "$SALA_WAITING_DIR" 2>/dev/null || return 0
    [ "$(awk -F= '$1=="set" {print substr($0, 5); exit}' "$f" 2>/dev/null)" = "${3:-}" ] || rm -f "$f.told"
    [ "$(relaunch_kind "$2")" = reboot ] || _hold_locked hold_cap_start "$1" "${3:-}" "$(date +%s)"   # before the flag, so no reader sees a flag without its clock; locked against a lift
    printf 'kind=%s\nwhat=%s\nset=%s\nowner=%s\nboot=%s\nsince=%s\n' "$(relaunch_kind "$2")" "$(relaunch_what "$(relaunch_kind "$2")")" "${3:-}" "${4:-$$}" "$(boot_id 2>/dev/null)" "$(date +%s)" > "$t" && mv -f "$t" "$f"
}
waiting_for() { [ -n "${1:-}" ] && [ -e "$SALA_WAITING_DIR/$1" ]; }
waiting_what() { awk -F= '$1=="what" {print substr($0, 6); exit}' "$SALA_WAITING_DIR/$1" 2>/dev/null; }
waiting_told() { [ -n "${1:-}" ] || return 1; ( set -o noclobber; : > "$SALA_WAITING_DIR/$1.told" ) 2>/dev/null; }   # 0 for the first caller only
waiting_clear() { [ -n "${1:-}" ] || return 0; rm -f "$SALA_WAITING_DIR/$1" "$SALA_WAITING_DIR/$1.told" 2>/dev/null; return 0; }
waiting_clear_owner() {  # <pid> — every flag that owner raised (a worker at its end, the drain at its end)
    local f; for f in "$SALA_WAITING_DIR"/*; do [ -f "$f" ] || continue; case "$f" in *.told|*.t.*) continue;; esac
        [ "$(awk -F= '$1=="owner" {print substr($0, 7); exit}' "$f" 2>/dev/null)" = "$1" ] && waiting_clear "${f##*/}"; done; return 0
}
waiting_clear_all() { rm -f "$SALA_WAITING_DIR"/* 2>/dev/null; return 0; }   # a new recycle: its sweep covers every pane again (no note: held/ stays)
waiting_prune() {  # watch: a flag whose owner is gone (a killed worker, a reboot that happened), a .told with no flag, a temp
    local f u; for f in "$SALA_WAITING_DIR"/*; do [ -f "$f" ] || continue; u="${f##*/}"
        case "$u" in *.t.*) rm -f "$f"; continue;; *.told) [ -e "${f%.told}" ] || rm -f "$f"; continue;; esac
        if [ "$(awk -F= '$1=="boot" {print substr($0, 6); exit}' "$f")" != "$(boot_id 2>/dev/null)" ] || ! kill -0 "$(awk -F= '$1=="owner" {print substr($0, 7); exit}' "$f")" 2>/dev/null; then hold_ended "$u" ended "the sala process that was waiting to relaunch it is gone"; fi
    done; return 0
}
# ── THE PAUSE ───────────────────────────────────────────────────────
# A relaunch used to wait for a Claude pane to go idle for as long as it took: a builder whose turn ran for 28 minutes with a subagent
# waiting on a release held a recycle for three hours, and drain mode (above) cannot help a turn that is already running. Now a pane
# that has been sent a stop notice and has held a relaunch for SALA_PAUSE_AFTER seconds (default 60; 0 or `off` = wait, as before) is PAUSED: its claude is stopped by
# its pid in the middle of the turn (a pane with no turn of its own leaves by /exit as any pane), it is resumed by its id, and a note written FOR the
# session (lib/note.sh, the carrier of "pick this up again") says what it was doing, so it carries on after the relaunch.
#   · THE CLOCK. pause/<uuid>.wait ("<since> <last check>"): started by the first relaunch pass that finds the pane held for a reason a
#     turn or its background work explains (pause_reason_ok), refreshed by every pass, cleared by a pass that finds the pane free and by
#     its relaunch; a pane last seen held more than SALA_PAUSE_GAP ago starts again (busy continuously, not on and off). The first
#     sweep of a recycle only starts it; the retry worker's passes (and watch's, for the deferred list) fire it.
#   · WHO IS NEVER PAUSED (pause_refusal_r): the pane the recycle runs from, a pane running a `sala op` of its own, a pane with text typed
#     and unsent or a dialog showing (the draft and prompt rules are the relaunch's own), a pane with a client attached that was active
#     in the last SALA_PAUSE_QUIET seconds (a person is at it), a session in SALA_NO_PAUSE (work that cannot be redone). Each waits for
#     idle as before and says why it was not paused. Nor is anyone paused for a relaunch that has waited past SALA_HOLD_MAX (30 min,
#     THE CAP): with the default timings the tries stop there.
#   · NEVER AN ESCAPE. The CLI records an Escape as the user stopping the work, and from then on every turn that no person typed (a sala note,
#     a task notification) is told not to go on with it: a session nobody types to then refuses its own work, and a resume does not clear it.
#     A SIGTERM records no stop: the resumed conversation says the call in flight was interrupted, its outcome unknown, and takes the next
#     message as usual (measured on 2.1.355, private socket). Nothing is typed to stand in for the user either.
#   · THE CUT, IN TWO STEPS. pause_pane decides and marks (`cut=<sala pid>` in the marker), and the relaunch's close step stops the claude
#     (pause_cut) right before its resume, so a pause that fails or is let go on the way leaves a running claude and a pane nobody has to
#     revive (pause_uncut). Only a row that says busy, with no dialog and whose own turn is seen running (pane_turn_running) is marked; a
#     claude that is the pane's own process (no shell to come back to) and the sdk lane's CLI are not stopped. A pane the registry reads idle
#     or 'shell' has nothing to cut. A BACKGROUND SUBAGENT keeps the row 'busy' after the turn that started it ended: such a pane has no turn
#     to cut and is paused all the same (PAUSE_TASKS=1, marker tasks=1), the exit that follows stops that work.
#   · WHO MAY BE PAUSED (SALA_PAUSE_SCOPE, default `all`): every session, front agents included; `background`: only the back agents (the
#     registry's role, back_lane_names), a front agent is never paused and waits for its turn to end as before; `off`: nobody
#     (SALA_PAUSE_AFTER=0 is the same switch).
#   · WHILE IT WAITS (pause_hold): a pane whose clock is running and that may be paused has its stackshot inbox HELD (inbox_hold, the hold
#     a sweep takes right before its /exit), so a new message queues instead of starting a turn; each pass refreshes it (inbox_touch), the
#     relaunch releases it, and watch's stale drop frees it 10 min after the last pass if the relaunch never comes. No new mechanism.
#   · THE PAUSED STATE (pause/<uuid>.paused: when, the claude's pid): for SALA_PAUSE_TTL seconds after the pause, THIS claude's background
#     work does not hold the relaunch (is_idle_reason, mod_hold and pane_exit read it; exit_wait confirms the CLI's "Exit and stop
#     tasks" choice): a paused pane's relaunch does not wait for it. Subagents and background shells die with that relaunch; a release's own unit does not.
#   · THE NOTE (pause_note_text, note_add_for): written before the relaunch, for the session's own id, with the claude's pid it was written
#     under, so it is due the moment the conversation is live on another pid (lib/note.sh delivers it, at once after the resume and at
#     watch's next tick). It carries the time of the pause, the last line the session was working from, the descriptions of the subagents
#     and tool calls in flight (lib/pauseinfo.py: descriptions only, never a command or a tool result) and the count of background
#     processes that had run under the pane. The sentence about the ended process is in it only when this pause cut a turn (PAUSE_CUT=1).
SALA_PAUSE_DIR="$SALA_STATE_DIR/pause"
# ── THE END OF A HOLD ───────────────────────────────────────────────
# A session told it is held (the waiting line, or a refused call) starts no background work. A relaunch ends that by itself; every ending
# WITHOUT one goes through hold_ended: the flag comes down, the pause clock of a wait that is over is cleared, and the session that was
# told gets one note ("[hold] ", handed over once by lib/note.sh --deliver, to that very process only). Two endings stay silent on
# purpose, because a relaunch is still coming: a newer recycle taking over (waiting_clear_all, a superseded worker), and a reboot's
# drain that ran through. A success writes nothing: the process that was told is gone. A hold also ends for lasting too long, with its
# relaunch still coming (THE CAP, below).
# hold_told <uuid> <claude pid> [tmux session] → remembers who was told
hold_told() {
    [ -n "${1:-}" ] || return 0; local f="$SALA_HELD_DIR/$1" t="$SALA_HELD_DIR/$1.t.${BASHPID:-$$}" s="${3:-}" what set
    [ -n "$s" ] || [ -z "${TMUX_PANE:-}" ] || s=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null) || s=""
    _kv_first_r what "$SALA_WAITING_DIR/$1" what; _kv_first_r set "$SALA_WAITING_DIR/$1" set
    mkdir -p "$SALA_HELD_DIR" 2>/dev/null || return 0
    printf 'pid=%s\nboot=%s\nset=%s\nwhat=%s\nsession=%s\n' "${2:-0}" "$(boot_id 2>/dev/null)" "$set" "${what:-recycle}" "$s" > "$t" 2>/dev/null && mv -f "$t" "$f"
    return 0
}
# hold_ended <uuid> <ended|deferred|dropped> <why> — THE ONE PLACE a wait for a session ends without its relaunch.
#   ended     the caller will not relaunch it; a session the deferred list still names counts as `deferred`
#   deferred  the pane is on the deferred list: watch relaunches it later, and the note says so
#   dropped   the caller is taking the pane off the deferred list: ended, whatever the list still says
# Nothing happens while another sala process (a newer recycle's worker, a reboot) holds the flag: that relaunch is still coming.
hold_ended() {
    local u="${1:-}" mode="${2:-ended}" o b s k="" r=""
    [ -n "$u" ] || return 0
    _kv_first_r o "$SALA_WAITING_DIR/$u" owner; _kv_first_r b "$SALA_WAITING_DIR/$u" boot
    if [ -n "$o" ] && [ "$o" != "$$" ] && [ "$b" = "$(boot_id 2>/dev/null)" ] && proc_alive "$o" && ! claude_alive "$o"; then   # (a claude as owner: watch's own retell)
        _kv_first_r s "$SALA_WAITING_DIR/$u" set
        [ -n "$s" ] && set_superseded "$s" || return 0   # a worker whose set a newer one replaced holds nothing: it stops, silently, at its next pass
        s=""
    fi
    if [ "$mode" = ended ]; then
        _kv_first_r s "$SALA_HELD_DIR/$u" session
        if [ -n "$s" ]; then ! awk -F'\t' -v s="$s" '$1 == s {f = 1} END {exit !f}' "$SALA_DEFERRED" 2>/dev/null || mode=deferred
        # (a lift past the cap used the record up: the deferred list's panes say whether this one is listed, so it keeps its clock)
        elif [ -f "$SALA_CAP_DIR/$u" ] && _hold_listed "$u"; then mode=deferred; fi
    fi
    _kv_first_r k "$SALA_WAITING_DIR/$u" kind; _kv_first_r r "$SALA_HELD_DIR/$u" set
    waiting_clear "$u"
    # a deferred pane's clocks stay: watch uses the pause's, and the cap's keeps a flag raised again from holding the session again.
    # A reboot's ending (its flag, or with no flag up what it told) keeps the cap's too: it never owns one, and the recycle that does
    # may still wait for this pane (hold_cap_prune drops a clock nothing stands behind)
    if [ "$mode" != deferred ]; then
        pause_clock_clear "$u"; rm -f "$SALA_PAUSE_DIR/$u.tried" 2>/dev/null
        case "$k:$r" in reboot:*|:reboot-*) ;; *) hold_cap_drop "$u";; esac
    fi
    _hold_note "$u" "$mode" "${3:-}"
    return 0
}
_hold_note() {  # <uuid> <mode> <why> — the one note; whoever takes the record writes it
    local f="$SALA_HELD_DIR/$1" t="$SALA_HELD_DIR/$1.t.${BASHPID:-$$}" pid boot what s txt why="${3:-}"
    [ -f "$f" ] && mv "$f" "$t" 2>/dev/null || return 0
    _kv_first_r pid "$t" pid; _kv_first_r boot "$t" boot; _kv_first_r what "$t" what; _kv_first_r s "$t" session; rm -f "$t"
    [ "$boot" = "$(boot_id 2>/dev/null)" ] && hold_pid_is "$pid" "$1" || return 0
    rm -f "$SALA_PAUSE_DIR/$1.paused" 2>/dev/null   # a pause marker left up would let the next relaunch cut what the session starts now
    [ ${#why} -le 240 ] || why="${why:0:237}..."
    if [ "$2" = deferred ]; then
        local again="; if the waiting flag is raised again, sala says so"
        [[ $why != *"$SALA_HOLD_CAP_WHY"* ]] || again=""   # past the cap the flag is still up
        txt="[hold] The ${what:-recycle} that was waiting for this session is deferred: ${why}. This session has not been relaunched. You may start background subagents, monitors and background shells again now. sala still relaunches this session later, once it is free${again}."
    else
        txt="[hold] The ${what:-recycle} that was waiting for this session ended without relaunching it: ${why}. The hold is over: you may start background subagents, monitors and background shells again."
    fi
    note_add_for "${s:-?}" "$1" "$pid" "$txt" "a relaunch hold ended" >/dev/null || true
}
hold_pid_is() {  # <claude pid> <uuid> → 0 while that process is a live claude hosting this conversation (its own row's id, or the parked job's it stands for)
    local _hs=""
    claude_alive "${1:-}" || return 1
    registry_field_r _hs "$1" sessionId; [ "$_hs" != "$2" ] || return 0
    registry_conv_r _hs "$1"; [ "$_hs" = "$2" ]
}
waiting_end_owner() {  # <owner pid> [why] — a relauncher stops while these flags are still its own: each such hold ends
    local f; for f in "$SALA_WAITING_DIR"/*; do [ -f "$f" ] || continue; case "$f" in *.told|*.t.*) continue;; esac
        [ "$(_kv_first "$f" owner)" != "$1" ] || hold_ended "${f##*/}" ended "${2:-the sala process that was waiting to relaunch it stopped first}"; done; return 0
}
hold_end_set() {  # <set id> <why> — every session still remembered as told under that set (a reboot's, whose flags came down with its drain)
    local f s; for f in "$SALA_HELD_DIR"/*; do [ -f "$f" ] || continue; case "$f" in *.t.*) continue;; esac
        _kv_first_r s "$f" set; [ "$s" != "$1" ] || hold_ended "${f##*/}" ended "$2"; done; return 0
}
_hold_listed() {  # <uuid> → 0 when a pane on the deferred list hosts this conversation
    local sess _r pp c cv
    [ -s "$SALA_DEFERRED" ] || return 1
    while IFS=$'\t' read -r sess _r; do
        pp=$(tmux list-panes -t "$(tmux_win_t "$sess")" -F '#{pane_pid}' 2>/dev/null </dev/null | head -1)
        [ -n "$pp" ] && c=$(claude_pid_registered "$pp" </dev/null) && registry_conv_r cv "$c" && [ "$cv" = "$1" ] && return 0
    done < "$SALA_DEFERRED"
    return 1
}
hold_prune() {  # watch: the memory of sessions that were relaunched or are gone, temps, and clocks of the cap that no hold stands behind
    local f p b; for f in "$SALA_HELD_DIR"/*; do [ -f "$f" ] || continue; case "$f" in *.t.*) rm -f "$f"; continue;; esac
        _kv_first_r p "$f" pid; _kv_first_r b "$f" boot
        [ "$b" = "$(boot_id 2>/dev/null)" ] && claude_alive "$p" || rm -f "$f"
    done
    hold_cap_prune
}
# ── THE CAP ─────────────────────────────────────────────────────────
# A hold lasts SALA_HOLD_MAX seconds at most (30 min; 0 = no cap), counted from the FIRST time this relaunch raised the session's waiting
# flag. The flag's own `since` is written again at every raise, so the clock is a file of its own, holdcap/<uuid> (set=, boot=, first=,
# capped= once lifted), which outlives the flag: a pane deferred and told again by watch is the same relaunch and is not held again. A
# newer relaunch (a newer set) starts a new clock. Past the cap the flag stays (a turn that ends idle still wakes the relauncher, the
# pane still never goes to sleep) but nothing is refused for it, the session that was told gets the deferred note (the relaunch is still
# coming), and no pause is tried for that relaunch, so no pause stops what the session starts now: the pane is relaunched once it is free.
# The pre-tool hook lifts a hold at the first call it would refuse past the cap, watch at its next tick. A relaunch of the pane that is
# running at that moment is not lifted under (holdcap/<uuid>.run): it ends the hold itself, or the next look lifts it. A reboot's drain
# is never capped. The clock goes when the hold ends for good (relaunched, or ended or dropped without a relaunch), so a later relaunch
# starts its own; a pane left to the deferred list keeps it, and watch drops any clock nothing stands behind (hold_cap_prune). A cap's
# note not yet handed over when another relaunch's hold is up is retired undelivered (lib/note.sh).
hold_max_r() {  # <var> → SALA_HOLD_MAX in whole seconds; 0 = no cap (0, off, no, false); anything that is not a number reads as the default; at most 999999999
    local _v="${SALA_HOLD_MAX:-1800}"
    case "${_v,,}" in off|no|false) _v=0;; *[!0-9]*) _v=1800;; esac
    _v=${_v#"${_v%%[!0]*}"}                   # leading zeros
    [ ${#_v} -le 9 ] || _v=999999999          # a longer one would wrap the shell's arithmetic
    printf -v "$1" '%s' "${_v:-0}"
}
hold_span() { if [ "$1" -lt 60 ] || [ $(( $1 % 60 )) -ne 0 ]; then echo "$1 s"; else dur_words "$1"; fi; }   # <seconds> → "30 min", "90 s"
hold_cap_words_r() {  # <var> <what words> → what a text about this relaunch's hold says about its longest; empty when it has none (no cap, a reboot's drain)
    local _m; hold_max_r _m; case "${2:-}" in "reboot of "*) _m=0;; esac
    if [ "$_m" -gt 0 ]; then printf -v "$1" ', and the hold on you ends %s after the wait began at the latest, even if the relaunch is still to come' "$(hold_span "$_m")"; else printf -v "$1" '%s' ''; fi
}
_hold_newer() {  # <set id> <another> → 0 when the first names a newer relaunch ("<epoch>-<pid>"; an empty one names none)
    [ -n "$1" ] && [ "$1" != "$2" ] || return 1
    local a=${1%%-*} b=${2%%-*}
    [[ $a =~ ^[0-9]+$ && $b =~ ^[0-9]+$ ]] || return 0
    [ "$a" -ge "$b" ]
}
hold_cap_start() {  # <uuid> <set id> <epoch> — starts this relaunch's clock; this boot's clock of the same set, or of an older set asking after a newer one, stays. Any other is another relaunch's: replaced
    local f="$SALA_CAP_DIR/$1" t="$SALA_CAP_DIR/$1.t.${BASHPID:-$$}" s="" b=""
    if [ -f "$f" ]; then
        _kv_first_r b "$f" boot; _kv_first_r s "$f" set
        if [ "$b" = "$(boot_id 2>/dev/null)" ] && { [ "$2" = "$s" ] || { [ -n "$2" ] && ! _hold_newer "$2" "$s"; }; }; then return 0; fi
        rm -f "$f.run"
    fi
    mkdir -p "$SALA_CAP_DIR" 2>/dev/null || return 0
    printf 'set=%s\nboot=%s\nfirst=%s\n' "$2" "$(boot_id 2>/dev/null)" "$3" > "$t" 2>/dev/null && mv -f "$t" "$f"
    return 0
}
hold_over() {  # <uuid> [set id: of the relaunch asking; default the flag's] → 0 when that relaunch's hold is past the cap
    local u="${1:-}" max f set="" s="" b="" first="" k="" n
    hold_max_r max; [ -n "$u" ] && [ "$max" -gt 0 ] || return 1
    f="$SALA_CAP_DIR/$u"
    if [ -f "$SALA_WAITING_DIR/$u" ]; then
        _kv_first_r k "$SALA_WAITING_DIR/$u" kind; [ "$k" != reboot ] || return 1
        _kv_first_r set "$SALA_WAITING_DIR/$u" set; _kv_first_r first "$SALA_WAITING_DIR/$u" since
        hold_cap_start "$u" "$set" "$first"   # (a flag raised before sala kept this clock counts from its last raise)
    fi
    [ $# -lt 2 ] || set=$2
    [ -f "$f" ] || return 1
    _kv_first_r b "$f" boot; [ "$b" = "$(boot_id 2>/dev/null)" ] || return 1
    _kv_first_r s "$f" set; ! _hold_newer "$set" "$s" || return 1
    _kv_first_r s "$f" capped; [ -z "$s" ] || return 0
    _kv_first_r first "$f" first; _now_r n
    [[ $first =~ ^[0-9]+$ ]] && [ $(( n - first )) -ge "$max" ]
}
_hold_locked() { mkdir -p "$SALA_CAP_DIR" 2>/dev/null; ( ! command -v flock >/dev/null 2>&1 || flock -w 10 9 || exit 1; "$@" ) 9>"$SALA_CAP_DIR/.lock"; }   # <function> [args] — a lift and a relaunch starting never cross (without flock they are not locked out)
_hold_mark_capped() {  # <uuid> (locked) → 0 marked now, 2 marked before, 1 not past the cap any more, or a relaunch of the pane is running
    local f="$SALA_CAP_DIR/$1" r="" n
    hold_over "$1" || return 1                # asked again under the lock: a newer relaunch may have raised the flag since
    _kv_first_r r "$f" capped; [ -z "$r" ] || return 2
    ! _hold_running "$1" || return 1
    _now_r n; echo "capped=$n" >> "$f"
}
_hold_mark_run() { echo $$ > "$SALA_CAP_DIR/$1.run"; }
_hold_pause_mark() { ! hold_over "$1" "$2" && _hold_mark_run "$1"; }
hold_relaunch_mark() { [ -n "${1:-}" ] && [ -d "$SALA_CAP_DIR" ] || return 0; _hold_locked _hold_mark_run "$1"; return 0; }   # <uuid> — this process goes on to relaunch the pane
hold_pause_gate() { _hold_locked _hold_pause_mark "$1" "${2:-}"; }   # <uuid> <set id> → 0 the pane may be paused (it is marked as being relaunched), 1 the hold is past its cap
hold_cap_drop() { [ -n "${1:-}" ] && rm -f "$SALA_CAP_DIR/$1" "$SALA_CAP_DIR/$1.run" 2>/dev/null; return 0; }   # <uuid> — the relaunch is over: the next one starts its own clock
_hold_running() { local r=""; { read -r r < "$SALA_CAP_DIR/$1.run"; } 2>/dev/null || :; [ -n "$r" ] && proc_alive "$r"; }   # <uuid> → 0 while the process relaunching the pane runs
_hold_cap_live() {  # <uuid> → 0 while this boot's clock may still count: a flag is up, the pane is being relaunched, its set still waits, or it is on the deferred list
    local f="$SALA_CAP_DIR/$1" b="" s=""
    _kv_first_r b "$f" boot; [ "$b" = "$(boot_id 2>/dev/null)" ] || return 1
    [ ! -e "$SALA_WAITING_DIR/$1" ] || return 0
    ! _hold_running "$1" || return 0
    _kv_first_r s "$f" set
    # (a retry worker's pane keeps its flag down between a failed try and the deferred list: its set still waits)
    ! { set_has "$s" && [ "$(set_val "$s" closed)" != 1 ] && ! set_superseded "$s"; } || return 0
    _hold_listed "$1"
}
hold_cap_prune() {  # watch: a hold that ended without dropping its clock (a newer recycle that left the pane, a vanished pane, a reboot, a killed worker) loses it here
    [ -d "$SALA_CAP_DIR" ] || return 0
    local f u; for f in "$SALA_CAP_DIR"/*; do
        [ -f "$f" ] || continue; u=${f##*/}
        case "$u" in *.t.*) continue;; *.run) [ -e "${f%.run}" ] || _hold_running "${u%.run}" || rm -f "$f"; continue;; esac
        _hold_cap_live "$u" || hold_cap_drop "$u"
    done
    find "$SALA_CAP_DIR" -maxdepth 1 -type f -name '*.t.*' -mmin +60 -delete 2>/dev/null; return 0
}
hold_reboot_up() {  # <uuid> → 0 while the cap neither lifts nor replaces a hold: the session's flag is a reboot's, or a reboot (its pane map freeze, before the marker is written) or any shutdown is under way
    local k=""; _kv_first_r k "$SALA_WAITING_DIR/$1" kind
    [ "$k" = reboot ] || shutting_down || { [ "$(ledger_freeze_field reason)" = reboot ] && ! ledger_freeze_stale; }
}
hold_lift() {  # <uuid> [detach: a hook's call does not wait for the inbox release] → 0 when the hold of the flag that is up ended here or before for being past the cap, 1 when it stands
    local u="${1:-}" o="" b="" m t _h n held="" name="" max
    [ -n "$u" ] && [ -f "$SALA_WAITING_DIR/$u" ] && hold_over "$u" && ! hold_reboot_up "$u" || return 1
    _kv_first_r o "$SALA_WAITING_DIR/$u" owner; _kv_first_r b "$SALA_WAITING_DIR/$u" boot
    # nobody is left to relaunch it: that hold ended, and "still coming" would be false
    if [ "$b" != "$(boot_id 2>/dev/null)" ] || ! proc_alive "$o"; then hold_ended "$u" ended "the sala process that was waiting to relaunch it is gone"; return 0; fi
    _hold_locked _hold_mark_capped "$u"; m=$?
    case $m in 0|2) ;; *) return 1;; esac
    hold_max_r max
    if [ "$m" = 0 ]; then
        pause_clock_clear "$u"; rm -f "$SALA_PAUSE_DIR/$u.tried" "$SALA_PAUSE_DIR/$u.paused" 2>/dev/null
        ready_clear "$u"   # an earlier `sala ready` spoke for a session that started nothing new; one given after this counts
        # the inbox the pause's wait held comes free
        if [ -s "$SALA_INBOX_LEDGER" ]; then
            while IFS=$'\t' read -r t _h n; do [ "$_h" != "$u" ] || { held=1; name=$n; }; done < "$SALA_INBOX_LEDGER"
            if [ -n "$held" ] && [ "${2:-}" = detach ]; then ( inbox_release "$u" "$name" </dev/null >/dev/null 2>&1 & )   # server mode can take a minute
            elif [ -n "$held" ]; then inbox_release "$u" "$name" >/dev/null 2>&1; fi
        fi
        printf '[%s] cap: the hold of session %s is lifted: its relaunch has waited %s\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" "$u" "$(hold_span "$max")" >> "$SALA_LOG_DIR/salamander-drain.log" 2>/dev/null
    fi
    _hold_note "$u" deferred "it has waited $(hold_span "$max") for this session, $SALA_HOLD_CAP_WHY"
    return 0
}
hold_cap_tick() {  # watch: every flag past its cap is lifted
    local f; for f in "$SALA_WAITING_DIR"/*; do [ -f "$f" ] || continue; case "$f" in *.told|*.t.*) continue;; esac
        hold_lift "${f##*/}"; done; return 0
}
: "${SALA_STACKSHOT_INBOX:=$HOME/.local/state/stackshot/inbox}"   # stackshot's inbox (hub/ and msg/ under it), read for the note's list of held messages; lib/wrapup.sh sets the same default
pause_after_r() {  # <var> → SALA_PAUSE_AFTER in seconds; 0 = off (0, off, no, false); anything that is not a number reads as the default
    local _v="${SALA_PAUSE_AFTER:-60}"
    case "${_v,,}" in off|no|false|0) _v=0;; *[!0-9]*) _v=60;; esac
    case "${SALA_PAUSE_SCOPE:-all},," in off,,|no,,|false,,|0,,) _v=0;; esac   # the scope's `off` is the same switch
    printf -v "$1" '%s' "$_v"
}
pause_scope_ok() {  # <tmux session> → 0 when SALA_PAUSE_SCOPE lets this session's turn be paused: all (default; every session) · background (back agents only: the registry's role, back_lane_names) · off
    case "${SALA_PAUSE_SCOPE:-all}" in
        all) return 0;;
        off|no|false|0) return 1;;
        *) back_lane_names back 2>/dev/null | grep -qxF -- "$1";;   # background, and any word that is not one of the others (the narrower reading)
    esac
}
pause_no() { case " ${SALA_NO_PAUSE//[$'\t\n']/ } " in *" $1 "*) return 0;; esac; return 1; }   # <tmux session> → 0 when its turn is never interrupted
pause_clock_r() {  # <var> <uuid> → seconds this pane has been continuously held; starts the clock when there is none (or it is stale) and refreshes it
    local _f="$SALA_PAUSE_DIR/$2.wait" _s="" _l="" _n; _now_r _n
    { read -r _s _l < "$_f"; } 2>/dev/null || :
    if ! [[ $_s =~ ^[0-9]+$ && $_l =~ ^[0-9]+$ ]] || [ $(( _n - _l )) -gt "$SALA_PAUSE_GAP" ]; then _s=$_n; rm -f "$SALA_PAUSE_DIR/$2.failed" "$SALA_PAUSE_DIR/$2.notified" 2>/dev/null; fi   # a new stretch: the failed tries of the old one are forgotten
    mkdir -p "$SALA_PAUSE_DIR" 2>/dev/null
    printf '%s %s\n' "$_s" "$_n" > "$_f.t.${BASHPID:-$$}" 2>/dev/null && mv -f "$_f.t.${BASHPID:-$$}" "$_f"
    printf -v "$1" '%s' $(( _n - _s ))
}
pause_clock_age_r() {  # <var> <uuid> → seconds on the clock, read only; -1 when there is none (or it is stale)
    local _f="$SALA_PAUSE_DIR/$2.wait" _s="" _l="" _n; _now_r _n
    { read -r _s _l < "$_f"; } 2>/dev/null || :
    if [[ $_s =~ ^[0-9]+$ && $_l =~ ^[0-9]+$ ]] && [ $(( _n - _l )) -le "$SALA_PAUSE_GAP" ]; then printf -v "$1" '%s' $(( _n - _s )); else printf -v "$1" '%s' -1; fi
}
pause_clock_clear() { [ -n "${1:-}" ] && rm -f "$SALA_PAUSE_DIR/$1.wait" "$SALA_PAUSE_DIR/$1.failed" "$SALA_PAUSE_DIR/$1.notified" 2>/dev/null; return 0; }   # <uuid> (the pane is free or was relaunched: the clock and the failed tries go)
pause_stand_down() {  # <uuid> <session name> — no pause for this wait (its hold is past the cap): a running clock goes, and the inbox it held comes free
    local _a; pause_clock_age_r _a "$1"; [ "$_a" -ge 0 ] || return 0
    pause_clock_clear "$1"; inbox_release "$1" "$2" 2>/dev/null; return 0
}
# A PAUSE THAT DID NOT TAKE (its turn may not be cut, or the pane was not idle once its turn was over) KEEPS THE CLOCK RUNNING
# (the pane has held the relaunch that long, whatever its turn does next, a restart of the turn included) and is tried again: pause/<uuid>.failed
# ("<when> <tries>") says when the last try failed and how many have; the next one is SALA_PAUSE_RETRY s after it (120 s) for the first
# SALA_PAUSE_TRIES (5) failed tries, then SALA_PAUSE_AFTER s apart. A failed try gives nothing up: the pane is tried until it is free, paused or relaunched, or its relaunch passes SALA_HOLD_MAX (THE CAP).
pause_failed() {  # <uuid> → one more failed try, now
    local f="$SALA_PAUSE_DIR/$1.failed" _t="" _c="" _n; _now_r _n
    { read -r _t _c < "$f"; } 2>/dev/null || :
    [[ $_c =~ ^[0-9]+$ ]] || _c=0
    mkdir -p "$SALA_PAUSE_DIR" 2>/dev/null
    printf '%s %s\n' "$_n" $(( _c + 1 )) > "$f.t.${BASHPID:-$$}" 2>/dev/null && mv -f "$f.t.${BASHPID:-$$}" "$f"
    return 0
}
pause_retry_in_r() {  # <var> <uuid> → seconds until the next try is allowed after a failed one; 0 when none failed or the wait is over
    local _v="$1" _f="$SALA_PAUSE_DIR/$2.failed" _t="" _c="" _n _g _a; _now_r _n
    { read -r _t _c < "$_f"; } 2>/dev/null || :
    if ! [[ $_t =~ ^[0-9]+$ && $_c =~ ^[0-9]+$ ]]; then printf -v "$_v" '%s' 0; return 0; fi
    _g=$SALA_PAUSE_RETRY; [[ $_g =~ ^[0-9]+$ ]] || _g=120
    if [ "$_c" -ge "${SALA_PAUSE_TRIES:-5}" ] 2>/dev/null; then pause_after_r _a; if [ "$_a" -gt 0 ]; then _g=$_a; fi; fi
    _g=$(( _t + _g - _n )); [ "$_g" -gt 0 ] || _g=0
    printf -v "$_v" '%s' "$_g"
}
pause_retry_words() {  # <uuid> → "; the pause is tried again in 2 min (failed try 1)" for the line that says a pause did not take
    local r c; pause_retry_in_r r "$1"; pause_tries_r c "$1"
    printf '; the pause is tried again in %s (failed try %s)' "$(hold_age_words "$r")" "$c"
}
pause_tries_r() {  # <var> <uuid> → how many tries of this stretch failed so far
    local _f="$SALA_PAUSE_DIR/$2.failed" _t="" _c=""
    { read -r _t _c < "$_f"; } 2>/dev/null || :
    [[ $_c =~ ^[0-9]+$ ]] || _c=0
    printf -v "$1" '%s' "$_c"
}
pause_tasks_only() {  # <claude-pid> → 0 when that claude's pause marker says its turn had ended and only background work (subagents, shells) held the row busy
    compgen -G "$SALA_PAUSE_DIR/*.paused" >/dev/null 2>&1 || return 1
    local sid t=""; registry_field_r sid "$1" sessionId; [ -n "$sid" ] && [ "$sid" != null ] || return 1
    _kv_first_r t "$SALA_PAUSE_DIR/$sid.paused" tasks; [ "$t" = 1 ]
}
pause_due() {  # <uuid> → 0 when the pane's clock has run SALA_PAUSE_AFTER seconds and no failed try is still being waited out (read only: the retry worker and watch ask before they try a pane)
    local a t r; pause_after_r a; [ "$a" -gt 0 ] || return 1
    pause_clock_age_r t "$1"; [ "$t" -ge "$a" ] || return 1
    pause_retry_in_r r "$1"; [ "$r" -le 0 ]
}
pause_next_in_r() {  # <var> <uuid>… → seconds until the first of these panes' clocks is due (a failed try's retry wait included), or -1 (none is running): the retry worker's sleep
    local _v="$1" a t u r best=-1; shift; pause_after_r a; [ "$a" -gt 0 ] || { printf -v "$_v" '%s' -1; return 0; }
    for u in "$@"; do
        [ -n "$u" ] || continue; pause_clock_age_r t "$u"; [ "$t" -ge 0 ] || continue
        t=$(( a - t )); pause_retry_in_r r "$u"; [ "$r" -le "$t" ] || t=$r   # the later of the two
        [ "$t" -ge 1 ] || t=1
        if [ "$best" -lt 0 ] || [ "$t" -lt "$best" ]; then best=$t; fi
    done
    printf -v "$_v" '%s' "$best"
}
pause_active() {  # <claude-pid> → 0 while this claude's session is paused: its marker names this pid and is younger than SALA_PAUSE_TTL
    compgen -G "$SALA_PAUSE_DIR/*.paused" >/dev/null 2>&1 || return 1
    local sid at="" pid="" n; registry_field_r sid "$1" sessionId; [ -n "$sid" ] && [ "$sid" != null ] || return 1
    _kv_first_r pid "$SALA_PAUSE_DIR/$sid.paused" pid; [ "$pid" = "$1" ] || return 1
    _kv_first_r at "$SALA_PAUSE_DIR/$sid.paused" at; [[ $at =~ ^[0-9]+$ ]] || return 1
    local c=""; _kv_first_r c "$SALA_PAUSE_DIR/$sid.paused" cut   # a mark to cut, not acted on yet: void once the sala run that made it is gone
    [ -z "$c" ] || [ "$c" = "$$" ] || proc_alive "$c" || return 1
    _now_r n; [ $(( n - at )) -le "$SALA_PAUSE_TTL" ]
}
pause_cut_mine() {  # <claude-pid> → 0 while this sala run has marked that claude's running turn to be cut at its relaunch
    pause_active "$1" || return 1
    local sid c=""; registry_field_r sid "$1" sessionId; _kv_first_r c "$SALA_PAUSE_DIR/$sid.paused" cut; [ "$c" = "$$" ]
}
pause_uncut() {  # <claude-pid> → a marked pane that is left as it is after all: the mark goes, nothing was stopped
    pause_cut_mine "$1" || return 0
    local sid; registry_field_r sid "$1" sessionId; rm -f "$SALA_PAUSE_DIR/$sid.paused" 2>/dev/null; return 0
}
pause_reason_ok() {  # <skip reason> → 0 when a turn or its background work explains it (a reason a pause may end), 1 for any other hold (a dialog, a rest, no registry status)
    case "$1" in
        "registry says 'busy'"*|"registry says 'shell'"*|"a turn is running"*|"a subagent is running"*|"a background task is running"*|"background work in flight"*|"background work is running"*|"a background agent or task wrote"*) return 0;;
    esac
    return 1
}
pane_runs_op() {  # <claude-pid> → 0 when a process under this claude is a `sala op …` call (the session is in the middle of an operation of its own)
    ps -e -o pid=,ppid=,args= 2>/dev/null | awk -v root="$1" '
        { p=$1; pp[p]=$2; a=$0; sub(/^[ ]*[0-9]+[ ]+[0-9]+[ ]+/, "", a); args[p]=a }
        END { for (p in pp) { q=p; n=0; while (q != "" && q > 1 && n++ < 40) { if (q == root) { if (p != root && args[p] ~ /(^|[ \/])(sala|salamander)[ ]+op([ ]|$)/) f=1; break } q=pp[q] } } exit !f }'
}
# pane_watched <tmux session> → 0 when a person is at the pane: a client attached to the session was active within SALA_PAUSE_QUIET
# seconds (its age in seconds in PANE_WATCHED_AGO); 1 otherwise. The one test pause_refusal_r and the stuck watch's board press share.
pane_watched() {
    local act n; _now_r n; PANE_WATCHED_AGO=""
    act=$(tmux list-clients -F '#{client_session} #{client_activity}' 2>/dev/null | awk -v s="$1" '$1==s && $2>m {m=$2} END {print m+0}')
    [ "$act" -gt 0 ] && [ $(( n - act )) -le "$SALA_PAUSE_QUIET" ] || return 1
    PANE_WATCHED_AGO=$(( n - act )); return 0
}
pause_refusal_r() {  # <var> <pane> <tmux session> <claude-pid> → why this pane must not be interrupted, in <var>; empty when it may be
    local _r="" d
    if [ -n "${SALA_SKIP_PANE:-}" ] && [ "$2" = "$SALA_SKIP_PANE" ]; then _r="it is the pane this recycle runs from"
    elif [ -n "${SALA_NO_PAUSE_PANE:-}" ] && [ "$2" = "$SALA_NO_PAUSE_PANE" ]; then _r="it is the pane that asked for this relaunch"
    elif pause_no "$3"; then _r="it is in SALA_NO_PAUSE (work that cannot be redone)"
    elif pane_prompt "$2"; then _r="a dialog or panel is showing"
    elif d=$(pane_draft "$2" "$4") && [ -n "$d" ]; then _r="unsent text is sitting at its prompt"
    elif pane_runs_op "$4"; then _r="it is in the middle of a sala op of its own"
    else
        # a person at the pane: any client attached to the session that was active within SALA_PAUSE_QUIET seconds
        if pane_watched "$3"; then _r="a client is attached and was active $PANE_WATCHED_AGO s ago"; fi
    fi
    printf -v "$1" '%s' "$_r"
}
# pane_turn_hint <pane> → 0 when the CLI's "esc to interrupt" hint shows below the input box (a narrow pane cuts it short, "esc to int…");
# the rows of the CLI's agent list down there are left out, their text is a subagent's own
pane_turn_hint() {
    local cap line i=0
    cap=$(tmux capture-pane -pe -t "$1" 2>/dev/null); _box_from_capture "$cap"
    [ "$_BOX_AT" -ge 0 ] || return 1
    while IFS= read -r line; do
        if [ "$i" -gt "$_BOX_AT" ]; then
            _sgr_strip_r line "$line"; _lstrip_r line
            case "$line" in '●'*|'◯'*) ;; *'esc to int'*) return 0;; esac
        fi
        i=$((i + 1))
    done <<< "$cap"
    return 1
}
# pane_turn_running <pane> <claude-pid> → 0 when the session's OWN turn is running, the one thing an Escape ends. The registry's 'busy' is
# no such sign: it stays 'busy' while only a background subagent runs. Either of two signs is enough: the screen's hint (pane_turn_hint),
# or, for a pane too narrow to show it, the in-session mod's `busy` probe naming the main loop among the running turns (it names it first).
pane_turn_running() {
    local rc=0
    pane_turn_hint "$1" && return 0
    mod_request "$2" busy || rc=$?
    [ "$rc" = 1 ] && [ "$(mod_reply_field "$MOD_REPLY" reason)" = turn ] || return 1
    case "$(mod_reply_field "$MOD_REPLY" holders)" in "the main loop"|"the main loop; "*) return 0;; esac
    return 1
}
# THE CUT OF A RUNNING TURN (THE PAUSE; lib/lane.sh, a capped lane): the claude is stopped by its pid, never by a key.
PAUSE_CUT=0     # 1 when the pause cuts a running turn: only then does the [paused] note say its process was ended
PAUSE_TASKS=0   # 1 when the pane is out of its turn but background work (subagents, shells) still holds its row busy: the exit that follows stops that work
PAUSE_NO=""
cut_stoppable_r() {  # <var> <pane> <claude-pid> → why that claude cannot be stopped by a signal and resumed in its pane, in <var>; empty when it can
    local _r=""
    if [ "$(proc_lane "$3")" = sdk ]; then _r="it is the sdk lane's CLI, which leaves through its driver's box, not by a signal"
    elif [ "$(tmux display -p -t "$2" '#{pane_pid}' 2>/dev/null)" = "$3" ]; then _r="the claude is the pane's own process: no shell to come back to"
    fi
    printf -v "$1" '%s' "$_r"
}
cut_ok() {  # <pane> <claude-pid> → 0 when this claude's running turn may be cut: busy on its own (no work child), no dialog, no unsent text
    local st why=""
    registry_field_r st "$2" status; [ "$st" = busy ] || return 1
    [ -z "$(work_children "$2")" ] || return 1
    ! pane_prompt "$1" || return 1
    [ -z "$(pane_draft "$1" "$2")" ] || return 1
    cut_stoppable_r why "$1" "$2"; [ -z "$why" ]
}
pause_check() {  # <pane> <claude-pid> → 0 the pane can be paused (PAUSE_CUT / PAUSE_TASKS say how), 1 it cannot (PAUSE_NO says why)
    local st
    PAUSE_CUT=0; PAUSE_TASKS=0; PAUSE_NO=""
    registry_field_r st "$2" status
    case "$st" in idle|shell) return 0;; busy) ;; *) PAUSE_NO="registry says '$st'"; return 1;; esac
    ! pane_prompt "$1" || { PAUSE_NO="a dialog or panel is showing"; return 1; }
    pane_turn_running "$1" "$2" || { PAUSE_TASKS=1; return 0; }   # no turn of its own: only background work holds the row
    cut_stoppable_r PAUSE_NO "$1" "$2"; [ -z "$PAUSE_NO" ] || return 1
    PAUSE_CUT=1
}
# pause_context <claude-pid> <uuid> → the lines the note is made of, read before the interrupt: trigger / pending / started (lib/pauseinfo.py),
# subagent (the running ones, by their .meta.json descriptions: subagent_holders) and procs (how many background processes run under the pane)
pause_context() {
    local cwd t l n secs sm
    cwd=$(proc_cwd "$1" 2>/dev/null) || cwd=""
    if [ -n "$cwd" ]; then
        t="$(transcript_dir "$2" "$cwd")/$2.jsonl"
        [ -r "$t" ] && SALA_SCRUB_PY="$SALA_SCRUB_PY" python3 -I -S "$SALA_ROOT/lib/pauseinfo.py" "$t" 2>/dev/null
    fi
    while IFS= read -r l; do [ -n "$l" ] && printf 'subagent\t%s\n' "${l#subagent }"; done < <(subagent_holders "$1" "$2" | sed 's/ (last wrote [^)]*)$//' | scrub_text)
    holders_summary_r sm "$1"; read -r n secs <<< "$sm"
    if [ "${n:-0}" -gt 0 ]; then printf 'procs\t%s\t%s\n' "$n" "$secs"; fi
    return 0
}
# pause_inbox_lines <tmux session> <uuid> → the messages waiting in the session's stackshot inbox (held through the wait, or arrived since), one
# `inbox<TAB>sender<TAB>first line` each (lib/pauseinfo.py inbox: the sender and the first line only, scrubbed); where this box does not keep the
# inbox folder (a server-mode box) only the fact: `inboxkind<TAB>hub|msg`
pause_inbox_lines() {
    local m; inbox_mode_r m
    if [ "$m" = server ] || [ ! -d "$SALA_STACKSHOT_INBOX" ]; then
        declare -F inbox_line_waiting >/dev/null 2>&1 || . "$SALA_ROOT/lib/wrapup.sh" 2>/dev/null || return 0   # (the one predicate for "a line waits": lib/wrapup.sh)
        if inbox_line_waiting "$1" "$2" && [ "$INBOX_WAIT_UNKNOWN" = 0 ] && [ -n "$INBOX_WAIT_KIND" ]; then printf 'inboxkind\t%s\n' "$INBOX_WAIT_KIND"; fi
        return 0
    fi
    SALA_SCRUB_PY="$SALA_SCRUB_PY" python3 -I -S "$SALA_ROOT/lib/pauseinfo.py" inbox "$SALA_STACKSHOT_INBOX" "$1" "$2" 2>/dev/null
    # the folder is the own board's: a line waiting on another board this machine keeps is told as its kind only (that board's folder is not read here)
    if _inbox_call waiting-others "$1" "$2" && [ -n "$INBOX_OUT" ]; then printf 'inboxother\t%s\n' "$INBOX_OUT"; fi
    return 0
}
# pause_note_text <kind words> <epoch paused> <seconds held> <context lines on stdin> → the note's text (lib/note.sh squeezes tabs and newlines
# itself); reads PAUSE_CUT for the sentence about the ended process
pause_note_text() {
    local what="$1" at="$2" held="$3" k a b trig="" subs="" calls="" bg="" procs="" msgs="" mkind="" okind=""
    while IFS=$'\t' read -r k a b; do
        case "$k" in
            trigger) trig="$a";;
            subagent) subs+="${subs:+; }$a";;
            pending) calls+="${calls:+; }$a";;
            started) bg+="${bg:+; }$a";;
            procs) procs="$a process(es) had run under the pane for up to $(hold_age_words "$b")";;
            inbox) msgs+="${msgs:+; }${a:-someone}${b:+: \"$b\"}";;
            inboxkind) mkind="$a";;
            inboxother) okind="$a";;
        esac
    done
    printf '[paused] Your turn was paused by a %s at %s (it had held the relaunch for %s); check what finished while you were away and continue.' "$what" "$(local_human "$at")" "$(hold_age_words "$held")"
    [ -z "$trig" ] || printf ' The last line you were working from: "%s".' "$trig"
    [ -z "$subs" ] || printf ' Subagents running when it was paused (the relaunch ended them: re-dispatch what is not finished): %s.' "$subs"
    [ -z "$calls" ] || printf ' Calls of that turn still waiting for a result: %s.' "$calls"
    [ -z "$bg" ] || printf ' Background work that turn had started (it may have finished while you were away; the relaunch stopped what ran): %s.' "$bg"
    [ -z "$procs" ] || printf ' %s.' "${procs^}"
    [ -z "$msgs" ] || printf ' Messages held for you while the relaunch waited, or sent since (they reach you after the relaunch; sender and first line here): %s.' "$msgs"
    [ -n "$msgs" ] || [ -z "$mkind" ] || printf ' A %s line was waiting in your inbox when you were paused; it reaches you after the relaunch.' "$mkind"
    [ -z "$okind" ] || printf ' A %s line was also waiting for you on another board; it reaches you after the relaunch.' "$okind"
    [ "$PAUSE_CUT" != 1 ] || printf ' sala ended your process in the middle of that turn to pause it: a tool call that shows as interrupted, its outcome unknown, was cut by that, nobody refused it; check whether it took effect before you run it again.'
    printf ' A release or other job that runs in its own systemd unit goes on without you: look at its result.'
}
# note_add_for <session> <uuid> <claude-pid> <text> [log words] → the id of a note left FOR that conversation (lib/note.sh's store and format; it is due
# once the conversation is live on a pid other than this one, which any relaunch does)
note_add_for() {
    local notes="$SALA_LOG_DIR/salamander-notes.tsv" id txt _t
    txt=$(printf '%s' "$4" | tr '\t\r\n' '   ' | sed 's/  */ /g; s/^ //; s/ $//')
    mkdir -p "$SALA_LOG_DIR" 2>/dev/null
    id=$( ( flock -w 30 8 || exit 1
        [ -e "$notes" ] || : >> "$notes"
        i=$(od -An -N2 -tx1 /dev/urandom | tr -d ' \n'); while grep -q "^$i"$'\t' "$notes"; do i=$(od -An -N2 -tx1 /dev/urandom | tr -d ' \n'); done
        printf '%s\t%s\t%s\t%s\t%s\t0\t0\t%s\n' "$i" "$1" "$2" "$(date +%s)" "$3" "$txt" >> "$notes" && echo "$i" ) 8>"$notes.lock" ) || return 1
    [ -n "$id" ] || return 1
    _iso_now_r _t; echo "[$_t] left: $1 $id (${5:-a relaunch paused its turn}): ${txt:0:200}" >> "$SALA_LOG_DIR/salamander-notes.log"
    printf '%s\n' "$id"
}
# pause_stop_notice <session> <uuid> <claude-pid> → the stop notice of a busy pane that is to be taken down (step one of the decided way: notice, wait
# SALA_PAUSE_AFTER s, pause the pane, hold its queued messages, restart it). ONE one-time note (text starts "[stop] ", lib/note.sh hands it
# to the live pid at once and archives it), written the first time a pass finds the pane held and pausable; `pause/<uuid>.notified` remembers it until the
# clock stops or restarts (written after the note is stored, so a failed note is tried again). Returns 0 when a notice was written now, 1 when there was one
# already, when the pause is off, or when SALA_PAUSE_AFTER is not below SALA_HOLD_MAX (the pause never comes).
pause_notice_off() { case "${SALA_STOP_NOTICE:-on}" in off|no|false|0) return 0;; esac; return 1; }   # 0 when SALA_STOP_NOTICE is off
pause_stop_notice() {
    local mark="$SALA_PAUSE_DIR/$2.notified" a txt kind
    [ ! -e "$mark" ] || return 1
    pause_notice_off && return 1   # SALA_STOP_NOTICE=off: the wait and the stop, with no notice
    pause_after_r a; [ "$a" -gt 0 ] || return 1
    pause_within_cap "$a" || return 1   # SALA_PAUSE_AFTER at or above SALA_HOLD_MAX: the pause never comes, so no notice says sala will stop the turn
    kind=$(relaunch_what "$(relaunch_kind)")
    txt="[stop] sala is about to restart this session for a $kind, and it is busy. Stop what you are doing now: start no new work and no new subagent, leave a note with \`sala note \"<next step>\"\` for anything that must go on after the restart, and end your turn with \`sala ready\` as your last call. If the turn has not ended in about $(hold_age_words "$a"), sala stops it and its running subagents and restarts the session, unless the pause is refused (a person attached, unsent text, a dialog); whatever you leave in a note comes back after the restart. Queued messages for you are held until then."
    note_add_for "$1" "$2" "$3" "$txt" "a busy pane is taken down: stop notice; one-time" >/dev/null || return 1   # the marker only after the note is stored: a failed note is tried again
    mkdir -p "$SALA_PAUSE_DIR" 2>/dev/null; : > "$mark"
    ( "$SALA_BIN" note --deliver >/dev/null 2>&1 & ) 2>/dev/null   # at once, not at watch's next tick
    return 0
}
# pause_pane <pane> <tmux session> <claude-pid> <uuid> → 0 when the pane is to be relaunched as paused, 1 when it is not (PAUSE_WHY says why;
# nothing typed or stopped, no marker, no note). PAUSE_CUT=1: its turn is running, and the pane is only MARKED here; pause_cut stops the claude
# and writes the note at the relaunch. PAUSE_CUT=0: it has no turn to cut, and its note is written now. check_pane calls it for a pane whose
# clock is due (pause_due) and that pause_refusal_r lets through.
PAUSE_WHY=""; PAUSE_AT=0; PAUSE_HELD=0
pause_pane() {
    local pane="$1" sess="$2" cpid="$3" uuid="$4" ctx i f txt
    PAUSE_WHY=""; _now_r PAUSE_AT; pause_clock_age_r PAUSE_HELD "$uuid"; [ "$PAUSE_HELD" -ge 0 ] || PAUSE_HELD=0
    if ! pause_check "$pane" "$cpid"; then
        pause_failed "$uuid"   # the clock keeps running (the pane has held the relaunch that long); the next try is SALA_PAUSE_RETRY s away
        PAUSE_WHY="$PAUSE_NO, so nothing was stopped$(pause_retry_words "$uuid")"; return 1
    fi
    [ "$PAUSE_CUT" = 1 ] || ctx=$(pause_context "$cpid" "$uuid")
    mkdir -p "$SALA_PAUSE_DIR" 2>/dev/null; f="$SALA_PAUSE_DIR/$uuid.paused"
    printf 'at=%s\npid=%s\nsession=%s\nheld=%s\n' "$PAUSE_AT" "$cpid" "$sess" "$PAUSE_HELD" > "$f.t.${BASHPID:-$$}" && mv -f "$f.t.${BASHPID:-$$}" "$f"   # first: the state the checks below read
    [ "$PAUSE_CUT" != 1 ] || { printf 'cut=%s\n' "$$" >> "$f"; return 0; }
    [ "$PAUSE_TASKS" != 1 ] || printf 'tasks=1\n' >> "$f"   # out of its turn, background work alone holds the row: is_idle_reason and pane_exit read this
    for ((i = 0; i < SALA_IDLE_SETTLE + 6; i++)); do [ -z "$(is_idle_reason "$cpid")" ] && break; sleep 1; done   # the registry's idle settle
    txt=$(is_idle_reason "$cpid")
    if [ -n "$txt" ]; then
        rm -f "$f"; pause_failed "$uuid"
        PAUSE_WHY="the pane was not idle when it was paused ($txt)$(pause_retry_words "$uuid")"; return 1
    fi
    pause_leave_note "$sess" "$uuid" "$cpid" "$ctx"
    return 0
}
pause_leave_note() {  # <tmux session> <uuid> <claude-pid> <context lines> → the [paused] note of the pause at PAUSE_AT, its id kept in the marker
    local ctx="$4" txt nid
    ctx+=$'\n'"$(pause_inbox_lines "$1" "$2")"   # read now: what was held through the wait and arrived since
    txt=$(pause_note_text "$(relaunch_what "$(relaunch_kind)")" "$PAUSE_AT" "$PAUSE_HELD" <<< "$ctx"; echo x); txt=${txt%x}
    nid=$(note_add_for "$1" "$2" "$3" "$txt") || nid=""
    printf 'note=%s\n' "$nid" >> "$SALA_PAUSE_DIR/$2.paused"
}
# pause_cut <pane> <tmux session> <claude-pid> <uuid> — the marked pane at its relaunch. Everything that kept it from being paused is asked
# again, then its claude is stopped by its pid (end_stuck_claude). → 0 stopped, the pane at its shell, the note left · 2 stopped, but the pane
# did not come back to a shell (the note is left) · 3 its turn had ended by itself: a paused pane like any other, /exit follows · 1 not paused
# (PAUSE_WHY; the claude runs on, the mark is gone, one more failed try)
pause_cut() {
    local pane="$1" sess="$2" cpid="$3" uuid="$4" f="$SALA_PAUSE_DIR/$4.paused" st why="" ctx i rc=0
    PAUSE_WHY=""; PAUSE_CUT=0; PAUSE_TASKS=0
    _kv_first_r PAUSE_AT "$f" at; _kv_first_r PAUSE_HELD "$f" held
    pause_refusal_r why "$pane" "$sess" "$cpid"
    registry_field_r st "$cpid" status
    [ -n "$why" ] || case "$st" in busy|idle|shell) ;; *) why="registry says '$st'";; esac
    if [ -z "$why" ] && [ "$st" = busy ] && pane_turn_running "$pane" "$cpid"; then
        ctx=$(pause_context "$cpid" "$uuid")   # read while the process lives: what runs under it
        end_stuck_claude "$pane" "$sess" "$cpid" cut || rc=$?
        if [ "$rc" = 0 ] || proc_gone "$cpid"; then
            sed -i '/^cut=/d' "$f"   # done: an ordinary paused marker from here on
            PAUSE_CUT=1; pause_leave_note "$sess" "$uuid" "$cpid" "$ctx"
            [ "$rc" != 0 ] || return 0
            PAUSE_WHY="$STUCK_WHY"; return 2
        fi
        why=$STUCK_WHY
    elif [ -z "$why" ]; then
        ctx=$(pause_context "$cpid" "$uuid")
        sed -i '/^cut=/d' "$f"   # out of its turn: nothing to cut
        [ "$st" != busy ] || printf 'tasks=1\n' >> "$f"
        for ((i = 0; i < SALA_IDLE_SETTLE + 6; i++)); do [ -z "$(is_idle_reason "$cpid")" ] && break; sleep 1; done
        why=$(is_idle_reason "$cpid")
        [ -n "$why" ] || { pause_leave_note "$sess" "$uuid" "$cpid" "$ctx"; return 3; }
        why="the pane was not idle once its turn ended ($why)"
    fi
    rm -f "$f"; pause_failed "$uuid"
    PAUSE_WHY="$why$(pause_retry_words "$uuid")"; return 1
}
pause_hold() {  # <uuid> <session name> → the pane's stackshot inbox is held while its relaunch waits (the hold a sweep takes right before an /exit; refreshed by every pass, so watch's 10-minute stale drop leaves it)
    inbox_touch "$1" "$2" 2>/dev/null
    return 0
}
# A relaunch says "paused" only when IT paused the pane. The marker is .paused while the pausing relaunch runs and .resumed once that relaunch
# has closed (pause_resumed), so the closure lines read after it (the retry worker's, watch's deferred list) can still say it. A LATER relaunch
# of the same pane, now idle and unpaused, is told apart by where it asks: verify_pane (lib/revive.sh) reads `live` (the .paused marker only:
# this very relaunch's pause) and, finding none, removes the .resumed marker of the earlier one, so the row of a relaunch that did not pause
# the pane, and the closure lines read after it, never carry the earlier pause. Without `live`, both markers count (the pausing relaunch's closure lines).
pause_words() {  # <uuid> [live] → "paused at 13:12, resumes on relaunch" for a pane whose pause is on record (.paused, and .resumed unless `live`), nothing otherwise
    local f at n fs=("$SALA_PAUSE_DIR/$1.paused"); _now_r n
    [ "${2:-}" = live ] || fs+=("$SALA_PAUSE_DIR/$1.resumed")
    for f in "${fs[@]}"; do
        [ -r "$f" ] || continue; _kv_first_r at "$f" at; [[ $at =~ ^[0-9]+$ ]] || continue
        ! grep -q '^cut=' "$f" 2>/dev/null || continue   # only marked: nothing was paused yet
        [ $(( n - at )) -le 1800 ] || continue   # a pause that old belongs to an earlier relaunch
        printf 'paused at %s, resumes on relaunch\n' "$(local_clock "$at")"; return 0
    done
    return 0
}
pause_resumed() {  # <uuid> → the pause is over (the pane was relaunched): the marker becomes .resumed (its words stay for the closure line); the clock goes
    pause_clock_clear "$1"; rm -f "$SALA_PAUSE_DIR/$1.tried" 2>/dev/null
    [ -r "$SALA_PAUSE_DIR/$1.paused" ] && mv -f "$SALA_PAUSE_DIR/$1.paused" "$SALA_PAUSE_DIR/$1.resumed" 2>/dev/null
    return 0
}
pause_prune() {  # watch: markers and clocks of sessions long gone
    [ -d "$SALA_PAUSE_DIR" ] && find "$SALA_PAUSE_DIR" -maxdepth 1 -type f -mmin +1440 -delete 2>/dev/null
    return 0
}
# is_idle <claude-pid> → 0 idle · 1 busy · 2 unknown (used by revive, recycle, watch)
# is_idle_reason <claude-pid> → the reason it is not idle, or empty when it is. Callers report THIS
# instead of a catch-all "busy (…)" line, so a skip says which of the four cases it was.
# scheduled_jobs <claude-pid> <uuid> → one line per session-only scheduled job (CronCreate) the session still holds:
# id \t once|recurring \t epoch (a one-shot's fire time · a recurring job's 7-day expiry) \t cron. Reported only: a job does not
# hold a relaunch back (holding a job must not make a pane immune to recycle), because `claude --resume`
# re-arms the session's jobs itself, even after "Exit and stop tasks" (tested on 2.1.289: one job, back once). Read from the
# whole transcript: a job outlives a relaunch (a one-shot made late at night was still listed by the process resumed hours later), so its age says nothing. CronCreate results name the job id, CronDelete removes it, a one-shot is gone once its
# time has passed, a recurring one after 7 days. A job a person stopped at exit still counts until then: the safe side.
scheduled_jobs() {
    local tr; tr=$(transcript_for_uuid "$2"); [ -n "$tr" ] || return 0
    python3 - "$tr" 0 <<'PYSJ' 2>/dev/null
import json, re, sys, time
from datetime import datetime, timedelta
tr, up = sys.argv[1], int(sys.argv[2]); now = time.time()
def ts(o):
    try: return datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).timestamp()
    except Exception: return 0
def field(f, lo, hi):
    out = set()
    for part in f.split(","):
        step = 1
        if "/" in part: part, st = part.split("/"); step = int(st)
        if part == "*": a, b = lo, hi
        elif "-" in part: a, b = map(int, part.split("-"))
        else: a = b = int(part)
        out.update(range(a, b + 1, step))
    return out
def next_fire(expr, after):
    m, h, dom, mon, dow = expr.split()
    M, H, D, MO, W = field(m, 0, 59), field(h, 0, 23), field(dom, 1, 31), field(mon, 1, 12), {d % 7 for d in field(dow, 0, 7)}
    t = datetime.fromtimestamp(after).replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(366):
        dm = (dom == "*" or t.day in D); dw = (dow == "*" or (t.isoweekday() % 7) in W)
        dayok = t.month in MO and ((dm and dw) if (dom == "*" or dow == "*") else (dm or dw))
        if dayok:
            for hh in sorted(H):
                for mm in sorted(M):
                    c = t.replace(hour=hh, minute=mm)
                    if c >= t: return c.timestamp()
        t = (t + timedelta(days=1)).replace(hour=0, minute=0)
    return None
uses, jobs = {}, {}
for line in open(tr, encoding="utf-8"):
    if "Cron" not in line and "Scheduled" not in line: continue
    try: o = json.loads(line)
    except Exception: continue
    if ts(o) < up: continue
    c = (o.get("message") or {}).get("content")
    if not isinstance(c, list): continue
    for b in c:
        if b.get("type") == "tool_use" and b.get("name") == "CronCreate": uses[b["id"]] = (b.get("input") or {}, ts(o))
        elif b.get("type") == "tool_use" and b.get("name") == "CronDelete": jobs.pop(str((b.get("input") or {}).get("id", "")), None)
        elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses:
            t = b.get("content"); t = t if isinstance(t, str) else json.dumps(t)
            mm = re.search(r"Scheduled (?:recurring |one-shot |one-time )?(?:job|task) ([0-9a-f]{6,})", t)
            if not mm or "Session-only" not in t: continue
            inp, at = uses[b["tool_use_id"]]
            cr = inp.get("cron", "* * * * *")
            if inp.get("recurring", True): jobs[mm.group(1)] = ("recurring", at + 7 * 86400, cr)
            else:
                f = next_fire(cr, at)
                if f: jobs[mm.group(1)] = ("once", f, cr)
for j, (k, e, cr) in jobs.items():
    if e > now: print(f"{j}\t{k}\t{int(e)}\t{cr}")
PYSJ
}
# work_children <claude-pid> → its child pids that may be work in flight, one per line. A plugin's MCP (or LSP) server is
# left out: claude starts it at launch and it runs for the session's life (a PDF server under every pane, for example), so the child-pid guess below read every pane without a Stop record busy for ever and a recycle
# skipped most panes, --force or not. Claude Code gives a plugin's processes CLAUDE_PLUGIN_ROOT in their environment
# and gives the Bash tool's shells (`bash -c source ~/.claude/shell-snapshots/…`) none; a Bash-tool shell always counts,
# whatever its environment. No stdio MCP server is configured outside a plugin on the fleet (~/.claude.json has none),
# so one would still read busy. An unreadable environ (another user's process) counts, as before.
# _children_r <var> <pid>  — the pids whose parent is <pid>, ascending, space-separated, in <var> (pgrep -P was a process per
# call, asked for every pane of every sweep). Where /proc has the per-thread children lists the shell reads them (a thread other than the
# main one may have forked the child, so every thread's list); elsewhere pgrep -P.
_children_r() {
    local f line out="" p q t
    local -a a b
    if [ -r "/proc/$2/task/$2/children" ]; then
        for f in /proc/"$2"/task/*/children; do line=""; { read -r line < "$f"; } 2>/dev/null || :; out+=" $line"; done
        a=($out); b=()
        for p in ${a[@]+"${a[@]}"}; do   # insertion sort, numeric: a handful of pids
            q=${#b[@]}; b[q]=$p
            while [ "$q" -gt 0 ] && [ "${b[q-1]}" -gt "${b[q]}" ]; do t=${b[q-1]}; b[q-1]=${b[q]}; b[q]=$t; q=$((q - 1)); done
        done
        printf -v "$1" '%s' "${b[*]-}"
    else
        out=$(pgrep -P "$2" 2>/dev/null || true); printf -v "$1" '%s' "${out//$'\n'/ }"
    fi
}
work_children() {
    local k kids kv plug
    _children_r kids "$1"
    for k in $kids; do
        # grep -qs shell-snapshots cmdline, and the environ test, read by the shell (three processes per child)
        _nul_read "/proc/$k/cmdline"
        if [[ "${_NUL[*]-}" != *shell-snapshots* ]]; then
            plug=0; _nul_read "/proc/$k/environ"
            for kv in ${_NUL[@]+"${_NUL[@]}"}; do [[ $kv == CLAUDE_PLUGIN_ROOT=* ]] && { plug=1; break; }; done
            [ "$plug" = 1 ] && continue
        fi
        echo "$k" 2>/dev/null   # (silent when the reader has left)
    done
}
# holders_run <claude-pid> [max] → lib/holders.py scan: the count on the first line, then one line per process that holds the
# pane (pid, how long it has run, its task id, the subagent that started it, its command cut to 120). Read-only, one
# python, the process table read from /proc (ps only where there is none). The process tree does the work, never the word
# "claude" (lib/holders.py has the rules). Prints "0" when it cannot tell.
holders_run() {
    SALA_REG_DIR="$SALA_REG_DIR" SALA_PROJECTS="$SALA_PROJECTS" SALA_SCRUB_PY="$SALA_SCRUB_PY" \
        python3 -I -S "$SALA_ROOT/lib/holders.py" scan "$1" --max "${2:-5}" 2>/dev/null || echo 0
}
# holders_inline <claude-pid> → the holders on one line for a skip reason ("pid 12, up 5 h: cmd · pid 15, …"), nothing when none
holders_inline() {
    local out l s=""; local -a a
    out=$(holders_run "$1" 3) || return 0
    mapfile -t a <<< "$out"
    [ "${a[0]:-0}" -gt 0 ] 2>/dev/null || return 0
    for l in "${a[@]:1}"; do s+="${s:+ · }$l"; done   # " · " between holders: a command has its own ; and |
    printf '%s\n' "$s" 2>/dev/null
}
# THE DEFERRED-PANE BULLET: a recycle's posts name a pane that is held, whether in the first
# post, the "n deferred" post or a 🔄 follow-up, with ONE short reason and the same text in all three:
#   <session>: busy for <age>; sala relaunches it once it is free                            (a turn or a dialog is running)
#   <session>: its <n> background tasks ran for <age>; sala relaunches it once they finish   (holders under a registry 'shell' state;
#                                                                                             "its 1 background task ran for …" for one)
# No pid, uptime, task id or command in a post: holders_inline's detail stays in the skip reason (is_idle_reason, what `sala ready`
# and the logs print) and in ~/.claude/salamander-revive.log, whose rlog lines keep it. hold_bullet only WORDS a post; what the code
# parses (transient_skip, the deferred rows' reason, "background work is running") still reads the raw reason, unchanged.
hold_age_words() {  # <seconds> → "35 min" · "2 h" · "3 days": short words, rounded down, never below 1 min
    local s=${1:-0}; [[ $s =~ ^[0-9]+$ ]] || s=0
    if [ "$s" -lt 3600 ]; then echo "$(( s < 60 ? 1 : s / 60 )) min"
    elif [ "$s" -lt 86400 ]; then echo "$(( s / 3600 )) h"
    else plural $(( s / 86400 )) day; fi
}
# holders_summary_r <var> <claude pid> → "<n> <seconds the oldest holder has run>" in <var> ("0 0" when nothing holds the pane or it cannot be read)
holders_summary_r() {
    local _o
    _o=$(SALA_REG_DIR="$SALA_REG_DIR" SALA_PROJECTS="$SALA_PROJECTS" SALA_SCRUB_PY="$SALA_SCRUB_PY" python3 -I -S "$SALA_ROOT/lib/holders.py" scan "$2" --summary 2>/dev/null) || _o=""
    [[ $_o =~ ^[0-9]+\ [0-9]+$ ]] || _o="0 0"
    printf -v "$1" '%s' "$_o"
}
# hold_bullet <session> <claude pid> <raw reason> → the bullet above on stdout; return 1 (nothing printed) for a reason that is neither
# kind (a draft, a prompt, a rest, a refusal…), which the caller words as before. The reason picks the kind: a registry 'shell' state or a
# background task / work / agent → "background tasks" when processes hold the pane now (the oldest one's run time is the age), else
# "busy"; a turn or a dialog (registry busy, "a turn is running") → "busy", its age how long the pane has HELD the relaunch: the longer of the
# time since the registry's last status change and the pause's clock (pause_clock_age_r), which a turn that ends and starts again does not
# reset. A pane that may be paused says when ("(sala pauses it at 1 min held)", and once that time has passed "(past the 1 min pause point,
# sala is retrying the pause)"): pause_bullet_r. A pane that is idle in the registry and held by work no process shows, with no clock,
# has no age worth stating: "busy; sala relaunches it once it is free".
# The age is read when the bullet is made, so a post that repeats an old bullet makes it again (hold_bullet_fresh).
pause_within_cap() { local _m; hold_max_r _m; [ "$_m" -eq 0 ] || [ "$1" -lt "$_m" ]; }   # <SALA_PAUSE_AFTER in s> → 0 when the pause point comes before SALA_HOLD_MAX (THE CAP stops the pause there)
pause_bullet_r() {  # <var> <session> <uuid> → " (sala pauses it at 1 min held)" for a pane the pause may end, else nothing
    local _a _t; printf -v "$1" '%s' ""
    pause_after_r _a; [ "$_a" -gt 0 ] && pause_within_cap "$_a" || return 0
    pause_scope_ok "${2%%:*}" || return 0
    [ -z "${3:-}" ] || ! hold_over "$3" "${SALA_SET:-}" || return 0   # past the cap (THE CAP) no pause is tried
    _t=-1; [ -z "${3:-}" ] || pause_clock_age_r _t "$3"
    if [ "$_t" -ge "$_a" ]; then printf -v "$1" ' (past the %s pause point, sala is retrying the pause)' "$(hold_age_words "$_a")"
    else printf -v "$1" ' (sala pauses it at %s held)' "$(hold_age_words "$_a")"; fi
}
hold_bullet() {
    local sess="$1" pid="${2:-}" why="${3:-}" kind n=0 secs=0 st="" stamp="" age="" sm uu="" pw="" pc=-1
    case "$why" in
        "parked in background job"*) return 1;;
        *"registry says 'shell'"*|*"a background task is running"*|*"background work in flight"*|*"background work is running"*|*"background agent or task wrote"*) kind=tasks;;
        *"registry says '"*|*"a turn is running"*|*"a subagent is running"*) kind=busy;;
        *) return 1;;
    esac
    if [ -n "$pid" ] && [ "$pid" != 0 ]; then
        registry_conv_r uu "$pid"; [ "$uu" != null ] || uu=""
        pause_bullet_r pw "$sess" "$uu"
        if [ "$kind" = tasks ]; then holders_summary_r sm "$pid"; read -r n secs <<< "$sm"; fi
        if [ "${n:-0}" -ge 1 ]; then
            printf '%s: its %s ran for %s%s; sala relaunches it once they finish\n' "$sess" "$(plural "$n" "background task")" "$(hold_age_words "$secs")" "$pw"; return 0
        fi
        registry_field_r st "$pid" status; registry_field_r stamp "$pid" statusUpdatedAt
        if [ -n "$st" ] && [ "$st" != idle ] && [ -n "$stamp" ]; then _stamp_age_r age "$stamp"; fi
        [ -z "$uu" ] || pause_clock_age_r pc "$uu"
        if [ "$pc" -gt "${age:--1}" ]; then age=$pc; fi   # held since the clock started, not since the turn last restarted
    fi
    printf '%s: busy%s%s; sala relaunches it once it is free\n' "$sess" "${age:+ for $(hold_age_words "$age")}" "$pw"
}
# hold_bullet_fresh <session> <stored bullet> → the bullet made again from the pane as it is now (its age and pause words live), for a post that
# repeats a bullet stored when the set's first post went out; the stored one when it is no held-pane bullet or the pane cannot be read.
hold_bullet_fresh() {
    local sess="$1" b="$2" why n
    case "$b" in
        "$sess: busy"*"; sala relaunches it once it is free") why="a turn is running";;
        "$sess: its "*" ran for "*"; sala relaunches it once they finish") why="a background task is running";;
        *) printf '%s\n' "$b"; return 0;;
    esac
    n=$(hold_bullet_sess "$sess" "$why") && [ -n "$n" ] || n="$b"
    case "$n" in "$sess: busy; sala relaunches it once it is free") n="$b";; esac   # the claude could not be read just now (a relaunch in between): no age at all is worse than a stale one
    printf '%s\n' "$n"
}
# hold_bullet_sess <session> <raw reason> → hold_bullet for the claude now in that tmux session (the sweep's rows carry no pid)
hold_bullet_sess() {
    local pp c; pp=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1); c=$(claude_pid_registered "$pp" 2>/dev/null)
    hold_bullet "$1" "${c:-0}" "$2"
}
# holders_block <claude-pid> <lead line> <tail line> → the lead (<n> becomes "N background process(es)"), the holders one a
# line indented, the tail; nothing when none. The one place the wording of a holder list lives: `sala ready` and the relaunch
# notice both print it. (Builtin printf, silent when the reader has left.)
holders_block() {
    local out n l; local -a a
    out=$(holders_run "$1" 5); mapfile -t a <<< "$out"; n=${a[0]:-0}
    [ "$n" -gt 0 ] 2>/dev/null || return 0
    { printf '%s\n' "${2//<n>/$n background process(es)}"; for l in "${a[@]:1}"; do printf '  %s\n' "$l"; done; printf '%s\n' "$3"; } 2>/dev/null
    return 0
}
SALA_HOLDERS_HOWTO='Stop them first if they are not needed: TaskStop <task id> for a background task (a subagent'\''s shell is in no task list of yours, TaskStop still takes its id), or `kill <pid>`.'
# own_claude_pid → the claude process the running shell sits under, via the registry (a Bash tool call, a hook)
own_claude_pid() {
    local p=$$ line s
    while [ -n "$p" ] && [ "$p" != 0 ] && [ "$p" != 1 ]; do
        [ -r "$SALA_REG_DIR/$p.json" ] && { echo "$p"; return 0; }
        if [ -r /proc/self/stat ]; then   # the parent read from /proc by the shell, as proc_ppid does, without its subshell
            line=""; { read -r line < "/proc/$p/stat"; } 2>/dev/null || return 1
            line=${line##*) }; read -r s p _ <<< "$line"
        else p=$(proc_ppid "$p"); fi
    done; return 1
}
_ancestor_pids() {  # → this shell and every process above it, one pid per line (the way up from a call to its claude)
    local p=$$ np
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
        echo "$p"; np=""; { read -r _a _b _c np _ < "/proc/$p/stat"; } 2>/dev/null || :; p=$np
    done
}
# THE SUBAGENTS THE IDLE CHECK COULD NOT SEE. A subagent is no child process of the claude and may write nothing for many
# minutes (it waits on a long tool call), so the registry, the children and the 2-minute scratch test all read the pane as
# idle while the session's in-session mod (mod/hooks/register.ts) refuses the /exit for it. The transcript of every subagent
# the CLI starts is a file, <projects>/<slug>/<uuid>/subagents/agent-<id>.jsonl, with an <id>.meta.json beside it whose
# "finished" field is written when it ends. WHAT IS LIVE (the one rule; a subagent that crashed or was interrupted never
# writes "finished", and its transcript stays for ever):
#   · the meta does not say finished, AND the transcript was written since this claude started (an older one belonged to a process
#     that is gone: a resume leaves its files behind) and not longer ago than SALA_SUBAGENT_STALE s (default 6 h), AND
#   · it wrote within the last SALA_SUBAGENT_QUIET s (default 30 min: a subagent that waits on a tool call or a model answer writes
#     within minutes), OR a process under the pane's claude was started by it (lib/holders.py, "started by a subagent (<id>)": a
#     background shell it began and waits for: real work that writes nothing for as long as it runs).
# A subagent that is quiet for longer and has no such process is not live: it stopped without saying so. Where the rule is wrong
# the in-session mod, which reads the CLI's own task list, still refuses the exit for a running one, so the cost of a miss is one
# refused try.
: "${SALA_SUBAGENT_STALE:=21600}"
: "${SALA_SUBAGENT_QUIET:=1800}"
# A subagent that ended is not live however recently it wrote (its last write is its end), so two more signs of an end count
# besides the meta's "finished" (a killed or stopped one never gets it; on real transcripts every unfinished subagent that was
# killed had its status in the parent's notification and a user entry as its last line):
#   - the parent session transcript (<projects>/<slug>/<uuid>.jsonl) holds a <task-notification> whose <task-id> is the subagent's
#     id and whose <status> is completed, killed, failed or stopped (read from the last SALA_SUBAGENT_NOTE_BYTES of it);
#   - the subagent's own last transcript line is an assistant entry with "stop_reason":"end_turn" or "stop_sequence" (its answer).
# A subagent with neither sign is live while it wrote within SALA_SUBAGENT_QUIET (or has a process of its own under the pane).
# A subagent resumed after its notice is read as ended until the CLI writes a new notice: the in-session mod, which reads the
# CLI's own task list, still refuses the exit for it, so the cost is one refused try.
: "${SALA_SUBAGENT_NOTE_BYTES:=4000000}"
# subagents_ended <parent transcript> -> the ids of the subagents the session was told ended, one per line
subagents_ended() {
    local p="$1" nb="$SALA_SUBAGENT_NOTE_BYTES"; [[ $nb =~ ^[0-9]+$ ]] || nb=4000000
    [ -r "$p" ] || return 0
    tail -c "$nb" "$p" 2>/dev/null | grep -oP '<task-id>[A-Za-z0-9]+</task-id>.{0,700}?<status>[a-z_]+</status>' 2>/dev/null \
        | sed -nE 's#^<task-id>([A-Za-z0-9]+)</task-id>.*<status>(completed|killed|failed|stopped)</status>$#\1#p' | sort -u
}
# subagent_last_final <transcript> -> 0 when its last line is an assistant entry that ended its turn (its final answer)
subagent_last_final() {
    local l; l=$(tail -n 1 "$1" 2>/dev/null) || return 1
    [[ $l == *'"type":"assistant"'* && $l =~ \"stop_reason\":\"(end_turn|stop_sequence)\" ]]
}
# subagent_holders <claude-pid> [uuid] → one line per live subagent ("subagent <type>: <description> (last wrote under <n> min ago)"), nothing when none
subagent_holders() {
    local sid="${2:-}" cwd d f m body age lim et mt type desc now ws quiet id hl="" hlr=0 ended="" endr=0
    [ -n "$sid" ] || registry_field_r sid "$1" sessionId; [ -n "$sid" ] || return 0
    cwd=$(proc_cwd "$1") || return 0; [ -n "$cwd" ] || return 0
    d="$(transcript_dir "$sid" "$cwd")/$sid/subagents"; [ -d "$d" ] || return 0
    # how long this claude has run: the registry row's startedAt (ms), else the process's own age
    lim=$SALA_SUBAGENT_STALE; registry_field_r et "$1" startedAt; _now_r now
    if [[ $et =~ ^[0-9]+$ ]]; then et=$(( now - et / 1000 )); else et=$(proc_etime "$1" 2>/dev/null || echo 0); fi
    [ "$et" -gt 0 ] 2>/dev/null && [ "$et" -lt "$lim" ] && lim=$et
    quiet=$SALA_SUBAGENT_QUIET; [[ $quiet =~ ^[0-9]+$ ]] || quiet=1800
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        m=${f%.jsonl}.meta.json; [ -r "$m" ] || continue   # no meta: not one the CLI registered; the 2-minute scratch test sees a fresh one
        body=$(<"$m"); [[ $body =~ \"finished\"[[:space:]]*:[[:space:]]*true ]] && continue
        id=${f##*/agent-}; id=${id%.jsonl}
        [ "$endr" = 1 ] || { ended=$(subagents_ended "${d%/*}.jsonl"); endr=1; }
        [[ $'\n'$ended$'\n' == *$'\n'"$id"$'\n'* ]] && continue   # the session was told it ended (completed, killed, failed, stopped)
        subagent_last_final "$f" && continue                       # its transcript ends on a final answer
        mt=$(stat -c %Y "$f" 2>/dev/null) || continue; ws=$(( now - mt )); [ "$ws" -ge 0 ] || ws=0
        if [ "$ws" -gt "$quiet" ]; then   # quiet for long: live only while a process under the pane is one it started
            if [ "$hlr" = 0 ]; then hl=$(holders_run "$1" 50); hlr=1; fi
            [[ $hl == *"started by a subagent (${id:0:8})"* ]] || continue
        fi
        type=""; desc=""
        [[ $body =~ \"agentType\"[[:space:]]*:[[:space:]]*\"([^\"]*)\" ]] && type=${BASH_REMATCH[1]}
        [[ $body =~ \"description\"[[:space:]]*:[[:space:]]*\"([^\"]*)\" ]] && desc=${BASH_REMATCH[1]}
        age="over 6 h"
        for mt in 1 5 15 60 180 360; do [ "$ws" -lt $(( mt * 60 )) ] && { age="under $mt min"; break; }; done
        printf 'subagent %s%s (last wrote %s ago)\n' "${type:-?}" "${desc:+: ${desc:0:80}}" "$age"
    done < <(find "$d" -maxdepth 1 -name 'agent-*.jsonl' -mmin -"$(( lim / 60 + 1 ))" -print 2>/dev/null | sort)
}
# subagents_why <claude-pid> [uuid] → "a subagent is running: <one>; <two>" when subagent_holders finds any, else nothing
subagents_why() { local l s=""; while IFS= read -r l; do [ -n "$l" ] && s+="${s:+; }$l"; done < <(subagent_holders "$@"); [ -z "$s" ] || echo "a subagent is running: $s"; }
# WHAT IS IN FLIGHT, IN WORDS. A skip line that says only "busy" tells nobody what to end. The kinds counted are the CLI's own task
# types (the Stop hook's record and the in-session mod's refusal both list "<type> <status>"): subagent, monitor, shell; the rest
# (a workflow, an MCP task) is "other". <n subagents> <n monitors> <n shells> <n others> → "4 subagents, 6 monitors and 1 shell"
# (nothing when all are 0); _inflight_words adds the verb: "4 subagents, 6 monitors and 1 shell are in flight".
_count_words() {
    local -a p=(); local i last
    [ "${1:-0}" -gt 0 ] && p+=("$(plural "$1" subagent)")
    [ "${2:-0}" -gt 0 ] && p+=("$(plural "$2" monitor)")
    [ "${3:-0}" -gt 0 ] && p+=("$(plural "$3" shell)")
    [ "${4:-0}" -gt 0 ] && p+=("$(plural "$4" "other task")")
    case ${#p[@]} in
        0) return 0;;
        1) printf '%s\n' "${p[0]}";;
        *) last=${p[${#p[@]}-1]}; for ((i=0; i<${#p[@]}-1; i++)); do printf '%s' "${p[i]}"; [ "$i" -lt $((${#p[@]}-2)) ] && printf ', '; done; printf ' and %s\n' "$last";;
    esac
}
_inflight_words() {  # <n subagents> <n monitors> <n shells> <n others> → "<counts> are in flight", nothing when all are 0
    local w t=$(( ${1:-0} + ${2:-0} + ${3:-0} + ${4:-0} )); w=$(_count_words "$@"); [ -n "$w" ] || return 0
    [ "$t" = 1 ] && echo "$w is in flight" || echo "$w are in flight"
}
# _record_counts <busy record> → "<subagents> <monitors> <shells> <others>" counted from its task lines (an artifact watch is not
# work in flight, busy_state's rule)
_record_counts() {
    local l t ns=0 nm=0 nh=0 no=0 re="^task=monitor [^:]*: ${SALA_ARTIFACT_WATCH_DESC}( \\([^()]*\\))?\$"
    while IFS= read -r l; do
        case "$l" in task=*) ;; *) continue;; esac
        [[ $l =~ $re ]] && continue
        t=${l#task=}; t=${t%% *}
        case "$t" in subagent) ns=$((ns+1));; monitor) nm=$((nm+1));; shell) nh=$((nh+1));; *) no=$((no+1));; esac
    done < "$1"
    echo "$ns $nm $nh $no"
}
# _mod_task_counts <mod reply json> → the same four counts from the mod's refusal ("tasks": ["subagent running", …]), "0 0 0 0" when unreadable
_mod_task_counts() {
    local out; out=$(python3 -c 'import json,sys
try: t=json.loads(sys.argv[1]).get("tasks")
except Exception: t=None
c=[0,0,0,0]
for x in (t if isinstance(t,list) else []):
    k=str(x).split(" ")[0]; c[{"subagent":0,"monitor":1,"shell":2}.get(k,3)]+=1
print(*c)' "$1" 2>/dev/null) || out=""
    [[ $out =~ ^[0-9]+\ [0-9]+\ [0-9]+\ [0-9]+$ ]] && echo "$out" || echo "0 0 0 0"
}
# busy_cause <claude-pid> <registry status> → what a registry row that is not idle stands for. 'waiting' is a dialog open in the pane;
# 'busy' is a turn, said with its age (the row's last status change) and what the session's Stop hook recorded in flight when its last turn
# ended (busy/<uuid>: the CLI's own task list, whatever stretch it is for), else the subagents the transcripts show running; any other
# status keeps the old words. The text never holds the phrases hold_bullet and the retry worker read as background work
# ("a background task is running", "background work in flight/is running").
busy_cause() {
    local st="$2" stamp age="" sid c w="" n ns nm nh no
    case "$st" in
        waiting) echo "a dialog is open: the pane waits for an answer"; return 0;;
        busy) ;;
        *) echo "a turn or a dialog is running"; return 0;;
    esac
    registry_field_r stamp "$1" statusUpdatedAt; [ -n "$stamp" ] && _stamp_age_r age "$stamp"
    c="a turn is running"; [ -n "$age" ] && c+=" for $(hold_age_words "$age")"
    registry_field_r sid "$1" sessionId
    if [ -n "$sid" ] && [ -r "$SALA_BUSY_DIR/$sid" ]; then
        read -r ns nm nh no <<< "$(_record_counts "$SALA_BUSY_DIR/$sid")"
        w=$(_count_words "$ns" "$nm" "$nh" "$no"); [ -z "$w" ] || c+="; in flight when its last turn ended: $w"
    fi
    if [ -z "$w" ] && [ -n "$sid" ]; then n=$(_nlines "$(subagent_holders "$1" "$sid")"); [ "$n" -gt 0 ] && c+="; $(plural "$n" subagent) running"; fi
    echo "$c"
}
is_idle_reason() {   # <claude-pid> [idle stamp, as is_idle takes it] → why the pane is not idle; nothing when it is
    local st stamp age sid d hs hl jp jwhy
    registry_field_r st "$1" status; [ -n "$st" ] || { echo "no registry status for pid $1 — cannot confirm idle"; return; }
    # a PARKED pane ("a pane parked on a background job" above): its own status is always 'shell', so the job's state
    # is the session's — idle when the job is idle, the job's reason otherwise
    if parked_job_pid_r jp "$1"; then
        jwhy=$(is_idle_reason "$jp"); parked_job_r hl "$1"
        [ -z "$jwhy" ] || echo "parked in background job ${hl:0:8}: $jwhy"
        return 0
    fi
    # A PANE MARKED TO BE CUT (THE PAUSE above): to the run that stops its claude at the relaunch it holds nothing, unless a dialog came up
    [ "$st" != waiting ] && pause_cut_mine "$1" && return 0
    # A PAUSED PANE: out of its turn, and what it left running is what the relaunch cuts: idle, or shell for background work alone, for
    # the settle time is idle here, whatever else holds it
    # (a pane whose turn had ended, with only background work holding the row 'busy': its marker says tasks=1)
    if { [ "$st" = idle ] || [ "$st" = shell ] || { [ "$st" = busy ] && pause_tasks_only "$1"; }; } && pause_active "$1"; then
        registry_field_r stamp "$1" statusUpdatedAt; _stamp_age_r age "$stamp"
        [ "$age" -ge "$SALA_IDLE_SETTLE" ] || echo "idle for only ${age}s (a just-interrupted turn may not have flipped the registry yet)"
        return 0
    fi
    if [ "$st" = shell ]; then   # the turn is over and background shell(s) hold the pane: name them
        hl=$(holders_inline "$1"); echo "registry says 'shell' (background shells or tasks hold the pane)${hl:+; running under it: $hl}"; return
    fi
    # THE CALLER'S OWN TURN (SALA_IDLE_OWN_TURN=1, set by `retire --self` when the target is the session the command runs in): the registry's "busy" is then
    # the very turn that made this call, so it is not a reason. Only that: a dialog ("waiting"), a background shell, a child process and the rest still are, except
    # that the processes on this call's own way up to the claude (the Bash call itself) are not counted as children, and the scratch-folder check is left out
    # (the call's own tool output is what it would find). The settle time and the session's ready word describe an idle stretch and are not read for a turn.
    local own_turn=0; [ "${SALA_IDLE_OWN_TURN:-0}" = 1 ] && [ "$st" = busy ] && own_turn=1
    [ "$st" = "idle" ] || [ "$own_turn" = 1 ] || { echo "registry says '$st' ($(busy_cause "$1" "$st"))"; return; }
    registry_field_r stamp "$1" statusUpdatedAt
    if [ "$own_turn" = 0 ]; then
        _stamp_age_r age "$stamp"
        [ "$age" -ge "$SALA_IDLE_SETTLE" ] || { echo "idle for only ${age}s (a just-queued turn may not have flipped the registry yet)"; return; }
        # the session said ready: its call, for shells and tasks. A running subagent is not its call: the in-session mod refuses the exit for it
        # (subagent_holders), so it is named here, the pane is held, and the retry that follows is not a loop that cannot end
        registry_field_r sid "$1" sessionId; [ -n "$sid" ] && ready_for "$sid" && { subagents_why "$1" "$sid"; return 0; }
    else registry_field_r sid "$1" sessionId; fi
    local kids; _children_r kids "$1"
    if [ -n "$kids" ]; then
        # 2.1.28x: "← for agents" parks the conversation into a background fork under the CLI's own daemon (a child
        # of this process, registry parkedJobId = the fork's uuid, the bridge id moves to the fork's row). It reads
        # as a busy child forever; name it, the operator has to return/close it from the pane
        local parked; registry_field_r parked "$1" parkedJobId; [ "$parked" = null ] && parked=""
        if [ -n "$parked" ]; then echo "conversation parked to a background fork ($parked) — the CLI daemon under this pane holds its bridge; open the pane's background view (← for agents) and return or end the fork"; return; fi
    fi
    # THE STOP HOOK'S RECORD (lib/hook.sh): for the idle stretch the registry is in now, the session's own list of what
    # its last turn left in flight — exact where the two guesses below are not: a long-lived child reads busy for ever (a pane
    # skipped by every recycle), a background job quiet for 2 min reads idle (its work cut at /exit). No record for this
    # stretch (busy_state 2: hook not registered, flip not stamped, a turn ended since without it) → the guesses, as before.
    # Neither sees a job started with `setsid nohup`: it has left claude's process tree and its task registry alike.
    # THE RESCUE (lib/revive.sh --rescue, SALA_RESCUE=1): the record is the Stop hook's copy of the CLI's task
    # registry, and that registry keeps a row for a shell stopped by hand or a subagent long gone (stale rows,
    # no child process, a session stuck on a dead lane). Under --rescue, and
    # only then, a record that lists work while NO child process runs under the claude is read as stale and passed over;
    # the live readings below (a child, a scratch file written in the last 2 min) still hold. A relaunch without the flag
    # trusts the record as before.
    if [ -n "$sid" ]; then   # as lists, never a bare call: a caller under `set -e` (tests/smoke.sh) must survive busy_state's 2
        hs=$(busy_state "$1" "$sid" "${2:-$stamp}") && { if [ "${SALA_RESCUE:-0}" = 1 ] && [ -z "$(work_children "$1")" ]; then hs=""; else echo "$hs"; return 0; fi; } || case $? in 1) [ "$own_turn" = 1 ] || subagents_why "$1" "$sid"; return 0;; esac   # a record with nothing in flight lists no subagent
    fi
    if [ "$own_turn" = 1 ]; then kids=$(work_children "$1" | { grep -vxF -f <(_ancestor_pids) || :; } | tr '\n' ' ')   # the call's own way up is not work in flight
    else kids=$(work_children "$1" | tr '\n' ' '); fi   # a plugin's MCP server is not work in flight (work_children)
    if [ -n "$kids" ]; then hl=$(holders_inline "$1"); echo "a background task is running (child pids: ${kids% })${hl:+; running under it: $hl}"; return; fi
    if [ -n "$sid" ] && [ "$own_turn" = 0 ]; then
        while IFS= read -r d; do
            [ -d "$d" ] && [ -n "$(find "$d" -type f -mmin -2 -print -quit 2>/dev/null)" ] && { echo "a background agent or task wrote to $(basename "$d") in the last 2 min"; return 0; }
        done < <(session_scratch_dirs "$1" "$sid")
        subagents_why "$1" "$sid"   # a subagent that is quiet for longer than that (the transcript's own record, subagent_holders)
    fi
    return 0   # idle: the status is 0 on every path, so a caller under `set -e` may capture the reason
}
is_idle() {  # <claude-pid> [idle stamp] → 0 idle · 1 busy · 2 unknown. Unknown is NEVER idle. [idle stamp]: the Stop hook's record counts as current for it, not for the row's (lib/plugin-reload.sh reload_idle_stamp_r)
    local st stamp age sid d kids jp
    registry_field_r st "$1" status; [ -n "$st" ] || return 2
    if parked_job_pid_r jp "$1"; then is_idle "$jp"; return; fi   # a parked pane is idle when its job is
    [ "$st" = "idle" ] || return 1
    # registry "idle" = main turn not running; background Bash/Monitor/Agent work leaves it idle
    # while the session is mid-flight, and /exit would kill that work → the Stop hook's record, else three extra checks:
    registry_field_r stamp "$1" statusUpdatedAt
    _stamp_age_r age "$stamp"
    [ "$age" -ge "$SALA_IDLE_SETTLE" ] || return 1
    registry_field_r sid "$1" sessionId; [ -n "$sid" ] && ready_for "$sid" && { [ -z "$(subagent_holders "$1" "$sid")" ]; return; }
    _children_r kids "$1"   # (never a failing status: a caller under `set -e`, tests/smoke.sh, must survive "no children")
    if [ -n "$kids" ]; then local parked; registry_field_r parked "$1" parkedJobId; [ -n "$parked" ] && [ "$parked" != null ] && return 1; fi   # parked: as in is_idle_reason
    if [ -n "$sid" ]; then busy_state "$1" "$sid" "${2:-$stamp}" >/dev/null && return 1 || case $? in 1) [ -z "$(subagent_holders "$1" "$sid")" ]; return;; esac; fi
    [ -z "$(work_children "$1")" ] || return 1   # a plugin's MCP server is not work in flight (work_children)
    if [ -n "$sid" ]; then
        while IFS= read -r d; do
            [ -d "$d" ] && [ -n "$(find "$d" -type f -mmin -2 -print -quit 2>/dev/null)" ] && return 1
        done < <(session_scratch_dirs "$1" "$sid")
        [ -z "$(subagent_holders "$1" "$sid")" ] || return 1
    fi
    return 0
}
# sidecar_uuid_for_session <tmux-session> → the conversation last bound to that session
sidecar_uuid_for_session() { local _u; [ -r "$SALA_SIDECAR" ] || return 1; _tsv_col_r _u "$SALA_SIDECAR" "$1" 2; printf '%s\n' "$_u"; }

# ── pane-map ledger ───────────────────────────────────────────────────────────
# THE MAP IS A LEDGER (after a reboot once brought back only some of the sessions: a resurrect save
# during the shutdown kept a few and became `last`, then the first post-boot `revive --save-map` rebuilt the map from what
# was alive and dropped the other rows for good). Only honored paths change it, and ABSENCE NEVER REMOVES A ROW: a
# crash, a force-quit, a dead claude or a missing tmux session leaves its row in place, so the session can be brought
# back (`sala restore`). Rows: tmux_session \t uuid \t name \t cwd — the 4th column is new, so a session
# can be recreated in its own directory; the first three keep their order, so every reader of the old 3-column map
# (sidecar_uuid_for_session, spawn --list, revive's ordered_panes and shell branch, watch, rename, retire) reads on. The
# file is $SALA_SIDECAR (the XDG state dir; see SALA_STATE_DIR above and ledger_migrate at the end of this file).
# The honored paths and their ops:
#   add     `spawn`, `unpark`                                        adopt   `sala adopt NAME` (a session made by hand)
#   rename  `sala rename` (a row the map has; never adds one)          retire  `sala retire`, `sala close-shell` and `sala forget-row` — the only paths that drop a row
#   follow  the ONE change an observation may make: the live claude in a mapped session reports a different conversation
#           than the row (a /clear, a hand --resume); write_sidecar (revive --save-map) applies it from the live registry,
#           unless another row carries that conversation (refused: one conversation, one row). The same op writes the
#           folder a caller named for a relaunch (`revive --cwd DIR`, `wake --cwd DIR`) or a back agent's role gives (ledger_cwd below)
# and only on the fleet's tmux server (see THE FLEET'S TMUX SERVER below).
# Every write goes through ledger_write: flock on the map's .lock (fd 6; 8 is the inbox lock, 9 the recycle lock), a temp
# file next to the map (same filesystem, so the mv is atomic, and no /tmp quota), a failed write aborts without touching
# the map, an empty result never replaces a non-empty map (only a retire of the last row may empty it), the previous map
# goes to map-history/ (kept as long as resurrect keeps its snapshots), and one line per change goes to the ledger log:
# time, op, session, old → new, caller. A write that changes nothing writes nothing.
SALA_LEDGER_LOG="${SALA_SIDECAR%.tsv}.log"
_dir "$SALA_SIDECAR" _SALA_STATE_PARENT; SALA_LEDGER_HISTORY="$_SALA_STATE_PARENT/map-history"
ledger_row() { local _r; [ -r "$SALA_SIDECAR" ] || return 0; _tsv_row_r _r "$SALA_SIDECAR" "$1"; [ -n "$_r" ] && printf '%s\n' "$_r"; return 0; }   # <session> → its row, or nothing
ledger_uuid_rows() { [ -n "${1:-}" ] && [ -r "$SALA_SIDECAR" ] || return 0; awk -F'\t' -v u="$1" -v s="${2:-}" '$2==u && $1!=s {print $1}' "$SALA_SIDECAR" | paste -sd, -; }   # <uuid> [but session] → the sessions whose row carries it, comma-separated
ledger_desc() { [ -n "$1" ] || { echo "—"; return; }; local s u n c; IFS=$'\t' read -r s u n c <<< "$1"; echo "$u (${n:-?}, ${c:-?})"; }   # <row> → "uuid (name, cwd)"
ledger_log() {  # <op> <session> <old → new> — one line per change
    local who; who="${SALA_LEDGER_CALLER:-$(lock_who 2>/dev/null)}"; [ -n "${sub:-}" ] && who="$who, sala $sub"
    _mkparent "$SALA_LEDGER_LOG"
    printf '%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$1" "$2" "$3" "$who" >> "$SALA_LEDGER_LOG" 2>/dev/null || true
}
# EXACT TMUX SESSION TARGETS: a session NAME is never handed to tmux as a plain `-t NAME`. tmux reads a plain target
# loosely: a name that is a number is a WINDOW INDEX of the caller's own session (a stray session `0` was read as the
# caller's window 0: `sala retire 0 --dry-run` named the caller's own pane, and a retire with the old --force would have ended it), a name
# can match a window NAME in the caller's session, and a name with no exact session prefix-matches another one (`work`
# → `work-a`). A leading `=` makes the match exact, but a window or pane target (list-panes, display, send-keys,
# capture-pane) reads a bare `=0` as a window again; only the session-qualified `=0:` is exact there. So a session-type
# target (has-session, kill-session, rename-session, attach) is `=NAME` and a window or pane type one is `=NAME:`
# (`=NAME:0` for its window 0). A target that is already a pane id (%N) or the caller's own $TMUX_PANE needs neither.
# tests/syntax.sh fails on a tmux call that targets a session variable bare; tests/tmux-exact.sh runs the cases.
# An EMPTY name prints a bare `=`, which tmux refuses: `=:` alone would read as the caller's own session.
tmux_sess_t() { printf '=%s' "$1"; }                                                    # <session> → `=session`
# tmux_server_up → 0 when a tmux server answers, with sessions or without. The bare `tmux has-session` (no -t) is NOT that test: it exits 1
# on a RUNNING server that holds zero sessions (tmux.service sets exit-empty off, so such a server stays up after its last session ends),
# which read as "no tmux server running". `list-sessions` exits 0 on a server with no session and 1 only when none runs.
tmux_server_up() { tmux list-sessions >/dev/null 2>&1; }
tmux_win_t() { if [ -n "${1:-}" ]; then printf '=%s:%s' "$1" "${2:-}"; else printf '='; fi; }   # <session> [window] → `=session:` (its active window and pane) or `=session:window`
# spawn_in_flight <session> <pane or tmux target> [window seconds] → 0 when the session is a spawn still to land its pane-map row (rename's
# THE SPAWN WINDOW, and the watch's unmapped report, which waits the same way before it calls a session unmapped): a spawn operation for the
# name queued, running or waiting (the marker under $SALA_STATE_DIR/ops, exact), or a tmux session created under <window> seconds ago
# (default SALA_RENAME_YOUNG, 120; a spawn run by hand has no marker). One definition: the two callers differ only in the window they pass.
spawn_in_flight() {
    local f created
    for f in "$SALA_STATE_DIR"/ops/*.op; do
        [ -e "$f" ] || continue
        [ "$(_kv_first "$f" verb)" = spawn ] && [ "$(_kv_first "$f" arg)" = "$1" ] || continue
        case "$(_kv_first "$f" state)" in queued|running|waiting) return 0;; esac
    done
    created=$(tmux display -p -t "$2" '#{session_created}' 2>/dev/null || true)
    case "$created" in ''|*[!0-9]*) return 1;; esac
    [ $(( $(date +%s) - created )) -lt "${3:-${SALA_RENAME_YOUNG:-120}}" ]
}
# THE FLEET'S TMUX SERVER: a probe tmux server started WITH ~/.tmux.conf had tmux-continuum
# restore the fleet's layout into it, and the config's hooks (post-restore-all `sala revive`, post-save-all `sala revive
# --save-map`, session-created/closed/renamed `sala snapshot`) ran sala against that server: tmux gives a hook's job
# TMUX=<that server's socket>, so every tmux call sala made read the probe's panes, and many follows written into the
# shared map in seconds scrambled conversation ids across the fleet (one stayed wrong for hours). The map
# and the resurrect restore point belong to ONE server, the fleet's: the default socket, ${TMUX_TMPDIR:-/tmp}/tmux-<uid>/
# default, or SALA_TMUX_SOCKET (the config or the environment: the suites' private sockets, a nonstandard setup). revive
# and snapshot (lib/revive.sh, lib/snapshot.sh: the hooks' entry points, recycle included) leave quietly on any other
# server (fleet_only), and ledger_write refuses every map write there. The server is asked first (what sala's own tmux
# calls reach, even through a wrapper), then $TMUX; no server at all is the fleet's: plain tmux would start that one.
fleet_socket() { echo "${SALA_TMUX_SOCKET:-${TMUX_TMPDIR:-/tmp}/tmux-$EUID/default}"; }
tmux_socket() { local s; s=$(tmux display -p '#{socket_path}' 2>/dev/null) || s=""; [ -n "$s" ] || { s=${TMUX:-}; s=${s%%,*}; }; echo "$s"; }   # the server sala's tmux calls reach, or nothing
on_fleet_server() {  # → 0 when sala's tmux calls reach the fleet's server (or no server at all); the socket seen in FLEET_SOCKET_SEEN
    local f r; FLEET_SOCKET_SEEN=$(tmux_socket); [ -n "$FLEET_SOCKET_SEEN" ] || return 0; f=$(fleet_socket)
    [ "$FLEET_SOCKET_SEEN" = "$f" ] && return 0
    r=$(readlink -f "$f" 2>/dev/null) && [ -n "$r" ] && [ "$(readlink -f "$FLEET_SOCKET_SEEN" 2>/dev/null)" = "$r" ]   # /tmp → /private/tmp (macOS)
}
fleet_only() {  # <what> — an entry point's guard: on another server, one ledger-log line (and one on a terminal), exit 0
    on_fleet_server && return 0
    ledger_log "skipped($1)" - "not the fleet's tmux server: $FLEET_SOCKET_SEEN (the fleet's is $(fleet_socket))"
    [ -t 2 ] && echo "sala $1: not the fleet's tmux server ($FLEET_SOCKET_SEEN, the fleet's is $(fleet_socket)) — nothing done" >&2
    exit 0
}
ledger_write() {  # <add|adopt|rename|follow|retire> <session> [args…] → 0 written (or nothing to change) · 1 failed · 2 refused
    #   add|adopt SESSION UUID [NAME] [CWD]   rename OLD NEW [UUID] [CWD]   follow SESSION UUID [CWD]   retire SESSION
    case "${1:-}" in add|adopt|rename|follow|retire) ;; *) echo "ledger_write: unknown op '${1:-}'" >&2; return 1;; esac
    if ! on_fleet_server; then   # the map is the fleet server's (above): a write seen from another server is refused
        ledger_log "refused($1)" "${2:-}" "not the fleet's tmux server: $FLEET_SOCKET_SEEN (the fleet's is $(fleet_socket))"
        echo "pane map not written: this is not the fleet's tmux server ($FLEET_SOCKET_SEEN) — $1 of '${2:-}' refused" >&2; return 2
    fi
    _mkparent "$SALA_SIDECAR"
    command -v flock >/dev/null 2>&1 || { if ledger_frozen; then _ledger_frozen_gate "$@"; else _ledger_apply "$@"; fi; return; }   # macOS base system: unserialized, like the inbox holds
    ( flock -w 30 6 || { echo "pane map not written: its lock is held (another write hung?)" >&2; exit 1; }
      if ledger_frozen; then _ledger_frozen_gate "$@"; exit; fi   # 0: a follow, deferred · 2: refused
      _ledger_apply "$@" ) 6>>"$SALA_SIDECAR.lock"
}
# THE FREEZE: a recycle (the detached driver, before its sweep) and `sala reboot` (at the pause step)
# freeze the map — a copy of its rows next to it, the roster that run must bring back, plus the owner pid, boot id,
# reason and time. While the freeze stands every write is refused with a logged line, except a follow, which is
# deferred and applied at the unfreeze: the end of the recycle driver (after its self-worker), the reboot's boot half
# after its comparison (or the dry run's end, or a halt). The roster is what the end of a recycle sweep and the boot
# half compare tmux against (ledger_compare_restore). A stale freeze — its owner dead on this boot, a recycle's from an
# earlier boot, or older than SALA_FREEZE_MAX — is cleared by `sala watch`, with a report. spawn, rename, retire, unpark
# and adopt check the freeze up front (ledger_frozen_die), so nothing is left half done.
SALA_LEDGER_FREEZE="${SALA_SIDECAR%.tsv}.freeze"; SALA_LEDGER_FROZEN="${SALA_SIDECAR%.tsv}.frozen.tsv"; SALA_LEDGER_DEFERRED="${SALA_SIDECAR%.tsv}.deferred.tsv"
: "${SALA_FREEZE_MAX:=10800}"
ledger_frozen() { [ -s "$SALA_LEDGER_FREEZE" ]; }
ledger_freeze_field() { _kv_first "$SALA_LEDGER_FREEZE" "$1"; }
ledger_freeze_line() { ledger_frozen || { echo "not frozen"; return; }; echo "frozen for a $(ledger_freeze_field reason) since $(local_human "$(ledger_freeze_field time)") (pid $(ledger_freeze_field owner_pid), by $(ledger_freeze_field by))"; }
# unit_over <system unit> → 0 only when systemd says it is failed or inactive with no job; 1 it is not over; 2 systemd did not answer
unit_over() { local s; s=$(systemctl show -p ActiveState -p Job "$1" 2>/dev/null) || return 2
    case "$s" in *Job=[1-9]*) return 1 ;; *ActiveState=failed*|*ActiveState=inactive*) return 0 ;; esac; return 1; }
# reboot_queued_unit → the unit a `sala reboot` left queued when it lost the wait for it (the marker's queued_unit), else nothing
reboot_queued_unit() { _kv_first "$SALA_LOG_DIR/salamander-reboot.marker" queued_unit 2>/dev/null; }
ledger_freeze_stale() {  # → 0 when the freeze file names an owner dead on this boot, a recycle's freeze from another boot, or one older than SALA_FREEZE_MAX
    ledger_frozen || return 1
    local pid bid t; pid=$(ledger_freeze_field owner_pid); bid=$(ledger_freeze_field boot_id); t=$(ledger_freeze_field time)
    if [ "$bid" = "$(boot_id)" ]; then [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null && [ -z "$(reboot_queued_unit)" ] && return 0
    elif [ "$(ledger_freeze_field reason)" != reboot ]; then return 0; fi   # only a reboot's freeze is meant to cross a boot
    [ $(( $(date +%s) - ${t:-0} )) -ge "$SALA_FREEZE_MAX" ]
}
# move_pending_why <name> → 0 with the reason when a move of it (lib/move.sh) is unfinished on this machine, leaving or arriving: nothing ends or renames it until then
move_pending_why() {
    [ -e "$SALA_STATE_DIR/moves/$1/journal" ] || [ -e "$SALA_STATE_DIR/moves-in/.arrivals/$1" ] || return 1
    echo "a move of it has not finished: salamander move --settle $1"
}
# move_in_unready <name> → 0 with the reason while a session moved here is staged and not yet configured (lib/move.sh): nothing starts it, or takes its name,
# until then, so it cannot come up without its lane, model and registry row. `.arrivals/NAME` is this machine's record of the transfer; `configured` names the
# one whose rows and settings are written, and `.done/NAME` lists those that finished.
move_in_unready() {
    local d="$SALA_STATE_DIR/moves-in" x
    [ -e "$d/.arrivals/$1" ] || return 1
    x=$(_kv_first "$d/.arrivals/$1" xfer)
    [ -z "$x" ] || { [ "$(cat "$d/$1/configured" 2>/dev/null)" != "$x" ] && ! grep -qsxF -- "$x" "$d/.done/$1"; } || return 1
    echo "a move of it to this machine is not finished: salamander move --settle $1"
}
ledger_frozen_die() { ledger_frozen || return 0; die "the pane map is $(ledger_freeze_line) — $1 would change it; try again once that run is done (a freeze whose owner is gone is cleared by sala watch within minutes)"; }   # <verb>
_ledger_frozen_gate() {  # <op> <session> [args…] — a write while frozen, under the lock: a follow is deferred (0), anything else refused (2)
    if [ "$1" = follow ]; then
        printf '%s\t%s\t%s\n' "$2" "${3:-}" "${4:-}" >> "$SALA_LEDGER_DEFERRED" || { echo "pane map: could not defer the follow of '$2'" >&2; return 1; }
        ledger_log "deferred(follow)" "$2" "$(cut -f2 <<< "$(ledger_row "$2")") → ${3:-} (applied at the unfreeze)"; return 0
    fi
    ledger_log "refused($1)" "$2" "$(ledger_freeze_line)"; echo "pane map $(ledger_freeze_line) — $1 of '$2' refused" >&2; return 2
}
ledger_freeze() {  # <reason> <owner pid> → 0 frozen (roster written); 1 when a live freeze already holds
    local reason="$1" owner="$2" who; who="${SALA_LEDGER_CALLER:-$(lock_who 2>/dev/null)}"
    _mkparent "$SALA_SIDECAR"
    ( if command -v flock >/dev/null 2>&1; then flock -w 30 6 || { echo "pane map not frozen: its lock is held" >&2; exit 1; }; fi
      if ledger_frozen; then
          if ledger_freeze_stale; then _ledger_unfreeze_locked "stale, replaced by a new $reason freeze"
          else echo "pane map already $(ledger_freeze_line)" >&2; exit 1; fi
      fi
      { [ -r "$SALA_SIDECAR" ] && cat "$SALA_SIDECAR"; } > "$SALA_LEDGER_FROZEN" 2>/dev/null || { echo "pane map not frozen: cannot write the roster copy" >&2; exit 1; }
      printf 'owner_pid=%s\nboot_id=%s\nreason=%s\ntime=%s\nby=%s\n' "$owner" "$(boot_id)" "$reason" "$(date +%s)" "$who" > "$SALA_LEDGER_FREEZE.tmp" && mv -f "$SALA_LEDGER_FREEZE.tmp" "$SALA_LEDGER_FREEZE" || { rm -f "$SALA_LEDGER_FREEZE.tmp"; echo "pane map not frozen: cannot write the freeze file" >&2; exit 1; }
      ledger_log freeze - "open → $reason (pid $owner, $(wc -l < "$SALA_LEDGER_FROZEN" | tr -d ' ') rows frozen)"
    ) 6>>"$SALA_SIDECAR.lock"
}
ledger_unfreeze() {  # [why] → lifts the freeze and applies the follows deferred under it; nothing to do when not frozen
    ( if command -v flock >/dev/null 2>&1; then flock -w 30 6 || { echo "pane map not unfrozen: its lock is held" >&2; exit 1; }; fi
      _ledger_unfreeze_locked "${1:-}" ) 6>>"$SALA_SIDECAR.lock"
}
_ledger_unfreeze_locked() {  # <why> — under the lock
    local why="$1" fl n=0 sess uuid cwd
    [ -e "$SALA_LEDGER_FREEZE" ] || [ -e "$SALA_LEDGER_DEFERRED" ] || return 0
    fl=$(ledger_freeze_line)
    rm -f "$SALA_LEDGER_FREEZE"; [ -e "$SALA_LEDGER_FROZEN" ] && mv -f "$SALA_LEDGER_FROZEN" "$SALA_LEDGER_FROZEN.last"
    if [ -s "$SALA_LEDGER_DEFERRED" ]; then   # the last deferred follow per session wins
        while IFS=$'\t' read -r sess uuid cwd; do
            [ -n "$sess" ] && [ -n "$uuid" ] || continue
            _ledger_apply follow "$sess" "$uuid" "$cwd" && n=$((n+1))
        done < <(awk -F'\t' '{last[$1]=$0} END {for (s in last) print last[s]}' "$SALA_LEDGER_DEFERRED")
    fi
    rm -f "$SALA_LEDGER_DEFERRED"
    ledger_log unfreeze - "$fl → open${why:+ ($why)}; $n deferred follow(s) applied"
    return 0
}
# THE FOLDER OF A RELAUNCH (`revive --only NAME --cwd DIR`, `wake --only NAME --cwd DIR`; lib/revive.sh, lib/wake.sh). A session moved into
# another folder must be restored there. The folder sala WRITES is the caller's word, or the one a back agent's role gives (below), and nothing
# else: sala never reads it from a pane or a process (a pane tmux-resurrect recreated may stand anywhere: in $HOME because its saved folder is
# gone, or in a worktree that is removed later). The relaunch is typed as `cd DIR && <the resume line>`, and once the claude is up the session's
# row is written with the conversation it resumed and DIR (ledger_cwd). With neither, the relaunch is typed with the row's own recorded folder
# (row_cwd_r), by its path, and writes no folder.
# THE FOLDER OF A BACK AGENT. A session reads the instructions of the folder it runs in, so a front agent tagged back (`sessions tag <name>
# --role back`) must start in the background brief's folder to work by its rules. Every start of an existing conversation (revive and all that
# goes through it: wake, recycle, lane and model moves, the boot hook, the retry worker, the self-worker; a recreated session: restore_check;
# unpark) asks back_cwd_r, which answers from the role the session holds AT THAT MOMENT, so a later tag or setting change needs no rewrite of
# the pane map. `--cwd` wins. One resume does not ask: an sdk-lane pane resuming in place after an API credit refusal (lib/sdk-pane.sh
# exec_line) stays in the folder it runs in until the next relaunch. The CLI resumes a conversation by its id from another folder and keeps writing its transcript where it started
# (transcript_dir).
relaunch_dir_ok() {  # <dir> → 0 when a relaunch can be put in it and a row can carry it; 1 with the reason in RD_WHY
    RD_WHY=""
    case "$1" in
        '') RD_WHY="--cwd needs a directory"; return 1 ;;
        *[[:cntrl:]]*) RD_WHY="--cwd: the folder's name holds a control character (a tab or a newline would break the pane map and the typed line)"; return 1 ;;
        /*) ;;
        *) RD_WHY="--cwd needs an absolute path, not '$1'"; return 1 ;;
    esac
    [ -d "$1" ] || { RD_WHY="--cwd '$1' is not an existing directory"; return 1; }
    { [ -r "$1" ] && [ -x "$1" ]; } || { RD_WHY="--cwd '$1' cannot be read and entered"; return 1; }
}
cwd_quote() {  # <dir> → it as one word of a typed shell line, read the same by bash, zsh, sh and fish: single quotes, each ' and \ outside them behind a \
    local s=$1 out="'" i c
    for ((i=0; i<${#s}; i++)); do
        c=${s:i:1}
        case "$c" in
            \') out+="'\\''" ;;
            \\) out+="'\\\\'" ;;
            *) out+=$c ;;
        esac
    done
    printf '%s' "$out'"
}
# ledger_cwd <session> <uuid> <dir> → 0 the row carries <dir> (written, or deferred under a freeze, the last follow of a session winning) · 1 not
# written (no row; the follow refused or failed). Either way CWD_SAID is the line to show. Called for --cwd, and by back_cwd_row.
ledger_cwd() {
    local sess="$1" uuid="$2" dir="$3" row old
    row=$(ledger_row "$sess")
    [ -n "$row" ] || { CWD_SAID="pane-map folder NOT written: $sess has no row"; return 1; }
    old=$(cut -f4 <<< "$row")
    ledger_write follow "$sess" "$uuid" "$dir" || { CWD_SAID="pane-map folder NOT written, still ${old:-none} (see $SALA_LEDGER_LOG)"; return 1; }
    CWD_SAID="pane-map folder ${old:-none} → $dir"
    ! ledger_frozen || CWD_SAID="$CWD_SAID (recorded when the freeze lifts)"
}
# back_cwd_r <var> <session> → 0, <var> = SALA_BACK_CWD's real path: <session> is a back agent (sessions.py back-agent) and the
# setting names a folder a relaunch can be put in. 1, <var> empty, otherwise (unset, no such folder, a relative path, SALA_SESSIONS=off, any
# other session): the session keeps its folder
back_cwd_r() {
    local _bd
    printf -v "$1" '%s' ""
    [ -n "${SALA_BACK_CWD:-}" ] && sessions_on && [ -r "$SALA_SESSIONS_FILE" ] || return 1
    _bd=${SALA_BACK_CWD/#\~/$HOME}
    relaunch_dir_ok "$_bd" && _bd=$(cd "$_bd" 2>/dev/null && pwd -P) && relaunch_dir_ok "$_bd" || return 1
    sessions_py back-agent "$2" >/dev/null 2>&1 || return 1
    printf -v "$1" '%s' "$_bd"
}
# row_cwd_r <var> <session> <conversation uuid> → the folder the session's row records for this conversation, when it is a directory a relaunch can be put in; 1 (var
# empty) otherwise. A relaunch is typed as `cd <it> && …`: the pane's shell may stand in a directory that was removed and made again at the same path (a sync), where
# a claude ends at once, or somewhere else altogether.
row_cwd_r() {
    local _r _u="" _d=""
    printf -v "$1" %s ""
    _r=$(ledger_row "$2"); [ -n "$_r" ] || return 1
    IFS=$'\t' read -r _ _u _ _d <<< "$_r"
    [ "$_u" = "$3" ] && relaunch_dir_ok "$_d" || return 1
    printf -v "$1" %s "$_d"
}
# back_cwd_row <session> <uuid> <dir> → once a back agent's claude is up in <dir>, the row takes it, when the row holds this conversation and
# another folder. CWD_SAID is the line to show, empty when there was nothing to write. A write that fails fails no relaunch: the next one asks
# the role again
back_cwd_row() {
    local row
    CWD_SAID=""
    row=$(ledger_row "$1")
    [ "$(cut -f2 <<< "$row")" = "$2" ] && [ "$(cut -f4 <<< "$row")" != "$3" ] || return 0
    ledger_cwd "$1" "$2" "$3" || true
}
# COMPARE AND RESTORE (a missing session is recreated on its own, then reported). A row whose tmux session does not exist is
# recreated: the session detached at a shell in the row's cwd, then `revive --only NAME` resumes the row's conversation
# by uuid through revive's shell-pane branch (the dedupe guard, the effort re-pass, the inbox hold). A back agent's session
# is made in SALA_BACK_CWD instead (back_cwd_r). A row whose session
# exists but whose claude is not back is revive's existing business. The dedupe guard holds here too: a conversation
# live anywhere is never resumed again — such a row is left alone and said so. `sala restore` is the hand-run form; the
# end of a recycle sweep and the reboot's boot half run ledger_compare_restore over the frozen roster on their own.
ledger_missing() {  # → the map's rows whose tmux session does not exist (the Remote Control server's never counts)
    [ -r "$SALA_SIDECAR" ] || return 0
    local line s u
    while IFS= read -r line; do
        s=${line%%$'\t'*}; [ -n "$s" ] && [ "$s" != "$SALA_RC_SESSION" ] || continue
        no_relaunch "$s" && continue   # managed outside sala, or sleeping (its tmux session may be gone after a reboot, on purpose): never recreated, so never missing (no_relaunch)
        tmux has-session -t "=$s" 2>/dev/null && continue
        u=${line#*$'\t'}; u=${u%%$'\t'*}
        no_restore_p "$s" "$u" || printf '%s\n' "$line"   # a throwaway is not to come back, so it is not missing
    done < "$SALA_SIDECAR"
}
restore_check() {  # <session> [row] → 0 it can be recreated · 3 left alone (its conversation is live elsewhere) · 1 refused; its line in RS_MSG. Sets RS_UUID RS_CWD RS_NOTE (the cwd it would use, and " (its directory … is gone, so in $HOME)" when it falls back). Changes nothing: restore_session and `restore --dry-run` both ask it
    local sess="$1" row="${2:-}" name live bdir
    RS_MSG=""; RS_UUID=""; RS_CWD=""; RS_NOTE=""
    # a sleeping session is left alone, not refused: its row is meant to have no claude (and maybe no tmux session), and a wake, not a restore, resumes it
    is_sleeping "$sess" && { RS_MSG="$(sleeping_line "$sess")"; return 3; }
    no_relaunch "$sess" && { RS_MSG="$(no_relaunch_line "$sess"); sala does not recreate it"; return 1; }
    [ -n "$row" ] || row=$(ledger_row "$sess")
    [ -n "$row" ] || { RS_MSG="$sess: not in the pane map, nothing to recreate it from (salamander spawn makes a new session, adopt registers a live one)"; return 1; }
    IFS=$'\t' read -r _ RS_UUID name RS_CWD <<< "$row"
    [ -n "$RS_UUID" ] || { RS_MSG="$sess: its pane-map row has no conversation id"; return 1; }
    tmux has-session -t "=$sess" 2>/dev/null && { RS_MSG="$sess: its tmux session exists — revive brings its claude back (salamander revive --only $sess)"; return 1; }
    if live=$(live_pane_for_uuid "$RS_UUID"); then RS_MSG="$sess: left alone — its conversation is live already (pid ${live%% *} in ${live#* }); a conversation is never resumed twice"; return 3; fi
    owner_start_ok "$sess"
    case $? in 0) ;; 3) RS_MSG="$sess: left alone — $OWNER_WHY"; return 3 ;; *) RS_MSG="$sess: not recreated — $OWNER_WHY"; return 1 ;; esac
    if back_cwd_r bdir "$sess"; then
        [ "$RS_CWD" = "$bdir" ] || RS_NOTE=" (a back agent starts in SALA_BACK_CWD; its row says '${RS_CWD:-?}')"
        RS_CWD=$bdir; return 0
    fi
    [ -n "$RS_CWD" ] && [ -d "$RS_CWD" ] || { RS_NOTE=" (its directory '${RS_CWD:-?}' is gone, so in $HOME)"; RS_CWD="$HOME"; }
    return 0
}
# is_shell_cmd <pane_current_command> — what revive treats as a shell to resume into (revive's own sort calls this, so the two never differ)
is_shell_cmd() { case "$1" in bash|sh|zsh|fish) return 0;; esac; return 1; }
# pane_shell_ready <pane> — 0 when the pane's shell has finished starting. Its name alone does not say so: tmux runs a default-command through
# `<shell> -c`, which reads as a shell until it has exec'd the command, and a shell still in its startup files has a child, which revive leaves
# alone. PANE_WAIT_CMD: the pane's #{pane_current_command}
pane_shell_ready() {
    local pid arg1
    read -r pid PANE_WAIT_CMD <<< "$(tmux display -p -t "$1" '#{pane_pid} #{pane_current_command}' 2>/dev/null)"
    is_shell_cmd "$PANE_WAIT_CMD" || return 1
    read -r _ arg1 _ <<< "$(proc_args "$pid")"
    [ "$arg1" != -c ] && [ -z "$(pgrep -P "$pid" 2>/dev/null)" ]
}
# pane_wait_shell <pane> — a pane just created is not ready to be resumed into: wait (0.2 s steps, SALA_PANE_SHELL_WAIT seconds) until
# pane_shell_ready holds, and still holds 0.5 s later (a shell between two startup commands has no child for a moment). 0 = ready · 1 = it
# never was (PANE_WAIT_WHY: what it still showed)
pane_wait_shell() {
    local pane="$1" i s=${SALA_PANE_SHELL_WAIT:-10}
    for ((i=0; ; i++)); do
        pane_shell_ready "$pane" && { _nap 0.5; pane_shell_ready "$pane" && return 0; }
        [ "$i" -ge $((s * 5)) ] && break
        _nap 0.2
    done
    if is_shell_cmd "$PANE_WAIT_CMD"; then PANE_WAIT_WHY="its shell is still starting after ${s}s"
    else PANE_WAIT_WHY="its pane still reads '${PANE_WAIT_CMD:-?}' after ${s}s, not a shell"; fi
    return 1
}
restore_session() {  # <session> [row] → 0 recreated and resumed · 3 left alone (its conversation is live elsewhere) · 1 failed; one line on stdout
    local sess="$1" row="${2:-}" out why rc sess_re uuid cwd note pane
    restore_check "$sess" "$row"; rc=$?; [ "$rc" = 0 ] || { echo "$RS_MSG"; return "$rc"; }
    uuid=$RS_UUID; cwd=$RS_CWD; note=$RS_NOTE
    pane=$(tmux new-session -d -P -F '#{pane_id}' -s "$sess" -c "$cwd") || { echo "$sess: tmux new-session failed"; return 1; }
    # revive sorts the pane by what it runs: wait for the new pane's shell, or a loaded machine has it skipped as "running 'tmux'"
    pane_wait_shell "$pane" || echo "$sess: $PANE_WAIT_WHY; revive runs anyway and says what it finds" >&2
    # not the recycle's own sweep (SALA_RECYCLE would re-post and stop retry workers); the guard was this caller's to pass
    out=$(env -u SALA_RECYCLE -u SALA_SKIP_PANE "$SALA_BIN" revive --only "$sess" 2>&1)
    re_escape_r sess_re "$sess"; printf '%s\n' "$out" | grep -E "^ *$sess_re:0: |^✗|^⚠" | sed 's/^ */      /'
    if printf '%s\n' "$out" | grep -q "^ *$sess:0: resumed $uuid"; then echo "$sess: back in $cwd$note, on its conversation"; return 0; fi
    why=$(printf '%s\n' "$out" | grep -F "$sess:0: " | tail -1 | sed "s/^ *$sess:0: //"); [ -n "$why" ] || why=$(printf '%s\n' "$out" | grep . | tail -1)
    echo "$sess: recreated in $cwd$note, but not resumed — ${why:-no verdict from revive}"; return 1
}
ledger_compare_restore() {  # <Recycle|Reboot> [roster] [sessions up when the sweep began] — the frozen roster against tmux: every session of it that is gone is recreated; one post
    local what="$1" roster="${2:-$SALA_LEDGER_FROZEN}" swept="${3:-}" line s u rc out n back=() left=() failed=() log thrown=0
    case "$what" in Reboot) log="~/.claude/salamander-reboot.log";; *) log="~/.claude/salamander-revive.log";; esac
    [ -s "$roster" ] || { echo "$what: no frozen roster to compare against — nothing recreated"; return 0; }
    while IFS= read -r line; do
        s=${line%%$'\t'*}; [ -n "$s" ] && [ "$s" != "$SALA_RC_SESSION" ] || continue
        tmux has-session -t "=$s" 2>/dev/null && continue
        is_sleeping "$s" && { echo "  $(sleeping_line "$s")"; continue; }   # its tmux session is gone (a reboot): a wake resumes it, never a restore
        no_relaunch "$s" && { echo "  $(no_relaunch_line "$s"); not recreated, not counted"; continue; }
        name_left_out "$s" && continue   # its row stays
        if ! grep -qxF -- "$s" <<< "$swept"; then   # one that was up went during sala's own sweep, not a restart: restored whatever it is
            u=${line#*$'\t'}; u=${u%%$'\t'*}
            no_restore_p "$s" "$u" && { echo "  $s: not restored — a throwaway"; thrown=$((thrown+1)); continue; }
        fi
        out=$(restore_session "$s" "$line"); rc=$?
        printf '%s\n' "$out" | sed 's/^/  /'; out=$(printf '%s\n' "$out" | tail -1)
        case "$rc" in 0) back+=("$out");; 3) left+=("$out");; *) failed+=("$out");; esac
    done < "$roster"
    n=$(( ${#back[@]} + ${#left[@]} + ${#failed[@]} ))
    if [ "$n" = 0 ]; then
        if [ "$thrown" = 0 ]; then echo "$what: every session of the frozen roster ($(grep -c . "$roster")) exists — nothing to recreate"
        else echo "$what: nothing to recreate — of the frozen roster's $(grep -c . "$roster") sessions, $thrown left down as throwaways"; fi
        return 0
    fi
    echo "$what: $n of the roster's sessions were gone — ${#back[@]} recreated, ${#left[@]} left alone, ${#failed[@]} could not be"
    if [ ${#failed[@]} -gt 0 ]; then
        sala_post "🚨 *$what: ${#failed[@]} of $n missing session$([ "$n" -gt 1 ] && echo s) could not be recreated*" "${failed[@]}" ${left[@]+"${left[@]}"} ${back[@]+"${back[@]}"} "Details: $log"
    else
        sala_post "✅ *$what: ${#back[@]} session$([ ${#back[@]} -ne 1 ] && echo s) recreated*" ${back[@]+"${back[@]}"} ${left[@]+"${left[@]}"}
    fi
    return 0
}
_ledger_apply() {  # the write itself; only ledger_write calls it (under the lock)
    local op="$1" sess="$2"; shift 2
    local f="$SALA_SIDECAR" tmp old="" from new="" note="" wok=1 uuid name cwd to dup keep ts hist
    [ -e "$f" ] || >> "$f" || { echo "pane map not written: cannot create $f" >&2; return 1; }
    tmp=$(mktemp "$f.XXXXXX") || { echo "pane map not written: cannot create a temp file next to $f" >&2; return 1; }
    old=$(ledger_row "$sess"); from=$(ledger_desc "$old")
    case "$op" in
        add|adopt)
            uuid="${1:-}"; name="${2:-$sess}"; cwd="${3:-$HOME}"
            [ -n "$uuid" ] || { rm -f "$tmp"; echo "pane map not written: $op of '$sess' without a conversation id" >&2; return 1; }
            dup=$(awk -F'\t' -v s="$sess" -v u="$uuid" '$1!=s && $2==u {print $1}' "$f" | paste -sd, -)
            [ -n "$dup" ] && note=" (dropped the row of $dup, which carried the same conversation)"
            { awk -F'\t' -v s="$sess" -v u="$uuid" '$1!=s && $2!=u' "$f" && printf '%s\t%s\t%s\t%s\n' "$sess" "$uuid" "$name" "$cwd"; } > "$tmp" || wok=0
            new="$uuid ($name, $cwd)" ;;
        rename)
            to="${1:-}"; uuid="${2:-}"; cwd="${3:-$HOME}"
            [ -n "$to" ] || { rm -f "$tmp"; echo "pane map not written: rename of '$sess' to nothing" >&2; return 1; }
            if [ -n "$old" ]; then
                from="$sess"
                awk -F'\t' -v OFS='\t' -v s="$sess" -v n="$to" -v u="$uuid" '$1==s {$1=n; $3=n; if ($2=="" && u!="") $2=u} {print}' "$f" > "$tmp" || wok=0
            elif [ -n "$uuid" ] && old=$(awk -F'\t' -v u="$uuid" '$2==u {print; exit}' "$f") && [ -n "$old" ]; then
                from=${old%%$'\t'*}; note=" (the conversation's row was under '$from', not '$sess')"
                awk -F'\t' -v OFS='\t' -v u="$uuid" -v n="$to" '$2==u {$1=n; $3=n} {print}' "$f" > "$tmp" || wok=0
            elif [ -n "$uuid" ]; then
                # NOT IN THE MAP (`sala rename` of two hand-made throwaway sessions added a row each here, and a
                # later recycle brought one of them back as a fleet session). A rename moves a row; it never makes one: adopt is the honored path in. lib/rename.sh
                # refuses this up front, before anything is typed; this is the ledger's own guard.
                rm -f "$tmp"; ledger_log "refused(rename)" "$sess" "→ $to: neither '$sess' nor conversation $uuid is in the pane map (sala adopt first)"
                echo "pane map not written: '$sess' is not in the pane map — rename of '$sess' refused (sala adopt $sess first)" >&2; return 2
            else rm -f "$tmp"; return 0; fi
            new="$to" ;;
        follow)
            uuid="${1:-}"; cwd="${2:-}"
            [ -n "$old" ] && [ -n "$uuid" ] || { rm -f "$tmp"; return 0; }
            # ONE CONVERSATION, ONE ROW (a probe server's revive once followed many rows onto each
            # other's conversations, and the run that reversed it left one row on another session's; add and
            # adopt drop the other row, follow never looked). A follow onto a conversation another row carries is refused
            # and logged (once per session and target, so a save-map every few minutes does not repeat it); the deferred
            # follows of an unfreeze come through here too. The trade-off: two rows that really swap conversations in one
            # pass (each pane --resumed into the other's) are applied one by one, so both follows are refused and both
            # rows keep their old conversation until one of them moves on (a /clear, a relaunch) or adopt sets it. A map
            # that holds one conversation twice is worse: retire, restore and revive would act on the wrong session.
            dup=$(ledger_uuid_rows "$uuid" "$sess")
            if [ -n "$dup" ]; then
                rm -f "$tmp"; to="$(cut -f2 <<< "$old") → $uuid: that conversation is already the row of $dup"
                [ "$(tail -n 300 "$SALA_LEDGER_LOG" 2>/dev/null | awk -F'\t' -v s="$sess" '$2=="refused(follow)" && $3==s {d=$4} END {print d}')" = "$to" ] || ledger_log "refused(follow)" "$sess" "$to"
                echo "pane map not written: follow of '$sess' refused — conversation $uuid is already the row of $dup" >&2; return 2
            fi
            # the folder goes in through the environment: `-v` reads backslashes in it as escapes
            C="$cwd" awk -F'\t' -v OFS='\t' -v s="$sess" -v u="$uuid" '$1==s {$2=u; if (ENVIRON["C"]!="") $4=ENVIRON["C"]} {print}' "$f" > "$tmp" || wok=0
            from=$(cut -f2 <<< "$old"); new="$uuid"; [ -n "$cwd" ] && [ "$cwd" != "$(cut -f4 <<< "$old")" ] && note=" (cwd $(cut -f4 <<< "$old") → $cwd)" ;;
        retire)
            [ -n "$old" ] || { rm -f "$tmp"; return 0; }
            awk -F'\t' -v s="$sess" '$1!=s' "$f" > "$tmp" || wok=0
            new="—" ;;
    esac
    LC_ALL=C sort -o "$tmp" "$tmp" || wok=0
    if [ "$wok" = 0 ]; then rm -f "$tmp"; echo "pane map not written: a write failed (disk full or over quota?) — the map is kept as it was" >&2; return 1; fi
    if [ ! -s "$tmp" ] && [ -s "$f" ] && [ "$op" != retire ]; then rm -f "$tmp"; echo "pane map not written: the result came out empty — the map is kept as it was" >&2; return 1; fi
    if cmp -s "$tmp" "$f"; then rm -f "$tmp"; return 0; fi
    # HISTORY: the previous map, rotated on change, for the window tmux-resurrect keeps its snapshots (default 30 d), so
    # any layout resurrect can restore has its map (`revive --map-history` reads them back)
    keep=$(tmux show-option -gqv @resurrect-delete-backup-after 2>/dev/null); _ledger_history_copy "${keep:-30}"
    mv -f "$tmp" "$f" || { rm -f "$tmp"; echo "pane map not written: could not replace $f" >&2; return 1; }
    ledger_log "$op" "$sess" "$from → $new$note"
    # THE SESSION REGISTRY (phase 1): dual-written only now that the map is, and never allowed to fail this write (sessions_dual_write)
    case "$op" in
        add|adopt) sessions_dual_write "$op" "$sess" "$uuid" "$name" "$cwd" ;;
        rename) sessions_dual_write rename "$from" "$to" "$uuid" "$to" "$cwd" ;;
        retire) sessions_dual_write retire "$sess" "$(cut -f3 <<< "$old")" ;;
    esac
    return 0
}
_ledger_history_copy() {  # the current map → map-history/pane-map.<ts>.tsv, before it is replaced; [keep-days] prunes older copies
    local keep="${1:-}" ts hist
    [ -s "$SALA_SIDECAR" ] || return 0
    mkdir -p "$SALA_LEDGER_HISTORY" 2>/dev/null; ts=$(date +%Y%m%dT%H%M%S); hist="$SALA_LEDGER_HISTORY/pane-map.$ts.tsv"
    [ -e "$hist" ] && hist="$SALA_LEDGER_HISTORY/pane-map.$ts.${BASHPID:-$$}.tsv"
    cp -p "$SALA_SIDECAR" "$hist" 2>/dev/null || true
    [ -n "$keep" ] && find "$SALA_LEDGER_HISTORY" -name '*pane-map.*.tsv' -type f -mtime "+$keep" -delete 2>/dev/null
    return 0
}
# THE SESSION REGISTRY (phase 1; docs/session-registry.md). A session gets an id of its own (uuid4) that
# outlives a rename and a fresh conversation: $SALA_STATE_DIR/sessions.json, one row per session, retired rows kept for
# good. Phase 1 only RECORDS it, beside the old tables; nothing reads it, and the pane map stays the authority (the
# registry is dual-written after the pane-map write has succeeded: add/adopt mint or reuse a row by name, rename edits the
# name and keeps the old one as an alias, retire marks the row retired, follow changes nothing; lane_write, model_write and
# `spawn --project/--role` copy their field in). THE RULE FOR EVERY CALLER: a registry failure NEVER fails or blocks the
# write it follows. It is one line in sessions.log (or the line of sessions_note below), and `sala sessions --check` finds
# and repairs the drift (a kill between the two writes). Its file operations are lib/sessions.py (standard library only).
# THE LOCK: the registry shares the pane map's lock (fd 6, $SALA_SIDECAR.lock). ledger_write already holds it when it calls
# in; lane_write/model_write call after their own lock (fd 3) is released and take fd 6 for the field copy alone, with a
# wait of 10 s, never both at once, so no lock order exists to invert. SALA_SESSIONS=off|write|read: off writes nothing
# (revert = off or delete the file); write is the default; read is reserved for a later phase and acts as write here.
: "${SALA_SESSIONS:=write}"
SALA_SESSIONS_FILE="$_SALA_STATE_PARENT/sessions.json"; SALA_SESSIONS_LOG="$_SALA_STATE_PARENT/sessions.log"
SALA_SESSIONS_HISTORY="$_SALA_STATE_PARENT/sessions-history"
if [ -n "${SALA_ROOT:-}" ]; then SALA_SESSIONS_PY="$SALA_ROOT/lib/sessions.py"; else SALA_SESSIONS_PY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/sessions.py"; fi
: "${SALA_SESSIONS_KEEP_DAYS:=30}"
sessions_on() { [ "${SALA_SESSIONS:-write}" != off ]; }
sessions_machine() {  # → this box's letter in the fleet store (the heartbeat's), else its short hostname
    local l="${SALA_HEARTBEAT_LETTER:-}"
    [ -n "$l" ] || l=$(fleet_self_row "${_SALA_HN,,}" | cut -s -f2)   # the names file's row for this box, read by lib/machines.py
    [ "$l" = "-" ] && l=""   # a machine with no board letter goes by its short hostname, never by a letter
    [ -n "$l" ] || { l=${_SALA_HN,,}; l=${l%%.*}; }
    echo "${l:-unknown}"
}
sessions_note() {  # <what> — a registry failure outside python: one line in sessions.log (the pane map's write is never touched)
    _mkparent "$SALA_SESSIONS_LOG"
    printf '%s\terror\t-\t-\t%s\t%s\n' "$(date -Is)" "$1" "${SALA_LEDGER_CALLER:-$(lock_who 2>/dev/null)}" >> "$SALA_SESSIONS_LOG" 2>/dev/null || true
}
sessions_py() {  # <command> [args…] → sessions.py's exit status; stdout and stderr pass through. The caller holds the lock where it writes.
    command -v python3 >/dev/null 2>&1 || { echo "sessions registry: python3 is not installed" >&2; return 1; }
    local t=(); command -v timeout >/dev/null 2>&1 && t=(timeout 20)
    ${t[@]+"${t[@]}"} python3 "$SALA_SESSIONS_PY" --file "$SALA_SESSIONS_FILE" --log "$SALA_SESSIONS_LOG" --history "$SALA_SESSIONS_HISTORY" \
        --keep "$SALA_SESSIONS_KEEP_DAYS" --caller "${SALA_LEDGER_CALLER:-$(lock_who 2>/dev/null)}" --machine "$(sessions_machine)" "$@"
}
sessions_dual_write() {  # <add|adopt|rename|retire> args… — from _ledger_apply, under the map's lock, after its mv; ALWAYS returns 0
    sessions_on || return 0
    local out op="$1" lane="" mr="" model="" effort="" n=""
    case "$op" in add|adopt) n="${2:-}";; rename) n="${3:-}";; esac
    if [ -n "$n" ]; then   # the tables' values for a row that has to be minted
        lane=$(lane_row "$n" 2>/dev/null); mr=$(model_row "$n" 2>/dev/null)
        if [ -n "$mr" ]; then model=${mr%%$'\t'*}; effort=${mr#*$'\t'}; [ "$effort" = "-" ] && effort=""; fi
    fi
    out=$(sessions_py dual "$@" ${lane:+--lane "$lane"} ${model:+--model "$model"} ${effort:+--effort "$effort"} 2>&1) \
        || sessions_note "$op ${2:-} failed: $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-300)"
    return 0
}
sessions_set() {  # <session> key=value… — copy fields into the session's live row (lane_write, model_write, spawn); ALWAYS returns 0
    sessions_on || return 0
    local sess="$1" out
    out=$( ( if command -v flock >/dev/null 2>&1; then flock -w 10 6 || { echo "the pane map's lock is held"; exit 1; }; fi
             row=$(ledger_row "$sess"); mint=()
             if [ -n "$row" ]; then IFS=$'\t' read -r s u n c <<< "$row"; mint=(--mint "$u,${n:-$s},$c,$s"); fi
             sessions_py set "$@" ${mint[@]+"${mint[@]}"} ) 6>>"$SALA_SIDECAR.lock" 2>&1 ) \
        || sessions_note "set $* failed: $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-300)"
    return 0
}
# A THROWAWAY'S SPAWNER (the session that started a throwaway may end it with no
# words): `sala spawn` run raw by a Claude session, with no --project, --role or --side, makes a throwaway, and the registry row records who
# started it (spawned_by, lib/sessions.py). The caller's identity is the tmux session whose pane holds this call by PROCESS ANCESTRY
# (ancestry_session below, with a Claude Code process whose exe is a real install's, not a process that merely wears the name), never TMUX_PANE or --from, which a caller can set to anything; a spawn from a plain shell, a detached process, a
# human's pane or the queue's runner records none (the row is then an untagged-style row without a spawner: see the throwaway tag, which any
# bare spawn writes whoever runs it, and which lets any live session retire the row with no words; lib/op.sh).
claude_install_roots() {  # → the folders a real Claude Code binary lives in (stdout, one per line): <account home>/.local/share/claude/versions
    # The account's home is the passwd entry's, not $HOME, which a caller can set. Only when $HOME is NOT the account's home (a test's
    # temporary HOME, never a fleet pane) is the HOME's own folder trusted as well, so a suite installs its fake claude there; production
    # runs with HOME = the account's home and trusts the one folder.
    local ah=""
    command -v getent >/dev/null 2>&1 && ah=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6)
    [ -n "$ah" ] || ah=$HOME
    printf '%s\n' "$ah/.local/share/claude/versions"
    [ "$HOME" = "$ah" ] || printf '%s\n' "$HOME/.local/share/claude/versions"
}
proc_tree() {  # <pid> → that pid and every process below it, one pid per line (stdout)
    proc_table | awk -v root="$1" '{ kid[$2] = kid[$2] " " $1 }
        END { n = 1; q[1] = root; for (i = 1; i <= n; i++) { print q[i]; m = split(kid[q[i]], c, " "); for (j = 1; j <= m; j++) q[++n] = c[j] } }'
}
claude_exe_trusted() {  # <pid> → 0 when /proc/<pid>/exe is a file inside a Claude Code install folder (claude_install_roots)
    # The name of a process (comm) is whatever its launcher called it, so `ln -s /bin/bash /tmp/x/claude` makes a "claude" out of a shell.
    # The binary the process runs is what counts: its /proc exe, resolved, a file under …/claude/versions/ in the account's own home
    # (a binary replaced by an update reads "<path> (deleted)": still the install). Anything that cannot be read is not trusted.
    local e r
    e=$(readlink "/proc/$1/exe" 2>/dev/null) || return 1
    e=${e% (deleted)}
    while read -r r; do
        [ -n "$r" ] && case $e in "$r"/*) return 0 ;; esac
    done < <(claude_install_roots)
    return 1
}
ancestry_session() {  # → the tmux session name of the pane whose process tree holds this call, with a claude process on the way up (stdout); 1 otherwise
    # The walk is guard.py's session_of_pid: this shell's parents up /proc/<pid>/stat (field 4) until one is a pane's process in
    # `tmux list-panes -a -F '#{pane_pid} #{session_name}'`. A claude must be on the walk at or below that pane process (a pane that
    # exec'd claude counts), so a human's shell in a pane is not a Claude session. "A claude" is a process named claude (comm) whose
    # executable (/proc exe) is a Claude Code install (claude_exe_trusted), never the name alone: a symlink named claude to a shell is not
    # one. A call with no pane above it (a plain shell, a double-forked or setsid job, which init or a user manager adopts) is nobody's,
    # and a tmux server other than the fleet's is not asked.
    local panes p c np _a _b _c pp sn seen=0 d=0
    on_fleet_server || return 1
    panes=$(tmux list-panes -a -F '#{pane_pid} #{session_name}' 2>/dev/null) || return 1
    [ -n "$panes" ] || return 1
    p=$$
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null && [ "$d" -lt 4096 ]; do
        c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null || :; [ "$c" = claude ] && claude_exe_trusted "$p" && seen=1
        while read -r pp sn; do
            if [ "$pp" = "$p" ]; then [ "$seen" = 1 ] && [ -n "$sn" ] && { printf '%s\n' "$sn"; return 0; }; return 1; fi
        done <<< "$panes"
        np=""; { read -r _a _b _c np _ < "/proc/$p/stat"; } 2>/dev/null || :; p=$np
        d=$((d + 1))
    done
    return 1
}
proc_env_val() {  # <pid> <VAR> → the value of VAR in /proc/<pid>/environ (stdout), 1 when unset or unreadable
    local kv; { while IFS= read -r -d '' kv; do case $kv in "$2="*) printf '%s\n' "${kv#*=}"; return 0 ;; esac; done < "/proc/$1/environ"; } 2>/dev/null
    return 1
}
proc_gone() {  # <pid> → 0 when the process no longer exists or is a zombie (its /proc/<pid>/environ reads empty, or not at all): a read of it proves nothing
    local st; { st=$(<"/proc/$1/stat"); } 2>/dev/null || return 0
    st=${st##*) }; [ "${st%% *}" = Z ] || [ "${st%% *}" = X ]
}
spawn_caller() {  # → the tmux session name of the Claude session making this call (stdout); nothing otherwise
    ancestry_session 2>/dev/null || :
}
# PHASE 2: an explicit signal replaces the noisy `follow`. spawn mints the row's id BEFORE the pane's claude starts and
# gives it to the pane as SALA_SESSION_ID (sessions_prepare); the SessionStart hook (`salamander hook session-start`) and unpark
# append a fresh conversation to the row (sessions_record). Same rules as above: SALA_SESSIONS=off does nothing, the fd-6 lock is
# the pane map's (10 s), and a failure is one line in sessions.log: prepare, abandon and record_soft ALWAYS return 0.
sessions_prepare() {  # <name> <pane> <cwd> → the live row's id on stdout (made now, without a conversation, if there is none); nothing when off or failed
    sessions_on || return 0
    local name="$1" pane="$2" cwd="$3" out lane mr model="" effort=""
    _mkparent "$SALA_SIDECAR"   # the lock file lives beside the pane map: on a box that has never written one, nothing made the directory yet
    lane=$(lane_row "$name" 2>/dev/null); mr=$(model_row "$name" 2>/dev/null)
    if [ -n "$mr" ]; then model=${mr%%$'\t'*}; effort=${mr#*$'\t'}; [ "$effort" = "-" ] && effort=""; fi
    out=$( ( if command -v flock >/dev/null 2>&1; then flock -w 10 6 || { echo "the pane map's lock is held"; exit 1; }; fi
             sessions_py prepare "$name" "$pane" "$cwd" ${lane:+--lane "$lane"} ${model:+--model "$model"} ${effort:+--effort "$effort"} ) 6>>"$SALA_SIDECAR.lock" 2>&1 ) \
        || { sessions_note "prepare $name failed: $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-300)"; return 0; }
    case "$out" in [0-9a-f]???????-????-????-????-????????????) printf '%s\n' "$out" ;; *) sessions_note "prepare $name: unexpected output: $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-200)" ;; esac
    return 0
}
sessions_abandon() {  # <id> — spawn failed before its claude was up: the row sessions_prepare made goes if it never had a conversation
    sessions_on || return 0
    local out
    out=$( ( if command -v flock >/dev/null 2>&1; then flock -w 10 6 || { echo "the pane map's lock is held"; exit 1; }; fi
             sessions_py abandon "$1" ) 6>>"$SALA_SIDECAR.lock" 2>&1 ) \
        || sessions_note "abandon $1 failed: $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-300)"
    return 0
}
sessions_record() {  # <id|name> <claude session id> <clear|resume|start> [machine] — append a conversation to the row (a repeat is a no-op); sessions_py's status
    sessions_on || return 0
    ( if command -v flock >/dev/null 2>&1; then flock -w 10 6 || { echo "the pane map's lock is held (another write hung?) - nothing recorded" >&2; exit 1; }; fi
      sessions_py record "$1" --transcript "$2" --why "$3" ${4:+--tmachine "$4"} ) 6>>"$SALA_SIDECAR.lock"
}
sessions_tag() {  # <id|name> [--project P] [--role R] [--surface S] [--project-key P] [--dry-run] | --auto [<id|name>] [--dry-run] — fill project/role of a live row; sessions_py's status. A dry run only reads: no lock
    local -x SALA_CHAT_SESSION="$(chat_session_set && echo "$SALA_CHAT_SESSION")"   # sessions.py reads it: with it set, tag --role front is refused for any other session but the board's front agent (an invalid value counts as empty)
    local -x SALA_STACKSHOT_CLIENT="$(stackshot_client 2>/dev/null)" SALA_STATE_DIR="$SALA_STATE_DIR" SALA_LOG_DIR="$SALA_LOG_DIR" SALA_ROLES_FILE="$SALA_ROLES_FILE"   # what that refusal's roster lookup reads (lib/roster.py)
    local ra=() rf; case " $* " in *" --auto "*) record_file_r rf projects || true; ra=(--record "$rf" --record-max-age "$SALA_PROJECT_RECORD_MAX_AGE");; esac   # --auto: the roles come from stackshot's project record (stackshot first, the file copy when it does not answer)
    case " $* " in *" --dry-run "*) sessions_py tag "$@" ${ra[@]+"${ra[@]}"}; return $? ;; esac
    ( if command -v flock >/dev/null 2>&1; then flock -w 10 6 || { echo "the pane map's lock is held (another write hung?) - nothing written" >&2; exit 1; }; fi
      sessions_py tag "$@" ${ra[@]+"${ra[@]}"} ) 6>>"$SALA_SIDECAR.lock"
}
# sessions_fill_roles: every live row with no role gets its project and role from stackshot's project record (the agents map; lib/sessions.py
# `tag --auto`), so a session that no `spawn --project --role` made (the one-time import, an adopted pane, a bare spawn of a listed name)
# still counts for what reads roles (the back agents' lane rule, the published registry). A role already on a row is never touched. The
# watch runs it every tick. A record that cannot answer (rc 4: missing, stale, unreadable) writes nothing and says nothing; any other
# failure is one line in sessions.log. ALWAYS returns 0: a tick never stops on it.
sessions_fill_roles() {
    sessions_on || return 0
    [ -r "$SALA_SESSIONS_FILE" ] && record_file projects >/dev/null || return 0
    local out rc=0
    out=$(sessions_tag --auto 2>&1) || rc=$?
    case "$rc" in 0|4) ;; *) sessions_note "tag --auto failed (exit $rc): $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-300)";; esac
    return 0
}
sessions_record_soft() {  # sessions_record for a caller that must not be disturbed (unpark): its output captured, a failure one line in sessions.log, ALWAYS 0
    local out
    out=$(sessions_record "$@" 2>&1) || sessions_note "record $1 failed: $(printf '%s' "$out" | tr '\n\t' '  ' | cut -c1-300)"
    return 0
}
# THE MOVE (convention: a tool's own state lives under XDG_STATE_HOME, and the map is sala's, not
# tmux-resurrect's): until today the map was $SALA_RESURRECT_DIR/claude-pane-map.tsv, with three columns. The end of this
# file calls ledger_migrate, so the first `sala` after the change does it once: the file (its log and map-history/ with
# it) moves to the state dir and a symlink stays at the old path, so tmux-resurrect-era tooling still finds it; then every
# row without a cwd gets one — the live registry's for a conversation that is live right now (its process's cwd when the
# registry row has none), else $HOME. Cheap once done (a stat and one awk), and it never calls tmux: callers may still be
# setting theirs up when they source this file.
ledger_migrate() {
    local old="$SALA_SIDECAR_OLD" new="$SALA_SIDECAR" oldhist="$SALA_RESURRECT_DIR/map-history" hist=""
    if [ "$old" != "$new" ] && [ ! -e "$new" ] && [ -f "$old" ] && [ ! -L "$old" ]; then
        _mkparent "$new" && mv "$old" "$new" 2>/dev/null || { echo "⚠ the pane map could not be moved to $new — it stays at $old" >&2; return 0; }
        ln -s "$new" "$old" 2>/dev/null || echo "⚠ the pane map moved to $new, but no symlink could be left at $old" >&2
        [ -f "${old%.tsv}.log" ] && [ ! -e "$SALA_LEDGER_LOG" ] && mv "${old%.tsv}.log" "$SALA_LEDGER_LOG" 2>/dev/null
        if [ -d "$oldhist" ] && [ ! -L "$oldhist" ] && [ ! -e "$SALA_LEDGER_HISTORY" ]; then
            mv "$oldhist" "$SALA_LEDGER_HISTORY" 2>/dev/null && hist=", map-history/ with it"
        fi
        ledger_log migrate - "$old → $new ($(grep -c . "$new") rows, a symlink left at the old path$hist)"
    fi
    [ -s "$new" ] && _ledger_has_nocwd "$new" || return 0
    if command -v flock >/dev/null 2>&1; then ( flock -w 30 6 || exit 0; _ledger_fill_cwd ) 6>>"$new.lock"
    else _ledger_fill_cwd; fi
    return 0
}
_ledger_has_nocwd() {  # <map> → 0 when the first row with fewer than 4 columns or an empty 4th is not a blank line (awk -F'\t' 'NF<4 || $4=="" {print; exit}', in the shell)
    local l t f
    { while IFS= read -r l || [ -n "$l" ]; do
          t=${l//[^$'\t']/}
          if [ "${#t}" -lt 3 ]; then [ -n "$l" ]; return; fi
          f=${l#*$'\t'*$'\t'*$'\t'}; f=${f%%$'\t'*}
          if [ -z "$f" ]; then [ -n "$l" ]; return; fi
      done < "$1"; } 2>/dev/null
    return 1
}
_ledger_fill_cwd() {  # under the lock: every row without a cwd gets one (see ledger_migrate)
    local f="$SALA_SIDECAR" tmp counts
    tmp=$(mktemp "$f.XXXXXX") || return 0
    counts=$(python3 - "$f" "$SALA_REG_DIR" "$HOME" 2>&1 >"$tmp" <<'PY'
import json, os, sys
f, reg, home = sys.argv[1:4]
live = {}   # sessionId → cwd, for every claude that is alive: the registry's cwd, else the process's (Linux /proc)
for e in (os.listdir(reg) if os.path.isdir(reg) else []):
    if not e.endswith('.json') or not e[:-5].isdigit(): continue
    pid = int(e[:-5])
    try: os.kill(pid, 0)
    except ProcessLookupError: continue
    except PermissionError: pass
    except OSError: continue
    try: d = json.load(open(os.path.join(reg, e)))
    except Exception: continue
    sid, cwd = d.get('sessionId'), d.get('cwd')
    if not isinstance(sid, str) or not sid: continue
    if not (isinstance(cwd, str) and cwd):
        try: cwd = os.readlink('/proc/%d/cwd' % pid)
        except OSError: cwd = ''
    if cwd: live[sid] = cwd
from_live = from_home = 0
for line in open(f):
    line = line.rstrip('\n')
    if not line: continue
    c = line.split('\t')
    if len(c) >= 4 and c[3]: print(line); continue
    c = (c + ['', ''])[:3]
    cwd = live.get(c[1], '')
    if cwd: from_live += 1
    else: cwd, from_home = home, from_home + 1
    print('\t'.join(c + [cwd]))
sys.stderr.write('%d %d' % (from_live, from_home))
PY
    ) || { rm -f "$tmp"; echo "⚠ the pane map's cwd column was not filled in: $counts" >&2; return 0; }
    LC_ALL=C sort -o "$tmp" "$tmp" 2>/dev/null || { rm -f "$tmp"; return 0; }
    if [ "$(grep -c . "$tmp")" != "$(grep -c . "$f")" ] || cmp -s "$tmp" "$f"; then rm -f "$tmp"; return 0; fi   # a row lost: keep the map as it was
    _ledger_history_copy
    mv -f "$tmp" "$f" || { rm -f "$tmp"; return 0; }
    ledger_log migrate - "$(( ${counts% *} + ${counts#* } )) row(s) without a cwd → filled in: ${counts% *} from a live session, ${counts#* } with $HOME"
    return 0
}

# post_update_hook <what changed> — tell whoever tracks versions that a CLI update step just ran.
# Fires after EVERY attempt (also "already current"): the tracker may be stale for reasons sala did
# not cause (an out-of-band update, a box that was asleep at the last poll), and the consumer is
# expected to be cheap and debounced. sala knows nothing about the dashboard; the command is config.
# post_update_hook <what changed> [host…] — the hosts whose CLI was touched are exported as
# SALA_UPDATE_HOSTS (space-separated) and, when exactly one, SALA_UPDATE_HOST, so the command can
# scope its own check: e.g.  … bump-versions ${SALA_UPDATE_HOST:+--host $SALA_UPDATE_HOST}
# Before the command runs, the heartbeat runs once here (one writer): its fleet sweep
# reads every touched box's INSTALLED version over ssh, so the tracker reads the new value from the store instead
# of probing boxes itself.
post_update_hook() {
    local what="$1"; shift; local out
    # the store is the state dir; the repo alone no longer gates it
    if [ -n "${SALA_HEARTBEAT_STATE_DIR:-}${SALA_HEARTBEAT_REPO:-}" ] && [ $# -gt 0 ]; then out=$("$SALA_BIN" heartbeat 2>&1 | tail -1); echo "  heartbeat: $out"; fi
    [ -n "${SALA_POST_UPDATE_CMD:-}" ] || return 0
    export SALA_UPDATE_HOSTS="$*"; export SALA_UPDATE_HOST=""; [ $# -eq 1 ] && SALA_UPDATE_HOST="$1"
    if sh -c "$SALA_POST_UPDATE_CMD" >/dev/null 2>&1; then echo "  version tracker refreshed ($what)"
    else echo "  ⚠ SALA_POST_UPDATE_CMD failed ($what) — the version tracker may lag until its next poll"; fi
}

# post_recycle_hook <log> <kind> <started epoch> [skipped session…] — tell whoever waits on a recycle that its flag is cleared
# (stackshot clears an item's waits-for-recycle field). Fired ONCE PER CLEARED FLAG (Wed Oct 28th 2026;
# _set_cleared_hook above): when a recycle's set closes, with every pane back (skipped empty) or with the given-up panes named
# (a partial clear: a pane held past SALA_LATER_LIMIT, or one that is gone); also the reboot's boot half and `reboot --resume` standing
# in for it (a reboot is its own flag, its pause the time). `started` is the flag's time, and the same epoch goes out as
# SALA_RECYCLE_FLAG_AT, the name stackshot reads it by once its side ships (either side may ship first). Never for a `revive --only`
# of its own, a dry run, or a flag still waiting for a pane. Like SALA_POST_UPDATE_CMD the command is config and run with `sh -c`;
# unlike it, it runs DETACHED (setsid, holding none of sala's locks: the set's fd 5, which it fires under, the
# map's 6, the inbox's 8 and the recycle lock 9 are closed), its output goes to <log> with a `post-recycle:` prefix, and
# nothing it does changes the caller's exit or result. The command sees:
#   SALA_RECYCLE_KIND=recycle|reboot  SALA_RECYCLE_STARTED=<the flag's time, epoch>  SALA_RECYCLE_FLAG_AT=<the same epoch>
#   SALA_RECYCLE_RESULT=ok|partial (partial: a pane was skipped or failed)  SALA_RECYCLE_SKIPPED=<tmux sessions, space-separated>
# This box only: sala relaunches no panes on SALA_FLEET_HOSTS (update.sh: remotes are CLI-only), so no remote recycle ends here.
# THE BOARD'S CLEARED IDS: a line of the command's output that says items `no longer wait
# for a recycle (<ids>)` (stackshot's `stackshot: 2 item(s) no longer wait for a recycle (id1 id2)`) names items whose flag
# the board cleared. When the command exits 0 and the watchdog holds served ids (watch.sh, AUTO-RECYCLE), those ids go to
# one file in SALA_RECYCLE_CLEARED_DIR (written whole: tmp, then mv), which the watchdog's next run reads and removes, so
# a later flag on the same item counts again. The hook never writes the watch state itself: watch has no lock on it.
SALA_RECYCLE_CLEARED_DIR="$SALA_STATE_DIR/recycle-cleared"
post_recycle_hook() {
    [ -n "${SALA_POST_RECYCLE_CMD:-}" ] || return 0
    local log="$1" kind="$2" started="$3" skipped result=ok; shift 3
    skipped=$(printf '%s\n' "$@" | grep -v '^[[:space:]]*$' | awk '!seen[$0]++' | paste -sd' ' -)
    [ -n "$skipped" ] && result=partial
    _mkparent "$log"
    local detach=setsid; command -v setsid >/dev/null 2>&1 || detach=nohup   # macOS base system has no setsid(1)
    SALA_RECYCLE_KIND="$kind" SALA_RECYCLE_STARTED="$started" SALA_RECYCLE_FLAG_AT="$started" SALA_RECYCLE_RESULT="$result" SALA_RECYCLE_SKIPPED="$skipped" \
    "$detach" bash -c 'export SALA_RECYCLE_KIND SALA_RECYCLE_STARTED SALA_RECYCLE_FLAG_AT SALA_RECYCLE_RESULT SALA_RECYCLE_SKIPPED
        echo "[$(date -Is)] post-recycle: $SALA_RECYCLE_KIND flag_at=$SALA_RECYCLE_FLAG_AT $SALA_RECYCLE_RESULT${SALA_RECYCLE_SKIPPED:+ (skipped: $SALA_RECYCLE_SKIPPED)} → SALA_POST_RECYCLE_CMD"
        cl=""
        { sh -c "$1" 2>&1; echo "__sala_rc=$?"; } | while IFS= read -r l; do
            case "$l" in
                __sala_rc=0) [ -n "${cl// /}" ] && grep -q "^auto_recycle_served_ids=." "$3" 2>/dev/null && mkdir -p "$2" \
                    && printf "%s\n" "$cl" > "$2/.$$.tmp" && mv -f "$2/.$$.tmp" "$2/$(date +%s)-$$.ids" ;;
                __sala_rc=*) echo "[$(date -Is)] post-recycle: ⚠ SALA_POST_RECYCLE_CMD failed (rc ${l#__sala_rc=}) — the recycle itself is unaffected";;
                *) echo "[$(date -Is)] post-recycle: $l"
                   case "$l" in *"no longer wait for a recycle ("*")"*) x=${l##*no longer wait for a recycle (}; cl="$cl ${x%%)*}";; esac ;;
            esac
        done' _ "$SALA_POST_RECYCLE_CMD" "$SALA_RECYCLE_CLEARED_DIR" "$SALA_LOG_DIR/salamander-watch.state" </dev/null >>"$log" 2>&1 5>&- 6>&- 8>&- 9>&- &
    disown 2>/dev/null || true
    return 0
}
# not_back_sessions <"sess: reason" row…> — the sessions among the boot half's `bad` rows that are not back on their
# conversation (reboot.sh); a session back on it under a new claude.ai id was relaunched, so it is not skipped.
not_back_sessions() { local b; for b in "$@"; do case "$b" in *": not back on its conversation") echo "${b%%:*}";; esac; done; }

# ── session inbox ─────────────────────────────────────────────────────────────
# session_socket <claude-pid> → the session's messaging socket (registry messagingSocketPath), or empty
session_socket() { local s; s=$(registry_field "$1" messagingSocketPath); [ "$s" = null ] && s=""; [ -S "$s" ] && echo "$s"; }
# session_push <socket> <text> → 0 when delivered. Wire (Claude Code 2.1.28x, undocumented, pinned here): one JSON
# line {"type":"user","message":{"role":"user","content":TEXT}} on the session's unix socket; it arrives as a turn.
session_push() {
    python3 - "$1" "$2" <<'PY2'
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(10)
try:
    s.connect(sys.argv[1])
    s.sendall((json.dumps({"type": "user", "message": {"role": "user", "content": sys.argv[2]}}) + "\n").encode())
except Exception as e:
    print(f"push failed: {e}", file=sys.stderr); sys.exit(1)
finally:
    s.close()
PY2
}

# ── panes stopped on a network error ──────────────────────────────────────────
# THE NETWORK STOP: after a reboot with DNS down, panes can end
# their first turn on "API Error: Can't reach the API server — check your internet or DNS (EAI_AGAIN)". A turn that ends on
# that error is over: nothing retries it, so the panes stay stopped after DNS comes back, while the revive post
# reads as a success. net_scan reads the stop from the pane's transcript, the way the usage-limit watch reads its errors; the
# wake is the watch's (lib/watch.sh, NETWORK-STOP WAKE) and the count in the revive post is revive's, both through this.
#  - THE RECORD (Claude Code 2.1.289-2.1.306, read from real transcripts, structure only): an assistant
#    record with isApiErrorMessage true, error "server_error", no apiError, no apiErrorStatus, model "<synthetic>", one text
#    block "API Error: Can't reach the API server — check your internet or DNS (EAI_AGAIN)". The text is the family
#    matched (any of "can't reach the api server", "eai_again", "check your internet or dns", case-folded): an ordinary
#    answer that merely quotes it has no isApiErrorMessage and never counts.
#  - STOPPED means the pane's NEWEST assistant record is such an error. The EPISODE is the unbroken run of them at the end of
#    the tail: it starts at the first, and ends with any other assistant record (an answer, another kind of API error), so a
#    pane that works again and stops again later is a new episode, and a woken turn that fails again on the same error stays
#    in the same one. An error older than SALA_NET_LOOKBACK is no stop.
# net_scan reads "<session>|<claude pid>[|…]" lines on stdin (lw_panes' shape) and prints, for each pane stopped on it:
#   net <session> <pid> <conversation> <first error epoch> <last error epoch>
: "${SALA_NET_LOOKBACK:=259200}"
IFS= read -r -d '' NET_PY <<'PYN' || :   # (a read, not $(cat <<…): that ran a cat each time this file was loaded)
import glob, json, os, re, sys, time
from datetime import datetime
SP, RD, LB = os.environ["SP"], os.environ["RD"], int(os.environ.get("LB") or 259200)
now = int(time.time()); TAIL = 524288
FAM = re.compile(r"can['’]?t reach the api server|eai_again|check your internet or dns", re.I)
def ep(ts):
    try: return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp())
    except Exception: return 0
def kind(o):  # → None (not an assistant record of the main thread) | "net" | "other"
    if o.get("type") != "assistant" or o.get("isSidechain"): return None
    if not o.get("isApiErrorMessage"): return "other"
    msg = o.get("message") or {}
    text = " ".join(str(c.get("text", "")) for c in (msg.get("content") or []) if isinstance(c, dict))
    return "net" if FAM.search(text) else "other"
def run(p):  # the unbroken run of network errors at the end of the transcript's tail → (first epoch, last epoch), or None
    try:
        with open(p, "rb") as f:
            f.seek(0, 2); size = f.tell(); f.seek(max(0, size - TAIL)); data = f.read()
        lines = data.decode("utf-8", "replace").split("\n")
        if size > TAIL: lines = lines[1:]
    except OSError: return None
    ks = []
    for l in lines:
        if '"assistant"' not in l: continue
        try: o = json.loads(l)
        except Exception: continue
        k = kind(o) if isinstance(o, dict) else None
        if k: ks.append((k, ep(o.get("timestamp") or "")))
    n = 0
    while n < len(ks) and ks[-1 - n][0] == "net": n += 1
    return (ks[-n][1], ks[-1][1]) if n else None
seen = set()
for line in sys.stdin:
    parts = line.rstrip("\n").split("|")
    if len(parts) < 2 or not parts[0] or " " in parts[0] or not parts[1].isdigit(): continue
    s, pid = parts[0], parts[1]
    try: reg = json.load(open(os.path.join(RD, pid + ".json")))
    except Exception: continue
    u = str(reg.get("sessionId") or "")
    if not u or u in seen: continue
    c = glob.glob(os.path.join(glob.escape(SP), "*", glob.escape(u) + ".jsonl"))
    if not c: continue
    p = max(c, key=os.path.getmtime)
    if os.path.getmtime(p) < now - LB: continue
    r = run(p)
    if r and r[1] >= now - LB: seen.add(u); print("net %s %s %s %d %d" % (s, pid, u, r[0], r[1]))
PYN
NET_PY=${NET_PY%$'\n'}
net_scan() { SP="$SALA_PROJECTS" RD="$SALA_REG_DIR" LB="$SALA_NET_LOOKBACK" python3 -c "$NET_PY"; }
# net_stopped_sessions <tmux session…> → the net_scan rows of those sessions' claudes that are stopped on a network error
net_stopped_sessions() {
    local s pane pid
    for s in "$@"; do
        pane=$(tmux list-panes -t "$(tmux_win_t "$s")" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$pane" ] || continue
        pid=$(claude_pid_registered "$pane" 2>/dev/null); [ -n "$pid" ] && echo "$s|$pid"
    done | net_scan
}

# ── the mod ───────────────────────────────────────────────────────────────────
# THE MOD: mod/ in this repo, a Claude Code plugin loaded into every pane sala launches or resumes
# (CLAUDE_CODE_PLUGIN_DIRS, put on the launch line by mod_env_prefix: resume_cmd below, spawn). It answers three requests
# from inside the session, so sala need not type keys or read the screen for them: exit (refused over a draft or while
# background work runs — the CLI's "Background work is running" dialog would hold a typed /exit), rename, and draft (the
# prompt box's text). A request is one marked line through session_push; the mod consumes it, so it never reaches the
# transcript. The mod's files live in one directory both sides compute the same way (mod_run_dirs; the mod: runDir):
#   <sessionId>.json                presence stamp {present, version, sessionId, at (ms)}, written at the session's start
#   <sessionId>.<reqid>.reply.json  one reply per request {reqid, ok, reason?, text?}; read and removed here
# A session with no stamp, a stamp older than its process (a pane resumed without the mod after one with it), no socket,
# a failed push or no reply within SALA_MOD_WAIT seconds: the caller falls back to the keys, exactly as before the mod.
# Every request is one line in salamander-mod.log, the path it took (mod or keys) and why, so the fallback rate shows.
# SALA_MOD_DIR (default: this checkout's mod/, the production checkout under ~/salamander) empty = panes launch without it.
SALA_MOD_DIR="${SALA_MOD_DIR-${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/mod}"
: "${SALA_MOD_WAIT:=3}"                              # seconds a request waits for the mod's reply
SALA_MOD_VERSION=1                                   # the oldest mod protocol this sala speaks
SALA_MOD_LOG="$SALA_LOG_DIR/salamander-mod.log"
SALA_MOD_MARK='[sala-mod]'
mod_log() { mkdir -p "$SALA_LOG_DIR" 2>/dev/null; echo "[$(date -Is)] $*" >> "$SALA_MOD_LOG"; }   # <verb> <who> via mod|keys (<why>)
# mod_run_dirs → the directories the mod writes in, most likely first: $XDG_RUNTIME_DIR/sala/mod as the pane's claude sees
# it, else the state dir's mod/ (the mod's own fallback when XDG_RUNTIME_DIR is unset). Both are looked in, so a pane
# and a sala run with different environments (a systemd timer, an ssh shell) still meet.
mod_run_dirs() { [ -n "${XDG_RUNTIME_DIR:-}" ] && echo "$XDG_RUNTIME_DIR/sala/mod"; echo "$SALA_STATE_DIR/mod"; }
# mod_env_prefix → "CLAUDE_CODE_PLUGIN_DIRS=… " for a claude launch line typed into a pane's shell: the mod's folder
# appended to whatever the pane's shell already has (POSIX ${…:+…}: bash, zsh, sh — not fish). Empty when the mod is
# switched off (SALA_MOD_DIR empty), not there, or its path needs quoting (never typed half-quoted into a shell).
mod_env_prefix() {
    [ -n "$SALA_MOD_DIR" ] && [ -f "$SALA_MOD_DIR/.claude-plugin/plugin.json" ] || return 0
    case "$SALA_MOD_DIR" in *[!A-Za-z0-9/._~+-]*) return 0;; esac
    printf 'CLAUDE_CODE_PLUGIN_DIRS="${CLAUDE_CODE_PLUGIN_DIRS:+$CLAUDE_CODE_PLUGIN_DIRS:}%s" ' "$SALA_MOD_DIR"
}
# ── lanes ─────────────────────────────────────────────────────────────────────
# THE LANE: which
# account or key a pane's claude runs on. Four lanes, each one env prefix on the launch line, nothing else:
#   subscription-1  (displayed Ultra; was `max`) the claude.ai login in ~/.claude (a subscription plan), with no token file: the line as it always was, no env — the lane of every session nothing
#         was recorded for (today's behaviour)
#   api   the Anthropic API key (prepaid credit): ANTHROPIC_API_KEY from SALA_LANE_API_KEY_FILE and, when
#         SALA_LANE_API_WORKSPACE_FILE exists, ANTHROPIC_CUSTOM_HEADERS="anthropic-workspace-id: …" (an identity-linked
#         key bills to that workspace). Both are `$(cat <file>)`, run by the PANE'S shell when it runs the line: the key is
#         in that claude's environment and nowhere else — not in the typed text, tmux's buffer, sala's logs or any argv.
#         No claude.ai login behind it: no Remote Control (lane_rc; watch's bridge heal and the reboot's bridge check skip
#         such a pane) and no claude.ai connectors (SALA_LANE_API_MCP_CONFIG, a --mcp-config file, stands in when it exists).
#         A pane's line also carries ENABLE_PROMPT_CACHING_1H=1 (the 1-hour prompt cache; an API-key lane gets the 5-minute one without it)
#   bedrock  Claude on Amazon Bedrock through the AWS profile SALA_LANE_BEDROCK_PROFILE: no key file, no claude.ai login.
#         The launch line carries AWS_PROFILE, CLAUDE_CODE_USE_BEDROCK=1, AWS_REGION, ANTHROPIC_BEDROCK_REGION_PREFIX and the three
#         pinned model ids (ANTHROPIC_DEFAULT_OPUS/SONNET/HAIKU_MODEL) — names and ids only, no secret: the AWS keys stay in
#         ~/.aws/credentials, which the CLI's own credential chain reads and sala never opens beyond testing for the profile's
#         `[section]` header line. Set on that pane's launch line only: never exported, never in settings. As api: no Remote
#         Control, and --mcp-config SALA_LANE_API_MCP_CONFIG stands in for the claude.ai connectors. A pane's line also carries
#         ENABLE_PROMPT_CACHING_1H_BEDROCK=1 (the 1-hour prompt cache, as on subscription-1); a scheduled job's environment (lane_job_env) does not.
#   aws-platform  Claude Platform on AWS: the Anthropic-operated Claude API, signed with SigV4 through the AWS profile
#         SALA_LANE_AWSPLATFORM_PROFILE and billed through AWS Marketplace — a lane of its own beside bedrock (Amazon Bedrock is another
#         service: other endpoint, other model ids, other routing flag). The launch line carries AWS_PROFILE, CLAUDE_CODE_USE_ANTHROPIC_AWS=1,
#         ANTHROPIC_AWS_WORKSPACE_ID, AWS_REGION and the three pinned model ids (the plain API ids), and starts with `env -u` for the variables
#         that would change the routing or the signing (CLAUDE_CODE_USE_BEDROCK and CLAUDE_CODE_USE_FOUNDRY, which take precedence over this
#         provider; ANTHROPIC_AWS_API_KEY, which takes precedence over SigV4) — names and ids only, no secret. Set on that pane's launch line only:
#         never exported, never in settings. As api and bedrock: no Remote Control, and --mcp-config SALA_LANE_API_MCP_CONFIG stands in for the
#         claude.ai connectors. Not launchable until the workspace id (SALA_LANE_AWSPLATFORM_WORKSPACE_ID, wrkspc_…) is set: lane_check refuses.
#         A pane's line also ends with ENABLE_PROMPT_CACHING_1H=1, not the _BEDROCK variant: the CLI's provider here is "anthropicAws"
#         (CLAUDE_CODE_USE_ANTHROPIC_AWS), and it honours the _BEDROCK switch only when the provider is bedrock.
#   subscription-2  (displayed Team; was `team`) a second claude.ai login (a seat-based plan) in a config directory of its own: CLAUDE_CONFIG_DIR=SALA_LANE_TEAM_DIR
#   sdk   (an ALIAS of api since api's key with client claude-agent-sdk, see "THE LANE FIELDS" below) the same key, through the Agent SDK (an API credit may pay for SDK calls
#         and refuse anything sent as Claude Code — the api lane's `claude` included). The lane is open
#         while the key has credit and closes itself when a call is refused: lib/api_credit.py's record (below). Not a prefix on a `claude` line: the pane runs `salamander sdk-pane
#         <uuid> <session>` (lib/sdk-pane.sh), which starts contrib/sdk-pane/driver.py under `uv run --with
#         claude-agent-sdk==<SALA_LANE_SDK_PIN>`; the driver reads the key and the workspace id from the api lane's files
#         itself and hands them only to the CLI process the SDK spawns (the CLI, with CLAUDE_CODE_ENTRYPOINT=sdk-py set by
#         the SDK, never by hand), resumes the conversation, loads the user settings (hooks, plugins), the api lane's
#         --mcp-config, and draws a ❯ box the pane's readers know. The CLI registers as every pane's does, so idle checks,
#         /exit and the resume work as on any lane. While the record holds a refusal less than API_CREDIT_RETRY_S (6 h) old a row of sdk launches on the sdk lane's FALLBACK (lane_for_session;
#         the wrapper checks the record itself too), and a turn the credit refuses writes the record and puts the pane on the fallback at once (the
#         wrapper, exit 3 from the driver: row rewritten, one post, resumed on the fallback's line). The fallback is the lane fallback table's pick for
#         sdk (SALA_LANE_FALLBACK, bedrock by default: lane_fallback_pick, so that lane must be active and ready); subscription-1 only as the last
#         resort when the pick is not usable, said in the post and in lanes.log (sdk_fallback_lane, below). No Remote Control (as api).
# The CLI picks its auth when the process starts (ANTHROPIC_API_KEY before the stored login; a config directory keeps its
# own login), and the login in ~/.claude is untouched by a per-process key, so a switch is a relaunch with another env and
# never a re-auth. STATE, in the XDG state dir like the map: lanes.tsv, one "<tmux session>\t<lane>" row per session with
# a lane of its own; lane-default, the lane of every session without a row. Every launch path puts the session's lane on
# its line — spawn (the default lane), the sweep's resume (recycle, revive, the boot hook, restore, the retry workers,
# watch's deferred relaunch), the self-worker and unpark through resume_cmd — so a recycle brings an api-lane pane back on
# the api lane, which until today only SALA_NO_RELAUNCH could prevent (no_relaunch above). `sala lane` (lib/lane.sh) is
# the verb: it records and relaunches; nothing here relaunches by itself.
SALA_LANES="$SALA_STATE_DIR/lanes.tsv"; SALA_LANE_DEFAULT_FILE="$SALA_STATE_DIR/lane-default"; SALA_LANE_LOG="$SALA_STATE_DIR/lanes.log"
# the two watches' state, read here by lane_out (the rescue) and kept by lib/watch.sh (limit_tick, signin_tick)
SALA_LIMIT_STATE="${SALA_LIMIT_STATE:-$SALA_LOG_DIR/salamander-limit.json}"; SALA_SIGNIN_STATE="$SALA_STATE_DIR/lane-signin.state"
: "${SALA_LANE_API_KEY_FILE:=$HOME/.config/anthropic/api-key}"              # api: the key, 0600, read by the pane's shell at launch
: "${SALA_LANE_API_WORKSPACE_FILE:=$HOME/.config/anthropic/workspace-id}"   # api: the workspace id header's value; optional (a classic key needs none)
: "${SALA_LANE_API_MCP_CONFIG:=$HOME/.config/claude-lanes/api-mcp.json}"   # api: `--mcp-config` this file when it exists (the portal, GitHub: what the claude.ai connectors gave)
: "${SALA_LANE_BEDROCK_PROFILE:=}"                                          # bedrock: the AWS profile (its own key; the admin profile is never the lane's, lane_check refuses it); empty = unset, and lane_check says so
: "${SALA_LANE_BEDROCK_CREDENTIALS_FILE:=$HOME/.aws/credentials}"          # bedrock: where lane_check looks for the profile's [header] line (presence only; no value is read or shown)
: "${SALA_LANE_BEDROCK_PREFIX:=global}"                                    # bedrock: ANTHROPIC_BEDROCK_REGION_PREFIX (us eu apac jp au global)
# bedrock: the pinned models, Bedrock inference-profile ids in the GLOBAL form. Sources:
#   Opus 5.5   global.anthropic.claude-opus-5-5     CONFIRMED: Claude Code's Bedrock page (code.claude.com/docs/en/amazon-bedrock) gives it as what
#              ANTHROPIC_BEDROCK_REGION_PREFIX=global resolves the built-in Opus 5.5 default to, in a us-* region
#   Sonnet 5.5 global.anthropic.claude-sonnet-5-5   BY PATTERN: the base id anthropic.claude-sonnet-5-5 and the global endpoint for it are in
#   Haiku 5.5  global.anthropic.claude-haiku-5-5    Anthropic's Models overview and "Claude in Amazon Bedrock" pages, and the Claude Code page says the
#              prefix goes onto the built-in id; no primary doc prints these two global. strings. Unverified until a first launch: if Bedrock
#              refuses one, set SALA_LANE_BEDROCK_SONNET_MODEL / _HAIKU_MODEL in the sala config (the lane then runs as the ids say, nothing else changes)
# which of the model pins below the owner set (the config or the environment), taken before the defaults hide it: the newer-model
# dialog is answered from a set pin only, never from a built-in default (lib/stuck.sh sq_model_pick)
if [ -z "${SALA_LANE_MODELS_SET+x}" ]; then
    SALA_LANE_MODELS_SET=""
    for _lm in SALA_LANE_BEDROCK_{OPUS,SONNET,HAIKU}_MODEL SALA_LANE_AWSPLATFORM_{OPUS,SONNET,HAIKU}_MODEL; do [ -z "${!_lm:-}" ] || SALA_LANE_MODELS_SET+=" $_lm"; done
    unset _lm
fi
: "${SALA_LANE_BEDROCK_OPUS_MODEL:=global.anthropic.claude-opus-5-5}"
: "${SALA_LANE_BEDROCK_SONNET_MODEL:=global.anthropic.claude-sonnet-5-5}"
: "${SALA_LANE_BEDROCK_HAIKU_MODEL:=global.anthropic.claude-haiku-5-5}"
: "${SALA_JOB_LANE:=subscription-1}"   # the lane of sala's OWN scheduled model calls, the ones sala-watch starts (the stuck-operation helper, the parked-question sweep); a unit that makes model calls says its own lane in its ExecStart (`salamander lane exec <lane> --`). Default subscription-1 (the login on this box; max, its old word, works); set bedrock or api to move them
: "${SALA_LANE_AWSPLATFORM_PROFILE:=}"                                    # aws-platform: the AWS profile (may be the same IAM user as bedrock's; the admin profile is never the lane's, lane_check refuses it); empty = unset, and lane_check says so
: "${SALA_LANE_AWSPLATFORM_CREDENTIALS_FILE:=$HOME/.aws/credentials}"      # aws-platform: where lane_check looks for the profile's [header] line (presence only; no value is read or shown)
: "${SALA_LANE_AWSPLATFORM_WORKSPACE_ID:=}"                                # aws-platform: the workspace id (wrkspc_…; not a secret, and not known yet: empty, so lane_check refuses until it is set)
# aws-platform: the pinned models, the PLAIN Claude API ids (the doc: "Claude Platform on AWS uses the same model IDs as the direct Claude API").
# Sources: code.claude.com/docs/en/claude-platform-on-aws prints only the pin EXAMPLES claude-fable-5, claude-opus-4-8, claude-sonnet-5,
# claude-haiku-4-5 and says the opus alias resolves to Opus 5.5 without a pin, with no id string for it. So:
#   Opus 5.5   claude-opus-5-5     CONFIRMED by the installed CLI, whose built-in model table gives claude-opus-5-5 for this provider, and by the doc's "Opus 5.5"
#   Sonnet 5.5 claude-sonnet-5-5   BY PATTERN (the first-party default in the same table; the doc names no 5.5 id) — NOT the CLI's built-in for this provider, which is claude-sonnet-4-6
#   Haiku 5.5  claude-haiku-5-5    BY PATTERN (as Sonnet) — the CLI's built-in for this provider is claude-haiku-4-5
#              Unverified until a first launch: if the workspace refuses one, set SALA_LANE_AWSPLATFORM_SONNET_MODEL / _HAIKU_MODEL in the sala config
: "${SALA_LANE_AWSPLATFORM_OPUS_MODEL:=claude-opus-5-5}"
: "${SALA_LANE_AWSPLATFORM_SONNET_MODEL:=claude-sonnet-5-5}"
: "${SALA_LANE_AWSPLATFORM_HAIKU_MODEL:=claude-haiku-5-5}"
: "${SALA_LANE_TEAM_DIR:=$HOME/.claude-team}"                               # subscription-2 (team): its CLAUDE_CONFIG_DIR
: "${SALA_LANE_SUBSCRIPTION3_DIR:=$HOME/.claude-ultra-2}"                 # subscription-3 (Ultra 2): its CLAUDE_CONFIG_DIR
# A token file a lane signs in from, in place of the login in its directory: empty (the default) = the directory's
# own login. lib/lane-token.sh reads it into CLAUDE_CODE_OAUTH_TOKEN when the pane's shell runs the launch line;
# sala never reads the value.
: "${SALA_LANE_SUBSCRIPTION2_TOKEN_FILE:=}"
: "${SALA_LANE_SUBSCRIPTION3_TOKEN_FILE:=}"
# subscription-1's token file has a default path and counts only while a file is there, so a machine
# with no such file is on the login in ~/.claude; an empty value (set but blank) turns it off. While it counts and
# subscription-3's directory shares ~/.claude/projects, subscription-1 runs in that directory (lane_config_dir).
: "${SALA_LANE_SUBSCRIPTION1_TOKEN_FILE=$HOME/.claude/oauth-token-subscription-1}"
# the connector check before a lane move (lib/laneconn.sh); the time one `claude mcp list` gets (30 s was measured with a token)
: "${SALA_LANE_CONNECTOR_CHECK:=on}"; : "${SALA_LANE_CONNECTORS_TIMEOUT:=90}"
: "${SALA_LANE_SDK_PIN:=claude-agent-sdk==0.2.165}"                         # sdk: the SDK `uv run --with` fetches (the version smoke-tested)
: "${SALA_LANE_SDK_CMD:=}"      # sdk: the driver's interpreter, in place of `uv run --quiet --no-project --with <pin> python -I` (tests: a stub SDK)
: "${SALA_LANE_SDK_NOW:=}"      # sdk: the clock the credit record is read against (epoch seconds; tests), else now
# THE ACCOUNT BEHIND EACH LOGIN LANE (the sign-in watch, lib/watch.sh "SIGN-IN WATCH"): a config
# directory holds ONE login, so a /login typed in one pane re-signs its whole lane, and a lane can sit on another account
# unnoticed. This table says what `claude auth status --json` must report for each login lane's directory — its
# subscriptionType, and for the seat-based lane its orgName — and the watch alerts when a lane reports otherwise. Config, never
# learned from a run: a lane found on another account is a change, on the first look as on any later one.
: "${SALA_LANE_MAX_SUBSCRIPTION:=max}"     # subscription-1: the login in ~/.claude is the max subscription (Anthropic's own plan name)
: "${SALA_LANE_MAX_ORG:=}"                 # subscription-1: its orgName; empty = any (a personal login's organization is named after its email)
: "${SALA_LANE_TEAM_SUBSCRIPTION:=team}"   # subscription-2: the login in SALA_LANE_TEAM_DIR is the team seat …
: "${SALA_LANE_TEAM_ORG:=}"                # … of this organization (its orgName); empty = any (the sign-in watch then checks the subscription only)
: "${SALA_LANE_SUBSCRIPTION3_SUBSCRIPTION:=max}"   # subscription-3: a second Max subscription, in SALA_LANE_SUBSCRIPTION3_DIR
: "${SALA_LANE_SUBSCRIPTION3_ORG:=}"              # its orgName; empty = any
lane_expect() {  # <lane> → "<subscriptionType>|<orgName or empty>" the lane's login must report (subscription-1, subscription-2: Anthropic's own plan names are the config's values); nothing for a key lane
    local _n; _lane_norm_r _n "${1:-}"
    case "$_n" in
        subscription-1) echo "$SALA_LANE_MAX_SUBSCRIPTION|$SALA_LANE_MAX_ORG" ;;
        subscription-2) echo "$SALA_LANE_TEAM_SUBSCRIPTION|$SALA_LANE_TEAM_ORG" ;;
        subscription-3) echo "$SALA_LANE_SUBSCRIPTION3_SUBSCRIPTION|$SALA_LANE_SUBSCRIPTION3_ORG" ;;
    esac
}
SALA_LANES_KNOWN="subscription-1 api subscription-2 subscription-3 sdk bedrock aws-platform"
# THE RENAMED LANE (`awsplatform` became `aws-platform`). `awsplatform` was the lane's
# earlier name and stays a WORD for it: lane_norm turns it into the current name, and everything that reads a lane
# name from outside this code does it first — a typed argument (`sala lane awsplatform X`, `spawn --lane`, `op lane`), a row of
# lanes.tsv / lane-default / lane-state.tsv / the registry written before the rename. Writers always write the current name, and a
# write rewrites the old name in the rows it carries along; `sala lane --migrate` does the whole table once. The hyphen is a legal
# character in every place a lane name is a token (case patterns, awk fields, JSON values, CSS class names, file names) except a
# shell VARIABLE NAME: SALA_LANE_<ID>_<FIELD> is made by lane_varid, which drops the hyphen, so the config names of this lane stay
# SALA_LANE_AWSPLATFORM_* (an operator's config file keeps working).
# THE SUBSCRIPTION LANES' CODES: the lane `max` is `subscription-1` and the lane `team` is
# `subscription-2`; the first's display name is Ultra, set in ONE place (its label field: lane_label, SALA_LANE_SUBSCRIPTION1_LABEL;
# "THE LANE FIELDS" below) and read from there by everything sala shows. The old codes stay WORDS for the lanes exactly as awsplatform
# does: lane_norm turns them into the current code wherever one is read (typed arguments, lanes.tsv, lane-default, lane-state.tsv,
# lane-home.tsv, models.tsv, job and unit definitions, marker files, SALA_JOB_LANE, SALA_LANE_FALLBACK), nothing stored is rewritten
# by a read, and a NEW write records the new code (a write rewrites only the row it writes: no file is carried along in a new spelling,
# and `sala lane --migrate` still moves only awsplatform). Not renamed: the config variables (SALA_LANE_MAX_*, SALA_LANE_TEAM_*; the field
# overrides also take SALA_LANE_SUBSCRIPTION1_* and SALA_LANE_SUBSCRIPTION2_*), and Anthropic's own plan names (a login's subscriptionType
# `max` / `team`, the plans max_5x, max_20x, team_standard, team_premium). The one table of old words and their lanes:
SALA_LANE_RENAMED="awsplatform=aws-platform max=subscription-1 team=subscription-2 ultra-2=subscription-3"
_lane_norm_r() { case "${2:-}" in awsplatform) printf -v "$1" %s aws-platform;; max) printf -v "$1" %s subscription-1;; team) printf -v "$1" %s subscription-2;; ultra-2) printf -v "$1" %s subscription-3;; *) printf -v "$1" %s "${2:-}";; esac; }   # <var> <word> → the lane's current name in <var> (awsplatform → aws-platform, max → subscription-1, team → subscription-2); any other word as it came. No fork: the lane tables are read thousands of times in a run
lane_norm() { local _n; _lane_norm_r _n "${1:-}"; printf '%s\n' "$_n"; }   # <word> → the same on stdout
_lane_varid_r() { local _v=${2:-}; _v=${_v//-/}; printf -v "$1" %s "${_v^^}"; }   # <var> <lane> → the lane's part of a SALA_LANE_<ID>_<FIELD> variable name (aws-platform → AWSPLATFORM, subscription-1 → SUBSCRIPTION1: a hyphen cannot be in a variable name)
_lane_varid_old_r() { case "${2:-}" in subscription-1) printf -v "$1" %s MAX;; subscription-2) printf -v "$1" %s TEAM;; *) printf -v "$1" %s "";; esac; }   # <var> <lane> → the part the config used before the rename (MAX, TEAM: SALA_LANE_MAX_ACCOUNT keeps working); empty for a lane that was never renamed
lane_varid() { local _id; _lane_varid_r _id "${1:-}"; printf '%s' "$_id"; }
lane_known() { local w; _lane_norm_r w "${1:-}"; case " $SALA_LANES_KNOWN " in *" $w "*) return 0;; esac; return 1; }   # <word> → 0 when it names a lane (the old name of a renamed lane included)
# THE LANE FIELDS. What a lane IS, apart from how it launches: one row per lane, the same fields for every provider, so a
# Codex or Gemini lane later is another row and no new vocabulary. FIELDS ONLY: nothing here launches or changes anything;
# `sala lane --list` / `--json` print the rows, lane_fields_problems checks them.
#   id          what commands take (subscription-1, subscription-2, api, bedrock, aws-platform)   label   how it is shown, THE display name (Ultra, Team, API, Bedrock, Claude Platform on AWS)
#   provider    ids after the Vercel AI SDK: anthropic openai google google-vertex amazon-bedrock azure
#   client      what runs the model: claude-code claude-agent-sdk codex gemini-cli
#   org         the paying organization; project (optional) its division: an Anthropic workspace id, an OpenAI project, a Google Cloud project
#   billing     subscription | usage; for usage, payment: prepaid | postpaid; plan (subscriptions only): max_5x max_20x team_standard
#               team_premium chatgpt_plus chatgpt_pro chatgpt_business google_ai_pro google_ai_ultra
#   account     the sign-in email; credential (optional) how it signs in: login, key file, AWS or Google Cloud profile; region (optional)
#   status      active | inactive | not set up
# The defaults are the table below; any field is overridden by config as SALA_LANE_<ID>_<FIELD> (SALA_LANE_API_ORG=…,
# SALA_LANE_BEDROCK_STATUS=active; id cannot be; the subscription lanes' <ID> is SUBSCRIPTION1 / SUBSCRIPTION2, and the names they had before the
# rename, MAX and TEAM, still work). The display name of a lane is its `label` field and nowhere else: SALA_LANE_SUBSCRIPTION1_LABEL=Ultra. `sdk` is no lane of its own: the old sdk lane is the api lane with client
# claude-agent-sdk, so the word stays accepted everywhere it was (lanes.tsv rows, `sala lane sdk <session>`) as an ALIAS —
# lane_canonical sdk = api, lane_field sdk client = claude-agent-sdk — and keeps its launch (the pane program, the credit
# credit record (api_credit_ok), the pin SALA_LANE_SDK_PIN, the command SALA_LANE_SDK_CMD): those settings belong to the api lane's
# claude-agent-sdk client. `client` is a description: which client a pane launches is still decided by the lane word (api →
# claude, sdk → the pane program). bedrock launches
# (lane_check bedrock below); its status is DERIVED: active while lane_check passes, "not set up" while it does not (a config
# SALA_LANE_BEDROCK_STATUS still wins), and its region is the AWS region the pane launches with (SALA_LANE_BEDROCK_REGION, no default: unset = not set up). aws-platform
# is the same: status derived from lane_check, region the launch's AWS_REGION (SALA_LANE_AWSPLATFORM_REGION), and its project
# field is the workspace id.
SALA_LANES_DEFINED="subscription-1 subscription-2 subscription-3 api bedrock aws-platform"
SALA_LANE_FIELDS="id label provider client org project billing payment plan account credential region status"
lane_canonical() { case "${1:-}" in sdk) echo api;; *) lane_norm "${1:-}";; esac; }   # <word> → the lane it is a word for (sdk → api; awsplatform → aws-platform)
_lane_tilde_r() { case "$1" in "$HOME"/*) printf -v "$2" '~/%s' "${1#"$HOME"/}";; *) printf -v "$2" %s "$1";; esac; }   # <path> <var>
_lane_tilde() { local t; _lane_tilde_r "$1" t; printf '%s' "$t"; }
_lane_field_default_r() {  # <lane> <field> → _LFV, the table's value (empty for a field the lane leaves out); the lane fields are read thousands of times in a run, so no fork here
    local t1 t2 _ln
    _LFV=""; _lane_norm_r _ln "$1"
    case "$_ln:$2" in
        *:id) _LFV=$_ln ;;
        subscription-1:label) _LFV=Ultra ;; subscription-2:label) _LFV=Team ;; subscription-3:label) _LFV="Ultra 2" ;; api:label) _LFV=API ;; bedrock:label) _LFV=Bedrock ;; aws-platform:label) _LFV="Claude Platform on AWS" ;;
        bedrock:provider) _LFV=amazon-bedrock ;; *:provider) _LFV=anthropic ;;
        *:client) _LFV=claude-code ;;
        subscription-1:org) t1=${SALA_LANE_SUBSCRIPTION1_ACCOUNT:-${SALA_LANE_MAX_ACCOUNT:-}}; if [ -n "$t1" ]; then _LFV="$t1's Organization"; else _LFV=unconfirmed; fi ;;   # a personal login's organization is named after its email
        subscription-3:org) if [ -n "${SALA_LANE_SUBSCRIPTION3_ACCOUNT:-}" ]; then _LFV="$SALA_LANE_SUBSCRIPTION3_ACCOUNT's Organization"; else _LFV=unconfirmed; fi ;;
        subscription-2:org|api:org) _LFV=unconfirmed ;;   # SALA_LANE_<ID>_ORG names it
        bedrock:org) _LFV="AWS account" ;;
        aws-platform:org) _LFV="AWS-linked Anthropic organization" ;;   # AWS Marketplace provisions an organization of its own (not the Console one api uses)
        aws-platform:project) _LFV=$SALA_LANE_AWSPLATFORM_WORKSPACE_ID ;;   # the workspace id (not a secret)
        subscription-1:billing|subscription-2:billing|subscription-3:billing) _LFV=subscription ;; api:billing|bedrock:billing|aws-platform:billing) _LFV=usage ;;
        api:payment) _LFV=prepaid ;; bedrock:payment|aws-platform:payment) _LFV=postpaid ;;
        *:plan) ;;   # NO default: a plan is the account's own, so the config sets it (SALA_LANE_<ID>_PLAN); empty = not stated
        *:account) _LFV=unconfirmed ;;   # SALA_LANE_<ID>_ACCOUNT names it
        subscription-1:credential|subscription-2:credential|subscription-3:credential) _LFV=login ;;
        api:credential) _lane_tilde_r "$SALA_LANE_API_KEY_FILE" t1; _lane_tilde_r "$SALA_LANE_API_WORKSPACE_FILE" t2; _LFV="key file $t1 + workspace id file $t2" ;;
        bedrock:credential|aws-platform:credential) _LFV="AWS profile" ;;   # the wording only: the profile's name and the credentials file's path stay out of the fields
        bedrock:region|aws-platform:region) ;;   # NO default: a region names a place, so the config sets it (SALA_LANE_BEDROCK_REGION, SALA_LANE_AWSPLATFORM_REGION); empty = the lane is not set up
        subscription-1:status|subscription-3:status) _LFV=active ;; subscription-2:status|api:status) _LFV=inactive ;; bedrock:status|aws-platform:status) if lane_check "$_ln" >/dev/null 2>&1; then _LFV=active; else _LFV="not set up"; fi ;;   # api: no credit; bedrock: derived
    esac
    return 0
}
_lane_field_default() { _lane_field_default_r "$@"; [ -n "$_LFV" ] && printf '%s\n' "$_LFV"; return 0; }   # <lane> <field> → the table's value, empty for a field the lane leaves out
_lane_field_r() {  # <var> <lane|sdk> <field> → the value in <var> (the config override SALA_LANE_<ID>_<FIELD> when set and non-empty, else the table's; empty for a field the lane leaves out); 1 for a word that is no lane. No fork.
    local l f="${3:-}" u
    if [ "${2:-}" = sdk ] && [ "$f" = client ]; then printf -v "$1" %s claude-agent-sdk; return 0; fi
    l=${2:-}; [ "$l" = sdk ] && l=api; _lane_norm_r l "$l"
    lane_known "$l" || return 1
    case " $SALA_LANE_FIELDS " in *" $f "*) ;; *) return 1;; esac
    if [ "$f" != id ]; then
        _lane_varid_r u "$l"; u="SALA_LANE_${u}_${f^^}"
        if [ -n "${!u:-}" ]; then printf -v "$1" %s "${!u}"; return 0; fi
        _lane_varid_old_r u "$l"   # a config written before the rename (SALA_LANE_MAX_ACCOUNT, SALA_LANE_TEAM_ORG) still counts
        if [ -n "$u" ]; then u="SALA_LANE_${u}_${f^^}"; if [ -n "${!u:-}" ]; then printf -v "$1" %s "${!u}"; return 0; fi; fi
    fi
    _lane_field_default_r "$l" "$f"; printf -v "$1" %s "$_LFV"
}
lane_field() {  # <lane|sdk> <field> → the value: the config override SALA_LANE_<ID>_<FIELD> when set and non-empty, else the table's
    local _lf_v=""
    _lane_field_r _lf_v "$@" || return 1
    [ -n "$_lf_v" ] && printf '%s\n' "$_lf_v"
    return 0
}
lane_fields_tsv() {  # → one tab-separated row per defined lane, in SALA_LANE_FIELDS order (an empty field stays empty)
    local l f row v t=$'\t'
    for l in $SALA_LANES_DEFINED; do
        row=""; for f in $SALA_LANE_FIELDS; do v=""; _lane_field_r v "$l" "$f"; row="$row$v$t"; done
        printf '%s\n' "${row%"$t"}"
    done
}
lane_field_valid() {  # <field> <value> → 0 when the value is one the spec allows (a free-text field: always)
    local allowed=""
    case "$1" in
        provider) allowed="anthropic openai google google-vertex amazon-bedrock azure" ;;
        client) allowed="claude-code claude-agent-sdk codex gemini-cli" ;;
        billing) allowed="subscription usage" ;;
        payment) allowed="prepaid postpaid" ;;
        plan) allowed="max_5x max_20x team_standard team_premium chatgpt_plus chatgpt_pro chatgpt_business google_ai_pro google_ai_ultra" ;;
        status) case "$2" in active|inactive|"not set up") return 0;; esac; return 1 ;;
        *) return 0 ;;
    esac
    case " $allowed " in *" $2 "*) return 0;; esac
    return 1
}
lane_fields_problems() {  # <lane> → one line per field that breaks the spec (a value outside its list, usage with a plan, subscription with a payment, no account); nothing when it holds
    local l="$1" f v u bill pay plan
    for f in provider client billing payment plan status; do
        v=""; _lane_field_r v "$l" "$f"; [ -z "$v" ] && case "$f" in payment|plan) continue;; esac
        _lane_varid_r u "$l"
        lane_field_valid "$f" "$v" || echo "$l lane: $f '$v' is not one the lane fields allow (SALA_LANE_${u}_${f^^})"
    done
    bill=""; _lane_field_r bill "$l" billing
    case "$bill" in
        usage) pay=""; _lane_field_r pay "$l" payment; [ -z "$pay" ] && echo "$(lane_shown "$l") lane: usage billing needs a payment (prepaid or postpaid)"
               plan=""; _lane_field_r plan "$l" plan; [ -n "$plan" ] && echo "$(lane_shown "$l") lane: a plan belongs to a subscription, not usage billing" ;;
        subscription) pay=""; _lane_field_r pay "$l" payment; [ -n "$pay" ] && echo "$(lane_shown "$l") lane: a payment (prepaid, postpaid) belongs to usage billing, not a subscription" ;;
    esac
    v=""; _lane_field_r v "$l" account; [ -n "$v" ] || echo "$l lane: no account"
    return 0
}
# THE CREDIT RECORD (lib/api_credit.py has the rule and the format, lib/api-credit.sh the shell side):
# the API key's credit cannot be read, so the refusal is the signal. sdk_window_open → 0 while the key may be used: no refusal on
# record in the last API_CREDIT_RETRY_S seconds (default 6 h). A refusal (the driver's exit 3, a briefing's "credit balance") writes
# the record, and every sdk row launches on the sdk lane's fallback (sdk_fallback_lane) until the retry time passes; the first launch after it tries the key
# again, and a call that works removes the record. SALA_LANE_SDK_NOW is the tests' clock. There is no date gate (an earlier version had
# SALA_LANE_SDK_UNTIL); a setting by that name in an old config is ignored.
. "${BASH_SOURCE[0]%/*}/api-credit.sh"
sdk_window_open() { api_credit_ok "${SALA_LANE_SDK_NOW:-}"; }
sdk_closed_why() { local w; w=$(api_credit_when_local); printf 'the API credit refused a call%s' "${w:+ ($w)}"; }   # why the sdk lane is closed, for a message
# _sdk_fallback_r <var> [<why var>] → the lane an sdk row launches on while the credit is refused, in <var>: the lane fallback table's pick for
# sdk (lane_fallback_pick: SALA_LANE_FALLBACK, bedrock by default; that lane must be active and ready). When the pick is not usable (no entry or
# `none`, dormant, not set up, out) the last resort is subscription-1, whose login has no credit to run out: never a lane that would refuse the turn
# too. The reason, in plain words, goes to <why var> (empty when the table's pick stands). It forks, but only on this closed path.
_sdk_fallback_r() {
    local _t _w=""
    if _t=$(lane_fallback_pick sdk); then
        case "$_t" in ''|sdk|api) _w="the lane fallback table names no other lane than the API key's for sdk (SALA_LANE_FALLBACK)"; _t=subscription-1;; esac
    else _w=$_t; _t=subscription-1; fi
    printf -v "$1" %s "$_t"; [ -z "${2:-}" ] || printf -v "$2" %s "$_w"
}
sdk_fallback_lane() { local _f; _sdk_fallback_r _f; printf '%s\n' "$_f"; }   # → the lane an sdk row launches on while the credit is refused
# lane_effective <lane> → the lane a launch really goes on: sdk after its window → its fallback (the credit is gone, the
# key alone bills the workspace and the CLI on the key is the api lane; the launch goes back to sdk after the window expires)
lane_effective() { case "${1:-subscription-1}" in sdk) if sdk_window_open; then echo sdk; else sdk_fallback_lane; fi;; *) lane_norm "${1:-subscription-1}";; esac; }
_lane_effective_r() { local _e; _lane_norm_r _e "${2:-subscription-1}"; if [ "$_e" = sdk ] && ! sdk_window_open; then _sdk_fallback_r _e; fi; printf -v "$1" %s "$_e"; }   # <var> <lane>: lane_effective in a variable
_lane_default_r() { local _l=""; { IFS= read -r _l < "$SALA_LANE_DEFAULT_FILE"; } 2>/dev/null; _l=${_l//[$' \t\r']/}; _lane_norm_r _l "$_l"; lane_known "$_l" || _l=subscription-1; _lane_effective_r "$1" "$_l"; }
lane_default() { local l; _lane_default_r l; printf '%s\n' "$l"; }
_lane_row_raw_r() { printf -v "$1" %s ""; [ -n "${2:-}" ] && [ -r "$SALA_LANES" ] && _tsv_col_r "$1" "$SALA_LANES" "$2" 2; return 0; }   # <var> <session> → the word in its row as the file holds it (an old name stays old)
_lane_row_r() { _lane_row_raw_r "$1" "${2:-}"; _lane_norm_r "$1" "${!1}"; return 0; }   # <var> <session> → its own lane in <var> (the current name of a renamed lane; a row written before the rename still says awsplatform)
lane_row() { local _l; _lane_row_r _l "${1:-}"; [ -n "$_l" ] && printf '%s\n' "$_l"; return 0; }   # <session> → its own lane, or nothing
_lane_for_session_r() { local _fl; _lane_row_r _fl "${2:-}"; lane_known "$_fl" || _lane_pin_lane_r _fl "${2:-}"; if lane_known "$_fl"; then _lane_effective_r "$1" "$_fl"; else _lane_default_r "$1"; fi; }   # <var> <session>: its row, else its pin's lane (THE PINNED SESSIONS), else the default
lane_for_session() { local l; _lane_for_session_r l "${1:-}"; printf '%s\n' "$l"; }   # <session> → the lane it launches on (its row, else its pin's lane, else the default; no session → the default; an sdk row after the window → its fallback)
lane_dir() { local _n; _lane_norm_r _n "${1:-}"; case "$_n" in subscription-2) echo "$SALA_LANE_TEAM_DIR";; subscription-3) echo "$SALA_LANE_SUBSCRIPTION3_DIR";; esac; }   # <lane> → its config directory (subscription-2's: SALA_LANE_TEAM_DIR keeps its name)
# lane_config_dir <lane> → the CLAUDE_CONFIG_DIR the lane's launch line sets, or nothing (it sets none). subscription-1
# signed in by a token file needs no login in a directory of its own, so it takes subscription-3's directory when that one
# shares ~/.claude/projects: the connectors and settings there stay with a session that moves between the two.
_lane_config_dir_r() {  # <var> <lane>
    local _cn _ct; _lane_norm_r _cn "${2:-}"
    case "$_cn" in
        subscription-1) _lane_token_file_r _ct subscription-1
            if [ -n "$_ct" ] && [ "$SALA_LANE_SUBSCRIPTION3_DIR/projects" -ef "$HOME/.claude/projects" ]; then
                printf -v "$1" %s "$SALA_LANE_SUBSCRIPTION3_DIR"
            else printf -v "$1" %s ""; fi ;;
        subscription-2) printf -v "$1" %s "$SALA_LANE_TEAM_DIR" ;;
        subscription-3) printf -v "$1" %s "$SALA_LANE_SUBSCRIPTION3_DIR" ;;
        *) printf -v "$1" %s "" ;;
    esac
}
lane_config_dir() { local _cd; _lane_config_dir_r _cd "${1:-}"; [ -z "$_cd" ] || printf '%s\n' "$_cd"; return 0; }
_lane_token_file_r() {  # <var> <lane> → the token file the lane signs in from, or nothing
    local _n; _lane_norm_r _n "${2:-}"
    case "$_n" in
        subscription-1) if [ -n "$SALA_LANE_SUBSCRIPTION1_TOKEN_FILE" ] && { [ -e "$SALA_LANE_SUBSCRIPTION1_TOKEN_FILE" ] || [ -L "$SALA_LANE_SUBSCRIPTION1_TOKEN_FILE" ]; }; then
                printf -v "$1" %s "$SALA_LANE_SUBSCRIPTION1_TOKEN_FILE"
            else printf -v "$1" %s ""; fi ;;
        subscription-2) printf -v "$1" %s "$SALA_LANE_SUBSCRIPTION2_TOKEN_FILE" ;;
        subscription-3) printf -v "$1" %s "$SALA_LANE_SUBSCRIPTION3_TOKEN_FILE" ;;
        *) printf -v "$1" %s "" ;;
    esac
}
lane_token_ok() { [ -f "$1" ] && [ -r "$1" ] && grep -q '[^[:space:]]' -- "$1" 2>/dev/null; }   # <file> → 0 when it holds more than blanks
# lane_token_ready <lane> → 0 when the lane's launch line will start claude as far as its token file goes; else why not, 1.
# Asked before a running session is told to leave: the line itself would refuse (lib/lane-token.sh) and leave a bare shell.
lane_token_ready() {
    local _tf; _lane_token_file_r _tf "$1"
    [ -z "$_tf" ] || lane_token_ok "$_tf" || { echo "the $(lane_shown "$1") lane's token file is missing, unreadable or blank ($_tf)"; return 1; }
}
lane_rc() { local _n; _lane_norm_r _n "${1:-subscription-1}"; case "$_n" in api|sdk|bedrock|aws-platform) return 1;; esac; return 0; }   # <lane> → 0 when a claude on it can have a Remote Control bridge (a claude.ai login behind it)
lane_plain_path() { case "$1" in ''|*[!A-Za-z0-9/._~+-]*) return 1;; esac; return 0; }   # typed into a shell unquoted: mod_env_prefix's test
lane_plain_word() { case "$1" in ''|*[!A-Za-z0-9._:+-]*) return 1;; esac; return 0; }   # a value typed unquoted after VAR= (a profile name, a region, a model id)
# lane_bedrock_has_profile → 0 when SALA_LANE_BEDROCK_CREDENTIALS_FILE holds a line that is exactly `[<profile>]`. Presence of the
# header only: awk prints nothing and the file's other lines (the key values) are neither kept nor shown.
lane_aws_profile_in() {  # <credentials file> <profile> → 0 when the file holds that header line (the one reader of the file, for both AWS lanes)
    [ -r "$1" ] || return 1
    awk -v h="[$2]" '{ sub(/[ \t\r]+$/, "") } $0 == h { f = 1; exit } END { exit !f }' "$1" 2>/dev/null
}
lane_bedrock_has_profile() { lane_aws_profile_in "$SALA_LANE_BEDROCK_CREDENTIALS_FILE" "$SALA_LANE_BEDROCK_PROFILE"; }
lane_aws_platform_has_profile() { lane_aws_profile_in "$SALA_LANE_AWSPLATFORM_CREDENTIALS_FILE" "$SALA_LANE_AWSPLATFORM_PROFILE"; }
# lane_workspace_id_ok <id> → 0 when it is `wrkspc_` followed by letters, digits or underscores (the shape of the doc's example: wrkspc_ and a run of letters and digits)
lane_workspace_id_ok() { case "${1:-}" in wrkspc_?*) case "${1#wrkspc_}" in *[!A-Za-z0-9_]*) return 1;; esac; return 0;; esac; return 1; }
# lane_check <lane> → 0 when its prerequisites are there; else why not on stdout, 1. Asked before anything is recorded or
# relaunched (lib/lane.sh), and by spawn for the default lane: a pane relaunched onto a lane that cannot launch would sit at
# a login screen or die at its shell, forty times over.
lane_check() {
    local d v _ln
    _lane_norm_r _ln "${1:-}"
    case "$_ln" in
        subscription-1) local t1 d1; _lane_token_file_r t1 subscription-1
             [ -n "$t1" ] || return 0
             lane_token_ok "$t1" || { echo "$(lane_shown "$_ln") lane: the token file $t1 is unreadable or empty (SALA_LANE_SUBSCRIPTION1_TOKEN_FILE)"; return 1; }
             lane_plain_path "$t1" || { echo "$_ln lane: the token file's path needs shell quoting: a typed launch line cannot carry $t1"; return 1; }
             _lane_config_dir_r d1 subscription-1
             [ -z "$d1" ] || lane_plain_path "$d1" || { echo "$_ln lane: the config directory's path needs shell quoting, which a typed launch line cannot carry: $d1"; return 1; }
             return 0 ;;
        api) [ -r "$SALA_LANE_API_KEY_FILE" ] || { echo "api lane: the key file $SALA_LANE_API_KEY_FILE is missing or unreadable (SALA_LANE_API_KEY_FILE)"; return 1; }
             [ -s "$SALA_LANE_API_KEY_FILE" ] || { echo "api lane: the key file $SALA_LANE_API_KEY_FILE is empty"; return 1; }
             lane_plain_path "$SALA_LANE_API_KEY_FILE" || { echo "api lane: the key file's path needs shell quoting, which a typed launch line cannot carry: $SALA_LANE_API_KEY_FILE"; return 1; }
             if [ -e "$SALA_LANE_API_WORKSPACE_FILE" ]; then
                 [ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && [ -s "$SALA_LANE_API_WORKSPACE_FILE" ] || { echo "api lane: the workspace-id file $SALA_LANE_API_WORKSPACE_FILE exists but is empty or unreadable (SALA_LANE_API_WORKSPACE_FILE; remove it for a key that needs no header)"; return 1; }
                 lane_plain_path "$SALA_LANE_API_WORKSPACE_FILE" || { echo "api lane: the workspace-id file's path needs shell quoting: $SALA_LANE_API_WORKSPACE_FILE"; return 1; }
             fi
             if [ -n "$SALA_LANE_API_MCP_CONFIG" ] && [ -e "$SALA_LANE_API_MCP_CONFIG" ]; then
                 [ -r "$SALA_LANE_API_MCP_CONFIG" ] && lane_plain_path "$SALA_LANE_API_MCP_CONFIG" || { echo "api lane: the --mcp-config file $SALA_LANE_API_MCP_CONFIG is unreadable or its path needs quoting (SALA_LANE_API_MCP_CONFIG)"; return 1; }
             fi
             return 0 ;;
        subscription-2|subscription-3)
             d=$(lane_dir "$_ln"); v=SALA_LANE_TEAM_DIR; [ "$_ln" = subscription-2 ] || v=SALA_LANE_SUBSCRIPTION3_DIR   # the config's name for the directory, as before the rename
             [ -n "$d" ] && [ -d "$d" ] || { echo "$(lane_shown "$_ln") lane: not configured — no config directory at ${d:-?} ($v; make one with: CLAUDE_CONFIG_DIR=${d:-<dir>} claude, and log in there once)"; return 1; }
             local tf; _lane_token_file_r tf "$_ln"
             # a named token file is the lane's sign-in: the directory's own login does not stand in for it
             if [ -n "$tf" ]; then
                 v=SALA_LANE_SUBSCRIPTION${_ln#subscription-}_TOKEN_FILE
                 lane_token_ok "$tf" ||
                     { echo "$(lane_shown "$_ln") lane: the token file $tf is missing," \
                           "unreadable or empty ($v)"; return 1; }
                 lane_plain_path "$tf" ||
                     { echo "$_ln lane: the token file's path needs shell quoting:" \
                           "a typed launch line cannot carry $tf"; return 1; }
             else
                 [ -s "$d/.credentials.json" ] ||
                     { echo "$(lane_shown "$_ln") lane: $d is not signed in (no .credentials.json there)" \
                           "— log in once with: CLAUDE_CONFIG_DIR=$d claude"; return 1; }
             fi
             lane_plain_path "$d" || { echo "$_ln lane: the config directory's path needs shell quoting, which a typed launch line cannot carry: $d"; return 1; }
             return 0 ;;
        sdk) # the key and the workspace id as api's (read by the driver, not a shell), then what the pane program needs
             sdk_window_open || { echo "sdk lane: $(sdk_closed_why) — a session recorded on sdk launches on the $(lane_label "$(sdk_fallback_lane)") lane until then (API_CREDIT_RETRY_S)"; return 1; }
             [ -r "$SALA_LANE_API_KEY_FILE" ] || { echo "sdk lane: the key file $SALA_LANE_API_KEY_FILE is missing or unreadable (SALA_LANE_API_KEY_FILE)"; return 1; }
             [ -s "$SALA_LANE_API_KEY_FILE" ] || { echo "sdk lane: the key file $SALA_LANE_API_KEY_FILE is empty"; return 1; }
             if [ -e "$SALA_LANE_API_WORKSPACE_FILE" ]; then
                 [ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && [ -s "$SALA_LANE_API_WORKSPACE_FILE" ] || { echo "sdk lane: the workspace-id file $SALA_LANE_API_WORKSPACE_FILE exists but is empty or unreadable (SALA_LANE_API_WORKSPACE_FILE; remove it for a key that needs no header)"; return 1; }
             fi
             [ -n "$SALA_LANE_API_MCP_CONFIG" ] && [ -r "$SALA_LANE_API_MCP_CONFIG" ] || { echo "sdk lane: the --mcp-config file ${SALA_LANE_API_MCP_CONFIG:-(unset)} is missing or unreadable (SALA_LANE_API_MCP_CONFIG) — an SDK session has no claude.ai connector, the file names their stand-ins"; return 1; }
             if [ -n "$SALA_LANE_SDK_CMD" ]; then d=${SALA_LANE_SDK_CMD%% *}; else d=uv; fi
             command -v "$d" >/dev/null 2>&1 || { echo "sdk lane: '$d' is not on PATH (the driver runs under it: uv run --with $SALA_LANE_SDK_PIN, or SALA_LANE_SDK_CMD)"; return 1; }
             [ -r "$SALA_ROOT/contrib/sdk-pane/driver.py" ] || { echo "sdk lane: the driver $SALA_ROOT/contrib/sdk-pane/driver.py is missing"; return 1; }
             lane_plain_path "$SALA_BIN" || { echo "sdk lane: salamander's own path needs shell quoting, which a typed launch line cannot carry: $SALA_BIN"; return 1; }
             [ -x "$SALA_CLAUDE" ] || { echo "sdk lane: no claude launcher at $SALA_CLAUDE (SALA_CLAUDE) — the SDK is pointed at sala's own CLI"; return 1; }
             return 0 ;;
        bedrock) # the AWS profile's own key, the --mcp-config file as api's, sala's launcher; nothing here reads a value
             [ -n "$SALA_LANE_BEDROCK_PROFILE" ] || { echo "bedrock lane: the AWS profile is not set — put SALA_LANE_BEDROCK_PROFILE=<profile name> in the sala config (the profile's key lives in $SALA_LANE_BEDROCK_CREDENTIALS_FILE)"; return 1; }
             lane_plain_word "$SALA_LANE_BEDROCK_PROFILE" || { echo "bedrock lane: the profile name '$SALA_LANE_BEDROCK_PROFILE' is empty or has characters a typed launch line cannot carry (SALA_LANE_BEDROCK_PROFILE)"; return 1; }
             case "${SALA_LANE_BEDROCK_PROFILE,,}" in *admin*) echo "bedrock lane: the profile must be the lane's own key, not an administrator profile (SALA_LANE_BEDROCK_PROFILE)"; return 1;; esac
             lane_bedrock_has_profile || { echo "bedrock lane: no [$SALA_LANE_BEDROCK_PROFILE] profile in $SALA_LANE_BEDROCK_CREDENTIALS_FILE — run the key-entry script to add it"; return 1; }
             v=""; _lane_field_r v bedrock region
             [ -n "$v" ] || { echo "bedrock lane: the AWS region is not set — put SALA_LANE_BEDROCK_REGION=<region> in the sala config (for example us-east-1; the region where your Bedrock access is enabled)"; return 1; }
             for d in "$v" "$SALA_LANE_BEDROCK_OPUS_MODEL" "$SALA_LANE_BEDROCK_SONNET_MODEL" "$SALA_LANE_BEDROCK_HAIKU_MODEL"; do
                 lane_plain_word "$d" || { echo "bedrock lane: the region or a model id is empty or has characters a typed launch line cannot carry (SALA_LANE_BEDROCK_REGION, SALA_LANE_BEDROCK_OPUS_MODEL, _SONNET_MODEL, _HAIKU_MODEL)"; return 1; }
             done
             case "$SALA_LANE_BEDROCK_PREFIX" in us|eu|apac|jp|au|global) ;; *) echo "bedrock lane: the region prefix '$SALA_LANE_BEDROCK_PREFIX' is not one of us eu apac jp au global (SALA_LANE_BEDROCK_PREFIX)"; return 1;; esac
             if [ -n "$SALA_LANE_API_MCP_CONFIG" ] && [ -e "$SALA_LANE_API_MCP_CONFIG" ]; then
                 [ -r "$SALA_LANE_API_MCP_CONFIG" ] && lane_plain_path "$SALA_LANE_API_MCP_CONFIG" || { echo "bedrock lane: the --mcp-config file $SALA_LANE_API_MCP_CONFIG is unreadable or its path needs quoting (SALA_LANE_API_MCP_CONFIG)"; return 1; }
             fi
             [ -x "$SALA_CLAUDE" ] || { echo "bedrock lane: no claude launcher at $SALA_CLAUDE (SALA_CLAUDE)"; return 1; }
             return 0 ;;
        aws-platform) # Claude Platform on AWS: the profile's own key as bedrock's, a workspace id, the --mcp-config file, sala's launcher; nothing here reads a value
             [ -n "$SALA_LANE_AWSPLATFORM_PROFILE" ] || { echo "aws-platform lane: the AWS profile is not set — put SALA_LANE_AWSPLATFORM_PROFILE=<profile name> in the sala config (the profile's key lives in $SALA_LANE_AWSPLATFORM_CREDENTIALS_FILE)"; return 1; }
             lane_plain_word "$SALA_LANE_AWSPLATFORM_PROFILE" || { echo "aws-platform lane: the profile name '$SALA_LANE_AWSPLATFORM_PROFILE' is empty or has characters a typed launch line cannot carry (SALA_LANE_AWSPLATFORM_PROFILE)"; return 1; }
             case "${SALA_LANE_AWSPLATFORM_PROFILE,,}" in *admin*) echo "aws-platform lane: the profile must be the lane's own key, not an administrator profile (SALA_LANE_AWSPLATFORM_PROFILE)"; return 1;; esac
             [ -n "$SALA_LANE_AWSPLATFORM_WORKSPACE_ID" ] || { echo "aws-platform lane: no workspace id yet — set SALA_LANE_AWSPLATFORM_WORKSPACE_ID to the wrkspc_… id of the Claude Platform on AWS workspace (not a secret; the lane cannot launch without it)"; return 1; }
             lane_workspace_id_ok "$SALA_LANE_AWSPLATFORM_WORKSPACE_ID" || { echo "aws-platform lane: SALA_LANE_AWSPLATFORM_WORKSPACE_ID is not a workspace id (wrkspc_ followed by letters, digits or underscores)"; return 1; }
             lane_aws_platform_has_profile || { echo "aws-platform lane: no [$SALA_LANE_AWSPLATFORM_PROFILE] profile in $SALA_LANE_AWSPLATFORM_CREDENTIALS_FILE — run the key-entry script to add it"; return 1; }
             v=""; _lane_field_r v aws-platform region
             [ -n "$v" ] || { echo "aws-platform lane: the AWS region is not set — put SALA_LANE_AWSPLATFORM_REGION=<region> in the sala config (the region of your Claude Platform on AWS workspace; the endpoint is aws-external-anthropic.<region>.api.aws)"; return 1; }
             for d in "$v" "$SALA_LANE_AWSPLATFORM_OPUS_MODEL" "$SALA_LANE_AWSPLATFORM_SONNET_MODEL" "$SALA_LANE_AWSPLATFORM_HAIKU_MODEL"; do
                 lane_plain_word "$d" || { echo "aws-platform lane: the region or a model id is empty or has characters a typed launch line cannot carry (SALA_LANE_AWSPLATFORM_REGION, SALA_LANE_AWSPLATFORM_OPUS_MODEL, _SONNET_MODEL, _HAIKU_MODEL)"; return 1; }
             done
             if [ -n "$SALA_LANE_API_MCP_CONFIG" ] && [ -e "$SALA_LANE_API_MCP_CONFIG" ]; then
                 [ -r "$SALA_LANE_API_MCP_CONFIG" ] && lane_plain_path "$SALA_LANE_API_MCP_CONFIG" || { echo "aws-platform lane: the --mcp-config file $SALA_LANE_API_MCP_CONFIG is unreadable or its path needs quoting (SALA_LANE_API_MCP_CONFIG)"; return 1; }
             fi
             [ -x "$SALA_CLAUDE" ] || { echo "aws-platform lane: no claude launcher at $SALA_CLAUDE (SALA_CLAUDE)"; return 1; }
             return 0 ;;
        *) echo "unknown lane '${1:-}' (one of: $SALA_LANES_KNOWN)"; return 1 ;;
    esac
}
# lane_env_names <lane> → the environment variables the lane puts on the launch line, space-separated (what `sala lane
# --dry-run` shows: names, never values); nothing for subscription-1 unless it signs in from a token file
lane_env_names() {
    local _ln; _lane_norm_r _ln "${1:-subscription-1}"
    case "$_ln" in
        api) printf 'ANTHROPIC_API_KEY'; [ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && printf ' ANTHROPIC_CUSTOM_HEADERS'; echo ' ENABLE_PROMPT_CACHING_1H' ;;   # the last: a long-lived pane's line only, never a job (lane_env_prefix)
        sdk) printf 'ANTHROPIC_API_KEY'; [ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && printf ' ANTHROPIC_CUSTOM_HEADERS'; echo ;;   # handed to the CLI by the driver, nothing on the typed line (no cache switch: the driver's own call)
        subscription-1) local _tf _d1; _lane_token_file_r _tf "$_ln"; _lane_config_dir_r _d1 "$_ln"
            [ -z "$_tf" ] || echo CLAUDE_CODE_OAUTH_TOKEN${_d1:+ CLAUDE_CONFIG_DIR SALA_LANE_MARK} ;;
        subscription-2|subscription-3) local _tf; _lane_token_file_r _tf "$_ln"
            echo CLAUDE_CONFIG_DIR${_tf:+ CLAUDE_CODE_OAUTH_TOKEN} ;;
        bedrock) echo AWS_PROFILE CLAUDE_CODE_USE_BEDROCK AWS_REGION ANTHROPIC_BEDROCK_REGION_PREFIX ANTHROPIC_DEFAULT_OPUS_MODEL ANTHROPIC_DEFAULT_SONNET_MODEL ANTHROPIC_DEFAULT_HAIKU_MODEL ENABLE_PROMPT_CACHING_1H_BEDROCK ;;   # no secret among them: the AWS keys are the profile's, read by the CLI; the last is for a long-lived pane only, never a job (lane_env_prefix)
        aws-platform) echo AWS_PROFILE CLAUDE_CODE_USE_ANTHROPIC_AWS ANTHROPIC_AWS_WORKSPACE_ID AWS_REGION ANTHROPIC_DEFAULT_OPUS_MODEL ANTHROPIC_DEFAULT_SONNET_MODEL ANTHROPIC_DEFAULT_HAIKU_MODEL ENABLE_PROMPT_CACHING_1H ;;   # no secret among them: the AWS keys are the profile's, read by the CLI; the last is for a long-lived pane only, never a job (lane_env_prefix)
    esac
}
# lane_unset_names <lane> → the variables a lane's launch line unsets first (`env -u`), the ones that would change its routing or signing.
# aws-platform: Bedrock and Foundry take precedence over Claude Platform on AWS (the doc), and a workspace API key takes precedence over SigV4.
# The subscription lanes: everything another lane sets that would reroute, re-bill or re-pin the pane, in case its shell exported it. AWS_PROFILE and
# AWS_REGION stay (inert without a provider switch, and the user's own AWS tools read them), as does subscription-1's CLAUDE_CONFIG_DIR (the user's
# own place for that login, permission_mode_args; subscription-2's line sets its own).
SALA_SUBSCRIPTION_UNSET="ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_ANTHROPIC_AWS CLAUDE_CODE_USE_FOUNDRY ANTHROPIC_BEDROCK_REGION_PREFIX ANTHROPIC_AWS_WORKSPACE_ID ANTHROPIC_AWS_API_KEY ANTHROPIC_DEFAULT_OPUS_MODEL ANTHROPIC_DEFAULT_SONNET_MODEL ANTHROPIC_DEFAULT_HAIKU_MODEL ENABLE_PROMPT_CACHING_1H ENABLE_PROMPT_CACHING_1H_BEDROCK"
lane_unset_names() {
    local _n; _lane_norm_r _n "${1:-}"
    case "$_n" in
        subscription-1|subscription-2|subscription-3)
            # once any lane names a token file, a lane without one drops a token the shell still holds, so only its
            # own lane signs in with it
            local _tf _t1 _out=$SALA_SUBSCRIPTION_UNSET; _lane_token_file_r _tf "$_n"; _lane_token_file_r _t1 subscription-1
            [ -n "$_tf" ] || [ -z "$SALA_LANE_SUBSCRIPTION2_TOKEN_FILE$SALA_LANE_SUBSCRIPTION3_TOKEN_FILE$_t1" ] || _out="$_out CLAUDE_CODE_OAUTH_TOKEN"
            # SALA_LANE_MARK says a process in subscription-3's directory is on subscription-1 (proc_lane), so no line
            # inherits it; subscription-1's line sets it again when it runs there
            _out="$_out SALA_LANE_MARK"
            echo "$_out" ;;
        aws-platform) echo CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_FOUNDRY ANTHROPIC_AWS_API_KEY SALA_LANE_MARK ;;
    esac
}
# lane_pin_json <lane> → the lane's model pins as a `--settings` value; nothing for a lane that pins none. The `env` block of the user's own
# settings.json replaces the launch shell's values, so the pins must also come from --settings, which outranks it (code.claude.com/docs/en/settings);
# a pin given there is not offered Claude Code's "update the pinned model" prompt either, whose accept writes to user settings (amazon-bedrock,
# "Startup model checks", CLI 2.1.354). Only the LAST --settings on a command line counts: a caller with one of its own merges this into it.
lane_pin_json() {
    local _ln _o _s _h; _lane_norm_r _ln "${1:-}"
    case "$_ln" in
        bedrock) _o=$SALA_LANE_BEDROCK_OPUS_MODEL _s=$SALA_LANE_BEDROCK_SONNET_MODEL _h=$SALA_LANE_BEDROCK_HAIKU_MODEL ;;
        aws-platform) _o=$SALA_LANE_AWSPLATFORM_OPUS_MODEL _s=$SALA_LANE_AWSPLATFORM_SONNET_MODEL _h=$SALA_LANE_AWSPLATFORM_HAIKU_MODEL ;;
        *) return 0 ;;
    esac
    printf '{"env":{"ANTHROPIC_DEFAULT_OPUS_MODEL":"%s","ANTHROPIC_DEFAULT_SONNET_MODEL":"%s","ANTHROPIC_DEFAULT_HAIKU_MODEL":"%s"}}' "$_o" "$_s" "$_h"
}
# lane_settings_check → `sala lane check`: each user settings.json whose `env` block sets a lane's variable, by NAME (never a value). Such a value
# replaces the launch line's in every session that reads the file; only the bedrock and aws-platform model pins are safe from it (--settings).
# 0 when there is none; 1 when one does, or a file cannot be read as JSON.
lane_settings_check() {
    python3 -I -c 'import json, os, sys
names, seen, bad = sys.argv[1].split(), set(), 0
for path in sys.argv[2:]:
    if os.path.realpath(path) in seen or not os.path.exists(path):
        continue
    seen.add(os.path.realpath(path))
    try:
        with open(path, encoding="utf-8") as f:
            env = json.load(f).get("env") or {}
        found = [n for n in names if n in env]
    except Exception:
        print("%s: cannot be read as JSON, so its env block is not checked" % path)
        bad = 1
        continue
    if found:
        print("%s: its env block sets %s" % (path, " ".join(found)))
        bad = 1
if bad and seen:
    print("Claude Code applies these over what a lane puts on the launch line (the bedrock and aws-platform lines also give their model pins by --settings, which wins). Remove a key unless every lane is meant to have it; a running session keeps the value until it is relaunched.")
elif not bad:
    print("no lane variable in the user settings env block (%d file(s) read)" % len(seen))
sys.exit(bad)' "$(lane_job_unset)" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" "$HOME/.claude/settings.json" "$SALA_LANE_TEAM_DIR/settings.json" "$SALA_LANE_SUBSCRIPTION3_DIR/settings.json"
}
lane_unset_args() { local n o="" names; names=$(lane_unset_names "${1:-}"); for n in $names; do o="$o -u $n"; done; echo "${o# }"; }   # → "-u A -u B"
# lane_env_prefix <lane> [job] → "VAR=… " for a claude launch line typed into a pane's shell (spawn, resume_cmd); `env -u …` alone for
# subscription-1 with no token file.
# bedrock, a pane only: ENABLE_PROMPT_CACHING_1H_BEDROCK=1 (the CLI writes the 1-hour prompt cache there, as on the subscription-1 lane; without it a
# long-lived pane on Bedrock writes the 5-minute one and a wake after five idle minutes rewrites its whole context). The second argument
# `job` (lane_job_env) leaves it off: a one-shot `claude -p` never reuses a cache entry past five minutes, and the 1-hour write costs more.
# api and aws-platform, a pane only: ENABLE_PROMPT_CACHING_1H=1 (Claude Code 2.1.312: "5 minutes unless ENABLE_PROMPT_CACHING_1H=1" for an API key
# or any provider but a Claude subscription; the _BEDROCK variant is read only when the provider is bedrock, and aws-platform's is anthropicAws).
# subscription-1 and subscription-2 are subscriptions (billing=subscription) and get the 1 hour on their own; sdk's line is no `claude` line. Same `job` rule.
# POSIX shells (bash, zsh, sh): `$(cat <path>)` inside double quotes is run by the pane's shell, so the value never appears
# in what sala types or logs; the paths are absolute and unquoted (lane_check refused any that would need quoting).
# <token file> [job] → the assignment in front of a token lane's line; a job gets no token (its words are printed and
# passed as arguments, where a value must not be). It goes before `env`, so the value is in no argv.
_SALA_LANE_TOKEN_SH="${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/lane-token.sh"
# A token file goes on the line as `sh lane-token.sh <file>` ahead of the command: the pane's shell starts claude only when the
# file still holds a token at that moment (lib/lane-token.sh).
_lane_token_prefix() {
    [ -n "$1" ] && [ "${2:-}" != job ] || return 0
    local _s=$_SALA_LANE_TOKEN_SH _f=$1
    lane_plain_path "$_s" || printf -v _s %q "$_s"
    lane_plain_path "$_f" || printf -v _f %q "$_f"
    printf 'sh %s %s ' "$_s" "$_f"
}
lane_env_prefix() {
    local _ln; _lane_norm_r _ln "${1:-subscription-1}"
    case "$_ln" in
        # the values stand BEFORE env: the shell puts an assignment in the environment, but a word after `env` is expanded
        # into env's arguments, which every local user can read
        api)  printf 'ANTHROPIC_API_KEY="$(cat %s)" ' "$SALA_LANE_API_KEY_FILE"
              [ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && printf 'ANTHROPIC_CUSTOM_HEADERS="anthropic-workspace-id: $(cat %s)" ' "$SALA_LANE_API_WORKSPACE_FILE"
              printf 'env -u SALA_LANE_MARK '
              [ "${2:-}" = job ] || printf 'ENABLE_PROMPT_CACHING_1H=1 ' ;;
        subscription-1) local _t1 _d1; _lane_token_file_r _t1 subscription-1; _lane_config_dir_r _d1 subscription-1
              _lane_token_prefix "$_t1" "${2:-}"
              if [ -z "$_d1" ]; then
                  # the pane's own shell decides: a directory that came with an inherited mark goes with it
                  printf 'env %s%s ' "$([ "${2:-}" = job ] || echo '${SALA_LANE_MARK:+-uCLAUDE_CONFIG_DIR} ')" "$(lane_unset_args subscription-1)"
              else printf 'env %s ' "$(lane_unset_args subscription-1)"; fi
              # a job is handed neither the token nor the directory: it keeps to the login in ~/.claude
              [ -z "$_d1" ] || [ "${2:-}" = job ] || printf 'CLAUDE_CONFIG_DIR=%s SALA_LANE_MARK=subscription-1 ' "$_d1" ;;
        subscription-2) _lane_token_prefix "$SALA_LANE_SUBSCRIPTION2_TOKEN_FILE" "${2:-}"
              # lane_dir's values, without the subshell
              printf 'env %s CLAUDE_CONFIG_DIR=%s ' "$(lane_unset_args subscription-2)" "$SALA_LANE_TEAM_DIR" ;;
        subscription-3) _lane_token_prefix "$SALA_LANE_SUBSCRIPTION3_TOKEN_FILE" "${2:-}"
              printf 'env %s CLAUDE_CONFIG_DIR=%s ' \
                  "$(lane_unset_args subscription-3)" "$SALA_LANE_SUBSCRIPTION3_DIR" ;;
        bedrock) local _reg; _lane_field_r _reg bedrock region; printf 'env -u SALA_LANE_MARK AWS_PROFILE=%s CLAUDE_CODE_USE_BEDROCK=1 AWS_REGION=%s ANTHROPIC_BEDROCK_REGION_PREFIX=%s ANTHROPIC_DEFAULT_OPUS_MODEL=%s ANTHROPIC_DEFAULT_SONNET_MODEL=%s ANTHROPIC_DEFAULT_HAIKU_MODEL=%s ' \
                 "$SALA_LANE_BEDROCK_PROFILE" "$_reg" "$SALA_LANE_BEDROCK_PREFIX" "$SALA_LANE_BEDROCK_OPUS_MODEL" "$SALA_LANE_BEDROCK_SONNET_MODEL" "$SALA_LANE_BEDROCK_HAIKU_MODEL"
                 [ "${2:-}" = job ] || printf 'ENABLE_PROMPT_CACHING_1H_BEDROCK=1 ' ;;   # names and ids: lane_check refused any that needs quoting
        aws-platform) local _rap _ru; _lane_field_r _rap aws-platform region; _ru=$(lane_unset_args aws-platform); printf 'env %s AWS_PROFILE=%s CLAUDE_CODE_USE_ANTHROPIC_AWS=1 ANTHROPIC_AWS_WORKSPACE_ID=%s AWS_REGION=%s ANTHROPIC_DEFAULT_OPUS_MODEL=%s ANTHROPIC_DEFAULT_SONNET_MODEL=%s ANTHROPIC_DEFAULT_HAIKU_MODEL=%s ' "$_ru" \
                 "$SALA_LANE_AWSPLATFORM_PROFILE" "$SALA_LANE_AWSPLATFORM_WORKSPACE_ID" "$_rap" "$SALA_LANE_AWSPLATFORM_OPUS_MODEL" "$SALA_LANE_AWSPLATFORM_SONNET_MODEL" "$SALA_LANE_AWSPLATFORM_HAIKU_MODEL"
                 [ "${2:-}" = job ] || printf 'ENABLE_PROMPT_CACHING_1H=1 ' ;;   # `env -u …` first: Bedrock and Foundry win the routing and an API key wins over SigV4, so the line makes sure none is there; names and ids otherwise, lane_check refused any that needs quoting
    esac
    return 0
}
# lane_args <lane> → the arguments the lane adds after the command (" --mcp-config <file>" on api when the file is there, as
# the hand-made lane-relaunch.sh did: the claude.ai connectors are gone under a key, that file names their stand-ins)
# bedrock and aws-platform first give their model pins again by --settings (lane_pin_json, above).
# A second argument, the session, adds the pane's own agent-key file (agent_key_args, below) on every lane that runs the claude CLI.
# _lane_mcp_config_r <var> <lane> → the file the lane's line adds with --mcp-config, or nothing. Read by lane_args and by the
# connector check (lib/laneconn.sh), so both count the same servers.
_lane_mcp_config_r() {
    local _n; _lane_norm_r _n "${2:-}"; printf -v "$1" %s ""
    case "$_n" in api|bedrock|aws-platform)
        [ -z "$SALA_LANE_API_MCP_CONFIG" ] || [ ! -r "$SALA_LANE_API_MCP_CONFIG" ] || printf -v "$1" %s "$SALA_LANE_API_MCP_CONFIG" ;; esac
}
lane_args() {
    local _ln _pj _mc; _lane_norm_r _ln "${1:-subscription-1}"
    _pj=$(lane_pin_json "$_ln"); [ -z "$_pj" ] || printf " --settings '%s'" "$_pj"   # ids only, no quote among their characters (lane_plain_word)
    _lane_mcp_config_r _mc "$_ln"; [ -z "$_mc" ] || printf ' --mcp-config %s' "$_mc"
    [ "$_ln" = sdk ] || agent_key_args "${2:-}"
    return 0
}
# ---- a pane's own stackshot agent key (lib/agent_key.py, docs/agent-keys.md; OFF while SALA_AGENT_KEY_MCP_URL is empty) ----
# The feature is on for a session when the address is set and the session matches SALA_AGENT_KEY_PANES (names or globs, or *). A pane it is on for launches with
# `--mcp-config <state>/agent-keys/<session>.mcp.json` BESIDE the lane's own file (the flag takes several files; never --strict-mcp-config: the user's own MCP
# entries stay). The file holds the address and the command that prints the header, never the key. The line is built fresh on every launch, so the flag never stacks.
: "${SALA_AGENT_KEY_MCP_URL=}" "${SALA_AGENT_KEY_PANES=}"
agent_key_on() {  # <session> → 0 when the feature is on for the session
    [ -n "${SALA_AGENT_KEY_MCP_URL//[[:space:]]/}" ] || return 1
    local s="${1:-}" p; local -a pl
    [[ $s =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || return 1
    read -ra pl <<< "${SALA_AGENT_KEY_PANES//,/ }"   # no pathname expansion of a *
    for p in ${pl[@]+"${pl[@]}"}; do
        # shellcheck disable=SC2254
        case "$s" in $p) return 0 ;; esac
    done
    return 1
}
agent_key_file() { printf '%s/agent-keys/%s.mcp.json' "$SALA_STATE_DIR" "$1"; }   # <session> → the pane's MCP config file (the same path as `sala agent-key path`)
agent_key_args() {  # <session> → " --mcp-config <file>" when the feature is on for it and its key and config file are there; nothing otherwise
    local f; agent_key_on "${1:-}" || return 0
    [ "${AGENT_KEY_HELD:-}" != "$1" ] || return 0   # a renamed session runs on that file (agent_key_prepare)
    f=$(agent_key_file "$1")
    [ -r "$f" ] && [ -r "${f%.mcp.json}.key" ] && lane_plain_path "$f" && printf ' --mcp-config %s' "$f"
    return 0
}
agent_key_drop() {  # <session> → on retire: revokes the session's key and deletes its files (`sala agent-key revoke`); never fails, never blocks the retire: a failure is one line in the lanes log
    local s="${1:-}" kf out rc=0; kf="$SALA_STATE_DIR/agent-keys/$s.key"
    [[ $s =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] && [ -e "$kf" ] || return 0
    out=$(timeout --kill-after=5 "${SALA_AGENT_KEY_ENSURE_TIMEOUT:-150}" "$SALA_BIN" agent-key revoke "$s" </dev/null 2>&1) || rc=$?
    [ "${out##*$'\n'}" != revoked ] || lane_log agent-key "$s" "revoked the key"
    [ "$rc" = 0 ] || lane_log agent-key "$s" "revoke failed (exit $rc), the key file stays (sala agent-key revoke $s): $(printf '%s' "$out" | tail -n 1 | tr -d '\t' | cut -c1-200)"
    return 0
}
agent_key_prepare() {  # <session> → makes the pane's key and config file when missing, and replaces a key of an earlier session of the name (`sala agent-key ensure` decides); never fails, never blocks a launch: one line in the lanes log, no key text
    local s="${1:-}" out rc=0; AGENT_KEY_HELD=""; agent_key_on "$s" || return 0
    [ "${SALA_AGENT_KEY_NOENSURE:-}" = 1 ] && return 0
    out=$(timeout --kill-after=5 "${SALA_AGENT_KEY_ENSURE_TIMEOUT:-150}" "$SALA_BIN" agent-key ensure "$s" </dev/null 2>&1) || rc=$?
    [ "${out##*$'\n'}" != ok ] || lane_log agent-key "$s" "issued a key"
    [ "$rc" != 3 ] || AGENT_KEY_HELD=$s
    [ "$rc" = 0 ] || lane_log agent-key "$s" "ensure failed (exit $rc), the pane launches without its key: $(printf '%s' "$out" | tail -n 1 | tr -d '\t' | cut -c1-200)"
    return 0
}
# permission_mode_args [<lane>] → " --permission-mode <mode>" when the settings.json the relaunched claude will read sets
# `permissions.defaultMode`, else nothing (Thu Oct 29th 2026). Why: `claude --resume <uuid>` restores the permissionMode its
# transcript recorded and ignores the settings' defaultMode, so a pane last in auto mode came back in auto mode after the settings changed to
# another default mode. A flag on the launch line wins over the transcript. Every line that relaunches an interactive claude appends it:
# resume_cmd (revive, recycle, unpark, the watchdog's retries; the sdk lane's pane program is no claude line) and spawn --fork.
# The file: the lane's config directory (subscription-2: SALA_LANE_TEAM_DIR, the CLAUDE_CONFIG_DIR its launch line sets), else $CLAUDE_CONFIG_DIR,
# else ~/.claude. Only that user-level file is read (not a project's .claude/settings*.json, not managed settings).
# The value must be a mode `claude --permission-mode` takes (CLI 2.1.312: acceptEdits auto bypassPermissions manual dontAsk plan, and
# `default`, which it accepts as well); anything else is skipped with a note on stderr, so no unchecked text reaches a typed line.
# A missing or unparseable file, or no defaultMode: nothing, as before.
SALA_PERMISSION_MODES="default acceptEdits plan auto bypassPermissions dontAsk manual"
permission_mode_args() {
    local _ln _d _f _m
    _lane_norm_r _ln "${1:-subscription-1}"
    _d=$(lane_config_dir "$_ln"); [ -n "$_d" ] || _d="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
    _f="$_d/settings.json"; [ -r "$_f" ] || return 0
    _m=$(python3 -I -c 'import json,sys
try:
    v=json.load(open(sys.argv[1])).get("permissions",{}).get("defaultMode","")
except Exception:
    v=""
print(v if isinstance(v,str) else "?")' "$_f" 2>/dev/null) || return 0
    [ -n "$_m" ] || return 0
    case " $SALA_PERMISSION_MODES " in
        *" $_m "*) printf ' --permission-mode %s' "$_m" ;;
        *) echo "sala: $_f sets permissions.defaultMode to an unknown mode; the relaunch passes no --permission-mode (known: $SALA_PERMISSION_MODES)" >&2 ;;
    esac
    return 0
}
# THE LANE FOR A JOB (scheduled jobs that call a model can run on a lane of their own, bedrock for one). A systemd unit has no launch
# line to type a prefix on, so `salamander lane env <lane>` and `salamander lane exec <lane> -- CMD…` hand a job the same environment
# lane_env_prefix builds: ONE source (the lane's own fields: profile, region, prefix, the pinned model ids), nothing pasted into the units.
# lane_job_env <lane> [exec] → NAME=value lines on stdout, one per variable the lane sets (nothing for subscription-1); returns 1, saying why on stdout, for an
# unknown lane, a lane with no environment to hand (api and sdk read a key file in a shell) or one lane_check refuses. Words only:
# lane_check refused any value a typed line could not carry, so none needs quoting; no secret is among them (the AWS keys are the profile's).
# exec: the caller hands the job the lane's token itself (lane exec), so a token lane needs no sign-in in its directory.
lane_job_env() {
    local _ln w skip=0 prefix why; _lane_norm_r _ln "${1:-}"
    lane_known "$_ln" || { echo "unknown lane '${1:-}' (one of: $SALA_LANES_KNOWN)"; return 1; }
    case "$_ln" in api|sdk) echo "the $_ln lane reads its key from a file in a shell and has no environment to hand a job"; return 1;; esac
    why=$(lane_check "$_ln") || { echo "$why"; return 1; }
    local tf d; _lane_token_file_r tf "$_ln"; d=$(lane_dir "$_ln"); d=${d:-$HOME/.claude}   # subscription-1 has no directory of its own
    if [ -n "$tf" ] && [ "${2:-}" != exec ] && ! [ -s "$d/.credentials.json" ]; then
        echo "the $_ln lane signs in from a token file, which a job is not handed," \
             "and $d holds no sign-in of its own"; return 1
    fi
    prefix=$(lane_env_prefix "$_ln" job)   # job: without the pane-only 1-hour cache switch
    for w in $prefix; do   # unquoted on purpose: words only, no glob characters (lane_plain_word)
        if [ "$skip" = 1 ]; then skip=0; continue; fi
        case "$w" in env) ;; -u) skip=1 ;; *=*) printf '%s\n' "$w" ;; esac
    done
    return 0
}
# lane_job_unset → the variables a job starts without when it runs on a lane, whichever lane (max included): whatever would change which
# provider or login signs the call (a key, a bearer token, a switch, a stray config directory), held by the unit manager, a script or the pane
# the job was started from. The first words are fixed; the rest is DERIVED from the lanes' own definitions (lane_env_names and lane_unset_names
# of every lane in SALA_LANES_KNOWN: profile, region, workspace id, the pinned ANTHROPIC_DEFAULT_*_MODEL ids, the cache switches), so a name a
# lane starts to set is unset for the others with no list to keep (tests/aws-platform-lane.sh fails when one escapes). One list for every
# target lane: the target's own pairs follow the -u words in job_env_args and set again what they unset.
lane_job_unset() {
    local _l _n _out=" "
    for _n in ANTHROPIC_API_KEY ANTHROPIC_CUSTOM_HEADERS ANTHROPIC_AUTH_TOKEN AWS_BEARER_TOKEN_BEDROCK CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_ANTHROPIC_AWS CLAUDE_CODE_USE_FOUNDRY CLAUDE_CONFIG_DIR \
              $(for _l in $SALA_LANES_KNOWN; do lane_env_names "$_l"; lane_unset_names "$_l"; done); do
        case "$_out" in *" $_n "*) ;; *) _out="$_out$_n " ;; esac
    done
    _out=${_out# }; echo "${_out% }"
}
# job_env_args <lane> [exec] → JOB_ENV (an array: `env`'s own arguments, -u for each lane_job_unset name, then the lane's NAME=value pairs) for
# `env "${JOB_ENV[@]}" CMD…`; returns 1 with JOB_ENV_WHY when the lane cannot be handed to a job. subscription-1 too: it sets nothing, so its array is
# the -u words alone (a job on subscription-1 starts clean of the variables another lane's pane passes down to what it starts).
# exec, on a lane that names a token file: CLAUDE_CODE_OAUTH_TOKEN is exported here from that file and left out of the -u
# words, so the value reaches the command in its environment and is in no argv. Only for a caller that execs right after.
job_env_args() {
    local _ln w l tok tf="" keep=""; JOB_ENV=(); JOB_ENV_WHY=""; _lane_norm_r _ln "${1:-}"
    w=$(lane_job_env "$_ln" "${2:-}") || { JOB_ENV_WHY=$w; return 1; }
    [ "${2:-}" != exec ] || _lane_token_file_r tf "$_ln"
    if [ -n "$tf" ]; then
        tok=$(cat -- "$tf" 2>/dev/null) && [ -n "$tok" ] ||
            { JOB_ENV_WHY="the token file $tf is unreadable or empty"; return 1; }
        export CLAUDE_CODE_OAUTH_TOKEN="$tok"; unset tok; keep=CLAUDE_CODE_OAUTH_TOKEN
    fi
    for l in $(lane_job_unset); do [ "$l" = "$keep" ] || JOB_ENV+=(-u "$l"); done
    while IFS= read -r l; do [ -n "$l" ] && JOB_ENV+=("$l"); done <<< "$w"
    return 0
}
lane_note() { local l; l=$(lane_for_session "${1:-}"); [ "$l" = subscription-1 ] || printf ' (lane %s)' "$(lane_shown "$l")"; }   # <session> → " (lane api)" for a summary row (a subscription lane by its display name, the others by code), nothing on subscription-1
# proc_lane <claude-pid> → the lane a live claude RUNS on, from its environment (Linux: /proc/<pid>/environ, the one place
# sala reads a process's env besides pgrep_mine and work_children); "?" where it cannot be read (macOS, another user). The
# key's presence is tested, never its value; CLAUDE_CONFIG_DIR is a path. A CLI the Agent SDK spawned carries
# CLAUDE_CODE_ENTRYPOINT=sdk-py (set by the SDK itself) beside the key: the sdk lane, asked first. SALA_LANE_MARK=subscription-1
# with subscription-3's directory is subscription-1 running there.
_proc_lane_r() {  # <var> <claude-pid> → the lane in <var>, no subshell (watch asks for every pane on every tick)
    local e="/proc/${2:-0}/environ" d t kv sdk=0 bed=0 aws=0 key=0 dir="" gotdir=0 td mark=0
    [ -r "$e" ] || { printf -v "$1" %s "?"; return 0; }
    # one read of the NUL-separated environment (it was four greps, a tr, a sed and a head per call); the checks and their order are the same
    _nul_read "$e"
    for kv in ${_NUL[@]+"${_NUL[@]}"}; do
        case "$kv" in
            CLAUDE_CODE_ENTRYPOINT=sdk-*) sdk=1 ;;
            CLAUDE_CODE_USE_BEDROCK=1) bed=1 ;;
            CLAUDE_CODE_USE_ANTHROPIC_AWS=1) aws=1 ;;
            ANTHROPIC_API_KEY=?*) key=1 ;;
            SALA_LANE_MARK=subscription-1) mark=1 ;;
            CLAUDE_CONFIG_DIR=*) [ "$gotdir" = 1 ] || { dir=${kv#CLAUDE_CONFIG_DIR=}; gotdir=1; } ;;
        esac
    done
    [ "$sdk" = 1 ] && { printf -v "$1" %s sdk; return 0; }
    [ "$bed" = 1 ] && { printf -v "$1" %s bedrock; return 0; }   # the flag alone (no key in this lane's environment)
    [ "$aws" = 1 ] && { printf -v "$1" %s aws-platform; return 0; }   # after bedrock (Bedrock wins the CLI's routing too); the flag alone
    [ "$key" = 1 ] && { printf -v "$1" %s api; return 0; }
    d=${dir%%$'\n'*}
    [ -n "$d" ] || { printf -v "$1" %s subscription-1; return 0; }
    # the mark says subscription-1 only in the one directory its launch line sets with it (lane_config_dir)
    [ "$mark" != 1 ] || [ ! "$d" -ef "$SALA_LANE_SUBSCRIPTION3_DIR" ] || { printf -v "$1" %s subscription-1; return 0; }
    for t in subscription-2 subscription-3; do
        td=$SALA_LANE_TEAM_DIR; [ "$t" = subscription-2 ] || td=$SALA_LANE_SUBSCRIPTION3_DIR   # lane_dir, without the subshell
        [ "$d" = "$td" ] && { printf -v "$1" %s "$t"; return 0; }
        [ "$(readlink -f "$d" 2>/dev/null)" = "$(readlink -f "$td" 2>/dev/null)" ] && [ -n "$(readlink -f "$d" 2>/dev/null)" ] && { printf -v "$1" %s "$t"; return 0; }
    done
    printf -v "$1" %s other   # a config directory sala does not know: launched by hand
    return 0
}
proc_lane() { local _pl; _proc_lane_r _pl "${1:-0}"; printf '%s\n' "$_pl"; }
_lane_running_r() { _proc_lane_r "$1" "${2:-0}"; [ "${!1}" = "?" ] && _lane_for_session_r "$1" "${3:-}"; return 0; }   # <var> <claude-pid> <session>: lane_running without the subshells
lane_running() { local l; _lane_running_r l "${1:-0}" "${2:-}"; echo "$l"; }   # <claude-pid> <session> → what it runs on, the recorded lane where the env is unreadable
# the writes: one editor at a time (flock on fd 3; 4 the CLI update, 5 sets, 6 the map, 7 resume, 8 inbox, 9 recycle),
# a temp file next to the table, one line per change in lanes.log (time, op, session, old → new, who)
lane_log() { mkdir -p "$SALA_STATE_DIR" 2>/dev/null; { printf '%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$1" "$2" "$3" "${SALA_LEDGER_CALLER:-$(lock_who 2>/dev/null)}" >> "$SALA_LANE_LOG"; } 2>/dev/null || true; }   # the braces: a failed >> prints its error before a 2>/dev/null written after it applies
_lane_locked() { tsv_locked "$SALA_LANES" "lanes: the table's" "$@"; }
_lane_row_fix='{ if ($2 == "awsplatform") $2 = "aws-platform" }'   # a row written under the lane's old name is rewritten with it
_lane_put() {  # <session> <lane>
    local f="$SALA_LANES" old raw new; _lane_row_raw_r raw "$1"; _lane_norm_r old "$raw"; _lane_norm_r new "$2"
    [ "$raw" = "$new" ] && return 0   # the file already says exactly this (an old name in the row is not "already": it is rewritten below)
    tsv_table "$f" put "$1" "$1"$'\t'"$new" sort "$_lane_row_fix" || { echo "lanes: could not write $f" >&2; return 1; }
    [ "$old" = "$new" ] || lane_log set "$1" "${old:-(default)} → $new"
}
_lane_del() {  # <session>
    local old; old=$(lane_row "$1"); [ -n "$old" ] || return 0
    tsv_table "$SALA_LANES" del "$1" "$_lane_row_fix" || return 1
    lane_log drop "$1" "$old → (default)"
}
_lane_mv() { local l; l=$(lane_row "$1"); [ -n "$l" ] || return 0; _lane_del "$1" && _lane_put "$2" "$l"; }   # <old> <new>
lane_write() { local l; lane_known "${2:-}" || return 1; _lane_norm_r l "$2"; _lane_locked _lane_put "$1" "$l" || return $?; sessions_set "$1" "lane=$l"; }   # <session> <lane> (the registry row copies it once the table's lock is released)
lane_drop() { lane_home_clear "$1"; [ -r "$SALA_LANES" ] || return 0; _lane_locked _lane_del "$1"; }         # <session> — retire (its lane fallback home record goes too)
lane_rename() { lane_home_rename "$1" "$2"; lane_pin_rename "$1" "$2"; [ -r "$SALA_LANES" ] || return 0; _lane_locked _lane_mv "$1" "$2"; }   # <old> <new> — rename (the home record with it)
lane_set_default() {  # <lane>
    lane_known "${1:-}" || return 1; local new old raw t="$SALA_LANE_DEFAULT_FILE.t.$$"; _lane_norm_r new "$1"; old=$(lane_default)
    raw=""; { IFS= read -r raw < "$SALA_LANE_DEFAULT_FILE"; } 2>/dev/null; raw=${raw//[$' \t\r']/}; [ "$old" = "$new" ] && [ "$raw" = "$new" ] && return 0   # an old name in the file is rewritten, not "already"
    mkdir -p "$SALA_STATE_DIR" 2>/dev/null; printf '%s\n' "$new" > "$t" && mv -f "$t" "$SALA_LANE_DEFAULT_FILE" || { rm -f "$t"; return 1; }
    [ "$old" = "$new" ] || lane_log default - "$old → $new"
}
# THE PINNED SESSIONS. A pinned session is held out of every BULK lane move: it stays on its lane unless a move NAMES it
# (`salamander lane <lane> <session>`). The list is a plain TSV, one "<session>\t<lane>" row per pinned session, in the state dir
# beside lanes.tsv (SALA_LANE_PINS overrides the path); a line starting with # is a comment. It ships absent, so nothing is pinned
# until the operator pins one (`salamander lane pin <session> <lane>`, `lane unpin <session>`, `lane pins`, or by editing the file).
# The lane in a row is the lane the session is held on: a session with no row of its own in lanes.tsv launches there, not on the
# default, so a change of the default never re-homes it. A row in lanes.tsv (an explicit move) still wins over the pin.
#
# FOR A MOVER THAT PICKS SESSIONS ITSELF (the switch's --all, `lane default`, `lane fallback`, the back agents' rule; and any automatic
# mover added later, such as a fallback onto another lane when a lane runs out): call these, never re-implement the test.
#   lane_is_pinned <session>          rc 0 when the session is pinned
#   lane_pin_of <session>             the lane it is pinned to (stdout; nothing when it is not pinned)
#   pinned_skip_note <session>        "skipped (pinned to <lane>): <session>" on stdout, rc 0; rc 1 and nothing for an unpinned session
#   lane_pins_split <session>…        sets PIN_MOVE (the unpinned ones, in order) and PIN_SKIP (the pinned ones); the mover moves PIN_MOVE
#                                     and prints pinned_skip_note for each of PIN_SKIP, in its dry run too
# A move that names the session (`lane <lane> <session>`) does not call these to skip it; it says pinned_moving_note once and moves.
: "${SALA_LANE_PINS:=$SALA_STATE_DIR/lane-pins.tsv}"
_lane_pin_row_r() { printf -v "$1" %s ""; case "${2:-}" in ""|"#"*) return 0;; esac; [ -r "$SALA_LANE_PINS" ] && _tsv_row_r "$1" "$SALA_LANE_PINS" "$2"; return 0; }   # <var> <session> → its row, or nothing
_lane_pin_raw_r() { local _row; printf -v "$1" %s ""; _lane_pin_row_r _row "${2:-}"; [ -n "$_row" ] || return 0; if [[ $_row == *$'\t'* ]]; then _row=${_row#*$'\t'}; else _row=""; fi; _row=${_row%%$'\t'*}; _row=${_row//[$' \r']/}; _lane_norm_r _row "$_row"; printf -v "$1" %s "${_row:-?}"; }   # <var> <session> → the pinned lane ("?" for a row naming none), nothing when not pinned
_lane_pin_lane_r() { local _p; printf -v "$1" %s ""; _lane_pin_raw_r _p "${2:-}"; if lane_known "$_p"; then printf -v "$1" %s "$_p"; fi; return 0; }   # <var> <session> → the pinned lane when it is a lane sala knows (the one a launch may use), else nothing
lane_pin_of() { local _p; _lane_pin_raw_r _p "${1:-}"; [ -z "$_p" ] || printf '%s\n' "$_p"; return 0; }
lane_is_pinned() { local _p; _lane_pin_raw_r _p "${1:-}"; [ -n "$_p" ]; }
pinned_skip_note() { local p; p=$(lane_pin_of "${1:-}"); [ -n "$p" ] || return 1; printf 'skipped (pinned to %s): %s\n' "$p" "$1"; }
pinned_moving_note() { local p; p=$(lane_pin_of "${1:-}"); [ -n "$p" ] || return 1; printf 'pinned to %s, moving as asked: %s\n' "$p" "$1"; }
PIN_MOVE=(); PIN_SKIP=()
lane_pins_split() { PIN_MOVE=(); PIN_SKIP=(); local s; for s in "$@"; do if lane_is_pinned "$s"; then PIN_SKIP+=("$s"); else PIN_MOVE+=("$s"); fi; done; return 0; }
_lane_pin_locked() { tsv_locked "$SALA_LANE_PINS" "lanes: the pin list's" "$@"; }
_lane_pin_put() {  # <session> <lane>: replace the session's row (comments and other rows kept)
    tsv_table "$SALA_LANE_PINS" put "$1" "$1"$'\t'"$2" || { echo "lanes: could not write $SALA_LANE_PINS" >&2; return 1; }
    lane_log pin "$1" "pinned to $2"
}
_lane_pin_del() {  # <session>
    lane_is_pinned "$1" || return 0
    tsv_table "$SALA_LANE_PINS" del "$1" || return 1
    lane_log unpin "$1" "pin removed"
}
_lane_pin_mv() { local l; l=$(lane_pin_of "$1"); [ -n "$l" ] || return 0; _lane_pin_del "$1" && _lane_pin_put "$2" "$l"; }   # <old> <new>
lane_pin_set() { lane_known "${2:-}" || return 1; local l; _lane_norm_r l "$2"; _lane_pin_locked _lane_pin_put "$1" "$l"; }   # <session> <lane>
lane_pin_clear() { [ -r "$SALA_LANE_PINS" ] || return 0; _lane_pin_locked _lane_pin_del "$1"; }   # <session>
lane_pin_rename() { [ -r "$SALA_LANE_PINS" ] || return 0; _lane_pin_locked _lane_pin_mv "$1" "$2"; }   # <old> <new> — a renamed session stays pinned
# THE AUTOMATIC LANE FALLBACK. A dead lane needs a mechanism that moves its sessions to a live fallback lane
# on its own; they stay there until the operator or a session moves them back. The dormant record (lane-state.tsv, "THE DORMANT RECORD" above) says a lane is dead; this block
# says where its sessions, its default and its jobs go, and keeps where they came from.
#   SALA_LANE_FALLBACK        "<lane>=<fallback> …", one hop only: subscription-1, subscription-2, aws-platform, api and sdk fall back to bedrock, bedrock to subscription-1 (a config that still says max or team works: both are read as the lanes' words).
#                             A lane with no entry, or `none`, has no fallback. The fallback is used ONLY if it is itself active and ready
#                             (lane_fallback_pick: not dormant, lane_check passes, lane_out sees nothing wrong); else nothing moves and the
#                             reason is one alert line.
#   SALA_LANE_FALLBACK_AUTO   on (default) · off: the AUTOMATIC part — the watch's own detection and `lane dormant` queue the move, and
#                             a job whose lane is dormant runs on the fallback. `salamander lane fallback <lane>` (a person's form) works either way.
#   SALA_FABLE_LANES          the lanes a Fable model may run on: subscription-1 (Ultra) only, by default (on bedrock Fable needs a Marketplace
#                             subscription the lane's role cannot make, so every turn fails; no other lane is offered it). A session on
#                             Fable that moves onto any other lane is recorded on SALA_FALLBACK_FABLE_MODEL (opus: Opus 5.5 there), and a
#                             Fable model is refused for a session whose lane is not in the list (lane_runs_model, below).
# The record of where a session came from is lane-home.tsv (STATE, beside lanes.tsv): "<session>\t<home lane>\t<when, ISO>\t<model it
# had, or ->". `salamander lane` shows it as the HOME column while the session sits elsewhere. NOTHING moves a session back when its
# lane is active again ("stay"): `salamander lane <home> <session>` does, and the switch clears the row. Moving back restores no model.
: "${SALA_LANE_FALLBACK:=subscription-1=bedrock subscription-2=bedrock subscription-3=subscription-1 aws-platform=bedrock api=bedrock sdk=bedrock bedrock=subscription-1}"
: "${SALA_LANE_FALLBACK_AUTO:=on}"
: "${SALA_FABLE_LANES:=subscription-1}"
: "${SALA_FALLBACK_FABLE_MODEL:=opus}"
SALA_LANE_HOME="$SALA_STATE_DIR/lane-home.tsv"
_fw_default="${SALA_OWNER_NAME}'s standing pick \"Move automatically, stay\": \"Move them to the fallback on their own; they stay there until ${SALA_OWNER_NAME} or a session moves them back.\""
: "${SALA_FALLBACK_WORDS:=$_fw_default}"; unset _fw_default   # a default the config may override
lane_fallback_of() {  # <lane> → the lane the map names as its fallback (one hop); fails with nothing when there is none
    local l kv k v; l=$(lane_state_id "${1:-}") || return 1
    for kv in $SALA_LANE_FALLBACK; do
        k=${kv%%=*}; v=${kv#*=}; [ "$k" != "$kv" ] || continue
        k=$(lane_state_id "$k") || continue; [ "$k" = "$l" ] || continue
        case "$v" in ''|none) return 1;; esac
        v=$(lane_state_id "$v") || return 1; [ "$v" != "$l" ] || return 1
        printf '%s\n' "$v"; return 0
    done
    return 1
}
lane_fallback_pick() {  # <lane> → the fallback lane on stdout, 0; or why there is none (plain words), 1. The fallback must be active and ready
    local l f out; l=$(lane_state_id "${1:-}") || { echo "'${1:-}' is not a lane"; return 1; }
    f=$(lane_fallback_of "$l") || { echo "the $(lane_label "$l") lane has no fallback set (SALA_LANE_FALLBACK)"; return 1; }
    if lane_dormant "$f"; then echo "the $(lane_label "$l") lane's fallback, $(lane_label "$f"), is dormant too ($(lane_dormant_since_words "$f"))"; return 1; fi
    if out=$(lane_out "$f"); then echo "the $(lane_label "$l") lane's fallback, $(lane_label "$f"), is not ready: $(paste -sd';' - <<< "$out" | sed 's/;/; /g')"; return 1; fi
    printf '%s\n' "$f"
}
_lane_home_locked() { tsv_locked "$SALA_LANE_HOME" "lanes: the home record's" "$@"; }
lane_home() { local _h=""; [ -n "${1:-}" ] && [ -r "$SALA_LANE_HOME" ] && _tsv_col_r _h "$SALA_LANE_HOME" "$1" 2; _lane_norm_r _h "$_h"; printf '%s\n' "$_h"; }   # <session> → the lane a fallback moved it off, or nothing
lane_home_model() { local _m=""; [ -n "${1:-}" ] && [ -r "$SALA_LANE_HOME" ] && _tsv_col_r _m "$SALA_LANE_HOME" "$1" 4; [ "$_m" = - ] && _m=""; printf '%s\n' "$_m"; }   # <session> → the model it had before the fallback changed it
_lane_home_put() {  # <session> <home> <model or -> — the FIRST home stays (a second move does not make the fallback its home)
    local f="$SALA_LANE_HOME"
    [ -z "$(lane_home "$1")" ] || return 0
    tsv_table "$f" put "$1" "$1"$'\t'"$2"$'\t'"$(lane_iso "$(date +%s)")"$'\t'"${3:--}" sort || { echo "lanes: could not write $f" >&2; return 1; }
    lane_log home "$1" "home $2 (moved by the lane fallback)"
}
_lane_home_del() {  # <session>
    local old; old=$(lane_home "$1"); [ -n "$old" ] || return 0
    tsv_table "$SALA_LANE_HOME" del "$1" || return 1
    lane_log home "$1" "home $old cleared"
}
_lane_home_mv() { local h m; h=$(lane_home "$1"); [ -n "$h" ] || return 0; m=$(lane_home_model "$1"); _lane_home_del "$1" && _lane_home_put "$2" "$h" "${m:--}"; }   # <old> <new>
lane_home_set() { lane_known "${2:-}" || return 1; local h; _lane_norm_r h "$2"; _lane_home_locked _lane_home_put "$1" "$h" "${3:--}"; }   # <session> <home lane> [model it had]
lane_home_clear() { [ -r "$SALA_LANE_HOME" ] || return 0; _lane_home_locked _lane_home_del "$1"; }   # <session> — moved home, retired
lane_home_rename() { [ -r "$SALA_LANE_HOME" ] || return 0; _lane_home_locked _lane_home_mv "$1" "$2"; }   # <old> <new>
session_on_fable() {  # <session> → 0 when its model is a Fable: the recorded one (models.tsv), else the conversation's (its transcript)
    local rec m u; rec=$(model_row "${1:-}")
    if [ -n "$rec" ]; then m=${rec%%$'\t'*}; case "$m" in fable|claude-fable-*) return 0;; esac; return 1; fi
    u=$(sidecar_uuid_for_session "$1" 2>/dev/null) || return 1; [ -n "$u" ] || return 1
    [ "$(model_family_for_uuid "$u")" = fable ]
}
# THE ONE CHECK: may this model run on this lane? A Fable model (the alias or a claude-fable-… id, any case) runs only on a lane in
# SALA_FABLE_LANES (subscription-1, Ultra); every other model runs everywhere. Every place that could put a Fable model on a lane asks here:
# `sala model` (refused at plan time), `sala spawn --model`, a lane move (lane_fallback_model_change below), the lane fallback, the back agents'
# rule, and the resume line of every relaunch (resume_cmd: a Fable that would launch on another lane launches on SALA_FALLBACK_FABLE_MODEL).
model_is_fable() { local m=${1,,}; case "$m" in fable|claude-fable-*) return 0;; esac; return 1; }   # <model> → 0 for a Fable alias or id
lane_runs_fable() { local l; _lane_norm_r l "${1:-}"; [ -n "$l" ] || return 1; case " $SALA_FABLE_LANES " in *" $l "*) return 0;; esac; return 1; }   # <lane> → 0 when Fable may run on it
lane_runs_model() { model_is_fable "${2:-}" || return 0; lane_runs_fable "${1:-}"; }   # <lane> <model> → 0 when the model may run on the lane
lane_fable_refusal() {  # <lane> [<session>] → the plain reason a Fable model is refused on the lane (a session's own lane named when one is given)
    local ul; ul=$(lane_shown "${SALA_FABLE_LANES%% *}")
    printf 'Fable runs only on the %s lane (%s), never on another lane: %s' "$ul" "${SALA_FABLE_LANES%% *}" "${2:+$2 is on the $(lane_shown "${1:-}") lane}${2:-the $(lane_shown "${1:-}") lane cannot run it}"
}
lane_fallback_model_change() {  # <session> <target lane> → "fable<TAB>opus" when the session must change model to run on the lane, else nothing
    if ! lane_runs_fable "${2:-}"; then session_on_fable "$1" && printf 'fable\t%s\n' "$SALA_FALLBACK_FABLE_MODEL"; fi
    return 0
}
# lane_fallback_auto <lane> <signal|hand> → queues the move of everything on a lane that just went dormant. 0 queued (the op's id on
# stdout), 1 no usable fallback or not queued (why on stdout: the caller's one alert line), 2 nothing on the lane to move, 3 switched off.
# The queue is the normal path for a fleet operation (`sala op lane fallback`, lib/op.sh): the move runs in a transient sala-op unit
# (no Claude ancestry: both guards admit it), under the recycle lock, one operation at a time, and ends with ONE post to sala's alert destination (config BRIEFING_BOT_*).
lane_fallback_auto() {
    local l fb out id; [ "${SALA_LANE_FALLBACK_AUTO:-on}" = off ] && return 3
    l=$(lane_state_id "${1:-}") || return 1
    fb=$(lane_fallback_pick "$l") || { printf '%s\n' "$fb"; return 1; }
    if [ -z "$(lane_sessions_on "$l")" ] && [ "$(lane_default)" != "$l" ]; then return 2; fi
    out=$("$SALA_BIN" op lane fallback "$l" --from sala-watch --words "$SALA_FALLBACK_WORDS" 2>&1) || { printf 'the move onto %s was not queued: %s\n' "$(lane_label "$fb")" "$(printf '%s' "$out" | tail -3 | paste -sd' ' -)"; return 1; }
    id=$(printf '%s\n' "$out" | sed -n 's/^queued op \([0-9-]*\):.*/\1/p' | head -1); printf '%s\n' "${id:-queued}"
    lane_log fallback "$l" "dormant → queued the move onto $fb (op ${id:-?}, ${2:-hand})"
}
# THE BACK AGENTS' LANE RULE (lib/watch.sh `back_lane_tick`, lib/spawn.sh, `sala watch --back-lanes`).
# A standing rule for the BACKGROUND agents (registry rows with role back, or with no role that stackshot's project record lists on a
# project's background: map, or else that the roles file (stackshot's roles.json, the same answer as the Overview's Role column) calls back
# (lib/sessions.py `back-names`; the watch writes the record's role onto the row each tick, `sessions tag --auto`, never the roles file's; a row whose
# project differs from the entry's project gets no role from the file; an entry with no project, or a row with none, is never refused); never a
# side session) that keeps them off a login lane
# near its weekly limit, in three steps over an ordered list of lanes (SALA_BACK_LANE_ORDER, first = home):
#   1. the home lane's "This week" limit reaches SALA_BACK_LANE_THRESHOLD percent       → the back agents move to the second lane;
#   2. a pane running on the second lane is stopped on its cap (the limit watch's state) → they move to the third;
#   3. the home lane's weekly limit resets (a fresh reading in a new window, under the threshold; or, AN EARLY RESET that keeps the window: one
#      SALA_BACK_LANE_DROP points or more under the window's highest reading, back_lane_usage) → all of them move home.
# Jobs (`lane exec`, `sala job`), SALA_LANE_FALLBACK and the dormant record are not part of it; the FRONT agents are part of it only through the
# second, higher threshold below (THE FRONT STEP) and the step home. OFF by default.
# A PINNED session (THE PINNED SESSIONS above) is never moved by it: back_lane_movers puts it in BL_PINNED and every outcome line that moves
# (or would move) agents ends with back_lane_pinned_note, "; skipped (pinned to <lane>): <session>", in the dry run too.
#   SALA_BACK_LANE_RULE       off (default) · on
#   SALA_BACK_LANE_ORDER      "<home> <second> <third>" lane ids (an old word works); two lanes make a rule with no step 2
#   SALA_BACK_LANE_THRESHOLD  percent of the home lane's "This week" limit (kind weekly_all), default 90; the model-scoped weekly
#                             limits ("Fable this week") are never read
#   SALA_BACK_LANE_FRONT_THRESHOLD   percent, default 95: at this reading the FRONT agents move too (THE FRONT STEP below); `off` or 0 switches that step off;
#                             a value under SALA_BACK_LANE_THRESHOLD leaves the step idle, with a line saying so
#   SALA_BACK_LANE_MAX_AGE    seconds: the home lane's reading (sala-web's quota-<lane>.json in SALA_WEB_STATE_DIR, written by web/src/sala_web/quota.py)
#                             older than this, failed (errorKind), without a "This week" percent, or whose window is over moves nobody (default 1800)
#   SALA_BACK_LANE_WORDS      the words the queued operations carry (the owner's standing rule, quoted); the public default describes the rule
#   SALA_BACK_LANE_STATE      the rule's state file (key=value): the lane the back agents stand on by the rule, the window it left home in and,
#                             per step, the window it fired in: a step fires once per weekly window. Default $SALA_STATE_DIR/back-lane.state
#   SALA_BACK_LANE_REFRESH_URL / _EVERY / _WAIT   a reading missing or older than half SALA_BACK_LANE_MAX_AGE is asked for first: a plain GET of sala-web's
#                             /api/quota (a unix socket path, default sala-web's own socket; or an http(s) base URL; or `off`), at most every _EVERY (120) s,
#                             then up to _WAIT (10) s for the file to refresh. sala-web holds the token; a failed call leaves the reading stale and nobody moves
# THE MOVE is `sala op lane <lane> <session>… --from sala-watch --words "$SALA_BACK_LANE_WORDS"`: the queue, the ordinary switch, a busy
# pane deferred and retried, ONE post to sala's alert destination (config BRIEFING_BOT_*) by the operation. Who moves: the live back agents (a tmux session; not SALA_NO_RELAUNCH)
# whose lane is in the order and on the wrong side of the target (a step forward moves those before it; the way home those off home);
# a back agent on another lane (api, subscription-2) is left where it is, as is a Fable session when the target is outside SALA_FABLE_LANES
# (it would fail there; one notice says so). The target must be active and ready; else nothing moves and one notice says why, once per window.
# NEVER ONTO A DORMANT LANE: a step whose target lane is dormant (a monthly usage cap, a seat gone, API credit used up) moves the agents to that
# lane's FALLBACK instead (lane_fallback_pick, the one table, SALA_LANE_FALLBACK), provided the fallback is active, ready, in the order and
# further from home than where the agents stand (back_lane_substitute); the rule's lane then becomes the fallback, and the outcome line and the
# dry run name the lane actually used and why. With no such fallback nothing moves and one notice says why. The catch-up does the same.
# A back agent SPAWNED lands on the rule's lane, the home lane while they stand at home (spawn.sh, back_lane_spawn_lane). A failed, missing, stale or
# expired reading, or a dormant home lane, moves nobody. THE CATCH-UP (`back_lane_catchup`): a step fires once per window (an early reset arms them all again), so while the rule
# has the agents off home a pass that finds one still on the wrong side (it had no role, or no pane, when the step fired) moves it to the rule's
# lane, once per step (state key `queued`: <lane>|<window>|<names>). It moves nobody while the home lane's CURRENT "This week" figure is under the
# threshold (or unreadable), and skips a name whose lane was set after the step (moved_at) by anything but sala-watch's own operation (lanes.log).
# THE FRONT STEP (back_lane_front_tick; SALA_BACK_LANE_FRONT_THRESHOLD, default 95): the live front agents (a registry row with role front, or no role and
# the project record's top-level agent, or else no role and a front entry of the roles file (stackshot's roles.json, the same answer as the Overview's
# Role column: it names the project agents (a keeper included) that have no role on their row and are on no agents map; the keeper is a mark on one
# front or back agent (`"keeper": true` on its entry) and counts with that agent's role; an entry whose role is the old `keeper`, or a retired one,
# is not counted, an entry that names another project than the row's gives that row nothing, and the record comes first); no side session, not SALA_NO_RELAUNCH) are not part of step 1. When the home lane's reading
# (the same fresh one) reaches the front threshold and the rule has the back agents off home, they move too, onto the rule's lane: those whose lane is in
# the order and before it, once per weekly window (state keys front_window, fqueued, fblocked). Step 1 runs first in the same pass, so a pass that finds the
# reading at the front threshold with the agents still home moves the back agents and then the front agents onto the lane step 1 chose. A pinned
# front agent is held out and named; a lane outside the order (api, subscription-2) is left alone; a dormant target is replaced by its fallback and a
# target that cannot take them holds one notice, as for the back agents. A front agent on Fable bound for a lane outside SALA_FABLE_LANES is not left
# behind (the back agents are): the step does the model swap `sala lane fallback` does, in its order (lane_fallback_model_change read first, the home
# and the model it had recorded by lane_home_set, then model_write), right before queuing the move (back_lane_front_swap); a swap that cannot be
# written leaves that session out of the move, with a notice. Moving home restores no model, as for the fallback. A front agent found on the wrong side later
# (spawned, tagged, not live then) is queued once per window by the catch-up (back_lane_front_catchup, state key fqueued) and one spawned while the step
# is engaged launches on the rule's lane (back_lane_front_spawn_lane). The step home (3) takes the front agents off home along with the back agents
# when the front step is on or has fired; it too is reached only when the rule has the back agents off home.
# THE FRONT HOME CATCH-UP (back_lane_front_home_catchup): step 3 is the only way the rule takes a front agent home, so one it missed (not live or not a
# front agent when step 3 fired) would stay off home for the whole next window. While the rule is at home and the front step is on, a pass that finds the
# home lane usable (not dormant, ready), a fresh reading under SALA_BACK_LANE_THRESHOLD, and step 3 fired in THIS window (the state's f0 and the reading's
# window are the same window) queues the live front agents standing off home onto the home lane, once per window (state key hqueued:
# <home>|<window>|<names>, which step 3 itself fills with the front agents it took in the same pass; any later step clears it). Pinned, off-order
# and SALA_NO_RELAUNCH sessions are left as for the front step; a pinned one is named.
: "${SALA_BACK_LANE_RULE:=off}"
: "${SALA_BACK_LANE_ORDER:=subscription-1 aws-platform bedrock}"
: "${SALA_BACK_LANE_THRESHOLD:=90}"
: "${SALA_BACK_LANE_FRONT_THRESHOLD:=95}"
: "${SALA_BACK_LANE_MAX_AGE:=1800}"
: "${SALA_BACK_LANE_DROP:=20}"           # points under the window's highest reading that count as a reset; off or 0: only a new window does
: "${SALA_BACK_LANE_STATE:=$SALA_STATE_DIR/back-lane.state}"
: "${SALA_BACK_LANE_REFRESH_URL:=}"      # where the watch asks for a fresh reading: empty = sala-web's socket (SALA_WEB_SOCKET, else $XDG_RUNTIME_DIR/sala-web/sala-web.sock); a socket path, an http(s) base URL, or off
: "${SALA_BACK_LANE_REFRESH_EVERY:=120}" # seconds between two asks
: "${SALA_BACK_LANE_REFRESH_WAIT:=10}"   # seconds to wait for the refreshed file after the GET (sala-web refreshes in the background)
_bl_words="${SALA_OWNER_NAME}'s standing rule for the background agents: off the home lane near its weekly limit (the front agents too, at a second, higher threshold), back when it resets"
: "${SALA_BACK_LANE_WORDS:=$_bl_words}"; unset _bl_words   # a default the config overrides with the owner's own words, quoted
back_lane_on() { case "${SALA_BACK_LANE_RULE:-off}" in on|1|yes|true) return 0;; esac; return 1; }
BL_ORDER=()
back_lane_order() {  # → BL_ORDER (lane ids, the config's words normalised, an unknown word or a repeat dropped); rc 1 with fewer than two lanes
    local w l x; BL_ORDER=()
    for w in $SALA_BACK_LANE_ORDER; do
        l=$(lane_state_id "$w") || continue
        for x in ${BL_ORDER[@]+"${BL_ORDER[@]}"}; do [ "$x" = "$l" ] && continue 2; done
        BL_ORDER+=("$l")
    done
    [ "${#BL_ORDER[@]}" -ge 2 ]
}
back_lane_idx() {  # <lane> → its place in BL_ORDER (0 = home), nothing for a lane outside the order
    local l i; l=$(lane_state_id "${1:-}") || return 1
    for i in "${!BL_ORDER[@]}"; do [ "${BL_ORDER[$i]}" = "$l" ] && { echo "$i"; return 0; }; done
    return 1
}
back_lane_get() { _kv_first "$SALA_BACK_LANE_STATE" "$1"; }
back_lane_put() { mkdir -p "$(dirname -- "$SALA_BACK_LANE_STATE")" 2>/dev/null; [ -e "$SALA_BACK_LANE_STATE" ] || : >> "$SALA_BACK_LANE_STATE"; _kv_set "$SALA_BACK_LANE_STATE" "$1" "$2" bl; }
back_lane_when() { local _o; _when_r _o "$1"; printf '%s' "$_o"; }
back_lane_current() {  # → the lane the rule has the back agents on: the state's, if it is in the order, else home
    back_lane_order || return 1
    local c; c=$(back_lane_get lane)
    if [ -n "$c" ] && c=$(lane_state_id "$c") && back_lane_idx "$c" >/dev/null; then echo "$c"; return 0; fi
    echo "${BL_ORDER[0]}"
}
# back_lane_reading <lane> → "ok<TAB>percent<TAB>window<TAB>reset epoch" (percent rounded down; window = the reset rounded to the minute, a key that
# survives the fractions of a second the endpoint adds), else "bad<TAB>why"; rc 0 / 1. Reads the lane's saved quota answer, nothing else (no call is made).
back_lane_reading() {
    local f="$SALA_WEB_STATE_DIR/quota-$1.json" out
    out=$(python3 -I -S -c '
import json, os, sys, time
from datetime import datetime, timezone
f, maxage = sys.argv[1], float(sys.argv[2])
def bad(w): print("bad\t" + w); sys.exit(1)
try: d = json.load(open(f))
except FileNotFoundError: bad("no saved quota answer (" + os.path.basename(f) + ")")
except Exception: bad("the saved quota answer cannot be read")
if not isinstance(d, dict): bad("the saved quota answer is not an object")
if d.get("errorKind"): bad("the last usage check failed (" + str(d.get("errorKind")) + ")")
if d.get("dormant"): bad("the lane is dormant")
now = time.time()
try: t = float(d["fetchedAt"]) / 1000.0 if d.get("fetchedAt") else os.path.getmtime(f)
except Exception: bad("the saved answer has no usable time")
if now - t > maxage: bad("the reading is %d minutes old (more than %d)" % ((now - t) // 60, maxage // 60))
if t - now > 300: bad("the reading is dated in the future")
lim = next((x for x in (d.get("limits") or []) if isinstance(x, dict) and x.get("label") == "This week"), None)
if lim is None: bad("no \"This week\" limit in the answer")
pct = lim.get("percent")
if isinstance(pct, bool) or not isinstance(pct, (int, float)): bad("the \"This week\" limit has no percent")
try:
    r = datetime.fromisoformat(str(lim.get("resetsAt")).replace("Z", "+00:00"))
    if r.tzinfo is None: r = r.replace(tzinfo=timezone.utc)
    r = r.timestamp()
except Exception: bad("the \"This week\" limit has no reset time")
if r <= now: bad("the reading\x27s window is over (it reset at the time it names)")
print("ok\t%d\t%d\t%d" % (int(pct), int(round(r / 60.0)) * 60, int(r)))' "$f" "$SALA_BACK_LANE_MAX_AGE" 2>/dev/null) || { [ -n "$out" ] || out=$'bad\tthe reading could not be read'; printf '%s\n' "$out"; return 1; }
    printf '%s\n' "$out"
}
# back_lane_age <lane> → the saved quota answer's age in seconds (its fetchedAt, else the file's time), "none" when there is no readable answer
back_lane_age() {
    python3 -I -S -c '
import json, os, sys, time
f = sys.argv[1]
try:
    d = json.load(open(f))
    t = float(d["fetchedAt"]) / 1000.0 if isinstance(d, dict) and d.get("fetchedAt") else os.path.getmtime(f)
    print(max(0, int(time.time() - t)))
except Exception: print("none")' "$SALA_WEB_STATE_DIR/quota-$1.json" 2>/dev/null || echo none
}
# THE READING'S REFRESH. sala-web refreshes quota-<lane>.json only when something asks its /api/quota (a page, or this): it serves the saved answer at once and
# starts the refresh in the background once the answer is 5 minutes old. With nobody on the page the file would age past SALA_BACK_LANE_MAX_AGE and the rule
# could never act on its own, so a pass that finds the home lane's answer missing or older than half the max age asks the local sala-web with a plain GET and
# reads the file again. The token stays in the web app: this makes no call to Anthropic and handles no credential. A failed, slow or refused call changes
# nothing (the answer stays stale and nobody moves). Asked at most every SALA_BACK_LANE_REFRESH_EVERY seconds.
# back_lane_refresh_args → BL_CURL, curl's arguments for the GET, rc 1 when the refresh is off or cannot be made (no curl, no socket); BL_SOCK=1 when it goes over sala-web's
# socket, where the call carries the sign-in identity (`sala web-identity --headers`: no header while SALA_REQUIRE_SIGNIN is off) so the guard, once on, does not answer it 401
BL_CURL=(); BL_SOCK=0
back_lane_refresh_args() {
    local v=${SALA_BACK_LANE_REFRESH_URL:-}; BL_CURL=(); BL_SOCK=0
    case "$v" in off|none|0) return 1;; esac
    command -v curl >/dev/null 2>&1 || return 1
    [ -n "$v" ] || v="${SALA_WEB_SOCKET:-${XDG_RUNTIME_DIR:-/run/user/$EUID}/sala-web/sala-web.sock}"
    case "$v" in "~/"*) v="$HOME/${v#"~/"}";; esac
    case "$v" in
        /*) [ -S "$v" ] || return 1; BL_CURL=(--unix-socket "$v" "http://localhost/api/quota"); BL_SOCK=1 ;;
        http://*|https://*) BL_CURL=("${v%/}/api/quota") ;;
        *) return 1 ;;
    esac
}
# back_lane_refresh <lane> [--dry-run] → rc 0 with one "refresh:" line when the answer was due and a fresh one was asked for (a dry run: would be); rc 1 otherwise
back_lane_refresh() {
    local lane=$1 age half now last i
    back_lane_refresh_args || return 1
    age=$(back_lane_age "$lane"); half=$(( SALA_BACK_LANE_MAX_AGE / 2 ))
    [ "$age" = none ] || [ "$age" -gt "$half" ] || return 1
    if [ "${2:-}" = --dry-run ]; then
        echo "refresh: the saved $(lane_shown "$lane") reading is $([ "$age" = none ] && echo missing || echo "$age s old (more than $half)"): would ask the local sala-web for a fresh one (GET ${BL_CURL[*]})"
        return 0
    fi
    _now_r now; last=$(back_lane_get refresh_at)
    if [ -n "$last" ] && [ "$now" -ge "$last" ] && [ $(( now - last )) -lt "$SALA_BACK_LANE_REFRESH_EVERY" ]; then return 1; fi
    back_lane_put refresh_at "$now"
    if [ "$BL_SOCK" = 1 ]; then curl -fsS -o /dev/null --max-time 5 -H @<(python3 -I "$SALA_ROOT/lib/web-identity.py" --headers 2>/dev/null) "${BL_CURL[@]}" >/dev/null 2>&1 || return 1
    else curl -fsS -o /dev/null --max-time 5 "${BL_CURL[@]}" >/dev/null 2>&1 || return 1; fi
    for (( i = 0; i <= SALA_BACK_LANE_REFRESH_WAIT; i++ )); do
        age=$(back_lane_age "$lane")
        if [ "$age" != none ] && [ "$age" -le "$half" ]; then echo "refresh: asked the local sala-web for a fresh $(lane_shown "$lane") reading; it is $age s old now"; return 0; fi
        [ "$i" -lt "$SALA_BACK_LANE_REFRESH_WAIT" ] && sleep 1
    done
    return 1
}
# back_lane_stopped <lane> <after epoch> → 0 with the stop's "since" on stdout when a pane running on <lane> sits stopped on its cap (the limit watch's
# state: kind workspace, "You have reached your specified workspace API usage limits", or credit, billing_error), the stop beginning after <after>
back_lane_stopped() {
    [ -r "$SALA_LIMIT_STATE" ] || return 1
    local rows s since rl want best=""; want=$(lane_state_id "$1") || return 1
    rows=$(python3 -I -S -c '
import json, sys
try: panes = json.load(open(sys.argv[1])).get("panes") or {}
except Exception: sys.exit()
for p in panes.values():
    if isinstance(p, dict) and p.get("lim") in ("workspace", "credit"):
        print("%s\t%s\t%s" % (p.get("s") or "-", int(p.get("since") or 0), p.get("rlane") or "-"))' "$SALA_LIMIT_STATE" 2>/dev/null)
    while IFS=$'\t' read -r s since rl; do
        [ -n "$since" ] || continue
        [ "$since" -gt "${2:-0}" ] 2>/dev/null || continue
        if [ "$rl" != - ]; then rl=$(lane_state_id "$rl") || continue; else [ "$s" != - ] && rl=$(lane_for_session "$s") || continue; fi   # a state from before the pane's running lane was kept: the lane it launches on
        [ "$rl" = "$want" ] || continue
        if [ -z "$best" ] || [ "$since" -lt "$best" ]; then best=$since; fi
    done <<< "$rows"
    [ -n "$best" ] && { echo "$best"; return 0; }
    return 1
}
back_lane_names() {  # [back|front] → the live agents of that role (default back), one per line: a registry row with that role and no side, whose tmux session exists; a row with no role counts by what the project record's agents map says of it, else by the roles file (lib/sessions.py back-names, front-names)
    sessions_on && [ -r "$SALA_SESSIONS_FILE" ] || return 0
    local s names rf rr
    record_file_r rf projects || true; record_file_r rr roles || true
    names=$(sessions_py "${1:-back}-names" --record "$rf" --record-max-age "$SALA_PROJECT_RECORD_MAX_AGE" --roles "$rr" --roles-max-age "$SALA_ROLES_FILE_MAX_AGE" 2>/dev/null)
    while IFS= read -r s; do [ -n "$s" ] && tmux has-session -t "=$s" 2>/dev/null && echo "$s"; done <<< "$names"
    return 0
}
# back_lane_substitute <lane> <place the agents stand on> → rc 0 with "<lane the move goes to><TAB><why>" on stdout: <lane> itself (an empty why) while it is
# active, else its FALLBACK (lane_fallback_pick: active, launchable, nothing wrong seen) with a plain-words why for the outcome line; that fallback must
# be in the order and further from home than <place>. rc 1 with the reason on stdout otherwise: the rule never names a dormant lane as a target.
back_lane_substitute() {
    local t=$1 floor=$2 f fx why
    lane_dormant "$t" || { printf '%s\t\n' "$t"; return 0; }
    why="the $(lane_shown "$t") lane is dormant ($(lane_dormant_since_words "$t"))"
    if ! f=$(lane_fallback_pick "$t"); then echo "$why; no fallback can take them: $f"; return 1; fi
    if ! fx=$(back_lane_idx "$f"); then echo "$why; its fallback, the $(lane_shown "$f") lane, is not in SALA_BACK_LANE_ORDER"; return 1; fi
    if [ "$fx" -le "$floor" ]; then echo "$why; its fallback, the $(lane_shown "$f") lane, is no further from home than the lane they are on"; return 1; fi
    printf '%s\t%s\n' "$f" "$why, so the $(lane_shown "$f") lane, its fallback, takes them"
}
# back_lane_movers <target lane> [back|front] → BL_MOVE (who goes), BL_STAY (a Fable session the target cannot run), BL_PINNED (a pinned session the
# move would otherwise have taken: held out, THE PINNED SESSIONS above) and, for front, BL_SWAP (the movers whose model the move changes: a Fable
# front agent bound for a lane outside SALA_FABLE_LANES; front agents are never left in BL_STAY); the rule above says who counts
BL_MOVE=(); BL_STAY=(); BL_PINNED=(); BL_SWAP=()
back_lane_pinned_note() {  # → "; skipped (pinned to <lane>): <session>; …" for BL_PINNED, nothing when none
    local s o=""; for s in ${BL_PINNED[@]+"${BL_PINNED[@]}"}; do o="$o; $(pinned_skip_note "$s")"; done; printf '%s' "$o"
}
# back_lane_left_alone <session> → 0 when the rule never moves it: sala's own shell session or a name in SALA_NO_RELAUNCH (no_relaunch's cases). A SLEEPING session is not
# left alone: its claude ended on purpose, so the move is only its lane row, written by the same `sala op lane` (lib/lane.sh relaunches nothing for a sleeper) and a wake
# resumes it on that lane (resume_cmd reads the table). Pins, the order, the Fable rule and a dormant target apply to it as to a live one.
back_lane_left_alone() {
    is_sleeping "$1" && ! is_shell_session "$1" && { case " ${SALA_NO_RELAUNCH//[$'\t\n']/ } " in *" $1 "*) return 0;; esac; return 1; }
    no_relaunch "$1"
}
# back_lane_sleep_note <lane> <name>… → "; N sleeping: recorded only, they wake on the <lane> lane: <names>" for the sleeping ones among the names, nothing when none
back_lane_sleep_note() {
    local l=$1 n sl=(); shift
    for n in "$@"; do is_sleeping "$n" && sl+=("$n"); done
    [ "${#sl[@]}" -eq 0 ] || printf '; %d sleeping: recorded only, they wake on the %s lane: %s' "${#sl[@]}" "$(lane_shown "$l")" "${sl[*]}"
}
back_lane_movers() {
    BL_MOVE=(); BL_STAY=(); BL_PINNED=(); BL_SWAP=(); local role=${2:-back} t ti s e ei; back_lane_order || return 1; t=$(lane_state_id "$1") || return 1; ti=$(back_lane_idx "$t") || return 1
    while IFS= read -r s; do
        [ -n "$s" ] || continue; back_lane_left_alone "$s" && continue
        e=$(lane_for_session "$s"); ei=$(back_lane_idx "$e") || continue            # a lane outside the order is not the rule's
        if [ "$ti" -eq 0 ]; then [ "$ei" -gt 0 ] || continue; else [ "$ei" -lt "$ti" ] || continue; fi
        if lane_is_pinned "$s"; then BL_PINNED+=("$s"); continue; fi                 # held out of a bulk move (THE PINNED SESSIONS)
        lane_runs_fable "$t" || { if session_on_fable "$s"; then if [ "$role" = front ]; then BL_SWAP+=("$s"); else BL_STAY+=("$s"); continue; fi; fi; }
        BL_MOVE+=("$s")
    done < <(back_lane_names "$role")
    return 0
}
# back_lane_same_window <key> <recorded> → 0 when the two window keys name the same weekly window (the endpoint's reset time moves by fractions of a second)
back_lane_same_window() { [ -n "$1" ] && [ -n "$2" ] && [ "$1" -lt $(( $2 + 3600 )) ] && [ "$1" -gt $(( $2 - 3600 )) ]; }
# back_lane_usage <dry 0|1> <percent> <window key>: what every usable home reading goes through. It keeps the window's highest percent (state `peak`,
# <window>|<percent>; a step 1 that fired in this window says it reached the threshold, recorded or not). Usage only climbs inside a window, so a
# reading SALA_BACK_LANE_DROP points or more under that high, and under the threshold, is a reset (an early one keeps its reset time): the steps are
# armed again, and `drop` (<window>|<high>) remembers it until the step home is taken, or until usage is back at the threshold. BL_DROP_FROM = the
# high while such a reset is pending, else empty. A dry run writes nothing. Only a reading back_lane_reading accepted comes here.
BL_DROP_FROM=""
back_lane_usage() {
    local dry=$1 pct=$2 win=$3 n=$SALA_BACK_LANE_DROP p d pw hi="" i c
    BL_DROP_FROM=""
    p=$(back_lane_get peak); pw=${p%%|*}
    if back_lane_same_window "$win" "$pw"; then hi=${p#*|}; else pw=$win; fi
    if back_lane_same_window "$win" "$(back_lane_get f1)" && [ "${hi:-0}" -lt "$SALA_BACK_LANE_THRESHOLD" ]; then hi=$SALA_BACK_LANE_THRESHOLD; fi
    d=$(back_lane_get drop)
    if back_lane_same_window "$win" "${d%%|*}" && [ "$pct" -lt "$SALA_BACK_LANE_THRESHOLD" ]; then BL_DROP_FROM=${d#*|}; d=keep; fi
    case "$n" in ''|*[!0-9]*) n=0;; esac
    if [ "$n" -gt 0 ] && [ -n "$hi" ] && [ $((hi - pct)) -ge "$n" ] && [ "$pct" -lt "$SALA_BACK_LANE_THRESHOLD" ]; then
        BL_DROP_FROM=$hi
        [ "$dry" = 1 ] && return 0
        c=$(back_lane_idx "$(back_lane_current)")
        for i in "${!BL_ORDER[@]}"; do   # at home f0 stays: the front home catch-up reads it
            { [ "$i" -gt 0 ] || [ "$c" -gt 0 ]; } && [ -n "$(back_lane_get "f$i")" ] && back_lane_put "f$i" ""
        done
        back_lane_put blocked ""
        [ "$c" -gt 0 ] || for i in front_window fqueued fblocked; do [ -z "$(back_lane_get "$i")" ] || back_lane_put "$i" ""; done
        back_lane_put drop "$win|$hi"; back_lane_put peak "$pw|$pct"
        return 0
    fi
    [ "$dry" = 1 ] && return 0
    [ "$d" = keep ] || [ -z "$d" ] || back_lane_put drop ""
    for i in unread_since unread_told; do [ -z "$(back_lane_get "$i")" ] || back_lane_put "$i" ""; done
    { [ -n "$hi" ] && [ "$hi" -ge "$pct" ]; } || hi=$pct
    [ "$p" = "$pw|$hi" ] || back_lane_put peak "$pw|$hi"
}
# back_lane_unread <why>: off home with a home reading that cannot be used, a reset cannot be seen (sala-web never renews a sign-in: with no session on the
# home lane it expires). Said once, after twice SALA_BACK_LANE_MAX_AGE of it; the next usable reading clears it.
back_lane_unread() {
    local now since; _now_r now; since=$(back_lane_get unread_since)
    [ -n "$since" ] || { back_lane_put unread_since "$now"; return 0; }
    [ $((now - since)) -ge $((SALA_BACK_LANE_MAX_AGE * 2)) ] && [ -z "$(back_lane_get unread_told)" ] || return 0
    back_lane_put unread_told 1
    echo "notice: the $(lane_shown "${BL_ORDER[0]}") lane's weekly usage has had no usable reading since $(back_lane_when "$since") ($1), so a reset cannot be seen and the agents stay off it; an expired sign-in renews when a session on that lane runs"
}
# back_lane_op <lane> <name>… → `sala op lane` for the rule, its output passed on. A move the connector check stopped is not asked
# for again for SALA_WATCH_COOLDOWN: every ask lists two lanes' connectors (lib/laneconn.sh).
back_lane_op() {
    local lane=$1 what="$*" now at out; shift; _now_r now; at=$(back_lane_get refused_at)
    if [ "$(back_lane_get refused)" = "$what" ] && [ $(( now - ${at:-0} )) -lt "$SALA_WATCH_COOLDOWN" ]; then
        echo "stopped by the connector check a moment ago: asked again $(( SALA_WATCH_COOLDOWN - now + at ))s from now"; return 1
    fi
    out=$("$SALA_BIN" op lane "$lane" "$@" --from sala-watch --words "$SALA_BACK_LANE_WORDS" 2>&1) && { printf '%s\n' "$out"; return 0; }
    case "$out" in *"connector check"*) back_lane_put refused "$what"; back_lane_put refused_at "$now" ;; esac
    printf '%s\n' "$out"; return 1
}
back_lane_commit() {  # <step> <target> <window key> <target's place> [<the names queued, space-separated>] — the rule's state after a step; a step home clears the way out
    back_lane_put lane "$2"; back_lane_put moved_at "$(printf '%(%s)T' -1)"; back_lane_put "f$4" "$3"; back_lane_put blocked ""
    [ -z "$(back_lane_get hqueued)" ] || back_lane_put hqueued ""   # the home catch-up's list is per stay at home: any step clears it (a step 3 writes its own right after)
    if [ "$1" = 3 ]; then
        back_lane_put window ""; back_lane_put queued ""
        [ -z "$(back_lane_get drop)" ] || back_lane_put drop ""
        local k; for k in front_window fqueued fblocked; do [ -z "$(back_lane_get "$k")" ] || back_lane_put "$k" ""; done   # the front step's record goes with the way out (written only if it was)
    else
        [ "$1" != 1 ] || back_lane_put window "$3"
        local nm=${5:-}; back_lane_put queued "$2|$3|${nm// /,}"   # who the rule has queued onto this lane in this window: the catch-up below never queues a name twice
    fi
}
# THE CATCH-UP: a back agent that is on the wrong side of the rule's lane while the rule holds the back agents off home (one the step found no role for,
# a pane spawned or tagged since, a name that was not live when the step fired) is queued onto the rule's lane at the next pass, once per window: the
# state's `queued` (<lane>|<window key>|<names>) keeps the names already queued in this window, so a pane the move could not close yet (a busy one,
# retried by the operation itself) is not queued again. A state with no `queued` (written before the catch-up) queues every back agent still home once.
# Two guards. (a) The catch-up moves nobody off the home lane while the CURRENT reading of its "This week" figure is under SALA_BACK_LANE_THRESHOLD
# (or there is no usable reading): the window was opened by a figure that may be long gone. (b) It skips a name whose lane was set after the rule's
# moved_at by anything but sala-watch's own operation (back_lane_ordered_since): a move someone ordered is not undone in the same window.
# back_lane_ordered_since <session> <epoch> → 0 when lanes.log has a `set` line for the session at or after <epoch> whose last column is not sala-watch's
# (an `op-<id>` whose queued operation says from sala-watch, or watch itself); an operation that cannot be read counts as not sala-watch's
back_lane_ordered_since() {
    local s=$1 since=$2 ts k nm ch who id f fr
    [ -r "$SALA_LANE_LOG" ] && [ "${since:-0}" -gt 0 ] 2>/dev/null || return 1
    while IFS=$'\t' read -r ts k nm ch who; do
        [ "$k" = set ] && [ "$nm" = "$s" ] || continue
        ts=$(date -d "$ts" +%s 2>/dev/null) && [ "$ts" -ge "$since" ] || continue
        case "$who" in watch) continue;; op-*) id=${who#op-}; fr=""
            for f in "$SALA_STATE_DIR/ops/$id.op" "$SALA_STATE_DIR/ops/done/$id.op"; do [ -r "$f" ] && { fr=$(_kv_first "$f" from); break; }; done
            [ "$fr" = sala-watch ] && continue;;
        esac
        return 0
    done < <(grep -F -- "$(printf '\tset\t%s\t' "$s")" "$SALA_LANE_LOG" | tail -n 50)
    return 1
}
# back_lane_catchup <cur> <dry 0|1> → prints a `moved:` / `would:` line when it queues (or would), nothing otherwise
back_lane_catchup() {
    local cur=$1 dry=$2 q ql qw qn w0 n out id late=() tgt sub="" home rd st pct win rst mv0 kept=()
    w0=$(back_lane_get window); [ -n "$w0" ] || return 0
    home=${BL_ORDER[0]:-}
    if [ -n "$home" ] && ! lane_dormant "$home"; then   # (a) the home lane's figure now, the same reading the steps use
        rd=$(back_lane_reading "$home") || return 0
        IFS=$'\t' read -r st pct win rst <<< "$rd"
        [ "$pct" -ge "$SALA_BACK_LANE_THRESHOLD" ] 2>/dev/null || return 0
    fi
    tgt=$cur
    if lane_dormant "$cur"; then   # the rule's lane went dormant after the move: a straggler goes to its fallback, never onto it
        back_lane_movers "$cur" || return 0; [ "${#BL_MOVE[@]}" -gt 0 ] || return 0
        if ! out=$(back_lane_substitute "$cur" "$(back_lane_idx "$cur")"); then echo "blocked: catch-up waits for ${BL_MOVE[*]}: $out"; return 0; fi
        tgt=${out%%$'\t'*}; sub=" (${out#*$'\t'})"
    fi
    q=$(back_lane_get queued); ql=${q%%|*}; qw=${q#*|}; qn=${qw#*|}; qw=${qw%%|*}
    [ "$q" = "$ql" ] && { qw=""; qn=""; }   # no `queued` yet, or one with no separator
    { [ "$ql" = "$tgt" ] && back_lane_same_window "$qw" "$w0"; } || qn=""
    back_lane_movers "$tgt" || return 0
    for n in ${BL_MOVE[@]+"${BL_MOVE[@]}"}; do case ",$qn," in *",$n,"*) ;; *) late+=("$n");; esac; done
    [ "${#late[@]}" -gt 0 ] || return 0
    mv0=$(back_lane_get moved_at)   # (b) a lane someone else set after the rule's move stands
    for n in "${late[@]}"; do back_lane_ordered_since "$n" "$mv0" || kept+=("$n"); done
    late=(${kept[@]+"${kept[@]}"}); [ "${#late[@]}" -gt 0 ] || return 0
    if [ "$dry" = 1 ]; then echo "would: catch-up: sala op lane $tgt ${late[*]} --from sala-watch --words \"…\" (the back agent(s) the rule's move has not queued yet$sub; a dry run writes and queues nothing)$(back_lane_sleep_note "$tgt" "${late[@]}")$(back_lane_pinned_note)"; return 0; fi
    out=$(back_lane_op "$tgt" "${late[@]}") || { echo "blocked: catch-up not queued: $(printf '%s' "$out" | tail -1)"; return 0; }
    id=$(printf '%s\n' "$out" | sed -n 's/^queued op \([0-9-]*\):.*/\1/p' | head -1)
    back_lane_put queued "$tgt|$w0|${qn:+$qn,}$(IFS=,; echo "${late[*]}")"
    lane_log backlane "$tgt" "catch-up: ${#late[@]} back agent(s) queued onto $tgt (op ${id:-?})"
    echo "moved: catch-up: ${#late[@]} back agent(s) the rule had not moved (${late[*]}) to the $(lane_shown "$tgt") lane$sub, op ${id:-?} queued$(back_lane_sleep_note "$tgt" "${late[@]}")$(back_lane_pinned_note)"
}
# back_lane_tick [--dry-run] → one pass of the rule; prints one line per outcome, "<tag>: <text>" (the watch logs them; `notice:` lines are posted):
#   idle (nothing to do, with why when a reading was refused) · moved (the operation queued) · advanced (state moved, nobody to move) ·
#   blocked / notice (the step cannot be taken now) · would (a dry run: what it would queue and write; nothing is queued or written)
# The pass is the three steps for the back agents (back_lane_tick_steps), then the front step on the lane they left the rule on
# (back_lane_front_tick); a dry run, which changes no state, hands the front step the lane step 1 or 2 would have chosen (BL_PASS_TARGET).
BL_PASS_TARGET=""; BL_PASS_STEP=""
back_lane_tick() {
    back_lane_on || return 0
    BL_PASS_TARGET=""; BL_PASS_STEP=""
    back_lane_tick_steps "$@"
    back_lane_front_tick "$@"
    return 0
}
back_lane_tick_steps() {
    local dry=0 now cur ci home ti target why stp rd st pct win rst moved_at w0 key out id f stp2 picked pti; [ "${1:-}" = --dry-run ] && dry=1
    back_lane_order || { echo "idle: SALA_BACK_LANE_ORDER names fewer than two lanes ($SALA_BACK_LANE_ORDER)"; return 0; }
    case "$SALA_BACK_LANE_THRESHOLD" in ''|*[!0-9]*) echo "idle: SALA_BACK_LANE_THRESHOLD is not a whole number ($SALA_BACK_LANE_THRESHOLD)"; return 0;; esac
    _now_r now; home=${BL_ORDER[0]}; cur=$(back_lane_current); ci=$(back_lane_idx "$cur")
    target=""; why=""; stp=""; key=""; rd=""; pct=""; BL_DROP_FROM=""
    if ! lane_dormant "$home"; then   # a due reading is asked for first (the steps read the file)
        out=$(back_lane_refresh "$home" "$([ "$dry" = 1 ] && echo --dry-run)"); [ -z "$out" ] || echo "$out"
    fi
    if [ "$ci" -gt 0 ]; then
        w0=$(back_lane_get window); : "${w0:=0}"; moved_at=$(back_lane_get moved_at); : "${moved_at:=0}"
        # STEP 3: the home lane's window rolled over: a fresh reading in a window later than the one it left, under the threshold
        if ! lane_dormant "$home" && rd=$(back_lane_reading "$home"); then
            IFS=$'\t' read -r st pct win rst <<< "$rd"
            back_lane_usage "$dry" "$pct" "$win"
            if [ "$pct" -lt "$SALA_BACK_LANE_THRESHOLD" ] && { [ "$win" -gt $(( w0 + 3600 )) ] || [ -n "$BL_DROP_FROM" ]; }; then
                target=$home; stp=3; key=$win; why="the $(lane_shown "$home") lane's weekly limit has reset (now $pct%, next reset $(back_lane_when "$rst"))"
                [ -z "$BL_DROP_FROM" ] || why="the $(lane_shown "$home") lane's weekly usage fell from $BL_DROP_FROM% to $pct% within the same window, which counts as a reset (next reset $(back_lane_when "$rst"))"
            fi
        elif ! lane_dormant "$home" && [ "$dry" = 0 ]; then
            back_lane_unread "${rd#bad$'\t'}"
        fi
        # STEP 2: a pane running on the current lane is stopped on its cap, after the move onto it
        if [ -z "$target" ] && [ $((ci + 1)) -lt "${#BL_ORDER[@]}" ] && stp2=$(back_lane_stopped "$cur" "$moved_at"); then
            target=${BL_ORDER[$((ci + 1))]}; stp=2; key=$w0; why="a pane on the $(lane_shown "$cur") lane is stopped on its cap (since $(back_lane_when "$stp2"))"
        fi
    else
        # STEP 1: the home lane's "This week" limit at the threshold, from a fresh reading, the lane not dormant
        if lane_dormant "$home"; then echo "idle: the $(lane_shown "$home") lane is dormant: nobody moves by the rule"; return 0; fi
        if ! rd=$(back_lane_reading "$home"); then echo "idle: no usable $(lane_shown "$home") reading: ${rd#bad$'\t'}"; return 0; fi
        IFS=$'\t' read -r st pct win rst <<< "$rd"
        back_lane_usage "$dry" "$pct" "$win"
        if [ "$pct" -ge "$SALA_BACK_LANE_THRESHOLD" ]; then
            target=${BL_ORDER[1]}; stp=1; key=$win; why="the $(lane_shown "$home") lane's weekly limit is at $pct% (threshold $SALA_BACK_LANE_THRESHOLD%, it resets $(back_lane_when "$rst"))"
        fi
    fi
    [ -n "$target" ] || { echo "idle: the back agents stay on the $(lane_shown "$cur") lane${pct:+ ($(lane_shown "$home") at $pct%)}"; [ "$ci" -gt 0 ] && back_lane_catchup "$cur" "$dry"; return 0; }
    # once per window: the step's own record (f<place of the target>) holds the window it fired for
    ti=$(back_lane_idx "$target"); f=$(back_lane_get "f$ti")
    if { [ "$stp" != 3 ] || [ -z "$BL_DROP_FROM" ]; } && back_lane_same_window "$key" "$f"; then echo "idle: step $stp already fired in this weekly window"; [ "$ci" -gt 0 ] && back_lane_catchup "$cur" "$dry"; return 0; fi
    # the target must work: active and ready. A dormant one is never moved onto: its fallback takes the agents instead (back_lane_substitute);
    # with none that can, or a target that cannot launch, one notice per window and step, no move, the state unchanged
    picked=$target; pti=$ti
    if lane_dormant "$target"; then
        if ! out=$(back_lane_substitute "$target" "$ci"); then
            if [ "$(back_lane_get blocked)" != "$stp@$key" ]; then
                [ "$dry" = 1 ] || back_lane_put blocked "$stp@$key"
                echo "notice: the back agents should move to the $(lane_shown "$target") lane ($why) but nobody moves: $out"
            else echo "blocked: step $stp waits: $out"; fi
            return 0
        fi
        target=${out%%$'\t'*}; why="$why; ${out#*$'\t'}"; ti=$(back_lane_idx "$target")
    elif ! out=$(lane_check "$target"); then
        if [ "$(back_lane_get blocked)" != "$stp@$key" ]; then
            [ "$dry" = 1 ] || back_lane_put blocked "$stp@$key"
            echo "notice: the back agents should move to the $(lane_shown "$target") lane ($why) but it cannot take them: $out"
        else echo "blocked: step $stp waits: the $(lane_shown "$target") lane cannot take them: $out"; fi
        return 0
    fi
    back_lane_movers "$target"
    BL_PASS_TARGET=$target; BL_PASS_STEP=$stp   # what the front step reads after a dry run (a real pass has written it to the state)
    BL_FMOVE=(); [ "$stp" != 3 ] || back_lane_front_home_movers "$target"   # the step home takes the front agents standing off home in the same call
    if [ "${#BL_MOVE[@]}" -eq 0 ] && [ "${#BL_FMOVE[@]}" -eq 0 ]; then
        if [ "$dry" = 1 ]; then echo "would: step $stp ($why): the rule's lane becomes the $(lane_shown "$target") lane; no back agent to move$(back_lane_pinned_note)"; return 0; fi
        back_lane_commit "$stp" "$target" "$key" "$ti" ""; [ "$picked" = "$target" ] || back_lane_put "f$pti" "$key"
        echo "advanced: step $stp ($why): the rule's lane is now the $(lane_shown "$target") lane; no back agent needed moving${BL_STAY[*]:+; Fable stays: ${BL_STAY[*]}}$(back_lane_pinned_note)"
        return 0
    fi
    if [ "$dry" = 1 ]; then
        echo "would: step $stp ($why): sala op lane $target ${BL_MOVE[*]}${BL_FMOVE[*]:+${BL_MOVE[*]:+ }${BL_FMOVE[*]}} --from sala-watch --words \"…\"; then the rule's lane is the $(lane_shown "$target") lane (a dry run writes and queues nothing)${BL_FMOVE[*]:+; the front agent(s) among them: ${BL_FMOVE[*]}}${BL_STAY[*]:+; Fable stays (the $(lane_shown "$target") lane cannot run it): ${BL_STAY[*]}}$(back_lane_sleep_note "$target" ${BL_MOVE[@]+"${BL_MOVE[@]}"} ${BL_FMOVE[@]+"${BL_FMOVE[@]}"})$(back_lane_pinned_note)"
        return 0
    fi
    out=$(back_lane_op "$target" ${BL_MOVE[@]+"${BL_MOVE[@]}"} ${BL_FMOVE[@]+"${BL_FMOVE[@]}"}) || {
        if [ "$(back_lane_get blocked)" != "$stp@$key" ]; then
            back_lane_put blocked "$stp@$key"; echo "notice: the back agents should move to the $(lane_shown "$target") lane ($why) but the move was not queued: $(printf '%s' "$out" | tail -3 | paste -sd' ' -)"
        else echo "blocked: step $stp not queued: $(printf '%s' "$out" | tail -1)"; fi
        return 0; }
    id=$(printf '%s\n' "$out" | sed -n 's/^queued op \([0-9-]*\):.*/\1/p' | head -1)
    back_lane_commit "$stp" "$target" "$key" "$ti" "${BL_MOVE[*]}"; [ "$picked" = "$target" ] || back_lane_put "f$pti" "$key"
    # the front agents this step took are queued: the home catch-up (same pass) must not queue them again while their busy panes finish moving
    [ "$stp" != 3 ] || [ "$picked" != "$target" ] || [ "${#BL_FMOVE[@]}" -eq 0 ] || back_lane_put hqueued "$target|$key|$(IFS=,; echo "${BL_FMOVE[*]}")"
    lane_log backlane "$target" "step $stp: ${#BL_MOVE[@]} back agent(s)${BL_FMOVE[*]:+ and ${#BL_FMOVE[@]} front agent(s)} queued onto $target (op ${id:-?}): $why"
    echo "moved: step $stp ($why): ${#BL_MOVE[@]} back agent(s)${BL_FMOVE[*]:+ and ${#BL_FMOVE[@]} front agent(s)} to the $(lane_shown "$target") lane, op ${id:-?} queued (the operation posts once when it is done)$(back_lane_sleep_note "$target" ${BL_MOVE[@]+"${BL_MOVE[@]}"} ${BL_FMOVE[@]+"${BL_FMOVE[@]}"})$(back_lane_pinned_note)"
    [ "${#BL_STAY[@]}" -eq 0 ] || echo "notice: ${#BL_STAY[@]} Fable back agent(s) did not move to the $(lane_shown "$target") lane (it cannot run Fable): ${BL_STAY[*]}"
    return 0
}
# THE FRONT STEP (the header's paragraph): the front agents move at SALA_BACK_LANE_FRONT_THRESHOLD, a second, higher reading, onto the lane the rule has the
# back agents on; once per weekly window (state: front_window = the window key it fired in, fqueued = <lane>|<window>|<names> already queued, fblocked =
# the notice already sent). back_lane_front_threshold → rc 0 with BL_FT, the threshold in force; rc 1: the step is off (`off`, 0); rc 2: idle, BL_FT_WHY says why
BL_FT=""; BL_FT_WHY=""; BL_FMOVE=(); BL_FSENT=(); BL_FFAIL=(); BL_OPID=""; BL_OPOUT=""
back_lane_front_threshold() {
    BL_FT=""; BL_FT_WHY=""; local v=${SALA_BACK_LANE_FRONT_THRESHOLD-95}
    case "$v" in ''|off) return 1;; *[!0-9]*) BL_FT_WHY="SALA_BACK_LANE_FRONT_THRESHOLD is not a whole number or off ($v)"; return 2;; esac
    [ "$v" -ne 0 ] || return 1
    if [ "$v" -lt "$SALA_BACK_LANE_THRESHOLD" ]; then BL_FT_WHY="SALA_BACK_LANE_FRONT_THRESHOLD ($v) is lower than SALA_BACK_LANE_THRESHOLD ($SALA_BACK_LANE_THRESHOLD)"; return 2; fi
    BL_FT=$v
}
# back_lane_front_home_movers <home> → BL_FMOVE: the front agents standing off home, which the step home takes in the same call when the front step is on
# or has fired; a pinned one joins BL_PINNED (the back agents' BL_MOVE, BL_STAY and BL_PINNED are kept)
back_lane_front_home_movers() {
    BL_FMOVE=(); local rc=0; back_lane_front_threshold || rc=$?
    [ "$rc" = 0 ] || [ -n "$(back_lane_get front_window)" ] || return 0
    local mv=(${BL_MOVE[@]+"${BL_MOVE[@]}"}) st=(${BL_STAY[@]+"${BL_STAY[@]}"}) pin=(${BL_PINNED[@]+"${BL_PINNED[@]}"})
    back_lane_movers "$1" front || return 0
    BL_FMOVE=(${BL_MOVE[@]+"${BL_MOVE[@]}"}); pin+=(${BL_PINNED[@]+"${BL_PINNED[@]}"})
    BL_MOVE=(${mv[@]+"${mv[@]}"}); BL_STAY=(${st[@]+"${st[@]}"}); BL_PINNED=(${pin[@]+"${pin[@]}"})
}
# back_lane_front_swap <session> <target lane> → rc 0 when the session may be queued: nothing to change, or the model change `sala lane fallback` makes is
# written (a Fable session bound for a lane outside SALA_FABLE_LANES runs on SALA_FALLBACK_FABLE_MODEL there). The same calls in the same order: the change is
# read first (once the override is written the session no longer reads as Fable), its home and the model it had are recorded (lane_home_set), then the
# override (model_write). rc 1 when the override cannot be written: the session is not queued (it would relaunch on Fable on a lane that cannot run it).
back_lane_front_swap() {
    local chg prev had; chg=$(lane_fallback_model_change "$1" "$2"); [ -n "$chg" ] || return 0
    prev=$(model_row "$1"); prev=${prev%%$'\t'*}; had=$(lane_home "$1")
    lane_home_set "$1" "$(lane_for_session "$1")" "${prev:-fable}" || true   # the table's record of where it came from; the move does not depend on it
    model_write "$1" "${chg#*$'\t'}" && return 0
    [ -n "$had" ] || lane_home_clear "$1"   # a home recorded only for this swap goes again
    return 1
}
# back_lane_front_send <target lane> <session>… → swaps the models that need it, then queues the ONE `sala op lane`. BL_FSENT (the names it carries), BL_FFAIL (left out:
# the model change could not be written), BL_OPID, BL_OPOUT (the operation's own words on a refusal). rc 0 queued · 1 the operation was refused · 2 nothing left to queue
back_lane_front_send() {
    local t=$1 s; shift; BL_FSENT=(); BL_FFAIL=(); BL_OPID=""; BL_OPOUT=""
    for s in "$@"; do if back_lane_front_swap "$s" "$t"; then BL_FSENT+=("$s"); else BL_FFAIL+=("$s"); fi; done
    [ "${#BL_FSENT[@]}" -gt 0 ] || return 2
    BL_OPOUT=$(back_lane_op "$t" "${BL_FSENT[@]}") || return 1
    BL_OPID=$(printf '%s\n' "$BL_OPOUT" | sed -n 's/^queued op \([0-9-]*\):.*/\1/p' | head -1)
}
# back_lane_front_swapnote <target lane> <name>… → "; model fable -> opus on the <lane> lane: <names>" for the names in BL_SWAP among those given, nothing when none
back_lane_front_swapnote() {
    local t=$1 n s sw=(); shift
    for n in "$@"; do for s in ${BL_SWAP[@]+"${BL_SWAP[@]}"}; do [ "$s" = "$n" ] && sw+=("$n"); done; done
    [ "${#sw[@]}" -eq 0 ] || printf '; model fable -> %s on the %s lane (it cannot run Fable): %s' "$SALA_FALLBACK_FABLE_MODEL" "$(lane_shown "$t")" "${sw[*]}"
}
# back_lane_front_failnote <target lane> <window key> → the one notice per window and set of names for the front agents left out of a move (BL_FFAIL), then `blocked:`
back_lane_front_failnote() {
    local k="swap@$2|${BL_FFAIL[*]// /,}"
    if [ "$(back_lane_get fblocked)" != "$k" ]; then
        back_lane_put fblocked "$k"
        echo "notice: ${#BL_FFAIL[@]} front agent(s) did not move to the $(lane_shown "$1") lane (the model change it needs could not be written, so they would relaunch on Fable there): ${BL_FFAIL[*]}"
    else echo "blocked: front agent(s) left out of the move to the $(lane_shown "$1") lane: the model change could not be written for ${BL_FFAIL[*]}"; fi
}
# back_lane_front_tick [--dry-run] → the front step's lines (back_lane_tick above): after the back agents' steps, on the lane the rule has them on
back_lane_front_tick() {
    local dry=0 home cur ci rd st pct="" win="" rst fw rc=0; [ "${1:-}" = --dry-run ] && dry=1
    back_lane_order || return 0
    case "$SALA_BACK_LANE_THRESHOLD" in ''|*[!0-9]*) return 0;; esac
    back_lane_front_threshold || rc=$?
    case "$rc" in
        1) [ "$dry" = 1 ] && echo "idle: the front step is off (SALA_BACK_LANE_FRONT_THRESHOLD is ${SALA_BACK_LANE_FRONT_THRESHOLD:-empty}): the rule does not move the front agents"; return 0;;
        2) echo "idle: the front step cannot run: $BL_FT_WHY"; return 0;;
    esac
    home=${BL_ORDER[0]}; cur=$(back_lane_current); ci=$(back_lane_idx "$cur")
    if [ "$dry" = 1 ] && [ -n "$BL_PASS_TARGET" ]; then   # a dry run changed nothing: the lane step 1 or 2 would have chosen is the rule's
        [ "$BL_PASS_STEP" = 3 ] && return 0                # the step home's line already names the front agents it takes
        cur=$BL_PASS_TARGET; ci=$(back_lane_idx "$cur")
    fi
    fw=$(back_lane_get front_window)
    if ! lane_dormant "$home"; then
        if rd=$(back_lane_reading "$home"); then IFS=$'\t' read -r st pct win rst <<< "$rd"
        elif [ "$ci" -gt 0 ]; then echo "idle: front step: no usable $(lane_shown "$home") reading: ${rd#bad$'\t'}"; fi   # at home step 1 has said so
    fi
    if [ -n "$pct" ] && [ "$pct" -ge "$BL_FT" ]; then
        if [ "$ci" -eq 0 ]; then echo "idle: front step: the $(lane_shown "$home") lane is at $pct% (front threshold $BL_FT%) but the back agents are still on it: the front agents stay"; return 0; fi
        if ! back_lane_same_window "$win" "$fw"; then back_lane_front_fire "$dry" "$cur" "$ci" "$pct" "$win" "$rst"; return 0; fi
        echo "idle: front step already fired in this weekly window"
    elif [ -n "$pct" ] && [ "$dry" = 1 ]; then
        echo "idle: front step: the $(lane_shown "$home") lane is at $pct% (front threshold $BL_FT%): the front agents stay"
    fi
    [ "$ci" -gt 0 ] && back_lane_front_catchup "$cur" "$dry"
    [ "$ci" -eq 0 ] && back_lane_front_home_catchup "$dry"
    return 0
}
# back_lane_front_fire <dry> <the rule's lane> <its place> <percent> <window key> <reset epoch> → the front step itself (a dormant or unready target as for step 1)
back_lane_front_fire() {
    local dry=$1 target=$2 ci=$3 pct=$4 win=$5 rst=$6 why out rc=0 kb="front@$5" sw n
    why="the $(lane_shown "${BL_ORDER[0]}") lane's weekly limit is at $pct% (front threshold $BL_FT%, it resets $(back_lane_when "$rst"))"
    if lane_dormant "$target"; then
        if ! out=$(back_lane_substitute "$target" "$ci"); then
            if [ "$(back_lane_get fblocked)" != "$kb" ]; then
                [ "$dry" = 1 ] || back_lane_put fblocked "$kb"
                echo "notice: the front agents should move to the $(lane_shown "$target") lane ($why) but nobody moves: $out"
            else echo "blocked: front step waits: $out"; fi
            return 0
        fi
        target=${out%%$'\t'*}; why="$why; ${out#*$'\t'}"
    elif ! out=$(lane_check "$target"); then
        if [ "$(back_lane_get fblocked)" != "$kb" ]; then
            [ "$dry" = 1 ] || back_lane_put fblocked "$kb"
            echo "notice: the front agents should move to the $(lane_shown "$target") lane ($why) but it cannot take them: $out"
        else echo "blocked: front step waits: the $(lane_shown "$target") lane cannot take them: $out"; fi
        return 0
    fi
    back_lane_movers "$target" front
    if [ "${#BL_MOVE[@]}" -eq 0 ]; then
        if [ "$dry" = 1 ]; then echo "would: front step ($why): no front agent to move$(back_lane_pinned_note)"; return 0; fi
        back_lane_put front_window "$win"; back_lane_put fqueued "$target|$win|"; back_lane_put fblocked ""
        echo "advanced: front step ($why): no front agent needed moving$(back_lane_pinned_note)"
        return 0
    fi
    if [ "$dry" = 1 ]; then
        echo "would: front step ($why): sala op lane $target ${BL_MOVE[*]} --from sala-watch --words \"…\"$(back_lane_front_swapnote "$target" "${BL_MOVE[@]}") (a dry run writes and queues nothing)$(back_lane_sleep_note "$target" "${BL_MOVE[@]}")$(back_lane_pinned_note)"
        return 0
    fi
    back_lane_front_send "$target" "${BL_MOVE[@]}" || rc=$?
    case "$rc" in
        1) if [ "$(back_lane_get fblocked)" != "$kb" ]; then
               back_lane_put fblocked "$kb"; echo "notice: the front agents should move to the $(lane_shown "$target") lane ($why) but the move was not queued: $(printf '%s' "$BL_OPOUT" | tail -3 | paste -sd' ' -)"
           else echo "blocked: front step not queued: $(printf '%s' "$BL_OPOUT" | tail -1)"; fi
           return 0;;
        2) back_lane_front_failnote "$target" "$win"; return 0;;
    esac
    back_lane_put front_window "$win"; back_lane_put fqueued "$target|$win|$(IFS=,; echo "${BL_FSENT[*]}")"; back_lane_put fblocked ""
    lane_log backlane "$target" "front step: ${#BL_FSENT[@]} front agent(s) queued onto $target (op ${BL_OPID:-?}): $why"
    echo "moved: front step ($why): ${#BL_FSENT[@]} front agent(s) to the $(lane_shown "$target") lane, op ${BL_OPID:-?} queued (the operation posts once when it is done)$(back_lane_front_swapnote "$target" "${BL_FSENT[@]}")$(back_lane_sleep_note "$target" "${BL_FSENT[@]}")$(back_lane_pinned_note)"
    [ "${#BL_FFAIL[@]}" -eq 0 ] || back_lane_front_failnote "$target" "$win"
    return 0
}
# THE FRONT CATCH-UP: while the front step has fired in the current window (front_window) a front agent found on the wrong side of the rule's lane (one spawned or tagged
# since, a name that was not live when the step fired, one the rule's lane moved past after step 2) is queued once, the state's fqueued keeping the names already asked
# back_lane_front_catchup <cur> <dry 0|1> → prints a `moved:` / `would:` line when it queues (or would), nothing otherwise
back_lane_front_catchup() {
    local cur=$1 dry=$2 fw now q ql qw qn n out late=() tgt sub=""
    fw=$(back_lane_get front_window); [ -n "$fw" ] || return 0
    [ -z "$(back_lane_get drop)" ] || return 0     # an early reset: they are on their way home
    _now_r now; [ "$now" -lt "$fw" ] || return 0   # the window it fired in is over
    tgt=$cur
    if lane_dormant "$cur"; then   # the rule's lane went dormant after the move: a straggler goes to its fallback, never onto it
        back_lane_movers "$cur" front || return 0; [ "${#BL_MOVE[@]}" -gt 0 ] || return 0
        if ! out=$(back_lane_substitute "$cur" "$(back_lane_idx "$cur")"); then echo "blocked: front catch-up waits for ${BL_MOVE[*]}: $out"; return 0; fi
        tgt=${out%%$'\t'*}; sub=" (${out#*$'\t'})"
    fi
    q=$(back_lane_get fqueued); ql=${q%%|*}; qw=${q#*|}; qn=${qw#*|}; qw=${qw%%|*}
    [ "$q" = "$ql" ] && { qw=""; qn=""; }
    { [ "$ql" = "$tgt" ] && back_lane_same_window "$qw" "$fw"; } || qn=""
    back_lane_movers "$tgt" front || return 0
    for n in ${BL_MOVE[@]+"${BL_MOVE[@]}"}; do case ",$qn," in *",$n,"*) ;; *) late+=("$n");; esac; done
    [ "${#late[@]}" -gt 0 ] || return 0
    if [ "$dry" = 1 ]; then echo "would: front catch-up: sala op lane $tgt ${late[*]} --from sala-watch --words \"…\" (the front agent(s) the rule's move has not queued yet$sub$(back_lane_front_swapnote "$tgt" "${late[@]}"); a dry run writes and queues nothing)$(back_lane_sleep_note "$tgt" "${late[@]}")$(back_lane_pinned_note)"; return 0; fi
    local rc=0; back_lane_front_send "$tgt" "${late[@]}" || rc=$?
    case "$rc" in
        1) echo "blocked: front catch-up not queued: $(printf '%s' "$BL_OPOUT" | tail -1)"; return 0;;
        2) back_lane_front_failnote "$tgt" "$fw"; return 0;;
    esac
    back_lane_put fqueued "$tgt|$fw|${qn:+$qn,}$(IFS=,; echo "${BL_FSENT[*]}")"
    lane_log backlane "$tgt" "front catch-up: ${#BL_FSENT[@]} front agent(s) queued onto $tgt (op ${BL_OPID:-?})"
    echo "moved: front catch-up: ${#BL_FSENT[@]} front agent(s) the rule had not moved (${BL_FSENT[*]}) to the $(lane_shown "$tgt") lane$sub, op ${BL_OPID:-?} queued$(back_lane_front_swapnote "$tgt" "${BL_FSENT[@]}")$(back_lane_sleep_note "$tgt" "${BL_FSENT[@]}")$(back_lane_pinned_note)"
    [ "${#BL_FFAIL[@]}" -eq 0 ] || back_lane_front_failnote "$tgt" "$fw"
    return 0
}
# THE FRONT HOME CATCH-UP (the header's paragraph): the rule is at home and step 3 has fired in the weekly window the fresh reading belongs to, yet a live front
# agent still stands off home (it was not live, or not a front agent, when step 3 fired). It is queued onto the home lane once per window: the state's hqueued
# (<home>|<step 3's window key f0>|<names>) holds the names already asked, so a pane the move could not close yet (a busy one, retried by the operation itself)
# is not queued again. Every other condition failing leaves nothing printed and nothing written.
# back_lane_front_home_catchup <dry 0|1> → prints a `moved:` / `would:` line when it queues (or would), `blocked:` / `notice:` as the front catch-up does
back_lane_front_home_catchup() {
    local dry=$1 home f0 rd st pct win rst q ql qw qn n late=() rc=0
    back_lane_order || return 0
    case "$SALA_BACK_LANE_THRESHOLD" in ''|*[!0-9]*) return 0;; esac
    back_lane_front_threshold || return 0
    home=${BL_ORDER[0]}
    lane_dormant "$home" && return 0
    lane_check "$home" >/dev/null 2>&1 || return 0
    rd=$(back_lane_reading "$home") || return 0
    IFS=$'\t' read -r st pct win rst <<< "$rd"
    [ "$pct" -lt "$SALA_BACK_LANE_THRESHOLD" ] || return 0
    f0=$(back_lane_get f0); back_lane_same_window "$win" "$f0" || return 0   # step 3 has not fired for this window
    q=$(back_lane_get hqueued); ql=${q%%|*}; qw=${q#*|}; qn=${qw#*|}; qw=${qw%%|*}
    [ "$q" = "$ql" ] && { qw=""; qn=""; }
    { [ "$ql" = "$home" ] && back_lane_same_window "$qw" "$f0"; } || qn=""
    back_lane_movers "$home" front || return 0
    for n in ${BL_MOVE[@]+"${BL_MOVE[@]}"}; do case ",$qn," in *",$n,"*) ;; *) late+=("$n");; esac; done
    [ "${#late[@]}" -gt 0 ] || return 0
    if [ "$dry" = 1 ]; then echo "would: front catch-up (home): sala op lane $home ${late[*]} --from sala-watch --words \"…\" (the front agent(s) the step home had not taken; a dry run writes and queues nothing)$(back_lane_sleep_note "$home" "${late[@]}")$(back_lane_pinned_note)"; return 0; fi
    back_lane_front_send "$home" "${late[@]}" || rc=$?
    case "$rc" in
        1) echo "blocked: front catch-up (home) not queued: $(printf '%s' "$BL_OPOUT" | tail -1)"; return 0;;
        2) back_lane_front_failnote "$home" "$win"; return 0;;
    esac
    back_lane_put hqueued "$home|$f0|${qn:+$qn,}$(IFS=,; echo "${BL_FSENT[*]}")"
    lane_log backlane "$home" "front catch-up (home): ${#BL_FSENT[@]} front agent(s) queued onto $home (op ${BL_OPID:-?})"
    echo "moved: front catch-up (home): ${#BL_FSENT[@]} front agent(s) the step home had not taken (${BL_FSENT[*]}) to the $(lane_shown "$home") lane, op ${BL_OPID:-?} queued$(back_lane_front_swapnote "$home" "${BL_FSENT[@]}")$(back_lane_sleep_note "$home" "${BL_FSENT[@]}")$(back_lane_pinned_note)"
    [ "${#BL_FFAIL[@]}" -eq 0 ] || back_lane_front_failnote "$home" "$win"
    return 0
}
# back_lane_spawn_lane → the lane a NEW back agent spawns on: the lane the rule has the back agents on (stdout, rc 0), the home lane included while they stand at home, so a new
# agent starts where the rule keeps the others (recorded like --lane, so the rule's later steps find it, whatever the default lane is); rc 1 when the rule is off or the
# rule's lane cannot take it (dormant, not ready), and the default lane applies as before
back_lane_spawn_lane() {
    back_lane_on || return 1; back_lane_order || return 1
    local c; c=$(back_lane_current)
    lane_dormant "$c" && return 1; lane_check "$c" >/dev/null 2>&1 || return 1
    echo "$c"
}
# back_lane_front_spawn_lane → the lane a NEW front agent spawns on while the front step is engaged (it fired in the current window and the rule has the back agents
# off home): the rule's lane (stdout, rc 0); rc 1 otherwise, or when that lane cannot take it (dormant, not ready)
back_lane_front_spawn_lane() {
    back_lane_on || return 1; back_lane_order || return 1; back_lane_front_threshold || return 1
    local c fw now; c=$(back_lane_current); [ "$c" != "${BL_ORDER[0]}" ] || return 1
    fw=$(back_lane_get front_window); [ -n "$fw" ] && [ -z "$(back_lane_get drop)" ] || return 1
    _now_r now; [ "$now" -lt "$fw" ] || return 1
    lane_dormant "$c" && return 1; lane_check "$c" >/dev/null 2>&1 || return 1
    echo "$c"
}
# THE RENAME'S MIGRATION (`sala lane --migrate [--dry-run]`; install.sh runs it too): the one-shot that rewrites the old name of the renamed
# lane (awsplatform) in what sala keeps — lanes.tsv (column 2), lane-default, lane-state.tsv (column 1) and the session registry's rows. It
# is not needed for anything to work (every reader reads the old name as the new one, every write rewrites it); it only brings the files
# to rest. Idempotent: a second run finds nothing and writes nothing. Atomic: a temp file next to each file, mv over it, under the
# file's own lock. A backup of each file it changes is kept beside it (<file>.pre-aws-platform-<time>) first. lanes.log is history and is
# left as it is (readers read the old name in it as the new one); the migration adds one `migrate` line to it.
_lane_old_count_r() {  # <var> <file> <column> → in <var>, how many lines carry the old name in that column (read with the shell's own builtins)
    local _n=0 _line _rest _k _t=$'\t'
    if [ -r "$2" ]; then
        while IFS= read -r _line || [ -n "$_line" ]; do
            _rest=$_line; _k=$3
            while [ "$_k" -gt 1 ]; do [[ $_rest == *"$_t"* ]] || { _rest=""; break; }; _rest=${_rest#*"$_t"}; _k=$((_k - 1)); done
            [ "${_rest%%"$_t"*}" = awsplatform ] && _n=$((_n + 1))
        done < "$2"
    fi
    printf -v "$1" %s "$_n"
}
_lane_migrate_file() {  # <file> <column> <stamp> → backs the file up, then rewrites the old name in that column (called under the file's lock)
    local f="$1" c="$2" t="$1.t.${BASHPID:-$$}"
    awk -F'\t' -v OFS='\t' -v c="$c" '{ if ($c == "awsplatform") $c = "aws-platform"; print }' "$f" > "$t" \
        && cp -p "$f" "$f.pre-aws-platform-$3" \
        && { chmod --reference="$f" "$t" 2>/dev/null; mv -f "$t" "$f"; } || { rm -f "$t"; echo "lanes: could not rewrite $f" >&2; return 1; }
}
lane_migrate() {  # [--dry-run] → 0; prints what it found and did
    local dry=0 stamp n total=0 rn
    [ "${1:-}" = --dry-run ] && dry=1
    printf -v stamp '%(%Y%m%dT%H%M%S)T' -1
    _lane_old_count_r n "$SALA_LANES" 2
    if [ "$n" -gt 0 ]; then total=$((total + n))
        if [ "$dry" = 1 ]; then echo "[dry-run] would rewrite $n row(s) of $SALA_LANES (awsplatform → aws-platform), keeping $SALA_LANES.pre-aws-platform-<time>"
        else _lane_locked _lane_migrate_file "$SALA_LANES" 2 "$stamp" || return 1; echo "rewrote $n row(s) of $SALA_LANES (backup: $SALA_LANES.pre-aws-platform-$stamp)"; fi
    fi
    _lane_old_count_r n "$SALA_LANE_DEFAULT_FILE" 1
    if [ "$n" -gt 0 ]; then total=$((total + n))
        if [ "$dry" = 1 ]; then echo "[dry-run] would rewrite the default lane in $SALA_LANE_DEFAULT_FILE (awsplatform → aws-platform), keeping a backup"
        else _lane_migrate_file "$SALA_LANE_DEFAULT_FILE" 1 "$stamp" || return 1; echo "rewrote the default lane in $SALA_LANE_DEFAULT_FILE (backup: $SALA_LANE_DEFAULT_FILE.pre-aws-platform-$stamp)"; fi
    fi
    _lane_old_count_r n "$SALA_LANE_STATE" 1
    if [ "$n" -gt 0 ]; then total=$((total + n))
        if [ "$dry" = 1 ]; then echo "[dry-run] would rewrite $n row(s) of $SALA_LANE_STATE (awsplatform → aws-platform), keeping a backup"
        else _lane_state_locked _lane_migrate_file "$SALA_LANE_STATE" 1 "$stamp" || return 1; echo "rewrote $n row(s) of $SALA_LANE_STATE (backup: $SALA_LANE_STATE.pre-aws-platform-$stamp)"; fi
    fi
    if sessions_on && [ -r "$SALA_SESSIONS_FILE" ]; then   # the registry: its rows copy the lane (a row nobody wrote since the rename still says the old name)
        rn=$( ( if command -v flock >/dev/null 2>&1; then flock -w 10 6 || { echo "the pane map's lock is held"; exit 1; }; fi
                sessions_py relane $([ "$dry" = 1 ] && echo --dry-run) ) 6>>"$SALA_SIDECAR.lock" 2>&1 ) \
            || { echo "⚠ the session registry's rows could not be rewritten (${rn//$'\n'/ }); every reader reads the old name as the new one meanwhile" >&2; rn=""; }
        [ -z "$rn" ] || { echo "session registry: $rn"; case "$rn" in 0\ *) ;; *) total=$((total + ${rn%% *}));; esac; }
    fi
    if [ "$total" -eq 0 ]; then echo "nothing to migrate: no file of sala's carries the old lane name awsplatform"; return 0; fi
    [ "$dry" = 1 ] || lane_log migrate - "awsplatform → aws-platform: $total record(s) rewritten"
    return 0
}
# THE DORMANT RECORD: one record per lane — active or dormant, with the reason and
# since when — so every part of sala that touches a lane reads one answer instead of finding out again. A lane is DORMANT
# when nothing can be run on it for now: the seat is gone, the login no longer reports its subscription, the API credit is used
# up. It is plain shell and python3, no Claude turn; sala's watch KEEPS it (lib/watch.sh, "THE DORMANT RECORD'S SIGNALS") and
# everything below READS it. File: lane-state.tsv beside lanes.tsv, one row per lane that ever changed state, keyed by the
# lane's id from the lane table (a new lane, bedrock later, needs nothing here; sdk is api's alias, lane_canonical):
#   lane TAB state (active|dormant) TAB reason TAB since (ISO, UTC) TAB posted (ISO of the one post this dormant episode
#   made, empty until then) TAB by (signal: kept by the watch, revived by it; hand: set with `sala lane dormant`, held until
#   `sala lane active`) TAB until (ISO, UTC: when the provider says access returns, set by a monthly usage cap; empty for every
#   other reason; a row written before the column existed has six fields and reads as empty)
# An absent row, or a missing file, is ACTIVE. Written as lanes.tsv is: one editor at a time (flock on fd 3, its own lock
# file), a temp file next to the table, mv over it; a change is one line in lanes.log (op dormant | active). While a lane is
# dormant: the web Overview card is one line and makes no usage check; spawn's picker (the CLI's list, the web form) hides
# it; `sala lane <lane> <session>` and `sala lane default <lane>` refuse to move onto it; the sessions still on it are posted
# ONCE (the watch; "posted" is that memory) and stay where they are — nothing here relaunches or moves a pane. The login
# lanes (subscription-1, subscription-2) come back by themselves (the watch's daily look at the free sign-in check); the API lane (api, sdk)
# comes back only on `sala lane active api`: no test call is ever made to find out.
SALA_LANE_STATE="$SALA_STATE_DIR/lane-state.tsv"
: "${SALA_WEB_STATE_DIR:=${XDG_STATE_HOME:-$HOME/.local/state}/sala-web}"   # sala-web's state (its saved usage answers, quota-<lane>.json), read by the watch
: "${SALA_LANE_REVIVE_EVERY:=86400}"                                       # a dormant login lane is looked at again this often
lane_state_id() { local l=${1:-}; [ "$l" = sdk ] && l=api; _lane_norm_r l "$l"; lane_known "$l" || return 1; echo "$l"; }   # <word> → the lane id the record is keyed by (sdk → api); fails for a word that is no lane
_lane_state_field_r() {  # <var> <lane> <n> → that column of the lane's row in <var> (2 state, 3 reason, 4 since, 5 posted, 6 by); empty when there is none. No fork: the first row whose key is the lane, split by parameter expansion (an empty column stays a column)
    local l=${2:-} n=$3 line rest k t=$'\t'
    printf -v "$1" %s ""
    [ "$l" = sdk ] && l=api; _lane_norm_r l "$l"; lane_known "$l" || return 0; [ -r "$SALA_LANE_STATE" ] || return 0
    while IFS= read -r line || [ -n "$line" ]; do
        k=${line%%"$t"*}; _lane_norm_r k "$k"   # a row keyed by a renamed lane's old word (awsplatform, max, team) is its row
        [ "$k" = "$l" ] || continue
        rest=$line; k=1
        while [ "$k" -lt "$n" ]; do [[ $rest == *"$t"* ]] || { rest=""; break; }; rest=${rest#*"$t"}; k=$((k + 1)); done
        printf -v "$1" %s "${rest%%"$t"*}"; return 0
    done < "$SALA_LANE_STATE"
    return 0
}
lane_state_field() {  # <lane> <n> → that column of the lane's row (2 state, 3 reason, 4 since, 5 posted, 6 by); nothing when there is none
    local _ls_v; _lane_state_field_r _ls_v "${1:-}" "$2"; printf '%s\n' "$_ls_v"
}
lane_dormant() { local _ld_v; _lane_state_field_r _ld_v "${1:-}" 2; [ "$_ld_v" = dormant ]; }   # <lane> → 0 when it is dormant (sdk is asked as api)
lane_iso() { date -u -d "@$1" '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || date -u -r "$1" '+%Y-%m-%dT%H:%M:%SZ'; }   # <epoch> → ISO, UTC
lane_iso_epoch() { date -u -d "$1" +%s 2>/dev/null || date -j -u -f '%Y-%m-%dT%H:%M:%SZ' "$1" +%s 2>/dev/null || echo 0; }   # <iso> → epoch
lane_day() {  # <iso> → "Wed Jan 7th", the day in SALA_TZ (this machine's local time when unset)
    local e w; e=$(lane_iso_epoch "$1"); _when_r w "$e" day; printf '%s\n' "$w"
}
lane_label() { local v; v=$(lane_field "${1:-}" label 2>/dev/null); echo "${v:-${1:-}}"; }   # <lane|alias> → its display name: "Ultra", "Team" (the lane's label field: SALA_LANE_<ID>_LABEL, defaults in the table above; the ONE place a display name is written)
lane_shown() { local _n; _lane_norm_r _n "${1:-}"; case "$_n" in subscription-1|subscription-2|subscription-3) lane_label "$_n";; *) printf '%s\n' "${1:-}";; esac; }   # <lane|alias|word> → how a post or a summary names the lane: the display name for a subscription lane (Ultra, Team), any other word as it came
# THE LANE NAMES (stackshot reads them; docs/stackshot-contracts.md "Lane names"): `salamander lane names [--json] [--write]`, and the
# file $SALA_STATE_DIR/lane-names.json that sala-watch's tick (and --write) keeps current. One entry per known lane: its code, its display
# name (lane_label) and its aliases (the old words SALA_LANE_RENAMED maps onto it; none → empty).
lane_aliases() {  # <code> → the old words that mean this lane, one per line
    local _p; for _p in $SALA_LANE_RENAMED; do [ "${_p#*=}" = "${1:-}" ] && echo "${_p%%=*}"; done; return 0
}
_json_str() { local s=$1; s=${s//\\/\\\\}; s=${s//\"/\\\"}; printf '"%s"' "$s"; }   # a JSON string: backslash and quote escaped (a display name is config text)
lane_names_text() {  # → "<code> TAB <display> TAB <alias,alias>", one line per known lane (the aliases column empty when none)
    local _c _a; for _c in $SALA_LANES_KNOWN; do _a=$(lane_aliases "$_c" | paste -sd, -); printf '%s\t%s\t%s\n' "$_c" "$(lane_label "$_c")" "$_a"; done
}
lane_names_json() {  # → {"lanes":[{"code":…,"display":…,"aliases":[…]},…]} on one line
    local _c _a _al _sep="" out='{"lanes":['
    for _c in $SALA_LANES_KNOWN; do
        _al=""; for _a in $(lane_aliases "$_c"); do _al+="${_al:+,}$(_json_str "$_a")"; done
        out+="$_sep{\"code\":$(_json_str "$_c"),\"display\":$(_json_str "$(lane_label "$_c")"),\"aliases\":[$_al]}"; _sep=,
    done
    printf '%s]}\n' "$out"
}
lane_names_write() {  # → writes $SALA_STATE_DIR/lane-names.json atomically (a temp file in the same folder, then mv), only when it differs; says "written" or "unchanged"
    local _f="$SALA_STATE_DIR/lane-names.json" _t; mkdir -p "$SALA_STATE_DIR" 2>/dev/null || return 1
    _t=$(mktemp "$SALA_STATE_DIR/.lane-names.XXXXXX") || return 1
    lane_names_json > "$_t" || { rm -f -- "$_t"; return 1; }
    if [ -r "$_f" ] && cmp -s "$_t" "$_f"; then rm -f -- "$_t"; echo unchanged; return 0; fi
    chmod 644 "$_t" 2>/dev/null; mv -f -- "$_t" "$_f" || { rm -f -- "$_t"; return 1; }; echo written
}
lane_dormant_until() {  # <lane> → the epoch the dormant record says access returns (its until column), nothing when it names none
    local u; u=$(lane_state_field "$1" 7); [ -n "$u" ] || return 0
    u=$(lane_iso_epoch "$u"); [ "${u:-0}" -gt 0 ] 2>/dev/null && echo "$u"
    return 0
}
lane_dormant_capped() {  # <lane> → 0 when it is dormant with a regain time still ahead (a monthly usage cap: nothing can work on it before then)
    local u; lane_dormant "$1" || return 1; u=$(lane_dormant_until "$1"); [ -n "$u" ] && [ "$u" -gt "$(date +%s)" ]
}
lane_dormant_since_words() {  # <lane> → "no seat since Wed Jan 7th" (the reason, then the day; just "since …" with no reason); with a regain time: "…, access returns Tue Dec 1st 09:00"
    local r s u w=""; r=$(lane_state_field "$1" 3); s=$(lane_state_field "$1" 4); u=$(lane_dormant_until "$1")
    if [ -n "$u" ]; then _when_r w "$u"; w=", access returns $w"; fi
    echo "${r:+$r }since $(lane_day "${s:-1970-01-01T00:00:00Z}")$w"
}
lane_dormant_words() { echo "$(lane_label "$(lane_state_id "$1")"): dormant, $(lane_dormant_since_words "$1")"; }   # <lane> → "Team: dormant, no seat since Wed Jan 7th"
# lane_dormant_refusal <lane> → 0 with the plain refusal on stdout when the lane is dormant (a move onto it is refused); 1 when it is not
lane_dormant_refusal() {
    lane_dormant "${1:-}" || return 1
    local l how; l=$(lane_state_id "$1")
    case "$(lane_state_field "$l" 6)" in signal) how="sala's watch sees it so";; *) how="set by hand";; esac
    echo "the $(lane_label "$l") lane is dormant ($(lane_dormant_since_words "$l"); $how): nothing is moved onto it. When it works again: salamander lane active $l"
    return 0
}
lane_choices() {  # → the lanes a new session or a move may pick, space-separated: SALA_LANES_KNOWN without the dormant ones
    local l o=""; for l in $SALA_LANES_KNOWN; do lane_dormant "$l" || o="$o$l "; done; echo "${o% }"
}
lane_sessions_on() {  # <lane> → the sessions recorded on it (lanes.tsv and the pane map; the default lane for those without a row), one per line
    local l s f line rc="${SALA_RC_SESSION:-}" ln sh="${SALA_SHELL_SESSION:-}"
    local -A seen=(); local -a list=()
    l=$(lane_state_id "${1:-}") || return 0
    # the union of the two files' first columns, once each, the Remote Control server's session left out; read here, not by cut | awk
    for f in "$SALA_SIDECAR" "$SALA_LANES"; do
        [ -r "$f" ] || continue
        while IFS= read -r line || [ -n "$line" ]; do
            line=${line%%$'\t'*}
            [[ $line == *[![:space:]]* ]] || continue
            [ "$line" = "$rc" ] && continue
            [ -n "$sh" ] && [ "$line" = "$sh" ] && continue   # the web UI's shell drawer
            [ -n "${seen[$line]:-}" ] && continue
            seen[$line]=1; list+=("$line")
        done < "$f" 2>/dev/null
    done
    [ ${#list[@]} -gt 0 ] || return 0
    printf '%s\n' "${list[@]}" | LC_ALL=C sort | while IFS= read -r s; do
        _lane_for_session_r ln "$s"; [ "$(lane_canonical "$ln")" = "$l" ] && echo "$s"
    done
    return 0
}
_lane_state_locked() { tsv_locked "$SALA_LANE_STATE" "lanes: the dormant record's" "$@"; }
_lane_state_put() {  # <lane> <state> <reason> <since iso> <posted iso> <by> [until iso]: replace the lane's row (the until column is written only when given)
    local f="$SALA_LANE_STATE" row="$1"$'\t'"$2"$'\t'"$3"$'\t'"$4"$'\t'"$5"$'\t'"$6"
    [ -z "${7:-}" ] || row+=$'\t'"$7"
    tsv_table "$f" put "$1" "$row" sort '{ if ($1 == "awsplatform") $1 = "aws-platform"; else if ($1 == "max") $1 = "subscription-1"; else if ($1 == "team") $1 = "subscription-2" }' \
        || { echo "lanes: could not write $f" >&2; return 1; }
}
_lane_state_clean() { printf '%s' "$1" | tr '\t\r\n' '   ' | sed 's/  */ /g; s/^ //; s/ $//'; }
_lane_dormant_set() {  # <lane> <reason> <by> <since epoch> [until epoch] → 0 set now, 3 it was dormant already (nothing changes), 1 not written
    lane_dormant "$1" && return 3
    local u=""; [ "${5:-0}" -gt 0 ] 2>/dev/null && u=$(lane_iso "$5")
    _lane_state_put "$1" dormant "$(_lane_state_clean "$2")" "$(lane_iso "$4")" "" "$3" "$u" || return 1
    lane_log dormant "$1" "active → dormant: $(_lane_state_clean "$2") (by $3${u:+, until $u})"
}
# lane_dormant_set <lane> <reason> <signal|hand> [since epoch] [until epoch] → 0 when this call made it dormant, 3 when it already was.
# <until epoch> is when the provider says access returns (a monthly usage cap, THE MONTHLY CAP in lib/watch.sh): kept in the record's
# until column, said wherever the lane's dormancy is said, and read by the watch to bring the lane back at that time
lane_dormant_set() {
    local l; l=$(lane_state_id "${1:-}") || return 1
    _lane_state_locked _lane_dormant_set "$l" "${2:-}" "${3:-hand}" "${4:-$(date +%s)}" "${5:-0}"
}
_lane_dormant_clear() {  # <lane> <why> → 0 cleared, 3 it was not dormant
    lane_dormant "$1" || return 3
    local r; r=$(lane_state_field "$1" 3)
    _lane_state_put "$1" active "" "$(lane_iso "$(date +%s)")" "" "" || return 1
    lane_log active "$1" "dormant → active: $(_lane_state_clean "$2") (was: ${r:-no reason})"
}
lane_dormant_clear() { local l; l=$(lane_state_id "${1:-}") || return 1; _lane_state_locked _lane_dormant_clear "$l" "${2:-set by hand}"; }   # <lane> [why] → 0 cleared, 3 it was not dormant
_lane_dormant_claim() {  # <lane> → 0 when this call claimed the dormant episode's one post, 3 when it was posted already (or the lane is not dormant)
    lane_dormant "$1" || return 3
    [ -z "$(lane_state_field "$1" 5)" ] || return 3
    _lane_state_put "$1" dormant "$(lane_state_field "$1" 3)" "$(lane_state_field "$1" 4)" "$(lane_iso "$(date +%s)")" "$(lane_state_field "$1" 6)" "$(lane_state_field "$1" 7)"
}
lane_dormant_claim_post() { local l; l=$(lane_state_id "${1:-}") || return 1; _lane_state_locked _lane_dormant_claim "$l"; }   # <lane>
# THE LIMITS' NAMES (the limit watch, lib/watch.sh; here since the rescue reads them too), one phrase per sentence a limit
# appears in ("stopped by the API credit used up" did not read). The lane/kind pairing is
# structural, as in the watch's scan (its API_KINDS is the same list): an API kind (rate, credit, workspace: the api lane's
# own) is always "API …", whatever lane is named — a login lane has no credit, so "Ultra credit" cannot be printed; a login
# kind (the weekly and 5-hour limits) carries the login of its lane (subscription-1 → its display name, Ultra; subscription-2 → Team) and no login on
# the api lane, on the unnamed login lane ("login") or with no lane (a headless run): "weekly limit".
# lw_limit <lane> <limit> → the name: "Ultra weekly limit", "Team 5-hour limit", "Ultra Opus weekly limit", "API rate limit",
# "API credit ran out", "API workspace spending limit" (the stop headline's list, and the watch's frames)
lw_limit() {
    local who what m
    case "$2" in rate|credit|workspace|monthly) who=API;; *) case "$(lane_norm "$1")" in subscription-1|subscription-2|subscription-3) who=$(lane_label "$1");; ''|-|api|sdk|login) who="";; *) who=$(lane_norm "$1");; esac;; esac
    case "$2" in
        rate) what="rate limit";; credit) what="credit ran out";; workspace) what="workspace spending limit";; monthly) what="monthly usage cap";;
        seven_day) what="weekly limit";; five_hour) what="5-hour limit";;
        seven_day_*|five_hour_*) m=${2#*_*_}; _u0=${m:0:1}; m="${_u0^^}${m:1}"
            case "$2" in seven_day_*) what="$m weekly limit";; *) what="$m 5-hour limit";; esac ;;
        *) what="$(printf '%s' "$2" | tr _ ' ') limit";;
    esac
    echo "${who:+$who }$what"
}
# IS A LANE OUT? A session runs on a lane; when that lane's usage is out or its
# account is dead the session cannot act. "Out" needs a test, and sala has three cheap, honest readings of its own: it
# asks no model and makes no request (the lane fallback uses them to pick a lane that works).
#   1. lane_check: the lane cannot launch at all (no key file, a directory not signed in) — out.
#   2. the sign-in watch's state (SALA_SIGNIN_STATE, lib/watch.sh "SIGN-IN WATCH"): the lane's last look was WRONG (not
#      signed in, another account, the key refused) — out. The sdk lane is the api key's: judged by the api line.
#   3. the limit watch's state (SALA_LIMIT_STATE, lib/watch.sh): a pane stopped on this lane by a limit. The named
#      session's own pane stopped on it is decisive, whatever the limit; another pane's stop is decisive only for a lane-wide limit
#      (weekly, 5-hour, credit, workspace, rate), since one model's limit (seven_day_opus) stops only that model's panes.
# lane_out <lane> [<session>] → 0 with the reasons on stdout (one per line) when any reading says the lane is out; 1 and
# nothing when none does (the lane looks fine to sala). A watch that has not looked, or whose
# state is unreadable, says nothing — an absent reading is not "fine", it is nothing, and the caller's words say so.
_signin_get() {  # <lane> <field> → the sign-in state's value for "<lane>.<field>", else the one under the lane's old word (max.seen, team.since: a state written before the rename); nothing when neither is there
    local _v _o; _v=$(awk -F= -v k="$1.$2" '$1==k {print substr($0, length(k)+2); exit}' "$SALA_SIGNIN_STATE" 2>/dev/null)
    if [ -z "$_v" ]; then _lane_varid_old_r _o "$1"; [ -z "$_o" ] || _v=$(awk -F= -v k="${_o,,}.$2" '$1==k {print substr($0, length(k)+2); exit}' "$SALA_SIGNIN_STATE" 2>/dev/null); fi
    printf '%s' "$_v"
}
lane_out() {
    local lane sess="${2:-}" key seen since why out=1; lane=$(lane_norm "${1:-}")
    why=$(lane_check "$lane") || { echo "$why"; out=0; }
    if lane_dormant "$lane"; then echo "the $(lane_label "$(lane_state_id "$lane")") lane is dormant: $(lane_dormant_since_words "$lane")"; out=0; fi   # the dormant record
    key=$lane; [ "$lane" = sdk ] && key=api
    seen=$(_signin_get "$key" seen)
    case "$seen" in "wrong: "*)
        since=$(_signin_get "$key" since)
        echo "the sign-in watch sees the $(lane_shown "$lane") lane ${seen#wrong: }$([ -n "$since" ] && echo " since $(local_human "$since")")"; out=0;; esac
    if [ -r "$SALA_LIMIT_STATE" ]; then
        while IFS=$'\t' read -r n names lim since reset; do
            [ -n "$n" ] || continue
            if [ "$names" = "$sess" ] && [ -n "$sess" ]; then echo "the limit watch has $sess stopped on it: $(lw_limit "$lane" "$lim") since $(local_human "$since")$([ "${reset:-0}" -gt 0 ] 2>/dev/null && echo ", it says it resets $(local_human "$reset")")"
            else echo "the limit watch has $(plural "$n" pane) stopped on it ($names): $(lw_limit "$lane" "$lim") since $(local_human "$since")$([ "${reset:-0}" -gt 0 ] 2>/dev/null && echo ", it says it resets $(local_human "$reset")")"; fi
            out=0
        done < <(LANE="$key" SESS="$sess" python3 -c '
import json, os, sys
try: panes = json.load(open(sys.argv[1])).get("panes") or {}
except Exception: sys.exit()
lane, sess = os.environ["LANE"], os.environ["SESS"]
ren = {"awsplatform": "aws-platform", "max": "subscription-1", "team": "subscription-2"}   # a stop recorded before a lane was renamed names the old word
mine = [p for p in panes.values() if isinstance(p, dict) and ren.get(p.get("lane"), p.get("lane")) == lane]
own = [p for p in mine if sess and p.get("s") == sess]
wide = [p for p in mine if not str(p.get("lim", "")).startswith(("seven_day_", "five_hour_"))]   # a lane-wide limit, not one model'"'"'s
for group in (own, wide):
    if not group: continue
    first = min(group, key=lambda p: int(p.get("since") or 0))
    names = sess if group is own else ", ".join(sorted(str(p.get("s") or "?") for p in group)[:5]) + (" …" if len(group) > 5 else "")
    print("%d\t%s\t%s\t%d\t%d" % (len(group), names, first.get("lim") or "usage", int(first.get("since") or 0), int(first.get("reset") or 0)))
    break' "$SALA_LIMIT_STATE" 2>/dev/null)
    fi
    return $out
}

# ── models ────────────────────────────────────────────────────────────────────
# A session's MODEL and EFFORT, recorded (Wed Oct 14th 2026, asked by the project's coordinator session: move one session to sonnet at
# medium effort, and have every relaunch keep it). Until now a relaunch took both from the conversation's own transcript
# (_resume_flags_for_uuid above: the newest real turn's family, the prevailing effort), so a pane could be moved only by
# typing /model into it, and a skill's or a hand's /model decided what the next relaunch came back on. The record wins
# over the transcript; a session without one is relaunched as before. STATE, beside the lanes and shaped like them:
# models.tsv, one "<tmux session>\t<model>\t<effort or ->" row per session with a model of its own ("-": no effort of its
# own, the transcript's is kept), and models.log, one line per change (time, op, session, old → new, who). The model is
# a family alias or a full model id (model_valid), passed to `claude --model` as it is; the effort is one of the levels
# `claude --effort` takes (SALA_EFFORTS_KNOWN; `claude --help`, and spawn's own check). `sala model` (lib/model.sh) is the
# verb: it records and relaunches; rename moves the row, retire drops it; nothing here relaunches by itself.
SALA_MODELS="$SALA_STATE_DIR/models.tsv"; SALA_MODEL_LOG="$SALA_STATE_DIR/models.log"
SALA_MODEL_FAMILIES="opus sonnet haiku fable"
SALA_EFFORTS_KNOWN="low medium high xhigh max"
effort_known() { case " $SALA_EFFORTS_KNOWN " in *" ${1:-} "*) return 0;; esac; return 1; }   # <word> → 0 when claude --effort takes it
# model_valid <word> → 0 for a family alias (opus · sonnet · haiku · fable) or a full model id (claude-…, lowercase letters,
# digits, dots and dashes). The id is typed unquoted onto a shell launch line, so nothing a shell would read otherwise gets
# in: a suffix such as "[1m]" is a glob to the pane's shell and is refused (spawn's --model check is the same character set).
model_valid() {
    case " $SALA_MODEL_FAMILIES " in *" ${1:-} "*) [ -n "${1:-}" ] && return 0;; esac
    case "${1:-}" in claude-*) case "${1#claude-}" in ''|*[!a-z0-9.-]*) return 1;; esac; return 0;; esac
    return 1
}
# model_batch_shape <args…> → 0 when the arguments (flags already taken out) are the BATCH shape `<model> <session>…` (
# a batch of model changes wakes the asking agent once, not once per session), 1 when they are the single-session shape
# `<session> <model>` or `<session> --clear` that is older. THE RULE: the first word is a model (model_valid: opus, sonnet,
# haiku, fable, or claude-…) → batch. Two cases keep the old shape: the second word is --clear (`opus --clear` is a session
# named opus), and a first word that is a claude-… id naming a LIVE tmux session while the second word is a model too (a session
# called claude-foo, asked `claude-foo opus`; a family alias is never read as a session name, so a session literally named
# opus, sonnet, haiku or fable is addressed only by `--clear` or inside a batch).
model_batch_shape() {
    model_valid "${1:-}" || return 1
    [ "${2:-}" = --clear ] && return 1
    case " $SALA_MODEL_FAMILIES " in *" $1 "*) return 0;; esac
    if model_valid "${2:-}" && tmux has-session -t "=$1" 2>/dev/null; then return 1; fi
    return 0
}
model_row() { local _m _e; [ -n "${1:-}" ] && [ -r "$SALA_MODELS" ] || return 0; _tsv_row_r _m "$SALA_MODELS" "$1"; [ -n "$_m" ] || return 0; _tsv_col_r _e "$SALA_MODELS" "$1" 3; _tsv_col_r _m "$SALA_MODELS" "$1" 2; printf '%s\t%s\n' "$_m" "$_e"; }   # <session> → "<model>\t<effort or ->", or nothing
model_log() { mkdir -p "$SALA_STATE_DIR" 2>/dev/null; { printf '%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$1" "$2" "$3" "${SALA_LEDGER_CALLER:-$(lock_who 2>/dev/null)}" >> "$SALA_MODEL_LOG"; } 2>/dev/null || true; }
# the writes as the lanes' (one editor at a time on fd 3, a temp file next to the table, mv): a lock file of its own
_model_locked() { tsv_locked "$SALA_MODELS" "models: the table's" "$@"; }
_model_put() {  # <session> <model> <effort or ->
    local f="$SALA_MODELS" old new; old=$(model_row "$1"); new=$(printf '%s\t%s' "$2" "$3")
    [ "$old" = "$new" ] && return 0
    tsv_table "$f" put "$1" "$1"$'\t'"$2"$'\t'"$3" sort || { echo "models: could not write $f" >&2; return 1; }
    model_log set "$1" "$(printf '%s' "${old:-(transcript)}" | tr '\t' /) → $2/$3"
}
_model_del() {  # <session>
    local old; old=$(model_row "$1"); [ -n "$old" ] || return 0
    tsv_table "$SALA_MODELS" del "$1" || return 1
    model_log drop "$1" "$(printf '%s' "$old" | tr '\t' /) → (transcript)"
}
_model_mv() { local r; r=$(model_row "$1"); [ -n "$r" ] || return 0; _model_del "$1" && _model_put "$2" "$(cut -f1 <<< "$r")" "$(cut -f2 <<< "$r")"; }   # <old> <new>
model_write() {  # <session> <model> [effort] → the row (no effort, or "-": the transcript's effort is kept)
    local e="${3:--}"; model_valid "${2:-}" || return 1; [ "$e" = - ] || effort_known "$e" || return 1
    _model_locked _model_put "$1" "$2" "$e" || return $?
    sessions_set "$1" "model=$2" "effort=$([ "$e" = - ] || echo "$e")"
}
model_drop() { [ -r "$SALA_MODELS" ] || return 0; _model_locked _model_del "$1" || return $?; sessions_set "$1" model= effort=; }         # <session> — retire, sala model --clear
model_rename() { [ -r "$SALA_MODELS" ] || return 0; _model_locked _model_mv "$1" "$2"; }   # <old> <new> — rename

# COMPACT WINDOW (a different size for different types of agent, depending on their
# nature of work). Background agents compact at 200k tokens through the project settings of a shared role directory; the
# maintenance agents that share that directory compact earlier, and a shared settings file cannot say it per session, so it
# comes from here: compact.tsv, one "<tmux session>\t<tokens>" row per session with a window of its own (STATE, beside
# models.tsv; install.sh seeds it from contrib/compact.tsv when absent, then it is edited by hand), put on the pane's launch
# line as `claude --autocompact <tokens>`. CLI 2.1.312 takes "auto, or 100k-1M tokens" and refuses anything else at start, so
# a bad value must never be typed (it would leave the pane at a shell). No row, or a row that is not a whole number from
# 100000 to 1000000 (hand-edited), is no flag: the project setting applies, as models.tsv ignores a bad value. Only a pane's
# launch line carries it (resume_cmd, spawn): not the sdk lane's pane program, not a one-shot `claude -p`.
SALA_COMPACT="$SALA_STATE_DIR/compact.tsv"
compact_valid() { [[ ${1:-} =~ ^[1-9][0-9]{5,6}$ ]] && [ "$1" -ge 100000 ] && [ "$1" -le 1000000 ]; }   # <tokens> → 0 when `claude --autocompact` takes it
compact_tokens_r() {  # <var> <session> → the session's window in <var>, or "" (no row, a bad one, no file)
    printf -v "$1" %s ""; [ -n "${2:-}" ] && [ -r "$SALA_COMPACT" ] || return 0
    local _c; _tsv_col_r _c "$SALA_COMPACT" "$2" 2; compact_valid "$_c" && printf -v "$1" %s "$_c"; return 0
}

# THE STATE KEYED BY A SESSION'S NAME FOLLOWS A RENAME (lib/rename.sh step 3). Each helper takes <old> <new>, moves what it finds under the old name
# to the new one through a temp file next to the table and mv, under the lock its writers take, and does nothing for a missing file or a missing key
# (so a retry of the same rename changes nothing). rc 1: could not write or the lock was held; the caller says so and the rename goes on.
_rename_locked() {  # <lock file> <command…> → the command under flock on that file (30 s), run bare where there is no flock
    local lock=$1; shift; mkdir -p "${lock%/*}" 2>/dev/null
    command -v flock >/dev/null 2>&1 || { "$@"; return; }
    ( flock -w 30 3 || exit 1; "$@" ) 3>>"$lock"
}
# compact.tsv rows are "<session>\t<tokens>"; NEW's own row, if any, gives way to OLD's
_compact_mv() {
    awk -F'\t' -v o="$1" '$1==o {f=1} END {exit !f}' "$SALA_COMPACT" || return 0
    tsv_table "$SALA_COMPACT" mv "$1" "$2"
}
compact_rename() { [ -r "$SALA_COMPACT" ] || return 0; _rename_locked "$SALA_COMPACT.lock" _compact_mv "$1" "$2"; }   # <old> <new>
# key=value state files (the watch's salamander-watch.state, stuck.state): a key is "<prefix>.<name made safe by _key_r>", with ".<field>" after it
# for the stuck state. _kv_rekey <file> <old> <new> <prefix>… moves every key of those prefixes for OLD to NEW (values kept; a ".sess" value is a
# session name, so it becomes NEW); NEW's own keys of a prefix OLD has keys under give way; nothing is touched when OLD has none.
_kv_rekey() {
    local f=$1 o n nn=$3 t="$1.rk.${BASHPID:-$$}"; _key_r o "$2"; _key_r n "$3"; shift 3
    [ "$o" != "$n" ] && [ -r "$f" ] || return 0
    KVR_NEWNAME=$nn awk -v o="$o" -v n="$n" -v ps="$*" '
        function field(k, p,   b) { b = p "." o; if (k == b || index(k, b ".") == 1) return b; return "" }
        function nfield(k, p,   b) { b = p "." n; return (k == b || index(k, b ".") == 1) }
        BEGIN { np = split(ps, P, " ") }
        { i = index($0, "="); k = (i ? substr($0, 1, i - 1) : $0) }
        NR == FNR { for (j = 1; j <= np; j++) if (field(k, P[j]) != "") hit[P[j]] = 1; next }
        { for (j = 1; j <= np; j++) { p = P[j]; if (!(p in hit)) continue
              if (nfield(k, p)) next
              b = field(k, p); if (b != "") { nk = p "." n substr(k, length(b) + 1); v = (i ? substr($0, i + 1) : "")
                  if (k ~ /\.sess$/) v = ENVIRON["KVR_NEWNAME"]; moved[++m] = nk "=" v; next } }
          print }
        END { for (j = 1; j <= m; j++) print moved[j] }' "$f" "$f" > "$t" || { rm -f "$t"; return 1; }
    if cmp -s "$t" "$f"; then rm -f "$t"; else mv -f "$t" "$f" || { rm -f "$t"; return 1; }; fi
}
# the watch state: wrap.<k> and wrapwhy.<k> belong to the wrap-up step (its lock), wakefail.<k> and wakeunknown.<k> to the wake step (the sleep lock)
watch_state_rename() {  # <old> <new>
    local f="$SALA_LOG_DIR/salamander-watch.state" rc=0; [ -r "$f" ] || return 0
    _rename_locked "$SALA_LOG_DIR/salamander-wrapup.lock" _kv_rekey "$f" "$1" "$2" wrap wrapwhy || rc=1
    _rename_locked "$SALA_LOG_DIR/salamander-sleep.lock" _kv_rekey "$f" "$1" "$2" wakefail wakeunknown || rc=1
    return $rc
}
# stuck.state: every field of s.<k> (hash, since, posted, tries, row, pane, sess, …)
stuck_state_rename() {  # <old> <new>
    local f="$SALA_STATE_DIR/stuck.state"; alert_job_rename "$1" "$2"; [ -r "$f" ] || return 0
    _rename_locked "$f.lock" _kv_rekey "$f" "$1" "$2" s
}
# salamander-deferred.tsv rows start with the tmux session name; NEW's own row, if any, gives way to OLD's
_deferred_mv() {
    local t="$SALA_DEFERRED.t.${BASHPID:-$$}"
    awk -F'\t' -v o="$1" '$1==o {f=1} END {exit !f}' "$SALA_DEFERRED" || return 0
    awk -F'\t' -v OFS='\t' -v o="$1" -v n="$2" '$1==n {next} $1==o {$1=n} {print}' "$SALA_DEFERRED" > "$t" && mv -f "$t" "$SALA_DEFERRED" || { rm -f "$t"; return 1; }
}
deferred_rename() { [ -r "$SALA_DEFERRED" ] || return 0; _rename_locked "$SALA_DEFERRED.lock" _deferred_mv "$1" "$2"; }   # <old> <new>
# salamander-inbox-holds.tsv rows are "<epoch>\t<conversation uuid>\t<session>": the row of the renamed conversation takes the new name (the hold itself is keyed by the uuid)
_inbox_ledger_mv() {
    local t="$SALA_INBOX_LEDGER.t.${BASHPID:-$$}"
    awk -F'\t' -v u="$3" -v o="$1" '$2==u && $3==o {f=1} END {exit !f}' "$SALA_INBOX_LEDGER" || return 0
    awk -F'\t' -v OFS='\t' -v u="$3" -v o="$1" -v n="$2" '$2==u && $3==o {$3=n} {print}' "$SALA_INBOX_LEDGER" > "$t" && mv -f "$t" "$SALA_INBOX_LEDGER" || { rm -f "$t"; return 1; }
}
inbox_ledger_rename() { [ -r "$SALA_INBOX_LEDGER" ] || return 0; _rename_locked "$SALA_INBOX_LEDGER.lock" _inbox_ledger_mv "$1" "$2" "$3"; }   # <old> <new> <conversation uuid>
# the recycle sets (sets/<id>): the lines that name a session, out=, later= and back=, say the new name; a line NEW already has stays one line.
# So do the scope lines of a `revive --only` list (scope=only.<names>, fscope=<names>: a comma list, the one name swapped in it), and the set's pointer file
# (sets/current.<scope>, _set_scope_file) moves to the new scope's file name; where NEW's scope already has a pointer, the newer set stays
_sets_swap() {  # <old> <new> → stdin with the name swapped on a set's lines, on stdout
    awk -v o="$1" -v n="$2" 'BEGIN { split("out later back", P, " ") }
        function swaplist(s,   a, m, i, r, seen) { if (index("," s ",", "," o ",") == 0) return s
            m = split(s, a, ","); r = ""
            for (i = 1; i <= m; i++) { if (a[i] == o) a[i] = n; if (a[i] in seen) continue; seen[a[i]] = 1; r = r (r == "" ? "" : ",") a[i] }
            return r }
        { for (i = 1; i in P; i++) if ($0 == P[i] "=" o) $0 = P[i] "=" n
          if ($0 ~ /^scope=only\./) $0 = "scope=only." swaplist(substr($0, 12))
          else if ($0 ~ /^fscope=/) $0 = "fscope=" swaplist(substr($0, 8))
          if ($0 ~ /^(out|later|back)=/) { if ($0 in S) next; S[$0] = 1 }
          print }'
}
_sets_mv() {
    local f t o="$1" n="$2" eo os ns ps pd; eo=$(printf '%s' "$o" | sed 's/[][\.*^$/+?(){}|]/\\&/g')
    for f in "$SALA_SET_DIR"/*; do
        [ -f "$f" ] && ! [[ ${f##*/} == .* || ${f##*/} == *.t.* || ${f##*/} == current.* ]] || continue
        grep -qE "^((out|later|back)=$eo|scope=only\.([^,]*,)*$eo(,.*)?|fscope=([^,]*,)*$eo(,.*)?)\$" "$f" || continue
        os=$(sed -n 's/^scope=//p' "$f" | head -1)
        t="$f.t.${BASHPID:-$$}"
        _sets_swap "$o" "$n" < "$f" > "$t" && mv -f "$t" "$f" || { rm -f "$t"; return 1; }
        ns=$(sed -n 's/^scope=//p' "$f" | head -1)
        [ "$os" != "$ns" ] && [ -n "$os" ] || continue
        ps=$(_set_scope_file "$os"); pd=$(_set_scope_file "$ns"); [ -f "$ps" ] || continue
        if [ -f "$pd" ] && [ "$(sed 's/-.*//' "$pd" | head -1)" -ge "$(sed 's/-.*//' "$ps" | head -1)" ] 2>/dev/null; then rm -f "$ps"
        else t="$pd.t.${BASHPID:-$$}"; _sets_swap "$o" "$n" < "$ps" > "$t" && mv -f "$t" "$pd" && rm -f "$ps" || { rm -f "$t"; return 1; }; fi
    done
}
sets_rename() { [ -d "$SALA_SET_DIR" ] || return 0; _rename_locked "$SALA_SET_DIR/.lock" _sets_mv "$1" "$2"; }   # <old> <new>
# an auto engineer's marker (auto/<name>, and the retire door's .try-<name> clock beside it; lib/op.sh, THE AUTO SPAWN DOOR) is valid only while its name= line is its file's name, so the
# file moves and its name= and autoretire= lines say the new name (its tmuxid= is the tmux session's own id: it stands, and the retire door still knows the session). Under the door's lock (auto/.lock)
_auto_mv() {  # <dir> <old> <new>
    local d=$1 o=$2 n=$3 t="$1/.$3.t.${BASHPID:-$$}"
    if [ -f "$d/$o" ]; then
        awk -v o="$o" -v n="$n" '$0 == "name=" o || $0 == "autoretire=" o { sub(/=.*/, "=" n) } {print}' "$d/$o" > "$t" && mv -f "$t" "$d/$n" && rm -f "$d/$o" || { rm -f "$t"; return 1; }
    fi
    [ ! -f "$d/.try-$o" ] || mv -f "$d/.try-$o" "$d/.try-$n" || return 1
}
auto_rename() {  # <old> <new>
    local d="${SALA_AUTO_DIR:-$SALA_STATE_DIR/auto}"; [ -f "$d/$1" ] || [ -f "$d/.try-$1" ] || return 0
    _rename_locked "$d/.lock" _auto_mv "$d" "$1" "$2"
}
# a side session's generated mandate (mandates/side-<name>.md, lib/spawn.sh) moves to the new name, and the name in its text (the heading, "You are `<name>`") with it
mandate_rename() {  # <old> <new>
    local d="${SALA_MANDATE_DIR:-$SALA_STATE_DIR/mandates}" t eo; [ "$1" != "$2" ] && [ -f "$d/side-$1.md" ] || return 0
    t="$d/.side-$2.md.t.${BASHPID:-$$}"; eo=$(printf '%s' "$1" | sed 's/[][\.*^$/+?(){}|]/\\&/g')
    sed -E -e "s/(^|[^A-Za-z0-9_-])$eo([^A-Za-z0-9_-]|\$)/\\1$2\\2/g" -e "s/(^|[^A-Za-z0-9_-])$eo([^A-Za-z0-9_-]|\$)/\\1$2\\2/g" "$d/side-$1.md" > "$t" && mv -f "$t" "$d/side-$2.md" && rm -f "$d/side-$1.md" || { rm -f "$t"; return 1; }
}
# a picture placed by hand for the chat session (avatars/<name>.<ext> beside the config) follows a rename; a file already under the new name is left as it
# is (rc 1). What the web page set itself is kept under the registry id (web/src/sala_web/profile.py), which a rename keeps: nothing of it moves
avatar_rename() {  # <old> <new>
    local d f to rc=0; d=$(dirname "$SALA_CONFIG"); [ "$1" != "$2" ] || return 0
    for f in "$d/avatars/$1".{svg,png,webp,jpg}; do
        [ -f "$f" ] || continue
        to="${f%/*}/$2.${f##*.}"
        if [ -e "$to" ]; then rc=1; else mv "$f" "$to" || rc=1; fi
    done
    return $rc
}
# stackshot's anchor-hub holds (held-msg.txt, held-hub.txt: one held key per line, the session's name among them, inbox_hold above): the key moves to the new name, under the hold ledger's lock
_held_mv() {  # <old> <new>
    local f t
    for f in "$SALA_INBOX_HOLD_DIR/held-msg.txt" "$SALA_INBOX_HOLD_DIR/held-hub.txt"; do
        grep -qxF -- "$1" "$f" 2>/dev/null || continue
        t="$f.sala.${BASHPID:-$$}.$RANDOM"
        awk -v o="$1" -v n="$2" '$0 == o { $0 = n } !($0 in S) { S[$0] = 1; print }' "$f" > "$t" && mv -f "$t" "$f" || { rm -f "$t"; return 1; }
    done
}
# held_rename <old> <new> → 0 done · 1 not done on some board (lib/rename.sh says so). The own board's files are moved above (when this box has them); a hold made through the client (server mode: every board; files
# mode: the other boards) moves with it, keeping the time it had left (lib/inboxhold.py rename / rename-others). A machine with one board and the files only does nothing more.
held_rename() {
    local m rc=0; inbox_mode_r m
    if [ -d "$SALA_INBOX_HOLD_DIR" ]; then _rename_locked "$SALA_INBOX_LEDGER.lock" _held_mv "$1" "$2" || rc=1; fi
    if [ "$m" = server ]; then _inbox_call rename "$1" "$2"
    elif inbox_has_others; then _inbox_call rename-others "$1" "$2"
    else return $rc; fi
    case $? in 0) ;; 3) [ "$m" = server ] && [ -d "$SALA_INBOX_HOLD_DIR" ] || rc=1 ;; *) rc=1 ;; esac   # an older server has no api hold to move: the files, when this box has them
    return $rc
}   # <old> <new>
# a side session's record (<name>.side, and the write-up marker <name>.done) follows a rename to another side name, or a --sync one; its name= line says the new name,
# and its mandate= line the moved mandate file (mandate_rename)
rename_side_move() {  # <old> <new>
    local o n t d="${SALA_MANDATE_DIR:-$SALA_STATE_DIR/mandates}"; o=$(side_file "$1") n=$(side_file "$2"); [ "$1" != "$2" ] && [ -f "$o" ] || return 0
    t="$n.t.${BASHPID:-$$}"
    awk -v n="$2" -v om="mandate=$d/side-$1.md" -v nm="mandate=$d/side-$2.md" 'BEGIN{FS=OFS="="} $1=="name" {print "name=" n; next} $0 == om {print nm; next} {print}' "$o" > "$t" && mv -f "$t" "$n" && rm -f "$o" || { rm -f "$t"; return 1; }
    [ ! -f "$(side_done_file "$1")" ] || mv -f "$(side_done_file "$1")" "$(side_done_file "$2")"
}

# THE IN-PLACE SWITCH (lib/model.sh): an idle pane with an empty input box is
# moved onto a recorded model and effort by typing `/model <value>` and `/effort <level>` into its composer, so its
# conversation process keeps running; a relaunch is the fallback. Claude Code saves every such command as the lane's DEFAULT
# (settings.json: the top-level `model`, `modelSettings.<model id>.effortLevel`), which would move every later session onto
# it, so the keys are snapshotted before the first keystroke and put back after (model_settings_snapshot / _restore).
# SALA_MODEL_INPLACE=off turns the whole thing off (the switch relaunches, as before the change; tests/lib.sh sets it for
# every suite but tests/modelinplace.sh). SALA_MODEL_INPLACE_WAIT: seconds a typed command may take to show its "Set …" line.
# SALA_MODEL_INPLACE_SETTLE: seconds the CLI is given to finish its own settings write before the keys are put back (and
# again before they are checked a second time). SALA_MODEL_INPLACE_ASKER_WAIT: seconds the queue's runner waits for the ASKING
# session to end the turn that queued the switch, before it relaunches that pane instead. model-inplace.tsv remembers what a live claude was switched to, since its
# command line (--model, --effort) no longer says: "<pid>\t<conversation id>\t<model>\t<effort or ->".
: "${SALA_MODEL_INPLACE:=on}" "${SALA_MODEL_INPLACE_WAIT:=20}" "${SALA_MODEL_INPLACE_SETTLE:=1}" "${SALA_MODEL_INPLACE_ASKER_WAIT:=90}"
SALA_MODEL_INPLACE_STATE="$SALA_STATE_DIR/model-inplace.tsv"
inplace_get() {  # <claude-pid> → "<model>\t<effort or ->" the live process was switched to in place, or nothing (a row of another conversation under a reused pid is no row)
    [ -n "${1:-}" ] && [ -r "$SALA_MODEL_INPLACE_STATE" ] || return 0
    local sid line r t=$'\t'; registry_field_r sid "$1" sessionId 2>/dev/null || sid=""
    { while IFS= read -r line || [ -n "$line" ]; do   # the awk of old, by expansion (a tab IFS would swallow an empty uuid field)
          [ "${line%%"$t"*}" = "$1" ] || continue
          [[ $line == *"$t"* ]] && r=${line#*"$t"} || r=""
          [ "${r%%"$t"*}" = "$sid" ] || continue
          [[ $r == *"$t"* ]] && r=${r#*"$t"} || r=""
          line=${r%%"$t"*}; [[ $r == *"$t"* ]] && r=${r#*"$t"} || r=""
          printf '%s\t%s\n' "$line" "${r%%"$t"*}"; return 0
      done < "$SALA_MODEL_INPLACE_STATE"; } 2>/dev/null
    return 0
}
inplace_put() {  # <claude-pid> <model> <effort or -> — one row per live pid; rows of dead processes dropped (called under the recycle lock)
    local f="$SALA_MODEL_INPLACE_STATE" t="$SALA_MODEL_INPLACE_STATE.t.$$" sid p u m e
    sid=$(registry_field "$1" sessionId 2>/dev/null); mkdir -p "$SALA_STATE_DIR" 2>/dev/null
    { [ -r "$f" ] && while IFS=$'\t' read -r p u m e; do [ "$p" != "$1" ] && kill -0 "$p" 2>/dev/null && printf '%s\t%s\t%s\t%s\n' "$p" "$u" "$m" "$e"; done < "$f"
      printf '%s\t%s\t%s\t%s\n' "$1" "$sid" "$2" "$3"; } > "$t" && mv -f "$t" "$f" || { rm -f "$t"; return 1; }
}
model_config_dir() {  # <claude-pid> <session> → the config directory that claude reads settings.json from: its own CLAUDE_CONFIG_DIR, else its lane's (subscription-2), else ~/.claude
    local e="/proc/${1:-0}/environ" d=""
    if [ -r "$e" ]; then local w; _nul_read "$e"; for w in ${_NUL[@]+"${_NUL[@]}"}; do [[ $w == CLAUDE_CONFIG_DIR=* ]] && { d=${w#CLAUDE_CONFIG_DIR=}; break; }; done; fi
    if [ -z "$d" ]; then
        if [ -r "$e" ]; then d="$HOME/.claude"
        else d=$(lane_config_dir "$(lane_for_session "${2:-}")"); d=${d:-$HOME/.claude}; fi
    fi
    printf '%s\n' "$d"
}
# model_settings_snapshot <settings.json> <snapshot file> → 0 written; 3 the file exists but is not a JSON object (nothing may be
# restored into it: refuse to switch in place). The snapshot: whether the file existed, the top-level `model` (present?, value),
# and every `modelSettings.<id>.effortLevel` (and which ids the object held at all). A file that does not exist is a snapshot of nothing.
# model_settings_restore <settings.json> <snapshot file> → compare-and-restore: puts `model` and each `effortLevel` back to the
# snapshot ONLY where the file's current value differs, re-reading the file now so a key somebody else changed meanwhile is kept
# as it is; nothing differs → no write at all ("unchanged"). The write is atomic (a temp file in the same directory, fsync, the
# original's mode, rename over the real path), keeps the file's indentation and trailing newline, and never touches another key.
# Exit 0 (one line on stdout: "unchanged" · "restored: …" · "removed: …" · "file gone"), 3 unreadable file, 4 write failed (the file untouched).
model_settings_snapshot() { _model_settings_py snap "$1" "$2"; }
model_settings_restore()  { _model_settings_py restore "$1" "$2"; }
_model_settings_py() {
    python3 - "$@" <<'PYSET'
import json, os, stat, sys, tempfile
mode, path, snapf = sys.argv[1:4]
MISSING = object()
def load(p):
    try:
        with open(p, encoding="utf-8") as f: raw = f.read()
    except FileNotFoundError:
        return None, ""
    obj = json.loads(raw)
    if not isinstance(obj, dict): raise ValueError("not an object")
    return obj, raw
def efforts(d):
    ms = d.get("modelSettings"); out = {}
    if isinstance(ms, dict):
        for k, v in ms.items():
            if isinstance(v, dict) and "effortLevel" in v: out[k] = v["effortLevel"]
    return out
def ms_ids(d):
    ms = d.get("modelSettings"); return sorted(ms) if isinstance(ms, dict) else []
try:
    cur, raw = load(path)
except Exception as e:
    print("unreadable: %s" % e); sys.exit(3)
if mode == "snap":
    d = cur or {}
    snap = {"exists": cur is not None, "has_model": "model" in d, "model": d.get("model"), "has_ms": "modelSettings" in d,
            "ids": ms_ids(d), "efforts": efforts(d)}
    with open(snapf, "w", encoding="utf-8") as f: json.dump(snap, f)
    sys.exit(0)
snap = json.load(open(snapf, encoding="utf-8"))
if cur is None:
    print("file gone"); sys.exit(0)
changed = []
if ("model" in cur) != snap["has_model"] or (snap["has_model"] and cur.get("model") != snap["model"]):
    if snap["has_model"]: cur["model"] = snap["model"]
    else: cur.pop("model", None)
    changed.append("model")
now = efforts(cur)
for k in sorted(set(now) | set(snap["efforts"])):
    want, have = snap["efforts"].get(k, MISSING), now.get(k, MISSING)
    if want == have: continue
    if want is MISSING:
        ms = cur["modelSettings"]; ms[k].pop("effortLevel", None)
        if not ms[k] and k not in snap["ids"]: del ms[k]
        if not ms and not snap["has_ms"]: del cur["modelSettings"]
    else:
        ms = cur.get("modelSettings")
        if not isinstance(ms, dict): ms = cur["modelSettings"] = {}
        if not isinstance(ms.get(k), dict): ms[k] = {}
        ms[k]["effortLevel"] = want
    changed.append("effort(%s)" % k)
if not changed:
    print("unchanged"); sys.exit(0)
real = os.path.realpath(path)
try:
    if not snap["exists"] and not cur:
        os.remove(real); print("removed: " + ", ".join(changed)); sys.exit(0)
    ind = None
    for line in raw.split("\n")[1:]:
        s = line.lstrip(" \t")
        if s and s != line:
            ind = "\t" if line[0] == "\t" else len(line) - len(s); break
    text = json.dumps(cur, indent=ind, ensure_ascii=False) + ("\n" if raw.endswith("\n") or not raw else "")
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".settings.json.sala-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        if os.path.exists(real): os.chmod(tmp, stat.S_IMODE(os.stat(real).st_mode))
        os.replace(tmp, real)
    except BaseException:
        try: os.remove(tmp)
        except OSError: pass
        raise
except Exception as e:
    print("write failed: %s" % e); sys.exit(4)
print("restored: " + ", ".join(changed))
PYSET
}

# resume_env_prefix → the environment of every interactive resume sala types (resume_cmd, spawn --fork). Claude Code stops
# such a resume of an old, long conversation on a menu ("Resume from summary" or "Resume full session as-is") and waits, and
# nobody is watching the pane. The menu shows only at or above CLAUDE_CODE_RESUME_TOKEN_THRESHOLD tokens (the CLI's own
# default 100000; not in its docs), so a value no conversation reaches turns it off and the session resumes in full.
# docs/design-notes.md, *Full resume*.
resume_env_prefix() { printf 'CLAUDE_CODE_RESUME_TOKEN_THRESHOLD=999999999 '; }

# resume_cmd <uuid> [tmux session] → the line that resumes a conversation in a pane's shell: on the session's lane
# (lane_env_prefix, lane_args; no session → the default lane), with the mod, and with the effort it ran on
# (revive, the self-worker, unpark — here, where unpark can reach it), and with its model family as --model
# (model_family_for_uuid: panes once stayed on a pinned claude-opus-5 across a relaunch). The line is
# built fresh on every call, so a relaunch never stacks a second --mcp-config onto an old one (tests/lanes.sh counts it).
# The settings' defaultMode goes on as --permission-mode (permission_mode_args: a resume otherwise restores the mode its transcript recorded). spawn --fork takes --model from its own flag and does not come through here. A model or effort recorded for the session
# (models above, `sala model`) wins over the transcript's: the model always, the effort when the row has one ("-": the
# transcript's effort, as before).
# A third argument "parked" (close_pane, a pane parked on a background job) adds `--name <session>`: the job's
# conversation carries the job's own title (it renamed itself, "background-4a"), and a resume without --name takes that title
# as the pane's name in the registry, where sala-web and the overview match by name. Probed on CLI 2.1.312: `--resume <uuid>
# --name X` registers the row as name X, nameSource "user", over the transcript's stored title. The same marker, "named",
# comes from close_pane for an ordinary revive whose pane's current row has a name other than the tmux session's and a nameSource
# other than "user" (a conversation that stored a job's title, "background-4a", would take it again; a hand rename, nameSource
# "user", stays: lib/rename.sh follows it). A pane at a shell (a wake, a restore, a post-restore shell: revive's SHELL rows) has no row to read and always passes it:
# the woken lead's stored title had no "-main", and the resume without --name registered it as a hand rename. Any other revive passes no --name (its transcript already carries the session's
# name, and a /rename made in the pane since then stays); the sdk lane's pane program takes none (the driver starts the SDK's
# CLI). A name outside [a-z0-9-] is not typed.
resume_cmd() {
    local flags eff fam lane rec rmod reff cmp nm=""; flags=$(_resume_flags_for_uuid "$1")
    [ "${3:-}" = parked -o "${3:-}" = named ] && [[ ${2:-} =~ ^[a-z0-9][a-z0-9-]*$ ]] && nm=" --name $2"
    # with a name list set every resume names the session: the transcript's stored title (a /rename typed by hand) may be a name this machine does not start
    [ -n "${SALA_NEVER_START_FILE:-}${SALA_ONLY_START_FILE:-}" ] && [[ ${2:-} =~ ^[A-Za-z0-9_][A-Za-z0-9_-]*$ ]] && nm=" --name $2"
    eff=${flags%%$'\t'*}; fam=""; [[ $flags == *$'\t'* ]] && fam=${flags#*$'\t'}; fam=${fam%%$'\t'*}   # cut -f1, cut -f2 -s
    rec=$(model_row "${2:-}")
    if [ -n "$rec" ]; then
        rmod=${rec%%$'\t'*}; reff=""; [[ $rec == *$'\t'* ]] && reff=${rec#*$'\t'}; reff=${reff%%$'\t'*}
        model_valid "$rmod" && fam="$rmod"                                   # a row hand-edited into a bad value is ignored, never typed
        [ "$reff" != - ] && effort_known "$reff" && eff="$reff"
    fi
    lane=$(lane_for_session "${2:-}")
    # an sdk row after the credit's window launches on the sdk lane's fallback (lane_effective, sdk_fallback_lane): said once per relaunch, here, in lanes.log;
    if [ "$lane" != sdk ] && [ "$(lane_row "${2:-}")" = sdk ]; then
        local fbt fbw=""; _sdk_fallback_r fbt fbw
        lane_log fallback "${2:-}" "sdk → $lane ($(sdk_closed_why)${fbw:+; last resort, the table pick is not usable: $fbw}; the row stays: salamander lane $lane ${2:-<session>} to clear it)"
    fi
    # THE FABLE RULE (lane_runs_model): a Fable model runs only on the Ultra lane. A Fable session whose line would launch on any other lane (a lane
    # move, a changed default lane, a revive or restore, the sdk lane's own line and its fallback) launches on SALA_FALLBACK_FABLE_MODEL instead, for this line only
    lane_runs_model "$lane" "$fam" || fam=$SALA_FALLBACK_FABLE_MODEL
    # the sdk lane's pane program in place of claude (lib/sdk-pane.sh): the model and effort go to it, the key never does
    # (the wrapper reads the lane's files itself); no mod prefix — the SDK's CLI loads the user settings, whose env names the mod
    [ "$lane" = sdk ] && { echo "$SALA_BIN sdk-pane $1 ${2:--}${fam:+ --model $fam}${eff:+ --effort $eff}"; return; }
    compact_tokens_r cmp "${2:-}"   # the session's compact window (compact.tsv); none: the project setting applies
    agent_key_prepare "${2:-}"   # the pane's own agent key and config file, when the feature is on for it and they are missing (a failure is one log line)
    echo "$(lane_env_prefix "$lane")$(mod_env_prefix)$(resume_env_prefix)claude --resume $1$nm${fam:+ --model $fam}${eff:+ --effort $eff}${cmp:+ --autocompact $cmp}$(lane_args "$lane" "${2:-}")$(permission_mode_args "$lane")"
}
# mod_reply_field <reply json> <key> → that field as text (empty when absent; true/false for ok)
mod_reply_field() {
    # a flat reply object ({"ok":true} · {"ok":false,"reason":"…"}: strings without escapes, true/false/null, whole numbers) is read here;
    # anything else (a nested value, an escape, a fraction) goes to python as before (a python start per reply field)
    local _j=$1 _k=$2 _re_obj _re_key
    _re_obj='^[[:space:]]*\{([[:space:]]*"[A-Za-z0-9_]+"[[:space:]]*:[[:space:]]*("[^"\\]*"|true|false|null|-?[0-9]+)[[:space:]]*,?)*[[:space:]]*\}[[:space:]]*$'
    if [[ $_k =~ ^[A-Za-z0-9_]+$ ]] && [[ $_j =~ $_re_obj ]]; then
        _re_key='"'$_k'"[[:space:]]*:[[:space:]]*("([^"\\]*)"|true|false|null|-?[0-9]+)'
        if [[ $_j =~ $_re_key ]]; then
            case ${BASH_REMATCH[1]} in \"*) printf '%s\n' "${BASH_REMATCH[2]}" ;; null) echo ;; *) printf '%s\n' "${BASH_REMATCH[1]}" ;; esac
        else echo; fi
        return 0
    fi
    python3 -c 'import json,sys
try: v=json.loads(sys.argv[1]).get(sys.argv[2])
except Exception: v=None
print("" if v is None else (str(v).lower() if isinstance(v,bool) else v if isinstance(v,str) else json.dumps(v)))' "$1" "$2" 2>/dev/null
}
# _mod_target_py <registry row> <start> <version> <dir>… → the lookup below in python (the form the stamp or the row has when the shell cannot read it)
_mod_target_py() {
    python3 - "$@" <<'PYMOD' 2>/dev/null
import json, os, stat, sys
reg, start, want, dirs = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4:]
try: row = json.load(open(reg))
except Exception: print("-\tno registry row"); sys.exit()
sid, sock = row.get("sessionId") or "", row.get("messagingSocketPath") or ""
if not sid or "/" in sid: print("-\tno session id"); sys.exit()
try: ok = stat.S_ISSOCK(os.stat(sock).st_mode)
except Exception: ok = False
if not ok: print("-\tno messaging socket"); sys.exit()
why = "no stamp"
for d in dirs:
    try: s = json.load(open(os.path.join(d, sid + ".json")))
    except FileNotFoundError: continue
    except Exception: why = "unreadable stamp"; continue
    if s.get("present") is not True or s.get("sessionId") != sid: why = "a stamp for another session"; continue
    if int(s.get("version") or 0) < want: why = "mod version %s" % s.get("version"); continue
    # written before this process started: a pane resumed without the mod after a run with it (2 s: ps counts whole seconds)
    if float(s.get("at") or 0) / 1000 < start - 2: why = "a stamp older than the process"; continue
    print("%s\t%s\t%s" % (sid, sock, d)); sys.exit()
print("-\t" + why)
PYMOD
}
# _mod_target_r <var> <pid> <start> → in <var>: "<sid>\t<socket>\t<dir>" for a pane whose mod answers, or "-\t<why>". The registry row and the stamp
# are read by the shell when they are the flat one-line objects the CLI and the mod write (a python start per request);
# any other shape goes to the python above, so the answers and their words stay the same.
_mod_target_r() {
    local _tv=$1 _pid=$2 _start=$3 _reg="$SALA_REG_DIR/$2.json" _sid _sock _why="no stamp" _d _sf _c _ver _at _ssid _re_flat
    local -a _dirs=()
    _re_flat='^[[:space:]]*\{([[:space:]]*"[A-Za-z0-9_]+"[[:space:]]*:[[:space:]]*("[^"\\]*"|true|false|null|-?[0-9]+)[[:space:]]*,?)*[[:space:]]*\}[[:space:]]*$'
    while IFS= read -r _d; do [ -n "$_d" ] && _dirs+=("$_d"); done <<< "$(mod_run_dirs)"
    [ -r "$_reg" ] || { printf -v "$_tv" '%s' $'-\tno registry row'; return 0; }
    registry_field_r _sid "$_pid" sessionId; registry_field_r _sock "$_pid" messagingSocketPath
    if [ -z "$_sid" ]; then printf -v "$_tv" '%s' "$(_mod_target_py "$_reg" "$_start" "$SALA_MOD_VERSION" ${_dirs[@]+"${_dirs[@]}"})"; return 0; fi
    [ "${_sid#*/}" = "$_sid" ] || { printf -v "$_tv" '%s' $'-\tno session id'; return 0; }
    [ -S "$_sock" ] || { printf -v "$_tv" '%s' $'-\tno messaging socket'; return 0; }
    for _d in ${_dirs[@]+"${_dirs[@]}"}; do
        _sf="$_d/$_sid.json"; [ -e "$_sf" ] || continue
        _c=""; { IFS= read -r -d '' _c < "$_sf"; } 2>/dev/null || :
        if [ -z "$_c" ] || ! [[ $_c =~ $_re_flat ]]; then   # unreadable, or not a flat object: python judges it
            printf -v "$_tv" '%s' "$(_mod_target_py "$_reg" "$_start" "$SALA_MOD_VERSION" ${_dirs[@]+"${_dirs[@]}"})"; return 0
        fi
        if ! [[ $_c =~ \"present\"[[:space:]]*:[[:space:]]*true ]]; then _why="a stamp for another session"; continue; fi
        _ssid=""; [[ $_c =~ \"sessionId\"[[:space:]]*:[[:space:]]*\"([^\"\\]*)\" ]] && _ssid=${BASH_REMATCH[1]}
        [ "$_ssid" = "$_sid" ] || { _why="a stamp for another session"; continue; }
        _ver=""; [[ $_c =~ \"version\"[[:space:]]*:[[:space:]]*(-?[0-9]+) ]] && _ver=${BASH_REMATCH[1]}
        if [ "${_ver:-0}" -lt "$SALA_MOD_VERSION" ]; then _why="mod version ${_ver:-None}"; continue; fi
        _at=0; [[ $_c =~ \"at\"[[:space:]]*:[[:space:]]*(-?[0-9]+) ]] && _at=${BASH_REMATCH[1]}
        if [ "$_at" -lt $(( (_start - 2) * 1000 )) ]; then _why="a stamp older than the process"; continue; fi
        printf -v "$_tv" '%s' "$_sid"$'\t'"$_sock"$'\t'"$_d"; return 0
    done
    printf -v "$_tv" '%s' $'-\t'"$_why"
}
# mod_request <claude-pid> <verb> [arg] → 0 replied ok · 1 replied with a refusal (its reason in the reply) · 3 no mod to
# ask (no stamp, a stamp from before this process, no socket, the push failed) · 4 asked, no reply within SALA_MOD_WAIT s.
# Sets MOD_REPLY (the reply, one JSON line) and MOD_WHY (a few words for the log line: "ok", "no stamp", "no reply in 3s",
# "refused: draft"), so call it directly, not in $(…). On 3 and 4 the caller takes the keys path; the mod_log line is its.
mod_request() {
    local pid="$1" verb="$2" arg="${3:-}" target sid sock dir req f out="" i n start
    MOD_WHY=""; MOD_REPLY=""
    [ -n "$pid" ] && proc_alive "$pid" || { MOD_WHY="no claude process"; return 3; }
    _now_r start; start=$(( start - $(proc_etime "$pid" 2>/dev/null || echo 0) ))
    _mod_target_r target "$pid" "$start"   # "<sid>\t<socket>\t<dir>", or "-\t<why>"
    case "$target" in "-	"*|"") MOD_WHY="${target#-	}"; MOD_WHY="${MOD_WHY:-no stamp}"; return 3;; esac
    IFS=$'\t' read -r sid sock dir <<< "$target"
    _now_r req; req="$req-${BASHPID:-$$}-$RANDOM"; f="$dir/$sid.$req.reply.json"
    find "$dir" -maxdepth 1 -name '*.reply.json*' -mmin +10 -delete 2>/dev/null   # replies nobody waited for any more
    # the second line is for the model, should the mod ever fail to take the line: it then arrives as a turn
    session_push "$sock" "$SALA_MOD_MARK $verb $req${arg:+ $arg}"$'\n'"(An automatic control line from salamander for its in-session mod. If you can read this, the mod is not loaded: ignore it and do nothing.)" >/dev/null 2>&1 \
        || { MOD_WHY="the push failed"; return 3; }
    case "$SALA_MOD_WAIT" in ''|*[!0-9]*) n=$(awk -v w="$SALA_MOD_WAIT" 'BEGIN { print int(w * 10) }') ;; *) n=$(( 10#$SALA_MOD_WAIT * 10 )) ;; esac
    for ((i=0; i<n; i++)); do
        [ -s "$f" ] && { out=""; { IFS= read -r -d '' out < "$f"; } 2>/dev/null || :; while [[ $out == *$'\n' ]]; do out=${out%$'\n'}; done; rm -f "$f"; break; }
        _nap 0.1
    done
    [ -n "$out" ] || { MOD_WHY="no reply in ${SALA_MOD_WAIT}s"; return 4; }
    MOD_REPLY="$out"
    if [ "$(mod_reply_field "$out" ok)" = true ]; then MOD_WHY="ok"; return 0; fi
    MOD_WHY="refused: $(mod_reply_field "$out" reason)"; return 1
}
_mod_who() { local n; n=$(tmux display -p -t "$1" '#{session_name}' 2>/dev/null); echo "${n:-$1}"; }   # <pane> → its session name
# pane_exit <pane> <claude-pid> → 0 /exit is on its way (the mod took it, or it was typed) · 2 refused: background work is
# running (what is in flight on stdout, "4 subagents, 6 monitors and 1 shell are in flight", when the mod lists it) · 3 refused: a draft is in the composer (its text on stdout) · 4 refused: a turn is running (an /exit run then
# reaches the model as a prompt; what holds it on stdout, when the mod names it) · 1 the keys did not take it. Process death is the caller's to verify, as it always was
# (exit_wait).
# THE SDK LANE'S PANE (lib/sdk-pane.sh, contrib/sdk-pane/driver.py): the mod is asked as for any pane, and its
# gates hold (a draft in the box, a turn, work in flight), but the /exit it runs on "ok" ends nothing in a CLI the Agent
# SDK drives — there is no interactive session to leave: the process stays, registered and idle, its stamp in place
# (a lane move took the ok, waited 30 s for a shell and skipped it; the
# pane sat at the driver's empty box). That pane leaves through the box: /exit typed there makes the driver disconnect,
# which ends the CLI, then the driver and the wrapper, and the pane is back at its shell.
pane_exit() {
    local out rc reason scr h
    # the screen first: a draft it shows counts even when the mod's prompt box is empty (see pane_draft)
    scr=$(pane_draft_screen "$1"); [ -n "$scr" ] && ! printf '%s' "$scr" | grep -Eq "$SALA_OWN_RESIDUE" && { mod_log "exit $(_mod_who "$1") not sent (the screen shows a draft)"; printf '%s\n' "$scr"; return 3; }
    # A PAUSED PANE (THE PAUSE) that is exited, not stopped (it had no turn to cut): its exit goes by keys straight away and the mod is not
    # asked: the mod's refusals (background work) are what the pause overrules anyway, and the draft check above still ran.
    if pause_active "$2"; then
        proc_alive "$2" || { mod_log "exit $(_mod_who "$1") not sent (the claude is gone)"; return 0; }
        # a pane paused with no turn (background work alone) whose turn has started again since (a message or a subagent's result woke it):
        # nothing is typed into a running turn. The pause marker goes, so the next pass pauses it again, the clock keeps running
        if pause_tasks_only "$2" && pane_turn_running "$1" "$2"; then
            registry_field_r scr "$2" sessionId; [ -z "$scr" ] || rm -f "$SALA_PAUSE_DIR/$scr.paused"
            mod_log "exit $(_mod_who "$1") not sent (a turn started again after the pause; it is paused again)"; printf 'the main loop\n'; return 4
        fi
        mod_log "exit $(_mod_who "$1") via keys (paused: the background work the mod would refuse for is what the relaunch cuts)"
        tui_send "$1" "/exit"; return
    fi
    mod_request "$2" exit; rc=$?; out="$MOD_REPLY"
    if [ "$rc" = 0 ]; then
        if [ "$(proc_lane "$2")" = sdk ]; then
            # the mod's ok is its gates passed; should its /exit have ended the CLI after all (a later CLI), the pane is at its
            # shell already and nothing is typed into it
            case "$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)" in bash|sh|zsh|fish) mod_log "exit $(_mod_who "$1") via mod (ok; the SDK's CLI ended on it)"; return 0;; esac
            mod_log "exit $(_mod_who "$1") via mod (ok) then keys (an SDK-driven CLI: /exit typed into the sdk pane's box)"
            tui_send "$1" "/exit"; return
        fi
        mod_log "exit $(_mod_who "$1") via mod (ok)"; return 0
    fi
    if [ "$rc" = 1 ]; then
        reason=$(mod_reply_field "$out" reason)
        case "$reason" in
            background)
                # an older mod (it is read at the process's start) still refuses for an artifact watch,
                # and one loaded before its follow-up for any label but "auto-armed on publish": when
                # its refusal names monitors only and this stretch's busy record says those are all such
                # watches, the exit goes by keys, which the CLI's exit dialog does not hold for one (it lists none)
                # (a paused pane never gets here: its exit went by keys above, and the CLI's own dialog is confirmed by exit_wait)
                if mod_refused_watch_only "$out" "$2"; then MOD_WHY="the mod refused for the artifact watch alone (a mod loaded before the fix)"
                # THE RESCUE (lib/revive.sh --rescue): the mod's list is the Stop hook's copy of the CLI's task
                # registry, stale for a shell stopped by hand; with no child process under the claude the refusal is a
                # stale row's, and the exit goes by keys — the CLI's own dialog then lists the same rows, and exit_wait
                # confirms it under the same flag and the same test. A live child keeps the refusal.
                elif [ "${SALA_RESCUE:-0}" = 1 ] && [ -z "$(work_children "$2")" ]; then MOD_WHY="rescue: the mod refused for background work ($(mod_reply_field "$out" tasks)), but no child process runs under the claude — a stale task row"
                else
                    # what is in flight, in words, for the caller's skip line (stdout, as a turn's holders are)
                    h=$(_inflight_words $(_mod_task_counts "$out"))
                    mod_log "exit $(_mod_who "$1") via mod (refused: background work${h:+; $h})"; [ -z "$h" ] || printf '%s\n' "$h"; return 2
                fi ;;
            turn)
                # the mod names what holds it (a mod from this release on; an older one sends no "holders"): printed for the caller, who puts it in its
                # skip line. An older mod's list is the one that can hold a turn that ended unseen; after SALA_STALE_TURN_AFTER refusals (close_pane
                # sets SALA_STALE_TURN_OK) with nothing named, and while sala's own check (the registry, the Stop record, the children, the
                # subagents' transcripts) still reads the pane as idle, the exit goes by keys: the CLI's exit dialog guards what runs
                h=$(mod_reply_field "$out" holders)
                if [ -z "$h" ] && [ "${SALA_STALE_TURN_OK:-0}" = 1 ] && [ -z "$(is_idle_reason "$2")" ]; then
                    MOD_WHY="the mod refused for a turn it could not name, ${SALA_STALE_TURN_N:-several} times, while the registry, the Stop record, the child processes and the subagent transcripts all read the pane as idle (a mod loaded before its turn list was reconciled)"
                else mod_log "exit $(_mod_who "$1") via mod (refused: a turn is running${h:+; held by $h})"; printf '%s\n' "$h"; return 4; fi ;;
            draft) scr=$(mod_reply_field "$out" text | tr '\n' ' ' | sed 's/[[:space:]]*$//')
                   # a command sala itself left in the box is no one's draft: the keys path clears it and types /exit
                   if ! printf '%s' "$scr" | grep -Eq "$SALA_OWN_RESIDUE"; then mod_log "exit $(_mod_who "$1") via mod (refused: a draft)"; printf '%s\n' "$scr"; return 3; fi
                   MOD_WHY="sala's own leftover command in the box" ;;
        esac
    fi
    # a claude already gone has nothing to /exit: typed into the shell it would run as a command
    proc_alive "$2" || { mod_log "exit $(_mod_who "$1") not sent (the claude is gone)"; return 0; }
    mod_log "exit $(_mod_who "$1") via keys ($MOD_WHY)"
    tui_send "$1" "/exit"
}
# ENDING A CLAUDE THAT IGNORES /exit. A queued relaunch (revive, recycle, a lane or model move, the dormant-lane fallback) types
# /exit and waits SALA_EXIT_WAIT seconds for the pane to come back to its shell. A claude that never leaves (a dead lane's
# client stuck in a retry, a hung process) used to stop the relaunch there: the pane was skipped, retried and skipped again, and
# somebody ended the process by hand. end_stuck_claude (lib/revive.sh close_pane calls it, only on that timeout) ends THAT ONE
# process by its pid: SIGTERM, a bounded wait, SIGKILL only when the same process is still there; then the pane is at its shell and
# the relaunch goes on as for any pane, resuming the conversation by its explicit id. Never by name: the pid is the one the sweep
# resolved from the pane, and it is checked again here, right before the signal:
#   · the process is named claude AND its /proc exe is a Claude Code install (claude_exe_trusted), not a shell linked as "claude";
#   · it is the one claude under the pane's own process (claude_pid_under) and not that process itself, and the environment it
#     started with names this pane (TMUX_PANE) when the shell can read it;
#   · it is not an ancestor of this command, and this command does not run in its pane: a session never
#     ends the claude it works in;
#   · its registry row does not say a turn is running or background work holds the pane (a /exit typed to a claude that began a
#     turn since is a turn, not a hang) and it is not the sdk lane's CLI (that pane leaves through the driver's box).
# The pid's start time is read before the TERM and again before the KILL, so a pid reused in between is never signalled.
# With `cut` as the fourth word the running turn is what is meant to end (THE PAUSE, a capped lane): a busy row is no reason to hold back,
# and SALA_EXIT_END=0, which is about a claude that ignores /exit, does not apply. Every other gate stands.
# Returns 0 with STUCK_HOW=TERM|KILL when the process was ended (STUCK_HOW empty: it left on its own meanwhile) and the pane is
# at its shell; 1 with STUCK_WHY when nothing was ended (a gate, or SALA_EXIT_END=0, which turns the whole step off); 2 with
# STUCK_WHY when the process was ended but the pane did not come back to a shell.
: "${SALA_EXIT_END:=1}"            # 1: a claude still running after the /exit wait is ended by pid; 0: never (the pane is skipped, as before)
: "${SALA_EXIT_TERM_WAIT:=10}"     # seconds the SIGTERM gets before the SIGKILL
: "${SALA_EXIT_KILL_WAIT:=5}"      # seconds the SIGKILL gets, and then the pane gets to show its shell
STUCK_WHY=""; STUCK_HOW=""
proc_start_ticks() {  # <pid> → the process's start time in clock ticks since boot (stat field 22), 1 when it cannot be read
    local line st; { read -r line < "/proc/$1/stat"; } 2>/dev/null || return 1
    line=${line##*) }; read -r -a st <<< "$line"
    [[ ${st[19]:-} =~ ^[0-9]+$ ]] || return 1; printf '%s\n' "${st[19]}"
}
_stuck_identity() {  # <pid> → 0 when the pid is still a claude of a Claude Code install; STUCK_WHY says what it is otherwise
    local comm=""
    { read -r comm < "/proc/$1/comm"; } 2>/dev/null || :
    [ "$comm" = claude ] || { STUCK_WHY="pid $1 is not a process named claude"; return 1; }
    claude_exe_trusted "$1" || { STUCK_WHY="pid $1 does not run a Claude Code install's binary"; return 1; }
    return 0
}
end_stuck_claude() {  # <pane> <session> <claude-pid> [cut]
    local pane="$1" sess="$2" pid="$3" cut="${4:-}" panepid paneid envpane status st0 st1 i
    STUCK_WHY=""; STUCK_HOW=""
    [ -n "$cut" ] || [ "${SALA_EXIT_END:-1}" = 1 ] || { STUCK_WHY="SALA_EXIT_END=0: a claude that ignores /exit is not ended"; return 1; }
    [[ $pid =~ ^[0-9]+$ ]] && [ "$pid" -gt 1 ] || { STUCK_WHY="no claude pid to end"; return 1; }
    proc_gone "$pid" && { wait_for "$pane" shell "$SALA_EXIT_KILL_WAIT" && return 0; STUCK_WHY="the claude left but the pane did not come back to a shell"; return 2; }   # it left on its own after the wait
    paneid=$(tmux display -p -t "$pane" '#{pane_id}' 2>/dev/null); panepid=$(tmux display -p -t "$pane" '#{pane_pid}' 2>/dev/null)
    [ -n "$paneid" ] && [ -n "$panepid" ] || { STUCK_WHY="the pane cannot be read"; return 1; }
    if [ "$pid" = "$$" ] || is_under "$$" "$pid" || { [ -n "${TMUX_PANE:-}" ] && [ "$TMUX_PANE" = "$paneid" ]; }; then STUCK_WHY="it is the session this command runs in"; return 1; fi
    [ "$pid" != "$panepid" ] || { STUCK_WHY="the claude is the pane's own process: no shell to come back to"; return 1; }
    [ "$(claude_pid_under "$panepid" 2>/dev/null)" = "$pid" ] || [ "$(claude_pid_registered "$panepid" 2>/dev/null)" = "$pid" ] || { STUCK_WHY="pid $pid is not the claude under pane $paneid"; return 1; }
    _stuck_identity "$pid" || return 1
    envpane=$(proc_env_val "$pid" TMUX_PANE) || envpane=""
    [ -z "$envpane" ] || [ "$envpane" = "$paneid" ] || { STUCK_WHY="pid $pid started in pane $envpane, not $paneid"; return 1; }
    [ "$(proc_lane "$pid")" != sdk ] || { STUCK_WHY="the sdk lane's CLI leaves through its driver's box, not by a signal"; return 1; }
    registry_field_r status "$pid" status || status=""
    [ -n "$cut" ] || case "$status" in busy|shell) STUCK_WHY="its registry row says '$status': a turn or background work is running, not a hang"; return 1;; esac
    st0=$(proc_start_ticks "$pid") || { STUCK_WHY="pid $pid cannot be read"; return 1; }
    kill -TERM "$pid" 2>/dev/null || { proc_gone "$pid" || { STUCK_WHY="SIGTERM to pid $pid was refused"; return 1; }; }
    STUCK_HOW=TERM
    for ((i=0; i<SALA_EXIT_TERM_WAIT; i++)); do proc_gone "$pid" && break; sleep 1; done
    if ! proc_gone "$pid"; then
        st1=$(proc_start_ticks "$pid") || st1=""
        if [ "$st1" = "$st0" ] && _stuck_identity "$pid"; then
            kill -KILL "$pid" 2>/dev/null || :; STUCK_HOW=KILL
            for ((i=0; i<SALA_EXIT_KILL_WAIT; i++)); do proc_gone "$pid" && break; sleep 1; done
        fi
        proc_gone "$pid" || { STUCK_WHY="pid $pid is still running after SIGTERM and SIGKILL"; return 2; }
    fi
    wait_for "$pane" shell "$SALA_EXIT_KILL_WAIT" || { STUCK_WHY="pid $pid ended but the pane did not come back to a shell"; return 2; }
    return 0
}
# THE REFUSAL MEMORY. An exit the mod refused for a turn used to leave no trace: the retry worker, then the deferred list, tried again
# and said the same thing at every tick. refused/<uuid> is one line, "<count>\t<first at>\t<last at>\t<why>", written by close_pane
# (lib/revive.sh) each time the exit is refused for a turn, read by it, by watch's deferred list and by `sala ready`, and removed when
# the pane relaunches. It is how many times the same refusal came, since when, and for what.
SALA_REFUSED_DIR="$SALA_STATE_DIR/refused"
: "${SALA_STALE_TURN_AFTER:=3}"   # refusals for a turn the mod cannot name before the exit goes by keys while sala's own check reads the pane as idle
# refusal_note <uuid> <why> → the count after this one, on stdout
refusal_note() {
    local f="$SALA_REFUSED_DIR/$1" n=0 first last now; _now_r now; first=$now
    [ -n "${1:-}" ] || { echo 0; return 0; }
    mkdir -p "$SALA_REFUSED_DIR" 2>/dev/null
    [ -r "$f" ] && IFS=$'\t' read -r n first last _ < "$f"
    case "$n" in ''|*[!0-9]*) n=0; first=$now;; esac
    n=$((n + 1)); printf '%s\t%s\t%s\t%s\n' "$n" "${first:-$now}" "$now" "${2//$'\t'/ }" > "$f.t.${BASHPID:-$$}" && mv -f "$f.t.${BASHPID:-$$}" "$f"
    echo "$n"
}
# refusal_get <var> <uuid> → "<count>\t<first>\t<last>\t<why>" in <var>, empty when none
refusal_get() { local _r=""; [ -n "${2:-}" ] && [ -r "$SALA_REFUSED_DIR/$2" ] && { IFS= read -r _r < "$SALA_REFUSED_DIR/$2"; } 2>/dev/null; printf -v "$1" '%s' "$_r"; }
refusal_clear() { [ -n "${1:-}" ] && rm -f "$SALA_REFUSED_DIR/$1" "$SALA_REFUSED_DIR/$1.said" 2>/dev/null; return 0; }
refusal_prune() { [ -d "$SALA_REFUSED_DIR" ] && find "$SALA_REFUSED_DIR" -maxdepth 1 -type f -mtime +9 -delete 2>/dev/null; return 0; }   # watch: the memory of sessions long gone
# deferred_row_for <claude-pid> → the deferred list's row for the pane this claude runs in (matched by the pid the row was written
# with, else by the tmux session the pane belongs to), nothing when the pane is not on the list. The list is a recycle's own
# waiting: a pane on it is waited for whatever its sets say (a set gives a pane up after SALA_LATER_LIMIT; the row does not).
deferred_row_for() {
    local row="" s
    [ -s "$SALA_DEFERRED" ] || return 0
    row=$(awk -F'\t' -v p="${1:-x}" '$4 == p && p != 0 {print; exit}' "$SALA_DEFERRED")
    if [ -z "$row" ] && [ -n "${TMUX_PANE:-}" ]; then
        s=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null)
        [ -n "$s" ] && row=$(awk -F'\t' -v s="$s" '$1 == s {print; exit}' "$SALA_DEFERRED")
    fi
    printf '%s\n' "$row" | grep .
    return 0
}
# mod_hold <claude-pid> → 0 and one line on stdout ("a turn is running: <what holds it>") when the in-session mod says a turn is running
# and names it (the `busy` probe: the gates of an exit, nothing run); 1 for every other answer: free, no mod, a mod that does not know the
# probe, or one that names no holder. What a sweep and the deferred list ask before they try an exit that would be refused.
#
# The probe answers two ways, and so does this. A turn it names: "a turn is running: <holder>". Background work in flight (its "background"
# refusal, the same gate pane_exit stops at): "background work is running: 4 subagents, 6 monitors and 1 shell are in flight", with the
# counts of the list the mod holds. Without this second answer sala's idle check called such a pane free, tried the exit and was
# refused, at every tick (a pane logged "is free now" about 25 times for one session). The two refusals sala itself overrules in
# pane_exit are overruled here too, so the two never disagree: a refusal for an artifact watch alone (an older mod), and a rescue
# (SALA_RESCUE=1) with no child process under the claude (a stale task row).
mod_hold() {
    local rc=0 h reason c w
    pause_active "$1" && return 1   # a paused pane (THE PAUSE): its turn and background work are what the relaunch cuts
    mod_request "$1" busy || rc=$?
    [ "$rc" = 1 ] || return 1
    reason=$(mod_reply_field "$MOD_REPLY" reason)
    case "$reason" in
        turn)
            h=$(mod_reply_field "$MOD_REPLY" holders); [ -n "$h" ] || return 1
            printf 'a turn is running: %s\n' "$h";;
        background)
            mod_refused_watch_only "$MOD_REPLY" "$1" && return 1
            if [ "${SALA_RESCUE:-0}" = 1 ] && [ -z "$(work_children "$1")" ]; then return 1; fi
            c=$(_mod_task_counts "$MOD_REPLY"); w=$(_inflight_words $c)
            printf 'background work is running: %s\n' "${w:-something is in flight (the in-session mod does not list it)}";;
        *) return 1;;
    esac
}
# mod_refused_watch_only <reply json> <claude-pid> → 0 when a background refusal lists only monitors, as many as this stretch's
# busy record has artifact watches, and the record has nothing else in flight (busy_state 1)
mod_refused_watch_only() {
    local sid tasks w rc=0
    sid=$(registry_field "$2" sessionId 2>/dev/null); [ -n "$sid" ] || return 1
    busy_state "$2" "$sid" >/dev/null 2>&1 || rc=$?; [ "$rc" = 1 ] || return 1
    w=$(_nlines "$(busy_watches "$2" "$sid")"); [ "$w" -gt 0 ] || return 1
    tasks=$(python3 -c 'import json,sys
try: t=json.loads(sys.argv[1]).get("tasks")
except Exception: t=None
if not isinstance(t, list) or not all(isinstance(x, str) and x.split(" ")[0] == "monitor" for x in t): sys.exit(1)
print(len(t))' "$1" 2>/dev/null) || return 1
    [ "$tasks" -gt 0 ] && [ "$tasks" -le "$w" ]
}
# pane_rename <pane> <claude-pid> <name> → 0 renamed through the mod or typed. The mod needs no empty composer; the keys
# still refuse over a draft (tui_send).
pane_rename() {
    mod_request "$2" rename "$3" && { mod_log "rename $(_mod_who "$1") via mod (ok)"; return 0; }
    mod_log "rename $(_mod_who "$1") via keys ($MOD_WHY)"
    tui_send "$1" "/rename $3"
}
# pane_name_reassert <pane> <claude-pid> <name> → 0 when the running claude took <name> again, through the mod only, never typed. A
# registry row that already reads <name> says nothing of what the process itself announces to its peers; only /rename run inside it
# changes that. A claude just relaunched is stamped by its mod a moment after it registers: "no mod to ask" is asked again for 10 s.
pane_name_reassert() {
    local i rc
    for ((i=0; i<10; i++)); do
        mod_request "$2" rename "$3"; rc=$?
        [ "$rc" = 3 ] || break
        sleep 1
    done
    [ "$rc" = 0 ] && { mod_log "rename $(_mod_who "$1") via mod (ok)"; return 0; }
    mod_log "rename $(_mod_who "$1") not done ($MOD_WHY; never typed)"; return 1
}
# branch_title <name> → 0 when <name> is exactly the CLI's own title for a copied conversation: "Branched session", "... (Branch)", "... (Branch N)". A name
# that only starts with those words is a name someone chose. stackshot's puller matches the same forms (docs/stackshot-contracts.md, interface 51).
branch_title() { local re='^Branched session( \(Branch( [0-9]+)?\))?$'; [[ ${1:-} =~ $re ]]; }
# pane_name_restore <pane> <claude-pid> <session> → after a relaunch. A lane move to another account copies the conversation, and the
# copy starts as "Branched session (Branch N)": such a claude takes its session's name again. NAME_NOTE: the words for the pane's row.
pane_name_restore() {
    local have=""; NAME_NOTE=""
    registry_field_r have "$2" name
    branch_title "$have" || return 0
    if pane_name_reassert "$1" "$2" "$3"; then NAME_NOTE=" · name restored"
    else NAME_NOTE=" · ⚠ still named '$have' ($MOD_WHY): sala op rename $3 $3"; fi
}
# boot_id → an id that changes on every boot (Linux: the kernel's boot_id; macOS: kern.boottime seconds)
boot_id() { [ -n "${SALA_BOOT_ID:-}" ] && { echo "$SALA_BOOT_ID"; return; }; local _b=""; { read -r _b < /proc/sys/kernel/random/boot_id; } 2>/dev/null && [ -n "$_b" ] && { echo "$_b"; return; }; sysctl -n kern.boottime 2>/dev/null | sed -E 's/.*sec = ([0-9]+).*/\1/'; }
# shutting_down → 0 between `sala reboot`'s marker and the reboot itself (the marker names this boot): no snapshot or map save then
shutting_down() {   # also during ANY shutdown (systemd says "stopping"), however it was started
    [ "$(systemctl is-system-running 2>/dev/null)" = stopping ] && return 0
    local b cur; _kv_first_r b "$SALA_LOG_DIR/salamander-reboot.marker" boot_id; b=${b%%=*}; [ -n "$b" ] || return 1; cur=$(boot_id); [ "$b" = "$cur" ]; }
# boot_epoch → when this boot started (epoch seconds)
boot_epoch() {
    if [ -r /proc/uptime ]; then local _up _now; read -r _up _ < /proc/uptime; _now_r _now; echo $(( _now - ${_up%%.*} ))
    else sysctl -n kern.boottime 2>/dev/null | sed -E 's/.*sec = ([0-9]+).*/\1/'; fi
}
# local_human [epoch] → "21:05 UTC Sun Sep 28th" in SALA_TZ (this machine's local time when unset; the label is the zone's own), the display form
local_human() {
    local e="${1:-}" d suf o
    [ -n "$e" ] || _now_r e
    if [ "$_WHEN_TZ" = 1 ] && [[ $e =~ ^[0-9]+$ ]]; then   # the shell's own strftime (the real date for anything but an epoch, as before)
        if [ -n "$SALA_TZ" ]; then TZ="$SALA_TZ" printf -v d '%(%-d)T' "$e"; TZ="$SALA_TZ" printf -v o '%(%H:%M %Z %a %b)T' "$e"
        else printf -v d '%(%-d)T' "$e"; printf -v o '%(%H:%M %Z %a %b)T' "$e"; fi
    else
        d=$(cs_date -d "@$e" '+%-d' 2>/dev/null || cs_date -r "$e" '+%-d')
        o=$(cs_date -d "@$e" '+%H:%M %Z %a %b' 2>/dev/null || cs_date -r "$e" '+%H:%M %Z %a %b')
    fi
    case "$d" in 1|21|31) suf=st;; 2|22) suf=nd;; 3|23) suf=rd;; *) suf=th;; esac
    echo "$o ${d}${suf}"
}

# ── one driver ────────────────────────────────────────────────────────────────
# fleet_guard <verb> [args…] → 0 when this invocation may drive a fleet operation of this box, else dies.
# A recycle relaunches every pane, the invoking one included; two drivers race the same panes. So the operation queue
# (lib/op.sh) is the one driver, and a Claude session (claude_caller) is REFUSED and pointed to `sala op <verb> … --from NAME --words
# "<the owner's words>"` (a reboot is not queued: pointed to the owner running `sala reboot --go` directly). Allowed regardless: the queue's own
# runner (op_unit_caller); --dry-run / --check (read-only); and every caller that is not a Claude session: a human's pane shell, a
# plain shell, systemd (the watch and its units, cron) and the resurrect boot hook.
# SIDE SESSIONS add no guarded verb: `spawn --side` is as free as any spawn (not a fleet operation, never guarded here; a session starts
# one through the queue, `sala op spawn NAME --side …`, with the owner's words), `sala side done` writes only the caller's own record and `sala sessions
# transcript` only reads. A side session's retire is the ordinary `retire` verb, gated by lib/retire.sh on the write-up marker (--skip-writeup the one bypass).
# ops_guard <verb> <target> [args…] — fleet operations (retire, revive) go through the operation queue (the sala builder builds and
# tests; it does not run them). Applied only when a Claude session is the caller (a
# `claude` process among our ancestors): the resurrect boot hook, `sala watch` and a human shell pass untouched. A
# throwaway target named sala-test-* passes from any pane, so the sala builder can test on its own panes.
# THE OPERATION QUEUE (lib/op.sh): a verb run inside a sala-op-<id> transient unit is the queue's runner, which
# takes the recycle lock and runs one operation at a time in place of a session's pane — both guards admit it by the
# unit's name in the caller's cgroup (op_unit_caller), read from /proc/self/cgroup (SALA_CGROUP_FILE: the tests). The Bash
# guard hook (lib/guard.py) keeps its logic: a session typing the raw command is denied as before, pointed to `sala op`.
op_unit_caller() { local _cg=""; { IFS= read -r -d '' _cg < "${SALA_CGROUP_FILE:-/proc/self/cgroup}"; } 2>/dev/null || :; [[ $_cg =~ /sala-op-[0-9]+-[0-9]+\.service ]]; }   # (a grep -qE, read by the shell)
# claude_caller → 0 when a Claude session makes this call: a `claude` process among our ancestors (the walk stops at a tmux
# ancestor — launched by tmux itself, as the resurrect boot hook is, or a human's pane shell), or a pane that still names
# itself (TMUX_PANE) and runs a claude — a detached launch (setsid/nohup … &) reparented to systemd is a Claude session's
# call all the same (a detached `sala provision` from its pane once slipped past the ancestry walk)
claude_caller() {
    local p=$$ c np _a _b _c
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
        c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null || :   # (a cat and an awk per ancestor, read by the shell)
        [ "$c" = claude ] && return 0
        case "$c" in tmux*) return 1;; esac
        np=""; { read -r _a _b _c np _ < "/proc/$p/stat"; } 2>/dev/null || :; p=$np
    done
    [ -n "${TMUX_PANE:-}" ] && claude_pid_under "$(tmux display -p -t "$TMUX_PANE" '#{pane_pid}' 2>/dev/null)" >/dev/null 2>&1
}
ops_guard() {
    local verb="$1" target="$2"; shift 2
    op_unit_caller && return 0
    case "$target" in sala-test-*) return 0;; esac
    claude_caller || return 0
    fleet_guard "$verb" "$@"
}
fleet_guard() {
    local verb="$1"; shift; local a here
    op_unit_caller && return 0   # the operation queue's runner (lib/op.sh) drives it
    for a in "$@"; do case "$a" in --dry-run|--check) return 0;; esac; done
    claude_caller || return 0   # a human's shell, systemd, cron, the boot hook: no one-driver rule to hold against them
    here=""; [ -n "${TMUX_PANE:-}" ] && here=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null)
    # the verbs the queue takes (lib/op.sh, THE VERBS); adopt has no queue shape yet
    case "$verb" in
        reboot)
            die "reboot is a fleet operation, and a session never runs one itself: the operation queue does. Queue it — sala op reboot --from ${here:-<you>} --words \"<${SALA_OWNER_NAME}'s words>\" — and sala's watch runs the clean reboot protocol; sala op --plan reboot shows \`reboot --status\` first" ;;
        poweroff)
            die "a power-off is a fleet operation, and a session never runs one itself: the operation queue does. Queue it — sala op poweroff --from ${here:-<you>} --words \"<${SALA_OWNER_NAME}'s words>\" — and sala's watch runs the clean reboot protocol, ending in a power-off (the box stays off until someone powers it on); sala op --plan poweroff shows \`reboot --status\` first" ;;
        restore)
            die "restore is a fleet operation, and a session never runs one itself: the operation queue does. Queue it — sala op restore --only NAME --why \"<one line: why it is needed>\" --from ${here:-<you>} (or --item NAME#N, or board#N, for --why; ${SALA_OWNER_NAME}'s words are needed only for yourself or a sweep) — and sala's watch runs it; sala op --plan restore --only NAME shows what it would do first" ;;
        sleep|wake)
            die "$verb is a fleet operation, and a session never runs one itself: the operation queue does. Queue it — sala op $verb --only NAME (--item NAME#N (or board#N) | --why \"<one line: why>\") --from ${here:-<you>} (no ${SALA_OWNER_NAME}'s words needed)$([ "$verb" = sleep ] && echo "; to put a whole project to sleep now, your own included (it sleeps once your turn has ended), ${SALA_OWNER_NAME} has to ask: sala op sleep --project KEY --from ${here:-<you>} --words \"<${SALA_OWNER_NAME}'s words>\"") — and sala's watch runs it; sala op --plan $verb --only NAME shows what it would do first" ;;
        recycle|update|revive|retire|retire-machine|close-shell|forget-row|rename|lane|model|provision|move)
            die "$verb is a fleet operation, and a session never runs one itself: the operation queue does. Queue it — sala op $verb … --from ${here:-<you>} --words \"<${SALA_OWNER_NAME}'s words>\" — and sala's watch runs it, one operation at a time; sala op --plan $verb … shows the plan first (the recycle procedure does exactly that)" ;;
        *)  die "$verb is a fleet operation, and a session never runs one itself, and the operation queue has no '$verb' verb yet (lib/op.sh, THE VERBS). Ask ${SALA_OWNER_NAME} to run it from a plain shell" ;;
    esac
}

# ── recycle lock ──────────────────────────────────────────────────────────────
# One relaunch driver at a time: until now only a session's judgement and watch's
# pgrep kept two recycles apart, and two drivers would /exit and resume the same panes. The lock is flock(2) on
# $SALA_LOG_DIR/salamander-recycle.lock, taken on fd 9 by the command that starts a relaunch and held for its whole life
# AND its children's: the fd is inherited, so the detached driver (the sweep, then the self-worker) keeps it until both
# are done, and the kernel drops it the moment the last holder dies — no stale lock, ever. A child that must not hold it
# closes the fd (9>&-): the retry worker a recycle leaves behind (a new recycle kills it anyway) and the post-update hook.
# Takers: recycle, update's local leg (before `claude update`), a direct revive (--only and --self too), the resurrect
# post-restore revive — which waits up to 10 min for it, as does update --auto; never --dry-run, --check, --save-map,
# --map-history or the retry worker's own re-runs. A refused caller sees one line (since when, started by whom, the log)
# and exits 75 (EX_TEMPFAIL: try again later). The file carries the holder: pid of the driver, start epoch, who, log.
# Without flock(1) (the macOS base system) nothing is locked and the taker says so once.
# SHARED: the operation queue's parallel-safe operations (spawn, retire, rename; lib/op.sh, THE
# PARALLEL RULE) take it with recycle_lock_shared, several at once; the exclusive takers above wait for them all, as they did
# for the one operation that held it alone.
SALA_RECYCLE_LOCK="$SALA_LOG_DIR/salamander-recycle.lock"
recycle_lock() {  # <who> [wait-secs] → 0 holding it on fd 9 (or no flock here); 1 when someone else still holds it after the wait
    local who="$1" wait="${2:-0}" i
    command -v flock >/dev/null 2>&1 || { echo "⚠ no flock(1) on this system — relaunches are not serialized (the recycle lock needs it)" >&2; return 0; }
    mkdir -p "$SALA_LOG_DIR"; exec 9>>"$SALA_RECYCLE_LOCK"
    for ((i=0; ; i+=5)); do
        flock -n 9 && { recycle_lock_note "$who" "$$"; return 0; }
        [ "$i" -lt "$wait" ] || { exec 9>&-; return 1; }
        [ "$i" = 0 ] && echo "$(recycle_holder_line) — waiting for it (up to $((wait/60)) min)" >&2
        sleep 5
    done
}
recycle_lock_shared() {  # <who> [wait-secs] → 0 holding it SHARED on fd 9 (or no flock here); 1 when a relaunch driver still holds it exclusively after the wait
    # The queue's parallel-safe operations (lib/op.sh, THE PARALLEL RULE: spawn, retire, rename) hold the lock together: any number
    # of shared holders, never beside an exclusive one. Every relaunch driver takes it exclusively (recycle_lock: `flock -n`), so it
    # is refused while any of them runs, exactly as it was while one operation held it alone, and recycle_locked (a try for the
    # exclusive lock) still reads "locked" for every watch step that stands aside for a relaunch.
    local who="$1" wait="${2:-0}" i
    command -v flock >/dev/null 2>&1 || { echo "⚠ no flock(1) on this system — relaunches are not serialized (the recycle lock needs it)" >&2; return 0; }
    mkdir -p "$SALA_LOG_DIR"; exec 9>>"$SALA_RECYCLE_LOCK"
    for ((i=0; ; i+=5)); do
        flock -s -n 9 && { recycle_lock_note "$who" "$$"; return 0; }
        [ "$i" -lt "$wait" ] || { exec 9>&-; return 1; }
        [ "$i" = 0 ] && echo "$(recycle_holder_line) — waiting for it (up to $((wait/60)) min)" >&2
        sleep 5
    done
}
recycle_lock_note() { command -v flock >/dev/null 2>&1 || return 0; printf '%s\t%s\t%s\t%s\n' "$2" "$(date +%s)" "$1" "$SALA_LOG_DIR/salamander-revive.log" > "$SALA_RECYCLE_LOCK"; }   # <who> <pid>
recycle_lock_repid() {  # <pid> — the detached driver's pid into the holder line (the command that took the lock exits right after the detach)
    command -v flock >/dev/null 2>&1 || return 0
    local hpid hstart hwho hlog; IFS=$'\t' read -r hpid hstart hwho hlog < "$SALA_RECYCLE_LOCK" 2>/dev/null
    printf '%s\t%s\t%s\t%s\n' "$1" "${hstart:-$(date +%s)}" "${hwho:-?}" "${hlog:-$SALA_LOG_DIR/salamander-revive.log}" > "$SALA_RECYCLE_LOCK"
}
# cli_update — `claude update` under its own short lock (fd 4), so the watchdog's at-once update (`update --no-recycle`,
# which takes no recycle lock) and a recycle's own `--update` never run two updaters at once; the second waits up to
# 5 min, then runs anyway. Prints the updater's output; its exit status is the updater's.
cli_update() {
    command -v flock >/dev/null 2>&1 || { "$SALA_CLAUDE" update 2>&1 9>&-; return; }
    ( flock -w 300 4 || true; "$SALA_CLAUDE" update 2>&1 9>&- 4>&- ) 4>>"$SALA_LOG_DIR/salamander-cli-update.lock"
}
recycle_locked() { [ -e "$SALA_RECYCLE_LOCK" ] && command -v flock >/dev/null 2>&1 && ! { flock -n 9; } 9< "$SALA_RECYCLE_LOCK" 2>/dev/null; }   # → 0 while someone holds it
recycle_holder_line() {
    local hpid hstart hwho hlog; IFS=$'\t' read -r hpid hstart hwho hlog < "$SALA_RECYCLE_LOCK" 2>/dev/null
    echo "a recycle is already running since $(local_human "${hstart:-0}") (started by ${hwho:-?}, pid ${hpid:-?}) — log: ${hlog:-$SALA_LOG_DIR/salamander-revive.log}"
}
recycle_refuse() { echo "✗ $(recycle_holder_line)" >&2; exit 75; }
# invoked_by_hook → 0 when tmux itself ran this command (the resurrect post-restore hook): no tty, no pane, a tmux ancestor and no claude one
invoked_by_hook() {
    { [ -t 0 ] || [ -t 1 ]; } && return 1
    [ -z "${TMUX_PANE:-}" ] || return 1
    local p=$$ q c _a _b _c
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
        c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null; [ "$c" = claude ] && return 1
        case "$c" in tmux*) return 0;; esac
        q=$p; p=""; { read -r _a _b _c p _ < "/proc/$q/stat"; } 2>/dev/null || p=""   # field 4 of stat, as awk '{print $4}' read it
    done
    return 1
}
# _uname_r <var> → the name of the effective user: the first /etc/passwd line with this uid (getpwuid's answer for a local user), else `id -un`
_uname_r() {
    local _n _x _u _f
    { while IFS=: read -r _n _x _u _f; do [ "$_u" = "$EUID" ] && { printf -v "$1" '%s' "$_n"; return 0; }; done < /etc/passwd; } 2>/dev/null
    printf -v "$1" '%s' "$(id -un 2>/dev/null)"
}
lock_who() {  # who is relaunching, for the holder line: SALA_LOCK_WHO (watch sets it; update --auto says auto-update), the pane's session name, the boot hook, a shell
    [ -n "${SALA_LOCK_WHO:-}" ] && { echo "$SALA_LOCK_WHO"; return; }
    [ -n "${TMUX_PANE:-}" ] && tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null && return
    invoked_by_hook && { echo "the tmux-resurrect post-restore hook"; return; }
    local _un; _uname_r _un; echo "a shell ($_un)"
}

: "${SALA_FLEET_TIMEOUT:=8}"
SALA_SSH=(ssh -o ConnectTimeout=5 -o BatchMode=yes -o StrictHostKeyChecking=accept-new)
fleet_retired() {  # → the names (fleet name, OS hostname, ssh alias; lower case, a line each) of the machines the fleet names file marks retired; nothing when no file is named
    local f="${SALA_FLEET_NAMES:-}"; f="${f/#\~/$HOME}"; [ -n "$f" ] && [ -r "$f" ] || return 0
    SALA_FLEET_NAMES="$f" SALA_MACHINE_FOLLOW_MACHINES="${SALA_MACHINE_FOLLOW_MACHINES:-}" python3 "${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/machines.py" retired 2>/dev/null || true
}
fleet_self_row() {  # <os hostname> → "<fleet name> TAB <letter>" from the names file's row for it (lib/machines.py self; the letter empty for none); nothing when there is no file or no row
    local f="${SALA_FLEET_NAMES:-}"; f="${f/#\~/$HOME}"; [ -n "$f" ] && [ -r "$f" ] || return 0
    SALA_FLEET_NAMES="$f" SALA_MACHINE_FOLLOW_MACHINES="${SALA_MACHINE_FOLLOW_MACHINES:-}" python3 "${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/machines.py" self "$1" 2>/dev/null || true
}
fleet_letter() {  # <fleet name> → the board letter of the names file's row with that name (lib/machines.py letter); nothing for a letterless row, no row or no file
    local f="${SALA_FLEET_NAMES:-}"; f="${f/#\~/$HOME}"; [ -n "$f" ] && [ -r "$f" ] || return 0
    SALA_FLEET_NAMES="$f" SALA_MACHINE_FOLLOW_MACHINES="${SALA_MACHINE_FOLLOW_MACHINES:-}" python3 "${SALA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/lib/machines.py" letter "$1" 2>/dev/null || true
}
fleet_host_retired() { local r; r=$(fleet_retired); [ -n "$r" ] && printf '%s\n' "$r" | grep -qxF -- "${1,,}"; }   # <host> → 0 when the names file marks it retired
# fleet_hosts [HOST…] → the given hosts, else SALA_FLEET_HOSTS (`@fleet-names` in it = the names file's `sala-fleet-host` rows), minus this machine (by OS hostname or the fleet name of its row) and the machines the fleet names file marks retired
fleet_hosts() { local h r me; r=$(fleet_retired); me=$(fleet_self_row "${_SALA_HN,,}" | cut -f1); for h in ${@:-$SALA_FLEET_HOSTS}; do [ "$h" = "$_SALA_HN" ] && continue; [ -n "$me" ] && [ "${h,,}" = "${me,,}" ] && continue; { [ -n "$r" ] && printf '%s\n' "$r" | grep -qxF -- "${h,,}"; } && continue; echo "$h" 2>/dev/null; done; }
# fleet_shell <host> → posix (the host answers ssh, a POSIX shell), or fails when it does not answer (asleep = offline, not an
# error). The fleet is Linux and macOS, so the probe is liveness alone.
fleet_shell() {
    timeout "$SALA_FLEET_TIMEOUT" "${SALA_SSH[@]}" "$1" true >/dev/null 2>&1 || return 1
    echo posix
}

# one remote round-trip; prints "SHELL|BEFORE|AFTER|ERR" (versions = first word of `claude --version`)
remote_update() {
    local host="$1" mode="$2" shellkind out
    shellkind=$(fleet_shell "$host") || { echo "offline|||"; return; }
    out=$(timeout 180 "${SALA_SSH[@]}" "$host" 'c=$(command -v claude || echo "$HOME/.local/bin/claude"); [ -x "$c" ] || { echo "ERR|claude not found"; exit; }
            b=$("$c" --version 2>/dev/null | head -1)
            if [ "'"$mode"'" = update ]; then u=$("$c" update 2>&1) || echo "ERR|$(printf %s "$u" | tail -1)"; fi
            a=$("$c" --version 2>/dev/null | head -1); echo "V|$b|$a"' 2>&1)
    local err v b a
    err=$(printf '%s\n' "$out" | tr -d '\r' | sed -n 's/^ERR|//p' | tail -1)
    v=$(printf '%s\n' "$out" | tr -d '\r' | grep '^V|' | tail -1)
    b=$(printf '%s' "$v" | cut -d'|' -f2 | awk '{print $1}'); a=$(printf '%s' "$v" | cut -d'|' -f3 | awk '{print $1}')
    [ -n "$v" ] || err=${err:-"no answer from the update step: $(printf '%s' "$out" | tr -d '\r' | tail -1)"}
    echo "$shellkind|$b|$a|$err"
}

# ── tmux ──────────────────────────────────────────────────────────────────────
unmode() {  # $1 = pane. copy-/view-mode swallows send-keys entirely; leave it first.
    [ "$(tmux display -p -t "$1" '#{pane_in_mode}' 2>/dev/null)" = 1 ] || return 0
    tmux send-keys -X -t "$1" cancel 2>/dev/null || tmux copy-mode -q -t "$1" 2>/dev/null
}
# leave_shell_mode <pane> → 0 when the pane's input box is a ❯ box (it was, or an Escape took it out of shell mode); 1, one line on
# stderr, when it is still in shell mode or must not be touched. Claude Code's shell mode (a "!" typed at an empty box) runs what is
# typed after it as a bash command, so "/exit", "/clear" or a message typed there would run as a shell command instead of reaching the
# session; and since the draft check reads an empty "!" box as empty (Fri Oct 30th 2026), nothing else stops it. Escape on an EMPTY
# shell-mode box returns it to an empty ❯ box (measured on 2.1.312, private socket: the "!" box, placeholder and all, is a ❯ box a
# moment later). One Escape only, then a poll of up to 3 s: a second one on a ❯ box can open the CLI's rewind menu. But an Escape
# is a key like any other, so it is sent only to a pane that is IDLE with a live shell box at the bottom of the screen:
#   - busy ("esc to interrupt" showing): Escape would interrupt the turn;
#   - a dialog or panel showing (pane_prompt), or no box in the last few rows (a dialog hides the box, and a stale "───" / "! text"
#     pair above it must not be read as one): Escape would deny or dismiss it;
#   - text in the "!" box, now or by the time the box is a ❯ box again: it is someone's, and /exit typed onto it would be sent with it.
# Each of these returns 1 and sends nothing (retire --busy types into non-idle panes on purpose; for a shell box there, failing is
# right). tui_send is the one caller; the mod's exit and rename run as commands inside the CLI and type nothing; the other send-keys
# in lib/ go to a shell (rc, resume_send, shell_send) or to a panel already open (feedback).
box_is_shell() { _box_from_capture "$(tmux capture-pane -pe -t "$1" 2>/dev/null)"; [ "$_BOX_GLYPH" = "!" ]; }   # <pane> → 0 when its input box is in shell mode
leave_shell_mode() {
    local i cap plain d
    cap=$(tmux capture-pane -pe -t "$1" 2>/dev/null); _box_from_capture "$cap"
    [ "$_BOX_GLYPH" = "!" ] || return 0
    if [ "$(( _BOX_N - 1 - _BOX_AT ))" -gt 6 ]; then
        echo "leave_shell_mode: '$1' shows no live input box at the bottom of the screen (a dialog?); no Escape sent" >&2; return 1; fi
    plain=$(printf '%s\n' "$cap" | tail -30 | sed 's/\x1b\[[0-9;]*m//g')
    if printf '%s\n' "$plain" | grep -q 'esc to interrupt'; then
        echo "leave_shell_mode: '$1' is busy (esc to interrupt); no Escape sent" >&2; return 1; fi
    if pane_prompt "$1"; then echo "leave_shell_mode: '$1' shows a dialog or panel; no Escape sent" >&2; return 1; fi
    d=$(printf '%s\n' "$cap" | draft_from_capture)
    if [ -n "$d" ]; then echo "leave_shell_mode: '$1' has text in its shell box (\"$d\"); no Escape sent" >&2; return 1; fi
    tmux send-keys -t "$1" Escape
    for ((i=0; i<10; i++)); do
        sleep 0.3
        cap=$(tmux capture-pane -pe -t "$1" 2>/dev/null); _box_from_capture "$cap"
        [ "$_BOX_GLYPH" = "❯" ] || continue   # still a shell box, or no box found (a dialog, a redraw): not success, poll on
        d=$(printf '%s\n' "$cap" | draft_from_capture)
        if [ -n "$d" ]; then echo "leave_shell_mode: '$1' has text (\"$d\") after the Escape; nothing typed into it" >&2; return 1; fi
        return 0
    done
    echo "leave_shell_mode: '$1' is still in shell mode (or shows no ❯ box) after an Escape; nothing typed into it" >&2
    return 1
}
# tui_send <pane> <text> — type a command or a message into a Claude Code COMPOSER and make sure it was taken.
# Every path that types into a Claude pane goes through here (revive/recycle /exit, feedback's
# /feedback, watch's /remote-control, retire's /exit, spawn's /rename and its brief line). Three rules, each from an
# incident:
#   - text and Enter are SEPARATE sends: in one send-keys call the TUI can drop the Enter and the
#     text stays in the composer (four panes held a stale "/feedback", and
#     the next command typed into them became "/feedback/model …" and vanished without an error);
#   - never type onto someone's unsubmitted line (it would be appended and sent as one message) —
#     EXCEPT a line that is exactly a command sala itself left behind, which is cleared first;
#   - never type into a box in shell mode (an empty "!" box): leave_shell_mode sends an Escape first, and fails, typing nothing, if it stays;
#   - verify the composer is empty afterwards; one extra Enter if not; else fail loudly;
#   - one typist at a time: a flock per pane id, which the web server's idle compaction takes too (web/src/sala_web/
#     idlecompact.py, composer-locks/), so neither types into the other's half-sent line. Held 30 s by another: fail.
# THE MESSAGE MARKER (Mon Oct 12th 2026; asked for by the board for its quote-origin check). Every MESSAGE sala
# types — text the session reads as a user turn: spawn's brief line, its --prompt — goes in with `<!-- sala -->` and a
# space in front, so the transcript's line reads `<!-- sala --> Read … in full …`. The CLI records a typed message with
# origin.kind "human", the same as the owner's own, and stackshot refuses a quote attributed to the owner from a message that
# carries the marker. The rule is here, not at the call sites, so a future caller gets it without knowing of it: text
# that starts with "/" is a slash command and is typed as it is (a marker would break it, and a command is not quotable
# prose); anything else is a message. A line for a pane's SHELL (spawn's launch line) goes through shell_send, never
# here. The marker shares the message's line instead of having one of its own: a newline typed into the composer
# submits, and the two ways round that (a backslash before Enter, bracketed paste) both record `<!-- sala -->\n…` but
# leave the screen's ❯ line reading the marker alone, so the checks below could not tell a taken message from a stuck
# one (measured on 2.1.296: the backslash-Enter two-liner needed a second Enter, the one-liner went on the first). A
# marked line left in a composer is sala's own (SALA_OWN_RESIDUE): cleared and typed over, as a leftover /exit is.
SALA_MSG_MARK='<!-- sala -->'   # fixed, not a config knob: stackshot matches this exact string at the start of a recorded user message
SALA_OWN_RESIDUE="^($SALA_MSG_MARK|/(feedback|exit|remote-control|clear|rename( .*)?)$)"
tui_send() {
    local id dir="$SALA_STATE_DIR/composer-locks"
    command -v flock >/dev/null 2>&1 || { _tui_send "$@"; return; }
    id=$(tmux display -p -t "$1" '#{pane_id}' 2>/dev/null)
    mkdir -p "$dir" 2>/dev/null
    ( flock -w 30 7 || { echo "tui_send: '$1' is held by another sender; not typing \"$2\"" >&2; exit 1; }; _tui_send "$@" ) 7>>"$dir/${id:-$1}"
}
_tui_send() {
    local pane="$1" text="$2" d
    case "$text" in /*) ;; *) text="$SALA_MSG_MARK $text" ;; esac
    unmode "$pane"
    d=$(pane_draft "$pane")
    if [ -n "$d" ]; then
        # sala's own leftover in a ❯ box is cleared with C-u; in a shell box it is not (C-u there is no clear we vouch for): refused like any text
        if printf '%s' "$d" | grep -Eq "$SALA_OWN_RESIDUE" && ! box_is_shell "$pane"; then tmux send-keys -t "$pane" C-u; sleep 0.3
        else echo "tui_send: '$pane' has unsubmitted text (\"$d\"); not typing \"$text\" onto it" >&2; return 1; fi
    fi
    leave_shell_mode "$pane" || return 1   # an empty "!" box reads as no draft above, and would run the text as a bash command
    tmux send-keys -t "$pane" -l "$text"; sleep 0.8; tmux send-keys -t "$pane" Enter; sleep 1
    d=$(pane_draft_screen "$pane")   # did the keys land: the screen's question (the mod may be exiting with the pane)
    if [ "$d" = "$text" ]; then tmux send-keys -t "$pane" Enter; sleep 1; d=$(pane_draft_screen "$pane"); fi
    if [ "$d" = "$text" ]; then
        tmux send-keys -t "$pane" C-u
        echo "tui_send: '$pane' did not take \"$text\" (still in the composer after two Enters); cleared it" >&2; return 1
    fi
    return 0
}
submit() { tui_send "$@"; }   # older name, kept for callers
# shell_send <pane> <line> — type a line into a pane whose foreground program is a SHELL (spawn's launch line; the resume
# line has resume_send, with its lock). Not a composer: no marker, no draft check. Text and Enter separate, as above.
# THE STUCK LINE: an interactive bash with ble.sh, whose Enter inserts a newline instead of running the
# line when it thinks more input is queued behind it (its accept_line_threshold: the Enter looks like part of a paste) or the
# line looks incomplete, and then shows "-- MULTILINE --" under the typed line, which waits for C-j. One spawn's claude never started
# that way (the line sat there for 45 s: "claude did not start"). Not reproduced on a private tmux socket with the real ble.sh
# (24 fresh shells at once, a long line, the box loaded), so the cause is a reading of ble.sh's source, not a measurement. After
# the Enter, a settle (SALA_SHELL_SETTLE), and if the pane is still at a shell with that banner among the last lines of its screen,
# C-j is sent once (ble.sh's accept-line runs the line as it is, newline or not); a second look says whether it took. A pane
# without ble.sh never shows the banner, so nothing more is sent.
shell_stuck() {  # <pane> → 0 when the pane's foreground program is a shell and its screen's last lines carry the multiline banner
    case "$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)" in bash|sh|zsh|fish) ;; *) return 1;; esac
    tmux capture-pane -p -t "$1" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 6 | grep -qF -- '-- MULTILINE --'
}
shell_send() {
    tmux send-keys -t "$1" -l "$2"; sleep 0.3; tmux send-keys -t "$1" Enter
    sleep "${SALA_SHELL_SETTLE:-1}"
    shell_stuck "$1" || return 0
    tmux send-keys -t "$1" C-j
    sleep "${SALA_SHELL_SETTLE:-1}"
    if shell_stuck "$1"; then echo "shell_send: '$1' still shows the multiline banner after C-j; the line may not have run" >&2; fi
    return 0
}
# pane_prompt <pane> → 0 when a terminal-only prompt/modal is visible (feedback-draft review, survey,
# permission or question dialog). Keys typed into such a pane are QUEUED as a message that fires when
# the prompt clears — once that turned a recycle's /exit into an unattended exit with no resume.
# Never type while one is showing. The pattern is SALA_PROMPT_RE, one place: the stuck-question watch
# (lib/watch.sh) reads the same last 30 lines with it, so what it posts is exactly what every relaunch waits out.
SALA_PROMPT_RE='Switch model|Send feedback|Draft preview|Turn off Claude-drafted|Send without reviewing|Any key to continue|Do you want to|\(esc to|Press Enter|❯ [0-9]+\.|Yes, and|No, and|quality survey|drafted: |unsent feedback draft|Feedback drafts'
# A choice window with no permission wording (the /model, /theme, /resume and /config pickers, a trust or login window) ends in a footer
# line, the last one on the screen. Only the last two non-blank lines are read for it (a footer wrapped on a narrow pane runs onto two):
# "Esc to cancel" quoted higher up the conversation is no window. Claude Code 2.1.358's folder-trust and theme questions have unnumbered
# rows and write their footers in lower case ("enter to confirm · esc to cancel", "· enter to continue ·").
SALA_CHOICE_FOOTER_RE='Esc to (cancel|close|go back)|Enter to select|esc to cancel|enter to continue'
pane_prompt() {
    local scr; scr=$(tmux capture-pane -p -t "$1" 2>/dev/null)
    tail -30 <<< "$scr" | grep -qE "$SALA_PROMPT_RE" && return 0
    grep -v '^[[:space:]]*$' <<< "$scr" | tail -2 | grep -qE "$SALA_CHOICE_FOOTER_RE"
}
# THE EXIT DIALOG. /exit in a session that still has a background shell, monitor or subagent opens the CLI's own dialog: the title
# "Background work is running", "The following will stop when you exit:", one row per task, then the choices "Exit and stop tasks",
# "Move to background and exit" (2.1.34x; older builds have two choices) and "Stay", and a footer whose wording differs by build.
# It is read from the BOTTOM of the whole visible screen, never from a fixed number of lines: a narrow pane wraps each task onto two
# or more rows, so the title sits far above the choices, and with a long enough list it scrolls off. The screen must END in the
# dialog: an optional footer and hint line, above them numbered rows 1 to n with the cursor "❯" on one, the first starting "Exit" and the last
# "Stay". Then either the title on a line of its own above them, or (the title scrolled off) the first row is exactly "Exit and stop
# tasks". Ending there is what keeps conversation text that quotes the dialog out: the composer is drawn below a quote.
# Esc is "Stay" and loses nothing. This is the one reading of it: exit_wait (lib/revive.sh) answers it for a relaunch, and the
# stuck-question watch (lib/stuck.sh) leaves it out of its questions and answers it itself when a relaunch did not.
# exit_dialog_in reads a screen on stdin; pane_exit_dialog <pane> reads a pane. 0 = the dialog is showing.
exit_dialog_in() {
    grep -v '^[[:space:]]*$' | sed 's/\xc2\xa0/ /g; s/[│┃]/ /g; s/[[:space:]]*$//' | awk '
        { L[NR] = $0 }
        END {
            i = NR
            # under the last choice: the footer, wrapped as far as the pane is narrow, and any hint line; never a composer, a reply or a rule
            for (f = 0; f < 5 && i && L[i] !~ /^[ ]*(❯[ ]+)?[1-9]\.[ ]/; f++) { if (L[i] ~ /^[ ]*(❯|●|⎿|───)/) exit 1; i-- }
            want = 0; cur = 0; n = 0; more = ""; gap = 0
            for (; i; i--) {
                if (L[i] ~ /^[ ]*(❯[ ]+)?[1-9]\.[ ]/) {
                    t = L[i]; if (t ~ /❯/) cur++
                    sub(/^[ ]*(❯[ ]+)?/, "", t); num = t + 0; sub(/^[1-9]\.[ ]+/, "", t)
                    if (want && num != want) exit 1
                    t = t more; more = ""; gap = 0
                    if (!want) last = t
                    first = t; n++; want = num - 1
                    if (num == 1) break
                } else {   # only a wrapped row may sit between the choices
                    if (++gap > 3 || L[i] ~ /^[ ]*(❯|●|⎿|───)/) exit 1
                    t = L[i]; sub(/^[ ]+/, "", t); more = " " t more
                }
            }
            if (!i || n < 2 || cur != 1 || first !~ /^Exit/ || last !~ /^Stay/) exit 1
            if (first == "Exit and stop tasks") exit 0
            for (i--; i; i--) if (L[i] ~ /^[ ]*Background work is running$/) exit 0
            exit 1
        }'
}
pane_exit_dialog() { tmux capture-pane -p -t "$1" 2>/dev/null | exit_dialog_in; }
# scrub_text (stdin → stdout) — text bound for a post or a log with anything that looks like a secret masked as "…": a
# `token=`, `key:` or `password=` value (reauth.sh's masking of a failed login's output, widened), the known key and token
# shapes (sk-ant-…, sk-…, xox?-…, gh?_…, github_pat_…, AKIA…, a JWT, a Slack webhook url) and any long opaque run (32+ hex
# digits, 40+ base64-ish characters with no "/": a path is never one). The stuck-question watch passes a dialog's text
# through it before hashing, logging or posting it: a permission dialog shows the command as typed, secrets included.
SALA_SCRUB_PY='import re
_re = re
_Q = r"\"[^\"]*\"|\x27[^\x27]*\x27|“[^”]*”|‘[^’]*’"   # a value in quotes (straight or curly) is one value, spaces and all
_KW = r"tokenvalue|secretvalue|secrettext|secretkeybase|token|secret|passw(?:or)?d|pass(?:phrase)?|pwd|key|auth(?:orization)?|cred(?:ential)?s?"   # a name holds one of these as the end of a word: keyboard, passenger and author do not
_NAME = r"(?<![A-Za-z0-9_.-])(?![A-Za-z0-9_.-]{0,120}[_.-](?:file|files|path|dir|policy|mode|name)=)([A-Za-z0-9_.-]{0,120}?(?:" + _KW + r")s?\d*(?:[_.-][A-Za-z0-9]{1,40}){0,6}=)"   # every repeat is bounded, so a long run of name characters with no = after it is read in a fixed number of steps (a name longer than that is not matched)
def scrub(t):
    t = re.sub(r"(?i)((?:api[_-]?key|access[_-]?key|secret|token|password|passwd|pwd|credential|authorization|code)s?)(\s*[=:]\s*)(?:bearer\s+)?(?:" + _Q + r"|\S+)", r"\1\2…", t)
    t = re.sub(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}", "bearer …", t)
    t = re.sub(r"https://hooks\.slack\.com/\S+", "https://hooks.slack.com/…", t)
    t = re.sub(r"\b(?:sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{16,}|xox[abeoprs]-[A-Za-z0-9-]{8,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})", "…", t)
    t = re.sub(r"\b[A-Fa-f0-9]{32,}\b", "…", t)
    t = re.sub(r"(?<![A-Za-z0-9+=_/.-])(?=[A-Za-z0-9+=_-]*\d)(?=[A-Za-z0-9+=_-]*[A-Za-z])[A-Za-z0-9+=_-]{40,}(?![A-Za-z0-9+=_/.-])", "…", t)
    t = re.sub(r"(?i)(?<![A-Za-z0-9_])((?:c|s|code|state|nonce)=)(?:" + _Q + r"|[^\s&\"\x27]+)", r"\1…", t)
    t = re.sub(r"(?i)" + _NAME + r"(?:" + _Q + r"|\S+)", r"\1…", t)
    t = re.sub(r"(?i)(?<![A-Za-z0-9_-])(--?(?:[a-z0-9]+[-_])*(?:token|secret|password|passwd|passphrase|pwd|pass|api[-_]?key|key|auth|credentials?|cred))(?![A-Za-z0-9_-])(\s+)(?!--[A-Za-z]|-[A-Za-z](?![A-Za-z0-9_]))(?:" + _Q + r"|\S+)", r"\1\2…", t)
    return t
class _Tr:   # stands in for re while a masking function runs: it records which source characters (index into ids) each substitution replaced
    def sub(self, pat, repl, text):
        out, ids, pos = [], [], 0
        for m in _re.finditer(pat, text):
            a, b = m.span(); r = repl(m) if callable(repl) else m.expand(repl); mt = m.group(0); k = 0
            while k < min(len(r), len(mt)) and r[k] == mt[k]: k += 1
            out += [text[pos:a], r]; ids += self.ids[pos:a] + self.ids[a:a + k] + [None] * (len(r) - k)
            self.hit.update(x for x in self.ids[a + k:b] if x is not None)
            pos = b
        out.append(text[pos:]); ids += self.ids[pos:]; self.ids = ids
        return "".join(out)
def scrub_lines(lines, fn=None):
    # A pane wraps a long line mid-word, so a secret can be cut in two by a line break and never be whole on either line. fn (scrub) therefore
    # reads the lines joined every way a wrap can have cut them: each line alone, all spaced, all glued and each run of consecutive lines glued
    # with nothing and the rest spaced. Every line is returned with the characters any form replaced gone ("…" for a run). A glued form may
    # not eat the first word of the next line unless the line before it is still open (no secret ends at its end), the word looks like part
    # of a secret (a digit, a symbol, a capital inside it) or the line before it is as long as the pane draws: a secret whole on its own
    # line leaves the line under it as it was.
    # A text of more than 40 lines is read in windows of 40 lines that overlap by 10 (a secret wraps over two or three lines, so every run of up
    # to 10 lines is whole in one window); a text of more than 3000 lines is read line by line and as one whole text only.
    fn = fn or scrub
    n = len(lines); hit = set()
    if n > 3000: hit = _hits(lines, fn, True)
    elif n <= 40: hit = _hits(lines, fn)
    else:
        w = 0
        while True:
            hit |= {(w + k, c) for k, c in _hits(lines[w:w + 40], fn)}
            if w + 40 >= n: break
            w += 30
    out = []
    for k, l in enumerate(lines):
        o, prev = "", False
        for c, ch in enumerate(l):
            if (k, c) in hit:
                if not prev: o += "…"
                prev = True
            else: o += ch; prev = False
        out.append(o)
    return out
def _hits(lines, fn, single=False):   # the (line, column) of every character fn replaces in the lines, read the ways scrub_lines says
    global re
    n = len(lines); longest = max(map(len, lines), default=0)
    def run(text, ids):
        global re
        tr = _Tr(); tr.ids = ids; tr.hit = set(); re = tr
        try: same = fn(text) == text
        finally: re = _re
        return set() if same else tr.hit
    def form(i, j):
        text, ids = "", []
        for k, l in enumerate(lines):
            text += l; ids += [(k, c) for c in range(len(l))]
            if k < n - 1 and not i <= k < j: text += " "; ids.append(None)
        return run(text, ids)
    base = set() if single else form(0, -1)
    for k, l in enumerate(lines): base |= run(l, [(k, c) for c in range(len(l))])
    hit = set(base)
    if single: return hit
    for i, j in [(0, n - 1)] + [(i, j) for i in range(n) for j in range(i + 1, n) if sum(map(len, lines[i:j + 1])) <= 400]:
        extra = form(i, j) - base
        for b in range(i, j):
            nxt = lines[b + 1]; t = next((c for c, ch in enumerate(nxt) if ch.isspace()), len(nxt))
            word = {(b + 1, c) for c in range(t)} & extra
            if not word: continue
            if not lines[b]: extra -= word; continue   # a pane never wraps a line onto a blank one: the word after a blank line is a new paragraph
            open_ = (b, len(lines[b]) - 1) not in base
            full = len(lines[b]) >= 40 and len(lines[b]) >= 0.85 * longest
            cont = b > i and any((b, c) in extra for c in range(len(lines[b])))   # this line is itself the middle of the secret: it goes on only if the pane filled it
            if cont: ok = full
            else: ok = open_ or full or _re.search(r"[0-9_+/=-]|.[A-Z]", nxt[:t])
            if not ok: extra -= word
        hit |= extra
    return hit
def scrub_all(t):   # a text of lines: each line, the lines joined and the lines glued are read (scrub_lines), then the whole as it is
    crlf = "\r\n" in t and "\n" not in t.replace("\r\n", "")   # every line break is CRLF: read as LF (a \r would end a value early), written back as CRLF
    if crlf: t = t.replace("\r\n", "\n")
    L = t.split("\n"); tail = 0
    while len(L) > 1 and L[-1] == "": L.pop(); tail += 1   # a text that ends in a line break has no last line of its own
    if len(L) > 1: t = "\n".join(scrub_lines(L)) + "\n" * tail
    t = scrub(t)
    return t.replace("\n", "\r\n") if crlf else t'
_has_nonascii() { local LC_ALL=C; [[ $1 == *[!$'\001'-$'\177']* ]]; }   # any byte above 0x7f (python's (?i) folds ſ onto s and ı onto i, which the fast path's ASCII words would miss)
# _scrub_sed — scrub_text's fallback when python3 is missing or fails: the same shapes through sed, so a text is never passed on whole or lost
_scrub_sed() {
    sed -E \
        -e 's/((api[_-]?key|access[_-]?key|secret|token|password|passwd|pwd|credential|authorization|code)s?[[:space:]]*[=:][[:space:]]*)(bearer[[:space:]]+)?("[^"]*"|[^[:space:]]+)/\1…/Ig' \
        -e 's/\bbearer[[:space:]]+[A-Za-z0-9._~+\/=-]{8,}/bearer …/Ig' \
        -e 's#https://hooks\.slack\.com/[^[:space:]]+#https://hooks.slack.com/…#g' \
        -e 's/\b(sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{16,}|xox[abeoprs]-[A-Za-z0-9-]{8,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|AKIA[0-9A-Z]{16})/…/g' \
        -e 's/\b[A-Fa-f0-9]{32,}\b/…/g' \
        -e 's/(^|[^A-Za-z0-9_])((c|s|code|state|nonce)=)[^[:space:]&]+/\1\2…/Ig' \
        -e 's/(^|[^A-Za-z0-9_.-])([A-Za-z0-9_.-]*(token|secret|key|pass|pwd|auth|cred)[A-Za-z0-9_.-]*=)[^[:space:]]+/\1\2…/Ig' \
        -e 's/(--?[A-Za-z0-9_-]*(token|secret|password|passwd|pwd|pass|key|auth|cred)[[:space:]]+)[^-[:space:]][^[:space:]]*/\1…/Ig'
}
scrub_text() {   # text that holds none of the words or shapes the patterns need goes through as it is, with no python start
    local t out; IFS= read -r -d '' t || :
    if [[ ${t,,} =~ api|access|secret|token|passw|pwd|credential|authorization|code|bearer|hooks\.slack|sk-|xox|gh[pousr]_|github_pat_|akia|eyj|=|--|key|pass|auth|cred ]] \
        || [[ $t =~ [A-Za-z0-9+=_-]{32} ]] || [[ ${t%$'\n'} == *$'\n'* ]] || [[ ${t%$'\r\n'} == *$'\r'* ]] || _has_nonascii "$t"; then
        # (the x after the python's output keeps its last newlines through $( ); a python that is missing or fails sends the text through sed instead, and this returns 0 either way)
        if out=$(printf '%s' "$t" | python3 -c "$SALA_SCRUB_PY"$'\nimport sys\nsys.stdout.write(scrub_all(sys.stdin.read()))' 2>/dev/null && printf x) && [[ $out == *x ]]; then printf '%s' "${out%x}"
        else printf '%s' "$t" | _scrub_sed; fi
    else printf '%s' "$t"; fi
    return 0
}
# send_feedback_drafts <pane> [uuid] — drain queued Claude-drafted feedback through the /feedback panel, report only
# (no transcript) BEFORE /exit; see lib/feedback.sh. Fails when that conversation still has a queued draft afterwards:
# the caller says so and goes on (the draft is a file that outlives the relaunch), and its /exit stops at the drafts gate,
# which drafts_gate_pass passes.
# Not while the auto mode window is up (it could not be answered): the drain's Enter could pick "Yes" there. 1 then only with a draft queued.
send_feedback_drafts() {
    if auto_mode_question_key "$1" >/dev/null; then ! drafts_queued "${2:-}"; return; fi
    "$SALA_BIN" feedback drain "$1" ${2:+"$2"}
}
# THE DRAIN'S OWN STAMP. The /feedback panel moves the registry row's statusUpdatedAt, so right after sala's own send an idle pane
# reads "idle for only 2s", and the Stop hook's record, filed under the old stamp, is no longer read. drain_mark before the
# drain, drain_settle after it and before the idle check. A turn can end with no Stop hook (an interrupt, an API error) and leave
# the record's id as it was, so a marked pane that shows work since the mark (drain_new_work) is held and its record stays.
# drain_mark <var> <claude-pid> <uuid> → in <var>, "<idle stamp> <record id or -> <epoch> <transcript bytes> <work child pid>…" of a
# pane that is idle and has a draft queued; else empty
drain_mark() {
    local _dm="" _did="" _dat _dt _dn=0 _dk
    printf -v "$1" '%s' ""
    drafts_queued "$3" || return 0
    registry_field_r _dm "$2" statusUpdatedAt; _kv_first_r _did "$SALA_BUSY_DIR/$3" id
    _now_r _dat; _dt=$(transcript_for_uuid "$3"); [ -z "$_dt" ] || _dn=$(($(wc -c < "$_dt")))
    _dk=$(work_children "$2" | tr '\n' ' ')
    [ -n "$(is_idle_reason "$2")" ] || printf -v "$1" '%s' "$_dm ${_did:--} $_dat $_dn $_dk"
}
# drain_new_work <claude-pid> <uuid> <epoch> <transcript bytes> [work child pid…] → 0 when something shows work since the mark: a work
# child that was not there, a file written in a scratch folder of the session (or a folder that cannot be searched), or a model
# answer added to the transcript (a turn ran)
drain_new_work() {
    local pid="$1" uuid="$2" since="$3" size="$4" k d f had; shift 4; had=" $* "
    for k in $(work_children "$pid"); do [[ $had == *" $k "* ]] || return 0; done
    while IFS= read -r d; do
        [ -d "$d" ] || continue
        f=$(find "$d" -type f -newermt "@$((since - 1))" -print -quit 2>/dev/null) || return 0
        [ -z "$f" ] || return 0
    done < <(session_scratch_dirs "$pid" "$uuid")
    f=$(transcript_for_uuid "$uuid"); [ -n "$f" ] || return 1
    grep -q '"type":"assistant"' < <(tail -c "+$((size + 1))" "$f" 2>/dev/null)   # no pipe: under pipefail an early match reads as none
}
# drain_settle <claude-pid> <uuid> <mark> — for a marked pane under a new stamp: the settle is waited out, then the old stretch's
# record moves to that stamp. 1: the caller holds the pane, the record where it was: a turn is running or one ended during the drain,
# the row changed during the wait, or there is new work. The idle check alone would not do: for a pane that said ready, or a paused
# one, it looks at the settle and not at a new child.
drain_settle() {
    local was id since size kids st stamp now age i
    read -r was id since size kids <<< "$3"; [ -n "$was" ] || return 0
    registry_field_r st "$1" status; registry_field_r stamp "$1" statusUpdatedAt
    [ "$stamp" != "$was" ] && [ "$st" != shell ] || return 0   # an unmoved stamp, or a row at 'shell' (a parked pane's too): left to the idle check
    _kv_first_r now "$SALA_BUSY_DIR/$2" id
    [ "$st" = idle ] && [ "${now:--}" = "$id" ] || return 1
    for ((i = 0; i < SALA_IDLE_SETTLE; i++)); do
        _stamp_age_r age "$stamp"; [ "$age" -lt "$SALA_IDLE_SETTLE" ] || break
        sleep 1
        registry_field_r now "$1" statusUpdatedAt; [ "$now" = "$stamp" ] || break
    done
    # the row first, the work after it: a turn that stamps the row after this read leaves the moved record unread
    registry_field_r st "$1" status; registry_field_r now "$1" statusUpdatedAt
    [ "$st" = idle ] && [ "$now" = "$stamp" ] || return 1
    ! drain_new_work "$1" "$2" "$since" "$size" $kids || return 1
    ! _busy_current "$1" "$2" "$was" >/dev/null || busy_stamp "$2" "$id" "$stamp" || :
}
# THE DRAFTS GATE AND PANEL (the CLI's own screens; lib/feedback.sh describes them).
# drafts_panel_up <pane> → 0 when the /feedback drafts panel is showing, in any state: its header or one of its footers (a
# long review scrolls the header off, and its first view has no footer)
SALA_DRAFTS_PANEL_RE='^ *Feedback drafts *$|d to discard · Esc|Enter to write new feedback|Any key to continue'
drafts_panel_up() { tmux capture-pane -p -t "$1" 2>/dev/null | grep -qE "$SALA_DRAFTS_PANEL_RE"; }
# drafts_gate_up <pane> → 0 when the exit-time gate is showing: "You have N unsent feedback draft(s)", its footer
# "Enter to review & send · Esc to discard and exit" among the screen's last lines. Esc THERE DELETES the session's drafts
drafts_gate_up() { tmux capture-pane -p -t "$1" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 3 | grep -qF 'Esc to discard and exit'; }
# drafts_gate_pass <pane> → 0 when the gate was showing and was left with every draft kept: Enter opens the drafts list
# (nothing is sent: only a review's send line sends), Esc closes that list and the pending exit goes on. 1: no gate, or
# the panel never came or never closed (the caller's exit wait runs on; nothing was discarded). Esc is typed again only
# when the list is still up 3 s later: a spare one would reach the shell the exit leaves behind, ahead of the resume line
drafts_gate_pass() {
    local i escapes=0 last=0
    drafts_gate_up "$1" || return 1
    tmux send-keys -t "$1" Enter
    for ((i=1; i<=30; i++)); do
        sleep 0.5
        # at a shell: the exit went through (no key goes into a shell, whatever its screen still shows)
        case "$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)" in bash|sh|zsh|fish) [ "$escapes" -gt 0 ]; return;; esac
        drafts_gate_up "$1" && continue
        if ! drafts_panel_up "$1"; then [ "$escapes" -gt 0 ] && return 0; continue; fi
        [ "$escapes" = 0 ] || [ $((i - last)) -ge 6 ] || continue
        [ "$escapes" -lt 3 ] || break
        sleep 0.5; drafts_gate_up "$1" && continue
        tmux send-keys -t "$1" Escape; escapes=$((escapes + 1)); last=$i
    done
    return 1
}
# wait_exit <pane> <secs> → wait_for shell after an /exit, passing the drafts gate when the exit stops there
wait_exit() {
    local t=0
    while [ "$t" -lt "$2" ]; do
        wait_for "$1" shell 2 && return 0
        drafts_gate_pass "$1" || :
        t=$((t + 2))
    done
    wait_for "$1" shell 1
}
# prompt_clears <pane> [secs] → 0 once no terminal-only prompt is visible (polls; the /feedback panel
# the drain just closed, or a modal the user is dismissing, needs a moment). Never a single snapshot.
# pane_draft <pane> → prints text the user has TYPED BUT NOT SUBMITTED in the composer, if any.
# Typing /exit into such a pane appends to that line and submits the lot as a message, losing what
# they wrote (a builder once sat with a cue unsent). Never type into a
# pane that has one; report it and move on — clearing it would discard their words.
# The mod is asked too (its prompt.read sees the prompt box itself, no screen involved), and the screen is still
# read: the composer counts as holding a draft when EITHER says so — a draft typed on claude.ai and not sent has not been
# seen in prompt.read yet, and losing the owner's words is the worst outcome. The mod's text is printed when it has one.
# The pane's claude: the caller's pid when it has one, else claude_pid_registered under the pane. Not found: the screen alone, as before.
# Logged only when a mod that has a stamp gave no answer: drafts are polled (the self-worker asks every second), and the
# mod-or-keys rate shows in the exit and rename lines.
pane_draft() {  # <pane> [claude-pid]
    local mod="" cpid="${2:-}" rc
    [ -n "$cpid" ] || cpid=$(claude_pid_registered "$(tmux display -p -t "$1" '#{pane_pid}' 2>/dev/null)" 2>/dev/null)
    if [ -n "$cpid" ]; then
        mod_request "$cpid" draft; rc=$?
        if [ "$rc" = 0 ]; then mod=$(mod_reply_field "$MOD_REPLY" text | tr '\n' ' ' | sed 's/[[:space:]]*$//')
        elif [ "$rc" = 4 ]; then mod_log "draft $(_mod_who "$1") via screen only ($MOD_WHY)"; fi
    fi
    if [ -n "$mod" ]; then printf '%s\n' "$mod"; else pane_draft_screen "$1"; fi
}
pane_draft_screen() { tmux capture-pane -pe -t "$1" 2>/dev/null | draft_from_capture; }   # <pane> → the screen's reading alone
# draft_from_capture (stdin: `capture-pane -e` output) → the user's unsubmitted text, or empty.
# Claude Code shows a SUGGESTED next prompt in the empty composer, rendered dim (SGR 2 … SGR 0/22);
# plain `capture-pane -p` strips the attribute, so a suggestion looked exactly like typed input and
# panes were refused for "drafts" nobody wrote. Dim text is dropped here;
# only non-dim text on the input line counts. Typing over a suggestion replaces it, so it is safe.
_sgr_strip_r() {  # <var> <text> → the text without its SGR sequences (ESC [ digits ; m)
    local _s=$2
    while [[ $_s == *$'\e['* ]]; do
        if [[ $_s =~ $'\e'\[[0-9\;]*m ]]; then _s=${_s/"${BASH_REMATCH[0]}"/}; else break; fi
    done
    printf -v "$1" '%s' "$_s"
}
_lstrip_r() {  # <var> → the variable without its leading white space (a no-break space counts)
    local _v="${!1}"
    while [[ $_v == [[:space:]]* || $_v == $'\xc2\xa0'* ]]; do
        if [[ $_v == $'\xc2\xa0'* ]]; then _v=${_v#$'\xc2\xa0'}; else _v=${_v#?}; fi
    done
    printf -v "$1" '%s' "$_v"
}
# _box_from_capture <capture-pane -e text> → sets _BOX_GLYPH (❯ or !, empty when there is no input line), _BOX_LINE (that screen line,
# raw), _BOX_AT (its index in the capture) and _BOX_N (the capture's line count). The input line is found by the box it sits in (Claude
# Code draws it between two horizontal rules): the line right under one of the LAST TWO rules on the screen (the box's top rule, and
# the bottom rule with the footer under it; older rules are scrollback and never looked at, a stale "───" / "! warning" pair above a
# dialog among them), bottom-up, and the first that forms a box wins: a line starting with the prompt mark ❯, or with the shell-mode
# mark ! (any text may follow, "!ls" too). Under the BOTTOM-MOST rule a ! line counts only when the line after it is a rule or the
# capture ends there, and it is not under the CLOSING rule of the box above: the bottom-most rule is that when the rule before it has a
# ❯ or ! line under it (blank rows between them, a paragraph break in the draft, included). The line under a closing rule on the last
# row is a notice ("! Auto-update failed", "! for shortcuts"), not a box. Under the rule before it (the box's top rule) a ! line is the
# box whatever follows, so a wrapped or multi-row ! draft counts, and no rule above is looked at, so a stale ❯ or ! line under an
# older rule hides nothing. The footer hint "! for shell mode" (or
# "bash mode") is skipped by its words. A capture with no rule at all (the fake claude's bare "❯ ", a test's one-line input), or none
# of the last two with a mark under it, keeps the old reading: the last screen line that starts with ❯ (a ! box is not looked for
# there, and neither is the # memory-mode box, if the CLI has one: that box falls back to the old reading too, and nothing here is
# built for it). Assumption (2.1.312): nothing draws a rule below the footer, so the box is always within the last two rules. A box
# whose bottom rule is off the screen, with an older ❯ or ! line under the rule before it, would read that rule as closing: not
# seen (the footer is always drawn under the bottom rule).
# Fri Oct 30th 2026: a pane in shell mode with nothing typed ("!" and a no-break space) has no ❯ in its box, so the old reading took
# the last ❯ line ABOVE the box, a prompt already submitted, as typed text, and revive skipped the pane for 135 minutes.
_box_from_capture() {
    local line plain i j n first p last="" at=-1 glyph="" lo cnt closing re='^![[:space:]]+for[[:space:]]+(shell|bash)[[:space:]]+mode'
    local -a raw=() pl=() rules=()
    while IFS= read -r line || [ -n "$line" ]; do
        _sgr_strip_r plain "$line"; _lstrip_r plain
        raw+=("$line"); pl+=("$plain")
        [[ $plain == '───'* ]] && rules+=("$(( ${#pl[@]} - 1 ))")
        [[ $plain == '❯'* ]] && { last=$line; glyph="❯"; at=$(( ${#pl[@]} - 1 )); }
    done <<< "$1"
    n=${#pl[@]}; cnt=${#rules[@]}; lo=$(( cnt - 2 )); [ "$lo" -ge 0 ] || lo=0
    for ((i=cnt-1; i>=lo; i--)); do   # the bottom-most box wins; older rules are scrollback
        first=$(( rules[i] + 1 )); [ "$first" -lt "$n" ] || continue
        plain=${pl[first]}
        if [[ $plain == '❯'* ]]; then last=${raw[first]}; glyph="❯"; at=$first; break; fi
        [[ $plain == '!'* ]] || continue
        [[ $plain =~ $re ]] && continue
        # Only the bottom-most rule can have a notice under it (the last row, where the footer sits). The top rule of the pair
        # is a box's own: its ! line is the box whatever follows (a wrapped or multi-row draft), and no rule above it is looked at.
        closing=0
        if [ "$i" -eq "$((cnt-1))" ]; then
            if [ "$((first + 1))" -lt "$n" ] && [[ ${pl[first+1]} != '───'* ]]; then continue; fi   # something else follows: a notice, not a box
            if [ "$i" -gt 0 ]; then   # does this rule close the box under the previous rule? Then the line under it is a notice
                p=$(( rules[i-1] + 1 ))
                if [[ ${pl[p]} == '❯'* ]]; then closing=1   # a ❯ box under the previous rule: this is its bottom rule, however many blank rows (a paragraph break in the draft) lie between
                elif [[ ${pl[p]} == '!'* ]] && ! [[ ${pl[p]} =~ $re ]]; then closing=1   # a ! box likewise (a multi-paragraph shell draft)
                fi
            fi
        fi
        [ "$closing" = 0 ] || continue
        last=${raw[first]}; glyph="!"; at=$first; break
    done
    _BOX_GLYPH=$glyph; _BOX_LINE=$last; _BOX_AT=$at; _BOX_N=$n
}
# _box_spans → reads _BOX_LINE (set by _box_from_capture) and sets _BOX_TYPED (its non-dim text, cleaned: attributes, mark and
# outer white space gone) and _BOX_DIMS (its dim spans, one per line, each cleaned the same way). The line is walked escape by
# escape with the attributes tracked (dim on by 2, off by 22 or a reset; reverse on by 7, off by 27 or a reset; a 38/48/58 colour's
# own parameters skipped, so the 2 in `38;2;r;g;b` is no dim), so tmux's combined forms (`0;2`, `2;7`) count as the dim they are.
# Two kinds of cell of Claude Code's own placeholder are not typed text:
#   - the dim text itself (a suggestion);
#   - the CURSOR CELL: Claude Code draws the placeholder with its first character reverse-video (the cursor sits on it) and the
#     rest dim (`ESC[7mO ESC[0;2mnce fixed…` in a capture-pane -e of tmux 3.6). A reverse-video run right before a dim run is the
#     first character of that dim text, so it joins it. A reverse-video cell anywhere else (the cursor after typed text, on a
#     typed character) is not followed by dim text and stays typed text, as before.
_box_spans() {
    local rem=$_BOX_LINE dim=0 rev=0 txt params p k i n cur="" l
    local -a st=() sd=() sr=() ps=()
    _BOX_TYPED=""; _BOX_DIMS=""
    while [ -n "$rem" ]; do
        if [[ $rem == $'\e['* ]]; then
            if [[ $rem =~ ^$'\e'\[([0-9\;]*)m ]]; then
                params=${BASH_REMATCH[1]}; rem=${rem:${#BASH_REMATCH[0]}}
                ps=(); [ -z "$params" ] || IFS=';' read -ra ps <<< "$params"
                [ "${#ps[@]}" -gt 0 ] || ps=("")
                for ((k=0; k<${#ps[@]}; k++)); do
                    p=${ps[k]}
                    case $p in
                        ""|0|00) dim=0; rev=0 ;;
                        2|02) dim=1 ;;
                        22) dim=0 ;;
                        7|07) rev=1 ;;
                        27) rev=0 ;;
                        38|48|58) case ${ps[k+1]:-} in 5) k=$((k+2)) ;; 2) k=$((k+4)) ;; esac ;;
                    esac
                done
                continue
            fi
            txt=$'\e'   # some other escape sequence: left in the text, as it always was
        else
            txt=${rem%%$'\e'*}
        fi
        rem=${rem:${#txt}}
        st+=("$txt"); sd+=("$dim"); sr+=("$rev")
    done
    n=${#st[@]}
    for ((i=0; i<n; i++)); do
        if [ "${sd[i]}" = 1 ] || { [ "${sr[i]}" = 1 ] && [ "$((i+1))" -lt "$n" ] && [ "${sd[i+1]}" = 1 ]; }; then
            cur+=${st[i]}
        else
            _box_dim_run "$cur"; cur=""
            _BOX_TYPED+=${st[i]}
        fi
    done
    _box_dim_run "$cur"
    _box_clean_r l "$_BOX_TYPED"; _BOX_TYPED=$l
}
_box_clean_r() {  # <var> <text> → the text without attributes, no-break spaces as spaces, the box mark and outer white space dropped
    local _l=$2
    _sgr_strip_r _l "$_l"; _l=${_l//$'\xc2\xa0'/ }; _lstrip_r _l
    [[ $_l == "$_BOX_GLYPH"* ]] && _l=${_l#"$_BOX_GLYPH"}
    _lstrip_r _l
    while [[ $_l == *[[:space:]] ]]; do _l=${_l%?}; done
    printf -v "$1" '%s' "$_l"
}
_box_dim_run() {   # <one dim run> → appended to _BOX_DIMS, cleaned, when anything is left of it
    local l
    [ -n "$1" ] || return 0
    _box_clean_r l "$1"
    [ -z "$l" ] || _BOX_DIMS+="${_BOX_DIMS:+$'\n'}$l"
}
# _box_menu <capture> → 0 when the line _box_from_capture found is the selected row of a menu or dialog (`❯ 1. Exit and stop tasks`,
# with the other numbered choices or "Esc to cancel" under it), not the composer: nothing is typed there. Fri Dec 4th 2026: a pane
# left at the "Background work is running" dialog read as a draft "1. Exit and stop tasks" and its relaunch was refused.
_box_menu() {
    local plain l i=0 sel prev=""
    _sgr_strip_r plain "$_BOX_LINE"; plain=${plain//$'\xc2\xa0'/ }; _lstrip_r plain   # the CLI draws a no-break space after the ❯
    [[ $plain =~ ^❯[[:space:]]*[0-9]+\.[[:space:]] ]] || return 1
    while IFS= read -r l || [ -n "$l" ]; do
        # a row right under a rule is the composer's first row (the box's top rule): its later rows are the draft's own, never a menu's.
        # Not sure → a draft: typing /exit onto unsent text loses it
        if [ "$i" -eq "$_BOX_AT" ]; then _sgr_strip_r sel "$prev"; _lstrip_r sel; [[ $sel == '───'* ]] && return 1; fi
        prev=$l
        if [ "$i" -gt "$_BOX_AT" ]; then
            _sgr_strip_r sel "$l"; _lstrip_r sel
            [[ $sel =~ ^[0-9]+\.[[:space:]] || $sel == *"Esc to cancel"* || $sel == *"Enter to confirm"* ]] && return 0
        fi
        i=$((i + 1))
    done <<< "$1"
    return 1
}
draft_from_capture() {
    # the python it was (a start per call, 500 in a test run), in the shell. The input line is _box_from_capture's; its dim
    # spans (the suggestion, the cursor cell on its first character included: _box_spans) are not typed text, its mark is dropped.
    local cap
    cap=$(cat); _box_from_capture "$cap"
    [ -n "$_BOX_LINE" ] || return 0
    ! _box_menu "$cap" || return 0
    _box_spans
    printf '%s\n' "$_BOX_TYPED"
}
# dim_from_capture (stdin: `capture-pane -e` output) → the DIM text of the input line (the suggestion Claude Code shows in an empty
# composer, its cursor cell included), or empty. The same box reading and the same spans as draft_from_capture, which drops them:
# this keeps them, in order, joined by one space when the line holds several. Read-only; draft_from_capture's answer is unchanged by it.
dim_from_capture() {
    local cap out
    cap=$(cat); _box_from_capture "$cap"
    [ -n "$_BOX_LINE" ] || return 0
    _box_spans
    out=${_BOX_DIMS//$'\n'/ }
    [ -z "$out" ] || printf '%s\n' "$out"
}
prompt_clears() { local i; for ((i=0; i<${2:-10}; i++)); do pane_prompt "$1" || return 0; sleep 1; done; return 1; }
# THE RESUME DIALOG: the CLI's other question on a resume, "Resume this conversation?" (a resume that would use a large share of
# the plan's usage limit). No environment switch turns it off (docs/design-notes.md, Full resume), so resume_wait answers it on
# the claude it has just brought up: Enter on "Resume", the full resume resume_env_prefix chooses. No other caller.
# resume_dialog_up <pane> → 0 when the pane shows that dialog and Enter would pick "Resume": its title, the cursor on
# "1. Resume" with "2. Start a new …" right under it (a narrow pane cuts the words after), and its footer as the screen's last
# line, so the same text quoted above an input box is not it
resume_dialog_up() {
    tmux capture-pane -p -t "$1" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 30 | awk '
        /^ *Resume this conversation\? *$/ { title = 1; row = 0; next }
        title && /^ *❯ 1\. Resume *$/ { row = 1; next }
        row == 1 { row = /^ *2\. Start a new / ? 2 : 0 }
        { last = $0 }
        END { exit !(row == 2 && last ~ /^ *enter to confirm · esc to resume *$/) }'
}
# THE RENDERER QUESTION: the CLI's startup question "Try the new fullscreen renderer?" (2.1.341), asked when a session would start in the
# classic renderer with no `tui` setting saved. Accepting it relaunches into the fullscreen renderer and "Not now" keeps the one the session
# has, so that is the answer. No documented environment variable or setting marks it answered without choosing a renderer (CLAUDE_CODE_NO_FLICKER
# and the tui setting pick one, which would change it for a session that would have started in the other), and a config key is no place for sala
# to write, so the screen is answered as the resume dialog is.
# renderer_question_key <pane> → prints the key that picks "Not now" and returns 0 when the pane shows that question: its title, a
# choice row whose words are "Not now" (Enter when the cursor is on it, else the row's number), and the select's footer ("Enter to …")
# as the screen's last line, so the same text quoted above an input box is not it. Nothing and 1 for any other screen, and for a
# question whose "Not now" row can be neither numbered nor under the cursor.
renderer_question_key() {
    tmux capture-pane -p -t "$1" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 30 | awk '
        /^ *Try the new fullscreen renderer\? *$/ { title = 1; key = ""; next }
        title && /^ *(❯ +)?([0-9]+\. +)?Not now/ {
            if ($0 ~ /^ *❯/) key = "Enter"
            else { n = $0; sub(/^ */, "", n); if (match(n, /^[1-9]\. /)) key = substr(n, 1, 1) }
        }
        { last = $0 }
        END { if (key != "" && last ~ /[Ee]nter to /) { print key; exit 0 } exit 1 }'
}
# THE AUTO MODE QUESTION: the window "Teach auto mode about your environment?" that the CLI draws over an IDLE session, its input box
# left under it. pane_prompt reads it as a prompt, so a relaunch refused: it is answered "Not now" first (auto_mode_question_clear).
# auto_mode_question_key <pane> → prints the key that picks "Not now" (0), else nothing and 1. Read from the bottom of the visible screen:
# the input box (a rule, ONE ❯ row, a full rule; the status rows under it are free), maybe the frame's bottom rule, the footer, the rows
# Yes / Not now / Don't show again in any order with one cursor, a few description rows, the title, and the frame's top rule, at column 0
# and as wide as the box's: text quoted in the chat is indented, its rules too. The box for a command auto mode refused may stand
# between the footer and the input box: it is stepped over, told by its │ at column 0 (its text is a model's), and never sent a key.
auto_mode_question_key() {
    tmux capture-pane -p -t "$1" 2>/dev/null | sed 's/\xc2\xa0/ /g; s/[[:space:]]*$//' | awk '
        function full(s) { if (s !~ /^───/) return 0; gsub(/─/, "", s); return s == "" }
        function up() { do i--; while (i > 0 && L[i] == "") }
        { L[NR] = $0 }
        END {
            for (i = NR; i > 0 && !full(L[i]); i--) ;
            if (i < 3 || L[i-1] !~ /^❯/ || L[i-2] !~ /^───.*─$/) exit 1
            w = length(L[i]); i -= 2; up()
            if (L[i] ~ /^╰ ctrl\+x y this session · ctrl\+x o once · ctrl\+x d deny( · Learn more)?$/) {
                i--
                for (t = ""; L[i] ~ /^│ / && L[i] !~ /^│ │/; i--) t = L[i]
                if (t !~ /^│ in /) exit 1
                for (t = ""; L[i] ~ /^│ │/; i--) t = L[i]
                if (t == "") exit 1
                for (t = ""; L[i] ~ /^│/; i--) t = L[i]
                if (t != "" && t !~ /^│ Claude says: /) exit 1
            } else if (full(L[i])) { if (length(L[i]) != w) exit 1; up() }
            if (L[i] !~ /^ *[Ee]nter to confirm · [Ee]sc to cancel$/) exit 1
            up()
            for (n = 3; n; n--) {
                t = L[i--]; sub(/^ */, "", t); c = sub(/^❯ +/, "", t)
                if (substr(t, 1, 3) != n ". ") exit 1
                sub(/^[1-3]\. +/, "", t)
                if (t == "Don\047t show again" || t == "Don\342\200\231t show again") t = "Never"
                if ((t != "Yes" && t != "Not now" && t != "Never") || seen[t]++) exit 1
                cur += c
                if (t == "Not now") key = c ? "Enter" : n
            }
            for (d = 0; i > 0; i--) {
                t = L[i]; sub(/^ */, "", t)
                if (t == "Teach auto mode about your environment?") break
                if (t != "" && (++d > 5 || t ~ /^(❯|●|⎿|───)/)) exit 1
            }
            if (cur != 1 || i < 1) exit 1
            up()
            if (!full(L[i]) || length(L[i]) != w) exit 1
            print key
        }'
}
# auto_mode_question_clear <pane> <claude pid> → answers that window over an idle session whose input box is empty (0 = a key was sent).
# 1 and no key otherwise: the caller's own prompt check then refuses as for any prompt. startup_question_answer looks again before the key.
auto_mode_question_clear() {
    [ -n "${2:-}" ] && auto_mode_question_key "$1" >/dev/null || return 1
    [ -z "$(is_idle_reason "$2")" ] && [ -z "$(pane_draft "$1" "$2")" ] || return 1
    startup_question_answer "$1" automode
}
# startup_question_key <pane> <resume|renderer|automode> → the key that answers that question when the pane shows it (0), else nothing (1)
startup_question_key() {
    case "$2" in
        resume)   resume_dialog_up "$1" && echo Enter ;;
        renderer) renderer_question_key "$1" ;;
        automode) auto_mode_question_key "$1" ;;
    esac
}
# startup_question_answer <pane> <resume|renderer|automode> → sends the key that answers the question and logs it. At most two keys, each after a
# look at the screen, and the second only when the question is still showing SALA_STARTUP_ANSWER_WAIT seconds (3) after the first: a
# slow repaint is not a refusal, and a second key would land on the next screen (the question after the resume dialog is one whose
# default is the switch). A pane in copy mode takes its keys itself: it is taken out of the mode first, and looked at again. 1 when
# the question is not showing at all (nothing sent, nothing logged). automode gets ONE key only, as an input box sits behind its
# window and a late second key would be typed into it, and a pane not showing it is not even taken out of copy mode.
startup_question_answer() {
    local pane="$1" kind="$2" key i j t said what wait=${SALA_STARTUP_ANSWER_WAIT:-3} cleared=0 log keys=2 sent="2 keys"
    case "$kind" in
        resume)   what="\"Resume this conversation?\" with Resume"; log="resume dialog" ;;
        renderer) what="\"Try the new fullscreen renderer?\" with Not now"; log="renderer question" ;;
        automode) what="\"Teach auto mode about your environment?\" with Not now"; log="auto mode question"; keys=1; sent="1 key"
                  startup_question_key "$pane" "$kind" >/dev/null || return 1 ;;
        *) return 1 ;;
    esac
    said="still showing in pane $pane after $sent — answer it there"
    for ((i=1; i<=keys; i++)); do
        if [ "$(tmux display -p -t "$pane" '#{pane_in_mode}' 2>/dev/null)" = 1 ]; then tmux send-keys -t "$pane" -X cancel 2>/dev/null; sleep 0.3; fi
        key=$(startup_question_key "$pane" "$kind") || { [ "$i" = 1 ] && return 1; cleared=1; break; }
        tmux send-keys -t "$pane" "$key"
        for ((j=0; j<wait*2; j++)); do
            sleep 0.5
            startup_question_key "$pane" "$kind" >/dev/null || { cleared=1; break; }
        done
        [ "$cleared" = 1 ] && break
    done
    [ "$cleared" = 0 ] || said="answered $what in pane $pane"
    # the key can land in the box behind the window, the window still up or redrawn past the matcher: never "answered" then
    [ "$kind" != automode ] || [ -z "$(pane_draft_screen "$pane")" ] || said="text is in the input box of pane $pane after the key — look there"
    _iso_now_r t; mkdir -p "$SALA_LOG_DIR" 2>/dev/null; echo "[$t] $log: $said" >> "$SALA_LOG_DIR/salamander-revive.log"
}
# THE ACCOUNT MOVE DIALOG ("This session belongs to another account", then "Copy this session to <account>?"): a conversation resumed
# on a lane signed in to another account waits there with "Exit Claude Code" selected. Answered only with SALA_OWNER_MOVE_ANSWER=on (off
# by default), only for a session recorded on subscription-3, and only for that lane's own account. "Copy" continues under a NEW
# conversation id; the pane map follows it from the registry.
: "${SALA_OWNER_MOVE_ANSWER:=off}"
# owner_move_key <pane> → the one key the screen asks for now (Enter, Down or Up), else nothing (1). Never Enter on Exit, Change login or Go Back.
owner_move_key() {
    local sess acct="" scr cur last
    [ "$SALA_OWNER_MOVE_ANSWER" = on ] || return 1
    sess=$(tmux display -p -t "$1" '#{session_name}' 2>/dev/null); [ -n "$sess" ] || return 1
    [ "$(lane_for_session "$sess")" = subscription-3 ] || return 1
    _lane_field_r acct subscription-3 account; case "$acct" in *@*) ;; *) return 1;; esac
    scr=$(tmux capture-pane -p -t "$1" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 12)
    cur=$(grep -E '^ *❯ ' <<< "$scr" | tail -n 1); cur=${cur#*❯ }; cur=${cur%"${cur##*[![:space:]]}"}
    last=${scr##*$'\n'}
    if grep -qF 'This session belongs to another account' <<< "$scr" && grep -qE "Logged in as +${acct//./\\.} *$" <<< "$scr" && [[ $last == *"enter to confirm"*"esc to exit"* ]]; then
        case "$cur" in "Copy to $acct and continue") echo Enter;; "Exit Claude Code"|"Change login") echo Down;; *) return 1;; esac
    elif grep -qF "Copy this session to $acct?" <<< "$scr" && [[ $last == *"enter to confirm"*"esc to cancel"* ]]; then
        case "$cur" in Continue) echo Enter;; "Go Back") echo Up;; *) return 1;; esac
    else return 1; fi
}
# owner_move_answer <pane> → 0 when keys went in and neither screen is left; a fresh look before every key, at most 8
owner_move_answer() {
    local pane="$1" key i j sent=0 t before
    for i in 1 2 3 4 5 6 7 8; do
        [ "$(tmux display -p -t "$pane" '#{pane_in_mode}' 2>/dev/null)" != 1 ] || { tmux send-keys -t "$pane" -X cancel 2>/dev/null; sleep 0.3; }
        key=$(owner_move_key "$pane") || break
        before=$(tmux capture-pane -p -t "$pane" 2>/dev/null)
        tmux send-keys -t "$pane" "$key"; sent=$((sent + 1))
        # no second key until the screen has moved: a slow repaint would otherwise take two, and the next Enter could land on Exit
        for j in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do sleep 0.5; [ "$(tmux capture-pane -p -t "$pane" 2>/dev/null)" = "$before" ] || break; done
        sleep 0.7
    done
    [ "$sent" -gt 0 ] && ! owner_move_key "$pane" >/dev/null || return 1
    _iso_now_r t; mkdir -p "$SALA_LOG_DIR" 2>/dev/null; echo "[$t] account move dialog: answered in pane $pane ($sent keys)" >> "$SALA_LOG_DIR/salamander-revive.log"
}
# resume_dialog_answer <pane> <claude pid> <fresh: 1 when it registered during this wait> — watches for the resume dialog, which the CLI
# draws just after it registers, and the renderer question (above) that may follow it, for SALA_RESUME_DIALOG_WAIT seconds; a claude
# that had registered before the wait began (a sweep verifies its panes one after another) only until it is that old. Each question is
# answered once (startup_question_answer), and after an answer the watch goes on for 3 seconds for the question that comes next.
resume_dialog_answer() {
    local pane="$1" left=$SALA_RESUME_DIALOG_WAIT end kind seen_resume=0 seen_renderer=0
    [ "$3" = 1 ] || left=$((left - $(proc_etime "$2")))
    end=$((SECONDS + left))
    while :; do
        kind=""
        if owner_move_key "$pane" >/dev/null; then owner_move_answer "$pane" || return 0; end=$((SECONDS + 3)); continue; fi
        if [ "$seen_resume" = 0 ] && resume_dialog_up "$pane"; then kind=resume
        elif [ "$seen_renderer" = 0 ] && renderer_question_key "$pane" >/dev/null; then kind=renderer; fi
        if [ -z "$kind" ]; then
            [ "$SECONDS" -lt "$end" ] && proc_alive "$2" || return 0
            sleep 0.5; continue
        fi
        startup_question_answer "$pane" "$kind"
        [ "$kind" = resume ] && seen_resume=1 || seen_renderer=1
        [ "$seen_resume$seen_renderer" = 11 ] && return 0
        end=$((SECONDS + 3))
    done
}
# resume_wait <pane> <uuid> <secs> [fork] → the resumed claude is LIVE in its pane, not merely started (revive, unpark and spawn;
# here, out of revive.sh). Until a later release the check
# was `wait_for … claude` alone, which returns the moment the pane's foreground command reads `claude`: a resume that comes
# up and dies (a refused --resume, a CLI broken by its update) reads so until it exits, and the self-worker posted
# "✅ Recycle done" over a pane sitting at its shell (tests/sets-self.sh, twice: the fake's FAKE_RESUME_FAIL
# dies within milliseconds, and a 1 s poll landed inside them). Polled every second, as wait_for. 0 once a claude under
# the pane carries <uuid> in its registry row (the CLI writes it 1–14 s into its start on a loaded machine) and is still
# there a poll later, RESUMED_PID naming it; also 0 when <secs> run out with a claude alive under the pane, row or no row
# (slow to register is not dead, and inbox_release waits for the row as before: a slow start is never called a failure).
# <uuid> may be empty (spawn: a fresh session or a fork gets a new id): then any registry row of that process counts.
# A resume (a <uuid>, or "fork") that has registered also gets the CLI's resume dialog answered (above); the renderer question is answered
# whether or not it has registered, in any start this waits for, since a claude held by it does not register.
# 1 when none came up within <secs>. 2 when one came up and was gone again, the pane back at its shell, before it had
# registered and stayed: the resume died, its error above the pane's prompt.
resume_wait() {
    local pane="$1" uuid="$2" secs="$3" resumed="$2${4:-}" i npid="" seen=0 reg=0 fresh=0 rq=0 cmd
    RESUMED_PID=""
    for ((i=0; ; i++)); do
        npid=$(claude_pid_registered "$(tmux display -p -t "$pane" '#{pane_pid}' 2>/dev/null)" 2>/dev/null)
        if [ -n "$npid" ]; then
            seen=1
            [ "$reg" = 1 ] && break   # registered a poll ago and still here
            if [ -n "$uuid" ]; then grep -qsE "\"sessionId\" *: *\"$uuid\"" "$SALA_REG_DIR/$npid.json" && reg=1
            else [ -s "$SALA_REG_DIR/$npid.json" ] && reg=1; fi
            [ "$reg" = 1 ] && [ "$i" -gt 0 ] && fresh=1
            # a claude held by the renderer question does not register: answered while it is waited for, once, not only after it registers
            [ "$reg" = 0 ] && [ "$rq" = 0 ] && renderer_question_key "$pane" >/dev/null && { rq=1; startup_question_answer "$pane" renderer; }
        else
            reg=0; cmd=$(tmux display -p -t "$pane" '#{pane_current_command}' 2>/dev/null)
            case "$cmd" in bash|sh|zsh|fish) [ "$seen" = 1 ] && return 2 ;; esac
        fi
        [ "$i" -lt "$secs" ] || break
        sleep 1
    done
    [ -n "$npid" ] || return 1
    RESUMED_PID=$npid   # registered, or the window out with a claude alive: started, slow to register
    [ "$reg" = 0 ] || [ -z "$resumed" ] || resume_dialog_answer "$pane" "$npid" "$fresh"
    return 0
}
wait_for() {  # $1=pane $2=want ("claude"|"shell"|<cmd>) $3=timeout-secs
    local i cmd
    for ((i=0; i<$3; i++)); do
        cmd=$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)
        case "$2" in
            shell) case "$cmd" in bash|sh|zsh|fish) return 0;; esac ;;
            *)     [ "$cmd" = "$2" ] && return 0 ;;
        esac
        sleep 1
    done
    return 1
}

# resume_unsent <pane> <command> → 0 when the line typed into <pane> still sits at its prompt, never run: the pane's program is a shell, no
# claude is under it, the shell has no child process (a line that started is a child, a slow one included), and the last line of the screen
# carries the head of the command (or ble.sh's multiline banner shows). A line that ran and died leaves its error and a fresh prompt below
# it, so it does not count as unsent.
resume_unsent() {
    local pp kids="" last
    case "$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)" in bash|sh|zsh|fish) ;; *) return 1;; esac
    pp=$(tmux display -p -t "$1" '#{pane_pid}' 2>/dev/null); [ -n "$pp" ] || return 1
    [ -z "$(claude_pid_under "$pp" 2>/dev/null)" ] || return 1
    _children_r kids "$pp"; [ -z "$kids" ] || return 1
    shell_stuck "$1" && return 0
    pane_last_line_r last "$1"; [[ $last == *"${2:0:40}"* ]]
}
# pane_last_line_r <var> <pane> [n] → the last <n> (default 1) non-blank lines of the pane's screen (wrapped lines joined), joined with " / ",
# the whole cut to 240 characters, in <var>. One line is what a line left unsent at the prompt shows; a resume that died shows its error
# ABOVE the fresh prompt, so verify_pane asks for two.
pane_last_line_r() {
    local -a ls=(); local line out="" i n=${3:-1}
    while IFS= read -r line; do [[ $line == *[![:space:]]* ]] && ls+=("$line"); done < <(tmux capture-pane -p -J -t "$2" 2>/dev/null)
    for ((i=${#ls[@]}>n ? ${#ls[@]}-n : 0; i<${#ls[@]}; i++)); do out+="${out:+ / }${ls[i]}"; done
    printf -v "$1" '%s' "${out:0:240}"
}
# resume_send <pane> <uuid> <command> → 0 the resume line typed into the pane's shell; 1 not typed, the reason on stdout.
# Checked at the last moment, under one lock for every sala run: the conversation is not live anywhere and the pane's
# foreground program is a shell. Two retry workers that woke together both closed and resumed
# one session; the second line landed in the first one's claude as a draft and blocked every later relaunch.
# The lock is held until the typed line has started a program (up to 5 s), so the next run sees it.
resume_send() {
    local d="$SALA_STATE_DIR" i k
    mkdir -p "$d" 2>/dev/null
    (
        flock -w 30 7 || { echo "another sala run held the resume lock for 30 s — resume not typed"; exit 1; }
        if live=$(live_pane_for_uuid "$2"); then echo "conversation $2 is already live (pid ${live%% *}), another sala run resumed it — resume not typed"; exit 1; fi
        cmd=$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)
        case "$cmd" in bash|sh|zsh|fish) ;; *) echo "the pane is running '${cmd:-nothing}', not a shell — resume not typed (it would land in that program's input)"; exit 1;; esac
        tmux send-keys -t "$1" "$3" Enter
        # THE UNSENT LINE (a restored pane on a fleet host: ble.sh in MULTILINE mode took the Enter as a newline, the line sat at the prompt and
        # no claude ever started): look for the line starting a program for a second; when the pane is still at a shell that runs nothing and
        # the line is still there unsent (resume_unsent), send the key that submits it, at most SALA_RESUME_SEND_RETRIES times
        for ((k=0; k<=SALA_RESUME_SEND_RETRIES; k++)); do
            for ((i=0; i<SALA_RESUME_LOOK; i++)); do
                case "$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)" in bash|sh|zsh|fish) _nap 0.2;; *) break 2;; esac
            done
            [ "$k" -lt "$SALA_RESUME_SEND_RETRIES" ] && resume_unsent "$1" "$3" || break
            # a plain Enter first (unless ble.sh's banner shows: its Enter already failed), C-j for the next retry. C-j is accept-line in
            # readline, zsh and fish as Enter is, and on a prompt with nothing typed it only draws a new one; resume_unsent holds only
            # for a shell with no child process and no claude under it, so the keys cannot land in a program's input
            if [ "$k" = 0 ] && ! shell_stuck "$1"; then tmux send-keys -t "$1" Enter; else tmux send-keys -t "$1" C-j; fi
        done
        for ((i=0; i<25; i++)); do
            case "$(tmux display -p -t "$1" '#{pane_current_command}' 2>/dev/null)" in bash|sh|zsh|fish) _nap 0.2;; *) break;; esac
        done
        exit 0
    ) 7>"$d/resume.lock"
}

# the one-time move of the map to the state dir and the cwd fill of a 3-column map (see ledger_migrate): last, once every
# helper above is defined, in whatever sources this file first after the change
ledger_migrate
