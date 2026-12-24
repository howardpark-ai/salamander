#!/usr/bin/env bash
# tests/regenpr.sh: the regeneration pull request (.github/scripts/regen-pr.sh, run after a release's deploy; CONTRIBUTING.md, *Generated files*).
# Everything runs in a locked temporary folder against a local bare repository standing for the remote, a stub `gh` on PATH that answers from files and logs
# every call, and the generator stubbed (REGEN_CMD) except in case 9; no network, nothing of this checkout is written. Who runs it: .github/scripts/after-release.sh
# (tests/afterrelease.sh); the release.legacy.sh side (the hook is best effort, detached, never changes the result) is in tests/release-legacy.sh.
#   1. a listed file differs: ONE branch bot/regen-<short sha>, ONE `gh pr create` (title, body headings, ends `Release: auto`), one commit holding only the changed
#      listed paths by the neutral identity, pushed plainly (a git shim records the push: no --force, no +refspec), the main branch untouched, no worktree or temp folder left
#   2. no difference: no branch, no pull request, exit 0
#   3. the generator also touches a path outside the list (or fails): exit 1, nothing committed or pushed, no pull request
#   4. an open regen pull request is not duplicated (younger than the stale age: skipped, nothing pushed); an older one is closed and replaced by a new one
#   5. a regen branch whose pull request is closed or merged is deleted; an open one's branch and a branch with no pull request at all stay
#   6. never a loop: once the regen commit is on main a second run finds no difference
#   7. a branch of this name with no pull request is reused when it holds the same tree, refused when it does not
#   8. the pull request call fails: exit 1, the pushed branch stays for the next run, and the line carries gh's error on one line with no token; when a pull
#      request for the branch is open all the same (another run made it first), the run counts it as opened
#   9. the push is refused (the pre-push scan gate can refuse after a long wait): tried up to 3 times in all, a pause between (REGEN_PUSH_PAUSE, 0 here); the first
#      refused and the second taken gives the pull request; a refusal after which the branch is on the remote with the same tree is reused, not pushed again; all 3
#      refused: exit 1, the one `skipped: the push of <branch> was refused` line, the gate's last lines on stderr before it, no pull request; never forced
#  10. the real generator: the pushed branch passes the single-writer check as the regen pull request, and not under another branch name
# Usage: bash tests/regenpr.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d) || exit 1
exec 9>"$T/.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
trap 'rm -rf "$T"' EXIT
export HOME=$T/home; mkdir -p "$HOME" "$T/tmp"
export TMPDIR=$T/tmp
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@example.invalid GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@example.invalid
SUBJECT="chore: regenerate the generated files"
NEUTRAL_EMAIL="noreply@example.invalid"
SCRIPT=${REGEN_PR_SCRIPT:-$ROOT/.github/scripts/regen-pr.sh}   # a no-op script stands in to show the cases fail without the real one

# a git shim ahead of the real git: it appends the arguments of every push to $T/pushes and runs the real one
REALGIT=$(command -v git)
mkdir -p "$T/bin"
cat > "$T/bin/git" <<EOF
#!/usr/bin/env bash
case "\$*" in *" push "*|"push "*) echo "\$*" >> "$T/pushes"
    case "\$*" in *HEAD:refs/heads/bot/regen-*)
        # \$T/pushrefuse = how many pushes to refuse; \$T/pushland: the first refused one still lands on the remote (a gate that answers late)
        n=\$(cat "$T/pushrefuse" 2>/dev/null || echo 0)
        if [ "\$n" -gt 0 ]; then echo \$((n - 1)) > "$T/pushrefuse"
            [ -e "$T/pushland" ] && { rm -f "$T/pushland"; "$REALGIT" "\$@" >/dev/null 2>&1; }
            echo "scan gate: the scan lane is busy, run again" >&2; echo "scan gate: refused (line two)" >&2; exit 1
        fi ;; esac ;; esac
