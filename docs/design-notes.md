# Design notes

The failure modes that shaped sala, and what each design choice answers.

- **The operation queue is the one driver.** No session is kept, healed or bridged as a special one: the watch revives any
  pane whose claude died, and the post-boot report goes to Slack. A `SALA_MASTER` line left in an old config is ignored; the
  watch draws one notice per value for it. Nothing hands work to a session through a verb of its own: every fleet operation is
  queued with `sala op`.
- **`/feedback` is opened only when a draft is queued.** The CLI keeps drafts as files (`~/.claude/feedback/drafts/*.json`,
  `status: queued`); the drain checks the disk first, so a recycle leaves no `/feedback` turn in the panes that had nothing
  to send. `/exit` itself is unavoidable: it is the only clean shutdown.
- **Snapshots are event-driven, not periodic.** tmux-continuum's autosave rides the status-line refresh, which
  only ticks while a tmux client is attached; on a box driven through Remote Control it silently stops, and a
  reboot restores a days-old layout with every newer pane missing. `snapshot` (tmux hooks + the Claude Code
  SessionStart hook; `spawn` saves on its own) lands every change within seconds; keep a timer only as a net.
- **Resume by UUID, never `--continue`.** Panes share a cwd; "most recent conversation here" is ambiguous.
  Pane → conversation is resolved in order: live registry (`~/.claude/sessions/<pid>.json`) → the pane map
  (the ledger below) → pane title grep as a last resort.
- **The pane map is a ledger.** `~/.local/state/salamander/pane-map.tsv` (`tmux_session \t uuid \t name \t cwd`;
  `SALA_SIDECAR`) is sala's record of which conversation lives in which tmux session, and the only thing a reboot can
  resume dead panes from. It lived in tmux-resurrect's directory as `claude-pane-map.tsv`, with three columns, in
  older versions; the first `sala` after that moves it (log and `map-history/` with it), leaves a symlink at the old path
  and fills in the cwd column from the live registry, `$HOME` where nothing is live. Older
  versions rebuilt it on every save from what was alive, so the first save after a boot that brought back only part of the
  sessions dropped the other rows for good. Now only honored paths change it: `spawn`, `unpark` and `adopt` **add**; `rename` **renames**; `retire`, `close-shell` and `forget-row` are the only paths that **drop** a row.
  Absence never removes one: a crash, a force-quit, a dead claude or a missing tmux session leaves the row in place.
  The one change an observation may make is the **follow**: the live claude in a mapped session reports a different
  conversation than its row (a `/clear`, a hand `--resume`), and the row follows — `revive --save-map`, wired to
  resurrect's post-save hook, does only that. A row's folder moves with a session only on a caller's word, `revive --only NAME --cwd DIR` (and `wake`),
  or by a back agent's role (`SALA_BACK_CWD`, [session-registry.md](session-registry.md)): the relaunch runs in that folder and writes it as a
  follow once the claude is up; no other relaunch writes a folder. The folder is picked from the role at relaunch time, not moved by the retag: a
  plain relaunch types the resume line in the pane's own folder and never reads the row's, so a rewritten row would change nothing there. Reading the folder from the pane at
  relaunch was rejected: after a reboot, tmux restore creates each pane in the folder it saved, or in `$HOME` when that one is gone, and a saved folder
  may be a worktree that is removed later, so the boot's plain `revive` would write a passing folder over a good row. Every write goes through one function (`ledger_write`): a lock, a temp
  file next to the map, no empty map over a non-empty one, the previous map in `map-history/`, and one line per change
  in the ledger log (`pane-map.log` beside it: time, op, session, old → new, caller). A live session the map does not know
  is reported by `watch`, once, never added silently.
