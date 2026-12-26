#!/usr/bin/env bash
# The member install (contrib/member): one person's sala in their own VM. Runs in an empty temporary HOME with a PATH that holds stubs
# for claude, uv, caddy, ttyd, tmux, systemctl and loginctl, links to the plain tools, and NO gh. Nothing real is installed or started.
#   the install    ends 0 with nothing to answer; a second run gives the same files; a value that is not its plain shape is refused
#   the settings   the member block of the config once, the hooks merged beside what settings.json already held
#   the roles      both CLAUDE.md files rendered with the names; the tracked role files name no address and no home path
#   the units      web units, the HTTPS listener, the update timer; enabled through systemctl
#   a node         --node links its units, makes no roles and no update timer; only --home-jobs enables the once-only jobs, and a run
#                  without it stops them, first of all; a key file another user owns is left as it is, and refused when everyone may
#                  read it; --home-jobs is refused without a signed-in gh, push access to origin and a deny list
#   placed keys    `sala agent-key ensure` keeps a key that was put there, issues nothing over ssh, and revoke keeps it
# Usage: bash tests/member.sh   (exit 0 = pass; seconds)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SESSIONS_FILE SALA_STATE_DIR SALA_SESSION_ID
ROOT=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d /tmp/sala-member.XXXXXX) || exit 1
exec 9<"$T"; flock 9
trap 'rm -rf "$T"' EXIT
FAILED=0
ok() { echo "  ok   $1"; }
bad() { echo "  FAIL $1"; FAILED=1; }
is() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

H="$T/h"   # the temporary HOME
mkdir -p "$T/bin" "$H" "$T/secret"
for c in bash sh env sed grep awk cat cp mv rm ln ls mkdir chmod readlink dirname basename id head tail sort tr cut date stat mktemp flock touch find wc uname sleep timeout tee cmp xargs python3 git; do
  p=$(command -v "$c") && ln -s "$p" "$T/bin/$c"
done
for c in claude uv caddy ttyd tmux systemctl loginctl ssh; do
  printf '#!/bin/sh\necho "%s $*" >>"%s/calls"\n' "$c" "$T" >"$T/bin/$c"; chmod +x "$T/bin/$c"
done
printf 'proxy-key-for-tests\n' >"$T/secret/proxy.key"; printf 'CERT\n' >"$T/secret/tls.crt"; printf 'KEY\n' >"$T/secret/tls.key"
mkdir -p "$H/.claude"
printf '{"model": "keep-me", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}\n' >"$H/.claude/settings.json"

