# lib/restore.sh — recreate a tmux session from its pane-map row and resume its conversation.
#
#   salamander restore NAME… [--dry-run]        the named sessions
#   salamander restore --missing [--dry-run]    every pane-map row whose tmux session does not exist
#                                               (never one whose name holds "throwaway": it is named, not recreated)
#
# The pane map is a ledger that keeps a row across a crash, a force-quit, or a reboot that did not
# bring the session back (common.sh, "pane-map ledger"); this verb turns such a row back into a session: the tmux
# session detached at a shell in the row's cwd (a back agent's: SALA_BACK_CWD, common.sh THE FOLDER OF A BACK AGENT), then `revive --only NAME`, which resumes the row's conversation by uuid
# (dedupe guard, effort re-pass, inbox hold) — common.sh restore_session. The end of a recycle sweep and the reboot's boot
# half do the same on their own for every frozen row whose session is gone; this is the hand-run form, for an unclean
# boot or a single session. Refused: a name the map does not know (spawn makes a new session, adopt registers a live
# one), a session that exists (revive --only brings its claude back), a conversation that is live elsewhere (never
# resumed twice). Fleet operation: queued with sala op when a Claude session calls it (ops_guard), like revive and retire. A session
# queues it instead: `sala op restore --only NAME --why "<reason>" --from YOU` (lib/op.sh); the queue's runner, a sala-op-<id>
# unit, passes ops_guard like every queued verb, and the queue's plan is this verb's --dry-run.
# A session whose claude does not come up is reported by revive with the last lines of its pane, and listed at the end ("did not come up: …").
# The server check is tmux_server_up: a running tmux server with no session is up (tmux.service sets exit-empty off), only no server at all refuses.
# --dry-run: nothing is changed; the same refusals as the real run, as "[dry-run] would refuse: …" (exit 1), and for a session
# that can be recreated what the run would do: the tmux session and directory, the conversation, the lane, model and effort the
# revive after it keeps. Read-only, so it passes the guard from a Claude session like every verb's dry run.

