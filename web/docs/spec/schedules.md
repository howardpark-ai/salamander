## Schedules

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_schedules.py`, `test_schedule_groups.py`, `test_schedule_flow.py`, `test_schedules_ko.py`

The Overview holds three tabs under the lane cards: **Agents** (the default, `/overview`; the sessions
table, whose first column reads *Agent*), **Machines** (`/machines`, [*Machines*](machines.md)) and **Usage analysis** (`/usage`, [*Usage analysis*](usage-analysis.md)). Search is not a tab: it is the sidebar's search box and a page of its own (*Search*, below). **There is no Schedules tab.** Scheduled jobs are the **Jobs** page (`/jobs`, below), a page of its own; an old `/schedules` address and an old `#schedules` link open it (a 302 on the server, a rewrite of the hash in `address.js`). This section describes the reading the Jobs page and the other readers draw from: every scheduled job of ours on the machine, as systemd and cron hold it (`schedules.py`, `GET /api/schedules`, which stays; `static/schedules-words.js` words the schedules); no database, nothing written. Each crontab line of the machine is a row on the Jobs page too, with no switch and no run history (a cron line has neither), and a job's flags, failure flow and lane note show in its open row and its page.

**The reading draws at once, from the last reading, and refreshes behind it, as the lane cards do** (`swr.py`): systemd is asked about every job with a few short commands, which would be waited for on every open if the page did not draw first, so the server keeps the last reading in memory and answers with it in a few milliseconds. A request that finds the reading older than 30 s (`schedules.TTL`) starts one read in a thread and still answers at once, with the old reading and `refreshing: true`; a second request while it runs starts no other. The reading carries `fetchedAt` (epoch ms, when it was read) and `generated` (the same moment in the zone's words). The very first request after a restart has no reading yet: the answer is `pending: true` and the read runs. The reading is kept in memory only, because its *today* and *tomorrow* are counted from the moment it was read.

**The Jobs page asks `GET /api/jobs` each time it opens and when its Reload button is pressed.** The Reload button asks for `?fresh=1`, which makes this machine's reading due at once and reads the other machine again; this machine's answer still holds the old reading and says `refreshing`. The page draws that old reading at once and asks again (without `fresh`) every 1.5 s, 40 times at most, while an answer says `refreshing` or `pending`; the new reading is drawn when it lands, with no second press. A follow-up that brings nothing new redraws nothing, so an open row, an open explanation and the focus stay, and the asks stop when the page is left. While an answer says `pending` (no reading yet) the page shows *Reading the timers...* and draws nothing of this machine. The page has no standing timer. If the page's own request fails it keeps the last answer and adds a note, *Could not read the jobs: ...*. A read of systemd that fails keeps the last reading and puts `error` on it in `GET /api/schedules` (a plain sentence, never the exception's text); `GET /api/jobs` does not pass that field on.
The unit files are read with one `systemctl [--user] cat` for all the units of a scope, cut apart at each unit's `# <path>` header; a unit the batch does not return is asked alone, as before, so a missing unit costs one call and never the others' text.

Only jobs that are ours are listed: a unit that a package ships (a file under `/usr/` or `/lib/`, in either scope: apt-daily, fstrim, certbot...) is left out of the list and of every count (`counts.packaged` in `GET /api/schedules`; the Jobs page does not show that number). System timers (`systemctl list-timers` without `--user`) are listed when that answers without sudo (`scope` in the API); otherwise the Jobs page says that machine's system timers were left out.

**Two views and four tabs.** Above the page, **My jobs** and **Server (admin only)** (the jobs that keep the system running: class `server`), and under them **Recurring**, **Condition** (starts when something happens: trigger `on-demand`), **One-off** and **History** (archived: finished and put away, with no switch). Class, trigger and archived come from the job records on the board server (`client.py get jobs --all`, read with the job sign-in behind the answer and kept 60 s; `SALA_WEB_JOB_RECORDS_CMD` replaces the command, set empty for no records). A job with no record is a recurring job of yours; when the records cannot be read, every job is, and a note says so. A finished or condition job that no timer lists is a view-only row from its record. A one-off that failed stays under One-off with a red border. The explanation of the views, of the tabs and of *view only* opens on a click.

