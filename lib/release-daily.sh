#!/usr/bin/env bash
# lib/release-daily.sh — the daily release job: tag the deployed main commit with the next SemVer version and publish a GitHub Release
# (docs/subcommands.md, "release-daily"; a systemd user timer added with `sala job add`, never by hand). Standard library only, no model call.
#
#   release-daily.sh [--dry-run] [--root DIR] [--repo OWNER/NAME] [--branch main] [--remote origin]
#
# What it does, in order:
#   1. The deployed commit is HEAD of --root (the production checkout; default: the checkout this script is in). It must be on
#      <remote>/<branch>, else the job stops. The tags are fetched best effort (a clobbering tag never fails the job).
#   2. The last tag is the highest-versioned v<digit> tag reachable from there. Nothing merged since it: it says so and ends (exit 0).
#   3. The merged PRs (title, number) whose merge commit is in <last tag>..<deployed commit> come from `gh pr list`.
#   4. The version (SemVer 2.0, 0.x only): a title marked breaking (`type!:` or `type(scope)!:`, or `BREAKING CHANGE:` in it) is a
#      minor bump, everything else a patch. A last tag of 1.0.0 or above stops the job: the plan covers 0.x.
#   5. ONE version per day (Asia/Seoul): when the last tag's release was published today it ends, before any write.
#   6. The notes are the PR titles and numbers, nothing else, each title through the public scan (.github/scripts/clean_text.py's
#      rules and the owner's deny list, plus Korean, home paths, a mention and a token). A title that fails is left out of the
#      notes and named in the log; it still counts for the version. No deny list on this box: a real run stops (a dry run says so).
#   7. `gh release create <tag> --target <sha>` makes the tag and the release in one call, as the identity `gh` has. The job
#      never commits and never pushes a branch. On this box `gh` on PATH is the agents' GitHub App bot for howardpark-ai (the one
#      that tagged v0.1.0, which the bot-only-tags ruleset lets create tags); a GH_TOKEN, GITHUB_TOKEN or GH_ENTERPRISE_TOKEN in the
#      environment would override that, so the job refuses to run with one (SALA_RELEASE_ALLOW_TOKEN=1 lifts it).
# It is idempotent: a second run finds the tag on the deployed commit (nothing merged since) or today's release (one a day) and does nothing.
# A tag on the deployed commit with no release page is not repaired: a WARNING line, exit 3. A next tag already on the remote refuses (exit 2).
# --dry-run prints the version and the notes (and why a real run would skip) and writes nothing on GitHub.
# Environment: SALA_RELEASE_TODAY=YYYY-MM-DD (the day, for tests), SALA_RELEASE_LOCK (lock file), CLEAN_TEXT_DENY / the deny file.
# Exit: 0 released, dry run, or nothing to do · 1 a step failed · 2 refused (usage, wrong state, no deny list on a real run, the next tag on the remote) · 3 the last tag has no release page.

set -u
ME=release-daily
log() { echo "$ME: $*"; }
die() { echo "$ME: $*" >&2; exit "${2:-1}"; }

usage() {
    cat <<'USAGE'
usage: release-daily.sh [--dry-run] [--root DIR] [--repo OWNER/NAME] [--branch BRANCH] [--remote REMOTE]
  Tags the deployed commit (HEAD of --root, default this checkout) with the next 0.x version and publishes a GitHub Release whose
  notes are the merged PR titles and numbers since the last tag. One version a day; nothing merged = nothing done. Never commits.
  --dry-run  print the version and the notes, write nothing.   Exit 0 · 1 failed · 2 refused.
USAGE
}

