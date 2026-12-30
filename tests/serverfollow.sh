#!/usr/bin/env bash
# The web server that follows the released branch (lib/server_follow.py) and the watch on it from another machine
# (lib/server_probe.py), docs/web-server.md. A local repository stands in for the public one behind a fake git, and fake
# systemctl and uv stand in for the machine: nothing real is restarted, synced or posted.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"
lib_r server_follow.py; FOLLOW=$LIB_FILE
lib_r server_probe.py; PROBE=$LIB_FILE
sandbox_init
T=$HOME
SERVER_PIDS=()
on_cleanup() { local p; for p in ${SERVER_PIDS[@]+"${SERVER_PIDS[@]}"}; do kill "$p" 2>/dev/null; wait "$p" 2>/dev/null; done; }

REAL_GIT=$(command -v git)
URL=https://example.invalid/repo
REMOTE=$T/remote; CO=$T/checkout; STATUS=$T/state/status.json; FAKE=$T/fake; BIN=$T/fakebin
mkdir -p "$FAKE" "$BIN"; : > "$FAKE/failed-units"
export FAKE URL REMOTE REAL_GIT CO
g() { "$REAL_GIT" -C "$REMOTE" -c user.name=t -c user.email=t@example.invalid -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }
"$REAL_GIT" init -q -b main "$REMOTE"
commit() {  # <what the app of this commit does> → the commit id
    mkdir -p "$REMOTE/web"; echo "$1" > "$REMOTE/web/app.txt"; date +%N > "$REMOTE/web/stamp"
    g add -A; g commit -qm "$1"; g rev-parse HEAD
}
release() { g branch -qf released "$1"; }

cat > "$BIN/git" <<'SH'
#!/usr/bin/env bash
# the https address stands for the local repository; what the caller allowed and asked is noted first
echo "protocol=${GIT_ALLOW_PROTOCOL:-} prompt=${GIT_TERMINAL_PROMPT:-} global=${GIT_CONFIG_GLOBAL:-} :: $*" >> "$FAKE/git.log"
args=(); for a in "$@"; do [ "$a" = "$URL" ] && a=$REMOTE; args+=("$a"); done
GIT_ALLOW_PROTOCOL=file exec "$REAL_GIT" "${args[@]}"
SH
cat > "$BIN/uv" <<'SH'
#!/usr/bin/env bash
echo "$*" >> "$FAKE/uv.log"
app=$(cat "$CO/web/app.txt")
[ "$app" != nosync ] && [ ! -e "$FAKE/sync-always-fails" ]
SH
cat > "$BIN/systemctl" <<'SH'
#!/usr/bin/env bash
case " $* " in
    *" restart "*) app=$(cat "$CO/web/app.txt"); echo "$app $*" >> "$FAKE/restart.log"; [ "$app" != norestart ] || exit 1; echo "$app" > "$FAKE/running" ;;
    *" is-active "*) exit 0 ;;
    *" list-units "*) cat "$FAKE/failed-units" ;;
esac
SH
chmod +x "$BIN"/git "$BIN"/uv "$BIN"/systemctl

