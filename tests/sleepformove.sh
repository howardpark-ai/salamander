#!/usr/bin/env bash
# The sleep for a move into a VM (`sala op sleep --only NAME --for-move VM`, lib/sleep.sh, lib/peernames.py, lib/op.sh): a front agent may be put to sleep alone,
# on the owner's words, when VM is one of SALA_PEERS_FILE's and has no session of that name. What is checked, on a private tmux server with the compiled fake
# claude and a fake VM (a TLS server of this suite's own on 127.0.0.1):
#  - refused, with nothing queued and nothing changed: no words (or a reason in their place), a taken name, an unknown VM, a VM that does not answer, a busy
#    session, more than one name; SALA_MOVE from the caller's environment lets no front agent through; a sleep without --for-move still refuses it;
#  - with the words one operation is queued, its runner puts the front agent to sleep, and a waiting stackshot line never wakes it;
#    an ordinary sleeper with a line is woken as before; `wake` takes the mark off.
# Usage: bash tests/sleepformove.sh   (exit 0 = pass)
unset SALA_MASTER SALA_LOCK_WHO SALA_LOCK_WAIT SALA_SLEEP_DIR SALA_FLEET_HOSTS SALA_CGROUP_FILE SALA_OP_QUEUE SALA_SESSION_ID SALA_STACKSHOT_INBOX \
      SALA_STACKSHOT_DIR SALA_STACKSHOT_CLIENT SALA_OP_ID SALA_OP_FROM SALA_CHAT_SESSION SALA_MOVE SALA_PEERS_FILE
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
sandbox_init --tmux --fake-claude
as_op_unit
VMPID=""
on_cleanup() { [ -z "$VMPID" ] || kill "$VMPID" 2>/dev/null; }
mkdir -p "$HOME/.claude-team" "$HOME/work" "$HOME/vm"
printf '{"fake":true}\n' > "$HOME/.claude-team/.credentials.json"
cat > "$HOME/.local/bin/systemctl" <<'EOF'
#!/bin/bash
case "$*" in *is-active*) exit 3 ;; *is-system-running*) echo running; exit 0 ;; *cat*tmux.service*) exit 1 ;; *) exit 0 ;; esac
EOF
chmod +x "$HOME/.local/bin/systemctl"
export SALA_LIMIT_ALERT=off SALA_LIMIT_RESUME=off SALA_STUCK_POST=off SALA_OP_STUCK=off SALA_OP_QUEUE=off
$T new-session -d -s sala-test-keep -x 200 -y 50 -c "$HOME"; $T set -g exit-empty off

