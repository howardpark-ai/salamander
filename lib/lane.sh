# lib/lane.sh — which account or key each pane's claude runs on: the lanes (Tue Oct 13th 2026; common.sh, "lanes").
#
#   salamander lane [--full]                                        the table: the default lane, the lane fields, then each session that differs from the default or
#                                                                   has something to say — the lane recorded for it and the one its claude runs on now; a session whose recorded
#                                                                   lane is empty or the default, that runs on the default, with no note and no home, is counted in one line, not listed
#                                                                   (--full lists every session). The default is read at print time, so a move of the default folds or unfolds rows.
#   salamander lane check                                          names each lane variable a user settings.json sets in its env block: it would override the
#                                                                   launch line's (exit 1 when one does)
#   salamander lane --list | --json                                 the lane fields alone: per lane its provider, client, org,
#                                                                   billing, plan, account, credential, region and status — aligned, or as JSON
#   salamander lane <lane> <session>… [--dry-run]                      record the lane for those sessions, then relaunch them on it (resumed,
#                                                                   same conversation); one already running on it is left alone
#   salamander lane <lane> --all      [--dry-run]                      every session sala relaunches, and the default for new ones: one recycle
#                                                                   (a PINNED session is skipped and listed: "skipped (pinned to <lane>): <session>")
#   salamander lane default <lane>    [--dry-run]                      the default alone: sessions without a lane of their own take it at their
#                                                                   next relaunch; nothing relaunched now
#   salamander lane pin <session> <lane> | unpin <session> | pins  THE PINNED SESSIONS (common.sh): a pinned session is held out of every bulk move — --all,
#                                                                   the default's change, the fallback, the back agents' rule — and listed as skipped in each one's output, dry runs
#                                                                   too; only a move that names it (`lane <lane> <session>`) moves it, saying "pinned to <lane>, moving as asked"
#   salamander lane dormant <lane> [--reason TEXT] [--dry-run] [--no-fallback]   THE DORMANT RECORD: mark a lane dormant by hand (nothing can run on it for
#                                                                   now); the record is common.sh's, the watch keeps it. Held until `lane active`. With the lane fallback on
#                                                                   (SALA_LANE_FALLBACK_AUTO) the sessions on it are also queued onto its fallback (below); --no-fallback records only
#   salamander lane fallback <lane> [--dry-run]                     THE LANE FALLBACK: move everything on a DORMANT lane — its sessions, the default if it was the default, and the jobs from then on — to the lane SALA_LANE_FALLBACK names for it,
#                                                                   when that lane is active and ready; --dry-run prints the moves. Exit 4: no usable fallback. For a lane held by a monthly usage
#                                                                   cap a pane that is mid-turn has its claude stopped by its pid at the relaunch (no Escape)
#                                                                   A pane whose claude is still running SALA_EXIT_WAIT s after its /exit is ended by its pid (end_stuck_claude, common.sh) and the session
#                                                                   resumed on the fallback; --dry-run says "will end a stuck process"
#   salamander lane active <lane>   [--dry-run]                     mark it active again (the only way back for the API lane, api and sdk)
#   salamander lane --migrate         [--dry-run]                   THE RENAME'S MIGRATION: rewrite the old name of a renamed lane (awsplatform → aws-platform) in lanes.tsv,
#                                                                   lane-default, lane-state.tsv and the session registry, once (idempotent, atomic, a backup beside each file;
#                                                                   common.sh lane_migrate). Nothing needs it to work: every reader reads the old name as the new one
#   salamander lane <lane> <session>… --rescue                      the switch, with a stale background-task row not holding the pane
#                                                                   (lib/revive.sh, THE RESCUE: the pane flag)
#
# Lanes: subscription-1 (displayed Ultra; the old word max still works: the login in ~/.claude with nothing on the launch line, or its token file, lane_env_prefix), api (the key, read by the pane's own shell from
# SALA_LANE_API_KEY_FILE), subscription-2 (displayed Team; the old word team still works: a second login, in its own CLAUDE_CONFIG_DIR), sdk (an alias of api with client
# claude-agent-sdk: the same key through the Agent SDK, the pane runs `salamander sdk-pane` instead of
# `claude`, while the API credit lasts: the shared record, lib/api_credit.py), bedrock (Claude on Amazon Bedrock through the AWS profile SALA_LANE_BEDROCK_PROFILE; its
# env on the pane's launch line only, no secret in it; as api, no Remote Control and --mcp-config instead of the claude.ai
# connectors), aws-platform (Claude Platform on AWS, the Anthropic-operated API signed with the same kind of AWS profile,
# SALA_LANE_AWSPLATFORM_PROFILE, and a workspace id; `env -u` first for the variables that would change its routing; as bedrock, no
# Remote Control and --mcp-config).
# The lane fields (common.sh, "THE LANE FIELDS") are what --list and --json print. A switch is a relaunch — the CLI
# picks its auth when it starts — and never a re-auth: the login in ~/.claude is untouched by a per-process key, and a
# config directory keeps its own. This replaces the hand-made ~/api-session/lane-relaunch.sh (`sala lane api <session>`)
# and a script that moved a session to the team lane (`sala lane subscription-2 <session>`; `team` is read as its old word).
#
# HOW IT RELAUNCHES — through the machinery every relaunch uses, with that machinery's guards (a busy pane deferred and
# retried, SALA_NO_RELAUNCH left alone, the invoking pane last, one driver at a time), nothing of its own:
#   --all        `recycle --force`: the detached driver — the sweep of every other pane, then the invoking pane by the
#                self-worker once it is idle; the freeze, the set and its posts, the post-recycle hook. A relaunch of every
#                pane IS a recycle, so the board hears of it as one.
#   <session>…   `revive --force --only A --only B`: the direct sweep of just those panes (its retry worker for the transient
#                skips, the deferred list for background work), then `revive --self` when the invoking pane is among them —
#                whoever runs this goes last. No post-recycle hook: the board is not told a recycle happened.
# THE RECORD COMES FIRST: the lane goes into lanes.tsv (and, with --all, lane-default) under the recycle lock, before any
# pane is touched, so the relaunch that follows and every later one (a recycle, the boot hook, a retry worker, watch's
# deferred relaunch, restore) launch on it. A relaunch that cannot start now leaves the record in place and says so.
# A lane whose prerequisites are missing is refused before anything is recorded (lane_check): forty panes relaunched onto
# it would sit at a login screen or die at their shells. --dry-run prints what would be recorded and relaunched, and the
# NAMES of the variables the lane puts on the launch line — never a value: the key is read by the pane's shell from its
# file when the line runs, and is in that claude's environment and nowhere else.
# THE DORMANT RECORD (common.sh): a lane with nothing to run on — the Team seat gone, the subscription-1 login no longer on its plan, the API
# credit used up — is dormant, with its reason and since. A switch (`lane <lane> <session>…`, `--all`) and `lane default <lane>`
# REFUSE to move onto a dormant lane, with a plain message; the table shows it with its reason and since; sessions already on
# it stay put (nothing relaunches them). `lane dormant` / `lane active` set it by hand and write only the record (no relaunch, so no
# queue: --dry-run says what would be written and writes nothing).
# THE LANE FALLBACK (Sat Oct 31st 2026; common.sh, "THE AUTOMATIC LANE FALLBACK"): a dead lane has an automatic mechanism that moves
# its sessions to a fallback live one, and they stay there. When a lane goes dormant (the watch's detection,
# or `lane dormant` by hand) the move is QUEUED, as every fleet operation is — `sala op lane fallback <lane> --from sala-watch --words
# "<the standing words>"` — and runs in a transient sala-op unit under the recycle lock, with ONE Slack post for the batch (the lane, the fallback,
# each session, each model change, the default). `lane fallback` itself does the move: every session whose running lane is the dead
# one (recorded on it, or on "(default)" while the default is that lane) is recorded on the fallback — its home (the lane it left)
# in lane-home.tsv — and relaunched through the ordinary switch (`lane <fallback> <session>…`: a busy pane is deferred to the retry
# worker and relaunched when idle, never interrupted — except on a lane held by a monthly usage cap, where a pane mid-turn is a retry loop that never goes idle: its claude is stopped by its pid at the relaunch, revive.sh lane_cut); a Fable
# session moving onto bedrock is recorded on Opus (models.tsv) in the same move; the default lane follows. "Stay": nothing moves a
# session back when the lane is active again; `salamander lane <home> <session>` does and clears its home. A job (`lane exec`) whose
# lane is dormant runs on the fallback for as long as it is, with one line on stderr. One hop; no usable fallback → nothing moves
# (exit 4) and the reason is one alert line.
# THE BACK AGENTS' LANE RULE (common.sh; off unless SALA_BACK_LANE_RULE=on): the watch moves the background agents off the home lane near its
# weekly limit and home when it resets, by queueing the ordinary `sala op lane <lane> <session>… --from sala-watch` (the switch below); a
# back agent spawned meanwhile launches on the rule's lane; at a second, higher threshold (SALA_BACK_LANE_FRONT_THRESHOLD, default 95) the front agents move onto that lane too, a Fable one with the model change `lane fallback` makes (docs/lanes.md, *The front step*); a step never picks a dormant lane: its fallback takes the agents (or nobody moves). `salamander watch --back-lanes --dry-run` shows a pass. It is not a `lane` verb.

