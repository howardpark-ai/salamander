# lib/verbs/queue.sh — THE FLAGS OF THE QUEUE VERBS (the verbs of SALA_OP_VERBS), one line per verb. Sourced by lib/op.sh.
# First field: the flags the queue takes (`sala op <verb> …`). Second: the flags on the verb's usage line in `salamander --help`
# that only a direct call takes, so the queue refuses them. A name ending in = takes a value.
# A flag added to a verb goes on its line here; tests/verbflags.sh holds this table, the queue, the help and the parsers together.
# For a verb whose queued flags are all switches, op_shape accepts from this table and words its refusal from it; a verb with
# value flags or positional rules keeps its own branch there.

# op_verb_flags_r <verb> → 0 with OP_FLAGS_QUEUED and OP_FLAGS_DIRECT (space-separated); 1 for a verb with no line here
op_verb_flags_r() {
    case "$1" in
        recycle)        _op_flags "--update --force"  "--when-idle --from= --change= --list --cancel" ;;
        update)         _op_flags "--fleet"  "--check" ;;
        revive)         _op_flags "--only= --force --cwd="  "--dry-run --lane-default --rescue --save-map --map-history --self" ;;
        restore)        _op_flags "--only="  "--missing --dry-run" ;;
        sleep)          _op_flags "--only= --project="  "--dry-run --list --json --candidates --pin= --why= --unpin= --pins" ;;
        wake)           _op_flags "--only= --cwd="  "--dry-run" ;;
        retire)         _op_flags "--id= --keep-web --busy --skip-writeup --self --leave-items"  "--dry-run" ;;
        retire-machine) _op_flags "--also="  "--dry-run" ;;
        close-shell)    _op_flags "--busy"  "--dry-run" ;;
        forget-row)     _op_flags ""  "--dry-run" ;;
        rename)         _op_flags ""  "--dry-run" ;;
        lane)           _op_flags "--all"  "--dry-run --rescue --json --write --migrate" ;;
        model)          _op_flags "--effort= --clear"  "--dry-run" ;;
        provision)      _op_flags "--only="  "--check --settle --waiting --sets" ;;
        spawn)          _op_flags "--project= --role= --surface= --mandate= --brief= --prompt= --lane= --model= --effort= --cwd= --no-confirm --side --fork-of= --item= --agents="  "--dry-run --fork= --suggest-name --prefix= --new --list" ;;
        reboot)         _op_flags ""  "--dry-run --go --poweroff --status --resume" ;;
        poweroff)       _op_flags ""  "" ;;
        *) return 1 ;;
    esac
}
_op_flags() { OP_FLAGS_QUEUED=$1; OP_FLAGS_DIRECT=$2; }
