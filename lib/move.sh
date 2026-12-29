# shellcheck shell=bash
# lib/move.sh — carry a session to another machine (and back, run on the machine that has it then), so that stopping at any step leaves one owner.
#
#   salamander move NAME --to MACHINE [--dry-run]
#   salamander move NAME --source MACHINE --to MACHINE  drive it from a third machine, neither end opening a connection (lib/move-drive.sh)
#   salamander move --settle [NAME]       finish or undo a move that stopped half way, here (either side)
#   salamander move-send status|offer|pack|renew|commit|abort|close NAME …    the sending side of a driven move; the transport runs it, never a hand
#   salamander move-recv check|stage|finish|discard NAME …     the receiving side; the transport runs it, never a hand
#
# THE ONE OWNER is stackshot's owner record (common.sh, THE OWNER RECORD), so a move needs SALA_OWNER_GATE=on on both machines. The steps, and who may start
# the session after a stop at each:
#   1 check     the destination answers, same salamander, claude and work folder commit, lane ready, name free; nothing in flight here; work committed and pushed
#   2 moving    the record says this machine, moving: NOBODY starts it
#   3 stop      `salamander sleep`, with every one of its checks but the front agent and the settle time
#   4 carry     transcripts (subagents too), registry row, lane, model, chat record, uploads: one bundle, staged apart at the destination
#   5 aside     the source's transcripts leave SALA_PROJECTS
#   6 commit    the record says the destination, owned: ONLY the destination starts it from here
#   7 finish    the destination installs the bundle and resumes the session (or leaves it asleep, as it was); the source drops its pane and rows
# A failure or a stop before 6 is undone (the record comes back to this machine at a later epoch, the transcripts too); after 6 it is only ever carried forward.
# The journal $SALA_STATE_DIR/moves/NAME says which half applies, and `--settle` reads the record, never the journal's step, to decide. While it is here, sala-web
# refuses a message for the session (web/src/sala_web/moving.py): one held on this machine would never reach a session that has left.
# NOBODY HAS TO RUN `--settle`: `salamander watch` runs it for every unfinished move, on both machines, from its timer (lib/watch.sh, move_settle_tick), so after a
# power loss or a cut connection the two sides finish or undo the move themselves. A run that cannot settle one changes nothing and is run again, at longer gaps
# when nothing changes here (up to 30 minutes).
# A POWER LOSS: what a later step or `--settle` needs is flushed to disk before that step (movebundle.py flush): the journal before the record says `moving`, the
# set-aside transcripts and the staged bundle before the commit, the installed files and rows before the staged bundle or the journal is removed.
# NOT CARRIED: background shells, monitors, crons, the scratchpad; the work folder (committed and pushed, the same commit there); memory goes by its own git repo.
#
# THE TRANSPORT (MACHINE is the other machine's name on the owner record): SALA_MOVE_TRANSPORT is a command, run as `$SALA_MOVE_TRANSPORT MACHINE VERB ARGS…`, that runs `salamander move-recv VERB ARGS…` on MACHINE with
# the caller's stdin and stdout. Unset (the default): move refuses, and so does every move-recv. salamander ships one over ssh (bin/sala-move-ssh). What the receiving
# side takes from it, and on whose word, is at "the destination" below.
# SALA_MOVE_STOP_AT=<point> kills the run at that point (the suite's forced stops).

usage="usage: salamander move NAME --to MACHINE [--dry-run] | NAME --source MACHINE --to MACHINE [--dry-run] | --settle [NAME]
  carries an idle session to another machine: stops its claude here, takes its transcripts, chat record and settings along, makes that machine its owner and resumes it there
  to bring it back, run the same command on the machine that owns it then
  --source MACHINE: run on a third machine, which reaches both and carries the session from the first to the second; run it again to finish after a cut
  --settle [NAME]: finish a move that had already changed owner, or undo one that had not (either machine); salamander watch runs it by itself
  needs SALA_OWNER_GATE=on on both machines and SALA_MOVE_TRANSPORT"

