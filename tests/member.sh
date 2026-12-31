#!/usr/bin/env bash
# The member install (contrib/member): one person's sala in their own VM. Runs in an empty temporary HOME with a PATH that holds stubs
# for claude, uv, caddy, ttyd, tmux, systemctl, loginctl and pkcheck, links to the plain tools, and NO gh. Nothing real is installed or started.
#   the install    ends 0 with nothing to answer; a second run gives the same files; a value that is not its plain shape is refused
#   the settings   the member block of the config once, the hooks merged beside what settings.json already held
#   the roles      both CLAUDE.md files rendered with the names; the tracked role files name no address and no home path
#   the units      web units, the HTTPS listener, the update timer; enabled through systemctl
#   a node         --node links its units, makes no roles and no update timer; only --home-jobs enables the once-only jobs, and a run
#                  without it stops them, before its first change; a key file another user owns is left as it is, and refused when everyone
#                  may read it; --home-jobs is refused without a signed-in gh, push access to origin and a deny list, each asked as the
#                  units run (a stub systemd-run gives the units' environment, not this one), with ssh that cannot ask
#   user manager   on an account with none, linger is turned on before the first systemctl --user, and a refused linger is one line; a
#                  timer the old home loses is not left failed (stubs that behave as systemd does here)
#   spend stop     --daily-model-usd wires the hooks; run as installed they refuse at the limit, or when the spend cannot be counted
#   own model key  without --node: the two flags wire the spend stop, the bedrock lane is ready from a profile and prints no secret, and a
#                  second install keeps both
#   GitHub tokens  --github-app-slug writes app.json and the fetch units; a failed fetch fails the unit; an app.json with a key is refused
#   the update     update.sh leaves the checkout where it was when the incoming install would refuse; --check changes nothing
#   the way back   way-back-test.sh on stubs: it retires what it started, and touches nothing but a throwaway's name
#   builder tools  builder-tools.sh on stubbed apt and snap: what it installs and writes, and that a second run changes nothing
#   the listener   its config is one a Caddy without fallback_sni takes (2.6.2); a proxy that does not stay up fails the install with its log
#   session report --session-state is off unless given; it writes its three settings and the 1-minute timer, keeps the placed keys, needs --mcp-url,
#                  a heartbeat and a client.py that know the report, and a run without it turns the timer off again, before its settings;
#                  a timer enabled before the option stays; an update whose install refuses or lacks the option leaves no report posting
#   placed keys    `sala agent-key ensure` keeps a key that was put there, issues nothing over ssh, and revoke keeps it
# Usage: bash tests/member.sh   (exit 0 = pass; seconds)
set -u
unset TMUX TMUX_PANE XDG_STATE_HOME XDG_CONFIG_HOME SALA_SESSIONS_FILE SALA_STATE_DIR SALA_SESSION_ID
ROOT=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d /tmp/sala-member.XXXXXX) || exit 1
exec 9<"$T"; flock 9
trap 'TMUX_TMPDIR="$T" "${REALTMUX:-false}" -L member kill-server >/dev/null 2>&1; rm -rf "$T"' EXIT
FAILED=0
ok() { echo "  ok   $1"; }
bad() { echo "  FAIL $1"; FAILED=1; }
is() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

H="$T/h"   # the temporary HOME
mkdir -p "$T/bin" "$H" "$T/secret"
for c in bash sh env sed grep awk cat cp mv rm ln ls mkdir chmod readlink dirname basename id head tail sort tr cut date stat mktemp flock touch find wc uname sleep timeout tee cmp xargs python3 git; do
  p=$(command -v "$c") && ln -s "$p" "$T/bin/$c"
done
REALTMUX=$(command -v tmux) || REALTMUX=tmux
for c in claude uv caddy ttyd tmux systemctl loginctl pkcheck ssh; do
  printf '#!/bin/sh\necho "%s $*" >>"%s/calls"\n' "$c" "$T" >"$T/bin/$c"; chmod +x "$T/bin/$c"
done
# caddy refuses the option 2.6.2 does not know; systemctl shows the proxy as systemd would after starting that caddy on the rendered file,
# or in the state $T/proxy-state and $T/proxy-restarts name; journalctl holds what that caddy said. sleep returns at once.
cat >"$T/bin/caddy" <<EOF
#!/bin/sh
echo "caddy \$*" >>"$T/calls"
[ "\$1" != adapt ] || ! grep -n '^[[:space:]]*fallback_sni' "\$3" >/dev/null || { echo "Error: unrecognized global option: fallback_sni" >&2; exit 1; }
EOF
cat >"$T/bin/systemctl" <<EOF
#!/bin/sh
echo "systemctl \$*" >>"$T/calls"
case "\$*" in
  *" is-enabled "*) [ -e "$T/timer-enabled" ]; exit ;;
  *"show -p ActiveState "*) if [ -e "$T/proxy-state" ]; then cat "$T/proxy-state"; elif caddy adapt --config "\$HOME/.config/sala-member/Caddyfile" 2>"$T/journal"; then echo active; else echo activating; fi ;;
  *"show -p NRestarts "*) if [ -e "$T/proxy-restarts" ]; then echo . >>"$T/asked"; wc -l <"$T/asked"; else echo 0; fi ;;
