#!/usr/bin/env bash
# Which agent is a project's front and what its agents' names start with, when the project record says it (`agent_prefix`) and when it does not
# (lib/roster.py: Seat.stem, stems; lib/common.sh: project_record_agent's line 5, project_for_name, agent_role_word, project_front_of_prefix;
# lib/spawn.sh: side_prefix, register_cmd, the name suggestion). Checked on a record and a roster written in a temp folder, no stackshot to ask:
#   a record WITH `agent_prefix`: renaming its front agent, its lead and an agent that is neither (the roster and the record both carry the new names)
#   changes no answer: the name its agents start with, the project a new name belongs to, the role word of a new name, the side-session prefix, the register
#   command's role, the suggested name's prefix, the front agent of a prefix (each answer that names an agent names the renamed one) ·
#   a record WITHOUT it: the answers are exactly what the name-derived rule gave (the stem is the namer's name without -main / -engineer, for each shape of
#   project) · a record whose `agent_prefix` is no name (a number, a blank, a word with a space) is read as having none.
# Isolated HOME in a temp folder (locked while the suite runs, removed at the end); no tmux, no process started but bash and python3.
# Usage: bash tests/agentnames.sh   (exit 0 = pass; a few seconds)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r spawn.sh; export LIB_SPAWN=$LIB_FILE
T=""
trap '[ -n "$T" ] && rm -rf "$T"' EXIT
T=$(mktemp -d "${TMPDIR:-/tmp}/sala-agentnames.XXXXXX")
exec 8< "$T"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
export HOME="$T/home"; mkdir -p "$HOME/.claude" "$HOME/.config/salamander" "$HOME/.local/state/stackshot" "$HOME/.local/bin"
unset SALA_STACKSHOT_DIR SALA_STACKSHOT_CLIENT STACKSHOT_CLIENT SALA_RECORD_PIN SALA_CHAT_SESSION
export SALA_RECORD_LIVE=off XDG_STATE_HOME="$HOME/.local/state"
REC="$HOME/.local/state/stackshot/projects.json"; ROS="$HOME/.local/state/stackshot/roster.json"; ROLES="$HOME/.local/state/stackshot/roles.json"
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }
is() { [ "$2" = "$3" ] && ok "$1" || bad "$1: got '$2', want '$3'"; }

# mk <spec file>: writes the record, the roster and the roles list from a JSON spec {"projects": [{"key", "prefix"?, "agents": [[name, "front"|"lead"|"other"]…]}]}:
# a front agent is front on the record and on the roster; the lead is the roster's keeper; an agent that is neither is a plain member of the roster
cat > "$HOME/mk.py" <<'PY'
import datetime, json, os, sys
spec = json.load(open(sys.argv[1]))
st = os.path.join(os.environ["HOME"], ".local", "state", "stackshot")
gen = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
rec = {"schema": 1, "generated": gen, "projects": {}, "by_key": {}}
ros = {"schema": 1, "generated": gen, "board": "main", "agents": {}, "projects": {}}
for i, pr in enumerate(spec["projects"]):
    key, pid = pr["key"], "prj_%08x" % (i + 1)
    p = {"id": pid, "key": key, "keeper": "", "agents": {}}
    if "prefix" in pr: p["agent_prefix"] = pr["prefix"]
    rec["projects"][pid] = p; rec["by_key"][key] = pid
    ros["projects"][key] = {"board": "main", "id": pid}
    for name, kind in pr["agents"]:
        p["agents"][name] = {"front": kind == "front", "role": name.rsplit("-", 1)[-1], "mandate_line": "a line"}
        e = ros["agents"].setdefault(name, {"board": "main", "kind": "agent", "front": False, "projects": []})
        e["front"] = e["front"] or kind == "front"
        e["projects"].append({"project": key, "id": pid, "front": kind == "front", "roles": ["keeper"] if kind == "lead" else []})
