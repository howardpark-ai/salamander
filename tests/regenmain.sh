#!/usr/bin/env bash
# tests/regenmain.sh: the post-merge regeneration (.github/scripts/regen-main.sh, run by .github/workflows/regen-main.yml; CONTRIBUTING.md,
# *Generated files*). Everything runs in a locked temporary folder against a local bare repository standing for the remote, with the generator
# stubbed (REGEN_CMD) except in case 7; no network, nothing of this checkout is written.
#   1. a listed file that differs: exactly one commit "chore: regenerate the generated files" with only the listed paths (a folder entry by prefix), the neutral
#      identity as author and committer, pushed with a plain push (a git shim records the arguments: no --force, no +refspec); the remote moved by that one commit
#   2. no difference: no commit, the remote untouched, exit 0
#   3. the tip is the job's own commit: skipped, the generator not even run
#   4. the push is refused once (main moves while the generator runs): it fetches, regenerates on the new tip, and the one commit lands on top of it
#   5. refused three times: exit 1, a message, the remote holds only what the others pushed, no commit of this job on it
#   6. the generator also touches a path outside the list: exit 1, the path named, nothing committed or pushed; a failing generator likewise
#   7. the real generator on a copy of the files involved: a part edited, the commit lands, and the single-writer check passes on the result
# Usage: bash tests/regenmain.sh
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d) || exit 1
exec 9>"$T/.lock"; flock 9   # the folder is in use while this runs (systemd-tmpfiles ageing honors the lock)
trap 'rm -rf "$T"' EXIT
export HOME=$T/home; mkdir -p "$HOME"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_AUTHOR_NAME=fixture GIT_AUTHOR_EMAIL=fixture@example.invalid GIT_COMMITTER_NAME=fixture GIT_COMMITTER_EMAIL=fixture@example.invalid
SUBJECT="chore: regenerate the generated files"
NEUTRAL_EMAIL="noreply@example.invalid"