**The Jobs page is one table a section.** It lists the jobs of your boards, whatever machine runs them, one row a job name (the jobs the page only reads are in [*Jobs the page only reads*](jobs-read-only.md)): a job both machines hold is one row whose result and next run are those of the copy that runs, whose switch is this machine's copy's, and whose open row holds the runs of each copy (two crontab lines are one row only when command and schedule match). The columns, in order: an arrow that opens the row, **Status** (the on/off switch), **Job**, **Schedule**, **Machine** (the machines that run it; each machine with its own state when one copy is off and another on) and **Latest result**. A column's name is a button that sorts by it; a second click reverses it (`aria-sort` on the header shows which way). Without a sort the order is off jobs first, then by name. A job with nothing in the sorted column (no next run) comes last in both directions. A small *i* button beside a name opens a short text about the column, and what it reads. Above the sections, chips filter by board (and *No board*), and controls filter the columns: a select for Status and Latest result, a text box for Job and Schedule. A section with no job left is not drawn. Nothing drags, and the saved preferences `scheduleOrder` and `scheduleFolded` are gone (a `PUT api/prefs` with them is refused).

**Boards** are yours to define, in `~/.config/salamander/job-boards.tsv`, one job a line: the name (without `.timer`), a tab, the board; `#` starts a comment line. A job with no line has no board.

**Sections** are yours to define, in `~/.config/salamander/job-groups.tsv`. Fields are separated by one tab, and `#` starts a comment line. An invented example (`<TAB>` stands for the tab):

```
# @group <TAB> title <TAB> Korean title (optional). These lines set the order of the groups.
@group<TAB>Website
@group<TAB>Backups
# pattern <TAB> title. A shell pattern on the job's name without .timer; the first line that matches wins.
site-backup<TAB>Backups
site-*<TAB>Website
*-backup<TAB>Backups
```

With the file, the table lists the jobs under a heading per group, in the `@group` lines' order (a group only a pattern names comes
after them), and a job no pattern matches is under **Other**, last. A heading shows the group's title and how many jobs it holds (*Title (3)*, or *Title (2 of 3)* while a filter hides some); a group with no job to show is not drawn. Sections do not fold. Every
section is sorted the same way, by the sort in force. Without the file there is one table with no heading. Both machines' headings count: a title the other machine sends and this one does not
is added after this machine's. The file is read with each reading of the timers, so an edit shows on the next Reload (API: `groups`, and `group` on each timer; the Korean title is used in the Korean view).

**The project** is the job's own. It is the `X-Project=<scope/project>` line in the **service** unit's `[Unit]` section
(`schedules.py` `model_project`, API field `project`, `null` when absent; `owner` on `GET /api/jobs`), stored as the label an agent's name tooltip on the Agents tab shows
(*projects/demo-docs*, *work/docs*, *home/garden*). A job gets it when it is added
(`sala job add --project`, `docs/units.md`). The Jobs page has no Category column and does not show the value; a job with no
`X-Project=` carries the `no project` flag, and nothing in `schedules.py` or `jobs.js` maps a name to a project: the page's sections come from `job-groups.tsv`. The `SALA_UNIT_PROJECT_MAP` setting (`from=to` pairs, `schedules.py` `project_map`) reads a unit's `X-Project=` value as another one without editing the unit; unset, the unit's own value shows.

**What happens when a job fails** is one line in the job's open row and page, *Failure flow* (API field `flow` on each timer, `schedules.py` `failure_flow`):

- **On failure: default**. The service has `OnFailure=sala-job-failed@%n.service` (`docs/units.md`, *A failed run reaches
  stackshot*) and nothing says otherwise. The default flow runs a failed job once more, and only a second failure opens an item.
- **On failure: default, no retry**. The job is not run again, and its first failure is reported. A (?) beside the line holds the
  reason; it opens on a click or tap and closes on a second one, a click elsewhere or Escape. The reasons: the table below says `0`,
  or is broken; the unit is a system unit; the service is not `Type=oneshot`; the user's `sala-watch.timer` is not active.
- **No failure alert**. The service has no such `OnFailure=`, so nothing hears that it failed.

The line is about the job, not about one run: a run that exits with status 78 is not run again, whatever the line says.

Which jobs are not run again is yours to say, in `~/.config/salamander/job-flow.tsv`. The Jobs page only displays the file. One line a
rule, the fields separated by one tab: a shell pattern on the job's name (`NAME.service`, `NAME` or `NAME.timer`; case counts),
`0` (do not run again) or `1` (run again), the reason in English and the reason in Korean (both optional). The first line that
matches wins; blank lines and `#` lines are skipped. With no file, or no matching line, a job has the default. **One line of any
other shape, or a file that cannot be read (not UTF-8, a folder, a link to nothing), and no job is run again.** An invented example:

```
# pattern <TAB> retry <TAB> why <TAB> why in Korean
send-digest.service<TAB>0<TAB>A second run would send the message twice.
publish-*.service<TAB>0<TAB>A second run would publish twice.
```

Each row (the table sits in a card list on a phone, so the page never scrolls sideways; `static/jobs.js`):

- **The arrow** opens the row; a click on the row does the same.
- **Status**: the switch (`POST /api/jobs/<job>/switch`, which runs `sala job on|off` on the machine of the copy) with the word *On* or *Off*, and for a copy that is on and not held by a start condition a *Run now* button (`POST /api/jobs/<job>/run`, `sala job run`). A job held by both machines has a switch and a button for each copy, under the machine's name; on a phone they are under the row. The other machine's copy gets the same verb there over ssh (`python3 -m sala_web.jobs --act on|off|run NAME --by WHO`, nothing else), so it resolves the name against its own job list and writes the lines in its own `job-switch.log`. A machine that does not answer, or that runs a version without `--act`, gets an error note under the control, never a success. For a system-scope job a click changes nothing and opens a note that the job is switched on the machine that runs it. A crontab row has no switch and says so.

**Safety jobs** are the ones `job-safety.tsv` names, in `~/.config/salamander/` of the machine that serves the page: one `pattern<TAB>fencing|standby|backup` per line (a shell pattern on the job's name without `.timer`; `#` starts a comment line). Built in, with or without the file: `stackshot-fence-*` fencing; `stackshot-standby-*` and `*-standin-watch` standby; `*-backup-*` and `*-dump-*` backup. The file adds to these (its lines are matched first). Switching a copy of one off asks once more, and the API refuses the switch with 409 until the body says `"confirm": true`. A file that cannot be read, or has a malformed line, makes every job ask. The command line does not ask.
- **Job**: the job's one-line description in bold (`summary` in the API, the leading *name -* of the unit's `Description=` trimmed; `description` stays as written) and its name small under it; a job with no description shows the name alone.
- **Schedule**: the schedule in plain words, with no zone label, computed from the raw systemd lines (`plain_schedule`, a pure function; `plain` in the API; the
  raw `On...` lines are `schedule` in the API):
  `OnUnitActiveSec=5min` is *every 5 min*, `OnCalendar=*:0/10` *every 10 min*, `*-*-* *:00,30:00` *every 30 min, at :00 and :30*,
  `hourly` *every hour*, `daily` *every day at 09:00*, `weekly` *every Monday at 09:00*, `monthly` *on the 1st of every
  month at 09:00*, `OnBootSec=1min` alone *once, 1 min after boot*, with `OnUnitActiveSec=5min` *every 5 min, first 1 min
  after boot*. A seconds field is read too: `*-*-* *:*:07` is *every minute, at :07*, `*:*:0/20` *every 20 sec*, `*:*:07/30`
  *every 30 sec, at :07 and :37*, `*:*:*` *every second*, a daily `15:30:45` *every day at 00:30:45*. Calendar times are read
  in the box's zone (`Etc/UTC`, or a zone the line names) and shown in the **`SALA_TZ` zone** (its own label, `UTC` when it is `Etc/UTC`), the weekday or day of the month moving with them
  across midnight; a line the function does not recognize shows as written. Sorting this column orders the jobs by their next run (an off job has none).
- **Latest result**: how the last run ended, *ok*, *failed*, *skipped*, *stopped*, *running now*, *unknown*, *no run record*, *not reached* (*Jobs the page only reads*), or *On standby* (the job is on, but a start condition holds back every copy of it). The result is the newest run record, else what systemd says of the last run. While a job runs and has no run record, it is the run before, as the journal shows it (systemd itself forgets it at the new start), else *running now*. When the newest result of any copy is *failed*, the row says so, and names the machine when the job has two copies.

An open row holds the machine, the board, the lane (*not set* when a unit has none), the last and the next run, and, only when the job has them, its flags, failure flow and lane note. Under them are the job's last five runs (`GET /api/schedules/<job>/runs` for this machine's copy; `GET /api/jobs/<job>/runs`, read over ssh, read only, for a copy on the other machine; a job with two copies has both lists, each under its machine's name): time, length, result and, when the run record has one, the line of what the run processed. The *All runs* link opens the job's own page (`/jobs/<name>`, `#job=<name>`): the same facts and the schedule, and every run in the record, as a table at a desktop width and a card a run on a phone. A crontab row has no runs and its link reads *Details*.