json.dump(rec, open(os.path.join(st, "projects.json"), "w")); json.dump(ros, open(os.path.join(st, "roster.json"), "w"))
json.dump({"generated": gen, "sessions": {}}, open(os.path.join(st, "roles.json"), "w"))
PY
mk() { python3 -I "$HOME/mk.py" "$1"; }
# sx <script>: a fresh bash with lib/common.sh sourced under an empty config, the record, the roster and the roles list as written above
sx() { SALA_CONFIG=/dev/null SALA_ROOT="$ROOT" SALA_PROJECT_RECORD="$REC" SALA_ROSTER_FILE="$ROS" SALA_ROLES_FILE="$ROLES" bash -c '. "$LIB_COMMON"; '"$1" 2>&1; }
# the functions of spawn.sh the checks call, taken as the suite stackshotpath does (spawn.sh runs a command when sourced)
SPAWN_FNS='eval "$(sed -n "/^shell_dq() {/,/^}/p; /^register_cmd() {/,/^}/p; /^side_prefix() {/,/^}/p; /^project_record_naming() {/,/^}/p" "$LIB_SPAWN")"; suggest_prefix() { echo "fallback-prefix"; }'

# answers <key> <new name that starts with the project's prefix> <the prefix> → one line per lookup, the way its callers ask
answers() {
    AK=$1 AN=$2 AP=$3 sx "$SPAWN_FNS"'
    key=$AK; nm=$AN
    echo "owner: $(project_for_name "$nm")"
    rec=$(project_record_agent "$key" ghost-agent); echo "contact: $(sed -n 2p <<< "$rec")|$(sed -n 3p <<< "$rec")"; echo "stem: $(sed -n 5p <<< "$rec")"
    echo "role: $(agent_role_word "$nm" "$(sed -n 4p <<< "$rec")" "$(sed -n 5p <<< "$rec")")"
    echo "register: $(register_cmd "$key" back "$nm" "a line" "$(sed -n 4p <<< "$rec")" "" "$(sed -n 5p <<< "$rec")" | grep -o -- "--role [^ ]*")"
    SIDE_PROJECT=$key FORK_OF=; echo "side: $(side_prefix)"
    echo "naming: $(project_record_naming "$key" | sed -n 1p)"
    echo "front: $(project_front_of_prefix "$AP")"'
}

echo "== a record with agent_prefix: renaming the front agent, the lead and another agent changes no answer"
cat > "$T/before.json" <<'J'
{"projects": [{"key": "projects/lab", "prefix": "lab-dune", "agents": [["lab-dune-main", "front"], ["lab-dune-engineer", "lead"], ["lab-dune-scout", "other"]]},
              {"key": "projects/zed", "agents": [["zed-main", "front"], ["zed-engineer", "lead"]]}]}
J
cat > "$T/after.json" <<'J'
{"projects": [{"key": "projects/lab", "prefix": "lab-dune", "agents": [["orchid", "front"], ["quill-2", "lead"], ["zzz", "other"]]},
              {"key": "projects/zed", "agents": [["zed-main", "front"], ["zed-engineer", "lead"]]}]}
J
mk "$T/before.json"; B=$(answers projects/lab lab-dune-new-scout lab-dune)
mk "$T/after.json";  A=$(answers projects/lab lab-dune-new-scout lab-dune)
is "before the rename: the project's name is the record's own" "$(grep '^stem' <<< "$B")" "stem: lab-dune"
is "before: a new name with the prefix belongs to the project" "$(grep '^owner' <<< "$B")" "owner: projects/lab"
X
is "before: the front agent of the prefix is the -main one" "$(grep '^front' <<< "$B")" "front: lab-dune-main"
is "before: the contact is the front agent" "$(grep '^contact' <<< "$B")" "contact: lab-dune-main|"
# the renamed agents, mapped back to the old names, make the old answers
M=$(printf '%s' "$A" | sed 's/orchid/lab-dune-main/g')
is "after the rename: every answer is the same (the front agent's new name is the front agent)" "$M" "$B"
is "after: the name its agents start with is unchanged" "$(grep '^stem' <<< "$A")" "stem: lab-dune"
is "after: a new name with the prefix still belongs to the project" "$(grep '^owner' <<< "$A")" "owner: projects/lab"
is "after: its role word is unchanged" "$(grep '^role' <<< "$A")" "role: new-scout"
is "after: the side-session prefix is unchanged" "$(grep '^side' <<< "$A")" "side: lab-dune"
is "after: the suggested name's prefix is unchanged" "$(grep '^naming' <<< "$A")" "naming: lab-dune"
is "after: the front agent of the prefix is the renamed front agent" "$(grep '^front' <<< "$A")" "front: orchid"
# one agent at a time, so each of the three renames is shown to change nothing alone
for one in front lead other; do
    case "$one" in
        front) ag='[["orchid", "front"], ["lab-dune-engineer", "lead"], ["lab-dune-scout", "other"]]' ;;
        lead)  ag='[["lab-dune-main", "front"], ["quill-2", "lead"], ["lab-dune-scout", "other"]]' ;;
        other) ag='[["lab-dune-main", "front"], ["lab-dune-engineer", "lead"], ["zzz", "other"]]' ;;
    esac
    printf '{"projects": [{"key": "projects/lab", "prefix": "lab-dune", "agents": %s}]}' "$ag" > "$T/one.json"; mk "$T/one.json"
    O=$(answers projects/lab lab-dune-new-scout lab-dune | sed 's/orchid/lab-dune-main/g')
    is "only the $one agent renamed: every answer is the same" "$O" "$B"
