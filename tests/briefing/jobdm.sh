#!/usr/bin/env bash
# A job on a machine with no Slack key posts through the board's server (contrib/briefing/lib.sh _job_dm, jobdm.py): POST /client/job-dm
# with {job, text} and this machine's client token.
#   - no token file for any app, BRIEFING_JOB set: one POST with the job and the text, the [gmail:…] markers as links; "ok"
#   - the server refuses (403): no "ok", a bot-post.log line, and release-alert.sh ends non-zero
#   - a key that is there but broken (mode 644, empty, a folder, a bad app name) stays an error: nothing goes to the server
#   - a thread reply, a post with no job, and a machine with no client token send nothing to the server
#   - a key that works posts to Slack's API, not to the server
# Fake values only, a listener on 127.0.0.1, a temporary folder locked while the test runs and removed at the end.
# Usage: bash tests/briefing/jobdm.sh   (exit 0 = pass; a few seconds)
set -u
ROOT=$(cd "$(dirname "$0")/../.." && pwd); D=$ROOT/contrib/briefing
fail=0; ok() { echo "  ok   $*"; }; bad() { echo "  FAIL $*"; fail=1; }
T=$(mktemp -d); trap 'kill "${SRV:-}" 2>/dev/null; rm -rf "$T"' EXIT
exec 8<"$T"; flock -n 8   # systemd-tmpfiles ageing honours a held flock on the folder
unset SALA_NOTIFY_CHANNEL BRIEFING_CHANNEL BRIEFING_THREAD_TS BRIEFING_NO_POST BRIEFING_JOB SALA_DM_TOKEN_DIR SALA_DM_API_BASE XDG_CONFIG_HOME \
      STACKSHOT_URL BRIEFING_STACKSHOT_DIR SALA_STACKSHOT_WEB $(compgen -v | grep -E '^BRIEFING_(BOT_APP|BOT_CHANNEL)_')
mkdir -p "$T/home" "$T/blog" "$T/tok" "$T/stack" "$T/req"
export HOME=$T/home
TOKEN=fake-$(printf 'c%.0s' $(seq 40))   # a made-up client token