# the web app and, for the probe, a server VM's status address
cat > "$T/http.py" <<'PY'
import http.server, os, socketserver, sys, time
fake, portfile = sys.argv[1], sys.argv[2]
def read(name, default=""):
    try:
        return open(os.path.join(fake, name)).read().strip()
    except OSError:
        return default
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def answer(self, code, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == "/app":
            return self.answer(500 if read("running") == "broken" else 200)
        if self.path == "/elsewhere":
            open(os.path.join(fake, "followed"), "w").write(str(self.headers.get("X-Sala-Status-Key")))
            return self.answer(200, read("remote-status").encode())
        if read("garbage"):
            self.wfile.write(b"garbage\r\n\r\n")
            self.close_connection = True
            return
        if read("trickle"):
            keyed = self.headers.get("X-Sala-Status-Key") == "probe-secret"
            body = read("remote-status").encode() if keyed else b""
            try:
                self.wfile.write(b"HTTP/1.1 200 OK\r\n" if keyed else b"HTTP/1.1 401 Unauthorized\r\n")
                for _ in range(12):
                    self.wfile.write(b"X-Slow: 1\r\n"); self.wfile.flush(); time.sleep(0.4)
                self.wfile.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
            except OSError:
                pass
            self.close_connection = True
            return
        if read("redirect"):
            return self.answer(302, headers=[("Location", "/elsewhere")])
        if self.headers.get("X-Sala-Status-Key") == "probe-secret":
            return self.answer(int(read("keyed-code", "200")), read("remote-status").encode())
        return self.answer(int(read("keyless-code", "401")))
if len(sys.argv) > 3:
    class U(socketserver.ThreadingUnixStreamServer):
        def get_request(self):
            return super().get_request()[0], ("local", 0)
    s = U(sys.argv[3], H)
else:
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    open(portfile + ".new", "w").write(str(s.server_address[1]))
    os.replace(portfile + ".new", portfile)
s.serve_forever()
PY
python3 -I "$T/http.py" "$FAKE" "$T/port" & SERVER_PIDS+=($!)
waitfor '[ -s "$T/port" ]' 40 || { bad "the stand-in server did not start"; exit 1; }
PORT=$(cat "$T/port")

follow() {
    env PATH="$BIN:$PATH" SALA_FOLLOW_URL="${FOLLOW_URL:-$URL}" SALA_FOLLOW_CHECKOUT="$CO" SALA_STATUS_FILE="$STATUS" \
        SALA_FOLLOW_UNITS="t-web.service t-proxy.service" SALA_FOLLOW_PROBE_URL="${APP_URL:-http://127.0.0.1:$PORT/app}" SALA_FOLLOW_PROBE_SOCKET="${SOCKET:-}" SALA_FOLLOW_PROBE_SECONDS=1 \
        python3 -I "$FOLLOW" > "$T/follow.out" 2>&1
}
st() { python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): d=d[k]
print(json.dumps(d) if isinstance(d,(list,dict)) or d is None else d)' "$STATUS" "$1" 2>/dev/null; }
is() { [ "$2" = "$3" ] && ok "$1" || bad "$1: got '$2', wanted '$3' ($(tail -3 "$T/follow.out" | tr '\n' ' '))"; }
restarts() { [ -f "$FAKE/restart.log" ] && wc -l < "$FAKE/restart.log" || echo 0; }
running() { cat "$FAKE/running" 2>/dev/null; }
head_of() { "$REAL_GIT" -C "$CO" rev-parse HEAD 2>/dev/null; }

echo "== only the released branch is taken"
c1=$(commit good1)
follow; is "no released branch: refused" "$? $(st result)" "1 ref-missing"
is "no released branch: nothing restarted" "$(restarts)" 0
release "$c1"; commit good2 >/dev/null
follow; is "the released commit is deployed" "$? $(st result)" "0 ok"
is "main is ahead and is not taken" "$(head_of) $(st commit)" "$c1 $c1"
is "the app of that commit runs" "$(running)" good1
grep -q 'sync .*--frozen .*--no-build' "$FAKE/uv.log" && ok "uv sync is frozen and builds nothing" || bad "uv: $(cat "$FAKE/uv.log")"
grep -qv '^protocol=https prompt=0 global=/dev/null ' <<<"$(grep ' fetch ' "$FAKE/git.log")" && bad "a fetch ran with another protocol, a prompt or a user config" || ok "fetched over https only, with no prompt and no user config"
is "the status file is readable by the app's user" "$(stat -c %a "$STATUS")" 644
n=$(restarts); uvn=$(wc -l < "$FAKE/uv.log")
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); d["checked"]=1; json.dump(d,open(sys.argv[1],"w"))' "$STATUS"
follow; is "already there: nothing is synced or restarted" "$? $(restarts) $(wc -l < "$FAKE/uv.log")" "0 $n $uvn"
[ "$(st checked)" -gt 1 ] && ok "and the status is fresh again" || bad "checked: $(st checked)"