run() { env -i HOME="$H" PATH="$T/bin" SALA_JOB_SYSTEMCTL="$T/bin/systemctl" LANG=C.UTF-8 "$@" </dev/null; }
BASE=(--email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert "$T/secret/tls.crt" --tls-key "$T/secret/tls.key" --mcp-url https://board.example.test/mcp)
ARGS=("${BASE[@]}" --board acme)

is "no gh on the test's PATH" '! run bash -c "command -v gh" >/dev/null'
run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" >"$T/out" 2>&1; rc=$?
is "the install ends 0" '[ $rc = 0 ]' || true
[ $rc = 0 ] || sed 's/^/    /' "$T/out"
CFG="$H/.config/salamander/config"
cp "$CFG" "$T/cfg1"; cp "$H/.claude/settings.json" "$T/settings1"
run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" >"$T/out2" 2>&1; rc=$?
is "a second run ends 0 and changes neither the config nor settings.json" '[ $rc = 0 ] && cmp -s "$T/cfg1" "$CFG" && cmp -s "$T/settings1" "$H/.claude/settings.json"'
is "one member block" '[ "$(grep -c "^# >>> member install >>>" "$CFG")" = 1 ]'
for line in SALA_CHAT_SESSION=acme-cos SALA_OWNER_EMAILS=person@example.test SALA_OWNER_IDENTITY_HEADER=X-Auth-Request-Email \
  "SALA_TRUSTED_PROXY_KEY_FILE=$T/secret/proxy.key" "SALA_BACK_CWD=$H/cos/back" SALA_AGENT_KEY_PLACED=on; do
  is "config: $line" 'grep -qxF "$line" "$CFG"'
done
is "settings.json: what was there is kept, sala's hooks are added once" 'python3 -I -c "
import json,sys; d=json.load(open(sys.argv[1])); c=[h[\"command\"] for g in d[\"hooks\"][\"Stop\"] for h in g[\"hooks\"]]
assert d[\"model\"]==\"keep-me\" and d[\"feedbackDrafts\"]==\"quiet\" and c.count(\"mine\")==1 and c.count(\"~/.local/bin/salamander hook stop\")==1" "$H/.claude/settings.json"'
U="$H/.config/systemd/user"
is "the timers' jobs run from this checkout and report a failure" '[ ! -L "$U/sala-job-failed@.service" ] && grep -q "^ExecStart=" "$ROOT/systemd/sala-job-failed@.service" && grep -qxF "ExecStopPost=-$ROOT/bin/salamander job alert ok %n" "$U/sala-member-update.service" && ! grep -q "%h/salamander" "$U/sala-watch.service" "$U/sala-job-failed@.service" "$U/sala-member-update.service"'
is "the install's own hook warnings are answered" '! run "$ROOT/install.sh" 2>&1 | grep -q "hooks missing\|hook missing"'
is "role files are rendered" 'grep -q "^# You are acme-cos:" "$H/cos/front/CLAUDE.md" && grep -q "^# You are acme-cos-back:" "$H/cos/back/CLAUDE.md" && ! grep -q "@[A-Z]*@" "$H/cos/front/CLAUDE.md" "$H/cos/back/CLAUDE.md"'
is "tracked role files name no address and no home path" '! grep -E "/home/|/Users/|[A-Za-z0-9._+-]+@[A-Za-z0-9-]+\.[a-z]{2,}" "$ROOT"/contrib/member/roles/*.md'
is "units are in place" '[ -s "$U/sala-web.service" ] && [ -s "$U/sala-web-ttyd.service" ] && [ -s "$U/sala-member-proxy.service" ] && [ -s "$U/sala-member-update.timer" ] && grep -qxF "ExecStart=$ROOT/contrib/member/update.sh" "$U/sala-member-update.service"'
is "the script the update timer runs is there and parses" '[ -x "$ROOT/contrib/member/update.sh" ] && bash -n "$ROOT/contrib/member/update.sh"'
is "units are enabled" 'grep -q "^systemctl --user enable --now .*sala-web.socket .*sala-member-proxy.service .*sala-member-update.timer" "$T/calls"'
is "the Caddyfile has no placeholder left and asks sala-web first" '! grep -q "@[A-Z]*@" "$H/.config/sala-member/Caddyfile" && grep -q "forward_auth" "$H/.config/sala-member/Caddyfile"'
is "the listener's log leaves the proxy key out" 'grep -q "request>headers>X-Stackshot-Proxy-Key delete" "$H/.config/sala-member/Caddyfile"'
is "the proxy key is in no file the install wrote" '! grep -rq "proxy-key-for-tests" "$H" "$T/out" "$T/out2"'
for bad_email in 'a@b.test$(touch x)' 'a b@c.test' ''; do
  is "refused: --email $bad_email" '! run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" --email "$bad_email" >/dev/null 2>&1'
done
for names in "" "--front one" "--back two"; do
  out=$(run "$ROOT/contrib/member/install.sh" "${BASE[@]}" $names 2>&1); rc=$?
  is "refused without --board: ${names:-no name}" '[ $rc != 0 ] && case "$out" in *"give --board NAME, or both --front and --back"*) true ;; *) false ;; esac'
done
is "refused: a --board too long for its agents' names" '! run "$ROOT/contrib/member/install.sh" "${BASE[@]}" --board "$(printf %040d 0)" >/dev/null 2>&1'
is "a refused run leaves the config alone" 'cmp -s "$T/cfg1" "$CFG"'
mkdir -p "$T/h2"
H="$T/h2" run "$ROOT/contrib/member/install.sh" "${BASE[@]}" --front one --back two >"$T/out3" 2>&1; rc=$?
is "--front and --back name the agents with no --board" '[ $rc = 0 ] && grep -qxF SALA_CHAT_SESSION=one "$T/h2/.config/salamander/config" && grep -q "^# You are two:" "$T/h2/cos/back/CLAUDE.md"'
rm "$T/bin/caddy"
is "a missing program is named" 'run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" 2>&1 | grep -q "missing programs: caddy"'

# placed keys: a live registry row for the name (a key nobody issued here has no owner noted, which elsewhere means "stale, issue again")
K="$H/.local/state/salamander/agent-keys"
printf 'agent-key-for-tests\n' >"$K/acme-cos.key"
printf '{"sessions": {"11111111-1111-1111-1111-111111111111": {"name": "acme-cos", "state": "live", "created": "1"}}}\n' >"$H/.local/state/salamander/sessions.json"
: >"$T/calls"
out=$(run "$H/.local/bin/sala" agent-key ensure acme-cos 2>&1); rc=$?
is "ensure keeps a placed key and writes the config file" '[ $rc = 0 ] && [ "$out" = "already there" ] && [ "$(cat "$K/acme-cos.key")" = agent-key-for-tests ] && [ -s "$K/acme-cos.mcp.json" ]'
run "$H/.local/bin/sala" agent-key revoke acme-cos >/dev/null 2>&1; rc=$?
is "revoke keeps a placed key" '[ $rc = 0 ] && [ -s "$K/acme-cos.key" ]'
out=$(run "$H/.local/bin/sala" agent-key ensure acme-cos-back 2>&1); rc=$?
is "a key that was not placed is refused" '[ $rc = 1 ] && case "$out" in *"no key is placed"*) true ;; *) false ;; esac'
# the name renamed away and taken again: the key is not shared with a renamed session that still runs on it
printf '{"sessions": {"11111111-1111-1111-1111-111111111111": {"name": "other", "aliases": ["acme-cos"], "state": "live", "created": "1"}, "22222222-2222-2222-2222-222222222222": {"name": "acme-cos", "state": "live", "created": "2"}}}\n' >"$H/.local/state/salamander/sessions.json"
printf '#!/bin/sh\necho "claude --mcp-config %s"\n' "$K/acme-cos.mcp.json" >"$T/bin/ps"; chmod +x "$T/bin/ps"
run "$H/.local/bin/sala" agent-key ensure acme-cos >/dev/null 2>&1; rc=$?
is "a new session does not share a key a renamed one runs on" '[ $rc = 3 ]'
printf '#!/bin/sh\nexit 0\n' >"$T/bin/ps"
out=$(run "$H/.local/bin/sala" agent-key ensure acme-cos 2>&1); rc=$?
is "once it stopped, the new session has the key" '[ $rc = 0 ] && [ "$out" = "already there" ]'
run env SALA_SESSION_ID=11111111-1111-1111-1111-111111111111 "$H/.local/bin/sala" agent-key header acme-cos >/dev/null 2>&1; rc=$?
is "and the renamed one gets none" '[ $rc != 0 ]'
is "nothing was asked over ssh" '! grep -q "^ssh " "$T/calls"'

# one of two machines: its own HOME with the checkout linked at ~/salamander. The certificate and key are another user's file (the
# root-owned /etc/hosts stands in), so a chmod of them would fail the run.
printf '#!/bin/sh\necho "caddy $*" >>"%s/calls"\n' "$T" >"$T/bin/caddy"; chmod +x "$T/bin/caddy"
NH="$T/n"; NU="$NH/.config/systemd/user"; NCFG="$NH/.config/salamander/config"
mkdir -p "$NH"; ln -s "$ROOT" "$NH/salamander"
node() { env -i HOME="$NH" PATH="$T/bin" SALA_JOB_SYSTEMCTL="$T/bin/systemctl" LANG=C.UTF-8 "$NH/salamander/contrib/member/install.sh" \
  --node --board acme --email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert /etc/hosts --tls-key /etc/hosts "$@" </dev/null; }
HOMEUNITS="sala-bg-agents.timer release-daily.timer sala-timings-refresh.timer sala-pr-watcher-cleanup.timer sala-unit-gaps.path"
enabled() { grep '^systemctl --user enable --now' "$T/calls" | grep -qF -- " $1"; }
# gh and the push to origin are stubs ($T/noauth and $T/nopush make them fail; nothing real is contacted), and stat calls /etc/hosts
# closed to others while $T/closed is there
rm "$T/bin/git" "$T/bin/stat"
printf '#!/bin/sh\nfor a in "$@"; do [ "$a" != push ] || { echo "git $*" >>"%s/calls"; [ ! -e "%s/nopush" ]; exit; }; done\nexec %s "$@"\n' "$T" "$T" "$(command -v git)" >"$T/bin/git"
printf '#!/bin/sh\n[ "$*" != "-Lc %%a /etc/hosts" ] || [ ! -e "%s/closed" ] || { echo 640; exit; }\nexec %s "$@"\n' "$T" "$(command -v stat)" >"$T/bin/stat"
printf '#!/bin/sh\necho "gh $*" >>"%s/calls"\n[ ! -e "%s/noauth" ]\n' "$T" "$T" >"$T/bin/gh"
chmod +x "$T/bin/git" "$T/bin/stat" "$T/bin/gh"
DENY="$NH/.config/salamander/clean-text-deny"; mkdir -p "${DENY%/*}"; printf 'zzqx-private-word\n' >"$DENY"; touch "$T/closed"
: >"$T/calls"; node >"$T/node" 2>&1; rc=$?
is "a node install ends 0 and leaves another user's key file alone" '[ $rc = 0 ]'
[ $rc = 0 ] || sed 's/^/    /' "$T/node"
is "a node: no chat session, no unit-gap pass" 'grep -qxF "SALA_CHAT_SESSION=" "$NCFG" && grep -qxF SALA_UNIT_GAPS=off "$NCFG"'
is "a node: units are linked to the checkout, no roles, no update timer" '[ "$(readlink "$NU/sala-watch.timer")" = "$NH/salamander/systemd/sala-watch.timer" ] && [ -L "$NU/sala-follow.service" ] && [ ! -e "$NH/cos" ] && [ ! -e "$NU/sala-member-update.timer" ]'
for u in $HOMEUNITS; do is "without --home-jobs $u is not there" '[ ! -e "$NU/$u" ] && ! enabled "$u"'; done
: >"$T/calls"; node --home-jobs >"$T/node" 2>&1; rc=$?
is "--home-jobs ends 0 and names the chat session" '[ $rc = 0 ] && grep -qxF SALA_CHAT_SESSION=acme-cos "$NCFG" && ! grep -q "^SALA_UNIT_GAPS=" "$NCFG"'
for u in $HOMEUNITS; do
  is "--home-jobs links and enables $u" '[ -L "$NU/$u" ] && [ -s "$NU/$u" ] && [ -s "$NU/${u%.*}.service" ] && enabled "$u"'
done
: >"$T/calls"; node >"$T/node" 2>&1; rc=$?
is "a run without --home-jobs ends 0" '[ $rc = 0 ]'
for u in $HOMEUNITS; do is "and stops $u" 'grep -qxF "systemctl --user disable --now $u" "$T/calls" && ! enabled "$u"'; done
# what the home's jobs need is asked for before anything changes
cp "$NCFG" "$T/ncfg"
refused() {  # <what the refusal says> [install options]: refused with those words, the config and the units as they were
  local say=$1; shift; : >"$T/calls"
  ! node "$@" >"$T/node" 2>&1 && grep -qF -- "$say" "$T/node" && cmp -s "$T/ncfg" "$NCFG" && ! grep -q "^systemctl" "$T/calls"
}
touch "$T/noauth"; is "--home-jobs is refused without a signed-in gh" 'refused "gh is not installed or not signed in" --home-jobs'; rm "$T/noauth"
touch "$T/nopush"; is "--home-jobs is refused without push access to origin" 'refused "no push access to origin" --home-jobs'; rm "$T/nopush"
mv "$DENY" "$T/deny"; is "--home-jobs is refused without a deny list" 'refused "no deny list" --home-jobs'
printf '# only a comment\n\n' >"$DENY"; is "--home-jobs is refused with a deny list that holds no pattern" 'refused "no deny list" --home-jobs'
mv "$T/deny" "$DENY"
touch "$T/noauth" "$T/nopush"; is "the other machine needs none of them" 'node >"$T/node" 2>&1'; rm "$T/noauth" "$T/nopush"

# a key file another user owns: refused when everyone may read it or this user may not; its content is never printed
cp "$NCFG" "$T/ncfg"; rm "$T/closed"
for opt in --proxy-key-file --tls-key; do
  is "refused: another user's world-readable $opt" 'refused "$opt: /etc/hosts belongs to another user" "$opt" /etc/hosts && ! grep -q localhost "$T/node"'
done
touch "$T/closed"
if [ -e /etc/shadow ] && [ ! -r /etc/shadow ]; then
  is "refused: a key file this user cannot read" 'refused "--proxy-key-file: /etc/shadow is not readable" --proxy-key-file /etc/shadow'
fi

# moving the home: the jobs stop before anything that can fail, so a failed run does not leave them running
node --home-jobs >"$T/node" 2>&1 || bad "the home install before the failing run"
cp "$NH/.claude/settings.json" "$T/nsettings"; printf 'not json\n' >"$NH/.claude/settings.json"
: >"$T/calls"; node >"$T/node" 2>&1; rc=$?
is "the failing run fails" '[ $rc != 0 ]'
for u in $HOMEUNITS; do is "and has stopped $u" 'grep -qxF "systemctl --user disable --now $u" "$T/calls"'; done
cp "$T/nsettings" "$NH/.claude/settings.json"
mkdir -p "$NH/.config/mergequeue"; printf 'mode = "on"\n' >"$NH/.config/mergequeue/o__r.toml"
cp "$NCFG" "$T/ncfg"; : >"$T/calls"
is "a merge queue left on is refused away from home, before any change" '! node >"$T/node" 2>&1 && grep -q "merge queue" "$T/node" && cmp -s "$T/ncfg" "$NCFG" && [ ! -s "$T/calls" ]'
is "and allowed on the home" 'node --home-jobs >"$T/node" 2>&1'
is "refused: --home-jobs without --node" '! run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" --home-jobs >/dev/null 2>&1'
is "refused: --node with --mcp-url" '! node --mcp-url https://board.example.test/mcp >/dev/null 2>&1'
is "refused: --node from a checkout elsewhere" '! run "$ROOT/contrib/member/install.sh" --node --board acme --email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert "$T/secret/tls.crt" --tls-key "$T/secret/tls.key" >/dev/null 2>&1'

[ $FAILED = 0 ] && echo "member: all checks passed"
exit $FAILED