esac
EOF
printf '#!/bin/sh\necho "journalctl $*" >>"%s/calls"\ncat "%s/journal"\n' "$T" "$T" >"$T/bin/journalctl"
rm "$T/bin/sleep"; printf '#!/bin/sh\n' >"$T/bin/sleep"
chmod +x "$T/bin/caddy" "$T/bin/systemctl" "$T/bin/journalctl" "$T/bin/sleep"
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
  "SALA_TRUSTED_PROXY_KEY_FILE=$T/secret/proxy.key" "SALA_BACK_CWD=$H/cos/back" 'SALA_MEMBER_AGENTS="acme-cos acme-cos-back"' SALA_AGENT_KEY_PLACED=on SALA_INBOX_MODE=server; do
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
is "a Caddy without fallback_sni takes the listener's config" 'run caddy adapt --config "$H/.config/sala-member/Caddyfile"'
printf 'activating\n' >"$T/proxy-state"; printf 'Error: the unit says why\n' >"$T/journal"
out=$(run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" 2>&1); rc=$?; rm "$T/proxy-state"
is "a proxy that does not come up fails the install with the unit's log" '[ $rc != 0 ] && case "$out" in *"the unit says why"*"sala-member-proxy.service did not stay up"*) true ;; *) false ;; esac && case "$out" in *"member install: done"*) false ;; esac'
: >"$T/proxy-restarts"
out=$(run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" 2>&1); rc=$?; rm "$T/proxy-restarts" "$T/asked"
is "a proxy that is active but restarts fails the install" '[ $rc != 0 ] && case "$out" in *"did not stay up"*) true ;; *) false ;; esac'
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
printf '#!/bin/sh\necho "caddy $*" >>"%s/calls"\n[ "$1" != adapt ] || ! grep -q "^[[:space:]]*fallback_sni" "$3"\n' "$T" >"$T/bin/caddy"; chmod +x "$T/bin/caddy"
NH="$T/n"; NU="$NH/.config/systemd/user"; NCFG="$NH/.config/salamander/config"
mkdir -p "$NH"; ln -s "$ROOT" "$NH/salamander"
node() { env -i HOME="$NH" PATH="$T/bin" SALA_JOB_SYSTEMCTL="$T/bin/systemctl" LANG=C.UTF-8 "$NH/salamander/contrib/member/install.sh" \
  --node --board acme --email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert /etc/hosts --tls-key /etc/hosts "$@" </dev/null; }
HOMEUNITS="sala-bg-agents.timer release-daily.timer sala-timings-refresh.timer sala-pr-watcher-cleanup.timer sala-unit-gaps.path"
enabled() { grep '^systemctl --user enable --now' "$T/calls" | grep -qF -- " $1"; }
# gh and the push to origin are stubs, nothing real is contacted. This shell's own always succeed; the units' (in their PATH) fail while
# $T/noauth or $T/nopush is there. systemd-run stands for the user manager: a clean environment plus what $T/unit-env names, and it
# fails while $T/nomanager is there. stat calls /etc/hosts closed to others while $T/closed is there, chmod 600 fails while $T/nochmod is.
GIT=$(command -v git); UB="$NH/.local/bin"; mkdir -p "$UB"
rm "$T/bin/git" "$T/bin/stat" "$T/bin/chmod"
printf '#!/bin/sh\nfor a in "$@"; do [ "$a" != push ] || exit 0; done\nexec %s "$@"\n' "$GIT" >"$T/bin/git"
printf '#!/bin/sh\nfor a in "$@"; do [ "$a" != push ] || { echo "unit-push prompt=$GIT_TERMINAL_PROMPT ssh=$GIT_SSH_COMMAND" >>"%s/calls"; [ ! -e "%s/nopush" ]; exit; }; done\nexec %s "$@"\n' "$T" "$T" "$GIT" >"$UB/git"
printf '#!/bin/sh\n[ "$*" != "-Lc %%a /etc/hosts" ] || [ ! -e "%s/closed" ] || { echo 640; exit; }\nexec %s "$@"\n' "$T" "$(command -v stat)" >"$T/bin/stat"
printf '#!/bin/sh\n[ "$1" != 600 ] || [ ! -e "%s/nochmod" ] || exit 1\nexec %s "$@"\n' "$T" "$(command -v chmod)" >"$T/bin/chmod"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/gh"
printf '#!/bin/sh\n[ ! -e "%s/noauth" ]\n' "$T" >"$UB/gh"
printf '#!/bin/sh\necho "systemd-run $*" >>"%s/calls"\n[ ! -e "%s/nomanager" ] || exit 1\nwhile [ "$1" != -- ]; do shift; done; shift\nexec /usr/bin/env -i HOME="$HOME" $(cat "%s/unit-env" 2>/dev/null) "$@"\n' "$T" "$T" "$T" >"$T/bin/systemd-run"
chmod +x "$T/bin/git" "$T/bin/stat" "$T/bin/chmod" "$T/bin/gh" "$T/bin/systemd-run" "$UB/git" "$UB/gh"
DENY="$NH/.config/salamander/clean-text-deny"; mkdir -p "${DENY%/*}"; printf 'zzqx-private-word\n' >"$DENY"; touch "$T/closed"
: >"$T/calls"; node >"$T/node" 2>&1; rc=$?
is "a node install ends 0 and leaves another user's key file alone" '[ $rc = 0 ]'
[ $rc = 0 ] || sed 's/^/    /' "$T/node"
is "a node: no chat session, no unit-gap pass" 'grep -qxF "SALA_CHAT_SESSION=" "$NCFG" && grep -qxF SALA_UNIT_GAPS=off "$NCFG"'
is "a node: a plain shell may queue a throwaway's retire with no words" 'grep -qxF SALA_OP_SHELL_THROWAWAY=on "$NCFG"'
is "a node: no member agents, so spawn accepts no name from the board's record" '! grep -q "^SALA_MEMBER_AGENTS=" "$NCFG"'
is "a node: units are linked to the checkout, no roles, no update timer" '[ "$(readlink "$NU/sala-watch.timer")" = "$NH/salamander/systemd/sala-watch.timer" ] && [ -L "$NU/sala-follow.service" ] && [ ! -e "$NH/cos" ] && [ ! -e "$NU/sala-member-update.timer" ]'
# sala-follow on a fresh account: Claude Code has not run, so there is no ~/.claude/sessions yet
env -i HOME="$NH" PATH="$T/bin" LANG=C.UTF-8 timeout 3 "$UB/sala" follow >"$T/follow" 2>&1; rc=$?
is "a node: sala follow stays up before Claude Code has made its sessions folder" '[ $rc = 124 ] && [ -d "$NH/.claude/sessions" ]'
[ $rc = 124 ] || sed 's/^/    /' "$T/follow"
# the tmux server: the unit's own command, run by the real tmux on a private socket, leaves a server that holds no session
is "a node: tmux.service is linked and enabled" '[ "$(readlink "$NU/tmux.service")" = "$NH/salamander/contrib/member/systemd/tmux.service" ] && enabled tmux.service && grep -qx "WantedBy=default.target" "$NU/tmux.service"'
start=$(sed -n 's|^ExecStart=/usr/bin/tmux ||p' "$NU/tmux.service" 2>/dev/null)
tm() { env -u TMUX TMUX_TMPDIR="$T" "$REALTMUX" -L member -f /dev/null "$@"; }
eval "tm ${start:-no-such-command}" >/dev/null 2>&1; rc=$?
is "a node: the unit's command leaves a server up with no session" '[ $rc = 0 ] && tm list-sessions >/dev/null 2>&1 && [ -z "$(tm list-sessions)" ]'
tm kill-server >/dev/null 2>&1
is "a node: the restore at start is linked, enabled and not started by the install" '[ "$(readlink "$NU/sala-restore.service")" = "$NH/salamander/contrib/member/systemd/sala-restore.service" ] && grep -qx "systemctl --user enable sala-restore.service" "$T/calls" && ! enabled sala-restore.service'
is "a node: the restore at start runs restore --missing after the tmux server" 'grep -qx "ExecStart=%h/.local/bin/salamander restore --missing" "$NU/sala-restore.service" && grep -qx "After=tmux.service" "$NU/sala-restore.service" && grep -qx "KillMode=process" "$NU/sala-restore.service"'
rm "${NU:?}/tmux.service"; printf '[Service]\nExecStart=/bin/true\n' >"$NU/tmux.service"; cp "$NU/tmux.service" "$T/own-tmux"; : >"$T/calls"; node >"$T/node" 2>&1
is "a node: a tmux.service already written there is left alone" '[ ! -L "$NU/tmux.service" ] && cmp -s "$T/own-tmux" "$NU/tmux.service" && ! enabled tmux.service'
rm "${NU:?}/tmux.service"; : >"$T/calls"; node >"$T/node" 2>&1
for u in $HOMEUNITS; do is "without --home-jobs $u is not there" '[ ! -e "$NU/$u" ] && ! enabled "$u"'; done
: >"$T/calls"; node --home-jobs >"$T/node" 2>&1; rc=$?
is "--home-jobs ends 0 and names the chat session" '[ $rc = 0 ] && grep -qxF SALA_CHAT_SESSION=acme-cos "$NCFG" && ! grep -q "^SALA_UNIT_GAPS=" "$NCFG"'
is "--home-jobs: no shell door for a throwaway's retire" '! grep -q "^SALA_OP_SHELL_THROWAWAY=" "$NCFG"'
for u in $HOMEUNITS; do
  is "--home-jobs links and enables $u" '[ -L "$NU/$u" ] && [ -s "$NU/$u" ] && [ -s "$NU/${u%.*}.service" ] && enabled "$u"'
done
is "the checks run as a user unit" 'grep -q "^systemd-run --user --wait .* -- /usr/bin/env PATH=" "$T/calls"'
for u in release-daily.service sala-timings-refresh.service; do
  want=$(sed -n "s|^Environment=PATH=||p" "$ROOT/systemd/$u" | sed "s|%h|$NH|g")
  is "with the PATH $u names" 'grep -qF -- "/usr/bin/env PATH=$want bash " "$T/calls"'
done
is "the push check cannot ask, over ssh either" 'grep -qxF "unit-push prompt=0 ssh=ssh -o BatchMode=yes" "$T/calls"'
printf '[core]\n\tsshCommand = ssh -i /srv/demo/key\n' >"$NH/.gitconfig"; : >"$T/calls"; node --home-jobs >"$T/node" 2>&1
is "and keeps a configured ssh command" 'grep -qxF "unit-push prompt=0 ssh=ssh -i /srv/demo/key -o BatchMode=yes" "$T/calls"'
rm "$NH/.gitconfig"
: >"$T/calls"; node >"$T/node" 2>&1; rc=$?
is "a run without --home-jobs ends 0" '[ $rc = 0 ]'
for u in $HOMEUNITS; do is "and stops $u" 'grep -qxF "systemctl --user stop $u" "$T/calls" && grep -qxF "systemctl --user disable $u" "$T/calls" && ! enabled "$u"'; done
# what the home's jobs need is asked for before anything changes
cp "$NCFG" "$T/ncfg"
refused() {  # <what the refusal says> [install options]: refused with those words, the config and the units as they were
  local say=$1; shift; : >"$T/calls"
  ! node "$@" >"$T/node" 2>&1 && grep -qF -- "$say" "$T/node" && cmp -s "$T/ncfg" "$NCFG" && ! grep "^systemctl" "$T/calls" | grep -qv " show-environment$"
}
touch "$T/noauth"; is "--home-jobs is refused without a gh signed in for the units, whatever this shell has" 'refused "gh is not installed or not signed in" --home-jobs'; rm "$T/noauth"
touch "$T/nopush"; is "--home-jobs is refused without push access to origin from a unit" 'refused "no push access to origin" --home-jobs'; rm "$T/nopush"
printf 'GH_TOKEN=token-for-tests\n' >"$T/unit-env"; is "--home-jobs is refused with a GitHub token in the units' environment" 'refused "the units'"'"' environment holds GH_TOKEN" --home-jobs'; rm "$T/unit-env"
touch "$T/nomanager"; is "--home-jobs is refused when no user unit can run the checks" 'refused "did not run as a user unit" --home-jobs'; rm "$T/nomanager"
cp "$NCFG" "$T/ncfg"; : >"$T/calls"; node --home-jobs --check >"$T/node" 2>&1; rc=$?
is "--check passes and changes nothing" '[ $rc = 0 ] && cmp -s "$T/ncfg" "$NCFG" && ! grep -q "^systemctl" "$T/calls"'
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

# moving the home: the jobs stop before the first change, so a run that fails later does not leave them running
node --home-jobs >"$T/node" 2>&1 || bad "the home install before the failing run"
: >"$T/calls"; node --check >"$T/node" 2>&1; rc=$?
is "--check away from home stops nothing" '[ $rc = 0 ] && ! grep -q "^systemctl" "$T/calls"'
touch "$T/nochmod"; : >"$T/calls"; node >"$T/node" 2>&1; rc=$?; rm "$T/nochmod"
is "the run that fails at its first change fails" '[ $rc != 0 ]'
for u in $HOMEUNITS; do is "and has stopped $u" 'grep -qxF "systemctl --user stop $u" "$T/calls"'; done
mkdir -p "$NH/.config/mergequeue"; printf 'mode = "on"\n' >"$NH/.config/mergequeue/o__r.toml"
cp "$NCFG" "$T/ncfg"; : >"$T/calls"
is "a merge queue left on is refused away from home, before any change" '! node >"$T/node" 2>&1 && grep -q "merge queue" "$T/node" && cmp -s "$T/ncfg" "$NCFG" && [ ! -s "$T/calls" ]'
is "and allowed on the home" 'node --home-jobs >"$T/node" 2>&1'
# Claude Code's first run: a node's spawn must reach its prompt with nobody at the keyboard, in a folder of its own, never the whole home
printf '{"theme":"light","numStartups":4,"projects":{"/srv/other":{"hasTrustDialogAccepted":false,"keep":1}}}' >"$NH/.claude.json"
node --home-jobs >"$T/node" 2>&1 || bad "the node install for the first-run state"
seeded() { python3 -I -c 'import json,sys; c=json.load(open(sys.argv[1])); p=c["projects"]; w=sys.argv[2]+"/sala-work"
assert c["hasCompletedOnboarding"] is True and c["theme"]=="light" and c["numStartups"]==4
assert p[w]["hasTrustDialogAccepted"] is True and p["/srv/other"]=={"hasTrustDialogAccepted":False,"keep":1}
assert sorted(p)==sorted(["/srv/other",w])' "$NH/.claude.json" "$(cd "$NH" && pwd -P)"; }
is "onboarding is done, the work folder is trusted and nothing else is, the other values stay" 'seeded'
is "spawns start in that folder" '[ -d "$NH/sala-work" ] && grep -qxF "SALA_SPAWN_CWD=$NH/sala-work" "$NCFG"'
rm "$NH/.claude.json"; node --home-jobs >"$T/node" 2>&1
is "with no ~/.claude.json it is made, mode 600, with a theme" '[ "$(stat -c %a "$NH/.claude.json")" = 600 ] && grep -q "\"theme\": \"dark\"" "$NH/.claude.json"'
# the work folder gets folder trust, so a symlink there (to the home, say) would hand that trust to its target
rm -rf "$NH/sala-work" "$NH/.claude.json"; ln -s "$NH" "$NH/sala-work"; cp "$NCFG" "$T/ncfg"; : >"$T/calls"
is "a sala-work that is a symlink stops the install, before any change, and trusts nothing" '! node --home-jobs >"$T/node" 2>&1 && grep -q "sala-work is a symlink" "$T/node" && [ ! -e "$NH/.claude.json" ] && cmp -s "$T/ncfg" "$NCFG" && [ ! -s "$T/calls" ]'
rm "$NH/sala-work"
: >"$NH/.claude.json"
is "an empty ~/.claude.json is filled in" 'node --home-jobs >"$T/node" 2>&1 && grep -q "\"hasCompletedOnboarding\": true" "$NH/.claude.json"'
printf '{"theme":' >"$NH/.claude.json"; cp "$NH/.claude.json" "$T/broken"
is "a ~/.claude.json that is not JSON stops the install with one line naming it, untouched" '! node --home-jobs >"$T/node" 2>&1 && grep -q "^member install: .*/\.claude\.json is not valid JSON" "$T/node" && ! grep -q Traceback "$T/node" && cmp -s "$T/broken" "$NH/.claude.json"'
rm "$NH/.claude.json"
is "refused: --home-jobs without --node" '! run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" --home-jobs >/dev/null 2>&1'
is "refused: --node with --mcp-url and no --agent" '! node --mcp-url https://board.example.test/mcp >/dev/null 2>&1'
is "refused: --agent with no --mcp-url, or not a name, or not on a node" '! node --agent one >/dev/null 2>&1 && ! node --mcp-url https://board.example.test/mcp --agent "a b" >/dev/null 2>&1 && ! run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" --agent one >/dev/null 2>&1'
rm "$NH/.config/mergequeue/o__r.toml"
node --mcp-url https://board.example.test/mcp --agent one --agent two >"$T/node" 2>&1; rc=$?
is "a node with placed keys: the named sessions and no others" '[ $rc = 0 ] && grep -qxF SALA_AGENT_KEY_PLACED=on "$NCFG" && grep -qxF "SALA_AGENT_KEY_PANES=\"one two\"" "$NCFG" && grep -qF "place it at $NH/.local/state/salamander/agent-keys/one.key" "$T/node"'
is "refused: --node from a checkout elsewhere" '! run "$ROOT/contrib/member/install.sh" --node --board acme --email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert "$T/secret/tls.crt" --tls-key "$T/secret/tls.key" >/dev/null 2>&1'

# a fresh account: no user manager until linger is on, and systemctl --user needs XDG_RUNTIME_DIR to reach it
cp "$T/bin/systemctl" "$T/systemctl.plain"; cp "$T/bin/loginctl" "$T/loginctl.plain"
printf '#!/bin/sh\necho "systemctl $*" >>"%s/calls"\n[ -e "%s/linger" ] && [ -n "$XDG_RUNTIME_DIR" ] || { echo "Failed to connect to user scope bus" >&2; exit 1; }\ncase "$*" in *"show -p "*) exec "%s/systemctl.plain" "$@";; esac\n' "$T" "$T" "$T" >"$T/bin/systemctl"
printf '#!/bin/sh\ncase "$1" in enable-linger) [ ! -e "%s/nolinger" ] || exit 1; : >"%s/linger";; esac\n' "$T" "$T" >"$T/bin/loginctl"
node >"$T/node" 2>&1; rc=$?
is "an account with no user manager installs: linger comes first" '[ $rc = 0 ] && [ -e "$T/linger" ]'
rm "$T/linger"; touch "$T/nolinger"; : >"$T/calls"; node >"$T/node" 2>&1; rc=$?
is "a linger that cannot be enabled is one line naming the command" '[ $rc != 0 ] && [ "$(wc -l <"$T/node")" = 1 ] && grep -qF "sudo loginctl enable-linger $(id -un)" "$T/node" && ! grep -q "^systemctl" "$T/calls"'
printf '#!/bin/sh\n[ ! -e "%s/nolinger" ]\n' "$T" >"$T/bin/pkcheck"
node --check >"$T/check" 2>&1; rc=$?
is "--check refuses it with the same line" '[ $rc != 0 ] && cmp -s "$T/node" "$T/check"'
rm "$T/nolinger"
is "--check passes where linger can be enabled, and does not enable it" 'node --check >"$T/check" 2>&1 && [ ! -e "$T/linger" ]'
cp "$T/loginctl.plain" "$T/bin/loginctl"
# the old home: disabling a linked timer that still runs leaves it failed, until reset-failed
mkdir -p "$T/failed" "$T/stopped"
cat >"$T/bin/systemctl" <<STUB
#!/bin/sh
case "\$*" in *"show -p "*) exec "$T/systemctl.plain" "\$@";; esac
for u; do :; done
case "\$2" in
  stop) : >"$T/stopped/\$u" ;;
  disable) rm -f "$NU/\$u"; [ -e "$T/stopped/\$u" ] || : >"$T/failed/\$u"
           [ "\$3" != --now ] || [ ! -e "$T/stopped/\$u" ] || { echo "Unit \$u not loaded." >&2; exit 5; } ;;
  reset-failed) rm -f "$T/failed/\$u" ;;