echo "== a released commit that main does not hold is refused"
g checkout -qb side "$c1"; s1=$(commit side); g checkout -q main; release "$s1"
follow; is "off main: refused" "$? $(st result) $(head_of) $(restarts)" "1 ref-not-on-main $c1 $n"

echo "== a failure goes back to the previous commit"
for bad_app in broken:probe-failed nosync:sync-failed norestart:restart-failed; do
    app=${bad_app%:*}; want=${bad_app#*:}
    c=$(commit "$app"); release "$c"
    follow; is "$app: recorded" "$? $(st result)" "1 $want"
    is "$app: back on the previous commit and running it" "$(head_of) $(st commit) $(running)" "$c1 $c1 good1"
done
[ "$(st failures.total)" -ge 3 ] && ok "failures are counted" || bad "total: $(st failures.total)"
follow; follow; n=$(restarts); total=$(st failures.total)
follow; is "a commit that failed three times is not tried again" "$? $(st result) $(restarts) $(st failures.total)" "1 restart-failed $n $total"
release "$c1"
follow; is "released moved back: healthy again" "$? $(st result) $(st failures.in_a_row) $(restarts)" "0 ok 0 $n"
release "$c"; follow; [ "$(restarts)" -gt "$n" ] && ok "and released there again, it is tried again" || bad "not tried again: $(st result)"
release "$c1"; follow

echo "== a run cut off half way is finished by the next one"
c3=$(commit good3); release "$c3"
follow; is "a new release is followed" "$(st commit) $(running)" "$c3 good3"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); d["dirty"]=True; json.dump(d,open(sys.argv[1],"w"))' "$STATUS"
n=$(restarts); follow; is "an unfinished deploy is run again" "$? $(restarts)" "0 $((n + 1))"

echo "== a web app that listens on a socket of its own is probed there"
python3 -I "$T/http.py" "$FAKE" "$T/unused" "$T/web.sock" & SERVER_PIDS+=($!)
waitfor '[ -S "$T/web.sock" ]' 40 || bad "the stand-in socket did not start"
c5=$(commit good5); release "$c5"
SOCKET=$T/web.sock APP_URL=http://localhost/app follow; is "probed over the socket" "$? $(st commit)" "0 $c5"
c6=$(commit good6); release "$c6"
SOCKET=$T/none.sock APP_URL=http://localhost/app follow; is "no socket to answer: the probe fails" "$? $(st result)" "1 rollback-failed"
follow; is "and the next run deploys it" "$(st commit)" "$c6"

echo "== when the way back fails too"
c4=$(commit good4); release "$c4"; touch "$FAKE/sync-always-fails"
follow; is "rollback failure is its own result" "$? $(st result)" "1 rollback-failed"
rm -f "$FAKE/sync-always-fails"
follow; is "and the next run deploys" "$? $(st result) $(st commit)" "0 ok $c4"

echo "== failed units, a dead remote, a wrong address"
printf 'x.service loaded failed failed X\ny.timer loaded failed failed Y\n' > "$FAKE/failed-units"
follow; is "failed units are named" "$(st units_failed)" '["x.service", "y.timer"]'
: > "$FAKE/failed-units"
mv "$REMOTE" "$REMOTE.away"; n=$(restarts); follow; is "no remote: recorded, nothing touched" "$? $(st result) $(restarts) $(head_of)" "1 fetch-failed $n $c4"; mv "$REMOTE.away" "$REMOTE"
FOLLOW_URL=ssh://example.invalid/repo follow; is "an address that is not plain https is refused" "$?" 2
FOLLOW_URL=https://user:pw@example.invalid/repo follow; is "an address that carries a credential is refused" "$?" 2

