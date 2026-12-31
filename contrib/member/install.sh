#!/usr/bin/env bash
# contrib/member/install.sh — unattended install of sala for one person inside their own VM (contrib/member/README.md).
# Usage: install.sh --email ADDR --proxy-key-file FILE --tls-cert FILE --tls-key FILE --board NAME [--front NAME] [--back NAME]
#                   [--peer-key-file FILE] [--session-state LETTER]
#                   [--listen ADDR] [--port N] [--origin https://HOST] [--mcp-url URL] [--node [--home-jobs] [--agent NAME]... [--github-app-slug SLUG --github-app-dir DIR]]
#                   [--daily-model-usd USD|off --model-day-start HH:MM+HH:MM] [--check]
# --board names the two agents NAME-cos (the chat session) and NAME-cos-back; without it, give both --front and --back.
# --peer-key-file: a second key that only reads the session list and chats (docs/web-proxy.md, The peer key). Without it there is none.
#   An empty or missing file is accepted here and refuses every peer request, so emptying it keeps it off across updates.
# --session-state: off unless given. The heartbeat reports each session's mode, activity, since, window kind and running helpers (their
#   count and item ids), with a placed agent key (it needs --mcp-url), once a minute at most.
#   LETTER names this machine's folder in the heartbeat's store. Left out on a later run: off again.
# It asks nothing, needs no `gh` and no private file (--home-jobs needs both), and may be run again (same arguments: same result).
# It runs ../../install.sh --web, writes the member block of sala's config, renders the two role files (~/cos/front, ~/cos/back),
# merges sala's hooks into ~/.claude/settings.json, builds the web app, and enables the web units, the HTTPS listener and the update timer.
# --node: one of two machines that run one person's sala (README.md). --home-jobs: the once-only jobs run here. --agent: a session with a placed key.
# --github-app-slug: a node that fetches its own short-lived GitHub tokens with stackshot, for the GitHub App of that slug.
#   --github-app-dir: the directory your git and gh tooling reads that App's app.json from.
# --daily-model-usd: a VM that refuses new model use past this many US dollars a day (spend-stop.py); --model-day-start: when the day
#   begins, a time and its offset from UTC. Both or neither, and neither has a default. `--daily-model-usd off` alone takes the stop out.
# It refuses another user's proxy or TLS key file that everyone can use; --home-jobs needs gh signed in, push access to origin and a deny list.
# --check: make the refusals only and change nothing (update.sh asks a new commit this before it moves the checkout to it).
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
die() { echo "member install: $1" >&2; exit 2; }

EMAIL=""; PEER=""; KEY=""; CERT=""; TLSKEY=""; BOARD=""; FRONT=""; BACK=""; LISTEN=0.0.0.0; PORT=8443; ORIGIN=""; MCP=""; NODE=0; HOMEJOBS=0; CHECK=0; AGENTS=(); SLUG=""; SLUGGED=0; STACKSHOT=""; APPDIR=""; USD=""; DAYSTART=""; CAPPED=0; LETTER=""; REPORT=0
ARGS=("$@")
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    --email|--proxy-key-file|--peer-key-file|--tls-cert|--tls-key|--board|--front|--back|--listen|--port|--origin|--mcp-url|--github-app-slug|--github-app-dir|--daily-model-usd|--model-day-start|--session-state)
      [ $# -ge 2 ] || die "$1 takes a value"
      case "$1" in
        --email) EMAIL=$2 ;; --proxy-key-file) KEY=$2 ;; --peer-key-file) PEER=$2 ;; --tls-cert) CERT=$2 ;; --tls-key) TLSKEY=$2 ;; --board) BOARD=$2 ;;
        --front) FRONT=$2 ;; --back) BACK=$2 ;; --listen) LISTEN=$2 ;; --port) PORT=$2 ;; --origin) ORIGIN=$2 ;; --mcp-url) MCP=$2 ;; --github-app-slug) SLUG=$2; SLUGGED=1 ;; --github-app-dir) APPDIR=$2; SLUGGED=1 ;; --daily-model-usd) USD=$2; CAPPED=1 ;; --model-day-start) DAYSTART=$2; CAPPED=1 ;; --session-state) LETTER=$2; REPORT=1 ;;
      esac
      shift 2 ;;
    --node) NODE=1; shift ;;
    --home-jobs) HOMEJOBS=1; shift ;;
    --check) CHECK=1; shift ;;
    --agent) [ $# -ge 2 ] || die "$1 takes a value"; AGENTS+=("$2"); shift 2 ;;
    *) die "unknown option $1" ;;
  esac