# the short help (`lane --help`): the table, the fields, the three ways to move sessions, and the names of the rest; `lane --help --full` is usage
usage_short() {
    echo "usage: salamander lane [--full]                                  the table (default lane; the lane fields; each session that differs from the default or has something to say)"
    echo "       salamander lane --list | --json                           the lane fields alone"
    echo "       salamander lane <lane> <session>… [--dry-run] [--rescue]   record + relaunch those sessions on the lane"
    echo "       salamander lane <lane> --all      [--dry-run]              every session and the default: one recycle --force"
    echo "       salamander lane default <lane>    [--dry-run]              the default alone"
    echo "  also: names, check, env, exec, pin, unpin, pins, dormant, active, fallback, --migrate"
    usage | awk '/^  lanes: / && !n++ {sub(/  \(.*/, ""); print}'   # the lanes a pick may take, the dormant ones apart, without the explanation
    echo "(sala lane --help --full: every form, the pins, the dormant record, the fallback, Fable, the rescue and the stuck-process end)"
}
# sub1_words → where subscription-1's claude signs in from, as its launch line stands now (lane_env_prefix): a token file, or
# the login in ~/.claude; and the folder it runs in
sub1_words() {
    local tf d; _lane_token_file_r tf subscription-1; d=$(lane_config_dir subscription-1)
    if [ -n "$tf" ]; then echo "the token file $tf, in ${d:-$HOME/.claude}"
    else echo "the login in $HOME/.claude (no token file at ${SALA_LANE_SUBSCRIPTION1_TOKEN_FILE:-(none: SALA_LANE_SUBSCRIPTION1_TOKEN_FILE is empty)})"; fi
}
usage() {
    echo "usage: salamander lane [--full]                                the table (default lane; the lane fields; each session that differs from the default or has something to say: recorded lane, running lane; --full: every session)"
    echo "       salamander lane --list | --json                           the lane fields alone: provider, client, org, billing, plan, account, credential, region, status"
    echo "       salamander lane check                                     the lane variables a user settings.json env block sets (names only; exit 1 when there is one)"
    echo "       salamander lane names [--json] [--write]                  each lane's code, display name and old words (one line each: code TAB display TAB aliases; --json for stackshot; --write keeps \$SALA_STATE_DIR/lane-names.json current)"
    echo "       salamander lane env <lane>                                the NAME=value lines a session on the lane gets, bar the pane-only cache switch (no secret), for a job; subscription-1 sets none: nothing is printed"
    echo "       salamander lane exec <lane> -- COMMAND [ARG…]             run COMMAND on the lane (a unit's ExecStart): the lane's environment; every other lane's variables are unset, subscription-1 too (never blanked)"
    echo "       salamander lane <lane> <session>… [--dry-run] [--rescue]   record + relaunch those sessions on the lane (one already on it: left alone)"
    echo "       salamander lane <lane> --all      [--dry-run]   every session and the default: one recycle --force (a pinned session is skipped and listed)"
    echo "       salamander lane default <lane>    [--dry-run]   the default alone (applied at each session's next relaunch; a pinned session keeps its pin's lane and is listed)"
    echo "       salamander lane pin <session> <lane>   hold a session out of every bulk lane move (--all, default, fallback, the back agents' rule); a move that names it still moves it"
    echo "       salamander lane unpin <session>        take the pin off (bulk moves take the session again)"
    echo "       salamander lane pins                   the pinned sessions and the lane each is held on (the list: \$SALA_LANE_PINS, a TSV: session TAB lane)"
    echo "       salamander lane dormant <lane> [--reason TEXT] [--dry-run] [--no-fallback]   mark a lane dormant by hand (nothing is moved onto it); its sessions, default and jobs are queued onto its fallback unless --no-fallback or SALA_LANE_FALLBACK_AUTO=off (the watch also marks a lane dormant itself, until the regain time, for a monthly usage cap)"
    echo "       salamander lane fallback <lane>   [--dry-run]                  move the sessions, the default and (from then on) the jobs of a DORMANT lane to its fallback ($SALA_LANE_FALLBACK); a pinned session stays and is listed; --dry-run prints the moves; exit 4: no usable fallback"
    echo "       salamander lane active <lane>     [--dry-run]                  mark a lane active again (the only way back for api and sdk)"
    echo "       salamander lane --migrate         [--dry-run]                  rewrite the old name of a renamed lane (awsplatform → aws-platform) in sala's files, once (backups kept)"
    echo "  a move (<lane> <session>…, --all, default) does not start when the new lane lacks a connector (claude mcp list) the current one has, or either list cannot be read (--skip-connector-check, given last: move anyway); off a lane that is out of use it only warns; --dry-run says the same (SALA_LANE_CONNECTOR_CHECK=off: no check)"
    echo "  Fable runs only on the Ultra lane (${SALA_FABLE_LANES%% *}): a session on Fable moved to any other lane (a switch, --all, or the default it follows) is put on $SALA_FALLBACK_FABLE_MODEL first; the dry run says so"
    echo "  the background agents' lane rule (SALA_BACK_LANE_RULE=on, the front agents too at SALA_BACK_LANE_FRONT_THRESHOLD) moves them by this switch; a dormant target lane is replaced by its fallback; see: salamander watch --back-lanes --dry-run"
    echo "  lanes: $(lane_choices)$(d=$(for l in $SALA_LANES_KNOWN; do lane_dormant "$l" && echo "$l"; done | paste -sd' ' -); [ -n "$d" ] && echo "; dormant: $d")  (subscription-1, shown as $(lane_label subscription-1): $(sub1_words) · api: the key file · subscription-2, shown as $(lane_label subscription-2): a second login in its own config directory · sdk: api's key through the Agent SDK (client claude-agent-sdk), while the key has credit (a refusal switches it off for 6 hours; the pane then goes to the lane fallback's pick for sdk, bedrock by default) · bedrock: Claude on Amazon Bedrock through the AWS profile ${SALA_LANE_BEDROCK_PROFILE:-(none named: SALA_LANE_BEDROCK_PROFILE)}$(lane_check bedrock >/dev/null 2>&1 || echo ", not set up yet") · aws-platform: Claude Platform on AWS through the AWS profile ${SALA_LANE_AWSPLATFORM_PROFILE:-(none named: SALA_LANE_AWSPLATFORM_PROFILE)} and a workspace id$(lane_check aws-platform >/dev/null 2>&1 || echo ", not set up yet"))"
    echo "  --rescue on a switch: a stale background-task row (the exit dialog, the Stop hook's record, the mod) no longer holds a pane with no child process under its claude"
    echo "  a pane whose claude is still running after the /exit wait (SALA_EXIT_WAIT) is ended by its pid, SIGTERM then SIGKILL (SALA_EXIT_END=0: never), and its session resumed on the new lane; the dry run says \"will end a stuck process\""
}