echo "== never older than the running commit, whatever the status file says"
run=$c4
older() { follow; is "$1" "$? $(st result) $(head_of) $(running) $(restarts)" "1 ref-older $run good4 $n"; }
release "$c6"; n=$(restarts); older "an ancestor of the running commit is refused"
is "and the status still names the running one" "$(st commit)" "$run"
rm -f "$STATUS"; older "with the status file lost"
echo 'not json' > "$STATUS"; older "with it damaged"
printf '{"commit":"%s","failures":7,"retry":"x","dirty":true}' "$c1" > "$STATUS"; older "with it naming an older commit"
g checkout -qb late "$c6"; l1=$(commit late); g checkout -q main; g merge -q --no-edit -X theirs late >/dev/null; release "$l1"
older "a commit main holds that does not contain the running one is refused"
rm -f "$STATUS"; b=$(commit broken); release "$b"
follow; is "a failure with no status file still goes back to the running commit" "$? $(st result) $(head_of) $(running)" "1 probe-failed $run good4"
b=$(commit broken); release "$b"; "$REAL_GIT" -C "$CO" fetch -q "$REMOTE" "$b"; "$REAL_GIT" -C "$CO" checkout -q "$b"
rm -f "$STATUS"
follow; is "a cut-off deploy that then fails goes back to the version before" "$? $(st result) $(head_of) $(st commit)" "1 probe-failed $run $run"

echo "== main is asked afresh, and the checkout cannot redraw it"
off=$(commit good7); release "$off"; g reset -q --hard HEAD~1
follow
is "a commit main no longer holds is refused" "$(st result) $(head_of)" "ref-not-on-main $run"
"$REAL_GIT" -C "$CO" replace --graft "$(g rev-parse main)" "$off"
follow; is "a replace ref in the checkout does not put it back" "$(st result) $(head_of)" "ref-not-on-main $run"

echo "== nothing in the checkout or the environment redirects git"
EVIL=$T/evil; "$REAL_GIT" clone -q "$REMOTE" "$EVIL"
e() { "$REAL_GIT" -C "$EVIL" -c user.name=t -c user.email=t@example.invalid -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }
echo evil > "$EVIL/web/app.txt"; e commit -qam evil; bad_commit=$(e rev-parse HEAD); e branch -qf released HEAD
release "$run"
untouched() { is "$1" "$? $(st result) $(head_of) $(running)" "0 ok $run good4"; "$REAL_GIT" -C "$CO" config --file "$CO/.git/config" --unset-all "url.$EVIL.insteadof" 2>/dev/null; }
"$REAL_GIT" config --file "$CO/.git/config" "url.$EVIL.insteadOf" "$REMOTE"
follow; untouched "insteadOf in the checkout's config"
"$REAL_GIT" config --file "$T/included" "url.$EVIL.insteadOf" "$REMOTE"; "$REAL_GIT" config --file "$CO/.git/config" include.path "$T/included"
follow; untouched "an included file"
"$REAL_GIT" config --file "$CO/.git/config" extensions.worktreeConfig true; "$REAL_GIT" config --file "$CO/.git/config" core.repositoryformatversion 1
"$REAL_GIT" config --file "$CO/.git/config.worktree" "url.$EVIL.insteadOf" "$REMOTE"
follow; untouched "config.worktree"
GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0="url.$EVIL.insteadOf" GIT_CONFIG_VALUE_0="$REMOTE" follow; untouched "GIT_CONFIG variables"
cp -a "$CO/.git" "$T/othergit"; "$REAL_GIT" config --file "$T/othergit/config" "url.$EVIL.insteadOf" "$REMOTE"; echo "$T/othergit" > "$CO/.git/commondir"
follow; untouched "a commondir that points elsewhere"
"$REAL_GIT" -C "$CO" cat-file -e "$bad_commit" 2>/dev/null && bad "the other repository was fetched" || ok "the other repository was never read"

printf '#!/bin/sh\ntouch "%s/ran-hook"\n' "$T" > "$T/post-checkout"; chmod +x "$T/post-checkout"
mkdir -p "$CO/.git/hooks" "$CO/.git/info"; cp "$T/post-checkout" "$CO/.git/hooks/"
"$REAL_GIT" config --file "$CO/.git/config" core.hooksPath "$T"
"$REAL_GIT" config --file "$CO/.git/config" filter.x.smudge "touch $T/ran-filter; cat"; echo '* filter=x' > "$CO/.git/info/attributes"
g checkout -q main; run=$(commit good4); release "$run"
follow; is "a release is taken beside them" "$? $(st commit)" "0 $run"
[ ! -e "$T/ran-hook" ] && [ ! -e "$T/ran-filter" ] && ok "no hook or filter of the checkout ran" || bad "ran: $(ls "$T"/ran-*)"