done

# Every value goes into a file bash sources or a proxy reads, so each has one plain shape and nothing else gets through.
shape() { [[ $2 =~ $3 ]] || die "$1 is missing or has a character it may not: $4"; }
shape --email "$EMAIL" '^[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+$' "one address"
for pair in "--proxy-key-file:$KEY" "--tls-cert:$CERT" "--tls-key:$TLSKEY"; do
  shape "${pair%%:*}" "${pair#*:}" '^/[A-Za-z0-9._/-]+$' "an absolute path of letters, digits and . _ / -"
  [ -s "${pair#*:}" ] || die "${pair%%:*}: ${pair#*:} is missing or empty"
  [ -r "${pair#*:}" ] || die "${pair%%:*}: ${pair#*:} is not readable by this user"
done
# a key file another user owns cannot be re-moded from here, so it must already be closed to everyone else
for pair in "--proxy-key-file:$KEY" "--tls-key:$TLSKEY"; do
  f=${pair#*:}
  [ -O "$f" ] || (( (8#$(stat -Lc %a "$f") & 7) == 0 )) || die "${pair%%:*}: $f belongs to another user and everyone can use it: its owner has to close it to others (mode 640)"
done
if [ -n "$PEER" ]; then
  shape --peer-key-file "$PEER" '^/[A-Za-z0-9._/-]+$' "an absolute path of letters, digits and . _ / -"
  [ "$PEER" != "$KEY" ] || die "--peer-key-file and --proxy-key-file are the same file: the peer key would open everything"
  [ ! -e "$PEER" ] || [ -O "$PEER" ] || (( (8#$(stat -Lc %a "$PEER") & 7) == 0 )) || die "--peer-key-file: $PEER belongs to another user and everyone can use it: its owner has to close it to others (mode 640)"
fi
shape "the home directory" "$HOME" '^/[A-Za-z0-9._/-]+$' "letters, digits and . _ / -"
shape "the checkout path" "$ROOT" '^/[A-Za-z0-9._/-]+$' "letters, digits and . _ / -"
[ -z "$BOARD" ] || shape --board "$BOARD" '^[a-z0-9][a-z0-9-]{0,38}$' "lowercase letters, digits and dashes, 39 at most"
[ -n "$BOARD" ] || { [ -n "$FRONT" ] && [ -n "$BACK" ]; } || die "the two agents have no names: give --board NAME, or both --front and --back"
FRONT=${FRONT:-$BOARD-cos}; BACK=${BACK:-$BOARD-cos-back}
shape --front "$FRONT" '^[a-z0-9][a-z0-9-]{0,47}$' "lowercase letters, digits and dashes"
shape --back "$BACK" '^[a-z0-9][a-z0-9-]{0,47}$' "lowercase letters, digits and dashes"
[ "$FRONT" != "$BACK" ] || die "--front and --back are the same name"
shape --listen "$LISTEN" '^[A-Za-z0-9.:-]+$' "an address"
shape --port "$PORT" '^[0-9]{2,5}$' "a port number"
[ -z "$ORIGIN" ] || shape --origin "$ORIGIN" '^https://[A-Za-z0-9.-]+(:[0-9]+)?$' "https://host"
[ -z "$MCP" ] || shape --mcp-url "$MCP" '^https?://[A-Za-z0-9._~:/-]+$' "a plain http(s) address"
[ "$HOMEJOBS" = 0 ] || [ "$NODE" = 1 ] || die "--home-jobs is for a --node install"
for n in ${AGENTS[@]+"${AGENTS[@]}"}; do shape --agent "$n" '^[a-z0-9][a-z0-9-]{0,47}$' "lowercase letters, digits and dashes"; done
[ ${#AGENTS[@]} -eq 0 ] || { [ "$NODE" = 1 ] && [ -n "$MCP" ]; } || die "--agent is for a --node install with --mcp-url"
if [ "$SLUGGED" = 1 ]; then
  [ "$NODE" = 1 ] || die "--github-app-slug is for a --node install"
  shape --github-app-slug "$SLUG" '^[a-z0-9][a-z0-9-]{0,38}$' "lowercase letters, digits and dashes"
  shape --github-app-dir "$APPDIR" '^/[A-Za-z0-9._/-]+$' "an absolute path of letters, digits and . _ / -"
fi
if [ "$CAPPED" = 1 ]; then
  if [ "$USD" = off ]; then
    [ -z "$DAYSTART" ] || die "--daily-model-usd off takes no --model-day-start"
  else
    shape --daily-model-usd "$USD" '^([1-9][0-9]{0,5}(\.[0-9]{1,2})?|0\.([1-9][0-9]?|0[1-9]))$' "US dollars above 0, such as 40 or 12.50, or off"
    shape --model-day-start "$DAYSTART" '^([01][0-9]|2[0-3]):[0-5][0-9][+-](0[0-9]|1[0-4]):[0-5][0-9]$' "when the day begins, a time and its offset from UTC, such as 00:00+09:00"
  fi
fi
if [ "$REPORT" = 1 ]; then
  shape --session-state "$LETTER" '^[a-z0-9]{1,16}$' "lowercase letters and digits, 16 at most"
  # without placed keys the heartbeat ignores the setting and posts its fuller reports instead
  [ -n "$MCP" ] || die "--session-state reports with a placed agent key: give --mcp-url too"
fi
if [ "$NODE" = 1 ]; then
  [ -z "$MCP" ] || [ ${#AGENTS[@]} -gt 0 ] || die "--mcp-url on a --node install needs --agent NAME for each session whose key is placed here"
  # the unit files name %h/salamander and are linked as they are; a session also keeps its paths when it moves to the other machine
  [ "$ROOT" = "$HOME/salamander" ] || die "a --node install runs from $HOME/salamander, not $ROOT"
fi

missing=()
for dep in tmux python3 git claude uv ttyd caddy; do command -v "$dep" >/dev/null || missing+=("$dep"); done
[ ${#missing[@]} -eq 0 ] || die "missing programs: ${missing[*]}"
APP="$APPDIR/app.json"
TOKENS="$APPDIR/github-tokens.json"
if [ "$SLUGGED" = 1 ]; then
  STACKSHOT=$(command -v stackshot) || STACKSHOT="$HOME/stackshot/bin/stackshot"   # its install puts nothing on PATH
  [ -x "$STACKSHOT" ] || die "missing programs: stackshot (on PATH, or a checkout at $HOME/stackshot)"
  shape "the path of stackshot" "$STACKSHOT" '^/[A-Za-z0-9._/-]+$' "an absolute path of letters, digits and . _ / -"
  # an app.json of this install holds these two fields; anything else in it may be a private key, and is not overwritten
  if [ -e "$APP" ] || [ -L "$APP" ]; then
    python3 -I -c 'import json,sys; sys.exit(not set(json.load(open(sys.argv[1]))) <= {"tokens_file","slug"})' "$APP" 2>/dev/null \
      || die "$APP holds more than tokens_file and slug (a private key?), or cannot be read: left untouched"
  fi
fi
if [ "$NODE" = 1 ]; then KEYED=(${AGENTS[@]+"${AGENTS[@]}"}); else KEYED=("$FRONT" "$BACK"); fi
SYSTEMCTL=${SALA_JOB_SYSTEMCTL:-systemctl}
CONF=${XDG_CONFIG_HOME:-$HOME/.config}
CFG="$HOME/.config/salamander/config"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/salamander"
UNITS="$CONF/systemd/user"
# The jobs that must run on one machine only: what is enabled there; each starts the service of the same name.
HOME_UNITS=(sala-bg-agents.timer release-daily.timer sala-timings-refresh.timer sala-pr-watcher-cleanup.timer sala-unit-gaps.path)

if [ "$NODE" = 1 ] && [ "$HOMEJOBS" = 0 ]; then
  for f in "$CONF"/mergequeue/*.toml; do
    if [ -f "$f" ] && grep -Eq "^[[:space:]]*mode[[:space:]]*=[[:space:]]*[\"']on[\"']" "$f"; then
      die "$f turns the merge queue on: it merges from one machine only, so turn it off here or give this run --home-jobs"
    fi
  done
fi

if [ "$REPORT" = 1 ]; then
  # an older heartbeat does not know the setting and would post its fuller reports on the timer this turns on.
  # update.sh names the commit it would move to in SALA_MEMBER_REV: its --check reads that commit's heartbeat, not this checkout's.
  if [ "$CHECK" = 1 ] && [ -n "${SALA_MEMBER_REV:-}" ]; then beat=$(git -C "$ROOT" show "$SALA_MEMBER_REV:lib/heartbeat.sh") || beat=""
  else beat=$(cat "$ROOT/lib/heartbeat.sh"); fi
  grep -q SALA_SESSION_STATE <<<"$beat" || die "--session-state: the heartbeat of this checkout has no session report: update the checkout"
  # the client the timer's run will find: from the config file, not from this shell
  client=$(env -u SALA_STACKSHOT_CLIENT -u SALA_STACKSHOT_DIR bash -c '[ ! -r "$1" ] || . "$1" >/dev/null 2>&1; . "$2"
    c=${SALA_STACKSHOT_CLIENT:-}; [ -n "$c" ] || stackshot_prog_r c "${SALA_STACKSHOT_DIR-$HOME/stackshot}" client; echo "$c"' _ "$CFG" "$ROOT/lib/stackshot-path.sh") || client=""
  grep -qF '"session-state"' "$client" 2>/dev/null || die "--session-state: stackshot's client.py (${client:-none found}) has no session-state verb: update stackshot"
fi

# The install trusts a node's work folder for Claude Code by its resolved path: a link there would hand that trust to its target.
W="$HOME/sala-work"
if [ "$NODE" = 1 ] && { [ -L "$W" ] || { [ -e "$W" ] && [ ! -O "$W" ]; }; }; then
  die "$W is a symlink or belongs to another user, and the install would trust it for Claude Code: move it away and run this again"
fi

# Every systemctl --user below needs this user's manager, which a fresh account does not have until linger is on.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
me=$(id -un)
# --check turns nothing on: it asks polkit whether this user may turn its own linger on.
linger() {
  if [ "$CHECK" = 0 ]; then loginctl enable-linger "$me"; else pkcheck --action-id org.freedesktop.login1.set-self-linger --process $$; fi
}
[ "$(loginctl show-user "$me" -p Linger --value 2>/dev/null)" = yes ] || linger >/dev/null 2>&1 \
  || die "linger could not be enabled: have an administrator run: sudo loginctl enable-linger $me"
if [ "$CHECK" = 0 ]; then
  waited=0
  until "$SYSTEMCTL" --user show-environment >/dev/null 2>&1; do
    [ $((waited += 1)) -le 30 ] || die "no user service manager after 30 s: have an administrator run: sudo systemctl start user@$(id -u).service"
    sleep 1
  done
fi

# The home's release and timings jobs run unattended with gh, push to origin and read the owner's deny list (lib/release-daily.sh).
# They are user units, so the checks run as one, with the PATH those units name: nothing only this shell has counts.
if [ "$HOMEJOBS" = 1 ]; then
  rc=0
  systemd-run --user --wait --pipe --collect --quiet -- /usr/bin/env "PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" \
    bash "$HERE/unit-check.sh" "$ROOT" </dev/null >/dev/null 2>&1 || rc=$?
  case $rc in
    0) ;;
    10) die "--home-jobs: gh is not installed or not signed in for the units, and the release and timings jobs use it" ;;
    11) die "--home-jobs: no push access to origin from $ROOT without asking, and the release and timings jobs need it" ;;
    12) die "--home-jobs: no deny list: the release job needs one regular expression per line in $CONF/salamander/clean-text-deny" ;;
    13) die "--home-jobs: the units' environment holds GH_TOKEN, GITHUB_TOKEN or GH_ENTERPRISE_TOKEN, and the release job refuses to run with one" ;;
    *) die "--home-jobs: the checks did not run as a user unit (systemd-run ended $rc), and the release and timings jobs are user units" ;;
  esac
fi
[ "$CHECK" = 0 ] || exit 0

# The session report's timer. Its drop-in marks that the option was on, and whether the timer was enabled before that.
# Turned off here, before any setting goes: a failure below must not leave the timer posting the fuller reports.
DROPIN="$UNITS/sala-heartbeat.timer.d/session-state.conf"
if [ "$REPORT" = 0 ] && [ -e "$DROPIN" ]; then
  grep -q '^# enabled before' "$DROPIN" || "$SYSTEMCTL" --user disable --now sala-heartbeat.timer
  rm -f "$DROPIN"
fi

# The home is the other machine: stop here what an earlier run started, before anything below can fail and leave both running the jobs.
if [ "$NODE" = 1 ] && [ "$HOMEJOBS" = 0 ]; then
  # Stopped first: disable removes a linked unit's file, and a timer still running then fails ("Unit to trigger vanished");
  # no --now, which after that removal fails with "not loaded".
  for u in "${HOME_UNITS[@]}"; do
    [ ! -e "$UNITS/$u" ] || { "$SYSTEMCTL" --user stop "$u"; "$SYSTEMCTL" --user disable "$u"; }
    "$SYSTEMCTL" --user reset-failed "$u" 2>/dev/null || true   # also what an earlier run left failed
  done
fi

# a file another user owns (the VM's maker placed it, readable by this user's group) cannot be re-moded from here
for f in "$KEY" "$TLSKEY" ${PEER:+"$PEER"}; do [ ! -O "$f" ] || chmod 600 "$f"; done
"$ROOT/install.sh" --web >/dev/null

# The member block: replaced whole on a second run; lines outside it stay.
tmp="$CFG.new"
sed '/^# >>> member install >>>$/,/^# <<< member install <<<$/d' "$CFG" >"$tmp"
{
  echo "# >>> member install >>>"
  if [ "$NODE" = 1 ] && [ "$HOMEJOBS" = 0 ]; then
    echo "SALA_CHAT_SESSION="   # the chat session and its record are on the machine with the home jobs
    echo "SALA_UNIT_GAPS=off"
    echo "SALA_OP_SHELL_THROWAWAY=on"   # its one session cannot end its own throwaways' rows, and whoever comes in over ssh has no pane
  else
    echo "SALA_CHAT_SESSION=$FRONT"
  fi
  echo "SALA_OWNER_EMAILS=$EMAIL"
  echo "SALA_OWNER_IDENTITY_HEADER=X-Auth-Request-Email"
  echo "SALA_TRUSTED_PROXY_KEY_FILE=$KEY"
  echo "SALA_INBOX_MODE=server"   # stackshot's server is another machine: this VM's inbox folders are nobody's
  [ -z "$PEER" ] || echo "SALA_PEER_KEY_FILE=$PEER"
  [ "$NODE" = 1 ] || echo "SALA_BACK_CWD=$HOME/cos/back"
  [ "$NODE" = 0 ] || echo "SALA_SPAWN_CWD=$HOME/sala-work"
  [ "$NODE" = 1 ] || echo "SALA_MEMBER_AGENTS=\"$FRONT $BACK\""   # `spawn` takes these two from the board's own record
  [ -z "$ORIGIN" ] || echo "SALA_APP_ORIGINS=$ORIGIN"
  if [ -n "$MCP" ]; then
    # these sessions' stackshot keys are placed in $STATE/agent-keys/<name>.key by whoever makes the VM; nothing is issued from here
    echo "SALA_AGENT_KEY_PLACED=on"
    echo "SALA_AGENT_KEY_MCP_URL=$MCP"
    echo "SALA_AGENT_KEY_PANES=\"${KEYED[*]}\""
  fi
  if [ "$REPORT" = 1 ]; then
    echo "SALA_SESSION_STATE=on"
    echo "SALA_HEARTBEAT_STATE_DIR=$STATE/fleet"
    echo "SALA_HEARTBEAT_LETTER=$LETTER"
    echo "SALA_HEARTBEAT_GIT=off"
  fi
  echo "# <<< member install <<<"
} >>"$tmp"
mv "$tmp" "$CFG"

# A node's sessions start with nobody at the keyboard: Claude Code's first-run questions are answered ahead, and the folder spawn starts
# in is trusted. Never $HOME: Claude Code keeps that trust for one session only, and it would cover everything under it.
if [ "$NODE" = 1 ]; then
  mkdir -p "$HOME/sala-work"
  python3 -I "$HERE/settings.py" --first-run "$HOME/.claude.json" "$HOME/sala-work"
fi

if [ -n "$MCP" ]; then
  mkdir -p "$STATE/agent-keys"; chmod 700 "$STATE/agent-keys"
  for n in "${KEYED[@]}"; do
    if [ -s "$STATE/agent-keys/$n.key" ]; then chmod 600 "$STATE/agent-keys/$n.key"
    else echo "member install: ⚠ no key for $n yet: place it at $STATE/agent-keys/$n.key (mode 600)"; fi
  done
fi

# The old file goes first: ../../install.sh links some units into the checkout, and writing through a link would empty the tracked file.
render() { rm -f "$2"; sed -e "s|@FRONT@|$FRONT|g" -e "s|@BACK@|$BACK|g" -e "s|@HOME@|$HOME|g" -e "s|@CONF@|$CONF|g" -e "s|@ROOT@|$ROOT|g" -e "s|@CERT@|$CERT|g" \
  -e "s|@TLSKEY@|$TLSKEY|g" -e "s|@LISTEN@|$LISTEN|g" -e "s|@PORT@|$PORT|g" -e "s|@STACKSHOT@|$STACKSHOT|g" -e "s|@TOKENS@|$TOKENS|g" -e "s|%h/salamander|$ROOT|g" "$1" >"$2"; }
link() { local u; for u in "$@"; do ln -sfn "$ROOT/systemd/$u" "$UNITS/$u"; done; }   # linked: a pulled checkout is the unit's new text
mkdir -p "$CONF/sala-member" "$UNITS"
STOP=()
if [ "$USD" = off ]; then STOP=(off); elif [ "$CAPPED" = 1 ]; then STOP=("$USD" "$DAYSTART" "$HERE/spend-stop.py"); fi
python3 -I "$HERE/settings.py" "$HOME/.claude/settings.json" ${STOP[@]+"${STOP[@]}"}
render "$HERE/Caddyfile" "$CONF/sala-member/Caddyfile"
[ -n "$PEER" ] || sed -i '/# >>> peer >>>/,/# <<< peer <<</d' "$CONF/sala-member/Caddyfile"
render "$HERE/systemd/sala-member-proxy.service" "$UNITS/sala-member-proxy.service"
ENABLE=(sala-web.socket sala-web.service sala-web-ttyd.service sala-member-proxy.service sala-watch.timer)
if [ "$NODE" = 1 ]; then
  link sala-watch.service sala-watch.timer sala-job-failed@.service sala-follow.service
  ENABLE+=(sala-follow.service)
  # the server a moved or revived session needs, under the unit name `sala watch` starts; a unit already written here stays
  if [ -L "$UNITS/tmux.service" ] || [ ! -e "$UNITS/tmux.service" ]; then
    ln -sfn "$HERE/systemd/tmux.service" "$UNITS/tmux.service"; ENABLE+=(tmux.service)
  fi
  # after a restart the sessions come back by themselves; enabled only, never started by an install
  ln -sfn "$HERE/systemd/sala-restore.service" "$UNITS/sala-restore.service"
  # no update timer: the two machines run one commit, so neither moves on its own
  [ ! -e "$UNITS/sala-member-update.timer" ] || "$SYSTEMCTL" --user disable --now sala-member-update.timer
  if [ "$HOMEJOBS" = 1 ]; then
    for u in "${HOME_UNITS[@]}"; do link "$u" "${u%.*}.service"; done
    ENABLE+=("${HOME_UNITS[@]}")
  fi
  if [ "$SLUGGED" = 1 ]; then
    [ -d "$APPDIR" ] || { mkdir -p "$APPDIR"; chmod 700 "$APPDIR"; }
    printf '{"tokens_file":"%s","slug":"%s"}\n' "$TOKENS" "$SLUG" >"$APP.new"
    chmod 600 "$APP.new"; mv "$APP.new" "$APP"
    for u in sala-github-tokens.service sala-github-tokens.timer; do render "$HERE/systemd/$u" "$UNITS/$u"; done
    ENABLE+=(sala-github-tokens.timer)
  fi
else
  mkdir -p "$HOME/cos/front" "$HOME/cos/back"
  render "$HERE/roles/cos-front.md" "$HOME/cos/front/CLAUDE.md"
  render "$HERE/roles/cos-back.md" "$HOME/cos/back/CLAUDE.md"
  for u in sala-member-update.service sala-member-update.timer; do render "$HERE/systemd/$u" "$UNITS/$u"; done
  for u in sala-watch.service sala-watch.timer sala-job-failed@.service; do render "$ROOT/systemd/$u" "$UNITS/$u"; done   # this checkout in place of %h/salamander
  ENABLE+=(sala-member-update.timer)
fi
if [ "$REPORT" = 1 ]; then
  for u in sala-heartbeat.service sala-heartbeat.timer; do
    if [ "$NODE" = 1 ]; then link "$u"; else render "$ROOT/systemd/$u" "$UNITS/$u"; fi
  done
  mark=""
  if [ -e "$DROPIN" ]; then mark=$(grep '^# enabled before' "$DROPIN" || true)
  elif "$SYSTEMCTL" --user is-enabled --quiet sala-heartbeat.timer; then mark="# enabled before --session-state: turning it off leaves the timer on"; fi
  mkdir -p "${DROPIN%/*}"; printf '%s\n[Timer]\nOnUnitActiveSec=1min\n' "$mark" >"$DROPIN"
  ENABLE+=(sala-heartbeat.timer)
fi
printf '%s\n' "${ARGS[@]}" >"$CONF/sala-member/install-args"   # update.sh runs this file again with them

(cd "$ROOT/web" && uv sync --frozen --no-dev --quiet)
"$SYSTEMCTL" --user daemon-reload
"$SYSTEMCTL" --user enable --now "${ENABLE[@]}"
[ "$NODE" = 0 ] || "$SYSTEMCTL" --user enable sala-restore.service
"$SYSTEMCTL" --user restart sala-web.service sala-member-proxy.service
# A proxy that cannot start restarts every 5 s, which `systemctl --user --failed` never lists: watch it for longer than one restart.
proxy() { "$SYSTEMCTL" --user show -p "$1" --value sala-member-proxy.service; }
restarts=$(proxy NRestarts)
for _ in 1 2 3 4 5 6 7 8; do
  sleep 1
  [ "$(proxy ActiveState)" = active ] && [ "$(proxy NRestarts)" = "$restarts" ] || {
    journalctl --user -u sala-member-proxy.service -n 20 -o cat --no-pager >&2 || true
    die "sala-member-proxy.service did not stay up, so nothing answers on https://$LISTEN:$PORT (journalctl --user -u sala-member-proxy.service)"
  }
done
git -C "$ROOT" rev-parse HEAD >"$CONF/sala-member/installed" 2>/dev/null || true   # update.sh: the commit a whole install ran on
what="roles in $HOME/cos"
[ "$NODE" = 0 ] || what="a node without the home jobs"
[ "$HOMEJOBS" = 0 ] || what="a node with the home jobs"
echo "member install: done. sala answers on https://$LISTEN:$PORT to $EMAIL behind the proxy key; $what."