- **Sessions have an id of their own (phase 1).** A name changes and a conversation changes (`/clear`), so `sessions.json`
  (beside the pane map, [docs/session-registry.md](session-registry.md)) gives each session a uuid4 that outlives both:
  name, aliases, lane, model, project, role and a list of the conversations it has had. `ledger_write` writes it after its own
  pane-map write has succeeded, under the same lock, and a failure there is a log line, never a failed map write; the pane map stays
  the authority; the heartbeat publishes a copy for stackshot and `sala sessions resolve` looks a row up (phase 3). Revert: `SALA_SESSIONS=off` or delete the file.
- **A recycle or reboot freezes the map.** The recycle driver (before its sweep) and `sala reboot` (at the pause step)
  write a frozen copy of the map next to it, with the owner pid, boot id, reason and time: the roster that run must
  bring back. While it stands, `spawn`, `rename`, `retire`, `close-shell`, `forget-row`, `unpark` and `adopt` refuse up front, and a follow observed
  meanwhile waits and is applied at the unfreeze — the end of the recycle driver (after its self-worker), the reboot's
  boot half, a dry run's end or a halt. A stale freeze (owner dead on this boot, a recycle's from an earlier boot, or
  older than 3 h) is cleared by `watch`, with a report.
- **Compare and restore.** At the end of a recycle sweep, and in the reboot's boot half after resurrect's restore and
  revive, the frozen roster is held against tmux: every session of it that is gone is recreated in its directory (a back agent's: `SALA_BACK_CWD`, when set to one) and
  resumed by uuid (`restore` under the hood; a conversation live anywhere is never resumed twice), and one post says
  "Recycle/Reboot: N sessions recreated", or 🚨 for any that could not be. A session that exists but runs no claude is
  revive's business as before. After a boot that was not a clean `sala reboot`, the post-boot report names the rows
  with no tmux session and `sala restore --missing` brings them back.
- **Dedupe guard.** A conversation live anywhere is never resumed a second time — two writers on one transcript
  corrupt it. Remote-Control-served sessions are the trap: they write no reconnection record, so a plain
  `--resume` of one silently forks a twin. `spawn --fork` copies the history into a new transcript instead.
- **Idle guard.** `/exit` is typed only when the registry says idle for ≥10 s and the session has nothing in flight —
  a `run_in_background` job, a Monitor or a background subagent leaves the main loop idle while work is in flight. What is in
  flight comes from the session's own Stop hook record (`hook stop`: the CLI's `background_tasks` at the end of its last turn),
  trusted only while the registry has not flipped since; it is exact where the two older checks guess (a long-lived child reads
  busy for ever, a job quiet for 2 min reads idle). Without a record for the current idle stretch (hook not registered, a turn
  interrupted since) those checks stand in: no child process, no task/subagent output written in the last 2 min. A job started
  with `setsid nohup` is seen by neither. A running subagent is read from its own transcript (`subagents/agent-<id>.jsonl` and the `.meta.json` that says `"finished"` once it ends), the same definition the in-session mod's turn list uses, because it is no child process and may write nothing for many minutes. A ready marker (`ready`) waives all of it except a running subagent, which the ready path does not waive (`docs/recycle.md`, *When the pause stops a subagent*): the session's own word covers shells and tasks. It does not waive the registry's own state: a ready pane whose turn is over but whose registry state is `shell` (background Bash loops still run) is not relaunched, it is deferred (*recycle*, above). A turn that
  starts after these checks (a message arriving) is caught by the mod, which refuses the exit while a turn runs: an /exit
  run mid-turn reaches the model as a queued prompt instead of closing the session. The pane is retried like any busy one.
  One task never counts: an artifact watch, the one Claude Code arms by itself when a session publishes an artifact
  ("live updates for artifact <url> (auto-armed on publish)") or one armed on request, whatever label the CLI gives it
  (2.1.296: auto-armed on publish, attached via /artifacts, watch requested, resume requested, re-armed on session resume,
  presence while editing via MCP, watch requested; auto-replies since stopped); neither the record nor the mod's exit check
  counts it. The relaunch leaves it as it is: `claude --resume` arms it again (labelled "re-armed on session resume" from
  then on), while a watch the session itself stopped comes back only on the owner's own message, so sala never asks a session
  to stop or re-arm one.
