#!/usr/bin/env bash
# The auto spawn door (lib/op.sh THE AUTO SPAWN DOOR; lib/templates/auto-engineer-mandate.md; docs/stackshot-contracts.md interface 42):
# `sala op spawn --auto --item BOARD#N --project K --lead NAME --from stackshot-auto`, the one spawn that takes no owner's words, for the stackshot server.
# What is checked guards the fleet from a spawn nobody may start, never the wording of a line: the refusals, each with its own exit code and nothing
# queued, spawned or written (the switch off, no allowed source, a source that is not the allowed one, no ssh at all, a --from that is not stackshot-auto,
# a call that runs under a Claude process, a wrong shape, words given); a plain spawn and the same nine-word shape with no --auto still needing the owner's
# words; the caps sala counts again (one per project, four in all), an item that already has an engineer, a lead that is not on the project's agents map, a lead with no lane row;
# the accepted call (queued with the queue off: a marker in auto/, one tsv line with its header once, the name from the suggestion, role back, the lead's own lane,
# a TEXT mandate in the mandates folder that names the one item, the op log line `auto item`), the plan writing nothing, a cancel and a failed run freeing the place,
# and the runner asking again (the switch turned off after queueing: stuck, nothing spawned, no claude -p), then a run for real against the fake claude, a private
# tmux socket and a stub stackshot client: the pane is made on the lead's lane and the name is registered with stackshot through the gate.
# stackshot's project record is a file this suite writes; no real session, pane, page, message or unit is touched.
# Usage: bash tests/autospawn.sh   (exit 0 = pass; ~40 s)
# shellcheck disable=SC1090  # the lib/ files are sourced from "$LIB_<NAME>", found by lib_r (tests/lib.sh)
set -u
unset TMUX_PANE XDG_STATE_HOME SALA_SET SALA_SET_SELF SALA_RECYCLE SALA_RETRY_WORKER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_RELAUNCH_KIND \
      SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_OP_REBOOT SALA_OP_STUCK SALA_REBOOT_HOOKS SALA_NO_RELAUNCH SALA_SPAWN_REGISTER \
      SALA_AGENT_CHECK SALA_BACK_CWD SALA_SLACK_CWD SALA_OP_FROM SALA_OP_WORDS SALA_OP_ID SALA_OP_PLAN SALA_OP_AUTOSPAWN SALA_OP_AUTOSPAWN_FROM \
      SALA_OP_AUTOSPAWN_CAP_PROJECT SALA_OP_AUTOSPAWN_CAP_TOTAL SSH_CONNECTION SSH_CLIENT
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"   # short timings, ok/bad/waitfor, uuid, has, slurp; the lane variables unset
lib_r common.sh; export LIB_COMMON=$LIB_FILE
lib_r op.sh; export LIB_OP=$LIB_FILE
lib_r templates/auto-engineer-mandate.md; export LIB_AUTO_ENGINEER_MANDATE_MD=$LIB_FILE
export SALA_SCOPES="example demo gamma" SALA_DEFAULT_SCOPE=gamma SALA_PAGE_DIRS="projects example"
TD=""
cleanup() {   # the trap is set before the folder is made
    local p
    if [ -n "${SOCK:-}" ]; then $T kill-server 2>/dev/null; tmux_socket_rm; sleep 1; fi
    if [ -n "$TD" ]; then
        for p in $(pgrep -x claude); do [ "$TD/.local/share/claude/versions/9.9.9" -ef "/proc/$p/exe" ] && kill -9 "$p" 2>/dev/null; done
        rm -rf "$TD" 2>/dev/null
    fi; true
}; trap cleanup EXIT
TD=$(mktemp -d "${TMPDIR:-/tmp}/sala-autospawn.XXXXXX")
exec 8< "$TD"; flock -n 8 2>/dev/null   # systemd-tmpfiles' ageing skips a directory held with flock
export HOME="$TD"; export SALA_CONFIG=/dev/null SALA_TZ=Etc/UTC; COPY="$TD/salaroot"
mkdir -p "$HOME/.claude/sessions" "$HOME/.claude/projects/x" "$HOME/.local/bin" "$HOME/.local/share/tmux/resurrect" "$HOME/anc"
touch "$HOME/.claude/salamander-rc.stopped"      # no Remote Control server in the sandbox
mkdir -p "$HOME/.local/share/claude/versions"; cc -o "$HOME/.local/share/claude/versions/9.9.9" "$ROOT/tests/fake-claude.c" || { rm -rf "$HOME"; exit 1; }
ln -s "$HOME/.local/share/claude/versions/9.9.9" "$HOME/.local/bin/claude"
cat > "$HOME/.local/bin/systemd-run" <<'EOF'
#!/bin/bash
# the stub unit: records the line and runs nothing (the suite runs the operation itself, `op --run`)
echo "$*" >> "$HOME/systemd-run.txt"
exit 0
EOF
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
echo "$*" >> "$HOME/systemctl.txt"
case "$*" in *is-active*) echo inactive; exit 3 ;; *is-system-running*) echo running; exit 0 ;; *) exit 0 ;; esac
EOF
cat > "$HOME/fake-helper" <<'EOF'
#!/bin/bash
echo "run $(date +%s)" >> "$HOME/helper-runs.txt"; echo "SALA-OP: stuck the test helper does nothing"
EOF
# the project record (SALA_PROJECT_RECORD): rebuilt, fresh, from $HOME/listed.txt (key<TAB>name<TAB>mandate<TAB>front|back)
rebuild_rec() { python3 - "$HOME" > "$SALA_PROJECT_RECORD.new" <<'PY' && mv -f "$SALA_PROJECT_RECORD.new" "$SALA_PROJECT_RECORD"
import datetime, json, sys
home = sys.argv[1]; projects = {}; by_key = {}
def proj(k):
    if k not in by_key:
        pid = "prj_%08x" % (len(by_key) + 1); by_key[k] = pid
        projects[pid] = {"id": pid, "key": k, "keeper": "gamma-foo", "agents": {}}
    return projects[by_key[k]]
try:
    for ln in open(home + "/listed.txt"):
        if not ln.strip(): continue
        k, n, m, side = ln.rstrip("\n").split("\t")
        proj(k)["agents"][n] = {"front": side == "front", "role": n.rsplit("-", 1)[-1], "mandate_line": m}
except FileNotFoundError: pass
t = datetime.datetime.now(datetime.timezone.utc)
print(json.dumps({"schema": 1, "generated": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "projects": projects, "by_key": by_key}))
PY
}
# the stub stackshot client (SALA_STACKSHOT_CLIENT): `post project-agent` lists the agent in the fake record; `get project` reads it back
cat > "$HOME/fake-client.py" <<'PY'
import datetime, json, os, sys
home = os.environ["HOME"]; rec = os.environ["SALA_PROJECT_RECORD"]; a = sys.argv[1:]
open(home + "/client-calls.txt", "a").write(" ".join(a) + "\n")
def load(): return json.load(open(rec))
def save(d): d["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"); json.dump(d, open(rec, "w"))
def proj(d, key):
    pid = d["by_key"].get(key); return d["projects"].get(pid) if pid else None
if a[:2] == ["post", "project-agent"]:
    key, name = a[2], a[3]
    if os.path.exists(home + "/drop-listing"):   # stackshot says yes and its record never shows the name
        print(json.dumps({"project": key, "agent": name, "page_owed": False, "note": "registered"})); sys.exit(0)
    d = load(); p = proj(d, key); p["agents"][name] = {"front": "--front" in a, "role": a[a.index("--role") + 1], "mandate_line": a[a.index("--mandate") + 1]}; save(d)
    print(json.dumps({"project": key, "agent": name, "page_owed": False, "note": "registered"})); sys.exit(0)
if a[:2] == ["get", "project"]:
    p = proj(load(), a[2])
    if p is None: sys.stderr.write("stackshot: no such project [404]\n"); sys.exit(1)
    print(json.dumps(p)); sys.exit(0)
