#!/usr/bin/env bash
# The daily release job (lib/release-daily.sh): tags the deployed main commit and publishes a GitHub Release, from the merged PR titles.
# Against a throwaway origin (a bare repo) and clone, and a fake `gh` first on PATH (it serves `pr list` and `release view` from files and
# makes `release create` push the tag to the throwaway origin); nothing touches the network, the real repository or a real tag.
# Checked: nothing merged since the last tag does nothing; commits with no merged PR do nothing; a dry run prints the version and the notes and
# writes nothing (no release call, no tag); a patch bump, a minor bump for `type!:`, `type(scope)!:` and `BREAKING CHANGE:`; the notes are the
# titles and numbers in PR order; a title that fails the public scan (a board id, Korean, a home path, a mention, a token, a word of the deny
# list) is left out of the notes and named in the log, and still counts for the version; a real run creates exactly one release with the
# tag, the deployed commit as target and those notes, logs who made it, and leaves origin's main and branches as they were; a rerun does
# nothing; the same day (Asia/Seoul) a second version is skipped; a GH_TOKEN in the environment, a deployed commit that is not on origin's
# main, a last tag of 1.0.0, no deny list on a real run (a dry run only warns), and a lock held by another run are refused (exit 2) with no
# release call; a failing `gh pr list` or `gh release create` exits 1; the next tag present on the remote only, or `git ls-remote` failing, is refused (exit 2); a tag on the deployed commit with no release page warns and exits 3; an sk-ant key, an AWS key id and a Bearer token in a title are scanned out.
# Cleanup: the temporary folder is locked with flock while the suite runs and removed on exit, pass or fail. No process is started beyond git,
# gh's fake and the job itself; none is killed.
# Usage: bash tests/release-daily.sh   (exit 0 = pass; seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r release-daily.sh; export LIB_RELEASE_DAILY=$LIB_FILE
T=""
cleanup() { [ -z "$T" ] || { exec 8<&- 2>/dev/null; rm -rf "$T" 2>/dev/null; }; true; }; trap cleanup EXIT
T=$(mktemp -d "${TMPDIR:-/tmp}/release-daily-XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null
export HOME=$T/home GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null TMPDIR=$T/tmp
mkdir -p "$HOME" "$TMPDIR" "$T/bin" "$T/fake"
unset GIT_DIR GIT_WORK_TREE XDG_CONFIG_HOME GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN SALA_RELEASE_ALLOW_TOKEN SALA_RELEASE_TODAY
export CLEAN_TEXT_DENY=$'quillmachine\nquill-box-[0-9]+' SALA_RELEASE_LOCK=$T/release.lock
JOB=$LIB_RELEASE_DAILY
F=$T/fake   # the fake gh's state: prs.tsv, published (the last tag's release time), fail-list, fail-create, calls.log
O=$T/origin.git; R=$T/root

# The fake gh. pr list: prints prs.tsv (the job's --jq rows already: number, merge commit, title). release view: publishedAt from
# $F/published, author from $F/author. release create: logs the call, copies the notes file, pushes the tag to the origin.
cat > "$T/bin/gh" <<'GH'
#!/usr/bin/env bash
F=$FAKE_GH_DIR
echo "gh $*" >> "$F/calls.log"
case "$1 $2" in
  "pr list") [ -e "$F/fail-list" ] && { echo "boom" >&2; exit 1; }
    [ -e "$F/race-tag" ] && git -C "$FAKE_ORIGIN" tag "$(cat "$F/race-tag")" "$(git -C "$FAKE_ORIGIN" rev-parse main)"   # a tag appears on the remote after the job's fetch
    cat "$F/prs.tsv" ;;
  "release view")
    if [[ " $* " == *" tagName "* ]]; then [ -e "$F/no-release" ] && { echo "release not found" >&2; exit 1; }; echo "$3"
    elif [[ " $* " == *" publishedAt "* ]]; then [ -s "$F/published" ] && cat "$F/published" || exit 1
    else cat "$F/author"; fi ;;
  "release create")
    [ -e "$F/fail-create" ] && { echo "boom" >&2; exit 1; }
    tag=$3; shift 3; target=""; notes=""
    while [ $# -gt 0 ]; do case "$1" in --target) target=$2; shift ;; --notes-file) notes=$2; shift ;; esac; shift; done
    cp "$notes" "$F/notes.$tag"; echo "$target" > "$F/target.$tag"
    git -C "$FAKE_ORIGIN" tag "$tag" "$target" || exit 1
    echo "https://github.com/example/repo/releases/tag/$tag" ;;
  *) echo "fake gh: unexpected: $*" >&2; exit 9 ;;
