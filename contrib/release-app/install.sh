#!/usr/bin/env bash
# contrib/release-app/install.sh — put the releaser on a node installed by contrib/member/install.sh --node, switched off.
# Usage: install.sh --repo OWNER/NAME --picker FILE --unit NAME
#   --picker: the script that queues ready pull requests; the units call it with `--only OWNER/NAME`.
#   --unit: the name of the unit the picker expects to run in; NAME_LIVE=yes (upper case, _ for -) is what makes it release.
# It makes the web route to register.py, a `gh` and a git credential that hold the release App's token (both through
# installation.py), and the release units. It enables no timer, starts no job, and makes and reads no key.
# Run again with the same arguments for the same result.
set -euo pipefail

die() { echo "release-app install: $*" >&2; exit 1; }
REPO='' PICKER='' UNIT=''
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO=${2:?--repo needs OWNER/NAME}; shift 2 ;;
    --picker) PICKER=${2:?--picker needs a file}; shift 2 ;;
    --unit) UNIT=${2:?--unit needs a name}; shift 2 ;;
    *) die "unexpected argument '$1'" ;;
  esac
done
[[ $REPO =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "--repo is OWNER/NAME"
# these two paths go into unit files and sed replacements as they are: nothing that sed or systemd reads as its own
PLAIN='^/[A-Za-z0-9._/-]+$'
[[ $PICKER =~ $PLAIN && -f $PICKER ]] || die "--picker is the full path of a file, of letters, digits and . _ / -"
[[ $UNIT =~ ^[a-z][a-z0-9-]*$ ]] || die "--unit is a unit name without its suffix"
LIVEVAR=$(printf '%s' "$UNIT" | tr a-z- A-Z_)_LIVE
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
[[ $ROOT =~ $PLAIN ]] || die "this checkout's path holds other than letters, digits and . _ / -: $ROOT"
CONF=${XDG_CONFIG_HOME:-$HOME/.config}
UNITS=$CONF/systemd/user
SYSTEMCTL=${SALA_JOB_SYSTEMCTL:-systemctl}
[ -f "$CONF/sala-member/Caddyfile" ] || die "no node install here: run contrib/member/install.sh --node first"
grep -Eq '^[[:space:]]*import .*/sala-member/routes/' "$CONF/sala-member/Caddyfile" \
  || die "the listener's config imports no routes: run contrib/member/install.sh --node again, then this"
for c in openssl git python3 gh; do command -v "$c" >/dev/null || die "$c is not installed"; done

GH=$HOME/.local/bin/gh
MARK='# written by contrib/release-app/install.sh'
[ ! -e "$GH" ] || grep -qxF "$MARK" "$GH" || die "$GH is another program: move it away first"
real=$(PATH=$(printf '%s' "$PATH" | tr : '\n' | grep -vxF "$HOME/.local/bin" | paste -sd:) command -v gh) || die "no gh outside ~/.local/bin"
mkdir -p "$HOME/.local/bin" "$CONF/sala-member/routes" "$UNITS"
rm -f "$GH"   # a link here is replaced, never written through
cat >"$GH" <<EOF
#!/usr/bin/env bash
$MARK
token=\$(python3 -E -s -B "$HERE/installation.py" token --repo "$REPO") || exit 1
GH_TOKEN=\$token exec "$real" "\$@"
EOF
chmod 755 "$GH"

# only this repository's requests are answered, and an empty helper first: no other stored credential is used for it
url=https://github.com/$REPO
for u in "$url" "$url.git"; do
  git config --global --replace-all "credential.$u.helper" ''
  git config --global --add "credential.$u.helper" "!python3 -E -s -B '$HERE/installation.py' git-credential --repo '$REPO'"
done
git config --global credential.https://github.com.useHttpPath true

# the listener asks for the owner's sign-in before it reads this folder's routes
echo 'reverse_proxy /release-app/* 127.0.0.1:8765' >"$CONF/sala-member/routes/release-app.caddy"
"$SYSTEMCTL" --user try-restart sala-member-proxy.service

for f in "$HERE"/units/*; do
  name=${f##*/}
  to=$UNITS/${name/#queue/$UNIT}
  rm -f "$to"   # a unit linked into the checkout is replaced: writing through it would change the tracked file
  sed -e "s|@UNIT@|$UNIT|g" -e "s|@LIVEVAR@|$LIVEVAR|g" -e "s|@ROOT@|$ROOT|g" -e "s|@REPO@|$REPO|g" -e "s|@PICKER@|$PICKER|g" "$f" >"$to"
done
"$SYSTEMCTL" --user daemon-reload
echo "release-app install: done. No timer is enabled and $UNIT.service is a dry run ($LIVEVAR=no)."