esac
STUB
node --home-jobs >"$T/node" 2>&1; : >"$T/failed/release-daily.timer"; rm "$NU/release-daily.timer"   # one an earlier run left failed
node >"$T/node" 2>&1; rc=$?
is "the old home keeps no failed unit" '[ $rc = 0 ] && [ -z "$(ls "$T/failed")" ]'
cp "$T/systemctl.plain" "$T/bin/systemctl"

# the daily spend stop (spend-stop.py): wired by a node install with both flags, its hooks run as Claude Code runs them
SET="$NH/.claude/settings.json"; CAP=(--daily-model-usd 10 --model-day-start 00:00+09:00); SLOG="$NH/.local/state/salamander/model-spend-stop.log"
hooked() {  # <event>: the stop's command for that event in settings.json, one line each
  python3 -I -c 'import json,sys; [print(h["command"]) for g in json.load(open(sys.argv[1]))["hooks"].get(sys.argv[2], []) for h in g["hooks"] if "spend-stop.py" in h["command"]]' "$SET" "$1"; }
node >"$T/node" 2>&1
is "without the two flags a node has no spend stop" '! grep -q spend-stop "$SET"'
cp "$NCFG" "$T/ncfg"
is "refused: one spend flag without the other" 'refused "--model-day-start is missing" --daily-model-usd 10 && refused "--daily-model-usd is missing" --model-day-start 00:00+09:00'
is "refused: a limit of nothing, a word, or a day start with no offset" 'refused "--daily-model-usd is missing" --daily-model-usd 0 --model-day-start 00:00+09:00 && refused "--daily-model-usd is missing" --daily-model-usd ten --model-day-start 00:00+09:00 && refused "--model-day-start is missing" --daily-model-usd 10 --model-day-start 00:00'
cp "$SET" "$T/set0"; node "${CAP[@]}" >"$T/node" 2>&1; rc=$?; cp "$SET" "$T/set1"
for e in UserPromptSubmit PreToolUse PostToolBatch PreCompact Stop SubagentStop; do
  is "the spend stop is on $e once, with the limit and the day start" '[ "$(hooked $e | grep -c -- "--usd 10 --day-start 00:00+09:00")" = 1 ]'