esac
GH
chmod +x "$T/bin/gh"
export PATH=$T/bin:$PATH FAKE_GH_DIR=$F FAKE_ORIGIN=$O
echo "stackshot-billy[bot]" > "$F/author"

g() { git -C "$R" -c user.email=t@t -c user.name=t "$@"; }
git init -q --bare -b main "$O"
git clone -q "$O" "$R" 2>/dev/null
mkdir -p "$R/.github/scripts"; cp "$ROOT/.github/scripts/clean_text.py" "$R/.github/scripts/"
g add -A; g commit -q -m "first"; g tag v0.1.0; g push -q origin main --tags
TAGSHA=$(g rev-parse HEAD)
creates() { local n; n=$(grep -c '^gh release create' "$F/calls.log" 2>/dev/null); echo "${n:-0}"; }
run() { out=$(bash "$JOB" --root "$R" --repo example/repo "$@" 2>&1); rc=$?; }
has() { grep -qF -- "$1" <<< "$out"; }
merge() {  # merge <n> <title>: a commit on main, pushed, and its row in the fake's PR list
    g commit -q --allow-empty -m "Merge pull request #$1"; g push -q origin main
    printf '%s\t%s\t%s\n' "$1" "$(g rev-parse HEAD)" "$2" >> "$F/prs.tsv"
}
reset_to() {  # put root and origin back at the first commit, no release, no PRs
    g checkout -q -B main "$TAGSHA"; git -C "$O" update-ref refs/heads/main "$TAGSHA"
    for t in $(git -C "$O" tag -l 'v*'); do [ "$t" = v0.1.0 ] || git -C "$O" tag -d "$t" >/dev/null; done
    for t in $(g tag -l 'v*'); do [ "$t" = v0.1.0 ] || g tag -d "$t" >/dev/null; done
    : > "$F/prs.tsv"; : > "$F/calls.log"; echo 2026-11-28T10:00:00Z > "$F/published"; rm -f "$F"/notes.* "$F"/target.* "$F/fail-list" "$F/fail-create" "$F/race-tag" "$F/no-release"
    export SALA_RELEASE_TODAY=2026-11-29
}
snap() { git -C "$O" for-each-ref --format='%(refname) %(objectname)' refs/heads; }

echo "== nothing to release"
reset_to
run; [ "$rc" = 0 ] && has "nothing merged since v0.1.0" && [ "$(creates)" = 0 ] && ok "the tagged commit is deployed: nothing merged, nothing done" || bad "no commits: rc=$rc out=$out"
g commit -q --allow-empty -m "direct"; g push -q origin main
run; [ "$rc" = 0 ] && has "no merged PR among them" && [ "$(creates)" = 0 ] && ok "commits with no merged PR: nothing done" || bad "no PR: rc=$rc out=$out"

echo "== dry run"
reset_to; merge 12 "fix(web): second"; merge 11 "docs: first"; merge 13 "feat: third"
before=$(snap)
run --dry-run
[ "$rc" = 0 ] && has "version: v0.1.1 (patch bump)" && has "Changes since v0.1.0:" && [ "$(creates)" = 0 ] && ok "dry run: v0.1.1 and the notes, no release call" || bad "dry run: rc=$rc out=$out"
exp=$'- docs: first (#11)\n- fix(web): second (#12)\n- feat: third (#13)'
[ "$(grep '^- ' <<< "$out")" = "$exp" ] && ok "the notes are the titles and numbers, in PR order" || bad "notes: $(grep '^- ' <<< "$out")"
[ -z "$(git -C "$O" tag -l 'v0.1.1')" ] && [ "$(snap)" = "$before" ] && ok "dry run: no tag on origin, branches unchanged" || bad "dry run wrote to origin"

