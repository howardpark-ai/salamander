# lib/rename.sh — rename a live pane end to end, so every record that knows it by name follows.
#
#   salamander rename OLD NEW [--dry-run]
#   (a pane already /renamed to NEW by hand: nothing is typed, sala's records are brought in line)
#
# A bare /rename changes only the Claude session's own name: the tmux session (which sala finds the pane by) and the
# pane→conversation map revive resumes from keep the old one, so the next revive brings the pane back
# under it. sala owns the whole rename (names inside gbrain and the board are stackshot's). In order:
#   0. OLD on a project's agents map and NEW on none, as stackshot's project record says (the record alone decides, no pages.py; common.sh rename_record_plan): sala has stackshot rename OLD's entry there in place (`post project-agent-rename`, label sala-rename), after the refusals of step 1
#      have passed. The entry keeps its line, place and side; the server decides. A refusal (NEW
#      already listed, OLD not listed, not the form, a bad prefix) stops the rename with stackshot's reason and nothing renamed. NEW already listed, or OLD on no
#      map (a scratch pane), is no call; a record that cannot answer (stale, missing, unreadable or unreachable, not copyable for the one snapshot), or an OLD on the agents maps of two or more projects, refuses the rename with its reason, nothing renamed, but --sync goes on and says it on stderr. A pane
#      whose status cannot be read is unknown, not busy: it goes ahead.
#   0b. OLD a SIDE SESSION (a record in $SALA_STATE_DIR/side/; common.sh, THE SIDE SESSIONS) renamed to an agent name: it is on no page's agents
#      map, so there is no entry to rename. A NEW its project does not list is listed as a new front agent through `post project-agent` (label
#      sala-web, listed in stackshot's project record, read back), the project being the record's, else its origin agent's; no
#      project = refused, in the plan (--dry-run) too. Called after the busy-pane wait of step 1, before /rename is typed; a refusal renames
#      nothing and keeps the record. After step 3 the side record ends (moved to side/retired/, the registry row's side fields cleared, the row
#      tagged project / front): no write-up (`side done`, the summary) is owed any more. --sync never does this.
#      WITH SALA_CHAT_SESSION SET (that session is the one front agent) no agent is listed: no stackshot read or post, the project is the record's
#      (else its origin's; none = the same refusal), the side record ends the same way and the row is tagged project / no_role=1 (a session
#      with no agent role), as a hand-made session is: it is listed under its project, with its unread count.
#   1. refuse: NEW already live (a tmux session, or a running claude's name on another conversation), OLD not a live
#      Claude pane, OLD not in the pane map (adopt first; a spawn still landing its row is waited for, up to 60 s, and a side spawn its side record before step 0 / 0b decide which path), OLD the Remote Control server; a busy pane, a terminal-only
#      prompt or unsent text is waited out (60 s here, then a detached retry every 60 s for 2 h, which posts its outcome)
#   2. /rename NEW typed into the pane, verified against the registry (same conversation, same claude.ai link);
#      run directly inside OLD's own pane (TMUX_PANE names it) nothing is typed: a pane cannot type into itself, so only a hand `/rename NEW` there
#      sets the name. A queued `sala op rename OLD NEW` has no pane (the runner is a unit): it types /rename itself from outside, once the pane is idle,
#      trying again every minute for 2 h, also when OLD is the pane that asked; op's plan runs this dry run without TMUX_PANE for that reason
#   3. the tmux session renamed, the map row rewritten, open notes relabelled, and every other table keyed by the name moved: the lane, model, compact
#      and lane-home/pin rows, the watch and stuck state, the side record, the deferred list, the inbox-hold ledger and the out=/later=/back= lines of the recycle
#      sets (tests/rename.sh scans a whole HOME for the old name afterward)
#      (notes and the board follow the conversation id already; cues are delivered, never stored by name)
#   4. a record in salamander-renames.jsonl and an immediate heartbeat: the fleet state's row for this conversation
#      carries previous_name + renamed_at, which is how stackshot learns "uuid X was OLD, is now NEW"
# The registry's own "tmux" field keeps the old session name until that claude restarts (the CLI writes it at start);
# lookups that matter resolve through the pane id or the process tree, not that name.
# A SLEEPING session (common.sh, THE SLEEPING SESSIONS) is renamed without waking it: no claude is asked or typed into, and the records that carry its name follow (the
# pane-map row, the sleeping marker's name text, the lane and model rows, open notes). When its tmux session is gone too (a move to another host, a reboot that did not
# bring it back) the rename is those records alone: no tmux session is made (a wake makes one) and the rename's own plan and verify never ask tmux about it. Any session
# that is not sleeping and has no tmux session is refused as before.

usage="usage: salamander rename OLD NEW [--dry-run]   ·   salamander rename --sync"

