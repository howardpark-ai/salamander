# shellcheck shell=bash
# lib/owner.sh — the owner record as a person sees it (lib/owner.py; common.sh, THE OWNER RECORD). Works with the start gate off, so the records are made before it is turned on.
#
#   salamander owner                      every record: session, machine, state, epoch
#   salamander owner claim NAME… | --all  this machine owns these sessions of its pane map (--all: every one). A name another machine holds is refused
#   salamander owner start NAME           a person's start of one session while stackshot gives no answer (no reach, a timeout, a 5xx) and the gate therefore refuses it: at a terminal, with a typed
#                                         confirmation, logged to salamander-owner.log. Never against an answer: a server that answers (any 4xx included), or a kept answer naming another machine
usage="usage: salamander owner | salamander owner claim NAME…|--all | salamander owner start NAME"
mapped=$(cut -f1 "$SALA_SIDECAR" 2>/dev/null | grep -v '^$' | grep -vxF -- "$SALA_RC_SESSION" | sort -u)

owner_log() {  # <session> <what happened> → one line in salamander-owner.log
    local n=${1//[[:cntrl:]]/ } t
    t=$(tty 2>/dev/null) || t=no-tty
    mkdir -p "$SALA_LOG_DIR" && printf '%s start %s by %s on %s: %s\n' "$(date -Is)" "$n" "$(id -un)" "$t" "$2" >> "$SALA_LOG_DIR/salamander-owner.log"
}
owner_refuse() { owner_log "$1" "refused: $2"; die "owner start $1: $2"; }
owner_pane_claude() { local pp; pp=$(tmux display -p -t "=$1:" '#{pane_pid}' 2>/dev/null) && [ -n "$pp" ] && claude_pid_under "$pp" >/dev/null 2>&1; }

# A pane can be typed into with no one there (send-keys), and a caller can unset TMUX_PANE: the panes are found by the ttys of this command and of its ancestors (a
# `script` inside a pane has a tty of its own), on every tmux server of this user. A pane found needs a client active on it now; a tmux server among the ancestors
# with no pane found is refused. Only tmux is looked at, and the same user can fake a terminal: this stops accidents, it is not a security boundary.
owner_terminal_ok() {  # → 0, or 1 with the reason in OWNER_WHY
    local p=$$ t c s tty pid sess ttys=" " intmux="" found=""
    t=$(tty 2>/dev/null) && ttys+="$t "
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
        c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null || :
        case "$c" in tmux*) intmux=1; break ;; esac
        t=$(ps -o tty= -p "$p" 2>/dev/null); t=${t// /}
        [ -z "$t" ] || [ "$t" = "?" ] || ttys+="/dev/$t "
        p=$(ps -o ppid= -p "$p" 2>/dev/null); p=${p// /}
    done
    for s in "$(fleet_socket)" "$(tmux_socket)" "${TMUX_TMPDIR:-/tmp}/tmux-$EUID"/*; do
        [ -S "$s" ] || continue
        while read -r tty pid sess; do
            case "$ttys" in *" $tty "*) ;; *) continue ;; esac
            found=1
            ! claude_pid_under "$pid" >/dev/null 2>&1 || { OWNER_WHY="only a person can run this, and a Claude session runs in this pane"; return 1; }
            ( tmux() { command tmux -S "$s" "$@"; }; pane_watched "$sess" ) && return 0
        done < <(command tmux -S "$s" list-panes -a -F '#{pane_tty} #{pane_pid} #{session_name}' 2>/dev/null)
    done
    [ -n "$found$intmux" ] || return 0   # no tmux around this terminal
    OWNER_WHY="only a person can run this, and no one is attached to this tmux pane"; return 1
}

# The gate lets this command's children through by its own command line (owner.py, by_hand), so it takes exactly `start NAME`, and runs nothing that starts
# a claude before the confirmation is typed.
owner_start_by_hand() {
    local n="$1" said typed rc verb
    # who: a person at a terminal
    if claude_caller || [ -n "${CLAUDECODE:-}${CLAUDE_CODE_SESSION_ID:-}" ]; then owner_refuse "$n" "only a person can run this, and this call comes from a Claude session"; fi
    [ -t 0 ] && [ -t 1 ] || owner_refuse "$n" "only a person can run this, at a terminal (stdin and stdout)"
    owner_terminal_ok || owner_refuse "$n" "$OWNER_WHY"
    # what: a session of this machine that the gate holds back because nothing answers
    owner_gate_on || owner_refuse "$n" "the start gate is off (SALA_OWNER_GATE): salamander restore, revive or wake start it as usual"
    grep -qxF -- "$n" <<< "$mapped" || owner_refuse "$n" "not in this machine's pane map"
    on_fleet_server || owner_refuse "$n" "not the fleet's tmux server ($FLEET_SOCKET_SEEN)"
    [ "$(lane_for_session "$n")" != sdk ] || owner_refuse "$n" "it runs on the sdk lane, whose pane asks the owner record on its own: move it first (salamander lane)"
    ! said=$(move_in_unready "$n") || owner_refuse "$n" "$said"
    ! owner_pane_claude "$n" || owner_refuse "$n" "a claude already runs in its pane"
    said=$(owner_py unanswered "$n" 2>&1) || owner_refuse "$n" "${said##*$'\n'}"
    # before the prompt: a run stopped there (Ctrl-C, a closed terminal) still leaves its line
    owner_log "$n" "asked for the typed confirmation" || die "owner start $n: the log $SALA_LOG_DIR/salamander-owner.log could not be written, nothing started"
    printf '%s\n' "stackshot does not answer. ${said##*$'\n'}." \
        "⚠ Another machine may still be running '$n'. Two copies of one session share its work and can do the same thing twice." \
        "Go on only if the other machine has said it does not run it, or that machine is powered off (not paused) or destroyed."
    printf 'Type "start %s" to start it here (anything else stops): ' "$n"
    IFS= read -r typed || typed=""
    [ "$typed" = "start $n" ] || owner_refuse "$n" "not confirmed, nothing started"
    owner_log "$n" "confirmed by hand, another machine may still be running it" || die "owner start $n: the log $SALA_LOG_DIR/salamander-owner.log could not be written, nothing started"
    # how: the verb a person would use, as a child, with its own guards (the recycle lock, the dedupe, the lane)
    if is_sleeping "$n"; then verb=(wake "$n")
    elif ! tmux has-session -t "=$n" 2>/dev/null; then verb=(restore "$n")
    else verb=(revive --only "$n"); fi
    "$SALA_BIN" "${verb[@]}"; rc=$?
    if owner_pane_claude "$n"; then owner_log "$n" "started (${verb[0]})"; echo "✅ $n: started by hand"; return 0; fi
    owner_log "$n" "not started (${verb[0]} exit $rc)"; echo "✗ $n: not started (see the lines above)"; return 1
}

case "${1:-}" in
    ''|list) [ $# -le 1 ] || die "$usage"; owner_py list; exit $? ;;
    -h|--help) echo "$usage"; exit 0 ;;
    claim) shift; [ $# -gt 0 ] || die "$usage" ;;
    start) [ $# = 2 ] || die "$usage"; owner_start_by_hand "$2"; exit $? ;;
    *) die "$usage" ;;
esac
if [ "$1" = --all ]; then
    [ $# = 1 ] || die "$usage"
    [ -n "$mapped" ] || die "the pane map names no session: nothing to claim"
    mapfile -t names <<< "$mapped"
else
    names=("$@")
fi
bad=0
for n in "${names[@]}"; do
    # only a session this machine has: a claim of a name it does not run would lock the machine that does out of it
    grep -qxF -- "$n" <<< "$mapped" || { echo "✗ $n: not in this machine's pane map, not claimed"; bad=1; continue; }
    if why=$(owner_py claim "$n" 2>&1); then echo "✅ $n: owned by this machine"; else echo "✗ $n: ${why##*$'\n'}"; bad=1; fi
done
exit $bad
