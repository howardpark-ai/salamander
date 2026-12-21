## Schedules

The Overview holds three tabs under the lane cards: **Agents** (the default, `/overview`; the sessions
table, whose first column reads *Agent*), **Machines** (`/machines`, *Machines*, below) and **Usage analysis** (`/usage`, *Usage analysis*, below). Search is not a tab: it is the sidebar's search box and a page of its own (*Search*, below). **There is no Schedules tab.** Scheduled jobs are the **Jobs** page (`/jobs`, below), a page of its own; an old `/schedules` address and an old `#schedules` link open it (a 302 on the server, a rewrite of the hash in `address.js`). This section describes the reading the Jobs page and the other readers draw from: every scheduled job of ours on the machine, as systemd and cron hold it (`schedules.py`, `GET /api/schedules`, which stays; `static/schedules-words.js` words the schedules); no database, nothing written. Each crontab line of the machine is a row on the Jobs page too, with no switch and no run history (a cron line has neither), and a job's flags, failure flow and lane note show in its open row and its page. Paragraphs below that speak of the tab, its sort, its *Flagged only* box or its Reload button describe the removed tab; the data they describe is unchanged, and the Jobs page draws what it needs of it.

**It draws at once, from the last reading, and refreshes
behind it, as the lane cards do** (`swr.py`): systemd is asked about every job with a few short commands, which
would be waited for on every open if the page did not draw first, and now the server keeps the last reading in memory and answers with it in a few milliseconds. A
request that finds the reading older than 30 s (`schedules.TTL`) starts one read in a thread and still answers at once, with the old
reading and `refreshing: true`; a second request while it runs starts no other. The reading carries `fetchedAt` (epoch ms, when it was read) and
`generated` (the same moment in the zone's words, which the tab's count line shows as *read Mon Jan 5th 14:07 UTC*). The very first
request after a restart has no reading yet: the answer is `pending: true` (the tab says *Reading the timers…*) and the read runs; the reading is kept in
memory only, because its *today* and *tomorrow* are counted from the moment it was read. **Agents updates live** as it always did; **Schedules asks
when the tab opens and when its own Reload button is pressed**, and while an answer says `refreshing` it asks again every 1.5 s (40 times at most, as the
lane cards do) and **replaces the table in one step when a reading with a new `fetchedAt` arrives**; an answer it already drew is not drawn again, and the
sort, the *Flagged only* box and the scroll position are untouched by a refresh. There is no standing timer, the Agents tab's polling does not
read it, and leaving the tab ends the follow-up. Reload asks for `?fresh=1`, which makes the reading due at once: the table
stays as it is and the new reading replaces it a moment later. A read that fails keeps the last reading and puts `error` on it (a plain sentence, never the
exception's text): the tab keeps its table and says *Could not read the schedules just now; showing the reading from …*.
The unit files are read with one `systemctl [--user] cat` for all the units of a scope, cut apart at each unit's
`# <path>` header; a unit the batch does not return is asked alone, as before, so a missing unit costs one call and never the others' text.

Only jobs that are ours are listed: a unit that a package ships (a file under `/usr/` or `/lib/`, in either scope: apt-daily,
fstrim, certbot…) is left out of the list and of every count, and the tab says so in one muted note (*N packaged system
timers hidden*, `counts.packaged` in the API). System timers (`systemctl list-timers` without `--user`) are listed when that
answers without sudo (`scope` in the API); otherwise the tab says they were left out.

**One table, sorted by a heading.** The columns, in order: **Job**, **Category**, **What it does**, **When**
(the schedule, the next run and the last run), **Lane**. A heading is a button that sorts the table by its column; a second click on the same heading reverses it (the
arrow beside the heading, and `aria-sort` on it, show which way). The default is **Category, then Job A-Z**. A tie (two jobs with the same
value in the sorted column) falls back to the category order and then the job's name, whichever way the sort runs; a job with nothing in the
sorted column (no category, no next run, no last run, no lane) comes last in both directions. Without a job-groups file (below)
there are no groups and nothing folds. Nothing drags, and the saved preferences `scheduleOrder` and `scheduleFolded` are gone (a
`PUT api/prefs` with them is refused).

**Groups** are yours to define, in `~/.config/salamander/job-groups.tsv`. Fields are separated by one tab, and `#` starts a comment
line. An invented example (`<TAB>` stands for the tab):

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
after them), and a job no pattern matches is under **Other**, last. A group with no job is not shown. A heading shows how many jobs
the group holds and, when any of them failed, *N failed*; clicking it opens or closes the group. Every group starts open. **Collapse all**
closes every group (**Expand all** once any is closed). What you opened or closed stays through a refresh until the page is reloaded. Inside a
group, failed jobs come first and then Job A-Z; a click on a column heading sorts inside each group by that column instead. The
file is read with each reading of the timers, so an edit shows on the next Reload (API: `groups`, and `group` on each timer).

