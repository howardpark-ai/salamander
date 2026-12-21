# lib/logincard.sh — the login card's tick (docs/stuck-question-recovery.md, *A login card*), sourced by lib/watch.sh after lib/stuck.sh.
# A pane that shows Claude Code's sign-in screen waits for something only the owner can do. With SALA_LOGIN_CARD on, each watch tick asks
# contrib/login-card.py about every pane (`step`): the script keeps the card (state, expiry, the one-use link) in a 0600 file under
# $SALA_STATE_DIR/logincards/, sala-web draws it, and the script resumes the pane once the sign-in is done. This file only decides when to
# ask and writes one log line per change. The link and the code are never in any line it writes; the script prints a status word and nothing more.
# Off unless SALA_LOGIN_CARD is on: nothing is read, written or typed when it is not.
: "${SALA_LOGIN_CARD:=off}"
lc_on() { case "$SALA_LOGIN_CARD" in 1|on|yes|true) return 0;; esac; return 1; }
# lc_lane_ok <session> → 0 when the session's lane is a subscription lane (a claude.ai login), the only lane whose method screen sala answers
lc_lane_ok() {
    local l b; _lane_for_session_r l "$1"; _lane_field_r b "$l" billing 2>/dev/null
    [ "$b" = subscription ] || case "$l" in subscription-1|subscription-2) return 0;; *) return 1;; esac
}
# lc_step <session> <key prefix> <pane> → 0 when the pane is in the sign-in flow (the stuck-question path leaves it alone), 1 when it is not
lc_step() {
    lc_on || return 1
    local sess=$1 k=$2 pane=$3 out rc ok=0 hold="" last
    # a cheap look first: a pane whose screen holds none of the three phrases, with no card kept anywhere, is no business of this tick (no python for it)
    if ! tmux capture-pane -p -t "$pane" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 30 | grep -qE "Browser didn't open|Paste code here if prompted|Select login method:"; then
        compgen -G "$SALA_STATE_DIR/logincards/*.json" >/dev/null || return 1   # no card kept for any pane either
    fi
    lc_lane_ok "$sess" && ok=1
    pane_watched "$sess" && hold=--hold
    out=$(env SALA_STATE_DIR="$SALA_STATE_DIR" SALA_TMUX_SOCKET="${SALA_TMUX_SOCKET:-}" SALA_LOGIN_CARD=on timeout -k 5 20 python3 -I -S "$SALA_ROOT/contrib/login-card.py" step "$sess" "$pane" --lane-ok "$ok" $hold </dev/null 2>/dev/null); rc=$?
    out=${out%%$'\n'*}; out=${out//[^a-z-]/}
    sq_get_r last "$k.login"
    if [ "$out" != "$last" ]; then
        case "$out" in
            raised) sq_log "login: $sess shows the sign-in screen: a card is up in sala (one-use link, expires in ${SALA_LOGIN_TTL:-900} s)" ;;
            expired) sq_log "login: $sess: the card's link expired" ;;
            typed) sq_log "login: $sess: the code was typed into the pane" ;;
            method) sq_log "login: $sess shows the login-method screen on a subscription lane: option 1 chosen" ;;
            method-skip) sq_log "login: $sess shows the login-method screen, but its lane is not a subscription lane: no card, nothing pressed" ;;
            done) sq_log "login: $sess is signed in: the card is done and the pane was resumed" ;;
            moot) sq_log "login: $sess left the sign-in screen without using the card: it is dropped" ;;
            held) sq_log "login: $sess: somebody is at the pane, left to them" ;;
        esac
        [ "$SQ_DRY" = 1 ] || sq_set "$k.login" "$out"
    fi
    return $rc
}
