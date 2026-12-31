#!/usr/bin/env bash
# tests/help-snapshot.sh — check 1 of the help-text gates: a sala release
# must not ship with out-of-date help. The text sala prints about itself is kept as tracked files, one per screen, in
# tests/help-snapshots/, and this suite regenerates them and diffs: a change to a command's shape, words or output that
# touches the help shows up as a diff, and one that should have touched it but did not is caught by the builder's own
# pre-merge review reading the same diff. It also checks that every verb of `sala --help` has a row in docs/subcommands.md.
#
# What the snapshot holds (sala's help is one comment block at the top of bin/salamander, so there is one top-level text,
# and only some verbs answer `--help` or a wrong call with a usage of their own):
#   - `sala --help`, the whole usage;
#   - for each verb in the PROBES list below, the output of its documented help call (`sala <verb> --help`) with its exit code;
#   - the verbs the top-level text names that are NOT probed, listed (a verb with no safe help path is listed, never failed).
# A probe is a call that prints text and does nothing else: each runs in a clean environment (`env -i`, a throwaway HOME,
# no tmux, no network, stdin closed, 30 s). `env -i` drops TMUX, TMUX_PANE and every SALA_* / lane variable, and TMUX_TMPDIR
# points at an empty directory, so a tmux server running on the box (the fleet's default socket) is not reachable either:
# the snapshot is the same inside tmux, outside it and on a runner with no tmux installed (a probe that read $TMUX unset
# under set -u printed a shell error on the runner only). A verb whose `--help` would run the verb (spawn, watch, update, ...) is not in
# PROBES. Adding `--help` to a verb means adding its line to PROBES; the snapshot then holds its usage.
# Deterministic: the checkout's path and the throwaway HOME are replaced by <ROOT> and <HOME>; no dates, hosts or pids.
#
# Each screen is its own file, tests/help-snapshots/<screen>.txt, written by --update and never edited by hand. A change to one
# verb's help changes its own file; a new verb adds a file.
# Usage: bash tests/help-snapshot.sh              the suite: regenerate and diff against the per-screen files (exit 1 on drift)
#        bash tests/help-snapshot.sh --update     rewrite the per-screen files (then commit them: the diff is the release note's what-changed line)
#        bash tests/help-snapshot.sh --generate   print the regenerated text, the screens one after the other (what skills-flags.sh reads)
# Env:   HELP_SNAPSHOT_ROOT  the checkout whose bin/salamander is run (default: this one; the drift tests use a copy)
#        HELP_SNAPSHOT_DIR   the snapshot folder (default: tests/help-snapshots of this checkout)
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
R=${HELP_SNAPSHOT_ROOT:-$HERE}
GEN_T=""; newp=""   # the scratch dir generate() makes and the scratch folder below: one EXIT trap removes whatever exists
trap 'rm -rf "${GEN_T:-}" "${newp:-}"' EXIT
SNAP=${HELP_SNAPSHOT_DIR:-$HERE/tests/help-snapshots}   # one file per screen; generate() fills $PARTS_DIR with them when that is set

# the verbs whose help call is safe (prints text, does nothing else), each as the words before --help
PROBES=("lane" "model" "reauth" "question" "resume-answer" "recycle" "recycle --when-idle" "revive" "op" "restore" "sleep" "wake"
        "note" "notice" "sdk-pane" "rc" "settings-apply" "side" "sessions" "job" "ci-runs" "codex-review" "mq" "alert" "chat" "dm" "bg-agents" "box" "stackshot-key" "agent-key" "machines" "host" "where" "owner" "move" "version" "view-door" "sign-in-link" "web-identity"
        "op --help --full" "lane --help --full" "mq --help --full")

emit() {  # <screen> <printf format> <args…> → the text on stdout and, with PARTS_DIR set, the same bytes in $PARTS_DIR/<screen>.txt
    local name=$1 s; shift
    s=$(printf "$@"; echo x); s=${s%x}
    printf '%s' "$s"
    [ -z "${PARTS_DIR:-}" ] || printf '%s' "$s" > "$PARTS_DIR/$name.txt"
}