MV_OUT="$SALA_STATE_DIR/moves"; MV_IN="$SALA_STATE_DIR/moves-in"; MV_RELAY="$SALA_STATE_DIR/move-relay"; MV_KEPT="$SALA_STATE_DIR/moved-away"
MV_COMING="$MV_IN/.arrivals"; MV_DONE="$MV_IN/.done"   # no session's name begins with a dot
MV_KEEP_FREE=$((100 * 1024 * 1024))   # bytes of a disk that a move leaves free
MV_FORCE=""   # set by a verb that knows the driver has given up, or is the one asking
MV_SPEC_MAX=16384   # bytes `move-recv check` reads: a few short lines, the longest a folder's path
MV_CHAT="$SALA_STATE_DIR/chat-record"; MV_UPLOADS="$SALA_WEB_STATE_DIR/uploads"   # the chat store is sala's (chatstore.py); uploads and the outbox are sala-web's
mv_py() { python3 -I "$SALA_ROOT/lib/movebundle.py" "$@"; }
mv_flush() { mv_py flush "$@"; }
# mv_flush_state <uuid>: the rows and the asleep mark a move writes or drops on this machine
mv_flush_state() { mv_flush "$SALA_SIDECAR" "$SALA_SESSIONS_FILE" "$SALA_LANES" "$SALA_MODELS" "$SALA_SLEEP_DIR/$1" "$SALA_RESURRECT_DIR/last"; }
mv_stop() { [ "${SALA_MOVE_STOP_AT:-}" != "$1" ] || kill -9 "$$"; }
mv_name_ok() { case "$1" in ''|[.-]*|*[!A-Za-z0-9._-]*) return 1 ;; esac; return 0; }
mv_commit_id() { git -c core.fsmonitor=false -C "$1" rev-parse HEAD 2>/dev/null || echo none; }
mv_uuid_ok() { [[ $1 =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]; }   # a bundle's conversation id reaches `claude --resume`
# mv_cwd_ok <folder>: the folder a session arriving here may be resumed in. Never one the move itself writes: claude and git run what such a folder says
mv_cwd_ok() {
    local c d r
    case "$1" in /*) ;; *) return 1 ;; esac
    [[ $1 != *[[:cntrl:]]* ]] || return 1
    c=$(realpath -m -- "$1") || return 1
    for d in "$SALA_PROJECTS" "$MV_CHAT" "$MV_UPLOADS" "$SALA_STATE_DIR" "$SALA_WEB_STATE_DIR"; do
        r=$(realpath -m -- "$d") || return 1
        case "$c/" in "$r"/*) return 1 ;; esac
    done
}
# mv_room → the bytes a bundle may take here: SALA_MOVE_MAX_MB (4096), and MV_KEEP_FREE of the disk stays free
mv_room() {   # [folder on the disk asked about]
    local free max=${SALA_MOVE_MAX_MB:-4096}
    case "$max" in ''|*[!0-9]*) max=4096 ;; esac
    free=$(df -Pk "${1:-$MV_IN}" | awk 'NR==2 {print $4}')
    free=$((${free:-0} * 1024 - MV_KEEP_FREE)); max=$((max * 1024 * 1024))
    [ "$free" -lt "$max" ] || free=$max
    echo "$((free > 0 ? free : 0))"
}
# mv_private <folder…>: made, and the owner's alone: a bundle holds transcripts
mv_private() { mkdir -p "$@" && chmod 700 "$@"; }
# mv_busy_why <session> <uuid> [committed] → 0 with the reason when a pane of it holds what a move would end or leave behind: another conversation, or a command
mv_busy_why() {
    local pn pp c kp q k sid
    # only after the commit: a claude on it is another row's own when the conversation's row is under another name (moved back renamed, before this settle)
    { [ -n "${3:-}" ] && [ -n "$(ledger_uuid_rows "$2" "$1")" ]; } || ! mv_other_why "$1" "$2" || return 0
    tmux has-session -t "=$1" 2>/dev/null || return 1
    while read -r pn pp; do
        c=$(claude_pid_under "$pp" || true)
        if [ -n "$c" ]; then
            sid=$(registry_field "$c" sessionId)
            [ -z "$sid" ] || [ "$sid" = "$2" ] || { echo "a claude in its pane $pn is on another conversation ($sid) than its pane-map row ($2)"; return 0; }
            [ "$c" != "$pp" ] || continue
        else
            k=$(ps -o comm= -p "$pp")
            case "${k#-}" in ''|bash|zsh|sh|dash|fish) ;; *) echo "'$k' runs in its tmux pane $pn"; return 0 ;; esac
        fi
        for kp in $(pgrep -P "$pp"); do
            q=$c   # the child the claude is under is the claude's own
            while [ -n "$q" ] && [ "$q" != "$kp" ] && [ "$q" -gt 1 ]; do q=$(ps -o ppid= -p "$q"); q=${q// /}; done
            [ "$q" != "$kp" ] || continue
            k=$(ps -o comm= -p "$kp") || continue
            echo "a command is running in its tmux pane $pn: $k"; return 0
        done
    done < <(tmux list-panes -s -t "$(tmux_win_t "$1")" -F '#{pane_id} #{pane_pid}')
    return 1
}
mv_pane_claudes() {  # <name> → the pids of the claudes in the panes of its tmux session, one a line
    local pp
    tmux has-session -t "=$1" 2>/dev/null || return 0
    while read -r pp; do claude_pid_under "$pp" || true; done < <(tmux list-panes -s -t "$(tmux_win_t "$1")" -F '#{pane_pid}')
}
# mv_other_why <name> <uuid> → 0 with the reason when a claude other than one in the session's panes holds the conversation (another terminal, a headless
# resume, a background job): it would outlive the stop, and nothing may resume a conversation twice, so the session could not be started here again.
mv_other_why() {
    local own p f j
    own=" $(mv_pane_claudes "$1" | tr '\n' ' ') "
    for p in $own; do
        ! parked_job_r j "$p" || { echo "its conversation is in a background job ($j): end that job, or bring it back into the pane"; return 0; }
    done
    for f in "$SALA_REG_DIR"/*.json; do
        p=${f##*/}; p=${p%.json}
        case "$p" in ''|*[!0-9]*) continue ;; esac
        case "$own" in *" $p "*) continue ;; esac
        kill -0 "$p" 2>/dev/null && [ "$(registry_field "$p" sessionId)" = "$2" ] || continue
        echo "another claude (pid $p) is on its conversation: end it first"; return 0
    done
    return 1
}
mv_wait_free() {  # <uuid> → 0 once no claude holds the conversation: an ending one is given the time an /exit gets
    local n=0
    while live_pane_for_uuid "$1" >/dev/null; do
        [ "$n" -lt "${SALA_EXIT_WAIT:-30}" ] || return 1
        n=$((n + 1)); sleep 1
    done
}
# mv_resume_here <name> <uuid> → 0 when the session runs here, not marked asleep: an undone move leaves it as it found it
mv_resume_here() {
    local n=0
    if [ -n "$(mv_pane_claudes "$1")" ]; then
        ! is_sleeping "$1" || "$SALA_BIN" wake "$1"
        return
    fi
    mv_wait_free "$2" || { echo "✗ $1: its conversation runs elsewhere (pid and pane: $(live_pane_for_uuid "$2")): end it" >&2; return 1; }
    if is_sleeping "$1"; then "$SALA_BIN" wake "$1" || return 1
    elif tmux has-session -t "=$1" 2>/dev/null; then "$SALA_BIN" revive --only "$1" >&2 || true
    else restore_session "$1" >&2 || true; fi
    while [ -z "$(mv_pane_claudes "$1")" ]; do
        [ "$n" -lt 30 ] || return 1
        n=$((n + 1)); sleep 1
    done
}
# mv_marked_other <uuid> <name> → 0 when the conversation's asleep mark is under another name than <name>
mv_marked_other() {
    local marked=""
    { read -r _ marked < "$SALA_SLEEP_DIR/$1"; } 2>/dev/null || true
    [ -n "$marked" ] && [ "$marked" != "$2" ]
}
mv_held_why() {  # <name> → 0 with the reason when the web outbox still holds or failed to send a message for it (it is kept on this machine, and is not carried)
    local n
    n=$(mv_py held --name "$1" --sessions "$SALA_SESSIONS_FILE" --outbox "$SALA_WEB_STATE_DIR/outbox") || { echo "its web outbox could not be read"; return 0; }
    [ "$n" != 0 ] || return 1
    echo "$n message(s) held or failed for it in the web outbox: let them be sent, or cancel them"
}
# mv_record <name> → 0 with R_HERE R_MACHINE R_EPOCH R_STATE from the server now; 1 with R_WHY
mv_record() {
    local out k v
    R_HERE=""; R_MACHINE=""; R_EPOCH=""; R_STATE=""
    out=$(owner_py record "$1" 2>&1) || { R_WHY=${out##*$'\n'}; return 1; }
    while IFS='=' read -r k v; do case "$k" in here) R_HERE=$v ;; machine) R_MACHINE=$v ;; epoch) R_EPOCH=$v ;; state) R_STATE=$v ;; esac; done <<< "$out"
}
mv_send() {  # <machine> <verb> <args…>: the transport, with the caller's stdin and stdout
    local t=()
    read -ra t <<< "${SALA_MOVE_TRANSPORT:-}"
    [ "${#t[@]}" -gt 0 ] || { echo "SALA_MOVE_TRANSPORT is not set" >&2; return 1; }
    "${t[@]}" "$@"
}
# one run per session at a time: the run re-executes itself under flock (-o: no child inherits the lock, so a tmux server it starts never holds it). The receiving side
# waits for its lock: a caller that was cut off may still be at work here. A lock file's name begins with a dot, as no session's name does, so no name reaches
# another session's lock
mv_locked() {  # <lock file> <argv of this verb…>
    local lock=$1; shift
    if [ "${SALA_MOVE_LOCKED:-}" != "$lock" ]; then
        mkdir -p "${lock%/*}" || die "cannot make ${lock%/*}"
        local rc=0 wait=(-n)
        case "${sub:-}:$lock" in *:"$MV_IN"/*|move-send:*) wait=(-w 180) ;; esac
        SALA_MOVE_LOCKED=$lock flock "${wait[@]}" -o -E 75 "$lock" "$SALA_BIN" "$@" || rc=$?
        [ "$rc" != 75 ] || die "another move of this session is running here"
        exit "$rc"
    fi
    unset SALA_MOVE_LOCKED
}
mv_journal_write() {  # <name> <step>: the move's facts, from the MVJ_ variables, atomically
    local d="$MV_OUT/$1"
    mv_private "$MV_OUT" "$d" && printf 'step=%s\nto=%s\ndest=%s\nuuid=%s\ncwd=%s\nawake=%s\nxfer=%s\ndriven=%s\n' "$2" "$MVJ_TO" "$MVJ_DEST" "$MVJ_UUID" "$MVJ_CWD" "$MVJ_AWAKE" "$MVJ_XFER" "${MVJ_DRIVEN:-}" > "$d/journal.new" &&
        mv_flush "$d/journal.new" && mv -f "$d/journal.new" "$d/journal" && mv_flush "$d/journal" || return 1
    [ -z "${MVJ_DRIVEN:-}" ] || : > "$d/lease"   # a step the driving machine asked for: it is at work (common.sh, move_leased)
}
mv_journal_read() {  # <name> → 0 with the MVJ_ variables
    local k v
    MVJ_TO=""; MVJ_DEST=""; MVJ_UUID=""; MVJ_CWD=""; MVJ_AWAKE=""; MVJ_XFER=""; MVJ_DRIVEN=""; MVJ_STEP=""
    [ -r "$MV_OUT/$1/journal" ] || return 1
    while IFS='=' read -r k v; do case "$k" in step) MVJ_STEP=$v ;; driven) MVJ_DRIVEN=$v ;; to) MVJ_TO=$v ;; dest) MVJ_DEST=$v ;; uuid) MVJ_UUID=$v ;; cwd) MVJ_CWD=$v ;; awake) MVJ_AWAKE=$v ;; xfer) MVJ_XFER=$v ;; esac; done < "$MV_OUT/$1/journal"
}
# mv_git_pushed <folder> <what> → 0 clean and on a remote branch; else the reason on stdout
mv_git_pushed() {
    local s
    s=$(git -C "$1" status --porcelain 2>&1) || { echo "git cannot read $2 $1"; return 1; }
    [ -z "$s" ] || { echo "$2 $1 has uncommitted changes"; return 1; }
    [ -n "$(git -C "$1" branch -r --contains HEAD 2>/dev/null)" ] || { echo "$2 $1: its commit is not pushed"; return 1; }
}
mv_memory_dir() { local s=${1//[^A-Za-z0-9]/-}; echo "$SALA_PROJECTS/$s/memory"; }   # the CLI's folder for a cwd

# ── the source ────────────────────────────────────────────────────────────────────────────────────────────────────────
# mv_checks <name> <machine> <dry> → 0 with C_UUID C_CWD C_AWAKE C_SPEC and the record's R_ variables; the source's own refusals
mv_checks() {
    local name=$1 to=$2 dry=$3 row uuid cwd awake=1 mem why lane caller size
    refuse() { if [ "$dry" = 1 ]; then echo "[dry-run] would refuse: $1"; echo "[dry-run] nothing was changed"; exit 1; fi; die "'$name': not moved — $1"; }
    owner_gate_on || refuse "the owner record is off (SALA_OWNER_GATE): without it nothing keeps the two machines from both running the session"
    [ -n "${SALA_MOVE_TRANSPORT:-}" ] || refuse "no transport: SALA_MOVE_TRANSPORT names the command that reaches the other machine"
    why=$(move_pending_why "$name") && refuse "$why"
    ledger_frozen && refuse "the pane map is $(ledger_freeze_line)"
    caller=$(ancestry_session 2>/dev/null || true); [ -n "$caller" ] || caller=${SALA_OP_FROM:-}
    [ "$name" != "$caller" ] || refuse "it is the session that asks, and a move would end the call that made it"
    [ "$name" != "${SALA_RC_SESSION:-}" ] && ! is_shell_session "$name" || refuse "not a Claude session that sala moves"
    case " ${SALA_NO_RELAUNCH//[$'\t\n']/ } " in *" $name "*) refuse "managed outside sala (SALA_NO_RELAUNCH)" ;; esac
    row=$(ledger_row "$name"); [ -n "$row" ] || refuse "not in the pane map"
    IFS=$'\t' read -r _ uuid _ cwd <<< "$row"
    [ -n "$uuid" ] && [ -d "$cwd" ] || refuse "its pane-map row has no conversation or its folder '$cwd' is gone"
    why=$(mv_busy_why "$name" "$uuid") && refuse "$why"
    why=$(mv_held_why "$name") && refuse "$why"
    mv_record "$name" || refuse "$R_WHY"
    [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = owned ] || refuse "this machine is not its owner: the record says ${R_MACHINE:-nothing}${R_STATE:+, $R_STATE}"
    lane=$(lane_for_session "$name"); [ "$lane" != sdk ] || refuse "on the sdk lane"
    if is_sleeping "$name"; then awake=0
    else
        why=$(SALA_MOVE=1 "$SALA_BIN" sleep "$name" --dry-run 2>&1) || refuse "$(printf '%s\n' "$why" | grep -m1 'would refuse' | sed 's/.*would refuse: //')"
    fi
    if git -C "$cwd" rev-parse --is-inside-work-tree >/dev/null 2>&1; then why=$(mv_git_pushed "$cwd" "the work folder") || refuse "$why"
    else echo "ℹ $cwd is not a git checkout: no file of it is carried"; fi
    mem=$(mv_memory_dir "$cwd")
    if [ -e "$mem/.git" ]; then why=$(mv_git_pushed "$mem" "the memory folder") || refuse "$why"
    elif [ -d "$mem" ]; then echo "ℹ $mem is not a git checkout: memory is not carried"; fi
    size=$(du -sck "$SALA_PROJECTS"/*/"$uuid".jsonl "$SALA_PROJECTS"/*/"$uuid" 2>/dev/null | tail -1 | cut -f1)
    [ "$to" != "$R_HERE" ] || refuse "$to is this machine"
    C_UUID=$uuid; C_CWD=$cwd; C_AWAKE=$awake
    C_SPEC=$(printf 'uuid=%s\ncwd=%s\ncommit=%s\nsala=%s\nclaude=%s\nlane=%s\nkb=%s\n' "$uuid" "$cwd" "$(mv_commit_id "$cwd")" "$(mv_commit_id "$SALA_ROOT")" "$(claude_ver)" "$lane" "${size:-0}")
}
mv_run() {  # <name> <machine> <dry>
    local name=$1 to=$2 dry=$3 why answer
    mv_checks "$name" "$to" "$dry"
    answer=$(printf '%s\n' "$C_SPEC" | mv_send "$to" check "$name") || answer=${answer:-"no $to did not answer"}
    answer=${answer##*$'\n'}
    case "$answer" in "ok "?*) ;; *) refuse "$to: ${answer#no }" ;; esac
    MVJ_TO=$to; MVJ_DEST=${answer#ok }; MVJ_UUID=$C_UUID; MVJ_CWD=$C_CWD; MVJ_AWAKE=$C_AWAKE; MVJ_XFER=$(cat /proc/sys/kernel/random/uuid); MVJ_DRIVEN=""
    [ "$MVJ_DEST" != "$R_HERE" ] || refuse "$to is this machine"
    [ "$MVJ_DEST" = "$to" ] || refuse "the machine reached as '$to' calls itself $MVJ_DEST: name it so, or fix the transport"
    if [ "$dry" = 1 ]; then
        echo "[dry-run] would move '$name' ($([ "$C_AWAKE" = 1 ] && echo awake || echo asleep), conversation $C_UUID) from $R_HERE to $MVJ_DEST; nothing was changed"; return 0
    fi
    mv_take_off "$name"
    why=$(mv_send "$to" stage "$name" "$MVJ_XFER" < "$MV_OUT/$name/bundle") || mv_fail "$name" "$to did not take the bundle: ${why##*$'\n'}"
    [ "${why##*$'\n'}" = "$(mv_sum "$MV_OUT/$name/bundle")" ] || mv_fail "$name" "the bundle at $to is not the one sent"
    mv_journal_write "$name" staged; mv_stop after-stage
    mv_commit "$name"
    mv_forward "$name"
}
mv_sum() { sha256sum < "$1" | cut -d' ' -f1; }
# mv_take_off <name>, after mv_checks and with the MVJ_ variables: journal, record 'moving', stop claude, pack
mv_take_off() {
    local name=$1 why ml="" me="" uuid=$MVJ_UUID cwd=$MVJ_CWD awake=$MVJ_AWAKE
    mv_journal_write "$name" begun || die "'$name': not moved — its journal could not be written"
    mv_stop after-journal
    owner_py set "$name" "$R_EPOCH" "$R_HERE" moving >/dev/null 2>&1 || true   # the record, not this call's answer, says whether it took
    mv_record "$name" && [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = moving ] || mv_fail "$name" "the record did not take 'moving'"
    mv_journal_write "$name" moving; mv_stop after-moving
    if [ "$awake" = 1 ]; then
        why=$(SALA_MOVE=1 "$SALA_BIN" sleep "$name" 2>&1) || mv_fail "$name" "its claude was not stopped: ${why##*$'\n'}"
    fi
    mv_wait_free "$uuid" || mv_fail "$name" "its conversation is still running"
    why=$(mv_busy_why "$name" "$uuid") && mv_fail "$name" "$why"
    mv_journal_write "$name" stopped; mv_stop after-stop
    ml=$(model_row "$name")
    if [ -n "$ml" ]; then IFS=$'\t' read -r ml me <<< "$ml"; fi
    why=$(mv_py pack --out "$MV_OUT/$name/bundle" --name "$name" --uuid "$uuid" --cwd "$cwd" --awake "$awake" --lane "$(lane_row "$name")" --model "$ml" --effort "$me" \
        --xfer "$MVJ_XFER" --sessions "$SALA_SESSIONS_FILE" --projects "$SALA_PROJECTS" --chat "$MV_CHAT" --uploads "$MV_UPLOADS" 2>&1) || mv_fail "$name" "${why##*$'\n'}"
    mv_journal_write "$name" packed; mv_stop after-pack
}
# mv_commit <name>: the destination holds the bundle. Transcripts aside, then the record names it
mv_commit() {
    local name=$1 why
    mv_py aside --bundle "$MV_OUT/$name/bundle" --projects "$SALA_PROJECTS" --into "$MV_OUT/$name/aside" || mv_fail "$name" "its transcripts could not be set aside"
    mv_journal_write "$name" aside; mv_stop after-aside
    why=$(mv_held_why "$name") && mv_fail "$name" "$why"
    mv_record "$name" || mv_fail "$name" "$R_WHY"
    owner_py set "$name" "$R_EPOCH" "$MVJ_DEST" owned >/dev/null 2>&1 || true
    mv_record "$name" || die "'$name': $R_WHY, so it is not known whether $MVJ_DEST owns it now; nothing starts it until then: salamander move --settle $name"
    [ "$R_MACHINE" = "$MVJ_DEST" ] || mv_fail "$name" "the record did not go to $MVJ_DEST"
    mv_stop after-commit
}
mv_fail() {  # <name> <why>: a move that has not changed owner is undone
    echo "✗ $1: not moved — $2" >&2
    MV_FORCE=1 mv_settle_out "$1"
    exit 1
}
mv_forward() {  # <name>: the record names the destination. Finish there, then drop what is left here
    local name=$1 out done_there=0
    mv_journal_write "$name" committed
    if out=$(mv_send "$MVJ_TO" finish "$name" "$MVJ_XFER" 2>&1); then done_there=1
    # the destination lost its staged copy: the bundle is kept here until it has finished, so it is sent again
    elif [[ $out == *"nothing is staged here"* ]] && [ -r "$MV_OUT/$name/bundle" ] && mv_send "$MVJ_TO" stage "$name" "$MVJ_XFER" < "$MV_OUT/$name/bundle" >/dev/null; then
        out=$(mv_send "$MVJ_TO" finish "$name" "$MVJ_XFER" 2>&1) && done_there=1
    fi
    [ "$done_there" = 1 ] || die "'$name': $MVJ_DEST owns it now but has not finished taking it (${out##*$'\n'}): salamander move --settle $name — its transcripts stay under $MV_OUT/$name/aside"
    mv_stop after-finish
    mv_close "$name"
}
# mv_close <name>, after the destination has finished: drop the pane and rows here, keep the transcripts set aside
mv_close() {
    local name=$1 pp why
    if tmux has-session -t "=$name" 2>/dev/null; then
        while read -r pp; do
            [ -z "$pp" ] || [ -z "$(claude_pid_under "$pp" || true)" ] || die "'$name': moved, but a claude runs in its tmux session here; end it by hand, then: salamander move --settle $name"
        done < <(tmux list-panes -s -t "$(tmux_win_t "$name")" -F '#{pane_pid}')
        why=$(mv_busy_why "$name" "$MVJ_UUID" committed) && die "'$name': moved, but $why; end it by hand, then: salamander move --settle $name"
        tmux kill-session -t "=$name" || die "'$name': moved, but its tmux session here could not be closed: salamander move --settle $name"
    fi
    if [ -n "$(ledger_row "$name")" ]; then ledger_write retire "$name" || die "'$name': moved, but its pane-map row here stays: salamander move --settle $name"; fi
    mv_marked_other "$MVJ_UUID" "$name" || sleeping_clear "$MVJ_UUID"   # another name's mark: renamed there and moved back before this settle
    lane_drop "$name" || true; model_drop "$name" || true
    # its registry row stays here, retired; the mark is what lets the session come back under it (movebundle.py, class Here)
    ! sessions_on || ( flock -w 30 6 || exit 1; sessions_py left "$name" "$MVJ_UUID" "$MVJ_XFER" ) 6>>"$SALA_SIDECAR.lock" || die "'$name': moved, but its registry row here could not be marked: salamander move --settle $name"
    if [ -d "$MV_OUT/$name/aside" ]; then   # the only copy left here: the folder is not removed until it is kept
        mkdir -p "$MV_KEPT" && mv "$MV_OUT/$name/aside" "$MV_KEPT/$name.$MVJ_XFER" || die "'$name': moved, but its set-aside transcripts could not be kept under $MV_KEPT: salamander move --settle $name"
    fi
    mv_flush "$MV_KEPT/$name.$MVJ_XFER" && mv_flush_state "$MVJ_UUID" || die "'$name': moved, but what is left here could not be flushed to disk: salamander move --settle $name"
    rm -rf "${MV_OUT:?}/${name:?}"
    echo "✅ $name: moved to $MVJ_DEST; its transcripts here are kept, not resumable, under $MV_KEPT"
}
mv_settle_out() {  # <name>: by the record, carry the journaled move forward or undo it
    local name=$1 epoch
    MVJ_DRIVEN=""
    mv_journal_read "$name" || return 0
    mv_record "$name" || { echo "✗ $name: $R_WHY — the move stays as it is: salamander move --settle $name" >&2; return 1; }
    if [ -n "$MVJ_DRIVEN" ]; then   # this machine opens no connection: what needs the destination waits for the driver
        if [ "$R_MACHINE" != "$R_HERE" ]; then
            echo "• $name: the record names ${R_MACHINE:-nothing}; the machine that drives this move closes it here: salamander move $name --source $R_HERE --to $MVJ_DEST"; return 0
        fi
        local left
        if [ -z "${MV_FORCE:-}" ] && left=$(move_leased "$name"); then echo "• $name: a move of it is being driven from another machine; left as it is for $left s"; return 0; fi
    elif [ "$R_MACHINE" = "$MVJ_DEST" ]; then mv_forward "$name"; return
    elif [ "$R_MACHINE" != "$R_HERE" ]; then
        # nothing (renamed there) or a third machine (moved on): only the destination's own word that it finished this transfer lets the source drop it
        mv_send "$MVJ_TO" finish "$name" "$MVJ_XFER" >/dev/null 2>&1 || {
            echo "✗ $name: the record names ${R_MACHINE:-nothing} and $MVJ_DEST has not confirmed that it finished this move — left as it is: salamander move --settle $name" >&2; return 1; }
        mv_forward "$name"; return
    fi
    if [ "$R_STATE" = moving ]; then
        # the commit may still be on its way (a call that timed out): take the record at a later epoch first, so it is refused, before anything is discarded
        epoch=$R_EPOCH
        owner_py set "$name" "$epoch" "$R_HERE" moving >/dev/null 2>&1 || true
        mv_record "$name" || { echo "✗ $name: $R_WHY — the move stays as it is: salamander move --settle $name" >&2; return 1; }
        if [ "$R_MACHINE" = "$MVJ_DEST" ] && [ -z "$MVJ_DRIVEN" ]; then mv_forward "$name"; return; fi
        [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_EPOCH" != "$epoch" ] || { echo "✗ $name: the record was not taken back: salamander move --settle $name" >&2; return 1; }
    fi
    [ -n "$MVJ_DRIVEN" ] || mv_send "$MVJ_TO" discard "$name" "$MVJ_XFER" >/dev/null 2>&1 || true   # a staged copy left there is never installed: finish asks the record
    mv_py restore --from "$MV_OUT/$name/aside" --projects "$SALA_PROJECTS" || { echo "✗ $name: its transcripts could not be put back: salamander move --settle $name" >&2; return 1; }
    if [ "$R_STATE" = moving ]; then
        owner_py set "$name" "$R_EPOCH" "$R_HERE" owned >/dev/null 2>&1 || true
        mv_record "$name" && [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = owned ] || { echo "✗ $name: the record is still 'moving': salamander move --settle $name" >&2; return 1; }
    fi
    if [ "$MVJ_AWAKE" = 1 ] && ! mv_resume_here "$name" "$MVJ_UUID"; then   # the journal stays, so --settle tries again
        echo "✗ $name: the move is undone and it is this machine's, but it is not running: once the lines above are cleared, salamander move --settle $name" >&2; return 1
    fi
    rm -rf "${MV_OUT:?}/${name:?}"
    echo "• $name: the move to $MVJ_DEST is undone — it is this machine's, as before"
}

# mv_settle_lost <name>: --settle with no journal and no staged copy here. The record says which half applies and the bundle kept here gives the facts, so the move
# is undone or carried forward as with a journal. Nothing set aside is deleted
mv_settle_lost() {
    local name=$1 d="$MV_OUT/$1" kept="" uuid="" awake="" epoch
    [ -z "$(find "$d/aside" -type f 2>/dev/null)" ] || kept="; its transcripts set aside here stay under $d/aside"
    if [ -r "$d/bundle" ]; then
        uuid=$(mv_py get --bundle "$d/bundle" uuid 2>/dev/null) && mv_uuid_ok "$uuid" && awake=$(mv_py get --bundle "$d/bundle" awake 2>/dev/null) || uuid=""
    fi
    if ! mv_record "$name"; then   # nothing is known, so nothing is removed
        die "'$name': there is no move journal here and $R_WHY, so it is not known whether a move is unfinished$kept: salamander move --settle $name"
    elif [ "$R_MACHINE" = "$R_HERE" ] && { [ "$R_STATE" = moving ] || [ -n "$kept" ] || { [ -e "$d/bundle" ] && [ -n "$(ledger_row "$name")" ]; }; }; then   # the bundle stays until it runs
        if [ "$R_STATE" = moving ]; then
            epoch=$R_EPOCH
            owner_py set "$name" "$epoch" "$R_HERE" moving >/dev/null 2>&1 || true   # a later epoch: a commit still on its way is refused
            mv_record "$name" && [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_EPOCH" != "$epoch" ] || die "'$name': the record was not taken back: salamander move --settle $name"
        fi
        mv_py restore --from "$d/aside" --projects "$SALA_PROJECTS" || die "'$name': its transcripts could not be put back from $d/aside: salamander move --settle $name"
        if [ "$R_STATE" = moving ]; then
            owner_py set "$name" "$R_EPOCH" "$R_HERE" owned >/dev/null 2>&1 || true
            mv_record "$name" && [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = owned ] || die "'$name': the record is still 'moving': salamander move --settle $name"
        fi
        if [ -n "$uuid" ] && [ "$awake" = 1 ] && ! mv_resume_here "$name" "$uuid"; then
            die "'$name': its move journal is missing; it is this machine's again, but it is not running: once the lines above are cleared, salamander move --settle $name"
        fi
        rm -rf "${MV_OUT:?}/${name:?}"
        echo "• $name: its move journal is missing and the move never changed owner, so it is undone — it is this machine's"
        [ -n "$uuid" ] || echo "⚠ $name: there is no bundle either, so whether it was awake is not known: salamander wake $name if it is not running"
        return
    elif [ "$R_MACHINE" != "$R_HERE" ] && [ -n "$kept" ]; then
        [ -n "$uuid" ] && [ -n "$R_MACHINE" ] || die "'$name': its move journal and bundle are missing and the record says ${R_MACHINE:-nothing}$kept. Check that machine has the conversation before you remove them"
        # committed: the journal again, from the record and the bundle, then forward
        MVJ_TO=$R_MACHINE; MVJ_DEST=$R_MACHINE; MVJ_UUID=$uuid; MVJ_AWAKE=$awake
        MVJ_CWD=$(mv_py get --bundle "$d/bundle" cwd); MVJ_XFER=$(mv_py get --bundle "$d/bundle" xfer)
        mv_journal_write "$name" committed || die "'$name': its journal could not be written$kept"
        mv_forward "$name"; return
    elif [ "$R_MACHINE" = "$R_HERE" ] && [ -z "$(ledger_row "$name")" ] && [ ! -e "$MV_DONE/$name" ]; then
        die "'$name': the record names this machine, but it is not in the pane map and nothing is staged here. If a move here was cut off, run on the machine it left: salamander move --settle $name"
    fi
    rm -rf "${MV_OUT:?}/${name:?}"; echo "• $name: no unfinished move here"
}

# ── the destination ───────────────────────────────────────────────────────────────────────────────────────────────────
# THE MACHINE THAT SENDS IS NOT TRUSTED: it, and whoever holds its key, chose every word of a bundle and of a call. What may come in is decided from what this
# machine knows itself: the owner record's answer now, its own files (movebundle.py, class Here), and
# THE ARRIVAL RECORD, $MV_COMING/NAME, written here when a bundle is taken: the transfer, the bundle's sha256, its conversation, and the epoch at which the owner
# record had NAME moving on another machine. The commit of that move is the next epoch, this machine's and owned; at any other epoch it can never happen any more.
# So a bundle is taken only for a name that is on its way in, or again, the same bytes, for a transfer recorded here that has changed owner; and only recorded
# bytes of that transfer at that epoch are installed. $MV_DONE/NAME lists the transfers that finished here.
MV_ROWS=""; ! sessions_on || MV_ROWS=$SALA_SESSIONS_FILE   # no registry kept here: none is asked
mv_arrival() {  # <name> → 0 with the A_ variables
    local k v
    A_XFER=""; A_SHA=""; A_EPOCH=""; A_UUID=""
    [ -r "$MV_COMING/$1" ] || return 1
    while IFS='=' read -r k v; do case "$k" in xfer) A_XFER=$v ;; sha) A_SHA=$v ;; epoch) A_EPOCH=$v ;; uuid) A_UUID=$v ;; esac; done < "$MV_COMING/$1"
    [ -n "$A_SHA" ] && mv_uuid_ok "$A_XFER" && mv_uuid_ok "$A_UUID" && [[ $A_EPOCH =~ ^[0-9]+$ ]] || { A_XFER=""; return 1; }
}
mv_keep() {  # <file>, its text on stdin: written and flushed, whole or not at all
    local n="${1%/*}/.${1##*/}.new"
    mv_private "${1%/*}" && cat > "$n" && mv_flush "$n" && mv -f "$n" "$1" && mv_flush "$1"
}
mv_is() { [ "$(cat "$1" 2>/dev/null)" = "$2" ]; }   # <file> <transfer>: `installed` and `configured` name the transfer they are of
mv_finished() { grep -qxF -- "$2" "$MV_DONE/$1" 2>/dev/null; }   # <name> <transfer>
mv_finished_add() { { cat "$MV_DONE/$1" 2>/dev/null; echo "$2"; } | mv_keep "$MV_DONE/$1"; }
mv_drop_in() { rm -rf "${MV_IN:?}/${1:?}" && rm -f "$MV_COMING/$1" && mv_flush "$MV_COMING/$1" "$MV_IN/$1"; }   # <name>: what is staged here, then its record
# mv_committed / mv_on_its_way: what the owner record (mv_record) says of the recorded transfer. Neither: it can never come here any more
mv_committed() { [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = owned ] && [ "$R_EPOCH" = "$((A_EPOCH + 1))" ]; }
mv_on_its_way() { [ -n "$R_MACHINE" ] && [ "$R_MACHINE" != "$R_HERE" ] && [ "$R_STATE" = moving ] && [[ $R_EPOCH =~ ^[0-9]+$ ]]; }
# mv_left_names <name> <uuid> [bundle] → the other names the session had here, comma separated: of a move away that is not settled yet (its journal), or of a
# registry row marked as moved away. Only names the owner record no longer has: a name it has is another session's
mv_left_names() {
    local j n rows out=""
    rows=$(mv_py departed --uuid "$2" --sessions "$MV_ROWS" ${3:+--bundle "$3"}) || return 1
    for j in "$MV_OUT"/*/journal; do [ ! -e "$j" ] || { j=${j%/journal}; rows+=$'\n'${j##*/}; }; done
    while read -r n; do
        [ "$n" != "$1" ] && mv_name_ok "$n" || continue
        mv_record "$n" || { echo "$R_WHY" >&2; return 1; }
        [ -n "$R_MACHINE" ] || out+=",$n"
    done < <(sort -u <<< "$rows")
    echo "${out#,}"
}
# mv_here <name> <uuid> <1 once this transfer has changed owner, else 0> [bundle] → 0 with HERE: the files movebundle.py decides from
mv_here() {
    local left was=0 k
    left=$(mv_left_names "$1" "$2" "${4:-}") || return 1
    for k in "$MV_KEPT/$1."*; do ! mv_uuid_ok "${k#"$MV_KEPT/$1."}" || was=1; done
    MV_LEFT=$left
    HERE=(--name "$1" --sessions "$MV_ROWS" --map "$SALA_SIDECAR" --left "$left" --accepted "$3" --was-here "$was" --keep-free "$MV_KEEP_FREE"
        --projects "$SALA_PROJECTS" --chat "$MV_CHAT" --uploads "$MV_UPLOADS")
}
# mv_taken_why <name> <uuid> [ours] → 0 with the reason when this machine has a session of that name, or the conversation. `ours`: the transfer has changed owner,
# so a pane-map row on its conversation, and a tmux session with no claude in it, are what an earlier try left
mv_taken_why() {
    if ! name_start_ok "$1"; then echo "$NAME_WHY"
    # a name sala never starts here: taken, it would have an owner and no claude, and the move would never settle
    elif [ "$1" = "${SALA_RC_SESSION:-}" ]; then echo "'$1' is its Remote Control server's session there (SALA_RC_SESSION)"
    elif is_shell_session "$1"; then echo "'$1' is its web shell's session there (SALA_SHELL_SESSION)"
    elif [[ " ${SALA_NO_RELAUNCH//[$'\t\n']/ } " == *" $1 "* ]]; then echo "'$1' is managed outside sala there (SALA_NO_RELAUNCH)"
    elif ledger_frozen; then echo "its pane map is frozen"
    elif [ -e "$MV_OUT/$1/journal" ]; then echo "a move of '$1' away from there has not finished (salamander move --settle $1 there)"
    elif [ -n "$(ledger_row "$1")" ] && ! { [ -n "${3:-}" ] && [ "$(sidecar_uuid_for_session "$1")" = "$2" ]; }; then echo "its pane map already has '$1'"
    elif tmux has-session -t "=$1" 2>/dev/null && ! { [ -n "${3:-}" ] && [ -z "$(mv_pane_claudes "$1")" ]; }; then echo "a tmux session '$1' is already there"
    elif [ -n "$(live_pane_for_uuid "$2" || true)" ]; then echo "its conversation already runs there"
    else return 1; fi
}
mv_facts() {  # <bundle> → 0 with the B_ variables
    B_UUID=$(mv_py get --bundle "$1" uuid) && B_CWD=$(mv_py get --bundle "$1" cwd) && B_AWAKE=$(mv_py get --bundle "$1" awake) && B_LANE=$(mv_py get --bundle "$1" lane) &&
        B_MODEL=$(mv_py get --bundle "$1" model) && B_EFFORT=$(mv_py get --bundle "$1" effort)
}
mv_recv_check() {  # <name>, the spec on stdin → `ok <this machine's name on the record>` or `no <why>`
    local name=$1 k v uuid="" cwd="" commit="" sala="" claude="" lane="" kb=0 free why spec
    no() { echo "no $*"; exit 1; }
    # the closing dot keeps trailing newlines in the count, and a NUL, which a variable cannot hold, is counted as `?`
    spec=$(head -c "$((MV_SPEC_MAX + 1))" | tr '\0' '?'; echo .); spec=${spec%.}
    [ "$(LC_ALL=C; echo "${#spec}")" -le "$MV_SPEC_MAX" ] || no "the check's input is over $MV_SPEC_MAX bytes"
    while IFS='=' read -r k v; do case "$k" in uuid) uuid=$v ;; cwd) cwd=$v ;; commit) commit=$v ;; sala) sala=$v ;; claude) claude=$v ;; lane) lane=$v ;; kb) kb=$v ;; esac; done <<< "$spec"
    mv_uuid_ok "$uuid" || no "'$uuid' is not a conversation id"
    why=$(mv_taken_why "$name" "$uuid") && no "$why"
    tmux_server_up || no "its tmux server is not running"
    [ "$sala" = "$(mv_commit_id "$SALA_ROOT")" ] || no "another salamander version"
    [ "$claude" = "$(claude_ver)" ] || no "claude $(claude_ver) there, $claude here"
    mv_cwd_ok "$cwd" || no "$cwd is not a folder a moved session may run in there"
    [ -d "$cwd" ] || no "no folder $cwd there"
    [ "$commit" = "$(mv_commit_id "$cwd")" ] || no "$cwd is at another commit there: pull it first"
    why=$(lane_check "$lane") || no "$why"
    case "$kb" in ''|*[!0-9]*) kb=0 ;; esac
    free=$(df -Pk "$HOME" | awk 'NR==2 {print $4}')
    [ "${free:-0}" -gt "$((kb * 3 + 102400))" ] || no "not enough free disk"
    mv_record "$name" || no "$R_WHY"
    why=$({ mv_here "$name" "$uuid" 0 && mv_py free --uuid "$uuid" "${HERE[@]}"; } 2>&1) || no "${why##*$'\n'}"
    echo "ok $R_HERE"
}
mv_recv_stage() {  # <name> <xfer>, the bundle on stdin → its sha256, once it is known whole, this session's, and one that can be installed here
    local name=$1 xfer=$2 d="$MV_IN/$1" b room sha epoch why accepted=0
    mv_uuid_ok "$xfer" || die "'$xfer' is not a transfer id"
    mv_record "$name" || die "$R_WHY"
    mv_arrival "$name" || true
    if mv_on_its_way; then
        epoch=$R_EPOCH
        [ "$A_EPOCH" = "$epoch" ] || A_XFER=""   # the record of an earlier move of it, which can never come here any more
    elif [ "$A_XFER" = "$xfer" ] && mv_committed && ! mv_finished "$name" "$xfer"; then epoch=$A_EPOCH; accepted=1   # this machine lost its copy: the bundle sent again
    else die "'$name': the record does not have it on its way here, so no bundle is taken"; fi
    [ -z "$A_XFER" ] || [ "$A_XFER" = "$xfer" ] || die "'$name': this machine has the bundle of another transfer on its way here, so no other is taken"
    mv_private "$MV_IN" "$d" && b=$(mktemp "$d/bundle.new.XXXXXX") || die "cannot make $d"   # this run's own file
    refuse_bundle() { rm -f "${b:?}"; rmdir "$d" 2>/dev/null || true; die "the bundle of '$name' $1"; }
    room=$(mv_room)
    [ "$room" -gt 0 ] || refuse_bundle "finds no free disk here"
    ( umask 077; mv_py take --out "$b" --max-bytes "$((room + 1))" --idle "${SALA_MOVE_IDLE:-120}" ) || refuse_bundle "is not whole"
    [ "$(stat -c %s "$b")" -le "$room" ] || refuse_bundle "is larger than the $room bytes it may take here"
    sha=$(sha256sum < "$b" | cut -d' ' -f1)
    [ -z "$A_XFER" ] || [ "$sha" = "$A_SHA" ] || refuse_bundle "is not the one this machine took for this transfer"
    room=$(mv_room)
    mv_facts "$b" || refuse_bundle "is not whole, or not one this machine can take"
    mv_uuid_ok "$B_UUID" || refuse_bundle "does not name a conversation id"
    [ "$(mv_py get --bundle "$b" xfer)" = "$xfer" ] && mv_here "$name" "$B_UUID" "$accepted" "$b" &&
        mv_py verify --bundle "$b" --copied --max-bytes "$((room > 0 ? room : 1))" "${HERE[@]}" || refuse_bundle "is not whole, or not one this machine can take"
    # what would stop the install is refused now, while the move can still be undone
    mv_cwd_ok "$B_CWD" || refuse_bundle "names a folder a moved session may not run in"
    [ -d "$B_CWD" ] || refuse_bundle "names a folder that is not here: $B_CWD"
    [ -z "$B_LANE" ] || { lane_known "$B_LANE" && lane_check "$B_LANE" >&2; } || refuse_bundle "names a lane that is not ready here"
    [ -z "$B_MODEL" ] || model_valid "$B_MODEL" || refuse_bundle "names a model that is not one"
    case "$B_EFFORT" in ''|-) ;; *) effort_known "$B_EFFORT" || refuse_bundle "names an effort that is not one" ;; esac
    if [ "$accepted" = 0 ]; then why=$(mv_taken_why "$name" "$B_UUID") && refuse_bundle "is not taken: $why"
    elif ! mv_is "$d/configured" "$xfer"; then why=$(mv_taken_why "$name" "$B_UUID" ours) && refuse_bundle "is not taken: $why"; fi
    # the record first: a copy with no record of it here is one that was never answered for
    printf 'xfer=%s\nsha=%s\nepoch=%s\nuuid=%s\n' "$xfer" "$sha" "$epoch" "$B_UUID" | mv_keep "$MV_COMING/$name" &&
        mv_flush "$b" && mv -f "$b" "$d/bundle" && mv_flush "$d/bundle" || die "the bundle of '$name' could not be kept"
    echo "$sha"
}
# mv_runs <name> <uuid> → 0 when the conversation is up here, or a claude (on a newer conversation: /clear, resume) runs in the session's tmux session
mv_runs() { live_pane_for_uuid "$2" >/dev/null || [ -n "$(mv_pane_claudes "$1")" ]; }
# Safe to run again after a stop anywhere in it, and never writes over a session used since: `installed` and `configured` under the staging folder name the
# transfer whose files and rows are already written, and nothing starts the session before `configured` (common.sh, move_in_unready).
mv_recv_finish() {  # <name> <xfer>: install what is staged and resume it
    local name=$1 xfer=$2 d="$MV_IN/$1" b="$MV_IN/$1/bundle" uuid mem why n=0
    mv_arrival "$name" || true
    # this transfer finished here before: whatever became of the session since (retired here, say), the source may drop what it kept
    if mv_finished "$name" "$xfer"; then
        [ "$A_XFER" != "$xfer" ] || mv_drop_in "$name"   # a stop between the two; a later transfer of the name, staged since, is left
        echo "$name: already here"; return 0
    fi
    mv_record "$name" || die "$R_WHY"
    [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = owned ] || die "'$name': the record does not name this machine, so it is not installed"
    [ -n "$A_XFER" ] || die "'$name': nothing is staged here"
    [ "$A_XFER" = "$xfer" ] || die "'$name': what is staged here is another transfer"
    mv_committed || die "'$name': the record has changed since this transfer, so it is not installed"
    [ -r "$b" ] || die "'$name': nothing is staged here"
    # summed and then read from a copy of this run's own, so what is installed is what was summed
    ( umask 077; cp -f "$b" "$d/bundle.summed" ) || { rm -f "${d:?}/bundle.summed"; die "'$name': what is staged here could not be copied to install it"; }
    if [ "$(sha256sum < "$d/bundle.summed" | cut -d' ' -f1)" != "$A_SHA" ]; then rm -f "${b:?}" "${d:?}/bundle.summed"; die "'$name': nothing is staged here"; fi   # gone or damaged: it is sent again
    b="$d/bundle.summed"
    mv_facts "$b" && [ "$B_UUID" = "$A_UUID" ] && mv_cwd_ok "$B_CWD" || die "'$name': what is staged here cannot be installed"
    uuid=$B_UUID
    mv_stop dest-before-install
    if ! mv_is "$d/configured" "$xfer"; then
        why=$(mv_taken_why "$name" "$uuid" ours) && die "'$name': not installed yet: $why"
        mv_here "$name" "$uuid" 1 "$b" || die "'$name': what is staged here cannot be installed yet"
        if ! mv_is "$d/installed" "$xfer"; then
            mv_py install --bundle "$b" "${HERE[@]}" || die "'$name': its files could not be written"
            echo "$xfer" | mv_keep "$d/installed" || die "'$name': its install could not be recorded"
        else mv_py free --uuid "$uuid" "${HERE[@]}" || die "'$name': its rows cannot be written"; fi
        mv_stop dest-mid-install
        [ -n "$(ledger_row "$name")" ] || ledger_write add "$name" "$uuid" "$name" "$B_CWD" || die "'$name': its pane-map row could not be written"
        mv_stop dest-after-row
        if sessions_on && mv_py row --bundle "$b" --out "$d/row.json"; then
            ( flock -w 30 6 || exit 1; sessions_py import "$d/row.json" "$name" "$uuid" "$B_CWD" --left "$MV_LEFT" ) 6>>"$SALA_SIDECAR.lock" || die "'$name': its registry row could not be written"
        fi
        [ -z "$B_LANE" ] || lane_write "$name" "$B_LANE" || die "'$name': its lane could not be written"
        [ -z "$B_MODEL" ] || model_write "$name" "$B_MODEL" "${B_EFFORT:--}" || die "'$name': its model could not be written"
        mem=$(mv_memory_dir "$B_CWD")
        [ ! -e "$mem/.git" ] || git -c core.hooksPath=/dev/null -c core.fsmonitor=false -C "$mem" pull --ff-only -q || echo "⚠ $name: memory was not pulled ($mem)"
        mv_flush_state "$uuid" || die "'$name': its settings could not be flushed to disk"   # before the mark that skips writing them
        echo "$xfer" | mv_keep "$d/configured" || die "'$name': its settings could not be recorded"
    fi
    mv_stop dest-after-install
    if mv_runs "$name" "$uuid"; then :   # started here since: neither resumed again nor marked asleep
    elif [ "$B_AWAKE" = 1 ]; then
        # a mark under another name is left by an unsettled move away from here: the session arrives awake, and it would stop the resume
        mv_marked_other "$uuid" "$name" && sleeping_clear "$uuid"
        if ! tmux has-session -t "=$name" 2>/dev/null; then restore_session "$name" >&2 || true
        else "$SALA_BIN" revive --only "$name" >&2 || true; fi
        while ! mv_runs "$name" "$uuid"; do
            n=$((n + 1)); [ "$n" -le 30 ] || die "'$name': installed, not resumed yet (salamander move --settle $name)"; sleep 1
        done
    else
        tmux has-session -t "=$name" 2>/dev/null || tmux new-session -d -s "$name" -c "$B_CWD" || die "'$name': no tmux session could be made"
        sleeping_mark "$uuid" "$name" || die "'$name': its sleeping marker could not be written"
    fi
    "$SALA_BIN" snapshot --now >/dev/null 2>&1 || true   # as spawn does: from the mark below on, only the next boot's restore brings it back
    mv_flush_state "$uuid" || die "'$name': its rows could not be flushed to disk"
    mv_stop dest-after-resume
    mv_finished_add "$name" "$xfer" || die "'$name': that it is finished could not be recorded"
    mv_stop dest-after-done
    mv_drop_in "$name"
    echo "$name: here now$([ "$B_AWAKE" = 1 ] || echo ", asleep as it was")"
}
mv_recv_discard() {  # <name> <xfer>: drop what was taken for a transfer that can never come here any more, whoever asks
    local name=$1
    if mv_arrival "$name" && ! mv_finished "$name" "$A_XFER"; then
        [ "$A_XFER" = "$2" ] || die "'$name': what is staged here is another transfer"
        mv_record "$name" || die "$R_WHY"
        ! mv_committed && ! { mv_on_its_way && [ "$R_EPOCH" = "$A_EPOCH" ]; } || die "'$name': the record still has this transfer on its way here, so its copy stays"
    fi   # with no record of it here a copy was never answered for, so the machine it left still has its own
    mv_drop_in "$name"
}
mv_settle_in() {  # <name>: by the record, finish what was taken here or drop it
    local name=$1
    if ! mv_arrival "$name" || mv_finished "$name" "$A_XFER"; then
        SALA_MOVE_SETTLING=1 "$SALA_BIN" move-recv discard "$name" none && echo "• $name: no unfinished move here"; return
    fi
    mv_record "$name" || die "'$name': $R_WHY — what is staged here stays as it is: salamander move --settle $name"
    if mv_committed; then
        SALA_MOVE_SETTLING=1 "$SALA_BIN" move-recv finish "$name" "$A_XFER" ||
            die "'$name': it is this machine's, and its move here is not finished. If nothing is staged here, run on the machine it left: salamander move --settle $name"
    elif mv_on_its_way && [ "$R_EPOCH" = "$A_EPOCH" ]; then echo "• $name: a copy is staged here and this machine does not own it — left as it is"
    else SALA_MOVE_SETTLING=1 "$SALA_BIN" move-recv discard "$name" "$A_XFER" && echo "• $name: it was not moved here — the staged copy is dropped"; fi
}