# the fake VM: GET /api/sessions with the key answers one session, sala-test-taken
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=vm -keyout "$HOME/vm/key.pem" -out "$HOME/vm/cert.pem" 2>/dev/null || { bad "openssl"; exit 1; }
printf 'k-%s\n' "$RANDOM$RANDOM" > "$HOME/vm/peer.key"
cat > "$HOME/vm/serve.py" <<'EOF'
import http.server, json, ssl, sys
from pathlib import Path
d = Path(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path == "/api/sessions" and self.headers.get("X-Sala-Peer-Key") == (d / "peer.key").read_text().strip()
        body = json.dumps({"groups": [{"sessions": [{"name": "sala-test-taken"}]}]}).encode() if ok else b"{}"
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
c.load_cert_chain(d / "cert.pem", d / "key.pem")
s.socket = c.wrap_socket(s.socket, server_side=True)
(d / "port").write_text(str(s.server_address[1]))
s.serve_forever()
EOF
python3 "$HOME/vm/serve.py" "$HOME/vm" >/dev/null 2>&1 & VMPID=$!
waitfor "[ -s '$HOME/vm/port' ]" 100 || { bad "the fake VM did not start"; exit 1; }
peer() { printf '{"name":"%s","url":"https://127.0.0.1:%s","key_file":"%s","cert_file":"%s"}' "$1" "$2" "$HOME/vm/peer.key" "$HOME/vm/cert.pem"; }
printf '{"peers":[%s,%s]}\n' "$(peer vm-a "$(<"$HOME/vm/port")")" "$(peer vm-down 1)" > "$HOME/vm/peers.json"
export SALA_PEERS_FILE="$HOME/vm/peers.json"

lib_r common.sh; COMMON=$LIB_FILE
# shellcheck source=/dev/null
. "$COMMON"
MAP="$SALA_SIDECAR"; OPS="$SALA_STATE_DIR/ops"
now0=$(date +%s); START=$((now0 - 10800)); TURN=$((now0 - 7200))
mk() {  # <suffix> <uuid n>
    local n="$1" u; u=$(uuid "$2")
    $T new-session -d -s "sala-test-$n" -c "$HOME" -e FAKE_SESSION_ID="$u" -e FAKE_NAME="sala-test-$n" -e FAKE_LOG="$FAKE_LOG" -e FAKE_TYPED_LOG="$FAKE_TYPED_LOG" \
        -e FAKE_STARTED_AT="$START" -e FAKE_TURN_MS=1500 -e FAKE_IDLE_AGE=4000
    $T send-keys -t "sala-test-$n" 'claude' Enter
}
claudepid() { local pp; pp=$($T list-panes -t "=sala-test-$1" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$pp" ] && claude_pid_under "$pp" 2>/dev/null; }
hasclaude() { [ -n "$(claudepid "$1")" ]; }
run() { OUT=$("$SALA" "$@" 2>&1); RC=$?; }
opfiles() { ls "$OPS"/*.op 2>/dev/null; }
export SALA_SLEEP_DIR

mk front 21; mk taken 22; mk busy 23; mk back 24
fake_up sala-test-front sala-test-taken sala-test-busy sala-test-back || exit 1
for n in front taken busy back; do "$SALA" adopt "sala-test-$n" >/dev/null 2>&1 || bad "adopt sala-test-$n failed"; done
for n in front taken busy; do sessions_set "sala-test-$n" role=front >/dev/null 2>&1 || bad "tag $n failed"; done
mkdir -p "$SALA_BUSY_DIR"
for u in 21 22 23 24; do printf 'id=t%s\nepoch=%s\nseen=\nseen_status=idle\ntasks=0\ncrons=0\n' "$u" "$TURN" > "$SALA_BUSY_DIR/$(uuid "$u")"; done
set_reg_status "$(claudepid busy)" busy
UF=$(uuid 21); UB=$(uuid 24)
W=(--from sala-test-asker --words "move it to the vm")
untouched() { [ -z "$(opfiles)" ] && [ -z "$(ls -A "$SALA_SLEEP_DIR" 2>/dev/null)" ] && hasclaude "$1"; }   # <suffix>

echo "== refusals"
run op sleep --only sala-test-front --for-move vm-a --from sala-test-asker
[ "$RC" != 0 ] && has "$OUT" "no --words" && untouched front && ok "no words: refused" || bad "no words: rc=$RC $OUT"
run op sleep --only sala-test-front --for-move vm-a --why "a reason of words" --from sala-test-asker
[ "$RC" != 0 ] && untouched front && ok "a reason in place of the words: refused" || bad "why: rc=$RC $OUT"
run op sleep --only sala-test-taken --for-move vm-a "${W[@]}"
[ "$RC" != 0 ] && has "$OUT" "is taken in the VM 'vm-a'" && untouched taken && ok "the name is taken in the VM: refused" || bad "taken: rc=$RC $OUT"
run op sleep --only sala-test-front --for-move vm-nosuch "${W[@]}"
[ "$RC" != 0 ] && has "$OUT" "unknown VM 'vm-nosuch'" && untouched front && ok "unknown VM: refused" || bad "unknown: rc=$RC $OUT"
run op sleep --only sala-test-front --for-move vm-down "${W[@]}"
[ "$RC" != 0 ] && has "$OUT" "could not be asked" && untouched front && ok "a VM that does not answer: refused, no answer is not free" || bad "down: rc=$RC $OUT"
run op sleep --only sala-test-busy --for-move vm-a "${W[@]}"
[ "$RC" != 0 ] && has "$OUT" "registry says" && untouched busy && ok "busy: refused" || bad "busy: rc=$RC $OUT"
run op sleep --only sala-test-front --only sala-test-back --for-move vm-a "${W[@]}"
[ "$RC" != 0 ] && has "$OUT" "exactly one --only" && untouched front && ok "two names: refused" || bad "two: rc=$RC $OUT"
run op sleep --only sala-test-front "${W[@]}"
[ "$RC" != 0 ] && has "$OUT" "a front agent" && untouched front && ok "without --for-move the front agent is refused as before" || bad "plain: rc=$RC $OUT"
OUT=$(SALA_MOVE=1 "$SALA" op sleep --only sala-test-front "${W[@]}" 2>&1); RC=$?
[ "$RC" != 0 ] && has "$OUT" "a front agent" && untouched front && ok "SALA_MOVE from the caller's environment changes nothing" || bad "env: rc=$RC $OUT"

echo "== with the words"
run op sleep --only sala-test-front --for-move vm-a "${W[@]}"
f=$(opfiles | head -1)
[ "$RC" = 0 ] && [ -n "$f" ] && ok "queued" || bad "queue: rc=$RC $OUT"
id=$(basename "${f:-none}" .op)
run op --run "$id"
[ -f "$SALA_SLEEP_DIR/$UF" ] && ! hasclaude front && [ "$(cat "$SALA_SLEEP_DIR.moving/$UF" 2>/dev/null)" = vm-a ] && ok "the runner put the front agent to sleep and marked the move" || bad "run: rc=$RC $OUT"
printf 'ab01\tsala-test-back\t%s\t%s\t%s\t0\t0\tmy own note\n' "$UB" "$(date +%s)" "$(claudepid back)" > "$SALA_LOG_DIR/salamander-notes.tsv"
OUT=$(SALA_OP_ID=1760000000-1 SALA_OP_FROM=sala-test-back SALA_SLEEP_ASKER_WAIT=2 "$SALA" sleep sala-test-back --for-move vm-a 2>&1); RC=$?
[ "$RC" = 76 ] && has "$OUT" "note ab01 waits for it" && hasclaude back && ok "a session moving itself is held by its own note: a move carries none over" || bad "own note, move: rc=$RC $OUT"
rm -f "$SALA_LOG_DIR/salamander-notes.tsv"
run sleep sala-test-back
[ "$RC" = 0 ] && [ -f "$SALA_SLEEP_DIR/$UB" ] && [ ! -e "$SALA_SLEEP_DIR.moving/$UB" ] && ok "an ordinary sleep leaves no move mark" || bad "back: rc=$RC $OUT"

echo "== a line that waits"
mkdir -p "$SALA_STACKSHOT_INBOX/msg"
printf '{"to":"sala-test-front","text":"hello"}\n' > "$SALA_STACKSHOT_INBOX/msg/m1.json"
printf '{"to":"sala-test-back","text":"hello"}\n' > "$SALA_STACKSHOT_INBOX/msg/m2.json"
run watch --wake --dry-run
! has "$OUT" sala-test-front && has "$OUT" sala-test-back && ok "the sleeper on its way is not woken; an ordinary sleeper is" || bad "wake dry: $OUT"
touch -d '2 days ago' "$SALA_SLEEP_DIR.moving/$UF"
run watch --wake --dry-run
! has "$OUT" sala-test-front && ok "two days on: still not woken for a line" || bad "old mark: $OUT"
run wake sala-test-front
[ "$RC" = 0 ] && [ ! -e "$SALA_SLEEP_DIR.moving/$UF" ] && [ ! -e "$SALA_SLEEP_DIR/$UF" ] && ok "wake takes the move mark off" || bad "wake: rc=$RC $OUT"

[ "$fail" = 0 ] && echo "sleepformove: pass" || echo "sleepformove: FAIL"
exit $fail
