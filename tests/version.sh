#!/usr/bin/env bash
# `sala version` and `sala --version` (lib/version.sh): the release this checkout is at, from `git describe --tags --dirty`.
# Checks, each against a throwaway git repo that holds a copy of bin/salamander and lib/version.sh (sala finds its checkout from its own
# path, so the copy is the "deployed repo"; the real repository and its tags are never touched):
# a tagged commit prints exactly `sala v0.1.0`; a commit after it `sala v0.1.0-<n>-g<sha>`; an edited tracked file adds -dirty; a tag that
# is not a v<digit> tag is ignored; no tag, a folder that is not a repository and a PATH with no git print `sala unknown` and exit 0;
# GIT_DIR in the environment does not redirect the read; `version` and `--version` agree; an extra argument is a usage error (exit 2);
# --help exits 0. The suite never uses the network.
# Cleanup: the temporary folder is locked with flock while the suite runs and removed on exit, pass or fail. No process is started
# beyond git and sala itself, none is killed.
# Usage: bash tests/version.sh   (exit 0 = pass; seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r version.sh; export LIB_VERSION=$LIB_FILE
T=""
cleanup() { [ -z "$T" ] || { exec 8<&-; rm -rf "$T" 2>/dev/null; }; true; }; trap cleanup EXIT
T=$(mktemp -d "${TMPDIR:-/tmp}/version-XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null
export HOME=$T/home GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
mkdir -p "$HOME"
unset GIT_DIR GIT_WORK_TREE SALA_BIN SALA_ROOT
R=$T/repo
mkdir -p "$R/bin" "$R/lib"
cp "$ROOT/bin/salamander" "$R/bin/salamander"; cp "$LIB_VERSION" "$R/lib/version.sh"
g() { git -C "$R" -c user.email=t@t -c user.name=t "$@"; }
git init -q -b main "$R"
sala() { out=$(bash "$R/bin/salamander" "$@" 2>&1); rc=$?; }

echo "== no tag yet"
g add -A; g commit -q -m one
sala version; [ "$out" = "sala unknown" ] && [ "$rc" = 0 ] && ok "a repository with no tag: sala unknown, exit 0" || bad "no tag: rc=$rc out=$out"
g tag stray
sala version; [ "$out" = "sala unknown" ] && ok "a tag that is not v<digit>… is ignored" || bad "stray tag: $out"

echo "== a tagged commit"
g tag v0.1.0
sala version; [ "$out" = "sala v0.1.0" ] && [ "$rc" = 0 ] && ok "on the tag: exactly sala v0.1.0" || bad "tagged: rc=$rc out=$out"
sala --version; [ "$out" = "sala v0.1.0" ] && [ "$rc" = 0 ] && ok "--version is the same" || bad "--version: rc=$rc out=$out"

echo "== after the tag"
echo "# more" >> "$R/lib/version.sh"; g commit -q -am two
sha=$(g rev-parse --short HEAD)
sala version; [ "$out" = "sala v0.1.0-1-g$sha" ] && ok "one commit after the tag: sala v0.1.0-1-g<sha>" || bad "after: out=$out want v0.1.0-1-g$sha"
echo "# edited" >> "$R/lib/version.sh"
sala version; [ "$out" = "sala v0.1.0-1-g$sha-dirty" ] && ok "an uncommitted edit to a tracked file adds -dirty" || bad "dirty: out=$out"
g checkout -q -- lib/version.sh

echo "== the environment does not redirect the read"
other=$T/other; git init -q -b main "$other"; git -C "$other" -c user.email=t@t -c user.name=t commit -q --allow-empty -m x; git -C "$other" tag v7.7.7
out=$(GIT_DIR="$other/.git" bash "$R/bin/salamander" version 2>&1); rc=$?
[ "$out" = "sala v0.1.0-1-g$sha" ] && ok "GIT_DIR set to another repository: this checkout's own tag is read" || bad "GIT_DIR: out=$out"

echo "== nothing to read"
mkdir -p "$T/plain/bin" "$T/plain/lib"; cp "$R/bin/salamander" "$T/plain/bin/"; cp "$R/lib/version.sh" "$T/plain/lib/"
out=$(GIT_CEILING_DIRECTORIES=$T bash "$T/plain/bin/salamander" version 2>&1); rc=$?   # whatever repository $TMPDIR sits in is not searched
[ "$out" = "sala unknown" ] && [ "$rc" = 0 ] && ok "a folder that is not a git repository: sala unknown, exit 0" || bad "no repo: rc=$rc out=$out"
out=$(PATH=$T/nowhere SALA_BIN="$R/bin/salamander" "$BASH" "$R/bin/salamander" version 2>&1); rc=$?
[ "$out" = "sala unknown" ] && [ "$rc" = 0 ] && ok "git not on PATH: sala unknown, exit 0" || bad "no git: rc=$rc out=$out"

echo "== usage"
sala version --help; [ "$rc" = 0 ] && [[ $out == "usage: sala version | --version"* ]] && ok "version --help: the usage, exit 0" || bad "help: rc=$rc out=$out"
sala version extra; [ "$rc" = 2 ] && [[ $out == *"usage: sala version | --version"* ]] && ok "an extra argument: the usage, exit 2" || bad "extra: rc=$rc out=$out"
sala --version extra; [ "$rc" = 2 ] && ok "--version with an extra argument: exit 2" || bad "--version extra: rc=$rc"

[ "$fail" = 0 ] && echo "version: pass" || echo "version: FAIL"
exit $fail
