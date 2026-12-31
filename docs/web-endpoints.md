# sala-web endpoints

Moved out of the docstring of `web/src/sala_web/app.py`; the text is unchanged.

sala-web: a web UI for the Claude Code sessions in tmux on this machine.

```text
Endpoints (all read-only except /api/upload, PUT /api/prefs and POST /api/read, which write to the state dir, /api/profile/*, which write beside sala's config, /api/s/<pid>/send, whose
only write to tmux is a paste plus Enter into that session's own pane, or one digit or Escape answering a numbered dialog
open there, or, when the request carries the text it saw in the pane's input box, Ctrl+U (End, Delete) emptying that box first (the outbox does the
same for text it finds in the box, and keeps that text in <state dir>/outbox-cleared.jsonl), POST /api/s/<pid>/stop, whose only write to tmux is Escape (and Ctrl-C) into that session's pane while a `!`
command runs there, POST /api/s/<pid>/send-now, whose only write to tmux is Ctrl+X Ctrl+S into that session's pane while a message waits
behind one running step, and POST /api/spawn, which queues a new session through sala's operation queue, `sala op spawn`, and makes
none itself):

  GET  /                          the page (v3; /?arg=<tmux session> redirects to /terminal first; under SALA_WEB_PATH_PREFIX, to <prefix>/terminal)
  GET  /s/<name>, /overview,      the same page: each view of it has an address of its own (static/address.js): a session, the sessions overview (every live
       /machines,                 session's role, status, model and lane, with account usage and API spend above them) and its other tabs, a lane's details,
       /usage, /lane/<id>,        the New session page and its quick form, the search results and the Harness page (/harness). /list is a relative 302 to overview; /schedules is a relative 302 to jobs. /s/ with no name is a 404. An
       /new, /side, /search,      address of before (/#s=<name>, /#sessions) reaches the server as "/" and the page rewrites it to the view's path. The page's
       /harness, /chat            <base> climbs back to the app's root from a deeper path. /chat is its chat view (the strip and panel, the kept-back replies)
                                  with a chat session set (SALA_CHAT_SESSION), and a relative 302 to `./` with none; /s/<chat session> is the same session as a
                                  plain session view (every turn, no strip)
  GET  /v3, /v3/<path>,           the addresses of before (the page served under /v3, and an earlier page under /old): a relative 302 to the same path
       /old, /old/<path>          without the prefix, the query kept
  GET  /terminal                  the full-size terminal: ttyd's page in a frame filling the window, ?arg=<tmux session> (static/terminal.html)
  GET  /api/chat                  the data of the session's entry and strip, and of nothing else:
                                  {configured, session, name, present: live|sleeping|absent, busy, keptToday, keptTodayFloor, keptLines (how many
                                  kept-back lines the session's own view draws today, which also counts a turn he then spoke into), waiting (his moves:
                                  stackshot's Your move list, else the board feed), motion (the rows of the "Answer in preparation" band: the open promise records, one row for each of
                                  his messages, and the held replies: [{id?, text, state, sent, mid?, answer?, pressable?, reply_head?, n?, reqs?}], a row of two or more records listing them in reqs, promiserows.py), count (the length of motion: the header number, the page counts nothing itself); with no
                                  session set just {configured: false} (read-only; it sends nothing, the composer uses /api/s/<pid>/send)
  POST /api/chat/rendered         the page's report of what the chat view put on a visible screen (chatrendered.py): {"items": [{"id", "kind", "text"}, ...]}
                                  (a row: {"kind": "row", "at", "text"}), at most 100 and 64 KB -> {"ok": true, "written": n}; each message once for the
                                  configured chat session (never named by the body) in <sala state>/chat-rendered.log. 404 with no chat session, 400 for a bad
                                  body, 413 too large, 429 over 60 reports a minute, 403 cross-origin, 415 without application/json
  POST /api/chat/open             a click on a "Reply ready" row: a waiting send or a peer's held reply is a stored draft that is never drawn: with a live session it
                                  types ONE prompt carrying the drafts, their written times and the open promises, asking for `sala chat send --tapped N` -> {ok, again: false, opened,
                                  message: {state, id}}; being written: {ok, again: true}; no session: {uuid, items: [], session: false, draft: true}, nothing sent.
                                  Otherwise a click on the head row (chatopen.py): {"uuid"} of the held reply; only the head of the held queue (409 names the oldest, 404 not held).
                                  With a live chat session it types ONE prompt through the outbox (cid "open-<uuid>": a double click is one turn): `[open-reply <8 of the uuid, or a store id whole>]`,
                                  the time now, one sentence of instruction and the original messages the reply answered (read as /api/chat/ready does), quoted, cut to 800
                                  characters, at most 25, markers neutralized, and asks the session to end with the addressed marker naming those ids. The held reply is superseded
                                  (<sala state>/chat-superseded.log): it leaves the queue, its row closes and it is never drawn. The turn it types releases no held reply and is not the
                                  owner's last message. -> {ok, again: false, opened, message: {state, id}}; opened already: {ok, again: true}, no new turn. A sleeping,
                                  dead or unlisted session, or a reply that answered nothing: /api/chat/ready's body, nothing sent, nothing superseded. 404 with no chat session, 400
                                  for a bad body, 413 too large, 415 without application/json, 403 cross-origin, 429 over 60 clicks a minute (a bucket of its own)
  GET  /api/chat/ready?uuid=      what a held reply answered (chatrecord.ready_items): the reply's delivery event in the chat record, the inbox messages it addressed ->
                                  {uuid, session, items: [{id, text, ts, src, frm}], no_addresses}; `ts` is the received time (epoch ms), `text` is cut to 800 characters with
                                  an ellipsis, `session` says whether the chat session exists now (a sleeping or dead one counts). Read-only, sends nothing. 404 with no chat
                                  session or no such reply, 400 for a bad uuid
  GET  /api/chat/session?also=    the session rows the chat view reads in place of the list: the chat session's, and those of the names `also` gives (at most 20:
                                  the sessions a held message waits for) -> {sessions: [a row of /api/sessions]}; a name that is not running is left out
  GET  /api/chat/thread           the chat session's own thread (chatthread.py, whose docstring is the rule): the owner's messages and the replies to them and
                                  nothing else, ?n=200 with at most one of ?before=, ?after= and ?around= as the transcript route takes them (400 on a bad one)
                                  -> {session, messages, offset, before, start, busy, cards} (an older, newer or around page carries that read's own paging
                                  keys in place of offset); {configured: false} with no session set. The session is the configured one alone: nothing of the
                                  request names a session. ?replies=1 adds the rest of a reply (the page's layer sends it): sent images, asked questions,
                                  an API error's line and an interrupt. ?entry=<pos>[&session=<claude session id>] (alone) gives the one message at a Search
                                  result's line, kept back or not, from the session's transcript or another of its folder -> {session, messages: [it] or [], entry: true}.
                                  Read-only. changed: {id: {by, at, folded, waiting}} names the sent messages a later one replaced (deliveryqueue.py)
  GET  /manifest.webmanifest      the web app manifest (the page is installable as an app; static/manifest.webmanifest)
  GET  /sw.js                     the service worker, at the root so its scope is the whole site (static/sw.js)
  GET  /mockup/<n>                the old address of a design page (mockup.py): a 302 to the canvas on the board when SALA_CANVAS_FORWARD is on and
                                  <n> is a plain number, else 404 (405 for any method but GET and HEAD); every answer under /mockup carries the
                                  headers of mockup.py (a sandbox Content-Security-Policy, nosniff, Referrer-Policy no-referrer); nothing is stored
                                  or read here; behind the same sign-in as the rest of the site (the proxy's)
  GET  /op/<id>                   the log of one `sala op` operation (oplog.py; <log dir>/salamander-op-<id>.log, the last 256 KB, text/plain;
                                  charset=utf-8; 404 for any other address under /op, a missing log, a link or a file that is not a regular
                                  one; 405 for any method but GET and HEAD): shown as the file is, not parsed or redacted, behind the same
                                  sign-in as the rest of the site (the proxy's); every answer under /op carries Cache-Control private,
                                  no-store, nosniff, Referrer-Policy no-referrer and a Content-Security-Policy of default-src 'none'; sandbox
  GET  /api/config                settings the page needs (terminal URL prefix, the title-bar suffix, the scopes, the zone) and the page's
                                  version and its style sheets' (pageversion.py: hashes of the files' content, not of their times)
  GET  /sessions                  redirects to ./overview (the overview was its own page before it moved into /)
  GET  /api/sessions              live sessions grouped by project; each carries "unread_count" (the replies a front
                                  agent has written since the owner opened it, at most 10; the sidebar's orange count) and
                                  "unread" (count > 0); unread.py; and "agentId" (sala's permanent id for the agent,
                                  from the registry's sessions.json: the key of the saved agent order) with its
                                  "aliases", when the registry has a row for it
  POST /api/read                  {"name"}: the owner opened that session, so its read marker moves up to its latest reply (a Slack agent has none: moved false)
                                  (state_dir/read-state.json, so the phone and the desktop agree; unread.py)
  GET  /api/overview              the same sessions as flat rows in sidebar order, each with the model and effort its
                                  pane runs now (its command line, else sala's record, else its latest reply; a bare
                                  alias resolved to the exact version as the claude binary it runs resolves it) and its
                                  "board": the board whose project record lists the agent (the home board's name, read live
                                  from stackshot's roles; two joined with " + " if two records list it; "none" if none does)
                                  ?cached=1 answers at once with the newest answer the server holds (read now when it
                                  holds none), with "asOf" (epoch ms, when it was read) and "stale" (older than 10 s);
                                  the page asks it first, then asks afresh
  GET  /api/lane-names            the lanes' display names as sala says them (lanenames.py): {"lanes": [{"code", "display", "aliases"}]},
                                  from `sala lane names --json`, else the lane-names.json sala writes in its state dir, else the
                                  codes alone (display = code); this app holds no display name of its own, and the page reads each
                                  lane's name here (static/shared.js laneLabel)
  GET  /api/quota                 each account lane's (subscription-1, subscription-2) usage limits (a lane sala's dormant record lists, lane-state.tsv
                                  in sala's state dir, comes back as {"lane", "dormant": {reason, since}[, "plan"][, "fetchedAt"]}
                                  and is asked nothing; its fetchedAt, epoch ms, is the last good reading kept in
                                  state_dir/quota-<lane>.json, absent when it has none; every card's last line,
                                  "updated 7 min ago", is this answer's fetchedAt and says "updated unknown" without one;
                                  the per-use lanes below keep their spend when dormant), from Anthropic's usage endpoint: the last
                                  answer at once, refreshed in the background every 5 minutes and kept in
                                  state_dir/quota-<lane>.json (swr.py; reads the lane's sign-in token, never refreshes,
                                  writes or keeps it); a failed refresh keeps the answer with "error", "errorKind"
                                  (rate_limited | failed | sign_in) and "nextTry", backing off per lane (a 429 as its
                                  Retry-After says), the wait saved so a restart keeps it
  GET  /api/credit                what the API key (metered and sdk lanes) spent today and this month in the SALA_TZ zone (local time when unset), from the
                                  Admin API's cost and usage reports (GET only): the last answer at once, refreshed in
                                  the background every 15 minutes and kept in state_dir/api-spend.json (swr.py). Asked the
                                  same when the lane is dormant: the answer then also carries "lane": "api" and
                                  "dormant": {reason, since}, and the card shows the figures beside the reason. With no
                                  api row in lane-state, a refusal in the shared API-credit record (apicredit.py) gives the
                                  same lane and dormant (reason "credit used up")
  GET  /api/bedrock-key          the temporary Bedrock key card (bedrockcard.py): {"on": false} unless SALA_BEDROCK_SM_CARD is on or dormant (no call to AWS);
                                  dormant {on, label, state: "dormant"} (no call to AWS);
                                  else {label, line, region, pricesAsOf, today, since, state, ...}, state ok (models, total: today, week, lastWeek, month and lastMonth,
                                  each {in, out, cacheRead, cacheWrite, usd, partial}, and the period starts), pending, not_connected or cant_read (reason denied, refused, timeout, nocli, failed).
                                  The CloudWatch read (aws CLI, credentials file and profile only) is kept in memory 5 minutes, a failure 60 seconds
  GET  /api/spend                month-to-date spend of the aws-platform and bedrock lanes as an ESTIMATE AT LIST PRICES,
                                  counted from this machine's own Claude Code transcripts (spend.py; no AWS or Anthropic call):
                                  {"month", "since", "lanes": [{"lane", "configured", "monthUsd", "calls", "models": [{model,
                                  usd, calls}], "sessions": [{name, sessionId, usd, share, live}], "unpriced", "unmatched"}]};
                                  a lane the dormant record lists keeps its figures (nothing is asked for them) and its entry gains
                                  "dormant": {reason, since}; before the first count it is just {"lane", "dormant"}. The last answer at once,
                                  refreshed in a thread every 5 minutes and kept in state_dir/spend-aws.json (swr.py; the
                                  per-file read cache is spend-scan.sqlite3, the live lane sightings spend-lanes.json); "pending"
                                  until the first count lands, "error" in plain words when it cannot be counted.
                                  The aws-platform entry also carries "api_limit": {limit, tier, pausedUntil, emailDate, fetchedAt,
                                  org, stale, staleDays, pauseEnded} or null: the limit Anthropic's threshold emails announce, from
                                  the file the briefing job keeps in sala's state dir (spend.py read_api_limit; null when it is
                                  missing or unreadable)
  GET  /api/account               the signed-in account of this request (account.py), asked of the sign-in proxy with the request's gate cookie:
                                  {"email": addr | null, "source": bool} (+ "signOut", "switch": the menu rows' paths, when source; a browser's /app-signin/signout?to=sign-out and ?to=switch, which redirect on to the configured proxy paths; both /app-signin/signout for the app's own session; every path starts with SALA_WEB_PATH_PREFIX when one is set); source is false (SALA_ACCOUNT_SOURCE
                                  unset, the default) -> no call, email null. Read-only, no-store; a source that fails is a null email
                                  With an address, "name" too: the display name saved for it, else the part of the address before the @
  PUT  /api/account/name          {"name": text}: save the display name of the signed-in account of this request (the sidebar header shows it); one line, at most
                                  40 characters; "" takes the saved name away. Kept in state_dir/prefs.json under the address (displayNames); 403 when not signed in (never 401: signin.js takes that for the proxy's).
                                  PUT /api/prefs does not take displayNames, and GET /api/prefs does not give them
  GET  /api/usage?week=<0|1|2>    the Overview's Usage analysis tab (usage.py): what the Claude Code replies on THIS machine cost, at list prices, over one weekly
                                  range (0 = the running week, 1 and 2 = seven days back each; a week runs from one weekly reset of the subscription lane to the
                                  next), counted from the transcripts under ~/.claude/projects and each second login's folder, subagents included (no AWS or Anthropic
                                  call): {"week", "tz", "tzLabel" (KST), "resetKnown", "generated", "anchor", "weeks": [{id, start, end, startKst, endKst, days, current,
                                  total, billed, replies}], "lanes": [{code, label, billing, flat, known, quota: {percent, resetsAt} | null}], "fields": ["day", "lane",
                                  "model", "project", "agent", "folder", "usd", "replies", "tokens"], "rows": [[...one value per field...]] (tokens = [input, cache
                                  write 5m, cache write 1h, cache read, output], kept on record, never shown), "sameHours", "unpriced", "prices": {asOf, unit, models}}.
                                  No message text, prompt or secret. The last saved count at once: a visit never counts. The count is a job of its own, every 30 minutes
                                  (contrib/sala-web-usage-count, usage_job.py), saved in state_dir/usage-answer.json (the drill-down's records in usage-replies.json,
                                  the per-file read cache in usage-scan.json) and read in again here when the job has written a newer one; ?fresh=1 (the Reload
                                  button) starts one more, in a thread. "noCount" when none was made yet, "pending" and "refreshing" while a Reload's count runs,
                                  "error" in plain words when a count failed (the last count stays)
  GET  /api/usage/digest?week=<0|1|2>   the Usage analysis tab's Digest view (usage_digest.py): the same week in 1 to 7 plain sentences written by code (no model call)
                                  from the cached count above (no second scan): {"week", "now", "generated", "tz", "tzLabel", "resetKnown", "scope" (only this
                                  machine's sessions are counted), "range" {startKst, endKst, end, current} | null, "sentences": [...]}; "pending" (no sentences) before the
                                  first count, "noCount", "refreshing" and "error" as /api/usage; ?fresh=1 as above; a bad week is a 400
  GET  /api/usage/replies?week=<0|1|2>&<dimension>=<value>…   Explorer's drill-down (usage.py): the single replies behind a filter of that week, newest first, at most
                                  `cap` (200; ?limit=<n> asks for fewer): {"week", "generated", "tz", "tzLabel", "fields": ["time" (KST), "day", "lane", "model",
                                  "project", "agent", "folder", "usd"], "rows": [[…]], "total" (every reply that matches), "usd" (their dollars), "shown", "capped", "cap"}.
                                  A dimension (day, lane, model, project, agent, folder) may be given once or several times (alternatives); one not given matches anything.
                                  Read from the records the last count left in memory, no transcript is opened; "pending" until the first count has landed (also right after a
                                  restart, which makes a count due), "error" in plain words when there is none and the count failed; a week other than 0 to 2 is a 400
  GET  /api/jobs                  owner only: the jobs of `sala job list` on this machine and the other fleet machine (read over ssh, 4 s connect, 15 s overall, kept 30 s; the peer is SALA_JOBS_PEER, else the first plain word of SALA_FLEET_HOSTS): {"machines": [{"machine", "state" (ok | unreachable | unreadable | off | pending | stale), kept?}], "jobs": [{name, view (mine | server), tab (recurring | condition | oneoff | history), use, use_ko, machine, state (on | off), switchable, held, lane, owner, group, schedule, plain_parts, next, last, kind (timer | cron), flags, flow, lane_note, stale, readonly, safety?, copies (each with its own switchable)}], "groups": [{title, title_ko}], records?}; view and tab come from the job records (`client.py get jobs --all`, jobrecords.py; `records` is pending or unreadable when they are not read, and every row is then mine, recurring); a viewer who does not see every board gets only the machines of their rows (the first entry stays, without its name); a crontab line is a row with kind "cron", no switch and no run record; rows marked `readonly` come from SALA_JOBS_WINDOWS_HOSTS and SALA_JOBS_STATUS_FILE, and a source that stops answering keeps its last rows marked `stale`; jobs.py, jobsources.py
  POST /api/jobs/<job>/switch     owner only: body {"state": "on" | "off", "machine"?, "confirm"?}; runs `sala job on|off <job> --by <signed-in owner>`, the verb itself, on this machine or, over ssh, on the other fleet machine (200 {"ok", "job", "machine", "state", "message"}; 404 an unknown job or machine; 400 a bad body; 409 refused by the verb, or a safety job switched off without "confirm": true; 502 {"code": "unreachable" | "older" | "door"} the other machine, or a second user's job command, did not confirm)
  POST /api/jobs/<job>/run        owner only: body {"machine"?}; runs `sala job run <job> --by <signed-in owner>` the same way (200 as above with "state": "run")
                                  a row a VM sends (SALA_CARD_PEERS jobs=) is pressed on that VM alone; there the peer key, only while SALA_PEER_JOBS is on, serves these two and GET /api/jobs/<job>/runs for its own jobs, with the owner's address in X-Sala-Peer-User (docs/web-proxy.md, *The peer key*)
  GET  /api/schedules             every scheduled job on this machine, from the last reading of systemd and cron (schedules.py; served at once and read
                                  again in the background once it is 30 s old, swr.py: "fetchedAt" (epoch ms), "refreshing", "pending" before the first
                                  reading, "error" when a read failed and the last stays; ?fresh=1 makes it due now; memory only, no database): {"generated", "timezone" (SALA_TZ, "" = local), "tzLabel", "timers":
                                  [{scope (user | system), name, service, description, summary (it without a leading "<name> — "), project (X-Project= of the service unit, null when absent), runs {command, script, line}, schedule
                                  (the timer's On… lines as written), plain (the schedule in plain words, times in the SALA_TZ zone), next and last {epoch, iso (with the zone's offset), text} (null for none),
                                  result {state: ok | failed | running | never | unknown, text}, lane (X-Model-Lane= of the
                                  service unit, null when absent), lane_note (its optional X-Model-Note=, null when absent), links {script, service, timer} (GitHub, null when
                                  not in a GitHub-backed repo), unit_files, flags [{code, text}]}], "cron": [{schedule, command,
                                  flags}], "counts": {timers, cron, flagged, byReason, packaged (the package-shipped timers left out of the list)}, "scopes": {user, system} (whether each
                                  scope's timers could be listed without sudo)}. Only jobs that are ours are listed. The flag codes: failed,
                                  no-service, not-git, git-differs, no-lane, bad-lane, no-project, cron
                                  Each timer row also has "record": the newest line of the job's run record ({result: ok | failed | skipped, summary, reason, start[, item]}), null when it has none.
  GET  /api/schedules/<job>/runs  one job's run history (jobruns.py), owner only, read only, never cached, read at each request in a thread; <job> is the timer's name without ".timer",
                                  a name that is not a job on this machine and has no record file is a 404. {"job", "source": "record" | "logs" | "none", "runs": [{start, end} (zone times, end null when
                                  unknown), seconds, result (ok | failed | skipped | unknown), exit (null from logs), summary, reason (a failure's last line), item ("" when the run names none), source}], newest first. "record": the job's own
                                  file <state folder>/job-runs/<unit>.jsonl, written by lib/jobrun.py (the last 100 are sent); "logs": a job with no record, read from its journal (the last 30 runs, one per systemd
                                  invocation; no exit status); "none": no record and nothing in the journal. Text is clipped and has secrets starred; nothing is written and no notification is sent
  GET  /api/cards                 the peer key (SALA_PEER_KEY_FILE, _2; not the read-only one) or an admin: this machine's fleet-card numbers for another
                                  machine's page, {"schema": 1, "written" (epoch s), "cards": {quota, credit, spend, jobs, machines}}, each cut to the
                                  fixed list of cardfields.py (docs/web-proxy.md, *The fleet cards' numbers*; a card with no reading yet is absent).
                                  GET alone: a query parameter or a body is a 400, another method a 405 (403 with the peer key). cardfeed.py
  GET  /api/machines              the Overview's Machines tab (machines.py), stackshot's last readings, read from its state folder at each
                                  request (nothing written, nothing asked of GitHub or a machine): {"generated" (epoch s), "tzLabel", "updated"
                                  (epoch s of the versions file, null when there is none), "machines": {"ok", "reason",
                                  "cards": [{name, alert, rows: [{package, version, state: latest | update | offline | unknown, text}],
                                  alerts: [{kind: setup | update, detail, tip}], follow: {kind: publisher | follows | self | unknown, text, tip}}]}}.
                                  A source that is missing or unreadable gives "ok": false and a "reason" in plain words, still 200
  GET  /api/harness               the Harness page (harness.py): the rules sessions follow and the harness that enforces each, from the JSON file
                                  $SALA_HARNESS_CATALOG names (default: .local/share/sala/harness-catalog.json under the home
                                  folder), parsed at each request, never written: {"ok", "path", "generated_at", "rows": [{harness, rule, kind,
                                  lead (null when none), where, strength}], "skipped" (rows left out for a missing harness or rule), "reason" (when
                                  ok is false: no catalog file yet, not valid JSON, ...)}. Still 200 when the file is missing or bad
  GET  /api/search                the Overview's Search tab (search.py): ?q=<words, every one must be in the same entry; "quoted" = a phrase>
                                  &hours=<N, default 24> | &from=&to= (epoch s, or 2026-11-01T09:00 in the page's zone; at most a year), switches 1/0: front, back, sub
                                  (subagents), unknown (a role nobody knows) default on; messages, tools default on; output, thinking default off.
                                  Plain case-insensitive substrings over ~/.claude/projects/**/*.jsonl, subagents included, read-only; no
                                  parameter is a path. -> {"words", "from", "to", "fromText", "toText", "matches" (all that pass the switches),
                                  "shown", "cap" (200), "capped", "timedOut" (stopped at deadlineS and sent what it had), "files" {scanned,
                                  inRange, all}, "counts" {agents: {front, back, sub, unknown}, content: {messages, tools, output, thinking}}
                                  (what each box would add, given the other group's switches), "elapsedMs", "results": [{agent (the
                                  registry's permanent id, else session:<Claude session id>), name (its current name), role (front | back |
                                  unknown), sub, kind, tool, session, uuid, ts, when, at, snippet: [[text, 1 if it matched]], pos, target}],
                                  newest first}. pos: the byte offset (a line's start) to open the agent's chat at (GET transcript?around=)
                                  and target: the uuid to light there: the entry's own, or for a subagent's entry the Agent/Task call in
                                  the session's transcript that started it (pos null when that call was not found).
                                  The retired sessions' chats that /api/retired/<ref>/transcript serves are searched too; such a result
                                  has "retired": true, "agent" the session's registry id and "session" the conversation's id. The archive
                                  (retired-chats/) is asked for on its own, ?archive=1: its files alone, with its own deadline, one at a
                                  time and outside the two searches' slots, stopped when the asker leaves; "archive": true in that answer,
                                  and "archived" in the ordinary one says there is an archive to ask.
                                  400 with a sentence for a bad query or range, 429 when two searches already run
  GET  /api/lanes/<id>            a lane's details page: {"lane", "record", "state", "error"}. record = the lane's
                                  row of sala's lane table (`sala lane --json`, read each time; provider, client, org,
                                  project, billing, payment, plan, account, credential = how it signs in, region), every
                                  value plain text with any file path taken out (lanes.py); state = {"state": "active" |
                                  "dormant" (with reason and since, from lane-state.tsv; for the api lane with no row there,
                                  from a refusal in the shared API-credit record, with "source": "refusal") |
                                  "not set up" | "unknown"};
                                  a table sala cannot print gives record null and error (a plain sentence), still 200;
                                  404 when the table has no such lane (sdk reads as api), 400 for a malformed id
  GET  /api/board-items           each live session's open stackshot items, from stackshot's client API (the page's reader
                                  is the New session page's board item picker)
                                  read with this machine's token (board.py): {"sessions": {<name>: {"items": [{id,
                                  subject, needs, waiting, held, url[, mover, wait, expected_by, overdue, step]}],
                                  "waiting": n}}}, waiting = the mover is the owner (without a mover: needs
                                  lists "decision" and the item is not held), the fields in brackets passed through
                                  from stackshot's one rule for an item that waits;
                                  the last answer at once, one round of reads per
                                  minute in the background (4 at a time, the live sessions only), kept in
                                  state_dir/board-items.json (text only, never the token); "error" a plain string when
                                  the board cannot be read
  GET  /api/v3/item/<key>         one board item for the v3 item panel (itempanel.py), <key> the item's number, ?ref=<the reference as written, for an item of another board>: {key, title, state,
                                  mover, needs, ask, step, brief, description, canvases: [{number, title, url}], updated} (a missing
                                  field is empty), plus "stale": true when the board could not be read and the last copy is
                                  answered; 404 no such item, 400 a key that is no number, 502 {"ok": false, "error": a sentence}
                                  for the board unreachable, slow or refusing; read only, no-store
  GET  /api/v3/canvas/<n>         one canvas for the item sheet's inline view (previewpanel.py): {number, title, html, csp}, read from the board of the item named by ?ref=
                                  (a listed other board with its own token, else the home board); 404 unknown canvas, 400 a bad number or reference, 502
                                  {"ok": false, "error"} for anything else; 3 s, kept 5 s; read only, no-store
  GET  /api/colors/combos         the color tool's saved combinations (colors.py): stackshot's one list on the
                                  account, not cached: {"combos": [{id, name, values: {the 14 colors}, saved, via}], "max"};
                                  a failure is {"error": a sentence, "field": the field at fault | null} (400 bad body, 403,
                                  409 list full, 413; 502 stackshot unreachable or refusing the token; 503 no setup on this
                                  machine or the list unreadable)
  POST /api/colors/combos         {"name", "values": {the 14 colors, #rrggbb}} -> the list; a name already there (case ignored)
                                  is replaced in place; this server adds the sender label, the browser sends and sees no token
  POST /api/colors/combos/delete  {"id"} -> the list (an unknown id is not an error)
  GET  /api/s/<pid>/transcript    the last n parsed messages (?n=200), with `before` (a byte offset into the transcript:
                                  the cursor for the page before them) and `start` (true: the file's start was reached);
                                  ?before=<cursor> gives the n messages that end before it instead (400 on a bad cursor);
                                  ?around=<cursor> (a line's start: a Search result's pos) gives about n/2 messages before that line
                                  and the rest from it on, with `before`/`start` and `after` (the cursor for the next newer page)/`end`
                                  (true: the end of the file is in); ?after=<cursor> gives the n messages from it on, `after` and
                                  `end`. One of before, around and after; each cursor is checked the same way (400 when bad).
                                  For the chat session (SALA_CHAT_SESSION) alone, and not with ?all=1 (the plain session view at
                                  /s/<name> asks every turn, as for any session), the turns its owner did not start are kept back
                                  (chatkeep.py; web/docs/spec/chat-session.md, *The chat session in sala's own view*): each is ONE message {uuid,
                                  role "kept", ts, blocks [], kept: {src: {kind, name}, what, did, open}} in place of its lines, a page holds
                                  whole turns (every cursor is the start of a turn), and a turn he started is whole. A page may also
                                  hold {uuid, role "kept", gone: true}: the line of that uuid is withdrawn (its reply was for him).
                                  A reply of that session that links a /mockup/<n> page of this site or a claude.ai artifact also
                                  carries `cards` (chatkeep.with_cards, chatpage.cards's rule): [{kind: "mockup" | "artifact",
                                  url, title, n (mockup only)}], at most 6, each address once; nothing is fetched
  GET  /api/s/<pid>/stream        SSE: "version", "reset" with the last 200 messages, then "append", "status" and "live" events
                                  (also ?all=1: every turn, none kept back; the chat session's carry the same kept lines as its transcript: a kept message sent again with its
                                  uuid replaces the first, one with "gone" withdraws it; a reply that links a mockup or an artifact
                                  carries its `cards`, as in the transcript).
                                  "live" is the pane of a running `!` command: Claude Code writes a `!` command's
                                  output to the transcript only when the command ends (2.1.312: no record before) and its pane
                                  keeps the input box, so the stream looks at the pane (a capture every 2 s, every 0.75 s while
                                  one runs). A `!` command runs when the line `! <command>` is the nearest turn above the input
                                  box, a "ctrl+b ... run in background" line or an elapsed-time line ("+N lines (Ns)", "(Ns)", "Running… (Ns)") is under it, and "esc to
                                  interrupt" is on the screen. It sends {"running": true, "command", "uuid", "text"} (plain text
                                  below the command's echo, the last 40 lines, the hint, the counter, rules and footer cut; uuid
                                  only when the transcript has the command's <bash-input> record) whenever the text changes, and
                                  {"running": false} when the pane no longer shows it. A reply or a model's own Bash call that
                                  shows "esc to interrupt" is not one. A stream that opens or reconnects during a command sends
                                  it right after its "reset"; a client that does not know the event ignores it.
                                  An open stream is asked every 2 s what /api/stream asks (the sign-in, the proxy key on the key
                                  door, the owner check), and ends on a no
  GET  /api/stream?watch=<topics>&page=<id>[&pid=<pid>&backlog=0[&all=1]][&name=<session>][&lane=<id>]
                                  SSE: an open page's one stream, in place of its timers (static/live.js). With pid it
                                  carries that session's events as GET /api/s/<pid>/stream does. For each watched topic it says
                                  "changed" {"topic", "doc"}: once at the open, then when the answer of the route the topic stands
                                  for differs, with that answer as "doc" (with z=1, a large one as "z": gzipped JSON in base64),
                                  so the page asks nothing for it. With no "doc" (the read failed, or a render through the view
                                  door) the page reads the route, as a page does with a server that sends none. A rows change is looked for every 2 s in the
                                  files the list is made of (and the list read every 10 s for what only tmux knows), and is said
                                  at most once in 10 s. Topics: rows (/api/sessions), chat (/api/chat), board
                                  (/api/board-items), config (/api/config), push (/api/push, owner), dialog, logincard (owner,
                                  switch) and usagecard (owner, switch) (each of these three needs pid), outbox (needs name, no
                                  pid), overview (/api/overview, looked for and limited as rows), lane (/api/lanes/<id>,
                                  owner, needs lane), thread (the chat session's newest page of /api/chat/thread; with that
                                  session's pid), quota, credit, spend, bedrock (/api/bedrock-key) and gone (/api/push/gone,
                                  owner). lane, the usage cards and gone are read again after a minute (the cards after 2 s while
                                  the server refreshes them; gone also when the notifier's state file changes). The first "doc" a
                                  stream carries comes from a read begun after it opened. "version" names in "carries" the topics
                                  whose answer this stream brings. A topic keeps its route's guard, asked at the open, every 2 s
                                  and before each "doc"; a request that is signed in no more ends the stream. Before a notification goes, with no page known to be visible, the
                                  owner's stream with a `page` id says "changed" {"topic": "here"} and the page answers with POST
                                  /api/push/presence; a stream that gets no answer in 5 s holds nothing back (a render through the
                                  view door is not asked). Also "version" at the open and "ping" every 15 s. The server does not end the stream; a stream that
                                  opens again is told every topic. 404 for a pid that is not live
  POST /api/s/<pid>/stop          {} -> Stop for a running `!` command (the same pane check): Escape into that session's own pane
                                  and, if the command still runs a second later, Ctrl-C -> {"ok", "sent": ["Escape"[, "C-c"]]}.
                                  409 and nothing sent when no `!` command is running (or the pane is not the session's), 403
                                  cross-origin, 415 without application/json
  POST /api/s/<pid>/send-now      {} -> Claude reads the messages waiting in the terminal's queue now (all of them): Ctrl+X Ctrl+S
                                  into that session's own pane, which moves the one running step to the background -> {"ok": true}.
                                  409 with the reason as "error" and nothing pressed unless the screen and the transcript both show
                                  that state (sendnow.py: refused with text in the input line, a dialog, no step that can go to the
                                  background, a reply still being written, a `!` command, a subagent's screen) or when the chord was
                                  pressed in that pane less than SEND_NOW_WINDOW ago, 403 cross-origin, 415 without
                                  application/json; every refusal also has a "code", by which the page words it in its language
  GET  /api/image/<sid>/<uuid>/<i>/<j>   an image block from a transcript: png, jpeg, gif or webp by the line's media type
                                  (any other type is the 404 of no image), with nosniff and a Content-Security-Policy of
                                  default-src 'none'; sandbox, as on the two image routes below
  GET  /api/file-image/<sid>/<uuid>/<i>/<k>   the k-th file of the SendUserFile call at block i of a transcript line,
                                  when it is an image under the home directory or /tmp/claude-<uid> (sentimages.py:
                                  png, jpeg, gif or webp by its first bytes, 15 MB at most, no hidden or secret-named
                                  path); the URL names a place in the transcript, never a path
  GET  /api/md-image/<sid>/<uuid>/<i>/<n>   the n-th local image (![caption](/abs/path.png) or ![caption](~/path.png)) in
                                  the markdown of the assistant text block i of a transcript line, with the rules of
                                  file-image; a refusal is a 404 whose "error" says why (the page shows it where the image
                                  would be); the URL names a place in the transcript, never a path
  POST /api/upload                raw body -> stored under uploads/: an image (Content-Type image/png|jpeg|gif|webp) under a
                                  random name; any other file (?name=<its name>) streamed to disk, 500 MB at most, as
                                  uploads/<random folder>/<its name made safe> -> {"ok", "name", "path", ...}
  POST /api/upload/chunked        ?name=&size= -> {"ok", "id", ...}: opens a file sent in pieces (the page does so over 32 MiB; a proxy in
                                  front may refuse a body over 100 MB). PUT /api/upload/chunked/<id>?offset=N appends one piece (64 MB
                                  at most; another offset is a 409 with "held"), GET gives {"held", "size"}, POST finishes (the single
                                  POST's answer, once the declared size is held), DELETE ends it. Same name, size, disk and empty
                                  rules and the same access as POST /api/upload; an abandoned one is swept after a day
  GET  /api/upload/<hex>/<name>   the owner's only. A stored file read back, with byte ranges (200, 206, 416): a video (.mp4 .m4v
                                  .webm .mov) inline, any other file as a download; <hex> is the 32 lowercase hex characters of
                                  its folder; a bad reference is a 400 and a missing file, or a path leaving uploads/, a 404
  GET  /api/profile               the owner's only, as are the four below (web/src/sala_web/routes_profile.py): {"ok", "name", "custom",
                                  "defaultName", "nameMax", "removable", "canBack"} of the chat session (SALA_CHAT_SESSION; 404 with none)
  POST /api/profile/picture       raw body, image/jpeg|png|webp (415 otherwise, SVG included), 4 MiB at most -> decoded, turned upright,
                                  cropped to a 512 px square and stored as a JPEG with no metadata, beside sala's config.
                                  DELETE goes back to the hand-placed picture, else the letter; POST /api/profile/picture/back shows the one before (409 with none)
  POST /api/profile/name          {"name"} -> the name shown for the chat session, 10 characters at most; "" goes back to the setting
                                  (SALA_CHAT_NAME). The session's own name does not change
  POST /api/call-record           the owner's only. A phone app's record of a voice call, a zip (Content-Type application/zip,
                                  500 MB at most) -> stored 0600 under <sala's state dir>/call-records/ as
                                  call-<time received, UTC>-<digest of its contents>.zip -> {"ok", "name"}; the same record
                                  sent again answers with the name it already has
  POST /api/app-error             the owner's only. The Android app's page-load error (application/json, 1 KB at most; a
                                  main-frame network error, an HTTP 5xx, a start timeout): {"kind": load-error | http-error |
                                  start-timeout | reload-after-send-failed, "code", "path", "app", "sdk", "retry", "t_client"}.
                                  Rebuilt from checked fields only (no free text; "path" is cut to its route shape: a segment is
                                  kept only when it is a fixed word of a route this app registers, else it is :id), stamped with the server's time and appended to
                                  <sala's state dir>/app-errors.jsonl (0600, 1 MB, one rotation to .1) -> 204. At most one stored
                                  report per 30 s and 20 per day; a refused report is a 204 too, so the app never retries
  GET  /api/app-error             the owner's only. {"days": 7, "total", "kinds", "codes", "paths", "last"}: counts of the last
                                  7 days by kind, code and path shape, and the last 20 stored lines as written
  GET  /app-update/latest         the owner's only, as the app's other calls, except on the app-only door (a request the proxy marked
                                  `X-Sala-Door: app`, exactly that value) and on the key door with the right proxy key
                                  (`X-Sala-Door: key`), which need no sign-in. The Android app's update check -> {"versionCode",
                                  "versionName", "size", "sha256"} from <sala's state dir>/app-update/latest.json (read on every
                                  request); 404 {"error": "none published"} with no file, 503 for a file that is no publication
  GET  /app-update/apk            the package, <sala's state dir>/app-update/app.apk, as application/vnd.android.package-archive
                                  with its Content-Length, streamed; 503 (no bytes) when its size or SHA-256 is not the one
                                  latest.json names or it is missing
  POST /api/s/<pid>/send          {"text", "uploads": [names, as /api/upload returned them]} -> paste the stored paths and
                                  the text into the pane, then Enter (with a dialog
                                  open: an option number or "esc" is sent as that one key)
  GET  /api/outbox/<name>         the messages the server holds for a session (outbox.py): {"messages": [{id, state, reason, ...}]}
  POST /api/outbox/<name>         {"text", "uploads", "cid"?} -> typed at once when the pane can take it, else HELD and typed when it can,
                                  in order (a dialog is open, the terminal's box holds text, no input box, asleep, no pane); a lone option
                                  number or "esc" over a dialog is pressed at once; a `!` command is refused (400: it goes through /send); a body with a
                                  "reply" field is refused (400).
  POST /api/outbox/<name>/<id>/cancel   take a held or failed message back (409 tooLate once it is typed). A queued one (sent to a
                                  busy pane, not yet read) is taken back too: Up pulls the pane's whole queue into the input box, the
                                  others are cleared out and sent again in order. Text already in the input line is cleared first (and
                                  kept, as before a send; the Up is pressed only into a line read empty). Text the Up brought that is
                                  none of those messages is kept as a failed message. A box with a long paste drawn folded ("[Pasted
                                  text #1 +5 lines]", or "[Pasted text #1]" for one long line), or with rows out of view above, counts as
                                  read only when it holds the messages the popAll lines name, in their order, up to its end (a fold fits a
                                  message that is folded that way), and nothing else; with rows out of view, every message typed lately
                                  must have its line too, and what was in view is logged. A box that can not be read whole is left as it
                                  is, its messages failed with their text (a notice says the taken-back one may be in it too), and the
                                  sender waits until the line is empty. 409 busy when the pane can not do that now (a message typed moments ago
                                  that the transcript does not show yet, a dialog, a line that can not be cleared, a queue that does not
                                  read back as sala's, an upload in it, an Up that took nothing back, or an Up that can not be confirmed:
                                  then those messages are failed with their text kept); 409 tooLate when the session already took it
  POST /api/outbox/<name>/<id>/edit     {"text", "uploads"}: withdraw it (a queued one as in cancel), then the new text joins at the end (409 as
                                  above); a reply stays a reply to its line
  GET  /api/push                  {active}: whether any browser or app has notifications on (notify.py); owner only, as the four below
  GET  /api/push/key              {publicKey}: the VAPID public key, made with its private half on the first ask (<state dir>/push-vapid.pem, mode 600)
  POST /api/push/subscribe        {subscription, lang, app}: this browser's push subscription (app true: the Android app's), kept in
                                  <state dir>/push-subscriptions.json (mode 600) -> {ok, saved}; saved is false for a phone browser while the app has one
  POST /api/push/unsubscribe      {endpoint}: removes it; GET /app-signin/signout (the app's: no ?to=) by an identified owner removes every app (device=app) subscription too
  GET  /api/push/gone             {gone}: the tags of the notifications withdrawn lately (pushwithdraw.py); owner only
  POST /api/push/presence         {page, visible}: a page says whether it is visible; nothing is pushed while one is (it expires by itself)
  GET  /api/prefs                 the page's saved preferences (scopeOrder, groupOrder, sessionOrder, collapsed,
                                  laneOrder, agentsGroup, agentsFolded, showAll, showSleeping, unreadOnly, showTools, v3Advanced, shellHeight, lang)
  PUT  /api/prefs                 merge the given keys into them (state_dir/prefs.json, written atomically)
  POST /api/shell/open            make sure the Shell drawer's tmux session (SALA_SHELL_SESSION, default sala-shell) exists (a plain login bash in ~)
  POST /api/shell/keys            {"key"}: one key of the drawer's key row into the shell session, from a fixed list of key names
  POST /api/shell/keylog          a JSON list of at most 50 key and composition events from the Shell's terminal frame (32 KB at most) ->
                                  {"ok", "n"}: n kept, one JSON line each in state_dir/shell-keylog.jsonl (0600, 256 KB at most, the
                                  newest half kept past it; keylog.py). It records which non-character keys were pressed and when,
                                  and that IME activity happened and when, never which letter keys: a key is kept only from a list of
                                  names (Alt, HangulMode, Process, Enter, F5 ...) and codes (AltRight, Lang1 ...), never a typed character
                                  or a letter, digit or punctuation key's code; an IME event (key Process, Unidentified, Dead or
                                  Compose, isComposing, keyCode 229) is stored with keyCode 0 and shift false, and its code only if it
                                  names a non-character key (Lang1 ...), else "", whatever the client sent; a composition event is only {t, type}, never the composed text; every field is
                                  checked and an event with any other shape or field is dropped; 400 for a
                                  body that is not such a list, 403 cross-origin, 415 not JSON, like the other POSTs
  GET  /api/spawn/options         what the New session form offers (spawn.py): the project pages (key, title)
                                  read from stackshot's pages checkout, the page dirs, the lanes a session can be spawned
                                  on, the effort levels, the name and mandate limits
  GET  /api/spawn/suggest         ?project=<key>&role=back|none[&prefix=<agent-name prefix>][&new=1] (or ?side=1&fork_of=<agent> | &project=<key>) -> {"name"}, from `sala spawn --suggest-name`
  GET  /api/spawn/item            ?id=<name#N, as ops#9023 or board#N | board-tmp-box#N | sN> -> {"ok", "item", "project", "owner", "status"} from stackshot's item-facts:
                                  what the Discuss link (side?<id>) prefills a side conversation's form with
  GET  /api/spawn/projects        ?scope=<one of the scopes>|all[&q=<text>] -> the scope's listed projects (all: every
                                  scope's, each row with its own scope), and with q its hidden matches too, from
                                  stackshot's `GET /client/projects` (projpick.py)
  POST /api/spawn/project         {"key", "scope", "title"?} -> starts stackshot's `post project` (a new project and its gbrain
                                  page; minutes) as a job: 202 {"job"}
  GET  /api/spawn/project/job     ?id=<job> -> {"state": running|done, "elapsed", "status", "result"}
  POST /api/spawn/project-list    {"key", "scope"?} -> stackshot's `post project-list` (a hidden project listed again)
  POST /api/spawn/project-agent   {"project", "name", "role", "front", "mandate"} -> stackshot's `post project-agent` (the
                                  agent added to the project before its session starts); the label is always `sala-web`
  POST /api/spawn                 {"project", "role" (back: a project's lead, or none: a session with no agent role, nothing registered), "name", "mandate"?, "lane"?, "model"?, "effort"?} (a side conversation:
                                  {"side": true, "fork_of" | "project" + "item" + "agents"?, "name"?: blank = suggested, ...}) -> `sala op spawn …
                                  --from sala-web --words "<name>, via the sala web form: …"`, an argv list, the mandate as
                                  a file under state_dir/mandates/; 202 {"op"} when queued, 409 with "code" not-listed (the
                                  REGISTER line and register command), no-page or refused (the queue's reason), 400 for a shape the backend
                                  would refuse too. The one write to sala: the form is the only way this app makes a session
  POST /api/start                 {"name", "project", "model"?, "lane"?, "effort"?} -> a session with no agent role, nothing else accepted; the one way another
                                  machine's page starts one here (?host=, web/docs/spec/peers.md); 200 {"op"} when queued, 409 with the reason
  GET  /api/start                 ?op=<id> -> {"op", "state", "result"} of a start the page queued; 404 for any other operation.
                                  With no ?op: {"lanes", "efforts", "models", "defaults": {"lane", "model", "effort"}}, this machine's own
  GET  /api/sleeping/<name>/transcript
                                  a sleeping session's conversation from its file on disk, as /api/s/<pid>/transcript gives a live one's
                                  (?n, ?before, ?around, ?after); 404 for a name that is not asleep, no messages and "path": null when its file is not found
  GET  /api/retired/<ref>/transcript
                                  a retired session's conversation, read only (?n, ?before, ?conv: 0 the newest, or a conversation's id; "chats" says how many
                                  have a file); 404 for an unknown, live or sleeping one, no messages and "path": null with no file
  POST /api/wake                  {"name", "how"?: "send"|"button"} -> `sala op wake --only NAME --from sala-web --words "<owner>, via the sala web page: …"`
                                  for a sleeping session (a message sent to one wakes it, and so does its Wake button; opening one does not); 202 {"op"} when
                                  queued, 200 "awake" when the name is not asleep (nothing queued), 409 with the queue's reason, 502 when sala cannot be run, 400 for no name
  GET  /api/spawn/status          ?op=<id> -> the queued operation's state from sala's own marker (queued, running, waiting,
                                  done, stuck, …) and its result line; while it is queued, also what it waits behind
                                  ("behind": [{op, verb, arg, state}], "behind_line": "Waiting behind 2 retires …");
  GET  /api/tty-auth              204 for the owner, 403 for anyone else: the proxy's question before /tty/ (with no shell of its own, a server not in
                                  the screen role also answers 403 unless X-Forwarded-Uri names an address that cannot reach /tty:
                                  docs/web-proxy.md, *No shell on the page server*; with SALA_OWNER_EMAILS set, or a
                                  board server named in SALA_SIGNIN_CHECK_URL, every route but the sign-in's doors and the public
                                  files is the owner's: access.py); 401 first for a request naming the emergency cookie with no live session or identity
                                  (signin_guard.py)
  POST /api/debug/<kind>          a record, or a list of them, from a page -> one JSON line each in
                                  state_dir/<kind>-debug.log (temporary; debuglog.py): "timing", where a page
                                  load's milliseconds went (timingdebug.py); 204
  GET  /api/debug/<kind>          the log's last 200 lines (?n=) as text/plain, for a curl on the unix socket; the
                                  timing log as one readable line a record (?raw=1 for the JSON lines)
```