sys.stderr.write("fake client: unexpected %s\n" % " ".join(a)); sys.exit(2)
PY
chmod +x "$HOME/.local/bin/systemd-run" "$HOME/.local/bin/systemctl" "$HOME/fake-helper"
export PATH="$HOME/.local/bin:$PATH" FAKE_LOG="$HOME/fake.log"
POSTS="$HOME/posts.txt"; export SALA_NOTIFY_CMD="{ cat; echo '%%'; } >> $POSTS"
export SALA_BIN="$COPY/bin/salamander" SALA_ROOT="$COPY" SALA_AUTO_UPDATE=off SALA_AUTO_RECYCLE=off
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off
export SALA_PROJECT_RECORD="$HOME/projects.json" SALA_STACKSHOT_CLIENT="$HOME/fake-client.py" SALA_READBACK_WAIT=2 SALA_READBACK_POLL=1
export SALA_OP_CLAUDE="$HOME/fake-helper" SALA_OP_POLL=1 SALA_OP_LOCK_WAIT=5 SALA_OP_SWEEP_WAIT=60 SALA_OP_SETTLE_WAIT=60 SALA_OP_STUCK_TIME=30 SALA_OP_HELPER_CWD="$HOME"
SALA="$COPY/bin/salamander"; SOCK="sala-autospawn-$$"; T="tmux -L $SOCK -f /dev/null"
unset TMUX; export SALA_TMUX_SOCKET="${TMUX_TMPDIR:-/tmp}/tmux-$EUID/$SOCK"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
. "$LIB_COMMON"
OPS="$SALA_STATE_DIR/ops"; DONE="$OPS/done"; MANDATES="$SALA_STATE_DIR/mandates"; AUTO="$SALA_STATE_DIR/auto"; TSV="$SALA_STATE_DIR/autospawn.tsv"
export SALA_OP_QUEUE=off   # markers are taken and kept, nothing starts them (the suite runs one itself near the end)
mval() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$f" 2>/dev/null; }
mvals() { local f="$OPS/$1.op"; [ -f "$f" ] || f="$DONE/$1.op"; awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2)}' "$f" 2>/dev/null; }
aval() { awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$AUTO/$1" 2>/dev/null; }
nauto() { ls "$AUTO" 2>/dev/null | wc -l; }
nops() { ls "$OPS"/*.op 2>/dev/null | wc -l; }
nmand() { ls "$MANDATES"/*.md 2>/dev/null | wc -l; }
ntsv() { [ -f "$TSV" ] && wc -l < "$TSV" || echo 0; }
state() { printf '%s/%s/%s' "$(nauto)" "$(nops)" "$(ntsv)"; }   # markers/ops/tsv lines: what a refusal leaves unchanged
list() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "${4:-back}" >> "$HOME/listed.txt"; rebuild_rec; }
lane_set() { lane_write "$1" "$2"; }   # a lane row: the session's own lane
# the door's call, as the stackshot server makes it: over ssh from the allowed address, no pane
# The addresses here (203.0.113.x, 198.51.100.x, 192.0.2.x) are RFC 5737 documentation ranges: never a real host.
# The door reads the switch and the allowed peers ONLY from the config file at its fixed path (never the environment), and the ssh source from systemd-logind
# (the session of the call's own cgroup), wanting the session's sshd leader above the call; the caller's SSH_CONNECTION is never read. The production script has
# no test seam: this suite runs a COPY of bin/ and lib/ (in $HOME/salaroot, removed with the suite's folder) whose lib/op.sh has these functions redefined at its end:
# op_auto_conf_file (this suite's own config file, not the account's), op_auto_own_addrs (a list this suite writes), and op_auto_logind (the stand-in below while
# $HOME/peer.mode exists, else the real one renamed op_auto_logind_real). The stand-in prints the key=value lines loginctl would, from $HOME/peer.mode (Remote
# RemoteHost Service LeaderMode), where the leader is the nearest ancestor whose comm is sshd (a symlink to bash, standing in for the session leader) or a pid
# that is no ancestor. The real thing (a real ssh login, a real logind) is the section "a real ssh login" near the end; it skips when localhost ssh is not available.
mkdir -p "$HOME/fakebin" "$HOME/.config/salamander"; ln -sf "$(command -v bash)" "$HOME/fakebin/sshd"; FAKESSHD="$HOME/fakebin/sshd"
setconf() { printf '%s\n' "$@" > "$HOME/.config/salamander/config"; }   # <KEY=value…> → the door's config file holds exactly these
confdef() { setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9; }
confdef; echo 192.0.2.10 > "$HOME/own-addrs"
mkdir -p "$COPY" && cp -r "$ROOT/bin" "$ROOT/lib" "$ROOT/contrib" "$ROOT/mod" "$COPY/" || { echo "cannot copy the checkout"; exit 1; }
export COPY_COMMON="$COPY/${LIB_COMMON#"$ROOT"/}" COPY_OP="$COPY/${LIB_OP#"$ROOT"/}"   # the same files in the copy, which holds the stand-ins: never the checkout's
sed -i 's/^op_auto_logind() {/op_auto_logind_real() {/' "$COPY_OP"
cat >> "$COPY_OP" <<COPYEND
op_auto_conf_file() { printf '%s\n' "$HOME/.config/salamander/config"; }
op_auto_own_addrs() { cat "$HOME/own-addrs" 2>/dev/null; }
op_auto_logind() {
    [ -f "$HOME/peer.mode" ] || { op_auto_logind_real; return 0; }
    local remote host service lmode leader=2 p c st
    read -r remote host service lmode < "$HOME/peer.mode"
    if [ "\$lmode" = anc ]; then
        p=\$\$; leader=""
        while [ "\$p" -gt 1 ] 2>/dev/null; do
            read -r c < "/proc/\$p/comm"; [ "\$c" = sshd ] && { leader=\$p; break; }
            st=\$(<"/proc/\$p/stat"); st=\${st##*) }; set -- \$st; p=\$2
        done
    fi
    printf 'Remote=%s\nRemoteHost=%s\nService=%s\nLeader=%s\n' "\$remote" "\$host" "\$service" "\$leader"
}
COPYEND
peer() { printf '%s\n' "$1" > "$HOME/peer.mode"; }   # <Remote RemoteHost Service LeaderMode>
peer "yes 203.0.113.9 sshd anc"
door() {   # <op args> → OUT, RC; under the stand-in session leader, or from this shell with NOSSHD=1 (no sshd above the call)
    if [ "${NOSSHD:-}" = 1 ]; then OUT=$("$SALA" op "$@" 2>&1); RC=$?
    else OUT=$("$FAKESSHD" -c '"$0" op "$@"; exit $?' "$SALA" "$@" 2>&1); RC=$?; fi
}
call() { door spawn --auto --item "$1" --project "$2" --lead "$3" --from "${FROM:-stackshot-auto}"; }   # <item> <project> <lead>
: > "$HOME/listed.txt"
for k in foo bar baz qux quux; do list "projects/$k" "gamma-$k-engineer" "the lead of $k"; lane_set "gamma-$k-engineer" subscription-1; done
list projects/nolane gamma-nolane-engineer "a lead with no lane row"
tmux new-session -d -s keep-alive
tmux set-environment -g FAKE_LOG "$FAKE_LOG"
mkdir -p "$AUTO" && rmdir "$AUTO"   # the folder is the door's to make

echo "== lib/op.sh sourced under set -u (as the suites and the web tests do): SALA_ROOT unset still sources, and the template path follows SALA_ROOT when set"
OUT=$(env -i PATH="$PATH" HOME="$HOME" ROOT="$ROOT" LIB_COMMON="$LIB_COMMON" LIB_OP="$LIB_OP" bash -c 'set -u; . "$LIB_COMMON"; . "$LIB_OP"; printf "%s" "$SALA_AUTO_TEMPLATE"' 2>&1); RC=$?
[ "$RC" = 0 ] && [ "$OUT" -ef "$LIB_AUTO_ENGINEER_MANDATE_MD" ] && [ -r "$OUT" ] && ok "sourced with SALA_ROOT unset; the template is the checkout's own" || bad "unset SALA_ROOT: rc=$RC — $OUT"
OUT=$(env -i PATH="$PATH" HOME="$HOME" ROOT="$ROOT" SALA_ROOT=/elsewhere LIB_COMMON="$LIB_COMMON" LIB_OP="$LIB_OP" bash -c 'set -u; . "$LIB_COMMON"; . "$LIB_OP"; printf "%s" "$SALA_AUTO_TEMPLATE"' 2>&1)
[ "$OUT" = /elsewhere/lib/templates/auto-engineer-mandate.md ] && ok "SALA_ROOT set: the template path is under it" || bad "set SALA_ROOT: $OUT"

echo "== the door is closed: exit 10, nothing queued, spawned or written"
S0=$(state)
setconf SALA_OP_AUTOSPAWN=off SALA_OP_AUTOSPAWN_FROM=203.0.113.9; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "the auto spawn door is off here (SALA_OP_AUTOSPAWN=off in " && [ "$(state)" = "$S0" ] && ok "the switch off (the default is off too): exit 10, nothing written" || bad "off: rc=$RC state=$(state) — $OUT"
setconf SALA_OP_AUTOSPAWN_FROM=203.0.113.9; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "SALA_OP_AUTOSPAWN=off" && ok "the switch unset in the file: off by default" || bad "default: rc=$RC — $OUT"
setconf SALA_OP_AUTOSPAWN=on; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "SALA_OP_AUTOSPAWN_FROM is empty in " && [ "$(state)" = "$S0" ] && ok "no allowed source set: nobody" || bad "empty from: rc=$RC — $OUT"
confdef; peer "yes 198.51.100.7 sshd anc"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "does not take a call from 198.51.100.7" && [ "$(state)" = "$S0" ] && ok "another ssh source: refused" || bad "wrong source: rc=$RC — $OUT"
peer "yes 203.0.113.9 sshd anc"
echo "== the source is what logind recorded for the ssh login, never the caller's own environment"
SSH_CONNECTION="203.0.113.9 50123 203.0.113.1 22" SSH_CLIENT="203.0.113.9 50123 22" NOSSHD=1 call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "over ssh" && [ "$(state)" = "$S0" ] && ok "a plain shell that sets SSH_CONNECTION and SSH_CLIENT to the allowed address: refused" || bad "spoofed env: rc=$RC — $OUT"
rm -f "$HOME/det.rc" "$HOME/det.out"
"$FAKESSHD" -c 'setsid -f bash -c "\"\$0\" op spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto > \"\$1\" 2>&1; echo \$? > \"\$2\"" "$0" "$1" "$2"' "$SALA" "$HOME/det.out" "$HOME/det.rc"
for _ in $(seq 1 40); do [ -s "$HOME/det.rc" ] && break; sleep 0.5; done
[ "$(cat "$HOME/det.rc" 2>/dev/null)" = 10 ] && has "$(cat "$HOME/det.out")" "over ssh" && [ "$(state)" = "$S0" ] && ok "a job detached with setsid (adopted by init, the session leader gone from its ancestry): refused" || bad "setsid: rc=$(cat "$HOME/det.rc" 2>/dev/null) — $(cat "$HOME/det.out" 2>/dev/null)"
peer "yes 203.0.113.9 sshd bogus"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && [ "$(state)" = "$S0" ] && ok "a process named sshd that logind does not name as the session's leader (a symlink named sshd): refused" || bad "forged sshd: rc=$RC — $OUT"
peer "no 203.0.113.9 sshd anc"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && [ "$(state)" = "$S0" ] && ok "a local (Remote=no) login: refused" || bad "local login: rc=$RC — $OUT"
peer "yes 203.0.113.9 login anc"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && [ "$(state)" = "$S0" ] && ok "a remote login that is not sshd's: refused" || bad "service: rc=$RC — $OUT"
peer "yes  sshd anc"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && [ "$(state)" = "$S0" ] && ok "no peer address recorded: refused" || bad "no host: rc=$RC — $OUT"
peer "yes 203.0.113.9 sshd anc"; PEERSAVE=$(cat "$HOME/peer.mode"); rm -f "$HOME/peer.mode"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && [ "$(state)" = "$S0" ] && ok "no logind answer for this process (no stand-in, no login session of the suite's own that names the allowed address): refused, the door fails closed" || bad "no logind: rc=$RC — $OUT"
peer "$PEERSAVE"
echo "== the switch and the allowed peer come from the config file only; a loopback or own address there shuts the door"
setconf SALA_OP_AUTOSPAWN=off SALA_OP_AUTOSPAWN_FROM=203.0.113.9
SALA_OP_AUTOSPAWN=on call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "SALA_OP_AUTOSPAWN=off in $HOME/.config/salamander/config" && has "$OUT" "in the environment are ignored for the auto spawn door" && [ "$(state)" = "$S0" ] && ok "SALA_OP_AUTOSPAWN=on in the environment, off in the file: refused, and the message says the environment is ignored" || bad "env switch: rc=$RC — $OUT"
confdef; peer "yes 198.51.100.7 sshd anc"
SALA_OP_AUTOSPAWN_FROM=198.51.100.7 call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "does not take a call from 198.51.100.7" && has "$OUT" "in the environment are ignored" && [ "$(state)" = "$S0" ] && ok "SALA_OP_AUTOSPAWN_FROM naming the real peer in the environment: refused, the file's address counts" || bad "env from: rc=$RC — $OUT"
peer "yes 203.0.113.9 sshd anc"
printf 'SALA_OP_AUTOSPAWN=on\nSALA_OP_AUTOSPAWN_FROM=203.0.113.9\n' > "$HOME/other-config"; setconf SALA_OP_AUTOSPAWN=off
SALA_CONFIG="$HOME/other-config" call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "SALA_OP_AUTOSPAWN=off" && [ "$(state)" = "$S0" ] && ok "SALA_CONFIG pointing at another file that turns it on: ignored, refused" || bad "SALA_CONFIG: rc=$RC — $OUT"
confdef
for a in 127.0.0.1 ::1 127.5.5.5; do
    setconf SALA_OP_AUTOSPAWN=on "SALA_OP_AUTOSPAWN_FROM=$a"; peer "yes $a sshd anc"; call ops#101 projects/foo gamma-foo-engineer
    [ "$RC" = 10 ] && has "$OUT" "$a is a loopback address" && [ "$(state)" = "$S0" ] && ok "the config names $a (a loopback address) and the peer is $a: refused with a sentence" || bad "loopback $a: rc=$RC — $OUT"
done
setconf SALA_OP_AUTOSPAWN=on "SALA_OP_AUTOSPAWN_FROM=203.0.113.9 192.0.2.10"; peer "yes 192.0.2.10 sshd anc"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "192.0.2.10 is an address of this box" && [ "$(state)" = "$S0" ] && ok "the config lists an address of this box among others: refused, whoever the peer is" || bad "own address: rc=$RC — $OUT"
: > "$HOME/own-addrs"; setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9; peer "yes 203.0.113.9 sshd anc"; call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "own addresses cannot be listed" && [ "$(state)" = "$S0" ] && ok "this box's addresses cannot be listed: refused (fails closed)" || bad "no own addrs: rc=$RC — $OUT"
echo 192.0.2.10 > "$HOME/own-addrs"; confdef; peer "yes 203.0.113.9 sshd anc"
door --plan spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto
[ "$RC" = 0 ] && has "$OUT" "plan only" && ok "a non-local address in the file and the same peer from logind: accepted" || bad "non-local accepted: rc=$RC — $OUT"
sed -n '/^op_auto_conf_file() {/,/^}/p' "$LIB_OP" > "$HOME/conffile.fn"
OUT=$(HOME=/nonexistent XDG_CONFIG_HOME=/nonexistent SALA_CONFIG=/nonexistent bash -c '. "$1"; op_auto_conf_file' x "$HOME/conffile.fn"); [ "$OUT" = "$(getent passwd "$(id -u)" | cut -d: -f6)/.config/salamander/config" ] && ok "the real config path is the password database's home, not \$HOME, SALA_CONFIG or XDG_*" || bad "conf path: $OUT"
SSH_CONNECTION="198.51.100.7 50123 203.0.113.1 22" door --plan spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto
[ "$RC" = 0 ] && has "$OUT" "plan only" && ok "the allowed address from logind, whatever the caller's own SSH_CONNECTION says: accepted" || bad "accepted: rc=$RC — $OUT"
FROM=somebody call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "takes --from stackshot-auto, not 'somebody'" && has "$OUT" "sala op spawn --auto --item BOARD#N --project projects/KEY --lead NAME --from stackshot-auto" && [ "$(state)" = "$S0" ] && ok "another --from: refused, and the message names the right shape" || bad "from: rc=$RC — $OUT"
FROM=stackshot-auto2 call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "not 'stackshot-auto2'" && ok "--from must be exactly stackshot-auto" || bad "from near miss: rc=$RC — $OUT"
# a call that runs under a Claude process (a session's pane): the fake ancestor is a script named claude
printf '#!/bin/bash\n"%s" op spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto\n' "$SALA" > "$HOME/anc/claude"; chmod +x "$HOME/anc/claude"
OUT=$("$FAKESSHD" -c '"$HOME/anc/claude"; exit $?' 2>&1); RC=$?   # under the allowed sshd too: the source passes, the Claude process above does not
[ "$RC" = 10 ] && has "$OUT" "never a session's pane" && [ "$(state)" = "$S0" ] && ok "a call under a Claude process: refused, exit 10" || bad "pane: rc=$RC — $OUT"
TMUX_PANE=%1 call ops#101 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && has "$OUT" "never a session's pane" && ok "a call with TMUX_PANE set: refused" || bad "TMUX_PANE: rc=$RC — $OUT"
grep -q 'op refused: spawn by stackshot-auto: the auto spawn door' "$SALA_LOG_DIR/salamander-op.log" 2>/dev/null && ok "a refusal leaves its op log line" || bad "no refusal line in the op log"
[ "$(nmand)" = 0 ] && ok "no mandate file was written by any refusal of the door" || bad "mandates left: $(ls "$MANDATES")"

echo "== the call's shape: exit 2, and the message names the right one"
door spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto --words "go on"
[ "$RC" = 2 ] && has "$OUT" "takes no words" && ok "--words with the door: refused" || bad "words: rc=$RC — $OUT"
door spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --name x --from stackshot-auto
[ "$RC" = 2 ] && has "$OUT" "not '--name'" && has "$OUT" "--from stackshot-auto" && ok "--name: sala picks the name, and the message names the right shape" || bad "name flag: rc=$RC — $OUT"
door spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --mandate hi --from stackshot-auto
[ "$RC" = 2 ] && has "$OUT" "not '--mandate'" && ok "--mandate: sala writes it" || bad "mandate flag: rc=$RC — $OUT"
door spawn gamma-foo-new --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto
[ "$RC" = 2 ] && has "$OUT" "not 'gamma-foo-new'" && ok "a NAME given: refused" || bad "name arg: rc=$RC — $OUT"
door spawn --auto --item ops#101 --project projects/foo --from stackshot-auto
[ "$RC" = 2 ] && has "$OUT" "needs --item, --project and --lead" && ok "no --lead: refused" || bad "no lead: rc=$RC — $OUT"
door spawn --auto --item notanitem --project projects/foo --lead gamma-foo-engineer --from stackshot-auto
[ "$RC" = 2 ] && has "$OUT" "is not a board item id" && ok "a bad item id: refused" || bad "bad item: rc=$RC — $OUT"
door revive --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto
[ "$RC" != 0 ] && [ "$(state)" = "$S0" ] && ok "another verb with the door's flags: nothing queued" || bad "revive --auto: rc=$RC state=$(state) — $OUT"
[ "$(state)" = "$S0" ] && ok "every refusal so far left no marker, op, mandate or tsv line" || bad "state changed: $(state) (was $S0)"

echo "== every other spawn still needs the owner's words"
door spawn gamma-foo-plain --project projects/foo --role back --mandate "do the thing" --from somebody
[ "$RC" != 0 ] && has "$OUT" "no --words" && [ "$(state)" = "$S0" ] && ok "a plain spawn with no words: refused" || bad "plain spawn: rc=$RC — $OUT"
door spawn gamma-foo-plain --project projects/foo --role back --mandate "do the thing" --lane subscription-1 --from stackshot-auto
[ "$RC" != 0 ] && has "$OUT" "no --words" && [ "$(state)" = "$S0" ] && ok "the door's own nine-word shape without --auto: refused" || bad "nine words, no auto: rc=$RC — $OUT"
door spawn gamma-foo-plain --auto --project projects/foo --role back --mandate "do the thing" --lane subscription-1 --from stackshot-auto
[ "$RC" = 2 ] && [ "$(state)" = "$S0" ] && ok "--auto with a hand-made spawn: refused, exit 2 (the old --auto-from-a-shell path for a spawn is closed)" || bad "auto hand-made: rc=$RC state=$(state) — $OUT"
setconf SALA_OP_AUTOSPAWN=off; door spawn gamma-foo-plain --project projects/foo --role back --mandate "do the thing" --lane subscription-1 --from stackshot-auto; confdef
[ "$RC" != 0 ] && [ "$(state)" = "$S0" ] && ok "the switch on or off does not open a plain spawn" || bad "plain with switch: rc=$RC — $OUT"

rm -f "$MANDATES"/*.md   # a plain spawn refused for want of words leaves its TEXT mandate file (the queue's own behaviour, not the door's)
echo "== the lead and its lane"
call ops#101 projects/foo gamma-foo-ghost
[ "$RC" = 13 ] && has "$OUT" "'gamma-foo-ghost' is not on projects/foo's agents map" && [ "$(state)" = "$S0" ] && ok "a lead not on the project's agents map: exit 13" || bad "ghost lead: rc=$RC — $OUT"
call ops#101 projects/bar gamma-foo-engineer
[ "$RC" = 13 ] && ok "a lead of another project: exit 13" || bad "other project lead: rc=$RC — $OUT"
call ops#101 projects/nolane gamma-nolane-engineer
[ "$RC" = 14 ] && has "$OUT" "has no lane row" && [ "$(state)" = "$S0" ] && ok "a lead with no lane row: exit 14, nothing spawned" || bad "no lane: rc=$RC — $OUT"

echo "== the plan writes nothing"
rm -rf "$AUTO"   # earlier refusals made the folder; the plan must not make it
FSNAP=$(find "$SALA_STATE_DIR" 2>/dev/null | grep -v "$SALA_LOG_DIR" | sort | md5sum)
door --plan spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto
[ "$(find "$SALA_STATE_DIR" 2>/dev/null | grep -v "$SALA_LOG_DIR" | sort | md5sum)" = "$FSNAP" ] && [ -z "$(find "$AUTO" 2>/dev/null)" ] && ok "--plan made nothing at all: no auto folder, no lock file, no other file (find)" || bad "plan wrote: $(find "$AUTO" 2>&1 | head -3)"
[ "$RC" = 0 ] && has "$OUT" "plan only: nothing queued" && has "$OUT" "--role back" && has "$OUT" "--lane subscription-1" && [ "$(state)" = "$S0" ] && [ "$(nmand)" = 0 ] && ok "--plan: every check, the spawn it would queue, no marker, op, mandate or tsv line" || bad "plan: rc=$RC state=$(state) — $OUT"
setconf SALA_OP_AUTOSPAWN=off; door --plan spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto; confdef
[ "$RC" = 10 ] && ok "--plan with the switch off: the same refusal" || bad "plan off: rc=$RC — $OUT"

echo "== the accepted call"
call ops#101 projects/foo gamma-foo-engineer
OP1=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); N1=$(mval "$OP1" arg)
[ "$RC" = 0 ] && [ -n "$OP1" ] && has "$OUT" "from stackshot-auto" && ok "queued: $OP1" || bad "accepted: rc=$RC — $OUT"
[ "$(nauto)" = 1 ] && [ -f "$AUTO/$N1" ] && [ "$(aval "$N1" item)" = ops#101 ] && [ "$(aval "$N1" project)" = projects/foo ] && [ "$(aval "$N1" lead)" = gamma-foo-engineer ] && [ "$(aval "$N1" name)" = "$N1" ] && [ "$(aval "$N1" lane)" = subscription-1 ] && [ "$(aval "$N1" op)" = "$OP1" ] && [ -n "$(aval "$N1" ts)" ] \
    && ok "the marker auto/$N1 carries item, project, lead, name, lane, ts and op" || bad "marker: $(cat "$AUTO/$N1" 2>/dev/null | paste -sd' ' -)"
case "$N1" in gamma-foo-?*) ok "the name is the suggestion for the project's back agent ($N1)" ;; *) bad "name: $N1" ;; esac
[ "$(mvals "$OP1" arg | sed -n 2,6p | paste -sd' ' -)" = "--project projects/foo --role back --mandate" ] && [ "$(mvals "$OP1" arg | sed -n 8,9p | paste -sd' ' -)" = "--lane subscription-1" ] && ok "the spawn: --project, --role back, --mandate FILE, the lead's own lane" || bad "args: $(mvals "$OP1" arg | paste -sd' ' -)"
M1=$(mvals "$OP1" arg | sed -n 7p)
[ -f "$M1" ] && grep -q 'ops#101' "$M1" && grep -q 'gamma-foo-engineer' "$M1" && grep -q "$N1" "$M1" && ! grep -q '@[A-Z]*@' "$M1" && grep -q 'nothing else' "$M1" && grep -q 'retire when' "$M1" \
    && ok "the mandate file names the one item, the lead and the engineer, and says it retires when the item closes" || bad "mandate: $(cat "$M1" 2>/dev/null | head -5)"
[ "$(mval "$OP1" auto)" = 1 ] && [ "$(mval "$OP1" from)" = stackshot-auto ] && [ -z "$(mval "$OP1" words)" ] && [ "$(mval "$OP1" autospawn)" = "$N1" ] && [ "$(mval "$OP1" nowords)" = "auto item ops#101" ] && [ "$(mval "$OP1" item)" = ops#101 ] && ok "the op marker: auto=1, from stackshot-auto, no words, the note, the engineer's name" || bad "op marker: $(cat "$OPS/$OP1.op" | paste -sd'|' -)"
[ "$(sed -n 1p "$TSV")" = "$(printf 'ts_iso\tverb\titem\tlead\tname\tlane\top_id\tautopeer')" ] && [ "$(ntsv)" = 2 ] && [ "$(sed -n 2p "$TSV" | cut -f2-8)" = "$(printf 'spawn\tops#101\tgamma-foo-engineer\t%s\tsubscription-1\t%s\t203.0.113.9' "$N1" "$OP1")" ] && [[ $(sed -n 2p "$TSV" | cut -f1) == 20*T* ]] \
    && ok "autospawn.tsv: the header and one line (ts_iso, spawn, item, lead, name, lane, op id, autopeer)" || bad "tsv: $(cat "$TSV")"
grep -q "op $OP1 queued by stackshot-auto: .*auto item ops#101" "$SALA_LOG_DIR/salamander-op.log" && ok "the op log's queued line carries the reason: auto item ops#101" || bad "op log: $(tail -3 "$SALA_LOG_DIR/salamander-op.log")"

echo "== the caps and the item, counted again by sala"
S1=$(state)
call ops#101 projects/bar gamma-bar-engineer
[ "$RC" = 12 ] && has "$OUT" "ops#101 already has an auto engineer ($N1)" && [ "$(state)" = "$S1" ] && ok "an item that already has an engineer: exit 12" || bad "item twice: rc=$RC — $OUT"
call ops#102 projects/foo gamma-foo-engineer
[ "$RC" = 11 ] && has "$OUT" "projects/foo already has an auto engineer (at most 1 per project)" && [ "$(state)" = "$S1" ] && ok "a second engineer for one project: exit 11" || bad "project cap: rc=$RC — $OUT"
for k in bar baz qux; do n=$((103 + $(echo bar baz qux | tr ' ' '\n' | grep -n "^$k$" | cut -d: -f1))); call "ops#$n" "projects/$k" "gamma-$k-engineer"; [ "$RC" = 0 ] || bad "project $k: rc=$RC — $OUT"; done
[ "$(nauto)" = 4 ] && ok "four projects, four engineers" || bad "markers: $(nauto)"
S4=$(state)
call ops#200 projects/quux gamma-quux-engineer
[ "$RC" = 11 ] && has "$OUT" "4 auto engineers are working already" && [ "$(state)" = "$S4" ] && ok "a fifth engineer in all: exit 11, nothing written" || bad "total cap: rc=$RC — $OUT"
setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_CAP_TOTAL=5; call ops#200 projects/quux gamma-quux-engineer; confdef
[ "$RC" = 0 ] && [ "$(nauto)" = 5 ] && ok "the cap is a setting (SALA_OP_AUTOSPAWN_CAP_TOTAL)" || bad "cap setting: rc=$RC — $OUT"
OP5=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); N5=$(mval "$OP5" arg)

echo "== a spawn that does not happen gives its place back"
"$SALA" op --cancel "$OP5" >/dev/null 2>&1; RC=$?
[ "$RC" = 0 ] && [ ! -e "$AUTO/$N5" ] && [ "$(nauto)" = 4 ] && ok "a cancelled operation drops its marker" || bad "cancel: rc=$RC markers=$(ls "$AUTO" | paste -sd' ' -)"
call ops#200 projects/quux gamma-quux-engineer
[ "$RC" = 11 ] && ok "...and the cap counts it free again (four are still working)" || bad "after cancel: rc=$RC — $OUT"
OP2=$(ls "$OPS"/*.op | head -n 2 | tail -n 1 | sed 's#.*/##; s#\.op$##'); N2=$(mval "$OP2" arg)

echo "== the runner asks again"
setconf SALA_OP_AUTOSPAWN=off SALA_OP_AUTOSPAWN_FROM=203.0.113.9; "$SALA" op --run "$OP1" >/dev/null 2>&1; confdef
[ "$(mval "$OP1" state)" = stuck ] && has "$(mval "$OP1" result)" "the auto spawn door is off now" && has "$(mval "$OP1" result)" "nothing was spawned" && [ ! -e "$AUTO/$N1" ] && ! tmux has-session -t "=$N1" 2>/dev/null && ok "the switch turned off after queueing: stuck, nothing spawned, the place freed" || bad "run off: state=$(mval "$OP1" state) result=$(mval "$OP1" result) markers=$(ls "$AUTO" | paste -sd' ' -)"
[ ! -s "$HOME/helper-runs.txt" ] && ok "no claude -p helper was started for it" || bad "the helper ran"
# a hand-edited marker: the shape the door builds is the only one that passes with no words
cp "$OPS/$OP2.op" "$HOME/op2.bak"; sed -i 's/^arg=--role$/arg=--role/; s/^arg=back$/arg=front/' "$OPS/$OP2.op"
"$SALA" op --run "$OP2" >/dev/null 2>&1
[ "$(mval "$OP2" state)" = stuck ] && ! tmux has-session -t "=$N2" 2>/dev/null && ok "a marker edited to another role: stuck, nothing spawned" || bad "edited marker: state=$(mval "$OP2" state) result=$(mval "$OP2" result)"

echo "== markers: every end gives the place back, only whole markers count, a sweep frees the rest"
OPLOG="$SALA_LOG_DIR/salamander-op.log"
oldts() { sed -i "s/^ts=.*/ts=$(( $(date +%s) - 7200 ))/" "$AUTO/$1"; }   # a marker two hours old
rm -rf "$AUTO" "$OPS"/*.op; mkdir -p "$AUTO"   # (a queued spawn still names its session, so the queued ops go with the markers)
printf 'item=zz#1\n' > "$AUTO/stray.tmp"; printf 'nothing useful\n' > "$AUTO/junk"
i=400; for k in foo bar baz qux; do i=$((i + 1)); call "ops#$i" "projects/$k" "gamma-$k-engineer"; [ "$RC" = 0 ] || bad "marker section, $k: rc=$RC — $OUT"; done
[ ! -e "$AUTO/stray.tmp" ] && ok "a stray name.tmp is removed at the door call" || bad "stray tmp is still there"
[ "$(grep -l '^op=' "$AUTO"/* 2>/dev/null | wc -l)" = 4 ] && [ -e "$AUTO/junk" ] && ok "four whole markers were taken beside a malformed file: it is not counted (the cap of four was not used up by it)" || bad "markers: $(ls "$AUTO" | paste -sd' ' -)"
rm -f "$AUTO/junk"
OPA=$(sed -n 's/^op=//p' "$(grep -l '^project=projects/foo$' "$AUTO"/* | head -n 1)"); NA=$(mval "$OPA" arg)
# the shape of the queued spawn is broken after queueing: op_stuck's own end (no run) gives the place back
sed -i '/^arg=subscription-1$/d' "$OPS/$OPA.op"
"$SALA" op --run "$OPA" >/dev/null 2>&1
[ "$(mval "$OPA" state)" = stuck ] && [ ! -e "$AUTO/$NA" ] && ok "op_stuck (the marker does not fit the verb's shape): the place is given back" || bad "shape stuck: state=$(mval "$OPA" state) marker=$([ -e "$AUTO/$NA" ] && echo kept || echo gone)"
call ops#411 projects/foo gamma-foo-engineer
[ "$RC" = 0 ] && ok "...and the project can have an engineer again" || bad "after stuck: rc=$RC — $OUT"
OPB=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NB=$(mval "$OPB" arg)
# a spawn that fails after its session was made (the name is taken here): the marker is kept, the log says so, the sweep gives it back later
tmux new-session -d -s "$NB"
"$SALA" op --run "$OPB" >/dev/null 2>&1
[ "$(mval "$OPB" state)" = stuck ] && [ -f "$AUTO/$NB" ] && grep -q "auto marker $NB kept" "$OPLOG" && ok "a nonzero spawn with a live session of that name keeps its marker, and says so in the op log" || bad "partial: state=$(mval "$OPB" state) marker=$([ -e "$AUTO/$NB" ] && echo kept || echo gone)"
oldts "$NB"; call ops#421 projects/quux gamma-quux-engineer
[ -f "$AUTO/$NB" ] && ok "an old marker whose session is live is not swept" || bad "swept a live session's marker"
tmux kill-session -t "=$NB"
call ops#422 projects/quux gamma-quux-engineer
[ ! -e "$AUTO/$NB" ] && grep -q "auto marker $NB swept" "$OPLOG" && ok "no live session and an op that never reached done (SALA_OP_AUTOSPAWN_TTL_MIN, 30): swept at the next door call and logged" || bad "sweep: marker=$([ -e "$AUTO/$NB" ] && echo kept || echo gone)"
# a queued spawn whose runner was killed: young stays, old goes
NQ1=$(for f in "$AUTO"/*; do [ "$(sed -n 's/^project=//p' "$f")" = projects/bar ] && basename "$f"; done | head -n 1)
[ -n "$NQ1" ] && ok "a young marker of a queued op is kept ($NQ1)" || bad "young marker missing"
oldts "$NQ1"; call ops#423 projects/quux gamma-quux-engineer
[ ! -e "$AUTO/$NQ1" ] && ok "the same marker two hours old, its op never done and no live session: swept (a killed runner)" || bad "old queued marker kept"
# a marker whose op reached done: kept while its session lives, swept (even young) once the session is gone
NQ2=$(for f in "$AUTO"/*; do [ "$(sed -n 's/^project=//p' "$f")" = projects/baz ] && basename "$f"; done | head -n 1); OQ2=$(sed -n 's/^op=//p' "$AUTO/$NQ2")
if grep -q '^state=' "$OPS/$OQ2.op"; then sed -i 's/^state=.*/state=done/' "$OPS/$OQ2.op"; else echo state=done >> "$OPS/$OQ2.op"; fi
tmux new-session -d -s "$NQ2"
oldts "$NQ2"; call ops#424 projects/quux gamma-quux-engineer
[ -e "$AUTO/$NQ2" ] && ok "an old marker whose op is done and whose session is live is kept (the engineer's place)" || bad "live done marker swept"
tmux kill-session -t "=$NQ2"
# the lock: one that cannot be opened or taken refuses the call (never proceeds unlocked)
S5=$(state); rm -f "$AUTO/.lock"; mkdir "$AUTO/.lock"
call ops#425 projects/foo gamma-foo-engineer
[ "$RC" = 1 ] && has "$OUT" "could not open the auto spawn lock" && [ "$(state)" = "$S5" ] && ok "a lock file that cannot be opened: refused, nothing queued" || bad "lock open: rc=$RC — $OUT"
rmdir "$AUTO/.lock"
( flock -x "$AUTO/.lock" sleep 13 ) & HOLD=$!; sleep 1
call ops#425 projects/foo gamma-foo-engineer
[ "$RC" = 1 ] && has "$OUT" "could not take the auto spawn lock within 10 s" && [ "$(state)" = "$S5" ] && ok "a lock held by another call for longer than 10 s: refused, nothing queued" || bad "lock held: rc=$RC — $OUT"
wait "$HOLD" 2>/dev/null

echo "== a real ssh login: the address is logind's record of the login (no stand-in), a forged SSH_CONNECTION changes nothing"
SSHO="-o BatchMode=yes -o ConnectTimeout=5 -o UserKnownHostsFile=/dev/null -o StrictHostKeyChecking=no -o LogLevel=ERROR"
if [ ! -x /usr/bin/loginctl ] && [ ! -x /bin/loginctl ]; then echo "  skip: no loginctl here, so no real ssh login can be checked"
elif ! ssh $SSHO localhost true >/dev/null 2>&1; then echo "  skip: ssh to localhost is not available here (no sshd listening or no key); the stand-in cases above ran, this real one did not"
else
    rm -f "$HOME/peer.mode"   # no stand-in: the copy's door asks the real logind
    export -p | grep '^declare -x' | grep -v -E '^declare -x (SSH_|TMUX|PWD=|OLDPWD=|SHLVL=|_=|BASH)' > "$HOME/sshenv.sh"
    sshplan() {   # <forged SSH_CONNECTION value or empty> → OUT, RC of a real `ssh localhost sala op --plan spawn --auto …` (the copy reads its fixed config file in this suite's folder)
        OUT=$(ssh $SSHO localhost "${1:+SSH_CONNECTION='$1' SSH_CLIENT='${1% * *}'} bash -c '. \"$HOME/sshenv.sh\"; \"$SALA\" op --plan spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto; exit \$?'" 2>&1); RC=$?
    }
    S6=$(state)
    setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=127.0.0.1; : > "$HOME/own-addrs"
    sshplan ""
    [ "$RC" = 10 ] && has "$OUT" "names a local source (127.0.0.1 is a loopback address)" && ok "a real ssh login to this box with the config naming 127.0.0.1: refused (the self-ssh case never passes)" || bad "real ssh, loopback config: rc=$RC — $OUT"
    setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=198.51.100.7
    sshplan ""
    [ "$RC" = 10 ] && has "$OUT" "does not take a call from 127.0.0.1" && ok "the same login with another allowed address: refused, naming logind's record of the peer" || bad "real ssh, other address: rc=$RC — $OUT"
    sshplan "198.51.100.7 1 2 3"
    [ "$RC" = 10 ] && has "$OUT" "does not take a call from 127.0.0.1" && ok "a forged SSH_CONNECTION on the ssh command line naming the allowed address changes nothing: refused" || bad "real ssh, forged allowed: rc=$RC — $OUT"
    OUT=$(env -u SSH_CONNECTION -u SSH_CLIENT bash -c ". \"$HOME/sshenv.sh\"; export SSH_CONNECTION='198.51.100.7 1 2 3'; \"$SALA\" op --plan spawn --auto --item ops#101 --project projects/foo --lead gamma-foo-engineer --from stackshot-auto" 2>&1); RC=$?
    [ "$RC" = 10 ] && ok "a local shell here (this suite's own) with SSH_CONNECTION forged to the allowed address: refused" || bad "local shell forged: rc=$RC — $OUT"
    [ "$(state)" = "$S6" ] && ok "none of these wrote or queued anything" || bad "state changed: $S6 -> $(state)"
    setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9; peer "yes 203.0.113.9 sshd anc"; echo 192.0.2.10 > "$HOME/own-addrs"
fi

echo "== the engineer's name is <lead>-N (lowest free N from 2); its model and effort are the lead's; the log carries the peer"
resetauto() { rm -rf "$AUTO" "$OPS"/*.op; }   # a queued spawn still names its session, so a section that drops the markers drops the queued ops too
resetauto; rm -f "$TSV"
setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_CAP_PROJECT=5 SALA_OP_AUTOSPAWN_CAP_TOTAL=20
for k in numa numb nume; do list "projects/$k" "gamma-$k-engineer" "the lead of $k"; lane_set "gamma-$k-engineer" subscription-1; done
list projects/numb gamma-numb-engineer-2 "a second lead"; lane_set gamma-numb-engineer-2 subscription-1
list projects/numc gamma-numc-engineer-2 "a lead named with a number"; lane_set gamma-numc-engineer-2 subscription-1
nameof() { mval "$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")" arg; }   # the engineer's name in the queued spawn
call ops#501 projects/numa gamma-numa-engineer; NA1=$(nameof)
[ "$RC" = 0 ] && [ "$NA1" = gamma-numa-engineer-2 ] && ok "the first engineer of a lead is <lead>-2, never a random word" || bad "first number: rc=$RC name=$NA1 — $OUT"
call ops#502 projects/numa gamma-numa-engineer; NA2=$(nameof)
[ "$RC" = 0 ] && [ "$NA2" = gamma-numa-engineer-3 ] && ok "the next one (the first only queued, holding its marker) is -3" || bad "second number: rc=$RC name=$NA2 — $OUT"
call ops#503 projects/numa gamma-numa-engineer; NA3=$(nameof)
[ "$RC" = 0 ] && [ "$NA3" = gamma-numa-engineer-4 ] && ok "and -4" || bad "third number: rc=$RC name=$NA3 — $OUT"
"$SALA" op --cancel "$(aval "$NA1" op)" >/dev/null 2>&1; call ops#504 projects/numa gamma-numa-engineer; NA4=$(nameof)
[ "$RC" = 0 ] && [ "$NA4" = gamma-numa-engineer-2 ] && ok "a freed number is used again (-2 was cancelled, -3 and -4 are held)" || bad "reuse: rc=$RC name=$NA4 — $OUT"
"$SALA" op --cancel "$(aval "$NA4" op)" >/dev/null 2>&1; tmux new-session -d -s gamma-numa-engineer-2; call ops#505 projects/numa gamma-numa-engineer; NA5=$(nameof)
[ "$RC" = 0 ] && [ "$NA5" = gamma-numa-engineer-5 ] && ok "a live session of that name keeps the number taken (-5 follows the held -3 and -4)" || bad "live: rc=$RC name=$NA5 — $OUT"
tmux kill-session -t =gamma-numa-engineer-2 2>/dev/null
call ops#506 projects/numb gamma-numb-engineer-2; NB1=$(nameof)
[ "$RC" = 0 ] && [ "$NB1" = gamma-numb-engineer-3 ] && ok "a lead named <x>-2 where <x> is itself a lead gets <x>-3" || bad "lead -2: rc=$RC name=$NB1 — $OUT"
call ops#507 projects/numc gamma-numc-engineer-2; NC1=$(nameof)
[ "$RC" = 0 ] && [ "$NC1" = gamma-numc-engineer-2-2 ] && ok "a lead named <x>-2 where <x> is no lead: the whole name is the base" || bad "lead -2 alone: rc=$RC name=$NC1 — $OUT"
resetauto
# the machine's name lists (tests/nameown.sh has the rest): the door passes over a number another machine owns, and a refusal says which list
printf 'gamma-numa-engineer-2\n' > "$HOME/never-names"; : > "$HOME/only-names"
SALA_NEVER_START_FILE="$HOME/never-names" call ops#508 projects/numa gamma-numa-engineer; NL1=$(nameof)
[ "$RC" = 0 ] && [ "$NL1" = gamma-numa-engineer-3 ] && ok "a number on the never-start list is passed over (-3)" || bad "never-start: rc=$RC name=$NL1 — $OUT"
resetauto; S0=$(state)
SALA_ONLY_START_FILE="$HOME/only-names" call ops#509 projects/numa gamma-numa-engineer
[ "$RC" = 15 ] && [ "$(state)" = "$S0" ] && grep -qF 'only-these-names list' <<< "$OUT" && ok "an only-these list that holds no engineer name refuses the door, saying which list; nothing queued" || bad "only-these: rc=$RC $(state) — $OUT"
resetauto
# model and effort: the lead's own row, read at queue time; none recorded means neither flag
call ops#510 projects/nume gamma-nume-engineer; OPM0=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ "$(mvals "$OPM0" arg | sed -n 8,9p | paste -sd' ' -)" = "--lane subscription-1" ] && [ "$(mvals "$OPM0" arg | wc -l)" = 9 ] && ok "a lead with no model row: no --model, no --effort (the spawn's own default)" || bad "no row: rc=$RC args=$(mvals "$OPM0" arg | paste -sd' ' -)"
resetauto; _model_put gamma-nume-engineer sonnet high
call ops#511 projects/nume gamma-nume-engineer; OPM1=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ "$(mvals "$OPM1" arg | sed -n 10,13p | paste -sd' ' -)" = "--model sonnet --effort high" ] && [ "$(mvals "$OPM1" arg | wc -l)" = 13 ] && ok "the lead's model and effort ride on the spawn (--model sonnet --effort high)" || bad "model row: rc=$RC args=$(mvals "$OPM1" arg | paste -sd' ' -) — $OUT"
[ "$(mval "$OPM1" nowords)" = "auto item ops#511" ] && ok "a spawn with model flags is still the door's own shape (queued with no words)" || bad "nowords: $(mval "$OPM1" nowords)"
resetauto; _model_put gamma-nume-engineer sonnet -
call ops#512 projects/nume gamma-nume-engineer; OPM2=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ "$(mvals "$OPM2" arg | sed -n 10,11p | paste -sd' ' -)" = "--model sonnet" ] && [ "$(mvals "$OPM2" arg | wc -l)" = 11 ] && ok "a model with no effort recorded: --model only" || bad "model only: rc=$RC args=$(mvals "$OPM2" arg | paste -sd' ' -)"
resetauto
# model flags on a hand-made spawn do not open the door
door spawn gamma-foo-plain --project projects/foo --role back --mandate "do the thing" --model opus --from stackshot-auto
[ "$RC" != 0 ] && has "$OUT" "no --words" && ok "model flags on a hand-made spawn do not open the door" || bad "hand-made with model: rc=$RC — $OUT"
resetauto; rm -f "$TSV"
call ops#520 projects/numa gamma-numa-engineer; OPP=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
grep -q "op $OPP queued by stackshot-auto: .*auto item ops#520 (peer 203.0.113.9)" "$SALA_LOG_DIR/salamander-op.log" && ok "the op log's queued line carries the logind peer" || bad "op log peer: $(grep "op $OPP" "$SALA_LOG_DIR/salamander-op.log" | tail -1)"
[ "$(sed -n 1p "$TSV")" = "$(printf 'ts_iso\tverb\titem\tlead\tname\tlane\top_id\tautopeer')" ] && [ "$(sed -n 2p "$TSV" | cut -f8)" = 203.0.113.9 ] && [ "$(mval "$OPP" autopeer)" = 203.0.113.9 ] && ok "autospawn.tsv ends with the autopeer column (header and row)" || bad "tsv peer: $(cat "$TSV")"
S7=$(state); peer "yes 198.51.100.7 sshd anc"; call ops#521 projects/numa gamma-numa-engineer; peer "yes 203.0.113.9 sshd anc"
[ "$RC" = 10 ] && [ "$(state)" = "$S7" ] && ok "a refusal writes no tsv row and queues nothing" || bad "refusal state: rc=$RC"
resetauto; rm -f "$TSV"; confdef

echo "== the registry line: the lead's own mandate line + ' (scoped to one item)', the fallback, no # cut"
firstline() { grep -m1 -v '^[[:space:]]*$' "$1"; }   # a mandate file's first non-blank line: what stackshot lists the engineer with
resetauto; rm -f "$TSV"; : > "$HOME/client-calls.txt"
list projects/proj-x gamma-lead-x "maintain the proj-x service and merge its pull requests"; lane_set gamma-lead-x subscription-1
list projects/proj-y gamma-lead-y "" ; lane_set gamma-lead-y subscription-1
call ops#102 projects/proj-x gamma-lead-x
OPR=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NR=$(mval "$OPR" arg); MR=$(mvals "$OPR" arg | sed -n 7p)
[ "$RC" = 0 ] && [ "$(firstline "$MR")" = "maintain the proj-x service and merge its pull requests (scoped to one item)" ] && has "$(firstline "$MR")" maintain && ok "the mandate's first line is the lead's own line + ' (scoped to one item)', with its builder word" || bad "lead line: rc=$RC first='$(firstline "$MR" 2>/dev/null)' — $OUT"
grep -q '^ops#102\|ops#102 and nothing else' "$MR" && ok "an item id with # is in the mandate; the first line is not cut at it" || bad "item in mandate: $(head -4 "$MR")"
resetauto; rm -f "$TSV"
door --plan spawn --auto --item ops#103 --project projects/proj-x --lead gamma-lead-x --from stackshot-auto
[ "$RC" = 0 ] && has "$OUT" "plan only: nothing queued" && ok "--plan still works with the placeholder" || bad "plan: rc=$RC — $OUT"
call ops#104 projects/proj-y gamma-lead-y
OPF=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); MF=$(mvals "$OPF" arg | sed -n 7p)
[ "$RC" = 0 ] && [ "$(firstline "$MF")" = "gamma-lead-y engineer (scoped to one item)" ] && has "$(firstline "$MF")" engineer && ok "a lead with no recorded line: '<lead> engineer (scoped to one item)'" || bad "fallback: rc=$RC first='$(firstline "$MF" 2>/dev/null)' — $OUT"
! grep -q '@[A-Z]*@' "$MR" "$MF" && ok "no placeholder is left in either mandate" || bad "placeholder left"
resetauto; rm -f "$TSV"; : > "$HOME/client-calls.txt"
call ops#102 projects/proj-x gamma-lead-x
OPG=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NG=$(mval "$OPG" arg)
tmux set-environment -g FAKE_SESSION_ID "$(uuid 62)"; tmux set-environment -g FAKE_NAME "$NG"
"$SALA" op --run "$OPG" >"$HOME/run-g.out" 2>&1
[ "$(mval "$OPG" state)" = done ] && ok "the engineer for proj-x started ($NG)" || bad "run: state=$(mval "$OPG" state) — $(tail -5 "$HOME/run-g.out")"
REG=$(python3 -c 'import json,os,sys; d=json.load(open(os.environ["SALA_PROJECT_RECORD"])); print([p for p in d["projects"].values() if p["key"]=="projects/proj-x"][0]["agents"][sys.argv[1]]["mandate_line"])' "$NG" 2>&1)
[ "$REG" = "maintain the proj-x service and merge its pull requests (scoped to one item)" ] && has "$REG" maintain && ok "the registered line is the lead's line + ' (scoped to one item)', whole, item ops#102 with its #" || bad "registered: '$REG'"
tmux kill-session -t "=$NG" 2>/dev/null

echo "== the board's back agent on no project is still the lead of the project its registry row names (stackshot sends it for a project that lists no agent)"
resetauto; rm -f "$TSV"
python3 -I - "$SALA_PROJECT_RECORD" "$HOME/roster.json" <<'PY'
import datetime, json, sys
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
d = json.load(open(sys.argv[1])); d["generated"] = now
for i, key in (("prj_acme", "projects/acme-seat"), ("prj_idle", "projects/idle-seat")):
    d["projects"][i] = {"id": i, "key": key, "agents": {}}; d["by_key"][key] = i
json.dump(d, open(sys.argv[1], "w"))
json.dump({"schema": 1, "generated": now, "board": "alpha", "projects": {}, "fields": {"front": "acme-cos", "back": "acme-cos-back"},
           "agents": {n: {"board": "alpha", "front": n == "acme-cos", "projects": []} for n in ("acme-cos", "acme-cos-back")}}, open(sys.argv[2], "w"))
PY
for n in acme-cos acme-cos-back; do lane_set "$n" subscription-1; done
export SALA_ROSTER_FILE="$HOME/roster.json"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 64)"; tmux set-environment -g FAKE_NAME acme-cos-back
OUT=$("$SALA" spawn acme-cos-back --project projects/acme-seat --role back --mandate "the back agent" --lane subscription-1 2>&1); RC=$?
[ "$RC" = 0 ] && has "$OUT" "not listed: the board's own back agent, on no project" && ok "the back agent's session, its row on projects/acme-seat, listed nowhere" || bad "back spawn: rc=$RC — $OUT"
call ops#601 projects/idle-seat acme-cos-back
[ "$RC" = 13 ] && ok "a project the back agent's row does not name: refused as before" || bad "back, other project: rc=$RC — $OUT"
call ops#601 projects/acme-seat acme-cos
[ "$RC" = 13 ] && ok "the board's front agent is no auto engineer's lead: refused" || bad "front as lead: rc=$RC — $OUT"
call ops#601 projects/acme-seat acme-cos-back
OPC=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NC=$(mval "$OPC" arg); MC=$(mvals "$OPC" arg | sed -n 7p)
[ "$RC" = 0 ] && [ "$NC" = acme-cos-back-2 ] && [ "$(firstline "$MC")" = "acme-cos-back engineer (scoped to one item)" ] && ok "the back agent on no project gets its engineer on the project its row names" || bad "back as lead: rc=$RC name=$NC — $OUT"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 63)"; tmux set-environment -g FAKE_NAME "$NC"
"$SALA" op --run "$OPC" >"$HOME/run-c.out" 2>&1
[ "$(mval "$OPC" state)" = "done" ] && ok "the engineer started and was listed" || bad "run: state=$(mval "$OPC" state) — $(tail -5 "$HOME/run-c.out")"
tmux kill-session -t "=$NC" 2>/dev/null; tmux kill-session -t =acme-cos-back 2>/dev/null
unset SALA_ROSTER_FILE; rm -f "$HOME/roster.json"; rebuild_rec

echo "== hardening: a cap that is not a number, finished markers swept, the mandate's words, the refusal's caller facts"
resetauto; rm -f "$TSV"; : > "$OPLOG"
setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_CAP_PROJECT=many SALA_OP_AUTOSPAWN_CAP_TOTAL=lots
call ops#601 projects/foo gamma-foo-engineer
HM=$(mvals "$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")" arg | sed -n 7p); HN1=$(ls "$AUTO" | head -n 1)
: > "$OPLOG"; call ops#602 projects/foo gamma-foo-engineer
[ "$RC" = 11 ] && has "$OUT" "projects/foo already has an auto engineer (at most 1 per project)" && ok "a non-numeric project cap is the default (1): the second engineer is refused" || bad "cap many: rc=$RC — $OUT"
[ "$(grep -c "SALA_OP_AUTOSPAWN_CAP_PROJECT='many'.*using the default 1" "$OPLOG")" = 1 ] && ok "...and one op log line says the cap was not used" || bad "cap log: $(cat "$OPLOG")"
setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_CAP_PROJECT=0 SALA_OP_AUTOSPAWN_CAP_TOTAL=-2
call ops#603 projects/foo gamma-foo-engineer
[ "$RC" = 11 ] && has "$OUT" "at most 1 per project" && ok "a zero project cap is the default too (never none, never unlimited)" || bad "cap 0: rc=$RC — $OUT"
setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_CAP_PROJECT=9 SALA_OP_AUTOSPAWN_CAP_TOTAL=lots
i=610; for k in bar baz qux; do i=$((i + 1)); call "ops#$i" "projects/$k" "gamma-$k-engineer"; [ "$RC" = 0 ] || bad "cap total, $k: rc=$RC — $OUT"; done
call ops#609 projects/quux gamma-quux-engineer
[ "$RC" = 11 ] && has "$OUT" "4 auto engineers are working already" && ok "a non-numeric total cap is the default (4): the fifth engineer is refused" || bad "cap lots: rc=$RC — $OUT"
confdef
# the mandate says what happens today
[ -f "$HM" ] && grep -q "sala's watch retires this session on its own once the item is completed" "$HM" && grep -q 'idle for 30 minutes' "$HM" && grep -q 'retires it sooner' "$HM" && grep -q 'gamma-foo-engineer' "$HM" && ok "the mandate names who ends the session: sala's watch after a completed item and 30 idle minutes, or the lead or the owner sooner" || bad "mandate: $(tail -4 "$HM" 2>/dev/null)"
# the sweep: a finished spawn with no session frees its place at the next call (young or old); a live one never
resetauto; rm -f "$TSV"
call ops#701 projects/foo gamma-foo-engineer; OPH=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NH=$(mval "$OPH" arg)
if grep -q '^state=' "$OPS/$OPH.op"; then sed -i 's/^state=.*/state=done/' "$OPS/$OPH.op"; else echo state=done >> "$OPS/$OPH.op"; fi
tmux new-session -d -s "$NH"
call ops#702 projects/foo gamma-foo-engineer
[ "$RC" = 11 ] && [ -f "$AUTO/$NH" ] && ok "a done spawn whose session is alive keeps its marker and its place" || bad "live done: rc=$RC marker=$([ -e "$AUTO/$NH" ] && echo kept || echo gone)"
tmux kill-session -t "=$NH"
: > "$OPLOG"; call ops#702 projects/foo gamma-foo-engineer
[ "$RC" = 0 ] && grep -q "auto marker $NH swept: op $OPH ended (done)" "$OPLOG" && ok "the session is gone: the finished marker is swept before the count, the project has room, one log line" || bad "done swept: rc=$RC — $OUT"
HN2=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NH2=$(mval "$HN2" arg)
setstate() { if grep -q '^state=' "$OPS/$1.op"; then sed -i "s/^state=.*/state=$2/" "$OPS/$1.op"; else echo "state=$2" >> "$OPS/$1.op"; fi; }   # <op> <state>
setstate "$HN2" running
call ops#703 projects/foo gamma-foo-engineer
[ "$RC" = 11 ] && [ -f "$AUTO/$NH2" ] && ok "a young running spawn with no session yet keeps its place" || bad "running: rc=$RC"
setstate "$HN2" stuck
call ops#703 projects/foo gamma-foo-engineer
[ "$RC" = 0 ] && ok "a spawn that ended stuck with no session is swept too" || bad "stuck sweep: rc=$RC — $OUT"
# a finished marker is swept only when tmux answers "no such session": a server that cannot be reached keeps it
resetauto; rm -f "$TSV"; tmux new-session -d -s sweepkeeper
call ops#720 projects/foo gamma-foo-engineer; OPK=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); NK=$(mval "$OPK" arg); setstate "$OPK" done
tmux new-session -d -s "$NK"
eval "tmux() { return 1; }"; export -f tmux; : > "$OPLOG"
call ops#721 projects/foo gamma-foo-engineer
[ "$RC" = 11 ] && [ -f "$AUTO/$NK" ] && ok "tmux unreachable, a finished marker of a live engineer: kept, its place held" || bad "tmux down: rc=$RC marker=$([ -e "$AUTO/$NK" ] && echo kept || echo gone)"
[ "$(grep -c 'auto marker sweep: no tmux server answers' "$OPLOG")" = 1 ] && ! grep -q "auto marker $NK swept" "$OPLOG" && ok "...one op log line for the sweep, no marker logged as swept" || bad "tmux down log: $(cat "$OPLOG")"
eval "tmux() { command tmux -L $SOCK -f /dev/null \"\$@\"; }"; export -f tmux
tmux kill-session -t "=$NK" 2>/dev/null
: > "$OPLOG"; call ops#722 projects/foo gamma-foo-engineer
[ "$RC" = 0 ] && grep -q "auto marker $NK swept: op $OPK ended (done)" "$OPLOG" && ok "the same marker with a reachable server and no session is swept" || bad "tmux up, swept: rc=$RC log=$(cat "$OPLOG")"
tmux kill-session -t "=sweepkeeper" 2>/dev/null
# a cap that would wrap 64-bit arithmetic is the default, with the one log line
for V in 99999999999999999999 18446744073709551617 18446744073709551616 9223372036854775808 1000001; do
    resetauto; rm -f "$TSV"; setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_CAP_PROJECT=$V
    call ops#730 projects/foo gamma-foo-engineer; : > "$OPLOG"; call ops#731 projects/foo gamma-foo-engineer
    [ "$RC" = 11 ] && [ "$(grep -c "SALA_OP_AUTOSPAWN_CAP_PROJECT='$V'.*using the default 1" "$OPLOG")" = 1 ] && ok "a cap of $V is the default (1), with one log line" || bad "cap $V: rc=$RC log=$(cat "$OPLOG")"
done
confdef
# the refusal line carries the caller's facts, no environment dump
resetauto; : > "$OPLOG"; OLDUSER=${USER-}; export USER=probe-user SALA_TEST_SECRET=hunter2-probe
FROM=someone-else call ops#801 projects/foo gamma-foo-engineer
[ "$RC" = 10 ] && grep -Eq 'op refused: spawn by someone-else: .* \(caller pid=[0-9]+ ppid=[0-9]+ parent=[^ ]+ uid=[0-9]+ user=probe-user\)$' "$OPLOG" && ok "a refused call logs the claimed --from and the caller's pid, ppid, parent, uid and user, on one line" || bad "caller facts: rc=$RC log=$(cat "$OPLOG")"
[ "$(grep -c 'op refused' "$OPLOG")" = 1 ] && ! grep -q 'hunter2-probe\|SSH_CONNECTION\|PATH=' "$OPLOG" && ok "...one line, no environment dump, no secret" || bad "log: $(cat "$OPLOG")"
resetauto; : > "$OPLOG"; export USER='a) (caller pid=1'
FROM=someone-else call ops#802 projects/foo gamma-foo-engineer; export USER=$OLDUSER
[ "$(grep -o '(caller' "$OPLOG" | wc -l)" = 1 ] && [ "$(grep -o '[( ]pid=' "$OPLOG" | wc -l)" = 1 ] && grep -q 'user=a___caller_pid_1)' "$OPLOG" && ok "a user name with spaces, a parenthesis and x=y cannot fake a field on the refusal line" || bad "user fake: $(cat "$OPLOG")"
unset SALA_TEST_SECRET; export USER=$OLDUSER
resetauto; rm -f "$TSV"; confdef

echo "== a run for real: the pane on the lead's lane, the name registered through the gate"
resetauto; : > "$HOME/client-calls.txt"; rm -f "$TSV"
_model_put gamma-baz-engineer sonnet high
call ops#300 projects/baz gamma-baz-engineer
OP6=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); N6=$(mval "$OP6" arg)
[ "$RC" = 0 ] && ok "queued $OP6 for $N6" || bad "queue: rc=$RC — $OUT"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 61)"; tmux set-environment -g FAKE_NAME "$N6"
"$SALA" op --run "$OP6" >"$HOME/run6.out" 2>&1
[ "$(mval "$OP6" state)" = done ] && tmux has-session -t "=$N6" 2>/dev/null && ok "the operation is done and the session $N6 exists" || bad "run: state=$(mval "$OP6" state) result=$(mval "$OP6" result) — $(tail -5 "$HOME/run6.out")"
grep -q "^post project-agent projects/baz $N6 " "$HOME/client-calls.txt" && ok "the spawn gate registered $N6 with stackshot" || bad "no register call: $(cat "$HOME/client-calls.txt")"
[ "$(lane_row "$N6")" = subscription-1 ] && ok "the engineer's lane row is its lead's lane" || bad "lane row: '$(lane_row "$N6")'"
case "$N6" in gamma-baz-engineer-2) ok "the engineer is named <lead>-2" ;; *) bad "real run name: $N6" ;; esac
[ "$(mvals "$OP6" arg | sed -n 10,13p | paste -sd' ' -)" = "--model sonnet --effort high" ] && ok "the spawn ran with the lead's model and effort" || bad "run args: $(mvals "$OP6" arg | paste -sd' ' -)"
[ -f "$AUTO/$N6" ] && ok "the marker stays while the engineer lives" || bad "marker gone after a good spawn"
[ "$(ntsv)" = 2 ] && ok "one tsv line for the one spawn" || bad "tsv: $(cat "$TSV" 2>/dev/null)"
[ -z "$(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep -v '^keep-alive$' | grep -v "^$N6$")" ] && ok "no other session was made" || bad "sessions: $(tmux list-sessions -F '#{session_name}' | paste -sd' ' -)"
tmux kill-session -t "=$N6" 2>/dev/null