**The Category is the job's own project**. It is the `X-Project=<scope/project>` line in the **service** unit's `[Unit]` section
(`schedules.py` `model_project`, API field `project`, `null` when absent), stored as the label an agent's name tooltip on the Agents tab shows
(*projects/demo-docs*, *work/docs*, *home/garden*), so the two tabs name a project the same way. A job gets it when it is added
(`sala job add --project`, `docs/units.md`) and the page holds no table that places a job: nothing in `schedules.py` or `jobs.js`
maps a name to a category, and the category order is read off the jobs on screen (the projects A-Z, a job with none last). A job with no
`X-Project=` shows "—" as its Category and is flagged `no project`. **Flagged only** hides the clean rows. The `SALA_UNIT_PROJECT_MAP` setting (`from=to` pairs, `schedules.py` `project_map`) shows a unit's `X-Project=` value under another category without editing the unit; unset, the unit's own value shows.

**What happens when a job fails** is one line under its project (API field `flow` on each timer, `schedules.py` `failure_flow`):

- **On failure: default**. The service has `OnFailure=sala-job-failed@%n.service` (`docs/units.md`, *A failed run reaches
  stackshot*) and nothing says otherwise. The default flow runs a failed job once more, and only a second failure opens an item.
- **On failure: default, no retry**. The job is not run again, and its first failure is reported. A (?) beside the line holds the
  reason; it opens on a click or tap and closes on a second one, a click elsewhere or Escape. The reasons: the table below says `0`,
  or is broken; the unit is a system unit; the service is not `Type=oneshot`; the user's `sala-watch.timer` is not active.
- **No failure alert**. The service has no such `OnFailure=`, so nothing hears that it failed.

The line is about the job, not about one run: a run that exits with status 78 is not run again, whatever the line says.

Which jobs are not run again is yours to say, in `~/.config/salamander/job-flow.tsv`. The tab only displays the file. One line a
rule, the fields separated by one tab: a shell pattern on the job's name (`NAME.service`, `NAME` or `NAME.timer`; case counts),
`0` (do not run again) or `1` (run again), the reason in English and the reason in Korean (both optional). The first line that
matches wins; blank lines and `#` lines are skipped. With no file, or no matching line, a job has the default. **One line of any
other shape, or a file that cannot be read (not UTF-8, a folder, a link to nothing), and no job is run again.** An invented example:

```
# pattern <TAB> retry <TAB> why <TAB> why in Korean
send-digest.service<TAB>0<TAB>A second run would send the message twice.
publish-*.service<TAB>0<TAB>A second run would publish twice.
```

Each row (the columns stack into a card on a phone, so the page never scrolls sideways):

- **Job**: the job's name (the script it runs is its tooltip).
- **Category**: the project, as a quiet chip (the full `X-Project=` value is its tooltip), and the line that says what happens
  when the job fails (above).