# ── the sending side of a driven move ──────────────────────────────────────────────────────────────────────────────────
# The driver (lib/move-drive.sh) opens both connections. This side never calls a transport; the journal and the owner record stay here, as in a move run here.
mv_send_status() {  # <name> → none | gone MACHINE | moving TRANSFER DEST | committed TRANSFER DEST
    if ! mv_journal_read "$1"; then   # nothing unfinished. `gone`: not here any more and another machine's, so an answer lost after `close` is not a refusal
        if [ -z "$(ledger_row "$1")" ] && mv_record "$1" && [ -n "$R_MACHINE" ] && [ "$R_MACHINE" != "$R_HERE" ] && [ "$R_STATE" = owned ]; then echo "gone $R_MACHINE"; else echo none; fi
        return 0
    fi
    mv_record "$1" || die "$R_WHY"
    echo "$([ "$R_MACHINE" = "$R_HERE" ] && echo moving || echo committed) $MVJ_XFER $MVJ_DEST"
}
# mv_dest_known <name> <machine>: the server's list of machines is the only one there is. A `set` at epoch 0 writes nothing, as no record is at it, and the server
# refuses a machine it does not list (400) before it looks at the epoch. Without this a wrong name stops the session, and the commit then fails
mv_dest_known() {
    local out
    out=$(owner_py set "$1" 0 "$2" owned 2>&1) || true
    [[ $out != *"[400]"* ]] || die "'$1': not moved — the owner record knows no machine '$2'"
}
mv_send_offer() {  # <name> <dest> → what `move-recv check` reads
    mv_checks "$1" "$2" 0 >&2
    mv_dest_known "$1" "$2" >&2
    printf '%s\n' "$C_SPEC"
}
mv_send_pack() {  # <name> <dest> <xfer> → the bundle. A transfer already packed here is sent again as it is
    local name=$1 dest=$2 xfer=$3
    {
        if mv_journal_read "$name"; then
            [ "$MVJ_DRIVEN" = 1 ] && [ "$MVJ_DEST" = "$dest" ] && [ "$MVJ_XFER" = "$xfer" ] || die "'$name': another move of it is unfinished here"
            case "$MVJ_STEP" in packed|staged|aside|committed) ;; *) die "'$name': its pack was cut off: abort it first" ;; esac
            mv_journal_write "$name" "$MVJ_STEP" || die "'$name': its journal could not be written"
        else
            mv_checks "$name" "$dest" 0
            mv_dest_known "$name" "$dest"
            MVJ_TO=$dest; MVJ_DEST=$dest; MVJ_UUID=$C_UUID; MVJ_CWD=$C_CWD; MVJ_AWAKE=$C_AWAKE; MVJ_XFER=$xfer; MVJ_DRIVEN=1
            mv_take_off "$name"
        fi
    } >&2
    # as it is read, so the lease lives while bytes move; a reader that stops reading does not keep the session's lock
    mv_py send --bundle "$MV_OUT/$name/bundle" --lease "$MV_OUT/$name/lease" --idle "${SALA_MOVE_IDLE:-120}" || die "'$name': the bundle was not all read"
}
mv_send_renew() {  # <name> <xfer>: the driver is at work on this transfer (the destination is taking the bundle)
    mv_journal_read "$1" && [ "$MVJ_DRIVEN" = 1 ] && [ "$MVJ_XFER" = "$2" ] || die "'$1': no such transfer is unfinished here"
    : > "$MV_OUT/$1/lease"
}
mv_send_commit() {  # <name> <xfer> <sha256 the destination answered>
    local name=$1
    mv_journal_read "$name" && [ "$MVJ_DRIVEN" = 1 ] && [ "$MVJ_XFER" = "$2" ] || die "'$name': no such transfer is unfinished here"
    mv_record "$name" || die "$R_WHY"
    [ "$R_MACHINE" != "$MVJ_DEST" ] || { echo committed; return 0; }
    [ "$R_MACHINE" = "$R_HERE" ] && [ "$R_STATE" = moving ] || die "'$name': the record no longer has it moving here"
    case "$MVJ_STEP" in packed|staged|aside) ;; *) die "'$name': it is not packed" ;; esac
    [ "$3" = "$(mv_sum "$MV_OUT/$name/bundle")" ] || die "'$name': the destination's bundle is not the one packed here"
    mv_journal_write "$name" staged; mv_stop after-stage
    mv_commit "$name" >&2
    echo committed
}
mv_send_abort() {  # <name> <xfer>: undone when this machine still owns it; exit 3 when the record has already gone over, 4 when the move here is another transfer
    local name=$1
    mv_journal_read "$name" || { echo "no unfinished move here"; return 0; }
    [ "$MVJ_DRIVEN" = 1 ] || die "'$name': the move of it was started here: salamander move --settle $name"
    [ "$MVJ_XFER" = "$2" ] || { echo "'$name': the unfinished move of it here is another transfer"; exit 4; }
    mv_record "$name" || die "$R_WHY"
    [ "$R_MACHINE" = "$R_HERE" ] || { echo "committed: the record names ${R_MACHINE:-nothing}"; exit 3; }
    MV_FORCE=1 mv_settle_out "$name"
}
mv_send_close() {  # <name> <xfer>: the driver has seen the destination finish
    local name=$1
    if ! mv_journal_read "$name"; then
        [ -e "$MV_KEPT/$name.$2" ] || die "'$name': no such transfer is unfinished here"
        echo "$name: closed already"; return 0
    fi
    [ "$MVJ_DRIVEN" = 1 ] && [ "$MVJ_XFER" = "$2" ] || die "'$name': no such transfer is unfinished here"
    mv_record "$name" || die "$R_WHY"
    [ "$R_MACHINE" != "$R_HERE" ] || die "'$name': this machine still owns it, so nothing is dropped"
    mv_journal_write "$name" committed || die "'$name': its journal could not be written"
    mv_stop after-finish
    mv_close "$name"
}

