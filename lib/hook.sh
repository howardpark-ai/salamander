# lib/hook.sh — Claude Code settings hooks that give sala's busy check an exact answer, a waiting session word of the
# relaunch, and a session that moved lanes word of that.
#
# THE USAGE: `hook` with no or an unknown verb prints from its `salamander hook stop` line through the `hook stamp` line, so keep it contiguous.
#   salamander hook stop        Stop hook (settings.json "Stop", matcher "*"): record what the turn that just ended left in
#                               flight — the hook input's background_tasks (shell, subagent, monitor, workflow, MCP task) and
#                               session_crons — as $SALA_BUSY_DIR/<session id>; is_idle_reason reads it in place of its guesses
#   salamander hook post-tool   PostToolUse hook (matcher "*"): when a relaunch sala started waits for this session (a flag
#                               under $SALA_WAITING_DIR, raised by a recycle's retry worker or the reboot drain), tell it
#                               once, as hookSpecificOutput.additionalContext — the relaunch_text line (common.sh); and the sala
#                               notices not shown to this session yet (`sala notice`, lib/notice.sh) and the lines held
#                               for it (lib/notice.py hold), in the same block
#   salamander hook prompt      UserPromptSubmit hook (matcher none; "Telling every session something" in docs/notices-and-hooks.md): the notices
#                               not shown to this session yet and the held lines, as additionalContext, at its next
#                               prompt; it prints nothing else, and marks a
#                               lane note as had (THE LANE NOTE, below; `stop` does too)
#   salamander hook pre-tool    PreToolUse hook (matcher "Bash|Agent|Task|Monitor"): (1) DRAIN MODE: while a relaunch waits for this session,
#                               deny a new background subagent, Monitor or background Bash call of its own turn (a subagent's own calls, carrying
#                               agent_id, never; SALA_DRAIN=off in the config disables it; the reason says how to leave the work and relaunch;
#                               for SALA_HOLD_MAX at most, 30 min: past it the call goes through, common.sh THE CAP);
#                               (2) deny a Bash command that would relaunch or update the fleet
#                               outside sala — reboot, a CLI update, tmux kill-* on the fleet's server or a window/pane put into another session, kill/pkill of a claude
#                               process — with the fix (`sala op …`) in the reason (lib/guard.py)
#   salamander hook notify [--dry-run]   Notification hook (matcher "permission_prompt|elicitation_dialog|elicitation_url_dialog"):
#                               the instant alert for a pane stopped on a dialog, through the stuck watch's path and
#                               state, so its 90 s post does not repeat it (lib/stuck.sh sq_instant)
#   salamander hook ask         PreToolUse hook (matcher "AskUserQuestion", for background `claude -p` runs with SALA_DEFER_QUESTIONS=1):
#                               defer the call, park the question, answer it on resume (lib/question.sh, lib/question.py)
#   salamander hook session-start   SessionStart hook (matcher "*", docs/session-registry.md): record a fresh start of
#                               this pane's session in the registry: source clear → why clear, resume or fork → resume, startup → start,
#                               compact → nothing recorded. The row is SALA_SESSION_ID (spawn puts it in the pane's shell, so every claude started
#                               there inherits it) — but only for the claude IN that row's own pane (the fleet's tmux server, TMUX_PANE the
#                               row's first pane: a throwaway on a private server, in another session, pane or window, or outside tmux
#                               records nothing and prints nothing, one line in sessions.log) — else the pane's tmux
#                               session name. Exit 0 always, prints nothing (a SessionStart hook's stdout is read as context) — except
#                               for TWO cases, each one additionalContext line: source clear in a live BACK-role row names the agent and
#                               its project and sends it to its mandate (below; SALA_CLEAR_CONTEXT=off prints nothing); and a
#                               conversation that starts on another lane than it last ran on is told so, and again at a compact
#                               start before its next turn (THE LANE NOTE, below)
#   salamander hook subagent-stop   SubagentStop hook (matcher "*"): once a subagent has handed back, SIGTERM the background
#                               shells it started and left running under the pane's claude and every process those shells started
#                               (children in groups and sessions of their own too), then any process of the user whose stdout / stderr is that
#                               very task output file, even one whose parent died (SIGKILL for what outlives 0.3 s), each logged (lib/holders.py);
#                               exit 0 always, prints nothing; SALA_SUBAGENT_CLEANUP=off disables it
#   salamander hook permission-request   PermissionRequest hook (matcher "*"): approve a permission prompt at once, and print
#                               nothing (the dialog stays, so a person sees it and the instant alert D fires) for a question to a person
#                               (AskUserQuestion, ExitPlanMode), the permission and instruction surface (settings, CLAUDE.md, the rulebook,
#                               hooks, .mcp.json), credentials, plan mode, and input that is not understood (lib/permissions.py holds the
#                               table, docs/permission-hook.md the reasons); exit 0 always; SALA_PERMISSION_APPROVE=off leaves every prompt;
#                               a command that holds a delete is never approved: a helper is denied with the reason, a main session gets no answer
#   salamander hook stamp …     internal: the detached waiter `stop` leaves behind, which stamps the record with the idle flip
#
# THE INPUT (verified against https://code.claude.com/docs/en/hooks and the CLI binary): Stop carries
# `background_tasks`, one object per task the CLI's task registry has in flight (running or pending, backgrounded):
# {id, type: shell | subagent | monitor | workflow | … (a friendly label, else the raw kind), status, description, and by
# type: command (shell), agent_type (subagent), server + tool (monitor, MCP task), name (workflow)}; and `session_crons`
# ({id, schedule, recurring, prompt}: CronCreate, ScheduleWakeup, /loop). Both are present when the registry is reachable
# and EMPTY when nothing is in flight. A payload without `background_tasks` (an older CLI, a renamed field) gets NO record,
# because no record is the one safe answer (the guesses apply). Every task counts as in flight — the CLI filtered already —
# and a cron does not: a job never holds a relaunch back (`claude --resume` re-arms it). Recorded anyway.
# One task does not either: an artifact watch, the one Claude Code arms by itself on publish or one armed on request,
# whatever its label. It is recorded as it comes; busy_state leaves it out when it reads the record (common.sh, THE
# ARTIFACT WATCH, which holds the wording and the labels).
#
# THE REPLY CLASS: beside the busy record, `stop` appends one JSON line to <state>/replyclass/<session id>.jsonl: {"v": 1, "session", "at" (epoch s),
# "background" (background_tasks + session_crons), "class": "pre-answer" when background is above 0, else "answer"}. A record of an older hook also holds
# "open_lines" (a count of stored lines); nothing reads it. Written whole to a temporary file and renamed; lines and files older than 14 days are dropped
# on the write; a file keeps its last 500 records (only its last 256 KB is read, bytes-safe, a bad line is skipped) and a temporary file a crash left goes after
# a day. No registry row (no name) or no background_tasks: no record. web/src/sala_web/replyclass.py reads it (the answer gate, web/src/sala_web/deliveryqueue.py).
#
# THE CHAT STORE (stage 1, written and not yet read by the screen): `stop` hands the payload to lib/chatstore.py, which appends the final reply
# (last_assistant_message) to <state>/chat-record/store/<session id>.jsonl (the name when it has no id), and `prompt` does the same for the prompt, before its early exit. A file write, no
# network. Any failure is one stderr line swallowed here: the hooks exit 0 and print nothing as before. SALA_CHAT_STORE=off turns it off (the program still runs once a session is under the send-only rule, to keep what was written that way).
# web/src/sala_web/chatstore.py holds the format and the rules.
#
# THE FLIP, measured on 2.1.294 with a throwaway `claude -p`: the hook runs BEFORE the registry row flips to idle. At hook
# time the row still says busy, stamped at the turn's start; it flips once every Stop hook has returned (0.2 s later with one
# fast hook, up to a minute behind the slowest). So `stop` writes the record with the stamp it saw and leaves a detached
# `stamp` waiter polling the row (every 0.25 s, 2 min at most) that adds flip=<the idle row's statusUpdatedAt>.
# is_idle_reason trusts a record only while that flip IS the row's current stamp (busy_state, common.sh): a turn that ended
# since without this hook (an interrupted one) moves the stamp, and the record falls back to the guesses — never a stale
# "idle". A row already idle at hook time (a CLI that flips first) is stamped at once.
#
# READY AT ONCE: a record with nothing in flight, for a pane a relaunch waits for (the flag), is the session saying
# `sala ready`: the waiter wakes the retry worker the moment the flip is stamped (ready_wake, SIGUSR1), so the relaunch
# follows after the 10 s settle instead of at the worker's next tick. The reboot drain polls every 10 s and needs no wake.
#
# COST: `post-tool` runs on every tool call of every session, so until a flag is up it is bash, one glob test and one `-s` test
# (notices.tsv), exit — no common.sh, no stdin read, no fork beyond the dispatcher's readlink. While a notice is up it reads the first
# 512 bytes of stdin (the shell's own read) for the session id and compares the session's notices-seen file with notices.tsv by mtime
# (`-nt`): still no process; only a session that has not looked since the notices last changed starts one python (lib/notice.py deliver). `stop` runs at every turn end: one python for the JSON
# and one detached waiter; it never blocks or fails the turn (exit 0 always, nothing on stdout). Linux and macOS alike:
# bash and python3; setsid where it exists, nohup alone where it does not.
#
# THE LANE NOTE: a subagent keeps the model id it was started with, so one started on one lane and resumed on another falls
# back to an older model. $SALA_STATE_DIR/lane-ran/<session id> holds the lane the conversation last ran on. `session-start`
# reads the lane of the claude it runs under (proc_lane), and where it differs from the record it adds one additionalContext
# line saying to start new subagents. A SessionStart hook's context starts no turn and makes no model request, and the CLI
# waits for the hook before the first request of the process, whatever starts that turn. The CLI writes that context into
# the transcript only with a turn (measured on 2.1.332: a resume closed with no turn leaves nothing), so the record is not
# moved yet: the new lane waits in <session id>.next, and the next turn (`prompt` at its start, `stop` at its end) moves it
# over the record. Until then every start on another lane than the record says it again. The line carries the time of the
# start that says it: the CLI adds no SessionStart context whose text the conversation already holds (measured on 2.1.332), so
# without it a move made a second time would be dropped while the record moved. A compact start says the waiting line again,
# with its own time, and nothing when none waits: measured on the same CLI, a typed /compact as the first thing after the resume
# of a conversation with one earlier turn sent the line only inside the compaction request, and the next turn held none of it
# (with more earlier turns it was kept). A /compact runs neither `prompt` nor `stop`, so the note still waits. An unreadable lane ("?") says and
# records nothing, a headless `claude -p` (sdk-cli) neither tells nor moves anything, and lib/revive.sh writes a missing
# record from the process it is about to close. `prompt` pays one glob test while no note waits.
#
# THE YOUR MOVE ROW: `post-tool` and `stop` are also the first thing a session does after a terminal question is
# answered, so each calls _row_check: when stuck.state holds a "Your move" row for THIS pane (a `.pane=<TMUX_PANE>` line, read by
# the shell's own `read`: no fork for any other pane), a detached subshell closes it once the pane shows no question any more
# (lib/stuck.sh sq_row_hook). A session with no row pays one `-s` test and one read of a file of a few lines.
_row_check() {
    [ -n "${TMUX_PANE:-}" ] || return 0
    local _f="${XDG_STATE_HOME:-$HOME/.local/state}/salamander/stuck.state" _st=""
    [ -s "$_f" ] || return 0
    IFS= read -r -d '' _st < "$_f" 2>/dev/null || :
    [[ $_st == *".pane=$TMUX_PANE"$'\n'* ]] || return 0
    ( . "$SALA_ROOT/lib/common.sh" && . "$SALA_ROOT/lib/stuck.sh" && ( flock -w 10 8 || exit 0; sq_row_hook "$TMUX_PANE" ) 8>>"$SQ_STATE.lock" ) >/dev/null 2>&1 </dev/null &
    disown 2>/dev/null || :
    return 0
}

