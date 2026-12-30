#!/bin/sh
# The head of a lane's launch line when the lane signs in from a token file (lib/common.sh _lane_token_prefix):
#   sh lane-token.sh <token file> <command>…
# runs the command with the file's content as CLAUDE_CODE_OAUTH_TOKEN. A file that is gone, unreadable or blank runs
# nothing: claude with an empty token would sign in from its directory's own login, which can be another account.
# The value is only ever in the environment: not in argv, not in any output.
f=$1
shift
t=$(cat -- "$f" 2>/dev/null) || t=
case $t in
    *[![:space:]]*) ;;
    *) echo "sala: no claude started: the lane's token file $f is missing, unreadable or blank" >&2; exit 78 ;;
esac
export CLAUDE_CODE_OAUTH_TOKEN="$t"
unset t
exec "$@"