DRY=0; ROOT=$(cd "$(dirname "$0")/.." && pwd); REPO=howardpark-ai/salamander; BRANCH=main; REMOTE=origin
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY=1 ;;
        --root) [ $# -ge 2 ] || die "--root needs a folder" 2; ROOT=$2; shift ;;
        --repo) [ $# -ge 2 ] || die "--repo needs OWNER/NAME" 2; REPO=$2; shift ;;
        --branch) [ $# -ge 2 ] || die "--branch needs a name" 2; BRANCH=$2; shift ;;
        --remote) [ $# -ge 2 ] || die "--remote needs a name" 2; REMOTE=$2; shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; die "unexpected argument '$1'" 2 ;;
    esac
    shift
done
case "$REPO" in */*) ;; *) die "--repo is OWNER/NAME" 2 ;; esac
for c in git gh python3 flock; do command -v "$c" >/dev/null 2>&1 || die "$c is not installed" 2; done
if [ -n "${GH_TOKEN:-}${GITHUB_TOKEN:-}${GH_ENTERPRISE_TOKEN:-}" ] && [ "${SALA_RELEASE_ALLOW_TOKEN:-}" != 1 ]; then
    die "a GH_TOKEN, GITHUB_TOKEN or GH_ENTERPRISE_TOKEN is set: it would override the bot identity gh has here; unset it (SALA_RELEASE_ALLOW_TOKEN=1 to run anyway)" 2
fi
[ -d "$ROOT" ] || die "--root $ROOT is not a folder" 2

W=$(mktemp -d "${TMPDIR:-/tmp}/sala-release-daily.XXXXXX") || die "no temp folder"
trap 'rm -rf "$W"' EXIT
LOCK=${SALA_RELEASE_LOCK:-${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/sala-release-daily.lock}
exec 9>"$LOCK"; flock -n 9 || die "another run holds $LOCK" 2

g() { (unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE; git -C "$ROOT" "$@"); }
g rev-parse --git-dir >/dev/null 2>&1 || die "$ROOT is not a git checkout" 2

# 1. the deployed commit
g fetch --quiet --tags "$REMOTE" 2>/dev/null || log "note: could not fetch tags from $REMOTE (using the tags this checkout has)"
g fetch --quiet "$REMOTE" "$BRANCH" 2>/dev/null || log "note: could not fetch $REMOTE/$BRANCH (using the ref this checkout has)"
TARGET=$(g rev-parse --verify -q HEAD) || die "no HEAD in $ROOT" 2
g merge-base --is-ancestor "$TARGET" "refs/remotes/$REMOTE/$BRANCH" 2>/dev/null \
    || die "the deployed commit ${TARGET:0:9} is not on $REMOTE/$BRANCH; a release is only cut from main's deployed commit" 2

# 2. the last tag
LAST=$(g tag --merged "$TARGET" --list 'v[0-9]*' --sort=-v:refname 2>/dev/null | sed -n 1p); [ -n "$LAST" ] || die "no v<digit> tag is reachable from ${TARGET:0:9}; tag the first release by hand (v0.1.0) first" 2
[[ $LAST =~ ^v0\.([0-9]+)\.([0-9]+)$ ]] || die "the last tag $LAST is not v0.<minor>.<patch>; this job covers 0.x only" 2
MINOR=${BASH_REMATCH[1]}; PATCH=${BASH_REMATCH[2]}
g rev-list "$LAST..$TARGET" > "$W/shas"
if [ ! -s "$W/shas" ]; then
    # the deployed commit is the last tag's: a tag with no release page is not repaired here (that would need the previous tag's range), it is said loudly
    if ! gh release view "$LAST" -R "$REPO" --json tagName >/dev/null 2>&1; then
        log "WARNING: tag $LAST has no release page (or gh could not read it); create it by hand: gh release create $LAST -R $REPO --verify-tag"
        exit 3
    fi
    log "nothing merged since $LAST (${TARGET:0:9}); nothing to release"; exit 0
fi

# 3. the merged PRs in that range
gh pr list -R "$REPO" --state merged --base "$BRANCH" --limit 1000 --json number,title,mergeCommit \
    --jq '.[] | [.number, (.mergeCommit.oid // ""), .title] | @tsv' > "$W/prs" 2> "$W/gh.err" \
    || die "gh pr list failed: $(head -c 300 "$W/gh.err" | tr '\n' ' ')"
awk -F'\t' 'NR==FNR { in_range[$1]=1; next } ($2 in in_range) && $1 ~ /^[0-9]+$/ { t=$3; for (i=4; i<=NF; i++) t=t "\t" $i; print $1 "\t" t }' "$W/shas" "$W/prs" \
    | sort -n -t "$(printf '\t')" -k1,1 > "$W/picked"
if [ ! -s "$W/picked" ]; then log "$(wc -l < "$W/shas" | tr -d ' ') commit(s) since $LAST but no merged PR among them; nothing to release"; exit 0; fi

# 4. the version, from every title (a title the scan drops still counts)
BUMP=patch
while IFS=$'\t' read -r n title; do
    if [[ $title =~ ^[A-Za-z]+(\([^\)]*\))?!: ]] || [[ $title == *'BREAKING CHANGE:'* ]]; then BUMP=minor; log "PR #$n is marked breaking"; fi
done < "$W/picked"
if [ "$BUMP" = minor ]; then NEW="v0.$((MINOR+1)).0"; else NEW="v0.$MINOR.$((PATCH+1))"; fi
g rev-parse -q --verify "refs/tags/$NEW" >/dev/null && die "the tag $NEW already exists in $ROOT but is not reachable from ${TARGET:0:9}; look at it by hand" 2

# 6. the notes, through the public scan
PYSCAN=$(cat <<'PY'
import contextlib, os, re, sys
sys.path.insert(0, sys.argv[1])
import clean_text as ct
with contextlib.redirect_stdout(sys.stderr):
    rules = ct.build_rules(os.environ, True)
print("deny=%d" % (1 if len(rules) > len(ct.RULES) else 0))
extra = [
    ("korean", re.compile("[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")),
    ("home path", re.compile(r"(?:/home/|/Users/|/root/|~/|%h/)\S*")),
    ("mention", re.compile(r"@\w")),
    ("token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{16,}|xox[a-z]-[A-Za-z0-9-]{10,})")),
]
for line in sys.stdin.read().split("\n"):
    if not line:
        continue
    n, _, title = line.partition("\t")
    hits = ct.scan("title", title, list(rules) + extra)
    print(n + "\t" + (",".join(sorted({h[2] for h in hits})) if hits else "ok"))
PY
)
python3 -I -B -c "$PYSCAN" "$ROOT/.github/scripts" < "$W/picked" > "$W/scan" 2> "$W/scan.err"; src=$?
[ "$src" = 0 ] || die "the public scan did not run (exit $src): $(head -c 300 "$W/scan.err" | tr '\n' ' ')" 2
DENY=$(sed -n 1p "$W/scan")
if [ "$DENY" != deny=1 ]; then
    if [ "$DRY" = 1 ]; then log "WARNING: no deny list on this box (CLEAN_TEXT_DENY or ~/.config/salamander/clean-text-deny): the private-name rule is not applied; a real run would refuse"
    else die "no deny list on this box (CLEAN_TEXT_DENY or ~/.config/salamander/clean-text-deny): the private-name rule of the public scan cannot run, so no release is published" 2; fi
fi
: > "$W/notes"; echo "Changes since $LAST:" >> "$W/notes"; echo >> "$W/notes"
LEFT=0; COUNT=0
while IFS=$'\t' read -r n title; do
    COUNT=$((COUNT+1))
    verdict=$(awk -F'\t' -v n="$n" 'NR>1 && $1==n { print $2; exit }' "$W/scan")
    if [ "$verdict" = ok ]; then echo "- $title (#$n)" >> "$W/notes"
    else LEFT=$((LEFT+1)); log "left out of the notes: PR #$n, its title failed the public scan ($verdict)"; fi
done < "$W/picked"

log "deployed commit ${TARGET:0:9}, last tag $LAST, $COUNT merged PR(s), $LEFT left out of the notes"
log "version: $NEW ($BUMP bump)"

# 5. one version a day
TODAY=${SALA_RELEASE_TODAY:-$(TZ=Asia/Seoul date +%F)}
SKIP=""
pub=$(gh release view "$LAST" -R "$REPO" --json publishedAt --jq .publishedAt 2>/dev/null) || pub=""
if [ -n "$pub" ]; then
    pubday=$(TZ=Asia/Seoul date -d "$pub" +%F 2>/dev/null) || pubday=""
    [ -n "$pubday" ] && [ "$pubday" = "$TODAY" ] && SKIP="$LAST was released today ($TODAY, Asia/Seoul): one version a day"
else
    log "note: no GitHub Release found for $LAST (the one-a-day check cannot use it)"
fi

if [ "$DRY" = 1 ]; then
    echo "--- release notes for $NEW (dry run, nothing written) ---"; cat "$W/notes"; echo "--- end ---"
    [ -z "$SKIP" ] || log "a real run now would skip: $SKIP"
    exit 0
fi
if [ -n "$SKIP" ]; then log "skipped: $SKIP"; exit 0; fi

# 7. tag and release, as gh's identity. gh release create ignores --target for a tag that exists, so the tag must not exist on the remote
# (the fetch above is best effort); a failing ls-remote refuses too: never create blind.
rt=$(g ls-remote --tags "$REMOTE" "refs/tags/$NEW" 2> "$W/ls.err") || die "could not list the tags on $REMOTE ($(head -c 300 "$W/ls.err" | tr '\n' ' ')); not creating $NEW blind" 2
[ -z "$rt" ] || die "the tag $NEW already exists on $REMOTE; look at it by hand (not creating a release on it)" 2
gh release create "$NEW" -R "$REPO" --target "$TARGET" --title "$NEW" --notes-file "$W/notes" --latest > "$W/create.out" 2> "$W/create.err" \
    || die "gh release create $NEW failed: $(head -c 300 "$W/create.err" | tr '\n' ' ')"
by=$(gh release view "$NEW" -R "$REPO" --json author --jq .author.login 2>/dev/null) || by="unknown"
log "released $NEW on ${TARGET:0:9} as ${by:-unknown}: $(tail -n 1 "$W/create.out")"
g fetch --quiet --tags "$REMOTE" 2>/dev/null || true
exit 0