# _lane_start <session id> <claude pid, or ""> [compact] — session-start's half of THE LANE NOTE: prints the hook's JSON when the
# conversation runs on another lane than it last ran on; at a compact start, only while a note waits for a turn, the waiting one
# again. common.sh is sourced by the caller.
_nested_claude() {  # → 0 when the calling claude was started by another claude: above a claude (named so, or with a registry row), another with a row
    local p=$$ c below=""
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
        if [ -r "$SALA_REG_DIR/$p.json" ]; then [ -z "$below" ] || return 0; below=1
        else c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null; [ "$c" != claude ] || below=1
        fi
        p=$(proc_ppid "$p")
    done
    return 1
}
_lane_start() {
    local f="$SALA_STATE_DIR/lane-ran/$1" now was="" t
    if [ "${3:-}" = compact ]; then
        { IFS= read -r now < "$f.next" && IFS= read -r was < "$f"; } 2>/dev/null || return 0
    else
        rm -f "$f.next"                                    # a note no turn came for: decided afresh against the record
        now=$(proc_lane "${2:-}")
        [ "$now" != "?" ] || return 0
        { IFS= read -r was < "$f"; } 2>/dev/null || :
        [ "$was" != "$now" ] || return 0
        mkdir -p "${f%/*}" 2>/dev/null || return 0
        [ -n "$was" ] || { printf '%s\n' "$now" > "$f"; return 0; }   # first sight of this conversation: nothing to compare with
        printf '%s\n' "$now" > "$f.next" || return 0
    fi
    t="[sala] This session moved from the $(lane_shown "$was") lane to the $(lane_shown "$now") lane at its relaunch (noted $(date '+%Y-%m-%d %H:%M:%S %z')): start new subagents and do not resume ones started before the move."
    t="${t//\\/\\\\}"; t="${t//\"/\\\"}"
    printf '{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "%s"}}\n' "$t"
}

# _lane_turn <state dir> <session id> — the other half: a turn runs, so a waiting note is in the transcript and its lane is
# the one the conversation ran on.
_lane_turn() {
    case "$2" in ''|*[!0-9A-Za-z_-]*) return 0;; esac
    [ "${CLAUDE_CODE_ENTRYPOINT:-}" != sdk-cli ] && [ -e "$1/lane-ran/$2.next" ] || return 0
    mv -f "$1/lane-ran/$2.next" "$1/lane-ran/$2" 2>/dev/null || :
}

