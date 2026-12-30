# A question nobody answers: the instant alert and the parked background run

Two ways a session ends up waiting on a question that only
a person can answer, and what sala does about each:

| case | what already existed | what this adds |
|---|---|---|
| an interactive pane stops on a dialog (a permission prompt, AskUserQuestion's menu) | the watch posts to Slack once the dialog has been up for 90 s (`stuck_tick`) | **D**: Claude Code's Notification hook alerts at once, about 6 s after the dialog shows, through the same post path and state, so the 90 s post does not repeat it |
| a background `claude -p` run asks a question (AskUserQuestion) | nothing: the run is not offered the tool, or hangs, or guesses | **C**: the run parks, the question is filed, and the run resumes with the owner's answer when it arrives; nothing is granted before |

## Step 1: what was checked, and how

Claude Code 2.1.307, haiku. The interactive probe ran only in a private tmux server
(`tmux -L sala-probe-ss1 -f /dev/null`, killed afterwards) in a scratch project directory whose `.claude/settings.json` hooks
appended their stdin to a file. The headless probe used `claude -p --setting-sources project` in the same directory. Each cost
a fraction of a cent. The end-to-end runs of the finished scripts used the installed CLI the same way.

**Verified on the CLI**

| # | finding |
|---|---|
| 1 | Interactive AskUserQuestion fires three hooks, in this order: `PreToolUse` (tool_name `AskUserQuestion`, `tool_input.questions`, `tool_use_id`), `PermissionRequest` at once (tool_name and tool_input again, plus `permission_mode`), and `Notification` about 6 s later with no keystroke. This holds in auto mode too: the question still prompts. |
| 2 | The Notification payload is `{session_id, transcript_path, cwd, hook_event_name: "Notification", message: "Claude needs your permission", notification_type: "permission_prompt"}`. It names no tool and carries no question text. A plain Bash permission dialog (manual mode) fires `PermissionRequest` (with the command and `permission_suggestions`) and then the same `permission_prompt` Notification. So the text of the question has to come from the pane, which is what `sq_read` already does. |
| 3 | `claude -p` is **not offered AskUserQuestion** unless the run has a permission host. With no host, even `--tools default,AskUserQuestion`, the model answers that the tool is not available. With `--mcp-config <a stub MCP server> --permission-prompt-tool mcp__<server>__<tool>` the tool is offered. (Doc: "offers them only when the run has a permission host to receive the prompt".) |
| 4 | A PreToolUse hook returning `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "defer"}}` ends the turn: exit 0, `terminal_reason: "tool_deferred"` and `deferred_tool_use: {id, name, input}` in the JSON result. The host is never consulted. **The result has no `stop_reason` key**, so keying on it would make `qs_report` print "the run failed:" and exit 1 for a question that was parked and filed. `qpy result` calls a run parked when the result carries `deferred_tool_use` and the hook has recorded that call for that session, whichever reason key is present (a key that names another ending, or a deferral with no record, is not parked). The fake in `tests/fake-claude-p.py` emits this shape by default and the old one with `FAKE_SHAPE=legacy`. |
| 5 | `claude -p --resume <session_id>` with **empty stdin** and the hook returning `allow` with `updatedInput: {questions, answers: {"<question text>": "<option label>"}}` runs the call: the model's next turn said it had been told "Blue". The resume needs the same permission host. |
| 6 | The finished scripts, end to end on the CLI: D alerted from a Notification (the pane's question read, once) and C parked, refused no answer and a wrong answer without starting claude, then resumed with `--answer 2` and the model reported "Blue was picked." |

**Documentation only (not run here)**: `defer` works only when the turn makes a single tool call (with several it is ignored and
the call goes through the normal permission flow, where the stub host denies it); a resume with no answer ready may defer again;
`tool_deferred_unavailable` when the deferred tool is gone; `idle_prompt` and the elicitation types as Notification matchers;
a Notification hook cannot block; `PermissionRequest` can only allow or deny, never defer; deferred sessions stay on disk until
the 30-day `cleanupPeriodDays` sweep.

**Found while building** (both fixed in `lib/stuck.sh`, which the watch shares): on a fresh pane the dialog sits in the upper half
of the screen with blank rows under it, so the watch's `tail -30` of the capture missed it; it now takes the last 30 lines up to
the last non-blank one. AskUserQuestion puts one blank row between its question and its options, which cut the summary down to
"❯ 1. Red"; the walk up from the options now crosses one blank row.

## D: the instant alert

`salamander hook notify` (lib/hook.sh), a Notification hook. For `permission_prompt`, `elicitation_dialog` and
`elicitation_url_dialog` (`SALA_STUCK_INSTANT_TYPES`) in a pane under tmux, it reads the pane's dialog exactly as the watch
does and posts at once.

- **Post path:** `sq_send`, the watch's own: `SALA_NOTIFY_CMD`, else `SALA_WATCH_NOTIFY_CMD`. It posts only for a pane on
  the fleet's tmux server (`on_fleet_server`): from any other server (a test probe's private one) it sends nothing, writes one
  log line naming the socket seen and the headline, and returns 0 so nobody retries; `sq_row_open` and `sq_board_step` skip
  there too, so no board row or item is opened either. The wording is the watch's
  (`sq_compose`), so one question reads the same whichever sent it; the question text is built once, in `sq_read`, which drops
  border lines (only box-drawing characters, dashes, `=`, `_`, `·` and spaces, as in "╌╌╌╌" or "- - - -") before the
  200-character cut, so neither post starts with the prompt box's border. A permission dialog's question is its last
  "Do you want to ..." line: a long command that fills the 14-line window quotes that question alone, never a script line
  that happens to end in "?"; a dialog that fits keeps its lines from the title to the question.
- **No duplicate:** it writes the watch's keys in `stuck.state` (`hash`, `since`, `posted`, `tries`, and its own `instant`),
  under the watch's lock. The watch's later tick finds the question posted. If the watch posted first, the hook finds
  `posted` and does nothing. Once per question either way.
- **A screen the watch cannot read** (a dialog `SALA_PROMPT_RE` does not know, an elicitation form) is still alerted, on the
  notification's own words, under a hash of its own.
- **Choice windows without permission wording** (the `/model`, `/theme`, `/resume` and `/config` pickers, a trust or login window)
  read as a prompt too: a focus row on any number (`❯ 4.`, not only `❯ 1.`) is in `SALA_PROMPT_RE`, and their footer
  (`SALA_CHOICE_FOOTER_RE`: `Esc to cancel`, `Esc to close`, `Esc to go back`, `Enter to select`, and the lower-case `esc to cancel`
  and `enter to continue` of 2.1.358's folder-trust and theme questions) counts only in the last two
  non-blank lines of the pane, so a footer quoted higher up the conversation, with the prompt box below it, is no window. `pane_prompt`
  and `sq_read` share both. The Notification hook sends no such type for a picker, so the watch's tick posts it.
- **A failed post** leaves `posted` empty and `tries` at 1, so the watch's retry sends it at its next tick.
- **The Your move row**: wherever a notice is posted, the instant alert's or the watch's 90 s post, sala also runs (unless the window
  gets a choice item instead: *One window, one item* below)
  stackshot's `client.py post terminal-prompt open --session <name> --question=<the post's summary, one line, 200 characters
  at most> --sender sala-stuck` (`sq_row_open`), which opens a "Your move" row for the owner (a second open for the same session
  updates the question), and records `row=1` (with `pane`, `sess` and `board`) in `stuck.state`. For a session the roster puts on a board
  other than the default one (`lib/roster.py board-of`), `open` and `clear` carry `--board <name>`: the server refuses a row for another
  board's session. It runs after the post, under
  `timeout` (`SALA_STUCK_ROW_TIMEOUT`, 10 s), with stdin from `/dev/null` and its answer in the sala log, never in the notice;
  a failure (the client's refusal in full, its own lines first, up to 4,000 characters), or a stackshot that does not have the call yet, is logged and changes nothing about the post, its retry or its
  dedup (the row is not retried for the same question). `... terminal-prompt clear --session <name> --sender sala-stuck` closes
  it (`sq_settle`) at the earliest of: the watch tick that finds the question gone (or the session gone), and a PostToolUse or
  Stop hook run in that pane (`hook.sh` `_row_check`, only when `stuck.state` holds a `pane=` line for it; the hook clears in
  the background, and only if the pane shows no question, so another tool finishing under a still-open dialog leaves the row).
  A refused clear keeps `row` (2 to 4 counts the failures) for the next tick, four tries at most. The Slack post is unchanged.
- Never blocks or fails a turn: exit 0 always, 15 s bound on the post (`SALA_STUCK_INSTANT_TIMEOUT`), nothing on stdout (but
  `--dry-run`, which prints the post and writes nothing). `SALA_STUCK_INSTANT=off` or `SALA_STUCK_POST=off` turns it off.

## The board message: a machine whose post reaches nobody

A VM holds no Slack key, and a session's lead may run on another machine: the post is then refused or never configured, and
the overdue-promise alert finds no inbox (exit 5). `SALA_ALERT_MESSAGE_TO` names who gets a stackshot board message
instead (`client.py message`, this machine's own credential; a name that is the session concerned is skipped).

- **Whom to name:** the project's lead by session name, or a `projects/<slug>` page key. Never a front agent: a message to
  one is rerouted or held, yet the send exits 0. The board key of a member who is not an admin is refused and will never
  deliver.
- **A question:** `[sala watch] <session> has waited <N> min at a question in its terminal`, then the session's link on the
  next line. No text from the pane goes into it: the masking cannot be trusted to clean a command for a reader elsewhere.
  Once per question, after `SALA_ALERT_MESSAGE_AFTER` seconds (300), whatever became of the post. No key is pressed.
  `SALA_STUCK_POST=off` turns the whole stuck watch off, this message included.
- **Unattended only:** no such message about a pane with an attached client active within `SALA_PAUSE_QUIET` seconds; it
  goes once nobody is there. An unplaced session is sent. A front agent and the board's back agent get the window alert
  below instead. The post and the promise alert are not filtered.
- **Sending:** the tick only writes the message down; `sala watch --tell` sends it in its own unit, outside the stuck lock,
  so a send that hangs holds up neither the next tick nor a post.
- **A promise:** only when no local lead was reached: the alert's first sentence (session, minutes, record ids; never a
  message's words), cut to 200 characters, then the link.
- **Once or again:** a send is cut at `SALA_ALERT_SEND_TIMEOUT` (180 s, above the client's own 130 s wait). One cut off, or
  answered with no clear yes or no, counts as possibly delivered and is not sent again. A clear refusal (a 4xx, a server
  that could not be connected to) tries the next name and is tried again later: a question
  `SALA_ALERT_MESSAGE_TRIES` times (12), a promise until it is marked `failed` after a day. The reason is in
  `salamander-watch.log`.

### The window alert: a front agent, and the board's back agent

- **What:** a front agent (`SALA_CHAT_SESSION`, or role front) stopped at a question window is told to the back agent of
  its board (the roster's `fields.back`, `lib/roster.py board-back`), after `SALA_FRONT_ALERT_AFTER` seconds (60), at the
  watch's first tick from then on. Attached clients and open pages do not matter. Once per window. It needs no
  `SALA_ALERT_MESSAGE_TO` for a front agent.
- **The fallback:** `SALA_WINDOW_ALERT_FALLBACK` (else `SALA_ALERT_MESSAGE_TO`; names in order, never the session
  itself) is told where the roster names no back agent or the named one cannot be delivered to, and of a window on the
  back agent itself. Cannot be delivered to means the send certainly did not arrive: a refused board send, an inbox push
  that failed, or no stackshot client. A back agent on another machine that the board message reaches is delivered to.
- **The text:** the session, the kind (permission prompt, plan approval, question window), since when, and the link; no
  text from the pane. It only tells: no key, no post, no board row.
- **Nothing to deliver to:** where nobody is named, or every name was not delivered to, the window is filed as a
  `question` job alert (below), whatever the reason of the refusals. Filed counts as told; it closes when the question
  ends. One that could not be filed is tried again with the sends.
- **The way:** a recipient running on this machine gets it in its inbox, and it has arrived once that session's
  transcript holds the alert's mark (looked for `SALA_WINDOW_ALERT_SEEN` seconds, 10, then at every tick). Any other gets
  a board message (`--board` for a session on another board), arrived when the send exits 0.
- **Not arrived:** not marked told, and tried again after `SALA_ALERT_MESSAGE_AFTER` seconds. An inbox push not seen in
  the transcript is repeated only when the recipient is idle or restarted, so nothing can still be queued. After
  `SALA_ALERT_MESSAGE_TRIES` tries no more messages are sent, only the job alert, given up after as many tries again. A
  board send cut off or left without a clear answer cannot be checked
  from the sending machine: it stays untold and is not sent again, so no second copy can arrive; the log says so.
- **A VM's board token** may send no message: there the alert arrives where a recipient runs on the same VM, else as a
  job alert.

### A VM's board token: the alert is filed as a job alert

The server lets a VM's board token send no message (`[403] Refused: this call is not open to a VM's board token.`).
Only when **every** name tried was refused with that answer, the alert goes as `client.py job-failed` instead: one
board item, moved by the project's lead, who is told once. Another refusal, or a send that may have arrived, files
nothing here. (The window alert above files it wherever nothing could be delivered to.)

- **Unit:** `sala-question.<session>.<epoch>` or `sala-promise.<session>.<epoch>`, the session name cut to
  `A-Za-z0-9_-` (60 characters at most); the host is this machine's name. No text of the alert, and no link, goes into
  the call, and its time is the time it is sent.
- **One item:** the server keeps one open item per kind, session and host, whatever the epoch, and opens it at once; a
  later alert joins it and nobody is told again. A server that does not know these units treats one as a failed job and
  opens its item only after the grace period (`[job_alert] grace_minutes`, 10).
- **Project:** the session's project page key (registry row, side record, roles list, project record), else
  `SALA_JOB_ALERT_FALLBACK`, else `-`, which the server files under its `[job_alert] fallback_project`. With none
  there either the server refuses (409): nothing is filed, the watch log has the reason, and the alert is retried like
  a refused message.
- **Closing:** `client.py job-ok` for the same unit, after every end. A question: it left the screen or its pane is
  gone. A promise: no record an alert was tried for is open, whichever session is the chat by then (answered, settled,
  removed or voided). Either: the session is retired, forgotten or moved away. `sala watch --tell` sends it, and for a
  promise the web app's promise watcher too (`lib/promise-alert.sh --over`). A `job-ok` that fails is tried again for
  a day, then given up with a log line.
- **Held back:** no `job-ok` while the item still stands for something: a newer alert of the session, or a newer
  question it waits at, not told yet (one question replaced by another keeps the item). The server also ignores a
  `job-ok` older than the item's latest alert. A held `job-ok`, one that failed before included, is dropped: the newer
  alert has joined the same item (one per kind, session and host), and its `job-ok` closes it.
- **What sala cannot close:** an item whose end it never sees stays open for the lead to close by hand: the watch is
  off (`SALA_STUCK_POST=off`; questions) or the web app is (promises), or a promise record stays open for good. With
  the watch off, a retired, forgotten or moved session's promise alert also stays open while its record does.

## C: the parked background run

`salamander question run` starts `claude -p` with `SALA_DEFER_QUESTIONS=1`, `--permission-prompt-tool mcp__salahost__approve`
(`lib/permission-host.py`, a stdlib MCP server whose one tool denies everything, so the host grants nothing), and `--settings`
with a PreToolUse hook (matcher `SALA_DEFER_TOOLS`, default `AskUserQuestion`; command `salamander hook ask`). So a run started
this way needs **no entry in settings.json**; the hook is inline. Only a run started elsewhere (a unit that calls
`claude -p` itself) needs the hook entry and the env var by hand.

1. The hook defers the call, writes a record under `~/.local/state/salamander/questions/<qid>/record.json` (0600 in a 0700
   directory; it holds the call's input, which the resume echoes), and files the question.
2. `salamander resume-answer <qid> --answer "<label or number>"` checks the words against the options, stores the decision and
   runs `claude -p --resume <session>` in the run's folder (with the run's permission mode, which a resume does not restore).
   The same call fires the hook again, which returns `allow` with `updatedInput {questions, answers}`.
3. **Nothing is granted unless the answer arrives.** A parked call with no answer is deferred again; `resume-answer` with no
   answer (and none from the answer seam) exits 3 without starting claude; an answer that is not an option exits 4 with the
   options and leaves the call parked; `--free-text` takes the owner's words as they are; `--decline [why]` denies the call.
4. Two questions: one line each (`1: S` / `Top: Egg`). A multi-select: labels or numbers, comma separated. A second question after
   the answer parks the run again (exit 10, a new id).
5. A tool other than AskUserQuestion can be listed in `SALA_DEFER_TOOLS` (for example `"AskUserQuestion Bash"`). PreToolUse fires
   **before** the permission check, so it cannot tell a call that would prompt from one that would not: every call of a listed
   tool parks, and the answer is yes (allow this exact call) or no (deny it). This is how "a permission need" is covered; the
   `PermissionRequest` hook cannot defer, so it is not used.

### The two seams, and the board scripts that fill them

Filing the question and reading the owner's answer are two seams, each one command the operator may set. Where stackshot's
`client.py` has the verbs that file an item and read an answer, the seams have a default:

| setting | does | unset |
|---|---|---|
| `SALA_QUESTION_FILE_CMD` | files the question. The text (secrets masked) is on stdin; `SALA_QUESTION_ID`, `SALA_QUESTION_SESSION`, `SALA_QUESTION_LABEL`, `SALA_QUESTION_RESUME` and `SALA_STATE_DIR` are in the environment; the first word of its first stdout line is kept as the item id; non-zero = not filed | `contrib/question-board-file.sh` when stackshot's client exists (`SALA_STACKSHOT_CLIENT`, default `~/stackshot/stackshot/fleet/client.py`); with no client, a post through the notify command (the watch's path), `filed: post` |
| `SALA_QUESTION_ANSWER_CMD` | reads the owner's answer; `SALA_QUESTION_ID`, `SALA_QUESTION_ITEM`, `SALA_QUESTION_SESSION`, `SALA_STATE_DIR` in the environment; the answer on stdout, empty or non-zero = not yet | `contrib/question-board-answer.sh` when the client exists; otherwise only `resume-answer --answer` supplies it |

An explicit setting wins; `off` turns a seam off (the post path / no board read) even where the client exists.

**The file script** (`contrib/question-board.py file`, via `question-board-file.sh`) calls
`client.py post question --project $SALA_QUESTION_PROJECT (set in config; empty by default) --subject "[<scope>] <label>: <first question>" (the scope: SALA_DEFAULT_SCOPE, else the first of SALA_SCOPES, else no bracket)
--request-id <question id> --sender <the run's label> --ask "Decide: <question> · Recommend: none, your call · Stakes: a background
run is parked until you answer · By: any time"`, one `--option "<label>=<description>"` per option and `--recommended`, the question
on stdin. It prints the item id (`board#N`).

- **Idempotent:** the request id is the question id, the sender the run's label, both stable, so filing again (the hook's
  filing timed out, `sala question file`, the sweep) gets the same item and files nothing new.
