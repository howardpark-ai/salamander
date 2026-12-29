# shellcheck shell=bash
# lib/move-args.sh — the only command lines the move transport carries, checked at both ends (bin/sala-move-ssh sends them):
#   to the receiving side (bin/sala-move-recv):  check NAME | stage NAME TRANSFER | finish NAME TRANSFER | discard NAME TRANSFER
#   to the sending side of a driven move (bin/sala-move-send):  status NAME | offer NAME DEST | pack NAME DEST TRANSFER |
#     renew NAME TRANSFER | commit NAME TRANSFER SHA256 | abort NAME TRANSFER | close NAME TRANSFER
# Set LC_ALL=C before calling: the classes below are ASCII only there.
move_args_ok() {
    local name='^[A-Za-z0-9_][A-Za-z0-9._-]*$' xfer='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    case "${1-}" in
        check) [ $# -eq 2 ] && [[ $2 =~ $name ]] ;;
        stage|finish|discard) [ $# -eq 3 ] && [[ $2 =~ $name ]] && [[ $3 =~ $xfer ]] ;;
        *) return 1 ;;
    esac
}
move_send_args_ok() {
    local name='^[A-Za-z0-9_][A-Za-z0-9._-]*$' xfer='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' sha='^[0-9a-f]{64}$'
    case "${1-}" in
        status) [ $# -eq 2 ] && [[ $2 =~ $name ]] ;;
        offer) [ $# -eq 3 ] && [[ $2 =~ $name ]] && [[ $3 =~ $name ]] ;;
        pack) [ $# -eq 4 ] && [[ $2 =~ $name ]] && [[ $3 =~ $name ]] && [[ $4 =~ $xfer ]] ;;
        renew|abort|close) [ $# -eq 3 ] && [[ $2 =~ $name ]] && [[ $3 =~ $xfer ]] ;;
        commit) [ $# -eq 4 ] && [[ $2 =~ $name ]] && [[ $3 =~ $xfer ]] && [[ $4 =~ $sha ]] ;;
        *) return 1 ;;
    esac
}