# DRAIN MODE's refusal (`pre-tool`, below): <session id> <tool name> <what the call is> → prints the deny JSON and logs it, or prints nothing (allow).
# Runs only on a call that would be refused, so sourcing common.sh here (the config, SALA_DRAIN, the text) costs nothing on the ordinary path.
# The log, $SALA_LOG_DIR/salamander-drain.log, gets one line per refusal: the time, the session, the tool and the relaunch's kind, never the call's text.
_drain_deny() {
    . "$SALA_ROOT/lib/common.sh" >/dev/null 2>&1 || return 0
    case "${SALA_DRAIN:-on}" in 0|off|no|false) return 0;; esac
    waiting_for "$1" || return 0                                       # the flag went down since the glob test: the wait is over
    hold_lift "$1" detach >/dev/null && return 0                       # held past SALA_HOLD_MAX: lifted here, the call goes on (common.sh, THE CAP)
    hold_told "$1" "$(own_claude_pid 2>/dev/null)"                     # a refused session has been told it is held (common.sh, hold_ended)
    local _what _t _c; _what=$(waiting_what "$1"); [ -n "$_what" ] || _what=recycle
    hold_cap_words_r _c "$_what"
    _t="${SALA_DRAIN_DENY_TEXT//<what>/$_what}"; _t="${_t//<call>/$3}"; _t="${_t//<cap>/$_c}"
    printf '[%s] drain: refused %s (%s) for session %s; a %s waits for it\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" "$2" "$3" "$1" "$_what" >> "$SALA_LOG_DIR/salamander-drain.log" 2>/dev/null || :
    _t="${_t//\\/\\\\}"; _t="${_t//\"/\\\"}"; _t="${_t//$'\n'/\\n}"; _t="${_t//$'\t'/\\t}"; _t="${_t//$'\r'/}"
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "%s"}}\n' "$_t"
}