echo "== the bump"
reset_to; merge 21 "feat(api)!: drop a verb"; merge 22 "fix: small"
run --dry-run; has "version: v0.2.0 (minor bump)" && has "PR #21 is marked breaking" && ok "type(scope)!: is a minor bump (0.x)" || bad "scope bang: $out"
reset_to; merge 23 "refactor!: rename"
run --dry-run; has "version: v0.2.0 (minor bump)" && ok "type!: is a minor bump" || bad "bang: $out"
reset_to; merge 24 "feat: x BREAKING CHANGE: the flag is gone"
run --dry-run; has "version: v0.2.0 (minor bump)" && ok "BREAKING CHANGE: in a title is a minor bump" || bad "marker: $out"
reset_to; merge 25 "feat: a feature"; merge 26 "chore: tidy"
run --dry-run; has "version: v0.1.1 (patch bump)" && ok "a feature without a mark is a patch (0.x)" || bad "feat: $out"
reset_to; g tag v0.4.7 "$TAGSHA"; merge 27 "fix: later"
run --dry-run; has "version: v0.4.8 (patch bump)" && ok "the bump starts from the newest tag" || bad "newest: $out"
reset_to; g tag v1.0.0 "$TAGSHA"; merge 28 "fix: later"; run --dry-run
[ "$rc" = 2 ] && has "0.x only" && ok "a last tag of 1.0.0: refused (the plan covers 0.x)" || bad "1.0: rc=$rc out=$out"

echo "== the public scan"
HG=$(printf '\xea\xb0\x80')
reset_to
merge 31 "fix: clean one"; merge 32 "fix: see board#1999"; merge 33 "fix: path /home/someone/x"; merge 34 "fix: tell @someone"
merge 35 "fix: ${HG}${HG}"; merge 36 "fix: quillmachine is down"; merge 37 "fix: ghp_abcdefghijklmnopqrstuvwxyz0123456789"; merge 38 "fix!: a breaking one with quill-box-3"
run --dry-run
[ "$rc" = 0 ] && [ "$(grep '^- ' <<< "$out")" = "- fix: clean one (#31)" ] && ok "titles that fail the scan are left out of the notes" || bad "scan notes: $(grep '^- ' <<< "$out")"
n=$(grep -c 'left out of the notes: PR' <<< "$out"); [ "$n" = 7 ] && has "PR #32," && has "(board id)" && has "(korean)" && has "(home path)" && has "(mention)" && has "(token)" && has "(deny list)" && ok "each left-out title is named in the log with its rule" || bad "log lines=$n out=$out"
has "version: v0.2.0 (minor bump)" && ok "a title left out still counts for the version" || bad "version: $out"
! has "someone" && ! has "quillmachine" && ! has "1999" || bad "the log or notes echo a private value"
! has "ghp_" && ok "no left-out text is echoed" || bad "echo: $out"

echo "-- wider secret shapes"
reset_to
SK=$(printf 'sk-ant-%s' "$(printf 'a%.0s' {1..24})"); AK=$(printf 'AKIA%s' "$(printf 'B%.0s' {1..16})"); BR=$(printf 'Bearer %s' "$(printf 'c%.0s' {1..20})"); BL=$(printf 'bEaReR %s' "$(printf 'd%.0s' {1..20})")
merge 71 "fix: clean two"; merge 72 "fix: key $SK"; merge 73 "fix: id $AK"; merge 74 "fix: header $BR"; merge 75 "fix: header $BL"; merge 76 "fix: the Bearer token is short"
run --dry-run
[ "$(grep '^- ' <<< "$out")" = $'- fix: clean two (#71)\n- fix: the Bearer token is short (#76)' ] && ok "an sk-ant key, an AWS key id and a Bearer token (any case) are left out; plain words stay" || bad "wide notes: $(grep '^- ' <<< "$out")"
n=$(grep -c 'PR #7[2345], its title failed the public scan (token)' <<< "$out"); [ "$n" = 4 ] && ok "each is named in the log by rule only" || bad "wide log=$n out=$out"
! has "sk-ant" && ! has "AKIA" && ! has "ccccc" && ! has "ddddd" && ok "none of the matched text is echoed" || bad "wide echo: $out"