The time of a run is one format for every time on the page, in the `SALA_TZ` zone and with no zone label: *today 08:45*, *tomorrow 08:45*, *yesterday 08:45*, any other day *Sun Jan 11th 05:17* (ordinal suffixes 1st, 2nd, 3rd,
4th, 11th-13th). The day is counted in the `SALA_TZ` zone, not the browser's or the box's: the server writes it as `when` beside `iso`
and `text` in each of `next` and `last` (`schedules.py` `when_text`), at the moment it reads, so the words are as old as the reading.

**In Korean** the schedules and the descriptions read in Korean (`static/schedules-words.js`); English is the server's own text.
The server sends each schedule as data too (`plain_parts`) and the page words it; lines for the same days merge into one with all
the times, and a line the server cannot read shows as written. A job's Korean description comes from
`~/.config/salamander/job-descriptions.ko.tsv`, one job a line, the name (without `.timer`), a tab, the text (`#` starts a comment;
API field `summary_ko`). The jobs this repo ships have Korean in the page's own table, so the file is only needed for your own
jobs, or to reword a shipped one. A job with no Korean leads with its English description, marked as English, in bold, with its name small under it, as every other job does.

The Jobs page shows no link to the service or timer unit files, no script path and no *via* line (the API still sends `links`, `rendered` and
`unit_files`). The user's crontab (`crontab -l`) is the `cron` list of `GET /api/schedules`, every line flagged
`cron: move to a timer`; no crontab is an empty list. The Jobs page shows each line as a row (above).

**On a phone** (760 px and narrower) the lane cards above the tabs fold into **one chip strip** (*<lane name> 40% · 10%*, *bedrock $12*,
*1 dormant*, read off the cards just drawn) that opens the cards when tapped and closes them when tapped again; the tabs fill the width. On the Jobs
page, below 760 px of the page's own width (not the window's) the tables give way to a list of one line a job (the description, its switch and its result; a tap on the line shows the name and the *All runs* link), and a **Sort by** select with a direction button above the list does the headings' work.

A timer's **last run** is the service's own start time, else the timer's `LastTriggerUSec`, else the newest journal entry of the
service (`journalctl [--user] -u <service> -n 1`; a boot clears the first two, so a weekly or monthly job would otherwise look
as if it never ran). With none of the three the job has no last run (`result.state`
`never`): it is not a failure, has no flag and is not counted as one, and the Jobs page says *no run record* when the job has no run record either.

- **The model lane** is the `X-Model-Lane=<lane>` key in the **service** unit's `[Unit]` section (systemd ignores `X-` keys;
  read from `systemctl --user cat <service>`, a comment line above it is fine, a drop-in's later value wins). The values:
  `subscription-1`, `bedrock`, `aws-platform`, `api`, `subscription-2`, `sdk`, `none`; the old `max` and `team` still read as subscription-1 and subscription-2 (`schedules.model_lane`). An optional `X-Model-Note=<text>` in the same section
  (for example `+ api key check when an api/sdk session runs`) is API field `lane_note` (`null` when absent), shown as *Lane note* in a job's open row and page; a missing note is never a flag.
  A unit of ours with no `X-Model-Lane` reads *not set* in the open row and is flagged `no lane`; only the declared value `none`
  reads *No model call*, so the two cannot be mistaken for each other.
- **The links** (in the API only, as `links`; the page no longer shows them) are GitHub links, `https://github.com/<owner>/<repo>/blob/<branch>/<path>`, for the script, the service unit
  file and the timer unit file when each lives in a git repo with a GitHub `origin`: the unit file is resolved with `readlink -f`
  (`realpath`), the repo root with `git -C <dir> rev-parse --show-toplevel`, owner and repo from `git remote get-url origin`
  (https, `ssh://` and `git@github.com:` forms, a token or an ssh host alias in the URL dropped; the owner is whatever the
  remote says), the branch is `origin`'s default branch (`origin/HEAD`), else `main` or `master` if `origin` has it, else the
  checked-out branch.