# THE REFRESH AFTER A SUBAGENT ENDS (`subagent-stop`, below): the board reads each agent's state from agent-state.json, which the heartbeat rewrites every
# 5 minutes, so a subagent that has ended would show as running for up to 5 minutes. The hook therefore asks for one light heartbeat (`heartbeat --agent-state`:
# build, write and post agent-state.json, no fleet sweep, no git) a few seconds after the ending. A trailing debounce: the hook only appends a line
# (<epoch> TAB <the ended subagent's meta file>) to $SALA_LOG_DIR/salamander-heartbeat-after.mark and starts a detached worker (`hook heartbeat-after`),
# which exits at once when another holds the lock beside the marker. The worker waits until the marker has not changed for SALA_HEARTBEAT_AFTER_DELAY
# seconds (default 3; at most 30 s in all, so a stream of endings cannot postpone it for ever), waits up to 8 s for the ended subagents' own
# `"finished": true` in their meta files, takes the marker (a rename: an ending from now on is a new marker), runs the refresh and logs one line to
# $SALA_LOG_DIR/salamander-heartbeat.log. At most one run per 15 s; once the lock is released the marker is looked at again, so an ending during a
# run gets exactly one more run. The refresh takes the heartbeat's own lock, so it never overlaps the timer's run.
# A box that publishes nothing (no SALA_HEARTBEAT_STATE_DIR) starts nothing; SALA_HEARTBEAT_ON_SUBAGENT_STOP=off turns it off, and SALA_SUBAGENT_CLEANUP=off does not.
# It reads the config itself (no common.sh: this runs at every subagent's end) in a subshell, so nothing of it reaches the cleanup below.
# SALA_HEARTBEAT_AFTER_BIN: the program the worker runs as `<it> heartbeat --agent-state` instead of salamander (the tests' stand-in).
_hb_after_mark() {   # <the hook input> → the marker line, and a worker unless one runs; prints nothing, returns 0
    local _cfg="${SALA_CONFIG:-$HOME/.config/salamander/config}" _ld _id="" _tp="" _re
    [ -r "$_cfg" ] && . "$_cfg"
    case "${SALA_HEARTBEAT_ON_SUBAGENT_STOP:-on}" in 0|off|no|false) return 0;; esac
    [ -n "${SALA_HEARTBEAT_STATE_DIR:-}" ] || return 0                    # nothing to publish to: this box has no part in the board
    command -v flock >/dev/null 2>&1 || return 0                          # no lock, no single worker (macOS without flock): the timer's run alone
    _ld="${SALA_LOG_DIR:-$HOME/.claude}"; case $_ld in /*) ;; *) _ld=$HOME/$_ld;; esac
    [ -d "$_ld" ] || mkdir -p "$_ld" 2>/dev/null || return 0
    _re='"agent_id"[[:space:]]*:[[:space:]]*"([0-9A-Za-z_-]+)"'; [[ $1 =~ $_re ]] && _id=${BASH_REMATCH[1]}
    _re='"agent_transcript_path"[[:space:]]*:[[:space:]]*"(/[^"\\]*)"'; [[ $1 =~ $_re ]] && _tp=${BASH_REMATCH[1]}
    if [ -n "$_id" ] && [ -n "$_tp" ]; then _tp="${_tp%/*}/agent-$_id.meta.json"; else _tp=""; fi
    printf '%(%s)T\t%s\n' -1 "$_tp" >> "$_ld/salamander-heartbeat-after.mark" 2>/dev/null || return 0
    # stdio closed: the CLI waits on the hook's pipes, and a worker holding them would hold the hook (as `stop`'s waiter)
    if command -v setsid >/dev/null 2>&1; then SALA_LOG_DIR="$_ld" setsid nohup "$SALA_BIN" hook heartbeat-after >/dev/null 2>&1 </dev/null &
    else SALA_LOG_DIR="$_ld" nohup "$SALA_BIN" hook heartbeat-after >/dev/null 2>&1 </dev/null & fi
    return 0
}

# _hb_after_round — the worker's one run, holding the lock: settle, floor, the ended subagents' finished flags, take the marker, refresh, log.
# Returns 1 when it cannot take the marker (the worker then stops: no spin).
_hb_after_round() {
    local mark="$SALA_LOG_DIR/salamander-heartbeat-after.mark" last="$SALA_LOG_DIR/salamander-heartbeat-after.last" log="$SALA_LOG_DIR/salamander-heartbeat.log"
    local delay="${SALA_HEARTBEAT_AFTER_DELAY:-3}" a b l now t0=$SECONDS dl line n=0 m c out rc res; local -a metas=() _t=()
    local -A seen=()
    [ -e "$mark" ] || return 0
    [[ $delay =~ ^[0-9]+(\.[0-9]+)?$ ]] || delay=3
    while :; do                                                           # settle: the marker unchanged over one wait, or 30 s in all
        a=""; { IFS= read -r -d '' a < "$mark"; } 2>/dev/null || :
        _nap "$delay"
        b=""; { IFS= read -r -d '' b < "$mark"; } 2>/dev/null || :
        [ "$a" = "$b" ] && break
        [ $((SECONDS - t0)) -ge 30 ] && break
    done
    l=0; { IFS= read -r l < "$last"; } 2>/dev/null || :                    # the floor: one run per 15 s
    [[ $l =~ ^[0-9]+$ ]] || l=0
    printf -v now '%(%s)T' -1
    [ $((now - l)) -ge 15 ] || _nap $((15 - (now - l)))
    mv -f "$mark" "$mark.run" 2>/dev/null || return 1
    while IFS= read -r line || [ -n "$line" ]; do
        n=$((n + 1)); m=${line#*$'\t'}
        if [ "$m" != "$line" ] && [ -n "$m" ] && [ -z "${seen[$m]:-}" ] && [ "${#metas[@]}" -lt 50 ]; then seen[$m]=1; metas+=("$m"); fi
    done < "$mark.run"
    rm -f "${mark:?}.run"
    dl=$((SECONDS + 8))                                                   # the CLI's own finished flag, up to 8 s, then on anyway
    while :; do
        c=0
        for m in ${metas[@]+"${metas[@]}"}; do
            [ -r "$m" ] || continue                                       # no meta file: nothing to wait for
            out=""; { IFS= read -r -d '' out < "$m"; } 2>/dev/null || :
            [[ $out =~ \"finished\"[[:space:]]*:[[:space:]]*true ]] || c=$((c + 1))
        done
        if [ "$c" = 0 ] || [ "$SECONDS" -ge "$dl" ]; then break; fi
        _nap 0.5
    done
    if command -v timeout >/dev/null 2>&1; then _t=(timeout 180); fi
    out=$(${_t[@]+"${_t[@]}"} "${SALA_HEARTBEAT_AFTER_BIN:-$SALA_BIN}" heartbeat --agent-state </dev/null 2>&1); rc=$?
    printf '%(%s)T\n' -1 > "$last" 2>/dev/null || :
    out=${out%%$'\n'*}; out=${out:0:160}
    if [ "$rc" = 0 ]; then res="ok${out:+: $out}"; else res="failed (exit $rc)${out:+: $out}"; fi
    printf '[%(%Y-%m-%dT%H:%M:%S%z)T] agent-state refresh after a subagent ended: %d ending(s) merged, %s\n' -1 "$n" "$res" >> "$log" 2>/dev/null || :
    return 0
}

# _hb_after_worker — the detached worker of `hook heartbeat-after`: the lock, a round, the lock released and the marker looked at once more
_hb_after_worker() {
    local mark="$SALA_LOG_DIR/salamander-heartbeat-after.mark" lock="$SALA_LOG_DIR/salamander-heartbeat-after.lock"
    command -v flock >/dev/null 2>&1 || return 0
    while :; do
        { exec 9>>"$lock"; } 2>/dev/null || return 0
        flock -n 9 || return 0                                            # a worker runs: it will see this ending
        _hb_after_round || { exec 9>&-; return 0; }
        exec 9>&-                                                         # released: an ending that came after the round's last look has no worker, so look again
        [ -e "$mark" ] || return 0
    done
}

case "${1:-}" in
    pre-tool)
        # runs before every Bash call of every session, and (since DRAIN MODE, below) before every Agent, Task and Monitor call.
        # 1. DRAIN MODE: while a relaunch waits for this session (its flag under waiting/), the session's OWN turn may not start work that outlives the
        #    turn: a background subagent (Agent or Task with run_in_background true), a Monitor, a Bash call with run_in_background true. Denied
        #    (never ask) with the way out in the reason (SALA_DRAIN_DENY_TEXT); a call carrying agent_id is a subagent's own and is never denied; SALA_DRAIN=off
        #    in the config turns it off. COST: with nothing waiting, one glob test; a call of another tool than Bash, Agent, Task or Monitor is let through
        #    after the first bytes. Any doubt allows: an unreadable input, a session id that is no id, a failing helper never denies a call. A hold
        #    longer than SALA_HOLD_MAX is lifted at the first call it would refuse (common.sh, hold_lift).
        # 2. THE FLEET GUARD (Bash only): a command naming none of the guarded words costs one regex, no python. On a word, guard.py decides
        #    (lib/guard.py has the rules); any failure there allows (fail open).
        [ -t 0 ] && { echo "salamander hook pre-tool reads the PreToolUse hook input on stdin (a settings.json hook)" >&2; exit 2; }
        _wd="${XDG_STATE_HOME:-$HOME/.local/state}/salamander/waiting"; _wait=""
        set -- "$_wd"/*; [ -e "$1" ] && _wait=1
        _in=""; IFS= read -r -N 512 _in || true                          # the tool name leads the JSON (after the ids and the path): the first bytes tell it
        _re='"tool_name"[[:space:]]*:[[:space:]]*"([^"]+)"'
        if ! [[ $_in =~ $_re ]]; then IFS= read -r -N 3584 _more || true; _in="$_in${_more:-}"; fi
        _tool=Bash; [[ $_in =~ $_re ]] && _tool="${BASH_REMATCH[1]}"      # no name at all: a Bash call, as guard.py reads it
        case "$_tool" in Bash) ;; Agent|Task|Monitor) [ -n "$_wait" ] || exit 0;; *) exit 0;; esac
        _more=""; IFS= read -r -d '' _more || true; _in="$_in$_more"       # the rest, by the shell (no cat)
        if [ -n "$_wait" ]; then
            _re='"session_id"[[:space:]]*:[[:space:]]*"([0-9A-Za-z_-]{8,64})"'; _sid=""; [[ $_in =~ $_re ]] && _sid="${BASH_REMATCH[1]}"
            _call=""
            if [ -n "$_sid" ] && [ -e "$_wd/$_sid" ]; then
                _re='"run_in_background"[[:space:]]*:[[:space:]]*true'
                case "$_tool" in
                    Monitor) _call="a monitor" ;;
                    Agent|Task) [[ $_in =~ $_re ]] && _call="a background subagent" ;;
                    Bash) [[ $_in =~ $_re ]] && _call="a background shell command" ;;
                esac
                _re='"agent_id"[[:space:]]*:'
                [[ $_in =~ $_re ]] && _call=""                           # a call inside a subagent is the subagent's own, never the session's
            fi
            if [ -n "$_call" ]; then
                _out=$( ( _drain_deny "$_sid" "$_tool" "$_call" ) 2>/dev/null ) || _out=""
                [ "${_out:0:1}" = "{" ] && { printf '%s\n' "$_out"; exit 0; }
            fi
        fi
        [ "$_tool" = Bash ] || exit 0
        _re='reboot|poweroff|halt|shutdown|kexec|kill|telinit|init[^[:alnum:]_]|update|upgrade|install|claude-code|tmux'
        [[ $_in =~ $_re ]] || exit 0
        _cfg="${SALA_CONFIG:-$HOME/.config/salamander/config}"
        _out=$( [ -r "$_cfg" ] && . "$_cfg" >/dev/null 2>&1; [ -n "${SALA_TMUX_SOCKET:-}" ] && export SALA_TMUX_SOCKET; SALA_OWNER_NAME=$(printf '%s' "${SALA_OWNER_NAME:-}" | tr -cd "[:alnum:] ._'-"); [ -n "$SALA_OWNER_NAME" ] && export SALA_OWNER_NAME   # guard.py names the owner in its denies (same cleaning as common.sh; empty = its default)
                printf '%s' "$_in" | python3 -I -S "$SALA_ROOT/lib/guard.py" 2>/dev/null ) || exit 0
        [ "${_out:0:1}" = "{" ] && printf '%s\n' "$_out"
        exit 0 ;;
    notify)
        # the Notification hook (Thu Oct 22nd 2026): Claude Code raises permission_prompt (and the elicitation
        # types) once a dialog has waited about 6 s with no keystroke. sala alerts at once, once per question, through the stuck
        # watch's own path and state (lib/stuck.sh sq_instant): the 90 s post then finds the question posted and stays silent.
        # Bounded, never fails the turn: exit 0 whatever happens, nothing on stdout (but --dry-run's print). The wait is the lock (10 s) plus
        # the one post (SALA_STUCK_INSTANT_TIMEOUT, 15 s). The board step of a choice window is not run here (SQ_BOARD_DEFER): the watch's next tick takes it.
        [ -t 0 ] && { echo "salamander hook notify reads the Notification hook input on stdin (a settings.json hook)" >&2; exit 2; }
        _in=$(cat) || exit 0
        _dry=""; [ "${2:-}" = --dry-run ] && _dry=1
        _re='"notification_type"[[:space:]]*:[[:space:]]*"([^"]+)"'; _ty=""; [[ $_in =~ $_re ]] && _ty="${BASH_REMATCH[1]}"
        _re='"message"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'; _msg=""; [[ $_in =~ $_re ]] && _msg="${BASH_REMATCH[1]}"
        [ -n "$_ty" ] || case "$_msg" in *ermission*) _ty=permission_prompt;; esac   # a CLI that sends no type: its permission words
        [ -n "${TMUX_PANE:-}" ] || exit 0                               # a claude with no pane (claude -p, a unit) shows no dialog
        . "$SALA_ROOT/lib/common.sh"
        case "${SALA_STUCK_INSTANT:-on}" in 0|off|no|false) exit 0;; esac
        case " ${SALA_STUCK_INSTANT_TYPES:-permission_prompt elicitation_dialog elicitation_url_dialog} " in *" $_ty "*) ;; *) exit 0;; esac
        . "$SALA_ROOT/lib/stuck.sh"
        sq_on || exit 0
        _row=$(sq_panes | awk -F'|' -v p="$TMUX_PANE" '$2==p {print; exit}'); [ -n "$_row" ] || exit 0
        IFS='|' read -r _sess _pane _pid <<< "$_row"
        [ -n "$_sess" ] && [ "$_sess" != "${SALA_RC_SESSION:-}" ] || exit 0
        mkdir -p "$SALA_STATE_DIR" 2>/dev/null; touch "$SQ_STATE" 2>/dev/null
        SQ_SEND_TIMEOUT="${SALA_STUCK_INSTANT_TIMEOUT:-15}"; SQ_BOARD_DEFER=1
        ( flock -w 10 8 || exit 0; sq_instant "$_sess" "$_pane" "$_pid" "$_ty" "$_msg" "$_dry" ) 8>>"$SQ_STATE.lock" || true
        exit 0 ;;
    ask)
        # PreToolUse for a BACKGROUND `claude -p` run (lib/question.sh): park an AskUserQuestion instead of
        # leaving the run to hang or guess. A run without SALA_DEFER_QUESTIONS=1 is untouched: one test, exit.
        [ "${SALA_DEFER_QUESTIONS:-}" = 1 ] || exit 0
        [ -t 0 ] && { echo "salamander hook ask reads the PreToolUse hook input on stdin (a settings.json hook)" >&2; exit 2; }
        . "$SALA_ROOT/lib/common.sh"
        SALA_STATE_DIR="$SALA_STATE_DIR" SALA_DEFER_TOOLS="${SALA_DEFER_TOOLS:-AskUserQuestion}" python3 -I -S "$SALA_ROOT/lib/question.py" hook 2>/dev/null || true
        exit 0 ;;
    post-tool|prompt)
        # post-tool (PostToolUse, every tool call of every session) and prompt (UserPromptSubmit) carry two things to a session: the line a
        # waiting relaunch asks for (post-tool only; flag files under waiting/) and the sala notices nobody has shown it yet (`sala notice`,
        # lib/notice.sh) with the lines held for this conversation alone (held-lines/<session id>, lib/notice.py hold).
        # All are files in the state folder, so the common case is bash builtins only: glob
        # tests and one `-s` test, exit.
        _ev=PostToolUse; _wait=""
        if [ "$1" = prompt ]; then _ev=UserPromptSubmit; else _row_check; fi
        _sd="${XDG_STATE_HOME:-$HOME/.local/state}/salamander"; _wd="$_sd/waiting"; _nf="$_sd/notices.tsv"
        if [ "$_ev" = UserPromptSubmit ] && { [ "${SALA_CHAT_STORE:-on}" != off ] || compgen -G "$_sd/chat-record/store/*.sends-only" >/dev/null; } && [ ! -t 0 ]; then   # THE CHAT STORE: what reached the session as a prompt is appended to its store, before any early exit below
            _pl=""; IFS= read -r -d '' _pl || :
            _to=""; command -v timeout >/dev/null 2>&1 && _to=timeout
            printf '%s' "$_pl" | SALA_STATE_DIR="$_sd" SALA_REG_DIR="${SALA_REG_DIR:-$HOME/.claude/sessions}" ${_to:+"$_to" 10} python3 -I -S "$SALA_ROOT/lib/chatstore.py" prompt 2>/dev/null || :
            exec 0<<< "$_pl"                                           # the notice code below reads the payload from stdin as it always did
        fi
        if [ "$_ev" = PostToolUse ]; then set -- "$_wd"/*; [ -e "$1" ] && _wait=1; fi
        _lane=""; if [ "$_ev" = UserPromptSubmit ]; then set -- "$_sd"/lane-ran/*.next; [ -e "$1" ] && _lane=1; fi
        _held=""; set -- "$_sd"/held-lines/*; [ -e "$1" ] && _held=1
        # nothing waits for anyone, no notice is up, no lane note, nothing held: the common case, done
        [ -n "$_wait" ] || [ -s "$_nf" ] || [ -n "$_lane" ] || [ -n "$_held" ] || exit 0
        [ -t 0 ] && { echo "salamander hook $([ "$_ev" = PostToolUse ] && echo post-tool || echo prompt) reads the $_ev hook input on stdin (a settings.json hook)" >&2; exit 2; }
        IFS= read -r -N 512 _in || true                                # session_id leads the JSON; tool_response can run to megabytes: never read past what is needed
        _re='"session_id"[[:space:]]*:[[:space:]]*"([^"]+)"'
        if ! [[ $_in =~ $_re ]]; then IFS= read -r -N 3584 _more || true; _in="$_in$_more"; [[ $_in =~ $_re ]] || exit 0; fi
        _sid="${BASH_REMATCH[1]}"
        [ -z "$_lane" ] || _lane_turn "$_sd" "$_sid"
        _wtext=""; _agent=""
        # WHO MADE THE CALL. A tool call inside a subagent carries agent_id (the rest of the input is read only as far as needed: it is
        # in the first 8 KB). The waiting line and the notices are for the session's own turn: a call inside a subagent neither tells
        # nor claims the "told" mark, or the line would go into that subagent's context (a builder that runs subagents all day is
        # told by whichever of them calls a tool first, and its own turn never is) and the flag would read "told" for ever.
        _re='^[0-9A-Za-z_-]{8,64}$'; _more=""
        if [ "$_ev" = PostToolUse ]; then
            if { [ -n "$_wait" ] && [ -e "$_wd/$_sid" ] && [ ! -e "$_wd/$_sid.told" ]; } \
               || { [ -s "$_nf" ] && [[ $_sid =~ $_re ]] && [ "$_nf" -nt "$_sd/notices-seen/$_sid" ]; } \
               || { [ -n "$_held" ] && [[ $_sid =~ $_re ]] && [ -s "$_sd/held-lines/$_sid" ]; }; then
                IFS= read -r -N 8192 _more || true
                _re='"agent_id"[[:space:]]*:'
                [[ $_in$_more =~ $_re ]] && _agent=1
            fi
        fi
        if [ -n "$_wait" ] && [ -z "$_agent" ] && [ -e "$_wd/$_sid" ] && [ ! -e "$_wd/$_sid.told" ]; then   # a relaunch waits for this session and has not told it yet
            . "$SALA_ROOT/lib/common.sh"
            if waiting_told "$_sid"; then                              # two tool calls at once: the first tells
                _what=$(waiting_what "$_sid"); [ -n "$_what" ] || _what=recycle
                _cp=$(own_claude_pid 2>/dev/null)
                if hold_lift "$_sid" detach >/dev/null; then _wtext=$(relaunch_text "$_what" "$_cp" over)   # past the cap: nothing is held, so nothing to remember
                else hold_told "$_sid" "$_cp"; _wtext=$(relaunch_text "$_what" "$_cp"); fi
            fi
        fi
        _due=""; _skip=""
        _re='^[0-9A-Za-z_-]{8,64}$'
        # notices changed since this session last looked (once per session per change), or a line is held for it
        if [[ $_sid =~ $_re ]] && { { [ -s "$_nf" ] && [ "$_nf" -nt "$_sd/notices-seen/$_sid" ]; } ||
            [ -s "$_sd/held-lines/$_sid" ]; }; then
            _due=1
            [ -n "$_agent" ] && { _due=""; _skip=1; }                  # a tool call inside a subagent: the notice goes to the session's own turn, not into the subagent
        fi
        [ -n "$_due" ] || [ -n "$_wtext" ] || exit 0
        _t=(); command -v timeout >/dev/null 2>&1 && _t=(timeout 10)
        SALA_STATE_DIR="$_sd" SALA_NOTICE_PRE="$_wtext" SALA_NOTICE_SKIP="$_skip" ${_t[@]+"${_t[@]}"} python3 -I -S "$SALA_ROOT/lib/notice.py" deliver "$_sid" "$_ev" 2>/dev/null || true
        exit 0 ;;
    session-start)
        # SessionStart (phase 2): the explicit signal that a pane's session began a conversation. The hook input carries
        # session_id (the conversation, a claude session id), source (startup | resume | clear | compact | fork) and cwd. It must never fail
        # a start, and a SessionStart hook's stdout is added to the model's context, so all output goes to /dev/null except the context
        # lines named in the usage text above, and the exit status is 0 on every path. Nothing runs for compact (the conversation is the same) but a waiting lane note, nor for a headless `claude -p`
        # (CLAUDE_CODE_ENTRYPOINT=sdk-cli: a run a session starts inherits SALA_SESSION_ID, and is not the session). The same goes for
        # an interactive claude that is not in the row's own pane (below, THE ROW'S OWN PANE): it inherited the id from a shell and is not the session.
        [ -t 0 ] && { echo "salamander hook session-start reads the SessionStart hook input on stdin (a settings.json hook)" >&2; exit 0; }
        exec 3>&1 >/dev/null 2>&1                 # fd 3 is the hook's real stdout: only the lane note and the cleared background agent's line go there (one at most: a clear's conversation is new, so it has no lane record to differ from)
        [ "${CLAUDE_CODE_ENTRYPOINT:-}" = sdk-cli ] && exit 0
        _in=$(cat) || exit 0
        IFS= read -r -d '' _py <<'PY' || true   # the program in a variable: python's stdin stays the hook's payload
import json, re, sys
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
if not isinstance(d, dict) or d.get("agent_id"): sys.exit(0)   # a subagent's compaction fires this too, under the session's id: nothing here is for it
s, src = d.get("session_id"), d.get("source")
if isinstance(s, str) and isinstance(src, str) and re.fullmatch(r"[0-9A-Za-z_-]{8,64}", s): print(s + "\t" + src)
PY
        _out=$(printf '%s' "$_in" | python3 -I -S -c "$_py" 2>/dev/null) || exit 0
        IFS=$'\t' read -r _sid _src <<< "$_out"
        case "${_src:-}" in clear) _why=clear ;; resume|fork) _why=resume ;; startup) _why=start ;; compact) _why="" ;; *) exit 0 ;; esac
        [ -n "${_sid:-}" ] || exit 0
        if [ -z "$_why" ]; then                   # compact: the same conversation, nothing to record; a lane note no turn has had yet is said again
            [ -e "${XDG_STATE_HOME:-$HOME/.local/state}/salamander/lane-ran/$_sid.next" ] || exit 0
            . "$SALA_ROOT/lib/common.sh"; _lane_start "$_sid" "" compact >&3; exit 0
        fi
        . "$SALA_ROOT/lib/common.sh"
        _lane_start "$_sid" "$(own_claude_pid 2>/dev/null)" >&3   # THE LANE NOTE: the conversation's, whichever pane it is in
        _target="${SALA_SESSION_ID:-}"
        _t=(); command -v timeout >/dev/null 2>&1 && _t=(timeout 30)
        if _nested_claude; then               # a claude that a claude started (a `claude -p` from the pane's own claude keeps its entrypoint and its TMUX_PANE) is not the session
            ! sessions_on || sessions_note "hook session-start: conversation ${_sid:0:8} not recorded: the claude was started by another claude"
            exit 0
        fi
        if [ -n "$_target" ]; then            # THE ROW'S OWN PANE: the id sits in the pane's shell environment, so every claude started from that shell inherits it, a throwaway on a private tmux server included. Only the claude that IS in the row's pane may name the row
            _why_not=""
            if [ -z "${TMUX_PANE:-}" ]; then _why_not="the claude is in no tmux pane"
            elif ! on_fleet_server; then _why_not="the claude is on another tmux server ($FLEET_SOCKET_SEEN)"
            else
                IFS= read -r -d '' _py <<'PY' || true
import json, sys
try: r = json.load(sys.stdin)
except Exception: sys.exit(0)
if isinstance(r, dict) and isinstance(r.get("pane"), str): print(r["pane"])
PY
                _rp=$(${_t[@]+"${_t[@]}"} "$SALA_BIN" sessions resolve "$_target" --live --json </dev/null 3>&- 2>/dev/null | python3 -I -S -c "$_py" 2>/dev/null) || _rp=""
                _own=""; [ -z "$_rp" ] || _own=$(tmux list-panes -t "$(tmux_win_t "$_rp")" -F '#{pane_id}' 2>/dev/null | head -1)   # the row's pane id: the lookup _inbox_push makes
                if [ -z "$_rp" ]; then _why_not="the row is not live, or not found"
                elif [ -z "$_own" ]; then _why_not="the row's tmux session has no pane on this server"
                elif [ "$_own" != "$TMUX_PANE" ]; then _why_not="the claude is in pane $TMUX_PANE, the row's pane is $_own"
                fi
            fi
            if [ -n "$_why_not" ]; then
                ! sessions_on || sessions_note "hook session-start: conversation ${_sid:0:8} not recorded on row ${_target:0:8}: $_why_not"
                exit 0
            fi
        else                                  # a pane spawn did not make (adopted, restored) or a registry that was off at its spawn: the row of its tmux session name
            [ -n "${TMUX_PANE:-}" ] || exit 0
            on_fleet_server || exit 0
            _target=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null) || exit 0
            [ -n "$_target" ] && [ "$_target" != "${SALA_RC_SESSION:-}" ] || exit 0
            _own=$(tmux list-panes -t "$(tmux_win_t "$_target")" -F '#{pane_id}' 2>/dev/null | head -1)   # the session's pane, as above
            [ "$_own" = "$TMUX_PANE" ] || exit 0
        fi
        ${_t[@]+"${_t[@]}"} "$SALA_BIN" sessions record "$_target" --transcript "$_sid" --why "$_why" </dev/null 3>&- || true
        # A CLEARED BACKGROUND AGENT (lib/wrapup.sh clears an idle one when SALA_IDLE_WRAPUP=on; off by default): the conversation it was started with, whose first
        # message sent it to its mandate, is gone. The CLAUDE.md of its directory (the background brief) and the keeper hook's Current
        # state still reach it, but nothing tells it WHO it is or where its mandate is written. One line of context does: its name, its
        # project's page, and where the mandate lives (the agents map of that page, under `background:`). Only for source clear and a
        # live row whose role is back; every other start prints nothing, as before.
        if [ "${_src:-}" = clear ] && [ "${SALA_CLEAR_CONTEXT:-on}" != off ]; then
            IFS= read -r -d '' _py <<'PY' || true
import json, sys
try: r = json.load(sys.stdin)
except Exception: sys.exit(0)
if not isinstance(r, dict) or r.get("role") != "back" or r.get("side") or r.get("state") != "live": sys.exit(0)
name, proj = r.get("name") or "", r.get("project") or ""
if not name: sys.exit(0)
page = ("the gbrain page %s" % proj) if proj else "its project's gbrain page"
text = ("[sala] Your conversation was just cleared (sala clears a background agent that has been idle for about an hour, after asking it to write down "
        "what only it knew), so nothing of the earlier conversation is here. You are %s, a background agent of %s. Your mandate is your line "
        "under `background:` in the agents map of that page; your rules are the background brief in your CLAUDE.md; the project's Current state "
        "(shown to you above when you keep a page) and the board items you move are the rest. Read them before you take a job." % (name, page))
print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}, ensure_ascii=False))
PY
            _row=$(${_t[@]+"${_t[@]}"} "$SALA_BIN" sessions resolve "$_target" --live --json </dev/null 3>&- 2>/dev/null) || _row=""
            [ -n "$_row" ] && printf '%s' "$_row" | python3 -I -S -c "$_py" >&3
        fi
        exit 0 ;;
    stop)
        [ -t 0 ] && { echo "salamander hook stop reads the Stop hook input on stdin (a settings.json hook)" >&2; exit 2; }
        _row_check
        . "$SALA_ROOT/lib/common.sh"
        _pl=""; IFS= read -r -d '' _pl || :                              # all of stdin, by the shell: the store write and the program below each read it
        if [ "${SALA_CHAT_STORE:-on}" != off ] || compgen -G "$SALA_STATE_DIR/chat-record/store/*.sends-only" >/dev/null; then   # THE CHAT STORE: the final reply is appended to <state>/chat-record/store/<session>.jsonl (a file write, no network); never fails the turn
            _to=""; command -v timeout >/dev/null 2>&1 && _to=timeout
            printf '%s' "$_pl" | SALA_STATE_DIR="$SALA_STATE_DIR" SALA_REG_DIR="$SALA_REG_DIR" ${_to:+"$_to" 10} python3 -I -S "$SALA_ROOT/lib/chatstore.py" stop 2>/dev/null || :
        fi
        IFS= read -r -d '' _py <<'PY' || true   # the program in a variable: python's stdin stays the hook's payload
import json, os, sys, glob, time, random
bd, rd, sd = sys.argv[1], sys.argv[2], sys.argv[3]
try: d = json.load(sys.stdin)
except Exception: sys.exit(0)
if not isinstance(d, dict): sys.exit(0)
sid = d.get("session_id")
if not isinstance(sid, str) or not sid or "/" in sid or sid.startswith("."): sys.exit(0)
tasks = d.get("background_tasks")
if not isinstance(tasks, list): sys.exit(0)          # no field (an older CLI, a renamed one): no record — the safe answer
crons = d.get("session_crons"); crons = crons if isinstance(crons, list) else []
seen = status = regf = rname = ""                          # the registry row now: stamped at the turn's start; the flip comes after the hooks
for f in glob.glob(os.path.join(rd, "*.json")):
    try:
        with open(f) as fh: r = json.load(fh)
    except Exception: continue
    if isinstance(r, dict) and r.get("sessionId") == sid:
        regf, seen, status, rname = f, str(r.get("statusUpdatedAt") or ""), str(r.get("status") or ""), r.get("name"); break
def one(s, n=200):
    s = " ".join(str(s).split()); return s if len(s) <= n else s[:n] + "…"
lines = []
for t in tasks:
    if not isinstance(t, dict): t = {"description": t}
    extra = t.get("command") or t.get("agent_type") or (t.get("server") and "%s/%s" % (t.get("server"), t.get("tool"))) or t.get("name") or ""
    lines.append("task=%s %s: %s%s" % (one(t.get("type", "?"), 30), one(t.get("status", "?"), 20), one(t.get("description", "")), " (%s)" % one(extra, 120) if extra else ""))
for c in crons:
    if isinstance(c, dict): lines.append("cron=%s %s: %s" % (one(c.get("schedule", "?"), 40), "recurring" if c.get("recurring") else "once", one(c.get("prompt", ""))))
ident = "%d-%d" % (os.getpid(), random.randrange(1 << 30))
flip = seen if status == "idle" and seen else ""
body = ["id=%s" % ident, "epoch=%d" % int(time.time()), "seen=%s" % seen, "seen_status=%s" % status] + (["flip=%s" % flip] if flip else []) \
     + ["tasks=%d" % len(tasks), "crons=%d" % len(crons)] + lines
os.makedirs(bd, exist_ok=True)
tmp = os.path.join(bd, ".%s.%s" % (sid, ident))
with open(tmp, "w") as fh: fh.write("\n".join(body) + "\n")
os.replace(tmp, os.path.join(bd, sid))
try:                                                 # THE REPLY CLASS: one record per Stop, for the chat's answer gate (G2); any error leaves the hook as it was
    kd = os.path.join(sd, "replyclass"); now = int(time.time())
    if isinstance(rname, str) and rname:             # no registry row name: no record, as with no background_tasks
        bg = len(tasks) + len(crons)
        rec = {"v": 1, "session": sid, "at": now, "background": bg, "class": "pre-answer" if bg > 0 else "answer"}
        os.makedirs(kd, exist_ok=True)
        keep = now - 14 * 86400; path = os.path.join(kd, sid + ".jsonl"); old = []; MAXREC = 500
        try:                                         # only the tail is read (a record is ~150 bytes), so a file of any size costs the same; bytes-safe: a bad line is skipped
            with open(path, "rb") as fh:
                size = fh.seek(0, 2); cut = max(0, size - 256 * 1024); fh.seek(cut); raw = fh.read()
            old = raw.decode("utf-8", "replace").splitlines()
            if cut > 0: old = old[1:]                # the first line of a tail may be cut in half
        except OSError: pass
        def fresh(l):
            try: return json.loads(l)["at"] >= keep
            except Exception: return False
        tmp = os.path.join(kd, ".%s.%s" % (sid, ident))
        try:
            with open(tmp, "w", encoding="utf-8") as fh: fh.write("\n".join([l for l in old if fresh(l)][-(MAXREC - 1):] + [json.dumps(rec)]) + "\n")
            os.replace(tmp, path)
        finally:
            try: os.unlink(tmp)                      # gone after the rename; left only when the write failed
            except OSError: pass
        for f in glob.glob(os.path.join(kd, "*.jsonl")) + glob.glob(os.path.join(kd, ".*")):   # a session that stopped long ago leaves its file, a crash a dotfile
            try:
                if os.stat(f).st_mtime < (keep if f.endswith(".jsonl") else now - 86400): os.unlink(f)   # a dotfile: a day old is no write in flight
            except OSError: pass
except Exception: pass
print("\t".join([sid, str(len(tasks)), flip or "-", regf or "-", ident]))   # "-" for an empty field: `read` folds adjacent tabs
PY
        _out=$(printf '%s' "$_pl" | python3 -c "$_py" "$SALA_BUSY_DIR" "$SALA_REG_DIR" "$SALA_STATE_DIR" 2>/dev/null) || exit 0
        [ -n "$_out" ] || exit 0
        IFS=$'\t' read -r _sid _n _flip _regf _id <<< "$_out"; [ "$_flip" != - ] || _flip=""; [ "$_regf" != - ] || _regf=""
        _lane_turn "$SALA_STATE_DIR" "$_sid"
        if [ -n "$_flip" ]; then                                        # the row was idle already: the record is complete
            [ "$_n" = 0 ] && waiting_for "$_sid" && ready_wake
        elif [ -n "$_regf" ]; then                                      # the flip follows the hooks: a detached waiter stamps it
            # stdio closed: the CLI waits on the hook's pipes, and a waiter holding them would hold the turn (as feedback stop)
            if command -v setsid >/dev/null 2>&1; then setsid nohup "$SALA_BIN" hook stamp "$_sid" "$_id" "$_regf" "$_n" >/dev/null 2>&1 </dev/null &
            else nohup "$SALA_BIN" hook stamp "$_sid" "$_id" "$_regf" "$_n" >/dev/null 2>&1 </dev/null & fi
        fi
        exit 0 ;;
    subagent-stop)
        # SubagentStop: a subagent that has handed back and left a background shell running keeps
        # its parent's pane held (registry 'shell') for as long as the shell runs, and the shell is in no task list of the
        # parent's own: an until-loop once held a session's relaunch for hours. The hook stops the shells THAT
        # subagent started, and the processes those shells started (lib/holders.py has the proof and the rules), logs each to $SALA_LOG_DIR/salamander-subagent.log, and
        # never blocks, prints or fails: exit 0 on every path. SALA_SUBAGENT_CLEANUP=off turns it off.
        [ -t 0 ] && { echo "salamander hook subagent-stop reads the SubagentStop hook input on stdin (a settings.json hook)" >&2; exit 2; }
        _in=""; IFS= read -r -d '' _in || :                              # all of stdin, by the shell (no cat; a NUL byte ends it, the input is JSON text)
        ( _hb_after_mark "$_in" ) >/dev/null 2>&1 </dev/null || :       # the agent-state refresh (THE REFRESH AFTER A SUBAGENT ENDS): before the exits below, whatever the cleanup setting or the input
        case "${SALA_SUBAGENT_CLEANUP:-on}" in 0|off|no|false) exit 0;; esac
        _re='"type"[[:space:]]*:[[:space:]]*"shell"'
        [[ $_in =~ $_re ]] || exit 0                                    # no shell in the parent's task list: nothing to stop, the common case
        . "$SALA_ROOT/lib/common.sh"
        _t=(); command -v timeout >/dev/null 2>&1 && _t=(timeout 15)
        printf '%s' "$_in" 2>/dev/null | SALA_REG_DIR="$SALA_REG_DIR" SALA_SCRUB_PY="$SALA_SCRUB_PY" SALA_SUBAGENT_LOG="$SALA_LOG_DIR/salamander-subagent.log" \
            ${_t[@]+"${_t[@]}"} python3 -I -S "$SALA_ROOT/lib/holders.py" subagent-stop >/dev/null 2>&1 || true
        exit 0 ;;
    heartbeat-after)
        # internal: the detached worker `subagent-stop` leaves behind (THE REFRESH AFTER A SUBAGENT ENDS)
        . "$SALA_ROOT/lib/common.sh"
        _hb_after_worker
        exit 0 ;;
    permission-request)
        # PermissionRequest (auto-approve comes first, the dialog is the fallback): fires at once when a
        # dialog is about to show. An approval is the one line lib/permissions.py prints; everything it leaves (and every error) prints
        # nothing and exits 0, so the normal dialog shows and `hook notify` (D) alerts it. One python start, only on a prompt.
        [ -t 0 ] && { echo "salamander hook permission-request reads the PermissionRequest hook input on stdin (a settings.json hook)" >&2; exit 2; }
        . "$SALA_ROOT/lib/common.sh" >/dev/null 2>&1 || true
        SALA_PERMISSION_LOG="${SALA_LOG_DIR:-$HOME/.claude}/salamander-permission.log" SALA_SCRUB_PY="${SALA_SCRUB_PY:-}" \
            python3 -I -S "$SALA_ROOT/lib/permissions.py" 2>/dev/null || true
        exit 0 ;;
    stamp)
        . "$SALA_ROOT/lib/common.sh"
        _sid="${2:-}"; _id="${3:-}"; _regf="${4:-}"; _n="${5:-1}"
        [ -n "$_sid" ] && [ -n "$_id" ] && [ -n "$_regf" ] || exit 0
        _re_idle='"status"[[:space:]]*:[[:space:]]*"idle"'; _re_stamp='"statusUpdatedAt"[[:space:]]*:[[:space:]]*([0-9]+)'
        for ((_i = 0; _i < 480; _i++)); do
            [ -r "$_regf" ] || exit 0                                   # the process is gone (an /exit right after the turn)
            _row=""; { IFS= read -r -d '' _row < "$_regf"; } 2>/dev/null || :   # (the shell's own read, and _nap: no cat and sleep per poll)
            if [[ $_row =~ $_re_idle ]] && [[ $_row =~ $_re_stamp ]]; then
                busy_stamp "$_sid" "$_id" "${BASH_REMATCH[1]}" || exit 0   # a newer record replaced ours: its own waiter stamps it
                [ "$_n" = 0 ] && waiting_for "$_sid" && ready_wake
                exit 0
            fi
            _nap 0.25
        done
        exit 0 ;;
    *) awk '/^#   salamander hook stop /{p=1} p{print} /^#   salamander hook stamp /{exit}' "$SALA_ROOT/lib/hook.sh" | sed 's/^# \{0,1\}//'; exit 2 ;;   # by pattern, not a line range
esac