echo "== a real run"
reset_to; merge 41 "fix: one"; merge 42 "feat: two"
before=$(snap)
run
[ "$rc" = 0 ] && [ "$(creates)" = 1 ] && has "released v0.1.1" && has "as stackshot-billy[bot]" && ok "one release created, as the bot gh answers for" || bad "real: rc=$rc out=$out creates=$(creates)"
[ "$(cat "$F/target.v0.1.1")" = "$(g rev-parse HEAD)" ] && ok "the target is the deployed commit" || bad "target: $(cat "$F/target.v0.1.1" 2>/dev/null)"
[ "$(cat "$F/notes.v0.1.1")" = $'Changes since v0.1.0:\n\n- fix: one (#41)\n- feat: two (#42)' ] && ok "the release notes are the titles and numbers" || bad "notes: $(cat "$F/notes.v0.1.1")"
[ "$(git -C "$O" rev-parse v0.1.1^{commit})" = "$(g rev-parse HEAD)" ] && ok "the tag is on origin at the deployed commit" || bad "tag missing"
[ "$(snap)" = "$before" ] && ok "origin's main and branches are untouched: the job pushes no commit and no branch" || bad "refs changed: $(snap)"
[ "$(g rev-parse HEAD)" = "$(git -C "$O" rev-parse main)" ] && [ -z "$(g status --porcelain)" ] && ok "the checkout is unchanged (no commit, clean)" || bad "checkout changed: head=$(g rev-parse HEAD) origin=$(git -C "$O" rev-parse main) status=$(g status --porcelain | head -3)"
echo "-- a rerun"
run; [ "$rc" = 0 ] && [ "$(creates)" = 1 ] && has "nothing merged since v0.1.1" && ok "a rerun the same day does nothing" || bad "rerun: rc=$rc out=$out creates=$(creates)"

echo "== one version a day"
echo 2026-11-29T01:00:00Z > "$F/published"   # 10:00 on the 29th, Asia/Seoul
reset_to; echo 2026-11-29T01:00:00Z > "$F/published"; merge 51 "fix: today"
run; [ "$rc" = 0 ] && has "skipped: v0.1.0 was released today" && [ "$(creates)" = 0 ] && ok "the last tag's release is from today: skipped, no write" || bad "same day: rc=$rc out=$out"
run --dry-run; has "version: v0.1.1" && has "a real run now would skip" && ok "a dry run still shows the version and says a real run would skip" || bad "dry same day: $out"
echo 2026-11-28T16:00:00Z > "$F/published"   # 01:00 on the 29th in Seoul: still today
run; has "skipped:" && ok "the day is Asia/Seoul's, not UTC's" || bad "kst: $out"
echo 2026-11-28T14:59:00Z > "$F/published"   # 23:59 on the 28th in Seoul
run; [ "$rc" = 0 ] && [ "$(creates)" = 1 ] && ok "a release from the day before does not block" || bad "yesterday: rc=$rc out=$out"
reset_to; : > "$F/published"; merge 52 "fix: no release page"
run; [ "$rc" = 0 ] && [ "$(creates)" = 1 ] && has "no GitHub Release found for v0.1.0" && ok "a last tag with no release page does not block" || bad "no release: rc=$rc out=$out"