- **Effort re-pass.** `claude --resume` restores the model but not the effort; it is read off the transcript's
  last assistant turn and passed as `--effort`. A format change degrades to "no --effort", never to a failed resume.
- **Full resume.** An interactive `claude --resume` of an old, long conversation can stop on a menu (resume from a summary,
  resume the full session, or don't ask again) and wait for an answer nobody is there to give. Every resume line sala types
  (`resume_cmd` and `spawn --fork`) sets `CLAUDE_CODE_RESUME_TOKEN_THRESHOLD=999999999` (`resume_env_prefix` in
  `lib/common.sh`), so the menu never shows and the conversation resumes in full. Full, not the summary: nothing is lost
  that way, while a summary silently drops detail from a long-running session. The variable is not in Claude Code's docs
  (read from the CLI, probed on 2.1.341), and no user config file is edited. The CLI's other dialog, "Resume this
  conversation?", shown when resuming would use a large share (5% or more on 2.1.341) of the plan's 5-hour limit, has no
  such variable: only the user config key `resumeReturnDismissed` turns it off. So the relaunch answers it from the
  screen: `resume_wait`, which every relaunch goes through, watches the claude it has just resumed for
  `SALA_RESUME_DIALOG_WAIT` seconds (10; the dialog came half a second after the process registered), presses Enter only
  when the screen is that dialog with the cursor on "Resume", and writes a line to `salamander-revive.log`. Any other
  screen, a reworded dialog included, gets no key, and no pane sala did not just resume is looked at. A claude slower to
  register than `SALA_RESUME_WAIT` is not watched either; its dialog waits for a person.
  `claude -p --resume` asks nothing.
  A third startup question, "Try the new fullscreen renderer?", is asked when a session would start in the classic renderer
  with no `tui` setting saved (2.1.341), and a claude held by it never registers. Nothing documented marks it answered
  without choosing a renderer (`CLAUDE_CODE_NO_FLICKER` and the `tui` setting pick one, which would switch a session that
  would have started in the other), so it is answered from the screen too, with the choice that keeps the renderer, "Not
  now": `renderer_question_key` reads the title, a "Not now" row and the select's footer, and the key is that row's number
  (Enter when the cursor is already on it). `resume_wait` looks for it on every poll of a claude that has not registered, and
  `resume_dialog_answer` for the 3 seconds after the resume dialog. Each question gets at most two keys, the second only if
  it is still showing 3 seconds (`SALA_STARTUP_ANSWER_WAIT`) after the first, so a slow repaint never sends a key to the next
  screen, which would be the switch. A pane in copy mode is taken out of it first. A screen that is not exactly the question
  gets no key. The layout of the question was not seen on a screen (only its title and the "Not now" choice are known), so
  a layout the matcher misses is left for a person, as before. The sdk lane's pane line has no such watch.
  The CLI also draws "Teach auto mode about your environment?" over an idle session, with the input box left under it, and the
  relaunch read it as a prompt and refused. The self-worker, `close_pane` and `sleep` call `auto_mode_question_clear` before the
  feedback step and their prompt check: only for an idle claude with an empty box, it sends "Not now"
  (`auto_mode_question_key`; the window is told from a quote of it by the frame's rule at column 0, as wide as the box's). It
  sends one key, never a second, which would be typed into the box, and it does not log "answered" when the box holds text
  after the key. Claude Code's box for a command auto mode refused can stand between the window and the input box: the reader
  steps over it, only in its exact shape, and sends it no key, so the command stays unapproved. While the window still shows, `send_feedback_drafts` does not start the drain, whose Enter could pick "Yes".
  `sleep` still refuses a window that was already up, as `sleep_ready` reads it as a dialog first, and `retire` and `reboot`
  do not answer it.
  A pane sala did not just resume (a claude slower to register than `SALA_RESUME_WAIT`, or a resume typed by hand) is covered by the stuck
  watch instead: `sq_heal` (`lib/stuck.sh`) answers the "This session is Nh old and N k tokens" menu with the row "Resume full session as-is"
  (Enter when the cursor is on it, else its number) and the "Select model" picker with Esc, only when the screen is exactly that dialog
  and, for the picker, no `sala op model` for the session is pending (a marker under `ops/`, or the recycle lock held), with at most two keys,
  and logs one line naming the dialog and the pane. The folder-trust dialog is not answered by the watch: sala does not make the folder it asks about. With `SALA_CHOICE_BOARD` on, the owner answers it with a board button (Trust this folder, Do not trust), by the same strict screen rules as the permission buttons.
- **Permission-mode re-pass.** `claude --resume` restores the permission mode its transcript recorded, not the
  settings' `permissions.defaultMode`. Every relaunch (recycle, revive, unpark, restore, the retry workers, and `spawn --fork`) passes that
  `defaultMode` as `--permission-mode` (`permission_mode_args` in `lib/common.sh`, appended by `resume_cmd`); read from the lane's
  config directory (subscription-2) or `$CLAUDE_CONFIG_DIR`, else `~/.claude/settings.json`. Unset, a missing or unparseable file, or a value
  `claude --permission-mode` does not take: no flag, as before (an unknown value is said on stderr). `claude -p` question resumes
  (`lib/question.sh`) choose their own mode and are left alone; the sdk lane's pane program is not a `claude` line.
- **No terminal-only prompts.** Nobody is watching a headless pane. Keys typed into a pane showing a modal
  (feedback-draft review, survey, permission dialog) are queued and fire when it clears — a queued `/exit`
  with no resume behind it. So drafts are sent at turn end by two hooks (`feedback mark`/`stop`) driving the `/feedback` panel
  with the transcript off; `recycle` drains any leftover before `/exit`. A draft it cannot send stays queued on disk and
  holds nothing up: the exit's drafts gate is passed with Enter (the list; sends nothing) then Esc (Esc at the gate itself
  would delete the drafts). `recycle` skips a pane still showing a prompt, and
  keeps waiting for its own pane's `/exit` rather than abandoning it. Keep `feedbackDrafts: quiet` and
  `feedbackSurveyRate: 0` in settings (`install.sh` checks both, and the hooks).