- **A unit rendered from a template** is not loose. A unit file that is a regular file but whose **first line** is
  `# Rendered by <tool> from <template>.in …` (stackshot's `install.sh` writes `# Rendered by install.sh from
  units/example-job.service.in — edit the template, not this file.`; the pattern is `^#\s*Rendered by\s+\S+\s+from\s+(\S+\.in)\b`)
  is reported in the API as `rendered` (`{template, link}`), with a link to the template, which is looked up under `~/stackshot` and the repo of
  the unit's script; with the template not found it is still reported as rendered, without a link.
- **A unit file copied from a repo** is in git. A provisioning step installs the owner's unit files from a separate repo as byte-identical copies, not symlinks. A plain unit file is
  looked up by its name among the files `git ls-files` lists in the owner's separate unit-file repo, `~/salamander`, `~/stackshot`, the render
  roots and the repo of the unit's script: a byte-identical tracked file counts as in git (and is the `links` entry); a file of
  that name that differs from every such file is flagged `differs from git` (the reason names the git file; `links` still
  has it); with no git source at all it keeps `not in git`.
- **The flags**, each one word a kind in a job's open row and page; a click on the word opens its reason: `failed` (the service's last run did not
  succeed: `ActiveState=failed` or a `Result` other than `success`), `not-git` (the service unit or the timer unit is
  neither a symlink into a git repo, nor rendered from a template, nor a copy of a tracked file; the reason names which and
  why), `git-differs` (a copy that differs from its git file), `no-lane` (no `X-Model-Lane=`), `bad-lane` (a value outside the
  list above), `no-project` (no `X-Project=`), `no-service` (the timer's service unit is not loaded), `cron` (every crontab line). The API counts each
  reason once per row (`counts.byReason`); the Jobs page shows no such count.
- A command line that carries `NAME=value` with a name that says token, key, secret, password or credential shows the value
  as `***`.

### Search

Search finds a word in the Claude Code transcripts on this machine: `~/.claude/projects/**/*.jsonl`, the subagents' files
included. It is read-only and asks the server (`search.py`, `GET /api/search`, `static/search.js`, `static/search.css`); the
server sends back only the matches, as short snippets, never a transcript.

- **The search box** is at the top of the sidebar on every page (at the top of the drawer on a phone), just under its header. It
  is a box only, with no filters. **Ctrl+K** (or Cmd+K), from anywhere, and **/**, when the cursor is not in a text field or the
  composer, put the cursor in it (a wide screen's sidebar shows while the box has the cursor; a phone opens its drawer); **Escape**
  leaves it. **Enter** opens the results page in a new browser tab, so the page and the chat you were on stay as they are; in the
  installed app and at a phone's width (where a new window would land in Chrome's in-app view, outside sala), and when the
  browser blocks the new tab, it opens in place.
- **The results page** is a page of its own, `/search?q=…&hours=…&front=…&back=…&sub=…&unknown=…&messages=…&tools=…&output=…&thinking=…`
  (`from` and `to` in place of `hours` for picked dates): the same parameters `GET /api/search` takes. The When, Agents and Content
  filters are on this page only, above the results, under **the page's own query box** (the same look as the sidebar's, the full width of the page on a phone, filled from the address). **Enter** in it searches again with the new query and the filters as they are, and rewrites the address in place like a filter (an empty query does nothing, as in the sidebar's box; the sidebar's box takes the new query too). Ctrl+K and **/** still go to the sidebar's box, which a wide screen shows while it has the cursor. A search started from the sidebar's box takes the **last 6 hours, front agents only,
  messages only** (every other box off). Changing a filter searches again and rewrites the address in place (no new history entry).
  Because the query and the filters are in the address, a reload, Back and a shared link open the same search; Back from a
  result's chat shows the results again without asking the server. An old `#search` link opens the page with no query.
- **The board's items** show beside the transcripts where the board is on the page's own origin (`SALA_BOARD_URL`, `SALA_BOARD_ORIGINS`):
  the page asks `GET <origin>/search.json?q=…&limit=100` there, and each group is drawn and fails on its own. The chips **All**, **Chat**
  and **Board** pick what shows (`in=chat` or `in=board` in the address; none is All, the newest 3 of each with the filters hidden).
  A board title or line is drawn as text, and a result links only to a full `https://` address or a relative one on that origin. Elsewhere the page searches
  the transcripts alone and, with a board set, ends with one link to `<board origin>/sessions/search?q=…`.
- **The query** is plain text, case-insensitive: every word must be in the same entry (a transcript line), and a quoted phrase is
  one word. It is never a regular expression, and no part of it reaches the file system (up to 200 characters and 8 words).
- **When** is a range: 1 h, 6 h (the box's default), 24 h, 3 days, 7 days, or **Pick dates** (two `datetime-local` boxes read in the
  server's `SALA_TZ` zone; the zone is written beside them; no limit but a year). Only files modified after the range
  starts are opened, and in a big file the reading starts at the range's first line (bisecting on the lines' `timestamp`).
- **Agents** are boxes: the front agent (on from the box), background agents, their subagents and *role unknown*. **Content**
  boxes: messages (on from the box), tool calls, tool output and thinking. Each box shows `(n)`, how many matches it holds given
  the other group's boxes, so a box says what it hides before it is ticked. Changing a box or a range asks again. Hook and system notices
  (`<system-reminder>`, task notifications and the like) are left out of the messages. Ticking *thinking* adds a note: only some
  of the thinking blocks are saved in a transcript, so a miss there proves nothing.
- **The chat session's messages are what it sent.** Each line `sala chat send` wrote that its chat shows is a match of *messages* (snippet, the session's name,
  the send's time), and pressing it opens the chat view at that line. With *messages* on, the tool call that sent a matched line is not found a second time (a line
  stored between the call and its result is that call's, a background call takes the next line), however long the send took; with
  *messages* off it is found as a tool call. Lines rolled out of the live store are on no chat screen and are matched only as the calls that sent them.
- **The chat session's unsent words are not searched.** From its switch to sent lines on (*The chat session*) the screen draws none of its turns' own words, so
  the text of those turns, mid-turn or final, is no match and is in no count. Its other tool calls and an API error's line match as ever, and so does everything
  it wrote before the switch. The switch is the start of the first turn the chat session began or ended under this rule. With the store off
  (`SALA_CHAT_STORE=off`), or for a session that is no longer the chat session, none of this applies: its turns are read and searched as any session's. What it
  wrote while the store was off, or under code without this rule, stays drawn and searched after the store is back.
- **Results are keyed on the agent's permanent id** (the registry `sessions.json`, through each transcript's session id, so a
  `/clear`, a rename or a recycle does not split an agent) and shown by its **current name**, with a role badge. A
  subagent's entry is shown under its agent, marked *subagent*. A transcript the registry does not know shows as *session
  `<first 8>`*.