# THE LANE FOR A JOB: `lane env <lane>` and `lane exec <lane> -- CMD…` hand a scheduled job the environment a session on the lane
# gets (common.sh lane_job_env, the same fields as lane_env_prefix), so a unit never pastes a profile, region or model id. Read-only: they
# record nothing, relaunch nothing and take no lock. `exec` starts CMD without the variables that would pick another provider or login
# or belong to another lane (lane_job_unset: unset, never blanked, for subscription-1 too), then with the lane's own, and fails, running nothing,
# where the lane is not ready; no value of a secret passes here. `env subscription-1` prints nothing (stdout stays machine-readable); a terminal gets one stderr line.
# THE PINNED SESSIONS (common.sh): `lane pin <session> <lane>`, `lane unpin <session>`, `lane pins`. Only the list is written: no pane is touched,
# nothing is relaunched, so this is no fleet operation and takes no queue.
case "${1:-}" in
    pins) shift; [ $# -eq 0 ] || die "usage: salamander lane pins   (the pinned sessions and the lane each is held on; the file: $SALA_LANE_PINS)"
          pn=0; if [ -r "$SALA_LANE_PINS" ]; then
              while IFS=$'\t' read -r ps pl _ || [ -n "$ps" ]; do
                  case "$ps" in ''|'#'*) continue;; esac
                  _lane_norm_r pl "${pl//[$' \r']/}"; printf '%-30s %s\n' "$ps" "${pl:-?}"; pn=$((pn+1))
              done < "$SALA_LANE_PINS"
          fi
          [ "$pn" -gt 0 ] || echo "(no session is pinned: $SALA_LANE_PINS is absent or empty)"
          exit 0 ;;
    pin) shift; [ $# -eq 2 ] || die "usage: salamander lane pin <session> <lane>   (hold the session out of every bulk lane move; its lane is <lane>; one of: $SALA_LANES_KNOWN)"
         case "$1" in ''|-*|'#'*|*[[:space:]:]*) die "invalid session name '$1'";; esac
         lane_known "$2" || die "unknown lane '$2' (one of: $SALA_LANES_KNOWN)"
         lane_pin_set "$1" "$2" || die "could not write the pin list ($SALA_LANE_PINS)"
         echo "pinned: $1 to the $(lane_pin_of "$1") lane — skipped by every bulk lane move (lane <lane> --all, lane default, lane fallback, the back agents' rule); only a move that names it moves it. Undo: salamander lane unpin $1"
         exit 0 ;;
    unpin) shift; [ $# -eq 1 ] || die "usage: salamander lane unpin <session>"
           if ! lane_is_pinned "$1"; then echo "$1 is not pinned — nothing written"; exit 0; fi
           lane_pin_clear "$1" || die "could not write the pin list ($SALA_LANE_PINS)"
           echo "unpinned: $1 — bulk lane moves take it again"; exit 0 ;;
esac
case "${1:-}" in
    check) [ $# -eq 1 ] || die "usage: salamander lane check   (names each lane variable the user settings.json env block sets)"
           lane_settings_check; exit $? ;;
    names) shift; NJ=0; NW=0
           for a in "$@"; do case "$a" in --json) NJ=1;; --write) NW=1;; *) die "usage: salamander lane names [--json] [--write]   (each lane's code, display name and old words; --write also keeps $SALA_STATE_DIR/lane-names.json current)";; esac; done
           [ "$NW" = 0 ] || lane_names_write >/dev/null || die "lane names: cannot write $SALA_STATE_DIR/lane-names.json"
           if [ "$NJ" = 1 ]; then lane_names_json; else lane_names_text; fi; exit 0 ;;
    env) shift; [ $# -eq 1 ] || die "usage: salamander lane env <lane>   (prints NAME=value lines, one per variable the lane sets; no secret among them)"
         jw=$(lane_job_env "$1") || { printf '%s\n' "$jw"; exit 1; }
         if [ -n "$jw" ]; then printf '%s\n' "$jw"   # stdout stays the NAME=value lines alone; subscription-1 sets none, and says so on a terminal only
         elif [ -t 1 ]; then echo "lane env $1: this lane sets no variables (lane exec $1 unsets the other lanes' ones)" >&2; fi
         exit 0 ;;
    exec) shift; [ $# -ge 3 ] && [ "$2" = -- ] || die "usage: salamander lane exec <lane> -- COMMAND [ARG…]   (runs COMMAND with the lane's environment)"
          jl="$1"; shift 2
          # THE LANE FALLBACK for a job: resolved here, at run time, so no unit file changes — a job whose lane is dormant runs
          # on the lane's fallback for as long as it is (when that is active and ready), with one line in the unit's journal
          if [ "${SALA_LANE_FALLBACK_AUTO:-on}" != off ] && lane_dormant "$jl"; then
              if jfb=$(lane_fallback_pick "$jl"); then
                  echo "lane exec: the $(lane_label "$(lane_state_id "$jl")") lane is dormant ($(lane_dormant_since_words "$jl")): $(basename -- "$1") runs on its fallback, the $(lane_label "$jfb") lane" >&2; jl=$jfb
              else echo "lane exec: the $(lane_label "$(lane_state_id "$jl")") lane is dormant and has no usable fallback ($jfb): $(basename -- "$1") runs on it as it is" >&2; fi
          fi
          job_env_args "$jl" exec || { echo "lane exec $jl: $JOB_ENV_WHY" >&2; exit 1; }
          exec env ${JOB_ENV[@]+"${JOB_ENV[@]}"} "$@" ;;
esac

export SALA_FLAG_SRC=lane   # the flag a relaunch here raises: one pane or a named few, explicit (common.sh, flag_src)
DRY=0; ALL=0; LANE=""; SESS=(); MODE=show; args=(); RESCUE=0; LIST=0; JSON=0; REASON=""; HAVE_REASON=0; MIGRATE=0; NOFB=0; FULL=0; NOCC=0
while [ $# -gt 0 ]; do
    a="$1"; shift
    case "$a" in
        --dry-run) DRY=1 ;; --all) ALL=1 ;; --rescue) RESCUE=1 ;; --list) LIST=1 ;; --json) JSON=1 ;; --migrate) MIGRATE=1 ;; --no-fallback) NOFB=1 ;; --skip-connector-check) NOCC=1 ;; --full) FULL=1 ;;
        --reason) [ $# -gt 0 ] || die "--reason needs the words: salamander lane dormant <lane> --reason \"...\""; REASON="$1"; HAVE_REASON=1; shift ;;
        --reason=*) REASON="${a#--reason=}"; HAVE_REASON=1 ;;
        -h|--help) case "${1:-}" in --full) usage ;; "") usage_short ;; *) usage_short >&2; exit 2 ;; esac; exit 0 ;;
        -*) die "unknown option: $a (see: salamander lane --help)" ;;
        *) args+=("$a") ;;
    esac
done
set -- ${args[@]+"${args[@]}"}
if [ "$MIGRATE" = 1 ]; then   # the rename's migration (common.sh lane_migrate): takes nothing but --dry-run
    [ $# -eq 0 ] && [ "$ALL" = 0 ] && [ "$RESCUE" = 0 ] && [ "$LIST" = 0 ] && [ "$JSON" = 0 ] && [ "$HAVE_REASON" = 0 ] || die "--migrate takes only --dry-run: salamander lane --migrate [--dry-run]"
    lane_migrate $([ "$DRY" = 1 ] && echo --dry-run); exit $?
fi
if [ "$LIST" = 1 ] || [ "$JSON" = 1 ]; then   # the lane fields alone: read-only, takes nothing else
    [ $# -eq 0 ] && [ "$ALL" = 0 ] && [ "$RESCUE" = 0 ] && [ "$DRY" = 0 ] || die "--list and --json take nothing else: salamander lane --list [--json]"
fi
case "${1:-}" in
    '') [ "$ALL" = 0 ] || die "--all needs a lane: salamander lane <lane> --all"; [ "$RESCUE" = 0 ] || die "--rescue goes with a switch: salamander lane <lane> <session>… --rescue"; MODE=show
        if [ "$LIST" = 1 ] || [ "$JSON" = 1 ]; then MODE=list; fi ;;
    default) PINSK=(); MODE=default; LANE="${2:-}"; [ -n "$LANE" ] || die "usage: salamander lane default <lane>   (one of: $SALA_LANES_KNOWN)"
             [ $# -le 2 ] || die "lane default takes one lane, nothing else"; [ "$ALL" = 0 ] || die "lane default takes no --all"; [ "$RESCUE" = 0 ] || die "lane default takes no --rescue" ;;
    fallback) MODE=fallback; LANE="${2:-}"; [ -n "$LANE" ] || die "usage: salamander lane fallback <lane> [--dry-run]   (the dormant lane whose sessions, default and jobs move to its fallback; one of: $SALA_LANES_KNOWN)"
             [ $# -le 2 ] || die "lane fallback takes one lane, nothing else"
             [ "$ALL" = 0 ] && [ "$RESCUE" = 0 ] && [ "$HAVE_REASON" = 0 ] || die "lane fallback takes only --dry-run" ;;
    dormant|active) MODE=state; STATE_TO="$1"; LANE="${2:-}"; [ -n "$LANE" ] || die "usage: salamander lane $1 <lane>$([ "$1" = dormant ] && echo " [--reason TEXT]")   (one of: $SALA_LANES_KNOWN)"
             [ $# -le 2 ] || die "lane $1 takes one lane, nothing else"
             [ "$ALL" = 0 ] && [ "$RESCUE" = 0 ] || die "lane $1 takes only --dry-run$([ "$1" = dormant ] && echo " and --reason")"
             [ "$STATE_TO" = dormant ] || [ "$HAVE_REASON" = 0 ] || die "--reason belongs to lane dormant" ;;
    *) MODE=switch; LANE="$1"; shift; SESS=("$@") ;;