echo "== refusals"
reset_to; merge 61 "fix: x"
GH_TOKEN=x run; [ "$rc" = 2 ] && has "GH_TOKEN" && [ "$(creates)" = 0 ] && ok "a GH_TOKEN in the environment: refused" || bad "token: rc=$rc out=$out"
! has "=x" || bad "the token value is printed"
GITHUB_TOKEN=x run; [ "$rc" = 2 ] && ok "GITHUB_TOKEN: refused too" || bad "gh token: rc=$rc"
GH_TOKEN=x SALA_RELEASE_ALLOW_TOKEN=1 run --dry-run; [ "$rc" = 0 ] && ok "SALA_RELEASE_ALLOW_TOKEN=1 lifts it" || bad "allow: rc=$rc out=$out"
DENY_SAVE=$CLEAN_TEXT_DENY; unset CLEAN_TEXT_DENY
run; [ "$rc" = 2 ] && has "no deny list" && [ "$(creates)" = 0 ] && ok "no deny list on a real run: refused, nothing published" || bad "no deny: rc=$rc out=$out"
run --dry-run; [ "$rc" = 0 ] && has "WARNING: no deny list" && ok "no deny list on a dry run: a warning, exit 0" || bad "no deny dry: rc=$rc out=$out"
mkdir -p "$HOME/.config/salamander"; printf '# a comment\nquillmachine\n' > "$HOME/.config/salamander/clean-text-deny"
run --dry-run; ! has "WARNING" && ok "the owner's deny file is read when the variable is not set" || bad "deny file: $out"
export CLEAN_TEXT_DENY=$DENY_SAVE
rm -rf "$HOME/.config"
g commit -q --allow-empty -m "local only"
run; [ "$rc" = 2 ] && has "is not on origin/main" && [ "$(creates)" = 0 ] && ok "a deployed commit that is not on origin's main: refused" || bad "not on main: rc=$rc out=$out"
reset_to; merge 62 "fix: y"
exec 7>"$SALA_RELEASE_LOCK"; flock -n 7
run; [ "$rc" = 2 ] && has "another run holds" && [ "$(creates)" = 0 ] && ok "a run while another holds the lock: refused" || bad "lock: rc=$rc out=$out"
exec 7>&-
run --bogus; [ "$rc" = 2 ] && ok "an unknown argument: usage, exit 2" || bad "usage: rc=$rc"
run --help; [ "$rc" = 0 ] && has "usage:" && ok "--help exits 0" || bad "help: rc=$rc"

echo "== the tag on the remote"
reset_to; merge 81 "fix: raced"; echo v0.1.1 > "$F/race-tag"
run; [ "$rc" = 2 ] && has "v0.1.1 already exists on origin" && [ "$(creates)" = 0 ] && ok "a next tag that exists on the remote only (not fetched): refused, no release call" || bad "remote tag: rc=$rc out=$out creates=$(creates)"
reset_to; merge 82 "fix: dead remote"
g remote add dead "$T/no-such-origin.git"; g update-ref refs/remotes/dead/main "$(g rev-parse HEAD)"
run --remote dead; [ "$rc" = 2 ] && has "could not list the tags on dead" && [ "$(creates)" = 0 ] && ok "ls-remote failing: refused, never created blind" || bad "dead remote: rc=$rc out=$out creates=$(creates)"
g remote remove dead

echo "== a tag with no release page"
reset_to; g tag v0.1.1 "$TAGSHA"; git -C "$O" tag v0.1.1 "$TAGSHA"; touch "$F/no-release"
run; [ "$rc" = 3 ] && has "WARNING: tag v0.1.1 has no release page" && [ "$(creates)" = 0 ] && ok "the deployed commit's tag has no release: a WARNING line, exit 3, no write" || bad "tag no release: rc=$rc out=$out"
rm -f "$F/no-release"; run; [ "$rc" = 0 ] && has "nothing merged since v0.1.1" && ok "with its release page it is nothing to do" || bad "tag with release: rc=$rc out=$out"

echo "== gh failures"
reset_to; merge 62 "fix: y"
touch "$F/fail-list"; run; [ "$rc" = 1 ] && has "gh pr list failed" && [ "$(creates)" = 0 ] && ok "a failing pr list: exit 1, no release" || bad "list: rc=$rc out=$out"
rm -f "$F/fail-list"; touch "$F/fail-create"; run
[ "$rc" = 1 ] && has "gh release create v0.1.1 failed" && [ -z "$(git -C "$O" tag -l v0.1.1)" ] && ok "a failing release create: exit 1, no tag" || bad "create: rc=$rc out=$out"

echo "== no temp left"
[ -z "$(ls -A "$TMPDIR" | grep -v '^release-daily.lock$')" ] && ok "the job removes its temp folder" || bad "left in TMPDIR: $(ls -A "$TMPDIR")"

echo "release-daily: $([ "${fail:-0}" = 0 ] && echo pass || echo FAIL)"
exit "${fail:-0}"