- **Roles are filled at read time**: the registry row's own role, else what stackshot answers for the name or an alias
  (`front`, `back`; the project's keeper is a mark on one front or back agent and reads with that agent's role, and any other role word reads as unknown), else the **unknown** bucket, which is never dropped. Nothing is written back to the registry.
- **The summary line** reads `32 matches for “zebra”, newest first · 1 h to Mon Jan 5th 02:08 UTC · searched in 0.4 s`. The server keeps the
  newest **200** matches and a warning says so when there were more (*Showing the newest 200 of N matches*); the page shows 25 at a time
  (*Show N more*). A search is cut at **20 s** and says so; two run at once, a third is refused (429) with a sentence.
- **A result opens the chat at the entry**, however far back it is, when the agent is running: the chat scrolls to it and outlines
  it for a few seconds. Each result carries `pos`, the byte offset of its line in the session's transcript, and `target`, the uuid
  to light. An entry within the chat's loaded tail (the last 200 messages) is scrolled to there; an older one opens the chat
  around it (`GET /api/s/<pid>/transcript?around=<pos>`, *Older messages*): older pages load as the chat is scrolled up, newer
  ones (`?after=<cursor>`) as it is scrolled down, and what the stream brings meanwhile waits until the newer pages meet the live
  end, where it goes in (each message once) and the chat follows the stream again; ↓ goes to the live end at once. A subagent's
  result opens the agent's chat at the Agent/Task tool call that started the subagent, found in the session's transcript through
  the call's tool_result (`toolUseResult.agentId`, or a progress line's `parentToolUseID`); when none is found it opens the chat at
  its end. An entry of an earlier conversation (before a `/clear`) opens the chat at its end with a status line saying why. An
  agent that is not running is not a link (*not running*).

Same access as every other `/api` route (sala-web has no login of its own; it listens on a unix socket behind the access proxy).
Tests: `tests/test_search.py` (the core over a fixture tree), `tests/test_search_api.py`, `tests/test_search_ui.py`.