esac
[ "$HAVE_REASON" = 0 ] || [ "$MODE" = state ] || die "--reason belongs to lane dormant: salamander lane dormant <lane> --reason \"...\""
[ "$FULL" = 0 ] || [ "$MODE" = show ] || die "--full belongs to the table: salamander lane --full"
[ "$NOFB" = 0 ] || { [ "$MODE" = state ] && [ "$STATE_TO" = dormant ]; } || die "--no-fallback belongs to lane dormant: salamander lane dormant <lane> --no-fallback"
if [ "$RESCUE" = 1 ] && [ "$ALL" = 1 ]; then die "--rescue is for named sessions (salamander lane <lane> <session>… --rescue), never --all"; fi
if [ "$RESCUE" = 1 ] && [ "$MODE" = switch ] && [ "${#SESS[@]}" -eq 0 ]; then die "--rescue needs the sessions it is for: salamander lane <lane> <session>… --rescue"; fi

# lane_sessions → every session sala relaunches: the pane map's rows and the live claude panes, minus the Remote Control
# server's; sorted, once each (the sweep sees the same panes: a map row brings a shell pane back, a live claude is relaunched)
lane_sessions() {
    { [ -r "$SALA_SIDECAR" ] && cut -f1 "$SALA_SIDECAR"
      tmux list-panes -a -F '#{session_name}|#{pane_pid}' 2>/dev/null | while IFS='|' read -r s pp; do claude_pid_under "$pp" >/dev/null 2>&1 && echo "$s"; done
    } | awk -v rc="$SALA_RC_SESSION" -v sh="$SALA_SHELL_SESSION" 'NF && $0 != rc && $0 != sh && !seen[$0]++' | LC_ALL=C sort
}
session_cpid() { local pp; tmux has-session -t "=$1" 2>/dev/null || return 1; pp=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null); claude_pid_registered "${pp%%$'\n'*}"; }   # <session> → the claude in its first pane
# running_lane <session> → the lane its claude runs on (proc_lane): subscription-1 · api · subscription-2 · sdk · other (a config directory sala
# does not know) · ? (unreadable); "-" when no claude runs there (a shell pane, or no tmux session)
running_lane() { local c; c=$(session_cpid "$1") || { echo "-"; return; }; proc_lane "$c"; }
# ── the lane fields (common.sh "THE LANE FIELDS") ──────────────────
# lane_list_table → the rows of lane_fields_tsv under a header, columns aligned; an empty field is "-", billing carries its payment
lane_list_table() {
    { printf 'ID\tLABEL\tPROVIDER\tCLIENT\tORG\tPROJECT\tBILLING\tPAYMENT\tPLAN\tACCOUNT\tCREDENTIAL\tREGION\tSTATUS\n'; lane_fields_tsv; } | awk -F'\t' '
        NR > 1 && $8 != "" { $7 = $7 " (" $8 ")" }   # billing "usage (prepaid)"
        { k = 0; for (i = 1; i <= 13; i++) { if (i == 8) continue; k++; v = ($i == "" ? "-" : $i); cell[NR, k] = v; if (length(v) > w[k]) w[k] = length(v) } nc = k }
        END { for (r = 1; r <= NR; r++) { line = ""; for (k = 1; k <= nc; k++) line = line sprintf("%-" w[k] "s", cell[r, k]) (k < nc ? "  " : ""); sub(/ +$/, "", line); print line } }'
}
# lane_list_json → {"default", "lanes": [{id, label, provider, client, org, project, billing, payment, plan, account, credential, region, status}…], "aliases": {"sdk": …}}; an empty optional field is null
lane_list_json() {
    DEFAULT="$(lane_default)" FIELDS="$SALA_LANE_FIELDS" python3 -c '
import json, os, sys
names = os.environ["FIELDS"].split()
required = ("id", "label", "provider", "client", "org", "billing", "account", "status")
lanes = []
for line in sys.stdin.read().split("\n"):
    if not line: continue
    cells = line.split("\t")
    row = {n: (cells[i] if i < len(cells) and cells[i] != "" else None) for i, n in enumerate(names)}
    for n in required:
        if row[n] is None: row[n] = ""
    lanes.append(row)
doc = {"default": os.environ["DEFAULT"], "lanes": lanes,
       "aliases": {"sdk": {"lane": "api", "client": "claude-agent-sdk"}}}
json.dump(doc, sys.stdout, indent=2, ensure_ascii=False); print()' < <(lane_fields_tsv)
}
# lane_list_text → the aligned table, the alias line, then each line that breaks the spec (an override outside its list)
lane_list_text() {
    local l p
    lane_list_table
    echo "alias: sdk = api with client claude-agent-sdk (the key through the Agent SDK while it has credit)"
    for l in $SALA_LANES_DEFINED; do p=$(lane_fields_problems "$l"); [ -n "$p" ] && sed 's/^/⚠ /' <<< "$p"; done
    return 0
}
if [ "$MODE" = list ]; then
    if [ "$JSON" = 1 ]; then lane_list_json; else lane_list_text; fi
    exit 0
fi

# ── the table ─────────────────────────────────────────────────────────────────
if [ "$MODE" = show ]; then
    d=$(lane_default)
    dh=$(lane_home "(default)")
    echo "default lane: $d — new sessions, and every session without a lane of its own (salamander lane default <lane>)$([ -n "$dh" ] && [ "$dh" != "$d" ] && echo "; the lane fallback moved it off $dh (back: salamander lane default $dh)")"
    lane_list_text
    # the dormant record: each dormant lane, its reason and since, who set it and how many sessions are still on it
    if [ -r "$SALA_LANE_STATE" ]; then
        while IFS= read -r l; do
            [ -n "$l" ] || continue
            _lane_norm_r l "$l"   # a row written before a rename still says the old word
            echo "dormant: $(lane_dormant_words "$l") ($([ "$(lane_state_field "$l" 6)" = signal ] && echo "seen by sala's watch" || echo "set by hand"); $(plural "$(lane_sessions_on "$l" | grep -c .)" session) still on it$([ "$l" = api ] && echo "; back only with: salamander lane active api" || echo "; the watch looks again once a day$([ "$(lane_state_field "$l" 6)" = hand ] && echo ", but this one is held by hand: salamander lane active $l")"))"
        done < <(awk -F'\t' '$2=="dormant" {print $1}' "$SALA_LANE_STATE")
    fi
    ready=""; notready=()
    for l in $SALA_LANES_KNOWN; do
        if why=$(lane_check "$l"); then ready="$ready$l ready"; else ready="$ready$l not ready"; notready+=("$l: $why"); fi
        lane_dormant "$l" && ready="$ready (dormant)"; ready="$ready · "
    done
    echo "lanes: ${ready% · }"; for l in ${notready[@]+"${notready[@]}"}; do echo "  $l"; done
    rows=$( { lane_sessions; [ -r "$SALA_LANES" ] && cut -f1 "$SALA_LANES"; } | awk 'NF && !seen[$0]++' | LC_ALL=C sort)
    [ -n "$rows" ] || { echo "(no session: nothing in the pane map, no live claude pane, no lane recorded)"; exit 0; }
    T_S=(); T_REC=(); T_RUN=(); T_HM=(); T_NOTE=(); anyhome=0; anysleep=0; nplain=0   # nplain: sessions whose recorded lane is empty or the default, running on the default, with nothing to say: counted, not listed (--full lists them)   # buffered: the HOME column is there only while some session sits off its home
    while IFS= read -r s; do
        [ -n "$s" ] || continue
        rec=$(lane_row "$s"); eff=$(lane_for_session "$s"); run=$(running_lane "$s"); note=""   # eff: the row, else the default; an sdk row after its window → the lane fallback's pick for sdk
        if is_sleeping "$s"; then note="sleeping"; anysleep=1   # the sentence is said once, under the table
        elif no_relaunch "$s"; then note="$(no_relaunch_fix "$s" "managed outside sala (SALA_NO_RELAUNCH): sala never relaunches it")"
        elif ! tmux has-session -t "=$s" 2>/dev/null; then note="no tmux session (a restore brings it back on $eff)"
        elif [ "$run" = "?" ]; then note="its environment cannot be read"
        elif [ "$run" = "-" ]; then note="no claude running (a revive resumes it on $eff)"
        elif [ "$run" != "$eff" ]; then note="← runs on $run; a relaunch puts it on $eff (salamander lane $eff $s, or the next recycle)"
        fi
        lane_dormant "$eff" && note="${note:+$note; }the $(lane_label "$(lane_state_id "$eff")") lane is dormant ($(lane_dormant_since_words "$eff")): it stays where it is, moving it is your call"
        [ "$rec" = sdk ] && ! sdk_window_open && note="${note:+$note; }$(sdk_closed_why): an sdk row launches on $eff until then (the lane fallback's pick for sdk; salamander lane $eff $s clears the row)"
        [ -n "$rec" ] && ! lane_known "$rec" && note="${note:+$note; }⚠ the recorded lane '$rec' is not a lane: a relaunch uses the default, $eff; the row is left as it is (salamander lane <lane> $s replaces it)"
        pn=$(lane_pin_of "$s"); [ -z "$pn" ] || note="${note:+$note; }pinned to $pn: held out of every bulk lane move (salamander lane unpin $s)"
        hm=$(lane_home "$s"); [ "$hm" = "$(lane_state_id "$eff")" ] || [ "$hm" = "$eff" ] && hm=""   # the home shows only while the session sits elsewhere (the lane fallback moved it; nothing moves it back by itself)
        [ -n "$hm" ] && note="${note:+$note; }moved off $hm by the lane fallback — back: salamander lane $hm $s"
        [ -n "$hm" ] && anyhome=1
        if [ "$FULL" = 0 ] && { [ -z "$rec" ] || [ "$rec" = "$d" ]; } && [ "$eff" = "$d" ] && [ -z "$note" ] && [ -z "$hm" ]; then nplain=$((nplain+1)); continue; fi   # recorded nothing or the default, runs on the default (no note: no running difference), nothing to add; compared at print time
        T_S+=("$s"); T_REC+=("${rec:-(default)}"); T_RUN+=("$run"); T_HM+=("${hm:--}"); T_NOTE+=("$note")
    done <<< "$rows"
    if [ "${#T_S[@]}" -eq 0 ]; then :   # every session is on the default: the count line below says so
    elif [ "$anyhome" = 1 ]; then
        printf '%-30s %-10s %-8s %-10s %s\n' SESSION RECORDED RUNNING HOME ''
        for i in "${!T_S[@]}"; do printf '%-30s %-10s %-8s %-10s %s\n' "${T_S[$i]}" "${T_REC[$i]}" "${T_RUN[$i]}" "${T_HM[$i]}" "${T_NOTE[$i]}"; done
    else
        printf '%-30s %-10s %-8s %s\n' SESSION RECORDED RUNNING ''
        for i in "${!T_S[@]}"; do printf '%-30s %-10s %-8s %s\n' "${T_S[$i]}" "${T_REC[$i]}" "${T_RUN[$i]}" "${T_NOTE[$i]}"; done
    fi
    [ "$nplain" = 0 ] || echo "$(plural "$nplain" session) on the default lane ($d) with nothing to say, not listed (salamander lane --full lists every one)"
    [ "$anysleep" = 0 ] || echo "sleeping: no claude on purpose; a wake resumes it on its lane (RECORDED; the default lane when that says (default))"
    exit 0