- **It meets the board's limits itself,** so the client never refuses for shape: the text is cut to a head of at most 5 lines
  and 8,000 characters ending with `(cut; see sala question show <id>)`; the ask stays within 240 characters; a `;`, a ` · ` or
  a `Decide:` inside the question is made safe (the server reads them as several decisions); `done:` / `resolved:` in the text
  is defused (the description gate forbids them); the subject stays within 80 characters.
- **Buttons:** one question that is not a multi-select, with 2 to 6 labels of at most 40 characters and no `=`, gets one button
  per option, the label the owner picks being what `resume-answer` takes. The server insists on exactly one recommended option: it is
  the one whose label says `(Recommended)`, else the first, though the ask still says `Recommend: none, your call`. A listed Bash
  call gets Yes / No with No flagged. Several questions, a multi-select or labels the board cannot take: no buttons, and the item
  says to answer in words.
- **Masked:** the ask and the subject are built from the text sala has already masked, never from the record.

**The answer script** (`question-board-answer.sh`) runs `client.py get answer <item>` and prints the answer **only when its kind is
`decision`**: a comment is never an answer, and the client already returns the owner's newest decision over any later comment. It prints
the option label picked, else the owner's words, and only if `lib/question.py answer --check` says sala would take them for that call
(for two questions the board's ` / ` line joins are turned back into lines). Words that do not fit are not used and are written
to `salamander-question.log`; the question stays parked until the owner decides again or someone runs
`sala resume-answer QID --answer … [--free-text]`. Free text is not taken through the seam: that is sala's own `--free-text`
rule, and a seam cannot pass the flag.

If the board refuses a filing (the client exits 1) or cannot be reached, the seam fails, `filed` stays empty, the run stays
parked, and `sala question sweep` files it again (the request id makes that safe). The failure is in `salamander-question.log`.
A refusal that repeats (a question the server's gates will never take) leaves the question unfiled: it shows in
`sala question list` with `-` as its item. It is not left unannounced: after `SALA_QUESTION_FILE_TRIES` failed filings in a row
(3; the hook's own try counts as the first, a timeout as a failure) sala sends ONE post through the notify command, the one used with no
file seam, saying the board did not take it, the reason the script gave, the question and the `resume-answer` command. The sweep keeps
trying to file it, and a later success clears the count and posts nothing more.

**The sweep runs by itself.** Every `sala watch` run calls `question_sweep_tick` (`lib/watch.sh`; `sala watch --questions` runs it
alone). With no questions directory, or no record that is parked or answered, it does nothing: no client call, no unit. Otherwise,
at most once per `SALA_QUESTION_SWEEP_EVERY` seconds (60; `0` or `off` disables), it starts `sala question sweep` as its own
transient unit `sala-auto-qsweep` (the way the settings-apply tick starts its run: systemd refuses a second while one runs, and
`RuntimeMaxSec=SALA_QUESTION_SWEEP_TIMEOUT`, 1800, bounds it), so a resume that takes minutes never holds the tick. A launch
that cannot start is logged and never fails the tick.

**Not proven end to end against a live board.** The tests (`tests/boardseam.sh`) use a fake client that enforces the board's
limits as read from stackshot's `client.py` and `server.py`, so a script that would be refused there is refused in the test.
A live run needs the owner's answer on the item (a button, or their words), then up to a minute for the watch tick's sweep (or
`sala question sweep`, `sala resume-answer QID`) to see the run resume. The unit launch (`sala-auto-qsweep`) is tested with a stub `systemd-run`.

## A choice window answered from the board

The card path answers a numbered choice window from a card in sala's page. This path answers it from the board, for a pane that
nobody is at. When a pane that shows a numbered, single-select choice window has had its question posted (the 90 s post or the instant alert),
nobody is watching it (`pane_watched`: no client attached to its tmux session was active within `SALA_PAUSE_QUIET` seconds), and
`SALA_CHOICE_BOARD` is `on` (off by default: the key it presses is a destructive step), sala raises ONE board item through the
parked-question seam. Its options are the window's own labels in the window's order (a label is cut to 40 characters, a `=` in it
turned to `-`; the description under the option is the item's line). The board insists on exactly one recommended option, so a window
gets an item only when one of its labels says "(Recommended)", and the ask names it. A window that recommends none gets no choice item:
its "Your move" row is its item, and it is answered in the pane.

**One window, one item** (`sq_item_step`). With this path on, a window that gets a choice item gets no "Your move" row beside it; a window
that gets none (no numbered choices, no recommendation, a shape listed below, a raise the board refused `SALA_CHOICE_TRIES` times) gets
the row, once. A choice window too tall to read at once, or with more above its choices than one reading holds, is read with the pane's
scrollback, from the window's top rule down: the row quotes all the text above the choices where it fits, else the sentence that asks, else
says what kind of window it is, and names the choices, with their descriptions where they fit; never a cut fragment. A numbered list or
plan above the dialog, or in an older message, is no choice. A card whose row does not hold all the text carries it in its body, and its
title is the sentence that asks where one fits. The CLI's own
exit dialog ("Background work is running") is neither: it is read from the bottom of the whole screen, however tall its task list, and
sala answers it itself.

Each tick, sala reads the item's answer (`client.py get answer`; a comment is no answer) and presses the key ONLY IF both hold:
nobody is watching the pane now, and the window's text hash is the one recorded when the item was raised and the answered label is
one of the window's options as it is now, pressed as the number the window shows it at (never a stored index). A preview card gets the digit and then
Enter, and Enter only while the same card is still drawn with the focus on that number. Otherwise nothing is pressed: a window that
changed has its item closed as moot and a new one raised; a watched pane is held and looked at again next tick; a label the window
does not offer waits for another answer. No wait ever ends in a press.

Never answered here, never raised: a multi-select (`kind: multi`), a window whose option count does not match its numbers, more than
6 options (the board takes 2 to 6), and a window with two labels that are alike once cut. It is logged once and skipped.

After a press, or when the pane no longer shows the window (the owner answered by hand, or the session is gone), the item is closed
without a press (the pane's record is dropped as before). One step does all of it (`sq_board_step` in `lib/stuck.sh`), called by the
watch's tick and by `sq_instant` under the one stuck lock, so a window is raised once: the state keeps the window's hash and the item
beside the row's keys (`.bitem`, `.breq`, `.bhash`, `.bpend`).

**The close.** The item is retired with `client.py post question-close --request-id <token> [--reason "<why>"] [--sender <label>]`, keyed by the same
(machine, sender, request id) as `post question` and idempotent (a repeat prints "already closed", an unknown token "nothing closed", both exit 0).
The reason is `pressed: <label>` after a press, `armed: …` after a first tap on a protected place, and a `moot: …` sentence in plain words for a window that changed, was answered in the terminal, or got a tap too late (it says nothing was typed). The board shows the reason on the closed item.
**A client without the verb.** The verb is in a released stackshot (contract version 75). A client without it fails the call: sala logs it, keeps the close waiting and tries again
at the next tick (one try per tick, four ticks at most), and never presses a key because of it. Giving up means the close is dropped from the
queue and the item stays open on the board: a verb that arrives after the fourth try closes nothing for that item, one that arrives before it
closes it. The instant alert (the Notification hook) only posts: it leaves the board step to the watch's next tick, so the hook never waits
on the board's client (its own wait is the lock, 10 s, plus the one post, `SALA_STUCK_INSTANT_TIMEOUT`, 15 s).

Seams (each `off`, or shell text; unset: `contrib/question-board.py` when the stackshot client exists): `SALA_CHOICE_RAISE_CMD` (the window
as tab-separated rows on stdin; the item id is the first word of stdout), `SALA_CHOICE_POLL_CMD` (`SALA_QUESTION_ITEM` in the environment; the
picked label on stdout, nothing for "not yet"), `SALA_CHOICE_CLOSE_CMD` (`SALA_CHOICE_REQUEST`, `SALA_CHOICE_ITEM`, `SALA_CHOICE_REASON`).
Also `SALA_CHOICE_SENDER` (`sala-choice`), `SALA_CHOICE_TRIES` (3 raise attempts per window), `SALA_CHOICE_TIMEOUT`, `SALA_QUESTION_PROJECT` as for the
parked question. Test: `tests/boardchoice.sh`.

## A permission dialog answered from the board

Part of the board-decision path above, and under the same switch: with `SALA_CHOICE_BOARD` on (off by default) a pane that nobody is at and that
shows a permission dialog ("Do you want to proceed?", "Do you want to make this edit to …?") gets ONE board item, as a choice window does,
but with two buttons only: **Allow once** (the dialog's "Yes" row) and **Deny** (its "No" row, the recommended button). The dialog's
"Yes, and don't ask again" row is never a button and is never typed: a standing grant is not decided from a tap.
The item's text carries the full command (or the request) as the dialog shows it, one line, and the files it touches (the path of an
Edit, Write or Read, else the path-like words of a command), with every secret masked: sala's usual scrub, the values after `c=`, `s=`,
`code=` and `state=`, and any key-shaped string. This holds for a value the pane wraps across a line break too: the lines are masked
joined (each run of consecutive lines glued with nothing, the rest with a space, and all glued and all spaced), and every character any
joined form masked is gone from the line it came from, so the command, the file, the summary, the card's subject and its ask never carry a
piece of a secret cut in two. (The instant alert's own scrub, a different path, is as before.) The Slack post and the "Your move" row are the stuck watch's own and read as before.

A tap is typed into the pane (the digit of the Yes or No row as the screen draws it now, never a stored number) only if ALL hold:

- the screen's hash is the one the item was raised for (otherwise nothing is typed, the item is closed as moot and a new one is raised: the
  board's version of the web card's refused stale answer);
- nobody is at the pane (`pane_watched`, the rule the board path and the other dialogs share);
- the screen is still a permission dialog by the strict tail rule of `sq_heal_tail`, the reader the resume menu and the model picker use: the
  title, its numbered rows in one run with a cursor on one, the footer ("Esc to cancel", "Enter to select") as the very last line, and here also
  the title right above the first row, a row that is exactly "Yes" and a row that is "No". So the same words quoted above another dialog, a
  dialog drawn without its footer, or a reworded one are no card. A footerless permission dialog that offers a standing grant gets no item
  at all (logged once), so the standing-grant row is never offered by the ordinary choice item either.

**A protected place needs a second tap.** When the command or file matches a rule of `lib/permissions.py` (the table in
docs/permission-hook.md: the hooks folder, settings and instruction files, key files, env files, credential stores; the same `decide` the hook runs, so one
table), or the text above the dialog cannot be read, the first tap on Allow once only arms it: nothing is typed, the item is closed
(`armed: …`) and a second item is raised with the command and the file shown again and the buttons **Confirm allow** and **Deny**. Confirm
allow types the Yes row if the arming is at most `SALA_PERM_ARM` seconds old (300). A second tap after that arms again with a new item and types
nothing. Deny is always one tap. The time is when the watch tick reads the answer, not when the button was pressed.

One log line per answer (`choice: permission dialog of <session>: <item> answered from the board: allow|deny (typed row N)`), one at an
arming, and one at the raise (`choice: raised <item> for <session> (a permission dialog)`); no screen text in any of them. The board's click is the only identity. Test: `tests/boardchoice.sh`.

**What the tests do not prove.** They run a fake board client and a pane that draws dialogs from files. The footers and rows of a real CLI
dialog (a version that draws no footer is skipped, not answered), and a real board's button taps, are not exercised.

## Dialogs sala answers itself

An ordinary user never solves a stuck prompt in the terminal. Three dialogs of the CLI have a mechanical answer, so the stuck watch
(`stuck_tick`, `sq_heal` in `lib/stuck.sh`) answers them from the screen, the way `resume_wait` answers "Resume this conversation?" for a
resume sala typed, instead of posting them:

| Dialog | Key | Not answered when |
|---|---|---|
| The resume menu: "This session is Nh old and N k tokens", rows "Resume from summary", "Resume full session as-is", "Don't ask again" (and "Resume this conversation?") | the row that resumes the FULL session: Enter when the cursor is on it, else its number; nothing is lost, as in the Full resume note of `docs/design-notes.md` | the screen is not exactly that menu |
| The "Select model" picker (a bare `/model`) | Esc: it closes and changes nothing | a `sala op model` naming the session is queued, running or waiting, or the recycle lock is held (a relaunch or a hand-run `sala model` may have opened it) |
| "Newer &lt;family&gt; model available" (the CLI's check of a pinned model at startup): rows "1. Yes", "2. No" | "Yes" (Enter when the cursor is on it, else `1`), and only when the model it offers is the recorded pick. The CLI then writes that model to its user settings and restarts. "No" is never pressed | no pick is recorded, or the pick names another model; the text differs in any way from the dialog of CLI 2.1.354 |

The **recorded pick** for a family is the session's own full model id (`sala model`) when it is of that family, else the model pin of its lane
(`SALA_LANE_BEDROCK_*_MODEL`, `SALA_LANE_AWSPLATFORM_*_MODEL`) when the config or the environment sets it. A family alias (`opus`) names no
version and a built-in default pin is nobody's pick, so neither is answered. A dialog left unanswered is posted and gets its row.

How: the screen is read, and a key goes in only when it is exactly the dialog (the title, a cursor on a numbered row, the rows that name
the answer, and the footer as the screen's last line, so the same words quoted above the input box, typed into the prompt or reworded are
not it). The dialog must also fill the screen's tail: between its title and its footer there is only its own text and its rows in one run, so the same title and rows quoted higher up with another dialog (a permission prompt) drawn below them get no key. At most two keys, each after a fresh look, and a second one only while the dialog is still there `SALA_STARTUP_ANSWER_WAIT` (3) seconds
after the first; a pane in copy mode is taken out of it first. Any other screen gets no key and is posted as before, and so is a dialog two keys
did not clear (it is not keyed again until it has gone). The dialog must have been on the screen for `SALA_HEAL_AFTER` seconds (60, so the
second tick), which leaves a relaunch's own answer first, and a pane someone is attached to (`SALA_PAUSE_QUIET`) is left to them. An answer writes one
line to the watch log naming the dialog and the pane (no screen text); nothing is posted and no board row opens, and the instant alert
(`sq_instant`) stays quiet for these dialogs for the same reason. The exit dialog is the older case of the same rule (`sq_exit_dialog`).

Not answered by the watch on purpose: the folder-trust dialog ("Do you trust the files in this folder?"). sala never makes the folder a pane starts in
(`spawn --cwd` is the caller's folder, the default is `$HOME`; nothing in `lib/spawn.sh` creates or registers it), and trusting a folder lets
its files run commands, which is the owner's call, so that dialog is posted like any other question, and with `SALA_CHOICE_BOARD` on the owner answers it
with a board button (next section). Tests: `tests/exitdialog.sh` (the startup dialogs and the folder-trust dialog, answered or left), `tests/stuckpost.sh` (the posting) and `tests/boardchoice.sh` (the button).

## The folder-trust dialog answered from the board

Part of the board-decision path, under the same switch: with `SALA_CHOICE_BOARD` on (off by default) a pane that nobody is at and that shows the
folder-trust dialog ("Do you trust the files in this folder?", or "Quick safety check: Is this a project you created or one you trust?") gets ONE board
item with two buttons: **Trust this folder** (the dialog's "Yes" row) and **Do not trust (exit)** (its "No, exit" row, the recommended one). The item's text
names the folder the dialog shows, masked like every card (sala's scrub, `c=`/`s=`/`code=`/`state=` values, key-shaped strings, wrapped lines joined).
A tap is typed as the digit of that row as the screen draws it now, only if the hash is the one the item was raised for, nobody is at the pane, and the
screen is still the dialog by the strict tail rule of `sq_heal_tail` (title, text, exactly the two rows "Yes, proceed" or "Yes, I trust this folder" and "No, exit",
the footer as the last line). Words quoted above another dialog, a dialog with no footer or a reworded one get no card, and the ordinary choice item
never offers such a window either (logged once). 2.1.358's
"Trust this folder?" has unnumbered rows, so it gets no card: it is posted as a waiting window and answered in the pane. Any other label types nothing. Test: `tests/boardchoice.sh`.

## A login card

A pane that waits for something only the owner can do, a sign-in, gets a card in sala with ONE big button; the owner finishes without opening the terminal. Off by default:
`SALA_LOGIN_CARD=on` in the sala config (the web app reads the same entry). The card is for the web page only: it is never a board item, never in a chat post, never in an item's
text, because the link on it is a credential. The usage-limit wait is a different case and has its own card, *A usage card*, below.

- **What is detected.** The pane's own words, read from its last 14 non-blank lines (so a reply that merely quotes them higher up is no sign-in screen): `Browser didn't open? Use the URL below to sign in` and `Paste code here if prompted` for the link screen, `Select login method:` for the method screen. Never a query-string name. The link is read with `capture-pane -J`, so a link that a narrow pane wrapped comes back whole. Only an https link on claude.ai, claude.com or anthropic.com is offered; any other link is page text and makes no card.
- **How the link is kept and expires.** In a 0600 file (one per session) in a 0700 folder `logincards/` under sala's state folder, never in the repo, with an expiry of 15 minutes (`SALA_LOGIN_TTL`, in seconds, at least 30). It is single use: `open` hands it out once, in the one response of the page's click, and wipes it from the file in the same step; after that only a hash of it stays, to tell the pane's next link from this one. If the response is lost, the owner asks for a new link with `rearm`, which also works on an opened card while the pane still shows a link: the old record is replaced and the new link is handed out once, again. An expired, used or replaced link is refused. The link is wiped as well when the card expires or is done. The page holds it only for the tab it opens (`noopener`), in no DOM text or attribute, and the watch log, `show` and the page's card poll never carry it.
- **Who may see it.** Only the signed-in owner: every route of the card (`/api/s/<pid>/logincard`, `.../open`, `.../code`, `.../rearm`) is owner-only, and a POST from another origin is refused. A pane someone is attached to is left alone (no card, no key), like the other stuck-question paths.
- **What the card trusts.** The pane's text. A pane that prints a fake sign-in screen with a link on an allowed host can raise a card. What limits this is the host allow-list and the owner's own click on the button; and the code the owner pastes is typed into that pane's composer, so it goes where that pane reads it.
- **The code.** The owner pastes the code the sign-in page shows into the card. It is checked (printable characters only, one word, bounded length), typed into the pane once through a tmux paste buffer (never a command line) followed by Enter, and then dropped: it is written to no file, no log and no response. The card takes it only when it was opened and the pane still shows the link screen.
- **How sala notices the owner is done.** The sign-in phrases are gone from the pane and its prompt (the `❯` line) is back. Until the prompt is back the card shows that it is waiting; a typed code that the screen still sits on after 90 s turns the card to expired, with a button that asks for a new link (`rearm`, only for an expired or opened card while the pane still shows a link; the opened card has the same button, small, under the code field). A card that was never opened and whose screen the owner answered in the terminal is dropped, and nothing is typed.
- **How the pane is resumed.** Once the card is done sala types one line, `SALA_LOGIN_RESUME_TEXT` (default: `Sign-in is done. Please continue where you left off.`; empty = type nothing), once, when nobody is attached; it is retried for up to 10 minutes and never typed twice. The card then shows done for a few seconds and goes.
- **The method screen.** When the pane shows `Select login method:` first, sala presses option 1 (Enter when the cursor is already on it, else the digit) only when the pane's lane is a subscription lane (billing `subscription`, i.e. subscription-1 or subscription-2): option 1 is the claude.ai account login, which is what such a lane uses. On any other lane (an API key, Bedrock, a cloud platform) sala does nothing and makes no card: which of the three methods the owner means there is a guess that sala must not make, and a wrong guess would start a login the lane does not use. The reason is logged once.
- **The card's words** are English and Korean in `i18n-en.js` and `i18n-ko.js` (`app.login.*`; Korean as `\u` escapes only): the title, a one-line body, the button `Open the sign-in page`, the code field and its `Send the code` button, a hint, and the typed, done and expired lines.
- **Not verified on a real pane:** the screen after a successful sign-in (a "Login successful. Press Enter" page, if the CLI shows one) is not matched specially; the card ends when the prompt is back, and a pane that waits on an Enter there stays at `pending` until it is answered.

## Settings entries needed

One `Notification` entry (D) and, only for runs not started by `question run`, one `PreToolUse` entry (C).

## Design rules

- The instant alert is the Slack post itself (one message, not a second one beside it): it goes ahead of the 90 s post,
  through the same path, so there is no duplicate.
- C needs no settings entry: the hook is injected with `--settings` on the run.
- A permission need is covered by listing the tool in `SALA_DEFER_TOOLS`, not by `PermissionRequest` (cannot defer).
- Answers must be an option's label or number; free text only with `--free-text`.
- `question sweep` runs from the existing watch tick (no new timer), as its own unit, at most once a minute and only while a question is open. The board filing and answer reading are the default seams, used only when the client exists.

## A usage card

A session that stopped on its usage limit gets a card in sala that says in plain words what happened, when it works again and the one safe step. Off by default: `SALA_USAGE_CARD=on` in the sala config (the web app reads the same entry). It is read-only: nothing is typed into a pane, no key is pressed, and no file is written.

- **What is detected.** Not the pane's words: the tail of the session's own transcript, with the records the usage-limit watch (`lib/watch.sh`, its *USAGE-LIMIT WATCH* comment; samples in `tests/fixtures/limit-*.jsonl`) reads. An assistant record with `isApiErrorMessage` true and either `apiError` `usage_limit_reached` or `quotaLimits.status` `rejected` is a stop; `rateLimitType` names the limit (`seven_day*` weekly, `five_hour` the 5-hour one, anything else just "usage limit") and `resetsAt` (epoch seconds) is when it lifts. `model_requires_usage_credits`, the API lane's own kinds (credit, workspace, monthly) and any other API error make no card.
- **What the card says.** That the session hit its limit, when it can work again in KST (from `resetsAt`; "the reset time is not known" when the record has none; a reset time that has passed is said so), and that the safe step is to wait. Its one button, `Open the usage page`, is a link to `https://claude.ai/settings/usage` that opens in a tab of its own (`noopener`). No other button, no terminal, and no text of the transcript or the pane: the route gives the limit, the reset time and the state only.
- **How the card ends.** A normal assistant record (no API error, not the `<synthetic>` model) after the stop turns the card to done for a few seconds; it is shown only when that record is under a minute old, then the card goes. A transcript not written in 7 days gives no card.
- **Who may see it.** Only the signed-in owner: `GET /api/s/<pid>/usagecard` is owner-only. The card sits in the same place as the login card (`usagecard.js`, `routes_usagecard.py`, `usagecard.py`); the words are `app.usage.*` in `i18n-en.js` and `i18n-ko.js`.
- **Not verified on a real session:** the records are the fixtures' shapes; a CLI that words a stop differently makes no card until the reader learns it.