- **copy-mode swallows `send-keys`.** Every keystroke into a pane is preceded by leaving copy/view mode; text
  and Enter are separate sends.
- **Every message sala types is marked.** A message typed into a composer (spawn's orientation line for a mandate file, a text mandate) goes in as
  `<!-- sala --> …`, the marker at the start of the message's one line (a newline typed into the composer would submit):
  the CLI records a typed message with the same origin as the owner's own typing, and stackshot's quote-origin check refuses
  a quote attributed to the owner from a message that carries the marker (Mon Oct 12th 2026). Slash commands are typed bare (a
  marker would break them). A note or a cue arrives over the session socket and is recorded as a peer message, the hook's
  relaunch line as hook context: neither reads as the owner's.
- **Least-recently-active first.** `revive` orders panes by transcript mtime so the session you are most likely
  to return to is disturbed last. A recycle checks and closes panes in parallel but types the resumes in that order, a fixed gap apart: claude.ai sorts
  sessions by last event and a resume is one, so the list comes back stacked as it was.
- **The terminal view should never be a person's task.** A permission dialog is a yes or no about one command, and the owner should be able to
  answer it where the rest of the owner's work already is, the board, not by finding the pane and typing a digit. With `SALA_CHOICE_BOARD` on, a
  permission dialog on a pane nobody is at becomes a board item with Allow once and Deny, the command and the file it touches in its text and
  its secrets masked. The standing grant ("don't ask again") is never a button: it changes what a session may do from now on, which a tap on a
  phone should not decide. A dialog that touches a protected place (the surfaces the permission hook never approves: hooks, key and env files)
  takes a second, deliberate tap, because the item is read quickly and a slip there is the costly one. Off by default, so nothing changes
  until it is switched on (docs/stuck-question-recovery.md, *A permission dialog answered from the board*).