fi

lane_known "$LANE" || die "unknown lane '$LANE' (one of: $SALA_LANES_KNOWN)"
TYPED="$LANE"; _lane_norm_r LANE "$LANE"
[ "$TYPED" = "$LANE" ] || echo "($TYPED is the old name of the $LANE lane: using $LANE)" >&2   # awsplatform, renamed Mon Oct 26th 2026; accepted everywhere a lane is typed

if [ "$NOCC" = 1 ]; then
    case "$MODE" in switch|default) ;; *) die "--skip-connector-check goes with a move: salamander lane <lane> <session>…, <lane> --all, or default <lane>" ;; esac
    SALA_LANE_CONNECTOR_CHECK=off; echo "connector check: skipped (--skip-connector-check)"
fi

# THE CONNECTOR CHECK (lib/laneconn.sh): before anything is recorded or relaunched, in a dry run too
. "$SALA_ROOT/lib/laneconn.sh"
# from_lane <session> → the lane whose connectors the session has now: what its claude runs on, else what it would launch on
from_lane() { local r; r=$(running_lane "$1"); lane_known "$r" || r=$(lane_for_session "$1"); printf '%s' "$r"; }
connector_stop() {  # <from lane>:<session>… → prints the warnings; exit 8 on a finding that stops the move (`sala op` ends it there)
    local kind words stop=""
    while IFS=$'\t' read -r kind words; do
        case "$kind" in refuse) stop+="  $words"$'\n' ;; warn) echo "  ⚠ $words" ;; esac
    done < <(lane_connector_gate "$LANE" "$@")
    [ -z "$stop" ] && return 0
    SALA_DIE_MSG="lane $LANE: stopped by the connector check — nothing recorded, nothing relaunched:"$'\n'"${stop}  to move anyway (an owner's call): add --skip-connector-check, last"
    echo "✗ $SALA_DIE_MSG" >&2; exit 8
}

# ── the dormant record by hand (the header, THE DORMANT RECORD): `lane dormant <lane> [--reason …]`, `lane active <lane>` ──
# Only the record is written: no pane is touched, nothing is relaunched, so this is no fleet operation and takes no queue.
if [ "$MODE" = state ]; then
    L=$(lane_state_id "$LANE"); [ "$L" = "$LANE" ] || echo "($LANE is an alias of $L: the record is the $L lane's)"
    if [ "$STATE_TO" = dormant ]; then
        R="${REASON:-set by hand}"
        if lane_dormant "$L"; then echo "$(lane_dormant_words "$L") — already dormant, nothing written"; exit 0; fi
        n=$(_nlines "$(lane_sessions_on "$L")")
        if [ "$DRY" = 1 ]; then
            if [ "$NOFB" = 0 ] && [ "${SALA_LANE_FALLBACK_AUTO:-on}" != off ]; then
                if fbd=$(lane_fallback_of "$L"); then echo "[dry-run] would mark the $(lane_label "$L") lane dormant ($R), by hand — $n session(s) are on it; then queue their move onto the $(lane_label "$fbd") lane (what that moves: salamander lane fallback $L --dry-run, once it is dormant); nothing written"
                else echo "[dry-run] would mark the $(lane_label "$L") lane dormant ($R), by hand — $n session(s) are on it and stay where they are (the $(lane_label "$L") lane has no fallback set); nothing written"; fi
            else echo "[dry-run] would mark the $(lane_label "$L") lane dormant ($R), by hand — $n session(s) are on it and stay where they are; nothing written"; fi
            exit 0
        fi
        lane_dormant_set "$L" "$R" hand || die "could not write the dormant record ($SALA_LANE_STATE)"
        echo "$(lane_dormant_words "$L") (set by hand: it stays dormant until: salamander lane active $L)"
        if [ "$NOFB" = 1 ]; then echo "  $n session(s) are on it and stay where they are (--no-fallback); the watch posts that once. Moving one: salamander lane <lane> <session>"
        elif fbr=$(lane_fallback_auto "$L" hand); then
            lane_dormant_claim_post "$L" >/dev/null 2>&1 || true   # the move's own post says it (names the lane, the fallback, every session); no second "your call" post
            echo "  $n session(s) are on it: their move onto $(lane_label "$(lane_fallback_of "$L")") is queued (op $fbr) — one post when it is done; they stay there until you move them back: salamander lane $L <session>"
        else
            fbrc=$?
            case "$fbrc" in
                3) echo "  $n session(s) are on it and stay where they are (SALA_LANE_FALLBACK_AUTO is off); the watch posts that once. Moving them: salamander lane fallback $L, or salamander lane <lane> <session>" ;;
                2) echo "  nothing is on it and it is not the default: nothing to move" ;;
                *) echo "  $n session(s) are on it and stay where they are — no fallback: $fbr. The watch posts that once. Moving one: salamander lane <lane> <session>" ;;
            esac
        fi
    else
        if ! lane_dormant "$L"; then echo "the $(lane_label "$L") lane is active already — nothing written"; exit 0; fi
        if [ "$DRY" = 1 ]; then echo "[dry-run] would mark the $(lane_label "$L") lane active again (it is: $(lane_dormant_words "$L")); nothing written"; exit 0; fi
        lane_dormant_clear "$L" "set by hand" || die "could not write the dormant record ($SALA_LANE_STATE)"
        echo "the $(lane_label "$L") lane is active again; new sessions and moves may pick it"
    fi
    exit 0
