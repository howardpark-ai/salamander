#!/usr/bin/env bash
# Every tracked shell file parses (`bash -n`): *.sh, bin/salamander, and anything whose first line is a sh/bash shebang;
# the tracked Python files parse too. The same file list deploy.sh checks before it fast-forwards production.
# Usage: bash tests/syntax.sh   (exit 0 = pass; a second or two)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); cd "$ROOT"
fail=0; n=0
while IFS= read -r f; do
    case "$f" in
        *.sh|bin/salamander) ;;
        *.py) if python3 -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1])' "$f"; then echo "  ok   $f (python)"; else echo "  FAIL $f (python)"; fail=1; fi; continue ;;
        *) first=$(sed -n 1p "$f" 2>/dev/null); [[ "$first" =~ ^#!.*[/\ ](ba)?sh(\ |$) ]] || continue ;;
    esac
    n=$((n+1))
    if out=$(bash -n "$f" 2>&1); then echo "  ok   $f"; else echo "  FAIL $f: $out"; fail=1; fi
done < <(git ls-files)
[ "$n" -gt 0 ] || { echo "  FAIL no shell files found (not a git checkout?)"; fail=1; }
# Lint: a test never kills claude, or a fake's child, by name: suites run side by side, and the name matches every suite's processes.
# A line of a tests/*.sh that pgreps claude and kills (or pkill/killall claude or fakechild) must be
# the guarded form (kill_fake_claude from tests/lib.sh, or the exe check `-ef "/proc/$p/exe"` against the test's own fake); the guard.sh
# `expect` lines only name such commands as text for the hook to refuse. An unguarded one took down every pane on the coordinator machine (Oct 28th 2026).
lint=0
while IFS= read -r f; do
    [ "$f" = tests/syntax.sh ] && continue   # (this lint's own pattern)
    while IFS= read -r l; do
        body=${l#*:}
        [[ $body =~ ^[[:space:]]*(expect|#) ]] && continue   # a comment, or a guard.sh line that only names the command as text
        [[ $body == *kill_fake_claude* || $body == *'-ef "/proc/'* ]] && continue
        [[ $body == *kill* ]] || continue
        echo "  FAIL $f:${l%%:*}: unguarded kill of claude or fakechild by name (use kill_fake_claude from tests/lib.sh)"; fail=1; lint=$((lint+1))
    done < <(grep -nE '(pgrep[^|;)]*claude|pkill[^|;]*(claude|fakechild)|killall[^|;]*(claude|fakechild))' "$f" 2>/dev/null)
done < <(git ls-files 'tests/*.sh')
[ "$lint" = 0 ] && echo "  ok   no unguarded kill of claude or fakechild by name in tests/*.sh"
# Exact session targets (lib/common.sh, EXACT TMUX SESSION TARGETS): a tmux call never targets a session variable bare. A plain
# `-t "$name"` reads a number as the caller's window index and prefix-matches an unmatched name (`sala retire 0` named the
# caller's own pane). The target is `=NAME` (tmux_sess_t) or `=NAME:` (tmux_win_t) or a pane id; this lists the variable
# names sala uses for a session. A line that is a comment, or one in the text of a message (`tmux attach -t =$NAME`), is fine.
tl=0
while IFS= read -r l; do
    body=${l#*:}
    [[ $body =~ ^[[:space:]]*# ]] && continue
    echo "  FAIL ${l%%:*}: a tmux target that is a bare session name (use tmux_sess_t or tmux_win_t, lib/common.sh): $(echo "${l#*:}" | sed 's/^[[:space:]]*//' | cut -c1-110)"; fail=1; tl=$((tl+1))
done < <(grep -nE 'tmux[^|;]* -t "?\$\{?(name|NAME|sess|SESS|SESSION|session|SALA_RC_SESSION|OLD|NEW|new|target|sb)\}?"?([ )]|$)' lib/*.sh bin/salamander 2>/dev/null)
[ "$tl" = 0 ] && echo "  ok   no tmux target that is a bare session name in lib/*.sh and bin/salamander"
# Commands for the owner: text in lib/, bin/ and docs/ that hands the owner a command to type
# gives it for sala's own Shell (the web UI's Shell button): bare for this machine, `ssh <host> '<command>'` for another, typed in that
# same Shell. It never sends the owner to a Windows terminal or PowerShell, to a terminal on their own PC, or to ssh in to the sala
# host first (`ssh <host> sala ...` as a wrapper for a command meant for the sala host itself).
sc=0
while IFS= read -r l; do
    where=${l%%:*}; rest=${l#*:}; where="$where:${rest%%:*}"; text=${rest#*:}
    echo "  FAIL $where: tells the owner to use a Windows terminal or PowerShell, their own PC, or to ssh in first (give the command for the web UI's Shell): $(echo "$text" | sed 's/^[[:space:]]*//' | cut -c1-110)"; fail=1; sc=$((sc+1))
done < <(git ls-files -z -- lib bin docs | xargs -0 grep -nHI -i -E 'windows terminal|windows (shell|console|command prompt)|powershell (window|prompt|terminal)|(in|into|from|open|use|using) (a |an |your |the )?(powershell|pwsh)\b|your (own )?pc\b|ssh [^ ]+ (sala|salamander)( |$)' 2>/dev/null)
[ "$sc" = 0 ] && echo "  ok   no text in lib/, bin/ or docs/ sends the owner to a Windows terminal, PowerShell or an ssh hop for a command of the sala host"
# Scratch before its trap: a suite's temp HOME (`HOME=$(mktemp -d)`) is removed by an EXIT trap, which is often set a few lines later
# (after the fake claude is compiled and the HOME locked). An exit between the two leaves a bare `tmp.XXXXXXXXXX` in the runner's temp
# folder (a failed `cc`, a `flock -n` that does not take): so a `cc -o` or `flock -n` line that exits, between a suite's mktemp and its
# first EXIT trap, removes the HOME itself (`|| { rm -rf "$HOME"; exit 1; }`).
ps=0
while IFS= read -r l; do
    echo "  FAIL ${l%%:*}: an exit between the temp HOME and the EXIT trap leaves the folder (use || { rm -rf \"\$HOME\"; exit 1; }): $(echo "${l#*:}" | cut -c1-110)"; fail=1; ps=$((ps+1))
done < <(awk 'FNR==1 {m=0} /=\$\(mktemp/ {m=1} /trap .*EXIT/ {m=0} m && /(^|; *)(cc -o|exec [0-9]+< [^;]*; *flock -n) .*\|\| *exit/ && !/rm -rf/ {print FILENAME ":" FNR ":" $0}' tests/*.sh)
[ "$ps" = 0 ] && echo "  ok   no exit between a suite's temp HOME and its EXIT trap leaves the folder"
# Lint: sala-web finds a session by its id, never by its name. A name changes (a rename) and an id does not (docs/session-registry.md: the registry row id, Session.agent_id),
# so `next(x for x in rows if x.name == name)` and `{x.name: x ...}` break the day a pane is renamed between the page render and the click. A line of
# web/src/sala_web/*.py that compares a session's `.name` with a name variable, or keys a dict by `<x>.name`, is a name lookup. The ones below are KNOWN (the count per file; line
# numbers move, so the table counts): each is to be moved to an id lookup later, and the table only shrinks. A hit above its file's count fails (find the session by its id); a count below it
# fails too (lower the number, or delete the row at 0), so a fixed lookup cannot be put back unnoticed. A comparison with a configured name (`s.name == chat_session()`) is not a lookup and does not match.
# (Name-keyed state in the bash tables is by design, and the rename test, tests/rename.sh, scans a HOME for the old name afterward.)
NK_RE='\b[a-z_]+\.name ?(==|!=) ?[a-z_.]*name\b|\{[a-z_]+\.name ?:'
NK_BASE='1 web/src/sala_web/app.py
1 web/src/sala_web/routes_transcript.py'
nk=0
while IFS="	" read -r kind f have base; do
    [ -n "$kind" ] || continue
    if [ "$kind" = new ]; then
        echo "  FAIL $f: $have line(s) find a session by its name, $base allowed (find the session by its id, Session.agent_id; the table NK_BASE in tests/syntax.sh counts the known ones and only shrinks):"
        grep -nE -- "$NK_RE" "$f" | sed 's/^/         /' | cut -c1-150
    else
        echo "  FAIL $f: $have line(s) find a session by its name, the table NK_BASE in tests/syntax.sh allows $base (a lookup was moved to the id: lower the number there, or delete the row at 0)"
    fi
    fail=1; nk=$((nk+1))
done < <(git ls-files 'web/src/sala_web/*.py' | xargs grep -cHE -- "$NK_RE" 2>/dev/null | awk -F: -v base="$NK_BASE" '
    BEGIN { n = split(base, L, "\n"); for (i = 1; i <= n; i++) { split(L[i], a, " "); if (a[2] != "") B[a[2]] = a[1] + 0 } }
    $2 > 0 { H[$1] = $2 + 0 }
    END { for (f in B) if (!(f in H)) H[f] = 0
          for (f in H) { b = (f in B) ? B[f] : 0
              if (H[f] > b) printf "new\t%s\t%d\t%d\n", f, H[f], b; else if (H[f] < b) printf "lower\t%s\t%d\t%d\n", f, H[f], b } }' | LC_ALL=C sort)
[ "$nk" = 0 ] && echo "  ok   no new lookup of a session by its name in web/src/sala_web/ ($(printf '%s\n' "$NK_BASE" | awk '{s += $1} END {print s}') known, in the NK_BASE table)"
# Model calls and @paths: `claude -p` opens an @path written anywhere in the prompt and sends that file, even with --tools "". A
# prompt can carry outside text (mail, Slack, a board line), so every model call sets CLAUDE_CODE_DISABLE_ATTACHMENTS=1 in its own
# command (continuation lines joined), and a Python file that starts claude names the variable. The variable also drops the
# list of deferred tool names, so a call with tools (no --tools "") sets ENABLE_TOOL_SEARCH=false too. A call is a claude variable or
# word followed by a flag. contrib/sdk-pane/driver.py is a session in a pane, as a tmux pane is, not a one-shot call.
if python3 - <<'PY'
import re, subprocess, sys
VAR = "CLAUDE_CODE_DISABLE_ATTACHMENTS"
LOAD = "ENABLE_TOOL_SEARCH"
CALL = re.compile(r'"\$(CLAUDE_BIN|bin|cmd)"\s+-(?!-version)|\bclaude(\s+--[a-z-]+)*\s+(-p|--print)\s+\\?["\']')
PYCALL = re.compile(r'ClaudeAgentOptions\(|["\'](-p|--print)["\'].*claude|claude.*["\'](-p|--print)["\']', re.I)
PANE = {"contrib/sdk-pane/driver.py"}

def shell_calls(text):
    joined, start = "", 0
    for i, line in enumerate(text.split("\n"), 1):
        start = start or i
        if line.endswith("\\"):
            joined += line[:-1]
            continue
        cmd, joined = joined + line, ""
        first, start = start, 0
        if not cmd.lstrip().startswith("#") and CALL.search(cmd):
            yield first, VAR + "=1" in cmd and (LOAD + "=false" in cmd or '--tools ""' in cmd)

assert [ok for _, ok in shell_calls('x "$CLAUDE_BIN" \\\n -p "$q"\nssh h "claude -p \\"$q\\""')] == [False, False], "the check misses a call"
assert [ok for _, ok in shell_calls('env ' + VAR + '=1 ' + LOAD + '=false \\\n "$bin" -p "$q"')] == [True], "the check refuses a set call"
assert [ok for _, ok in shell_calls('env ' + VAR + '=1 "$bin" -p "$q"')] == [False], "the check passes a call with tools and no " + LOAD
assert [ok for _, ok in shell_calls('env ' + VAR + '=1 "$bin" -p --tools "" "$q"')] == [True], "the check refuses a call with no tools"
bad, n = [], 0
for f in subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n"):
    if not f or f.startswith(("tests/", "web/tests/", ".github/", ".claude/")) or f.endswith(".md"):
        continue
    try:
        text = open(f, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError):
        continue
    if f.endswith(".py"):
        if f not in PANE and any(PYCALL.search(l) for l in text.split("\n") if not l.lstrip().startswith("#")):
            n += 1
            if VAR not in text or LOAD not in text:
                bad.append(f)
        continue
    for line, ok in shell_calls(text):
        n += 1
        if not ok:
            bad.append("%s:%d" % (f, line))
for where in bad:
    print("  FAIL %s: a model call without %s=1 (an @path in its prompt would send that file), or with tools and without %s=false" % (where, VAR, LOAD))
if n < 7:
    print("  FAIL the model-call check found only %d calls: its pattern no longer matches them" % n)
sys.exit(1 if bad or n < 7 else 0)
PY
then echo "  ok   every model call sets CLAUDE_CODE_DISABLE_ATTACHMENTS=1, and ENABLE_TOOL_SEARCH=false where it has tools"; else fail=1; fi
echo "syntax: $n shell file(s) checked, $([ $fail = 0 ] && echo pass || echo FAIL)"
exit $fail