- **What it does**: the description, with the leading *name -* of the unit's `Description=` trimmed (`summary` in the API; `description`
  stays as written), and the flag chips (*failed*, *not in git*, *differs from git*, *no lane*, *no project*, *cron*..., one chip a kind,
  the reason only in the chip's tooltip) under it.
- **When**: three lines, one under the other (on a phone the card has one *When* label and the same three lines under it). The column
  sorts by the next run; the phone's sort menu offers *Next run* and *Last run* both.
  Line one: the schedule in plain words, with no zone label (the header line names the zone), computed from the raw systemd lines (`plain_schedule`, a pure function; `plain` in the API; the
  raw `On...` lines are the tooltip of the plain words, and `schedule` in the API):
  `OnUnitActiveSec=5min` is *every 5 min*, `OnCalendar=*:0/10` *every 10 min*, `*-*-* *:00,30:00` *every 30 min, at :00 and :30*,
  `hourly` *every hour*, `daily` *every day at 09:00*, `weekly` *every Monday at 09:00*, `monthly` *on the 1st of every
  month at 09:00*, `OnBootSec=1min` alone *once, 1 min after boot*, with `OnUnitActiveSec=5min` *every 5 min, first 1 min
  after boot*. A seconds field is read too: `*-*-* *:*:07` is *every minute, at :07*, `*:*:0/20` *every 20 sec*, `*:*:07/30`
  *every 30 sec, at :07 and :37*, `*:*:*` *every second*, a daily `15:30:45` *every day at 00:30:45*. Calendar times are read
  in the box's zone (`Etc/UTC`, or a zone the line names) and shown in the **`SALA_TZ` zone** (its own label, `UTC` when it is `Etc/UTC`), the weekday or day of the month moving with them
  across midnight; a line the function does not recognize shows as written.
  Lines two and three: *next* and *last* (the two words muted), each with the run's time. One format for every time in the column, in the `SALA_TZ` zone and with
  no zone label: *today 08:45*, *tomorrow 08:45*, *yesterday 08:45*, any other day *Sun Jan 11th 05:17* (ordinal suffixes 1st, 2nd, 3rd,
  4th, 11th-13th). The day is counted in the `SALA_TZ` zone, not the browser's or the box's: the server writes it as `when` beside `iso`
  and `text` in each of `next` and `last` (`schedules.py` `when_text`), at the moment it reads, so the words are as old as the reading
  (30 s at the most when the tab opens, then replaced). The ISO string with `+04:00` is the tooltip of the time, the raw `On...` lines the tooltip of the schedule words. A job
  that has not run says *not yet run since boot* in muted words. A failed or running result is added as a line under *last* (failed
  in red, running in the busy colour).
- **Lane**: the lane chip (below); a unit with no lane reads *not set*.

**In Korean** the *When* column and the descriptions read in Korean (`static/schedules-words.js`); English is the server's own text.
The server sends each schedule as data too (`plain_parts`) and the page words it; lines for the same days merge into one with all
the times, and a line the server cannot read shows as written. A job's Korean description comes from
`~/.config/salamander/job-descriptions.ko.tsv`, one job a line, the name (without `.timer`), a tab, the text (`#` starts a comment;
API field `summary_ko`). The jobs this repo ships have Korean in the page's own table, so the file is only needed for your own
jobs, or to reword a shipped one. A job with no Korean shows its English description.

The tab shows no link to the service or timer unit files, no script path and no *via* line (the API still sends `links`, `rendered` and
`unit_files`; the script is the name's tooltip). The user's crontab (`crontab -l`) is listed under the table, every line flagged
`cron: move to a timer`; no crontab is an empty list.

**On a phone** (760 px and narrower) the lane cards above the tabs fold into **one chip strip** (*<lane name> 40% · 10%*, *bedrock $12*,
*1 dormant*, read off the cards just drawn) that opens the cards when tapped and closes them when tapped again; the tabs fill the width; each
job row is a card with its Category chip beside the name; and a **sort menu** (a column choice and an ascending/descending button) sits above
the list and does the headings' work.

A timer's **last run** is the service's own start time, else the timer's `LastTriggerUSec`, else the newest journal entry of the
service (`journalctl [--user] -u <service> -n 1`; a boot clears the first two, so a weekly or monthly job would otherwise look
as if it never ran). With none of the three the row reads *last not yet run since boot* in neutral muted grey (`result.state`
`never`): it is not a failure, has no flag and is not counted as one.

- **The model lane** is the `X-Model-Lane=<lane>` key in the **service** unit's `[Unit]` section (systemd ignores `X-` keys;
  read from `systemctl --user cat <service>`, a comment line above it is fine, a drop-in's later value wins). The values:
  `subscription-1`, `bedrock`, `aws-platform`, `api`, `subscription-2`, `sdk`, `none`; the old `max` and `team` still read as subscription-1 and subscription-2 (`schedules.model_lane`). An optional `X-Model-Note=<text>` in the same section
  (for example `+ api key check when an api/sdk session runs`) is the tooltip of the lane chip (the chip column is too narrow
  for text), API field `lane_note` (`null` when absent); a missing note is never a flag.
  A unit of ours with no `X-Model-Lane` reads *not set* (muted italics, no chip) and is flagged `no lane`; only the declared value `none`
  is an outlined chip reading `none` (tooltip: declared: no model call), so the two cannot be mistaken for each other.
- **The links** (in the API only, as `links`; the page no longer shows them) are GitHub links, `https://github.com/<owner>/<repo>/blob/<branch>/<path>`, for the script, the service unit
  file and the timer unit file when each lives in a git repo with a GitHub `origin`: the unit file is resolved with `readlink -f`
  (`realpath`), the repo root with `git -C <dir> rev-parse --show-toplevel`, owner and repo from `git remote get-url origin`
  (https, `ssh://` and `git@github.com:` forms, a token or an ssh host alias in the URL dropped; the owner is whatever the
  remote says), the branch is `origin`'s default branch (`origin/HEAD`), else `main` or `master` if `origin` has it, else the
  checked-out branch.
- **A unit rendered from a template** is not loose. A unit file that is a regular file but whose **first line** is
  `# Rendered by <tool> from <template>.in …` (stackshot's `install.sh` writes `# Rendered by install.sh from
  units/example-job.service.in — edit the template, not this file.`; the pattern is `^#\s*Rendered by\s+\S+\s+from\s+(\S+\.in)\b`)
  shows as "rendered from `<template>`" with a link to the template, which is looked up under `~/stackshot` and the repo of
  the unit's script; with the template not found the row still says it was rendered, without a link.
- **A unit file copied from a repo** is in git. A provisioning step installs the owner's unit files from a separate repo as byte-identical copies, not symlinks. A plain unit file is
  looked up by its name among the files `git ls-files` lists in the owner's separate unit-file repo, `~/salamander`, `~/stackshot`, the render
  roots and the repo of the unit's script: a byte-identical tracked file counts as in git and is the row's link; a file of
  that name that differs from every such file is flagged `differs from git` (the reason names the git file; the row still
  links it); with no git source at all it keeps `not in git`.
- **The flags**, each a chip (one a kind) with its reason as the tooltip only: `failed` (the service's last run did not
  succeed: `ActiveState=failed` or a `Result` other than `success`), `not-git` (the service unit or the timer unit is
  neither a symlink into a git repo, nor rendered from a template, nor a copy of a tracked file; the reason names which and
  why), `git-differs` (a copy that differs from its git file), `no-lane` (no `X-Model-Lane=`), `bad-lane` (a value outside the
  list above), `no-project` (no `X-Project=`: the job has no Category), `no-service` (the timer's service unit is not loaded), `cron` (every crontab line). The header counts each
  reason once per row (`counts.byReason`).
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

