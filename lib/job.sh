# lib/job.sh — `sala job`: a scheduled job on this box as a systemd service + timer kept in the owning repo's git, with a Description=
# an X-Model-Lane= line and an X-Project= line (docs/units.md), and the check for the ones that are not. Sourced by bin/salamander; the work is lib/unitjob.py
# (standard library, no model call). Settings and the repo table: ~/.config/salamander/unit-repos.tsv (else lib/unit-repos.tsv, which lists no repo); SALA_JOB_GITHUB.
job_usage() {
    cat <<'USAGE'
usage: sala job add NAME --repo REPO --script PATH --schedule SCHEDULE [--schedule SCHEDULE …] --description "…" --lane LANE
                    --project PROJECT [--runs-with PLACEMENT] [--note "…"] [--args "…"] [--scope user|system] [--checkout DIR]
                    [--class user|operations|server] [--job-board BOARD] [--runs-as AGENT]
                    [--sign-in NAME …] [--trigger repeating|on-demand|one-off] [--off]
       sala job add NAME --repo REPO --existing [--off] [--checkout DIR] [--class …] [--job-board BOARD] [--runs-as AGENT] [--sign-in NAME …]
       sala job list [--unplaced]
       sala job on NAME [--by WHO]
       sala job off NAME [--by WHO]
       sala job run NAME [--by WHO]
       sala job set-project NAME PROJECT [--checkout DIR] [--quiet]
       sala job set-runs-with NAME PLACEMENT [--checkout DIR] [--quiet]
       sala job set-record NAME|--all [--checkout DIR] [--quiet]
       sala job unset-record NAME|--all [--checkout DIR] [--quiet]
       sala job remove NAME [--checkout DIR]
       sala job relink NAME
       sala job check [--post] [--quiet]
       sala job set-alert NAME [--checkout DIR] [--quiet]
       sala job check-alerts [--quiet]
       sala job alert failed|ok|retry UNIT
       sala job alert sweep

  add     writes NAME.service and NAME.timer into REPO's unit folder (the repo table's user_dir, e.g. ops/NAME/systemd/; salamander: systemd/), with
          Description=, X-Model-Lane= and X-Project= in the service's [Unit]; links them into ~/.config/systemd/user, daemon-reload, enable --now.
          --scope system only writes the files and prints the root command (sala never uses sudo). It prints the git status and the
          exact commit steps and commits nothing: a repo with flow main commits straight to main; salamander (and any repo with flow pr) goes by branch
          and pull request, from a worktree given as --checkout. A repo with no unit folder (stackshot renders its units from templates)
          is refused with the reason. Refused too: a missing or invalid --description, --lane or --project, an unknown REPO, a --script that is
          not a file, a taken NAME.
          --off (user scope): links and enables the timer but leaves it off, as `off` does; `on` starts it.
          --existing (user scope): installs the NAME.service and NAME.timer REPO's unit folder already holds, e.g. on a second machine: it takes the job from
          those files (no --script, --schedule, --description, --lane, --project), rewrites none, keeps links that already point at them and commits nothing
          (no --checkout needed). Its record gets this machine added; --class writes a whole record from the unit files. A job switched off here stays off.
          LANE: subscription-1 | bedrock | aws-platform | api | subscription-2 | sdk | none (max and team still work) (the model lane the script runs on;
          none = no model call; any lane but none, api and sdk runs it as `salamander lane exec LANE -- SCRIPT`, through the lane's login, and the run clears the credentials and lane variables the unit set; api and sdk read a key in a shell, so they run bare). PROJECT: scope/project, written as an agent's name tooltip on the Agents table shows it (team/demo, team/web-app,
          alpha/site, team/docs); a job with none is flagged `no project` in its open row on the Jobs page. SCHEDULE: an OnCalendar expression ("*-*-* 03:00:00 UTC", "daily") or OnBootSec=5min /
          OnUnitActiveSec=1h (repeat --schedule for several). --note: a few words shown beside the lane (X-Model-Note=).
          PLACEMENT (--runs-with, kept as X-Runs-With= in [Unit]): servers | sessions | home, where the job runs when the fleet moves: servers = it goes with
          the servers to another box, sessions = it stays with the Claude sessions and sala, home = only on the home box. Left out, the job is still added and
          the output says it is unplaced; an invalid value is refused.
          RECORD: once the units are made, add writes the job's record on the board server (stackshot client.py post job put): the name, schedule,
          description, lane, project, repo checkout, script, args, this machine and the scope. --class, --job-board, --runs-as, --sign-in (a sign-in's
          name, repeats) and --trigger go there: where records are written, add needs --class (user needs a board and an agent of it to run as,
          operations a board, server neither) and refuses before writing anything without them; the machine's token decides the member and whether
          it may write that class. --trigger (default repeating): on-demand = a condition starts it (--schedule is when it looks); one-off = after a
          run succeeds (`sala-run-skipped:` is none) its timer is switched off and its record archived; a failed one stays listed (user scope only;
          unit key X-Job-Trigger=one-off). A write that fails leaves the job in place and exits as the add would have:
          it says why and prints the command that writes the record later. --scope system writes none and prints that command. SALA_JOB_RECORD=off: none.
          When ~/.config/stackshot/jobs/stackshot.toml exists, add and remove make the record call with it (STACKSHOT_CONFIG), so with that folder's sign-in.
  list    our timers (not a package's): name, repo, schedule, lane, project, runs with (servers, sessions, home, or unplaced when the job has no valid
          placement), whether the unit files are in git, scope, state (on or off). --unplaced: only the jobs with no placement.
  on|off  switch a job of `list`: off stops its timer and keeps it stopped across a reboot (a marker file in <state folder>/job-off/ and a drop-in
          NAME.timer.d/sala-job-off.conf beside the timer: never `systemctl disable`, which deletes the link of a linked unit), on starts it again.
          A job already in the state asked for is left as it is (exit 0, nothing logged). Every change adds two lines to <state folder>/job-switch.log, result "started" before it acts and "done" or "failed" after:
          a JSON object with switched_at (UTC), switched_by, name, machine, account, enabled, from, to, result. switched_by: --by WHO (the web gives the signed-in owner), else the calling session's name (SALA_SESSION_ID looked
          up in the registry), else the shell's user. An unknown NAME, a package's timer and a system-scope job are refused (exit 1); the web page's
          switch (POST /api/jobs/NAME/switch) runs this same verb. `remove` also clears what `off` left.
          A walled job (a system unit the root applier wrote, docs/units.md "Walled jobs") is switched by writing its record on the board server: the applier applies it within two minutes.
  run     start a job's service once, now, without waiting for its timer. Refused for an off job, a job a start condition holds back on this box
          (a standby copy), a system-scope job and a name `list` does not hold. Two lines in job-switch.log, the same object with from "-", to "run".
  set-project  writes X-Project=PROJECT into a job's service file in git (replaces the line, or adds it after X-Model-Lane=) and prints what to
          commit (--quiet: not that); a flow-pr repo (salamander) needs the worktree as --checkout. A system-scope job (its unit file in /etc/systemd/system links to the git file) is edited the same way, with no root. A unit rendered from a template (stackshot's) is refused: edit the template.
  set-runs-with  writes X-Runs-With=PLACEMENT (servers | sessions | home) into a job's service file in git (replaces the line, or adds it after X-Project=) and
          prints what to commit, as set-project does (--checkout, --quiet, system scope, a template-rendered unit refused); any other PLACEMENT is refused.
  set-record  every run of the job leaves one line (start, end, result, exit status, a one-line summary, a failure reason) in
          <state folder>/job-runs/NAME.jsonl, the last 500 runs, which the Jobs page shows (the last one in the job's row, every one on its own page): puts the wrapper `/usr/bin/python3 -I -S
          %h/salamander/lib/jobrun.py run %n --` in front of the job's ExecStart= in its service file in git (`add` writes it into every new job) and prints what to
          commit, as set-project does (--checkout for a repo that goes by pull request, --quiet; a template-rendered unit and a system-scope unit are refused: %h is /root in a system unit, so `add --scope system` writes no wrapper either). --all does every
          job `list` shows in one pass: a unit it does not fit (a system-scope unit, not Type=oneshot, no or several ExecStart= lines, an ExecStart= with a -, @, :, + or ! prefix, a
          template-rendered unit) is left and named, one set of commit steps per repo. The wrapper ends with the job's own exit status and passes its output on.
          A job may print one line `sala-run-summary: TEXT` to be its summary, or `sala-run-skipped: WHY` (exit 0) for a run that did nothing.
  unset-record  takes the wrapper out of the ExecStart= again (the same walk, NAME or --all); the record files stay.
  remove  stop the timer, clear its stamp (systemctl --user clean --what=state), disable it, unlink the files, delete them from the repo checkout; prints what to commit. It also drops the job's rows
          from job-boards.tsv, job-descriptions.ko.tsv, job-groups.tsv and job-flow.tsv in ~/.config/salamander/ (exact name only, a pattern
          stays), with or without --checkout. For a system-scope job they go before the printed sudo command is run.
          It removes this machine's row of the job's record on the board server (the record itself when this is its only machine); a failed removal
          is said, with the command, and changes no exit status. A system-scope job's record is kept, and the command is printed.
          A one-off that ran successfully keeps its record, archived.
  --checkout DIR  (set-project, set-runs-with, set-record, unset-record, set-alert, remove) the job's file is changed or deleted in DIR and the
          linked production copy is left as it is, in a flow-main repo too (without it, a flow-main repo's linked file). A DIR that lacks the job's
          files is refused with nothing changed. With --all it applies to the flow-pr repos' jobs and to the jobs of the repo DIR is a checkout of. A DIR
          that is no listed repo's checkout or worktree is refused.
  relink  once a pull request that added a job is deployed, point its links at the production checkout.
  check   the gap watcher's pass: our timers with no Description=, no X-Model-Lane=, no X-Project= or not in git. --post opens each gap as one board
          item (client.py post job-gap open, once per timer and gap; its mover is the builder of the repo that owns the script)
          and closes the item when the gap is fixed (post job-gap clear); it also runs from the sala-unit-gaps.path unit and
          from the sala-watch tick.
  set-alert  a failed run reaches stackshot, and the next success closes it: writes OnFailure=sala-job-failed@%n.service into [Unit] and
          ExecStopPost=-%h/salamander/bin/salamander job alert ok %n into [Service] of an existing job's service file in git (`add` writes both into every
          new job), and prints what to commit like set-project (--checkout, --quiet, system scope, a template-rendered unit refused). The template
          unit systemd/sala-job-failed@.service must be linked beside the job's unit (install.sh does; docs/units.md).
  check-alerts  offline, no post: for every job `list` shows, the X-Project= its failure alert would send (SALA_UNIT_PROJECT_MAP applied), the project page that
          names (or SALA_JOB_ALERT_FALLBACK's page when it names none) and the front or builder agent that takes the item, read from stackshot's project record
          and roster. Lists the jobs with no route (exit 1; --quiet prints only those); exit 2 when the record cannot be read.
  alert   what those two lines run, never by hand. A failed job is run once more before it is reported. `alert failed UNIT` (the template) posts
          nothing for the first failure of a user oneshot unit: the marker failed/UNIT in the state folder says `retrying` and a transient timer runs
          `alert retry UNIT` 5 minutes later, which starts the unit only if the marker still says so. A second failure posts
          client.py job-failed UNIT HOST TIME PROJECT (TIME = when the run ended, ISO UTC with a Z, PROJECT = the unit's X-Project= or a single -).
          The first failure is posted after all when the retry cannot be started or does not run the job (a false Condition=, a start limit), and,
          by sala watch (`alert sweep`), when a retry has had no outcome for 15 minutes and the unit is not running (6 hours when it is).
          Posted at the first failure, with no retry: a system unit, a unit that is not Type=oneshot, exit status 78 (the script says another run is no
          use), a retry that cannot be scheduled, sala-watch.timer not active, and a unit that ~/.config/salamander/job-flow.tsv gives 0 (tab-separated:
          unit pattern, retry 0 or 1, why, why in Korean; the pattern matches NAME.service, NAME or NAME.timer; the first match wins; a table that
          cannot be read or has a malformed line stops every retry).
          `alert ok UNIT` (after every run) does nothing unless the run succeeded and the marker exists: a `retrying` marker is removed with nothing
          posted; after a posted failure it posts client.py job-ok UNIT HOST TIME and removes the marker.
          A post that stackshot refuses leaves the marker as `unsent` with the refusal, tells every live session once (sala notice), and is posted again by
          `alert sweep` an hour after the last try; a success removes an `unsent` marker with nothing posted, except that of a job that fails often
          (above), which is kept until the post goes. A project that is no project page goes to SALA_JOB_ALERT_FALLBACK's page when that is set.
          All fail soft: a client that is missing or refuses is one log line, exit 0, and the job does not fail for it.
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) job_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    add|list|on|off|run|remove|relink|check|set-project|set-runs-with|set-record|unset-record|archive)   # the stackshot client's place and the state folder go to python only when the config sets them (python defaults the same way)
        [ -n "${SALA_STACKSHOT_DIR+x}" ] && export SALA_STACKSHOT_DIR; [ -n "${SALA_STACKSHOT_CLIENT+x}" ] && export SALA_STACKSHOT_CLIENT; export SALA_STATE_DIR; [ -n "${SALA_JOB_RECORD+x}" ] && export SALA_JOB_RECORD; [ -n "${SALA_JOB_GITHUB+x}" ] && export SALA_JOB_GITHUB; [ -n "${SALA_UNIT_PROJECT_MAP+x}" ] && export SALA_UNIT_PROJECT_MAP
        exec python3 -I -S "$SALA_ROOT/lib/unitjob.py" "$@" ;;
    alert|set-alert|check-alerts)   # lib/jobalert.py. A green run with no failed marker is the common case (every job's ExecStopPost=): it ends here, in no python
        [ -n "${SALA_STACKSHOT_DIR+x}" ] && export SALA_STACKSHOT_DIR; [ -n "${SALA_STACKSHOT_CLIENT+x}" ] && export SALA_STACKSHOT_CLIENT; export SALA_STATE_DIR; [ -n "${SALA_UNIT_PROJECT_MAP+x}" ] && export SALA_UNIT_PROJECT_MAP; [ -n "${SALA_JOB_ALERT_FALLBACK+x}" ] && export SALA_JOB_ALERT_FALLBACK
        [ "${1:-}" = alert ] && [ "${2:-}" = ok ] && [ -n "${3:-}" ] && [ ! -e "$SALA_STATE_DIR/failed/$3" ] && exit 0
        exec python3 -I -S "$SALA_ROOT/lib/jobalert.py" "$@" ;;
    *) echo "salamander job: unknown verb '$1'" >&2; job_usage >&2; exit 2 ;;
esac
