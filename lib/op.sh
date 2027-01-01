# lib/op.sh — the operation queue: fleet operations run by sala's watch with no model, and a one-off `claude -p` only
# when one of them is stuck. No session drives the verbs itself: the guards (common.sh, fleet_guard) send a
# Claude session here, and `watch` revives any mapped pane whose claude died (lib/barepane.sh).
#
unset SALA_MOVE   # a move's own stop (lib/move.sh): never taken from the caller's environment
# THE USAGE: `op --help --full` (op_usage) prints from its first `salamander op` line through the `watch --ops` line, so keep it contiguous; `op --help` (op_usage_short)
# keeps the lines of the two queue forms, --plan, --list, --status and --cancel, the verbs' names and a pointer to --full.
#   salamander op <verb> [args…] --from NAME --words "<the owner's words>" queue one operation (the verbs below)
#   salamander op <verb> [args…] --from NAME --stdin                      the words on stdin (a pane on another box, over ssh)
#   salamander op retire NAME --from YOU                                  NO words: only for a throwaway (tagged at spawn: any session; untagged: its spawner, or anyone when it has no live spawner and a throwaway's name; never a bypass flag, --keep-web or --id)
#   salamander op revive --only NAME… --item NAME#N (or board#N) --from YOU           NO words: a reason on the record instead (--why "<one line>" for --item; --force allowed): one or more live Claude sessions, never YOU, never a sweep, --rescue or --lane-default
#   salamander op restore --only NAME… --item NAME#N (or board#N) --from YOU          NO words: a reason on the record (as for revive): one or more pane-map sessions whose tmux session is gone, never YOU, never --missing or --force
#   salamander op sleep --only NAME… --item NAME#N (or board#N) --from YOU            NO words: a reason on the record (as for revive): put idle sessions to sleep, their claude ended, their pane and row kept (never a front agent or YOU)
#   salamander op sleep --only NAME --for-move VM --from YOU --words "<the owner's words>"   ONE session asleep for a move into VM, a front agent too; VM is one of SALA_PEERS_FILE's with no session of that name; every other check kept
#   salamander op sleep --project KEY --from YOU --words "<the owner's words>"   a whole project asleep NOW, front agents with it, with no quiet rule; YOU may be one of its sessions (it sleeps once its turn has ended)
#   salamander op spawn --auto --item BOARD#N --project KEY --lead NAME --from stackshot-auto   NO words: THE AUTO SPAWN DOOR (below): the stackshot server's scoped engineer for a stalled item; off unless SALA_OP_AUTOSPAWN=on, ssh from SALA_OP_AUTOSPAWN_FROM only
#   salamander op wake --only NAME… --item NAME#N (or board#N) --from YOU             NO words: a reason on the record (as for revive): resume sleeping sessions by their conversation id
#   salamander op revive|wake --only NAME --cwd DIR [--force] --from YOU --words "<the owner's words>"   ONE session moved: relaunched in DIR, which is written into its pane-map row once the claude is up (common.sh, THE FOLDER OF A RELAUNCH); the owner's words only, never --item or --why (--force: revive only)
#   salamander op --plan <verb> [args…]                                   the plan alone: the verb's dry run, nothing queued
#   salamander op --list                                                  the queue (and what it is doing)
#   salamander op --status <id>                                           one operation's record, queued or archived
#   salamander op --cancel <id>                                           drop a queued one (a running one cannot be dropped)
#   salamander op --run <id> · --settle <id> <set> · --stuck <id>         (internal) the unit's runner; the waiter for a set; the stuck handler
#   salamander watch --ops                                                (lib/watch.sh) the queue alone, what `op` kicks
#
# THE VERBS, each a fixed shape (never a shell string), checked against this table before anything is written:
#   recycle [--update] [--force]              "recycle claude" = recycle --update --force
#   update [HOST…|--fleet]                    this box (= recycle --update --force), named fleet hosts, or the fleet then this box
#   revive [--only NAME]… [--force] [--item NAME#N (or board#N) | --why TEXT]    bring a session back (--only), or every pane on an older CLI; with --only NAME… and a reason (--item or --why) it needs no words (THE WORDS POLICY)
#   revive --only NAME --cwd DIR [--force]   that one session relaunched in DIR and DIR written into its pane-map row (lib/revive.sh --cwd); DIR is absolute, existing and readable, checked when queued and again by the runner; the owner's words only
#   restore --only NAME…                  recreate a session whose tmux session is gone from its pane-map row (lib/restore.sh: its tmux session in the row's directory, a back agent's in SALA_BACK_CWD when that names one, then revive --only resumes its conversation); with a reason (--item or --why) it needs no words (THE WORDS POLICY)
#   sleep --only NAME…                    end the claude of an idle session that has nothing in flight, keeping its tmux session and pane-map row (lib/sleep.sh; never a front agent); with a reason (--item or --why) it needs no words (THE WORDS POLICY)
#   sleep --only NAME --for-move VM       that one session asleep for a move into VM (a front agent too): the owner's words only; refused for an unknown or unanswering VM or a taken name; no line waiting for it wakes it here
#   sleep --project KEY                   every session of one project, front agents too, asleep together NOW: the owner's words only (no reason door), no quiet rule and no settle time, every other check kept (lib/sleep.sh, THE ASKED SLEEP)
#   wake --only NAME…                     resume a sleeping session by its conversation id (lib/wake.sh: the marker off, then revive --only); with a reason (--item or --why) it needs no words (THE WORDS POLICY)
#   wake --only NAME --cwd DIR            one sleeper resumed in DIR, which is written into its pane-map row (lib/wake.sh --cwd); the owner's words only, as for revive --cwd
#   retire NAME|--id ID [--keep-web] [--busy] [--skip-writeup] [--self] [--leave-items]
#   retire-machine NAME [--also WORD]…         clears a retired machine's traces from this box (lib/retire-machine.py; the places are docs/machine-places.tsv)
#   close-shell NAME [--busy]
#   forget-row NAME
#   move NAME --to MACHINE
#   rename OLD NEW                            the asking session may name itself: the runner is outside every pane (no TMUX_PANE), so it types /rename NEW
#                                             into OLD once the pane is idle, right after the asker's turn ends (a busy one: tried again every minute for 2 h)
#   lane <lane> <session>… | <lane> --all | default <lane> | fallback <lane>
#                                             fallback <lane> (the automatic lane fallback): the dormant <lane>'s sessions, its default and (at run time) its jobs
#                                             move to its fallback lane, ONE operation and ONE notice with a line per session (RESULT lines of lib/lane.sh, kept as
#                                             `detail=` lines like the model batch); queued by the watch itself the moment a lane turns dormant (`--from sala-watch`, the
#                                             words the standing words of the fallback), or by a person. Nothing moves back (lib/lane.sh, THE LANE FALLBACK)
#   model <model> [--effort <level>] <session>… | --clear <session>… | <session> <model> [--effort <level>] | <session> --clear
#                                             THE BATCH (a batch of model changes should not wake a
#                                             front agent once per session): `model <model> [--effort <level>] <session>…` is ONE
#                                             operation for all the sessions named, and it ends in ONE result notice with a line per
#                                             session (RESULT lines of lib/model.sh, THE BATCH: op_run keeps them as `detail=` lines on
#                                             the marker; the notice and the post count the sessions and the post names
#                                             only the failed or skipped ones, with their reason: op_finish, THE OP POST).
#                                             Which shape: a first word that is a model (opus · sonnet · haiku · fable · claude-…) is
#                                             the batch; any other first word is the session of the single-session shape below, which
#                                             is unchanged (model_batch_shape, common.sh, has the two corner cases). All the sessions
#                                             are checked before anything is queued (the plan is `model … --dry-run` for the lot): one
#                                             unknown session refuses the whole operation. `--clear <session>…` drops several records.
#                                             A batch with a failed session ends `stuck` (the summary names them, the others stand done),
#                                             without the one-off claude -p: each failure is already one session's own, named in the notice.
#                                             The single-session shape, as it was:
#                                             the model and effort a session is relaunched on (lib/model.sh: a verb to change the model / effort of an agent, its
#                                             own session included). <model>: a family alias (opus · sonnet · haiku · fable) or a
#                                             `claude-…` id, checked here with model.sh's own model_valid and effort_known; the session
#                                             must exist and Fable must be on the Ultra lane (subscription-1) only: the plan is `model … --dry-run`, so a refusal shows at
#                                             queue time. --clear drops the record (the transcript
#                                             decides again at the next relaunch; nothing relaunched). model.sh's --record-only,
#                                             and --dry-run are not queue arguments. Switched in place first:
#                                             a pane that is idle with an empty input box is switched IN PLACE (/model and
#                                             /effort typed into it, the saved defaults in the lane's settings.json put back), its
#                                             conversation process kept; any other pane, and any failure, is relaunched. The asking
#                                             session may name itself: the runner is the sala-op unit, outside every pane (no TMUX_PANE),
#                                             so once the asker's turn has ended it is switched in place like any idle pane, else
#                                             model.sh relaunches it through `revive --force --only` (a busy one is handed to the retry
#                                             worker and relaunched once idle); `op` tells the hearer so when it is the target.
#   provision [--only STEP[,STEP…]] [HOST…]
#   spawn NAME --project <page key> --role back|none [--surface sala|slack] [--mandate FILE|TEXT] [--lane L] [--model M] [--effort E] [--cwd DIR] [--no-confirm]
#                                             (--role none: a session to work with, on no agents map: nothing is registered, it starts in $HOME with the front rules and no mandate is required)
#                                             a project agent's session (lib/spawn.sh): the one path a web request
#                                             takes. Checked here before anything is written: the name (sala's rule: lowercase,
#                                             digits, dashes, ≤48), the page key's shape, the role, the surface (slack only with the front role: an agent
#                                             that answers the owner's Slack app messages, started in the directory SALA_SLACK_CWD names), a mandate for a back agent, the
#                                             lane; the plan is `spawn … --dry-run`, which reads stackshot's project record
#                                             for the name — a name not on the record (and given no --role and --mandate to register it with) refuses the operation with
#                                             exit 3 and the `REGISTER:` line with stackshot's register command printed unindented after the refusal (exit 6 when the
#                                             record cannot answer: missing, stale or unreadable), so the web layer can show the command.
#                                             THE MANDATE'S TRANSPORT: a TEXT mandate (--mandate or --prompt) is written at queue
#                                             time to $SALA_STATE_DIR/mandates/<id>-<name>.md and the marker carries that path as
#                                             the argument (an arg= line holds one line; a mandate's newlines, quotes, non-ASCII text
#                                             and a leading dash all survive as bytes in the file); a readable FILE given is
#                                             passed as it is. The file is never moved with the marker: the session reads it at
#                                             its first prompt, after the operation has ended. A refused or cancelled operation's
#                                             file is removed. At run time a spawn that exits 3 or 6 (the name is not registered with stackshot, stackshot would not register it, or its project
#                                             record could not answer) is stuck with no claude -p (only stackshot can register the agent, or the record has to be fresh).
#   spawn NAME --side (--fork-of AGENT | --project <page key> --item NAME#N (or board#N)) [--item NAME#N (or board#N)] [--agents A,B] [--mandate FILE|TEXT] [--lane L] [--model M] [--effort E] [--cwd DIR] [--no-confirm]
#                                             a side conversation (lib/spawn.sh A SIDE SESSION, docs/side-sessions.md): a
#                                             short-lived session on no page's agents map, a fork of a running agent's conversation
#                                             (--fork-of) or a fresh one about a board item (--project --item, --agents the item's
#                                             involved agents, passed in by the caller). Checked here before anything is written: the
#                                             name (an agent name containing -side-), exactly one of --fork-of and --project, the item's
#                                             shape (NAME#N, or board#N), the agents' shape, no --role; the plan is `spawn … --dry-run`, which
#                                             finds the agent to fork and the project's page. No quiet watch, no auto-retire, no cap: it
#                                             retires only on the owner's word, through `retire`, which refuses it until `sala side done`
#                                             wrote its marker (--skip-writeup the one bypass; lib/retire.sh).
#   reboot                                    the clean reboot protocol (`reboot --go`), with the owner's words (required, no reason door);
#                                             refused while another reboot is queued or running, or `reboot --status` shows a broken
#                                             hook; SALA_OP_REBOOT=off is the owner's kill switch.
#   poweroff                                  the same protocol ending in a power-off (`reboot --go --poweroff`): the box stays off until
#                                             someone powers it on, and its boot half then resumes everything. The same family as reboot in
#                                             every rule above (the owner's words, one at a time across both verbs, the blocker check, the
#                                             kill switch SALA_OP_REBOOT=off).
#
# THE MARKER: one file per operation under $SALA_STATE_DIR/ops/<id>.op (<id> = <epoch>-<pid>), key=value lines: id, time, from
# (who heard the owner), words (the owner's words verbatim, one line), verb, one `arg=` line per argument in order, state (queued ·
# running · waiting · done · stuck · absorbed · cancelled); the tick adds unit, started, boot, par and keys when it starts one; the runner adds pid, set, waiter, helper,
# absorbed (one per operation folded in), ended, result. An ended marker moves to ops/done/ and is never deleted here.
# A call refused at queue time leaves one `op refused: <verb> by <from>: <reason> — "<words>"` line in the op log (op_refused_exit), stderr unchanged.
# A marker with no words is refused, except one sala writes itself (--auto, refused under a Claude process): a session
# queues only what the owner said, with the owner's words on the marker, and a relayed message is never the owner's words. Which verbs may go without them is THE WORDS POLICY (below, op_words_policy); the two doors are THE THROWAWAY DOOR here and THE REASON DOOR there. THE THROWAWAY DOOR
# (a session ends its own: the session that started a throwaway may end it with no words, and retiring a throwaway must
# never need the owner): `retire NAME --from YOU` with no words is queued when NAME is a THROWAWAY (op_own_target_ok:
# a live registry row of exactly that name, no project, no role, not a side session, not named on a project's agents map, not YOU)
# and YOU may end it: its spawner (spawned_by = YOU); or any session when NAME has no spawner on its row or the spawner is no longer a live session (a renamed spawner counts
# as not live), AND NAME is a throwaway's name (scratch-*, *-check-*, *-test-*, *-probe-*; the name alone is never enough, it only opens that door).
# THE THROWAWAY TAG (a throwaway carries a tag set at spawn, and any session may retire a tagged one at any time between
# turns): a bare `sala spawn` writes throwaway=1 onto the row (lib/spawn.sh; lib/sessions.py clears it when the row gets a project, role or side
# mark), and ANY live session (not the row's own) may then end that row with no words, whoever started it, whether or not the spawner
# is live, whatever the name; the name pattern and the spawner-gone condition no longer apply to a tagged row. Between turns is retire's own idle
# check (is_idle_reason: the registry's busy record, else the pane guesses): the plan (`retire NAME --dry-run`) refuses a pane mid-turn before anything is
# queued, and the runner's `salamander retire` refuses one that became busy since; a no-words retire carries no --busy, so a busy tagged throwaway ends
# stuck with nothing ended, and the asker queues it again once idle. A tag opens only the door: the project,
# role, side, self and agents-map refusals all still apply to a tagged row. A row WITHOUT the tag (made before it) keeps the earlier rules
# above, spawner / any session with no live spawner and a throwaway's name, so nothing live loses the path it has. The agents-map check
# FAILS CLOSED for the tag and any-session doors: the project record (stackshot's projects.json, fresh within SALA_PROJECT_RECORD_MAX_AGE) must say NAME is on no project's
# agents map, and when it cannot answer (missing, stale, unreadable) the retire is refused (only the spawner door goes on without an answer:
# its row is the proof); no page is asked instead. NO bypass flag (--busy, --skip-writeup, --self, --leave-items, the old --force), NO --keep-web and NO --id with no words (they are retire's bypasses, and a bypass takes the owner's words): refused at queue time and again by the
# runner. The CALLER is placed by process ancestry, not by TMUX_PANE or --from, which a caller can set to anything: the tmux session whose
# pane holds this call, with a Claude Code process on the way up (comm claude AND an exe under the account's Claude install folder, never the
# name alone), must be YOU, and a call with no such pane (a plain shell, a detached or orphaned job, a symlink to bash named claude) is refused,
# a human in a plain shell passing --words. The target is bound to its row by the process: EVERY process in every pane of NAME must carry the row's
# id as SALA_SESSION_ID, or ALL carry none (a pane from before ids, or a row with no id) and a trusted Claude Code process is among them, AND then
# the name must be a throwaway's and a fresh answer must say it is on no agents map, whichever door let YOU in (nothing but the name binds such a pane,
# so a session renamed onto a dead throwaway's name is not it); the marker stores the row id (ownrow=) and op_run checks all of it again before it
# ends anything, going stuck on a mismatch, at once and with no claude -p helper: the helper's tools include salamander retire, which has none
# of these checks; a process that exits between the listing and the read of its environment is skipped). The marker then carries nowords=words: none
# (throwaway, <rule>) in place of the words, and the log, the post and the hearer's line say so. Every other case keeps the refusal. A second operation
# of ANOTHER verb naming a session already queued, running or waiting is refused (two drivers on one pane); two of one verb
# are not (two recycles fold, a second retire finds the first's result) — except two spawns of one name, refused too, since
# the first makes the session and the second can only fail on it (op_conflict_with).
#
# THE WORDS POLICY (op_words_policy VERB ARGS… → OP_POLICY, the one place that says what a marker with NO words needs; op_main asks it when the call carries no --words,
# and op_run asks it again before it runs a marker that has none). THE PRINCIPLE: words only where the call is truly the owner's, i.e. it loses work, costs money or changes
# what the owner sees; a step that restores or retries is the system's own and needs only a reason on the record. Three policies:
#   owner       the owner's words, verbatim, on the marker; with none the call is refused (the generic "no --words" refusal). Every verb but the two below.
#   throwaway   retire: the door above (op_own_retire_ok): a throwaway ends with no words, nothing else does.
#   reason      revive, restore, sleep and wake: THE REASON DOOR below.
#   verb         policy      why
#   recycle      owner       relaunches every pane (interrupts every session's turn; --update also changes the CLI the owner sees)
#   update       owner       changes the CLI on boxes (what the owner sees), then relaunches the panes
#   revive       reason      with --only NAME…: it restores or retries a session, and revive's own idle guard (/exit only after 10 s idle, no child process, no recent task
#                            output) cannot lose a working pane; with no --only (a sweep of every pane) it is a recycle's relaunch: owner
#   restore      reason      with --only NAME…: it brings back a session whose tmux session is gone (a stopped scope, a crash) from its pane-map row and resumes the conversation it already had, through
#                            revive's own guards (the duplicate-conversation guard, the inbox hold); it creates a tmux session and nothing else, so a reason on the record is enough. No sweep (--missing) and no --force
#   sleep        reason      with --only NAME…: it ends the claude of a session that is idle with nothing in flight (sleep_ready, lib/wrapup.sh, asked again by the verb itself in the unit) and keeps its tmux session, its row and
#                            its conversation: nothing is lost and a wake resumes it; never a front agent. No flag, no sweep
#   wake         reason      with --only NAME…: it resumes a sleeping session's own conversation through revive's guards, as restore does for a session whose tmux session is gone; no flag, no sweep
#   retire       throwaway   ends a session for good: a throwaway holds nothing of the owner's; any other session may hold work, so it takes the owner's words
#   retire-machine owner     deletes a machine's records and files from this box (each backed up first)
#   close-shell  owner       ends a tmux shell that may be running a command of the owner's
#   forget-row   owner       drops a pane-map row (a record the owner may still want)
#   move         owner       stops the session's claude and hands the session to another machine
#   rename       owner       changes the names the owner sees (board, links, Slack)
#   lane         owner       moves sessions between plans (limits and cost)
#   model        owner       changes what a session costs and how it works
#   provision    owner       changes a machine's configuration
#   spawn        owner       starts a session (cost, and a new name the owner sees); the one exception is THE AUTO SPAWN DOOR below (policy `auto`, op_words_policy): the exact shape sala builds itself, from the stackshot server only
#   reboot       owner       the whole box goes down: only the owner's own words
#   poweroff     owner       the whole box goes down and stays down until someone powers it on: only the owner's own words
# A new verb is `owner` until a line here says otherwise; a verb moves to `reason` or `throwaway` only with the principle above and its own re-check in op_run.
# THE AUTO SPAWN DOOR (stackshot's server starts a scoped engineer for a lead whose open item stalls; docs/stackshot-contracts.md, interface 42): `spawn --auto --item NAME#N --project KEY --lead NAME --from stackshot-auto`,
#   no --words, --name, --mandate or --lane (sala fills them). Queued only when ALL hold (checked again by the runner, op_auto_run_ok); a refusal queues nothing, spawns nothing and exits with its own code:
#   The switch (SALA_OP_AUTOSPAWN), the allowed peers (SALA_OP_AUTOSPAWN_FROM, never loopback or an address of this box) and the caps and TTL are read ONLY from the sala config file at its fixed path
#   (~/.config/salamander/config of the account in the password database; op_auto_conf), never from the environment, SALA_CONFIG or XDG_*: the refusal says when one of those is set and ignored.
#   The runner asks the config file again, and that the peer recorded at queue time is still an allowed one (op_auto_run_ok). What stays true: a session of the account that can ssh from the stackshot
#   server's address back to this box, or edit the config file, is trusted the same way every `sala op` caller is trusted today (the guard is the hooks and the verifier, not a user boundary);
#   so is a same-user caller who can set SALA_STATE_DIR: it can move the caps' counters (the marker folder and the log live under it), the same trust as every sala op caller.
#   10  the door is closed: SALA_OP_AUTOSPAWN is not on in that file (default off), --from is not exactly `stackshot-auto`, SALA_OP_AUTOSPAWN_FROM is empty or local or does not name the call's ssh source (the peer address systemd-logind recorded for the call's ssh login, whose sshd session leader must be an ancestor of the call; never the caller's own SSH_CONNECTION; none: refused; a failed spawn that left a live session keeps its marker until that session is gone),
#       or the call runs in a session's pane (process ancestry, TMUX_PANE or a claude above it): the door is for the server only, and --auto on a spawn is this door and nothing else
#   2   the call's shape is wrong (a flag other than --item, --project, --lead; one missing; --words; a bad item id, page key or name): the refusal prints the right shape
#   12  the item already has an auto engineer (a marker with that item)      11  the project has SALA_OP_AUTOSPAWN_CAP_PROJECT (1) or all projects together SALA_OP_AUTOSPAWN_CAP_TOTAL (4) engineers
#   13  the lead is on the agents map of neither the project nor its hub page (or the record cannot say)      14  the lead has no lane row      15  no free engineer name (sala spawn --suggest-name --project KEY --role back)
#   sala builds the rest: the name <lead>-N (sala spawn --suggest-name --project KEY --role back --numbered-of LEAD: N the lowest number from 2 that is free; the base is the lead's name, minus a trailing -<digits> only when what is left is itself on the project's agents map), role back, the LEAD'S OWN LANE (--lane), its OWN MODEL AND EFFORT (--model, --effort: read from its row in the models table at queue time; none recorded, no flag), and a mandate TEXT made from lib/templates/auto-engineer-mandate.md that names the one item. Its first line, the one stackshot lists the engineer with, is the lead's own mandate line from the project record + " (scoped to one item)" (none recorded: "<lead> engineer (scoped to one item)"), so the lead's builder words (build, maintain, merge, engineer) carry over.
#   The spawn then goes through the normal queue and the spawn gate (it registers the name with stackshot). The policy is `auto` in op_words_policy: the marker validates with no words only for exactly
#   NAME --project K --role back --mandate M --lane L [--model M] [--effort E], from stackshot-auto, with the marker $SALA_STATE_DIR/auto/<name> (item, project, lead, name, lane, ts, op) sala wrote at queue time; the caps count those markers. A cap in the config that is not a whole number above 0 is the default (1, 4) with one op log line, never unlimited.
#   The sweep (before the count): a marker whose session is live stays; with none live it goes when its operation ended (done, stuck, cancelled or failed), else after SALA_OP_AUTOSPAWN_TTL_MIN. A refusal's op log line also carries `(caller pid= ppid= parent= uid= user=)`.
#   A spawn that does not happen (a failed or cancelled operation, a refused plan) removes its marker. One line per queued spawn goes to $SALA_STATE_DIR/autospawn.tsv (ts_iso, verb, item, lead, name, lane, op_id, autopeer; the header once)
#   and the op log's queued line carries `auto item NAME#N (peer ADDR)` (a refusal line is unchanged). `op --plan spawn --auto …` runs every check and writes nothing.
#   THE AUTO RETIRE (the same switch; it ships off with the spawn): `retire NAME --auto --item NAME#N --from stackshot-auto`, no words, no other flag. The door's checks above (switch, --from, ssh source, never a pane) hold, and NAME must be an auto engineer with a marker whose item is exactly --item (16) and a live session (17). The marker is bound to the tmux session id it was written for (its tmuxid line, added when the spawn is done): a replaced session under the same name, or a marker with no tmuxid line (an engineer spawned before this rule: it cannot be auto-retired until it is respawned), is refused with 16 at the door, skipped by the tick, stuck by the runner, and checked again once the recycle lock is held (stuck, nothing ended);
#   retire's own guards still run (an idle pane, no open board items it moves, never --busy or --leave-items). The marker carries autoretire=NAME and is judged again by the runner (op_auto_retire_run_ok); a finished retire frees the place (the marker goes). One line per queued retire goes to autospawn.tsv (verb retire).
#   A stuck auto retire is never posted (op_auto_stuck): the tick queues it again while its conditions below still hold; the engineer's lead is told once, and nothing is said when the session is busy or still moves open items.
#   THE IDLE TICK (op_auto_idle_tick, sala-watch, before the queue): an auto engineer whose session has been idle SALA_OP_AUTOSPAWN_IDLE_MIN minutes (30; the registry row's statusUpdatedAt, status idle) and whose item the board says is completed is retired by the tick itself, as --from sala-watch
#   (the tick's call is a shell variable set inside its own subshell, never one in the environment: op_auto_door refuses sala-watch from anywhere else). An item that is open, unknown or cannot be read retires nothing. A look at the board is repeated after 5 min, a retire after 30 min.
# THE REASON DOOR (a session revives sessions with no words): `revive --only NAME [--only NAME]… [--force] (--item NAME#N (or board#N) | --why "<reason>") --from YOU`, queued when ALL hold:
#   1. the arguments are one or more `--only NAME` and at most `--force`, nothing else: no sweep (no --only), no --rescue, no --lane-default, no other flag (--force is allowed:
#      without it revive skips a pane already on the current CLI, and a session alive but not working needs it);
#   2. the reason is `--item NAME#N (or board#N)` (the format only: stackshot has no item lookup the client could ask, so whether the item exists or names this session is NOT checked; a
#      deliberate limit) or `--why "<text>"` (one line, three words or more, at most 200 characters), one of the two, never both, never with a verb other than revive;
#   3. YOU (--from) is the session whose pane holds this call by PROCESS ANCESTRY (op_caller_is, the helper retire's door uses: a Claude Code exe under the account's
#      install folder on the way up to a pane, never TMUX_PANE or --from), and, while SALA_OP_REASON_FROM names sessions, one of them (empty, the default: any live Claude session);
#      a plain shell, a detached job and --auto are refused (a human in a plain shell passes --words);
#   4. every NAME is a live Claude session of the registry under exactly that name and not YOU (a session's own revive stays the owner's).
# The marker then carries `item=` or `reason=` (not why=: that key is the stuck handler's), one `ownrow=` per NAME (the registry row ids, in the order of the --only), and
# `nowords=words: none (board#N: revive of one session)` / `words: none (reason: …)`; the log, the post, the hearer's line and `op --list`/`--status` show it. With --words,
# --item/--why are only recorded. op_run asks again before it relaunches anything (op_reason_run_ok): the marker's reason, only --only and --force, a row id per name, the sender still
# allowed, every row still the live one it was queued for, not the sender; a mismatch is stuck at once with nothing run and no claude -p helper (as for retire).
# THE SAME DOOR FOR restore: `restore --only NAME [--only NAME]… (--item NAME#N (or board#N) | --why "<reason>") --from YOU`, with the same reason, the same placement of YOU by process ancestry and the same
# SALA_OP_REASON_FROM; it differs in the arguments (--only NAME only: no --force, no --missing) and in the target. A NAME is a row of the pane map whose tmux session
# does not exist and whose conversation is live nowhere else (restore_check, common.sh: also the verb's own --dry-run, which is the plan), not the Remote Control session, not one sala leaves alone
# (SALA_NO_RELAUNCH) and not YOU (op_restore_target_ok). A session whose tmux session exists is revive's business: the plan says so. The marker binds the target by the row's conversation id (`ownrow=`, one per NAME);
# op_run asks again (op_reason_run_ok) and goes stuck with nothing recreated when a row is gone, replaced by another conversation, or its tmux session came back. The runner runs the plain verb, `salamander restore NAME…`,
# inside its sala-op-<id> unit: ops_guard and fleet_guard admit it by the unit (op_unit_caller), exactly as for every queued verb, so there is no flag, environment marker or other way in for a session; a raw `sala restore`
# from a Claude session is still refused, and the refusal points to this verb.
# THE SAME DOOR FOR sleep AND wake: `sleep|wake --only NAME [--only NAME]… (--item NAME#N (or board#N) | --why "<reason>") --from YOU`, with the same reason, placement of YOU and SALA_OP_REASON_FROM; the arguments are
# `--only NAME` only. A sleep NAME is a live registry row under exactly that name, not the Remote Control session and not YOU (op_sleep_target_ok; whether it is ready, idle and not a front agent is
# sleep_ready's, shown by the plan, sleep --dry-run, and asked again by the verb itself in the unit); a wake NAME is a sleeping session of the pane map (is_sleeping), not YOU (op_wake_target_ok). The
# marker binds the target by `ownrow=` (a sleep: the registry row id; a wake: the row's conversation id); op_run asks again (op_reason_run_ok) and goes stuck with nothing done when a row was replaced.
# THE ASKED SLEEP: a sleep that needs the owner's words has no reason door. `sleep --project KEY --words …` runs `sleep --project KEY --asked` (lib/sleep.sh): a whole project, front agents too, with no
# quiet rule and no settle time; it is solo (the sessions are known only when it runs) and holds the recycle lock. And `sleep --only NAME --words …` may name YOU: a reason-door sleep of YOU is
# still refused (op_sleep_target_ok), a words sleep is not. The asking session being one of the sleepers, the runner (outside every pane, SALA_OP_ID and SALA_OP_FROM set) waits for its turn to end
# (however long it runs: THE ASKER'S OWN TURN, below; one run waits SALA_SLEEP_ASKER_WAIT, 90 s), then sleeps everything with the asker last; the plan says "the asking session sleeps once idle". The result line into the asker's inbox is not
# sent once it sleeps (op_finish): it would wake it; the post stands.
#
# THE PLAN comes first: `op` runs the verb's own dry run (retire --dry-run, rename --dry-run, lane --dry-run, revive --dry-run
# for a recycle's sweep and a revive) and prints it to the hearer; a dry run that refuses — no such session, an ambiguous
# name (retire's rule), a pane that is not idle — refuses the operation before anything is queued. update and provision
# check their hosts against SALA_FLEET_HOSTS and this box (no ssh at this point: a sleeping laptop is not a wrong target);
# reboot and poweroff print `reboot --status` (its --dry-run is the full acceptance test, which pauses and drains). Then the marker,
# then sala-watch.service is started (`systemctl --user start --no-block`), so the operation begins within seconds and not
# at the timer's next tick; a tick already running gets a one-off `watch --ops` 10 s later (systemd-run --on-active).
# When an operation ends (op_finish, or its runner's exit, whatever state it leaves) and another is still queued, one
# `watch --ops` follows SALA_OP_KICK_END (5) s later as the unit sala-op-kick-end (a second request while it is pending is
# refused by systemd; an empty queue schedules nothing), so a burst runs back to back and not one operation per 2-min tick.
#
# THE DRIVER AND THE PARALLEL RULE: `watch` (op_tick, under the
# queue's own flock) starts each operation as its own transient unit sala-op-<id> (KillMode=process: the relaunch's detached
# driver outlives the unit's main process, as AUTO-RECYCLE's does), the oldest queued first. WHAT RUNS BESIDE WHAT is declared by
# each verb in its own branch of op_shape, never by a check beside it: OP_PAR=solo (the default: a verb that says nothing, and
# any marker the table cannot parse, runs ALONE) or OP_PAR=par with OP_KEYS, the session names the verb touches (OP_TARGETS when
# it sets none). Today par are spawn, retire and rename, and only where every name is a tmux session name the tick can compare
# as it stands: a retire by --id (the conversation id is resolved at run time) is solo. recycle, update, revive, provision, lane (any form),
# model (any form), reboot and poweroff are solo: they relaunch panes under the exclusive recycle lock, or write the config. The tick
# (op_tick_locked) applies the declarations in one pass, in queue order: it starts a par operation when fewer than
# SALA_OP_PARALLEL (3; 1 = one at a time, as before) are running, no solo one is running, and none of its names is held by
# a running or waiting operation or by an older queued one that could not start (a name's operations keep their order); it
# starts a solo operation only when nothing is running, and a solo one that must wait for running operations stops the pass,
# so nothing younger starts behind it and it is not starved. The class and names are put on the marker at the start (par=,
# keys=): a running marker without them (an upgrade mid-run) counts as solo. A recycle about to start absorbs every queued
# recycle and every queued update of this box alone: their flags fold into it, their markers end as `absorbed` with
# `into=<id>`, their hearers are told. Inside the unit the runner takes the recycle lock (fd 9, common.sh) before any verb:
# EXCLUSIVE for a solo operation, held through one that takes none itself (lane default, a provision
# of named boxes, reboot, poweroff) and given back at once to one that does (recycle, revive, update's local leg, a lane switch, a
# model switch, a whole-fleet provision, with SALA_LOCK_WHO=op-<id> and a 10-min wait for a relaunch already running);
# SHARED (flock -s, recycle_lock_shared) for a par one, so several run side by side while a relaunch driver, which
# takes it exclusively, still waits for them all and they for it. What the par verbs share, and what protects it, is named in
# tests/opparallel.sh (the pane map, the lane and model tables, the sessions registry: flock + temp file and mv in common.sh;
# the resurrect save: the snapshot lock, taken by spawn too). fleet_guard and ops_guard admit a caller inside a sala-op-<id>
# unit (op_unit_caller, common.sh) — a guard against accidents, as now; the Bash guard hook
# still denies the raw commands.
#
# THE LINKED VMS (docs/recycle.md): with SALA_OP_VM_RUN set, the runner of a recycle asks every VM of SALA_PEERS_FILE side by side, as it starts the local one, to queue
# the same recycle (`<SALA_OP_VM_RUN> <vm> env SALA_OP_NO_VMS=1 sala op recycle … --from NAME --stdin`, the words on stdin, never in argv; each call SALA_OP_VM_TIMEOUT s).
# Each outcome is a `vm=` line on the marker and part of the result: queued · refused · unclear (a `queued op` line with a failing exit) · unreachable (exit 255, or no
# answer in time) · `no outcome recorded` when the operation ended first. SALA_OP_NO_VMS in the VM's call puts novms=1 on its marker, so a VM never fans out again. Unset: nothing of this runs.
# THE CALL IS MADE ONCE, BY THE RUNNER ALONE: from the unit sala-op-<id> of that id, for a marker that is running, claimed on the marker (vmasked=) before the first VM
# is asked; a later `op --run` of the id, or one from anywhere else, asks nobody. WHAT A VM WRITES IS NOT TRUSTED: the last 16 KB are kept; of them a fixed outcome, the
# exit code and at most 80 letters, digits, commas, underscores and hyphens of its reason, marked as the VM's own and put after the owner's words.
#
# THE RESULT: a verb that exits non-zero is stuck. A relaunch verb's end is the lock freed (the sweep and, from a pane, the
# self-worker done); its set (common.sh, "recycle sets") then says: closed with nothing given up → done; closed with a pane
# given up → stuck; panes still outstanding (a retry worker, the deferred list) → `waiting`, and a detached waiter judges
# the set once it closes (up to the retry window and 15 min). NO ALARM FOR WHAT SALA STILL HANDLES: when every pane that is
# not back is on the deferred list (still outstanding at the waiter's deadline, or given up only at that list's limit), watch
# relaunches it once it is free, so the operation ends done (⚠️, those panes named), with no claude -p; stuck is for a pane
# nothing brings back. The queue goes on meanwhile: a later operation waits only for
# the lock. Every result is one short post (✅ done: ONE line · 🚨 stuck: the headline, one plain sentence of why, who asked and
# the log; THE OP POST, above op_finish) and one line into the hearing
# session's inbox (its messaging socket, as `sala note` delivers; when it is not live, the line goes to <name>-main with
# `[for <owner>]` first: with SALA_CHAT_SESSION set, only while that one is live with role front (the session the setting names is
# no fallback); unset, unless its role is back. The op log says `reply: … sent to …`, or `reply FAILED` when nobody was told and
# the post stands; sala-watch, sala-web and a plain shell are no session and tell nobody), then the archive. The same end is reported once to stackshot (`client.py event --kind fleet_op`, op_event,
# THE OP-END EVENT above op_finish): a failure of that report is a line in the op log and nothing else.
#
# A runner that ended without a result (its unit gone, no pid alive, the marker still `running`) is found by the next tick
# and handed to the stuck handler as a unit of its own (sala-op-<id>-stuck; never inside the tick: sala-watch.service is a
# oneshot whose leftover processes die with it); a reboot's or power-off's runner gone with the boot id changed is the box back: done.
# A reboot or power-off that is only queued (reboot.sh, power_queued) is not done: its runner waits (op_queued_wait).
#
# STUCK: at most one `claude -p` per operation (SALA_OP_STUCK=on), started by the runner on the SALA_JOB_LANE lane (subscription-1 is env -u
# ANTHROPIC_API_KEY -u ANTHROPIC_CUSTOM_HEADERS -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CONFIG_DIR), default permission mode (no
# bypass flag: a prompt it meets ends it), --allowedTools limited to sala's verbs and read-only inspection, --max-turns and a
# wall clock (SALA_OP_STUCK_TURNS, SALA_OP_STUCK_TIME), with a brief of the operation, the log tails and what was already
# tried. It ends with one line, `SALA-OP: done <what>` or `SALA-OP: stuck <why>`; a `done` is checked where sala can (the
# retired session gone, the renamed one live, the default lane set) and trusted otherwise. If it does not finish the
# operation, the operation is stuck: posted once (the helper's own stuck line, cut to one plain sentence, is the post's why line;
# the exact failure stays in the log and the hearing session's message), told to the hearing session, archived; nothing
# retries it by another route. The tests stub the command (SALA_OP_CLAUDE), so no suite ever calls the API.
#
# Sourced by bin/salamander (op_main) and by lib/watch.sh (op_tick).

: "${SALA_OP_REASON_FROM:=}"                                   # who may use the reason door (a revive with no words and a reason): empty = any live Claude session, else a space-separated allow list of session names (THE WORDS POLICY, the header)
: "${SALA_OP_SHELL_THROWAWAY:=off}"                      # on: a call no Claude session makes may end a throwaway with no words (THE SHELL DOOR); a builder machine's
: "${SALA_OP_QUEUE:=on}"                                   # watch: run the queue (off: markers wait, nothing starts)
: "${SALA_OP_REBOOT:=on}"                                  # `op reboot` and `op poweroff` are queued (the owner's words required); off: both refused (kill switch)
: "${SALA_OP_LOCK_WAIT:=600}"                              # seconds the runner waits for a relaunch that holds the recycle lock
: "${SALA_OP_SWEEP_WAIT:=1800}"                            # seconds the runner gives a relaunch's sweep (the lock to free)
: "${SALA_OP_VM_RUN:=}"                                     # the command `<cmd> <vm> <argv…>` that runs argv as the sala account in a linked VM (THE LINKED VMS, the header); empty: a recycle reaches this machine only
: "${SALA_OP_VM_TIMEOUT:=60}"                              # seconds each VM is given to queue its recycle
: "${SALA_OP_RENAME_WAIT:=8100}"   # seconds the waiter gives a rename's background worker (its 2 h of tries, a quarter hour over)
: "${SALA_OP_SETTLE_WAIT:=$((SALA_RETRY_WINDOW + 900))}"   # seconds the waiter gives a set with panes outstanding
: "${SALA_OP_KICK_END:=5}"                                 # seconds after an operation ends before the next queued one is looked for (op_kick_end); the timer's 2 min is the backstop
: "${SALA_OP_EVENT_TIMEOUT:=30}"                           # seconds the end-of-op report to stackshot (client.py event) is given; a slow one is logged and dropped
: "${SALA_OP_PARALLEL:=3}"                                 # operations running at once, at most, and only parallel-safe ones side by side (the header); 1 = one at a time
: "${SALA_OP_POLL:=5}"                                   # seconds between the runner's looks at the lock, the waiter's at the set
: "${SALA_OP_RETRIES:=3}"                                   # THE RETRY: how many more times sala runs an operation of SALA_OP_RETRY_VERBS again after a failure that can pass on a retry (0 = never); the delay before the n-th retry is SALA_OP_RETRY_DELAY x 2^(n-1)
: "${SALA_OP_RETRY_DELAY:=60}"                             # seconds before the first retry (then twice as long each time: 60, 120, 240)
: "${SALA_OP_ASKER_WINDOW:=7200}" "${SALA_OP_ASKER_DELAY:=30}"  # THE ASKER'S OWN TURN: how long after queueing a sleep or retire waits for the session that asked, and the pause between two runs
: "${SALA_OP_RETRY_VERBS:=spawn sleep wake}"               # the verbs whose run is safe to run again (a repeat of one that did not finish changes nothing it did not change the first time)
: "${SALA_OP_STUCK:=on}"                                   # a stuck operation gets one claude -p
: "${SALA_OP_CLAUDE:=}"                                    # the command that claude -p runs as (the tests: a stub); empty = SALA_CLAUDE
: "${SALA_OP_STUCK_TURNS:=25}"                             # its --max-turns
: "${SALA_OP_STUCK_TIME:=1200}"                            # its wall clock, seconds
: "${SALA_OP_HELPER_CWD:=$HOME}"                           # where it runs
: "${SALA_OP_HELPER_TOOLS:=Bash(sala:*),Bash(salamander:*),Bash(tmux list-panes:*),Bash(tmux list-sessions:*),Bash(tmux display:*),Bash(tmux capture-pane:*),Bash(tail:*),Bash(cat:*),Bash(ls:*),Bash(ps:*),Bash(grep:*),Read,Grep,Glob}"
SALA_OP_DIR="$SALA_STATE_DIR/ops"; SALA_OP_DONE="$SALA_OP_DIR/done"; SALA_OP_LOG="$SALA_LOG_DIR/salamander-op.log"
SALA_MANDATE_DIR="$SALA_STATE_DIR/mandates"   # a queued spawn's TEXT mandate, as a file the session reads (THE MANDATE'S TRANSPORT, the header)
SALA_AUTO_DIR="$SALA_STATE_DIR/auto"; SALA_AUTO_TSV="$SALA_STATE_DIR/autospawn.tsv"; SALA_AUTO_TEMPLATE="${SALA_ROOT:-${BASH_SOURCE[0]%/*}/..}/lib/templates/auto-engineer-mandate.md"   # THE AUTO SPAWN DOOR: a marker per engineer, one TSV line per spawn, the mandate's template
SALA_OP_VERBS="recycle update revive restore sleep wake retire retire-machine close-shell forget-row rename lane model provision spawn reboot poweroff move"
# THE FLAGS OF THE QUEUE VERBS (SALA_OP_VERBS), one line per verb. First field: the flags the queue takes (`sala op <verb> …`).
# Second: the flags on the verb's usage line in `salamander --help` that only a direct call takes, so the queue refuses them.
# A name ending in = takes a value. A flag added to a verb goes on its line here; tests/op.sh holds this table, the queue, the
# help and the parsers together. For a verb whose queued flags are all switches, op_shape accepts from this table and words its
# refusal from it; a verb with value flags or positional rules keeps its own branch there.
# op_verb_flags_r <verb> → 0 with OP_FLAGS_QUEUED and OP_FLAGS_DIRECT (space-separated); 1 for a verb with no line here
op_verb_flags_r() {
    case "$1" in
        recycle)        _op_flags "--update --force"  "--when-idle --from= --change= --list --cancel" ;;
        update)         _op_flags "--fleet"  "--check" ;;
        revive)         _op_flags "--only= --force --cwd="  "--dry-run --lane-default --rescue --save-map --map-history --self" ;;
        restore)        _op_flags "--only="  "--missing --dry-run" ;;
        sleep)          _op_flags "--only= --project= --for-move="  "--dry-run --list --json --candidates --pin= --why= --unpin= --pins" ;;
        wake)           _op_flags "--only= --cwd="  "--dry-run" ;;
        retire)         _op_flags "--id= --keep-web --busy --skip-writeup --self --leave-items"  "--dry-run" ;;
        retire-machine) _op_flags "--also="  "--dry-run" ;;
        close-shell)    _op_flags "--busy"  "--dry-run" ;;
        forget-row)     _op_flags ""  "--dry-run" ;;
        move)           _op_flags "--to="  "--dry-run --settle" ;;
        rename)         _op_flags ""  "--dry-run" ;;
        lane)           _op_flags "--all --skip-connector-check"  "--dry-run --rescue --json --write --migrate" ;;
        model)          _op_flags "--effort= --clear"  "--dry-run" ;;
        provision)      _op_flags "--only="  "--check --settle --waiting --sets" ;;
        spawn)          _op_flags "--project= --role= --surface= --mandate= --brief= --prompt= --lane= --model= --effort= --cwd= --no-confirm --side --fork-of= --item= --agents="  "--dry-run --fork= --suggest-name --prefix= --new --list" ;;
        reboot)         _op_flags ""  "--dry-run --go --poweroff --status --resume" ;;
        poweroff)       _op_flags ""  "" ;;
        *) return 1 ;;
    esac
}
_op_flags() { OP_FLAGS_QUEUED=$1; OP_FLAGS_DIRECT=$2; }
# op_takes <arg> → 0 when <arg> is a switch among OP_FLAGS_QUEUED (one word starting --; a value flag's name is not a switch)
op_takes() {
    case "$1" in *[[:space:]=]*) return 1 ;; --*) ;; *) return 1 ;; esac
    case " $OP_FLAGS_QUEUED " in *" $1 "*) return 0 ;; esac
    return 1
}
# op_switches_r → OP_SWITCHES, the switches of OP_FLAGS_QUEUED as a refusal words them: "--a, --b and --c only", or "no flags"
op_switches_r() {
    local f last="" head=""
    for f in $OP_FLAGS_QUEUED; do
        case "$f" in *=) continue ;; esac
        [ -z "$last" ] || head="${head:+$head, }$last"
        last=$f
    done
    if [ -z "$last" ]; then OP_SWITCHES="no flags"; else OP_SWITCHES="${head:+$head and }$last only"; fi
}
op_is_reboot_family() { [ "${1:-}" = reboot ] || [ "${1:-}" = poweroff ]; }   # the two verbs that take the whole box down through the reboot protocol: one rule for both

op_log() { local _t; [ -d "$SALA_LOG_DIR" ] || mkdir -p "$SALA_LOG_DIR"; _iso_now_r _t; echo "[$_t] $*" >> "$SALA_OP_LOG"; }   # (no mkdir and date process on every line)
op_dur() { if [ "$1" -lt 60 ]; then echo "$1 s"; else dur_words "$1"; fi; }   # <seconds> → words (the suites run the waits in seconds)
op_say() { local _t; _iso_now_r _t; echo "[$_t] op $1: ${*:2}" >&2; }   # the operation's own log (the unit's stderr and stdout both land there; stderr, so a $(…) never captures it)
op_oplog() { echo "$SALA_LOG_DIR/salamander-op-$1.log"; }
op_web_link() {  # <id> → the address of sala-web's page of that operation's log, or nothing
    # The address is SALA_OP_URL with {id} replaced; unset, it is /op/{id} on the scheme and host of SALA_SESSION_URL. It is a setting of its own because sala-web's own
    # pages need not be where the session links are: behind a front server the session links can sit at its root while sala-web's pages stay under a prefix.
    # sala-web reads SALA_LOG_DIR from sala's default config file (web/src/sala_web/config.py, log_dir; its own environment names no sala setting), so the
    # link is given only when that is the folder this operation's log is in: a CLI-only SALA_CONFIG or SALA_LOG_DIR (a test, a one-off) would otherwise link a page that 404s
    # and only for a log that is there as a regular file, not a link (the page opens it without following one, and answers 404 for anything else).
    # The config is read as text, the SALA_LOG_DIR line the way sala_setting does (web/src/sala_web/config.py), never sourced a second time: its commands ran once, in common.sh
    local id=${1:-} t w="" l=$SALA_LOG_DIR line raw q lp url=${SALA_OP_URL:-}
    if [ -z "$url" ]; then
        t=$(session_url_template); [[ $t =~ ^(https?://[^/?#[:space:]\<\>|]+) ]] || return 0   # no web address: nothing to read
        url="${BASH_REMATCH[1]}/op/{id}"
    fi
    { [[ $url =~ ^https?://[^[:space:]\<\>|]+$ ]] && [[ $url == *'{id}'* ]]; } || return 0   # not an address of one log: the path instead
    lp=$(op_oplog "$id"); { [ -f "$lp" ] && [ ! -L "$lp" ] && [ -r "$lp" ]; } || return 0   # a regular file, not a link, readable (by this user: the page's own user is not known here)
    local cfg=$HOME/.config/salamander/config
    if [ -r "$cfg" ]; then
        while IFS= read -r line || [ -n "$line" ]; do
            [[ $line =~ ^[[:space:]]*(export[[:space:]]+)?SALA_LOG_DIR=(.*)$ ]] && w=${BASH_REMATCH[2]} || continue
            read -r raw <<< "$w" || :; q=${raw:0:1}   # the value, trimmed; the last assignment wins
            if [ "$q" = "'" ] || [ "$q" = '"' ]; then raw=${raw:1}; case $raw in *"$q"*) raw=${raw%%"$q"*};; esac   # quoted: what is inside
            else raw=${raw%%[[:space:]]#*}; read -r raw <<< "$raw" || :; fi                                               # else up to a ` #` comment
            if [ "$raw" = "~" ] || [[ $raw == "~/"* ]]; then raw=$HOME${raw:1}; fi
            raw=${raw//'${HOME}'/"$HOME"}; w=${raw//'$HOME'/"$HOME"}   # (the replacement quoted: with patsub_replacement on, bash 5.2+, a bare & in $HOME would stand for the match)
        done < "$cfg"
    fi
    w=${w:-$HOME/.claude}; case $w in /*) ;; *) w=$HOME/$w;; esac
    { [ "${w%/}" = "${l%/}" ] || [ "$w" -ef "$l" ]; } || return 0
    printf '%s\n' "${url//'{id}'/"$id"}"
    return 0
}
op_out() { echo "$SALA_LOG_DIR/salamander-op-$1.out"; }   # the verb's own output, a copy (the log has it too, between the runner's lines)
op_files() { local f; for f in "$SALA_OP_DIR"/*.op; do [ -e "$f" ] && printf '%s\n' "$f" 2>/dev/null; done; return 0; }   # oldest first: the name starts with the epoch (a glob comes sorted; no ls and sort)
_op_file_r() { if [ -f "$SALA_OP_DIR/$2.op" ]; then printf -v "$1" %s "$SALA_OP_DIR/$2.op"; else printf -v "$1" %s "$SALA_OP_DONE/$2.op"; fi; }   # <var> <id> → the marker's path, no subshell
op_file() { local _of; _op_file_r _of "$1"; echo "$_of"; }
op_val() { local _ovf; _op_file_r _ovf "$1"; _kv_first "$_ovf" "$2"; }    # <id> <key> → the first value
op_vals() { local _ovf; _op_file_r _ovf "$1"; _kv_all "$_ovf" "$2"; }          # <id> <key> → every value
op_put() { local _opf; _op_file_r _opf "$1"; [ -f "$_opf" ] || return 1; _kv_set "$_opf" "$2" "$3" t; }   # (the shell's own rewrite, none when the value stands)
op_add() { printf '%s=%s\n' "$2" "$3" >> "$(op_file "$1")"; }
op_archive() { mkdir -p "$SALA_OP_DONE"; [ -f "$SALA_OP_DIR/$1.op" ] && mv -f "$SALA_OP_DIR/$1.op" "$SALA_OP_DONE/$1.op"; return 0; }   # a spawn's mandate file stays where the session reads it
op_mandate_files() { ls "$SALA_MANDATE_DIR/$1"-*.md 2>/dev/null; }   # <id> → the mandate file(s) a queued spawn wrote (one, or none)
op_line() {  # <id> → "verb args" (the marker read once by the shell, it was a paste, two subshells and four processes)
    local _lf _ll _la="" _lv="" _lseen="" _ln=0
    _op_file_r _lf "$1"
    { while IFS= read -r _ll || [ -n "$_ll" ]; do
          case $_ll in
              arg=*) if [ "$_ln" = 0 ]; then _la=${_ll#arg=}; else _la+=" ${_ll#arg=}"; fi; _ln=1 ;;
              arg) if [ "$_ln" = 0 ]; then _la=""; else _la+=" "; fi; _ln=1 ;;
              verb=*) [ -n "$_lseen" ] || { _lv=${_ll#verb=}; _lseen=1; } ;;
              verb) [ -n "$_lseen" ] || { _lv=""; _lseen=1; } ;;
          esac
      done < "$_lf"; } 2>/dev/null
    echo "$_lv${_la:+ $_la}"
}
op_one_line() { local _s="$*"; _s=${_s//[[:cntrl:]]/ }; while [[ $_s == *"  "* ]]; do _s=${_s//  / }; done; _s=${_s# }; _s=${_s% }; printf '%s\n' "$_s"; }   # (tr and sed, in the shell)
op_hearer() {  # the session that runs this: its tmux session name, else a plain shell
    local s; [ -n "${TMUX_PANE:-}" ] && s=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null) && [ -n "$s" ] && { echo "$s"; return; }
    echo "$_SALA_HN shell"
}
op_from_claude() {  # → 0 when a claude process is among the ancestors (a Claude session's call; ops_guard's walk)
    local p=$$ c np _a _b _c
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do
        c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null || :; [ "$c" = claude ] && return 0
        np=""; { read -r _a _b _c np _ < "/proc/$p/stat"; } 2>/dev/null || :; p=$np   # field 4 of the stat line, as the awk took it
    done
    return 1
}
op_throwaway_name() {  # <name> → 0 when the name is one a throwaway carries by habit: scratch-* (a bare `sala spawn`), *-check-*, *-test-*, *-probe-*
    throwaway_name_p "$1"   # common.sh: the one list, shared with the spawn gate's exceptions (agent_gate_exempt)
}
op_caller_is() {  # <from> → 0 when this call runs inside <from>'s own Claude session, placed by PROCESS ANCESTRY (common.sh ancestry_session, never TMUX_PANE or --from); else 1, the reason in OP_CALLER_WHY
    # The one placement of the caller that every no-words door uses (retire's throwaway door, the item revive): a pane's process in tmux list-panes -a with a trusted Claude Code process on the way up.
    local f=$1 h; OP_CALLER_WHY=""
    h=$(ancestry_session) || h=""
    if [ -z "$h" ]; then OP_CALLER_WHY="sala cannot place this call in a Claude session's pane by its process ancestry (a plain shell, a detached or orphaned process, or no claude above the call): pass --words in a plain shell"; return 1; fi
    if [ "$h" != "$f" ]; then OP_CALLER_WHY="--from is '$f' but this call runs in session '$h': --from is your own session name"; return 1; fi
    return 0
}
op_own_retire_ok() {  # <name> <from> → 0 when <from> may queue `retire <name>` with no words (widened Fri Oct 30th 2026); else 1, the reason in OP_OWN_WHY, the rule in OP_OWN_RULE
    # The session that started a throwaway may end it with no words, and retiring a throwaway must never need the owner, whoever started it and whatever its row records. A THROWAWAY is a live registry row under exactly that name
    # with no project, no role, not a side session, not on a project's agents map (op_own_target_ok).
    # WHO MAY END ONE WITH NO WORDS: any live session when the row carries the throwaway tag (set at spawn, see op_own_target_ok); on a row
    # WITHOUT the tag (made before it), the earlier rules: its spawner (the row's spawned_by); any live Claude session when the row has no spawner, or its spawner is no longer a live tmux session (a renamed
    # spawner is not live), AND the name is a throwaway's. The any-session door FAILS CLOSED on the agents-map check (op_own_confirm_unlisted:
    # the project record alone, else a refusal), and a retire with no words never carries a bypass flag, --keep-web or --id. A session never retires
    # itself. <from> is only a claim, and TMUX_PANE is an environment variable any caller can set, so the caller is placed by PROCESS ANCESTRY
    # (common.sh ancestry_session: this shell's parents up /proc until one is a pane's process in tmux list-panes -a, a Claude Code process on the
    # way: comm claude and an exe under the account's install folder, not the name alone): that session must be <from>. No pane found (a plain
    # shell, a detached or orphaned job, a symlink to bash named claude) → refused here, and a human in a plain shell passes --words instead. The
    # target is bound to the row by the process too, not by the tmux session name alone (op_own_target_ok). Every other case keeps the refusal.
    local n=$1 f=$2
    OP_OWN_WHY=""; OP_OWN_ROWID=""; OP_OWN_RULE=""
    if [ -z "$n" ] || [ -z "$f" ]; then OP_OWN_WHY="no session name or no --from"; return 1; fi
    op_caller_is "$f" || { OP_OWN_WHY=$OP_CALLER_WHY; return 1; }
    op_own_target_ok "$n" "$f" ""
}
# THE SHELL DOOR (SALA_OP_SHELL_THROWAWAY=on, a builder machine): a session there is the machine's only Claude session, and whoever comes
# in over ssh has no pane, so no door above can place them. A call made by NO Claude session (claude_caller) may then end a throwaway
# with no words. op_own_target_ok is asked with no caller, so the spawner rule never applies (--from from a shell proves nothing): the
# row carries the throwaway tag, or it has no live spawner and a throwaway's name; every other refusal stands. A refusal here keeps
# the first door's OP_OWN_WHY unless the call got as far as the target.
# NO STACKSHOT KEY: on a machine with none (common.sh stackshot_keyless) there is no board to ask, so for a throwaway's NAME this door alone skips the project record,
# and its run skips retire's open-items check. Every row refusal stands. A keyed machine whose server is slow or failing refuses as before.
op_shell_retire_ok() {  # <name> → 0 when this call from a plain shell may queue `retire <name>` with no words; else 1
    [ "${SALA_OP_SHELL_THROWAWAY:-off}" = on ] || return 1
    ! claude_caller || return 1
    [ -n "$1" ] || return 1
    op_own_target_ok "$1" "" "" shell
}
op_shell_note() {  # the shell door's note: --from is only what was typed, so the record also keeps the Unix user and, over ssh, the source address
    local u a=${SSH_CONNECTION:-}
    u=$(id -un 2>/dev/null) || u="uid $EUID"; a=${a%% *}
    printf 'words: none (throwaway, retired from a shell on a builder machine: user %s%s)' "${u//[^A-Za-z0-9._ -]/?}" "${a:+, ssh from ${a//[^A-Za-z0-9.:%]/?}}"
}
op_conv_of() {  # <session> → the conversation id of the claude in its panes, the one `retire` would pick; nothing when it cannot be read
    local pp p u=""
    while read -r pp; do
        p=$(claude_pid_registered "$pp" 2>/dev/null) || p=""
        [ -z "$p" ] || { registry_conv_r u "$p"; break; }
    done < <(tmux list-panes -s -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null)
    [ "$u" = null ] || printf '%s' "$u"
}
op_self_retire_ok() {  # <name> <retire's flags…> → 0 unless <name> is the session this call runs in and --self is not among the flags; else 1, the reason in OP_SELF_WHY
    # A retire of the asker's own session ends the very call that queued it. retire's own dry run (the plan) refuses it too, when it runs in that pane; this
    # is the same rule asked first and in one plain sentence. The caller is placed by process ancestry (common.sh ancestry_session), as op_own_retire_ok does,
    # never by --from, which is only a claim. The queue's runner is not in the pane's process tree, so a run-time check cannot be made from here: a retire
    # --id names its session only at run time and retire.sh holds it there (SALA_OP_FROM), and a named one was settled at queue time.
    local n=$1 a h; shift; OP_SELF_WHY=""
    for a in "$@"; do [ "$a" = --self ] && return 0; done
    h=$(ancestry_session 2>/dev/null) || h=""
    [ -n "$h" ] && [ "$h" = "$n" ] || return 0
    OP_SELF_WHY="'$n' is the asking session itself, the session this call runs in: retiring it ends this very call and the turn that made it. To do it, queue it with --self: sala op retire $n --self --from $n --words \"<${SALA_OWNER_NAME}'s words>\" (it is then retired once its turn is over)"
    return 1
}
op_own_flags_ok() {  # <retire's argv, the name and its flags in any order> → 0 when a no-words retire carries no bypass flag and no --id; else 1, the reason in OP_OWN_WHY
    # --busy, --skip-writeup, --self, --leave-items and --keep-web are retire's ways past its own guards (a busy pane, an unfinished write-up, its own session, an open
    # board item, a web session kept or dropped), --force is the old spelling of two of them, and --id names a session by something other than its tmux name: the
    # owner's word, never a throwaway's. Asked at queue time (op_main) and again by the runner (op_run) on the stored arguments.
    local a; OP_OWN_WHY=""
    for a in "$@"; do case "$a" in --force|--busy|--skip-writeup|--self|--leave-items|--keep-web|--id|--id=*) OP_OWN_WHY="a retire with no words takes no bypass flag and no --id ('$a' is ${SALA_OWNER_NAME}'s call): add --words \"…\" with ${SALA_OWNER_NAME}'s words, or drop '$a'"; return 1 ;; esac; done
    return 0
}
op_own_list_record() {  # <name> → OP_OWN_LIST (listed · unlisted · unknown) and OP_OWN_LISTWHY, from stackshot's project record alone (project_record_agent)
    local rec rrc; rec=$(project_record_agent "" "$1" 2>/dev/null); rrc=$?
    OP_OWN_LISTWHY=""
    case "$rrc" in
        0) OP_OWN_LIST=listed; OP_OWN_LISTWHY="${rec%%$'\n'*}" ;;
        3) OP_OWN_LIST=unlisted ;;   # a fresh record that lists the name on no project
        *) OP_OWN_LIST=unknown; OP_OWN_LISTWHY=$(_lastline "$rec") ;;   # missing, unreadable, another schema, older than SALA_PROJECT_RECORD_MAX_AGE
    esac
}
op_own_confirm_unlisted() {  # <name> → 0 when a FRESH answer (the project record alone) says <name> is on no project's agents map; else 1, the reason in OP_OWN_WHY. FAIL CLOSED: no answer is a refusal.
    local n=$1
    [ -n "${OP_OWN_LIST:-}" ] || op_own_list_record "$n"
    case "$OP_OWN_LIST" in
        unlisted) return 0 ;;
        listed) OP_OWN_WHY="'$n' is on a project's agents map (${OP_OWN_LISTWHY:-listed}), not a throwaway" ;;
        *) OP_OWN_WHY="the project record could not confirm that '$n' is unlisted (on no project's agents map): ${OP_OWN_LISTWHY:-no answer}; with no words this is refused, so retry once the record is fresh or pass --words" ;;
    esac
    return 1
}
op_own_target_ok() {  # <name> <caller> <row id, or "" to take the row's own> [shell, the shell door's call] → 0 when <caller> may end <name> with no words; else 1, the reason in OP_OWN_WHY; the row's id in OP_OWN_ROWID, the rule in OP_OWN_RULE (spawner|tag|any)
    # The target half of op_own_retire_ok, asked twice: when the operation is queued, and again by the runner before it ends anything
    # (op_run), with the row id the marker stored. Between the two the session under the name can be closed and another named the same.
    local n=$1 f=$2 want=$3 door=${4:-} row rn sb pj rl sd rid tw pp q sid rec nsame=0 nnone=0 nclaude=0 splive=0 t
    OP_OWN_WHY=""; OP_OWN_ROWID=""; OP_OWN_RULE=""
    if [ "$n" = "$f" ]; then OP_OWN_WHY="'$n' is the asking session itself"; return 1; fi
    row=$(sessions_py resolve "$n" --live --json 2>/dev/null | python3 -c 'import json,sys
try: r=json.load(sys.stdin)
except Exception: sys.exit(0)
print("\t".join(str(r.get(k) or "-").replace("\t", " ") for k in ("name", "spawned_by", "project", "role", "side", "id", "throwaway")))' 2>/dev/null)
    if [ -z "$row" ]; then OP_OWN_WHY="'$n' has no live registry row under that exact name"; return 1; fi
    IFS=$'\t' read -r rn sb pj rl sd rid tw <<< "$row"
    if [ "$rn" = "-" ]; then OP_OWN_WHY="'$n' has no live registry row under that exact name"; return 1; fi
    if [ "$rn" != "$n" ]; then OP_OWN_WHY="'$n' is not the registry row's own name ('$rn')"; return 1; fi
    if [ "$pj" != "-" ] || [ "$rl" != "-" ]; then OP_OWN_WHY="'$n' is a project agent, not a throwaway"; return 1; fi
    if [ "$sd" != "-" ] || side_is "$n"; then OP_OWN_WHY="'$n' is a side session, retired only on ${SALA_OWNER_NAME}'s word"; return 1; fi
    # A name on a project's agents map is an agent whatever its row says (stackshot's project record, a file read: common.sh project_record_agent).
    # Asked here for every rule; a listing refuses. What the record cannot say (missing, stale, unreadable) is left "unknown" for now: the spawner
    # rule goes on as before (its row is the proof), while the any-session rule, and a pane with no row id (below), FAIL CLOSED:
    # they refuse when the record cannot confirm the name is unlisted (op_own_confirm_unlisted).
    OP_OWN_LIST=""; OP_OWN_LISTWHY=""
    if [ "$door" = shell ] && op_throwaway_name "$n" && stackshot_keyless; then OP_OWN_LIST=unlisted   # no board to ask (common.sh, NO STACKSHOT KEY)
    else op_own_list_record "$n"; fi
    if [ "$OP_OWN_LIST" = listed ]; then OP_OWN_WHY="'$n' is on a project's agents map ($OP_OWN_LISTWHY), not a throwaway"; return 1; fi
    # WHO: the spawner; any session when the row carries the throwaway tag; on an UNTAGGED row (made before the tag), any session when nobody live owns it and the name is a throwaway's (the earlier rules, unchanged). The tag counts only
    # here, after the project/role/side/agents-map refusals above: a tag on a row that has since become an agent opens nothing.
    if [ "$sb" != "-" ] && [ "$sb" != "$n" ] && tmux has-session -t "=$sb" 2>/dev/null; then splive=1; fi
    if [ "$sb" != "-" ] && [ "$sb" = "$f" ]; then OP_OWN_RULE=spawner
    elif [ "$tw" = 1 ]; then OP_OWN_RULE=tag
    elif [ "$splive" = 0 ] && op_throwaway_name "$n"; then OP_OWN_RULE=any
    elif [ "$splive" = 1 ]; then OP_OWN_WHY="'$n' was started by '$sb', who is still live: only '$sb' ends it with no words"; return 1
    elif [ "$sb" = "-" ]; then OP_OWN_WHY="'$n' has no spawner on its registry row and its name is not a throwaway's (scratch-*, *-check-*, *-test-*, *-probe-*)"; return 1
    else OP_OWN_WHY="'$n' was started by '$sb', who is no longer live, but its name is not a throwaway's (scratch-*, *-check-*, *-test-*, *-probe-*)"; return 1; fi
    if [ "$OP_OWN_RULE" != spawner ]; then op_own_confirm_unlisted "$n" || return 1; fi
    # THE PROCESS BINDING: the row's id is what spawn gave the throwaway's pane and claude as SALA_SESSION_ID (and what every child of
    # theirs inherits). EVERY process in the tree of EVERY pane now under the tmux session called <n> is read: one that carries ANOTHER id is a
    # session renamed to <n> (refused); the processes must all carry the row's id, or ALL carry none, which is a pane that predates the id
    # (an old row, or a row with no id): then the pane has to be a Claude Code process (comm claude and a trusted exe, as for a caller),
    # so a plain program under the name is no throwaway. A mix (some with the id, some without) is refused. A process that has exited
    # between the listing and the read is skipped. No tmux session of that name: nothing there to hit, the retire only clears the row.
    if [ -n "$want" ] && [ "$rid" != "$want" ]; then OP_OWN_WHY="the registry row under '$n' now is not the one the operation was queued for (row id $rid, queued for $want)"; return 1; fi
    OP_OWN_ROWID=$rid; [ "$rid" != "-" ] || rid=""
    if tmux has-session -t "=$n" 2>/dev/null; then
        while read -r pp; do
            [ -n "$pp" ] || continue
            while read -r q; do
                [ -n "$q" ] || continue
                [ -d "/proc/$q" ] || continue
                sid=$(proc_env_val "$q" SALA_SESSION_ID) || sid=""
                if [ -n "$sid" ] && [ "$sid" = "$rid" ]; then nsame=$((nsame + 1))
                elif [ -n "$sid" ]; then
                    proc_gone "$q" && continue
                    OP_OWN_WHY="the tmux session '$n' now is not the throwaway on that registry row (process $q in it carries another row's id): renamed or relaunched since"; return 1
                else
                    proc_gone "$q" && continue   # it exited (or is a zombie, whose environment reads empty) between the listing and the read
                    nnone=$((nnone + 1))
                fi
                t=""; { read -r t < "/proc/$q/comm"; } 2>/dev/null || :
                if [ "$t" = claude ] && claude_exe_trusted "$q"; then nclaude=$((nclaude + 1)); fi
            done < <(proc_tree "$pp")
        done < <(tmux list-panes -s -t "$(tmux_win_t "$n")" -F '#{pane_pid}' 2>/dev/null)
        if [ "$nnone" -gt 0 ] && [ "$nsame" -gt 0 ]; then OP_OWN_WHY="the tmux session '$n' now is not the throwaway on that registry row (a process in it does not carry the row's id): renamed or relaunched since"; return 1; fi
        if [ "$nnone" -gt 0 ] && [ "$nclaude" = 0 ]; then OP_OWN_WHY="the tmux session '$n' carries no row id on any process (a pane from before ids) and none of its processes is a Claude Code process: not a throwaway sala started"; return 1; fi
        if [ "$nnone" -gt 0 ]; then
            # A pane with no id anywhere is bound by its NAME alone, so the name has to be a throwaway's and a fresh answer has to say it is unlisted, whichever rule let the caller in
            op_throwaway_name "$n" || { OP_OWN_WHY="the tmux session '$n' carries no row id on any process (a pane from before ids) and its name is not a throwaway's (scratch-*, *-check-*, *-test-*, *-probe-*): nothing but the name binds it to the row"; return 1; }
            op_own_confirm_unlisted "$n" || return 1
        fi
    fi
    return 0
}
op_own_note() {  # → the note a no-words retire carries, by the rule that allowed it (OP_OWN_RULE)
    case "$OP_OWN_RULE" in
        spawner) echo "words: none (throwaway, retired by its spawner)" ;;
        tag) echo "words: none (throwaway tag set at spawn, retired by any session)" ;;
        *) echo "words: none (throwaway with no tag, retired by any session: no live spawner)" ;;
    esac
}
op_item_ok() {  # <item> → 0 when it is a board item id, <board name>#N (ops#9023, or the older board#N) and nothing else (a FORMAT check only: stackshot is not asked whether the item exists, THE WORDS POLICY, the header)
    local re='^[A-Za-z][A-Za-z0-9_-]*#[0-9]+$'; [[ $1 =~ $re && $1 != board-tmp-* ]]
}
op_why_ok() {  # <text> → 0 when it is a usable --why: one line with no control character, three words or more, at most 200 characters; else 1, the reason in OP_REASON_WHY
    local t=$1 w; OP_REASON_WHY=""
    if [ -z "$t" ]; then OP_REASON_WHY="--why needs a reason in words"; return 1; fi
    if [[ $t == *[[:cntrl:]]* ]]; then OP_REASON_WHY="--why is one line (no line break, tab or control character)"; return 1; fi
    t=$(op_one_line "$t"); read -ra w <<< "$t"
    if [ "${#w[@]}" -lt 3 ]; then OP_REASON_WHY="--why is a reason of three words or more, not '$t'"; return 1; fi
    if [ "${#t}" -gt 200 ]; then OP_REASON_WHY="--why is at most 200 characters (this one is ${#t})"; return 1; fi
    return 0
}
op_reason_from_ok() {  # <from> → 0 when <from> may use the reason door: any session while SALA_OP_REASON_FROM is empty, else one of the names it lists
    local x; [ -n "$SALA_OP_REASON_FROM" ] || return 0
    for x in $SALA_OP_REASON_FROM; do [ "$x" = "$1" ] && return 0; done
    return 1
}
op_reason_args_ok() {  # <revive|restore|sleep|wake> <the verb's args…> → 0 when they are one or more `--only NAME` and, for a revive, at most `--force`, nothing else; the names in OP_REASON_NAMES; else 1, the reason in OP_REASON_WHY
    local v=$1; shift; OP_REASON_NAMES=(); OP_REASON_WHY=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --only) { [ $# -ge 2 ] && [ -n "$2" ]; } || { OP_REASON_WHY="--only needs a session name"; return 1; }; OP_REASON_NAMES+=("$2"); shift ;;
            --force) [ "$v" = revive ] || { OP_REASON_WHY="a $v with no words takes --only NAME (one or more), nothing else ('$1' is ${SALA_OWNER_NAME}'s call: add --words \"…\")"; return 1; } ;;
            *) if [ "$v" = revive ]; then OP_REASON_WHY="a revive with no words takes --only NAME (one or more) and --force, nothing else ('$1' is ${SALA_OWNER_NAME}'s call: add --words \"…\")"
               else OP_REASON_WHY="a $v with no words takes --only NAME (one or more), nothing else ('$1' is ${SALA_OWNER_NAME}'s call: add --words \"…\")"; fi
               return 1 ;;
        esac; shift
    done
    [ ${#OP_REASON_NAMES[@]} -ge 1 ] || { OP_REASON_WHY="a $v with no words names its sessions with --only NAME: a sweep of every $(case "$v" in revive) echo pane;; restore) echo missing session;; *) echo session;; esac) is ${SALA_OWNER_NAME}'s call (add --words \"…\")"; return 1; }
    return 0
}
op_reason_target_ok() {  # <name> <from> <row id, or "" to take the row's own> → 0 when <from> may revive <name> with no words; else 1, the reason in OP_REASON_WHY; the row's id in OP_REASON_ROWID
    # The target half of the reason revive, asked twice: when the operation is queued, and again by the runner (op_run) with the row id the marker stored. <name> is a live
    # Claude session of the registry under exactly that name (a row, not just a tmux session) and not the asker itself (a revive of the asking session itself needs the owner's words: the plan already says what it would do).
    local n=$1 f=$2 want=$3 row rn rid
    OP_REASON_WHY=""; OP_REASON_ROWID=""
    if [ "$n" = "$f" ]; then OP_REASON_WHY="'$n' is the asking session itself: a revive of yourself needs ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 1; fi
    row=$(sessions_py resolve "$n" --live --json 2>/dev/null | python3 -c 'import json,sys
try: r=json.load(sys.stdin)
except Exception: sys.exit(0)
print("\t".join(str(r.get(k) or "-").replace("\t", " ") for k in ("name", "id")))' 2>/dev/null)
    IFS=$'\t' read -r rn rid <<< "$row"
    if [ -z "${rn:-}" ] || [ "$rn" = "-" ]; then OP_REASON_WHY="'$n' has no live registry row under that exact name (a Claude session the registry knows)"; return 1; fi
    if [ "$rn" != "$n" ]; then OP_REASON_WHY="'$n' is not the registry row's own name ('$rn')"; return 1; fi
    if [ -n "$want" ] && [ "$rid" != "$want" ]; then OP_REASON_WHY="the registry row under '$n' now is not the one the operation was queued for (row id $rid, queued for $want)"; return 1; fi
    if [ "$rid" = "-" ] || [ -z "$rid" ]; then OP_REASON_WHY="'$n' has no row id in the registry: a no-words revive is bound to the row"; return 1; fi
    OP_REASON_ROWID=$rid
    return 0
}
op_reason_revive_ok() {  # <from> <item or ""> <why or ""> <revive's args…> → 0 when <from> may queue `revive <args>` with no words; else 1, the reason in OP_REASON_WHY; the row ids (one per --only, in order) in OP_REASON_ROWIDS
    # THE REASON DOOR (the header): one or more `--only NAME` and at most `--force`; a reason, `--item NAME#N (or board#N)` (format only) or `--why "<text>"`; <from> any session while SALA_OP_REASON_FROM is empty
    # AND the session this call runs in by process ancestry (op_caller_is: a plain shell, a detached job or --auto never passes); every NAME a live registry row, not <from>.
    local f=$1 it=$2 wy=$3 n; shift 3
    OP_REASON_WHY=""; OP_REASON_ROWIDS=()
    if [ -z "$it" ] && [ -z "$wy" ]; then OP_REASON_WHY="a revive with no words needs a reason: --item NAME#N (or board#N) (the board item that found the session unable to work) or --why \"<one line, three words or more>\"; without one ${SALA_OWNER_NAME}'s words are needed: add --words \"…\""; return 1; fi
    op_reason_args_ok revive "$@" || return 1
    if ! op_reason_from_ok "$f"; then OP_REASON_WHY="--from '$f' may not revive with no words: only ${SALA_OP_REASON_FROM} (SALA_OP_REASON_FROM) may; anyone else needs ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 1; fi
    op_caller_is "$f" || { OP_REASON_WHY=$OP_CALLER_WHY; return 1; }
    for n in "${OP_REASON_NAMES[@]}"; do op_reason_target_ok "$n" "$f" "" || return 1; OP_REASON_ROWIDS+=("$OP_REASON_ROWID"); done
    return 0
}
op_restore_target_ok() {  # <name> <from> <conversation id, or "" to take the row's own> → 0 when <from> may restore <name> with no words; else 1, the reason in OP_REASON_WHY; the row's conversation id in OP_REASON_ROWID
    # The target half of the reason restore, asked twice: when the operation is queued, and again by the runner (op_run) with the id the marker stored. <name> is a session of the
    # pane map (a row, with the conversation it resumes) whose tmux session is missing, not
    # the Remote Control session, not the asker itself (a session that can ask is alive), and not one sala leaves alone (SALA_NO_RELAUNCH). restore_check (common.sh) is the verb's
    # own judgment of the rest: a row with a conversation, no tmux session of that name, the conversation live nowhere else. The binding is the row's conversation id: between the two
    # asks the row can be replaced by another session's, and then the marker no longer stands for it.
    local n=$1 f=$2 want=$3 rc
    OP_REASON_WHY=""; OP_REASON_ROWID=""
    if [ "$n" = "$f" ]; then OP_REASON_WHY="'$n' is the asking session itself: a restore of yourself needs ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 1; fi
    if [ "$n" = "$SALA_RC_SESSION" ]; then OP_REASON_WHY="'$n' is the Remote Control server's session, not a Claude session of the pane map"; return 1; fi
    restore_check "$n"; rc=$?
    if [ "$rc" != 0 ]; then OP_REASON_WHY="$RS_MSG"; return 1; fi
    if [ -n "$want" ] && [ "$RS_UUID" != "$want" ]; then OP_REASON_WHY="the pane-map row under '$n' now is not the one the operation was queued for (conversation $RS_UUID, queued for $want)"; return 1; fi
    OP_REASON_ROWID=$RS_UUID
    return 0
}
op_reason_restore_ok() {  # <from> <item or ""> <why or ""> <restore's args…> → 0 when <from> may queue `restore <args>` with no words; else 1, the reason in OP_REASON_WHY; the conversation ids (one per --only, in order) in OP_REASON_ROWIDS
    # THE REASON DOOR for restore (the header): one or more `--only NAME` and nothing else (no --force, no --missing sweep); a reason, `--item NAME#N (or board#N)` (format only) or `--why "<text>"`; <from> any session while
    # SALA_OP_REASON_FROM is empty AND the session this call runs in by process ancestry (op_caller_is); every NAME a pane-map row with no tmux session (op_restore_target_ok), not <from>.
    local f=$1 it=$2 wy=$3 n; shift 3
    OP_REASON_WHY=""; OP_REASON_ROWIDS=()
    if [ -z "$it" ] && [ -z "$wy" ]; then OP_REASON_WHY="a restore with no words needs a reason: --item NAME#N (or board#N) (the board item that found the session gone) or --why \"<one line, three words or more>\"; without one ${SALA_OWNER_NAME}'s words are needed: add --words \"…\""; return 1; fi
    op_reason_args_ok restore "$@" || return 1
    if ! op_reason_from_ok "$f"; then OP_REASON_WHY="--from '$f' may not restore with no words: only ${SALA_OP_REASON_FROM} (SALA_OP_REASON_FROM) may; anyone else needs ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 1; fi
    op_caller_is "$f" || { OP_REASON_WHY=$OP_CALLER_WHY; return 1; }
    for n in "${OP_REASON_NAMES[@]}"; do op_restore_target_ok "$n" "$f" "" || return 1; OP_REASON_ROWIDS+=("$OP_REASON_ROWID"); done
    return 0
}
op_sleep_target_ok() {  # <name> <from> <registry row id, or "" to take the row's own> → 0 when <from> may put <name> to sleep with no words; else 1, the reason in OP_REASON_WHY; the row's id in OP_REASON_ROWID
    # The target half of the reason sleep, asked twice (queued, and again by the runner with the id the marker stored). <name> is a live Claude session of the registry under exactly that name,
    # not the Remote Control session, not the asker (a sleep of yourself would end the call that made it). Whether it is idle long enough, has nothing in flight and is not a front agent
    # is sleep_ready's (lib/wrapup.sh): the plan (sleep --dry-run) shows it before anything is queued and the verb asks it again inside the unit, so a session that became busy in between is left alone.
    local n=$1 f=$2 want=$3 row rn rid
    OP_REASON_WHY=""; OP_REASON_ROWID=""
    if [ "$n" = "$f" ]; then OP_REASON_WHY="'$n' is the asking session itself: a sleep of yourself would end the call that made it; with ${SALA_OWNER_NAME}'s words (--words \"…\") the queue puts it to sleep once its turn has ended"; return 1; fi
    if [ "$n" = "$SALA_RC_SESSION" ]; then OP_REASON_WHY="'$n' is the Remote Control server's session, not a Claude session that sleeps"; return 1; fi
    row=$(sessions_py resolve "$n" --live --json 2>/dev/null | python3 -c 'import json,sys
try: r=json.load(sys.stdin)
except Exception: sys.exit(0)
print("\t".join(str(r.get(k) or "-").replace("\t", " ") for k in ("name", "id")))' 2>/dev/null)
    IFS=$'\t' read -r rn rid <<< "$row"
    if [ -z "${rn:-}" ] || [ "$rn" = "-" ]; then OP_REASON_WHY="'$n' has no live registry row under that exact name (a Claude session the registry knows)"; return 1; fi
    if [ "$rn" != "$n" ]; then OP_REASON_WHY="'$n' is not the registry row's own name ('$rn')"; return 1; fi
    if [ -n "$want" ] && [ "$rid" != "$want" ]; then OP_REASON_WHY="the registry row under '$n' now is not the one the operation was queued for (row id $rid, queued for $want)"; return 1; fi
    if [ "$rid" = "-" ] || [ -z "$rid" ]; then OP_REASON_WHY="'$n' has no row id in the registry: a no-words sleep is bound to the row"; return 1; fi
    OP_REASON_ROWID=$rid
    return 0
}
op_wake_target_ok() {  # <name> <from> <conversation id, or "" to take the row's own> → 0 when <from> may wake <name> with no words; else 1, the reason in OP_REASON_WHY; the row's conversation id in OP_REASON_ROWID
    # The target half of the reason wake, asked twice. <name> is asleep (is_sleeping: a marker on its pane-map row's conversation), not the asker. The binding is the row's conversation id:
    # between the two asks the row can be replaced by another session's, and then the marker no longer stands for it.
    local n=$1 f=$2 want=$3 cid
    OP_REASON_WHY=""; OP_REASON_ROWID=""
    if [ "$n" = "$f" ]; then OP_REASON_WHY="'$n' is the asking session itself: a session that can ask is awake"; return 1; fi
    if ! is_sleeping "$n"; then OP_REASON_WHY="'$n' is not sleeping (sala sleep --list names the sleepers)"; return 1; fi
    sleeping_uuid_r cid "$n" || { OP_REASON_WHY="'$n' has no conversation id in the pane map"; return 1; }
    if [ -n "$want" ] && [ "$cid" != "$want" ]; then OP_REASON_WHY="the pane-map row under '$n' now is not the one the operation was queued for (conversation $cid, queued for $want)"; return 1; fi
    OP_REASON_ROWID=$cid
    return 0
}
op_reason_sw_ok() {  # <sleep|wake> <from> <item or ""> <why or ""> <the verb's args…> → 0 when <from> may queue `sleep|wake <args>` with no words; else 1, the reason in OP_REASON_WHY; the row ids (one per --only, in order) in OP_REASON_ROWIDS
    # THE REASON DOOR for sleep and wake (the header): one or more `--only NAME` and nothing else; a reason (--item NAME#N (or board#N), format only, or --why "<text>"); <from> any session while SALA_OP_REASON_FROM is empty
    # AND the session this call runs in by process ancestry (op_caller_is); every NAME a target of its verb (op_sleep_target_ok, op_wake_target_ok).
    local v=$1 f=$2 it=$3 wy=$4 n; shift 4
    OP_REASON_WHY=""; OP_REASON_ROWIDS=()
    if [ -z "$it" ] && [ -z "$wy" ]; then OP_REASON_WHY="a $v with no words needs a reason: --item NAME#N (or board#N) (the board item it is for) or --why \"<one line, three words or more>\"; without one ${SALA_OWNER_NAME}'s words are needed: add --words \"…\""; return 1; fi
    op_reason_args_ok "$v" "$@" || return 1
    if ! op_reason_from_ok "$f"; then OP_REASON_WHY="--from '$f' may not $v with no words: only ${SALA_OP_REASON_FROM} (SALA_OP_REASON_FROM) may; anyone else needs ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 1; fi
    op_caller_is "$f" || { OP_REASON_WHY=$OP_CALLER_WHY; return 1; }
    for n in "${OP_REASON_NAMES[@]}"; do "op_${v}_target_ok" "$n" "$f" "" || return 1; OP_REASON_ROWIDS+=("$OP_REASON_ROWID"); done
    return 0
}
op_reason_note() {  # <item> <why> <count> [verb] → the note a no-words revive (or restore) carries
    local v=${4:-revive}
    if [ -n "$1" ]; then
        if [ "$3" = 1 ]; then echo "words: none ($1: $v of one session)"; else echo "words: none ($1: $v of $3 sessions)"; fi
    else echo "words: none (reason: $2)"; fi
}
op_reason_run_ok() {  # <id> → 0 when the marker of a no-words revive or restore still passes every check (op_run); else 1, the reason in OP_REASON_WHY. The caller's ancestry cannot be asked here (the runner is outside every pane): the queue-time check stands for it.
    local id=$1 it wy i from v rows=(); it=$(op_val "$id" item); wy=$(op_val "$id" reason); from=$(op_val "$id" from); v=$(op_val "$id" verb)
    OP_REASON_WHY=""
    case "$v" in revive|restore|sleep|wake) ;; *) OP_REASON_WHY="the marker says no words but is not a revive, restore, sleep or wake"; return 1 ;; esac
    if [ -n "$it" ] && [ -n "$wy" ]; then OP_REASON_WHY="the marker carries both an item and a reason"; return 1; fi
    if [ -z "$it" ] && [ -z "$wy" ]; then OP_REASON_WHY="the marker says no words but carries no reason (item= or reason=)"; return 1; fi
    if [ -n "$it" ]; then op_item_ok "$it" || { OP_REASON_WHY="the marker's item '$it' is not a board item id"; return 1; }
    else op_why_ok "$wy" || return 1; fi
    op_reason_args_ok "$v" ${OP_ARGS[@]+"${OP_ARGS[@]}"} || return 1
    mapfile -t rows < <(op_vals "$id" ownrow)
    [ "${#rows[@]}" = "${#OP_REASON_NAMES[@]}" ] || { OP_REASON_WHY="the marker carries ${#rows[@]} $(case "$v" in restore|wake) echo conversation;; *) echo registry row;; esac) id(s) (ownrow=) for ${#OP_REASON_NAMES[@]} session(s)"; return 1; }
    op_reason_from_ok "$from" || { OP_REASON_WHY="'$from' may no longer $v with no words (SALA_OP_REASON_FROM: ${SALA_OP_REASON_FROM:-any})"; return 1; }
    for ((i=0; i<${#OP_REASON_NAMES[@]}; i++)); do
        case "$v" in
            restore) op_restore_target_ok "${OP_REASON_NAMES[i]}" "$from" "${rows[i]}" || return 1 ;;
            sleep|wake) "op_${v}_target_ok" "${OP_REASON_NAMES[i]}" "$from" "${rows[i]}" || return 1 ;;
            *) op_reason_target_ok "${OP_REASON_NAMES[i]}" "$from" "${rows[i]}" || return 1 ;;
        esac
    done
    return 0
}
op_words_policy() {  # <verb> <args…> → OP_POLICY: what a marker with NO words needs (THE WORDS POLICY, the header): owner · reason · throwaway
    local v=${1:-} only=0; shift || true; OP_POLICY=owner
    case "$v" in
        retire) OP_POLICY=throwaway ;;   # the throwaway door (op_own_retire_ok) decides which retire: the policy only says it has a door
        revive)
            while [ $# -gt 0 ]; do
                case "$1" in
                    --only) [ $# -ge 2 ] || return 0; only=$((only + 1)); shift ;;
                    --force) ;;
                    *) return 0 ;;
                esac; shift
            done
            [ "$only" -ge 1 ] && OP_POLICY=reason ;;   # a sweep (no --only) and any other flag stay the owner's
        restore)   # only `--only NAME`, one or more: no --force, and no --missing sweep (which the queue does not take at all)
            while [ $# -gt 0 ]; do
                case "$1" in
                    --only) [ $# -ge 2 ] || return 0; only=$((only + 1)); shift ;;
                    *) return 0 ;;
                esac; shift
            done
            [ "$only" -ge 1 ] && OP_POLICY=reason ;;
        spawn)   # THE AUTO SPAWN DOOR: exactly NAME --project K --role back --mandate M --lane L [--model M] [--effort E] (what op_auto_prepare builds); any other spawn is the owner's
            if [ $# -ge 9 ] && [ "$2" = --project ] && [ "$4" = --role ] && [ "$5" = back ] && [ "$6" = --mandate ] && [ "$8" = --lane ]; then
                set -- "${@:10}"   # what follows the lane: nothing, --model M, --effort E, or --model M --effort E, in that order
                if [ $# -ge 2 ] && [ "${1}" = --model ] && { [ $# -eq 2 ] || { [ $# -eq 4 ] && [ "$3" = --effort ]; }; }; then OP_POLICY=auto
                elif [ $# -eq 2 ] && [ "$1" = --effort ]; then OP_POLICY=auto
                elif [ $# -eq 0 ]; then OP_POLICY=auto; fi
            fi ;;
        sleep|wake)   # only `--only NAME`, one or more: no other flag
            while [ $# -gt 0 ]; do
                case "$1" in
                    --only) [ $# -ge 2 ] || return 0; only=$((only + 1)); shift ;;
                    *) return 0 ;;
                esac; shift
            done
            [ "$only" -ge 1 ] && OP_POLICY=reason ;;
    esac
    return 0
}
# ── THE AUTO SPAWN DOOR (the header): the one spawn that takes no words ───────
OP_AUTO_SHAPE='sala op spawn --auto --item BOARD#N --project projects/KEY --lead NAME --from stackshot-auto   (no --words, --name, --mandate or --lane: sala fills them)'
OP_AUTO_SHAPE_RETIRE='sala op retire NAME --auto --item BOARD#N --from stackshot-auto   (no --words and no other flag; NAME is an auto engineer of that item, and its live session is the one its marker was written for)'
op_auto_logind() {  # → key=value lines (Remote, RemoteHost, Service, Leader) of the login session this process belongs to, as systemd-logind recorded it; nothing when it cannot say
    # logind is the authority: pam_systemd (run by root's sshd) registered the session with the peer address of its socket and the session leader's pid;
    # the session is found from this process's own cgroup (session-N.scope), which systemd put it in and the caller cannot change. The caller's environment
    # (SSH_CONNECTION, which the ssh command line can set) is never read, and neither is the sshd process's environ, exe or fds (a user's sshd-session is
    # not dumpable: those are unreadable to the very user it serves, so there is nothing else to read). There is no test seam in this script: the test
    # suite builds its own COPY of this file in a folder of its own and redefines this function there.
    local line sid="" lc=""
    { while IFS= read -r line; do [[ $line =~ /session-([0-9]+)\.scope ]] && { sid=${BASH_REMATCH[1]}; break; }; done < "/proc/$$/cgroup"; } 2>/dev/null
    [ -n "$sid" ] || return 0
    for lc in /usr/bin/loginctl /bin/loginctl; do [ -x "$lc" ] && break; lc=""; done   # a fixed path: PATH is the caller's
    [ -n "$lc" ] || return 0
    "$lc" show-session "$sid" -p Remote -p RemoteHost -p Service -p Leader 2>/dev/null
}
op_auto_source() {  # → the peer address of the ssh login this call runs under (as logind recorded it); nothing (the door stays shut: fail closed) when it is not one
    # A call is the stackshot server's only when ALL hold: logind says its session is a remote (Remote=yes) one of service sshd with a RemoteHost, AND
    # the session's leader (the sshd-session process sshd started for it) is an ANCESTOR of this call. The second keeps a process that merely sits in the
    # same session scope (a detached job, a pane's tmux started from that login) out: a setsid or double-forked job is adopted by init and loses the leader.
    local out k v remote="" host="" service="" leader="" p=$$ c st np d=0 found=0
    out=$(op_auto_logind) || out=""
    while IFS== read -r k v; do case $k in Remote) remote=$v ;; RemoteHost) host=$v ;; Service) service=$v ;; Leader) leader=$v ;; esac; done <<< "$out"
    [ "$remote" = yes ] && [ "$service" = sshd ] && [ -n "$host" ] && [ "$leader" -gt 1 ] 2>/dev/null || return 0
    while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null && [ "$d" -lt 4096 ]; do
        if [ "$p" = "$leader" ]; then c=""; { read -r c < "/proc/$p/comm"; } 2>/dev/null || :; case $c in sshd|sshd-session) found=1 ;; esac; break; fi
        st=""; { st=$(<"/proc/$p/stat"); } 2>/dev/null || break
        st=${st##*) }; set -- $st; np=${2:-}; p=$np; d=$((d + 1))
    done
    [ "$found" = 1 ] && printf '%s\n' "$host"
    return 0
}
op_auto_conf_file() {  # → the sala config file at its fixed default path: the account's home from the password database, never $HOME, SALA_CONFIG or XDG_*
    local h; h=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6); [ -n "$h" ] && printf '%s\n' "$h/.config/salamander/config"
}
op_auto_conf() {  # <KEY> [default] → KEY's last assignment in the fixed config file (quotes and a trailing comment dropped); the default when none; never the environment
    local f v; f=$(op_auto_conf_file); v=""
    if [ -n "$f" ] && [ -r "$f" ]; then v=$(grep -E "^(export )?$1=" "$f" 2>/dev/null | tail -n 1); v=${v#*=}; v=${v%%#*}; v=${v%"${v##*[![:space:]]}"}; v=${v#"${v%%[![:space:]]*}"}
        case $v in \"*\") v=${v#\"}; v=${v%\"} ;; \'*\') v=${v#\'}; v=${v%\'} ;; esac; fi
    printf '%s\n' "${v:-${2:-}}"
}
op_auto_own_addrs() {  # → every address of this box, one per line (ip -o addr, else hostname -I); nothing when neither can say
    local ip="" h=""; for ip in /usr/sbin/ip /sbin/ip /usr/bin/ip /bin/ip; do [ -x "$ip" ] && break; ip=""; done
    if [ -n "$ip" ]; then "$ip" -o addr 2>/dev/null | awk '{sub(/\/.*/, "", $4); print $4}'; return 0; fi
    for h in /usr/bin/hostname /bin/hostname; do [ -x "$h" ] && { "$h" -I 2>/dev/null | tr ' ' '\n'; return 0; }; done
}
op_auto_local_why() {  # <addr…> → 0 and the reason on stdout when one of the addresses is loopback or an address of this box (or this box's cannot be listed); 1 when none is
    local x own a; own=$(op_auto_own_addrs)
    for x in "$@"; do
        case ${x,,} in 127.*|::1|::ffff:127.*|localhost|0.0.0.0|::) printf '%s is a loopback address\n' "$x"; return 0 ;; esac
        while IFS= read -r a; do [ -n "$a" ] && [ "${a,,}" = "${x,,}" ] && { printf '%s is an address of this box\n' "$x"; return 0; }; done <<< "$own"
    done
    [ -n "$own" ] || { printf "this box's own addresses cannot be listed (no ip or hostname -I)\n"; return 0; }
    return 1
}
op_auto_door() {  # <from> → 0 when this call may use the door; else 1, the reason in OP_AUTO_WHY (switch, --from, source, never a session's pane); OP_AUTO_PEER is the logind peer on success
    # The switch and the allowed peer are read ONLY from the config file at its fixed path (op_auto_conf), never from the environment: a session of this
    # account that sets SALA_OP_AUTOSPAWN or SALA_OP_AUTOSPAWN_FROM, SALA_CONFIG or XDG_* changes nothing here, and the refusal says those were ignored.
    local f=$1 src x ok=0 on frm cf note="" v what=spawn shape=$OP_AUTO_SHAPE; local -a fa; OP_AUTO_WHY=""; OP_AUTO_PEER=""; cf=$(op_auto_conf_file)
    [ "${OP_AUTO_KIND:-}" != retire ] || { what=retire; shape=$OP_AUTO_SHAPE_RETIRE; }
    for v in SALA_OP_AUTOSPAWN SALA_OP_AUTOSPAWN_FROM SALA_CONFIG XDG_CONFIG_HOME XDG_STATE_HOME; do   # exported ones only: the config file's own assignments are plain shell variables
        [[ $(declare -p "$v" 2>/dev/null) == "declare -"*x* ]] && note=" (SALA_OP_AUTOSPAWN, SALA_OP_AUTOSPAWN_FROM, SALA_CONFIG and XDG_* in the environment are ignored for the auto spawn door: only ${cf:-the account config file} counts)"
    done
    on=$(op_auto_conf SALA_OP_AUTOSPAWN off); frm=$(op_auto_conf SALA_OP_AUTOSPAWN_FROM ""); read -ra fa <<< "$frm"
    if [ "$on" != on ]; then OP_AUTO_WHY="the auto spawn door is off here (SALA_OP_AUTOSPAWN=$on in ${cf:-the config file}): a $what takes ${SALA_OWNER_NAME}'s words (--words \"…\")$note"; return 1; fi
    # THE IDLE TICK's own call (op_auto_idle_tick): a retire from sala-watch, only while the tick's subshell holds OP_AUTO_TICK as a plain shell variable; one that came in through the environment (exported) is refused
    if [ "$f" = sala-watch ] && [ "$what" = retire ] && [ "${OP_AUTO_TICK:-}" = 1 ] && [[ $(declare -p OP_AUTO_TICK 2>/dev/null) != "declare -"*x* ]] && [ -z "${TMUX_PANE:-}" ] && ! op_from_claude; then OP_AUTO_PEER=sala-watch; return 0; fi
    if [ "$f" != stackshot-auto ]; then OP_AUTO_WHY="the auto $what door takes --from stackshot-auto, not '${f:-nothing}': $shape"; return 1; fi
    if [ -z "$frm" ]; then OP_AUTO_WHY="the auto spawn door has no allowed source (SALA_OP_AUTOSPAWN_FROM is empty in ${cf:-the config file}: nobody may use it)$note"; return 1; fi
    if x=$(op_auto_local_why "${fa[@]}"); then OP_AUTO_WHY="the auto spawn door is shut: SALA_OP_AUTOSPAWN_FROM in ${cf:-the config file} names a local source ($x), and a session of this box that ssh'd to itself must never pass; name the stackshot server's own address$note"; return 1; fi
    src=$(op_auto_source)
    if [ -z "$src" ]; then OP_AUTO_WHY="the auto spawn door takes only a call over ssh from the stackshot server (logind records no ssh login whose sshd leader is above this process: a local shell, a detached job or a pane is refused whatever its SSH_CONNECTION says)$note"; return 1; fi
    for x in "${fa[@]}"; do [ "$x" = "$src" ] && ok=1; done
    if [ "$ok" != 1 ]; then OP_AUTO_WHY="the auto spawn door does not take a call from $src (SALA_OP_AUTOSPAWN_FROM in ${cf:-the config file} names ${frm})$note"; return 1; fi
    if [ -n "${TMUX_PANE:-}" ] || [ -n "$(ancestry_session 2>/dev/null)" ] || op_from_claude; then OP_AUTO_WHY="the auto spawn door is for the stackshot server only, never a session's pane: a session passes ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 1; fi
    OP_AUTO_PEER=$src
    return 0
}
op_auto_val() { awk -F= -v k="$2" '$1==k {print substr($0, length(k)+2); exit}' "$1" 2>/dev/null; }   # <marker file> <key> → its value
op_auto_valid() {  # <marker file> → 0 for a well-formed marker: a plain file named for its engineer (no .tmp, no dot file) that carries item, project, op and its own name
    local f=$1 b=${1##*/}
    case $b in *.tmp|.*) return 1 ;; esac
    [ -f "$f" ] && [ -n "$(op_auto_val "$f" item)" ] && [ -n "$(op_auto_val "$f" project)" ] && [ -n "$(op_auto_val "$f" op)" ] && [ "$(op_auto_val "$f" name)" = "$b" ]
}
op_auto_live() { tmux has-session -t "=$1" 2>/dev/null; }   # <name> → 0 while a tmux session of that name exists (the engineer, or what a failed spawn left)
op_auto_tmuxid() {  # <name> → on stdout the identity of the tmux session of that exact name ("<session id>:<created epoch>", fixed for the session's life, never reused by a later session); 1 and nothing when none is live
    local id; id=$(tmux list-sessions -F '#{session_name} #{session_id}:#{session_created}' 2>/dev/null | awk -v n="$1" '$1==n {print $2; exit}'); [ -n "$id" ] || return 1; printf '%s\n' "$id"
}
op_auto_bound() {  # <name> → 0 when the marker of <name> carries the identity of the session that is live under that name now; 1 when it carries none (an older marker), none is live, or another session holds the name
    local want have; want=$(op_auto_val "$SALA_AUTO_DIR/$1" tmuxid); [ -n "$want" ] || return 1
    have=$(op_auto_tmuxid "$1") || return 1; [ "$have" = "$want" ]
}
op_auto_bind() {  # <op id> → once an auto spawn is done, the marker it holds gets one more line, tmuxid=, the identity of the session the spawn made; a retire acts only on that session
    local n f afd t; n=$(op_val "$1" autospawn); [ -n "$n" ] || return 0; f="$SALA_AUTO_DIR/$n"
    [ "$(op_auto_val "$f" op)" = "$1" ] || return 0
    if ! { exec {afd}> "$SALA_AUTO_DIR/.lock"; } 2>/dev/null || ! command -v flock >/dev/null 2>&1 || ! flock -w 10 "$afd" 2>/dev/null; then [ -z "${afd:-}" ] || exec {afd}>&-; op_log "auto marker $n not bound to its session: the auto lock could not be taken (a retire of $n is refused)"; return 0; fi
    t=$(op_auto_tmuxid "$n") && [ -f "$f" ] && { grep -v '^tmuxid=' "$f"; printf 'tmuxid=%s\n' "$t"; } > "$f.tmp" && mv -f "$f.tmp" "$f" || { rm -f "$f.tmp"; op_log "auto marker $n not bound to its session: no live session of that name (a retire of $n is refused)"; }
    exec {afd}>&-; return 0
}
op_auto_sweep() {  # → removes what no longer holds a place, logged to the op log; the caller holds the door's lock
    # A marker of a session that is live is never removed. With no live session: a marker whose operation has ended (done, stuck, cancelled or failed: anything but queued, running or waiting) goes at once,
    # a marker is kept whenever no tmux server answers (the check cannot tell a missing session from an unreachable server).
    # one whose operation is still queued, running, waiting or unknown goes only after SALA_OP_AUTOSPAWN_TTL_MIN (a killed runner). So finished spawns never keep a project full.
    local f n o ts now st blind=0 ttl=$(op_auto_conf SALA_OP_AUTOSPAWN_TTL_MIN 30); [ -d "$SALA_AUTO_DIR" ] || return 0
    case $ttl in ''|*[!0-9]*) ttl=30 ;; esac; now=$(date +%s)
    for f in "$SALA_AUTO_DIR"/*.tmp; do [ -f "$f" ] && rm -f "$f"; done   # a half-written marker: its writer holds the lock the caller holds, so none is in flight
    for f in "$SALA_AUTO_DIR"/*; do
        op_auto_valid "$f" || continue; n=${f##*/}; ts=$(op_auto_val "$f" ts); o=$(op_auto_val "$f" op)
        op_auto_live "$n" && continue   # the engineer (or what a failed spawn left) is alive: its place is held
        if ! tmux_server_up; then blind=1; continue; fi   # no tmux server answers: "no such session" cannot be told from "cannot tell", so the marker stays
        st=$(op_val "$o" state)
        case $st in
            done|stuck|cancelled|failed) rm -f "$f"; op_log "auto marker $n swept: op $o ended ($st) and no session $n is live"; continue ;;
        esac
        case $ts in ''|*[!0-9]*) continue ;; esac
        [ $((now - ts)) -ge $((ttl * 60)) ] || continue
        rm -f "$f"; op_log "auto marker $n swept: op $o did not reach done within $ttl min and no session $n is live"
    done
    [ "$blind" != 1 ] || op_log "auto marker sweep: no tmux server answers, so no marker was swept (a marker stays until a session check can be made)"
}
op_auto_count() {  # [<key> <value>] → how many well-formed auto markers carry key=value (a project's engineers); with no key, how many there are
    local f n=0; [ -d "$SALA_AUTO_DIR" ] || { echo 0; return; }
    for f in "$SALA_AUTO_DIR"/*; do op_auto_valid "$f" || continue; if [ -z "${1:-}" ] || [ "$(op_auto_val "$f" "$1")" = "$2" ]; then n=$((n+1)); fi; done
    echo "$n"
}
op_auto_cap() {  # <KEY> <default> → the cap from the config file; a value that is not a whole number from 1 to 1000000 (more than 6 digits cannot wrap the arithmetic) is not used: the default, with one op log line saying so (never unlimited)
    local v; v=$(op_auto_conf "$1" "$2")
    case $v in ''|*[!0-9]*) ;; *) [ "${#v}" -le 6 ] && [ "$((10#$v))" -gt 0 ] && [ "$((10#$v))" -le 1000000 ] && { echo "$((10#$v))"; return 0; } ;; esac
    op_log "auto spawn door: $1='$(op_one_line "${v:0:40}")' in the config file is not a whole number from 1 to 1000000: using the default $2"; echo "$2"
}
op_auto_unread() {  # <name> → 0 and the op id when NAME's last auto spawn, less than a day ago, ended with stackshot's yes to the registration and no record of the name: the same name would be picked and end the same way
    local o e
    o=$(awk -F'\t' -v n="$1" '$2 == "spawn" && $5 == n {o = $7} END {print o}' "$SALA_AUTO_TSV" 2>/dev/null); [ -n "$o" ] || return 1
    [ "$(op_val "$o" state)" = stuck ] && [[ $(op_val "$o" result) == *"stackshot answered the registration of"* ]] || return 1
    e=$(op_val "$o" ended); [ $(($(date +%s) - ${e:-0})) -lt 86400 ] || return 1
    printf '%s\n' "$o"
}
op_auto_prepare() {  # <mode add|plan> <the call's args…> → 0 and args[] rebuilt as the whole spawn (OP_AUTO_*; in add mode the marker is reserved); else the exit code (2 shape, 10 door, 11 cap, 12 item has one, 13 lead off the map, 14 lead has no lane, 15 no free name), the reason said
    local mode=$1 project="" lead="" aitem="" name="" lane="" mandate m rc=0 f afd rec capp capt held prior mrow lmodel leffort; shift
    OP_AUTO_NAME=""; capp=$(op_auto_cap SALA_OP_AUTOSPAWN_CAP_PROJECT 1); capt=$(op_auto_cap SALA_OP_AUTOSPAWN_CAP_TOTAL 4)
    op_auto_door "$from" || { op_bad "$OP_AUTO_WHY"; return 10; }
    [ -z "$words" ] && [ "$stdin" = 0 ] || { op_bad "the auto spawn door takes no words: $OP_AUTO_SHAPE"; return 2; }
    while [ $# -gt 0 ]; do case "$1" in
        --item|--project|--lead) [ $# -ge 2 ] && [ -n "$2" ] || { op_bad "$1 needs a value: $OP_AUTO_SHAPE"; return 2; }
            case "$1" in --item) aitem=$2;; --project) project=$2;; *) lead=$2;; esac; shift ;;
        *) op_bad "the auto spawn door takes --item, --project, --lead and --from stackshot-auto, not '$1': $OP_AUTO_SHAPE"; return 2 ;;
    esac; shift; done
    { [ -n "$aitem" ] && [ -n "$project" ] && [ -n "$lead" ]; } || { op_bad "the auto spawn door needs --item, --project and --lead: $OP_AUTO_SHAPE"; return 2; }
    op_item_ok "$aitem" || { op_bad "'$aitem' is not a board item id (<board name>#N, digits only after the #): $OP_AUTO_SHAPE"; return 2; }
    page_key_ok "$project" || { op_bad "'$project' is not a project page key (<dir>/<slug>): $OP_AUTO_SHAPE"; return 2; }
    agent_name_ok "$lead" || { op_bad "'$lead' is not an agent name: $OP_AUTO_SHAPE"; return 2; }
    if [ "$mode" = add ]; then   # a plan makes nothing at all (no folder, no lock file): it only reads
        mkdir -p "$SALA_AUTO_DIR" 2>/dev/null || { op_bad "could not make $SALA_AUTO_DIR"; return 1; }
        # the count and the reservation are one step: two calls never both take the last place. A lock that cannot be taken refuses the call.
        if ! { exec {afd}> "$SALA_AUTO_DIR/.lock"; } 2>/dev/null; then op_bad "could not open the auto spawn lock ($SALA_AUTO_DIR/.lock): nothing spawned"; return 1; fi
        if ! command -v flock >/dev/null 2>&1 || ! flock -w 10 "$afd" 2>/dev/null; then exec {afd}>&-; op_bad "could not take the auto spawn lock within 10 s: nothing spawned"; return 1; fi
        op_auto_sweep
    fi
    for f in "$SALA_AUTO_DIR"/*; do
        if op_auto_valid "$f" && [ "$(op_auto_val "$f" item)" = "$aitem" ]; then op_bad "$aitem already has an auto engineer ($(op_auto_val "$f" name)): one per item, nothing spawned"; rc=12; break; fi
    done
    if [ "$rc" = 0 ]; then
        if [ "$(op_auto_count project "$project")" -ge "$capp" ]; then op_bad "$project already has an auto engineer (at most $capp per project): nothing spawned"; rc=11
        elif [ "$(op_auto_count)" -ge "$capt" ]; then op_bad "$capt auto engineers are working already (the most at once): nothing spawned"; rc=11; fi
    fi
    if [ "$rc" = 0 ]; then
        project_listing_r "$project" "$lead"; m=$?; rec=$LIST_REC   # stackshot may send a sub-page's key with the hub's lead
        # the board's back agent on no project is still the lead of the project its registry row names (stackshot sends it for a project that lists no agent)
        case "$m" in 0|5) ;; *) if [ "$m" = 3 ] && [ "$(board_own_side "$lead")" = back ] && case "$(_row_project "$lead")" in "$project"|"$LIST_KEY") true ;; *) false ;; esac; then :
            else op_bad "'$lead' is not on $LIST_KEY's agents map (stackshot's project record: $(op_one_line "$(sed -n 1p <<< "$rec")")): an auto engineer is for a project's lead"; rc=13; fi ;; esac
    fi
    if [ "$rc" = 0 ]; then lane=$(lane_row "$lead"); [ -n "$lane" ] || { op_bad "'$lead' has no lane row: the engineer takes its lead's own lane, so nothing is spawned (sala lane <lane> $lead sets one)"; rc=14; }; fi
    if [ "$rc" = 0 ]; then   # <lead>-N, N the lowest free number from 2 (spawn's registry of live and recorded names); a name another auto marker holds counts as taken
        held=""; for f in "$SALA_AUTO_DIR"/*; do op_auto_valid "$f" && held="$held,$(basename "$f")"; done
        local ask=("$SALA_BIN" spawn --suggest-name --project "$project" --role back --numbered-of "$lead" --except "${held#,}") why
        name=$("${ask[@]}" 2>/dev/null) && agent_name_ok "$name" || { why=$("${ask[@]}" 2>&1 >/dev/null | tail -n 1); op_bad "no free engineer name for $project${why:+: $why} (sala spawn --suggest-name --project $project --role back --numbered-of $lead)"; rc=15; }
    fi
    if [ "$rc" = 0 ] && [ -e "$SALA_AUTO_DIR/$name" ]; then op_bad "'$name' already has an auto marker"; rc=15; fi
    if [ "$rc" = 0 ] && prior=$(op_auto_unread "$name"); then op_bad "'$name' is not queued again for a day: its last auto spawn (op $prior) ended with stackshot's yes to the registration and no record of the name"; rc=15; fi
    if [ "$rc" = 0 ] && [ "$mode" = add ]; then
        [ -r "$SALA_AUTO_TEMPLATE" ] || { op_bad "the mandate's template is missing ($SALA_AUTO_TEMPLATE)"; rc=1; }
        if [ "$rc" = 0 ]; then
            printf 'item=%s\nproject=%s\nlead=%s\nname=%s\nlane=%s\nts=%s\nop=%s\n' "$aitem" "$project" "$lead" "$name" "$lane" "$ep" "$id" > "$SALA_AUTO_DIR/$name.tmp" && mv -f "$SALA_AUTO_DIR/$name.tmp" "$SALA_AUTO_DIR/$name" || { op_bad "could not write the marker $SALA_AUTO_DIR/$name"; rc=1; }
            [ "$rc" != 0 ] || OP_AUTO_NAME=$name
        fi
    fi
    [ -z "${afd:-}" ] || exec {afd}>&-
    [ "$rc" = 0 ] || return "$rc"
    # the registry line (the template's first non-blank line, @LEADLINE@): the lead's OWN mandate line from the project record + " (scoped to one item)", so its builder words carry over; none recorded: "<lead> engineer (scoped to one item)"
    leadline=""; [ "$m" != 0 ] || leadline=$(sed -n 1p <<< "$rec" | tr '\000-\037\177' ' ' | tr '\\' '/' | sed 's/  */ /g; s/^ //; s/ $//')
    leadline=$(python3 -c 'import sys; print(sys.argv[1][:570])' "$leadline" 2>/dev/null || printf '%s' "${leadline:0:570}")
    [ -n "$leadline" ] || leadline="$lead engineer"; leadline="$leadline (scoped to one item)"
    if [ "$mode" = add ]; then mandate=$(<"$SALA_AUTO_TEMPLATE"); mandate=${mandate//@ITEM@/$aitem}; mandate=${mandate//@NAME@/$name}; mandate=${mandate//@LEAD@/$lead}; mandate=${mandate//@PROJECT@/$project}; mandate=${mandate//@LEADLINE@/"$leadline"}
    else mandate=$SALA_AUTO_TEMPLATE; fi   # the plan names the template's file: nothing is written
    args=("$name" --project "$project" --role back --mandate "$mandate" --lane "$lane")
    # the lead's own model and effort, read now from its row (what `sala model` writes); none recorded (or "-") means no flag: the spawn's own default, never a made-up value
    mrow=$(model_row "$lead"); lmodel=${mrow%%$'\t'*}; leffort=""; case "$mrow" in *$'\t'*) leffort=${mrow#*$'\t'} ;; esac
    [ "$lmodel" = "-" ] && lmodel=""; [ "$leffort" = "-" ] && leffort=""
    [ -z "$lmodel" ] || args+=(--model "$lmodel"); [ -z "$leffort" ] || args+=(--effort "$leffort")
    OP_AUTO_ITEM=$aitem; OP_AUTO_LEAD=$lead; OP_AUTO_LANE=$lane; OP_AUTO_PROJECT=$project; OP_AUTO_PLAN_NAME=$name
    return 0
}
op_auto_retire_prepare() {  # <item> <the call's args…> → 0 and args[] = (NAME) with OP_AUTO_RETIRE and the marker's facts set; else the exit code (2 shape, 10 door, 16 not an auto engineer of that item, 17 no live session), the reason said
    local aitem=$1 name f; shift
    OP_AUTO_RETIRE=""; OP_AUTO_KIND=retire
    op_auto_door "$from" || { op_bad "$OP_AUTO_WHY"; return 10; }
    [ -z "$words" ] && [ "$stdin" = 0 ] || { op_bad "the auto retire door takes no words: $OP_AUTO_SHAPE_RETIRE"; return 2; }
    [ $# -eq 1 ] && [ -n "$aitem" ] || { op_bad "the auto retire door takes one NAME and --item: $OP_AUTO_SHAPE_RETIRE"; return 2; }
    case "$1" in -*) op_bad "the auto retire door takes no flag but --item and --from, not '$1': $OP_AUTO_SHAPE_RETIRE"; return 2 ;; esac
    name=$1; f="$SALA_AUTO_DIR/$name"
    agent_name_ok "$name" || { op_bad "'$name' is not an agent name: $OP_AUTO_SHAPE_RETIRE"; return 2; }
    op_item_ok "$aitem" || { op_bad "'$aitem' is not a board item id (<board name>#N, digits only after the #): $OP_AUTO_SHAPE_RETIRE"; return 2; }
    if ! op_auto_valid "$f" || [ "$(op_auto_val "$f" item)" != "$aitem" ]; then op_bad "'$name' is not an auto engineer sala registered for $aitem: nothing retired"; return 16; fi
    op_auto_live "$name" || { op_bad "no session '$name' is live: nothing to retire"; return 17; }
    op_auto_bound "$name" || { op_bad "the auto marker of '$name' does not belong to the live session '$name' (it carries no session identity, or another session holds the name now): nothing retired"; return 16; }
    args=("$name"); OP_AUTO_RETIRE=$name; OP_AUTO_ITEM=$aitem; OP_AUTO_LEAD=$(op_auto_val "$f" lead); OP_AUTO_LANE=$(op_auto_val "$f" lane)
    return 0
}
op_auto_release() {  # <op id> → drops the auto marker that op holds (a spawn that did not happen frees its place)
    # Called on every end that is not a finished spawn: a cancel, a refusal at the runner, op_finish with a stuck result (so op_stuck too), a nonzero spawn.
    # A session of that name is live (the spawn made it before it failed): the marker stays, one op log line says so, and the sweep (op_auto_sweep)
    # gives the place back once no session is live. A runner that was killed never gets here: the sweep covers it too.
    local n f; n=$(op_val "$1" autospawn); [ -n "$n" ] || return 0; f="$SALA_AUTO_DIR/$n"
    [ "$(op_auto_val "$f" op)" = "$1" ] || return 0
    if op_auto_live "$n"; then op_log "auto marker $n kept: op $1 ended without a done spawn, but a session $n exists; the sweep frees the place once none is live"; return 0; fi
    rm -f "$f"; return 0
}
op_auto_record() {  # <id> → the autospawn.tsv line (the header once), for the weekly report's count of quota use
    local t; _iso_now_r t; mkdir -p "$(dirname "$SALA_AUTO_TSV")"
    [ -s "$SALA_AUTO_TSV" ] || printf 'ts_iso\tverb\titem\tlead\tname\tlane\top_id\tautopeer\n' >> "$SALA_AUTO_TSV"
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$t" "$([ -n "${OP_AUTO_RETIRE:-}" ] && echo retire || echo spawn)" "$OP_AUTO_ITEM" "$OP_AUTO_LEAD" "${OP_AUTO_RETIRE:-$OP_AUTO_NAME}" "$OP_AUTO_LANE" "$1" "$OP_AUTO_PEER" >> "$SALA_AUTO_TSV"
}
op_auto_run_cfg() {  # <id> <what: spawn|retire> → 0 when the config file still allows the call: the switch on and, for an ssh call, an allowed non-local peer that is the one recorded at queue time; else 1, the reason in OP_REASON_WHY
    # The runner is no ssh login, so it cannot ask logind again: it asks the config file again (the switch, the allowed peers, none of them local) and checks that
    # the peer logind gave at queue time (the marker's autopeer) is still one of them. The environment is never read here either. The idle tick's retire (from sala-watch, autopeer sala-watch) has no ssh peer: the switch is all it needs.
    local id=$1 what=$2 on frm peer x ok=0 w; local -a fa; OP_REASON_WHY=""
    on=$(op_auto_conf SALA_OP_AUTOSPAWN off); frm=$(op_auto_conf SALA_OP_AUTOSPAWN_FROM ""); read -ra fa <<< "$frm"; peer=$(op_val "$id" autopeer)
    if [ "$on" != on ]; then OP_REASON_WHY="the auto $what door is off now (SALA_OP_AUTOSPAWN=$on in the config file)"; return 1; fi
    [ "$what" = retire ] && [ "$(op_val "$id" from)" = sala-watch ] && [ "$peer" = sala-watch ] && return 0
    if [ -z "$frm" ]; then OP_REASON_WHY="the auto $what door has no allowed source now (SALA_OP_AUTOSPAWN_FROM is empty in the config file)"; return 1; fi
    if w=$(op_auto_local_why "${fa[@]}"); then OP_REASON_WHY="the config file's SALA_OP_AUTOSPAWN_FROM names a local source now ($w)"; return 1; fi
    for x in "${fa[@]}"; do [ "$x" = "$peer" ] && ok=1; done
    if [ -z "$peer" ] || [ "$ok" != 1 ]; then OP_REASON_WHY="the peer this $what was queued from (${peer:-none recorded}) is not an allowed source now"; return 1; fi
    return 0
}
op_auto_retire_run_ok() {  # <id> → 0 when a queued no-words retire still passes the door's own checks (the switch, the peer, the marker, the one name and its item); else 1, the reason in OP_REASON_WHY
    local id=$1 n f from; n=$(op_val "$id" autoretire); f="$SALA_AUTO_DIR/$n"; from=$(op_val "$id" from)
    op_auto_run_cfg "$id" retire || return 1
    if { [ "$from" != stackshot-auto ] && [ "$from" != sala-watch ]; } || [ "$(op_val "$id" auto)" != 1 ]; then OP_REASON_WHY="the marker is not an auto retire of stackshot-auto or sala-watch"; return 1; fi
    if [ -z "$n" ] || [ "${#OP_ARGS[@]}" != 1 ] || [ "${OP_ARGS[0]:-}" != "$n" ] || ! op_auto_valid "$f" || [ "$(op_val "$id" item)" != "$(op_auto_val "$f" item)" ]; then OP_REASON_WHY="the marker names no auto engineer sala registered for this item, or carries more than the one name"; return 1; fi
    op_auto_bound "$n" || { OP_REASON_WHY="the auto marker of '$n' does not belong to the live session of that name"; return 1; }
    return 0
}
op_auto_run_ok() {  # <id> → 0 when a queued no-words spawn still passes the door's own checks (the switch, the marker, the exact shape, the name's auto marker); else 1, the reason in OP_REASON_WHY
    local id=$1 n f; n=$(op_val "$id" autospawn); f="$SALA_AUTO_DIR/$n"
    op_auto_run_cfg "$id" spawn || return 1
    if [ "$(op_val "$id" from)" != stackshot-auto ] || [ "$(op_val "$id" auto)" != 1 ]; then OP_REASON_WHY="the marker is not an auto spawn of stackshot-auto"; return 1; fi
    if [ -z "$n" ] || [ "${OP_ARGS[0]:-}" != "$n" ] || [ ! -f "$f" ] || [ "$(op_auto_val "$f" op)" != "$id" ]; then OP_REASON_WHY="the marker names no auto engineer sala registered for this operation"; return 1; fi
    if [ "${OP_ARGS[2]:-}" != "$(op_auto_val "$f" project)" ] || [ "${OP_ARGS[8]:-}" != "$(op_auto_val "$f" lane)" ]; then OP_REASON_WHY="the spawn's project or lane is not the one sala registered"; return 1; fi
    return 0
}
op_auto_stuck() {  # <op id> <result> — a stuck auto retire is never posted: the idle tick queues it again while its conditions hold (THE IDLE TICK, the header). A session that is busy or still moves open items is not to be retired now, so nothing is said; any other stop is told to the engineer's lead, once per engineer
    local n f told lead key; n=$(op_val "$1" autoretire); f="$SALA_AUTO_DIR/$n"; told="$SALA_AUTO_DIR/.told-$n"
    case $2 in *"is not idle: "*|*"is the mover of open board items"*) op_log "auto retire of $n withdrawn: op $1: $2"; return 0 ;; esac
    lead=$(op_auto_val "$f" lead); key=$(op_auto_val "$f" op)
    [ -n "$lead" ] && [ "$(cat "$told" 2>/dev/null)" != "$key" ] || return 0
    OP_TOLD=0
    op_tell "$lead" "[sala op $1] the auto retire of $n (item $(op_val "$1" item)) stopped: $2. sala tries it again only while auto spawn is on, the board says the item is completed and this same session is still live and idle (then about every 30 minutes); otherwise it is not retried, and someone has to retire it by hand. If you can remove the cause, do. You are told this once. (Automatic salamander message from the operation queue; nothing to reply to.)" "; no Slack post was made"
    [ "$OP_TOLD" != 1 ] || printf '%s\n' "$key" > "$told"
}
op_auto_retired() {  # <op id> → a finished auto retire gives its place back at once: the marker (and the tick's try file) of the name goes once no session of it is live
    local n; n=$(op_val "$1" autoretire); [ -n "$n" ] || return 0
    op_auto_live "$n" && return 0
    rm -f "$SALA_AUTO_DIR/$n" "$SALA_AUTO_DIR/.try-$n" "$SALA_AUTO_DIR/.told-$n"; op_log "auto marker $n removed: retired by op $1"
}
op_auto_idle_age() {  # <name> → on stdout the seconds the session has been idle (its registry row's status is idle since statusUpdatedAt); 1 and nothing when it is not idle or the row cannot say
    local ppid pid st stamp age
    ppid=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$ppid" ] || return 1
    pid=$(claude_pid_registered "$ppid" 2>/dev/null); [ -n "$pid" ] || return 1
    registry_field_r st "$pid" status; [ "$st" = idle ] || return 1
    registry_field_r stamp "$pid" statusUpdatedAt; [[ ${stamp:0:10} =~ ^[0-9]{10}$ ]] || return 1
    _stamp_age_r age "$stamp"; echo "$age"
}
op_auto_item_status() {  # <item> → "completed" or "open" on stdout; 1 and nothing when the board cannot say (no client, an item it does not know, no answer): never a guess
    # The board's own record (stackshot's `client.py get item-record`); SALA_AUTO_ITEM_CMD is the tests' stand-in (a command, the item id appended).
    local cmd=${SALA_AUTO_ITEM_CMD-} c out st
    if [ -z "$cmd" ]; then c=$(stackshot_client 2>/dev/null) || return 1; cmd="python3 $c get item-record"; fi
    out=$(timeout --kill-after=5 30 sh -c "$cmd \"\$1\"" op-auto-item "$1" </dev/null 2>/dev/null) || return 1
    st=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["record"]["status"])' <<< "$out" 2>/dev/null) || return 1
    [ -n "$st" ] || return 1
    if [ "$st" = completed ]; then echo completed; else echo open; fi
}
op_auto_idle_tick() {  # THE IDLE TICK (the header), sala-watch's step before the queue: retires an auto engineer that has been idle SALA_OP_AUTOSPAWN_IDLE_MIN minutes and whose item the board says is completed
    local f n it idle now age ts kind gap try st out rc
    [ "$(op_auto_conf SALA_OP_AUTOSPAWN off)" = on ] || return 0   # off by default: nothing is read, no tmux is asked
    [ -d "$SALA_AUTO_DIR" ] || return 0
    idle=$(op_auto_conf SALA_OP_AUTOSPAWN_IDLE_MIN 30); case $idle in ''|*[!0-9]*|0*) idle=30 ;; esac; [ "${#idle}" -le 6 ] || idle=30
    now=$(date +%s)
    for f in "$SALA_AUTO_DIR"/.try-* "$SALA_AUTO_DIR"/.told-*; do [ -f "$f" ] || continue; n=${f##*/.}; n=${n#*-}; [ -f "$SALA_AUTO_DIR/$n" ] || rm -f "$f"; done
    for f in "$SALA_AUTO_DIR"/*; do
        op_auto_valid "$f" || continue; n=${f##*/}; it=$(op_auto_val "$f" item); try="$SALA_AUTO_DIR/.try-$n"
        [ "$(op_val "$(op_auto_val "$f" op)" state)" = done ] || continue   # its spawn finished
        op_auto_live "$n" || continue
        op_auto_bound "$n" || continue   # the live session is not the one the marker was written for (or the marker carries no identity): not ours to retire; the marker is left to the sweep
        ts=0; kind=check; { read -r ts kind < "$try"; } 2>/dev/null || :; case $ts in ''|*[!0-9]*) ts=0 ;; esac
        gap=300; [ "$kind" != try ] || gap=1800   # the board is looked at again after 5 min, a retire is tried again after 30
        [ $((now - ts)) -ge "$gap" ] || continue
        age=$(op_auto_idle_age "$n") || continue
        [ "$age" -ge $((idle * 60)) ] || continue
        if op_conflict_with retire "$n" >/dev/null; then continue; fi   # an operation of any kind names it already
        printf '%s check\n' "$now" > "$try"
        st=$(op_auto_item_status "$it") || continue
        [ "$st" = completed ] || continue
        printf '%s try\n' "$now" > "$try"
        # the retire is queued through the same door, as a call of this watch: OP_AUTO_TICK is a plain variable of this subshell (never exported), and the queue is not kicked (op_tick follows)
        out=$( (OP_AUTO_TICK=1; SALA_OP_QUEUE=off; op_main retire "$n" --auto --item "$it" --from sala-watch) 2>&1 ); rc=$?
        op_log "auto idle retire of $n (item $it, idle $((age / 60)) min): $([ "$rc" = 0 ] && echo queued || echo "not queued (exit $rc): $(op_one_line "$(tail -n 1 <<< "$out")")")"
    done
    return 0
}
op_words_of() {  # <id> → the owner's words quoted, else the note a no-words retire carries, else nothing
    local w; w=$(op_val "$1" words)
    if [ -n "$w" ]; then printf '"%s"\n' "$w"; else op_val "$1" nowords; fi
}

# ── the linked VMs (THE LINKED VMS, the header) ─────────────────────────────
op_vms_on() { [ -n "$SALA_OP_VM_RUN" ] && [ -z "${SALA_OP_NO_VMS:-}" ]; }
op_vm_names() { [ -n "${SALA_PEERS_FILE:-}" ] || return 0; python3 -I "$SALA_ROOT/lib/peernames.py" "$SALA_PEERS_FILE" --names; }   # one per line; 1: the list cannot be read
op_vm_plan() {
    local n
    if ! n=$(op_vm_names); then echo "linked VMs: the list (SALA_PEERS_FILE) cannot be read, so no VM would get the recycle"
    elif [ -z "$n" ]; then echo "linked VMs: none listed (SALA_PEERS_FILE)"
    else echo "linked VMs: ${n//$'\n'/, } (the same recycle would be queued on each, through SALA_OP_VM_RUN)"; fi
}
op_vm_runner() { local _cg=""; { IFS= read -r -d '' _cg < "${SALA_CGROUP_FILE:-/proc/self/cgroup}"; } 2>/dev/null || :; [[ $_cg == *"/sala-op-$1.service"* ]]; }   # <id> → 0 in the queue's unit of that very operation
op_vm_timeout() { [[ $SALA_OP_VM_TIMEOUT =~ ^[1-9][0-9]{0,4}$ ]] && echo "$SALA_OP_VM_TIMEOUT" || echo 60; }   # (timeout takes 0 as no limit)
# the answer's last 16 KB, rewritten on the file as it arrives: a reader that is stopped loses nothing
OP_VM_KEEP='import os
kept = b""
while more := os.read(0, 65536):
    kept = (kept + more)[-16384:]
    os.ftruncate(1, 0)
    os.pwrite(1, kept, 0)'
op_vm_text() {  # <a line a VM wrote> → what of it may be shown: letters, digits, comma, underscore, hyphen and single spaces, 80 at most
    local t=$1
    command -v scrub_text >/dev/null 2>&1 && t=$(printf '%s' "$t" | scrub_text)
    t=$(printf '%s' "$t" | LC_ALL=C tr -c 'A-Za-z0-9,_-' ' ' | tr -s ' ')
    t=${t# }; t=${t:0:80}; printf '%s' "${t% }"
}
op_vm_ask() {  # <vm> <from> <words> <answer file> [recycle's flags…] → one line: what came of asking that VM
    local vm=$1 from=$2 words=$3 f=$4 rc q why t; shift 4
    [[ $vm =~ ^[a-z0-9][a-z0-9-]{0,31}$ ]] || { echo "refused: not a VM name, so nothing was sent"; return 0; }
    t=$(op_vm_timeout)
    # the second timeout ends the reader when a process the command leaves behind still holds the pipe
    printf '%s' "$words" | timeout --kill-after=5 "$t" "$SALA_OP_VM_RUN" "$vm" env SALA_OP_NO_VMS=1 sala op recycle "$@" --from "$from" --stdin 2>&1 \
        | timeout --kill-after=5 $((t + 10)) python3 -I -c "$OP_VM_KEEP" > "$f"; rc=${PIPESTATUS[1]}
    q=$(grep -a -m1 -o '^queued op [0-9-]\{1,40\}:' "$f"); q=${q#queued op }; q=${q%:}
    if [ -n "$q" ]; then
        if [ "$rc" = 0 ]; then echo "queued (op $q there)"; else echo "unclear (exit $rc): it may be queued (op $q there): check sala op --list there"; fi
        return 0
    fi
    case $rc in
        124|137) echo "unreachable (no answer within $t s; it may still have been queued: sala op --list there)"; return 0 ;;
        255) echo "unreachable (exit 255)"; return 0 ;;
    esac
    why=$(grep -a -m1 '✗' "$f" | head -c 1000); [ -n "$why" ] || why=$(grep -a -v '^[[:space:]]*$' "$f" | tail -n 1 | head -c 1000)
    why=$(op_vm_text "$why"); [ -z "$why" ] || why="; the VM's own text, unverified: $why"
    echo "refused (exit $rc)$why"
}
op_vm_start() {  # <id> — every VM asked in the background; op_vm_collect writes their answers on the marker
    local id=$1 names vm f from words flags=() m
    OP_VM_NAMES=(); OP_VM_PIDS=()
    names=$(op_vm_names) || { op_add "$id" vm "not asked: the list (SALA_PEERS_FILE) cannot be read"; return 0; }
    [ -n "$names" ] || { op_add "$id" vm "none listed (SALA_PEERS_FILE)"; return 0; }
    # vmflags, vmfrom, vmwords: what op_absorb found the VMs are owed (the recycle requests alone, never a folded update or another machine's request)
    m=$(op_file "$id")
    if grep -q '^vmwords=' "$m"; then words=$(op_val "$id" vmwords); from=$(op_val "$id" vmfrom); else words=$(op_val "$id" words); from=$(op_val "$id" from); fi
    if grep -q '^vmflags=' "$m"; then read -r -a flags <<< "$(op_val "$id" vmflags)"; else mapfile -t flags < <(op_vals "$id" arg); fi
    [ "$from" != "$_SALA_HN shell" ] || from="host-shell"
    while IFS= read -r vm; do
        [ -n "$words" ] || { op_add "$id" vm "$vm: not asked: the operation carries no owner's words"; continue; }
        [[ $from =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$ ]] || { op_add "$id" vm "$vm: not asked: --from is not a session name"; continue; }
        f="$SALA_OP_DIR/$id.vm${#OP_VM_NAMES[@]}"
        ( op_vm_ask "$vm" "$from" "$words" "$f" ${flags[@]+"${flags[@]}"} > "$f.line" ) </dev/null 9>&- &
        OP_VM_NAMES+=("$vm"); OP_VM_PIDS+=($!)
    done <<< "$names"
}
op_vm_collect() {  # <id> — waits for op_vm_start's calls (each is bounded), one vm= line per VM in the list's order
    local i f
    for ((i = 0; i < ${#OP_VM_NAMES[@]}; i++)); do
        wait "${OP_VM_PIDS[i]}"; f="$SALA_OP_DIR/$1.vm$i"
        op_add "$1" vm "${OP_VM_NAMES[i]}: $(cat "$f.line" 2>/dev/null)"
        rm -f "$f" "$f.line"
    done
    OP_VM_NAMES=(); OP_VM_PIDS=()
}
op_vm_lines() {  # <id> → the marker's vm= lines; a recycle that ended before it had any says so for every VM, so none is left out unsaid
    local l n vm
    l=$(op_vals "$1" vm)
    if [ -z "$l" ] && [ "$(op_val "$1" verb)" = recycle ] && [ "$(op_val "$1" novms)" != 1 ] && op_vms_on; then
        if n=$(op_vm_names); then
            while IFS= read -r vm; do [ -z "$vm" ] || l+="${l:+$'\n'}$vm: no outcome recorded (the operation ended before it had the VM's answer)"; done <<< "$n"
        else l="not asked: the list (SALA_PEERS_FILE) cannot be read"; fi
    fi
    [ -z "$l" ] || printf '%s\n' "$l"
}

# ── the verb table ───────────────────────────────────────────────────────────
op_shapes() {
    local _t; IFS= read -r -d '' _t <<'EOF' || :   # (a read, not a cat process)
  recycle [--update] [--force]              "recycle claude" = recycle --update --force
                                            with SALA_OP_VM_RUN set (a command `<cmd> <vm> <argv…>`), the same recycle is also queued on every linked VM (SALA_PEERS_FILE) and each VM's
                                            outcome is in the result; --plan lists them (docs/recycle.md)
  update [HOST…|--fleet]                    this box (= recycle --update --force), named fleet hosts, or the fleet then this box
  reason path                               revive, restore, sleep --only and wake take a reason on the record in place of the owner's words:
                                            `VERB --only NAME [--only NAME]… --item NAME#N (or board#N) --from YOU` (or --why "<one line, three words or more>" in place of --item): no --words, accepted only when
                                            every NAME fits its verb row and is not YOU, and YOU is the session whose pane holds the call by process ancestry (not TMUX_PANE; a Claude Code exe, not a name;
                                            SALA_OP_REASON_FROM, empty = any session, limits who). --item is a format check only (NAME#N, or the older board#N): sala does not ask the board whether the item exists.
                                            The runner checks it all again before it relaunches, recreates or ends anything
  revive [--only NAME]… [--force]           bring a session back (--only), or every pane on an older CLI. Needs the owner's words, EXCEPT the reason path above: every NAME is a live Claude session of the registry;
                                            never a sweep (no --only), --rescue, --lane-default or any other flag; --force is allowed
  revive --only NAME --cwd DIR [--force]    that one session relaunched in DIR (absolute, existing, readable; a missing tmux session is created there), and DIR written into its pane-map row once the claude is up, so a later restore
                                            starts there (a back agent's starts in SALA_BACK_CWD when that names a directory). The owner's words only, never the reason path. A live claude on the current version needs --force; a pane that is busy is not retried: nothing is written and the operation says so
  restore --only NAME [--only NAME]…        recreate a session whose tmux session is gone from its pane-map row (its tmux session in the row's directory, a back agent's in SALA_BACK_CWD when that names one, then its conversation resumed by revive: lane, model and effort kept; docs/subcommands.md `restore`). Needs the owner's words, EXCEPT the reason path above:
                                            every NAME is a pane-map row with no tmux session whose conversation is live nowhere else; never a sweep (no --missing), --force or any other flag. The plan is `restore --dry-run`: it refuses (nothing queued) a name with no row, a live tmux session (use revive) or a conversation live elsewhere
  sleep --only NAME [--only NAME]…          end the claude of an idle session with nothing in flight and keep its tmux session and pane-map row (a sleeping marker records it; docs/subcommands.md `sleep`); never a front agent. Needs the owner's words, EXCEPT the reason path above:
  sleep --only NAME --for-move VM           one session asleep for a move into VM, a front agent too: the owner's words only; VM is named in SALA_PEERS_FILE and has no session of that name; every other check kept
                                            every NAME is a live Claude session of the registry; never a flag or a sweep. The plan is `sleep --dry-run`: it refuses (nothing queued) a session that is busy, not idle long enough or a front agent
  sleep --project KEY                       every session of one project, front agents with them, asleep together NOW, with no quiet rule (the 2 days) and no settle time: the owner's words (--words "…"), never --item or --why. The project must not be pinned, its activity must be readable,
                                            and every session must be idle with nothing in flight, nothing waiting in its inbox (the plan, `sleep --project KEY --asked --dry-run`, shows the first refusal). YOU may be one of its sessions (or, with `--only YOU --words`, the one session):
                                            the asking session sleeps once idle: it sleeps by itself once its turn has ended, however long that runs (the queue tries again up to SALA_OP_ASKER_WINDOW, 2 h; its own notes stay for after the wake; nothing to finish by hand), the whole project with it last; the post carries the result
  wake --only NAME [--only NAME]…           resume a sleeping session by its conversation id (the marker off, then revive --only resumes it in its pane: lane, model and effort kept). Needs the owner's words, EXCEPT the reason path above:
                                            every NAME is a sleeping session of the pane map; never a flag or a sweep. The plan is `wake --dry-run`; a name that is not asleep queues nothing
  wake --only NAME --cwd DIR                one sleeper resumed in DIR (as for revive --cwd), and DIR written into its pane-map row. The owner's words only, never the reason path
  retire NAME|--id ID [--keep-web] [--busy] [--skip-writeup] [--self] [--leave-items]
                                            ends a Claude session for good: NAME is the exact tmux session name, --id names it by conversation id; a side session only after `side done` (--skip-writeup the bypass); --busy retires a pane that is not idle; --self the session this call runs in (queued: the queue runs it again while that session is not idle, up to SALA_OP_ASKER_WINDOW, 2 h, then stuck naming what held it; only the conversation that asked is retired); --leave-items a session that moves open board items (asked of stackshot first); --force is refused. Needs the owner's words, EXCEPT
                                            a throwaway: `retire NAME --from YOU` with no --words, accepted only when NAME's registry row has no project, no role,
                                            no side flag, NAME is on no project's agents map and is not YOU, and the row carries the throwaway tag (a bare
                                            `sala spawn` writes it): then any session may end it, between turns (a pane mid-turn is refused: retire's own idle check, never --busy).
                                            A row without the tag (made before it) keeps the older rule: YOU is NAME's spawner, or any session when NAME has no live spawner and a throwaway's name
                                            (scratch-*, *-check-*, *-test-*, *-probe-*);
                                            never with a bypass flag, --keep-web or --id (add --words for those); for every door but the spawner's the project record
                                            must confirm NAME is on no agents map, and with no answer the retire is refused;
                                            YOU is the session whose pane holds the call by process ancestry (not TMUX_PANE; a Claude Code exe, not a name), and every process in NAME's panes carries the row's id (or none does, one is Claude Code, NAME is a throwaway's name and a fresh answer says it is unlisted); the runner checks it again before it ends anything
  retire-machine NAME [--also WORD]…        clears a retired machine's traces from this box: its fleet record folder, follow state, units and drop-ins, host-list and machine-file rows (docs/machine-places.tsv), each backed up to
                                            ~/.local/state/salamander/retire-backup/NAME-<date>/ first, then searched again; fails while a hit remains. Needs the owner's words. Flips the machine's fleet names row to status retired. Refused for a live machine (a host role, this box); the plan is `retire-machine --dry-run`; exit 75: another retire-machine holds the lock
  close-shell NAME [--busy]                 ends a tmux session whose panes run no Claude (exact name; refused for the RC session and the caller's own session; --busy for a shell still running something). Needs the owner's words
  move NAME --to MACHINE                    carries an idle session to another machine and resumes it there (salamander move). Needs the owner's words
  forget-row NAME                           drops a pane-map row (and its lane and model rows) whose tmux session is gone. Needs the owner's words
  rename OLD NEW                            renames the session and its entry on the project's page, and moves the settings (SALA_CHAT_SESSION, SALA_PSET_TARGET, SALA_HELP_SESSION) and the lane, model and sleep history rows that name it. The plan asks stackshot whether NEW is a name its project takes and refuses at queue time with its reason (an unreachable check is not a refusal; the plan says it was not checked)
  lane <lane> <session>… | <lane> --all | default <lane> | fallback <lane>   [--skip-connector-check, last: move without the connector check]
                                            fallback <lane>: the dormant lane's sessions, default and jobs move to its fallback lane (SALA_LANE_FALLBACK), ONE notice with a line per session and any model change; the watch queues it by itself the moment a lane turns dormant (a monthly usage cap included, until the regain time; a pane mid-turn on such a lane gets one Escape first); nothing moves back unless a person says so
  model <model> [--effort <level>] <session>… | --clear <session>… | <session> <model> [--effort <level>] | <session> --clear
                                            the model (opus|sonnet|haiku|fable|claude-…) and effort (low|medium|high|xhigh|max) the sessions run on from now: each switched in place when idle with an empty input box, else relaunched (the relaunches together, in one sweep); ONE result notice for the lot, a line per session; a first word that is a model = the many-session form, else the session comes first (one session); --clear drops the records. Fable (fable|claude-fable-…) runs only on the Ultra lane (subscription-1): refused at queue time, in the plan, for a session on any other lane (a batch: refused whole). A lane move of a Fable session off Ultra puts it on opus first
  provision [--only STEP[,STEP…]] [HOST…]
  spawn NAME --project <page key> --role back|none [--surface sala|slack] [--mandate FILE|TEXT] [--lane L] [--model M] [--effort E] [--cwd DIR] [--no-confirm]
                                            --role none: a session to work with, on no agents map (nothing registered, home folder, no mandate needed). Otherwise a project agent's session; the name must be registered with stackshot, on the project's agents map (the plan checks; exit 3 + REGISTER: with stackshot's register command when not); a back agent starts in the background brief's directory unless --cwd
  spawn --auto --item NAME#N --project <page key> --lead NAME --from stackshot-auto
                                            the stackshot server's scoped engineer for a stalled item, NO words and no NAME, --mandate or --lane: sala picks the name (<lead>-N, the lowest free N from 2), makes the role back, the lead's own lane, model and effort and a mandate naming the one item. Refused unless SALA_OP_AUTOSPAWN=on and the call comes over ssh from SALA_OP_AUTOSPAWN_FROM; never from a session's pane. Exit 10 door closed, 2 wrong shape, 11 over a cap (one per project, four in all; a cap that is not a number above 0 falls back to these), 12 the item has one, 13 the lead is not on the project's agents map, 14 the lead has no lane, 15 no free name; see THE AUTO SPAWN DOOR in lib/op.sh
  retire NAME --auto --item NAME#N --from stackshot-auto
                                            ends an auto-spawned engineer, NO words: NAME must be an auto engineer whose marker item is exactly --item and whose session is live (the marker is bound to the tmux session it was written for); the same switch and ssh-source rule as spawn --auto; never from a session's pane; no other flag. The idle tick (sala-watch) retires one idle SALA_OP_AUTOSPAWN_IDLE_MIN minutes (default 30) whose item the board says is completed; see THE AUTO RETIRE in lib/op.sh
  spawn NAME --side (--fork-of AGENT | --project <page key> --item NAME#N (or board#N)) [--item NAME#N (or board#N)] [--agents A,B] [--mandate FILE|TEXT] [--lane L] [--model M] [--effort E] [--cwd DIR] [--no-confirm]
                                            a side conversation (NAME contains -side-; sala spawn --suggest-name --side … suggests one): a fork of AGENT, or a fresh session about the item; on no agents map
  reboot                                    the clean reboot protocol (reboot --go): needs the owner's words; --plan shows reboot --status
  poweroff                                  the same protocol ending in a power-off (reboot --go --poweroff): the box stays off until someone powers it on; needs the owner's words; --plan shows reboot --status
EOF
    printf '%s' "$_t"
}
op_bad() { OP_BAD="$*"; OP_REFUSAL="$*"; echo "✗ $*" >&2; }
# A call refused at queue time leaves one line in the op log, beside the "queued" lines (the text on stderr is the caller's alone): op refused: <verb> by <from>: <why, first line> — "<words>".
# An EXIT trap, set once the verb is known, reads the globals below, so a die and a plain return both land here; OP_QUEUED says the marker was written.
OP_Q_VERB=""; OP_Q_FROM=""; OP_Q_WORDS=""; OP_QUEUED=0; OP_REFUSAL=""; OP_AUTO_TRIED=0
op_caller_facts() {  # → one line of what the shell can read of this call without privileges: pid, ppid, the parent's name, uid, the user the environment names; no environment dump, no secret
    local pc="" u; [ -r "/proc/$PPID/comm" ] && read -r pc < "/proc/$PPID/comm"; u=${USER:-${LOGNAME:-}}
    pc=${pc:0:30}; u=${u:0:40}; pc=${pc//[^[:alnum:]._-]/_}; u=${u//[^[:alnum:]._-]/_}   # a name is data: no space, parenthesis or x=y can fake a field on the line
    op_one_line "pid=$$ ppid=$PPID parent=$pc uid=$(id -u 2>/dev/null) user=$u"
}
op_refused_exit() {
    local rc=$? why w v f
    [ "$rc" != 0 ] && [ "$OP_QUEUED" != 1 ] || return 0
    [ -z "${OP_Q_ID:-}" ] || op_lists_drop "$OP_Q_ID"
    [ -z "${OP_AUTO_NAME:-}" ] || rm -f "$SALA_AUTO_DIR/$OP_AUTO_NAME"   # an auto spawn's reserved place, given back when nothing was queued
    why="${SALA_DIE_MSG:-${OP_REFUSAL:-not queued (exit $rc)}}"; why=$(op_one_line "$(printf '%s\n' "$why" | head -n 1)"); why=${why#refused: }   # one line: no tab, CR or newline reaches the log (a forged second line)
    w=$(op_one_line "$OP_Q_WORDS"); w=${w:0:120}; v=$(op_one_line "$OP_Q_VERB"); f=$(op_one_line "${OP_Q_FROM:-$(op_hearer)}")
    [ "${OP_AUTO_TRIED:-0}" != 1 ] || why="$why (caller $(op_caller_facts))"   # the auto door: --from is only a claim, so the line also says who really called
    op_log "op refused: $v by $f: $why${w:+ — \"$w\"}" 2>/dev/null; return 0
}
op_has_cwd() {  # <verb> <args…> → 0 for a revive or wake that carries --cwd
    local v=$1 a; shift; case "$v" in revive|wake) ;; *) return 1 ;; esac
    for a in "$@"; do [ "$a" = --cwd ] && return 0; done
    return 1
}
op_cwd_of() {  # <args…> → the folder --cwd names, as it stands
    while [ $# -gt 1 ]; do [ "$1" = --cwd ] && { printf '%s\n' "$2"; return 0; }; shift; done
    return 0
}
op_cwd_ok() {  # <how many --cwd> <how many --only> <dir> → 0 when the queue takes this --cwd (common.sh, THE FOLDER OF A RELAUNCH); 1 with OP_BAD said
    [ "$1" = 1 ] || { op_bad "--cwd is given once"; return 1; }
    [ "$2" = 1 ] || { op_bad "--cwd moves one session: it needs exactly one --only NAME"; return 1; }
    relaunch_dir_ok "$3" || { op_bad "$RD_WHY"; return 1; }
}
op_host_ok() {  # <host> → 0 when it is this box or a SALA_FLEET_HOSTS name
    case "$1" in ''|-*|*[!A-Za-z0-9._-]*) op_bad "'$1' is not a host name"; return 1;; esac
    [ "$1" = "$_SALA_HN" ] && return 0
    fleet_host_retired "$1" && { op_bad "'$1' is marked retired in the fleet names file"; return 1; }
    case " $SALA_FLEET_HOSTS " in *" $1 "*) return 0;; esac
    op_bad "'$1' is not a fleet host (SALA_FLEET_HOSTS: ${SALA_FLEET_HOSTS:-none}; this box: $_SALA_HN)"; return 1
}
op_session_ok() { case "$1" in ''|-*|*[[:space:]:]*) op_bad "'${1:-}' is not a session name"; return 1;; esac; return 0; }
# op_shape <verb> [args…] → 0 with OP_RUN (the verb's argv), OP_PLAN (its dry run's argv, or none), OP_PLAN_NOTE, OP_LOCK
# (own: the verb takes the recycle lock itself · hold: the runner keeps it), OP_SET (a relaunch's set follows), OP_KIND
# (SALA_RELAUNCH_KIND for the waiting line) and OP_TARGETS (the sessions it names, for conflicts); 1 with OP_BAD said. THE PARALLEL RULE'S
# DECLARATION (the header) is made by the verb's own branch: OP_PAR=par says it may run beside others, OP_KEYS the names it
# touches (OP_TARGETS when it names none of its own). The default is solo, and the end of this function turns a par verb back
# into solo when it touches no name, and gives a par verb OP_LOCK=share.
op_shape() {
    local verb="${1:-}"; shift || true; local a s flags=() hosts=() only=() sess=() lane="" name="" steps="" me cwd="" ncwd=0
    OP_RUN=(); OP_PLAN=(); OP_PLAN_NOTE=""; OP_LOCK=hold; OP_SET=""; OP_KIND=""; OP_TARGETS=""; OP_BAD=""; OP_PAR=solo; OP_KEYS=""; me=$_SALA_HN
    case "$verb" in
    recycle)
        op_verb_flags_r "$verb"
        for a in "$@"; do
            op_takes "$a" || { op_switches_r; op_bad "recycle takes $OP_SWITCHES, not '$a'"; return 1; }
            case " ${flags[*]-} " in *" $a "*) ;; *) flags+=("$a");; esac
        done
        OP_RUN=(recycle ${flags[@]+"${flags[@]}"}); OP_LOCK=own; OP_SET=1
        case " ${flags[*]-} " in *" --force "*) OP_PLAN=(revive --dry-run --force);; *) OP_PLAN=(revive --dry-run);; esac   # the sweep's verdicts, in line (recycle --dry-run detaches and prints one line)
        case " ${flags[*]-} " in *" --update "*) OP_PLAN_NOTE="would update the CLI first: $(claude_ver) → the latest release (claude update), then the sweep below";; esac ;;
    update)
        for a in "$@"; do case "$a" in --fleet) flags=(--fleet);; -*) op_bad "update takes host names or --fleet, not '$a'"; return 1;; *) op_host_ok "$a" || return 1; hosts+=("$a");; esac; done
        [ ${#flags[@]} -gt 0 ] && [ ${#hosts[@]} -gt 0 ] && { op_bad "update takes either --fleet or host names, not both"; return 1; }
        OP_RUN=(update ${hosts[@]+"${hosts[@]}"} ${flags[@]+"${flags[@]}"}); OP_KIND=update
        if [ ${#hosts[@]} -eq 0 ] || [[ " ${hosts[*]} " == *" $me "* ]]; then OP_LOCK=own; OP_SET=1; fi   # this box's leg is a recycle
        if [ ${#hosts[@]} -eq 0 ] && [ ${#flags[@]} -eq 0 ]; then OP_PLAN_NOTE="this box: claude update ($(claude_ver) → the latest release), then every pane relaunched (= recycle --update --force)"
        elif [ ${#flags[@]} -gt 0 ]; then OP_PLAN_NOTE="every fleet host (${SALA_FLEET_HOSTS:-none configured}), then this box ($me): hosts checked by name here, not over ssh (a sleeping one is skipped, not failed)"
        else OP_PLAN_NOTE="hosts: ${hosts[*]} — checked by name against the fleet list, not over ssh (a sleeping one is skipped, not failed)"; fi ;;
    revive)
        while [ $# -gt 0 ]; do case "$1" in
            --only) op_session_ok "${2:-}" || return 1; only+=("$2"); shift ;;
            --force) flags=(--force) ;;
            --cwd) [ $# -ge 2 ] || { op_bad "--cwd needs a folder"; return 1; }; cwd=$2; ncwd=$((ncwd + 1)); shift ;;
            *) op_bad "revive takes --only NAME and --force only (and --cwd DIR with one name), not '$1'"; return 1 ;;
        esac; shift; done
        OP_TARGETS="${only[*]-}"   # before the folder check: a marker whose folder is gone still names its session (op_targets)
        for s in ${only[@]+"${only[@]}"}; do OP_RUN+=(--only "$s"); done
        OP_RUN=(revive ${OP_RUN[@]+"${OP_RUN[@]}"} ${flags[@]+"${flags[@]}"})
        if [ "$ncwd" -gt 0 ]; then op_cwd_ok "$ncwd" "${#only[@]}" "$cwd" || return 1; OP_RUN+=(--cwd "$cwd"); OP_PLAN_NOTE="would relaunch ${only[0]} in $cwd and write that folder into its pane-map row once the claude is up; the plan below is revive --dry-run"; fi
        OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_LOCK=own; OP_SET=1 ;;
    restore)
        # a session whose tmux session is gone, from its pane-map row (lib/restore.sh): `restore NAME…` is the verb's own form, the queue's marker keeps `--only NAME` like revive's.
        # No sweep (--missing) and no flag: the plan is the verb's --dry-run; the runner's unit passes ops_guard like every queued verb (common.sh op_unit_caller).
        while [ $# -gt 0 ]; do case "$1" in
            --only) op_session_ok "${2:-}" || return 1
                    case " ${only[*]-} " in *" $2 "*) op_bad "restore names '$2' twice"; return 1;; esac
                    only+=("$2"); shift ;;
            --missing) op_bad "restore --missing (a sweep of every missing session) is not queued: name the sessions with --only NAME"; return 1 ;;
            *) op_bad "restore takes --only NAME only, not '$1'"; return 1 ;;
        esac; shift; done
        [ ${#only[@]} -ge 1 ] || { op_bad "restore needs at least one --only NAME"; return 1; }
        OP_RUN=(restore "${only[@]}"); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_LOCK=own; OP_SET=1; OP_TARGETS="${only[*]}"
        OP_PLAN_NOTE="would create each session's tmux session (detached, in the directory of its pane-map row; for a back agent, in SALA_BACK_CWD when that names a directory), then revive --only resumes its conversation: its lane, model and effort rows, inbox hold and duplicate-conversation guard are revive's own; the plan below is restore --dry-run" ;;
    sleep|wake)
        # idle sessions put to sleep and woken (lib/sleep.sh, lib/wake.sh; common.sh THE SLEEPING SESSIONS): `--only NAME` only, one or more, no flag. The plan is the verb's --dry-run.
        # A sleep is PARALLEL (it only ends the claude of a named, live pane, like retire) when every name is a live tmux session; a wake runs the revive that resumes the pane, which takes the recycle lock itself
        local proj="" formove=""
        while [ $# -gt 0 ]; do case "$1" in
            --only) op_session_ok "${2:-}" || return 1
                    case " ${only[*]-} " in *" $2 "*) op_bad "$verb names '$2' twice"; return 1;; esac
                    only+=("$2"); shift ;;
            --cwd) [ "$verb" = wake ] || { op_bad "sleep takes --only NAME only, or --project KEY, not '$1'"; return 1; }
                    [ $# -ge 2 ] || { op_bad "--cwd needs a folder"; return 1; }; cwd=$2; ncwd=$((ncwd + 1)); shift ;;
            --for-move) [ "$verb" = sleep ] && [ -z "$formove" ] && [[ ${2:-} =~ ^[a-z0-9][a-z0-9-]{0,31}$ ]] || { op_bad "sleep takes --for-move VM once, with a VM name"; return 1; }
                    formove=$2; shift ;;
            --project) [ "$verb" = sleep ] || { op_bad "$verb takes --only NAME only (and --cwd DIR with one name), not '$1'"; return 1; }
                    [ -z "$proj" ] || { op_bad "sleep names its project once"; return 1; }
                    declare -F sleep_project_id_r >/dev/null || . "$SALA_ROOT/lib/wrapup.sh"
                    sleep_project_id_r proj "${2:-}" || { op_bad "'${2:-}' is not a project key (the page key without projects/: words of letters, digits, . _ - joined by single slashes, like team/alpha)"; return 1; }
                    shift ;;
            *) op_bad "$verb takes --only NAME only$([ "$verb" = sleep ] && echo ", or --project KEY" || echo " (and --cwd DIR with one name)"), not '$1'"; return 1 ;;
        esac; shift; done
        [ -z "$formove" ] || { [ -z "$proj" ] && [ ${#only[@]} -eq 1 ]; } || { op_bad "sleep --for-move goes with exactly one --only NAME"; return 1; }
        if [ -n "$proj" ]; then   # THE ASKED SLEEP (the header): a whole project on the owner's words; the sessions are known only when it runs, so it names none and runs alone
            [ ${#only[@]} -eq 0 ] || { op_bad "sleep --project and --only each stand alone: a project, or named sessions"; return 1; }
            OP_RUN=(sleep --project "$proj" --asked); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS=""
            OP_PLAN_NOTE="would put every session of project $proj to sleep together, its front agents too (never one session alone), with no quiet rule and no settle time: the activity reading, the pin and every in-flight check still hold. When the asking session is one of them, the asking session sleeps once idle (by itself once its turn has ended, however long that runs, last of all); the plan below is sleep --project $proj --asked --dry-run"
            return 0
        fi
        OP_TARGETS="${only[*]-}"
        [ "$ncwd" = 0 ] || op_cwd_ok "$ncwd" "${#only[@]}" "$cwd" || return 1
        [ ${#only[@]} -ge 1 ] || { op_bad "$verb needs at least one --only NAME$([ "$verb" = sleep ] && echo " (or --project KEY)")"; return 1; }
        OP_RUN=("$verb" "${only[@]}"); [ "$ncwd" = 0 ] || OP_RUN=(wake --only "${only[0]}" --cwd "$cwd")
        [ -z "$formove" ] || OP_RUN=(sleep "${only[0]}" --for-move "$formove")
        OP_PLAN=("${OP_RUN[@]}" --dry-run)
        if [ "$verb" = sleep ]; then
            OP_PAR=par; for s in "${only[@]}"; do tmux has-session -t "=$s" 2>/dev/null || OP_PAR=solo; done
            OP_PLAN_NOTE="would end the claude of each named session that is idle with nothing in flight (never a front agent), keeping its tmux session and pane-map row, and mark it sleeping; the plan below is sleep --dry-run"
            [ -z "$formove" ] || OP_PLAN_NOTE="would put ${only[0]} to sleep for a move into the VM $formove, a front agent too, every other check kept; the plan below is sleep --for-move --dry-run"
        else
            OP_LOCK=own; OP_SET=1
            OP_PLAN_NOTE="would take each sleeping session's marker off and resume its conversation by its id in its pane (revive --only: lane, model and effort rows, inbox hold and duplicate-conversation guard are revive's own); the plan below is wake --dry-run"
            [ "$ncwd" = 0 ] || OP_PLAN_NOTE="would take the sleeping marker off ${only[0]} and resume its conversation in $cwd, then write that folder into its pane-map row once the claude is up; the plan below is wake --dry-run"
        fi ;;
    retire)
        local byid=""
        [ $# -ge 1 ] || { op_bad "retire needs a session name (or --id <conversation-id>)"; return 1; }
        if [ "$1" = --id ]; then
            [ $# -ge 2 ] || { op_bad "retire --id needs a conversation id"; return 1; }
            byid="$2"; shift 2
        else op_session_ok "$1" || return 1; name="$1"; shift; fi
        op_verb_flags_r "$verb"
        while [ $# -gt 0 ]; do
            [ "$1" != --force ] || { op_bad "retire has no --force any more: use --busy (retire a session that is not idle) or --skip-writeup (retire a side session before \`sala side done\`)"; return 1; }
            op_takes "$1" || { op_switches_r; op_bad "retire takes $OP_SWITCHES, not '$1'"; return 1; }
            flags+=("$1"); shift
        done
        if [ -n "$byid" ]; then
            # the session is resolved from the conversation id only at run time (retire's registry_resolve), so what it touches is not known here: solo, no target named
            case "$byid" in ''|-*|*[[:space:]]*) op_bad "'$byid' is not a conversation id"; return 1 ;; esac
            OP_RUN=(retire --id "$byid" ${flags[@]+"${flags[@]}"}); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS=""
        else
            OP_RUN=(retire "$name" ${flags[@]+"${flags[@]}"}); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS="$name"
            # PARALLEL: yes, when the name is a live tmux session, which is all retire acts on
            tmux has-session -t "=$name" 2>/dev/null && OP_PAR=par
        fi ;;
    close-shell|forget-row)
        [ $# -ge 1 ] || { op_bad "$verb needs a session name"; return 1; }
        op_session_ok "$1" || return 1; name="$1"; shift
        op_verb_flags_r "$verb"
        while [ $# -gt 0 ]; do
            op_takes "$1" || { op_switches_r; op_bad "$verb takes $OP_SWITCHES, not '$1'"; return 1; }
            flags+=("$1"); shift
        done
        OP_RUN=("$verb" "$name" ${flags[@]+"${flags[@]}"}); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS="$name"
        # PARALLEL: yes, the name is a tmux session name or a pane-map row as it stands
        { tmux has-session -t "=$name" 2>/dev/null || [ -n "$(ledger_row "$name")" ]; } && OP_PAR=par ;;
    move)
        [ $# -ge 1 ] || { op_bad "move needs a session name: move NAME --to MACHINE"; return 1; }
        op_session_ok "$1" || return 1; name="$1"; shift
        [ $# -eq 2 ] && [ "$1" = --to ] && [[ $2 =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { op_bad "move takes NAME --to MACHINE and nothing else (--settle is run by hand)"; return 1; }
        # SOLO (the default): it ends with the other machine resuming the session, and nothing else here should run beside that
        OP_RUN=(move "$name" --to "$2"); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS="$name" ;;
    retire-machine)
        [ $# -ge 1 ] || { op_bad "retire-machine needs a machine name"; return 1; }
        case "$1" in ''|-*) op_bad "retire-machine needs a machine name first, not '$1'"; return 1 ;; esac
        [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { op_bad "'$1' is not a machine name (letters, digits, . _ -)"; return 1; }
        name="$1"; shift
        while [ $# -gt 0 ]; do case "$1" in
            --also) [ $# -ge 2 ] && [[ $2 =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { op_bad "--also needs a machine name (letters, digits, . _ -)"; return 1; }; flags+=("$1" "$2"); shift ;;
            *) op_bad "retire-machine takes NAME and --also WORD only, not '$1'"; return 1 ;;
        esac; shift; done
        # SOLO (the default): it edits the machine files and the units the other operations read; no session is a target
        OP_RUN=(retire-machine "$name" ${flags[@]+"${flags[@]}"}); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS="" ;;
    rename)
        [ $# -eq 2 ] || { op_bad "rename takes exactly OLD NEW"; return 1; }
        op_session_ok "$1" && op_session_ok "$2" || return 1
        OP_RUN=(rename "$1" "$2"); OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS="$1 $2"
        # stackshot serializes renames per project page (a second one is answered 409 "in progress"), so two renames of one project's agents queue one after the other: the project's page key,
        # from the project record the plan reads (rename_record_plan), is a third key. A record that cannot say (stale, missing, no entry to rename, two projects) adds none: the names alone, as before.
        OP_KEYS="$1 $2"; if rename_record_plan "$1" "$2" >/dev/null 2>&1 && [ -n "$RL_HUB" ]; then OP_KEYS="$1 $2 proj:$RL_HUB"; fi
        # PARALLEL: yes, both names are session names, as tmux and the pane map know them (a sleeper whose tmux session is gone has its map row alone)
        OP_PAR=par ;;
    lane)
        local nocc=()   # --skip-connector-check, taken only as the last word, so the positions of the others stay
        if [ $# -gt 0 ] && [ "${!#}" = --skip-connector-check ]; then nocc=(--skip-connector-check); set -- "${@:1:$#-1}"; fi
        [ $# -ge 2 ] || { op_bad "lane takes <lane> <session>…, <lane> --all, default <lane>, or fallback <lane>"; return 1; }
        if [ "$1" = fallback ]; then
            # the dormant lane's whole population to its fallback (lib/lane.sh, THE LANE FALLBACK): who moves is read at run time, so no target is named
            [ $# -eq 2 ] || { op_bad "lane fallback takes one lane, nothing else"; return 1; }
            lane_known "$2" || { op_bad "'$2' is not a lane (one of: $SALA_LANES_KNOWN)"; return 1; }
            _lane_norm_r lane "$2"; OP_RUN=(lane fallback "$lane"); OP_LOCK=own; OP_SET=1
        elif [ "$1" = default ]; then
            lane_known "$2" || { op_bad "'$2' is not a lane (one of: $SALA_LANES_KNOWN)"; return 1; }
            [ $# -eq 2 ] || { op_bad "lane default takes one lane, nothing else"; return 1; }
            _lane_norm_r lane "$2"; OP_RUN=(lane default "$lane")
        else
            lane_known "$1" || { op_bad "'$1' is not a lane (one of: $SALA_LANES_KNOWN)"; return 1; }
            _lane_norm_r lane "$1"; shift   # a renamed lane's old name is accepted and queued under the current one
            if [ "$1" = --all ]; then [ $# -eq 1 ] || { op_bad "lane <lane> --all takes nothing else"; return 1; }; OP_RUN=(lane "$lane" --all); OP_LOCK=own; OP_SET=1
            else for s in "$@"; do op_session_ok "$s" || return 1; sess+=("$s"); done
                 OP_RUN=(lane "$lane" "${sess[@]}"); OP_LOCK=own; OP_SET=1; OP_TARGETS="${sess[*]}"; fi
        fi
        if [ "${#nocc[@]}" -gt 0 ]; then
            [ "${OP_RUN[1]}" != fallback ] || { op_bad "lane fallback takes no --skip-connector-check: it only warns"; return 1; }
            OP_RUN+=("${nocc[@]}")
        fi
        OP_PLAN=("${OP_RUN[@]}" --dry-run) ;;
    model)
        # the model and effort the sessions are relaunched on (the header; lib/model.sh): recorded, then each session switched
        # or relaunched on them. The checks are model.sh's own (model_valid, effort_known, model_batch_shape); the sessions
        # themselves are checked by the plan (model … --dry-run refuses an unknown one, and with it the whole operation).
        # --record-only and --dry-run are not queue arguments.
        local model="" effort=""
        [ $# -ge 2 ] || { op_bad "model takes <model> [--effort <level>] <session>… (several sessions, one notice), <session> <model> [--effort <level>], <session> --clear, or --clear <session>…"; return 1; }
        if [ "$1" = --clear ]; then   # the batch clear: --clear <session>…
            shift
            for s in "$@"; do op_session_ok "$s" || return 1; case " ${sess[*]-} " in *" $s "*) ;; *) sess+=("$s");; esac; done
            OP_RUN=(model --clear "${sess[@]}"); OP_TARGETS="${sess[*]}"   # drops rows: no relaunch, so the runner keeps the lock and no set follows
            OP_PLAN_NOTE="would drop the model record of ${sess[*]}: the next relaunch of each takes its transcript's model and effort again (nothing is relaunched now); one result for all"
        elif model_batch_shape "$@"; then   # the batch: <model> [--effort <level>] <session>…
            model="$1"; shift
            while [ $# -gt 0 ]; do case "$1" in
                --effort) [ -z "$effort" ] || { op_bad "model takes --effort once"; return 1; }
                          effort_known "${2:-}" || { op_bad "'${2:-}' is not an effort (one of: $SALA_EFFORTS_KNOWN)"; return 1; }
                          effort="$2"; shift ;;
                -*) op_bad "model takes <model> [--effort <level>] <session>…, not '$1'"; return 1 ;;
                *) op_session_ok "$1" || return 1; case " ${sess[*]-} " in *" $1 "*) ;; *) sess+=("$1");; esac ;;
            esac; shift; done
            [ ${#sess[@]} -gt 0 ] || { op_bad "model $model needs at least one session: model <model> [--effort <level>] <session>…"; return 1; }
            OP_RUN=(model "$model"); [ -n "$effort" ] && OP_RUN+=(--effort "$effort"); OP_RUN+=("${sess[@]}")
            OP_LOCK=own; OP_SET=1; OP_TARGETS="${sess[*]}"
            OP_PLAN_NOTE="would record the model for ${#sess[@]} session(s), then switch each pane in place when it is idle with an empty input box (its saved defaults put back), else relaunch it; the relaunches go together, in one sweep, and the result is one notice with a line per session; the plan below says which path each takes"
        else   # the single-session shape, as it was: <session> <model> [--effort <level>] | <session> --clear
            op_session_ok "$1" || return 1; name="$1"; shift
            if [ "$1" = --clear ]; then
                [ $# -eq 1 ] || { op_bad "model <session> --clear takes nothing else"; return 1; }
                OP_RUN=(model "$name" --clear); OP_TARGETS="$name"   # drops a row: no relaunch, so the runner keeps the lock and no set follows
                OP_PLAN_NOTE="would drop the model record of '$name': its next relaunch takes its transcript's model and effort again (nothing is relaunched now)"
            else
                case "$1" in -*) op_bad "model takes a model (one of: $SALA_MODEL_FAMILIES, or a full id claude-…), not '$1'"; return 1;; esac
                model_valid "$1" || { op_bad "'$1' is not a model (one of: $SALA_MODEL_FAMILIES, or a full model id: claude- then lowercase letters, digits, dots, dashes)"; return 1; }
                model="$1"; shift
                while [ $# -gt 0 ]; do case "$1" in
                    --effort) [ -z "$effort" ] || { op_bad "model takes --effort once"; return 1; }
                              effort_known "${2:-}" || { op_bad "'${2:-}' is not an effort (one of: $SALA_EFFORTS_KNOWN)"; return 1; }
                              effort="$2"; shift ;;
                    *) op_bad "model takes <model> [--effort <level>] <session>… or <session> <model> [--effort <level>] or <session> --clear, not '$1'"; return 1 ;;
                esac; shift; done
                OP_RUN=(model "$name" "$model"); [ -n "$effort" ] && OP_RUN+=(--effort "$effort")
                OP_LOCK=own; OP_SET=1; OP_TARGETS="$name"
                OP_PLAN_NOTE="would record the model, then switch the pane in place when it is idle with an empty input box (its saved defaults put back), else relaunch it; the plan below says which"
            fi
        fi
        OP_PLAN=("${OP_RUN[@]}" --dry-run) ;;
    provision)
        while [ $# -gt 0 ]; do case "$1" in
            --only) [[ "${2:-}" =~ ^[A-Za-z0-9_-]+(,[A-Za-z0-9_-]+)*$ ]] || { op_bad "provision --only takes step names joined by commas, e.g. --only settings,deploy"; return 1; }; steps="$2"; shift ;;
            -*) op_bad "provision takes --only STEP[,STEP…] and host names only, not '$1'"; return 1 ;;
            *) op_host_ok "$1" || return 1; hosts+=("$1") ;;
        esac; shift; done
        OP_RUN=(provision ${steps:+--only "$steps"} ${hosts[@]+"${hosts[@]}"}); OP_KIND=provision
        [ ${#hosts[@]} -eq 0 ] && { OP_LOCK=own; OP_SET=1; }   # the whole fleet: its last act is a recycle of this box
        OP_PLAN_NOTE="$([ ${#hosts[@]} -eq 0 ] && echo "every fleet host (${SALA_FLEET_HOSTS:-none configured}), then this box ($me), then recycle --update --force" || echo "hosts: ${hosts[*]} (no recycle)")${steps:+ · steps: $steps} — hosts checked by name against the fleet list, not over ssh" ;;
    spawn)
        # a project agent's session (the header): the cheap checks here, the page checks in the plan (spawn --dry-run)
        local project="" role="" surface="" surface_set="" mandate="" mkind="" slane="" model="" effort="" cwd="" go="" side="" forkof="" item="" agents=""
        [ $# -ge 1 ] || { op_bad "spawn needs a session name first: spawn NAME --project <page key> --role back|none [--mandate FILE|TEXT] … (or spawn NAME --side …)"; return 1; }
        case "$1" in -*) op_bad "spawn needs a session name first, not '$1'"; return 1;; esac
        name="$1"; shift
        agent_name_ok "$name" || { op_bad "'$name' is not an agent name: lowercase letters, digits and dashes only, no dash at either end, at most $SALA_AGENT_NAME_MAX characters (salamander spawn --suggest-name --project <key> --role <role>, or --side …, suggests one)"; return 1; }
        while [ $# -gt 0 ]; do case "$1" in
            --project) project="${2:-}"; shift ;;
            --role) role="${2:-}"; shift ;;
            --surface) surface="${2:-}"; surface_set=1; shift ;;
            --mandate|--brief|--prompt) mkind="$1"; mandate="${2-}"; shift ;;
            --lane) slane="${2:-}"; shift ;;
            --model) model="${2:-}"; shift ;;
            --effort) effort="${2:-}"; shift ;;
            --cwd) cwd="${2:-}"; shift ;;
            --no-confirm) go=1 ;;
            --side) side=1 ;;
            --fork-of) forkof="${2:-}"; shift ;;
            --item) item="${2:-}"; shift ;;
            --agents) agents="${2:-}"; shift ;;
            *) op_bad "spawn takes --project, --role, --surface, --mandate (or --brief, --prompt), --lane, --model, --effort, --cwd and --no-confirm (a side conversation: --side, --fork-of, --item, --agents), not '$1'"; return 1 ;;
        esac; shift 2>/dev/null || break; done
        if [ -n "$side" ]; then   # a side conversation (the header): no page, no role, no mandate required; exactly one of a fork and a project
            [ -z "$role" ] || { op_bad "a side conversation takes no --role: it is on no page's agents map"; return 1; }
            [ -z "$surface_set" ] || { op_bad "a side conversation takes no --surface: it is on no page's agents map"; return 1; }
            case "$name" in *-side-?*) ;; *) op_bad "a side session's name contains -side- (<prefix>-side-<word><nn>), not '$name' (salamander spawn --suggest-name --side --fork-of AGENT | --project KEY suggests one)"; return 1;; esac
            if [ -n "$forkof" ]; then
                [ -z "$project" ] && [ -z "$agents" ] || { op_bad "--fork-of takes no --project and no --agents: a fork continues one agent's conversation"; return 1; }
                op_session_ok "$forkof" || return 1
            else
                page_key_ok "$project" || { op_bad "a side conversation needs --fork-of AGENT, or --project <page key> --item NAME#N (or board#N) — <dir>/<slug> with the dir one of ${SALA_PAGE_DIRS// /, } — not '${project:-nothing}'"; return 1; }
                [ -n "$item" ] || { op_bad "a side conversation about a project needs --item NAME#N (or board#N): the item it is about"; return 1; }
            fi
            [ -z "$item" ] || item_id_ok "$item" || { op_bad "--item takes a board item id as shown (<board name>#N such as ops#9023 or board#N, sN, board-tmp-box#N), not '$item'"; return 1; }
            [ -z "$agents" ] || [[ "$agents" =~ ^[a-z0-9-]+(,[a-z0-9-]+)*$ ]] || { op_bad "--agents takes agent names joined by commas (lowercase letters, digits, dashes), not '$agents'"; return 1; }
        else
            [ -z "$forkof$item$agents" ] || { op_bad "--fork-of, --item and --agents go with --side"; return 1; }
            page_key_ok "$project" || { op_bad "spawn needs --project <page key> — <dir>/<slug> with the dir one of ${SALA_PAGE_DIRS// /, }, lowercase letters, digits and dashes (projects/site-redesign, projects/demo) — not '${project:-nothing}'"; return 1; }
            case "$role" in front|back|none) ;; *) op_bad "spawn needs --role front, --role back or --role none, not '${role:-nothing}'"; return 1;; esac
            [ -z "$surface_set" ] || case "$surface" in sala) [ "$role" != none ] || { op_bad "--surface sala conflicts with --role none: a session with no agent role answers nowhere but sala and has no surface to set; drop --surface (it goes with --role front or back)"; return 1; }; surface="" ;; slack) [ "$role" = front ] || { op_bad "a slack agent is a front agent: --surface slack goes with --role front, not --role $role"; return 1; } ;; *) op_bad "--surface takes sala or slack, not '$surface'"; return 1;; esac
        fi
        [ -z "$mkind" ] || [ -n "$mandate" ] || { op_bad "$mkind needs a file or text, not an empty argument"; return 1; }
        [ "$role" = back ] && [ -z "$mandate" ] && { op_bad "a back agent needs --mandate FILE|TEXT (a background agent reads its mandate at its first prompt, and nobody briefs it)"; return 1; }
        [ "$mkind" = --brief ] && { [ -f "$mandate" ] && [ -r "$mandate" ] || { op_bad "--brief needs a readable file, not '$mandate' (text goes with --mandate or --prompt)"; return 1; }; }
        [ -z "$slane" ] || lane_known "$slane" || { op_bad "'$slane' is not a lane (one of: $SALA_LANES_KNOWN)"; return 1; }
        case "$effort" in ""|low|medium|high|xhigh|max) ;; *) op_bad "invalid --effort '$effort'"; return 1;; esac
        case "$model" in *[!A-Za-z0-9._-]*) op_bad "invalid --model '$model'"; return 1;; esac
        [ -z "$cwd" ] || [ -d "$cwd" ] || { op_bad "--cwd '$cwd' is not a directory"; return 1; }
        if [ -n "$side" ]; then
            OP_RUN=(spawn "$name" --side)
            if [ -n "$forkof" ]; then OP_RUN+=(--fork-of "$forkof"); else OP_RUN+=(--project "$project"); fi
            [ -n "$item" ] && OP_RUN+=(--item "$item"); [ -n "$agents" ] && OP_RUN+=(--agents "$agents")
        else OP_RUN=(spawn "$name" --project "$project" --role "$role"); [ "$surface" = slack ] && OP_RUN+=(--surface slack); fi
        [ -n "$mandate" ] && OP_RUN+=("$mkind" "$mandate")
        [ -n "$slane" ] && { _lane_norm_r slane "$slane"; OP_RUN+=(--lane "$slane"); }; [ -n "$model" ] && OP_RUN+=(--model "$model"); [ -n "$effort" ] && OP_RUN+=(--effort "$effort")
        [ -n "$cwd" ] && OP_RUN+=(--cwd "$cwd"); [ -n "$go" ] && OP_RUN+=(--no-confirm)
        OP_PLAN=("${OP_RUN[@]}" --dry-run); OP_TARGETS="$name"
        # PARALLEL: yes. It makes the one session $name; a fork also reads the conversation of the agent it forks, so that name is
        # held too (a retire or rename of the source waits for the fork to start, and the conflict check at queue time is unchanged)
        OP_PAR=par; OP_KEYS="$name${forkof:+ $forkof}"
        if [ -n "$side" ]; then
            OP_PLAN_NOTE="a side conversation, on no agents map ($([ -n "$forkof" ] && echo "a fork of $forkof's live conversation" || echo "a fresh session about $item of $project")): the dry run finds the agent to fork or the project's page, and checks the name is not live and the lane can launch; the session is made at run time and retires only on ${SALA_OWNER_NAME}'s word, once it ran \`sala side done\`"
        elif [ "$role" = none ]; then
            OP_PLAN_NOTE="a new session named after $project with no agent role: on no agents map, nothing is registered with stackshot (a name the record lists refuses the operation); the dry run checks that the name is not live and that the lane can launch; the session is made at run time and starts in the home folder"
        else
        OP_PLAN_NOTE="a new $role${surface:+ ($surface surface)} agent of $project: the dry run reads stackshot's project record for the name (a name not on it refuses the operation: exit 3 and the REGISTER: line with stackshot's register command; a record that cannot answer: exit 6), that the name is not live and that the lane can launch; the session is made at run time"
        fi ;;
    reboot)
        [ $# -eq 0 ] || { op_bad "reboot takes no argument (it is reboot --go, the clean reboot protocol)"; return 1; }
        OP_RUN=(reboot --go); OP_PLAN=(reboot --status); OP_KIND=reboot
        OP_PLAN_NOTE="the clean reboot protocol (docs/reboot-contract.md): pause inbound, drain every pane, flush and stop the hooks, reboot; the box comes back on its own and its boot half resumes everything" ;;
    poweroff)
        [ $# -eq 0 ] || { op_bad "poweroff takes no argument (it is reboot --go --poweroff, the clean reboot protocol ending in a power-off)"; return 1; }
        OP_RUN=(reboot --go --poweroff); OP_PLAN=(reboot --status); OP_KIND=reboot
        OP_PLAN_NOTE="the clean reboot protocol (docs/reboot-contract.md) ending in a power-off: pause inbound, drain every pane, flush and stop the hooks, then POWER OFF; the box stays off until someone powers it on, and its boot half then resumes everything" ;;
    *) op_bad "unknown verb '${verb:-}' (one of: $SALA_OP_VERBS)"; return 1 ;;
    esac
    # the declaration, checked once for every verb (THE PARALLEL RULE, the header): a par verb that names nothing, or that holds the
    # runner's lock, is solo; one that stays par takes the recycle lock SHARED
    if [ "$OP_PAR" = par ]; then
        [ -n "$OP_KEYS" ] || OP_KEYS="$OP_TARGETS"
        if [ -z "${OP_KEYS// /}" ] || [ "$OP_LOCK" != hold ]; then OP_PAR=solo; OP_KEYS=""; else OP_LOCK=share; fi
    fi
    return 0
}
op_targets_of() { ( op_shape "$@" >/dev/null 2>&1; echo "$OP_TARGETS" ); }   # <verb> [args…] → the sessions it names (in a subshell: the OP_* of the caller stay)
op_targets() { local a; mapfile -t a < <(op_vals "$1" arg); op_targets_of "$(op_val "$1" verb)" ${a[@]+"${a[@]}"}; }   # <id> → the same
op_conflict_with() {  # <verb> <targets> [id to skip] → the id of a queued, running or waiting operation of another verb (or of a spawn) naming one of the sessions; 1 when none
    local verb="$1" mine="$2" skip="${3:-}" t o ot f
    [ -n "$mine" ] || return 1
    for f in $(op_files); do
        o=${f##*/}; o=${o%.op}; [ "$o" != "$skip" ] || continue
        case "$(op_val "$o" state)" in queued|running|waiting) ;; *) continue;; esac
        # two of one verb are no conflict (two recycles fold, a second retire finds the first's result) — except two spawns of
        # one name: the first makes the session and the second can only fail on it, so it is refused as naming the same session
        [ "$(op_val "$o" verb)" != "$verb" ] || [ "$verb" = spawn ] || continue
        ot=$(op_targets "$o"); for t in $mine; do case " $ot " in *" $t "*) echo "$o"; return 0;; esac; done
    done
    return 1
}
op_conflict() { op_conflict_with "$(op_val "$1" verb)" "$(op_targets "$1")" "$1"; }   # <id> → as above, for a marker

# ── the hearer's side: queue, plan, list, status, cancel ─────────────────────
# the header's usage block, anchored on its first and last lines (a fixed line range drifts when the header grows)
op_usage() {
    awk '/^#   salamander op /{p=1} p{print} /^#   salamander watch --ops/{exit}' "$SALA_ROOT/lib/op.sh" | sed 's/^# \{0,1\}//'
    echo "verbs:"; op_shapes
}
# a call with no verb (a bare `sala op`, or flags alone): one line on stderr, exit 2; the verbs are one `sala op --help` away
op_bare() { echo "usage: sala op <verb> [args…] --from NAME --words \"<the owner's words>\" (the verbs: sala op --help)"; }
# the short help (`op --help`): the two queue forms and the plan, list, status and cancel calls, the verbs' names, and where the rest is; `op --help --full` is op_usage
op_usage_short() {
    awk '/^#   salamander op /{p=1} p{print} /^#   salamander watch --ops/{exit}' "$SALA_ROOT/lib/op.sh" | sed 's/^# \{0,1\}//' | grep -E 'salamander op (<verb> \[args…\]|--plan|--list|--status|--cancel)'
    echo "verbs: $SALA_OP_VERBS"
    echo "(sala op --help --full: each verb's shape, the forms that take no words, the reason path and the internal calls)"
}
op_kick() {  # <id> — the watch runs the queue within seconds: the service started now, or a one-off `watch --ops` after a tick already running
    command -v systemctl >/dev/null 2>&1 || { echo "   no systemctl here: the next \`salamander watch\` run starts it"; return 0; }
    local st; st=$(systemctl --user is-active sala-watch.service 2>/dev/null)
    case "$st" in
        active|activating|reloading)
            if command -v systemd-run >/dev/null 2>&1 && systemd-run --user --quiet --collect --on-active=10 --unit="sala-op-kick-$1" "$SALA_BIN" watch --ops 2>/dev/null; then
                echo "   a watch tick is running now: a \`watch --ops\` follows in 10 s (unit sala-op-kick-$1)"
            else echo "   a watch tick is running now and no follow-up could be scheduled: the timer's next tick (2 min) starts it"; fi ;;
        *) if systemctl --user start --no-block sala-watch.service 2>/dev/null; then echo "   sala-watch.service started: the queue runs within seconds"
           else echo "   ⚠ sala-watch.service could not be started: the timer's next tick (2 min) runs the queue"; fi ;;
    esac
    return 0
}
op_kick_end() {  # the end of an operation: another is still queued → one `watch --ops` in SALA_OP_KICK_END s (unit sala-op-kick-end: a pending one is not stacked)
    [ -z "${OP_KICK_SENT:-}" ] || return 0   # once per process: op_finish and the runner's exit both ask
    [ "$SALA_OP_QUEUE" = on ] || return 0
    command -v systemd-run >/dev/null 2>&1 || return 0   # no systemd (macOS): the watch's own interval
    local f id
    for f in $(op_files); do
        id=${f##*/}; id=${id%.op}; [ "$(op_val "$id" state)" = queued ] || continue
        OP_KICK_SENT=1
        systemd-run --user --quiet --collect --on-active="$SALA_OP_KICK_END" --unit="sala-op-kick-end" "$SALA_BIN" watch --ops 2>/dev/null \
            && op_log "op queue: op $id is queued behind an operation that ended — a watch --ops follows in $SALA_OP_KICK_END s (unit sala-op-kick-end)"
        return 0
    done
    return 0
}
op_list() {
    local f id n=0
    for f in $(op_files); do
        id=${f##*/}; id=${id%.op}; n=$((n+1))
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$id" "$(op_val "$id" state)" "$(op_line "$id")" "$(op_val "$id" from)" "$(local_human "$(op_val "$id" time)")" "$(op_words_of "$id")"
    done
    [ "$n" -gt 0 ] || echo "no operations queued (archive: $SALA_OP_DONE)"
}
op_status() {
    [ -n "${1:-}" ] || die "usage: salamander op --status <id>"
    local f; f=$(op_file "$1"); [ -f "$f" ] || die "no operation '$1' (salamander op --list; archive: $SALA_OP_DONE)"
    sed 's/=/: /' "$f"; [ -f "$(op_oplog "$1")" ] && echo "log: $(op_oplog "$1")"; return 0
}
op_cancel() {
    [ -n "${1:-}" ] || die "usage: salamander op --cancel <id>"
    [ -f "$SALA_OP_DIR/$1.op" ] || die "no queued operation '$1' (salamander op --list)"
    local st; st=$(op_val "$1" state)
    [ "$st" = queued ] || die "op $1 is $st (unit $(op_val "$1" unit)), not queued — it cannot be dropped from here; its result will say what it did"
    op_put "$1" state cancelled; op_put "$1" ended "$(date +%s)"; op_put "$1" result "cancelled by $(op_hearer)"
    op_log "op $1 cancelled by $(op_hearer): $(op_line "$1")"; op_archive "$1"; echo "dropped op $1 ($(op_line "$1")); its marker is archived under $SALA_OP_DONE"
    local m; for m in $(op_mandate_files "$1"); do rm -f "$m"; done   # a spawn's mandate nobody will read
    op_auto_release "$1"
}
op_mandate_to_file() {  # <id> <name> — THE MANDATE'S TRANSPORT (the header): a spawn's TEXT mandate in args[] → a file, the path in its place
    local i f
    for ((i=0; i<${#args[@]}; i++)); do
        case "${args[i]}" in --mandate|--prompt) ;; *) continue;; esac
        f="${args[i+1]-}"; [ -n "$f" ] || return 0
        [ "${args[i]}" = --mandate ] && [ -f "$f" ] && [ -r "$f" ] && return 0   # a file given: passed as it is
        mkdir -p "$SALA_MANDATE_DIR" 2>/dev/null || { echo "✗ could not make $SALA_MANDATE_DIR" >&2; return 1; }
        OP_MANDATE_FILE="$SALA_MANDATE_DIR/$1-$2.md"
        printf '%s\n' "$f" > "$OP_MANDATE_FILE" || { echo "✗ could not write $OP_MANDATE_FILE" >&2; return 1; }
        args[i]=--mandate; args[i+1]="$OP_MANDATE_FILE"
        return 0
    done
    return 0
}
op_main() {
    local verb="" args=() from="" words="" nowords="" ownrow="" item="" why="" stdin=0 auto=0 viashell=0 mode=add id f ep out rc c _na _i _r _sl=() _ot=() a _cwd _ad=0
    OP_REASON_WHY=""; OP_OWN_WHY=""
    [ $# -gt 0 ] || { op_bare >&2; return 2; }
    case "$1" in
        --list) op_list; return ;; --status) op_status "${2:-}"; return ;; --cancel) op_cancel "${2:-}"; return ;;
        --run) trap op_kick_end EXIT; op_run "${2:-}"; return ;; --settle) trap op_kick_end EXIT; op_settle "${2:-}" "${3:-}"; return ;; --stuck) trap op_kick_end EXIT; op_stuck_main "${2:-}"; return ;;
        --rename-wait) trap op_kick_end EXIT; op_rename_wait "${2:-}" "${3:-}"; return ;;
        --plan) mode=plan; shift ;;
        -h|--help) case "${2:-}" in --full) op_usage ;; '') op_usage_short ;; *) op_usage_short >&2; return 2 ;; esac; return 0 ;;
    esac
    while [ $# -gt 0 ]; do case "$1" in
        --from) from="${2:-}"; [ -n "$from" ] || die "--from needs a session name"; shift ;;
        --words) words="${2-}"; shift ;;
        --stdin) stdin=1 ;;
        --auto) auto=1; OP_AUTO_TRIED=1 ;;
        *) if [ -z "$verb" ]; then verb="$1"; else args+=("$1"); fi ;;
    esac; shift; done
    [ -n "$verb" ] || { op_bare >&2; return 2; }
    if [ "$mode" = add ]; then OP_Q_VERB="$verb"; OP_Q_FROM="$from"; OP_Q_WORDS="$words"; trap op_refused_exit EXIT; fi
    if [ "$verb" != spawn ]; then   # --item and --why: the reason a no-words revive carries (THE WORDS POLICY, the header). spawn --side has its own --item (a board item, passed through to the verb)
        _na=()
        for ((_i=0; _i<${#args[@]}; _i++)); do
            case "${args[_i]}" in
                --item) [ -z "$item" ] || { op_bad "--item given twice"; return 2; }
                        item="${args[_i+1]-}"; _i=$((_i+1))
                        [ -n "$item" ] || { op_bad "--item needs a board item id (board#N or <board name>#N)"; return 2; } ;;
                --why)  [ -z "$why" ] || { op_bad "--why given twice"; return 2; }
                        why="${args[_i+1]-}"; _i=$((_i+1))
                        [ -n "$why" ] || { op_bad "--why needs a reason in words (one line, three words or more)"; return 2; } ;;
                *) _na+=("${args[_i]}") ;;
            esac
        done
        args=(${_na[@]+"${_na[@]}"})
    fi
    if [ -n "$item" ] || [ -n "$why" ]; then
        case "$verb" in revive|restore|sleep|wake) ;; *)
            [ "$verb" = retire ] && [ "$auto" = 1 ] && [ -z "$why" ] ||   # the one other: THE AUTO RETIRE, `op retire NAME --auto --item NAME#N`
                { op_bad "--item and --why are accepted only with revive, restore, sleep and wake (\`op revive --only NAME --item NAME#N (or board#N)\`, \`op restore --only NAME --why \"<reason>\"\`; and \`op retire NAME --auto --item NAME#N\` for an auto engineer), not with $verb: every other verb needs ${SALA_OWNER_NAME}'s words (--words \"…\")"; return 2; } ;; esac
        { [ -z "$item" ] || [ -z "$why" ]; } || { op_bad "give the reason as --item NAME#N (or board#N) or --why \"…\", not both"; return 2; }
        if [ -n "$item" ]; then op_item_ok "$item" || { op_bad "'$item' is not a board item id (<board name>#N such as ops#9023 or board#N, digits only after the #)"; return 2; }
        else op_why_ok "$why" || { op_bad "$OP_REASON_WHY"; return 2; }; why=$(op_one_line "$why"); fi
    fi
    ep=$(date +%s); id="$ep-$$"; OP_Q_ID=$id; OP_MANDATE_FILE=""; OP_AUTO_NAME=""; OP_AUTO_RETIRE=""; OP_AUTO_KIND=""; _ad=0
    if [ "$verb" = spawn ] && [ "$auto" = 1 ]; then   # THE AUTO SPAWN DOOR: --auto on a spawn is this door and nothing older; the call's args become the whole spawn
        OP_AUTO_KIND=spawn; op_auto_prepare "$mode" ${args[@]+"${args[@]}"}; _r=$?; [ "$_r" = 0 ] || return "$_r"
        _ad=1; item=$OP_AUTO_ITEM
    fi
    if [ "$verb" = retire ] && [ "$auto" = 1 ] && [ -n "$item" ]; then   # THE AUTO RETIRE: --auto with --item on a retire is this door (a retire with --auto and no --item is the older call, refused below); the call's args become the one name
        op_auto_retire_prepare "$item" ${args[@]+"${args[@]}"}; _r=$?; [ "$_r" = 0 ] || return "$_r"
        _ad=2
    fi
    if [ "$verb" = spawn ] && [ "$mode" = add ] && [ ${#args[@]} -gt 0 ]; then   # the TEXT mandate into its file before the shape check, so the marker carries the path
        case "${args[0]}" in -*) ;; *) op_mandate_to_file "$id" "${args[0]}" || return 2 ;; esac
    fi
    op_shape "$verb" ${args[@]+"${args[@]}"} || { echo "the shapes:" >&2; op_shapes >&2; [ -n "$OP_MANDATE_FILE" ] && rm -f "$OP_MANDATE_FILE"; return 2; }
    if [ "$verb" = sleep ] && [ "${OP_RUN[1]:-}" = --project ]; then args=(--project "${OP_RUN[2]}"); fi   # a project's key is written without projects/ in the marker, the post and the log, whichever form was given
    # A SLEEPING session (common.sh, THE SLEEPING SESSIONS) is neither revived nor restored: its claude ended on purpose and `sala op wake` resumes it. Said before any door
    # (the reason door wants a live registry row, the plan a running claude: a sleeper has neither), and nothing is queued. A mix of sleepers and others queues nothing either:
    # the others are named in their own call, so no name is dropped quietly.
    _cwd=""; op_has_cwd "$verb" ${args[@]+"${args[@]}"} && _cwd=$(op_cwd_of "${args[@]}")
    if [ "$verb" = revive ] || [ "$verb" = restore ]; then
        _sl=(); _ot=()
        for a in $OP_TARGETS; do if is_sleeping "$a"; then _sl+=("$a"); else _ot+=("$a"); fi; done
        if [ ${#_sl[@]} -gt 0 ]; then
            for a in "${_sl[@]}"; do
                if [ -n "$_cwd" ]; then echo "$a: sleeping: its claude ended on purpose, so nothing is queued for it and its pane-map folder is unchanged (sala op wake --only $a --cwd $(cwd_quote "$_cwd") --from YOU --words \"…\" resumes it there)"
                else echo "$a: sleeping: its claude ended on purpose, so nothing is queued for it (sala op wake --only $a --item NAME#N (or board#N) --from YOU resumes it)"; fi
            done
            [ ${#_ot[@]} -eq 0 ] && { [ -z "$_cwd" ]; return; }   # --cwd that moves nothing fails
            OP_REFUSAL="nothing queued: ${_ot[*]} is not asleep; queue it in its own call"; echo "✗ nothing queued: ${_ot[*]} is not asleep; queue it in its own call (sala op $verb --only ${_ot[0]} …)" >&2; return 1
        fi
    fi
    # A WAKE of a session that is not asleep is a message and no action (lib/wake.sh does the same): nothing is queued, so no operation runs for nothing. A mix of sleepers and others queues nothing either.
    if [ "$verb" = wake ]; then
        _sl=(); _ot=()
        for a in $OP_TARGETS; do if is_sleeping "$a"; then _sl+=("$a"); else _ot+=("$a"); fi; done
        if [ ${#_ot[@]} -gt 0 ]; then
            for a in "${_ot[@]}"; do echo "$a: not sleeping, nothing to wake (nothing is queued for it)${_cwd:+; its pane-map folder is unchanged (a running session is moved with sala op revive --force --only $a --cwd $(cwd_quote "$_cwd") --from YOU --words \"…\")}"; done
            [ ${#_sl[@]} -eq 0 ] && { [ -z "$_cwd" ]; return; }
            OP_REFUSAL="nothing queued: ${_sl[*]} is asleep; queue it in its own call"; echo "✗ nothing queued: ${_sl[*]} is asleep; queue it in its own call (sala op wake --only ${_sl[0]} …)" >&2; return 1
        fi
    fi
    if op_is_reboot_family "$verb" && [ "$SALA_OP_REBOOT" = off ]; then
        die "$verb is switched off here (SALA_OP_REBOOT=off): ${SALA_OWNER_NAME} runs \`sala reboot --go$([ "$verb" = poweroff ] && echo " --poweroff")\` himself"
    fi
    if op_is_reboot_family "$verb" && [ "$mode" = add ]; then   # one reboot or power-off at a time: another of either still queued, running or waiting refuses this one
        for f in $(op_files); do
            c=${f##*/}; c=${c%.op}
            case "$(op_val "$c" state)" in queued|running|waiting) if op_is_reboot_family "$(op_val "$c" verb)"; then
                if [ "$verb" = reboot ] && [ "$(op_val "$c" verb)" = reboot ]; then _what="a reboot"; _one="reboot"; else _what="a $(op_val "$c" verb | sed 's/poweroff/power-off/')"; _one="reboot or power-off"; fi
                die "refused: op $c is $_what already $(op_val "$c" state); one $_one at a time (salamander op --status $c)"; fi;; esac
        done
    fi
    if [ "$mode" = add ]; then
        [ "$stdin" = 1 ] && words=$(cat)
        words=$(op_one_line "$words"); OP_Q_WORDS="$words"
        [ -n "$from" ] || from=$(op_hearer); from=$(op_one_line "$from"); OP_Q_FROM="$from"
        if [ -z "$words" ] && [ -n "$_cwd" ]; then
            die "--cwd moves a session to another folder: the queue takes it only with ${SALA_OWNER_NAME}'s words on the operation (--words \"…\", or --stdin), never on a reason (--item or --why) in their place; nothing queued"
        fi
        if [ -z "$words" ]; then
            if [ "$_ad" != 0 ]; then nowords="auto $([ "$_ad" = 2 ] && echo 'retire ')item $item"   # the door's own checks ran in op_auto_prepare (op_auto_retire_prepare); the runner asks them again (op_auto_run_ok, op_auto_retire_run_ok)
            elif [ "$auto" = 1 ]; then
                op_from_claude && die "--auto is for markers sala writes itself; a Claude session passes ${SALA_OWNER_NAME}'s words: --words \"…\""
                [ -z "$item$why" ] || die "--auto is for markers sala writes itself and carries no --item or --why: a session's no-words revive is \`op revive --only NAME --item NAME#N (or board#N) --from YOU\`, without --auto"
            else
                # THE WORDS POLICY (op_words_policy, the header): what a marker with no words needs, by verb and arguments
                op_words_policy "$verb" ${args[@]+"${args[@]}"}
                case "$OP_POLICY" in
                    throwaway)   # the one operation a session queues with none, first door: it ends a throwaway
                        if op_own_flags_ok "${args[@]}"; then
                            if op_own_retire_ok "$OP_TARGETS" "$from"; then nowords=$(op_own_note); ownrow=$OP_OWN_ROWID
                            elif op_shell_retire_ok "$OP_TARGETS"; then nowords=$(op_shell_note); ownrow=$OP_OWN_ROWID; viashell=1; fi
                        fi ;;
                    reason)      # the other: it revives sessions, with a reason on the record
                        if { [ "$verb" = restore ] && op_reason_restore_ok "$from" "$item" "$why" ${args[@]+"${args[@]}"}; } || { [ "$verb" = revive ] && op_reason_revive_ok "$from" "$item" "$why" ${args[@]+"${args[@]}"}; } || { case "$verb" in sleep|wake) op_reason_sw_ok "$verb" "$from" "$item" "$why" ${args[@]+"${args[@]}"};; *) false;; esac; }; then
                            nowords=$(op_reason_note "$item" "$why" "${#OP_REASON_ROWIDS[@]}" "$verb"); ownrow=$(printf '%s\n' "${OP_REASON_ROWIDS[@]}"); fi ;;
                esac
                [ -n "$nowords" ] || die "no --words: the queue takes an operation only with ${SALA_OWNER_NAME}'s words on it, verbatim (--words \"…\", or --stdin); a marker with none is refused. The one exception: \`op retire NAME --from YOU\` with no words, for a throwaway (no project, role or side, on no agents map): any session may end one whose row carries the throwaway tag (a bare \`sala spawn\` sets it), between turns; for a row without the tag YOU may end the one YOU started, and any session one with no live spawner and a name that is scratch-*, *-check-*, *-test-* or *-probe-*; never with a bypass flag, --keep-web or --id, and only when the project record confirms the name is on no agents map. The one other: \`op revive --only NAME [--only NAME]… [--force] --from YOU\` with --item NAME#N (or board#N) or --why \"<one line>\" and no words, for live sessions that are not YOU (never a sweep). And \`op restore --only NAME [--only NAME]… --from YOU\` with --item NAME#N (or board#N) or --why \"<one line>\" and no words, for pane-map sessions whose tmux session is gone, not YOU (never --missing). And \`op sleep --only NAME [--only NAME]… --from YOU\` or \`op wake --only NAME [--only NAME]… --from YOU\` with --item NAME#N (or board#N) or --why \"<one line>\" and no words, for live sessions that sleep (not YOU) or sleeping sessions that wake (never a flag); a whole project's sleep, \`op sleep --project KEY\`, has no such door: it takes ${SALA_OWNER_NAME}'s words${OP_OWN_WHY:+; refused here: $OP_OWN_WHY}${OP_REASON_WHY:+; refused here: $OP_REASON_WHY}"
            fi
        fi
    fi
    # the plan of a retire with no words goes through the shell door too, so it is judged as the queued retire would be
    if [ "$mode" = plan ] && [ "$verb" = retire ] && [ -z "$words" ] && [ "$stdin" = 0 ] && op_own_flags_ok ${args[@]+"${args[@]}"} && op_shell_retire_ok "$OP_TARGETS"; then viashell=1; fi
    # a retire of the asker's own session needs --self (a no-words retire of it was refused above, with its own sentence)
    if [ "$verb" = retire ] && [ -n "$OP_TARGETS" ]; then op_self_retire_ok "$OP_TARGETS" ${args[@]+"${args[@]}"} || die "refused: $OP_SELF_WHY"; fi
    # a rename of the asker's own pane (this very pane's session, or the --from it was queued as): the queued run has no pane of its own
    # to be refused, so it types /rename itself once the asker's turn is over; the note says so, as the dry run below shows the runner's path
    OP_RENAME_SELF=0; OP_ASKER_SLEEPS=0
    if [ "$verb" = rename ] && [ "${OP_RUN[1]}" != "${OP_RUN[2]}" ] && { [ "${OP_RUN[1]}" = "$from" ] || { [ -n "${TMUX_PANE:-}" ] && [ "${OP_RUN[1]}" = "$(op_hearer)" ]; }; }; then
        OP_RENAME_SELF=1
        OP_PLAN_NOTE="'${OP_RUN[1]}' is the pane asking. The queued operation runs outside every pane, so it types /rename ${OP_RUN[2]} into it itself once the pane is idle (right after this turn ends), trying again every minute for up to 2 hours, and posts the result. Nothing is left for ${SALA_OWNER_NAME} to type."
    fi
    echo "plan: salamander ${OP_RUN[*]}"
    [ -n "$OP_PLAN_NOTE" ] && echo "   $OP_PLAN_NOTE"
    [ "$verb" = recycle ] && op_vms_on && echo "   $(op_vm_plan)"
    if [ ${#OP_PLAN[@]} -gt 0 ]; then
        # SALA_OP_PLAN=1 marks the dry run as the queue's plan (model.sh reads it for the asker's own session); every other
        # dry run ignores it
        # the hearer and the owner's words reach the dry run too (SALA_OP_FROM, SALA_OP_WORDS): spawn's message to a page's keeper names them
        # a model switch's and a rename's plan run without TMUX_PANE: the runner's unit has none, so a switch of the asker's own
        # session is relaunched there by `revive --force --only`, and a rename of it is typed from outside once the pane is idle;
        # the plan shows that verdict, not the direct run's path (model.sh's `revive --self`, rename.sh's "nothing typed")
        # SALA_OP_DOOR: the plan of a shell door's retire is judged as its run is (lib/retire.sh, NO STACKSHOT KEY), or a keyless machine could queue nothing
        out=$(case "$verb" in model|rename) unset TMUX_PANE;; esac; SALA_LANE_CONNECTORS_DIR="$([ "$mode" != add ] || echo "$SALA_OP_DIR/$id.lists")" SALA_OP_DOOR="$([ "$viashell" = 1 ] && echo shell)" SALA_OP_PLAN=1 SALA_OP_FROM="$from" SALA_OP_WORDS="$words" "$SALA_BIN" "${OP_PLAN[@]}" 2>&1 9>&-); rc=$?
        printf '%s\n' "$out" | sed 's/^/   /'
        case "$verb:$out" in sleep:*"the asking session sleeps once idle"*) OP_ASKER_SLEEPS=1;; esac   # the sleep's plan says the asker is one of the sleepers (lib/sleep.sh)
        if [ "$rc" != 0 ]; then
            [ -n "$OP_MANDATE_FILE" ] && rm -f "$OP_MANDATE_FILE"
            OP_REFUSAL="the plan (salamander ${OP_PLAN[*]}) did not pass (exit $rc)$(printf '%s\n' "$out" | grep -m1 '^✗' | sed 's/^/: /')"
            echo "✗ refused: the plan (salamander ${OP_PLAN[*]}) did not pass (exit $rc) — nothing queued" >&2
            case "$verb:$rc" in spawn:3)   # the web layer reads the marker and the command (lib/spawn.sh): once more, unindented, and the verb's own exit code
                printf '%s\n' "$out" | sed -n '/^REGISTER: /,$p'; return "$rc" ;; esac
            return 1
        fi
        if op_is_reboot_family "$verb" && [ "$mode" = add ]; then   # reboot --status exits 0 whatever it finds: a broken hook or no hooks is a blocker
            case "$out" in *BROKEN*|*"no SALA_REBOOT_HOOKS"*) OP_REFUSAL="reboot --status shows a blocker"; echo "✗ refused: reboot --status shows a blocker (above) — nothing queued" >&2; return 1;; esac
        fi
    fi
    [ "$mode" = plan ] && { echo "plan only: nothing queued"; return 0; }
    mkdir -p "$SALA_OP_DIR"
    if c=$(op_conflict_with "$verb" "$OP_TARGETS"); then
        [ -n "$OP_MANDATE_FILE" ] && rm -f "$OP_MANDATE_FILE"
        die "refused: op $c ($(op_line "$c"), from $(op_val "$c" from), $(op_val "$c" state)) names the same session; say the words again once it is done (salamander op --list), or drop it (salamander op --cancel $c)"
    fi
    f="$SALA_OP_DIR/$id.op"
    { printf 'id=%s\ntime=%s\nfrom=%s\nwords=%s\nverb=%s\n' "$id" "$ep" "$from" "$words" "$verb"
      for c in ${args[@]+"${args[@]}"}; do printf 'arg=%s\n' "$c"; done
      [ "$auto" = 1 ] && printf 'auto=1\n'; [ "$viashell" = 1 ] && printf 'shell=1\n'; [ -n "$OP_AUTO_NAME" ] && { printf 'autospawn=%s\n' "$OP_AUTO_NAME"; printf 'autopeer=%s\n' "$OP_AUTO_PEER"; }; [ -n "$OP_AUTO_RETIRE" ] && { printf 'autoretire=%s\n' "$OP_AUTO_RETIRE"; printf 'autopeer=%s\n' "$OP_AUTO_PEER"; }; [ -n "$nowords" ] && printf 'nowords=%s\n' "$nowords"; [ -n "$ownrow" ] && while IFS= read -r _r; do printf 'ownrow=%s\n' "$_r"; done <<< "$ownrow"   # one per row id (a no-words revive of several sessions: in the order of its --only)
      # THE ASKER IS PINNED: a retire --self may run hours later, when its name can be another session's (lib/retire.sh)
      if [ "$verb" = retire ]; then case " ${args[*]-} " in *" --self "*) c=$(op_conv_of "$from"); [ -z "$c" ] || printf 'fromconv=%s\n' "$c" ;; esac; fi
      [ -n "$item" ] && printf 'item=%s\n' "$item"; [ -n "$why" ] && printf 'reason=%s\n' "$why"   # (reason=, not why=: the runner's own why= is the stuck handler's)
      [ "$verb" = recycle ] && [ -n "${SALA_OP_NO_VMS:-}" ] && printf 'novms=1\n'   # another machine's fan-out: it goes no further
      printf 'state=queued\n'; } > "$f.tmp" && mv -f "$f.tmp" "$f" || die "could not write $f"
    op_log "op $id queued by $from: $(op_line "$id")${words:+ — \"$words\"${item:+ [$item]}${why:+ [reason: $why]}}${nowords:+ — $nowords}$([ "$_ad" != 0 ] && printf ' (peer %s)' "$OP_AUTO_PEER")"
    OP_QUEUED=1
    [ "$_ad" != 0 ] && op_auto_record "$id"
    echo "queued op $id: salamander ${OP_RUN[*]} — from $from${words:+, \"$words\"${item:+ [$item]}${why:+ [reason: $why]}}${nowords:+, $nowords}"
    if [ "$SALA_OP_QUEUE" = on ]; then op_kick "$id"; else echo "   ⚠ SALA_OP_QUEUE is off in $SALA_CONFIG: nothing starts it until it is on"; fi
    echo "   the result comes as one post ($(sala_post_destination)) and one line into $from's inbox; salamander op --status $id shows its record"
    case "$verb" in recycle|update|provision) [ -n "${TMUX_PANE:-}" ] && echo "   this pane ('$from') will be relaunched once it is idle — finish or hand off anything half-done now" ;;
        rename) [ "$OP_RENAME_SELF" = 1 ] && echo "   this pane ('${OP_RUN[1]}') will have /rename ${OP_RUN[2]} typed into it once it is idle, right after this turn ends — nothing for ${SALA_OWNER_NAME} to type" ;;
        sleep) [ "$OP_ASKER_SLEEPS" = 1 ] && echo "   this pane ('$from') sleeps with it once it is idle (by itself once this turn has ended, even a long one: the queue tries again for up to $(op_dur "$SALA_OP_ASKER_WINDOW"), so nothing is left for you to finish by hand; your sala notes stay and come back after the wake) — finish or hand off anything half-done now; the result is posted only to $(sala_post_destination) (a line into its inbox would wake it), and sala wake $from resumes it" ;;
        model) # the asking session names itself (this very pane's session, or the --from it was queued as): a switch relaunches it; --clear relaunches nothing
            # the single shape names it first, the batch anywhere after the model (and its --effort); --clear in either form relaunches nothing
            local _me="" _x; for _x in "${OP_RUN[@]:1}"; do [ "$_x" = "$from" ] && _me="$_x"; [ -n "${TMUX_PANE:-}" ] && [ "$_x" = "$(op_hearer)" ] && _me="$_x"; done
            case " ${OP_RUN[*]} " in *" --clear "*) _me="";; esac
            if [ -n "$_me" ]; then
                echo "   this pane ('$_me') will have its model switched once it is idle (in place when its input box is empty, else relaunched) — finish or hand off anything half-done now"; fi ;; esac
    return 0
}
# ── the watch's side: the queue runner (op_tick, lib/watch.sh) ───────────────
op_unit_live() {  # <id> → 0 while its unit is active, or the runner's recorded pid lives (the tests' stand-in for a unit)
    systemctl --user is-active --quiet "sala-op-$1" 2>/dev/null && return 0
    local p; p=$(op_val "$1" pid); [ -n "$p" ] && kill -0 "$p" 2>/dev/null
}
op_launch() {  # <id> [--stuck] — the operation as its own transient unit sala-op-<id> (--stuck: the stuck handler, unit sala-op-<id>-stuck); without systemd-run (macOS), detached
    local id="$1" what="${2:-}" log unit; log=$(op_oplog "$id"); mkdir -p "$SALA_LOG_DIR"; unit="sala-op-$id${what:+-stuck}"
    if command -v systemd-run >/dev/null 2>&1; then
        systemd-run --user --quiet --collect -p KillMode=process --unit="$unit" bash -c "exec '$SALA_BIN' op ${what:---run} '$id' >> '$log' 2>&1"
    else setsid "$SALA_BIN" op "${what:---run}" "$id" </dev/null >> "$log" 2>&1 3>&- 9>&- & fi   # (3>&-: the tick's queue lock stays the tick's, not the runner's)
}
op_absorb() {  # <id of the recycle about to start> — every queued recycle, and every queued update of this box alone, folds into it
    local id="$1" f o v a flags=() more=() me av anyother x_; me=$_SALA_HN
    mapfile -t flags < <(op_vals "$id" arg)
    local vmflags="" vmsrc=""   # the VMs are owed this machine's recycle requests: the first of them (vmsrc) and their flags
    [ "$(op_val "$id" novms)" = 1 ] || { vmsrc=$id; vmflags="${flags[*]-}"; }
    for f in $(op_files); do
        o=${f##*/}; o=${o%.op}; [ "$o" != "$id" ] && [ "$(op_val "$o" state)" = queued ] || continue
        v=$(op_val "$o" verb)
        case "$v" in
            recycle) [ "$(op_val "$o" novms)" = 1 ] || { vmsrc=${vmsrc:-$o}; vmflags+=" $(op_vals "$o" arg | paste -sd' ' -)"; }
                     for a in $(op_vals "$o" arg); do case " ${flags[*]-} " in *" $a "*) ;; *) flags+=("$a");; esac; done ;;
            update) av=$(op_vals "$o" arg); anyother=0   # (a grep -qvx: some value is not this box)
                    if [ -n "$av" ]; then while IFS= read -r x_; do [ "$x_" = "$me" ] || { anyother=1; break; }; done <<< "$av"; fi
                    [ "$anyother" = 0 ] || continue   # --fleet or a remote host: an operation of its own
                    case " ${flags[*]-} " in *" --update "*) ;; *) flags+=(--update);; esac ;;
            *) continue ;;
        esac
        more+=("$o")
    done
    [ ${#more[@]} -gt 0 ] || return 0
    _op_file_r f "$id"; { _kv_without "$f" arg; for a in --update --force; do case " ${flags[*]-} " in *" $a "*) echo "arg=$a";; esac; done; } > "$f.t.$$" && mv -f "$f.t.$$" "$f"
    if op_vms_on && [ -n "$vmsrc" ]; then
        local v_=""; for a in --update --force; do case " $vmflags " in *" $a "*) v_+="${v_:+ }$a";; esac; done
        op_add "$id" vmflags "$v_"
        if [ "$vmsrc" != "$id" ]; then   # the one that runs came from another machine: the call goes out as this machine's request
            op_put "$id" novms 0; op_add "$id" vmfrom "$(op_val "$vmsrc" from)"; op_add "$id" vmwords "$(op_val "$vmsrc" words)"
        fi
    fi
    for o in "${more[@]}"; do
        op_add "$id" absorbed "op $o ($(op_line "$o")) from $(op_val "$o" from)"
        op_put "$o" state absorbed; op_put "$o" into "$id"; op_put "$o" ended "$(date +%s)"; op_put "$o" result "folded into op $id ($(op_line "$id"))"
        op_log "op $o absorbed into op $id: $(op_line "$o") (from $(op_val "$o" from))"
        op_tell --no-reply "$(op_val "$o" from)" "[sala op $o] $(op_line "$o") was folded into op $id \
($(op_line "$id")), \
which runs now and covers it; the result comes as op $id's. (Automatic salamander message from the operation queue; \
nothing to reply to.)"
        op_archive "$o"
    done
}
op_par_of() {  # <id> → OP_P_CLASS (par · solo) and OP_P_KEYS (the names a par one touches): the verb's own declaration (op_shape); a marker that fits no shape is solo
    local v a o; v=$(op_val "$1" verb); mapfile -t a < <(op_vals "$1" arg)
    o=$( if op_shape "$v" ${a[@]+"${a[@]}"} >/dev/null 2>&1; then echo "$OP_PAR|$OP_KEYS"; else echo "solo|"; fi )
    OP_P_CLASS=${o%%|*}; OP_P_KEYS=${o#*|}
}
op_start() {  # <id> [par|solo] [names] — under the tick lock; the class and names the tick decided on go on the marker (the runner takes its lock by them)
    local id="$1" verb; verb=$(op_val "$id" verb)
    [ "$verb" = recycle ] && op_absorb "$id"
    op_put "$id" state running; op_put "$id" started "$(date +%s)"; op_put "$id" unit "sala-op-$id"; op_put "$id" boot "$(boot_id)"
    op_put "$id" par "${2:-solo}"; op_put "$id" keys "${3:-}"
    if op_launch "$id"; then op_log "op $id started as unit sala-op-$id: $(op_line "$id") (from $(op_val "$id" from))"; : > "$SALA_OP_DIR/.launched.$$"
    else op_log "op $id: systemd-run refused to launch unit sala-op-$id"; op_finish "$id" stuck "systemd-run refused to launch its unit sala-op-$id"; fi
}
op_tick() {  # the watch's step: start what the parallel rule allows, oldest first; a runner gone without a result is settled here. OP_LAUNCHED=1 when one started
    OP_LAUNCHED=0
    [ "$SALA_OP_QUEUE" = on ] || return 0
    [ -d "$SALA_OP_DIR" ] || return 0
    rm -f "$SALA_OP_DIR/.launched.$$"
    if command -v flock >/dev/null 2>&1; then
        ( flock -w 30 3 || { op_log "tick: the queue lock was held for 30 s — the next tick looks again"; exit 0; }; op_tick_locked ) 3>>"$SALA_OP_DIR/.lock"
    else op_tick_locked; fi
    [ -e "$SALA_OP_DIR/.launched.$$" ] && { OP_LAUNCHED=1; rm -f "$SALA_OP_DIR/.launched.$$"; }
    return 0
}
# THE TICK, in two passes over the markers, oldest first (the header, THE DRIVER AND THE PARALLEL RULE). The first settles a runner
# that ended without a result and a waiter that died, and counts what is still running (RUNNING operations, SOLO_LIVE when one is
# a solo operation or an older marker with no class) and which names are held (HELD: running, waiting, and, in the second pass,
# older queued operations that could not start). The second starts, in order, every queued operation the rule allows:
#   · a par operation when RUNNING < the cap, no solo one runs and none of its names is in HELD (else its names join HELD, so a
#     younger operation on the same session does not jump ahead of it); the pass goes on to the next;
#   · a solo operation only when nothing runs; when something does, the pass ends: nothing younger starts behind it, which is
#     what keeps it from starving; started, the pass ends too (nothing runs beside a solo operation).
op_tick_locked() {
    local f id st p cap running=0 solo_live=0 held=" " k n
    cap=$SALA_OP_PARALLEL; case "$cap" in ''|*[!0-9]*|0) cap=3;; esac
    for f in $(op_files); do
        id=${f##*/}; id=${id%.op}; st=$(op_val "$id" state)
        case "$st" in
            running) if op_unit_live "$id"; then
                         running=$((running+1)); [ "$(op_val "$id" par)" = par ] || solo_live=1
                         held+="$(op_val "$id" keys) "
                         continue
                     fi
                     # the unit is gone: the marker is read AGAIN, after that. A runner that ends well wrote its result and archived the marker
                     # before it exited, and the state read at the top of the loop may be from before; ticks come more often now (each operation
                     # started or ended asks for one), and a marker taken for a dead runner's would get a stuck handler and a second post
                     [ "$(op_val "$id" state)" = running ] || continue
                     if [ "$(op_val "$id" verb)" = poweroff ] && [ -n "$(op_val "$id" boot)" ] && [ "$(op_val "$id" boot)" != "$(boot_id)" ]; then
                         op_finish "$id" done "$_SALA_HN was powered back on (its boot half resumes the hooks and panes; the post-boot report says how)"
                     elif [ "$(op_val "$id" verb)" = reboot ] && [ -n "$(op_val "$id" boot)" ] && [ "$(op_val "$id" boot)" != "$(boot_id)" ]; then
                         op_finish "$id" done "$_SALA_HN rebooted and is back (its boot half resumes the hooks and panes; the post-boot report says how)"
                     else
                         # the stuck handler runs as a unit of its own, never inside this tick: sala-watch.service is a oneshot whose
                         # leftover processes die with the tick, and a claude -p may take up to SALA_OP_STUCK_TIME
                         op_put "$id" state waiting; op_put "$id" why "its runner (unit sala-op-$id) ended without a result: see its log"
                         if op_launch "$id" --stuck; then op_log "op $id: its runner ended without a result — the stuck handler started as unit sala-op-$id-stuck"
                         else op_finish "$id" stuck "its runner (unit sala-op-$id) ended without a result, and the stuck handler could not be launched"; fi
                     fi
                     [ -f "$SALA_OP_DIR/$id.op" ] && held+="$(op_val "$id" keys) " ;;
            waiting) p=$(op_val "$id" waiter)   # a waiter judges its set, or the stuck handler runs: this tick only notices one that died
                     if [ -n "$p" ] && ! kill -0 "$p" 2>/dev/null && ! systemctl --user is-active --quiet "sala-op-$id-stuck" 2>/dev/null \
                        && [ "$(op_val "$id" state)" = waiting ]; then   # (read again once the waiter is gone, as for a runner above)
                         op_finish "$id" stuck "its waiter (pid $p) ended without a result: see its log"
                     fi
                     [ -f "$SALA_OP_DIR/$id.op" ] && held+="$(op_val "$id" keys) $(op_targets "$id") " ;;
        esac
    done
    [ "$solo_live" = 0 ] || return 0   # nothing starts beside a solo operation
    for f in $(op_files); do
        id=${f##*/}; id=${id%.op}; [ "$(op_val "$id" state)" = queued ] || continue
        n=$(op_val "$id" notbefore)   # THE RETRY: an operation that failed in a way a retry can pass waits for its delay; it holds its names against younger ones meanwhile
        if [ -n "$n" ] && [ "$n" -gt "$(date +%s)" ] 2>/dev/null; then op_par_of "$id"; held+="$OP_P_KEYS "; continue; fi
        [ "$running" -lt "$cap" ] || return 0
        op_par_of "$id"
        if [ "$OP_P_CLASS" = par ]; then
            n=0; for k in $OP_P_KEYS; do case "$held" in *" $k "*) n=1; break;; esac; done
            if [ "$n" = 1 ]; then held+="$OP_P_KEYS "; continue; fi   # a name is busy: it waits, and holds its names against younger ones
            op_start "$id" par "$OP_P_KEYS"; running=$((running+1)); held+="$OP_P_KEYS "
        else
            [ "$running" = 0 ] || return 0   # a solo operation waits for what runs, and nothing younger starts behind it
            op_start "$id" solo "$OP_P_KEYS"; return 0
        fi
    done
    return 0
}

# ── inside the unit: the runner, the waiter, the result ──────────────────────
op_pane0_drop() {  # stdin → stdout: a line that starts with a pane label of pane 0, "<session>:0: ", loses the ":0" (it tells the reader nothing, and Slack would read ":0:" as an emoji code); only where <session> is a tmux session that exists, so "worker:0: timed out" (a worker id, never a pane) keeps it
    local names; names=$(tmux list-sessions -F '#{session_name}' 2>/dev/null)
    [ -n "$names" ] || { cat; return 0; }
    NAMES=$names awk 'BEGIN { n = split(ENVIRON["NAMES"], a, "\n"); for (i = 1; i <= n; i++) k[a[i]] = 1 }
        { ws = ""; rest = $0; if (match(rest, /^[ \t]+/)) { ws = substr(rest, 1, RLENGTH); rest = substr(rest, RLENGTH + 1) }
          if (match(rest, /^[^ \t:]+:0: /)) { nm = substr(rest, 1, RLENGTH - 4); if (nm in k) rest = nm ": " substr(rest, RLENGTH + 1) }
          print ws rest }'
}
op_out_tail() {  # <id> [lines] → the verb's own output's last lines, one line, secrets masked
    local n="${2:-3}" t; t=$(grep -v '^[[:space:]]*$' "$(op_out "$1")" 2>/dev/null | tail -n "$n" | sed -E 's/^\[[^]]*\] //' | op_pane0_drop | paste -sd'·' - | sed 's/·/ · /g' | cut -c1-400)
    if command -v scrub_text >/dev/null 2>&1; then printf '%s' "$t" | scrub_text; else printf '%s' "$t"; fi
}
op_wait_lock() {  # [secs] → 0 once no relaunch holds the recycle lock (fd 9 closed here first)
    local i; for ((i=0; i<${1:-1800}; i+=SALA_OP_POLL)); do recycle_locked || return 0; sleep "$SALA_OP_POLL"; done; ! recycle_locked
}
op_find_set() {  # <epoch> → the newest Recycle or Revive set created since then (common.sh, "recycle sets"), or nothing
    local f id c best="" bc=0
    for f in "$SALA_SET_DIR"/[0-9]*; do
        [ -f "$f" ] || continue; case "$f" in *.t.*) continue;; esac; id=$(basename "$f")
        grep -qxE 'kind=(Recycle|Revive)' "$f" || continue
        c=$(set_val "$id" created); [ "${c:-0}" -ge "$1" ] || continue
        [ "$c" -ge "$bc" ] && { bc=$c; best="$id"; }
    done
    echo "$best"
}
op_set_words() { echo "$(set_val "$1" kind) $(set_val "$1" label): $(set_val "$1" done)/$(set_val "$1" total) relaunched"; }   # <set>
# THE PANES A SET HAS NOT BACK: given up (gave=) or still outstanding (out=). A pane that came back is in neither, whatever the
# set's first post said about it (skip= is that post's wording, kept only as the reason of a pane still out).
op_set_notback() { { set_vals "$1" gave | sed -E 's/^([^: ]*)[: ].*/\1/'; set_vals "$1" out; } | awk 'NF && !seen[$0]++'; }   # <set> → one session per line
op_pane_later() {  # <set> <session> → 0 when sala itself still brings that pane back: a row on the deferred list, and the set still waits for it (out=) or gave it up only at that list's limit (later=)
    grep -qxF -e "out=$2" -e "later=$2" "$SALA_SET_DIR/$1" 2>/dev/null && awk -F'\t' -v s="$2" '$1 == s {f = 1} END {exit !f}' "$SALA_DEFERRED" 2>/dev/null
}
op_set_lost() { local s; while IFS= read -r s; do [ -z "$s" ] || op_pane_later "$1" "$s" || echo "$s"; done < <(op_set_notback "$1"); }   # <set> → the panes not back that nothing brings back
op_set_line() {  # <set> <session> → the post's line for a pane not back: why it was given up, else its newest bullet; one sala still handles says so
    local b="" y
    while IFS= read -r y; do case "$y" in "$2: "*|"$2 "*) b="$y";; esac; done < <(set_vals "$1" skip; set_vals "$1" gave)
    if [ -n "$b" ]; then b=$(hold_bullet_fresh "$2" "$b"); else b="$2: not relaunched yet"; fi
    if op_pane_later "$1" "$2"; then case "$b" in *"; sala relaunches it "*) ;; *) b="$2: not relaunched yet; sala relaunches it once it is free";; esac; fi
    echo "$b"
}
op_set_lines() {  # <set> → op_set_line of every pane not back, the ones nothing brings back first (the post shows five)
    local s lost; lost=$(op_set_lost "$1")
    while IFS= read -r s; do [ -z "$s" ] || op_set_line "$1" "$s"; done < <(printf '%s\n' "$lost"; op_set_notback "$1" | grep -vxF -f <(printf '%s\n' "$lost"))
}
op_later() {  # <id> <set> — every pane not back is one sala still relaunches: done, named, no claude -p
    op_put "$1" later 1
    op_done "$1" "$(op_set_words "$2"); sala relaunches the rest once free: $(op_set_notback "$2" | paste -sd, - | sed 's/,/, /g')"
}
op_judge_set() {  # <id> <set> — done · stuck · waiting (the waiter detached)
    local id="$1" set="$2" left ng
    op_put "$id" set "$set"   # op_finish names the panes it gave up (THE MANY-SESSION POST)
    left=$(set_count "$set" out); ng=$(set_count "$set" gave)
    if [ "$(set_val "$set" closed)" = 1 ] || [ "$left" = 0 ]; then
        if [ "$ng" = 0 ]; then
            if [ "$(set_val "$set" done)" -lt "$(set_val "$set" total)" ] 2>/dev/null; then   # closed with panes neither back nor given up (skipped): not done, the count says how many
                op_stuck_plain "$id" "$(op_set_words "$set"); not relaunched: $(set_vals "$set" skip | paste -sd';' - | sed 's/;/; /g')"
            else op_done "$id" "$(op_set_words "$set")"; fi
        elif [ -z "$(op_set_lost "$set")" ]; then op_later "$id" "$set"
        else op_stuck "$id" "$(op_set_words "$set"), $(plural "$ng" pane) given up: $(set_vals "$set" gave | paste -sd';' - | sed 's/;/; /g')"; fi
        return 0
    fi
    [ "$(op_val "$id" state)" = waiting ] && return 0   # the waiter runs already (a tick that found it so)
    op_put "$id" state waiting; op_put "$id" set "$set"
    op_say "$id" "$(plural "$left" pane) of set $set outstanding ($(set_vals "$set" out | paste -sd, - | sed 's/,/, /g')): a retry worker or the deferred list has them — waiting for the set to close (up to $(op_dur "$SALA_OP_SETTLE_WAIT"))"
    setsid "$SALA_BIN" op --settle "$id" "$set" </dev/null >> "$(op_oplog "$id")" 2>&1 9>&- &
}
op_settle() {  # <id> <set> — the waiter: the set closed → judged; superseded → done (a newer relaunch has its panes); the window out → done when sala still relaunches every pane not back, else stuck
    local id="$1" set="$2" deadline
    [ -n "$id" ] && [ -n "$set" ] || die "usage: salamander op --settle <id> <set>"
    [ -f "$(op_file "$id")" ] || exit 0
    op_put "$id" waiter "$$"; op_put "$id" state waiting; deadline=$(( $(date +%s) + SALA_OP_SETTLE_WAIT ))
    while [ "$(date +%s)" -lt "$deadline" ]; do
        set_has "$set" || { op_stuck "$id" "its set $set is gone before it closed"; return 0; }
        [ "$(set_val "$set" closed)" = 1 ] && { op_judge_set "$id" "$set"; return 0; }
        if set_superseded "$set"; then op_done "$id" "$(op_set_words "$set"); a newer relaunch took over the $(plural "$(set_count "$set" out)" pane) still outstanding ($(set_vals "$set" out | paste -sd, - | sed 's/,/, /g'))"; return 0; fi
        sleep "$SALA_OP_POLL"
    done
    [ -n "$(op_set_lost "$set")" ] || { op_later "$id" "$set"; return 0; }
    op_stuck "$id" "$(op_set_words "$set"); $(plural "$(set_count "$set" out)" pane) still outstanding after $(op_dur "$SALA_OP_SETTLE_WAIT"): $(set_vals "$set" out | paste -sd, - | sed 's/,/, /g')"
}
# THE RETRY (SALA_OP_RETRIES, SALA_OP_RETRY_DELAY, SALA_OP_RETRY_VERBS): an operation of a retry verb whose run failed in a way a later run can pass (a timeout, a busy pane
# or a held lock, a stackshot that did not answer, a 5xx, 408 or 429) goes back to `queued` with `notbefore=<epoch>`; the tick leaves it alone until then. Attempts: the first run
# and SALA_OP_RETRIES more, the delay doubling (60, 120, 240 s). Each failed attempt is an `attempt=` line on the marker and a line in the op log; no post, no claude -p, until the
# last attempt has failed: then the one stuck notice, with the attempts counted. A failure no retry fixes (a 4xx answer other than 408 and 429, a usage error, a name or target
# that does not resolve, an unlisted agent) is never retried; a spawn is retried only for a failure before any pane exists (a status answer of the registration, a lock it never got), since a kill or a timeout can land after the session was made: the one notice at once, with its cause. Only a failure that says it is transient is retried, so an unknown one is final.
op_retry_verb() { case " $SALA_OP_RETRY_VERBS " in *" ${1:-} "*) return 0;; esac; return 1; }   # <verb>
op_retryable() {  # <failure text> [<verb>] → 0 when a later run can pass (a 5xx, 408, 429, a timeout, an unreachable or busy peer), 1 for anything else; a 4xx answer decides first. A spawn is run again only for a failure that happens before any pane exists (a status answer of the registration step, or the lock it never got): a kill or a timeout can land after the session was made, and a second spawn of that name would meet "already exists"
    local t="$1" v="${2:-}" c
    for c in $(grep -o '\[[0-9]\{3\}\]' <<< "$t" | tr -d '[]'); do case "$c" in 408|429) ;; 4??) return 1;; esac; done
    for c in $(grep -o '\[[0-9]\{3\}\]' <<< "$t" | tr -d '[]'); do case "$c" in 408|429|5??) return 0;; esac; done
    [ "$v" != spawn ] || { grep -qiE '\[0\]|still held after' <<< "$t"; return; }
    grep -qiE '\[0\]|timed out|time out|timeout|did not answer|not reached|connection (refused|reset)|temporar|try again|is busy|still held after|exited (124|137)\b' <<< "$t"
}
OP_RETRY_SUFFIX=""
op_retry() {  # <id> <failure text> → rc 0 the operation is queued again (not before its delay) · rc 1 it is not: OP_RETRY_SUFFIX says in words what the notice adds (attempts spent), empty when this verb never retries
    local id="$1" why="$2" verb n max d nb; OP_RETRY_SUFFIX=""
    verb=$(op_val "$id" verb); op_retry_verb "$verb" || return 1
    max=$SALA_OP_RETRIES; case "$max" in ''|*[!0-9]*) max=3;; esac; n=$(op_val "$id" attempts); case "$n" in ''|*[!0-9]*) n=0;; esac
    if ! op_retryable "$why" "$verb"; then
        [ "$n" = 0 ] || OP_RETRY_SUFFIX=" (attempt $((n + 1)): this failure cannot pass on a retry, so it is not tried again)"
        return 1
    fi
    if [ "$n" -ge "$max" ]; then OP_RETRY_SUFFIX=" (gave up after $((n + 1)) attempts: every one failed in a way a retry can pass)"; return 1; fi
    d=$((SALA_OP_RETRY_DELAY << n)); nb=$(( $(date +%s) + d )); n=$((n + 1))
    op_put "$id" attempts "$n"; op_put "$id" notbefore "$nb"; op_add "$id" attempt "$n of $((max + 1)) failed: $(op_one_line "$why") — next try in $(op_dur "$d")"
    op_put "$id" state queued
    op_say "$id" "attempt $n of $((max + 1)) failed in a way a retry can pass: $(op_one_line "$why") — queued again, next try in $(op_dur "$d")"
    op_log "op $id attempt $n of $((max + 1)) failed ($(op_one_line "$why")); retry in $(op_dur "$d")"
    return 0
}
# THE ASKER'S OWN TURN: a sleep or a retire the asking session asked for itself exits 76 while that session is not ready (its turn runs on, a subagent, a message just
# delivered). Nothing was done to it, so the operation goes back to `queued` and runs again: no attempt is counted, nothing is posted and no one is asked to finish it by
# hand. Only when the session is still not ready SALA_OP_ASKER_WINDOW seconds after the operation was queued does it end stuck, naming what held it.
op_asker_later() {  # <id> → 0 queued again · 1 the window is over
    local id="$1" why n
    why=$(op_out_tail "$id" 1)
    [ "$(( $(date +%s) - $(op_val "$id" time) ))" -lt "$SALA_OP_ASKER_WINDOW" ] 2>/dev/null || return 1
    n=$(op_val "$id" askerwaits); case "$n" in ''|*[!0-9]*) n=0;; esac
    op_put "$id" askerwaits "$((n + 1))"; op_put "$id" notbefore "$(( $(date +%s) + SALA_OP_ASKER_DELAY ))"; op_put "$id" state queued
    op_say "$id" "waiting for the asking session, queued again: $why"
    op_log "op $id waits for the asking session: $why"
    return 0
}
op_run() {  # <id> — the unit's main process
    local id="$1" verb rc t0 set c w lk rw snap door=""   # door: "shell" when the marker came in by the shell door
    [ -n "$id" ] && [ -f "$(op_file "$id")" ] || die "no operation '$id'"
    verb=$(op_val "$id" verb); mapfile -t OP_ARGS < <(op_vals "$id" arg); w=$(op_val "$id" words)
    local vmrun=0; [ ! -f "$SALA_OP_DIR/$id.op" ] || [ "$(op_val "$id" state)" != running ] || ! op_vm_runner "$id" || vmrun=1   # THE LINKED VMS: asked by the runner alone
    op_put "$id" pid "$$"
    op_say "$id" "$(op_line "$id") — asked by $(op_val "$id" from) (queued at $(local_human "$(op_val "$id" time)"))${w:+: \"$w\"}$(op_val "$id" nowords | sed 's/^./: &/') (unit sala-op-$id)"
    if [ -z "$(op_one_line "$w")" ] && op_has_cwd "$verb" ${OP_ARGS[@]+"${OP_ARGS[@]}"}; then   # asked again here: a marker, not only the call that wrote it, must carry the words
        op_say "$id" "stuck — --cwd without ${SALA_OWNER_NAME}'s words"; op_finish "$id" stuck "--cwd takes ${SALA_OWNER_NAME}'s words and the marker carries none; nothing was relaunched"; return 0
    fi
    op_shape "$verb" ${OP_ARGS[@]+"${OP_ARGS[@]}"} 2>/dev/null || { op_stuck "$id" "its marker does not fit the verb's shape: $OP_BAD"; return 0; }
    if c=$(op_conflict "$id"); then
        op_stuck "$id" "it conflicts with queued op $c ($(op_line "$c"), from $(op_val "$c" from)): both name the same session, and the queue runs neither on a guess"; return 0
    fi
    shutting_down && { op_stuck "$id" "a reboot or power-off is under way"; return 0; }
    if [ -n "$(op_val "$id" nowords)" ]; then
        # A retire queued with no words is judged again here, before it ends anything: the session under that name may have been
        # replaced since it was queued. The same checks as at queue time, and the registry row id the marker carries.
        # A revive queued with no words (the reason door, THE WORDS POLICY in the header) is judged the same way before it relaunches anything, by the verb's policy
        # (op_words_policy): the marker's reason (item= or reason=), only --only NAMEs and --force, one registry row id per name, the sender still allowed, and every row
        # still the live one it was queued for, not the asker. A mismatch is stuck with nothing run, at once and with no claude -p helper (op_finish, not op_stuck).
        op_words_policy "$verb" ${OP_ARGS[@]+"${OP_ARGS[@]}"}
        [ "$verb" = retire ] && [ -n "$(op_val "$id" autoretire)" ] && OP_POLICY=autoretire   # THE AUTO RETIRE: judged by its own marker, not as a throwaway's
        if [ "$OP_POLICY" = autoretire ]; then
            op_auto_retire_run_ok "$id" || { op_say "$id" "stuck — $OP_REASON_WHY"; op_finish "$id" stuck "$OP_REASON_WHY; nothing was ended"; return 0; }
        elif [ "$OP_POLICY" = auto ]; then   # THE AUTO SPAWN DOOR: asked again before anything is spawned (the switch may be off now, the marker hand-edited)
            op_auto_run_ok "$id" || { op_say "$id" "stuck — $OP_REASON_WHY"; op_finish "$id" stuck "$OP_REASON_WHY; nothing was spawned"; op_auto_release "$id"; return 0; }
        elif [ "$OP_POLICY" = reason ]; then
            op_reason_run_ok "$id" || { op_say "$id" "stuck — $OP_REASON_WHY"; op_finish "$id" stuck "$OP_REASON_WHY; nothing was $(case "$verb" in restore) echo restored;; sleep) echo put to sleep;; wake) echo woken;; *) echo revived;; esac)"; return 0; }
        else
            if [ "$OP_POLICY" != throwaway ] || [ -z "$(op_val "$id" ownrow)" ]; then
                op_say "$id" "stuck — no words, but not a throwaway retire that still passes its checks with its row id"
                op_finish "$id" stuck "the marker says no words but is not a throwaway retire that still passes its checks with its row id, so nothing was ended"; return 0
            fi
            op_own_flags_ok "${OP_ARGS[@]}" || { op_say "$id" "stuck — $OP_OWN_WHY"; op_finish "$id" stuck "$OP_OWN_WHY; nothing was ended"; return 0; }   # a hand-edited marker: --force / --keep-web never ride on no words
            local asker; asker=$(op_val "$id" from)
            if [ "$(op_val "$id" shell)" = 1 ]; then   # THE SHELL DOOR: the setting still on, and judged with no caller as at queue time
                asker=""; door=shell; [ "${SALA_OP_SHELL_THROWAWAY:-off}" = on ] || { op_say "$id" "stuck — SALA_OP_SHELL_THROWAWAY is off"; op_finish "$id" stuck "SALA_OP_SHELL_THROWAWAY is off; nothing was ended"; return 0; }
            fi
            op_own_target_ok "${OP_ARGS[0]}" "$asker" "$(op_val "$id" ownrow)" "$door" || { op_say "$id" "stuck — $OP_OWN_WHY"; op_finish "$id" stuck "$OP_OWN_WHY; nothing was ended"; return 0; }   # never op_stuck: its claude -p helper can run salamander retire with none of these checks
        fi
    fi
    export SALA_LOCK_WHO="op-$id" SALA_LOCK_WAIT="$SALA_OP_LOCK_WAIT"; [ -n "$OP_KIND" ] && export SALA_RELAUNCH_KIND="$OP_KIND"
    [ "$verb" = recycle ] && export SALA_FLAG_SRC=op-recycle   # a recycle from the owner's words: its flag waits for nothing (gather, rest)
    # THE LOCK (the header): taken before any verb; held through one that takes none itself, given back at once to one that does.
    # SHARED for a par operation, and only when the tick started it as one (the marker's par=): the class it was started under
    # decides, so a verb the tick started alone is never run beside others. EXCLUSIVE for every other.
    [ "$OP_LOCK" != share ] || [ "$(op_val "$id" par)" = par ] || OP_LOCK=hold
    if [ "$OP_LOCK" = share ]; then lk=recycle_lock_shared; else lk=recycle_lock; fi
    if ! $lk "op-$id" "$SALA_OP_LOCK_WAIT"; then
        rw="$(recycle_holder_line) — still held after $(op_dur "$SALA_OP_LOCK_WAIT"), so the operation did not start"
        op_retry "$id" "$rw" && return 0
        if op_retry_verb "$verb"; then op_finish "$id" stuck "$rw$OP_RETRY_SUFFIX"; else op_stuck "$id" "$rw"; fi
        return 0
    fi
    [ "$OP_LOCK" = own ] && exec 9>&-
    if [ "${OP_POLICY:-}" = autoretire ] && ! op_auto_bound "${OP_ARGS[0]:-}"; then   # the wait for the lock can last minutes: the session under the name may be another one now, so the identity is asked once more before anything is ended
        flock -u 9 2>/dev/null; exec 9>&-   # the lock given back; op_finish, never op_stuck (its claude -p helper can run salamander retire with none of these checks)
        op_say "$id" "stuck — the auto marker of '${OP_ARGS[0]:-}' does not belong to the live session of that name any more (checked again once the recycle lock was held)"
        op_finish "$id" stuck "the auto marker of '${OP_ARGS[0]:-}' does not belong to the live session of that name any more (its identity changed while the operation waited for the recycle lock); nothing was ended"; return 0
    fi
    t0=$(date +%s); snap=$(op_pids_of "$OP_TARGETS")   # who runs in each named pane before the verb: a relaunch is a different claude process after it
    op_say "$id" "running: salamander ${OP_RUN[*]}"
    local vms=0; [ "$vmrun" = 0 ] || [ "$verb" != recycle ] || [ "$(op_val "$id" novms)" = 1 ] || ! op_vms_on || grep -q '^vmasked=' "$(op_file "$id")" || vms=1
    [ "$vms" = 0 ] || { op_add "$id" vmasked "$(date +%s)"; op_vm_start "$id"; }   # before the verb and in the background: a VM neither stops nor delays the local recycle
    export SALA_LANE_CONNECTORS_DIR="$SALA_OP_DIR/$id.lists"   # the lists the plan read (lib/laneconn.sh)
    export SALA_OP_DOOR="$door" SALA_OP_ID="$id" SALA_OP_FROM="$(op_val "$id" from)" SALA_OP_WORDS="$w" SALA_OP_REASON="$(op_val "$id" reason)"; [ -n "$SALA_OP_REASON" ] || SALA_OP_REASON="$(op_val "$id" item)"; [ -n "$SALA_OP_REASON" ] || SALA_OP_REASON="$w"   # who asked and the owner's words, for a verb that says so (spawn's message to a page's keeper)
    SALA_OP_FROM_CONV=$(op_val "$id" fromconv); export SALA_OP_FROM_CONV   # the conversation a retire --self was asked from (lib/retire.sh)
    [ -z "$(op_val "$id" askerwaits)" ] || export SALA_OP_AGAIN=1   # this operation ran before and waited for its asker
    # 9>&-: a worker the verb detaches must not hold the lock the runner holds; the output streams into the log and into its own copy
    "$SALA_BIN" "${OP_RUN[@]}" 9>&- </dev/null 2>&1 | tee -a "$(op_out "$id")"; rc=${PIPESTATUS[0]}
    op_say "$id" "salamander $verb exited $rc after $(( $(date +%s) - t0 )) s"
    [ "$vms" = 0 ] || op_vm_collect "$id"
    if [ "$rc" = 0 ] && op_is_reboot_family "$verb" && [ -n "$(reboot_queued_unit)" ]; then op_queued_wait "$id" "$verb"; return 0; fi
    if [ "$rc" = 76 ] && { [ "$verb" = sleep ] || [ "$verb" = retire ]; }; then   # THE ASKER'S OWN TURN
        op_asker_later "$id" && return 0
        op_finish "$id" stuck "$(op_run_words): the asking session was still not ready $(op_dur "$SALA_OP_ASKER_WINDOW") after this was queued: $(op_out_tail "$id" 1)"; return 0
    fi
    if [ "$rc" != 0 ] && op_retry_verb "$verb"; then   # THE RETRY: a failure a later run can pass queues the operation again (an auto spawn keeps its place); any other is the one notice, with no claude -p (a second model try is no retry of a failure that stays)
        rw="$(op_run_words) exited $rc: $(op_out_tail "$id" 4)"
        op_retry "$id" "$rw" && return 0
        if [ "$verb" != spawn ] || { [ "$rc" != 3 ] && [ "$rc" != 6 ]; }; then
            op_auto_release "$id"; op_finish "$id" stuck "$rw$OP_RETRY_SUFFIX (no claude -p: $(op_retryable "$rw" "$verb" && echo "every try failed" || echo "this failure cannot pass on a retry"))"; return 0
        fi
    fi
    [ "$rc" = 0 ] || op_auto_release "$id"   # an auto spawn that did not happen gives its place back
    [ "$rc" != 0 ] || op_auto_bind "$id"   # an auto spawn that is done binds its marker to the session it made
    [ "$rc" != 0 ] || [ "$verb" != retire ] || op_auto_retired "$id"   # an auto retire that ended the session gives its place back
    if [ "$verb" = lane ] && [ "$rc" = 8 ]; then   # the connector check (lib/lane.sh): an owner's call, so no second try
        op_finish "$id" stuck "refused: $(op_run_words): $(op_out_tail "$id" 3) (no claude -p; to move anyway queue it again with --skip-connector-check, last)"; return 0
    fi
    local lfb=0; [ "$verb" = lane ] && [ "${OP_ARGS[0]:-}" = fallback ] && lfb=1   # the lane fallback (lib/lane.sh): RESULT lines per session, like the model batch
    if [ "$lfb" = 1 ] && [ "$rc" = 4 ]; then   # no usable fallback (the lane is not dormant, or the fallback is dormant or not ready): a person's call, no claude -p
        op_finish "$id" stuck "$(op_run_words) exited 4: $(op_out_tail "$id" 3) (no claude -p: moving the sessions by hand is salamander lane <lane> <session>)"; return 0
    fi
    if { [ "$verb" = model ] || [ "$lfb" = 1 ]; } && grep -q '^RESULT ' "$(op_out "$id")" 2>/dev/null; then
        # a many-session model operation (lib/model.sh, THE BATCH): its line per session goes on the marker, and the one notice carries them all
        local rl; while IFS= read -r rl; do op_add "$id" detail "$(op_one_line "${rl#RESULT }")"; done < <(grep '^RESULT ' "$(op_out "$id")" | cut -c1-400)
        if [ "$rc" != 0 ]; then   # some session failed: stuck, named in the summary and the lines; no claude -p (each failure is one session's own, and the others stand)
            op_finish "$id" stuck "$(op_out_tail "$id" 1)"; return 0
        fi
    fi
    if [ "$verb" = spawn ] && { [ "$rc" = 3 ] || [ "$rc" = 6 ]; }; then   # not on the record (3), or stackshot refused, could not be asked to register it, or its project record could not answer (6; no pane was made): only stackshot can change that, no claude -p
        if [ "$rc" = 6 ]; then op_finish "$id" stuck "salamander ${OP_RUN[*]} exited 6: $(op_out_tail "$id" 4)${OP_RETRY_SUFFIX} (no claude -p: stackshot would not register the agent or its project record could not answer, so no pane was made; once it is registered or the record is fresh, say the words again)"; return 0; fi
        op_finish "$id" stuck "salamander ${OP_RUN[*]} exited $rc: $(op_out_tail "$id" 4) (no claude -p: only stackshot can register the agent; once it is registered, say the words again)"; return 0
    fi
    if [ "$verb" = rename ] && [ "$rc" = 7 ]; then op_rename_hand "$id"; return 0; fi   # the pane step is the background worker's (THE RENAME WAITS FOR ITS WORKER)
    [ "$rc" = 0 ] || { op_stuck "$id" "$(op_run_words) exited $rc: $(op_out_tail "$id" 3)"; return 0; }
    if [ "$OP_LOCK" = own ]; then
        # a relaunch runs on as a detached driver holding the lock (the sweep, the self-worker): its end is the lock freed
        op_wait_lock "$SALA_OP_SWEEP_WAIT" || { op_stuck "$id" "the relaunch still held the recycle lock after $(op_dur "$SALA_OP_SWEEP_WAIT") ($(recycle_holder_line))"; return 0; }
        set=$(op_find_set "$t0")
        [ -n "$set" ] || { op_no_set "$id" "$OP_TARGETS" "$snap"; return 0; }
        op_judge_set "$id" "$set"; return 0
    fi
    op_done "$id" "$(op_out_tail "$id" 1)"
}
# op_queued_wait <id> <reboot|poweroff> — A QUEUED REBOOT (reboot.sh, power_queued): the verb ended well but the box is still up, so
# the operation stays running. The shutdown ends this runner and the next tick says the box is back; `sala watch` clearing the
# marker while the box is up says it did not happen. The lock is given back: the marker itself holds relaunches off.
op_queued_wait() {
    local id="$1" w=reboot; [ "$2" = poweroff ] && w=power-off
    flock -u 9 2>/dev/null; exec 9>&-
    op_say "$id" "the $w is only queued: waiting for the machine to go down"
    while [ -n "$(reboot_queued_unit)" ]; do sleep 5; done
    op_finish "$id" stuck "the queued $w did not happen: the machine is still up; if the services are still stopped, salamander reboot --resume starts them (no claude -p)"
}
op_done() {  # <id> <result> — done; a model change adds a line for each session whose model is not the one asked for (op_model_note)
    local t="$2" n=""; [ "$(op_val "$1" verb)" = model ] && n=$(op_model_note "$1"); [ -z "$n" ] || t="$t; $n"
    op_finish "$1" done "$t"
}
op_stuck_plain() { op_finish "$1" stuck "$2"; }   # <id> <why> — not done, no claude -p: the count is the whole answer
# op_claude_pid <session> → the pid of the claude in its pane, empty when there is none
op_claude_pid() { local pp; pp=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -n 1); [ -n "$pp" ] && claude_pid_registered "$pp" 2>/dev/null; return 0; }
# op_pids_of <sessions> → "<session>:<pid> …" (a session with no claude: "<session>:")
op_pids_of() { local s out=""; for s in $1; do out="$out $s:$(op_claude_pid "$s")"; done; echo "${out# }"; }
# op_no_set <id> <the sessions the verb names> <op_pids_of before the run> — a relaunching verb that ended well and left no relaunch set (a sweep
# that brought every pane back leaves none): each session it had to relaunch is checked on its own, by its claude being another process than before.
# Done when every one is, or none needed it (a model switched in place, one already on it, a lane already run); else NOT done,
# "relaunched N of M named session(s)". The asking session is left out: its own relaunch comes last, from the self-worker.
# So is a sleeping one: it is recorded only, with no claude to relaunch.
op_no_set() {
    local id="$1" verb out n=0 r=0 s want="" b; verb=$(op_val "$id" verb); out=$(op_out "$id")
    case "$verb" in
        model) if grep -q '^RESULT ' "$out" 2>/dev/null; then want=$(sed -nE 's/^RESULT ([^:]*): relaunch started.*/\1/p' "$out")
               elif grep -qE 'relaunching( instead)?$' "$out" 2>/dev/null; then want=$2; fi ;;
        lane) grep -qiE 'already run|left alone|nothing to' "$out" 2>/dev/null || want=$2 ;;
        revive|restore) want=$2 ;;
    esac
    for s in $want; do
        [ "$s" != "$(op_val "$id" from)" ] || continue
        ! is_sleeping "$s" || continue
        n=$((n+1)); b=""; case " $3 " in *" $s:"*) b=${3#*"$s:"}; b=${b%% *};; esac
        [ "$(op_claude_pid "$s")" = "$b" ] || r=$((r+1))
    done
    if [ "$r" -lt "$n" ]; then op_stuck_plain "$id" "relaunched $r of $n named session(s)$(op_out_tail "$id" 1 | sed 's/^/: /')"; return 0; fi
    op_done "$id" "$(op_out_tail "$id" 1)"
}
# op_model_note <id> → for a model operation, one clause per named session whose running model is not the one asked for ("<s> runs <m>, not <asked>"); nothing when they agree or cannot be read.
# Running = what sala switched it to in place (inplace_get), else the --model of its claude's command line; families match their full ids (opus ~ claude-opus-…).
op_model_note() (
    local id="$1" a=() want s pp c m ip out=""
    mapfile -t a < <(op_vals "$id" arg); op_shape model "${a[@]}" >/dev/null 2>&1 || exit 0
    if model_batch_shape "${a[@]}"; then want=${a[0]}; else want=${a[1]:-}; fi
    [ -n "$want" ] && [ "${a[0]:-}" != --clear ] && [ "$want" != --clear ] || exit 0
    for s in $OP_TARGETS; do
        pp=$(tmux list-panes -t "$(tmux_win_t "$s")" -F '#{pane_pid}' 2>/dev/null | head -n 1); [ -n "$pp" ] || continue
        c=$(claude_pid_registered "$pp") || continue; [ -n "$c" ] || continue
        ip=$(inplace_get "$c"); m=${ip%%$'\t'*}
        [ -n "$m" ] || m=$(proc_args "$c" | tr ' ' '\n' | awk -v w=--model 'p {print $0; exit} $0 == w {p=1; next} index($0, w "=") == 1 {print substr($0, length(w) + 2); exit}')
        [ -n "$m" ] || continue
        case "$m" in "$want"|"claude-$want"-*|"$want"-*) ;; *) out+="${out:+, }$s runs $m, not $want" ;; esac
    done
    printf '%s' "$out"
)
op_stuck_main() {  # <id> — the stuck handler's unit (sala-op-<id>-stuck), for a runner that ended without a result: the why is on the marker
    local id="$1"; [ -n "$id" ] && [ -f "$(op_file "$id")" ] || die "no operation '$id'"
    op_put "$id" waiter "$$"; op_stuck "$id" "$(op_val "$id" why)"
}
# THE RENAME WAITS FOR ITS WORKER: a rename whose pane step is handed to its background worker (a busy pane, a record that lags stackshot's answer, a page busy with another rename; lib/rename.sh,
# rename_handoff) exits 7 under the queue and names the worker's pid on a line. The op then reads `waiting`, not done: a waiter (the shape of op_settle) watches that pid and ends the op when it is gone,
# done when the rename shows (op_verify), stuck when it does not. No claude -p for it: the worker's failure is already diagnosed, and the guard keeps a claude process from running a verb anyway.
op_rename_hand() {  # <id> — from op_run, rc 7
    local id="$1" wp
    wp=$(sed -n 's/^.*RENAME-WORKER \([0-9][0-9]*\)$/\1/p' "$(op_out "$id")" 2>/dev/null | tail -n 1)
    [ -n "$wp" ] || { op_finish "$id" stuck "salamander ${OP_RUN[*]} handed its pane step to a background worker but named none (no claude -p: see $SALA_LOG_DIR/salamander-rename.log)"; return 0; }
    op_put "$id" state waiting; op_put "$id" worker "$wp"
    op_say "$id" "waiting for the rename's background worker (pid $wp; up to $(op_dur "$SALA_OP_RENAME_WAIT")): $(op_out_tail "$id" 2)"
    setsid "$SALA_BIN" op --rename-wait "$id" "$wp" </dev/null >> "$(op_oplog "$id")" 2>&1 9>&- &
}
op_rename_wait() {  # <id> <worker pid> — the waiter: the worker ended → done when the rename shows (op_verify), else stuck; still at it past the window → stuck
    local id="$1" wp="$2" deadline a
    [ -n "$id" ] && [ -n "$wp" ] || die "usage: salamander op --rename-wait <id> <pid>"
    [ -f "$(op_file "$id")" ] || exit 0
    op_put "$id" waiter "$$"; op_put "$id" state waiting; deadline=$(( $(date +%s) + SALA_OP_RENAME_WAIT ))
    while kill -0 "$wp" 2>/dev/null && [ "$(date +%s)" -lt "$deadline" ]; do sleep "$SALA_OP_POLL"; done
    mapfile -t a < <(op_vals "$id" arg)
    if kill -0 "$wp" 2>/dev/null; then op_finish "$id" stuck "the rename's background worker (pid $wp) was still trying after $(op_dur "$SALA_OP_RENAME_WAIT") (no claude -p: see $SALA_LOG_DIR/salamander-rename.log)"; return 0; fi
    if op_verify "$id"; then op_done "$id" "renamed ${a[0]:-} to ${a[1]:-} (its background worker finished it)"
    else op_finish "$id" stuck "the rename's background worker ended without renaming '${a[0]:-}': $OP_VERIFY_WHY (no claude -p: see $SALA_LOG_DIR/salamander-rename.log)"; fi
}
op_stuck() {  # <id> <failure> — the one claude -p, then the result
    local id="$1" why="$2" verdict
    op_say "$id" "stuck — $why"
    # A no-words retire is never handed to the helper: it runs salamander retire with none of the throwaway checks. Nor is a pinned retire --self: the helper's run has no pin.
    if [ "$SALA_OP_STUCK" = on ] && [ -z "$(op_val "$id" helper)" ] && [ -z "$(op_val "$id" nowords)$(op_val "$id" fromconv)" ]; then
        op_put "$id" helper "$(date +%s)"
        if verdict=$(op_helper "$id" "$why"); then op_finish "$id" done "$verdict (the automatic second try finished it; the first try: $why)"; return 0; fi
        why="$why — $verdict"
    fi
    op_finish "$id" stuck "$why"
}
op_brief() {  # <id> <failure> → the helper's prompt
    local id="$1" why="$2" set asked a=() mv="" nl=$'\n' kl=""
    [ "${SALA_OWNER_LANG:-}" = ko ] && kl="Write the sentence after \`SALA-OP: stuck\` in Korean (polite, plain, natural, no jargon); the line keeps exactly the shape \`SALA-OP: stuck <why>\`."   # the owner reads the post in Korean (SALA_OWNER_LANG=ko); any other value leaves the brief as it was
    set=$(op_val "$id" set)
    mapfile -t a < <(op_vals "$id" arg)
    op_has_cwd "$(op_val "$id" verb)" ${a[@]+"${a[@]}"} && mv="This operation moves a session to another folder. Every revive or wake you run for it keeps that one --only NAME and carries --cwd $(cwd_quote "$(op_cwd_of "${a[@]}")") exactly, quoted as here; never relaunch the session without it, and end with a SALA-OP: stuck line when that folder cannot be used."
    if [ -n "$(op_val "$id" nowords)" ]; then asked="queued by $(op_val "$id" from) at $(local_human "$(op_val "$id" time)") with no words ($(op_val "$id" nowords)): $(case "$(op_val "$id" verb)" in revive) echo "that session revives the sessions named, for the reason in the note";; restore) echo "that session restores the sessions named, for the reason in the note";; sleep) echo "that session put the sessions named to sleep, for the reason in the note";; wake) echo "that session woke the sessions named, for the reason in the note";; *) echo "that session ends a throwaway (the rule is in the note)";; esac)."
    else asked="with ${SALA_OWNER_NAME}'s words (quoted by $(op_val "$id" from); queued at $(local_human "$(op_val "$id" time)")): \"$(op_val "$id" words)\"."; fi
    cat <<EOF
You are sala's stuck-operation helper: a one-off \`claude -p\` started by salamander's operation queue (lib/op.sh) on $_SALA_HN, inside the unit sala-op-$id. Nobody watches this run; your outputs are the sala commands you run and your last line.

The operation: op $id, \`salamander $(op_line "$id")\`, $asked
What happened: $why
Already tried: the queue ran \`salamander $(op_line "$id")\` once, started $(local_human "$(op_val "$id" started)")${set:+; its set $set ($(op_set_words "$set"); given up: $(set_vals "$set" gave | paste -sd';' - | sed 's/;/; /g'); outstanding: $(set_vals "$set" out | paste -sd, - | sed 's/,/, /g'))}.

The operation's log, its last 40 lines ($(op_oplog "$id")):
$(tail -n 40 "$(op_oplog "$id")" 2>/dev/null)

The relaunch log's last 20 lines ($SALA_LOG_DIR/salamander-revive.log):
$(tail -n 20 "$SALA_LOG_DIR/salamander-revive.log" 2>/dev/null)

Rules. NEVER run \`salamander retire\` (or any verb that ends a session) for an operation queued with no words ("with no words" above): its throwaway checks failed or it already ran, and a retire here would have none of them; end with a SALA-OP: stuck line instead. For a no-words revive (a reason in the note, not a retire), only \`salamander revive [--force] --only <those NAMEs>\`, the sessions its arguments name and nothing else (no sweep, no other session, no --rescue); for a no-words restore, only \`salamander restore <those NAMEs>\`. Finish the operation with sala's own verbs only (salamander recycle, revive, restore, retire, close-shell, forget-row, rename, lane, model, update, provision, spawn; \`salamander revive --only <session> --force --rescue\` when a stale background-task row holds a pane and no child process runs under its claude), with read-only looks (tmux list-panes, tmux capture-pane, tail, cat, ls, ps, grep, Read). Never stop a process, never tmux kill-*, never reboot, never a wider path than the words asked for (no --force the words did not imply). If it needs a decision only ${SALA_OWNER_NAME} can make, or a pane is held by work that must not be interrupted, stop and say so. A permission prompt you cannot answer means stop. Unsent feedback drafts hold no relaunch (they stay queued on disk): never type /feedback and never ask anyone to send or review them. Do not post to Slack or message a session: the queue does that from your last line.
${mv:+$mv$nl}End with exactly one line: \`SALA-OP: done <what you did, one line>\` or \`SALA-OP: stuck <why>\`; the stuck line becomes the Slack post's one sentence for ${SALA_OWNER_NAME}, so write it as one plain sentence that says what blocks it and who has to act, with no exit codes, commands or paths.${kl:+$nl$kl}
EOF
}
op_verify_cwd() {  # <the verb's args…> → 0 when they carry no --cwd, or the pane map (or the follow a freeze holds) has that folder for the session; 1 with OP_VERIFY_WHY
    local n="" d="" held
    while [ $# -gt 0 ]; do case "$1" in --only) n=${2:-} ;; --cwd) d=${2:-} ;; esac; shift; done
    [ -n "$d" ] || return 0
    [ "$(ledger_row "$n" | cut -f4)" = "$d" ] && return 0
    held=$(S="$n" awk -F'\t' '$1==ENVIRON["S"] {c=$3} END {print c}' "$SALA_LEDGER_DEFERRED" 2>/dev/null)
    [ "$held" = "$d" ] && return 0
    OP_VERIFY_WHY="the pane map does not carry the folder $d for '$n'"; return 1
}
op_verify() {  # <id> → 0 when the operation's effect can be seen (or cannot be checked); 1 with OP_VERIFY_WHY
    local verb a; verb=$(op_val "$1" verb); mapfile -t a < <(op_vals "$1" arg); OP_VERIFY_WHY=""
    case "$verb" in
        retire) [ "${a[0]:-}" = --id ] || { if tmux has-session -t "=${a[0]:-}" 2>/dev/null; then OP_VERIFY_WHY="'${a[0]}' is still a tmux session"; return 1; fi; } ;;
        close-shell) if tmux has-session -t "=${a[0]:-}" 2>/dev/null; then OP_VERIFY_WHY="'${a[0]}' is still a tmux session"; return 1; fi ;;
        forget-row) if [ -n "$(ledger_row "${a[0]:-}")" ]; then OP_VERIFY_WHY="the pane map still holds a row for '${a[0]}'"; return 1; fi ;;
        move) if [ -n "$(ledger_row "${a[0]:-}")" ]; then OP_VERIFY_WHY="the pane map still holds a row for '${a[0]}'"; return 1; fi ;;
        rename) if tmux has-session -t "=${a[1]:-}" 2>/dev/null; then :
                elif is_sleeping "${a[1]:-}" && [ -n "$(ledger_row "${a[1]:-}")" ]; then   # a sleeper whose tmux session is gone is renamed in its records alone (lib/rename.sh): no session is made, so the pane map carries the new name, still marked, and none carries the old
                    [ -z "$(ledger_row "${a[0]:-}")" ] || { OP_VERIFY_WHY="the pane map still holds a row for '${a[0]:-}'"; return 1; }
                else OP_VERIFY_WHY="no tmux session '${a[1]:-}'"; return 1; fi
                [ "${a[0]:-}" != "${a[1]:-}" ] && tmux has-session -t "=${a[0]:-}" 2>/dev/null && { OP_VERIFY_WHY="'${a[0]}' is still a tmux session"; return 1; } ;;
        lane) local _vl; _lane_norm_r _vl "${a[1]:-}"; [ "${a[0]:-}" = default ] && [ "$(lane_default)" != "$_vl" ] && { OP_VERIFY_WHY="the default lane is $(lane_default), not $_vl"; return 1; } ;;
        model) local _vm _vs _vi _vx
               if [ "${a[0]:-}" = --clear ]; then for _vs in "${a[@]:1}"; do [ -z "$(model_row "$_vs")" ] || { OP_VERIFY_WHY="a model record for '$_vs' is still there"; return 1; }; done
               elif [ "${a[1]:-}" = --clear ]; then [ -z "$(model_row "${a[0]:-}")" ] || { OP_VERIFY_WHY="a model record for '${a[0]:-}' is still there"; return 1; }
               elif model_batch_shape "${a[@]}"; then   # <model> [--effort <level>] <session>…: every session is recorded on the model
                   _vm="${a[0]}"; for ((_vi=1; _vi<${#a[@]}; _vi++)); do _vx="${a[_vi]}"; [ "$_vx" = --effort ] && { _vi=$((_vi+1)); continue; }
                       [ "$(cut -f1 <<< "$(model_row "$_vx")")" = "$_vm" ] || { OP_VERIFY_WHY="'$_vx' is not recorded on $_vm"; return 1; }; done
               else [ "$(cut -f1 <<< "$(model_row "${a[0]:-}")")" = "${a[1]:-}" ] || { OP_VERIFY_WHY="'${a[0]:-}' is not recorded on ${a[1]:-}"; return 1; }; fi ;;
        spawn) tmux has-session -t "=${a[0]:-}" 2>/dev/null || { OP_VERIFY_WHY="no tmux session '${a[0]:-}'"; return 1; } ;;
        restore) local _rn; for _rn in "${a[@]}"; do [ "$_rn" = --only ] && continue; tmux has-session -t "=$_rn" 2>/dev/null || { OP_VERIFY_WHY="no tmux session '$_rn'"; return 1; }; done ;;
        sleep) local _sn _sm
               if [ "${a[0]:-}" = --project ]; then   # a whole project: every session of it that runs here has a marker
                   declare -F sleep_projects_load >/dev/null || . "$SALA_ROOT/lib/wrapup.sh"
                   sleep_projects_load || { OP_VERIFY_WHY="the sessions of project ${a[1]:-} could not be listed ($SP_WHY_LOAD)"; return 1; }
                   for _sm in ${SP_MEM[${a[1]:-}]:-}; do _sn=${_sm%:*}; is_sleeping "$_sn" || { OP_VERIFY_WHY="'$_sn' of project ${a[1]:-} has no sleeping marker"; return 1; }; done
               else for _sn in "${a[@]}"; do [ "$_sn" = --only ] && continue; is_sleeping "$_sn" || { OP_VERIFY_WHY="'$_sn' has no sleeping marker"; return 1; }; done; fi ;;
        revive) op_verify_cwd ${a[@]+"${a[@]}"} || return 1 ;;
        wake) local _wn _wd=""; for _wn in "${a[@]}"; do [ -z "$_wd" ] || { _wd=""; continue; }; case "$_wn" in --only) continue ;; --cwd) _wd=1; continue ;; esac; ! is_sleeping "$_wn" || { OP_VERIFY_WHY="'$_wn' is still marked sleeping"; return 1; }; tmux has-session -t "=$_wn" 2>/dev/null || { OP_VERIFY_WHY="no tmux session '$_wn'"; return 1; }; done
              op_verify_cwd "${a[@]}" || return 1 ;;
    esac
    return 0
}
op_helper() {  # <id> <failure> → prints the verdict; 0 = done (checked), 1 = stuck
    local id="$1" why="$2" cmd hl rc line
    cmd="${SALA_OP_CLAUDE:-$SALA_CLAUDE}"; hl="$SALA_LOG_DIR/salamander-op-$id.helper.log"
    job_env_args "$SALA_JOB_LANE" || { op_put "$id" stuckwhy "the automatic second try could not start, because its lane was not ready"; echo "the automatic second try could not start: the $(lane_shown "$SALA_JOB_LANE") lane (SALA_JOB_LANE) is not ready: $JOB_ENV_WHY"; op_say "$id" "no claude -p: the $SALA_JOB_LANE lane is not ready: $JOB_ENV_WHY"; return 1; }
    local pins; pins=$(lane_pin_json "$SALA_JOB_LANE")
    op_say "$id" "one claude -p on the $(lane_shown "$SALA_JOB_LANE") lane for the stuck operation (at most $SALA_OP_STUCK_TURNS turns, $(op_dur "$SALA_OP_STUCK_TIME"); its output: $hl)"
    ( cd "$SALA_OP_HELPER_CWD" 2>/dev/null || cd "$HOME"
      exec timeout --kill-after=30 "$SALA_OP_STUCK_TIME" env -u ANTHROPIC_API_KEY -u ANTHROPIC_CUSTOM_HEADERS -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CONFIG_DIR ${JOB_ENV[@]+"${JOB_ENV[@]}"} CLAUDE_CODE_DISABLE_ATTACHMENTS=1 ENABLE_TOOL_SEARCH=false \
        "$cmd" -p "$(op_brief "$id" "$why")" ${pins:+--settings "$pins"} --max-turns "$SALA_OP_STUCK_TURNS" --allowedTools "$SALA_OP_HELPER_TOOLS" --output-format text ) > "$hl" 2>&1 </dev/null 9>&-; rc=$?
    line=$(grep -E '^SALA-OP: (done|stuck)' "$hl" 2>/dev/null | tail -1 | tr -d '\r')
    case "$line" in
        "SALA-OP: done"*)
            if op_verify "$id"; then echo "$(op_one_line "${line#SALA-OP: done}")"; op_say "$id" "the claude -p says done: ${line#SALA-OP: }"; return 0; fi
            op_put "$id" stuckwhy "the automatic second try said it was done, but the check found it was not"
            echo "the automatic second try said done (\"$(op_one_line "${line#SALA-OP: done}")\"), but the check says otherwise: $OP_VERIFY_WHY"; op_say "$id" "the claude -p said done, but: $OP_VERIFY_WHY"; return 1 ;;
        "SALA-OP: stuck"*) op_put "$id" stuckwhy "$(op_one_line "${line#SALA-OP: stuck}")"   # the helper's own one-line why: the post's sentence (op_post)
            echo "the automatic second try could not finish it: $(op_one_line "${line#SALA-OP: stuck}")"; op_say "$id" "the claude -p says stuck: ${line#SALA-OP: }"; return 1 ;;
        *) if [ "$rc" = 124 ] || [ "$rc" = 137 ]; then op_put "$id" stuckwhy "the automatic second try ran out of time before it finished"; echo "the automatic second try ran out of time ($(op_dur "$SALA_OP_STUCK_TIME")) without a verdict"
           else op_put "$id" stuckwhy "the automatic second try ended without saying whether it finished"; echo "the automatic second try ended (exit $rc) without a SALA-OP verdict line"; fi
           op_say "$id" "the claude -p gave no verdict (exit $rc)"; return 1 ;;
    esac
}
# <tmux session> <text> → 0 the line is held for the conversation of that session's live claude, which gets it on its
# next real turn (lib/notice.py hold) · 1 not held
op_hold() {
    local pane cpid sid
    pane=$(tmux list-panes -t "=$1:" -F '#{pane_id}' 2>/dev/null | head -1)   # "=$1:" as in op_push
    [ -n "$pane" ] || return 1
    cpid=$(claude_pid_pushable "$(tmux display -p -t "$pane" '#{pane_pid}' 2>/dev/null)" 2>/dev/null) || return 1
    [ -n "$cpid" ] || return 1
    sid=$(registry_field "$cpid" sessionId 2>/dev/null) && [ -n "$sid" ] && [ "$sid" != null ] || return 1
    SALA_STATE_DIR="$SALA_STATE_DIR" python3 -I -S "$SALA_ROOT/lib/notice.py" hold "$sid" "$2" 2>/dev/null || return 1
    op_log "held for $1 (conversation ${sid:0:8}): ${2:0:120}"
}
op_push() {  # <tmux session> <text> → 0 pushed into that session's inbox · 1 not live here (no pane, no claude under it, no socket) · 2 live, but the push failed
    local s="$1" pane cpid sock
    # "=$s:" (with the colon): list-panes reads a bare "=name" as a window/pane target and falls through to a PREFIX match, so the
    # retired "demo" would have found the live "demo-main" and delivered without its [for <owner>] line (tmux 3.6)
    pane=$(tmux list-panes -t "=$s:" -F '#{pane_id}' 2>/dev/null | head -1)
    if [ -n "$pane" ] && cpid=$(claude_pid_pushable "$(tmux display -p -t "$pane" '#{pane_pid}' 2>/dev/null)" 2>/dev/null) && [ -n "$cpid" ] \
       && sock=$(session_socket "$cpid") && [ -n "$sock" ]; then
        if session_push "$sock" "$2" 2>/dev/null; then op_log "told $s (pid $cpid): ${2:0:120}"; return 0; fi
        return 2
    fi
    return 1
}
op_tell() {
    # [--no-reply] <tmux session> <text> → into that session's inbox when it is live here. --no-reply marks a line
    # with nothing to act on: it is held for the session's next real turn and starts none (op_hold); where it cannot
    # be held it goes as below. Never for a result, a failure or a stop. A project-name pane that retired is no longer
    # live, so the reply goes to <session>-main, with the line [for <owner>] first (a front agent takes a message only
    # then): with SALA_CHAT_SESSION set, only while that one is live with role front; unset, unless its role is back.
    # Nobody told → one failure line in the op log (the post stands; a third argument replaces those words). A from
    # that is no session (sala-watch, sala-web, "<host> shell") tells nobody. Always returns 0; OP_TOLD=1 when
    # somebody was told.
    local hold=0; [ "$1" != --no-reply ] || { hold=1; shift; }
    local s="$1" t="$2" rc m="" f stands="; the Slack post stands"
    [ "$#" -lt 3 ] || stands=$3   # a caller that posted nothing says so here
    [ "$hold" = 0 ] || ! op_hold "$s" "$t" || { OP_TOLD=1; return 0; }
    op_push "$s" "$t"; rc=$?
    [ "$rc" = 0 ] && { OP_TOLD=1; return 0; }
    if [ "$rc" = 1 ]; then
        case "$s" in
            sala-watch|sala-web|*" shell") op_log "no reply sent: $s is not a session$stands"; return 0 ;;
            *-main) ;;   # already a front agent's name: no -main-main
            *) f=$(project_front_of_prefix "$s" 2>/dev/null) || f=""; f=${f:-$s-main}   # the project's front agent when its record names the prefix, else the usual <prefix>-main
               if [ -n "${SALA_CHAT_SESSION:-}" ]; then back_lane_names front 2>/dev/null | grep -qxF -- "$f" && m="$f"
               else back_lane_names back 2>/dev/null | grep -qxF -- "$f" || m="$f"; fi ;;
        esac
        [ -n "$m" ] && op_push "$m" "[for ${SALA_OWNER_NAME}]
$t" && { OP_TOLD=1; op_log "reply: $s has no live pane; sent to $m"; return 0; }
        op_log "reply FAILED: $s has no live pane${m:+ and $m has none either}; nobody was told$stands — ${t:0:120}"; return 0
    fi
    op_log "reply FAILED: $s is live but the push to its messaging socket failed; nobody was told$stands — ${t:0:120}"; return 0
}
# THE MANY-SESSION POST (Mon Nov 2nd 2026; its text rebuilt as THE OP POST, below): an operation given several sessions (lane <lane> <session>…, model <model> <session>…,
# model --clear <session>…, revive --only A --only B…, restore --only A --only B…, lane fallback <lane>) names none of them in its title or its inbox line: the
# headline carries the count ("✅ *recycled 14 sessions*"; with failures "🚨 *recycled 12 of 14 sessions*"), then a line per failed
# or skipped session with its reason (a FAILED / NOT moved / stays-on RESULT line; when stuck, or ended with panes sala still
# relaunches, a pane its set gave up or still waits for), five at most and then "and N more". The sessions that went through are counted, never
# listed (the marker keeps their lines). One session: named in the headline.
op_sessions_of() {  # <verb> [args…] → the sessions a many-session shape names, one per line (none for any other verb or shape)
    local verb="${1:-}" a e=""; shift || true
    case "$verb" in
    revive|restore|sleep|wake) while [ $# -gt 0 ]; do [ "$1" = --only ] && [ -n "${2:-}" ] && { echo "$2"; shift; }; shift; done ;;
    lane) case "${1:-}" in ''|fallback|default) return 0;; esac; [ "${2:-}" = --all ] && return 0; shift; while [ $# -gt 0 ]; do [ "$1" = --skip-connector-check ] || printf '%s\n' "$1"; shift; done ;;
    model)
        if [ "${1:-}" = --clear ]; then shift; [ $# -gt 0 ] && printf '%s\n' "$@"
        elif [ "${2:-}" != --clear ] && model_batch_shape "$@"; then
            shift; for a in "$@"; do if [ "$e" = 1 ]; then e=""; elif [ "$a" = --effort ]; then e=1; else case "$a" in -*) ;; *) echo "$a";; esac; fi; done
        fi ;;
    esac
    return 0
}
op_short_argv() {  # <sessions, one per line> <verb> [args…] → the argv with those sessions (and an --only before one) left out
    local ss="$1" out=() a; shift
    while [ $# -gt 0 ]; do
        a="$1"
        if [ "$a" = --only ] && [ -n "${2:-}" ] && grep -qxF -- "$2" <<< "$ss"; then shift 2; continue; fi
        grep -qxF -- "$a" <<< "$ss" || out+=("$a"); shift
    done
    echo "${out[*]-}"
}
op_run_words() {  # → "salamander <OP_RUN>", the sessions left out and counted when it names several (for a result line)
    local ss n; ss=$(op_sessions_of "${OP_RUN[@]}"); n=$(grep -c . <<< "$ss")
    if [ "$n" -gt 1 ]; then echo "salamander $(op_short_argv "$ss" "${OP_RUN[@]}") ($n sessions)"; else echo "salamander ${OP_RUN[*]}"; fi
}
# THE OP-END EVENT (to stackshot): the last act of op_finish, beside the post and the hearer's line, reports the operation's end with
# stackshot's client (`client.py event --kind fleet_op --verb <verb> --machine <host> --sessions <N> --result ok|partial|failed --text "<one line>"`,
# stackshot's event_waits.py), so an item waiting on "fleet_op <verb|any|many>" is woken by the op, not by its backstop day. It reuses the
# counts the many-session post already has (op_finish: n sessions named, nf of them failed or skipped), and the recycle set's own for a
# relaunch (set total, and total - done not back: the numbers of the set's closing post).
#   --sessions  the sessions the op covered: the ones it names (n, when more than one); else the relaunch set's total (recycle, update,
#               provision of the whole fleet, revive with no --only); else 1 for a verb on one session (retire, close-shell, forget-row,
#               rename, spawn, model of one); else 0 (an op over hosts or a lane default, which moves no session).
#   --result    ok = done and nothing failed or skipped · partial = some failed or were skipped, others went through · failed = the
#               operation is stuck with nothing through (one session, none confirmed, or every named one failed).
#   --machine   this box (the one that ran the op); the one host named, when `update` or `provision` names exactly one other box.
# Once per operation (evposted on the marker), at its end whatever state it ends in; never for a plan (--plan queues nothing and ends nothing),
# a cancelled operation or one folded into a recycle (they never reach op_finish). A failed or slow post changes nothing: SALA_OP_EVENT_TIMEOUT
# (30) s, stderr and stdout kept, the outcome in the op log; no client on the box → one line in the op log and nothing else. The recycle's own
# `client.py recycled` report (common.sh, post_recycle_hook) is separate and stays.
op_event() {  # <id> <done|stuck> <n named> <nf failed or skipped among them> <line> <result> — reports the end to stackshot; always returns 0
    local id="$1" st="$2" n="$3" nf="$4" line="$5" res="$6" verb set total=0 fails=0 result txt machine="$_SALA_HN" c out rc a skip="" host="" nh=0 s
    [ -z "$(op_val "$id" evposted)" ] || return 0
    op_put "$id" evposted 1
    verb=$(op_val "$id" verb); set=$(op_val "$id" set)
    if [ "$n" -ge 1 ]; then total=$n; fails=$nf
    elif set_has "$set"; then
        total=$(set_val "$set" total); [[ $total =~ ^[0-9]+$ ]] || total=0
        if [ "$st" = stuck ] || [ -n "$(op_val "$id" later)" ]; then fails=$(op_set_short "$set"); fi   # the post's own number
    else case "$verb" in retire|close-shell|forget-row|rename|spawn|model|move) total=1;; esac; fi
    [ "$fails" -le "$total" ] || fails=$total
    if [ "$st" = done ]; then if [ "$fails" -gt 0 ]; then result=partial; else result=ok; fi
    elif [ "$total" -gt 1 ] && [ "$fails" -gt 0 ] && [ "$fails" -lt "$total" ]; then result=partial
    else result=failed; fi
    if [ "$verb" = update ] || [ "$verb" = provision ]; then   # hosts named: one other box is the machine the op ran for
        mapfile -t a < <(op_vals "$id" arg)
        for s in ${a[@]+"${a[@]}"}; do
            if [ -n "$skip" ]; then skip=""; continue; fi
            case "$s" in --only) skip=1;; -*) ;; *) host=$s; nh=$((nh + 1));; esac
        done
        [ "$nh" = 1 ] && machine=$host
    fi
    txt="sala op $line: $st — $res"; txt=$(op_one_line "$txt"); command -v scrub_text >/dev/null 2>&1 && txt=$(printf '%s' "$txt" | scrub_text); txt=${txt:0:230}
    c=$(stackshot_client) || { op_log "op $id: no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR/stackshot/fleet/client.py), so the end of the $verb operation was not reported"; return 0; }
    out=$(timeout --kill-after=5 "$SALA_OP_EVENT_TIMEOUT" python3 "$c" event --kind fleet_op --verb "$verb" --machine "$machine" --sessions "$total" --result "$result" --text "$txt" 9>&- </dev/null 2>&1); rc=$?
    out=$(op_one_line "$out"); out=${out:0:300}
    if [ "$rc" = 0 ]; then op_log "op $id: reported to stackshot: fleet_op $verb on $machine, $total sessions, $result${out:+ ($out)}"
    elif [ "$rc" = 124 ] || [ "$rc" = 137 ]; then op_log "op $id: ⚠ the fleet_op event was not reported: stackshot's client did not answer within ${SALA_OP_EVENT_TIMEOUT} s (the operation is unaffected)"
    else op_log "op $id: ⚠ the fleet_op event was not reported (client exit $rc${out:+: $out}); the operation is unaffected"; fi
    return 0
}
# THE OP POST (what Slack gets when an operation ends; the owner reads it on a phone, so it reads at a glance). Built by op_post, sent by sala_post:
#   finished  ONE line: "✅ *retired <name>* · asked by <session> · log <path>"
#   stuck     "🚨 *provision on <box> is stuck*" (+ " (step <name>)" when the verb's output names the step that failed), ONE plain sentence of why
#             (the stuck helper's own one-line result, kept to its first sentence with exit codes, paths and backticks taken out; with no such line
#             a fixed sentence that says nothing retries it and a person finishes it), then "asked by <session> · log <path>"
#   many sessions (a recycle's set, revive/restore --only A --only B…, lane/model batches): the headline carries the count ("✅ *recycled 14 sessions*";
#             some failed or skipped: "🚨 *recycled 12 of 14 sessions*", ⚠️ for a finished one that skipped some), then ONLY those sessions, one short
#             line each (5 at most, then "and N more"), then the asked-by line.
#   lane fallback: one more line under the headline, "• reason: monthly usage cap; access returns <day>" (op_dormant_why), since the owner reads the post to learn why the lane is dormant and when it returns;
#             and the default lane's own line ("• default lane: <from> → <to>") right after it: it is no session, so the five-line cap never counts it and never cuts it.
# The headline is a verb phrase with its target, never the argv. The owner's words stay on the marker, in the operation's log and in the hearing
# session's own message (op_tell); the post carries none, nor an exit code or a raw command. `log` is where the operation's log can be read: with
# sala's web address set (op_web_link: SALA_OP_URL, else /op/<id> on the origin of SALA_SESSION_URL) a Slack link, `<URL|log>`, to sala-web's read-only page of that
# log (web/src/sala_web/oplog.py, behind the site's sign-in); with none set, or when sala-web would not find the log (its folder, the default config's
# SALA_LOG_DIR, is not the one the log is in, or the log is not a regular file), the path of the log file as text, `log ~/.claude/salamander-op-<id>.log`.
op_drop_ticks() {  # <text> → the text with every backtick-delimited span dropped whole: a run of N backticks opens, the next run of exactly N closes (an unpaired opener drops the rest of the text)
    LC_ALL=C awk '{
        s = $0; n = length(s); i = 1
        while (i <= n) {
            if (substr(s, i, 1) != "`") { j = i; while (j <= n && substr(s, j, 1) != "`") j++; printf "%s", substr(s, i, j - i); i = j; continue }
            for (j = i; j <= n && substr(s, j, 1) == "`"; j++) ; len = j - i; found = 0
            while (j <= n) {                                  # the next run of exactly len ticks closes; one pass, never back
                if (substr(s, j, 1) != "`") { j++; continue }
                for (k = j; k <= n && substr(s, k, 1) == "`"; k++) ;
                if (k - j == len) { found = 1; break }
                j = k
            }
            i = found ? k : n + 1
        }
        print ""
    }' <<< "$1"
}
op_paths_awk() { cat <<'AWK'
# One pass over one line; writes it with every path taken out, and stops after its first sentence. What goes: a quoted path (a backslash
# escapes the next character), a bare path at a word start ("/", "~/", "./", "../"), key=path and key:path (never key://: a URL stays),
# and a bracket pair that holds only a path (a quoted one included). A bracketed path ends at ITS OWN closing bracket; a closer that matches only the bracket
# around the path ends a bare path; a closer that a path character follows belongs to the path (/tmp/a]b); a mismatched one is a path
# character. A path takes its trailing . , ; : with it. Not caught, by design: a path with an unquoted space, a path that starts with
# anything else, a scheme://host/path.
function isopen(c)  { return c != "" && index("([{<", c) > 0 }
function isclose(c) { return c != "" && index(")]}>", c) > 0 }
function mate(o)    { return substr(")]}>", index("([{<", o), 1) }
function pstart(i,  c) {                       # length of the "/", "~/", "./" or "../" at i, else 0
  c = substr(s, i, 1)
  if (c == "/") return 1
  if (substr(s, i, 2) == "~/" || substr(s, i, 2) == "./") return 2
  if (substr(s, i, 3) == "../") return 3
  return 0
}
function keyrun(i,  j) {                       # length of "key=" or "key:" at i (key = letters, digits, _ . -), else 0
  j = i
  while (j <= n && index(KC, substr(s, j, 1)) > 0) j++
  if (j > i && (substr(s, j, 1) == "=" || substr(s, j, 1) == ":")) { SEP = substr(s, j, 1); return j - i + 1 }
  return 0
}
function ispath(v, sep) { return pstart(v) > 0 && !(sep == ":" && substr(s, v, 2) == "//") }   # key://host is a URL: stays
function quoted(i,  c, j, d) {                 # a quoted path at i: index of its closing quote, else 0
  c = substr(s, i, 1)
  if ((c != "\"" && c != "'") || pstart(i + 1) == 0 || NQ[c]) return 0
  for (j = i + 1; j <= n; j++) { d = substr(s, j, 1); if (d == "\\") { j++; continue } if (d == c) return j }
  NQ[c] = 1                                    # no closing quote from here on: a later one cannot find any either (keeps it linear)
  return 0
}
function pathend(j, ctx,  c, nx) {         # first index after the path starting at j; CLOSED=1 when it stopped at ctx's closer
  CLOSED = 0; lp = 0                           # LS: the brackets opened inside the path, lp their count (an array and a pointer: no copying of the rest per pop)
  for (; j <= n; j++) {
    c = substr(s, j, 1)
    if (c == " ") break
    if (c == "\\") { j++; continue }
    if (isopen(c)) { LS[++lp] = c; continue }
    if (!isclose(c)) continue
    if (lp > 0 && mate(LS[lp]) == c) { lp--; continue }
    if (ctx != "" && mate(ctx) == c) {
      nx = substr(s, j + 1, 1)
      if (nx == "" || nx == " " || index(",.;:!?", nx) > 0 || isopen(nx) || isclose(nx)) { CLOSED = 1; return j }
    }
  }
  return j
}
function emit(c) {
  printf "%s", c                               # written as it goes: building the line by concatenation copies it every time under mawk
  if (isopen(c)) ST[++sp] = c                  # ST: the brackets open around the text so far, sp their count
  else if (isclose(c) && sp > 0 && mate(ST[sp]) == c) sp--
}
BEGIN { KC = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" }
{
  s = $0; n = length(s); sp = 0; i = 1; split("", NQ)
  while (i <= n) {
    c = substr(s, i, 1); p = (i > 1) ? substr(s, i - 1, 1) : ""
    if ((e = quoted(i)) > 0) { i = e + 1; continue }
    if (isopen(c)) {                                       # a pair that holds only a path (or key=path) goes whole
      v = i + 1; k = keyrun(v); sep = SEP
      if ((e = quoted(v + k)) > 0 && substr(s, e + 1, 1) == mate(c)) { i = e + 2; continue }   # a quoted path (or key="path") alone in the pair
      if (k == 0 ? pstart(v) > 0 : ispath(v + k, sep)) {
        e = pathend(v + k, c)
        if (CLOSED) { i = e + 1; continue }
      }
    }
    if (i == 1 || p == " " || isopen(p) || p == "\"" || p == "'") {   # a word start: key=path, key:path, or a bare path
      k = keyrun(i); sep = SEP
      if (k > 0 && (e = quoted(i + k)) > 0) { i = e + 1; continue }
      v = i + (k > 0 ? k : 0)
      if (k > 0 ? ispath(v, sep) : pstart(v) > 0) {
        e = pathend(v, sp > 0 ? ST[sp] : "")
        if (index(".!?", substr(s, e - 1, 1)) > 0 && substr(s, e, 1) == " ") break   # the path's own dot ended the sentence
        i = e; continue
      }
    }
    emit(c); i++
    if (index(".!?", c) > 0 && substr(s, i, 1) == " ") break          # the first sentence only
  }
  print ""
}
AWK
}
op_drop_paths() {  # <text> → the text with every path taken out (the awk program above); bytes (LC_ALL=C): every character it reads is ASCII, and a byte lookup stays constant-time on a long line
    local prog o; prog=$(op_paths_awk) && [ -n "$prog" ] || return 1   # no program: awk "" exits 0 and prints nothing, which would pass for an empty answer
    o=$(LC_ALL=C awk "$prog" <<< "$1"; r=$?; printf x; exit "$r") || return 1   # a working pass always prints its line end, an empty answer included: nothing at all is a failed pass
    [ "${o: -2}" = $'\nx' ] || return 1; printf '%s\n' "${o%$'\nx'}"
}
# op_clip <text> <max> → the text, or, when it is longer than max characters, its words up to the last whole word that fits and an ellipsis: a cut never lands inside a word
# (a bare ${t:0:200} once ended a stuck alert in the middle of the owner's name, then the post added a full stop: "carry out Ho.")
_op_clip_probe() { local x=$'\xc3\xa9'; echo "${#x}"; }   # 1 when this shell counts characters (a UTF-8 locale), 2 when it counts bytes
op_clip() {
    local t=$1 n=$2 c LC_ALL=C.UTF-8   # characters, not bytes: a Korean sentence is never cut inside a character (systemd may start sala with LANG=C; the local setting makes the slicing character-wise on a box that has C.UTF-8)
    if [ "$(_op_clip_probe)" != 1 ]; then   # no UTF-8 locale here: slice bytes, then drop the half character the cut may have left at the end
        [ "${#t}" -le "$n" ] && { printf '%s' "$t"; return 0; }
        c=${t:0:n}; c=$(printf '%s' "$c" | iconv -f UTF-8 -t UTF-8 -c 2>/dev/null; printf x); c=${c%x}
        case "${t:${#c}:1}" in " ") ;; *) c=${c% *} ;; esac
        c=${c%"${c##*[![:space:],;:]}"}; [ -n "$c" ] || c=${t:0:n}
        printf '%s…' "$c"; return 0
    fi
    [ "${#t}" -le "$n" ] && { printf '%s' "$t"; return 0; }
    c=${t:0:n}; case "${t:n:1}" in " ") ;; *) c=${c% *} ;; esac
    c=${c%"${c##*[![:space:],;:]}"}; [ -n "$c" ] || c=${t:0:n}
    printf '%s…' "$c"
}
op_plain_fixed() { printf '%s\n' "the reason is not shown here: see the log"; }   # what op_plain answers when a step of it fails: never the text (it may hold a path or a command) and never nothing
op_plain() {  # <text> → one plain sentence: one line, its first sentence, no backtick span, no exit codes, no paths. A step that fails (awk or sed missing, say) gives op_plain_fixed instead
    local t; t=$(op_one_line "$*") || { op_plain_fixed; return 0; }
    # a link names a session or a page by its label: [label](address) and <address|label> become the label, a bare <address> goes (a cut would leave half a link in the post)
    t=$(sed -E -e 's/\[([^]]*)\]\([^)]*\)/\1/g' -e 's/<[^>|]*\|([^>]*)>/\1/g' -e 's/ ?<https?:[^>|]*>//g' <<< "$t") || { op_plain_fixed; return 0; }
    # a backtick span (a run of N ticks to the next run of N) is a command or a name: dropped whole (the ticks alone would leave the command in the text), then any stray tick
    t=$(op_drop_ticks "$t") || { op_plain_fixed; return 0; }; t=${t//\`/}
    # every path goes in ONE pass (op_paths_awk), a quoted one whole, spaces and dots inside it too
    t=$(op_drop_paths "$t") || { op_plain_fixed; return 0; }
    t=$(sed -E 's/([.!?])[[:space:]].*$/\1/' <<< "$t") || { op_plain_fixed; return 0; }   # the first sentence (a no-op after the pass)
    t=$(sed -E -e 's/ ?\((exit|exited|rc|status)[ =:]*[0-9]+\)//Ig' -e 's/,? ?(exit(ed)?( code| status)?|rc)[ =:]*[0-9]+//Ig' \
        -e 's/ +/ /g; s/^ //; s/ $//; s/ ([.,;:])/\1/g' <<< "$t") || { op_plain_fixed; return 0; }
    t=$(op_clip "$t" 300)
    printf '%s\n' "$t"
}
op_box() {  # <id> <verb> → the machine(s) a host-taking verb ran for: the one host named, "N machines", "every machine" (--fleet, or provision with none named) or this box
    local a=() s skip="" host="" nh=0 fleet=0
    mapfile -t a < <(op_vals "$1" arg)
    for s in ${a[@]+"${a[@]}"}; do
        if [ -n "$skip" ]; then skip=""; continue; fi
        case "$s" in --only) skip=1;; --fleet) fleet=1;; -*) ;; *) host=$s; nh=$((nh + 1));; esac
    done
    if [ "$fleet" = 1 ] || { [ "$nh" = 0 ] && [ "$2" = provision ]; }; then echo "every machine"
    elif [ "$nh" -gt 1 ]; then echo "$nh machines"
    elif [ "$nh" = 1 ]; then echo "$host"
    else echo "$_SALA_HN"; fi
}
op_step_of() {  # <id> → the first step a provision's output reports as failed ("❌ <step>: …"), or nothing
    local f; f=$(op_out "$1"); [ -f "$f" ] || return 0
    grep -o '❌ [A-Za-z0-9_-]*:' "$f" 2>/dev/null | head -1 | sed -E 's/^❌ //; s/:$//'
    return 0
}
op_set_short() {  # <set> → how many panes the set has not back: total - done, the closing post's numbers (the panes listed, when a count is unreadable)
    local t d; t=$(set_val "$1" total); d=$(set_val "$1" done)
    if [[ $t =~ ^[0-9]+$ && $d =~ ^[0-9]+$ ]] && [ "$t" -ge "$d" ]; then echo $((t - d)); else op_set_notback "$1" | grep -c .; fi
}
op_headline() {  # <id> <done|stuck> <sessions counted, 0 = none> <failed or skipped among them> <sessions, one per line> → OPE (emoji), OPH (the bold text)
    local id="$1" st="$2" tot="$3" nf="$4" ss="$5" verb a=() n=0 sub="" nof="" dt nt box name hn="$_SALA_HN" upd=""
    verb=$(op_val "$id" verb); mapfile -t a < <(op_vals "$id" arg)
    [ -n "$ss" ] && n=$(grep -c . <<< "$ss")
    if [ "$tot" -gt 1 ]; then
        if [ "$nf" -gt 0 ]; then sub="$((tot - nf)) of $tot sessions"; else sub="$tot sessions"; fi; nof=" of $tot sessions"
    elif [ "$n" = 1 ]; then sub=$ss; nof=" of $ss"
    else sub="the sessions"; fi
    box=$(op_box "$id" "$verb"); name=${a[0]:-}
    printf '%s\n' ${a[@]+"${a[@]}"} | grep -qxF -- --update && upd=1
    case "$verb" in
        recycle) dt="$([ -n "$upd" ] && echo "updated Claude and recycled" || echo recycled) $sub"; nt="$([ -n "$upd" ] && echo "update and recycle" || echo recycle) on $hn" ;;
        update) dt="updated Claude on $box"; nt="update on $box" ;;
        revive) dt="revived $sub"; nt="revive$nof" ;;
        restore) dt="restored $sub"; nt="restore$nof" ;;
        sleep) if [ "$name" = --project ]; then dt="put project ${a[1]:-} to sleep"; nt="sleep of project ${a[1]:-}"; else dt="put $sub to sleep"; nt="sleep$nof"; fi ;;
        wake) dt="woke $sub"; nt="wake$nof" ;;
        retire) [ "$name" = --id ] && name="session ${a[1]:-}"; dt="retired $name"; nt="retire of $name" ;;
        close-shell) dt="closed the shell $name"; nt="close of the shell $name" ;;
        retire-machine) dt="cleared the traces of the retired machine $name"; nt="clearing of the traces of the retired machine $name" ;;
        move) dt="moved $name"; nt="move of $name" ;;
        forget-row) dt="dropped the leftover row of $name"; nt="drop of the leftover row of $name" ;;
        rename) dt="renamed $name to ${a[1]:-}"; nt="rename of $name" ;;
        spawn) dt="spawned $name"; nt="spawn of $name" ;;
        reboot) dt="rebooted $box"; nt="reboot of $box" ;;
        poweroff) dt="powered off $box"; nt="power-off of $box" ;;
        provision) dt="provisioned $box"; nt="provision on $box" ;;
        lane)
            case "$name" in
                default) dt="set the default lane to ${a[1]:-}"; nt="default lane change to ${a[1]:-}" ;;
                fallback) dt="moved $sub off the dormant lane ${a[1]:-}"; nt="lane fallback from ${a[1]:-}" ;;
                *) [ "${a[1]:-}" = --all ] && [ "$nf" -eq 0 ] && { sub="every session"; nof=""; }   # "every session" only when nothing failed or was skipped: otherwise the count stays ("moved 2 of 3 sessions")
                   dt="moved $sub to $name"; nt="lane move to $name$nof" ;;
            esac ;;
        model)
            if [ "$name" = --clear ] || [ "${a[1]:-}" = --clear ]; then
                [ "${a[1]:-}" = --clear ] && { sub=$name; nof=" of $name"; }
                dt="cleared the model of $sub"; nt="model clear$nof"
            elif model_batch_shape "${a[@]}"; then dt="set $sub to $name"; nt="model change$nof"
            else dt="set $name to ${a[1]:-}"; nt="model change of $name"; fi ;;
        *) dt="finished $verb"; nt="$verb" ;;
    esac
    if [ "$st" = stuck ]; then
        OPE="🚨"; if [ "$nf" -gt 0 ] && [ "$tot" -gt 1 ]; then OPH=$dt; else OPH="$nt is stuck"; fi
    elif [ "$nf" -gt 0 ]; then OPE="⚠️"; if [ "$tot" -gt 1 ]; then OPH=$dt; else OPH="$nt is waiting"; fi   # one session, not back: never "revived <name>"
    else OPE="✅"; OPH=$dt; fi
}
op_dormant_why() {  # <id> → for a lane fallback, the one plain line that says why the lane is dormant ("reason: monthly usage cap; access returns Tue Dec 1st 09:00"; just "reason: no seat" when there is no regain day); nothing for any other operation
    local id="$1" a=() r l
    mapfile -t a < <(op_vals "$id" arg); [ "$(op_val "$id" verb)" = lane ] && [ "${a[0]:-}" = fallback ] || return 0
    r=$(op_val "$id" result | sed -n 's/.*is dormant (\(monthly usage cap\), \(access returns [^)]*\)).*/reason: \1; \2/p')   # the verb's own last line: the same data the old post carried
    if [ -z "$r" ]; then l=${a[1]:-}; [ -n "$l" ] && r=$(lane_state_field "$l" 3 2>/dev/null); r=$(op_plain "$r"); r=${r%.}; [ -z "$r" ] || r="reason: $r"; fi
    printf '%s\n' "$r"
}
OP_VM=()   # the linked VMs' lines for the post (op_finish fills it; a direct op_post has none)
op_post() {  # <id> <done|stuck> <sessions counted> <failed or skipped among them> <sessions, one per line> — the one post; OP_PF holds the failed or skipped sessions' lines (the cap counts only these), OP_PL the lines about no session
    local id="$1" st="$2" tot="$3" nf="$4" ss="$5" verb foot text step="" why x i=0 cap=5 logp rsn url cz
    verb=$(op_val "$id" verb); logp=$(op_oplog "$id"); logp=${logp/#"$HOME"/\~}; url=$(op_web_link "$id")
    op_headline "$id" "$st" "$tot" "$nf" "$ss"
    foot="asked by $(op_val "$id" from) · $([ -n "$url" ] && echo "<$url|log>" || echo "log $logp")"
    rsn=$(op_dormant_why "$id")
    if [ "$st" = done ] && [ ${#OP_PF[@]} = 0 ] && [ ${#OP_PL[@]} = 0 ] && [ -z "$rsn" ] && [ ${#OP_VM[@]} = 0 ]; then sala_post "$OPE *$OPH* · $foot"; return 0; fi
    [ "$st" = stuck ] && [ "$verb" = provision ] && step=$(op_step_of "$id")
    text="$OPE *$OPH*${step:+ (step $step)}"
    [ -z "$rsn" ] || text+=$'\n'"• $rsn"   # a lane fallback: why the lane is dormant and when it returns, one line under the headline
    if [ "$st" = stuck ] && [ ${#OP_PF[@]} = 0 ] && [ ${#OP_PL[@]} = 0 ]; then
        why=$(op_val "$id" stuckwhy); [ -n "$why" ] && why=$(op_plain "$why")
        if [ -z "$why" ] && op_retry_verb "$verb"; then   # THE RETRY: the cause, and whether sala tried again
            x=$(op_val "$id" attempts); cz=$(op_clip "$(op_plain "$(op_out_tail "$id" 1)")" 200); cz=${cz%.}
            if [ "${x:-0}" -gt 0 ]; then why="It did not finish after $((x + 1)) tries (${cz:-no output}), and sala has stopped retrying it: finish it by hand or ask again."
            else why="It did not finish (${cz:-no output}). A retry cannot fix that, so sala did not retry it: finish it by hand or ask again."; fi
        fi
        [ -n "$why" ] || why="It did not finish, and nothing retries it: finish it by hand or ask again."
        why="$(printf '%s' "${why:0:1}" | tr '[:lower:]' '[:upper:]')${why:1}"; case "$why" in *[.!?…]) ;; *) why+=".";; esac
        text+=$'\n'"$why"
        # who is fixing it: the session that asked is told (op_finish) and takes it up; an operation nobody asked (the watch's own) needs a person
        x=$(op_val "$id" from)
        case "$x" in ""|sala-watch|sala-op|stackshot-auto) text+=$'\n'"Nobody has been asked to fix it: it needs a person." ;; *) text+=$'\n'"$x asked for it and has been told, and will fix it or ask again." ;; esac
    fi
    for x in ${OP_PL[@]+"${OP_PL[@]}"}; do   # a line about no session (the default lane): its own line under the headline, outside the cap
        x=$(op_plain "$x"); text+=$'\n'"• $(op_clip "$x" 160)"
    done
    for x in ${OP_PF[@]+"${OP_PF[@]}"}; do
        i=$((i + 1)); [ "$i" -le "$cap" ] || break
        x=$(op_plain "${x/FAILED:/failed:}"); text+=$'\n'"• $(op_clip "$x" 160)"
    done
    [ ${#OP_PF[@]} -gt "$cap" ] && text+=$'\n'"and $(( ${#OP_PF[@]} - cap )) more"
    for x in ${OP_VM[@]+"${OP_VM[@]}"}; do foot+=$'\n'"• $(op_clip "$x" 240)"; done   # every one of them: no cap
    sala_post "$text"$'\n'"$foot"
}
op_lists_drop() { local f; for f in "$SALA_OP_DIR/$1.lists"/*; do [ ! -e "$f" ] || rm -f -- "$f"; done; rmdir -- "$SALA_OP_DIR/$1.lists" 2>/dev/null; return 0; }   # <id> → the plan's connector lists go
op_finish() {  # <id> done|stuck <result> — the record, one post, the hearing session's line, the archive
    local id="$1" st="$2" res="$3" line from words nowords when x asked verb args=() ss="" n=0 nf=0 cnt="" fb=() ot=() y s set ptot=0 pnf=0
    [ -f "$(op_file "$id")" ] || return 0
    line=$(op_line "$id"); from=$(op_val "$id" from); words=$(op_val "$id" words); nowords=$(op_val "$id" nowords); when=$(local_human "$(op_val "$id" time)")
    res=$(op_one_line "$res")
    OP_VM=()   # the linked VMs' lines for the post: those that did not queue the recycle
    local vml vmall="" own=$res   # own: this machine's result, without a VM's text
    while IFS= read -r vml; do
        [ -n "$vml" ] || continue; vmall+="${vmall:+; }$vml"
        case "$vml" in *": queued (op "*|"none listed"*) ;; *) OP_VM+=("$vml") ;; esac
    done < <(op_vm_lines "$id")
    [ -z "$vmall" ] || res="$res; linked VMs: $vmall"
    op_put "$id" state "$st"; op_put "$id" result "$res"; op_put "$id" ended "$(date +%s)"
    op_lists_drop "$id"
    [ "$st" != stuck ] || op_auto_release "$id"   # every stuck end (op_stuck's shape, conflict, reboot and lock cases too) gives an auto spawn's place back
    op_say "$id" "$st — $res"; op_log "op $id $st: $line — $res"
    verb=$(op_val "$id" verb); mapfile -t args < <(op_vals "$id" arg)
    ss=$(op_sessions_of "$verb" ${args[@]+"${args[@]}"})
    if [ "$verb" = lane ] && [ "${args[0]:-}" = fallback ]; then   # who moved is read at run time: the sessions are its RESULT lines' (not "default lane")
        ss=$(op_vals "$id" detail | sed -n 's/^\([^ :][^ :]*\): .*/\1/p')
    fi
    [ -n "$ss" ] && n=$(grep -c . <<< "$ss")
    local nl=$'\n' dl=""; OP_PF=(); OP_PL=()   # OP_PF: the failed or skipped sessions' lines for the post (op_post, five at most); OP_PL: the lines about no session (the lane fallback's default lane), never counted and never cut
    if [ "$n" -gt 1 ]; then
        # many sessions: the failed and skipped ones named with their reason, the rest counted (THE MANY-SESSION POST, above)
        while IFS= read -r y; do
            [ -n "$y" ] || continue; s=${y%%: *}
            if grep -qxF -- "$s" <<< "$ss"; then
                case "${y#*: }" in FAILED*|*"(NOT moved"*|*skipped*|"stays on "*) fb+=("$y");; esac
            else ot+=("$y"); fi   # a line about no session (the lane fallback's default lane): kept as it was
        done < <(op_vals "$id" detail)
        set=$(op_val "$id" set)
        if { [ "$st" = stuck ] || [ -n "$(op_val "$id" later)" ]; } && set_has "$set"; then   # a relaunch's set: the panes it has not back (op_set_notback)
            while IFS= read -r y; do
                [ -n "$y" ] || continue; s="${y%%[: ]*}"
                grep -qxF -- "$s" <<< "$ss" || continue
                printf '%s\n' ${fb[@]+"${fb[@]}"} | grep -q "^$s[: ]" || fb+=("$y")
            done < <(op_set_lines "$set")
        fi
        nf=${#fb[@]}
        line=$(op_short_argv "$ss" "$verb" ${args[@]+"${args[@]}"})
        if [ "$nf" -gt 0 ]; then cnt="$((n - nf))/$n succeeded"
        elif [ "$st" = done ]; then cnt=$(plural "$n" session)
        else cnt="$(plural "$n" session), none confirmed"; fi
        ptot=$n; pnf=$nf; OP_PF=(${fb[@]+"${fb[@]}"}); OP_PL=(${ot[@]+"${ot[@]}"})
        for y in ${fb[@]+"${fb[@]}"} ${ot[@]+"${ot[@]}"}; do dl+="$nl  - $y"; done
    else
        while IFS= read -r y; do [ -n "$y" ] && { dl+="$nl  - $y"; }; done < <(op_vals "$id" detail)   # a many-session operation's line per session (op_run)
        if [ "$verb" = lane ] && [ "${args[0]:-}" = fallback ]; then   # the default lane's line (a line about no session) reaches the post for none or one session too
            while IFS= read -r y; do
                [ -n "$y" ] || continue; s=${y%%: *}; grep -qxF -- "$s" <<< "$ss" || OP_PL+=("$y")
            done < <(op_vals "$id" detail)
        fi
        set=$(op_val "$id" set)
        case "$verb" in recycle|revive|restore|wake|lane) if set_has "$set"; then   # a relaunch's set (a lane --all's too) counts the sessions in the post's headline (the hearing session's line stays as it was)
            ptot=$(set_val "$set" total); [[ $ptot =~ ^[0-9]+$ ]] || ptot=0
            if [ "$st" = stuck ] || [ -n "$(op_val "$id" later)" ]; then
                while IFS= read -r y; do [ -n "$y" ] && OP_PF+=("$y"); done < <(op_set_lines "$set")
                pnf=$(op_set_short "$set")
                [ -z "$(op_val "$id" later)" ] || nf=$pnf   # the end event counts them for a named session too
            fi
        fi ;; esac
    fi
    # THE PAUSE (common.sh): a session whose busy turn the relaunch paused (one Escape; a note tells it what it was doing) is named in the
    # post and in the hearing session's line, a line of its own each, outside the cap and never counted as a failure
    if [ -n "${set:-}" ] && set_has "$set"; then
        while IFS= read -r y; do [ -n "$y" ] || continue; OP_PL+=("$y"); dl+="$nl  - $y"; done < <(set_vals "$set" paused)
    fi
    [ "$ptot" -ge "$pnf" ] || ptot=$pnf
    if [ "$st" = stuck ] && [ -n "$(op_val "$id" autoretire)" ]; then op_auto_stuck "$id" "$res"
    else op_post "$id" "$st" "$ptot" "$pnf" "$ss"; fi   # the one post (THE OP POST, above)
    op_event "$id" "$st" "$n" "$nf" "$line" "$own"   # stackshot hears the end too (THE OP-END EVENT, above); never changes the outcome
    if [ -n "$nowords" ]; then asked="Queued by $from at $when with no words ($nowords): $(case "$verb" in revive) echo "the session revived the sessions named, for the reason in the note";; restore) echo "the session restored the sessions named, for the reason in the note";; sleep) echo "the session put the sessions named to sleep, for the reason in the note";; wake) echo "the session woke the sessions named, for the reason in the note";; *) if [ "$(op_val "$id" shell)" = 1 ]; then echo "a builder machine's shell ended a throwaway (the rule is in the note)"; else echo "the session ended a throwaway (the rule is in the note)"; fi;; esac)."
    else asked="Words from ${SALA_OWNER_NAME} (quoted by $from; queued at $when): \"$words\"."; fi
    if [ "$st" = stuck ] && [ -n "$(op_val "$id" autoretire)" ]; then op_log "no reply sent: $id is a stuck auto retire (no session asked for it); no Slack post was made"; op_archive "$id"; op_kick_end; return 0; fi
    if [ "$from" = sala-watch ]; then op_log "no reply sent: $id was queued by the watch itself (no session waits on it); the Slack post stands"; op_archive "$id"; op_kick_end; return 0; fi
    # an asker that slept (a sleep asked in the owner's words, THE ASKED SLEEP): the line would be handed to a session that is not there, or reach its front agent as a message about a sleep, and a message line wakes a sleeper
    if [ "$verb" = sleep ] && is_sleeping "$from"; then op_log "no reply sent: $from went to sleep with op $id; the Slack post stands"; op_archive "$id"; op_kick_end; return 0; fi
    op_tell "$from" "[sala op $id] salamander $line — $st${cnt:+ ($cnt)}: $own.${dl:+$dl$nl}$asked${vmall:+ Linked VMs: $vmall.} (Automatic salamander message from the operation queue; the result is also posted: $(sala_post_destination); nothing to reply to.)"
    op_archive "$id"
    op_kick_end   # the marker is archived: the next queued operation need not wait for the timer's tick
}
