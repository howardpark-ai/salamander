# shellcheck shell=bash
# lib/move-args.sh — the only command lines the move transport carries, checked at both ends (bin/sala-move-ssh sends, bin/sala-move-recv receives):
#   check NAME | stage NAME TRANSFER | finish NAME TRANSFER | discard NAME TRANSFER
# Set LC_ALL=C before calling: the classes below are ASCII only there.
move_args_ok() {
    local name='^[A-Za-z0-9_][A-Za-z0-9._-]*$' xfer='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    case "${1-}" in
        check) [ $# -eq 2 ] && [[ $2 =~ $name ]] ;;
        stage|finish|discard) [ $# -eq 3 ] && [[ $2 =~ $name ]] && [[ $3 =~ $xfer ]] ;;
        *) return 1 ;;
    esac
}