fi
# ── the fallback: everything on a dormant lane → its fallback (the header, THE LANE FALLBACK) ──
# Records, per session, where it came from (lane-home.tsv) and the model change the fallback needs, switches the default when it was
# the dead lane, then moves the sessions through the ordinary switch below (`lane <fallback> <sessions>`: lane_write, then the
# idle-aware revive). One RESULT line per move: the queue
# (lib/op.sh) turns them into the bullets of its one post. Nothing moves back by itself (the "stay" half of the automatic fallback).
if [ "$MODE" = fallback ]; then
    L=$(lane_state_id "$LANE")
    lane_dormant "$L" || die "the $(lane_label "$L") lane is not dormant: the fallback moves what sits on a dormant lane — salamander lane dormant $L first (it queues this move itself), or move a session by hand: salamander lane <lane> <session>"
    if ! fb=$(lane_fallback_pick "$L"); then echo "no fallback move: $fb — nothing moved, nothing recorded" >&2; exit 4; fi
    FBN=$(lane_label "$fb")
    MV_LIVE=(); MV_DEAD=(); STAYS=(); PINSK=(); PLAN_ON=(); declare -A CHG=() PREV=()
    while IFS= read -r s; do
        [ -n "$s" ] || continue
        if no_relaunch "$s" && ! is_sleeping "$s"; then STAYS+=("$s"); continue; fi   # a sleeping session is moved on paper below (THE SLEEPING SESSIONS, common.sh)
        if lane_is_pinned "$s"; then PINSK+=("$s"); continue; fi   # held out of a bulk move (common.sh, THE PINNED SESSIONS)
        PLAN_ON+=("$s"); CHG[$s]=$(lane_fallback_model_change "$s" "$fb")   # read now: once the override is written the session no longer reads as Fable
        if [ -n "${CHG[$s]}" ]; then PREV[$s]=$(model_row "$s"); PREV[$s]=${PREV[$s]%%$'\t'*}; fi
        if is_sleeping "$s"; then MV_DEAD+=("$s")   # no claude to relaunch: the lane row is written, a wake resumes it on the new lane (resume_cmd reads the table)
        elif tmux has-session -t "=$s" 2>/dev/null; then MV_LIVE+=("$s")
        else MV_DEAD+=("$s"); fi
    done < <(lane_sessions_on "$L")
    DFLT=0; [ "$(lane_state_id "$(lane_default)")" = "$L" ] && DFLT=1
    echo "lane fallback: the $(lane_label "$L") lane is dormant ($(lane_dormant_since_words "$L")) → its sessions$([ "$DFLT" = 1 ] && echo " and the default") move to the $(lane_shown "$FBN") lane (one hop; they stay there until moved back: salamander lane $L <session>)$([ "$DRY" = 1 ] && echo " — DRY RUN: nothing recorded, nothing relaunched")"
    for s in ${PLAN_ON[@]+"${PLAN_ON[@]}"}; do
        chg=${CHG[$s]}
        echo "  $s: $L → $fb$([ -n "$chg" ] && echo ", model ${chg%%$'\t'*} → ${chg#*$'\t'} (${FBN} cannot run ${chg%%$'\t'*})")$(case " ${MV_DEAD[*]-} " in *" $s "*) if is_sleeping "$s"; then echo " — sleeping: recorded only, a wake resumes it on $fb"; else echo " — no tmux session: recorded only, a restore brings it back on $fb"; fi;; esac)"
    done
    for s in ${STAYS[@]+"${STAYS[@]}"}; do echo "  $(no_relaunch_line "$s") — stays where it is"; done
    for s in ${PINSK[@]+"${PINSK[@]}"}; do echo "  $(pinned_skip_note "$s")"; done
    [ "$DFLT" = 1 ] && echo "  default lane: $L → $fb (was $L; new sessions and every session without a lane of its own)"
    echo "  jobs: a sala job whose lane is $L runs on $fb while $L is dormant (salamander lane exec resolves it at run time; no unit file is rewritten)"
    [ "${SALA_EXIT_END:-1}" = 1 ] && echo "  a claude still running ${SALA_EXIT_WAIT}s after its /exit: will end a stuck process (that one pid, SIGTERM then SIGKILL after ${SALA_EXIT_TERM_WAIT}s; never the session running this) and resume the session on $fb"
    if [ "${#PLAN_ON[@]}" -eq 0 ] && [ "$DFLT" = 0 ]; then echo "nothing is on the $(lane_label "$L") lane and it is not the default$([ "${#PINSK[@]}" -gt 0 ] && echo ", bar the pinned ones above"): nothing to move"; exit 0; fi
    # the move off a dormant lane only warns (lane_connector_gate): the warning is printed here and in the operation's post
    FROM=(); for s in ${PLAN_ON[@]+"${PLAN_ON[@]}"}; do FROM+=("$L:$s"); done; [ "$DFLT" = 0 ] || FROM+=("$L:")
    LOST=(); while IFS=$'\t' read -r _ words; do [ -z "$words" ] || LOST+=("$words"); done < <(lane_connector_gate "$fb" "${FROM[@]}")
    for words in ${LOST[@]+"${LOST[@]}"}; do echo "  ⚠ $words"; done
    if [ "$DRY" = 1 ]; then echo "[dry-run] would record each one's home ($L) and model change, switch the default if it was $L, then: salamander lane $fb <sessions>…; nothing written"; exit 0; fi
    ops_guard lane "$L"
    if recycle_locked; then recycle_refuse; fi   # the nested switch takes the lock itself: stand aside now rather than half-way
    # the records first: where each came from, the model the fallback needs, the default
    for s in ${PLAN_ON[@]+"${PLAN_ON[@]}"}; do
        chg=${CHG[$s]}
        lane_home_set "$s" "$L" "${PREV[$s]:-${chg:+fable}}" || echo "⚠ could not record $s's home lane ($SALA_LANE_HOME): it moves, but the table will not show where it came from" >&2
        [ -z "$chg" ] || model_write "$s" "${chg#*$'\t'}" || echo "⚠ could not record the model change for $s ($SALA_MODELS): it may relaunch on a model $FBN cannot run" >&2
    done
    if [ "$DFLT" = 1 ]; then
        lane_home_set "(default)" "$L" || true
        lane_set_default "$fb" || die "could not write the default lane ($SALA_LANE_DEFAULT_FILE) — nothing moved"
    fi
    rc=0
    for s in ${MV_DEAD[@]+"${MV_DEAD[@]}"}; do lane_write "$s" "$fb" || { echo "⚠ could not record the lane for $s" >&2; rc=1; }; done
    # a lane a monthly usage cap stopped: a pane mid-turn there is a retry loop that never goes idle, so the ordinary (idle-aware) relaunch
    # would skip it for ever. Those panes are named in SALA_CUT_SESSIONS, and the relaunch stops their claude by its pid (revive.sh lane_cut: no
    # Escape, which the CLI records as the user stopping the work, and nothing typed); every other dormant lane keeps the idle-aware move.
    cut=""
    if lane_dormant_capped "$L"; then
        for s in ${MV_LIVE[@]+"${MV_LIVE[@]}"}; do
            cpid=$(session_cpid "$s") && [ -n "$(is_idle_reason "$cpid")" ] || continue
            if cut_ok "$(tmux list-panes -t "$(tmux_win_t "$s")" -F '#{pane_id}' 2>/dev/null | head -1)" "$cpid"; then cut+=" $s"
            else echo "  $s: its turn could not be cut (not busy on its own, a dialog, a draft or a background task): it is relaunched when it is idle" >&2; fi
        done
    fi
    # checked above, once: the nested switch does not list the lanes again
    if [ ${#MV_LIVE[@]} -gt 0 ]; then SALA_LANE_CONNECTOR_CHECK=off SALA_CUT_SESSIONS="${cut# }" "$SALA_BIN" lane "$fb" "${MV_LIVE[@]}" || rc=$?; fi
    for s in ${PLAN_ON[@]+"${PLAN_ON[@]}"}; do
        chg=${CHG[$s]}; got=$(lane_row "$s")
        echo "RESULT $s: $L → $fb$([ -n "$chg" ] && echo ", model ${chg%%$'\t'*} → ${chg#*$'\t'}")$([ "$got" = "$fb" ] || echo " (NOT moved: still recorded on ${got:-the default})")"
    done
    [ "$DFLT" = 1 ] && echo "RESULT default lane: $L → $fb"
    for words in ${LOST[@]+"${LOST[@]}"}; do echo "RESULT connectors: $words"; done
    for s in ${STAYS[@]+"${STAYS[@]}"}; do echo "RESULT $s: stays on $L (managed outside sala)"; done
    for s in ${PINSK[@]+"${PINSK[@]}"}; do echo "RESULT $s: stays on $L (pinned to $(lane_pin_of "$s"))"; done
    lane_log fallback "$L" "moved ${#PLAN_ON[@]} session(s)$([ "$DFLT" = 1 ] && echo " and the default") to $fb (rc $rc)"
    # the last line is the operation's result (lib/op.sh keeps the RESULT lines above as the notice's bullets)
    echo "the $(lane_label "$L") lane is dormant$(lane_dormant_capped "$L" && echo " (monthly usage cap, $(lane_dormant_since_words "$L" | sed 's/^.*access returns/access returns/'))"): $(plural "${#PLAN_ON[@]}" session)$([ "$DFLT" = 1 ] && echo " and the default") moved to the $FBN lane; they stay there until moved back (salamander lane $L <session>)"
    exit "$rc"
fi
# a dormant lane is not moved onto (the header): refused before anything is recorded or relaunched — the rescue and the default included
if why=$(lane_dormant_refusal "$LANE"); then die "$why"; fi

# ── the default alone ─────────────────────────────────────────────────────────
if [ "$MODE" = default ]; then
    ops_guard lane default $([ "$DRY" = 1 ] && echo --dry-run)   # a fleet operation: queued with sala op when a Claude session asks (common.sh)
    why=$(lane_check "$LANE") || die "$why"
    old=$(lane_default)
    [ "$old" = "$LANE" ] && { echo "default lane: $LANE (already)"; exit 0; }
    n=0; for s in $(lane_sessions); do [ -z "$(lane_row "$s")" ] || continue; if lane_is_pinned "$s"; then PINSK+=("$s"); else n=$((n+1)); fi; done   # a pinned session keeps its pin's lane when the default changes
    # THE FABLE RULE (common.sh, lane_runs_model): a session on Fable that follows the default would take a lane that cannot run it at its next
    # relaunch; it is put on SALA_FALLBACK_FABLE_MODEL now, as a lane move does (read first: once written it no longer reads as Fable)
    declare -A CHG=(); FABS=()
    for s in $(lane_sessions); do
        [ -z "$(lane_row "$s")" ] && ! lane_is_pinned "$s" || continue
        if no_relaunch "$s" && ! is_sleeping "$s"; then continue; fi   # managed outside sala (a sleeping session wakes on the default, so it counts)
        CHG[$s]=$(lane_fallback_model_change "$s" "$LANE"); [ -z "${CHG[$s]}" ] || FABS+=("$s")
    done
    fabnote() { local s; for s in ${FABS[@]+"${FABS[@]}"}; do echo "  $s: model ${CHG[$s]%%$'\t'*} → ${CHG[$s]#*$'\t'} ($(lane_fable_refusal "$LANE"))"; done; }
    FROM=("$old:"); for s in $(lane_sessions); do [ -n "$(lane_row "$s")" ] || lane_is_pinned "$s" || FROM+=("$(from_lane "$s"):$s"); done
    connector_stop "${FROM[@]}"
    # --dry-run writes nothing (Wed Oct 14th 2026, a coordinating session: `sala lane default api --dry-run` wrote the default
    # lane — this block never looked at DRY and went straight to lane_set_default)
    if [ "$DRY" = 1 ]; then
        echo "[dry-run] would set the default lane: $LANE (was $old) — $n session(s) without a lane of their own would take it at their next relaunch; nothing recorded"
        for s in ${PINSK[@]+"${PINSK[@]}"}; do echo "  $(pinned_skip_note "$s")"; done
        fabnote
        exit 0
    fi
    for s in ${FABS[@]+"${FABS[@]}"}; do model_write "$s" "${CHG[$s]#*$'\t'}" || die "could not record the model change for '$s' ($SALA_MODELS): it would relaunch on Fable on a lane that cannot run it — the default is not changed"; done
    lane_set_default "$LANE" || die "could not write the default lane ($SALA_LANE_DEFAULT_FILE)"
    [ "$(lane_home "(default)")" != "$LANE" ] || lane_home_clear "(default)"   # back on the lane the fallback moved it off
    echo "default lane: $LANE (was $old) — $n session(s) without a lane of their own take it at their next relaunch; nothing relaunched now"
    for s in ${PINSK[@]+"${PINSK[@]}"}; do echo "  $(pinned_skip_note "$s")"; done
    fabnote
    echo "  to relaunch them onto it now: salamander lane $LANE <session>…, or salamander lane $LANE --all"
    exit 0
fi

# ── the switch ────────────────────────────────────────────────────────────────
[ "$ALL" = 1 ] && [ ${#SESS[@]} -gt 0 ] && die "either --all or session names, not both"
[ "$ALL" = 1 ] || [ ${#SESS[@]} -gt 0 ] || die "which sessions? salamander lane $LANE <session>…, or salamander lane $LANE --all"
why=$(lane_check "$LANE") || die "$why — nothing recorded, nothing relaunched"   # before anything is touched (the header above)
OUTSIDE=(); PINSK=()   # OUTSIDE: managed outside sala; PINSK: pinned, held out of a bulk move (common.sh, THE PINNED SESSIONS)
if [ "$ALL" = 1 ]; then
    all=(); while IFS= read -r s; do [ -n "$s" ] && all+=("$s"); done < <(lane_sessions)
    for s in ${all[@]+"${all[@]}"}; do if no_relaunch "$s" && ! is_sleeping "$s"; then OUTSIDE+=("$s"); elif lane_is_pinned "$s"; then PINSK+=("$s"); else SESS+=("$s"); fi; done
else
    seen=(); for s in "${SESS[@]}"; do
        case "$s" in ''|-*|*[[:space:]:]*) die "invalid session name '$s'";; esac
        case " ${seen[*]-} " in *" $s "*) continue;; esac; seen+=("$s")
        is_sleeping "$s" || tmux has-session -t "=$s" 2>/dev/null || die "no tmux session '$s'"
        [ "$s" = "$SALA_RC_SESSION" ] && die "'$s' is the Remote Control server's session — it has no lane (salamander rc)"
        no_relaunch "$s" && ! is_sleeping "$s" && die "$(no_relaunch_line "$s") — $(no_relaunch_fix "$s" "it is launched by hand with an environment of its own; take it out of SALA_NO_RELAUNCH to give it a lane")"
    done
    SESS=(${seen[@]+"${seen[@]}"})
fi
ops_guard lane "${SESS[0]:-all}" $([ "$DRY" = 1 ] && echo --dry-run)   # a fleet operation (common.sh): queued with sala op when a Claude session asks
ME=""; [ -n "${TMUX_PANE:-}" ] && ME=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null)
RESCUEFLAG=""; [ "$RESCUE" = 1 ] && RESCUEFLAG=--rescue   # onto the sweep and the self-worker (lib/revive.sh, THE RESCUE)
# THE FABLE RULE (common.sh, lane_runs_model): a session on Fable moving to a lane that cannot run it is put on SALA_FALLBACK_FABLE_MODEL first, as the
# lane fallback does; read now, because once the override is written the session no longer reads as Fable. Moving back restores no model.
declare -A CHG=()
for s in ${SESS[@]+"${SESS[@]}"}; do CHG[$s]=$(lane_fallback_model_change "$s" "$LANE"); done

# the plan: who moves (recorded on the lane and running on it already → left alone), the env's names, the own pane
TODO=(); SAME=(); SELF=0; SLEEPS=()
for s in ${SESS[@]+"${SESS[@]}"}; do
    rec=$(lane_row "$s"); run=$(running_lane "$s")
    # a SLEEPING session (common.sh, THE SLEEPING SESSIONS) has no claude to relaunch: only its lane row is written, and a wake resumes it there (resume_cmd reads the table)
    if is_sleeping "$s"; then SLEEPS+=("$s"); continue; fi
    if [ "$rec" = "$LANE" ] && [ "$run" = "$LANE" ]; then SAME+=("$s"); continue; fi
    if [ -n "$ME" ] && [ "$s" = "$ME" ]; then SELF=1; else TODO+=("$s"); fi
done
echo "lane $LANE: ${#SESS[@]} session(s)$([ "$ALL" = 1 ] && echo ", and the default for new ones")$([ "$RESCUE" = 1 ] && echo " — --rescue: a stale background-task row will not hold a pane with no child process under its claude")$([ "$DRY" = 1 ] && echo " — DRY RUN: nothing recorded, nothing relaunched")"
case "$LANE" in
    subscription-1) _lane_token_file_r tf "$LANE"; d=$(lane_config_dir "$LANE")
        read_by="read by the pane's shell into CLAUDE_CODE_OAUTH_TOKEN; the other lanes' variables are unset first"
        if [ -z "$tf" ]; then echo "  on the launch line: nothing set — $HOME/.claude and the login in it (no token file at ${SALA_LANE_SUBSCRIPTION1_TOKEN_FILE:-(none: SALA_LANE_SUBSCRIPTION1_TOKEN_FILE is empty)}); the other lanes' variables are unset first"
        elif [ -n "$d" ]; then echo "  on the launch line: CLAUDE_CONFIG_DIR=$d and SALA_LANE_MARK=$LANE — signed in by the token file $tf, $read_by"
        else echo "  on the launch line: no CLAUDE_CONFIG_DIR, so $HOME/.claude — signed in by the token file $tf, $read_by"
        fi ;;
    api) echo "  on the launch line: $(lane_env_names api) — each read by the pane's own shell from $SALA_LANE_API_KEY_FILE$([ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && echo " and $SALA_LANE_API_WORKSPACE_FILE") when the line runs (the value is in that claude's environment and nowhere else)$(lane_args api | sed 's/^ / · /')"
         echo "  no Remote Control and no claude.ai connectors on this lane (watch's bridge heal and the reboot's bridge check stand down)" ;;
    subscription-2|subscription-3) _lane_token_file_r tf "$LANE"; how="that directory's own login"
         [ -z "$tf" ] || how="signed in by the token file $tf, read by the pane's shell into CLAUDE_CODE_OAUTH_TOKEN"
         echo "  on the launch line: CLAUDE_CONFIG_DIR=$(lane_dir "$LANE") — $how;" \
              "the other lanes' variables are unset first" ;;
    bedrock) echo "  on the launch line (names only): $(lane_env_names bedrock) — the profile $SALA_LANE_BEDROCK_PROFILE's keys are read by the CLI from $SALA_LANE_BEDROCK_CREDENTIALS_FILE, never by sala$(lane_args bedrock | sed "s/ --settings '[^']*'/ --settings (the three model pins again)/; s/^ / · /")"
         echo "  no Remote Control and no claude.ai connectors on this lane (watch's bridge heal and the reboot's bridge check stand down)" ;;
    aws-platform) echo "  on the launch line (names only): $(lane_env_names aws-platform), after unsetting $(lane_unset_names aws-platform) (they would change the routing or the signing) — the profile $SALA_LANE_AWSPLATFORM_PROFILE's keys are read by the CLI from $SALA_LANE_AWSPLATFORM_CREDENTIALS_FILE, never by sala$(lane_args aws-platform | sed "s/ --settings '[^']*'/ --settings (the three model pins again)/; s/^ / · /")"
         echo "  no Remote Control and no claude.ai connectors on this lane (watch's bridge heal and the reboot's bridge check stand down)" ;;
    sdk) echo "  on the launch line: salamander sdk-pane <uuid> <session> — the pane program (lib/sdk-pane.sh) runs the Agent SDK ($SALA_LANE_SDK_PIN) and hands $(lane_env_names sdk) to the CLI it spawns, read from $SALA_LANE_API_KEY_FILE$([ -r "$SALA_LANE_API_WORKSPACE_FILE" ] && echo " and $SALA_LANE_API_WORKSPACE_FILE") (the value is in that process's environment and nowhere else) · --mcp-config $SALA_LANE_API_MCP_CONFIG"
         echo "  while the key has credit: a turn the credit refuses writes the shared record ($(api_credit_state_file)) and puts the pane on the sdk lane's fallback at once (one post): the lane fallback table's pick for sdk, $(lane_label "$(sdk_fallback_lane)") now (SALA_LANE_FALLBACK; bedrock by default, subscription-1 only when that pick is not active and ready); a session recorded on sdk is relaunched there for API_CREDIT_RETRY_S seconds (6 hours by default) after a refusal, then the key is tried again"
         echo "  no Remote Control and no claude.ai connectors on this lane (watch's bridge heal and the reboot's bridge check stand down)" ;;