# a git shim ahead of the real git on PATH: it appends the arguments of every push of the job (`HEAD:refs/...`) to $T/pushes and runs the real one
REALGIT=$(command -v git)
mkdir -p "$T/shim"
cat > "$T/shim/git" <<EOF
#!/usr/bin/env bash
case "\$*" in *HEAD:refs/*) echo "\$*" >> "$T/pushes" ;; esac
exec "$REALGIT" "\$@"
EOF
chmod +x "$T/shim/git"
export PATH="$T/shim:$PATH"

# the stub generator: docs/subcommands.md = the parts one after the other; web/README.md likewise; tests/help-snapshots/ holds one file per part
cat > "$T/stub.sh" <<'EOF'
#!/usr/bin/env bash
# runs in the clone's root (regen-main.sh cd's there)
echo run >> "$STUB_RUNS"
cat docs/subcommands/*.md > docs/subcommands.md
cat web/readme/*.md > web/README.md
mkdir -p tests/help-snapshots
for f in docs/subcommands/*.md; do cp "$f" "tests/help-snapshots/$(basename "$f" .md).txt"; done
[ -n "${STUB_STRAY:-}" ] && echo stray > "$STUB_STRAY"
[ -n "${STUB_RACE:-}" ] && bash "$STUB_RACE"   # a push of someone else to the remote, while the generator runs
[ -n "${STUB_FAIL:-}" ] && exit 3
true
EOF
export REGEN_CMD="bash $T/stub.sh" STUB_RUNS=$T/runs
LISTTEXT=$'# the list\ndocs/subcommands.md\nweb/README.md\ntests/help-snapshot.txt\ntests/help-snapshots\n'

# a fixture: a bare repo "remote.git" with main, a work clone "w" (where the script lives and runs), another clone "o" (someone else)
mkfx() {  # <name>: $F = the fixture dir
    F=$T/$1; rm -rf "$F"; mkdir -p "$F"
    git init -q --bare -b main "$F/remote.git"
    git -C "$F/remote.git" config receive.denyNonFastForwards true
    git clone -q "$F/remote.git" "$F/w" 2>/dev/null
    ( cd "$F/w" || exit 1
      git checkout -q -b main
      mkdir -p .github/scripts docs/subcommands web/readme tests/help-snapshots
      printf '%s' "$LISTTEXT" > .github/single-writer-files
      cp "$ROOT/.github/scripts/regen-main.sh" .github/scripts/
      printf 'row one\n' > docs/subcommands/010-one.md; printf 'readme one\n' > web/readme/010-one.md
      bash "$T/stub.sh"; : > "$T/runs"
      git add -A; git commit -q -m "fixture: parts and their generated files"; git push -q origin main 2>/dev/null )
    git clone -q "$F/remote.git" "$F/o" 2>/dev/null
    : > "$T/runs"; : > "$T/pushes"
}
remote_tip() { git -C "$F/remote.git" rev-parse main; }
remote_count() { git -C "$F/remote.git" rev-list --count main; }
runs() { wc -l < "$T/runs" | tr -d ' '; }
job() { ( cd "$F/w" && bash .github/scripts/regen-main.sh origin main 2>&1 ); }   # sets $?: use `out=$(job); rc=$?`
# someone else lands a commit on main: a part edited in $F/o and pushed (the remote tip moves)
other_push() { ( cd "$F/o" && git pull -q origin main 2>/dev/null; printf 'row %s\n' "$RANDOM$RANDOM" >> docs/subcommands/010-one.md
                 git add -A; git commit -q -m "other: edit a part"; git push -q origin main 2>/dev/null ); }
cat > "$T/race.sh" <<'EOF'
cd "$RACE_CLONE" && git pull -q origin main 2>/dev/null; printf 'row %s\n' "$RANDOM$RANDOM" >> docs/subcommands/010-one.md
git add -A; git commit -q -m "other: edit a part"; git push -q origin main 2>/dev/null
EOF

echo "== 1. a listed file differs: one commit, the neutral identity, a plain push"
mkfx c1
printf 'row two\n' > "$F/w/docs/subcommands/020-two.md"   # a part edited and the generated files left stale
( cd "$F/w" && git add -A && git commit -q -m "stale: a part without its generated files" && git push -q origin main 2>/dev/null ); : > "$T/pushes"
before=$(remote_tip); n0=$(remote_count)
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "pushed" && ok "exit 0 and it says it pushed" || bad "rc=$rc $out"
[ "$(remote_count)" = $((n0 + 1)) ] && ok "the remote moved by exactly one commit" || bad "the remote moved by $(( $(remote_count) - n0 )) commits"
tip=$(remote_tip)
[ "$(git -C "$F/remote.git" log -1 --format=%s "$tip")" = "$SUBJECT" ] && ok "its subject is '$SUBJECT'" || bad "subject: $(git -C "$F/remote.git" log -1 --format=%s "$tip")"
[ "$(git -C "$F/remote.git" log -1 --format='%an <%ae>|%cn <%ce>' "$tip")" = "salamander contributors <$NEUTRAL_EMAIL>|salamander contributors <$NEUTRAL_EMAIL>" ] \
    && ok "author and committer are the neutral identity" || bad "identity: $(git -C "$F/remote.git" log -1 --format='%an <%ae>|%cn <%ce>' "$tip")"
[ "$(git -C "$F/remote.git" rev-parse "$tip^")" = "$before" ] && ok "it sits directly on the old tip" || bad "its parent is not the old tip"
files=$(git -C "$F/remote.git" diff-tree --no-commit-id --name-only -r "$tip" | sort | tr '\n' ' ')
[ "$files" = "docs/subcommands.md tests/help-snapshots/020-two.txt " ] && ok "it holds the two changed generated paths only (a folder entry by prefix; web/README.md did not change) ($files)" || bad "files: $files"
[ "$(git -C "$F/remote.git" show "$tip:docs/subcommands.md" | tail -1)" = "row two" ] && ok "docs/subcommands.md holds the new part's text" || bad "docs/subcommands.md was not regenerated"
pushes=$(cat "$T/pushes")
[ "$(wc -l < "$T/pushes" | tr -d ' ')" = 1 ] && ! has "$pushes" "force" && ! has "$pushes" " -f" && ! has "$pushes" "+" && has "$pushes" "HEAD:refs/heads/main" \
    && ok "one plain push ($pushes)" || bad "pushes: $pushes"
[ -z "$(git -C "$F/w" status --porcelain)" ] && ok "the checkout is clean after it" || bad "dirty after: $(git -C "$F/w" status --porcelain)"

echo "== 2. no difference: no commit"
mkfx c2
before=$(remote_tip)
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "no commit" && ok "exit 0, it says there is nothing to commit" || bad "rc=$rc $out"
[ "$(remote_tip)" = "$before" ] && ok "the remote tip is unchanged" || bad "the remote moved"
[ ! -s "$T/pushes" ] && ok "no push was made" || bad "a push was made: $(cat "$T/pushes")"
[ "$(runs)" = 1 ] && ok "the generator ran once" || bad "the generator ran $(runs) times"

echo "== 3. the tip is the job's own commit: skipped"
mkfx c3
printf 'row two\n' > "$F/w/docs/subcommands/020-two.md"
( cd "$F/w" && git add -A && git commit -q -m x && git push -q origin main 2>/dev/null ); : > "$T/pushes"
out=$(job); rc=$?; [ "$rc" = 0 ] && has "$out" "pushed" || bad "setup: rc=$rc $out"
# now the tip is the job's commit; a second run (what a push event of that commit would start) must do nothing
before=$(remote_tip); : > "$T/runs"; : > "$T/pushes"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "own commit" && ok "exit 0, it says it is its own commit" || bad "rc=$rc $out"
[ "$(runs)" = 0 ] && ok "the generator did not run" || bad "the generator ran"
[ "$(remote_tip)" = "$before" ] && [ ! -s "$T/pushes" ] && ok "nothing pushed" || bad "pushed: $(cat "$T/pushes")"
# the same subject by someone else is not skipped: only the neutral identity's commit is
( cd "$F/o" && git pull -q origin main 2>/dev/null; printf 'row 4\n' > docs/subcommands/040-four.md; git add -A; git commit -q -m "$SUBJECT"; git push -q origin main 2>/dev/null )
: > "$T/runs"; out=$(job); rc=$?
[ "$rc" = 0 ] && [ "$(runs)" = 1 ] && ok "the same subject by another author is not skipped (the generator ran)" || bad "rc=$rc runs=$(runs) $out"

echo "== 4. the push is refused once: it regenerates on the new tip and lands"
mkfx c4
printf 'row two\n' > "$F/w/docs/subcommands/020-two.md"
( cd "$F/w" && git add -A && git commit -q -m x && git push -q origin main 2>/dev/null ); : > "$T/pushes"; : > "$T/runs"
# the generator's first run lands a commit of someone else; later runs do not
cat > "$T/race1.sh" <<EOF
[ -e "$T/raced" ] && exit 0
touch "$T/raced"; export RACE_CLONE="$F/o"; bash "$T/race.sh"
EOF
rm -f "$T/raced"
out=$(STUB_RACE=$T/race1.sh job); rc=$?
[ "$rc" = 0 ] && has "$out" "refused (attempt 1 of 3)" && has "$out" "pushed" && ok "exit 0: attempt 1 refused, attempt 2 pushed" || bad "rc=$rc $out"
[ "$(runs)" = 2 ] && ok "the generator ran twice" || bad "the generator ran $(runs) times"
tip=$(remote_tip)
[ "$(git -C "$F/remote.git" log -1 --format=%s "$tip")" = "$SUBJECT" ] && [ "$(git -C "$F/remote.git" log -1 --format=%s "$tip^")" = "other: edit a part" ] \
    && ok "the job's commit sits on top of the other commit" || bad "log: $(git -C "$F/remote.git" log --format=%s -3 main | tr '\n' '|')"
[ "$(git -C "$F/remote.git" log --format=%s main | grep -c "^$SUBJECT\$")" = 1 ] && ok "exactly one commit of the job" || bad "more than one commit of the job"
has "$(git -C "$F/remote.git" show "$tip:docs/subcommands.md")" "row two" && ok "its generated file holds both the old and the other commit's parts" || bad "docs/subcommands.md wrong"
[ "$(wc -l < "$T/pushes" | tr -d ' ')" = 2 ] && ! has "$(cat "$T/pushes")" "force" && ok "two pushes, neither forced" || bad "pushes: $(cat "$T/pushes")"

echo "== 5. refused three times: exit 1, main untouched by the job"
mkfx c5
printf 'row two\n' > "$F/w/docs/subcommands/020-two.md"
( cd "$F/w" && git add -A && git commit -q -m x && git push -q origin main 2>/dev/null ); : > "$T/pushes"; : > "$T/runs"
cat > "$T/race3.sh" <<EOF
export RACE_CLONE="$F/o"; bash "$T/race.sh"
EOF
out=$(STUB_RACE=$T/race3.sh job); rc=$?
[ "$rc" = 1 ] && has "$out" "3 pushes were refused" && ok "exit 1 with a message that says 3 pushes were refused" || bad "rc=$rc $out"
[ "$(runs)" = 3 ] && ok "the generator ran 3 times, not a fourth" || bad "the generator ran $(runs) times"
[ "$(git -C "$F/remote.git" log --format=%s main | grep -c "^$SUBJECT\$")" = 0 ] && ok "no commit of the job is on the remote" || bad "a commit of the job is on the remote"
[ "$(git -C "$F/remote.git" log --format=%s main | grep -c '^other: edit a part$')" = 3 ] && ok "main holds only the 3 commits of the others on top" || bad "log: $(git -C "$F/remote.git" log --format=%s -5 main | tr '\n' '|')"
[ "$(wc -l < "$T/pushes" | tr -d ' ')" = 3 ] && ok "3 pushes were tried" || bad "pushes: $(cat "$T/pushes")"
[ "$(git -C "$F/w" log -1 --format=%s)" != "$SUBJECT" ] && [ -z "$(git -C "$F/w" status --porcelain)" ] && ok "no half commit is left in the checkout" || bad "the checkout: $(git -C "$F/w" log -1 --format=%s) / $(git -C "$F/w" status --porcelain)"

echo "== 6. a path outside the list, a failing generator"
mkfx c6
printf 'row two\n' > "$F/w/docs/subcommands/020-two.md"
( cd "$F/w" && git add -A && git commit -q -m x && git push -q origin main 2>/dev/null ); : > "$T/pushes"; : > "$T/runs"
before=$(remote_tip)
out=$(STUB_STRAY=docs/not-listed.md job); rc=$?
[ "$rc" = 1 ] && has "$out" "docs/not-listed.md" && has "$out" "nothing was committed" && ok "exit 1, the stray path is named, nothing committed" || bad "rc=$rc $out"
[ "$(remote_tip)" = "$before" ] && [ ! -s "$T/pushes" ] && ok "nothing pushed, though listed files differed too" || bad "pushed: $(cat "$T/pushes")"
[ "$(git -C "$F/w" log -1 --format=%s)" != "$SUBJECT" ] && ok "no commit in the checkout" || bad "a commit was made"
# a stray file inside a folder that only looks like a listed one (docs/subcommands.md.bak is not docs/subcommands.md; tests/help-snapshots-x is not tests/help-snapshots)
out=$(STUB_STRAY=tests/help-snapshots-x job); rc=$?
[ "$rc" = 1 ] && has "$out" "tests/help-snapshots-x" && ok "a sibling of a listed folder is outside the list (prefix means a path under it)" || bad "rc=$rc $out"
out=$(STUB_FAIL=1 job); rc=$?
[ "$rc" = 1 ] && has "$out" "generator failed" && [ "$(remote_tip)" = "$before" ] && ok "a failing generator: exit 1, nothing pushed" || bad "rc=$rc $out"

echo "== 7. the real generator: the commit passes the single-writer check"
mkfx c7
W=$F/w
( cd "$W" || exit 1
  git rm -q -r -f docs web tests .github/single-writer-files >/dev/null
  mkdir -p .github tests docs web
  cp "$ROOT/.github/single-writer-files" .github/; cp -r "$ROOT/.github/scripts" .github/
  cp -r "$ROOT/bin" "$ROOT/lib" .
  cp -r "$ROOT/tests/help-snapshot.sh" "$ROOT/tests/help-snapshot.txt" "$ROOT/tests/help-snapshots" tests/
  cp -r "$ROOT/docs/subcommands" "$ROOT/docs/subcommands.md" docs/; cp -r "$ROOT/web/readme" "$ROOT/web/README.md" web/
  git add -A; git commit -q -m "copy of the files involved"; git push -q origin main 2>/dev/null
  printf '\nA line added to the first readme part for this test.\n' >> "web/readme/$(cd web/readme && LC_ALL=C ls *.md | head -1)"
  git add -A; git commit -q -m "a part edited, the generated file left for the job"; git push -q origin main 2>/dev/null )
unset REGEN_CMD
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "pushed" && ok "exit 0, pushed" || bad "rc=$rc $out"
tip=$(remote_tip)
[ "$(git -C "$F/remote.git" log -1 --format=%s "$tip")" = "$SUBJECT" ] && ok "the commit is on the remote" || bad "tip: $(git -C "$F/remote.git" log -1 --format=%s "$tip")"
[ "$(git -C "$F/remote.git" diff-tree --no-commit-id --name-only -r "$tip")" = "web/README.md" ] && ok "it holds web/README.md only (the one file that part makes)" || bad "files: $(git -C "$F/remote.git" diff-tree --no-commit-id --name-only -r "$tip" | tr '\n' ' ')"
git clone -q "$F/remote.git" "$F/v" 2>/dev/null
# the check runs the generator on the clone; the clone needs the same files (it is a clone of what was pushed: all of them are tracked)
out=$(cd "$F/v" && bash .github/scripts/single-writer.sh 2>&1); rc=$?
[ "$rc" = 0 ] && has "$out" "single-writer: ok" && ok "single-writer.sh passes on main after the job's commit" || bad "single-writer: rc=$rc $out"
out=$(job); rc=$?
[ "$rc" = 0 ] && has "$out" "own commit" && ok "a second run on that tip is skipped" || bad "second run: rc=$rc $out"

[ "$fail" = 0 ] && echo "regenmain: pass" || echo "regenmain: FAIL"
exit "$fail"
