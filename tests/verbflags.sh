#!/usr/bin/env bash
# tests/verbflags.sh — the flags of the queue verbs (lib/verbs/queue.sh) agree with the three places that read or name them:
#   the queue's shape check (op_shape): every flag the table marks queued is taken, every direct-only one is refused;
#   the help: every flag on a queue verb's usage line of `salamander --help` is in the table, and every queued flag is in
#     `salamander op --help --full`;
#   the verbs' own parsers, for the verbs a --dry-run call can safely probe: none answers "unknown option" to a flag of the table.
# Isolated HOME, a private tmux socket directory with no server, every probe a --dry-run: nothing is queued, typed or ended.
# Usage: bash tests/verbflags.sh
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME SALA_CGROUP_FILE SALA_FLEET_HOSTS SALA_SESSION_ID
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
T=$(mktemp -d) || exit 1
trap 'rm -rf "$T"' EXIT
exec 8<"$T" && flock -n 8
export HOME=$T/home TMUX_TMPDIR=$T/tmux SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC SALA_AGENT_CHECK=off
mkdir -p "$HOME/.claude" "$TMUX_TMPDIR"
export SALA_ROOT="$ROOT" SALA_BIN="$ROOT/bin/salamander"
export SALA_TMUX_SOCKET="$TMUX_TMPDIR/tmux-$EUID/sala-verbflags-$$"
help=$("$SALA_BIN" --help 2>&1)
. "$ROOT/lib/common.sh"
. "$ROOT/lib/op.sh"
set +e
lane=${SALA_LANES_KNOWN%% *}; lane=${lane%,}

# a call of each verb that the queue takes with no optional flag
declare -A BASE=(
    [recycle]="" [update]="" [revive]="" [restore]="--only a" [sleep]="--only a" [wake]="--only a" [retire]="a"
    [retire-machine]="oldbox" [close-shell]="a" [forget-row]="a" [rename]="a b" [lane]="default $lane" [model]="opus a"
    [provision]="" [spawn]="a --project projects/demo --role none" [reboot]="" [poweroff]="")
# <verb> <flag> → a whole call that uses the flag (a flag with no line here: the base call plus the flag)
: > "$T/brief.md"
declare -A WITH=(
    [revive --only]="--only a" [revive --cwd]="--only a --cwd $T" [restore --only]="--only a" [sleep --only]="--only a"
    [sleep --project]="--project demo" [wake --only]="--only a" [wake --cwd]="--only a --cwd $T" [retire --id]="--id abc"
    [retire-machine --also]="oldbox --also other" [lane --all]="$lane --all" [model --effort]="opus --effort high a"
    [model --clear]="--clear a" [provision --only]="--only settings"
    [spawn --project]="a --project projects/demo --role none" [spawn --role]="a --project projects/demo --role none"
    [spawn --surface]="a --project projects/demo --role front --surface slack"
    [spawn --mandate]="a --project projects/demo --role back --mandate text"
    [spawn --brief]="a --project projects/demo --role back --brief $T/brief.md"
    [spawn --prompt]="a --project projects/demo --role back --prompt text"
    [spawn --lane]="a --project projects/demo --role none --lane $lane"
    [spawn --model]="a --project projects/demo --role none --model opus"
    [spawn --effort]="a --project projects/demo --role none --effort high"
    [spawn --cwd]="a --project projects/demo --role none --cwd $T"
    [spawn --side]="a-side-x --side --fork-of b" [spawn --fork-of]="a-side-x --side --fork-of b"
    [spawn --item]="a-side-x --side --project projects/demo --item s7"
    [spawn --agents]="a-side-x --side --project projects/demo --item s7 --agents b")

shape() { (op_shape "$@" >/dev/null 2>&1); }

echo "== the table and the queue's shape check"
for v in $SALA_OP_VERBS; do
    if ! op_verb_flags_r "$v"; then bad "$v: no entry in lib/verbs/queue.sh"; continue; fi
    [ -n "${BASE[$v]+x}" ] || { bad "$v: no base call in this suite"; continue; }
    queued=$OP_FLAGS_QUEUED direct=$OP_FLAGS_DIRECT wrong=""
    # shellcheck disable=SC2086
    shape "$v" ${BASE[$v]} || wrong="$wrong [base]"
    for f in $queued; do
        f=${f%=}; call=${WITH[$v $f]-"${BASE[$v]} $f"}
        # shellcheck disable=SC2086
        case " $call " in *" $f "*) shape "$v" $call || wrong="$wrong $f(refused)" ;; *) wrong="$wrong $f(not-in-call)" ;; esac
    done
    for f in $direct; do
        # shellcheck disable=SC2086
        shape "$v" ${BASE[$v]} "${f%=}" && wrong="$wrong ${f%=}(taken)"
    done
    # shellcheck disable=SC2086
    shape "$v" ${BASE[$v]} --no-such-flag && wrong="$wrong --no-such-flag(taken)"
    [ -z "$wrong" ] && ok "$v: the queue takes its queued flags and refuses the rest" || bad "$v:$wrong"
done
op_verb_flags_r nosuchverb && bad "an unknown verb has an entry" || ok "an unknown verb has no entry"

echo "== the table and the help"
full=$(op_shapes)
for v in $SALA_OP_VERBS; do
    op_verb_flags_r "$v" || continue
    known=" $OP_FLAGS_QUEUED $OP_FLAGS_DIRECT "; known=${known//=/}
    # the usage lines that start with the verb, each cut where its description starts (three spaces)
    used=$(printf '%s\n' "$help" | sed -n "s/^  salamander $v  *//p" | sed 's/   .*//' | grep -oE -- '--[a-z][a-z-]*' | sort -u)
    wrong=""
    for f in $used; do case "$known" in *" $f "*) ;; *) wrong="$wrong $f" ;; esac; done
    [ -z "$wrong" ] && ok "$v: every flag of its usage line is in the table" || bad "$v: usage names flags the table lacks:$wrong"
    wrong=""
    for f in $OP_FLAGS_QUEUED; do
        case "$v $f" in "spawn --brief="|"spawn --prompt=") continue ;; esac   # aliases of --mandate, named by the refusal only
        grep -qE -- "${f%=}([^a-z-]|$)" <<< "$full" || wrong="$wrong ${f%=}"
    done
    [ -z "$wrong" ] || bad "$v: queued flags that op --help --full does not name:$wrong"
done

echo "== the table and the verbs' parsers"
for v in retire close-shell forget-row restore sleep wake; do
    op_verb_flags_r "$v" || continue
    out=$("$SALA_BIN" "$v" nosuch --no-such-flag --dry-run 2>&1)
    grep -q 'unknown option' <<< "$out" || { bad "$v: the probe does not tell an unknown flag: $out"; continue; }
    wrong=""
    for f in $OP_FLAGS_QUEUED $OP_FLAGS_DIRECT; do
        case "$f" in *=) out=$("$SALA_BIN" "$v" --dry-run "${f%=}" nosuch 2>&1) ;; *) out=$("$SALA_BIN" "$v" nosuch --dry-run "$f" 2>&1) ;; esac
        # `--only` is the queue's own spelling for these: the verb takes plain names (op_shape strips it)
        case "$v $f" in "restore --only="|"sleep --only="|"wake --only=") continue ;; esac
        grep -q 'unknown option' <<< "$out" && wrong="$wrong ${f%=}"
    done
    [ -z "$wrong" ] && ok "$v: its parser takes every flag of the table" || bad "$v: its parser does not know:$wrong"
done

[ "$fail" = 0 ] && echo "verbflags: pass" || echo "verbflags: FAIL"
exit $fail
