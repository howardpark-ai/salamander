# shellcheck shell=bash
# lib/move-drive.sh — `salamander move NAME --source A --to B`, sourced by lib/move.sh: this machine opens both connections and carries the session from A to B.
# A and B never connect to each other or to this machine. It keeps nothing but a copy of the bundle while it runs: the journal and the owner record are on A, the
# staged copy on B, so after a cut or a stop here each of them settles by itself (their watch), and the same command run again finishes what is left:
#   A did not commit: A undoes the move once SALA_MOVE_LEASE has passed since its last step, and runs the session again
#   A committed: B owns it and finishes by itself; this command then closes A
md_run() {  # <name> <from> <to> <dry>
    local name=$1 from=$2 to=$3 dry=$4 state word xfer dest spec answer out
    [ -n "${SALA_MOVE_TRANSPORT:-}" ] || die "'$name': not moved — no transport: SALA_MOVE_TRANSPORT names the command that reaches the two machines"
    state=$(mv_send "$from" status "$name") || die "'$name': not moved — $from did not answer"
    read -r word xfer dest <<< "${state##*$'\n'}"
    case "$word" in
        gone)   # an earlier run closed it and its answer was lost, or it left by other means
            [ "$xfer" = "$to" ] || die "'$name': not moved — $from no longer has it: the owner record names $xfer"
            echo "✅ $name: already on $to — $from no longer has it, and the owner record names $to"; return 0 ;;
        none)
            spec=$(mv_send "$from" offer "$name" "$to") || die "'$name': not moved — $from refused it"
            answer=$(printf '%s\n' "$spec" | mv_send "$to" check "$name") || answer=${answer:-"no $to did not answer"}
            answer=${answer##*$'\n'}
            [ "$answer" = "ok $to" ] || die "'$name': not moved — $to: ${answer#no }"
            [ "$dry" = 0 ] || { echo "[dry-run] would move '$name' from $from to $to; nothing was changed"; return 0; }
            xfer=$(cat /proc/sys/kernel/random/uuid) ;;
        moving|committed)
            mv_uuid_ok "$xfer" && [ "$dest" = "$to" ] || die "'$name': $from has an unfinished move of it to ${dest:-?}, not $to"
            [ "$dry" = 0 ] || { echo "[dry-run] would finish the move of '$name' from $from to $to ($word); nothing was changed"; return 0; } ;;
        *) die "'$name': not moved — $from answered '$state'" ;;
    esac
    mv_private "$MV_RELAY" || die "cannot make $MV_RELAY"
    MD_KEEP=""
    trap 'md_unkeep' EXIT
    if [ "$word" != committed ]; then
        md_carry "$name" "$from" "$to" "$xfer" || md_fail "$name" "$from" "$to" "$xfer" "$MD_WHY"
        mv_stop drive-after-stage
        out=$(mv_send "$from" commit "$name" "$xfer" "$MD_SHA" 2>&1) || md_fail "$name" "$from" "$to" "$xfer" "$from did not commit: ${out##*$'\n'}"
    fi
    mv_stop drive-after-commit
    if ! out=$(mv_send "$to" finish "$name" "$xfer" 2>&1); then
        # the destination lost its staged copy: the sender keeps its bundle until it is closed
        [[ $out == *"nothing is staged here"* ]] && md_carry "$name" "$from" "$to" "$xfer" && out=$(mv_send "$to" finish "$name" "$xfer" 2>&1) ||
            die "'$name': $to owns it now but has not finished taking it (${out##*$'\n'}): run this command again"
    fi
    mv_stop drive-after-finish
    out=$(mv_send "$from" close "$name" "$xfer" 2>&1) || die "'$name': it runs on $to, but $from has not dropped what it kept (${out##*$'\n'}): run this command again"
    echo "✅ $name: moved from $from to $to"
}
# md_keep <source> <name> <xfer>: while the destination takes the bundle the source hears nothing, so its lease is renewed here. Ends with this process, so a
# driver that is gone lets the lease run out; md_unkeep ends it sooner
md_keep() {
    local every=${SALA_MOVE_LEASE:-900}
    case "$every" in ''|*[!0-9]*) every=900 ;; esac
    every=$((every / 3)); [ "$every" -le 30 ] || every=30; [ "$every" -ge 1 ] || every=1
    ( while sleep "$every" && kill -0 "$$" 2>/dev/null; do mv_send "$1" renew "$2" "$3"; done ) </dev/null >/dev/null 2>&1 &
    MD_KEEP=$!
}
md_unkeep() { [ -z "${MD_KEEP:-}" ] || { kill "$MD_KEEP" 2>/dev/null; wait "$MD_KEEP" 2>/dev/null; MD_KEEP=""; }; return 0; }
# md_carry <name> <from> <to> <xfer> → 0 with MD_SHA: the bundle from the one, staged at the other, whole; 1 with MD_WHY. The copy here has no name on disk
# once it is opened, so a driver that is killed leaves none of it
md_carry() {
    local b w room sha ok=0
    b=$(mktemp "$MV_RELAY/bundle.XXXXXX") && exec {w}<>"$b" || { MD_WHY="no file can be made here"; return 1; }
    rm -f "${b:?}"; b=/proc/$$/fd/$w
    room=$(mv_room "$MV_RELAY")
    if [ "$room" -le 0 ]; then MD_WHY="no free disk here"
    elif ! ( set -o pipefail; mv_send "$2" pack "$1" "$3" "$4" | head -c "$((room + 1))" >&"$w" ); then MD_WHY="the bundle did not arrive from $2"
    elif [ "$(stat -L -c %s "$b")" -gt "$room" ]; then MD_WHY="the bundle is larger than the $room bytes it may take here"
    else
        MD_SHA=$(mv_sum "$b")
        md_keep "$2" "$1" "$4"
        if ! sha=$(mv_send "$3" stage "$1" "$4" < "$b"); then MD_WHY="$3 did not take the bundle: ${sha##*$'\n'}"
        elif [ "${sha##*$'\n'}" != "$MD_SHA" ]; then MD_WHY="the bundle at $3 is not the one sent"
        else ok=1; fi
        md_unkeep
    fi
    exec {w}>&-
    [ "$ok" = 1 ]
}
# md_fail <name> <from> <to> <xfer> <why>: a step before the commit failed. Undo at the source, which knows by the record whether it committed after all
md_fail() {
    local name=$1 rc=0 out
    echo "✗ $name: $5" >&2
    out=$(mv_send "$2" abort "$name" "$4" 2>&1) || rc=$?
    case "$rc" in
        0) mv_send "$3" discard "$name" "$4" >/dev/null 2>&1 || true
           die "'$name': not moved — the move is undone, and $2 has it as before" ;;
        3) die "'$name': the record had already changed: run this command again to finish the move" ;;
        4) die "'$name': not moved — another run is moving it from $2; this one changed nothing there" ;;
        *) # not reached, or it could not undo: the destination installs only what the record gives it
           mv_send "$3" finish "$name" "$4" >/dev/null 2>&1 && die "'$name': it runs on $3; run this command again to close it on $2"
           die "'$name': not finished (${out##*$'\n'}). If $2 had not committed, it undoes the move by itself; if it had, $3 finishes by itself. Run this command again once both answer" ;;
    esac
}