exec "$REALGIT" "\$@"
EOF
# the stub gh: `pr list` answers $T/prs.json (what the test put there; a row is into main and from this repository unless it says otherwise), filtered by
# --head, --base and --state open, newest first, cut to --limit (30) and the --json fields, `pr create` and
# `pr close` are logged ($T/ghcalls) and answered. $T/createfail makes `pr create` fail with that file's text on stderr; $T/createrace is the prs.json
# that is there once it has failed (another run's pull request)
cat > "$T/bin/gh" <<'EOF'
#!/usr/bin/env bash
echo "gh $*" >> "$T/ghcalls"
case "$1 $2" in
    "pr list")   python3 - "$T/prs.json" "$@" <<'PY'
import json, sys
path, args = sys.argv[1], sys.argv[2:]
opt = lambda name: args[args.index(name) + 1] if name in args else None
rows = [dict({"baseRefName": "main", "isCrossRepository": False}, **r) for r in json.load(open(path))]
rows = [r for r in rows if opt("--head") in (None, r["headRefName"]) and opt("--base") in (None, r["baseRefName"]) and (opt("--state") != "open" or r["state"] == "OPEN")]
rows = sorted(rows, key=lambda r: r["createdAt"], reverse=True)[:int(opt("--limit") or 30)]   # as gh: newest first, at most --limit
print(json.dumps([{k: r[k] for k in opt("--json").split(",")} for r in rows]))   # as gh: the asked fields only
PY
        ;;
    "pr create") if [ -e "$T/createfail" ]; then
                     [ -e "$T/createrace" ] && cp "$T/createrace" "$T/prs.json"
                     cat "$T/createfail" >&2; exit 1
                 fi
                 while [ $# -gt 0 ]; do [ "$1" = --body-file ] && cp "$2" "$T/lastbody"; shift; done
                 echo "https://github.com/o/r/pull/77" ;;
    "pr close")  : ;;
    *)           echo "unexpected gh $*" >> "$T/ghbad"; exit 1 ;;
esac
EOF
chmod +x "$T/bin/git" "$T/bin/gh"
export PATH="$T/bin:$PATH" T
export REGEN_REPO=o/r REGEN_PUSH_PAUSE=0