echo "== a lock a killed git left behind is cleared"
mkdir -p "$CO/.git/refs/sala" "$CO/.git/refs/remotes/origin"
touch "$CO/.git/index.lock" "$CO/.git/HEAD.lock" "$CO/.git/refs/sala/running.lock" "$CO/.git/refs/remotes/origin/main.lock"
run=$(commit good4); release "$run"
follow; is "the next release is taken" "$? $(st result) $(st commit)" "0 ok $run"

echo "== no ref in the checkout decides what is taken"
cg() { "$REAL_GIT" -C "$CO" "$@"; }
mkdir -p "$CO/.git/refs/remotes/origin"
cg update-ref refs/remotes/origin/released "$run"; cg symbolic-ref refs/remotes/origin/main refs/remotes/origin/released
kept=$run; commit unreleased >/dev/null
follow; is "a symref does not write main into released" "$? $(st result) $(head_of) $(running)" "0 ok $kept good4"
follow; is "nor on the next run" "$(head_of) $(running)" "$kept good4"
cg update-ref refs/sala/low "$c6"; cg symbolic-ref HEAD refs/sala/low; release "$c6"; n=$(restarts)
follow; is "a HEAD pointed at an older ref does not lower the floor" "$? $(st result) $(running) $(restarts)" "1 ref-older good4 $n"
echo "$kept" > "$CO/.git/HEAD"; release "$kept"

echo "== links in .git are not followed"
OUT=$T/outside; mkdir -p "$OUT/info" "$OUT/objinfo"; echo mine > "$OUT/victim"; echo mine > "$OUT/info/attributes"; echo mine > "$OUT/objinfo/alternates"
rm -rf "$CO/.git/info" "$CO/.git/objects/info"
ln -s "$OUT/info" "$CO/.git/info"; ln -s "$OUT/objinfo" "$CO/.git/objects/info"; ln -s "$OUT/victim" "$CO/.git/config.part"
follow; is "the run is healthy" "$? $(st result)" "0 ok"
is "nothing outside was written or removed" "$(cat "$OUT/victim" "$OUT/info/attributes" "$OUT/objinfo/alternates" 2>&1 | tr '\n' ' ')" "mine mine mine "

echo "== an empty HEAD is recovered from"
: > "$CO/.git/HEAD"; release "$c6"; n=$(restarts)
follow; is "and an older commit is still refused" "$? $(st result) $(restarts)" "1 ref-older $n"
: > "$CO/.git/HEAD"; g checkout -q main; run=$(commit good4); release "$run"
follow; is "the next release is taken" "$? $(st result) $(st commit) $(head_of)" "0 ok $run $run"