# ── --sync: follow hand renames (closes a gap, and prevents it from
# reopening). A /rename typed in a pane or a rename on claude.ai reaches Claude Code only — sala cannot stop
# or intercept it — so sala follows it within seconds instead: `salamander follow` (lib/follow.py, sala-follow.service) runs this
# when a session's name actually changes; `salamander watch` runs it too, as the backstop. A pane whose user-set name
# differs from its tmux session gets the same alignment as `rename OLD NEW` (nothing typed: the name is already set),
# and the rename log gets one line. Left alone: a claude started under a minute ago (a `spawn --fork` carries the old
# name until spawn's own /rename), a pane a `rename` is already working on, and a name sala can't take (another live
# session has it, or characters tmux refuses) — that one is reported once per name. A name changed and changed back
# before this runs leaves nothing to do.
# A CLI BRANCH TITLE IS NOT A RENAME: a claude running a copied conversation is named "Branched session (Branch N)". A relaunch takes the session's name back
# once, right after the resume (pane_name_restore); a title that lands later, or a mod that did not take it then, is retried here: for a session with a pane-map
# row, when the claude the scan found under that title is the pane's own, through the mod only (nothing typed), and only while no other live claude carries the
# session's name. One request per run. A failed one is remembered per conversation and title and tried again after 10 minutes, doubling to 6 hours; a mod that
# took the line and did not answer waits the 6 hours at once.
if [ "${1:-}" = --sync ]; then
    exec 8>"$SALA_LOG_DIR/salamander-rename-sync.lock"; flock -n 8 || exit 0
    recycle_locked && exit 0   # a recycle holds the panes right now (common.sh): names are in flux, follow them next time
    ledger_frozen && exit 0    # the pane map takes no rename while a recycle or reboot holds it: next pass
    AST="$SALA_LOG_DIR/salamander-rename-sync.state"; [ -e "$AST" ] || >> "$AST"
    # a hand rename is a registry row whose name the user set (nameSource "user"): with no such row there is nothing to follow, and the
    # tmux call and the python scan below are skipped (they were four processes on every watch run)
    cand=0; for f_ in "$SALA_REG_DIR"/*.json; do [ -e "$f_" ] || continue; c_=""; { IFS= read -r -d '' c_ < "$f_"; } 2>/dev/null || :; [[ $c_ =~ \"nameSource\"[[:space:]]*:[[:space:]]*\"user\" || $c_ =~ \"name\"[[:space:]]*:[[:space:]]*\"Branched\ session ]] && { cand=1; break; }; done
    tell() {  # <line> <session> → the rename log
        case "$2" in sala-test-*) echo "[$(date -Is)] (test pane, not reported) $1" >> "$SALA_LOG_DIR/salamander-rename.log"; return ;; esac
        echo "[$(date -Is)] $1" >> "$SALA_LOG_DIR/salamander-rename.log"
    }
    BST="$SALA_LOG_DIR/salamander-branch-restore.state"   # uuid TAB title TAB try-again-after (epoch) TAB the wait that set it
    branch_retry() {  # <session> <title> <uuid> <claude-pid the scan found>
        local pane now after="" wait="" rc=0
        [ -n "$(ledger_row "$1")" ] || return 0
        pane=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_id}' 2>/dev/null | head -1)
        [ -n "$pane" ] || return 0   # an empty target would be the caller's own pane
        [ "$(claude_pid_registered "$(tmux display -p -t "$pane" '#{pane_pid}')")" = "$4" ] || return 0   # another claude than the pane's: left alone
        printf -v now '%(%s)T' -1
        [ ! -r "$BST" ] || IFS=$'\t' read -r after wait < <(awk -F'\t' -v u="$3" -v n="$2" '$1==u && $2==n {print $3 "\t" $4; exit}' "$BST") || :
        [ "$now" -ge "${after:-0}" ] || return 0
        mod_request "$4" rename "$1" </dev/null || rc=$?
        if [ "$rc" = 0 ]; then
            mod_log "rename $1 via mod (ok)"
            echo "[$(date -Is)] sync: '$1' ran as '$2' · name restored" >> "$SALA_LOG_DIR/salamander-rename.log"
        else
            wait=$(( ${wait:-0} > 0 ? wait * 2 : 600 ))
            { [ "$rc" = 4 ] || [ "$wait" -gt 21600 ]; } && wait=21600
            mod_log "rename $1 not done ($MOD_WHY; never typed)"
            echo "[$(date -Is)] sync: '$1' ran as '$2' · ⚠ not restored ($MOD_WHY), next try in $((wait / 60)) min at the earliest: sala op rename $1 $1" >> "$SALA_LOG_DIR/salamander-rename.log"
        fi
        { [ ! -r "$BST" ] || awk -F'\t' -v u="$3" '$1!=u' "$BST"; [ "$rc" = 0 ] || printf '%s\t%s\t%s\t%s\n' "$3" "$2" "$((now + wait))" "$wait"; } > "$BST.tmp.$$" && mv -f "$BST.tmp.$$" "$BST"
    }
    while IFS='|' read -r sess name uuid age cpid; do
        [ "$age" -ge 60 ] || continue
        re_escape_r sess_re "$sess"; pgrep_mine "bin/(sala|salamander) rename $sess_re " >/dev/null && continue   # this instance's renames only (common.sh)
        if branch_title "$name"; then branch_retry "$sess" "$name" "$uuid" "$cpid"; continue; fi   # not a hand rename (above): the session takes its own name again
        [ "$(awk -F= -v k="$uuid" '$1==k {print substr($0, length(k)+2); exit}' "$AST")" = "$name" ] && continue
        unl=""; rename_record_plan "$sess" "$name" && unl="'$name' is on no project's agents map, and '$sess' is on $RL_HUB's: that entry keeps the old name until it is renamed there (stackshot: project-agent-rename)."
        out=$(SALA_RENAME_SYNC=1 "$SALA_BIN" rename "$sess" "$name" 2>&1); rc=$?
        if [ "$rc" = 4 ]; then   # not in the pane map (below): a throwaway session renamed in its own pane is its own business
            { grep -v "^$uuid=" "$AST"; echo "$uuid=$name"; } > "$AST.tmp.$$" && mv -f "$AST.tmp.$$" "$AST"
            echo "[$(date -Is)] sync: '$sess' → '$name' (hand rename) left alone: not in the pane map" >> "$SALA_LOG_DIR/salamander-rename.log"
        elif [ "$rc" = 0 ]; then
            echo "[$(date -Is)] sync: '$sess' → '$name' (hand rename): $(echo "$out" | tail -1)" >> "$SALA_LOG_DIR/salamander-rename.log"
            tell "'$sess' was renamed to '$name' by hand; sala lined up its tmux session, revive map and notes.${unl:+ Note: $unl}" "$sess"
        else
            { grep -v "^$uuid=" "$AST"; echo "$uuid=$name"; } > "$AST.tmp.$$" && mv -f "$AST.tmp.$$" "$AST"
            echo "[$(date -Is)] sync refused: '$sess' → '$name': $out" >> "$SALA_LOG_DIR/salamander-rename.log"
            tell "'$sess' was renamed to '$name' by hand, but sala can't follow: $(echo "$out" | tail -1 | sed 's/^✗ //'). Its tmux session stays '$sess'; a rename to a free name (sala rename) fixes it." "$sess"
        fi
    done < <([ "$cand" = 1 ] && tmux list-panes -a -F '#{pane_id}|#{session_name}|#{pane_pid}' 2>/dev/null | REG="$SALA_REG_DIR" RC="$SALA_RC_SESSION" python3 -c '
import json, glob, os, re, sys, time
panes, shells = {}, {}
for l in sys.stdin:
    p = l.rstrip("\n").split("|")
    if len(p) == 3: panes[p[0]], shells[p[0]] = p[1], p[2]
def under(pid, top):   # pid descends from top (the pane shell); /proc/<pid>/stat is readable for any process
    while pid not in ("", "0", "1"):
        if pid == top: return True
        try: st = open("/proc/%s/stat" % pid).read(); pid = st[st.rindex(")") + 2:].split()[1]
        except Exception: return False
    return False
live = []
for f in glob.glob(os.path.join(os.environ["REG"], "*.json")):
    try: d = json.load(open(f)); os.kill(int(os.path.basename(f)[:-5]), 0)
    except PermissionError: pass
    except Exception: continue
    live.append((f, d))
names = {d.get("name") for _, d in live}
for f, d in live:
    t = d.get("tmux") or ""
    if "%" not in t: continue
    pid = "%" + t.rsplit("%", 1)[1]
    sess = panes.get(pid)   # the pane id is stable; the session name in "tmux" is the one at start
    # a pane id is per server (a probe on a private tmux socket, pane %1, was once taken for the fleet
    # %1, and a rename that never happened was reported): the claude must run in that fleet pane
    if sess and not under(os.path.basename(f)[:-5], shells.get(pid, "")): continue
    name, uuid = d.get("name") or "", d.get("sessionId") or ""
    branch = re.fullmatch(r"Branched session( \(Branch( [0-9]+)?\))?", name) is not None
    if not sess or not name or not uuid or name == sess or sess == os.environ["RC"] or not (branch or d.get("nameSource") == "user"): continue
    if branch and sess in names: continue   # another live claude carries the session name: never two under one
    age = int(time.time() - (d.get("startedAt") or 0) / 1000)
    print("%s|%s|%s|%d|%s" % (sess, name, uuid, age, os.path.basename(f)[:-5]))')
    exit 0
fi
OLD="${1:-}"; NEW="${2:-}"
case "$OLD$NEW" in '') die "$usage";; esac
case "$OLD" in -*|'') die "$usage";; esac
case "$NEW" in -*|'') die "$usage";; esac
shift 2; DRY=0; WORKER=0; DRYF=""
while [ $# -gt 0 ]; do case "$1" in --dry-run) DRY=1; DRYF=--dry-run ;; --retry-worker) WORKER=1 ;; *) die "unknown option: $1" ;; esac; shift; done
# THE WORKER'S PACE (a pane that is busy, a read-back that lags, a page busy with another rename): one try a minute, 120 tries (2 h); the suites shorten both
RN_EVERY=${SALA_RENAME_RETRY_EVERY:-60}; RN_TRIES=${SALA_RENAME_RETRY_TRIES:-120}
case "$RN_EVERY" in ''|*[!0-9]*) RN_EVERY=60;; esac; case "$RN_TRIES" in ''|*[!0-9]*|0) RN_TRIES=120;; esac
ops_guard rename "$OLD" $DRYF
why=$(move_pending_why "$OLD") && die "'$OLD': not renamed — $why"
why=$(move_in_unready "$NEW") && die "'$OLD': not renamed to '$NEW' — $why"
[ "$DRY" = 1 ] || ledger_frozen_die rename   # a recycle or reboot holds the pane map: nothing typed, nothing renamed
case "$NEW" in *[!A-Za-z0-9_-]*) die "invalid name '$NEW' (letters, digits, '-' and '_' only)";; esac
# THE SAME NAME: nothing to rename in sala's records; the running claude is told its name again, for one whose record was put right
# from outside while the process still announces the old one. Through the mod only: nothing is typed.
if [ "$OLD" = "$NEW" ]; then
    pane=$(tmux list-panes -t "$(tmux_win_t "$OLD")" -F '#{pane_id}' 2>/dev/null | head -1)
    [ -n "$pane" ] && cpid=$(claude_pid_registered "$(tmux display -p -t "$pane" '#{pane_pid}')") || die "'$OLD' has no running claude: there is no process to tell its name"
    if [ "$DRY" = 1 ]; then echo "[dry-run] '$OLD' keeps its name: /rename $OLD would be run by the in-session mod, so the running claude announces it (nothing typed)"; exit 0; fi
    pane_name_reassert "$pane" "$cpid" "$OLD" || die "'$OLD': the name was not re-asserted ($MOD_WHY); nothing typed"
    echo "✅ '$OLD' told its running claude the name again (through the in-session mod, nothing typed)"; exit 0
fi
[ "$NEW" = "$SALA_RC_SESSION" ] && die "'$NEW' is the Remote Control server's name"
is_shell_session "$NEW" && die "'$NEW' is the web UI's shell session (SALA_SHELL_SESSION) — a Claude session cannot take its name; pick another name"
[ "$OLD" = "$SALA_RC_SESSION" ] && die "'$OLD' is the Remote Control server — its name is SALA_RC_SESSION in the config"
name_start_ok "$NEW" || die "'$OLD' keeps its name — $NAME_WHY"   # --sync too: it would take the name
. "$SALA_ROOT/lib/machines.sh"; [ "${SALA_RENAME_SYNC:-}" = 1 ] || shared_name_refuse "$NEW"   # --sync follows a rename already made: nothing to refuse
# A SLEEPING session (common.sh, THE SLEEPING SESSIONS) may have lost its tmux session (a move to another host, a reboot that did not bring it back): its pane-map
# row and its marker are all there is of it, and the rename is those records alone. NOTMUX=1: no tmux session is made (a wake recreates one, a rename does not
# wake) and nothing below asks tmux about OLD. Only a sleeper whose pane-map row is under OLD itself takes this path; any other session with no tmux session is refused as before.
SLEEPR=0; is_sleeping "$OLD" && SLEEPR=1
NOTMUX=0
if ! tmux has-session -t "=$OLD" 2>/dev/null; then
    if [ "$SLEEPR" = 1 ] && [ -n "$(ledger_row "$OLD")" ]; then NOTMUX=1; else die "no tmux session '$OLD'"; fi
fi
tmux has-session -t "=$NEW" 2>/dev/null && die "a tmux session '$NEW' already exists"
[ "$NOTMUX" = 0 ] || [ -z "$(ledger_row "$NEW")" ] || die "'$NEW' is already in the pane map, so '$OLD' cannot take its name"
pane=""; [ "$NOTMUX" = 1 ] || pane=$(tmux list-panes -t "$(tmux_win_t "$OLD")" -F '#{pane_id}' | head -1)
# THE SPAWN WINDOW (Tue Oct 27th 2026): a spawn writes the row on its way out, after the pane is up with a running
# claude, so a fresh session renaming itself at once found no row and was refused for good. A session that is a spawn in flight is
# waited for (SALA_RENAME_MAP_WAIT seconds, default 60, 0 = no wait; polled every 2 s): its row lands, or the same refusal follows. The
# window opens earlier too: the claude may not be running yet, and its registry entry (the sessionId) lands a moment after it starts
# (`sala op --plan rename X Y` right after a spawn once died on "no registry entry"), and a side spawn writes its side record
# (the .side file) later still, which the side-or-in-place decision below needs (the last wait, ahead of that decision). Those lookups and
# the row wait share one budget (spawn_wait), the waiting line naming what it waits for. In
# flight = a spawn operation for OLD that is queued, running or waiting (the marker under $SALA_STATE_DIR/ops, exact), or a tmux session
# created under SALA_RENAME_YOUNG seconds ago (default 120; a spawn run by hand has no marker): spawn_in_flight, in common.sh, which
# the watch's unmapped report shares (its own window, SALA_UNMAPPED_YOUNG). An older session, a hand-made throwaway
# included, is refused at once, as is --sync (SALA_RENAME_SYNC=1: it relies on the exit 4 being fast).
spawn_is_side() {  # <session> → 0 when the spawn is a side one: the in-flight spawn operation's own arguments when it has one (exact), else the name
    local f
    for f in "$SALA_STATE_DIR"/ops/*.op; do
        [ -e "$f" ] || continue
        [ "$(_kv_first "$f" verb)" = spawn ] && [ "$(_kv_first "$f" arg)" = "$1" ] || continue
        case "$(_kv_first "$f" state)" in queued|running|waiting) grep -qxF 'arg=--side' "$f"; return;; esac
    done
    [[ $1 == *-side-?* ]]
}
mapwait=${SALA_RENAME_MAP_WAIT:-60}; [ "${SALA_RENAME_SYNC:-}" != 1 ] || mapwait=0
case "$mapwait" in ''|*[!0-9]*) mapwait=60;; esac
[ "$NOTMUX" = 0 ] || mapwait=0   # a sleeper with no tmux session is no spawn in flight: nothing to wait for
waitleft=$mapwait
spawn_wait() {  # <what it waits for> <ready command…> → 0 once the command holds; waits (shared budget) only while a spawn of OLD is in flight
    local what="$1"; shift
    "$@" && return 0
    [ "$waitleft" -gt 0 ] && spawn_in_flight "$OLD" "$pane" || return 1
    echo "… waiting for the spawn of '$OLD' to land its $what (up to $waitleft s)"
    while [ "$waitleft" -gt 0 ]; do sleep 2; waitleft=$((waitleft - 2)); "$@" && return 0; done
    return 1
}
# THE SIDE RECORD OF A SPAWN IN FLIGHT (last race): spawn --side writes the .side file late in the spawn (side_record), so the
# decision just below (a side session listed on its project, or an entry renamed in place) is not taken before it lands: a side spawn in
# flight is waited for first, on the shared budget (the later waits use what is left). Not landed within it: today's behaviour. --sync: mapwait is 0.
side_is "$OLD" || ! spawn_is_side "$OLD" || spawn_wait "side record" side_is "$OLD" || true
# NEW is not on its project's page (a hand rename, --sync, is followed, not refused): stackshot renames OLD's entry there in place
# (project-agent-rename, common.sh), once the checks below have passed; stackshot's refusal stops the rename, with its reason
RL=0; SD=0; SDL=0; SDK=0; RNC=""
if [ "${SALA_RENAME_SYNC:-}" != 1 ]; then
    if side_is "$OLD" && [[ $NEW != *-side-* ]]; then
        # A SIDE SESSION becoming an agent: it is on no page's agents map, so there is no entry to rename in place. NEW unlisted (the project record says
        # so): sala lists NEW as a new front agent (stackshot's project-agent, listed in its project record) and the side record ends; refused here, in the plan,
        # when the project cannot be named. NEW already listed, or a throwaway's name (the gate's exceptions): no call, the side record ends all the same. A record that
        # cannot answer is no answer: refused, nothing renamed (no page is asked instead).
        SD=1
        if chat_session_set; then
            # WITH SALA_CHAT_SESSION SET (the one front agent): no agent is listed and stackshot is not read; the record ends and the row keeps the project, no role
            rename_side_hub "$OLD" "$NEW" || die "$RL_WHY"
            SDK=1; rrc=1
        else record_name_unlisted "$NEW"; rrc=$?; fi
        case "$rrc" in
            0) rename_side_plan "$OLD" "$NEW" || die "$RL_WHY"
               SDL=1 ;;
            2) die "rename refused, nothing renamed: stackshot's project record cannot say whether '$NEW' is on a project's agents map ($RL_WHY), so sala cannot tell whether the side session needs listing; try again once stackshot has rewritten the record (a few minutes)" ;;
        esac
    else
        # THE PROJECT RECORD DECIDES (common.sh rename_record_plan; no pages.py): OLD on a project's agents map and NEW on none → stackshot renames the
        # entry; NEW listed, or OLD on no map (a scratch pane) → nothing to rename; a record that cannot answer → refused, nothing renamed
        rename_record_plan "$OLD" "$NEW"; rrc=$?
        case "$rrc" in
            0) RL=1
               # THE QUEUE-TIME NAME CHECK (common.sh rename_name_check): stackshot's pure name check, so a NEW its project would refuse is refused here, in the plan, with its reason
               rename_name_check "$RL_HUB" "$NEW"; nrc=$?
               case "$nrc" in
                   1) die "rename refused, nothing renamed: stackshot's name check does not take '$NEW' on $RL_HUB: $RL_WHY" ;;
                   2) RNC="not checked: $RN_NOTE"; echo "ℹ '$NEW' was not checked against $RL_HUB's naming rules ($RN_NOTE); stackshot checks it when the rename runs" ;;
                   *) RNC="checked" ;;
               esac ;;
            2) # OLD is on no agents map of THIS record, yet its registry row names a project: the entry may sit in another board's record, which sala neither reads nor
               # writes, and it would keep the old name. Say so with the exact command, never silently (the pane still renames).
               case "$RL_WHY" in *"on no project's agents map"*)
                   gap_p=$(_row_project "$OLD")
                   if own=$(board_own_side "$OLD"); then echo "ℹ '$OLD' is the board's own $own agent, on no project: stackshot moves the board's $own setting to '$NEW' itself when this machine reports the session under that name (nothing to post from here)"
                   else [ -z "$gap_p" ] || echo "⚠ '$OLD' is on no project's agents map in this board's project record, but its registry row says project $gap_p: an entry of it on another board's record keeps the old name. Rename it there with: python3 $(stackshot_client || echo client.py) post project-agent-rename $gap_p $OLD $NEW --sender ${SALA_RENAME_SENDER:-sala-rename}"
                   fi ;;
               esac ;;
            1) die "rename refused, nothing renamed: stackshot's project record cannot say whether '$OLD' has an entry on a project's agents map ($RL_WHY), so sala cannot tell whether an entry needs renaming; try again once stackshot has rewritten the record (a few minutes)" ;;
            3) die "rename refused, nothing renamed: $RL_WHY; take the entry off the projects it should not be on (or rename it on its project by hand), then run the rename again" ;;
        esac
    fi
else   # a hand rename (--sync) is followed, never refused: a record that cannot answer is said on stderr and the rename goes on; sync never calls stackshot
    rename_record_plan "$OLD" "$NEW"; rrc=$?
    case "$rrc" in
        1) echo "ℹ stackshot's project record cannot say whether '$OLD' has an entry on a project's agents map ($RL_WHY): the hand rename is followed, its entry (if any) is not renamed" >&2 ;;
        3) echo "ℹ $RL_WHY: the hand rename is followed, its entry is not renamed" >&2 ;;
    esac
fi

have_claude() { cpid=$(claude_pid_registered "$(tmux display -p -t "$pane" '#{pane_pid}')" || true); [ -n "$cpid" ]; }
have_uuid() { have_claude && uuid=$(registry_field "$cpid" sessionId) && [ -n "$uuid" ]; }
have_row() { [ -n "$(ledger_row "$OLD")" ] || [ -n "$(ledger_uuid_rows "$uuid")" ]; }
# A SLEEPING session (common.sh, THE SLEEPING SESSIONS) has no claude to ask and none to type /rename into: its conversation id is the pane map's,
# and the rename is sala's own records alone (the tmux session, the map row, the lane and model rows, the notes, the marker's name). No /exit, no wait.
cpid=""; bridge=""; uuid=""
if [ "$SLEEPR" = 1 ]; then
    uuid=$(sidecar_uuid_for_session "$OLD"); [ -n "$uuid" ] || die "'$OLD' is sleeping, but its pane-map row has no conversation id"
else
    spawn_wait "running claude" have_claude
    [ -n "$cpid" ] || die "'$OLD' has no running claude — revive it first (salamander revive --only $OLD)"
    spawn_wait "registry entry" have_uuid
    bridge=$(registry_field "$cpid" bridgeSessionId); [ "$bridge" = null ] && bridge=""
    [ -n "$uuid" ] || die "no registry entry for '$OLD' (pid $cpid)"
fi
# NOT IN THE PANE MAP (renames of two hand-made throwaway sessions added a map row each,
# and the next recycle brought one back as a fleet session): a session the map has no row for, on a conversation no row
# carries, is not sala's to rename. Checked here, before anything is typed or renamed, like the freeze, so nothing is left
# half done; the ledger refuses it too (common.sh, _ledger_apply). Exit 4, so --sync (above) can tell it from a failure.
spawn_wait "pane-map row" have_row || true
if [ -z "$(ledger_row "$OLD")" ] && [ -z "$(ledger_uuid_rows "$uuid")" ]; then
    echo "✗ '$OLD' is not in the pane map (nor is its conversation ${uuid:0:8}…), so sala does not rename it: sala adopt $OLD first if it should come back after a relaunch, otherwise rename it with /rename in its own pane" >&2
    exit 4
fi
# a name is live when a running claude in another conversation carries it (a fresh spawn of a freed name is fine)
taken=$(REG="$SALA_REG_DIR" python3 - "$NEW" "$uuid" <<'PY'
import json, glob, os, sys
for f in glob.glob(os.path.join(os.environ["REG"], "*.json")):
    try: d = json.load(open(f)); os.kill(int(os.path.basename(f)[:-5]), 0)
    except PermissionError: pass
    except Exception: continue
    if d.get("name") == sys.argv[1] and d.get("sessionId") != sys.argv[2]: print(d.get("tmux", "").split(":")[0] or "?"); break
PY
)
[ -z "$taken" ] || die "'$NEW' is already the name of a live session (tmux '$taken')"
here=$(tmux display -p -t "${TMUX_PANE:-}" '#{session_name}' 2>/dev/null || true)
SELF=0; [ -n "${TMUX_PANE:-}" ] && [ "$here" = "$OLD" ] && [ "$WORKER" = 0 ] && SELF=1
if [ "$SLEEPR" = 1 ]; then cur=$NEW; else cur=$(registry_field "$cpid" name); fi   # sleeping: no claude name to bring in line, so no /rename is owed (step 2)
status_known() { local st; registry_field_r st "$cpid" status; [ -n "$st" ]; }   # 1: the pane's registry row gives no status (below, step 1)

# THE OWNER RECORD (common.sh): the record goes with the name, so it is asked before anything is listed, typed or renamed; a dry run gives the same refusal
if owner_gate_on && ! why=$(owner_py rename-check "$OLD" "$NEW" 2>&1); then
    [ "$WORKER" = 0 ] || [ -n "${SALA_OP_ID:-}" ] || sala_post "⚠️ *Rename of $OLD gave up*" "$why" "it keeps its name; ask again"
    die "rename refused, nothing renamed: $why"
fi

if [ "$DRY" = 1 ]; then
    echo "[dry-run] '$OLD' → '$NEW'  (conversation ${uuid:0:8}…, claude.ai ${bridge:-no bridge})"
    if [ "$NOTMUX" = 1 ]; then echo "  sleeping, and its tmux session is gone: no claude is running, so nothing is typed, no /exit is needed and no tmux session is made (a wake makes one); sala's records follow the new name (the sleeping marker too), and it stays asleep"
    elif [ "$SLEEPR" = 1 ]; then echo "  sleeping: no claude is running, so nothing is typed and no /exit is needed; sala's records follow the new name (the sleeping marker too)"
    elif [ "$SELF" = 1 ]; then echo "  a direct run inside this pane, which cannot type into itself: nothing typed; ${cur:+session name now '$cur'}${cur:+ — }/rename $NEW has to be typed in the pane by hand if it is not '$NEW' yet (a queued \`sala op rename $OLD $NEW\` types it from outside once the pane is idle)"
    else echo "  type /rename $NEW (pane now: ${cur:-unnamed}; $(if status_known; then why=$(is_idle_reason "$cpid"); echo "${why:-idle}"; else echo "status unknown, not busy: it would go ahead as for an idle pane"; fi))"; fi
    if [ "$RL" = 1 ]; then
        echo "  rename '$OLD' to '$NEW' on $RL_HUB's page, in place (stackshot: post project-agent-rename, label $SALA_RENAME_SENDER): the entry keeps its line, place and side; stackshot refuses if '$NEW' is listed or '$OLD' is not"
        [ "$RNC" != checked ] || echo "  stackshot's name check (get agent-name) takes '$NEW' on $RL_HUB: its form, prefix and clashes are fine now"
    fi
    if [ "$SDL" = 1 ]; then
        echo "  rename: lists '$NEW' on $RL_HUB (front, line: $RL_LINE) and ends the side record (stackshot: post project-agent, role $RL_ROLE, label $SALA_RENAME_LIST_SENDER: an agent in its project record, written by stackshot directly; stackshot refuses if the name is taken or does not start with the project's name)"
    fi
    if [ "$SD" = 1 ]; then
        sdtag=""; [ "$SDL" = 1 ] && sdtag=", the row tagged $RL_HUB / front"; [ "$SDK" = 1 ] && sdtag=", the row tagged $RL_HUB, no role (no_role=1): no agent is listed, SALA_CHAT_SESSION is set"
        echo "  the side record of '$OLD' ends (moved to $SALA_SIDE_DIR/retired/, its registry row's side fields cleared$sdtag): '$NEW' is an ordinary session from then on, so the write-up (sala side done, the summary to $(side_val "$OLD" summary_to)) is no longer owed"
    fi
    mvs=$(rename_config_move "$OLD" "$NEW" count 2>/dev/null | tr '\n' ' '); mvh=$(rename_history_move "$OLD" "$NEW" count 2>/dev/null | tr '\n' ' ')
    if [ -n "$mvs$mvh" ]; then echo "  it also moves ${mvs:+the settings ${mvs% }}${mvs:+${mvh:+ and }}${mvh:+the history rows ${mvh% }} (rows and values keyed exactly '$OLD' become '$NEW')"; fi
    if [ "$NOTMUX" = 1 ]; then echo "  pane map, lane and model rows, open notes; then a heartbeat"; else echo "  tmux session, pane map, open notes; then a heartbeat"; fi
    exit 0
fi

# ── 0. NEW on its project's page: registered now that every refusal above has passed; it counts as listed from here on
# Two answers are no refusal, and the worker below takes them on (the page may already be renamed): the record that has not caught up with stackshot's 200 yet
# (it was seen to take 91 to 158 s, longer than the read-back waits), and a 409 "a rename of <page> is in progress" (stackshot serializes renames per page).
# A direct run inside OLD's own pane (SELF) has no worker to hand to and refuses as it always did. rn_used counts the worker's tries, steps 0 and 1 together.
rename_handoff() {  # <why> → a background worker (this verb, --retry-worker) carries on every minute; under the queue (SALA_OP_ID) exit 7 and the worker's pid on a line, so the op waits for it
    local wp
    setsid "$SALA_BIN" rename "$OLD" "$NEW" --retry-worker </dev/null >>"$SALA_LOG_DIR/salamander-rename.log" 2>&1 &
    wp=$!
    echo "⏳ $1; retrying every minute for 2 h in the background — the result is posted"
    if [ -n "${SALA_OP_ID:-}" ]; then echo "RENAME-WORKER $wp"; exit 7; fi
    exit 0
}
rename_gave_up() {  # <what> → the worker's failure post (the queue posts its own when it runs the worker) and the end
    [ -n "${SALA_OP_ID:-}" ] || sala_post "⚠️ *Rename of $OLD gave up*" "$1" "it keeps its name; ask again when it is idle"
    die "$1"
}
rn_used=0
if [ "$RL" = 1 ]; then
    rn_stage=list
    while :; do
        rn_why=""
        if [ "$rn_stage" = list ]; then
            if rename_list_run "$OLD" "$NEW"; then
                if [ "$RL_RESULT" = renamed ]; then echo "ℹ '$OLD' is now '$NEW' on $RL_HUB's page (stackshot, in place): $RL_DETAIL"
                else echo "ℹ '$NEW' was already listed on $RL_HUB's page in place of '$OLD' (stackshot: already renamed): taken as the retry of the rename sala started earlier ($RL_DETAIL)"; fi
                rn_stage=readback
            elif [ "$SELF" = 0 ] && [[ $RL_WHY == *"[409]"*"in progress"* ]]; then rn_why="stackshot is busy with another rename of $RL_HUB ($RL_WHY)"
            else die "rename refused, nothing renamed: $RL_WHY"; fi
        fi
        if [ "$rn_stage" = readback ]; then
            # READ BACK (common.sh agent_record_read_back): the record must show NEW listed and OLD gone before anything is typed or renamed here
            if agent_record_read_back "$RL_HUB" "$NEW" "$OLD"; then
                echo "ℹ read back: the record lists '$NEW' on $RL_HUB and no longer '$OLD'"; break
            fi
            case "$ARB_WHY" in *" as front"|*" as back") rn_stage=side ;; esac   # the other side is no lag: it does not heal by waiting
            if [ "$rn_stage" = side ] || [ "$SELF" = 1 ]; then
                die "stackshot answered the rename of '$OLD' to '$NEW' on $RL_HUB, but the record does not show it ($ARB_WHY): nothing was typed or renamed here; run the rename again (stackshot's answer to a repeat is \"already renamed\"), or check it with: python3 $(stackshot_client) get project $RL_HUB"
            fi
            rn_why="stackshot renamed the page's entry, but its record does not show it yet ($ARB_WHY)"
        fi
        [ -z "$rn_why" ] && break
        if [ "$WORKER" = 0 ]; then rename_handoff "$rn_why"; fi
        rn_used=$((rn_used + 1))
        [ "$rn_used" -lt "$RN_TRIES" ] || rename_gave_up "'$OLD' could not be renamed in 2 h: $rn_why"
        sleep "$RN_EVERY"
    done
fi

# ── 1. wait for a pane that can take a keystroke (not needed when the session is already called NEW)
# A status that cannot be read (no registry status for the pane) is UNKNOWN, not busy: the wait below used to run 2 h on
# it and give up. Unknown goes ahead as an idle pane would; the screen checks (a terminal-only prompt, unsent text) still hold, and a
# status that reads busy still waits as before.
blocked() {  # → reason, or nothing when the pane can take /rename now
    local why
    if status_known; then why=$(is_idle_reason "$cpid"); [ -n "$why" ] && { echo "$why"; return; }; fi
    pane_prompt "$pane" && { echo "a terminal-only prompt is showing"; return; }
    [ -n "$(pane_draft "$pane" "$cpid")" ] && { echo "unsent text is in its composer"; return; }
}
if [ "$SELF" = 0 ] && [ "$cur" != "$NEW" ]; then
    status_known || echo "ℹ '$OLD' reports no status (unknown, not busy): going ahead as for an idle pane; its screen is still checked for a prompt or unsent text"
    why=$(blocked); tries=0; limit=4; [ "$WORKER" = 1 ] && limit=$((RN_TRIES - rn_used)); [ "$limit" -ge 1 ] || limit=1
    while [ -n "$why" ] && [ "$tries" -lt "$limit" ]; do sleep $([ "$WORKER" = 1 ] && echo "$RN_EVERY" || echo 15); tries=$((tries+1)); why=$(blocked); done
    if [ -n "$why" ]; then
        if [ "$WORKER" = 1 ]; then rename_gave_up "'$OLD' never became free in 2 h: $why"; fi
        rename_handoff "'$OLD' can't take a rename now ($why)"
    fi
    name_start_ok "$NEW" || die "'$OLD' keeps its name — $NAME_WHY$([ "$RL" != 1 ] || echo " (its page's entry already reads '$NEW': rename it back there)")"   # asked again: the wait above can last 2 h
fi

# ── 1b. a side session becoming an agent: NEW listed on its project now, after every check and the wait above (a busy pane's
# retry worker runs this again, and stackshot answers the repeat "as it stands"); a refusal stops the rename here, nothing typed or renamed
if [ "$SDL" = 1 ]; then
    rename_side_run "$NEW" || die "rename refused, nothing renamed: $RL_WHY"
    agent_record_read_back "$RL_HUB" "$NEW" "" front || die "stackshot answered the listing of '$NEW' on $RL_HUB, but the record does not show it ($ARB_WHY): nothing was typed or renamed here; run the rename again (a repeat of the listing is safe), or check it with: python3 $(stackshot_client) get project $RL_HUB"
    echo "ℹ '$NEW' is listed on $RL_HUB as a front agent (role $RL_ROLE, line: $RL_LINE): in stackshot's project record"
fi

# ── 2. the Claude session's name
if [ "$cur" != "$NEW" ]; then
    if [ "$SELF" = 1 ]; then
        echo "ℹ '$OLD' is this pane, and a direct run in it can't type into itself: /rename $NEW is not typed (a queued \`sala op rename $OLD $NEW\` types it from outside once the pane is idle); carrying on with sala's records"
    else
        tui_send "$pane" "/rename $NEW" || die "'$OLD' did not take /rename — nothing changed"
        for i in 1 2 3 4 5 6; do sleep 2; cur=$(registry_field "$cpid" name); [ "$cur" = "$NEW" ] && break; done
        if [ "$cur" != "$NEW" ]; then tui_send "$pane" "/rename $NEW" || true; sleep 5; cur=$(registry_field "$cpid" name); fi
        [ "$cur" = "$NEW" ] || die "'$OLD' still reports the name '${cur:-unset}' after /rename $NEW — nothing else changed"
    fi
fi

# ── 3. sala's records
if owner_gate_on; then why=$(owner_py rename "$OLD" "$NEW" 2>&1) || die "$why: '$OLD' keeps its records (the session name is '$cur' now) — run the rename again"; fi
if [ "$NOTMUX" = 0 ] && ! tmux rename-session -t "=$OLD" "$NEW"; then
    ! owner_gate_on || owner_py rename "$NEW" "$OLD" >/dev/null 2>&1 || true   # the record goes back with the name
    die "tmux would not rename '$OLD' (the session name is '$cur' now) — rename the tmux session by hand"
fi
# the map row: an honored rename (the map is a ledger — common.sh); a session the map lacks was refused above
if [ "$SLEEPR" = 1 ]; then rcwd=$(ledger_row "$OLD" | cut -f4); else rcwd=$(registry_field "$cpid" cwd); fi
[ -n "$rcwd" ] && [ "$rcwd" != null ] || { [ "$NOTMUX" = 1 ] || rcwd=$(tmux display -p -t "$pane" '#{pane_current_path}'); }
ledger_write rename "$OLD" "$NEW" "$uuid" "$rcwd" || echo "⚠ the pane map did not take the rename (see above)"
[ "$SLEEPR" = 0 ] || sleeping_rename "$uuid" "$NEW"   # the marker is keyed by the conversation, so it stands; only its name text follows (common.sh)
mvs=$(rename_config_move "$OLD" "$NEW" apply) || echo "⚠ the config did not take the rename: set the settings that named '$OLD' to '$NEW' by hand"
[ -z "$mvs" ] || echo "  moved the setting(s) $(echo $mvs) from '$OLD' to '$NEW'"   # before the table renames, whose own log rows are written as NEW
mvh=$(rename_history_move "$OLD" "$NEW" apply) || echo "⚠ the lane, model and sleep history did not all take the rename: its rows stay under '$OLD'"
[ -z "$mvh" ] || echo "  moved the history rows of '$OLD' to '$NEW' ($(echo $mvh))"
lane_rename "$OLD" "$NEW" || echo "⚠ the lane table did not take the rename: '$NEW' launches on the default lane until \`sala lane <lane> $NEW\` (common.sh, lanes)"   # its lane row follows
model_rename "$OLD" "$NEW" || echo "⚠ the model table did not take the rename: '$NEW' relaunches on its transcript's model until \`sala model $NEW <model>\` (common.sh, models)"   # its model row follows
if [ "$SD" = 1 ]; then   # the side record ends (above): from here on the session is an ordinary one, and the write-up it owed is not owed
    rename_side_end "$OLD" "$NEW" "$([ "$SDL" = 1 ] || [ "$SDK" = 1 ] && echo "$RL_HUB")" "$([ "$SDK" = 1 ] && echo no_role=1 || echo role=front)" \
        && echo "ℹ '$OLD' is no longer a side session: its record moved to $SALA_SIDE_DIR/retired/, so 'sala side done' and the summary to the origin are no longer owed" \
        || echo "⚠ the side record of '$OLD' could not be moved to $SALA_SIDE_DIR/retired/: move it by hand (the session is renamed)"
fi
[ "$SD" = 1 ] || rename_side_move "$OLD" "$NEW" || echo "⚠ the side record of '$OLD' could not be moved to '$NEW': it stays under the old name until moved by hand ($SALA_SIDE_DIR)"   # a side name to another side name, or --sync: the record follows
compact_rename "$OLD" "$NEW" || echo "⚠ the compact table did not take the rename: '$NEW' takes the project's compact window until its row in $SALA_COMPACT is renamed by hand (common.sh, compact)"
watch_state_rename "$OLD" "$NEW" || echo "⚠ the watch state could not follow the rename: a wrap-up mark or a wake retry time stays under '$OLD' (a wrap-up may repeat once after /clear)"
stuck_state_rename "$OLD" "$NEW" || echo "⚠ stuck.state could not follow the rename: an open question of '$OLD' is posted again under '$NEW' (common.sh, stuck_state_rename)"
deferred_rename "$OLD" "$NEW" || echo "⚠ the deferred list could not follow the rename: a pane left for a later relaunch stays listed under '$OLD' (common.sh, deferred_rename)"
inbox_ledger_rename "$OLD" "$NEW" "$uuid" || echo "⚠ the inbox-hold ledger could not follow the rename: a hold of '$OLD' is freed under the old name (common.sh, inbox_ledger_rename)"
sets_rename "$OLD" "$NEW" || echo "⚠ a recycle set could not follow the rename: it waits for '$OLD' (common.sh, sets_rename)"
auto_rename "$OLD" "$NEW" || echo "⚠ the auto spawn marker could not follow the rename: it stays under '$OLD' (common.sh, auto_rename)"
mandate_rename "$OLD" "$NEW" || echo "⚠ the side mandate file could not follow the rename: it stays under '$OLD' (common.sh, mandate_rename)"
avatar_rename "$OLD" "$NEW" || echo "⚠ a picture placed by hand could not follow the rename: it stays under '$OLD' in avatars/ beside the config (common.sh, avatar_rename)"
held_rename "$OLD" "$NEW" || echo "⚠ the inbox hold lists could not follow the rename: a held key of '$OLD' is freed under the old name (common.sh, held_rename)"
NOTES="$SALA_LOG_DIR/salamander-notes.tsv"
if [ -s "$NOTES" ]; then
    ( flock -w 30 9 || exit 1
      tmp=$(mktemp "${TMPDIR:-/tmp}/sala-notes.XXXXXX") || exit 1; trap 'rm -f "$tmp"' EXIT   # the subshell's own trap: a failed awk or mv, or a stop, left a bare `tmp.XXXXXXXXXX`
      awk -F'\t' -v u="$uuid" -v n="$NEW" 'BEGIN{OFS="\t"} $3==u {$2=n} {print}' "$NOTES" > "$tmp" && mv -f "$tmp" "$NOTES"
    ) 9>"$NOTES.lock" || echo "⚠ the note store was locked; open notes keep the label '$OLD' (they still reach the conversation)"
fi
"$SALA_BIN" snapshot --now >/dev/null 2>&1 || true

# ── 4. the hand-off record + the fleet state now
python3 -c 'import json,sys,time; print(json.dumps({"uuid":sys.argv[1],"from":sys.argv[2],"to":sys.argv[3],"at":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"bridge":sys.argv[4]}))' \
    "$uuid" "$OLD" "$NEW" "$bridge" >> "$SALA_LOG_DIR/salamander-renames.jsonl"
"$SALA_BIN" heartbeat >/dev/null 2>&1 || echo "⚠ the heartbeat failed; the next 5-minute sweep publishes the new name"

# ── verify
ok=1; if [ "$SLEEPR" = 1 ]; then nb=$bridge; else nb=$(registry_field "$cpid" bridgeSessionId); fi; [ "$nb" = null ] && nb=""
if [ "$NOTMUX" = 1 ]; then   # no tmux session was there and none was made: the sleeper is bound under NEW alone, still marked, and OLD resolves to nothing
    ! tmux has-session -t "=$NEW" 2>/dev/null || { ok=0; echo "⚠ a tmux session '$NEW' appeared during the rename"; }
    [ -z "$(ledger_row "$OLD")" ] || { ok=0; echo "⚠ the pane map still has a row for '$OLD'"; }
    is_sleeping "$NEW" || { ok=0; echo "⚠ '$NEW' is not marked sleeping after the rename"; }
    ! is_sleeping "$OLD" || { ok=0; echo "⚠ '$OLD' still resolves to the sleeping marker"; }
else tmux has-session -t "=$NEW" 2>/dev/null || { ok=0; echo "⚠ no tmux session '$NEW' after the rename"; }; fi
[ "$(sidecar_uuid_for_session "$NEW")" = "$uuid" ] || { ok=0; echo "⚠ the pane map does not bind '$NEW' to its conversation"; }
[ "$nb" = "$bridge" ] || echo "⚠ the claude.ai link changed (${bridge:-none} → ${nb:-none})"
fs=$(python3 -c 'import json,sys,glob,os
for f in glob.glob(os.path.join(os.path.expanduser(sys.argv[2]), "*", "sessions.json")):
    try: d=json.load(open(f))
    except Exception: continue
    if sys.argv[1] in d: print(d[sys.argv[1]].get("name","")); break' "$uuid" "${SALA_HEARTBEAT_STATE_DIR:-/nonexistent}" 2>/dev/null)
[ -z "$fs" ] || [ "$fs" = "$NEW" ] || [ "$cur" != "$NEW" ] || echo "⚠ the fleet state still shows '$fs'"
[ "$SELF" = 1 ] && [ "$cur" != "$NEW" ] && ok=0
# the session's link under its new name: session_url (common.sh, SESSION LINKS) gives the same link the heartbeat publishes for it, the sala-web link on the
# box sala-web runs on, the claude.ai one where no template is in force
url=$(session_url "$NEW" "$bridge")
msg="'$OLD' is now '$NEW'${url:+ · $url}"
if [ "$ok" = 1 ]; then echo "✅ $msg"
elif [ "$SELF" = 1 ] && [ "$cur" != "$NEW" ]; then echo "✅ sala's side done: $msg — the Claude session itself is still '${cur:-unset}' until /rename $NEW is typed in this pane"
else echo "⚠ $msg, with the warnings above"; fi
[ "$WORKER" = 1 ] && [ -z "${SALA_OP_ID:-}" ] && sala_post "✏️ *Renamed $OLD to $NEW*" "same conversation and claude.ai link"
exit 0