python3 - "$T/port" "$T/req" "$T/status" <<'PY' &
import http.server, os, sys
port_file, base, status_file = sys.argv[1:4]
seen = [0]
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        seen[0] += 1; n = seen[0]
        open(f"{base}/{n}.path", "w").write(self.path)
        open(f"{base}/{n}.auth", "w").write(self.headers.get("Authorization", "-"))
        open(f"{base}/{n}.body", "wb").write(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        status = int(open(status_file).read()) if os.path.exists(status_file) else 200
        self.send_response(status); self.end_headers(); self.wfile.write(b'{"ok":true,"ts":"1.2"}' if status == 200 else b'{"error":"no"}')
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(port_file, "w").write(str(s.server_address[1]))
s.serve_forever()
PY
SRV=$!
for _ in $(seq 100); do [ -s "$T/port" ] && break; sleep 0.1; done
URL=http://127.0.0.1:$(cat "$T/port")
printf '%s\n' "$URL" > "$T/stack/client.url"
printf '%s\n' "$TOKEN" > "$T/stack/client.token"
: > "$T/config"
export SALA_CONFIG=$T/config BRIEFING_LOGDIR=$T/blog BRIEFING_STACKSHOT_DIR=$T/stack BRIEFING_SESSIONS_CMD=true \
       SALA_DM_TOKEN_DIR=$T/tok SALA_DM_API_BASE=$URL/api BRIEFING_BOT_APP_REPORTS=demo-app BRIEFING_BOT_APP_SALA_ADMIN=demo-admin

reset() { rm -rf "$T/req" "$T/tok" "$T/status" "$T/blog/bot-post.log"; mkdir -p "$T/req" "$T/tok"; }
paths() { cat "$T"/req/*.path 2>/dev/null; }
post() {   # post <env assignments…> -- <text>  → out, rc
  local envs=(); while [ "$1" != -- ]; do envs+=("$1"); shift; done; shift
  out=$(env BRIEFING_CHANNEL=reports "${envs[@]}" bash -c '. "$1/lib.sh" >/dev/null; post_slack "$2"' _ "$D" "$1" 2>&1); rc=$?
}

reset
post BRIEFING_JOB=summary-lean SALA_STACKSHOT_WEB=https://board.example.com/x -- 'A digest line [gmail:18f0aa]'
[ "$rc" = 0 ] && [ "$out" = ok ] && [ "$(paths)" = /client/job-dm ] && ok "no key: one POST to the server, ok" || bad "no key: rc=$rc out=$out paths=$(paths)"
[ "$(cat "$T"/req/*.auth)" = "Bearer $TOKEN" ] && ok "with this machine's client token" || bad "auth header"
python3 -c 'import glob,json,sys; d=json.load(open(glob.glob(sys.argv[1]+"/*.body")[0])); sys.exit(0 if d=={"job":"summary-lean","text":"A digest line <https://mail.google.com/mail/u/0/#all/18f0aa|open>"} else 1)' "$T/req" \
  && ok "the body is the job and the text, the gmail marker a link" || bad "body: $(cat "$T"/req/*.body)"

reset; echo 403 > "$T/status"
post BRIEFING_JOB=summary-lean -- 'refused words'
[ "$rc" != 0 ] && [ "$out" != ok ] && grep -q 'reason=job_dm_http_403' "$T/blog/bot-post.log" && ok "a refusal is a failure with its log line" || bad "refusal: rc=$rc out=$out"
! grep -rqs -e "$TOKEN" -e 'refused words' "$T/blog" && ! printf '%s' "$out" | grep -q "$TOKEN" && ok "no token and no text in the logs" || bad "token or text logged"
printf '#!/bin/sh\necho "a release is out"\n' > "$T/watch"; chmod +x "$T/watch"
mkdir -p "$T/copy"; cp -r "$D"/. "$T/copy"/; cp "$T/watch" "$T/copy/release-watch.sh"
bash "$T/copy/release-alert.sh" >/dev/null 2>&1; rc=$?
[ "$rc" != 0 ] && ok "release-alert.sh ends non-zero when its post did not go through" || bad "release-alert rc=$rc"
rm -f "$T/status" "$T"/req/*
bash "$T/copy/release-alert.sh" >/dev/null 2>&1; rc=$?
[ "$rc" = 0 ] && grep -q '"job": "release-watch"' "$T"/req/*.body && ok "release-alert.sh posts as release-watch" || bad "release-alert rc=$rc $(cat "$T"/req/*.body 2>/dev/null)"

broken() {   # broken <name> <env…>  (the token folder is already made)
  local name=$1; shift
  post BRIEFING_JOB=summary-lean "$@" -- 'words'
  [ "$rc" != 0 ] && ! paths | grep -q /client/ && ok "$name stays an error" || bad "$name: rc=$rc paths=$(paths)"
}
reset; echo x > "$T/tok/slack-bot-token-demo-app"; chmod 644 "$T/tok/slack-bot-token-demo-app"; broken "a key others can read"
reset; : > "$T/tok/slack-bot-token-demo-app"; chmod 600 "$T/tok/slack-bot-token-demo-app"; broken "an empty key"
reset; mkdir "$T/tok/slack-bot-token-demo-admin"; broken "a broken sala-admin key"
reset; broken "a bad app name" BRIEFING_BOT_APP_REPORTS='no/name'
reset; broken "a thread reply" BRIEFING_THREAD_TS=1.2
reset; post -- 'words'; [ "$rc" != 0 ] && [ -z "$(paths)" ] && ok "no job named: nothing is sent" || bad "no job: rc=$rc paths=$(paths)"
reset; post BRIEFING_JOB=summary-lean BRIEFING_STACKSHOT_DIR="$T/none" -- 'words'
[ "$rc" != 0 ] && [ -z "$(paths)" ] && ok "no client token: nothing is sent" || bad "no client token: rc=$rc paths=$(paths)"
reset; printf 'fake-key\n' > "$T/tok/slack-bot-token-demo-app"; chmod 600 "$T/tok/slack-bot-token-demo-app"
post BRIEFING_JOB=summary-lean -- 'words'
[ "$rc" = 0 ] && [ "$(paths)" = /api/chat.postMessage ] && ok "a key that works posts to Slack" || bad "with a key: rc=$rc paths=$(paths)"

exit $fail