# stackshot sends a sub-page's own key with the lead it resolved on the hub page; the sub-page holds no agents map
echo "== a sub-page whose lead is on the hub page: queued, run, registered on the hub page, started"
resetauto; : > "$HOME/client-calls.txt"
list projects/subh gamma-subh-engineer "the lead of subh"; list projects/subh gamma-subh-engineer-2 "its second"; lane_set gamma-subh-engineer-2 subscription-1
call ops#600 projects/subh/part gamma-subh-engineer-2
OP7=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); N7=$(mval "$OP7" arg)
[ "$RC" = 0 ] && ok "a sub-page's hub lead is accepted: $OP7" || bad "sub-page lead: rc=$RC — $OUT"
[ "$N7" = gamma-subh-engineer-3 ] && ok "a hub lead <x>-2 numbers the sub-page's engineer <x>-3" || bad "sub-page name: $N7"
tmux set-environment -g FAKE_SESSION_ID "$(uuid 62)"; tmux set-environment -g FAKE_NAME "$N7"
"$SALA" op --run "$OP7" >"$HOME/run7.out" 2>&1
[ "$(mval "$OP7" state)" = done ] && tmux has-session -t "=$N7" 2>/dev/null && grep -q "^post project-agent projects/subh $N7 " "$HOME/client-calls.txt" \
    && ok "...listed on the hub page and started" || bad "sub-page run: state=$(mval "$OP7" state) calls=$(cat "$HOME/client-calls.txt") — $(tail -5 "$HOME/run7.out")"