usage="usage: salamander restore (NAME… | --missing) [--dry-run]"
[ $# -gt 0 ] || die "$usage"
NAMES=(); MISSING=0; DRY=0; DRYFLAG=""
for a in "$@"; do case "$a" in --missing) MISSING=1;; --dry-run) DRY=1; DRYFLAG=--dry-run;; -h|--help) echo "$usage"; exit 0;; -*) die "unknown option: $a ($usage)";; *) NAMES+=("$a");; esac; done
[ "$MISSING" = 1 ] && [ ${#NAMES[@]} -gt 0 ] && die "--missing takes no names ($usage)"
ops_guard restore "${NAMES[0]:-missing}" $DRYFLAG
no_server="no tmux server running — start it first (systemctl --user start tmux.service; its resurrect restore and revive may bring the sessions back by themselves), then restore what is still missing"
# THE LEFT OUT (common.sh, no_restore_name_p): --missing never recreates a throwaway, and names the ones it left
left_out=()
left_out_say() {  # [line prefix]
    local n
    [ "$MISSING" = 1 ] && [ -r "$SALA_SIDECAR" ] || return 0
    while IFS=$'\t' read -r n _; do
        [ -n "$n" ] && no_restore_name_p "$n" && ! tmux has-session -t "=$n" 2>/dev/null && left_out+=("$n")
    done < "$SALA_SIDECAR"
    [ ${#left_out[@]} -eq 0 ] ||
        echo "${1:-}not restored, a throwaway's name (sala restore NAME brings one back): ${left_out[*]}"
}
# THE BOOT RECORD: the post-boot report waits for it, and revive writes it at the end of its whole sweep, which the
# resurrect hook runs. A machine with no such hook (a VM node) has no whole sweep: this verb is its boot's revive. Once
# per boot: by --missing whatever came back (the report names the failures), by a run with names only when nothing is
# missing after it
boot_record() {
    local bid n
    [ -z "$(tmux show-options -gqv @resurrect-hook-post-restore-all 2>/dev/null)" ] || return 0
    bid=$(boot_id) && [ -n "$bid" ] && [ "$(head -1 "$SALA_BOOT_REC" 2>/dev/null)" != "$bid" ] || return 0
    [ "$MISSING" = 1 ] || { [ "$fails" = 0 ] && [ -z "$(ledger_missing)" ]; } || return 0
    _mkparent "$SALA_BOOT_REC"
    { echo "$bid"; date +%s
      echo "$back resumed · $(( ${#NAMES[@]} - back - fails )) left alone · $fails did not come up"
      for n in ${failed[@]+"${failed[@]}"}; do echo "skipped: $n: did not come up"; done
      for n in ${left_out[@]+"${left_out[@]}"}; do echo "excluded: $n: not restored — a throwaway's name"; done
    } > "$SALA_BOOT_REC.tmp" && mv -f "$SALA_BOOT_REC.tmp" "$SALA_BOOT_REC"
}
if [ "$DRY" = 1 ]; then
    [ "$MISSING" = 1 ] || [ ${#NAMES[@]} -gt 0 ] || die "$usage"
    tmux_server_up || { echo "[dry-run] would refuse: $no_server"; echo "[dry-run] nothing was changed"; exit 1; }
    if [ "$MISSING" = 1 ]; then
        left_out_say "[dry-run] "
        mapfile -t NAMES < <(ledger_missing | cut -f1)
        [ ${#NAMES[@]} -gt 0 ] ||
            { echo "[dry-run] nothing missing: every ${left_out[0]:+other }session in the pane map has its tmux session"
              exit 0; }
    fi
    refused=0
    for n in "${NAMES[@]}"; do
        restore_check "$n"; rc=$?
        if [ "$rc" != 0 ]; then echo "[dry-run] would refuse: $RS_MSG"; refused=$((refused+1)); continue; fi
        lm=$(model_row "$n"); IFS=$'\t' read -r mdl eff <<< "$lm"
        echo "[dry-run] $n: would create the tmux session '$n' detached in $RS_CWD$RS_NOTE, then revive --only $n resumes conversation $RS_UUID"
        echo "[dry-run] $n: lane $(lane_shown "$(lane_for_session "$n")") · model ${mdl:-from its transcript} · effort ${eff:--}$([ -n "$mdl" ] || echo " (no model row: the transcript decides)")"
    done
    echo "[dry-run] nothing was changed"
    [ "$refused" = 0 ]; exit
fi
tmux_server_up || die "$no_server"
back=0; fails=0; failed=()
if [ "$MISSING" = 1 ]; then
    left_out_say
    mapfile -t NAMES < <(ledger_missing | cut -f1)
    [ ${#NAMES[@]} -gt 0 ] ||
        { echo "nothing missing: every ${left_out[0]:+other }session in the pane map has its tmux session"
          boot_record; exit 0; }
    echo "${#NAMES[@]} session(s) in the pane map have no tmux session: ${NAMES[*]}"
fi
for n in "${NAMES[@]}"; do
    out=$(restore_session "$n"); rc=$?
    printf '%s\n' "$out" | sed '$d'   # revive's own lines for the pane, if any (a pane whose claude did not come up: its last line is in them, revive's verify_pane)
    case "$rc" in 0) echo "✅ $(printf '%s\n' "$out" | tail -1)"; back=$((back+1));; 3) echo "ℹ $(printf '%s\n' "$out" | tail -1)";; *) echo "✗ $(printf '%s\n' "$out" | tail -1)"; fails=$((fails+1)); failed+=("$n");; esac
done
[ ${#NAMES[@]} -gt 1 ] && echo "restored $back of ${#NAMES[@]}"
[ "$fails" = 0 ] || echo "did not come up: ${failed[*]}"
boot_record
[ "$fails" = 0 ]
