## Data sources

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_transcript.py`, `test_transcript_index.py`, `test_sessions.py`, `test_turn_state.py`, `test_quota.py`, `test_usage_limits.py`, `test_usage_limits_peers.py`

| What | Where |
|---|---|
| Live sessions | `~/.claude/sessions/<pid>.json`; entries whose pid is gone (or reused, by `procStart`) are skipped. **One row per session, also for a conversation moved into a background job** (the CLI's "← for agents" view): the pane's claude stays as a viewer (`status` always `shell`, `parkedJobId` = the job's short id) and a second row, `kind` `bg` with that `jobId`, holds the live conversation under the same name. They are folded (`sessions.py` `read_live_sessions`, `job_row`): the pane's row carries the identity (name, tmux, pid), its status is the job's (working / idle / needs input), its `sessionId` is the job's (the transcript, the model and the spend are read from the live conversation), and the job's row is not listed. `/api/sessions` and the Overview carry `parkedJob` (the job id) on such a row only; the Overview's status cell shows the job's status and, beside it, `in background job eeeeeeee`, and the sidebar row's tooltip says the same. A job with no viewer row (the pane's claude gone) stays listed as its own session. `tests/test_parked_sessions.py`. A `busy` status means a turn in progress (*The wheel: a turn in progress*) |
| Weekly limits with no sign-in here | `$XDG_STATE_HOME/usage/<lane>.json` (`SALA_USAGE_READINGS_DIR`) on the machine the sessions run on, written by Claude Code and served to peers at `/api/usage-limits`; a server with `SALA_USAGE_LIMITS_PEERS` set shows those (`usagelimits.py`) |
| Sleeping sessions | `$SALA_SLEEP_DIR/<conversation id>` (default `<sala state>/sleeping/`; one line, `<ISO-Z time> <name>`) with the pane-map row (`SALA_SIDECAR`, default `<sala state>/pane-map.tsv`) of the same conversation id, read at each list (*Sleeping sessions*); read-only |
| Roles, projects | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get roles` (`~/stackshot` when unset; empty = no stackshot: no command, `rolesError` says so), cached 30 s; on failure the last good answer is kept |
| Board items | stackshot's client API, `GET <client.url>/client/items?key=<session name>` with the bearer token from `$XDG_CONFIG_HOME/stackshot/client.token`, one read per live session a minute, the last good answer kept per session (*Board items*) |
| Operation logs | `$SALA_LOG_DIR/salamander-op-<id>.log` (sala's `SALA_LOG_DIR`, read from the environment, else sala's config file; default `~/.claude/`), written by `sala op`, read at each request (the last 256 KB); nothing is cached or listed |
| Transcript | `~/.claude/projects/<cwd, every non-alphanumeric char as ->/<sessionId>.jsonl`, falling back to a glob on the sessionId |
| Projects (the New session form) | stackshot's client API with the same token and address as the board items: `GET <client.url>/client/projects?scope=…[&q=…]` (the scope's listed projects, and with `q` its hidden matches), and on Create `POST /client/project` (a new project and its page), `/client/project-list` and `/client/project-agent`, always with the label `sala-web`; these are `client.py get projects` and `post project`, `post project-list`, `post project-agent`; `docs/stackshot-contracts.md`, interface 21 |
| Project pages (the old project list; `GET /api/spawn/options` still sends it, the form does not read it) | stackshot's pages checkout: `[paths] brain` and `[pages] dirs` from `$XDG_CONFIG_HOME/stackshot/stackshot.toml` (a local mirror of the pages; `projects` among the dirs), every `<dir>/**/*.md` but a README and a `type: redirect` or `archive` stub, the key and the frontmatter's title only, read-only, cached 30 s (*New session*) |
| Scheduled jobs (the Jobs page) | `systemctl [--user] list-timers --all --output=json`, `systemctl [--user] show` per timer and service and `cat` for all the units of a scope at once, `crontab -l`, and `git -C <dir> rev-parse / remote get-url / symbolic-ref` for the links; all read-only; `cat` is one call per scope, and a reading is kept for 30 s before the next request has it read again (*Schedules*) |
| Machines (the Machines tab) | read-only files, once per request: `site/versions.json`, `clients/fleet/<letter>/machine.json` and `clients/advertised-commit` under the stackshot state folder (the cards), sala's machine list (the fleet names file and the machine files beside it, through `lib/machines.py`) and `[fleet] publisher_letter` in `stackshot.toml` (the names and their order), a follow list `machines.toml` and `<host>.json` under the follow state folder (each card's last line). No network call, no command, nothing written (*Machines*) |
| Transcripts (the Search page) | `~/.claude/projects/**/*.jsonl` (the `claude_dir` setting), opened read-only at each search and only when modified inside the range; the agent's permanent id and name from sala's `sessions.json`, the role from the registry or stackshot's roles (*Search*) |
| An operation's state (the New session form) | sala's own marker, `$XDG_STATE_HOME/salamander/ops/<id>.op`, then `ops/done/`, read-only |
| Model, effort (the Overview) | what the pane runs now: the claude process's own `--model` and `--effort` (`/proc/<pid>/cmdline`; sala puts both on every resume line), else sala's record for the tmux session (`$XDG_STATE_HOME/salamander/models.tsv`, read-only), else the transcript's latest reply, except that a reply newer than the launch (the registry's `startedAt`, and later than the record's own `ts` when the record carries one) names the model whatever the line and the record say, so a `/model` typed in the pane shows (`modelSource` `reply`, no `modelAlias`; a reply with no readable time, or an older one, changes nothing; the same holds for the effort when that reply carries one), else (a session on the default model that sala's idle wrap-up cleared) the CLI's default: `~/.claude/settings.json`'s `model` and its effort, the same read the New session form's "use default (<value>)" does (`spawn.claude_defaults`, once per poll; a lane with its own `CLAUDE_CONFIG_DIR` may follow another file, so this is the default lane's). The row's `modelSource` is `launch`, `record`, `reply`, `alias` (a resolved bare alias) or `default`, and `effortSource` (`launch`, `record`, `reply`, `default`) says where the effort came from. The default effort is that of the default model's family, so it is taken only when the model is the default one or of the same family (a `--model opus` resolved to `claude-opus-5-5` is of opus; a sonnet pane under an opus default keeps `not set`). A pane whose environment sets a `CLAUDE_CONFIG_DIR` other than the default lane's gets no default at all (its settings file may differ). The page writes `(default)` beside a default one. A default `settings.json` cannot give is blank, as before (`no reply yet`, `not set`). A bare alias (`opus`) takes the latest reply's full id when that reply is of the same family and newer than the process (the registry's `startedAt`), else shows as `Opus`; a default that is a bare alias is resolved the same way (`modelSource` stays `default`, `modelAlias.from` is `default`) |

An image a session sends (`SendUserFile`) is read from the file the transcript names, under `$HOME` or `/tmp/claude-<uid>`,
only through `/api/file-image`, and an image a reply names in its markdown (`![caption](/abs/path.png)`) only through
`/api/md-image`, from the path in that reply's own text (*What it can and cannot do*).

The transcript parser shows `user` and `assistant` lines, prompts queued while busy (`queued_command`
attachments), and messages from other sessions (as folded notices). It skips meta lines, system reminders,
sidechains, compact summaries and every other line type. The first load reads backwards from the end of the file
(transcripts can be very large), then the SSE stream tails it.

**The time of a message read mid-turn.** A message sent while a turn was running, which Claude read before the turn ended, shows the time it reached
Claude, in the thread and in the chat session's view. Its `queued_command` line is stamped when the message was sent; the time is taken from the CLI's
`queue-operation` line with `operation` `remove`, `reason` `absorbed_mid_turn` and the same `deliveryId` as the attachment's `delivery_id`, the nearest
one before the attachment in the same file, looked for up to 4 MB back (`transcript.as_delivered`). The server then sends `ts` (when Claude read it) and
`sentTs` (when it was sent; the page and the outbox match a message they sent by this one). Without such a line the message keeps the sending time: an
attachment with no `delivery_id`, one whose record is written after it (seen with CLI 2.1.299) and one further back than the look reaches. A message read
after a turn ended is an ordinary `user` line, already stamped when it arrived. This reads Claude Code's own bookkeeping, which is not a documented
contract.

### The wheel: a turn in progress

The spinning wheel, the busy dots, the `working` badge, the chat's working mark and the Overview's `working` count mean one thing: a turn is in progress in
that session. The registry's `status` alone does not say that: CLI 2.1.332 keeps it `busy` while only background work (subagents, workflows, teammates) runs
after the turn has ended and the pane waits at its prompt. `turnstate.py` answers it in one place, asked by `read_live_sessions`, so every page and route say
the same: a `busy` row whose last turn is over reads `idle`. Nothing on screen marks the background work. `waiting`, `shell`, `idle` and `sleeping` are as
the registry says, and the chat's entry and its working mark also show for `waiting`, a question to answer. sala's own busy checks (recycle, sleep, retire,
the typing guards), where background work counts, do not read this.

The source is the chat store (`<state>/chat-record/store/<id>.jsonl`, the session's registry id, else its name when it has no registry row; a file kept under a name moves to the id at the next write, and `python3 -m sala_web.chatstore adopt-all --root <state dir> [--dry-run]` moves every one that is left, once. A file under a name that no live registry row owns alone stays where it is and is not read): the Stop hook writes a `turn_end` line into the session's file for every Stop, after the
reply's own line. A turn is over when the newest line that speaks of the turn is that `turn_end` line. A later line that reached the session (a typed or web message, a
task notification, another session's message) is a turn running; the session's own replies and the control lines say nothing either way. Background work writes
neither, so it reads `idle` only after the `turn_end` line.

**When the store does not say, the registry stands and the wheel spins:** no store file, no such line within the last 4 MiB of it, a session the hook could not name, or
a turn that ended without a Stop (an interrupt, a request that ended in an API error: the hook does not run). A row that turned `busy` after the end, less than 30 s
ago, is believed too, because a new turn's first line may not be written yet. A new turn in a session with background work, whose row was `busy` all along and which
no message started, shows when its first line is written. A Stop that another hook blocks writes its `turn_end` line too, so the wheel is off until the session's
next Stop. Cost: only a `busy` row is looked at, an unchanged file costs one `stat`, and a grown one is read from its end back to the newest mark.
`tests/test_turn_state.py` covers it.