done
is "a second run, and one without the flags, leave the settings as they are" 'node "${CAP[@]}" >/dev/null 2>&1 && cmp -s "$T/set1" "$SET" && node >/dev/null 2>&1 && cmp -s "$T/set1" "$SET"'
is "a new limit replaces the old one" 'node --daily-model-usd 12.50 --model-day-start 00:00+09:00 >/dev/null 2>&1 && [ "$(hooked PreToolUse | grep -c .)" = 1 ] && hooked PreToolUse | grep -q -- "--usd 12.50 "'
node "${CAP[@]}" >/dev/null 2>&1
CMD=$(hooked UserPromptSubmit)
hook() {  # <event>: run the installed command as Claude Code does, its answer in $T/answer
  printf '{"hook_event_name":"%s","session_id":"s1"}' "$1" | env -i HOME="$NH" PATH="$T/bin" LANG=C.UTF-8 sh -c "$CMD" >"$T/answer" 2>"$T/answer.err"; }
says() {  # <python expression on the answer d>
  python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(not eval(sys.argv[2]))' "$T/answer" "$1" 2>/dev/null; }
reply() {  # <transcript> <message id> <output tokens of claude-opus-5-5, $20 a million> [age in seconds]: one reply's line
  mkdir -p "${1%/*}"
  python3 -I -c 'import datetime,json,sys
when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=int(sys.argv[3]))
print(json.dumps({"type": "assistant", "timestamp": when.isoformat(), "message": {"id": sys.argv[1], "model": "global.anthropic.claude-opus-5-5", "usage": {"output_tokens": int(sys.argv[2])}}}))' "$2" "$3" "${4:-0}" >>"$1"; }
TR="$NH/.claude/projects/p/s1.jsonl"
reply "$TR" old 1000000 172800; reply "$TR" m1 200000; reply "$TR" m1 200000
hook UserPromptSubmit; rc=$?
is "under the limit: it says nothing (yesterday's usage and a reply's second line are not added)" '[ $rc = 0 ] && [ ! -s "$T/answer" ] && [ ! -e "$SLOG" ]'
reply "$NH/.claude/projects/p/s1/subagents/agent-a.jsonl" m2 200000; reply "$NH/.claude-other/projects/q/s2.jsonl" m3 200000
hook UserPromptSubmit
is "at the limit, with a subagent's and another config folder's: the prompt is refused with why" 'says "d[\"decision\"] == \"block\" and \"about \$12.00\" in d[\"reason\"] and \"\$10.00 a day\" in d[\"reason\"] and \"until \" in d[\"reason\"]"'
is "and the refusal is a logged line" 'grep -q "UserPromptSubmit session=s1 Daily model-spend stop: about \$12.00" "$SLOG"'
hook PreToolUse
is "a tool call is denied and the turn ends" 'says "d[\"continue\"] is False and d[\"hookSpecificOutput\"][\"permissionDecision\"] == \"deny\" and \"\$10.00\" in d[\"stopReason\"]"'
hook PostToolBatch; is "after a batch of tools the turn ends" 'says "d[\"continue\"] is False and \"decision\" not in d"'
hook PreCompact; is "a compaction is refused" 'says "d[\"decision\"] == \"block\""'
hook Stop; is "a stop hook cannot make it go on" 'says "d[\"continue\"] is False"'
mv "$TR" "$T/gone.jsonl"; hook UserPromptSubmit
is "what was counted stays counted when its transcript is removed" 'says "\"about \$12.00\" in d[\"reason\"]"'
cat >"$T/nextday.py" <<'PY'
import datetime, importlib.util, sys
spec = importlib.util.spec_from_file_location("stop", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
now = datetime.datetime.now(datetime.timezone.utc)
assert m.day_start("09:00+09:00", datetime.datetime(2026, 3, 5, 23, 59, tzinfo=datetime.timezone.utc)).isoformat() == "2026-03-05T09:00:00+09:00"
assert m.day_start("09:00+09:00", datetime.datetime(2026, 3, 5, 0, 0, tzinfo=datetime.timezone.utc)).isoformat() == "2026-03-05T09:00:00+09:00"
assert m.day_start("09:00+09:00", datetime.datetime(2026, 3, 4, 23, 59, tzinfo=datetime.timezone.utc)).isoformat() == "2026-03-04T09:00:00+09:00"
spent, unread = m.spent_today("00:00+09:00", now + datetime.timedelta(days=1))
assert spent == 0 and unread is None, (spent, unread)
PY
is "the day begins where the setting says, and the next one starts at zero" 'env -i HOME="$NH" PATH="$T/bin" python3 -I "$T/nextday.py" "$ROOT/contrib/member/spend-stop.py"'
STATEF="$NH/.local/state/salamander/model-spend.json"
rm -f "$STATEF"; TR="$NH/.claude/projects/p/s3.jsonl"; rm -rf "${NH:?}/.claude/projects/p/s1" "${NH:?}/.claude-other"
printf '{"type":"assistant","message":{"usage":' >"$TR"; hook UserPromptSubmit
is "a line still being written waits" '[ ! -s "$T/answer" ]'
printf '{}}}\nnot json "usage"\n' >>"$TR"; hook UserPromptSubmit
is "a usage line that cannot be read refuses, and says why" 'says "d[\"decision\"] == \"block\" and \"cannot be counted\" in d[\"reason\"] and \"s3.jsonl\" in d[\"reason\"]"'
hook UserPromptSubmit
is "and still does on the next call that day" 'says "d[\"decision\"] == \"block\""'
rm -f "$STATEF" "$TR"; reply "$TR" m4 1; chmod 000 "$TR"
if [ ! -r "$TR" ]; then
  hook PreToolUse; is "a transcript that cannot be opened refuses" 'says "d[\"continue\"] is False and \"PermissionError\" in d[\"stopReason\"]"'
fi
chmod 600 "$TR"; hook UserPromptSubmit
is "and is read again once it can be" '[ ! -s "$T/answer" ]'
is "--daily-model-usd off takes the stop out and nothing else" 'node --daily-model-usd off >"$T/node" 2>&1 && cmp -s "$T/set0" "$SET"'

# a member's VM with its own model key: an install without --node takes the stop, and the bedrock lane reads the key's profile
MH="$T/m"; MCFG="$MH/.config/salamander/config"; mkdir -p "$MH/.aws"
H="$MH" run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" "${CAP[@]}" >"$T/member" 2>&1; rc=$?
is "without --node the two flags are taken" '[ $rc = 0 ]'
[ $rc = 0 ] || sed 's/^/    /' "$T/member"
for e in UserPromptSubmit PreToolUse PostToolBatch PreCompact Stop SubagentStop; do
  is "without --node the spend stop is on $e once, with the limit and the day start" '[ "$(SET="$MH/.claude/settings.json" hooked $e | grep -c -- "--usd 10 --day-start 00:00+09:00")" = 1 ]'
done
printf '[member]\naws_access_key_id = made-up-key-id\naws_secret_access_key = made-up-secret-for-tests\n' >"$MH/.aws/credentials"
printf 'SALA_LANE_BEDROCK_PROFILE=member\nSALA_LANE_BEDROCK_REGION=us-east-1\n' >>"$MCFG"
H="$MH" run "$MH/.local/bin/salamander" lane env bedrock >"$T/laneenv" 2>&1; rc=$?
is "the bedrock lane is ready from that profile, and prints no secret" '[ $rc = 0 ] && grep -qx AWS_PROFILE=member "$T/laneenv" && grep -qx AWS_REGION=us-east-1 "$T/laneenv" && ! grep -q "made-up-secret" "$T/laneenv"'
[ $rc = 0 ] || sed 's/^/    /' "$T/laneenv"
cp "$MH/.claude/settings.json" "$T/mset"
H="$MH" run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" >"$T/member" 2>&1; rc=$?
is "a second install keeps the bedrock lines and the spend stop" '[ $rc = 0 ] && grep -qx SALA_LANE_BEDROCK_PROFILE=member "$MCFG" && grep -qx SALA_LANE_BEDROCK_REGION=us-east-1 "$MCFG" && grep -q spend-stop.py "$T/mset" && cmp -s "$T/mset" "$MH/.claude/settings.json"'

# GitHub tokens on a node: stackshot is a stub that writes the file it is told to, or fails while $T/nofetch is there
APPD="$NH/.config/demo-app-conf"; APPJ="$APPD/app.json"; APPOPTS=(--github-app-slug demo-app --github-app-dir "$APPD")
is "without --github-app-slug a node has no token fetch" '[ ! -e "$APPJ" ] && [ ! -e "$NU/sala-github-tokens.timer" ]'
cp "$NCFG" "$T/ncfg"
is "refused: --github-app-slug with no stackshot" 'refused "missing programs: stackshot" "${APPOPTS[@]}"'
mkdir -p "$NH/stackshot/bin"; printf '#!/bin/sh\n' >"$NH/stackshot/bin/stackshot"; chmod +x "$NH/stackshot/bin/stackshot"
node "${APPOPTS[@]}" >"$T/node" 2>&1; rc=$?
is "with no stackshot on PATH the fetch unit runs the checkout at ~/stackshot" '[ $rc = 0 ] && grep -q "^ExecStart=$NH/stackshot/bin/stackshot client vm-github-tokens " "$NU/sala-github-tokens.service"'
rm -r "${NH:?}/stackshot" "${APPD:?}"; rm "${NU:?}"/sala-github-tokens.*; cp "$T/ncfg" "$NCFG"
printf '#!/bin/sh\necho "stackshot $*" >>"%s/calls"\n[ ! -e "%s/nofetch" ] || exit 1\numask 077; [ "$1 $2 $3" = "client vm-github-tokens --out" ] && echo "{\\"tokens\\":{}}" >"$4"\n' "$T" "$T" >"$T/bin/stackshot"; chmod +x "$T/bin/stackshot"
for slug in 'a b' 'x"y' ''; do is "refused: --github-app-slug '$slug'" 'refused "--github-app-slug is missing or has a character" --github-app-slug "$slug" --github-app-dir "$APPD"'; done
is "refused: a slug with no --github-app-dir, or a relative one" 'refused "--github-app-dir is missing" --github-app-slug demo-app && refused "--github-app-dir is missing" --github-app-slug demo-app --github-app-dir conf'
is "refused: --github-app-dir with no slug" 'refused "--github-app-slug is missing" --github-app-dir "$APPD"'
is "refused: --github-app-slug not on a node" '! run "$ROOT/contrib/member/install.sh" "${ARGS[@]}" --github-app-slug demo-app >"$T/node" 2>&1 && grep -q "is for a --node install" "$T/node"'
: >"$T/calls"; node "${APPOPTS[@]}" >"$T/node" 2>&1; rc=$?
is "a node with --github-app-slug ends 0 and enables the timer" '[ $rc = 0 ] && enabled sala-github-tokens.timer'
[ $rc = 0 ] || sed 's/^/    /' "$T/node"
is "app.json names the tokens file and the slug, closed to others" 'python3 -I -c "import json,sys; assert json.load(open(sys.argv[1])) == {\"tokens_file\": sys.argv[2], \"slug\": \"demo-app\"}" "$APPJ" "$APPD/github-tokens.json" && [ "$(stat -c %a "$APPJ")" = 600 ] && [ "$(stat -c %a "$APPD")" = 700 ]'
SVC="$NU/sala-github-tokens.service"
fetch() { local -a cmd; read -ra cmd < <(sed -n 's/^ExecStart=//p' "$SVC") && env -i HOME="$NH" PATH="$T/bin" "${cmd[@]}"; }
is "the fetch unit writes the file app.json names" 'fetch && [ -s "$APPD/github-tokens.json" ]'
touch "$T/nofetch"; is "a failed fetch fails the unit, which reports it, and keeps the old file" '! fetch && [ -s "$APPD/github-tokens.json" ] && grep -q "^Type=oneshot" "$SVC" && grep -q "^OnFailure=sala-job-failed@" "$SVC"'; rm "$T/nofetch"
is "the unit drops stdout" 'grep -qx StandardOutput=null "$SVC"'
is "the timer fires at boot and every 30 minutes" 'grep -qx OnStartupSec=0 "$NU/sala-github-tokens.timer" && grep -qxF "OnCalendar=*:0/30" "$NU/sala-github-tokens.timer"'
cp "$APPJ" "$T/app1"; node "${APPOPTS[@]}" >"$T/node" 2>&1; rc=$?
is "a second run ends 0 and leaves app.json the same" '[ $rc = 0 ] && cmp -s "$T/app1" "$APPJ"'
cp "$NCFG" "$T/ncfg"
for body in '{"slug":"demo-app","private_key":"key-for-tests"}' 'key-for-tests, not JSON'; do
  printf '%s\n' "$body" >"$APPJ"; cp "$APPJ" "$T/app1"
  is "an app.json with a key is refused and left untouched: ${body%%,*}" 'refused "left untouched" "${APPOPTS[@]}" && cmp -s "$T/app1" "$APPJ" && ! grep -q key-for-tests "$T/node"'
done
rm "$APPJ"

# the update timer's script, in a clone of a small upstream with the real member files and a stand-in for ../../install.sh
UP="$T/up"; CO="$T/co"; UH="$T/u"
gitc() { "$GIT" -C "$UP" -c user.name=t -c user.email=t@example.test -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }
commit() { gitc add -A && gitc commit -qm "$1"; }
mkdir -p "$UP/contrib/member" "$UP/systemd" "$UP/web" "$UH/.config/sala-member"
# only what an install on one machine opens: tests/suites.map is measured from what this suite reads
cp -r "$ROOT"/contrib/member/{install.sh,update.sh,settings.py,Caddyfile,roles,systemd} "$UP/contrib/member/"
cp "$ROOT"/systemd/{sala-watch.service,sala-watch.timer,sala-job-failed@.service} "$UP/systemd/"; : >"$UP/web/.keep"
printf '#!/bin/sh\nmkdir -p "$HOME/.config/salamander" && touch "$HOME/.config/salamander/config"\n' >"$UP/install.sh"; chmod +x "$UP/install.sh"
"$GIT" init -q -b main "$UP"; commit one; "$GIT" clone -q "$UP" "$CO"
echo two >"$UP/two"; commit two
printf '%s\n' --email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert /etc/hosts --tls-key /etc/hosts --board acme >"$UH/.config/sala-member/install-args"
update() { env -i HOME="$UH" PATH="$T/bin" SALA_JOB_SYSTEMCTL="$T/bin/systemctl" LANG=C.UTF-8 "$CO/contrib/member/update.sh" </dev/null >"$T/update" 2>&1; }
at() { "$GIT" -C "$1" rev-parse HEAD; }
was=$(at "$CO"); rm "$T/closed"; update; rc=$?
is "an update whose install would refuse fails and leaves the checkout where it was" '[ $rc != 0 ] && [ "$(at "$CO")" = "$was" ] && grep -q "belongs to another user" "$T/update"'
touch "$T/closed"; update; rc=$?
is "once it would not, the update moves the checkout and installs" '[ $rc = 0 ] && [ "$(at "$CO")" = "$(at "$UP")" ] && [ "$(cat "$UH/.config/sala-member/installed")" = "$(at "$UP")" ]'
[ $rc = 0 ] || sed 's/^/    /' "$T/update"
printf '#!/usr/bin/env bash\necho "older install $*" >>"%s/calls"\n' "$T" >"$UP/contrib/member/install.sh"; commit back; : >"$T/calls"; update; rc=$?
is "an install with no --check is moved to and run, once" '[ $rc = 0 ] && [ "$(at "$CO")" = "$(at "$UP")" ] && [ "$(grep -c "^older install " "$T/calls")" = 1 ] && ! grep -q -- --check "$T/calls"'

# the builder VM's root script, on stubs: nothing is installed, and /etc is a folder of this run
B="$T/b"; mkdir -p "$B/bin" "$B/etc" "$B/hm/salamander/.githooks" "$B/hm/stackshot/.githooks"
printf 'PATH="/usr/bin"\n' >"$B/etc/environment"
printf '#!/bin/sh\necho 0\n' >"$B/bin/id"; printf '#!/bin/sh\necho "x:x:1:1::%s/hm:/bin/sh"\n' "$B" >"$B/bin/getent"
printf '#!/bin/sh\necho "apt-get $*" >>"%s/calls"\n' "$B" >"$B/bin/apt-get"
printf '#!/bin/sh\necho "snap $*" >>"%s/calls"\n[ "$1" != list ]\n' "$B" >"$B/bin/snap"
printf '#!/bin/sh\necho "runuser $*" >>"%s/calls"\n[ "$4" != env ] || { shift 3; exec "$@"; }\n' "$B" >"$B/bin/runuser"
mkdir -p "$B/hm/.local/bin"; : >"$B/hm/stackshot/uv.lock"
printf '#!/bin/sh\necho "uv $* HOME=$HOME venv=$UV_PROJECT_ENVIRONMENT" >>"%s/calls"\n' "$B" >"$B/hm/.local/bin/uv"
chmod +x "$B"/bin/* "$B/hm/.local/bin/uv"
tools() { PATH="$B/bin:$PATH" SALA_BUILDER_ETC="$B/etc" "$ROOT/contrib/member/builder-tools.sh" "$@" >"$B/out" 2>&1; }
tools hp && tools hp; rc=$?
is "builder tools: compiler, node, database client, gh and Chromium are installed" '[ $rc = 0 ] && grep -q "^apt-get install .* build-essential nodejs npm postgresql-client sqlite3 gh$" "$B/calls" && grep -qx "snap install chromium" "$B/calls"'
is "builder tools: a missing browser is set to fail, once after two runs" '[ "$(grep -cx SALA_TEST_BROWSER=required "$B/etc/environment")" = 1 ] && grep -qx "PATH=\"/usr/bin\"" "$B/etc/environment"'
is "builder tools: each pane is capped, and both clones run their own hooks" 'grep -qx MemoryMax=8G "$B/etc/systemd/user/tmux-spawn-.scope.d/50-memory.conf" && grep -q "^runuser -u hp -- git -C $B/hm/salamander config core.hooksPath .githooks$" "$B/calls" && grep -q "git -C $B/hm/stackshot config core.hooksPath" "$B/calls"'
is "builder tools: each run gets the locked Playwright Chromium, as the user, with the user's uv" '[ "$(grep -cxF "uv run --directory $B/hm/stackshot --locked --only-group tests playwright install chromium HOME=$B/hm venv=$B/hm/.cache/stackshot/test-venv" "$B/calls")" = 2 ] && [ "$(grep -c "^runuser -u hp -- env .* playwright install chromium$" "$B/calls")" = 2 ]'
rm "$B/hm/stackshot/uv.lock"; : >"$B/calls"
is "builder tools: with no stackshot clone the download is skipped and said" 'tools hp && ! grep -q "^uv " "$B/calls" && grep -q "Chromium was not downloaded" "$B/out"'
rm -r "$B/hm/salamander/.githooks"; : >"$B/calls"
is "builder tools: refused before the clone, with nothing installed" '! tools hp && [ ! -s "$B/calls" ]'

# the throwaway way-back test, on stubs: a salamander that writes the answer to a transcript, a tmux that knows the session only while it runs
W="$T/w"; mkdir -p "$W/bin" "$W/hm/.claude/projects/p"
printf '#!/bin/sh\necho "$1 $2" >>"%s/calls"\ncase $1 in\n  spawn) : >"%s/live"; [ -e "%s/mute" ] || printf %s "${4##* }" | tr a-f A-F | sed %s >>"%s/hm/.claude/projects/p/t.jsonl" ;;\n  retire) rm -f "%s/live" ;;\nesac\n' \
  "$W" "$W" "$W" "'%s\\n'" "'s/.*/{\"type\":\"assistant\",\"text\":\"&\"}/'" "$W" "$W" >"$W/bin/salamander"
printf '#!/bin/sh\n[ -e "%s/live" ]\n' "$W" >"$W/bin/tmux"; chmod +x "$W/bin/salamander" "$W/bin/tmux"
mkdir -p "$W/hm/stackshot/stackshot/fleet" "$W/hm/.claudez/projects/p"
cat >"$W/client.py" <<'PY'
def _boards(): return (None, None, {})
if __name__ == "__main__": print('{"items": []}')
PY
cp "$W/client.py" "$W/hm/stackshot/stackshot/fleet/client.py"
# read after the answer's transcript, and far more than a pipe holds
awk 'BEGIN { for (i = 0; i < 100000; i++) print "{\"type\":\"assistant\",\"text\":\"x\"}" }' >"$W/hm/.claudez/projects/p/big.jsonl"
back() { env -i HOME="$W/hm" PATH="$W/bin:$PATH" WAY_BACK_WAIT=2 LANG=C.UTF-8 "$ROOT/contrib/member/way-back-test.sh" "$@" </dev/null >"$W/out" 2>&1; }
is "way back: spawns, sees the answer, retires" 'back scratch-test-1 && grep -qx "retire scratch-test-1" "$W/calls" && [ ! -e "$W/live" ]'
rm -f "$W/hm/.claude/projects/p/t.jsonl"; touch "$W/mute"; : >"$W/calls"
is "way back: no answer fails, and the session is still retired" '! back scratch-test-1 && grep -qx "retire scratch-test-1" "$W/calls" && [ ! -e "$W/live" ]'
: >"$W/calls"; is "way back: a name that is no throwaway's touches nothing" '! back builder-one && [ ! -s "$W/calls" ]'
printf 'print("away")\n' >"$W/hook.py"
is "way back: a hook that sends tests away fails before any spawn" '! back scratch-test-1 --hook "$W/hook.py" && [ ! -s "$W/calls" ]'
rm "$W/mute" "$W/hm/stackshot/stackshot/fleet/client.py"
is "way back: no stackshot client, so retire would refuse: fails before any spawn" '! back scratch-test-1 && grep -q "retire would refuse" "$W/out" && [ ! -s "$W/calls" ]'
cp "$W/client.py" "$W/hm/stackshot/stackshot/fleet/client.py"
wg() { "$GIT" -C "$W/co" -c user.name=t -c user.email=t@example.test -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }
"$GIT" init -q --bare -b main "$W/remote"; "$GIT" clone -q "$W/remote" "$W/co" 2>/dev/null
wg commit -q --allow-empty -m one; wg push -q origin HEAD:main
is "way back: a pushed checkout passes" 'back scratch-test-1 --pushed "$W/co"'
: >"$W/calls"; wg checkout -q -b side; wg commit -q --allow-empty -m two; wg checkout -q main
is "way back: a commit on another branch is not pushed" '! back scratch-test-1 --pushed "$W/co" && grep -q "not pushed" "$W/out" && [ ! -s "$W/calls" ]'
wg branch -q -D side; echo a >"$W/co/f"; wg add f; wg stash -q
is "way back: a stash is not pushed" '! back scratch-test-1 --pushed "$W/co" && grep -q "stashed" "$W/out" && [ ! -s "$W/calls" ]'

# the session report, run from a tree of links to this checkout whose heartbeat knows the setting (or, for the refusal, does not)
CO="$T/report-co"; RH="$T/rh"; mkdir -p "$CO/lib" "$RH/stackshot/stackshot/fleet"
for f in "$ROOT"/* "$ROOT"/lib/*; do
  n=${f#"$ROOT"/}; [ "$n" = lib ] || [ "$n" = lib/heartbeat.sh ] || ln -s "$f" "$CO/$n"
done
{ cat "$ROOT/lib/heartbeat.sh"; echo '# SALA_SESSION_STATE'; } >"$CO/lib/heartbeat.sh"
OWN=(--email person@example.test --proxy-key-file "$T/secret/proxy.key" --tls-cert "$T/secret/tls.crt" --tls-key "$T/secret/tls.key" --board acme)
MCPA=(--mcp-url https://board.example.test/mcp)
report() { env -i HOME="$RH" PATH="$T/bin" SALA_JOB_SYSTEMCTL="$T/bin/systemctl" LANG=C.UTF-8 "$CO/contrib/member/install.sh" "${OWN[@]}" "${MCPA[@]}" "$@" </dev/null >"$T/report" 2>&1; }
RCFG="$RH/.config/salamander/config"; RU="$RH/.config/systemd/user"; DROP="$RU/sala-heartbeat.timer.d/session-state.conf"
client="$RH/stackshot/stackshot/fleet/client.py"
K="$RH/.local/state/salamander/agent-keys"; mkdir -p "$K"; printf 'agent-key-for-tests\n' >"$K/acme-cos.key"
: >"$T/calls"; report; rc=$?
is "without --session-state: no report setting, no heartbeat timer" '[ $rc = 0 ] && ! grep -qE "^SALA_(SESSION_STATE|HEARTBEAT)" "$RCFG" && [ ! -e "$RU/sala-heartbeat.timer" ] && ! grep -q sala-heartbeat "$T/calls"'
cp "$RCFG" "$T/rcfg"
printf 'if what == "agent-state": pass\n' >"$client"
is "--session-state is refused with a client.py that lacks the verb, before any change" '! report --session-state a && grep -q "no session-state verb" "$T/report" && cmp -s "$T/rcfg" "$RCFG"'
printf 'if what == "session-state": pass\n' >"$client"
cp "$CO/lib/heartbeat.sh" "$T/hb"; grep -v SALA_SESSION_STATE "$T/hb" >"$CO/lib/heartbeat.sh"
is "and with a heartbeat that has no session report" '! report --session-state a && grep -q "has no session report" "$T/report" && cmp -s "$T/rcfg" "$RCFG"'
cp "$T/hb" "$CO/lib/heartbeat.sh"
for l in "" "A" "../x" "a b"; do is "and with the letter '$l'" '! report --session-state "$l" && cmp -s "$T/rcfg" "$RCFG"'; done
MCPA=()
is "and without --mcp-url" '! report --session-state a && grep -q "give --mcp-url too" "$T/report" && cmp -s "$T/rcfg" "$RCFG"'
MCPA=(--mcp-url https://board.example.test/mcp)
: >"$T/calls"; report --session-state a; rc=$?
is "--session-state ends 0" '[ $rc = 0 ]'
[ $rc = 0 ] || sed 's/^/    /' "$T/report"
for line in SALA_SESSION_STATE=on "SALA_HEARTBEAT_STATE_DIR=$RH/.local/state/salamander/fleet" SALA_HEARTBEAT_LETTER=a SALA_AGENT_KEY_PLACED=on; do
  is "report config: $line" 'grep -qxF "$line" "$RCFG"'
done
is "the heartbeat units are there, every minute, and enabled" '[ -s "$RU/sala-heartbeat.service" ] && [ -s "$RU/sala-heartbeat.timer" ] && ! grep -q "%h/salamander" "$RU/sala-heartbeat.service" && grep -qxF OnUnitActiveSec=1min "$DROP" && grep -q "^systemctl --user enable --now .*sala-heartbeat.timer" "$T/calls"'
is "the placed key is kept" '[ "$(cat "$K/acme-cos.key")" = agent-key-for-tests ]'
: >"$T/calls"; report; rc=$?
is "a run without it turns the setting and the timer off and keeps the key" '[ $rc = 0 ] && ! grep -qE "^SALA_(SESSION_STATE|HEARTBEAT)" "$RCFG" && [ ! -e "$DROP" ] && grep -qxF "systemctl --user disable --now sala-heartbeat.timer" "$T/calls" && [ -s "$K/acme-cos.key" ]'

is "report config: git is off" 'report --session-state a && grep -qxF SALA_HEARTBEAT_GIT=off "$RCFG"'
cp "$RH/.claude/settings.json" "$T/rsettings"; echo nope >"$RH/.claude/settings.json"; : >"$T/calls"
is "turning it off stops the timer before anything can fail" '! report && grep -qxF "systemctl --user disable --now sala-heartbeat.timer" "$T/calls"'
cp "$T/rsettings" "$RH/.claude/settings.json"
touch "$T/timer-enabled"; : >"$T/calls"
is "a timer enabled before the option is left on by turning it off" 'report --session-state a && report --session-state a && report && [ ! -e "$DROP" ] && ! grep -q "disable.*sala-heartbeat" "$T/calls"'
rm "$T/timer-enabled"

# the update with the report on: a clone whose upstream holds the real member files and a heartbeat that knows the report
RUP="$T/rup"; UCO="$T/uco"; rg() { "$GIT" -C "$RUP" -c user.name=t -c user.email=t@example.test -c commit.gpgsign=false -c core.hooksPath=/dev/null "$@"; }
rc_() { rg add -A && rg commit -qm "$1"; }
"$GIT" init -q -b main "$RUP"; cp -r "$UP"/{contrib,systemd,web,install.sh} "$RUP/"; mkdir -p "$RUP/lib"
cp "$ROOT"/contrib/member/{install.sh,update.sh} "$RUP/contrib/member/"; cp "$ROOT/systemd"/sala-heartbeat.{service,timer} "$RUP/systemd/"
cp "$ROOT/lib/stackshot-path.sh" "$RUP/lib/"; echo '# SALA_SESSION_STATE' >"$RUP/lib/heartbeat.sh"; rc_ one; "$GIT" clone -q "$RUP" "$UCO"
renv() { env -i HOME="$RH" PATH="$T/bin" SALA_JOB_SYSTEMCTL="$T/bin/systemctl" LANG=C.UTF-8 "$@" </dev/null >"$T/report" 2>&1; }
rup() { : >"$T/calls"; renv "$UCO/contrib/member/update.sh"; }
off() { grep -qxF "systemctl --user disable --now sala-heartbeat.timer" "$T/calls" && ! grep -qE "^SALA_(SESSION_STATE|HEARTBEAT)" "$RCFG"; }
on() { grep -q "^systemctl --user enable --now .*sala-heartbeat.timer" "$T/calls" && grep -qxF SALA_SESSION_STATE=on "$RCFG"; }
is "update: an install with the report" 'renv "$UCO/contrib/member/install.sh" "${OWN[@]}" "${MCPA[@]}" --session-state a && grep -qxF SALA_SESSION_STATE=on "$RCFG"'
was=$(at "$UCO"); echo '# no report' >"$RUP/lib/heartbeat.sh"; rc_ drop
is "update: an incoming heartbeat without the report is not moved to, and the timer stops" '! rup && [ "$(at "$UCO")" = "$was" ] && grep -q "has no session report" "$T/report" && off'
rg revert --no-edit HEAD >/dev/null
is "update: once the report is back, it is installed and on again" 'rup && on'
echo proxy >"$RUP/more"; rc_ more; echo failed >"$T/proxy-state"
is "update: an install that fails after the move leaves no timer posting" '! rup && off'
rm "$T/proxy-state"
is "update: and the next run turns it on again" 'rup && on'
printf '#!/usr/bin/env bash\necho "member install: unknown option --session-state" >&2\nexit 2\n' >"$RUP/contrib/member/install.sh"
echo '# no report' >"$RUP/lib/heartbeat.sh"; rc_ back
is "update: a branch taken back to an install without the option leaves no timer posting" '! rup && [ "$(at "$UCO")" = "$(at "$RUP")" ] && grep -q "unknown option" "$T/report" && off'

[ $FAILED = 0 ] && echo "member: all checks passed"
exit $FAILED