# ── the verbs ─────────────────────────────────────────────────────────────────────────────────────────────────────────
if [ "${sub:-}" = move-recv ]; then
    rv=${1:-}; rn=${2:-}; rx=${3:-}
    case "$rv" in check|stage|finish|discard) ;; *) die "usage: salamander move-recv check|stage|finish|discard NAME [TRANSFER]" ;; esac
    mv_name_ok "$rn" || die "'$rn' is not a session name"
    # one answer for the four: off unless this machine's config names a transport and has the owner record on. `--settle` here finishes, or drops, what was taken while a transport was set
    case "$rv" in finish|discard) ;; *) SALA_MOVE_SETTLING="" ;; esac
    [ -n "${SALA_MOVE_TRANSPORT:-}${SALA_MOVE_SETTLING:-}" ] || { echo "no SALA_MOVE_TRANSPORT is not set there"; exit 1; }
    owner_gate_on || { echo "no the owner record is off there (SALA_OWNER_GATE)"; exit 1; }
    ops_guard move "$rn"
    mv_locked "$MV_IN/.$rn.lock" move-recv "$@"
    case "$rv" in
        check) mv_recv_check "$rn" ;;
        stage) mv_recv_stage "$rn" "$rx" ;;
        finish) mv_recv_finish "$rn" "$rx" ;;
        discard) mv_recv_discard "$rn" "$rx" ;;
    esac
    exit