echo "== the watch from another machine"
printf 'probe-secret\n' > "$T/probe.key"; PSTATE=$T/probe-state.json
healthy() { printf '{"commit":"%s","result":"%s","checked":%s,"units_failed":%s,"failures":{"total":0,"in_a_row":0}}' "$c4" "${1:-ok}" "${2:-$(date +%s)}" "${3:-[]}" > "$FAKE/remote-status"; }
probe() {
    env SALA_PROBE_URL="http://127.0.0.1:${PPORT:-$PORT}/api/server-status" SALA_PROBE_KEY_FILE="$T/probe.key" SALA_PROBE_STATE="$PSTATE" \
        SALA_PROBE_WAIT=0 SALA_PROBE_TIMEOUT=2 timeout 60 python3 -I "$PROBE" > "$T/follow.out" 2>&1
}
posts() { grep -c '^%%$' "$POSTS" 2>/dev/null || true; }
: > "$POSTS"
healthy; probe; is "healthy: no alert" "$? $(posts)" "0 0"
healthy updating; probe; is "a deploy in progress is healthy" "$(posts)" 0
healthy ok 1000; probe; is "a stale status alerts" "$? $(posts)" "0 1"
healthy ok 1001; probe; is "the same problem does not alert again" "$(posts)" 1
healthy rollback-failed; probe; is "another problem alerts" "$(posts)" 2
grep -q rollback-failed "$POSTS" && ok "the alert names the result" || bad "posts: $(cat "$POSTS")"
healthy updating; probe; healthy rollback-failed; probe; is "a deploy in between does not raise it again" "$(posts)" 2
healthy; probe; is "recovery is quiet" "$(posts)" 2
healthy rollback-failed; probe; is "the same problem after a recovery alerts again" "$(posts)" 3
: > "$POSTS"; healthy ok "$(date +%s)" '["x.service","jane@example.org"]'; probe
is "failed units alert" "$(posts)" 1
grep -q x.service "$POSTS" && ! grep -q 'example.org' "$POSTS" && ok "unit names go out, nothing address-like does" || bad "posts: $(cat "$POSTS")"
: > "$POSTS"; healthy; echo 200 > "$FAKE/keyless-code"; probe; is "a keyless request that is answered alerts" "$(posts)" 1; rm "$FAKE/keyless-code"
: > "$POSTS"; echo 401 > "$FAKE/keyed-code"; probe; is "a refused key alerts" "$(posts)" 1; rm "$FAKE/keyed-code"
: > "$POSTS"; echo 1 > "$FAKE/redirect"; probe; is "a redirect alerts" "$(posts)" 1
[ ! -e "$FAKE/followed" ] && ok "and is not followed, so the key stays" || bad "the key followed a redirect: $(cat "$FAKE/followed")"
rm "$FAKE/redirect"
: > "$POSTS"; echo 'not json' > "$FAKE/remote-status"; probe; is "an answer that is no status alerts" "$(posts)" 1
: > "$POSTS"; echo 1 > "$FAKE/garbage"; probe; is "a reply that is not HTTP alerts" "$? $(posts)" "0 1"; rm "$FAKE/garbage"
: > "$POSTS"; healthy ok "1$(printf '0%.0s' {1..400})"; probe; is "a status with an absurd time alerts" "$? $(posts)" "0 1"
: > "$POSTS"; rm -f "$PSTATE"; healthy ok NaN; probe; is "a status with no time alerts" "$? $(posts)" "0 1"
: > "$POSTS"; rm -f "$PSTATE"; healthy; http_proxy=http://127.0.0.1:1 HTTP_PROXY=http://127.0.0.1:1 probe; is "the key goes through no proxy" "$? $(posts)" "0 0"
: > "$POSTS"; rm -f "$PSTATE"; healthy 'ok\u0000' "$(date +%s)" '["a\ud800.service"]'; probe
is "a NUL or a lone surrogate in the reply still alerts" "$? $(posts)" "0 1"
: > "$POSTS"; rm -f "$PSTATE"; healthy '<!channel> see https://e.example/x' "$(date +%s)" '["<!here>.service","http://e.example","y.timer"]'; probe
is "server text in another shape still alerts" "$? $(posts)" "0 1"
grep -q '<!\|http\|e\.example\|channel' "$POSTS" && bad "posts: $(cat "$POSTS")" || ok "and none of it is posted"
grep -q y.timer "$POSTS" && ok "a unit name still is" || bad "posts: $(cat "$POSTS")"
: > "$POSTS"; rm -f "$PSTATE"; healthy; echo 1 > "$FAKE/trickle"; probe; is "headers that trickle in are silence" "$? $(posts)" "0 1"; rm "$FAKE/trickle"
: > "$POSTS"; rm -f "$PSTATE"; PPORT=1 probe; is "silence alerts" "$? $(posts)" "0 1"
: > "$POSTS"; rm -f "$PSTATE"; healthy ok 1000
SALA_NOTIFY_CMD=false probe; is "a failed send is a failed run" "$?" 1
probe; is "and is sent by the next one" "$? $(posts)" "0 1"
grep -q probe-secret "$POSTS" "$T/follow.out" && bad "the key was printed or posted" || ok "the key is neither printed nor posted"

exit $fail