# the stub generator: docs/subcommands.md = the parts one after the other; web/README.md likewise; tests/help-snapshots/ holds one file per part
cat > "$T/stub.sh" <<'EOF'
#!/usr/bin/env bash
echo run >> "$STUB_RUNS"
cat docs/subcommands/*.md > docs/subcommands.md
cat web/readme/*.md > web/README.md
mkdir -p tests/help-snapshots
for f in docs/subcommands/*.md; do cp "$f" "tests/help-snapshots/$(basename "$f" .md).txt"; done
[ -n "${STUB_STRAY:-}" ] && echo stray > "$STUB_STRAY"
[ -n "${STUB_FAIL:-}" ] && exit 3
true
EOF
export REGEN_CMD="bash $T/stub.sh" STUB_RUNS=$T/runs
LISTTEXT=$'# the list\ndocs/subcommands.md\nweb/README.md\ntests/help-snapshot.txt\ntests/help-snapshots\n'

# a fixture: a bare repo "remote.git" with main, and a work clone "w" where the script lives and runs
mkfx() {  # <name>: $F = the fixture dir; main holds a part whose generated files are stale ($1 = stale) or current
    F=$T/$1; rm -rf "$F"; mkdir -p "$F"
    git init -q --bare -b main "$F/remote.git"
    git clone -q "$F/remote.git" "$F/w" 2>/dev/null
    ( cd "$F/w" || exit 1
      git checkout -q -b main
      mkdir -p .github/scripts docs/subcommands web/readme tests/help-snapshots
      printf '%s' "$LISTTEXT" > .github/single-writer-files
      cp "$SCRIPT" .github/scripts/regen-pr.sh 2>/dev/null
      cp "$ROOT/.github/scripts/bot-pr.sh" .github/scripts/
      printf 'row one\n' > docs/subcommands/010-one.md; printf 'readme one\n' > web/readme/010-one.md
      bash "$T/stub.sh"; : > "$T/runs"
      git add -A; git commit -q -m "fixture: parts and their generated files"; git push -q origin main 2>/dev/null )
    stale() { ( cd "$F/w" && printf 'row two\n' > docs/subcommands/020-two.md && git add -A && git commit -q -m "a part without its generated files" && git push -q origin main 2>/dev/null ); : > "$T/pushes"; }   # the fixture's own push is not the job's
    : > "$T/runs"; : > "$T/pushes"; : > "$T/ghcalls"; rm -f "$T/ghbad" "$T/createfail" "$T/createrace" "$T/lastbody" "$T/pushrefuse" "$T/pushland"; echo '[]' > "$T/prs.json"
}
main_tip() { git -C "$F/remote.git" rev-parse main; }
branches() { git -C "$F/remote.git" for-each-ref --format='%(refname:short)' 'refs/heads/bot/regen-*' | tr '\n' ' '; }
creates() { grep -c '^gh pr create' "$T/ghcalls" || true; }
job() { ( cd "$F/w" && bash .github/scripts/regen-pr.sh origin 2>&1 ); }   # sets $?: use `out=$(job); rc=$?`
prs() {  # <number> <state> <hours old> <branch>… → prs.json, one regen pull request per quadruple
    local json="" n s h b now; now=$(date +%s)
    while [ $# -ge 4 ]; do n=$1 s=$2 h=$3 b=$4; shift 4
        json="$json${json:+,}{\"number\":$n,\"state\":\"$s\",\"headRefName\":\"$b\",\"createdAt\":\"$(date -u -d "@$((now - h * 3600))" +%FT%TZ)\"}"
    done; echo "[$json]" > "$T/prs.json"
}
foreign() {  # <file> <number> <hours old> <branch> <extra json fields> → an open pull request that is not this script's (a fork's, or into another base)
    echo "[{\"number\":$2,\"state\":\"OPEN\",\"headRefName\":\"$4\",\"createdAt\":\"$(date -u -d "@$(($(date +%s) - $3 * 3600))" +%FT%TZ)\",$5}]" > "$1"
}
FORK='"isCrossRepository":true' OTHERBASE='"baseRefName":"release"'
leftovers() { { git -C "$F/w" worktree list | tail -n +2; ls -A "$T/tmp"; } | tr '\n' ' '; }

echo "== 1. a listed file differs: one branch, one pull request"
mkfx c1; stale
main_before=$(main_tip); short=$(git -C "$F/remote.git" rev-parse --short "$main_before")
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && ok "exit 0 and the one line 'regen: opened PR #77'" || bad "rc=$rc $out"
[ "$(branches)" = "bot/regen-$short " ] && ok "one branch, bot/regen-<short sha of main> (bot/regen-$short)" || bad "branches: $(branches)"
[ "$(creates)" = 1 ] && grep -q -- "--head bot/regen-$short" "$T/ghcalls" && grep -q -- "--base main" "$T/ghcalls" && grep -qF -- "--title $SUBJECT" "$T/ghcalls" && ok "one gh pr create: head, base main, the title '$SUBJECT'" || bad "gh calls: $(cat "$T/ghcalls")"
[ "$(main_tip)" = "$main_before" ] && ok "main is untouched (the change goes by the pull request)" || bad "main moved"
body=$(cat "$T/lastbody" 2>/dev/null)
[ "$(printf '%s\n' "$body" | grep '^## ' | tr '\n' '|')" = "## Why|## What changed|## Scope|## Verification|" ] && [ "$(printf '%s\n' "$body" | tail -1)" = "Release: auto" ] && [ "$(printf '%s\n' "$body" | wc -l)" -le 40 ] \
    && ok "the body has Why, What changed, Scope, Verification, at most 40 lines, and ends 'Release: auto'" || bad "body: $body"
has "$body" '`docs/subcommands.md`' && has "$body" 'tests/help-snapshots/020-two.txt' && ok "the body lists the changed files" || bad "body lists: $body"
tip=$(git -C "$F/remote.git" rev-parse "bot/regen-$short")
[ "$(git -C "$F/remote.git" log -1 --format=%s "$tip")" = "$SUBJECT" ] && [ "$(git -C "$F/remote.git" rev-parse "$tip^")" = "$main_before" ] && ok "one commit '$SUBJECT' directly on main's tip" || bad "commit: $(git -C "$F/remote.git" log -2 --format=%s "$tip" | tr '\n' '|')"
[ "$(git -C "$F/remote.git" log -1 --format='%an <%ae>|%cn <%ce>' "$tip")" = "salamander contributors <$NEUTRAL_EMAIL>|salamander contributors <$NEUTRAL_EMAIL>" ] && ok "author and committer are the neutral identity" || bad "identity: $(git -C "$F/remote.git" log -1 --format='%an <%ae>|%cn <%ce>' "$tip")"
files=$(git -C "$F/remote.git" diff-tree --no-commit-id --name-only -r "$tip" | sort | tr '\n' ' ')
[ "$files" = "docs/subcommands.md tests/help-snapshots/020-two.txt " ] && ok "it holds the two changed generated paths only ($files)" || bad "files: $files"
pushes=$(cat "$T/pushes")
[ "$(wc -l < "$T/pushes" | tr -d ' ')" = 1 ] && ! has "$pushes" force && ! has "$pushes" " -f" && ! has "$pushes" "+" && has "$pushes" "HEAD:refs/heads/bot/regen-$short" && ok "one plain push ($pushes)" || bad "pushes: $pushes"
[ -z "$(git -C "$F/w" status --porcelain)" ] && [ -z "$(leftovers)" ] && ok "the checkout is clean and no worktree or temporary folder is left" || bad "left: $(git -C "$F/w" status --porcelain) / $(leftovers)"

echo "== 2. no difference: nothing"
mkfx c2
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: nothing to regenerate" && [ -z "$(branches)" ] && [ "$(creates)" = 0 ] && [ ! -s "$T/pushes" ] && ok "exit 0, 'nothing to regenerate', no branch, no pull request, no push" || bad "rc=$rc branches=$(branches) calls=$(cat "$T/ghcalls") $out"
[ -z "$(leftovers)" ] && ok "no worktree or temporary folder is left" || bad "left: $(leftovers)"

echo "== 3. a path outside the list, a failing generator: refused"
mkfx c3; stale
out=$(STUB_STRAY=docs/not-listed.md job); rc=$?
[ "$rc" != 0 ] && has "$out" "docs/not-listed.md" && has "$out" "nothing was committed" && [ -z "$(branches)" ] && [ "$(creates)" = 0 ] && [ ! -s "$T/pushes" ] && ok "exit $rc, the stray path named, nothing pushed, no pull request, though listed files differed too" || bad "rc=$rc branches=$(branches) $out"
out=$(STUB_STRAY=tests/help-snapshots-x job); rc=$?
[ "$rc" != 0 ] && has "$out" "tests/help-snapshots-x" && ok "a sibling of a listed folder is outside the list" || bad "rc=$rc $out"
out=$(STUB_FAIL=1 job); rc=$?
[ "$rc" != 0 ] && has "$out" "generator failed" && [ -z "$(branches)" ] && [ "$(creates)" = 0 ] && ok "a failing generator: non-zero, nothing pushed" || bad "rc=$rc $out"
[ -z "$(leftovers)" ] && ok "no worktree or temporary folder is left" || bad "left: $(leftovers)"

echo "== 4. an open regen pull request is not duplicated"
mkfx c4; stale
prs 61 OPEN 1 bot/regen-abc1234
git -C "$F/remote.git" branch bot/regen-abc1234 main
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: skipped: PR #61" && [ "$(creates)" = 0 ] && [ ! -s "$T/pushes" ] && [ "$(branches)" = "bot/regen-abc1234 " ] && [ "$(wc -l < "$T/runs" | tr -d ' ')" = 0 ] \
    && ok "an open one 1 hour old: exit 0, 'skipped: PR #61', no pull request, no push, the generator not even run" || bad "rc=$rc branches=$(branches) calls=$(cat "$T/ghcalls") $out"
prs 61 OPEN 9 bot/regen-abc1234
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && grep -q '^gh pr close 61 .*--delete-branch' "$T/ghcalls" && [ "$(creates)" = 1 ] \
    && ok "one open 9 hours old (past the stale age of 6) is closed with its branch and replaced by one new pull request" || bad "rc=$rc calls=$(cat "$T/ghcalls") $out"

for kind in "$FORK" "$OTHERBASE"; do
    for hours in 1 9; do
        mkfx c4f; stale
        foreign "$T/prs.json" 62 "$hours" bot/regen-abc1234 "$kind"
        out=$(job); rc=$?
        [ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && ! grep -q '^gh pr close' "$T/ghcalls" \
            && ok "an open one that is not ours ($kind, $hours h) neither blocks nor is closed" || bad "rc=$rc calls=$(cat "$T/ghcalls") $out"
    done
done

echo "== 5. a regen branch whose pull request is closed or merged is deleted"
mkfx c5; stale
for b in bot/regen-aaa1111 bot/regen-bbb2222 bot/regen-ccc3333 bot/regen-ddd4444; do git -C "$F/remote.git" branch "$b" main; done
prs 51 CLOSED 80 bot/regen-aaa1111  52 MERGED 70 bot/regen-bbb2222  53 OPEN 1 bot/regen-ccc3333
out=$(job); rc=$?
[ "$(branches)" = "bot/regen-ccc3333 bot/regen-ddd4444 " ] && ok "the closed and the merged one's branches are gone; the open one's and the one with no pull request stay ($(branches))" || bad "branches: $(branches) rc=$rc $out"
mkfx c5b
for b in bot/regen-aaa1111; do git -C "$F/remote.git" branch "$b" main; done
prs 51 CLOSED 80 bot/regen-aaa1111
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "nothing to regenerate" && [ -z "$(branches)" ] && ok "the clean-up also runs when there is nothing to regenerate" || bad "rc=$rc branches=$(branches) $out"

echo "== 5b. more pull requests since than one listing holds: the open one is still seen, the closed one's branch still goes"
crowd() {  # 250 closed pull requests of other branches, all newer than the rows of prs.json
    python3 - "$T/prs.json" <<'PY'
import json, sys, datetime
rows = json.load(open(sys.argv[1]))
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
rows += [{"number": 1000 + i, "state": "CLOSED", "headRefName": f"other/{i}", "createdAt": now} for i in range(250)]
json.dump(rows, open(sys.argv[1], "w"))
PY
}
mkfx c5c; stale
git -C "$F/remote.git" branch bot/regen-aaa1111 main; git -C "$F/remote.git" branch bot/regen-ccc3333 main
prs 51 CLOSED 80 bot/regen-aaa1111  53 OPEN 1 bot/regen-ccc3333; crowd
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "skipped: PR #53" && [ "$(creates)" = 0 ] && ok "the old open one is found: none is doubled" || bad "rc=$rc $out"
[ "$(branches)" = "bot/regen-ccc3333 " ] && ok "(and the old closed one's branch is deleted)" || bad "branches: $(branches)"

echo "== 6. never a loop: the regen commit on main finds no difference"
mkfx c6; stale
out=$(job); rc=$?
short=$(git -C "$F/remote.git" rev-parse --short main)
git -C "$F/remote.git" update-ref refs/heads/main "$(git -C "$F/remote.git" rev-parse bot/regen-$short)"   # the queue merged it
prs 77 MERGED 1 "bot/regen-$short"
: > "$T/ghcalls"; : > "$T/runs"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "nothing to regenerate" && [ "$(creates)" = 0 ] && ok "the second run, on main with the regen commit: nothing to regenerate, no pull request" || bad "rc=$rc $out"
[ -z "$(branches)" ] && ok "(and the merged regen branch is deleted)" || bad "branches: $(branches)"

echo "== 7. a branch of this name with no pull request"
mkfx c7; stale
short=$(git -C "$F/remote.git" rev-parse --short main)
out=$(job); rc=$?; : > "$T/ghcalls"; : > "$T/pushes"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && [ "$(creates)" = 1 ] && [ ! -s "$T/pushes" ] && ok "the same tree: the pull request is opened for the branch that is there, nothing pushed" || bad "rc=$rc pushes=$(cat "$T/pushes") $out"
mkfx c7b; stale
short=$(git -C "$F/remote.git" rev-parse --short main)
git -C "$F/remote.git" branch "bot/regen-$short" main   # holds main's tree, not the regenerated one
out=$(job); rc=$?
[ "$rc" != 0 ] && has "$out" "other content" && [ "$(creates)" = 0 ] && ok "other content: refused, no pull request" || bad "rc=$rc $out"

echo "== 8. the pull request call fails"
mkfx c8; stale
short=$(git -C "$F/remote.git" rev-parse --short main)
token="ghs_$(printf 'a%.0s' {1..36})"   # made here, so no token shape is in this file
printf 'gh-as-bot: no pr ref added: a warning of the wrapper\nHTTP 502: Bad Gateway\nsent with %s\n' "$token" > "$T/createfail"
prs 52 MERGED 1 "bot/regen-$short"; cp "$T/prs.json" "$T/createrace"   # a pull request of this branch that is not open is no success
out=$(job); rc=$?
[ "$rc" != 0 ] && has "$out" "gh pr create failed" && [ "$(branches)" = "bot/regen-$short " ] && ok "non-zero, the line says so, the pushed branch stays for the next run" || bad "rc=$rc branches=$(branches) $out"
[ "$(printf '%s\n' "$out" | wc -l)" = 1 ] && has "$out" "HTTP 502: Bad Gateway sent with" && ! has "$out" "$token" && ! has "$out" "a warning of the wrapper" \
    && ok "the one line carries gh's error, with no token and no wrapper warning" || bad "line: $out"
mkfx c8b; stale
short=$(git -C "$F/remote.git" rev-parse --short main)
printf 'a pull request for branch "bot/regen-%s" into branch "main" already exists:\nhttps://github.com/o/r/pull/88\n' "$short" > "$T/createfail"
prs 88 OPEN 0 "bot/regen-$short"; cp "$T/prs.json" "$T/createrace"; echo '[]' > "$T/prs.json"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: opened PR #88" && has "$out" "already exists" && [ "$(creates)" = 1 ] \
    && ok "it fails but the branch has an open pull request: exit 0, 'opened PR #88', gh's text kept" || bad "rc=$rc $out"
for kind in "$FORK" "$OTHERBASE"; do
    mkfx c8c; stale
    short=$(git -C "$F/remote.git" rev-parse --short main)
    echo "HTTP 502: Bad Gateway" > "$T/createfail"
    foreign "$T/createrace" 89 0 "bot/regen-$short" "$kind"
    out=$(job); rc=$?
    [ "$rc" = 1 ] && has "$out" "gh pr create failed" && ! has "$out" "opened PR" && ok "it fails and the only open pull request of that branch name is not ours ($kind): a failure" || bad "rc=$rc $out"
done
mkfx c8d; stale
dotted="ghs_$(printf 'a%.0s' {1..20}).$(printf 'b%.0s' {1..20})-$(printf 'c%.0s' {1..20})"
bare="$(printf 'd%.0s' {1..20}).$(printf 'e%.0s' {1..20})"
printf 'sent %s and Bearer %s end\n' "$dotted" "$bare" > "$T/createfail"
out=$(job); rc=$?
has "$out" "sent *** and Bearer *** end" && ok "a dotted token and a bare Bearer value are masked whole" || bad "line: $out"
[ -z "$(leftovers)" ] && ok "no worktree or temporary folder is left" || bad "left: $(leftovers)"

echo "== 9. the push is refused: tried 3 times in all"
mkfx c10; stale
echo 1 > "$T/pushrefuse"
out=$(job); rc=$?
short=$(git -C "$F/remote.git" rev-parse --short main)
[ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && [ "$(creates)" = 1 ] && [ "$(wc -l < "$T/pushes" | tr -d ' ')" = 2 ] && [ "$(branches)" = "bot/regen-$short " ] \
    && ok "the first push refused, the second taken: one pull request, two pushes" || bad "rc=$rc pushes=$(cat "$T/pushes") $out"
! has "$(cat "$T/pushes")" force && ! has "$(cat "$T/pushes")" " -f" && ! has "$(cat "$T/pushes")" " +" && ok "never forced" || bad "pushes: $(cat "$T/pushes")"
mkfx c10b; stale
echo 1 > "$T/pushrefuse"; : > "$T/pushland"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && [ "$(creates)" = 1 ] && [ "$(wc -l < "$T/pushes" | tr -d ' ')" = 1 ] \
    && ok "a refusal after which the branch is on the remote with the same tree: reused, not pushed again" || bad "rc=$rc pushes=$(cat "$T/pushes") $out"
mkfx c10c; stale
echo 3 > "$T/pushrefuse"
out=$(job); rc=$?
short=$(git -C "$F/remote.git" rev-parse --short main)
[ "$rc" = 1 ] && [ "$(printf '%s\n' "$out" | grep -c 'regen: skipped')" = 1 ] && has "$out" "skipped: the push of bot/regen-$short was refused" && [ "$(wc -l < "$T/pushes" | tr -d ' ')" = 3 ] && [ "$(creates)" = 0 ] && [ -z "$(branches)" ] \
    && ok "all 3 refused: exit 1, the one skipped line, 3 pushes, no branch, no pull request" || bad "rc=$rc pushes=$(cat "$T/pushes") $out"
has "$out" "the scan lane is busy" && has "$out" "line two" && ok "the gate's text is kept in the output" || bad "gate text lost: $out"
[ -z "$(leftovers)" ] && ok "no worktree or temporary folder is left" || bad "left: $(leftovers)"

echo "== 10. the real generator: the pushed branch passes the single-writer check as the regen pull request"
mkfx c9
W=$F/w
( cd "$W" || exit 1
  git rm -q -r -f docs web tests .github/single-writer-files >/dev/null
  mkdir -p .github tests docs web
  cp "$ROOT/.github/single-writer-files" .github/; cp -r "$ROOT/.github/scripts" .github/
  cp "$SCRIPT" .github/scripts/regen-pr.sh 2>/dev/null
  cp -r "$ROOT/bin" "$ROOT/lib" .
  # the parts and generated files come from git, not from this checkout's files: the suite map keeps part files off a suite line (they are `none` files)
  git -C "$ROOT" archive HEAD tests/help-snapshot.sh tests/help-snapshot.txt tests/help-snapshots docs/subcommands docs/subcommands.md web/readme web/README.md | tar -x
  # a tree under test may carry stale generated files (a pull request no longer commits them): make the baseline current for its parts
  bash .github/scripts/regen-generated.sh >"$F/regen-baseline.log" 2>&1 || { echo "baseline regen failed:"; cat "$F/regen-baseline.log"; }
  git add -A; git commit -q -m "copy of the files involved"; git push -q origin main 2>/dev/null
  printf '\nA line added to the first readme part for this test.\n' >> "web/readme/$(cd web/readme && LC_ALL=C ls *.md | head -1)"
  git add -A; git commit -q -m "a part edited, the generated file left for the job"; git push -q origin main 2>/dev/null )
unset REGEN_CMD
out=$(job); rc=$?
short=$(git -C "$F/remote.git" rev-parse --short main)
[ "$rc" = 0 ] && has "$out" "regen: opened PR #77" && ok "exit 0, opened" || bad "rc=$rc $out"
[ "$(git -C "$F/remote.git" diff-tree --no-commit-id --name-only -r "bot/regen-$short")" = "web/README.md" ] && ok "the commit holds web/README.md only (the one file that part makes)" || bad "files: $(git -C "$F/remote.git" diff-tree --no-commit-id --name-only -r "bot/regen-$short" | tr '\n' ' ')"
git clone -q -b "bot/regen-$short" "$F/remote.git" "$F/v" 2>/dev/null
out=$(cd "$F/v" && SW_HEAD_REF="bot/regen-$short" SW_FORK=false bash .github/scripts/single-writer.sh origin/main HEAD 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "single-writer: ok" && ok "single-writer.sh lets the regen branch through as the regen pull request" || bad "single-writer: rc=$rc $out"
out=$(cd "$F/v" && SW_HEAD_REF="feature" SW_FORK=false bash .github/scripts/single-writer.sh origin/main HEAD 2>&1); rc=$?
[ "$rc" = 1 ] && has "$out" "web/README.md" && ok "the same commit on any other branch name is refused" || bad "single-writer other branch: rc=$rc $out"
# and the same tree as a pull request merged: main with the commit, a second run finds nothing
git -C "$F/remote.git" update-ref refs/heads/main "$(git -C "$F/remote.git" rev-parse "bot/regen-$short")"
: > "$T/ghcalls"; prs 77 MERGED 1 "bot/regen-$short"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "nothing to regenerate" && [ "$(creates)" = 0 ] && ok "with it merged, a second run (the release of the regen PR itself) opens nothing" || bad "second run: rc=$rc $out"

[ -e "$T/ghbad" ] && bad "an unexpected gh call: $(cat "$T/ghbad")"
[ "$fail" = 0 ] && echo "regenpr: pass" || echo "regenpr: FAIL"
exit "$fail"