esac
for s in ${SESS[@]+"${SESS[@]}"}; do
    rec=$(lane_row "$s"); run=$(running_lane "$s")
    case " ${SAME[*]-} " in *" $s "*) echo "  $s: $LANE, running on it — left alone"; continue;; esac
    case " ${SLEEPS[*]-} " in *" $s "*) echo "  $s: ${rec:-$(lane_default) (the default)} → $LANE — sleeping: recorded only, nothing relaunched (a wake resumes it on $LANE)"; continue;; esac
    echo "  $s: ${rec:-$(lane_default) (the default)} → $LANE$( [ "$run" != "$LANE" ] && [ "$run" != "-" ] && echo " (runs on $run now)")$( [ "$s" = "$ME" ] && echo " — this command's own pane: relaunched last, once it is idle")$([ -n "${CHG[$s]:-}" ] && echo ", model ${CHG[$s]%%$'\t'*} → ${CHG[$s]#*$'\t'} ($(lane_fable_refusal "$LANE"))")"
done
for s in ${OUTSIDE[@]+"${OUTSIDE[@]}"}; do echo "  $(no_relaunch_line "$s") — no lane recorded"; done
for s in ${PINSK[@]+"${PINSK[@]}"}; do echo "  $(pinned_skip_note "$s")"; done
if [ "$ALL" = 0 ]; then for s in "${SESS[@]}"; do pm=$(pinned_moving_note "$s") && echo "  $pm"; done; fi   # a move that names a pinned session moves it, and says so once
FROM=(); for s in ${TODO[@]+"${TODO[@]}"} ${SLEEPS[@]+"${SLEEPS[@]}"}; do FROM+=("$(from_lane "$s"):$s"); done
[ "$SELF" = 0 ] || FROM+=("$(from_lane "$ME"):$ME")
[ "$ALL" = 0 ] || FROM+=("$(lane_default):")   # new sessions move with the default
connector_stop ${FROM[@]+"${FROM[@]}"}
if [ "$DRY" = 1 ]; then
    if [ $((${#TODO[@]} + SELF)) -eq 0 ]; then echo "[dry-run] $([ ${#SLEEPS[@]} -gt 0 ] && echo "only the lane row of ${#SLEEPS[@]} sleeping session(s) would change; the rest already run" || echo "every session already runs") on the $(lane_shown "$LANE") lane — nothing would be relaunched"; exit 0; fi
    if [ "$ALL" = 1 ]; then echo "[dry-run] would record the lane for ${#SESS[@]} session(s) and the default, then: salamander recycle --force (the relaunch verdicts, pane by pane)"; sweep=()
    else echo "[dry-run] would record the lane for ${#SESS[@]} session(s), then: salamander revive --force$(printf -- ' --only %s' ${TODO[@]+"${TODO[@]}"})${RESCUEFLAG:+ $RESCUEFLAG}$([ "$SELF" = 1 ] && echo "; salamander revive --self${RESCUEFLAG:+ $RESCUEFLAG}") (the relaunch verdicts, pane by pane)"
         sweep=(); for s in ${TODO[@]+"${TODO[@]}"}; do sweep+=(--only "$s"); done; fi
    [ "$ALL" = 1 ] || [ ${#TODO[@]} -gt 0 ] && "$SALA_BIN" revive --dry-run --force ${sweep[@]+"${sweep[@]}"} $RESCUEFLAG 2>&1 | sed 's/^/    /'
    [ "$SELF" = 1 ] && echo "    $ME: this command's own pane — the self-worker relaunches it once it is idle"
    exit 0
fi

# THE LOCK, then the record, then the relaunch (the header): one relaunch driver at a time (common.sh, "recycle lock"); the
# children (recycle's driver, the direct sweep, the self-worker) inherit fd 9 and keep it until they are done
recycle_lock "$(lock_who)" 0 || recycle_refuse
export SALA_RECYCLE_LOCKED=1
for s in ${SESS[@]+"${SESS[@]}"}; do   # the model change first: no session is ever recorded on a lane that cannot run its model
    case " ${SAME[*]-} " in *" $s "*) continue;; esac
    [ -z "${CHG[$s]:-}" ] || model_write "$s" "${CHG[$s]#*$'\t'}" || die "could not record the model change for '$s' ($SALA_MODELS): it would relaunch on Fable on a lane that cannot run it — nothing relaunched"
done
for s in ${SESS[@]+"${SESS[@]}"}; do lane_write "$s" "$LANE" || die "could not record the lane for '$s' (see above) — nothing relaunched"; [ "$(lane_home "$s")" != "$LANE" ] || lane_home_clear "$s"; done   # back on the lane the fallback moved it off: the home row goes
[ "$ALL" = 1 ] && { lane_set_default "$LANE" || die "the sessions are recorded but the default lane could not be written ($SALA_LANE_DEFAULT_FILE) — nothing relaunched"; }
echo "recorded: ${#SESS[@]} session(s) on the $(lane_shown "$LANE") lane ($SALA_LANES)$([ "$ALL" = 1 ] && echo "; default lane: $LANE")"
if [ $((${#TODO[@]} + SELF)) -eq 0 ]; then echo "$([ ${#SLEEPS[@]} -gt 0 ] && echo "${#SLEEPS[@]} sleeping session(s) recorded only; the rest already run" || echo "every one of them already runs") on the $(lane_shown "$LANE") lane — nothing relaunched"; exit 0; fi
rc=0
if [ "$ALL" = 1 ]; then
    "$SALA_BIN" recycle --force || rc=$?
else
    if [ ${#TODO[@]} -gt 0 ]; then
        sweep=(); for s in "${TODO[@]}"; do sweep+=(--only "$s"); done
        "$SALA_BIN" revive --force "${sweep[@]}" $RESCUEFLAG || rc=$?
    fi
    [ "$SELF" = 1 ] && { "$SALA_BIN" revive --self $RESCUEFLAG || rc=$?; }
fi
if [ "$rc" != 0 ]; then
    echo "⚠ the lane is recorded, but the relaunch did not run through (exit $rc, above): each pane still on its old lane comes onto $LANE at its next relaunch — salamander revive --force --only <session>, or the next recycle" >&2
    exit "$rc"
fi
exit 0
