# shellcheck shell=bash
# lib/owner.sh — the owner record as a person sees it (lib/owner.py; common.sh, THE OWNER RECORD). Works with the start gate off, so the records are made before it is turned on.
#
#   salamander owner                      every record: session, machine, state, epoch
#   salamander owner claim NAME… | --all  this machine owns these sessions of its pane map (--all: every one). A name another machine holds is refused
usage="usage: salamander owner | salamander owner claim NAME…|--all"
case "${1:-}" in
    ''|list) [ $# -le 1 ] || die "$usage"; owner_py list; exit $? ;;
    -h|--help) echo "$usage"; exit 0 ;;
    claim) shift; [ $# -gt 0 ] || die "$usage" ;;
    *) die "$usage" ;;
esac
mapped=$(cut -f1 "$SALA_SIDECAR" 2>/dev/null | grep -v '^$' | grep -vxF -- "$SALA_RC_SESSION" | sort -u)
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