fi

if [ "${sub:-}" = move-send ]; then
    . "$SALA_ROOT/lib/move-args.sh"
    ( LC_ALL=C; move_send_args_ok "$@" ) || die "usage: salamander move-send status|offer|pack|renew|commit|abort|close NAME …"
    sv=$1; sn=$2
    mv_name_ok "$sn" || die "'$sn' is not a session name"
    [ -n "${SALA_MOVE_TRANSPORT:-}" ] || { echo "no SALA_MOVE_TRANSPORT is not set there" >&2; exit 1; }
    owner_gate_on || { echo "no the owner record is off there (SALA_OWNER_GATE)" >&2; exit 1; }
    ops_guard move "$sn" >&2
    mv_locked "$MV_OUT/.$sn.lock" move-send "$@"
    shift
    "mv_send_$sv" "$@"
    exit
fi

name=""; from=""; to=""; dry=0; settle=0; args=("$@")
while [ $# -gt 0 ]; do case "$1" in
    --to) [ $# -gt 1 ] || die "$usage"; to=$2; shift ;;
    --source) [ $# -gt 1 ] || die "$usage"; from=$2; shift ;;
    --source=*) from=${1#--source=} ;;
    --to=*) to=${1#--to=} ;;
    --dry-run) dry=1 ;;
    --settle) settle=1 ;;
    -h|--help) echo "$usage"; exit 0 ;;
    -*) die "unknown option: $1
