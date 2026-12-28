#!/usr/bin/env bash
# contrib/member/builder-tools.sh — what a VM for builder sessions needs on top of "Before it" (README.md, "A VM for builder sessions").
# Usage: sudo contrib/member/builder-tools.sh USER
# USER owns ~/salamander (and ~/stackshot, when cloned). Run it from a checkout USER cannot write: it runs as root. It may be run again.
# It installs a C compiler, node and npm, database clients, gh (nobody is signed in) and Chromium, makes a missing browser fail
# the web page tests, caps the memory of each tmux pane, turns the repositories' own commit hooks on in USER's clones, and, when
# stackshot is cloned, downloads for USER the Chromium of the Playwright version stackshot locks (USER needs uv).
set -euo pipefail

die() { echo "builder-tools: $1" >&2; exit 2; }
[ $# -eq 1 ] || die "usage: builder-tools.sh USER"
user=$1
[ "$(id -u)" = 0 ] || die "run it as root"
home=$(getent passwd "$user" | cut -d: -f6)
[ -n "$home" ] || die "no user $user"
[ -d "$home/salamander/.githooks" ] || die "$home/salamander is not cloned yet"
etc=${SALA_BUILDER_ETC:-/etc}

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q build-essential nodejs npm postgresql-client sqlite3 gh
# what a Chromium that playwright downloads into a user's cache links against (stackshot's page checks launch that one)
apt-get install -y -q libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 libcups2t64 libxdamage1 \
  fonts-liberation fonts-noto-cjk fonts-noto-color-emoji
# Ubuntu ships Chromium as a snap; /snap/bin is on the default PATH
snap list chromium >/dev/null 2>&1 || snap install chromium

# web/tests skips a page test with no browser; with this it fails
grep -qxF SALA_TEST_BROWSER=required "$etc/environment" || echo SALA_TEST_BROWSER=required >>"$etc/environment"

# one runaway pane is stopped by the kernel before it takes the VM down
mkdir -p "$etc/systemd/user/tmux-spawn-.scope.d"
printf '[Scope]\nMemoryMax=8G\nMemorySwapMax=1G\n' >"$etc/systemd/user/tmux-spawn-.scope.d/50-memory.conf"

for repo in "$home/salamander" "$home/stackshot"; do
  [ ! -d "$repo/.githooks" ] || runuser -u "$user" -- git -C "$repo" config core.hooksPath .githooks
done
# stackshot's page checks launch Playwright's own Chromium. The version is read from the clone's uv.lock, so none is written here,
# and the environment is the one its tests/run-suite uses. It runs as USER, so the download lands in USER's cache.
if [ -f "$home/stackshot/uv.lock" ]; then
  runuser -u "$user" -- env HOME="$home" PATH="$home/.local/bin:$PATH" UV_PROJECT_ENVIRONMENT="$home/.cache/stackshot/test-venv" \
    uv run --directory "$home/stackshot" --locked --only-group tests playwright install chromium
else
  echo "builder-tools: $home/stackshot is not cloned, so Playwright's Chromium was not downloaded. Clone it and run this again."
fi
echo "builder-tools: done for $user. The memory cap and the test setting reach sessions started after a restart."