done
echo "== the same project with no agent_prefix: the name-derived answers, as before"
printf '{"projects": [{"key": "projects/lab", "agents": [["lab-dune-main", "front"], ["lab-dune-engineer", "lead"], ["lab-dune-scout", "other"]]}]}' > "$T/old.json"; mk "$T/old.json"
O=$(answers projects/lab lab-dune-new-scout lab-dune)
is "no agent_prefix: the answers equal the ones the record with the prefix gives, while its names are the old ones" "$O" "$(sed 's/^front: .*/front: /' <<< "$B")"
echo "== a record without agent_prefix gives exactly what the names gave, for each shape of project"
# <front agents, lead> → the stem the old rule gave: the first -main front's name, else the lead's, without its -main or -engineer ending
shape() {  # <label> <agents json> <the stem it gave before> <the owner of "<stem>-newbie", or none>
    printf '{"projects": [{"key": "projects/shp", "agents": %s}]}' "$2" > "$T/shape.json"; mk "$T/shape.json"
    local o stem got
    o=$(sx 'rec=$(project_record_agent projects/shp ghost-agent); sed -n 4p <<< "$rec"; sed -n 5p <<< "$rec"; contact_stem "$(sed -n 4p <<< "$rec")"')
    stem=$(sed -n 2p <<< "$o")
    is "$1: the stem is the namer's name without its ending (contact_stem of the namer, line 4)" "$stem" "$(sed -n 3p <<< "$o")"
    is "$1: that is what the name-derived rule gave" "$stem" "$3"
    if [ -n "$3" ]; then got=$(sx "project_for_name $3-newbie" | head -1); else got=none; fi
    [ "$4" = none ] && { [ "$got" = none ] || has "$got" "no project of the record"; } && ok "$1: the project of a new name: none" || is "$1: the project of a new name" "$got" "$4"
}
shape "a -main front and an -engineer lead" '[["ab-main", "front"], ["ab-engineer", "lead"]]' ab projects/shp
shape "a lead and no front" '[["cd-engineer", "lead"]]' cd projects/shp
shape "two -main fronts" '[["ef-main", "front"], ["gh-main", "front"], ["ef-engineer", "lead"]]' ef projects/shp
shape "a front that is no -main, and an -engineer lead" '[["ij-front", "front"], ["ij-engineer", "lead"]]' ij projects/shp
shape "a front that is no -main, and a lead that is no -engineer" '[["kl-front", "front"], ["kl-lead", "lead"]]' "" none
echo "== an agent_prefix that is no name is read as none"
for bad_prefix in '5' '""' '" "' '"two words"' '" pad"'; do
    printf '{"projects": [{"key": "projects/shp", "agents": [["ab-main", "front"], ["ab-engineer", "lead"]]}]}' > "$T/bp.json"
    python3 -I - "$T/bp.json" "$bad_prefix" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["projects"][0]["prefix"] = json.loads(sys.argv[2]); json.dump(d, open(sys.argv[1], "w"))
PY
    mk "$T/bp.json"
    is "agent_prefix $bad_prefix: the stem is the name-derived one" "$(sx 'project_record_agent projects/shp ghost-agent | sed -n 5p')" "ab"
done
echo "== the role word and the register command with no stem given keep reading the namer"
is "agent_role_word with the namer alone" "$(sx 'agent_role_word ab-newbie ab-main')" "newbie"
is "agent_role_word with an empty third argument: no project name, the last dash-part" "$(sx 'agent_role_word ab-new-bie ab-main ""')" "bie"
is "register_cmd with the namer alone" "$(sx "$SPAWN_FNS"'; register_cmd projects/shp back ab-newbie "a line" ab-main | grep -o -- "--role [^ ]*"')" "--role newbie"

[ "$fail" = 0 ] && echo "agentnames: pass" || echo "agentnames: FAIL"
exit "$fail"