$usage" ;;
    *) [ -z "$name" ] || die "move takes one name
$usage"; name=$1 ;;
esac; shift; done
[ -z "$name" ] || mv_name_ok "$name" || die "'$name' is not a session name"
if [ "$settle" = 1 ]; then
    [ -z "$from$to" ] && [ "$dry" = 0 ] || die "$usage"
    ops_guard move "${name:---settle}"
    if [ -z "$name" ]; then   # every move that is unfinished here, but one a run is at work on
        bad=0; names=""
        for d in "$MV_OUT"/*/ "$MV_IN"/*/ "$MV_COMING"/*; do [ ! -e "$d" ] || { d=${d%/}; names+="${d##*/}"$'\n'; }; done
        while read -r name; do
            mv_name_ok "$name" || continue
            for d in "$MV_OUT" "$MV_IN"; do [ ! -e "$d/.$name.lock" ] || flock -n "$d/.$name.lock" true || continue 2; done
            "$SALA_BIN" move --settle "$name" </dev/null || bad=1
        done < <(sort -u <<< "$names")
        exit "$bad"
    fi
    mv_locked "$MV_OUT/.$name.lock" move "${args[@]}"
    # leaving first: a move away from here that is not settled holds the name, and no other is taken until it is
    if mv_journal_read "$name" && [ -n "$MVJ_DEST" ]; then mv_settle_out "$name" || exit
    elif [ -e "$MV_OUT/$name" ] || ! { [ -e "$MV_COMING/$name" ] || [ -e "$MV_IN/$name" ]; }; then mv_settle_lost "$name"; fi
    if [ -e "$MV_COMING/$name" ] || [ -e "$MV_IN/$name" ]; then mv_settle_in "$name"; fi
    exit
fi
[ -n "$name" ] && [ -n "$to" ] || die "$usage"
case "$to" in -*|*[[:space:]]*) die "'$to' is not a machine" ;; esac
if [ -n "$from" ]; then
    mv_name_ok "$from" && mv_name_ok "$to" && [ "$from" != "$to" ] || die "--source and --to name two machines"
    if [ "$dry" = 0 ]; then ops_guard move "$name"; mv_locked "$MV_RELAY/.$name.lock" move "${args[@]}"; fi
    . "$SALA_ROOT/lib/move-drive.sh"
    md_run "$name" "$from" "$to" "$dry"
    exit
fi
if [ "$dry" = 0 ]; then ops_guard move "$name"; mv_locked "$MV_OUT/.$name.lock" move "${args[@]}"; fi
mv_run "$name" "$to" "$dry"