tmux kill-session -t "=$N7" 2>/dev/null
resetauto; S8=$(state)
call ops#601 projects/subh/part gamma-nobody-engineer
[ "$RC" = 13 ] && has "$OUT" "is not on projects/subh's agents map" && [ "$(state)" = "$S8" ] && ok "a lead on neither page: exit 13, nothing written" || bad "no lead: rc=$RC — $OUT"

echo "== the auto retire door: refusals, the accepted call, the runner asking again, a run for real"
resetauto; rm -f "$TSV"; confdef
cat > "$HOME/fake-client-retire.py" <<'PY'
import json, os, sys
a = sys.argv[1:]
open(os.environ["HOME"] + "/client-calls.txt", "a").write(" ".join(a) + "\n")
if a[:2] == ["post", "project-agent-retire"]:
    print(json.dumps({"result": "line removed"})); sys.exit(0)
os.execv(sys.executable, [sys.executable, os.environ["HOME"] + "/fake-client.py"] + a)
PY
export SALA_STACKSHOT_CLIENT="$HOME/fake-client-retire.py"
printf '%s\n' '#!/bin/bash' 'case "$(cat "$HOME/item.mode" 2>/dev/null)" in completed) echo "{\"record\":{\"status\":\"completed\"}}" ;; open) echo "{\"record\":{\"status\":\"open\"}}" ;; *) echo "[500] the board is down" >&2; exit 1 ;; esac' > "$HOME/item-stub.sh"
itemmode() { printf '%s\n' "$1" > "$HOME/item.mode"; }
rcall() { door retire "$1" --auto --item "$2" --from "${FROM:-stackshot-auto}"; }   # <name> <item>
mkreal() {   # <item> <project> <lead> <uuid number> [idle seconds] → MKN: a real engineer (the fake claude in its pane, the spawn op done), the door's marker
    call "$1" "$2" "$3"; MKOP=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); MKN=$(mval "$MKOP" arg)
    tmux set-environment -g FAKE_SESSION_ID "$(uuid "$4")"; tmux set-environment -g FAKE_NAME "$MKN"; tmux set-environment -g FAKE_IDLE_AGE "${5:-60}"
    "$SALA" op --run "$MKOP" >"$HOME/run-mk.out" 2>&1
    [ "$(mval "$MKOP" state)" = done ] || bad "mkreal $MKN: state=$(mval "$MKOP" state) — $(tail -3 "$HOME/run-mk.out")"
}
mkreal ops#900 projects/foo gamma-foo-engineer 71; E1=$MKN; OP900=$MKOP
[ -f "$AUTO/$E1" ] && tmux has-session -t "=$E1" 2>/dev/null && ok "an auto engineer $E1 is up for the retire sections" || bad "no engineer: $E1"
OPLOG="$SALA_LOG_DIR/salamander-op.log"; S0=$(state); : > "$HOME/helper-runs.txt"
setconf SALA_OP_AUTOSPAWN=off SALA_OP_AUTOSPAWN_FROM=203.0.113.9; rcall "$E1" ops#900
[ "$RC" = 10 ] && has "$OUT" "the auto spawn door is off here" && has "$OUT" "a retire takes" && [ "$(state)" = "$S0" ] && ok "the switch off: exit 10, nothing queued" || bad "off: rc=$RC state=$(state) — $OUT"
confdef; FROM=somebody rcall "$E1" ops#900
[ "$RC" = 10 ] && has "$OUT" "takes --from stackshot-auto, not 'somebody'" && has "$OUT" "sala op retire NAME --auto --item BOARD#N --from stackshot-auto" && [ "$(state)" = "$S0" ] && ok "another --from: refused, the message names the retire shape" || bad "from: rc=$RC — $OUT"
NOSSHD=1 rcall "$E1" ops#900
[ "$RC" = 10 ] && has "$OUT" "over ssh" && [ "$(state)" = "$S0" ] && ok "a plain shell: refused" || bad "no ssh: rc=$RC — $OUT"
TMUX_PANE=%1 rcall "$E1" ops#900
[ "$RC" = 10 ] && has "$OUT" "never a session's pane" && ok "a call with TMUX_PANE set: refused" || bad "TMUX_PANE: rc=$RC — $OUT"
peer "yes 198.51.100.7 sshd anc"; rcall "$E1" ops#900; peer "yes 203.0.113.9 sshd anc"
[ "$RC" = 10 ] && has "$OUT" "does not take a call from 198.51.100.7" && ok "another ssh source: refused" || bad "source: rc=$RC — $OUT"
FROM=sala-watch rcall "$E1" ops#900
[ "$RC" = 10 ] && has "$OUT" "takes --from stackshot-auto, not 'sala-watch'" && [ "$(state)" = "$S0" ] && ok "--from sala-watch from the CLI: refused" || bad "watch from: rc=$RC — $OUT"
OP_AUTO_TICK=1 FROM=sala-watch rcall "$E1" ops#900
[ "$RC" = 10 ] && has "$OUT" "not 'sala-watch'" && [ "$(state)" = "$S0" ] && ok "...and with OP_AUTO_TICK=1 in the environment: refused (the tick's variable is never an exported one)" || bad "watch env: rc=$RC — $OUT"
door retire "$E1" --auto --item ops#900 --from stackshot-auto --words "go on"
[ "$RC" = 2 ] && has "$OUT" "takes no words" && ok "--words: refused" || bad "words: rc=$RC — $OUT"
door retire "$E1" --force --auto --item ops#900 --from stackshot-auto
[ "$RC" = 2 ] && [ "$(state)" = "$S0" ] && ok "another flag, or a second name: refused, exit 2" || bad "flag: rc=$RC — $OUT"
door retire --auto --item ops#900 --from stackshot-auto
[ "$RC" = 2 ] && ok "no name: refused, exit 2" || bad "no name: rc=$RC — $OUT"
door retire "$E1" --auto --item notanitem --from stackshot-auto
[ "$RC" = 2 ] && has "$OUT" "is not a board item id" && ok "a bad item id: refused" || bad "bad item: rc=$RC — $OUT"
door retire "$E1" --item ops#900 --from stackshot-auto
[ "$RC" != 0 ] && has "$OUT" "and \`op retire NAME --auto --item NAME#N\` for an auto engineer" && [ "$(state)" = "$S0" ] && ok "--item with no --auto: refused" || bad "item no auto: rc=$RC — $OUT"
door retire "$E1" --from stackshot-auto
[ "$RC" != 0 ] && has "$OUT" "no --words" && [ "$(state)" = "$S0" ] && ok "a retire with no --auto and no words: refused as before" || bad "plain retire: rc=$RC — $OUT"
rcall gamma-nobody-engineer-2 ops#900
[ "$RC" = 16 ] && has "$OUT" "is not an auto engineer sala registered for ops#900" && [ "$(state)" = "$S0" ] && ok "a name with no auto marker: exit 16" || bad "no marker: rc=$RC — $OUT"
rcall "$E1" ops#901
[ "$RC" = 16 ] && [ "$(state)" = "$S0" ] && ok "an auto engineer of another item: exit 16" || bad "other item: rc=$RC — $OUT"
rcall keep-alive ops#900
[ "$RC" = 16 ] && ok "a live session that is no auto engineer: exit 16" || bad "keep-alive: rc=$RC — $OUT"
# a marker whose session is gone: nothing to retire
printf 'item=ops#902\nproject=projects/bar\nlead=gamma-bar-engineer\nname=gamma-bar-engineer-9\nlane=subscription-1\nts=%s\nop=none\ntmuxid=$0:0\n' "$(date +%s)" > "$AUTO/gamma-bar-engineer-9"
rcall gamma-bar-engineer-9 ops#902
[ "$RC" = 17 ] && has "$OUT" "no session 'gamma-bar-engineer-9' is live" && ok "a marker with no live session: exit 17" || bad "no session: rc=$RC — $OUT"
rm -f "$AUTO/gamma-bar-engineer-9"
S0=$(state)
door --plan retire "$E1" --auto --item ops#900 --from stackshot-auto
[ "$RC" = 0 ] && has "$OUT" "plan only" && [ "$(state)" = "$S0" ] && ok "--plan: every check runs, nothing is queued or written" || bad "plan: rc=$RC state=$(state) — $OUT"
: > "$OPLOG"; rcall "$E1" ops#900; R1=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ -n "$R1" ] && ok "the accepted call queues op $R1" || bad "accepted: rc=$RC — $OUT"
[ "$(mval "$R1" verb)" = retire ] && [ "$(mvals "$R1" arg)" = "$E1" ] && [ "$(mval "$R1" auto)" = 1 ] && [ "$(mval "$R1" autoretire)" = "$E1" ] && [ "$(mval "$R1" autopeer)" = 203.0.113.9 ] && [ "$(mval "$R1" item)" = ops#900 ] && [ -z "$(mval "$R1" words)" ] && [ "$(mval "$R1" nowords)" = "auto retire item ops#900" ] && ok "the marker: retire NAME alone, auto=1, autoretire, the peer, the item, no words" || bad "marker: $(cat "$OPS/$R1.op")"
[ "$(sed -n '$p' "$TSV" | cut -f2-6,8 | tr '\t' ' ')" = "$(printf 'retire\tops#900\tgamma-foo-engineer\t%s\tsubscription-1\t203.0.113.9' "$E1" | tr '\t' ' ')" ] && [ "$(sed -n '$p' "$TSV" | cut -f7)" = "$R1" ] && ok "one tsv line for the retire (verb retire, item, lead, name, lane, op, peer)" || bad "tsv: $(cat "$TSV")"
grep -q "op $R1 queued by stackshot-auto: retire $E1 — auto retire item ops#900 (peer 203.0.113.9)" "$OPLOG" && ok "the op log's queued line names the retire and the peer" || bad "op log: $(cat "$OPLOG")"
rcall "$E1" ops#900; R1B=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ -n "$R1B" ] && [ "$R1B" != "$R1" ] && ok "a second retire of the same name queues (two of one verb are no conflict: it finds the first's result)" || bad "twice: rc=$RC — $OUT"
[ -z "$R1B" ] || rm -f "$OPS/$R1B.op"
# the runner asks again
setconf SALA_OP_AUTOSPAWN=off SALA_OP_AUTOSPAWN_FROM=203.0.113.9; "$SALA" op --run "$R1" >/dev/null 2>&1; confdef
[ "$(mval "$R1" state)" = stuck ] && tmux has-session -t "=$E1" 2>/dev/null && [ -f "$AUTO/$E1" ] && ok "the switch turned off after queueing: stuck, the session and its marker stand" || bad "off at run: state=$(mval "$R1" state)"
[ ! -s "$HOME/helper-runs.txt" ] && ok "...and no claude -p was started for it" || bad "helper ran: $(cat "$HOME/helper-runs.txt")"
rm -f "$OPS/$R1.op" "$DONE/$R1.op"
rcall "$E1" ops#900; R2=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
sed -i 's/^autoretire=.*/autoretire=other-name/' "$OPS/$R2.op"; "$SALA" op --run "$R2" >/dev/null 2>&1
[ "$(mval "$R2" state)" = stuck ] && tmux has-session -t "=$E1" 2>/dev/null && ok "a marker edited to another name: stuck, nothing ended" || bad "edited: state=$(mval "$R2" state)"
rm -f "$OPS/$R2.op" "$DONE/$R2.op"
rcall "$E1" ops#900; R3=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
"$SALA" op --run "$R3" >"$HOME/run-r3.out" 2>&1
[ "$(mval "$R3" state)" = done ] && ! tmux has-session -t "=$E1" 2>/dev/null && ok "a run for real: the engineer's session is gone, the operation is done" || bad "retire run: state=$(mval "$R3" state) — $(tail -5 "$HOME/run-r3.out")"
[ ! -e "$AUTO/$E1" ] && ok "its marker went with it: the place is free again" || bad "marker left after the retire"
grep -q "^post project-agent-retire projects/foo $E1 " "$HOME/client-calls.txt" && ok "stackshot was asked to take the name off the project (retire's own path)" || bad "no retire call: $(tail -3 "$HOME/client-calls.txt")"

echo "== the idle tick: only an idle engineer whose item is completed, once"
resetauto; rm -f "$TSV" "$HOME"/item.mode; confdef
tick() { OUT=$(SALA_AUTO_ITEM_CMD="bash $HOME/item-stub.sh" bash -c 'set -u; . "$COPY_COMMON"; . "$COPY_OP"; op_auto_idle_tick' 2>&1); RC=$?; }
mkreal ops#910 projects/bar gamma-bar-engineer 72 60; E2=$MKN
mkreal ops#911 projects/baz gamma-baz-engineer 73 7200; E3=$MKN
S0=$(state); itemmode completed
setconf SALA_OP_AUTOSPAWN=off SALA_OP_AUTOSPAWN_FROM=203.0.113.9; tick
[ "$RC" = 0 ] && [ -z "$OUT" ] && [ "$(state)" = "$S0" ] && ok "the switch off: the tick does nothing" || bad "off: rc=$RC state=$(state) — $OUT"
confdef; itemmode open; tick
[ "$(nops)" = "$(echo "$S0" | cut -d/ -f2)" ] && ok "an idle engineer whose item is open: nothing" || bad "open item: $(state) — $OUT"
[ -f "$AUTO/.try-$E3" ] && [ ! -e "$AUTO/.try-$E2" ] && ok "...the board was asked about the idle one only (the one idle for a minute is not looked at)" || bad "try files: $(ls -A "$AUTO")"
itemmode down; rm -f "$AUTO/.try-$E3"; tick
[ "$(nops)" = "$(echo "$S0" | cut -d/ -f2)" ] && ok "an item the board cannot answer for: nothing (never a guess)" || bad "unreadable item: $(state) — $OUT"
itemmode completed; tick
[ "$(nops)" = "$(echo "$S0" | cut -d/ -f2)" ] && ok "a look at the board is not repeated within 5 minutes" || bad "looked again at once: $(state)"
rm -f "$AUTO/.try-$E3"; setconf SALA_OP_AUTOSPAWN=on SALA_OP_AUTOSPAWN_FROM=203.0.113.9 SALA_OP_AUTOSPAWN_IDLE_MIN=300; tick
[ "$(nops)" = "$(echo "$S0" | cut -d/ -f2)" ] && ok "SALA_OP_AUTOSPAWN_IDLE_MIN=300 keeps a two-hour-idle engineer" || bad "idle min: $(state)"
confdef; rm -f "$AUTO/.try-$E3"; : > "$OPLOG"; tick
RT=$(ls "$OPS"/*.op 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/\.op$//' | while read -r o; do [ "$(mval "$o" verb)" = retire ] && echo "$o"; done)
[ "$RC" = 0 ] && [ -n "$RT" ] && [ "$(echo "$RT" | wc -l)" = 1 ] && ok "an idle engineer with a completed item: one retire queued ($RT)" || bad "tick: rc=$RC ops=$(ls "$OPS") — $OUT"
[ "$(mvals "$RT" arg)" = "$E3" ] && [ "$(mval "$RT" from)" = sala-watch ] && [ "$(mval "$RT" autopeer)" = sala-watch ] && [ "$(mval "$RT" nowords)" = "auto retire item ops#911" ] && [ "$(mval "$RT" state)" = queued ] && ok "...for $E3 as sala-watch, with no words, the queue not kicked" || bad "tick marker: $(cat "$OPS/$RT.op" 2>/dev/null)"
grep -q "auto idle retire of $E3 (item ops#911, idle 1[0-9][0-9] min): queued" "$OPLOG" && ok "one op log line says so" || bad "op log: $(cat "$OPLOG")"
[ "$(sed -n '$p' "$TSV" | cut -f2,3,5,8 | tr '\t' ' ')" = "retire ops#911 $E3 sala-watch" ] && ok "one tsv line (verb retire, peer sala-watch)" || bad "tsv: $(tail -2 "$TSV")"
: > "$OPLOG"; tick
[ "$(ls "$OPS"/*.op | wc -l)" = "$(( $(echo "$S0" | cut -d/ -f2) + 1 ))" ] && ok "a second tick while it is queued: no second retire" || bad "second tick: $(ls "$OPS")"
"$SALA" op --run "$RT" >"$HOME/run-rt.out" 2>&1
[ "$(mval "$RT" state)" = done ] && ! tmux has-session -t "=$E3" 2>/dev/null && [ ! -e "$AUTO/$E3" ] && ok "the queue runs it: $E3 is gone, its marker too" || bad "tick run: state=$(mval "$RT" state) — $(tail -5 "$HOME/run-rt.out")"
[ -f "$AUTO/$E2" ] && tmux has-session -t "=$E2" 2>/dev/null && ok "the young engineer was left alone" || bad "young engineer gone"
# the tick's own call is accepted only from inside the tick: a plain shell that sets the variable itself is refused
OUT=$(OP_AUTO_TICK=1 "$SALA" op retire "$E2" --auto --item ops#910 --from sala-watch 2>&1); RC=$?
[ "$RC" = 10 ] && ok "OP_AUTO_TICK=1 exported into a plain sala call: refused" || bad "env tick: rc=$RC — $OUT"
OUT=$(bash -c 'set -u; . "$COPY_COMMON"; . "$COPY_OP"; OP_AUTO_TICK=1; export OP_AUTO_TICK; op_main retire "$1" --auto --item ops#910 --from sala-watch' x "$E2" 2>&1); RC=$?
[ "$RC" = 10 ] && ok "OP_AUTO_TICK exported inside a sourced call: refused" || bad "exported tick: rc=$RC — $OUT"
tmux kill-session -t "=$E2" 2>/dev/null; tmux set-environment -g FAKE_IDLE_AGE 60

echo "== an auto retire that stops: retried by the tick, no Slack post, the lead told once; one that should not happen is withdrawn without a word"
resetauto; rm -f "$TSV" "$HOME"/item.mode; confdef; itemmode completed; LEADLOG="$HOME/lead-inbox.log"; : > "$LEADLOG"
tmux new-session -d -s gamma-bar-engineer -c "$HOME" -e FAKE_SESSION_ID="$(uuid 80)" -e FAKE_NAME=gamma-bar-engineer -e FAKE_SOCK_LOG="$LEADLOG"; tmux send-keys -t gamma-bar-engineer 'claude' Enter
fake_up gamma-bar-engineer || bad "the lead did not come up"
tmux set-environment -g -u FAKE_SOCK_LOG
mkreal ops#930 projects/bar gamma-bar-engineer 81 7200; E8=$MKN; : > "$POSTS"   # the spawn's own post is not this section's
cat > "$HOME/fake-client-refuses.py" <<'PY'
import os, sys
if sys.argv[1:3] == ["post", "project-agent-retire"]:
    print("stackshot: [400] the page cannot be edited", file=sys.stderr); sys.exit(1)
os.execv(sys.executable, [sys.executable, os.environ["HOME"] + "/fake-client.py"] + sys.argv[1:])
PY
stuckrun() {  # [VAR=value of the run] → RT: one tick, then the retire it queued is run
    rm -f "$AUTO/.try-$E8"; tick
    RT=$(for f in "$OPS"/*.op; do [ -e "$f" ] || continue; o=$(basename "$f" .op); [ "$(mval "$o" verb)" = retire ] && echo "$o"; done)
    env "$@" "$SALA" op --run "$RT" >"$HOME/run-stuck.out" 2>&1
}
told() { grep -c "retire of $E8" "$LEADLOG"; }
stuckrun SALA_STACKSHOT_CLIENT="$HOME/fake-client-refuses.py"
[ "$(mval "$RT" state)" = stuck ] && tmux has-session -t "=$E8" 2>/dev/null && [ -f "$AUTO/$E8" ] && ok "a refused auto retire is stuck, the session and its marker stand" || bad "state=$(mval "$RT" state) — $(tail -5 "$HOME/run-stuck.out")"
waitfor "[ \"\$(told)\" = 1 ]" 20 && ok "...the lead is told in its inbox" || bad "lead inbox: $(cat "$LEADLOG")"
[ ! -s "$POSTS" ] && ok "...and nothing is posted" || bad "posted: $(cat "$POSTS")"
grep -q "tries it again only while auto spawn is on, the board says the item is completed and this same session is still live and idle" "$LEADLOG" && ok "...and is told when a retry happens, not that one always does" || bad "retry wording: $(cat "$LEADLOG")"
stuckrun SALA_STACKSHOT_CLIENT="$HOME/fake-client-refuses.py"
[ "$(mval "$RT" state)" = stuck ] && [ "$(told)" = 1 ] && [ ! -s "$POSTS" ] && ok "tried again by the tick and stuck again: no second word" || bad "again: state=$(mval "$RT" state) told=$(told) posts=$(cat "$POSTS")"
printf '%s\n' '#!/bin/bash' 'echo "{\"items\":[{\"shown\":\"ops#5\",\"roles\":[\"mover\"]}]}"' > "$HOME/items-open.sh"
: > "$LEADLOG"; rm -f "$AUTO/.told-$E8"
stuckrun SALA_RETIRE_ITEMS_CMD="bash $HOME/items-open.sh"   # the item is taken up between the tick and the run
[ "$(mval "$RT" state)" = stuck ] && tmux has-session -t "=$E8" 2>/dev/null && [ "$(told)" = 0 ] && [ ! -s "$POSTS" ] && ok "a session that still moves an open item: the retire is withdrawn, nobody is told" || bad "open item: state=$(mval "$RT" state) told=$(told) posts=$(cat "$POSTS")"
leadline=$(grep '^lead=' "$AUTO/$E8"); sed -i 's/^lead=.*/lead=delta-gone-engineer/' "$AUTO/$E8"; rm -f "$AUTO/.told-$E8"; : > "$OPLOG"
stuckrun SALA_STACKSHOT_CLIENT="$HOME/fake-client-refuses.py"
grep -q "reply FAILED: delta-gone-engineer has no live pane" "$OPLOG" && ! grep -q "Slack post stands" "$OPLOG" && ok "nobody to tell: the op log does not claim a Slack post" || bad "op log: $(cat "$OPLOG")"
sed -i "s/^lead=.*/$leadline/" "$AUTO/$E8"
stuckrun
[ "$(mval "$RT" state)" = "done" ] && ! tmux has-session -t "=$E8" 2>/dev/null && ok "once the cause is gone the tick's next retire ends it" || bad "retry: state=$(mval "$RT" state) — $(tail -5 "$HOME/run-stuck.out")"
tmux kill-session -t "=gamma-bar-engineer" 2>/dev/null

echo "== the marker is bound to its session: another session under the name, an old marker, the matching one"
resetauto; rm -f "$TSV" "$HOME"/item.mode; confdef; : > "$OPLOG"
mkreal ops#920 projects/foo gamma-foo-engineer 74 7200; E4=$MKN
grep -q '^tmuxid=\$[0-9][0-9]*:[0-9][0-9]*$' "$AUTO/$E4" && [ "$(tmux list-sessions -F '#{session_name} #{session_id}:#{session_created}' | awk -v n="$E4" '$1==n {print $2}')" = "$(sed -n 's/^tmuxid=//p' "$AUTO/$E4")" ] && ok "the done spawn bound its marker: a tmuxid line equal to the live session's id and creation epoch" || bad "no tmuxid: $(paste -sd' ' "$AUTO/$E4")"
GOODID=$(sed -n 's/^tmuxid=//p' "$AUTO/$E4"); itemmode completed
# (1) a live session of that name that is not the one the marker was written for: the door refuses, the tick queues nothing and removes nothing
sed -i 's/^tmuxid=.*/tmuxid=$9999:1/' "$AUTO/$E4"; S0=$(state)
rcall "$E4" ops#920
[ "$RC" = 16 ] && has "$OUT" "does not belong to the live session" && [ "$(state)" = "$S0" ] && ok "a marker whose identity is not the live session's: the door exits 16, nothing queued" || bad "other session, door: rc=$RC state=$(state) — $OUT"
rm -f "$AUTO/.try-$E4"; : > "$OPLOG"; tick
[ "$RC" = 0 ] && [ "$(state)" = "$S0" ] && [ -f "$AUTO/$E4" ] && tmux has-session -t "=$E4" 2>/dev/null && ! grep -q "auto idle retire of $E4" "$OPLOG" && [ ! -e "$AUTO/.try-$E4" ] && ok "the tick skips it: no retire queued, no board look, the marker and the session stand" || bad "other session, tick: rc=$RC state=$(state) log=$(cat "$OPLOG") — $OUT"
# (3) an old marker with no identity line
sed -i '/^tmuxid=/d' "$AUTO/$E4"
rcall "$E4" ops#920
[ "$RC" = 16 ] && has "$OUT" "does not belong to the live session" && [ "$(state)" = "$S0" ] && ok "an old marker with no identity line: refused with 16" || bad "no identity, door: rc=$RC state=$(state) — $OUT"
tick
[ "$RC" = 0 ] && [ "$(state)" = "$S0" ] && [ -f "$AUTO/$E4" ] && ok "...and skipped by the tick, its marker left in place" || bad "no identity, tick: rc=$RC state=$(state) — $OUT"
# the runner asks again: a retire queued while the marker matched, the session replaced before it runs
printf 'tmuxid=%s\n' "$GOODID" >> "$AUTO/$E4"; rcall "$E4" ops#920; R5=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ -n "$R5" ] && ok "(the matching marker queues $R5)" || bad "matching, queue: rc=$RC — $OUT"
sed -i 's/^tmuxid=.*/tmuxid=$9999:1/' "$AUTO/$E4"; "$SALA" op --run "$R5" >/dev/null 2>&1
[ "$(mval "$R5" state)" = stuck ] && has "$(mval "$R5" result)" "does not belong to the live session" && tmux has-session -t "=$E4" 2>/dev/null && ok "a retire queued before the session was replaced: stuck by the runner's re-check, nothing ended" || bad "runner: state=$(mval "$R5" state) result=$(mval "$R5" result)"
rm -f "$OPS/$R5.op" "$DONE/$R5.op"
# ...and again once the recycle lock is held: the runner waits for the lock, the session is replaced meanwhile, and the retire must not run (a wait can last minutes)
sed -i '/^tmuxid=/d' "$AUTO/$E4"; printf 'tmuxid=%s\n' "$GOODID" >> "$AUTO/$E4"; rm -f "$AUTO/.try-$E4"; rcall "$E4" ops#920; R6=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT")
[ "$RC" = 0 ] && [ -n "$R6" ] && ok "(the matching marker queues $R6)" || bad "matching, queue for the lock: rc=$RC — $OUT"
( exec 9>>"$SALA_LOG_DIR/salamander-recycle.lock"; flock -x 9; sleep 3 ) & LKH=$!; sleep 1
"$SALA" op --run "$R6" >"$HOME/run-r6.out" 2>&1 & RUNP=$!; sleep 1
sed -i 's/^tmuxid=.*/tmuxid=$9999:1/' "$AUTO/$E4"   # the session under the name is another one now, while the runner waits
wait "$RUNP" 2>/dev/null; wait "$LKH" 2>/dev/null
[ "$(mval "$R6" state)" = stuck ] && has "$(mval "$R6" result)" "does not belong to the live session" && has "$(mval "$R6" result)" "nothing was ended" && ! grep -q "running: salamander" "$HOME/run-r6.out" && [ ! -s "$HOME/helper-runs.txt" ] && tmux has-session -t "=$E4" 2>/dev/null && [ -f "$AUTO/$E4" ] && ok "a session replaced while the runner waited for the lock: stuck, no retire run, no helper, the session and its marker stand" || bad "after the lock: state=$(mval "$R6" state) result=$(mval "$R6" result) — $(tail -4 "$HOME/run-r6.out")"
rm -f "$OPS/$R6.op" "$DONE/$R6.op" "$HOME/run-r6.out"
# (2) the matching session retires as before, by the door and by the tick
sed -i '/^tmuxid=/d' "$AUTO/$E4"; printf 'tmuxid=%s\n' "$GOODID" >> "$AUTO/$E4"; rm -f "$AUTO/.try-$E4"; : > "$OPLOG"; tick
RT2=$(ls "$OPS"/*.op 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/\.op$//' | while read -r o; do [ "$(mval "$o" verb)" = retire ] && echo "$o"; done)
[ "$(echo "$RT2" | wc -l)" = 1 ] && [ "$(mvals "$RT2" arg)" = "$E4" ] && grep -q "auto idle retire of $E4 .*: queued" "$OPLOG" && ok "the matching session: the tick queues its retire as before" || bad "matching, tick: ops=$RT2 log=$(cat "$OPLOG") — $OUT"
"$SALA" op --run "$RT2" >"$HOME/run-rt2.out" 2>&1
[ "$(mval "$RT2" state)" = done ] && ! tmux has-session -t "=$E4" 2>/dev/null && [ ! -e "$AUTO/$E4" ] && ok "...and the run ends it: the session is gone, its marker too" || bad "matching, run: state=$(mval "$RT2" state) — $(tail -5 "$HOME/run-rt2.out")"
# (1, the probe) the engineer's session killed and another started under the same name
resetauto; mkreal ops#921 projects/baz gamma-baz-engineer 75 7200; E5=$MKN
tmux kill-session -t "=$E5"; tmux new-session -d -s "$E5"; S0=$(state)
rcall "$E5" ops#921
[ "$RC" = 16 ] && has "$OUT" "does not belong to the live session" && [ "$(state)" = "$S0" ] && ok "the session killed and another made under its name: the door refuses (16), nothing queued" || bad "probe: rc=$RC state=$(state) — $OUT"
rm -f "$AUTO/.try-$E5"; : > "$OPLOG"; tick
[ "$(state)" = "$S0" ] && [ -f "$AUTO/$E5" ] && ! grep -q "auto idle retire of $E5" "$OPLOG" && ok "...and the tick queues nothing and keeps the marker" || bad "probe, tick: state=$(state) log=$(cat "$OPLOG")"
tmux kill-session -t "=$E5" 2>/dev/null; tmux set-environment -g FAKE_IDLE_AGE 60; rm -f "$HOME"/item.mode

echo "== stackshot says yes to the registration and its record never shows the name: one post, and the name is not queued again"
resetauto; rm -f "$TSV"; : > "$POSTS"; : > "$HOME/drop-listing"
call ops#310 projects/baz gamma-baz-engineer
OP7=$(sed -n 's/^queued op \([^:]*\):.*/\1/p' <<< "$OUT"); N7=$(mval "$OP7" arg)
"$SALA" op --run "$OP7" >"$HOME/run7.out" 2>&1
[ "$(mval "$OP7" state)" = stuck ] && has "$(mval "$OP7" result)" "the record does not show it" && ! tmux has-session -t "=$N7" 2>/dev/null && [ ! -e "$AUTO/$N7" ] && ok "the run is stuck on the read-back: no session, no marker" || bad "unread: state=$(mval "$OP7" state) result=$(mval "$OP7" result)"
[ "$(grep -c '^%%$' "$POSTS")" = 1 ] && has "$(<"$POSTS")" "Nobody has been asked to fix it: it needs a person." && ok "one post, and it does not claim the server will fix it" || bad "posts: $(<"$POSTS")"
S0=$(state); call ops#311 projects/baz gamma-baz-engineer
[ "$RC" = 15 ] && has "$OUT" "'$N7' is not queued again" && [ "$(state)" = "$S0" ] && [ "$(grep -c '^%%$' "$POSTS")" = 1 ] && ok "the next call for that name: exit 15, nothing queued, no second post" || bad "queued again: rc=$RC — $OUT; posts: $(<"$POSTS")"
sed -i "s/^ended=.*/ended=$(($(date +%s) - 90000))/" "$DONE/$OP7.op"; call ops#312 projects/baz gamma-baz-engineer
[ "$RC" = 0 ] && ok "a day later the name is tried again" || bad "after a day: rc=$RC — $OUT"
rm -f "$HOME/drop-listing" "$OPS"/*.op; resetauto; rm -f "$TSV"

[ "$fail" = 0 ] && echo "autospawn: pass" || echo "autospawn: FAIL"
exit $fail
