# lib/retire-machine.sh — `sala retire-machine NAME [--also WORD]... [--dry-run]` (docs/subcommands.md, docs/machine-places.tsv).
# Sourced by bin/salamander. A machine retire leaves no trace: every place the machine's name lives on this box (the fleet record folder, per-machine state files,
# systemd user units and drop-ins, the fleet host lists and machine files) is listed in docs/machine-places.tsv; lib/retire-machine.py backs each hit up to
# ~/.local/state/salamander/retire-backup/NAME-<date>/, clears it, then greps every place for the name and exits 1 while one remains.
# A Claude session never runs it itself (fleet_guard): it queues `sala op retire-machine NAME --from ME --words "<the owner's words>"`, the plan is the dry run.

retire_machine_usage() {
    cat <<'USAGE'
usage: sala retire-machine NAME [--also WORD]... [--dry-run]

  Clears every trace of a retired machine from this box. NAME is the machine's fleet name; --also adds another name it goes by (its OS hostname or ssh alias,
  when no machine file gives it any more). The places are listed in docs/machine-places.tsv: the fleet record folder of its board letter, the follow state
  files, machine-follow@HOST.service and its drop-in folder, SALA_FLEET_HOSTS (when the settings spell the list out; by default it is read from the names file by tag), and the rows in tailnet candidates, ssh fleet config, host
  record and follow list. The fleet names file row is flipped to status `retired`, not removed: it reserves the letter and takes the machine out of the fleet list.
  Each hit is first copied to ~/.local/state/salamander/retire-backup/NAME-<date>/ (with MANIFEST.tsv), then cleared; last, every place is searched for every
  name and the verb exits 1, naming what is left, while a hit remains.
  Refused (exit 3) for this box, for one that holds a host role, and for one the machine files name while the
  names file does not know it (no row, no retired comment).
  NAME and each --also WORD are at least 3 characters (letters, digits, . _ -).
  --dry-run   print the plan (the hits, and the folder the backup would go to) and write nothing.
  A session queues it: sala op retire-machine NAME [--also WORD]... --from ME --words "<the owner's words>" (the plan runs first and is shown).
  Exit 0 done · 1 a hit remains, or the run stopped before finishing · 2 usage, or the fleet names file cannot be read · 3 refused · 75 another retire-machine holds the lock.
USAGE
}

retire_machine_main() {
    case "${1:-}" in -h|--help) retire_machine_usage; return 0 ;; '') retire_machine_usage >&2; return 2 ;; esac
    fleet_guard retire-machine "$@"
    command -v python3 >/dev/null 2>&1 || { echo "sala retire-machine: python3 is not installed" >&2; return 2; }
    # the defaults lib/heartbeat.sh gives: this path never sources it, and bin/salamander runs with set -u
    : "${SALA_HEARTBEAT_STATE_DIR:=}" "${SALA_HEARTBEAT_LETTER:=}" "${SALA_HEARTBEAT_NAME:=}" "${SALA_FLEET_NAMES:=}" "${SALA_MACHINE_FOLLOW_MACHINES:=}"
    SALA_FLEET_NAMES="${SALA_FLEET_NAMES/#\~/$HOME}" SALA_MACHINE_FOLLOW_MACHINES="${SALA_MACHINE_FOLLOW_MACHINES/#\~/$HOME}" \
        SALA_HEARTBEAT_STATE_DIR="${SALA_HEARTBEAT_STATE_DIR/#\~/$HOME}" SALA_LOG_DIR="${SALA_LOG_DIR:-}" SALA_CONFIG="${SALA_CONFIG:-}" \
        SALA_HEARTBEAT_LETTER="$SALA_HEARTBEAT_LETTER" SALA_HEARTBEAT_NAME="$SALA_HEARTBEAT_NAME" \
        python3 "$SALA_ROOT/lib/retire-machine.py" "$@"
}