generate() {
    local t home out rc probe verb v seen="" unprobed="" bash_dir
    t=$(mktemp -d) || return 1; GEN_T=$t
    home=$t/home; mkdir -p "$home" "$t/tmux"
    bash_dir=$(dirname "$(command -v bash)")
    run() {  # <args…> → sala's output (stdout + stderr) in $out, its exit code in $rc, paths normalised
        out=$(cd "$t" && timeout 30 env -i HOME="$home" PATH="$bash_dir:/usr/bin:/bin" LC_ALL=C TERM=dumb TMUX_TMPDIR="$t/tmux" \
              bash "$R/bin/salamander" "$@" </dev/null 2>&1); rc=$?
        out=${out//"$R"/<ROOT>}; out=${out//"$home"/<HOME>}; out=${out//"$t"/<TMP>}
    }
    run --help
    emit top '### sala --help (exit %s)\n%s\n' "$rc" "$out"
    local top=$out
    for probe in "${PROBES[@]}"; do
        # shellcheck disable=SC2086
        run $probe --help
        emit "${probe// /_}" '\n### sala %s --help (exit %s)\n%s\n' "$probe" "$rc" "$out"
        seen="$seen ${probe%% *} "
    done
    # the verbs the top-level text names (a line "  salamander <verb> …"), minus the probed ones
    while IFS= read -r v; do
        case "$seen" in *" $v "*) ;; *) unprobed="$unprobed $v" ;; esac
    done < <(printf '%s\n' "$top" | awk '/^  salamander [a-z]/ { print $2 }' | sort -u)
    emit unprobed '\n### verbs with no help path of their own (listed, not probed; their usage is the sala --help text above):%s\n' "$unprobed"
    rm -rf "$t"
}

case "${1:-}" in
    --generate) generate; exit $? ;;
    --update)
        newp=$(mktemp -d) && PARTS_DIR=$newp generate >/dev/null && rm -rf "$SNAP" && mkdir -p "$(dirname "$SNAP")" && cp -r "$newp" "$SNAP" && chmod 755 "$SNAP" || { echo "help-snapshot: could not write $SNAP" >&2; exit 1; }
        echo "help-snapshot: wrote $SNAP ($(ls "$SNAP" | wc -l) files). Commit them: their diff is the release note's what-changed line."
        exit 0 ;;
    -h|--help) awk 'NR==1{next} /^#/{print; next} {exit}' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    '') ;;
    *) echo "help-snapshot: unknown argument $1 (see --help)" >&2; exit 2 ;;
esac

fail=0
[ -d "$SNAP" ] || { echo "  FAIL no snapshot at $SNAP — create it: bash tests/help-snapshot.sh --update"; echo "help-snapshot: FAIL"; exit 1; }
newp=$(mktemp -d) && PARTS_DIR=$newp generate >/dev/null || { echo "  FAIL could not regenerate the help text"; exit 1; }
if diff -r "$SNAP" "$newp" >/dev/null 2>&1; then
    echo "  ok   sala's help text matches the snapshot ($(ls "$newp" | wc -l) files)"
else
    echo "  FAIL sala's help text drifted from the snapshot in tests/help-snapshots/:"
    diff -r -u -N "$SNAP" "$newp" 2>&1 | sed 's/^/    /' | head -200
    echo "  FIX  if the change is intended: bash tests/help-snapshot.sh --update, then commit tests/help-snapshots/."
    echo "       Its diff is the release note's what-changed line. A change to a command's shape, words or output also"
    echo "       carries the matching skills change in the same release (CONTRIBUTING.md, 'Help and skills text')."
    fail=1
fi

# Every verb of `sala --help` has a row in docs/subcommands.md (made from docs/subcommands/*.md). The verbs listed here
# have none yet; the list only shrinks: a new verb needs its row, and a verb that gets one is taken off.
NO_ROW="ci-poll ci-runs mq note reauth reboot resume-answer sdk-pane"
missing="" stale=""
for v in $(awk '/^  salamander [a-z]/ { print $2 }' "$newp/top.txt" | sort -u); do
    has=0; grep -qE "^\| \`(sala |salamander )?$v([ \`]|\$)" "$HERE/docs/subcommands.md" && has=1
    case " $NO_ROW " in
        *" $v "*) [ "$has" = 0 ] || stale="$stale $v" ;;
        *) [ "$has" = 1 ] || missing="$missing $v" ;;
    esac
done
if [ -z "$missing$stale" ]; then echo "  ok   every verb of sala --help has a row in docs/subcommands.md, the listed ones apart"; else
    [ -z "$missing" ] || echo "  FAIL no row in docs/subcommands.md for:$missing (add docs/subcommands/NNN-<verb>.md)"
    [ -z "$stale" ] || echo "  FAIL these have a row now, take them off NO_ROW in tests/help-snapshot.sh:$stale"
    fail=1
fi
[ "$fail" = 0 ] && echo "help-snapshot: pass" || echo "help-snapshot: FAIL"
exit $fail
