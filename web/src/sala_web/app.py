"""sala-web: a web UI for the Claude Code sessions in tmux on this machine.

Endpoints (all read-only except /api/upload, PUT /api/prefs and POST /api/read, which write to the state dir, /api/s/<pid>/send, whose
only write to tmux is a paste plus Enter into that session's own pane, or one digit or Escape answering a numbered dialog
open there, or, when the request carries the text it saw in the pane's input box, Ctrl+U (End, Delete) emptying that box first (the outbox does the
same for text it finds in the box, and keeps that text in <state dir>/outbox-cleared.jsonl), POST /api/s/<pid>/stop, whose only write to tmux is Escape (and Ctrl-C) into that session's pane while a `!`
command runs there, POST /api/s/<pid>/send-now, whose only write to tmux is Ctrl+X Ctrl+S into that session's pane while a message waits
behind one running step, and POST /api/spawn, which queues a new session through sala's operation queue, `sala op spawn`, and makes
none itself):

  GET  /                          the page (v3; /?arg=<tmux session> redirects to /terminal first)
  GET  /s/<name>, /overview,      the same page: each view of it has an address of its own (static/address.js): a session, the sessions overview (every live
       /schedules, /machines,     session's role, status, model and lane, with account usage and API spend above them) and its other tabs, a lane's details,
       /usage, /lane/<id>,        the New session page and its quick form, the search results, and the Harness page (/harness). /s/ with no name is a 404. An
       /new, /side, /search,      address of before (/#s=<name>, /#sessions) reaches the server as "/" and the page rewrites it to the view's path. The page's
       /harness, /chat            <base> climbs back to the app's root from a deeper path. /chat is its chat view (the strip and panel, the kept-back replies)
                                  with a chat session set (SALA_CHAT_SESSION), and a relative 302 to `./` with none; /s/<chat session> is the same session as a
                                  plain session view (every turn, no strip)
  GET  /v3, /v3/<path>            the addresses the page had before it was served at the root: a relative 302 to the same path without the prefix, the query kept
  GET  /old/, /old/<view>         the old page, still served and linked from nowhere (the next stage deletes it with its tests): the same views at the same
                                  paths under /old/ (<html data-ui="old">; static/address.js puts "old/" in front of every view's path); a bare /old is a 302 to `old/`
  GET  /terminal                  the full-size terminal: ttyd's page in a frame filling the window, ?arg=<tmux session> (static/terminal.html)
  GET  /api/chat                  the data of the session's entry and strip, and of nothing else:
                                  {configured, session, name, present: live|sleeping|absent, busy, keptToday, keptTodayFloor, keptLines (how many
                                  kept-back lines the session's own view draws today, which also counts a turn he then spoke into), waiting (his moves:
                                  stackshot's Your move list, else the board feed), motion (the session's own `sala motion` lines, what it has promised to
                                  report back: [{text, at: when first set}], motion.py), mine (its done lines, the owner's "my turn" list:
                                  [{text, at, done: when marked done, link (the result's address, when given), jump (a transcript cursor for
                                  transcript?around= of the first reply at or after done, when no link)}]); with no
                                  session set just {configured: false} (read-only; it sends nothing, the composer uses /api/s/<pid>/send)
  POST /api/chat/motion/confirm   {"text", "at"} -> the owner's confirm of a done line in "my turn" (motion.py confirm): the line is removed
                                  -> {"ok": true}. 409 when no such done line (not done, or already confirmed), 404 with no chat session,
                                  400 for a bad body, 403 cross-origin, 415 without application/json
  POST /api/chat/rendered         the page's report of what the chat view put on a visible screen (chatrendered.py): {"items": [{"id", "kind", "text"}, ...]}
                                  (a row: {"kind": "row", "at", "text"}), at most 100 and 64 KB -> {"ok": true, "written": n}; each message once for the
                                  configured chat session (never named by the body) in <sala state>/chat-rendered.log. 404 with no chat session, 400 for a bad
                                  body, 413 too large, 429 over 60 reports a minute, 403 cross-origin, 415 without application/json
  GET  /api/chat/thread           the chat session's own thread (chatthread.py, whose docstring is the rule): the owner's messages and the replies to them and
                                  nothing else, ?n=200 with at most one of ?before=, ?after= and ?around= as the transcript route takes them (400 on a bad one)
                                  -> {session, messages, offset, before, start, busy, cards} (an older, newer or around page carries that read's own paging
                                  keys in place of offset); {configured: false} with no session set. The session is the configured one alone: nothing of the
                                  request names a session. ?replies=1 adds the rest of a reply (the page's layer sends it): sent images, asked questions,
                                  an API error's line and an interrupt. ?entry=<pos>[&session=<claude session id>] (alone) gives the one message at a Search
                                  result's line, kept back or not, from the session's transcript or another of its folder -> {session, messages: [it] or [], entry: true}.
                                  Read-only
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
                                  {"email": addr | null, "source": bool} (+ "signOut", "switch": the menu rows' paths, when source); source is false (SALA_ACCOUNT_SOURCE
                                  unset, the default) -> no call, email null. Read-only, no-store; a source that fails is a null email.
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
                                  No message text, prompt or secret. The last saved count at once: a visit never counts. The count is a job of its own, once a day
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
  GET  /api/schedules             every scheduled job on this machine, from the last reading of systemd and cron (schedules.py; served at once and read
                                  again in the background once it is 30 s old, swr.py: "fetchedAt" (epoch ms), "refreshing", "pending" before the first
                                  reading, "error" when a read failed and the last stays; ?fresh=1 makes it due now; memory only, no database): {"generated", "timezone" (SALA_TZ, "" = local), "tzLabel", "timers":
                                  [{scope (user | system), name, service, description, summary (it without a leading "<name> — "), project (X-Project= of the service unit: the job's category, null when absent), runs {command, script, line}, schedule
                                  (the timer's On… lines as written), plain (the schedule in plain words, times in the SALA_TZ zone), next and last {epoch, iso (with the zone's offset), text} (null for none),
                                  result {state: ok | failed | running | never | unknown, text}, lane (X-Model-Lane= of the
                                  service unit, null when absent), lane_note (its optional X-Model-Note=, null when absent), links {script, service, timer} (GitHub, null when
                                  not in a GitHub-backed repo), unit_files, flags [{code, text}]}], "cron": [{schedule, command,
                                  flags}], "counts": {timers, cron, flagged, byReason, packaged (the package-shipped timers left out of the list)}, "scopes": {user, system} (whether each
                                  scope's timers could be listed without sudo)}. Only jobs that are ours are listed. The flag codes: failed,
                                  no-service, not-git, git-differs, no-lane, bad-lane, no-project, cron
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
                                  /v3/s/<name> asks every turn, as for any session), the turns its owner did not start are kept back
                                  (chatkeep.py; web/README.md, *The chat session in sala's own view*): each is ONE message {uuid,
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
                                  it right after its "reset"; a client that does not know the event ignores it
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
  POST /api/s/<pid>/send          {"text", "uploads": [names, as /api/upload returned them]} -> paste the stored paths and
                                  the text into the pane, then Enter (with a dialog
                                  open: an option number or "esc" is sent as that one key)
  GET  /api/outbox/<name>         the messages the server holds for a session (outbox.py): {"messages": [{id, state, reason, ...}]}
  POST /api/outbox/<name>         {"text", "uploads", "cid"?, "reply"?} -> typed at once when the pane can take it, else HELD and typed when it can,
                                  in order (a dialog is open, the terminal's box holds text, no input box, asleep, no pane); a lone option
                                  number or "esc" over a dialog is pressed at once; a `!` command is refused (400: it goes through /send).
                                  "reply" ({"text", "at"}, a done line of the chat session as GET /api/chat sent it) makes the message a reply
                                  to that line: it is typed with the line quoted in front of it, is never pressed as a key, and once taken
                                  (not failed) removes that done line and no other (400: another session, a slash command, a bad shape).
                                  With "ready" in it ({"text", "at", "ready": <seconds the row became ready>}: a tap on a ready row, the text the
                                  header and the English sentences static/waiting.js readyTapText makes; outbox.READY_TAP; a turn of the older shape, with
                                  the Korean word and question, still names its line) the message is the turn that asks the
                                  session to answer about that line from live reads; the page draws no bubble for it: kept like any message
                                  (queued while the session works, withdrawn by a cancel) and the line
                                  is removed only when the session has read the turn. A second tap on a line whose turn waits or was read gives that
                                  turn's own answer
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
  GET  /api/sleeping/<name>/transcript
                                  a sleeping session's conversation from its file on disk, as /api/s/<pid>/transcript gives a live one's
                                  (?n, ?before, ?around, ?after); 404 for a name that is not asleep, no messages and "path": null when its file is not found
  POST /api/wake                  {"name", "how"?: "send"|"button"} -> `sala op wake --only NAME --from sala-web --words "<owner>, via the sala web page: …"`
                                  for a sleeping session (a message sent to one wakes it, and so does its Wake button; opening one does not); 202 {"op"} when
                                  queued, 200 "awake" when the name is not asleep (nothing queued), 409 with the queue's reason, 502 when sala cannot be run, 400 for no name
  GET  /api/spawn/status          ?op=<id> -> the queued operation's state from sala's own marker (queued, running, waiting,
                                  done, stuck, …) and its result line; while it is queued, also what it waits behind
                                  ("behind": [{op, verb, arg, state}], "behind_line": "Waiting behind 2 retires …")
  POST /api/debug/<kind>          a record, or a list of them, from a page -> one JSON line each in
                                  state_dir/<kind>-debug.log (temporary; debuglog.py): "timing", where a page
                                  load's milliseconds went (timingdebug.py); 204
  GET  /api/debug/<kind>          the log's last 200 lines (?n=) as text/plain, for a curl on the unix socket; the
                                  timing log as one readable line a record (?raw=1 for the JSON lines)
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import html as htmllib
import json
import logging
import os
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Mount, Route, request_response
from starlette.staticfiles import StaticFiles

from . import board as B
from . import chatkeep as CK
from . import chatpage as CP
from . import chatrendered as RN
from . import motion as MO
from . import chatthread as CTH
from . import yourmove as YM
from . import itempanel as IP
from . import wheresight as WS
from . import colors as CLR
from . import apicredit as AC
from . import appgoogle as AG
from . import appsignin as AS
from . import account as ACC
from . import owner as OW
from . import credit as CR
from . import debuglog as DL
from . import keylog as KL
from . import lanedays as LD
from . import lanenames as LNM
from . import lanes as LN
from . import lanestate as LS
from . import machines as MCH
from . import itemref as IR
from . import mockup as MK
from . import harness as HX
from . import modbox as MB
from . import oplog as OL
from . import outbox as OB
from . import readyauto as RA
from . import pageversion as PV
from . import projpick as PP
from . import quota as Q
from . import schedules as SCH
from . import search as SRC
from . import scopes as SC
from . import sendnow as SN
from . import spend as SPD
from . import sentimages as SI
from . import sessions as S
from . import spawn as SP
from . import timingdebug as TD
from . import tz as TZ
from . import tmuxio as T
from . import transcript as TR
from . import unread as UR
from . import vouch as VCH
from . import usage as USG
from . import usage_digest as USGD
from .config import SESSION_NAME_RE, SHELL_SESSION, Settings, brand_suffix, chat_name, chat_session, help_session, log_dir, owner_name, ready_auto, said_vouch, sala_setting

STATIC = Path(__file__).parent / "static"
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
# on every answer that carries a session's image: whatever the bytes are, a browser opening the URL shows an image or nothing
IMAGE_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}
UPLOAD_RE = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp)$")
UPLOAD_MAX_AGE_DAYS = 30
# Any other file: stored as uploads/<32 hex>/<safe name>, the folder random per upload, the name the file's own
# made safe by safe_upload_name(); the reference the page sends back is "<hex>/<name>" (valid_file_ref()).
UPLOAD_DIR_RE = re.compile(r"^[0-9a-f]{32}$")
UPLOAD_NAME_MAX_CHARS = 120
UPLOAD_NAME_MAX_BYTES = 240   # a file name is 255 bytes at most on ext4; 120 non-ASCII letters would not fit
UPLOAD_PARTIAL = ".partial"   # what a file is called while it streams in; a safe name never starts with a dot
UPLOAD_PARTIAL_MAX_AGE_S = 86400
UPLOAD_CHUNK = 1024 * 1024    # written to disk in pieces of this size
UPLOAD_DISK_CHECK_EVERY = 64 * 1024 * 1024
TAIL_N = 200
SEARCH_PARALLEL = 2           # transcript searches that may run at once (each reads a lot; a third is refused with a sentence)
SEARCH_DEFAULT_HOURS = 24
DUP_WINDOW = 20.0  # seconds: an identical send to the same pane inside this is a double submit
SEND_NOW_WINDOW = 5.0  # seconds: a send-now for a pane inside this of the last press there (another page's) is refused
MOD_SEND_MAX = 16_000      # characters a message may have to go in through the pane's mod (measured to 5 KB; a longer one is pasted as before)
MOD_ENTER_WAIT = 1.5       # seconds the box is watched after the Enter for it to stop holding the message
MOD_ENTER_POLL = 0.15
READY_AUTO_TICK = 3.0         # seconds between two looks at the chat session's ready rows (readyauto.py)
OUTBOX_TICK = 1.5             # seconds between two looks of the outbox's sender at the messages it holds (a new message wakes it at once)
OUTBOX_GAP = 0.4              # seconds after a message went in before the next is tried (the pane clears its box)
TAKE_BACK_WAIT = 8.0          # seconds the take-back waits for the transcript and the input box to show the Up took the queue (the answer is a busy after it)
TAKE_BACK_LINE_WAIT = 12.0    # seconds a take-back waits, before its Up, for the transcript line of a message just typed (then busy; mostly ~2.5 s, seen up to 10.4)
TAKE_BACK_LINE_POLL = 0.5     # seconds between two looks for it
LINE_PATIENCE = 120.0         # seconds a typed message with no line holds a take-back; past it none is expected (a command the CLI runs at once writes none)
TAKE_BACK_UNCONFIRMED = "taken back into the input line, which could not be confirmed; nothing was sent again; check the terminal"
PULLED_BACK = "the message was pulled back into the terminal's input line and not sent; check the terminal"
TAKE_BACK_UNREAD = ("the terminal's input line could not be read whole after the take-back; nothing was sent again and the line was left as it is; "
                    "check the terminal")
TAKE_BACK_STILL_THERE = ("this was taken back, but it may still be in the terminal's input line, which could not be read whole and was left "
                         "as it is; Enter there would send it, and no new message goes in until that line is empty; check the terminal")
TAKE_BACK_STRAY = ("this was in the terminal's input line after the take-back and is none of the messages taken back; it was not sent; "
                   "check it, then Edit to send it")
OUTBOX_GIVE_UP = 30 * 60      # a held message whose session is not listed, or whose pane is not found, is failed (its text kept) after this long
PREFS_MAX_BYTES = 64 * 1024
PREFS_MAX_GROUPS = 500
PREFS_DEFAULTS = {"scopeOrder": [], "groupOrder": [], "sessionOrder": [], "collapsed": [],
                  "laneOrder": [], "agentsGroup": "", "agentsFolded": [], "showAll": False, "showSleeping": False, "unreadOnly": False, "showTools": False, "v3Advanced": False, "shellHeight": 300, "lang": "en",
                  "displayNames": {}}   # displayNames: signed-in address (lower case) -> the name its header shows; set only by PUT /api/account/name, never by PUT /api/prefs
NAME_MAX = 40       # characters of a display name
PREFS_LISTS = ("scopeOrder", "groupOrder", "sessionOrder", "collapsed", "laneOrder", "agentsFolded")
PREFS_BOOLS = ("showAll", "showSleeping", "unreadOnly", "showTools", "v3Advanced")
PREFS_AGENT_GROUPS = ("", "status", "lane", "role")   # how the Agents list is grouped ("" is the plain list); the page's AGENT_GROUPS (static/shared.js)
PREFS_LANGS = ("en", "ko")        # the interface languages (static/i18n.js); English is the default
SHELL_HEIGHT_RANGE = (120, 4000)   # px, the Shell drawer's height on a wide screen; the page keeps it inside the window
SSE_RETRY_MS = 1000           # EventSource reconnect delay after the stream drops (a restart)
LIVE_EVERY = 0.7              # seconds between two captures of a pane that runs a `!` command (the stream's "live" event: one tick of its 0.75 s loop)
LIVE_LOOK_EVERY = 2.0         # ... when none was seen running: a look at the pane for one (Claude Code 2.1.312 does not record it in the transcript)
STOP_WAIT = 1.0               # seconds between Stop's Escape and its Ctrl-C (sent only if the command still runs)
GRACEFUL_SHUTDOWN_S = 8       # longest send (paste, wait for the image chips, Enter) finishes; streams end at once
SD_LISTEN_FDS_START = 3       # systemd socket activation passes the listening socket as fd 3


def _git_commit(start: Path | None = None) -> str:
    """The short commit of the checkout this process was started from ("" outside one). Read once at start: it names
    the Python code running, which only a restart changes. git finds the checkout itself, walking up from the package's
    directory (`git -C`): sala-web is web/ of the salamander repo (Wed Oct 14th 2026), whose .git is above web/, so a
    look for web/.git (what this did when web/ was a repository of its own) would find nothing there."""
    try:
        out = subprocess.run(["git", "-C", str(start or Path(__file__).resolve().parent), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


SALA_VERSION_TIMEOUT = 5.0   # seconds `<sala> --version` may take


def _read_sala_version(cmd: list[str]) -> str:
    """What `<sala> --version` prints, its first line trimmed to 40 characters; "" when the command is missing, fails, times out or prints
    nothing. The output is decoded with replacement, so no output makes it raise. The command runs in a process group of its own, which a
    timeout kills whole: a child that inherited the pipe cannot hold the read past the timeout."""
    try:
        proc = subprocess.Popen([*cmd, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except (OSError, ValueError):
        return ""
    try:
        out, _ = proc.communicate(timeout=SALA_VERSION_TIMEOUT)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return ""
    if proc.returncode != 0:
        return ""
    lines = out.decode("utf-8", "replace").strip().splitlines()
    return " ".join(lines[0].split())[:40] if lines else ""


class SalaVersion:
    """The version line of /v3 (api/config `salaVersion`). The command runs once, at the first read after the server starts (the page's first
    load; a server that is never asked never runs it), and again in the background when a read finds the last one older than `every`
    seconds. A read after the first never waits for the command and never starts it twice at once."""

    def __init__(self, cmd: list[str], every: float = 600.0, clock=time.monotonic, read=_read_sala_version, spawn=None):
        self._cmd, self._every, self._clock, self._read = cmd, every, clock, read
        self._spawn = spawn or (lambda fn: threading.Thread(target=fn, daemon=True).start())
        self._lock = threading.Lock()
        self._busy = False
        self._text = ""
        self._at: float | None = None

    def _attempt(self) -> str:
        """One reading; a reading that raises counts as an empty one, so a failure waits `every` seconds like any other result."""
        try:
            return self._read(self._cmd)
        except Exception:
            return ""

    def _refresh(self) -> None:
        text = self._attempt()
        with self._lock:
            self._busy = False
            self._text, self._at = text, self._clock()

    def get(self) -> str:
        with self._lock:
            if self._at is None:   # the first read: inline, under the lock, so that two first requests run the command once
                self._text, self._at = self._attempt(), self._clock()
                return self._text
            due = not self._busy and self._clock() - self._at >= self._every
            if due:
                self._busy = True
        if due:
            self._spawn(self._refresh)
        return self._text


def _systemd_listen_fd() -> int | None:
    """fd 3 when systemd passed exactly one listening socket to this process (socket activation), else None."""
    pid, fds = os.environ.get("LISTEN_PID"), os.environ.get("LISTEN_FDS", "0")
    for k in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):  # not for the children (tmux, the roles command)
        os.environ.pop(k, None)
    if pid != str(os.getpid()):
        return None
    try:
        n = int(fds)
    except ValueError:
        return None
    if n != 1:
        if n > 1:
            print(f"sala-web: systemd passed {n} sockets; expected 1", file=sys.stderr)
        return None
    return SD_LISTEN_FDS_START


def _bound_path(fd: int) -> Path | None:
    """The unix path the listening socket on `fd` is bound to (socket activation), or None."""
    try:
        s = socket.socket(fileno=os.dup(fd))
    except OSError:
        return None
    try:
        name = s.getsockname()
    except OSError:
        return None
    finally:
        s.close()
    return Path(name) if isinstance(name, str) and name.startswith("/") else None


def link_compat_sockets(settings: Settings, own: Path) -> list[tuple[Path, Path]]:
    """Keep the old socket paths working (Settings.compat_socket, compat_ttyd_socket): each old path whose parent
    directory exists becomes a symlink to the socket it stands for (this app's own, `own`; ttyd's), so a proxy that
    still points at the old path reaches the new one. A stale socket or an older link at the old path is replaced;
    anything else there (a file, a directory) is left alone and reported. Returns the links made."""
    made = []
    for old, target in ((settings.compat_socket, own), (settings.compat_ttyd_socket, settings.ttyd_socket)):
        if old is None or old == target:
            continue
        if not old.parent.is_dir():
            print(f"sala-web: {old.parent} does not exist; the old socket path {old} is not linked", file=sys.stderr)
            continue
        try:
            st = old.lstat()
        except FileNotFoundError:
            st = None
        except OSError as e:
            print(f"sala-web: cannot look at {old}: {e}", file=sys.stderr)
            continue
        if st is not None:
            if not (stat.S_ISLNK(st.st_mode) or stat.S_ISSOCK(st.st_mode)):
                print(f"sala-web: {old} is neither a socket nor a link; left alone", file=sys.stderr)
                continue
            if stat.S_ISLNK(st.st_mode) and os.readlink(old) == str(target):
                made.append((old, target))
                continue
        try:
            tmp = old.with_name(f".{old.name}.{os.getpid()}")
            with contextlib.suppress(FileNotFoundError):
                tmp.unlink()
            os.symlink(target, tmp)
            os.replace(tmp, old)   # atomic: a proxy connecting meanwhile finds either the old socket or the link
        except OSError as e:
            print(f"sala-web: cannot link {old} to {target}: {e}", file=sys.stderr)
            continue
        print(f"sala-web: the old socket path {old} now points at {target}", file=sys.stderr)
        made.append((old, target))
    return made


def _safe_char(ch: str) -> bool:
    return ch in "._-" or (ch.isascii() and ch.isalnum()) or (not ch.isascii() and (ch.isalpha() or ch.isdecimal()))


def safe_upload_name(raw: str) -> str:
    """A file name made safe to store and to paste into a pane unquoted: no path part, no control character, only
    letters (non-ASCII ones too), digits, dot, dash and underscore; whitespace and every other character become an
    underscore (runs of them one), runs of dots one dot, no leading dot, 120 characters and 240 bytes at most with the
    extension kept, never empty ("file")."""
    name = unicodedata.normalize("NFC", raw or "")
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = "".join(ch if _safe_char(ch) else "_" for ch in name)
    name = re.sub(r"_{2,}", "_", re.sub(r"\.{2,}", ".", name)).lstrip(".")
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 20:  # no extension, or a tail too long to be one: cut the whole name
        stem, ext = name, ""
    else:
        ext = "." + ext
    while stem and (len(stem) + len(ext) > UPLOAD_NAME_MAX_CHARS or len((stem + ext).encode()) > UPLOAD_NAME_MAX_BYTES):
        stem = stem[:-1]
    return (stem + ext).lstrip(".") or "file"


def valid_file_ref(ref: str) -> bool:
    """"<32 hex>/<name>" with a name that safe_upload_name() could have made: nothing else is a stored file."""
    folder, sep, name = ref.partition("/")
    return bool(sep and UPLOAD_DIR_RE.match(folder) and name and safe_upload_name(name) == name
                and ".." not in name and "/" not in name)


def _err(status: int, msg: str, **more: object) -> JSONResponse:
    return JSONResponse({"ok": False, "error": msg, **more}, status_code=status)


log = logging.getLogger("sala_web")


def refusal_reason(resp: Response) -> str:
    """The reason a refused response gives, for the log: its JSON `error` on one line, cut at 300 characters. Only that field:
    the rest of a body (the text a pane's input box held, which is what the owner typed) never reaches the log."""
    try:
        err = json.loads(bytes(resp.body)).get("error")
    except (ValueError, AttributeError, TypeError):
        err = None
    return " ".join(str(err).split())[:300] if err else "no reason in the response"


def logged(what: str, handler):
    """Wraps an endpoint so that every refusal (status 400 and up) and every unhandled error is logged with the request path,
    the status and the reason, and never the request body (the typed text, the file's bytes): uvicorn's access line says
    "409 Conflict" and nothing more, which left a refused send without a reason anywhere but the page that showed it."""
    async def run(request: Request) -> Response:
        try:
            resp = await handler(request)
        except Exception as e:
            log.warning("%s refused: %s 500 %s: %s", what, request.url.path, type(e).__name__, " ".join(str(e).split())[:300])
            raise
        if resp.status_code >= 400:
            log.warning("%s refused: %s %d %s", what, request.url.path, resp.status_code, refusal_reason(resp))
        return resp
    return run


def _cross_origin(request: Request) -> bool:
    """A POST from another site. With the JSON / image content types required below, a browser must preflight a
    cross-site request (which fails: no CORS headers), and a request that carries an Origin must match the Host.
    The Host it came in on, not a fixed hostname: whatever host the page was served from posts to its own."""
    origin = request.headers.get("origin")
    if not origin or origin == "null":
        return origin == "null"
    return urlsplit(origin).netloc.lower() != (request.headers.get("host") or "").lower()


def _validate_prefs(body: object) -> dict | str:
    """The known keys of a prefs object, checked; an error message for anything else (unknown keys included)."""
    if not isinstance(body, dict):
        return "prefs must be a JSON object"
    if "displayNames" in body:
        return "displayNames is set with PUT /api/account/name"
    unknown = sorted(set(body) - set(PREFS_DEFAULTS))
    if unknown:
        return f"unknown prefs keys: {', '.join(unknown)}"
    out: dict = {}
    for name in PREFS_LISTS:
        if name not in body:
            continue
        keys = body[name]
        if not isinstance(keys, list) or not all(isinstance(k, str) and 0 < len(k) <= 512 for k in keys):
            return f"{name} must be a list of non-empty strings"
        if len(keys) > PREFS_MAX_GROUPS:
            return f"{name} has more than {PREFS_MAX_GROUPS} entries"
        out[name] = list(dict.fromkeys(keys))  # drop repeats, keep the first place
    for name in PREFS_BOOLS:
        if name not in body:
            continue
        if not isinstance(body[name], bool):
            return f"{name} must be true or false"
        out[name] = body[name]
    if "shellHeight" in body:
        h = body["shellHeight"]
        if isinstance(h, bool) or not isinstance(h, int) or not SHELL_HEIGHT_RANGE[0] <= h <= SHELL_HEIGHT_RANGE[1]:
            return f"shellHeight must be a whole number from {SHELL_HEIGHT_RANGE[0]} to {SHELL_HEIGHT_RANGE[1]}"
        out["shellHeight"] = h
    if "agentsGroup" in body:
        g = body["agentsGroup"]
        if not isinstance(g, str) or g not in PREFS_AGENT_GROUPS:
            return "agentsGroup must be one of: " + ", ".join(repr(x) for x in PREFS_AGENT_GROUPS)
        out["agentsGroup"] = g
    if "lang" in body:
        if body["lang"] not in PREFS_LANGS:
            return f"lang must be one of {', '.join(PREFS_LANGS)}"
        out["lang"] = body["lang"]
    return out


def clean_name(value: object) -> str | None:
    """A display name as saved: one line, trimmed, at most NAME_MAX characters, no control character; "" (no name, the default shows) is allowed.
    None for anything else."""
    if not isinstance(value, str):
        return None
    name = value.strip()
    if len(name) > NAME_MAX or not name.isprintable():
        return None
    return name


def display_name(prefs: dict, email: str) -> str:
    """The name the header shows for a signed-in address: the one saved for it, else the part of the address before the @."""
    saved = (prefs.get("displayNames") or {}).get(email.lower())
    return saved if isinstance(saved, str) and saved else email.split("@", 1)[0]


def _read_prefs(path: Path) -> dict:
    """Saved prefs over the defaults; a missing or unreadable file gives the defaults."""
    prefs = json.loads(json.dumps(PREFS_DEFAULTS))
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError):
        return prefs
    if isinstance(saved, dict):
        for k in PREFS_DEFAULTS:  # key by key: one bad or unknown key does not lose the others
            if k == "displayNames":
                if isinstance(saved.get(k), dict):
                    prefs[k] = {a.lower(): n for a, v in saved[k].items() if isinstance(a, str) and a and (n := clean_name(v))}
            elif k in saved and isinstance(ok := _validate_prefs({k: saved[k]}), dict):
                prefs.update(ok)
    return prefs


def _write_prefs(path: Path, prefs: dict) -> None:
    """Write to a temp file in the same directory, fsync, then rename over the old file: a reader sees the old
    prefs or the new ones, never half a file."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".prefs-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(prefs, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class RevalidatedStatic(StaticFiles):
    """Static files that the browser re-checks on every load (a cheap 304 by ETag), so a deploy shows at the next
    reload instead of after the browser's heuristic cache expires."""

    async def get_response(self, path: str, scope) -> Response:
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def create_app(settings: Settings | None = None) -> Starlette:
    settings = settings or Settings()
    roles = S.RolesCache(settings)
    models = TR.ModelCache()
    # which front agents have a reply the owner has not opened yet (unread.py): the sidebar's orange count
    read_state = UR.ReadState(settings.state_dir / UR.FILE_NAME, settings.projects_dir)
    catalogs = S.CatalogCache()  # each claude binary's model catalog, scanned once: resolves a bare --model alias
    wake_plans = S.WakePlans(SP.resolve_cmd(settings.sala_cmd))  # what a wake would launch each sleeper on (sala sleep --list --json), asked only while one sleeps
    # the account lanes that have a quota: subscription-1 is the login in claude_dir (~/.claude), subscription-2 is sala's second login
    quota = Q.QuotaCache({"subscription-1": settings.claude_dir, **S.LANE_DIRS}, state_dir=settings.state_dir)
    credit = CR.CreditCache(settings.admin_key, settings.state_dir / "api-spend.json", reset=lambda: weekly_reset())

    async def lane_configured() -> dict[str, bool | None]:
        """Whether sala's lane table says each AWS lane is set up (status other than "not set up"); {} when it cannot be read."""
        rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], LN.TIMEOUT)
        if rc != 0:
            return {}
        rows = LN.parse_table(out)
        return {lane: r["status"] != "not set up" for lane in SPD.LANES if (r := LN.record_of(rows, lane))}

    async def lane_table() -> list[dict]:
        """sala's lane table rows (`sala lane --json`), [] when it cannot be read: the Usage analysis tab's billed-or-flat flag per lane."""
        rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], LN.TIMEOUT)
        return LN.parse_table(out) if rc == 0 else []

    async def run_lane_names() -> str | None:
        """`sala lane names --json`: its output, None when sala did not print it (no such command yet, a failure, a timeout)."""
        try:
            rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "names", "--json"], LNM.TIMEOUT)
        except (OSError, TimeoutError):
            return None
        return out if rc == 0 else None

    lane_names = LNM.LaneNames(run_lane_names, settings.sala_state_dir)

    # the aws-platform and bedrock lanes' month-to-date spend, counted from the transcripts (spend.py)
    spend = SPD.SpendCache(settings, lambda: S.read_live_sessions(settings), lane_configured)
    # the Usage analysis tab (usage.py): every reply on this machine at list prices, by week, day, lane, model, project, agent and folder
    usage = USG.UsageCache(settings, lambda: S.read_live_sessions(settings), lane_table, lane_names.rows,
                           lambda: quota.get(dormant_lanes()))

    def weekly_reset() -> float | None:
        """The week the lane cards count by: the subscription lane's weekly reset (the ultra card's), else the last one the Usage count used."""
        sub1 = next((a for a in quota.saved(dormant_lanes()) if LS.norm(a.get("lane")) == "subscription-1"), None)
        r = USG.reset_epoch(USG.weekly_limit(sub1))
        return r if r is not None else usage.anchor()
    lane_hours = LD.Record(settings.state_dir / LD.HOURS_FILE)   # the aws lanes' dollars per hour, written by the daily job (lanedays.py)
    # the board items of every live session: one round of client-API reads a minute, served from the cache
    board = B.BoardCache(settings.stackshot_token, settings.stackshot_url, settings.stackshot_web,
                         settings.state_dir / "board-items.json")
    # the owner's whole Your move list for the chat session's strip (yourmove.py): one background read per 30 s with the same token
    your_move_cache = YM.YourMoveCache(settings.stackshot_token, settings.stackshot_url, settings.state_dir / "your-move.json")
    # one board item for the v3 item panel (itempanel.py): read on request with the same token, a copy kept per key
    item_reader = IP.ItemReader(settings.stackshot_token, settings.stackshot_url)
    # the color tool's saved combinations (colors.py): stackshot's one list on the account, not cached, sala's pass or else the same token
    color_calls = CLR.Calls(settings.stackshot_token, settings.stackshot_url)
    send_locks: dict[str, asyncio.Lock] = {}
    last_sent: dict[str, tuple] = {}
    sent_now: dict[str, float] = {}               # when send-now last pressed its chord in each pane (SEND_NOW_WINDOW)
    outbox = OB.Outbox(settings.outbox_dir)       # the messages the pages send, per session, on disk (outbox.py)
    cleared_log = OB.ClearedLog(settings.state_dir / OB.CLEARED_FILE)   # what was emptied out of a pane's input line before a message was typed
    pump_locks: dict[str, asyncio.Lock] = {}      # one sender per session at a time
    outbox_kick = asyncio.Event()                 # set when a message is added: the sender looks now, not at its next tick
    track_seen: dict[str, tuple] = {}             # what the transcript check last looked at, per session: nothing new, nothing read
    typed_direct: dict[str, list[dict]] = {}      # per pane: what api/s/<pid>/send typed in the last LINE_PATIENCE s (a take-back waits for its line too)
    prefs_lock = asyncio.Lock()
    # the New session form (spawn.py): the project pages, cached; one spawn through the queue at a time
    pages = SP.PagesCache(settings.brain_dir, settings.page_dirs)
    spawn_lock = asyncio.Lock()
    # the form's project step (projpick.py): stackshot's project calls with this machine's board token; a new project's
    # page is made by a job the page asks about, since it can take minutes
    stackshot = PP.Stackshot(settings.stackshot_token, settings.stackshot_url)
    project_jobs = PP.Jobs()
    def spawn_lanes() -> list[str]:
        """The lanes the form offers: the spawn lanes without the dormant ones (a dormant lane is refused by sala too)."""
        d = dormant_lanes()
        return [lane for lane in S.SPAWN_LANES if lane not in d]
    prefs_path = settings.state_dir / "prefs.json"
    commit = _git_commit()
    sala_version = SalaVersion(SP.resolve_cmd(settings.sala_cmd))
    # set when the server starts shutting down (a restart): open SSE streams end at once instead of holding the stop
    shutting_down = threading.Event()

    def page_versions() -> tuple[str, str]:
        # (page, styles): hashes of the content of static/'s files, the style sheets apart (pageversion.py). Neither the files'
        # times nor the commit are in them: a restart that changes nothing the browser loads leaves both as they were
        return PV.versions(STATIC)

    def build_version() -> str:
        # what an open page compares with the version it loaded: only a change to the page itself (a script, a shell, a
        # vendor file, an icon) differs; a style-only change is applied in place by the page (styles_version) and a
        # server-only change shows nothing
        return page_versions()[0]

    def styles_version() -> str:
        return page_versions()[1]

    async def index(request: Request, ui: str = "") -> Response:
        # ui "v3" or "old": the same page at /v3 and /v3/<view>, and at /old/ and /old/<view> (<html data-ui>; static/address.js puts the prefix in front of
        # every view's path; "v3" adds the v3 script and style sheet)
        # /?arg=<tmux session> was ttyd's own URL before sala-web took the host: keep those links working
        if "arg" in request.query_params:
            return RedirectResponse("/terminal?" + request.scope["query_string"].decode("latin-1"), status_code=302)   # as sent: request.url is rebuilt from the decoded path, where a "?" or "#" of a name would cut the query off
        WS.note(request, settings)   # `sala where`: the box this visit came from (wheresight.py); background, throttled, never fails the page
        # every view's address serves this page. s/<name> and lane/<id> are a folder below the app's root, so the page's <base> climbs back up;
        # counted on the path as sent, where a %2F inside a name is no step
        sent = request.scope.get("raw_path") or request.url.path.encode()
        owner = await run_in_threadpool(owners.is_owner, request)   # owner.py: a page for any other account has no Advanced switch (data-owner="0")
        return _page("index.html", base="../" * (sent.split(b"?")[0].count(b"/") - 1) or "./", ui=ui, owner=owner)

    async def session_page(request: Request, ui: str = "") -> Response:
        # the route takes any rest, since a name may hold "/" (sent as %2F, decoded before routing)
        if not request.path_params["name"]:
            return Response("Not Found", status_code=404, media_type="text/plain")
        return await index(request, ui=ui)

    async def index_v3(request: Request) -> Response:
        return await index(request, ui="v3")

    async def session_page_v3(request: Request) -> Response:
        return await session_page(request, ui="v3")

    async def index_old(request: Request) -> Response:
        return await index(request, ui="old")

    async def session_page_old(request: Request) -> Response:
        return await session_page(request, ui="old")

    async def old_root(request: Request) -> Response:
        # the old page's views are /old/<view>, so its root is the address with the slash (relative: the app may sit under a path prefix)
        return RedirectResponse("old/", status_code=302)

    async def to_root(request: Request) -> Response:
        # /v3 and /v3/<path> (the addresses the v3 page had before it was served at the root) are a 302 to the same path without the prefix, the query kept.
        # Relative, like /chat below: the app may sit under a path prefix
        sent = (request.scope.get("raw_path") or request.url.path.encode()).split(b"?")[0]   # as sent: a %2F inside a name is no step
        up = "../" * (sent.count(b"/") - 1) or "./"
        rest = sent[1:].decode("latin-1").removeprefix("v3").removeprefix("/")
        query = request.scope["query_string"].decode("latin-1")
        return RedirectResponse(up + rest + ("?" + query if query else ""), status_code=302)

    async def chat_page(request: Request) -> Response:
        # /chat is the chat session's chat view (the page reads the address "#chat", static/address.js); /s/<name> is the same session as a plain session view.
        # With no chat session set there is no chat view: the root (relative, so a path prefix is kept)
        if not chat_session():
            return RedirectResponse("./", status_code=302)
        return await index(request, ui="v3")

    async def terminal_page(request: Request) -> Response:
        # the full-size terminal (the Shell drawer's "Open full size", the old /?arg= links): ttyd's page in a frame that fills the
        # window, so that the clipboard code (static/termclip.js) is on it; bare /tty/ in a tab has none. Under the same login as
        # "/" (the proxy sends only /tty to ttyd, everything else here), and ?arg=<tmux session> is read by the page, not here.
        WS.note(request, settings)
        return _page("terminal.html")

    chat_cache: dict = {}

    async def api_chat(request: Request) -> Response:
        # what the chat session's entry and strip show, in one answer (chatpage.assemble): read-only. The session is the one SALA_CHAT_SESSION names, found by name
        # among the live and sleeping sessions; the strip's list is stackshot's whole Your move read (yourmove.py, cached, read in the background), else the shared board cache's feed (the same read as /api/board/items), never a second round
        name = chat_session()
        if not name:
            return JSONResponse({"configured": False}, headers={"Cache-Control": "no-store"})
        return JSONResponse(await _chat_doc(name, _ready_taps(name), answers=ready_auto()), headers={"Cache-Control": "no-store"})   # the outbox lives on the loop's thread

    async def _chat_doc(name: str, taps, answers: bool = False, answered_out: list | None = None) -> dict:
        rows = await run_in_threadpool(_live_and_sleeping)
        sess = next((x for x in rows if x.name == name), None)
        board_doc = await board.get([x.name for x in rows])
        your_move = your_move_cache.items()   # the strip's list: stackshot's whole Your move read, None -> the board feed
        group = your_move_cache.group()       # stackshot's own name for the group ({"en", "ko"}), None -> the page's own words
        return await run_in_threadpool(lambda: CP.assemble(
            name=name, display=chat_name(), owner=owner_name(), sess=sess, projects_dir=settings.projects_dir, zone=TZ.zone(),
            now_ms=int(time.time() * 1000),
            motion_dir=settings.motion_dir, board_doc=board_doc, cache=chat_cache, your_move=your_move, group=group, web_base=settings.stackshot_web,
            taps=taps, answers=answers, answered_out=answered_out, rendered_dir=settings.sala_state_dir))

    async def _is_open_ready_row(name: str, line: str, at: int, ready: int) -> bool:
        """Whether (line, at) is a ready row the strip shows now with this ready time: a stored open ready line, or the current derived ready row."""
        doc = await _chat_doc(name, None)
        return any(m.get("text") == line and m.get("at") == at and m.get("ready") == ready for m in doc.get("motion", []))

    async def api_chat_confirm(request: Request) -> Response:
        # the owner's confirm of a done line in the "my turn" list (motion.py confirm): removes that line. Body {"text", "at"} (the line as GET /api/chat
        # sent it); the session is the configured one, never named by the body. 404 when the chat session is not set, 409 for a line that is not
        # done or is already confirmed (or no such line): nothing is written then. Same guards as the other POSTs: the origin check and JSON.
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "chat/motion/confirm takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        text = body.get("text") if isinstance(body, dict) else None
        at = body.get("at") if isinstance(body, dict) else None
        if not isinstance(text, str) or not text or len(text) > MO.MAX_CHARS or isinstance(at, bool) or not isinstance(at, int):
            return _err(400, 'body must be {"text": "<line>", "at": <seconds>}')
        name = chat_session()
        if not name:
            return _err(404, "no chat session is set")
        result = await run_in_threadpool(lambda: MO.confirm(settings.motion_dir, name, text, at))
        if result != "ok":
            return _err(409, "no done line to confirm (not done, already confirmed, or no such line)")
        return JSONResponse({"ok": True})

    rendered_rate = RN.Rate()

    async def api_chat_rendered(request: Request) -> Response:
        # the page's report of messages it put on a visible screen (chatrendered.py): same guards as the other POSTs (the origin check, JSON), then the
        # sign-in in front of every route. The session is the configured one, never named by the body.
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "chat/rendered takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > RN.MAX_BODY:
                return _err(413, "body too large")
        try:
            items = RN.parse(json.loads(raw))
        except (ValueError, TypeError, RecursionError):   # not JSON, or nested past what the parser takes (a body of a few thousand "[" fits in the cap)
            return _err(400, "body must be JSON")
        if isinstance(items, str):
            return _err(413 if items.startswith("at most") else 400, items)
        name = chat_session()
        if not name:
            return _err(404, "no chat session is set")
        if not rendered_rate.take():
            return _err(429, "too many reports; try again in a minute")
        try:
            n = await run_in_threadpool(lambda: RN.record(settings.sala_state_dir, name, items, TZ.zone()))
        except OSError:
            return _err(500, "the log could not be written")
        return JSONResponse({"ok": True, "written": n})

    def _page(name: str, base: str = "./", ui: str = "", owner: bool = True) -> Response:
        # the title bar's text is in the served page (paintBrand only repaints it), so a reload shows no flash of the bare name.
        suffix = brand_suffix()
        brand = htmllib.escape("salamander : " + suffix if suffix else "salamander")
        page, styles = page_versions()
        html = ((STATIC / name).read_text().replace("{{build}}", page).replace("{{v}}", page).replace("{{sv}}", styles)
                .replace("{{brand}}", brand).replace("{{owner}}", htmllib.escape(owner_name()))
                .replace("{{lang}}", _read_prefs(prefs_path)["lang"])   # the saved language is in the served page: no flash of the other
                .replace("{{base}}", base).replace("{{ui}}", (f' data-ui="{ui}"' if ui else "") + ("" if owner else ' data-owner="0"'))
                .replace("{{pre}}", {"old": "old/"}.get(ui, "")))   # the markup's own links to the page's views carry the page's address prefix
        # the v3 script and style sheet are in the /v3 page only: the old page is the markup without them, byte for byte. The old menu's row
        # that opens /v3 is in the old page only (the /v3 menu has its own row to /old/: v3-menu.js)
        if ui != "v3":
            html = re.sub(r"<!--v3-->.*?<!--/v3-->\n", "", html, flags=re.S)
            html = html.replace("<!--v3link-->", "").replace("<!--/v3link-->", "")
        else:
            html = re.sub(r"<!--v3link-->.*?<!--/v3link-->\n", "", html, flags=re.S)
        # the overview's Get Help chip opens the session SALA_HELP_SESSION names; with none set the chip is not in the page
        help_ = help_session()
        html = (html.replace("{{help}}", htmllib.escape(help_)) if help_
                else re.sub(r"<!--help-->.*?<!--/help-->", "", html, flags=re.S))
        # static/chatboot.js, which keeps the chat session's address from showing another view while it loads, is told the session; with none set the page has no such script
        chat = chat_session()
        html = (html.replace("{{chatSession}}", htmllib.escape(chat)) if chat
                else re.sub(r"<!--chatboot-->.*?<!--/chatboot-->\n", "", html, flags=re.S))
        # the sala logo at the left of the /v3 bar on every page but the chat (static/v3-bar.css, #v3-home) goes to the chat view; with no chat session set
        # there is no chat to go back to, so the link is not in the page (the Overview is what a launch opens then)
        html = (html.replace("{{home}}", "chat").replace("<!--home-->", "").replace("<!--/home-->", "") if chat
                else re.sub(r"<!--home-->.*?<!--/home-->", "", html, flags=re.S))
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    async def sessions_page(request: Request) -> Response:
        # the overview is a view of the main page now; links and bookmarks to the old page land on it. Relative, so
        # it resolves against whatever host and path prefix the browser used
        return RedirectResponse("./overview", status_code=302)

    async def manifest(request: Request) -> Response:
        # The web app manifest, at the root: its start_url and scope ("./") resolve against its own URL, so the app
        # is the whole site. The page links it with crossorigin="use-credentials" (Cloudflare Access: without the
        # cookie the fetch gets the login redirect and the browser sees no manifest). Re-checked on every load, like
        # the static files, so a change shows at the next reload.
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json",
                            headers={"Cache-Control": "no-cache"})

    async def service_worker(request: Request) -> Response:
        # At the root, not under /static/: a service worker controls only what is under the path it is served
        # from. No-cache: the browser re-reads it on every check, so a changed worker takes over at the next load.
        return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    async def mockup_page(request: Request) -> Response:
        # The old address of a design page: a redirect to the canvas on the board, a 404 for anything else. EVERY answer here (a 302, a 404, a 405)
        # carries the headers of mockup.py. The sign-in is the proxy's, as for every route. "n" is the number as written in the address.
        if request.method not in ("GET", "HEAD"):
            return Response("method not allowed", status_code=405, media_type="text/plain",
                            headers={**MK.HEADERS, "Allow": "GET, HEAD"})
        raw = request.path_params.get("n", "")
        # Forwarding to the board, off unless SALA_CANVAS_FORWARD is on. Here, after the proxy's sign-in like every answer of this
        # route, and only for GET/HEAD (the 405 above is first). The target is mockup.forward_target's: the configured base and the integer, nothing else.
        if MK.forward_on(await run_in_threadpool(sala_setting, "SALA_CANVAS_FORWARD")):
            url, why = MK.forward_target(raw, await run_in_threadpool(sala_setting, "SALA_CANVAS_FORWARD_URL"), IR.other_boards())
            if why:
                log.warning("canvas forward is on but not used: %s", why)
            if url:
                return Response(status_code=302, headers={**MK.HEADERS, "Location": url})
        return Response("no such Canvas", status_code=404, media_type="text/plain", headers=MK.HEADERS)

    async def op_log_page(request: Request) -> Response:
        # The log of one `sala op` operation (oplog.py), linked from the operation's Slack post. EVERY answer here (a log, a 404, a 405) carries
        # the headers of oplog.py. Read-only; the sign-in is the proxy's, as for every route. "id" is the id as written in the address.
        if request.method not in ("GET", "HEAD"):
            return Response("method not allowed", status_code=405, media_type="text/plain",
                            headers={**OL.HEADERS, "Allow": "GET, HEAD"})
        raw = request.path_params.get("id", "")
        # the folder is resolved inside the worker too: reading sala's config is a file read, never on the event loop
        text = await run_in_threadpool(lambda: OL.read_log(settings.log_dir or log_dir(), raw))
        if text is None:
            return Response("no such log", status_code=404, media_type="text/plain", headers=OL.HEADERS)
        return PlainTextResponse(text, headers=OL.HEADERS)   # text/plain; charset=utf-8

    class OpLogApp:
        # An object, not the function: Starlette gives a Route whose endpoint is a function the methods ["GET"] when none are named (and 405s
        # every other verb itself, without our headers), but a Route whose endpoint is any other ASGI app takes every method, however unusual.
        def __init__(self) -> None:
            self.app = request_response(op_log_page)

        async def __call__(self, scope, receive, send) -> None:
            await self.app(scope, receive, send)

    op_log_app = OpLogApp()

    async def config(request: Request) -> Response:
        # shellSession and host name the Shell drawer (sala's SALA_SHELL_SESSION and this machine); timezone (SALA_TZ, "" = the
        # viewer's own zone), tzLabel and tzOffsetMin say which zone every time shown is in (tz.py); brand is the suffix of the
        # title bar's "salamander" (SALA_BRAND_SUFFIX, "" = none), scopes and defaultScope the project scopes (scopes.py)
        # salaVersion: `sala --version` (one line, at most 40 characters), run once and again every 10 minutes, never per request; no key when there is none
        # chatName: the name the chat session's entry shows (config.chat_name; one line of at most 40 characters); /v3 names the sender with it. No key when none is set
        page, styles = page_versions()
        version = await run_in_threadpool(sala_version.get)   # the very first read runs the command
        return JSONResponse({"terminalUrl": settings.terminal_url, "version": page, "styles": styles, "commit": commit,
                             "shellSession": SHELL_SESSION, "host": socket.gethostname().split(".")[0], "brand": brand_suffix(),
                             "scopes": SC.names(), "defaultScope": SC.default(), **TZ.info(), **({"salaVersion": version} if version else {}),
                             **({"chatName": shown} if (shown := chat_name()) else {})},
                            headers={"Cache-Control": "no-store"})

    def _live_and_sleeping() -> list[S.Session]:
        """The live sessions, then the sleeping ones (sala ended their claude on purpose and kept their pane: pid 0, status "sleeping"): every list a person
        reads shows both, and only the live ones have a process to open, read or send to."""
        live = S.read_live_sessions(settings)
        return live + S.read_sleeping_sessions(settings, live)

    async def list_sessions(request: Request) -> Response:
        live = await run_in_threadpool(_live_and_sleeping)
        await run_in_threadpool(lambda: S.attach_agent_ids(live, S.load_agent_rows(settings.sala_state_dir / "sessions.json")))
        r = await roles.get()
        scopes = S.group_sessions(live, r, await run_in_threadpool(S.side_records, settings.sala_state_dir / "side"), await pages.types())
        await run_in_threadpool(read_state.annotate, scopes)   # sets each session's "unread_count" and "unread"
        # "groups" is the same projects as a flat list, for clients that predate scopes
        return JSONResponse({"scopes": scopes, "groups": [g for sc in scopes for g in sc["groups"]],
                             "rolesError": roles.last_error})

    def _overview_rows(r: dict[str, dict], types: dict[str, str] | None) -> list[dict]:
        # the project record is the home board's: an agent the roles map gives a project is on that board
        rows = S.overview_rows(_live_and_sleeping(), r, S.side_records(settings.sala_state_dir / "side"), types,
                               S.agent_boards({settings.home_board or "board": r}))
        records = S.sala_models(settings.sala_models)  # read once per poll; {} when sala keeps no record
        # what the CLI follows with no flag and no record: the default lane's settings.json, as the New session
        # form reads it; one small file, read once per poll like the record ("" for what it cannot read: no default)
        default = SP.claude_defaults(settings.claude_dir)
        # a sleeper's lane and model are what its wake will start (sala's own answer: sleep --list --json), never "unknown" and never an alias with no version
        plans = wake_plans.get() if any(row.get("sleeping") is not None for row in rows) else {}
        wake_cat = S.wake_catalog(catalogs, [row["pid"] for row in rows if row["pid"]]) if plans else {}
        for row in rows:
            path = TR.transcript_path(settings.projects_dir, row.pop("cwd"), row["sessionId"])
            reply = models.get(path) if path else {}
            pid = row["pid"]
            plan = plans.get(row["name"]) if row.get("sleeping") is not None else None
            if plan and plan["lane"]:
                row["lane"] = plan["lane"]
            if plan and plan["model"]:
                row.pop("tmuxSession", None)
                row.update(S.running_model({"model": plan["model"], **({"effort": plan["effort"]} if plan["effort"] else {})}, None, {}, None,
                                           plan["env"], wake_cat, None if row["lane"] == "subscription-2" else default))
                row.pop("startedAt")
                continue
            # a pane with its own CLAUDE_CONFIG_DIR may follow another settings file: no default for it
            cfg = S.pane_config_dir(pid)
            own = bool(cfg) and Path(cfg).resolve() != settings.claude_dir.resolve()
            # a sleeping session has no pane process: its model is sala's record under its name (a record is keyed by the tmux session, which a sleeper keeps under its name)
            rec_key = row.pop("tmuxSession") or (row["name"] if row.get("sleeping") is not None else "")
            row.update(S.running_model(S.launch_flags(pid), records.get(rec_key), reply,
                                       row.pop("startedAt"), S.model_env(pid), catalogs.for_pid(pid),
                                       None if own else default))
        return rows

    async def overview(request: Request) -> Response:
        r = await roles.get()
        rows = await run_in_threadpool(_overview_rows, r, await pages.types())
        return JSONResponse({"sessions": rows, "rolesError": roles.last_error}, headers={"Cache-Control": "no-store"})

    def dormant_lanes() -> dict[str, dict]:
        """The lanes sala's record says are dormant (lanestate.py; read at each request, a small file): their card is one
        line, they are asked nothing, and the New session form does not offer them."""
        return LS.dormant(settings.sala_state_dir / "lane-state.tsv")

    async def get_lane_names(request: Request) -> Response:
        return JSONResponse(await lane_names.get(), headers={"Cache-Control": "no-store"})

    async def get_quota(request: Request) -> Response:
        return JSONResponse({"lanes": await quota.get(dormant_lanes())}, headers={"Cache-Control": "no-store"})

    async def get_credit(request: Request) -> Response:
        # the API key's spend is the card's figure whether the lane is active or dormant (a dormant lane still shows its
        # period's spend): the same cache and the same Admin API read, at most every 15 minutes (a read of the org's cost report
        # with the admin key, which is not the inference key whose credit ran out); the dormant record is added beside it
        out = dict(await credit.get())
        # sala's record first; else the shared API-credit record (apicredit.py) that a job's refused key call wrote: the lane's
        # sign that the key has no credit, which the watch's record does not get when no pane stopped on it
        d = dormant_lanes().get("api") or AC.refusal()
        if d:
            out.update({"lane": "api", "dormant": d})
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_spend(request: Request) -> Response:
        # the count is from this machine's own transcripts and asks nobody anything, so a dormant lane keeps its figures;
        # its entry only gains "dormant" (a dormant lane the count has not reached yet is just {lane, dormant}: the card says pending)
        out = spend.get()
        dormant = dormant_lanes()
        lanes = [{**x, "dormant": dormant[x["lane"]]} if x.get("lane") in dormant else x for x in out.get("lanes") or []]
        have = {x.get("lane") for x in lanes}
        lanes += [{"lane": lane, "dormant": dormant[lane]} for lane in SPD.LANES if lane in dormant and lane not in have]
        # the aws-platform lane's limit, tier and pause date from Anthropic's threshold emails (spend.py read_api_limit): the file the
        # briefing job keeps, read at each ask so the stale and pause-ended flags are the moment's; null when there is none, when
        # SALA_AWS_LIMIT_ORG (read at each ask too: the environment, else sala's config) is unset, or names another organization than the file
        limit = SPD.read_api_limit(settings.sala_state_dir / SPD.LIMIT_FILE)
        lanes = [{**x, "api_limit": limit} if x.get("lane") == "aws-platform" else x for x in lanes]
        # the week and month figures the cards add (lanedays.py): the daily job's record of dollars per hour and lane, and the week of the ultra card
        # (the subscription lane's weekly reset, else the last one the Usage count used); nothing is read from a transcript or asked of anyone
        now_s = time.time()
        reset = weekly_reset()
        record = lane_hours.get()
        weeks = [usage.get(0), usage.get(1)]   # the Usage tab's saved count (nothing is counted here): the cards' weeks are the tab's weeks
        out["lanes"] = [{**x, **LD.card_periods(record, x["lane"], now_s, reset, weeks, x.get("monthUsd"), out.get("month"))} if x.get("lane") in SPD.LANES else x for x in lanes]
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_usage(request: Request) -> Response:
        # the Usage analysis tab (usage.py): the last saved count at once, whoever asks and however old it is (the daily job, usage_job.py, counts);
        # only ?fresh=1 (the Reload button) starts a count, in a thread; ?week=0|1|2 picks the range
        try:
            week = int(request.query_params.get("week", "0"))
        except ValueError:
            week = -1
        if week not in range(USG.WEEKS):
            return JSONResponse({"error": "week must be 0, 1 or 2"}, status_code=400, headers={"Cache-Control": "no-store"})
        return JSONResponse(usage.get(week, fresh=request.query_params.get("fresh") == "1"), headers={"Cache-Control": "no-store"})

    async def get_usage_digest(request: Request) -> Response:
        # the Usage analysis tab's Digest view (usage_digest.py): the week in a few plain sentences written by code from the same saved count as
        # /api/usage (no second scan; "noCount" before the first count, "pending" and "refreshing" while a Reload's count runs); ?week=0|1|2 and ?fresh=1 as /api/usage
        try:
            week = int(request.query_params.get("week", "0"))
        except ValueError:
            week = -1
        if week not in range(USG.WEEKS):
            return JSONResponse({"error": "week must be 0, 1 or 2"}, status_code=400, headers={"Cache-Control": "no-store"})
        return JSONResponse(USGD.answer(usage.get(week, fresh=request.query_params.get("fresh") == "1")), headers={"Cache-Control": "no-store"})

    async def get_usage_replies(request: Request) -> Response:
        # Explorer's drill-down (usage.py, reply_list): the single replies behind a filter, newest first, capped, from the records the last count left in memory
        # (no transcript is opened); ?week=0|1|2, then any of day, lane, model, project, agent, folder, each once or several times (alternatives), ?limit=<n> up to the cap
        q = request.query_params
        try:
            week = int(q.get("week", "0"))
            limit = int(q.get("limit", str(USG.REPLIES_CAP)))
        except ValueError:
            week, limit = -1, 0
        if week not in range(USG.WEEKS) or limit < 1:
            return JSONResponse({"error": "week must be 0, 1 or 2 and limit a positive number"}, status_code=400, headers={"Cache-Control": "no-store"})
        where = {d: q.getlist(d) for d in USG.REPLY_DIMS if q.getlist(d)}
        return JSONResponse(await usage.replies(week, where, limit), headers={"Cache-Control": "no-store"})

    schedules = SCH.SchedulesCache()

    async def get_schedules(request: Request) -> Response:
        # every scheduled job: the last reading at once, a fresh one read in the background once it is 30 s old (swr.py, the lane cards'
        # way: the read is ~1 s of systemctl calls in a thread, which no page waits on); ?fresh=1 (the Reload button) makes it due now
        out = schedules.get(fresh=request.query_params.get("fresh") == "1")
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_machines(request: Request) -> Response:
        # the Machines tab (machines.py): stackshot's last reading of the machines' versions, a few small files read at each request
        # (in a thread), never cached, never a call to GitHub or to a machine; a missing file is "no reading yet"
        out = await run_in_threadpool(lambda: MCH.collect(settings))
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_harness(request: Request) -> Response:
        # the Harness page (harness.py): one small JSON file another program writes, parsed at each request (in a thread), never
        # cached and never written; a missing or bad file is "ok": false with a reason, still 200
        out = await run_in_threadpool(lambda: HX.collect(settings.harness_catalog))
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    search_gate = asyncio.Semaphore(SEARCH_PARALLEL)

    async def get_search(request: Request) -> Response:
        # a search of this machine's transcripts (search.py): text, a range and on/off switches in, matches (snippets) out. No
        # parameter is a path or a file name, nothing is written, and a search reads a lot, so two run at a time at most
        qp = request.query_params

        def on(name: str, default: bool) -> bool:
            v = qp.get(name)
            return default if v is None else v.lower() in ("1", "true", "on", "yes")

        try:
            words = SRC.parse_words(qp.get("q", ""))
            now = time.time()
            if "from" in qp or "to" in qp:
                since = SRC.parse_when(qp.get("from", ""), TZ.zone())
                until = SRC.parse_when(qp["to"], TZ.zone()) if "to" in qp else now
            else:
                since, until = now - float(qp.get("hours", SEARCH_DEFAULT_HOURS)) * 3600, now
            if not (0 < since < until < 4e9) or until - since > SRC.MAX_RANGE_S:
                raise SRC.SearchError("That time range is not one a search can use (the start before the end, at most a year).")
        except SRC.SearchError as e:
            return _err(400, str(e))
        except ValueError:
            return _err(400, "That time range is not one a search can use.")
        params = SRC.Params(
            words=words, since=since, until=until,
            agents={c for c in SRC.AGENT_CATS if on(c, SRC.agent_default(qp.get("scope"), c))},
            content={k for k, d in (("messages", True), ("tools", True), ("output", False), ("thinking", False)) if on(k, d)})
        if search_gate.locked():
            return _err(429, "Two searches are already running; try again in a moment.")
        async with search_gate:
            r = await roles.get()
            out = await run_in_threadpool(SRC.run, params, settings.projects_dir, settings.sala_state_dir / "sessions.json", r)
        out["timezone"], out["tzLabel"] = TZ.setting(), TZ.label()
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_lane(request: Request) -> Response:
        # a lane's details page: its record from sala's lane table (`sala lane --json`, read-only; lanes.py takes
        # every file path out of it), and its state from lane-state.tsv. A table sala cannot print is {"record": null,
        # "error"}: the page says so and still shows the rest from the answers it already has
        lane = request.path_params["lane"]
        if not LN.LANE_ID_RE.match(lane):
            return _err(400, "that is no lane id")
        canonical = LS.norm(lane)
        rows, error = None, None
        try:
            rc, out, err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], LN.TIMEOUT)
            if rc != 0:
                error = f"sala exited {rc}"
            else:
                rows = LN.parse_table(out)
        except (OSError, TimeoutError) as e:
            error = f"could not run sala: {e}"
        except ValueError as e:
            error = str(e)
        record = LN.record_of(rows, lane) if rows is not None else None
        if rows is not None and record is None:
            return _err(404, "sala's lane table has no such lane")
        row = dormant_lanes().get(canonical)
        # as api/credit: with no api row in sala's record, a refusal in the shared API-credit record shows the api lane dormant
        refused = AC.refusal() if canonical == "api" and not row else None
        state = LN.state_of(record, row, refused)
        return JSONResponse({"lane": canonical, "record": record, "state": state, "error": error},
                            headers={"Cache-Control": "no-store"})

    async def get_board_items(request: Request) -> Response:
        # the live sessions' names are the keys the board knows them by (the pane name, as the sidebar lists them)
        live = await run_in_threadpool(_live_and_sleeping)   # a sleeping session still has its items
        return JSONResponse(await board.get([s.name for s in live]), headers={"Cache-Control": "no-store"})

    def _session(request: Request) -> S.Session | None:
        try:
            pid = int(request.path_params["pid"])
        except (KeyError, ValueError):
            return None
        return S.find_session(settings, pid)

    async def _own_pane(s: S.Session) -> str | None:
        """The session's tmux pane when it is one of its own (the pane's process is the session's process or its ancestor),
        else None: the check send makes before it types anything, made before a capture or a key here too."""
        pane = s.pane_id
        if not pane:
            return None
        try:
            return pane if S.is_same_or_descendant(s.pid, await T.pane_pid(settings, pane)) else None
        except T.TmuxError:
            return None

    async def _bang_screen(pane: str, bang: dict | None = None) -> dict | None:
        """{"command", "text"} of the `!` command running in the pane, or None. The pane decides (Claude Code
        2.1.312 writes nothing to the transcript while the command runs and keeps its input box): T.bang_pane reads the
        capture. The fallback, only when a transcript record `bang` says a command runs: a pane that shows no input box
        at all is that command's, as live_text shows it."""
        try:
            captured = await T.capture(settings, pane)
        except T.TmuxError:
            return None
        got = T.bang_pane(captured)
        if got is None and bang and T.input_box(captured)[0] == "missing":
            got = {"command": bang.get("command") or "", "text": T.live_text(captured, bang.get("command") or "")}
        return got

    async def get_transcript(request: Request) -> Response:
        s = _session(request)
        if not s:
            return _err(404, "no live session with that pid")
        return await _transcript_reply(request, s)

    async def get_sleeper_transcript(request: Request) -> Response:
        """A sleeping session's conversation, read from its file on disk (the same JSON and the same ?n, ?before, ?around and ?after as the live
        route): the session has no process, so it is named, not numbered, and found the way the lists find it (the marker of its conversation id
        and the pane map's row for the directory). Read-only; 404 when no sleeping session has that name, and {"messages": [], "path": null}
        when the file cannot be found (the page then shows its note)."""
        name = request.path_params["name"]
        if not S.SLEEP_NAME_RE.match(name):
            return _err(404, "no sleeping session with that name")
        sleepers = await run_in_threadpool(lambda: S.read_sleeping_sessions(settings, S.read_live_sessions(settings)))
        s = next((x for x in sleepers if x.name == name), None)
        if s is None:
            return _err(404, "no sleeping session with that name")
        return await _transcript_reply(request, s)

    async def _transcript_reply(request: Request, s: S.Session) -> Response:
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        if not path:
            return JSONResponse({"session": s.to_json(), "messages": [], "offset": 0, "path": None})
        try:
            n = max(1, min(int(request.query_params.get("n", TAIL_N)), 2000))
        except ValueError:
            return _err(400, "n is not an integer")
        before = request.query_params.get("before")
        around = request.query_params.get("around")
        after = request.query_params.get("after")
        if sum(x is not None for x in (before, around, after)) > 1:
            return _err(400, "give one of before, around and after")
        if _keeps_back(request, s):   # the chat session's chat view: the turns its owner did not start are kept back (chatkeep.py), the same pages otherwise
            return await _chat_transcript_reply(s, path, n, before, around, after, request.headers.get("host", ""))
        # a page around a line (a Search result's pos) or after a cursor a page gave: a byte offset into this session's own
        # transcript, checked as `before` is; `after` is the cursor for the next newer page, `end` that the live end is in
        if around is not None:
            try:
                d = await run_in_threadpool(TR.read_around, path, s.session_id, around, n)
            except TR.BadCursor as e:
                return _err(400, str(e))
            d["messages"] = OB.tap_view(d["messages"])
            return JSONResponse({"session": s.to_json(), **d})
        if after is not None:
            try:
                msgs, cursor, at_end = await run_in_threadpool(TR.read_after, path, s.session_id, after, n)
            except TR.BadCursor as e:
                return _err(400, str(e))
            return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "after": cursor, "end": at_end})
        if before is None:
            msgs, cursor, off = await run_in_threadpool(TR.read_tail_page, path, s.session_id, n)
            return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "offset": off, "path": str(path),
                                 "before": cursor, "start": cursor == 0})
        # an older page: the messages that end before the cursor a page gave (a byte offset into this session's own
        # transcript; the path is the server's, never the client's)
        try:
            msgs, cursor, at_start = await run_in_threadpool(TR.read_before, path, s.session_id, before, n)
        except TR.BadCursor as e:
            return _err(400, str(e))
        return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "before": cursor, "start": at_start})

    def _is_chat(s: S.Session) -> bool:
        return bool(s.name) and s.name == chat_session()

    def _keeps_back(request: Request, s: S.Session) -> bool:
        """The chat session's reads keep back the turns its owner did not start, unless the page asks for every turn (?all=1: the plain session view at /v3/s/<name>)."""
        return _is_chat(s) and request.query_params.get("all") != "1"

    async def _chat_transcript_reply(s: S.Session, path: Path, n: int, before, around, after, host: str = "") -> Response:
        """_transcript_reply for the chat session: the same JSON, from chatkeep (whole turns per page, a hidden turn one "kept" message), a reply that links a
        mockup page of this site or a claude.ai artifact carrying its `cards` (chatkeep.with_cards)."""
        owner, strict = owner_name(), s.status in ("busy", "waiting")
        try:
            if around is not None:
                d = await run_in_threadpool(CK.read_around, path, s.session_id, owner, around, n, strict)
                await run_in_threadpool(CK.with_cards, d["messages"], host)
                d["messages"] = OB.tap_view(d["messages"])
                return JSONResponse({"session": s.to_json(), **d})
            if after is not None:
                msgs, cursor, at_end = await run_in_threadpool(CK.read_after, path, s.session_id, owner, after, n, strict)
                await run_in_threadpool(CK.with_cards, msgs, host)
                return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "after": cursor, "end": at_end})
            if before is None:
                msgs, cursor, off, _kp = await run_in_threadpool(CK.read_tail_page, path, s.session_id, owner, n, strict)
                await run_in_threadpool(CK.with_cards, msgs, host)
                return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "offset": off, "path": str(path),
                                     "before": cursor, "start": cursor == 0})
            msgs, cursor, at_start = await run_in_threadpool(CK.read_before, path, s.session_id, owner, before, n, strict)
            await run_in_threadpool(CK.with_cards, msgs, host)
        except TR.BadCursor as e:
            return _err(400, str(e))
        return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "before": cursor, "start": at_start})

    async def stream(request: Request) -> Response:
        s0 = _session(request)
        if not s0:
            return _err(404, "no live session with that pid")
        pid = s0.pid

        def ev(name: str, data: object) -> str:
            return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        async def gen():
            # reconnect quickly after the stream drops; then tell the page which build it is talking to
            yield f"retry: {SSE_RETRY_MS}\n\n"
            page, styles = page_versions()
            yield ev("version", {"version": page, "styles": styles})
            s = s0
            host = request.headers.get("host", "")   # a link to a mockup page "on this site" is read against it (the chat session's cards)
            path: Path | None = None
            off = 0
            status = None
            announced_empty = False
            last_ping = time.monotonic()
            last_check = 0.0
            # a running `!` command: Claude Code writes its output to the transcript when it ends, and in 2.1.312
            # nothing before, so the pane is what tells and shows it: a capture every LIVE_LOOK_EVERY s looks for one
            # (LIVE_EVERY s while one is shown). bang = the transcript's latest `!` record when it is a <bash-input> with no
            # output record yet (a fallback for a Claude Code that records it, kept up to date from the lines the stream
            # reads; it speeds up the first look and supplies the uuid); live_sent = the last "live" payload the page was
            # given (None: the page shows nothing); live_every = seconds between two captures (slow again after three looks
            # that find nothing though the record says a command runs, a stale record)
            bang: dict | None = None
            keeper: CK.Keeper | None = None   # the chat session's state (chatkeep.py): the turns its owner did not start are kept back (not with ?all=1)
            pane: str | None = None
            live_sent: dict | None = None
            last_live = 0.0
            live_every = LIVE_LOOK_EVERY
            idle_looks = 0
            ob_seen = None   # the outbox version the page was last given
            while True:
                if shutting_down.is_set() or await request.is_disconnected():
                    return
                now = time.monotonic()
                if now - last_check >= 2 or path is None:
                    last_check = now
                    cur = await run_in_threadpool(S.find_session, settings, pid)
                    if cur is None:
                        yield ev("gone", {"pid": pid})
                        return
                    if cur.status != status:
                        status = cur.status
                        yield ev("status", {"status": status})
                    if path is None or cur.session_id != s.session_id:
                        changed = cur.session_id != s.session_id
                        s = cur
                        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
                        if path is not None:
                            if _keeps_back(request, s):
                                msgs, cursor, off, keeper = await run_in_threadpool(
                                    CK.read_tail_page, path, s.session_id, owner_name(), TAIL_N, status in ("busy", "waiting"))
                                await run_in_threadpool(CK.with_cards, msgs, host)
                            else:
                                keeper = None
                                msgs, cursor, off = await run_in_threadpool(TR.read_tail_page, path, s.session_id, TAIL_N)
                            # before: the cursor for an older page (GET transcript?before=); start: there is none
                            yield ev("reset", {"session": s.to_json(), "messages": OB.tap_view(msgs), "before": cursor, "start": cursor == 0})
                            announced_empty = False
                            # the reset replaced the chat, the live block with it: ask again from the transcript
                            bang = await run_in_threadpool(TR.bang_running, path)
                            pane, live_sent, last_live, live_every, idle_looks = None, None, 0.0, LIVE_EVERY if bang else LIVE_LOOK_EVERY, 0
                        elif changed or not announced_empty:
                            # a new session has no transcript until its first prompt: say so once
                            yield ev("reset", {"session": s.to_json(), "messages": [], "note": "no transcript yet"})
                            announced_empty = True
                if path is not None:
                    try:
                        size = path.stat().st_size
                    except OSError:
                        size = -1
                    if size < off:  # rewritten or gone: start over
                        path = None
                        continue
                    if size > off:
                        before = off
                        if keeper is not None:
                            msgs, off = await run_in_threadpool(CK.read_from, path, keeper, off, status in ("busy", "waiting"))
                            await run_in_threadpool(CK.with_cards, msgs, host)
                        else:
                            msgs, off = await run_in_threadpool(TR.read_from, path, s.session_id, off)
                        if msgs:
                            yield ev("append", {"messages": OB.tap_view(msgs)})
                        if off > before:
                            bang = await run_in_threadpool(TR.bang_scan, path, before, off, bang)
                            live_every, idle_looks = LIVE_EVERY if bang else LIVE_LOOK_EVERY, 0
                if now - last_live >= live_every:
                    last_live = now
                    pane = pane or await _own_pane(s)
                    got = await _bang_screen(pane, bang) if pane else None
                    if got is None:
                        idle_looks += 1
                        if idle_looks >= 3 or bang is None:  # nothing running, or a stale record three looks running: look less often
                            live_every = LIVE_LOOK_EVERY
                        if live_sent is not None:  # the command ended (its output record landed, or the pane is back to its prompt): the page drops the block
                            live_sent = None
                            yield ev("live", {"running": False})
                    else:
                        live_every, idle_looks = LIVE_EVERY, 0
                        same = bool(bang) and bang.get("command") == got["command"]
                        payload = {"running": True, "command": got["command"],
                                   "uuid": (bang.get("uuid") or "") if same else "", "text": got["text"]}
                        if payload != live_sent:
                            live_sent = payload
                            yield ev("live", payload)
                # the outbox: the page's own messages for this session and where each is (outbox.py); sent when the list changes, and once at the open
                ob_ver = outbox.version(s.name)
                if ob_ver != ob_seen:
                    ob_seen = ob_ver
                    yield ev("outbox", {"messages": OB.public(outbox.entries(s.name))})
                if now - last_ping >= 15:
                    last_ping = now
                    yield ": ping\n\n"
                await asyncio.sleep(0.75)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def image(request: Request) -> Response:
        sid = request.path_params["sid"]
        uuid = request.path_params["uuid"]
        if not (TR.UUID_RE.match(sid) and TR.UUID_RE.match(uuid)):
            return _err(400, "bad id")
        path = await run_in_threadpool(TR.transcript_path, settings.projects_dir, "", sid)
        if not path:
            return _err(404, "no transcript")
        got = await run_in_threadpool(TR.find_image, path, uuid, int(request.path_params["i"]),
                                      int(request.path_params["j"]))
        # the type is whatever the transcript line says: only the raster types in IMAGE_TYPES are answered
        if not got or got[0] not in IMAGE_TYPES:
            return _err(404, "no image")
        mt, data = got
        return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=86400", **IMAGE_HEADERS})

    async def file_image(request: Request) -> Response:
        sid = request.path_params["sid"]
        uuid = request.path_params["uuid"]
        if not (TR.UUID_RE.match(sid) and TR.UUID_RE.match(uuid)):
            return _err(400, "bad id")
        path = await run_in_threadpool(TR.transcript_path, settings.projects_dir, "", sid)
        if not path:
            return _err(404, "no transcript")
        named = await run_in_threadpool(TR.find_sent_file, path, uuid, request.path_params["i"], request.path_params["k"])
        got = named and await run_in_threadpool(SI.read_sent_image, named[0], named[1], settings.image_roots,
                                                settings.max_sent_image_bytes)
        if not got:
            return _err(404, "no image")
        mt, data = got
        return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=300", **IMAGE_HEADERS})

    async def md_image(request: Request) -> Response:
        """An image a reply names in its markdown (![caption](/abs/path.png)): served only for the n-th local image of that
        assistant text block, with the same rules as a sent file; a refusal says why (the page shows it in place of the image)."""
        sid = request.path_params["sid"]
        uuid = request.path_params["uuid"]
        if not (TR.UUID_RE.match(sid) and TR.UUID_RE.match(uuid)):
            return _err(400, "bad id")
        path = await run_in_threadpool(TR.transcript_path, settings.projects_dir, "", sid)
        if not path:
            return _err(404, "no transcript")
        named = await run_in_threadpool(TR.find_md_image, path, uuid, request.path_params["i"], request.path_params["n"])
        if not named:
            return _err(404, "the reply does not name this image")
        got = await run_in_threadpool(SI.check_image, named[0], named[1], settings.image_roots, settings.max_sent_image_bytes)
        if isinstance(got, str):
            return _err(404, got)
        mt, data = got
        return Response(data, media_type=mt, headers={"Cache-Control": "private, max-age=300", **IMAGE_HEADERS})

    def _human_bytes(n: int) -> str:
        """A byte count in plain words for a refusal: 20 MB, 512 KB, 900 bytes."""
        if n >= 1048576:
            return f"{n / 1048576:g} MB"
        return f"{n / 1024:g} KB" if n >= 1024 else f"{n} bytes"

    async def upload(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        ext = IMAGE_TYPES.get(ctype)
        if not ext:
            if "name" not in request.query_params:  # the page names every file it sends; a bare POST of a type is not one
                return _err(415, f"unsupported image type {ctype or '(none)'} (a file is sent with ?name=<its name>)")
            return await upload_file(request, request.query_params.get("name") or "")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > settings.max_upload_bytes:
                return _err(413, f"that image is over the limit of {_human_bytes(settings.max_upload_bytes)} for one image")
        if not body:
            return _err(400, "that image came through empty")
        settings.uploads_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = f"{secrets.token_hex(16)}.{ext}"
        dest = settings.uploads_dir / name
        await run_in_threadpool(dest.write_bytes, bytes(body))
        return JSONResponse({"ok": True, "name": name, "path": str(dest)})

    def _free_bytes() -> int:
        return shutil.disk_usage(settings.uploads_dir).free

    async def upload_file(request: Request, raw_name: str) -> Response:
        """Any file, streamed to uploads/<random folder>/<safe name> in pieces, never held whole in memory. Refused as soon
        as the running size passes the limit or the disk would be left under the free-space floor; the folder of a
        refused or broken upload is removed. The file is written under a temporary name and renamed when complete, so a
        reference that exists is a whole file."""
        limit, floor = settings.max_file_upload_bytes, settings.min_free_bytes
        mb = f"{limit / 1048576:g} MB"
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            return _err(413, f"file too large (limit {mb})")
        root = settings.uploads_dir
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if _free_bytes() - declared < floor:
            return _err(507, f"not enough disk space on the server for this file (it must leave {floor / 1073741824:g} GB free)")
        safe = safe_upload_name(raw_name)
        folder = root / secrets.token_hex(16)
        dest = folder / safe
        # a name made of safe characters cannot leave its folder; resolved and checked all the same
        if dest.resolve().parent != folder.resolve() or not folder.resolve().is_relative_to(root.resolve()):
            return _err(400, "bad file name")
        folder.mkdir(mode=0o700)
        part = folder / UPLOAD_PARTIAL
        size = checked = 0
        ok = False
        try:
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                buf = bytearray()
                async for chunk in request.stream():
                    buf += chunk
                    size += len(chunk)
                    if size > limit:
                        return _err(413, f"file too large (limit {mb})")
                    if len(buf) >= UPLOAD_CHUNK:
                        await run_in_threadpool(f.write, bytes(buf))
                        buf.clear()
                        if size - checked >= UPLOAD_DISK_CHECK_EVERY:
                            checked = size
                            if _free_bytes() < floor:
                                return _err(507, f"the server's disk is nearly full; stopped at {size // 1048576} MB")
                if buf:
                    await run_in_threadpool(f.write, bytes(buf))
            if not size:
                return _err(400, "empty file")
            os.replace(part, dest)
            ok = True
        finally:
            if not ok:  # refused, empty, a dropped connection or a write error: no partial file stays
                await run_in_threadpool(shutil.rmtree, folder, True)
        return JSONResponse({"ok": True, "name": f"{folder.name}/{safe}", "path": str(dest), "file": True,
                             "fileName": safe, "size": size})

    def upload_path(ref: str) -> Path | None:
        """The stored file a reference from the page names, or None: an image's flat name or a file's "<hex>/<name>",
        validated strictly, and its resolved path must lie inside uploads_dir."""
        if not (UPLOAD_RE.match(ref) or valid_file_ref(ref)):
            return None
        root = settings.uploads_dir
        p = root / ref
        return p if p.resolve().is_relative_to(root.resolve()) else None

    async def send(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "send takes application/json")
        s = _session(request)
        if not s:
            return _err(404, "no live session with that pid")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        text = str(body.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
        names = body.get("uploads") or []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return _err(400, "bad upload names")
        replace = body.get("replace")
        if replace is not None and not isinstance(replace, str):
            return _err(400, "replace must be the text the page saw in the input box")
        paths = [upload_path(n) for n in names]
        if any(p is None for p in paths):
            return _err(400, "bad upload names")
        if any(not p.is_file() for p in paths):
            return _err(400, "an uploaded file is missing")
        if not text.strip() and not paths:
            return _err(400, "nothing to send")
        pane = s.pane_id
        if not pane:
            return _err(409, "session has no tmux pane on record")
        lock = send_locks.setdefault(pane, asyncio.Lock())
        async with lock:
            # the same message to the same pane within DUP_WINDOW seconds is a double submit: refuse the copy. A
            # dialog answer is a copy only while the same dialog is still open or the input box is back ("1" twice
            # to two dialogs in a row is two answers), so that check waits for the capture in _send_locked.
            sig = (text.strip(), tuple(names))
            prev = last_sent.get(pane)
            repeat = bool(prev and prev[0] == sig and time.monotonic() - prev[1] < DUP_WINDOW and not body.get("force"))
            if repeat and prev[2] is None:
                return _duplicate()
            try:
                resp, answered = await _send_locked(s, pane, text, paths, prev[2] if repeat else None,
                                                    body.get("retry") is True, replace)
                if resp.status_code == 200:
                    last_sent[pane] = (sig, time.monotonic(), answered)
                    if answered is None:      # typed, not a dialog's key
                        now = int(time.time() * 1000)
                        typed_direct[pane] = [d for d in typed_direct.get(pane, []) if now - d["sentAt"] < LINE_PATIENCE * 1000]
                        typed_direct[pane].append({"text": text, "uploads": names, "sentAt": now, "sessionId": s.session_id})
                return resp
            except T.TmuxError as e:
                return _err(502, f"tmux failed: {e}")

    def _duplicate() -> Response:
        return JSONResponse({"ok": False, "duplicate": True, "error": "already sent a moment ago"}, status_code=409)

    def _box_refused(box_text: str, hidden: tuple[bool, bool], changed: bool = False, why: str | None = None,
                     exact: bool = False) -> Response:
        """The 409 for a box that holds text: the text itself rides along (boxText), which is what the page shows and what its
        Replace sends back as `replace`; boxHidden says lines are out of view, boxChanged that the text was not the one the
        request saw. `exact`: the text is the pane mod's own reading of the box, which has no indent to take off."""
        return JSONResponse({"ok": False, "error": why or "pane input box is not empty; nothing sent",
                             "boxText": box_text if exact else T.shown_text(box_text),
                             "boxHidden": any(hidden), "boxChanged": changed}, status_code=409)

    def _log_cleared(s: S.Session, text: str, doing: str = "clearing") -> None:
        """Keep what is about to be emptied out of a pane's input line (outbox-cleared.jsonl), before the keys that empty it: the text there is
        never the owner's own, but it can be found. A log that cannot be written never stops the send. `doing` is the log line's word
        (a take-back also keeps text it leaves where it is)."""
        try:
            cleared_log.append(s.name, text)
        except OSError as e:
            log.warning("send: could not keep the text cleared from %s's input line: %s", s.name, e)
        log.info("send: %s %d characters from %s's input line (kept in %s)", doing, len(text), s.name, OB.CLEARED_FILE)

    async def _replace_box(s: S.Session, pane: str, captured: str, box_text: str, replace: str) -> Response | None:
        """The box holds text and the request asks to replace it: clear it only when it still reads exactly what the page
        saw, else refuse with what it reads now. None when it was cleared (the caller reads the pane again); a response when
        not, with nothing typed. The text is kept in the cleared-text log before the keys go in."""
        if T.shown_text(box_text) != replace:
            return _box_refused(box_text, T.box_hidden(captured), changed=True,
                                why="the pane input box changed since it was shown; nothing cleared or sent")
        _log_cleared(s, replace)
        ok, why = await T.clear_box(settings, pane)
        if ok:
            return None
        fresh = await T.capture(settings, pane)
        state, now = T.input_box(fresh)
        if state == "text":
            return _box_refused(now, T.box_hidden(fresh), changed=T.shown_text(now) != replace, why=f"{why}; nothing typed")
        return _err(409, f"{why}; nothing typed")

    async def _send_locked(s: S.Session, pane: str, text: str, paths: list[Path],
                           answered_before: str | None, retry: bool = False,
                           replace: str | None = None, clear_stray: bool = False) -> tuple[Response, str | None]:
        """Paste and submit, or answer the dialog the pane shows. Returns the response and, for a dialog answer,
        the dialog's text (what a repeat of the same answer is compared with). retry is the page's Retry of a message
        that failed: when the pane's box already holds that very message, it is submitted as it stands, not pasted again.
        replace is the text the page saw in a box it was refused for: the box is emptied first, but only while it still
        reads exactly that (a box the owner has changed since is refused again with its new text, nothing typed). Text in the box with no
        `replace` is refused with its text, as it always was, unless clear_stray (only the outbox sets it): then it is cleared the same way
        (the owner never writes in the terminal, so it is not his), kept in the cleared-text log, and a box the keys cannot empty is refused with its text, nothing typed, as before. A Retry (`retry`) keeps its own rule: a box
        that holds that very message is submitted, a box with anything else is refused with its text."""
        try:
            ppid = await T.pane_pid(settings, pane)
        except T.TmuxError as e:
            return _err(409, f"pane {pane} not found ({e})"), None
        if not S.is_same_or_descendant(s.pid, ppid):
            return _err(409, f"pane {pane} does not belong to session {s.name}; nothing sent"), None
        captured = await T.capture(settings, pane)
        # the pane's mod, when it answers, says what the prompt box holds and whether a dialog holds the keys: the box is then
        # judged by the box itself and the screen only refuses (_send_by_mod); with no answer, or a send it does not take
        # (files, a shell command, a long text), everything below runs as it always did
        probe = None
        if not paths and MB.normalize(text) and len(text) <= MOD_SEND_MAX and not text.lstrip().startswith(T.SHELL):
            probe = await MB.fill(settings, s.pid, "", "insert")
        if probe is not None:
            done = await _send_by_mod(s, pane, captured, probe, text, paths, answered_before, retry, replace, clear_stray)
            if done is not None:
                return done
        state, box_text = T.input_box(captured)
        if state == "missing":
            # a Retry of a message that was pasted while the screen could not be read as a box: the box itself may still hold it
            if retry and replace is None and not paths and answered_before is None and await _mod_confirms(s.pid, captured, text, "retry"):
                await T.send_enter(settings, pane)
                return JSONResponse({"ok": True, "imagesPasted": 0, "imagesAttached": 0, "filesPasted": 0,
                                     "resubmitted": True, "confirmedByMod": True}), None
            return await _answer_dialog(pane, captured, text, paths, answered_before)
        if answered_before is not None:
            return _duplicate(), None  # the dialog this answered is gone: a copy now would be typed as a prompt
        hidden = T.box_hidden(captured)
        if clear_stray and state == "text" and replace is None and not retry:
            replace = T.shown_text(box_text)      # text in the line is not the owner's: cleared (and logged) below, not refused (a Retry still is)
        if state == "text" and replace is not None and not (retry and not paths and T.retry_matches(box_text, text, *hidden)):
            refused = await _replace_box(s, pane, captured, box_text, replace)
            if refused is not None:
                return refused, None
            captured = await T.capture(settings, pane)  # read the emptied box afresh: its shell mode may have changed
            state, box_text = T.input_box(captured)
            retry, hidden = False, T.box_hidden(captured)
            if state == "missing":
                return _err(409, "the input box disappeared after it was cleared; nothing typed"), None
        if T.shell_mode(captured) and text.lstrip().startswith(T.SHELL):
            # the box is already in shell mode (it starts with "!"): the command's own "!" would be a second one
            text = text.lstrip()[len(T.SHELL):]
            if not text.strip() and not paths:
                return _err(400, "nothing to send after the ! the pane's shell mode already has"), None
        return await _paste_and_submit(s.pid, pane, state, text, paths, box_text if retry else None, hidden, box_text), None

    # what the page has always been told when the message did not end up submitted (the paste path's own words)
    NOT_SUBMITTED = "the input box disappeared while pasting; pasted but not submitted"

    async def _send_by_mod(s: S.Session, pane: str, captured: str, probe: MB.Filled, text: str, paths: list[Path],
                           answered_before: str | None, retry: bool,
                           replace: str | None, clear_stray: bool = False) -> tuple[Response, str | None] | None:
        """The pane's mod answered (`probe` is its answer to an empty insert: what the box holds, and whether a dialog holds
        the keys). The box is judged by the box itself, never by finding it on the screen; the screen only refuses, when it
        positively shows something over the box (T.overlay), and a screen where no box can be found is no reason to refuse.

        Returns (response, dialog text) when the send is settled here, or None to let the screen-reading path run exactly as it
        always did: a send the mod path does not take (files, whose image chips only a paste makes; a shell command, which a
        fill would send as a plain prompt; a pane already in shell mode; a long text), a mod that cannot fill (no composer, an
        unanswered fill) and a box that holds text the screen reads as text too (its rule for a box with text is unchanged:
        refuse, or Enter for a Retry of that very message, or Replace). Nothing is typed before the answers say it is safe, and
        after an Enter that did not take, the text is cleared, never submitted twice."""
        if probe.refusal == "dialog" or T.overlay(captured):
            return await _answer_dialog(pane, captured, text, paths, answered_before)
        if probe.refusal is not None or not probe.is_filled:
            return None
        if answered_before is not None:
            return _duplicate(), None  # the dialog this answered is gone: a copy now would be typed as a prompt
        want = MB.normalize(text)
        if T.shell_mode(captured):
            return None
        draft = probe.text
        if draft.strip():
            if T.input_box(captured)[0] == "text":
                return None
            # the screen cannot see the draft the mod reports (a scrolled box, a layout it does not know): the mod's text is the box
            if retry and T.retry_matches(draft, text):
                return await _enter_by_mod(s.pid, pane, MB.normalize(draft), resubmitted=True), None
            if clear_stray and replace is None and not retry:
                replace = draft                    # not the owner's text: cleared (and logged) below, not refused (a Retry still is)
            if replace is None:
                return _box_refused(draft, (False, False), exact=True), None
            if not T.retry_matches(draft, replace):
                return _box_refused(draft, (False, False), changed=True, exact=True,
                                    why="the pane input box changed since it was shown; nothing cleared or sent"), None
            _log_cleared(s, draft)
            cleared = await MB.fill(settings, s.pid, "", "replace")
            if cleared is None or not cleared.is_filled or cleared.text.strip():
                return _box_refused(cleared.text if cleared is not None and cleared.text.strip() else draft, (False, False),
                                    changed=True, exact=True, why="the input box still holds text; nothing typed"), None
        filled = await MB.fill(settings, s.pid, text, "replace")
        if filled is None or filled.refusal == "dialog" or not filled.is_filled or MB.normalize(filled.text) != want:
            # the box did not take the message as it is (or the mod did not say): leave nothing of it there
            await MB.fill(settings, s.pid, "", "replace")
            log.info("send: the pane's box did not take the message through the mod; cleared, nothing sent")
            return _err(409, NOT_SUBMITTED), None
        return await _enter_by_mod(s.pid, pane, want, resubmitted=False), None

    async def _enter_by_mod(pid: int, pane: str, want: str, resubmitted: bool) -> Response:
        """The box holds `want` (as the mod read it). One Enter, then the box is read again through the mod: no longer that text
        (empty, or anything else) means it went in; still that text for MOD_ENTER_WAIT seconds means an overlay took the Enter, so
        the text is cleared and the message reported not sent. The Enter is never pressed a second time."""
        await T.send_enter(settings, pane)
        deadline = time.monotonic() + MOD_ENTER_WAIT
        held = False
        while True:
            await asyncio.sleep(MOD_ENTER_POLL)
            now = await MB.draft(settings, pid)
            if now is not None:
                held = MB.normalize(now) == want
                if not held:
                    break
            if time.monotonic() >= deadline:
                break
        if held:
            await MB.fill(settings, pid, "", "replace")
            log.info("send: the Enter did not submit the box's text (an overlay may have taken it); cleared, not sent")
            return _err(409, NOT_SUBMITTED)
        done = {"ok": True, "imagesPasted": 0, "imagesAttached": 0, "filesPasted": 0, "confirmedByMod": True}
        return JSONResponse({**done, "resubmitted": True} if resubmitted else done)

    async def _mod_confirms(pid: int, captured: str, pasted: str, where: str) -> bool:
        """The screen cannot be read as an input box. True only when the box itself, asked through the pane's mod (modbox.py),
        holds exactly what was pasted (whitespace ignored, as a Retry's compare does: the screen wraps and indents, the box's
        own text does not) and the screen shows no numbered dialog, whose Enter would answer it. Every other case, the mod
        missing, old, silent or saying something else included, is False: the caller then refuses as it always did. The text
        is never logged."""
        if T.dialog(captured)[0]:
            return False
        got = await MB.draft(settings, pid)
        if got is None:
            return False
        if not T.retry_matches(got, pasted):
            log.info("send: the input box was not readable on the screen (%s) and the mod's prompt text is not the message; refused", where)
            return False
        log.info("send: the input box was not readable on the screen (%s); the mod's prompt text is the message, Enter pressed", where)
        return True

    async def _answer_dialog(pane: str, captured: str, text: str, paths: list[Path],
                             answered_before: str | None) -> tuple[Response, str | None]:
        """No input box: if a numbered dialog is open, a lone option number picks it (one keypress, which Claude
        Code's selection dialogs act on at once, no Enter) and "esc" cancels it. Anything else is refused."""
        options, dialog_text = T.dialog(captured)
        if not options:
            # nothing was typed. noInputBox lets the page tell a pane that is not ready yet (a session just woken, still loading its conversation)
            # from every other refusal, and ask again for a few seconds before it gives up
            return JSONResponse({"ok": False, "error": "no input box in the pane (a dialog or menu may be open); nothing sent",
                                 "noInputBox": True}, status_code=409), None
        if answered_before == dialog_text:
            return _duplicate(), None
        answer = text.strip()
        offer = f"answer with one of {', '.join(options)}, or esc; nothing sent"
        if paths or not (answer in options or answer.lower() == "esc"):
            if answer.isdigit() and not paths:
                return _err(409, f"a dialog is open in the pane and {answer} is not one of its options: {offer}"), None
            return _err(409, f"a dialog is open in the pane: {offer}"), None
        key = "Escape" if answer.lower() == "esc" else answer
        await T.send_key(settings, pane, key)
        return JSONResponse({"ok": True, "dialogAnswer": key, "imagesPasted": 0, "imagesAttached": 0}), dialog_text

    async def _paste_and_submit(pid: int, pane: str, state: str, text: str, paths: list[Path],
                                retry_box: str | None = None,
                                retry_hidden: tuple[bool, bool] = (False, False), box_text: str = "") -> Response:
        if state == "text":
            # a Retry of a message whose paste landed but whose Enter did not (or whose box read "missing" while it
            # scrolled): the box holds that message (all of it, or the part its rules say is hidden), so press Enter.
            # Anything else in the box is never submitted.
            if retry_box is not None and not paths and T.retry_matches(retry_box, text, *retry_hidden):
                await T.send_enter(settings, pane)
                return JSONResponse({"ok": True, "imagesPasted": 0, "imagesAttached": 0, "filesPasted": 0,
                                     "resubmitted": True})
            return _box_refused(box_text, retry_hidden)
        attached = 0
        # the pane turns a pasted image path into an attachment chip, which is what is counted; any other file's path
        # stays text (stored images are flat in uploads/, other files one folder down)
        images = sum(1 for p in paths if p.parent == settings.uploads_dir)
        if paths:
            before = T.count_chips(await T.capture(settings, pane))
            await T.paste(settings, pane, " ".join(str(p) for p in paths))
            for _ in range(20 if images else 0):
                await asyncio.sleep(0.15)
                attached = T.count_chips(await T.capture(settings, pane)) - before
                if attached >= images:
                    break
        if text.strip():
            await T.paste(settings, pane, (" " if paths else "") + text)
        await asyncio.sleep(0.3)
        captured = await T.capture(settings, pane)
        state, _ = T.input_box(captured)
        by_mod = False
        if state == "missing":
            # the screen cannot be read as a box: Enter only when the box's own text, from the pane's mod, is what was pasted
            pasted = " ".join(str(p) for p in paths) + (" " if paths and text.strip() else "") + (text if text.strip() else "")
            if not await _mod_confirms(pid, captured, pasted, "paste"):
                return _err(409, "the input box disappeared while pasting; pasted but not submitted")
            by_mod = True
        await T.send_enter(settings, pane)
        done = {"ok": True, "imagesPasted": images, "imagesAttached": max(attached, 0), "filesPasted": len(paths) - images}
        return JSONResponse({**done, "confirmedByMod": True} if by_mod else done)

    async def get_dialog(request: Request) -> Response:
        """The question or dialog the session's pane shows, as a card the page draws with buttons: {"card": null} or {"card": {kind, text,
        title, options: [{n, label, description, checked}]}} (T.card). Read from the screen at each request; nothing is sent to the pane."""
        s = _session(request)
        if not s:
            # no registry row (a window shown before the CLI wrote it): `?name=` finds the pane by the session's tmux name. Read-only, so the pane
            # needs no process check; the shell drawer's session is never one
            name = request.query_params.get("name") or ""
            pane = None
            # tmux's `=` does not force an exact match (a prefix, `*`, `$id` and `name:window` all resolve), so the name is checked by shape
            # before tmux sees it, and the session tmux answers with must be the name asked for, letter for letter (the shell drawer's too)
            if SESSION_NAME_RE.fullmatch(name) and name != S.SHELL_SESSION:
                try:
                    out = await T.run_tmux(settings, "list-panes", "-t", "=" + name, "-F", "#{session_name}\t#{pane_id}")
                    for ln in out.splitlines():
                        got, _, pid_ = ln.strip().partition("\t")
                        if got == name and got != S.SHELL_SESSION and T.PANE_RE.match(pid_):
                            pane = pid_
                            break
                except (T.TmuxError, asyncio.TimeoutError):
                    pane = None
            if not pane:
                return _err(404, "no live session with that pid")
        else:
            pane = await _own_pane(s)
        if not pane:
            return JSONResponse({"card": None}, headers={"Cache-Control": "no-store"})
        try:
            got = T.card(await T.capture(settings, pane))
        except T.TmuxError:
            got = None
        return JSONResponse({"card": got}, headers={"Cache-Control": "no-store"})

    async def post_dialog(request: Request) -> Response:
        """Answer the card: {"expect": the card's `text`, "key": "<option number>" or "esc"} for a choice, or {"expect", "picks": [option numbers]}
        for a multi-select question. The answer is for the question it was made on: when the pane shows another by now, 409 and nothing is sent.
        A choice is one keypress. A multi-select question gets the digit of each option whose mark differs from the one asked for, then the screen is
        read to see the marks are exactly the picks (else nothing more is sent), Down is pressed until the focus is on the row under the options, Submit or Next (read from the screen
        each time, at most one press per row and a few more), and Enter. The review Claude Code then draws is a numbered dialog, the next card."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "dialog takes application/json")
        s = _session(request)
        if not s:
            return _err(404, "no live session with that pid")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        body = body if isinstance(body, dict) else {}
        expect, key, picks = body.get("expect"), body.get("key"), body.get("picks")
        if not isinstance(expect, str) or not expect:
            return _err(400, "expect must be the words of the question the answer is for")
        if key is not None and not isinstance(key, str):
            return _err(400, "key must be an option number or esc")
        if picks is not None and not (isinstance(picks, list) and all(isinstance(n, int) and not isinstance(n, bool) for n in picks)):
            return _err(400, "picks must be a list of option numbers")
        if (key is None) == (picks is None):
            return _err(400, "give a key or picks")
        pane = s.pane_id
        if not pane:
            return _err(409, "session has no tmux pane on record")
        async with send_locks.setdefault(pane, asyncio.Lock()):
            try:
                if await _own_pane(s) != pane:
                    return _err(409, f"pane {pane} does not belong to session {s.name}; nothing sent")
                got = T.card(await T.capture(settings, pane))
                if got is None:
                    return _err(409, "no question is open in the pane; nothing sent")
                if got["text"] != expect:
                    return _err(409, "the question changed; nothing sent", changed=True)
                numbers = [str(o["n"]) for o in got["options"]]
                if key is not None:
                    if got["kind"] != "choice" and key.strip().lower() != "esc":
                        return _err(409, "this question takes several answers; nothing sent")
                    answer = "Escape" if key.strip().lower() == "esc" else key.strip()
                    if answer != "Escape" and answer not in numbers:
                        return _err(409, f"{key} is not one of the options ({', '.join(numbers)}); nothing sent")
                    await T.send_key(settings, pane, answer)
                    if answer == "Escape" or not got.get("preview"):
                        return JSONResponse({"ok": True, "sent": [answer]})
                    # a question with previews (never a permission dialog, T.preview_dialog): its number only moves the focus to the option,
                    # and Enter chooses it. Enter goes only to that same question, still drawn with its preview, with the focus read on
                    # the number: when the screen shows anything else by now, nothing more is sent.
                    await asyncio.sleep(T.SETTLE_S)
                    left = T.card(await T.capture(settings, pane))
                    if left is None or not left.get("preview") or left["text"] != got["text"]:
                        return JSONResponse({"ok": True, "sent": [answer]})
                    if left["focus"] != int(answer):
                        return _err(409, f"the focus did not move to option {answer}; Enter not pressed", sent=[answer])
                    await T.send_key(settings, pane, "Enter")
                    return JSONResponse({"ok": True, "sent": [answer, "Enter"]})
                if got["kind"] != "multi":
                    return _err(409, "this question takes one answer; nothing sent")
                if len(set(picks)) != len(picks) or any(str(n) not in numbers for n in picks):
                    return _err(409, f"picks must be among the options ({', '.join(numbers)}); nothing sent")
                sent: list[str] = []
                for o in got["options"]:
                    if (o["n"] in picks) != o["checked"]:
                        await T.send_key(settings, pane, str(o["n"]))
                        sent.append(str(o["n"]))
                multi = None
                button = got.get("button", "Submit")   # the row under the options: "Submit", or "Next" before the last question
                for _ in range(len(got["options"]) + 4):
                    await asyncio.sleep(T.SETTLE_S)
                    multi = T.multi_dialog(await T.capture(settings, pane))
                    if multi is None:
                        return _err(409, f"the question went away while the choices were set; {button} was not pressed", sent=sent)
                    marks = {r["n"] for r in multi["rows"] if r["checked"]}
                    if marks != set(picks):
                        return _err(409, f"the choices could not be set as asked; {button} was not pressed", sent=sent)
                    if multi["focus"] == "submit":
                        break
                    await T.send_key(settings, pane, "Down")
                    sent.append("Down")
                else:
                    return _err(409, f"the {button} row could not be reached; {button} was not pressed", sent=sent)
                await T.send_key(settings, pane, "Enter")
                sent.append("Enter")
            except T.TmuxError as e:
                return _err(502, f"tmux failed: {e}")
        return JSONResponse({"ok": True, "sent": sent})

    # ── the outbox: a message sent from a page is kept here until the session has taken it ─────────────────────────────
    async def _session_named(name: str) -> S.Session | None:
        rows = await run_in_threadpool(_live_and_sleeping)
        return next((x for x in rows if x.name == name), None)

    def _view(name: str, mid: str) -> dict | None:
        return next((m for m in OB.public(outbox.entries(name)) if m["id"] == mid), None)

    async def _readiness(s: S.Session, pane: str) -> tuple[str | None, str]:
        """Whether a message can be typed into the pane now, without typing: (None, "") when it can, else (reason, detail) with a reason of
        OB.REASONS. The same judgments `_send_locked` makes before it types (the pane is the session's own, no dialog or overlay holds the keys, a
        box is there and empty); this is only the look, so that a message that must wait costs no state change and no keypress. Text in the
        box is reported as "draft" with its text, but `_release` does not wait on it: that text is never the owner's, so it is cleared (and kept
        in the cleared-text log) and the message goes in; "draft" stays held only when the keys could not clear it."""
        try:
            if await _own_pane(s) != pane:
                return "pane", ""
            captured = await T.capture(settings, pane)
        except T.TmuxError:
            return "tmux", ""
        probe = await MB.fill(settings, s.pid, "", "insert")
        if (probe is not None and probe.refusal == "dialog") or T.overlay(captured):
            return "dialog", ""
        state, box_text = T.input_box(captured)
        if probe is not None and probe.refusal is None and probe.is_filled:
            return ("draft", probe.text) if probe.text.strip() else (None, "")
        if state == "missing":
            return ("dialog", "") if T.dialog(captured)[0] else ("noInput", "")
        if state == "text":
            return "draft", T.shown_text(box_text)
        return None, ""

    def _outcome(resp: Response) -> tuple[str, str | None, str, str]:
        """What `_send_locked` answered, as (kind, reason, detail, error). kind: ok (typed and submitted), key (a dialog's option was pressed),
        hold (nothing was typed: wait), pasted (typed, not submitted: the text may sit in the box), fail."""
        try:
            body = json.loads(bytes(resp.body))
        except ValueError:
            body = {}
        err = str(body.get("error") or "")
        if resp.status_code == 200:
            return ("key" if body.get("dialogAnswer") else "ok"), None, "", ""
        if isinstance(body.get("boxText"), str):
            return "hold", "draft", body["boxText"], err
        if body.get("noInputBox"):
            return "hold", "noInput", "", err
        if err.startswith("a dialog is open in the pane"):
            return "hold", "dialog", "", err
        if err == NOT_SUBMITTED:
            return "pasted", "draft", "", err
        if err.startswith("pane ") or err == "session has no tmux pane on record":
            return "hold", "pane", "", err
        if resp.status_code == 502:
            return "hold", "tmux", "", err
        return "fail", None, "", err or f"HTTP {resp.status_code}"

    def _hold(name: str, mid: str, reason: str, detail: str = "") -> None:
        """The message waits for `reason`. A reason that means the session or its pane is not there is given up on after OUTBOX_GIVE_UP s: the
        message is failed with its text kept (Edit takes it back), never dropped."""
        e = outbox.get(name, mid)
        if e is None or e["state"] != OB.HELD:
            return
        now = int(time.time() * 1000)
        lost = (e.get("lostAt") or now) if reason in ("gone", "pane", "tmux") else None
        if lost is not None and now - lost > OUTBOX_GIVE_UP * 1000:
            outbox.update(name, mid, state=OB.FAILED, reason=None, detail="",
                          error="the session did not come back, or its pane was not found, for a long while; the message was not sent")
            return
        outbox.update(name, mid, reason=reason, detail=detail, lostAt=lost)

    def _box_kept(name: str, pane: str) -> list[str]:
        """The entries that say a take-back left this pane's input line as it was (`keptBox`, on disk with them): while any does, the
        line's text is not cleared by the sender."""
        return [x["id"] for x in outbox.entries(name) if x.get("keptBox") == pane]

    def _box_emptied(name: str, pane: str) -> None:
        for i in _box_kept(name, pane):
            outbox.update(name, i, keptBox=None)

    async def _release(name: str, s: S.Session | None, locked: bool = False) -> None:
        """Send the held messages of one session, oldest first, for as long as the pane can take the next. The first one it can not send stops the
        others behind it; a message that fails does not (its text is kept and the owner is told). `locked`: the caller (a take-back) already
        holds the pane's send lock."""
        while True:
            e = outbox.head(name)
            if e is None:
                return
            mid = e["id"]
            if s is None:
                _hold(name, mid, "gone")
                return
            if s.sleeping or not s.pid:
                _hold(name, mid, "asleep")
                return
            pane = s.pane_id
            if not pane:
                _hold(name, mid, "pane")
                return
            reason, detail = await _readiness(s, pane)
            if reason is None:
                _box_emptied(name, pane)
            cur = outbox.get(name, mid)
            if cur is None or cur["state"] != OB.HELD:
                continue                      # cancelled or edited while the pane was looked at
            if cur["pasted"]:
                # a paste of this message landed and its Enter did not: only the box holding exactly it is submitted, and a box that is empty now
                # says nothing of whether it went in, so it is failed, never pasted again
                if reason == "draft" and T.retry_matches(detail, cur["text"]):
                    reason = None
                elif reason in (None, "draft"):
                    outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", pasted=False,
                                  error="the message left the pane's input box and sala can not tell whether it was sent; check the terminal")
                    continue
            elif reason == "draft" and not _box_kept(name, pane):
                reason = None     # text in the input line is not the owner's: it is cleared below, never waited for
            if reason:
                _hold(name, mid, reason, detail)
                return
            paths = [upload_path(n) for n in cur["uploads"]]
            if any(p is None or not p.is_file() for p in paths):
                outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", error="an uploaded file is missing")
                continue
            retry = bool(cur["pasted"])
            outbox.update(name, mid, state=OB.TYPING, reason=None, detail="", attempts=cur["attempts"] + 1)
            try:
                async with contextlib.nullcontext() if locked else send_locks.setdefault(pane, asyncio.Lock()):
                    resp, _answered = await _send_locked(s, pane, cur["text"], paths, None, retry, None, clear_stray=True)
            except T.TmuxError as ex:
                outbox.update(name, mid, state=OB.HELD, reason="tmux", detail="", error=str(ex)[:200])
                return
            kind, why, box, err = _outcome(resp)
            if kind == "ok":
                outbox.update(name, mid, state=OB.QUEUED, reason=None, detail="", error="", sentAt=int(time.time() * 1000), pasted=False,
                              pid=s.pid, procStart=S.proc_start(s.pid), sessionId=s.session_id)
                last_sent[pane] = ((cur["text"].strip(), tuple(cur["uploads"])), time.monotonic(), None)
                await asyncio.sleep(OUTBOX_GAP)
            elif kind == "key":
                outbox.update(name, mid, state=OB.DELIVERED, reason=None, detail="", sentAt=int(time.time() * 1000))
            elif kind == "pasted":
                outbox.update(name, mid, state=OB.HELD, reason="draft", detail="", pasted=True, error=err)
                return
            elif kind == "hold":
                outbox.update(name, mid, state=OB.HELD, error="")
                _hold(name, mid, why or "noInput", box)
                return
            else:
                outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", error=err)

    async def _track(name: str, s: S.Session | None) -> None:
        """Messages sent and not yet shown by the transcript: a user line (or a queued_command attachment) that has them makes them delivered. A
        message the session's process never read (the process ended, and the transcript has the CLI's enqueue line for it and no line that took
        it) is lost with that process: it is held again and sent again. No other evidence moves it; with none it stays queued."""
        queued = sorted((e for e in outbox.entries(name) if e["state"] == OB.QUEUED), key=lambda e: e.get("sentAt") or 0)
        if not queued or s is None:
            return
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        if path is None:
            return
        try:
            st = path.stat()
        except OSError:
            return
        dead = [e["id"] for e in queued if e.get("pid") and not S.pid_alive(e["pid"], e.get("procStart"))]
        key = ((st.st_size, st.st_mtime_ns), tuple(e["id"] for e in queued), tuple(dead))
        if track_seen.get(name) == key:
            return
        track_seen[name] = key
        msgs, _cur, _end = await run_in_threadpool(TR.read_tail_page, path, s.session_id, 120)
        rows = OB.rows_from_messages(msgs)
        # a message typed before a /clear (another conversation, the same live process) is matched apart, so that it never stands in the way
        # of the ones typed after it
        old = [e for e in queued if e.get("sessionId") not in ("", None, s.session_id) and e["id"] not in dead]
        took = set(OB.delivered_ids([e for e in queued if e not in old], rows)) | set(OB.delivered_ids(old, rows))
        for mid in took:
            outbox.update(name, mid, state=OB.DELIVERED)
        await _settle_taps(name, took)
        waiting = [e for e in queued if e["id"] not in took and e["id"] not in dead and e.get("sentAt")]
        if waiting:     # one that was pulled back into the input line (an Up nothing here accounted for) is in no queue: told, with its text
            ops = await run_in_threadpool(OB.read_ops, path, min(e["sentAt"] for e in waiting))
            for mid in OB.popped_ids(waiting, ops):
                outbox.update(name, mid, state=OB.FAILED, reason=None, detail="", sentAt=None, pid=None, procStart=None, error=PULLED_BACK)
        gone = [e for e in queued if e["id"] in dead and e["id"] not in took]
        if gone:
            ops = await run_in_threadpool(OB.read_ops, path, min(e["sentAt"] for e in gone if e.get("sentAt")) - OB.SLACK_MS)
            for mid in OB.lost_ids(gone, ops):
                outbox.update(name, mid, state=OB.HELD, reason=None, detail="", error="", sentAt=None, pid=None, procStart=None, resent=True, pasted=False)
                log.info("outbox: a message was lost with the session's process; held to be sent again")

    async def _pump_name(name: str, s: S.Session | None) -> None:
        async with pump_locks.setdefault(name, asyncio.Lock()):
            await _track(name, s)
            await _release(name, s)

    async def _pump_all() -> None:
        names = outbox.names_with_work()
        if not names:
            return
        rows = await run_in_threadpool(_live_and_sleeping)
        by_name = {x.name: x for x in rows}
        for name in names:
            try:
                await _pump_name(name, by_name.get(name))
            except Exception as e:   # one session's trouble never stops the others' messages
                log.warning("outbox: %s: %s: %s", name, type(e).__name__, " ".join(str(e).split())[:200])

    async def outbox_loop() -> None:
        while not shutting_down.is_set():
            try:
                await _pump_all()
            except Exception as e:
                log.warning("outbox: %s: %s", type(e).__name__, " ".join(str(e).split())[:200])
            try:
                await asyncio.wait_for(outbox_kick.wait(), OUTBOX_TICK)
            except asyncio.TimeoutError:
                pass
            outbox_kick.clear()

    def _outbox_name(request: Request) -> str | None:
        name = request.path_params.get("name", "")
        return name if isinstance(name, str) and 0 < len(name) <= 200 else None

    def _text_and_uploads(body: object) -> tuple[str, list[str], list[Path]] | Response:
        if not isinstance(body, dict):
            return _err(400, "body must be a JSON object")
        text = str(body.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
        names = body.get("uploads") or []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return _err(400, "bad upload names")
        paths = [upload_path(n) for n in names]
        if any(p is None for p in paths):
            return _err(400, "bad upload names")
        if any(not p.is_file() for p in paths):
            return _err(400, "an uploaded file is missing")
        if not text.strip() and not paths:
            return _err(400, "nothing to send")
        if text.lstrip().startswith(T.SHELL):
            return JSONResponse({"ok": False, "bang": True, "error": "a ! command is never held; it goes to the pane now or not at all (api/s/<pid>/send)"}, status_code=400)
        return text, names, paths

    async def _dialog_pass(s: S.Session, text: str, paths: list[Path]) -> Response | None:
        """A lone option number or esc, while the pane shows a dialog that has it: one key, at once, whatever is held ahead of it."""
        answer = text.strip()
        if paths or not s.pid or not s.pane_id or not ((len(answer) == 1 and answer.isdigit()) or answer.lower() == "esc"):
            return None
        pane = s.pane_id
        async with send_locks.setdefault(pane, asyncio.Lock()):
            try:
                if await _own_pane(s) != pane:
                    return None
                captured = await T.capture(settings, pane)
                options, _t = T.dialog(captured)
                if not options or not (answer in options or answer.lower() == "esc"):
                    return None
                resp, _ = await _answer_dialog(pane, captured, text, paths, None)
                return resp
            except T.TmuxError:
                return None

    def _reply_ref(name: str, raw: object, text: str) -> dict | Response:
        """The done line a message says it answers, as the body carried it: {"text", "at"}. Only the chat session's lines can be answered, and
        not by a command: the line goes in front of the message, which would turn a slash command into plain words."""
        line = raw.get("text") if isinstance(raw, dict) else None
        at = raw.get("at") if isinstance(raw, dict) else None
        if (not isinstance(line, str) or not line or len(line) > MO.MAX_CHARS or line != " ".join(line.split())
                or re.search(r"[\x00-\x1f\x7f-\x9f]", line) or isinstance(at, bool) or not isinstance(at, int)):
            return _err(400, 'reply must be {"text": "<line>", "at": <seconds>}')
        if name != chat_session():
            return _err(400, "only a line of the chat session can be replied to")
        if text.lstrip().startswith("/"):
            return _err(400, "a command cannot be a reply to a line")
        if isinstance(raw, dict) and "ready" in raw:   # a tap on a ready row: the message is the turn that names the line (outbox.READY_TAP)
            ready = raw["ready"]
            if isinstance(ready, bool) or not isinstance(ready, int) or not 0 < ready < 10**11 or not OB.ready_tap_names(text, line):
                return _err(400, 'a reply with "ready" must be the turn that names the line (outbox.READY_TAP)')
            return {"text": line, "at": at, "ready": ready}
        return {"text": line, "at": at}

    def _ready_taps(name: str) -> dict[tuple[str, int], bool]:
        """The turns the owner's taps on ready rows sent, by their line (text, at): True while the turn waits (held, being typed, queued), False once the
        session has read it (chatpage.assemble). A turn that failed or was withdrawn is none: its row is a plain ready row again."""
        out: dict[tuple[str, int], bool] = {}
        for e in outbox.entries(name):
            r = e.get("reply")
            if r and r.get("ready") and e["state"] in (OB.HELD, OB.TYPING, OB.QUEUED, OB.DELIVERED):
                key = (r["text"], r["at"])
                out[key] = e["state"] != OB.DELIVERED and out.get(key, True)
        return out

    async def _settle_taps(name: str, mids) -> None:
        """A ready row's line leaves the list once the session has read the turn its tap sent (a cancel before that leaves the row where it was)."""
        for mid in mids:
            e = outbox.get(name, mid)
            r = e.get("reply") if e else None
            if r and r.get("ready"):
                try:
                    await run_in_threadpool(MO.confirm, settings.motion_dir, name, r["text"], r["at"])
                except OSError as ex:   # the row is left out by the outbox's own entry (chatpage.assemble) until the line can be removed
                    log.warning("outbox: %s: the ready line tapped was not removed: %s", name, type(ex).__name__)

    async def _enqueue(name: str, s: S.Session, text: str, names: list[str], cid: str | None, reply: dict | None = None) -> dict | None:
        e, created = outbox.add(name, text, names, cid, reply)
        if created:
            outbox_kick.set()
            await _pump_name(name, s)   # try it now: the answer says where the message is
        view = _view(name, e["id"])
        # a reply the server has taken (held, typed or read) is the owner's answer to its line: that done line, and no other, leaves the list.
        # The kept message's own reference counts, so a repeated cid clears what that message names. A message that failed clears nothing
        if view and view.get("reply") and not view["reply"].get("ready") and view["state"] not in (OB.FAILED, OB.WITHDRAWN):
            try:
                await run_in_threadpool(MO.confirm, settings.motion_dir, name, view["reply"]["text"], view["reply"]["at"])
            except OSError as ex:   # the message is taken all the same: the line stays, to be confirmed by hand
                log.warning("outbox: %s: the line replied to was not cleared: %s", name, type(ex).__name__)
        return view

    async def outbox_get(request: Request) -> Response:
        name = _outbox_name(request)
        if not name:
            return _err(404, "no such session")
        return JSONResponse({"ok": True, "messages": OB.public(outbox.entries(name)), "version": outbox.version(name)}, headers={"Cache-Control": "no-store"})

    async def outbox_post(request: Request) -> Response:
        """A message from a page. 200 {ok, message, messages}: `message.state` says where it is (held with its reason, queued, delivered or failed);
        a lone option number or esc that answers a dialog open now is pressed at once and not kept ({ok, dialogAnswer}); a `!` command is refused
        here (400, bang: true) and goes through api/s/<pid>/send, which holds nothing. With `reply` (_reply_ref) the message answers a done line
        of the chat session: it is always kept (never pressed as a key), names the line, and takes it off the list once taken (_enqueue)."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        name = _outbox_name(request)
        s = await _session_named(name) if name else None
        if not s:
            return _err(404, "no session with that name")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        got = _text_and_uploads(body)
        if isinstance(got, Response):
            return got
        text, names, paths = got
        cid = body.get("cid") if isinstance(body.get("cid"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", body["cid"]) else None
        reply = None
        if body.get("reply") is not None:
            reply = _reply_ref(name, body["reply"], text)
            if isinstance(reply, Response):
                return reply
            if reply.get("ready"):
                text = OB.normalize_tap(text)   # a tap from a page opened before the English turn: the session gets the current one, never the old Korean question
        try:
            passed = None if reply else await _dialog_pass(s, text, paths)
            if passed is not None:
                return passed
            def repeat_tap():
                return next((e for e in outbox.entries(name) if (e.get("reply") or {}).get("ready") and e["reply"]["text"] == reply["text"]
                             and e["reply"]["at"] == reply["at"] and e["state"] in (OB.HELD, OB.TYPING, OB.QUEUED, OB.DELIVERED)), None)

            again = repeat_tap() if reply and reply.get("ready") else None   # a second tap on a line whose turn waits or was read sends nothing more: it gets that turn's own answer
            if reply and reply.get("ready") and not again:
                if not await _is_open_ready_row(name, reply["text"], reply["at"], reply["ready"]):
                    return _err(409, "that line is not a ready row now (it is gone, done, or ready at another time); nothing was sent")
                again = repeat_tap()   # the check above awaited: another tap may have got in; no await from here to outbox.add, so one row gives one turn
            view = _view(name, again["id"]) if again else await _enqueue(name, s, text, names, cid, reply)
        except T.TmuxError as e:
            return _err(502, f"tmux failed: {e}")
        return JSONResponse({"ok": True, "message": view, "messages": OB.public(outbox.entries(name))}, headers={"Cache-Control": "no-store"})

    def _forget_sent(pane: str | None, sig: tuple) -> None:
        """A message taken back may be sent again at once: the pane's double-submit window forgets it."""
        if pane and (prev := last_sent.get(pane)) and prev[0] == sig:
            del last_sent[pane]

    def _too_late(name: str, e: dict) -> Response:
        said = {OB.DELIVERED: "the session already has that message",
                OB.QUEUED: "the session has already taken that message from its queue"}.get(
                    e["state"], "that message is already in the session's input, and sala can not take it back from there")
        return JSONResponse({"ok": False, "tooLate": True, "state": e["state"], "error": f"too late: {said}; nothing was changed",
                             "message": _view(name, e["id"])}, status_code=409)

    def _busy(name: str, mid: str, why: str, changed: bool = False) -> Response:
        """A queued message that can not be taken back now: 409 busy, with why. nothing was changed unless `changed` says the Up went in."""
        e = outbox.get(name, mid)
        tail = "the message is kept as failed; check the terminal" if changed else "nothing was changed"
        return JSONResponse({"ok": False, "busy": True, "state": e["state"] if e else None, "error": f"busy: {why}; {tail}",
                             "message": _view(name, mid)}, status_code=409)

    def _pane_busy_why(reason: str) -> str:
        return {"dialog": "a dialog is open in the pane", "draft": "the pane's input line holds text",
                "pane": "the session's pane is not there", "tmux": "tmux could not read the pane"}.get(
                    reason, "the session is not ready to take a message back")

    async def _watch_take_back(path: Path, pane: str, mark: int, wanted: list[tuple[str, str]]) -> tuple:
        """After an Up: read the transcript lines written since `mark` until they speak of every message of `wanted` and, for one popped, the
        input box shows text, or TAKE_BACK_WAIT s have passed. (popped, taken, left, extra, the lines read, the pane as captured: ""
        when tmux could not). Nothing is typed."""
        end = time.monotonic() + TAKE_BACK_WAIT
        while True:
            await asyncio.sleep(T.SETTLE_S)
            ops = await run_in_threadpool(OB.read_ops, path, 0, OB.TAKE_BACK_MAX_BYTES, mark)
            popped, taken, left, extra = OB.settle_take_back(wanted, ops)
            try:
                captured = await T.capture(settings, pane)
                if not left and not popped and T.input_box(captured)[0] != "text":
                    await asyncio.sleep(T.SETTLE_S)    # all taken first: an old prompt the Up recalled may not be drawn yet
                    captured = await T.capture(settings, pane)
            except T.TmuxError:
                captured = ""
            if (not left and (T.input_box(captured)[0] == "text" or not popped)) or time.monotonic() >= end:
                return popped, taken, left, extra, ops, captured

    def _same_run(s: S.Session, e: dict) -> bool:
        return e.get("pid") in (None, s.pid) and e.get("sessionId") in ("", None, s.session_id)

    def _typed_lately(name: str, s: S.Session) -> list[dict]:
        """What sala typed into this session's pane in the last LINE_PATIENCE s: outbox messages (a delivered one too, so that its line
        is not taken for a later one with the same words) and what api/s/<pid>/send typed."""
        since = int(time.time() * 1000) - int(LINE_PATIENCE * 1000)
        typed = [e for e in outbox.entries(name) if e["state"] in (OB.QUEUED, OB.DELIVERED) and _same_run(s, e)]
        typed += [{**d, "id": f"direct-{i}", "state": None} for i, d in enumerate(typed_direct.get(s.pane_id, []))
                  if d["sessionId"] == s.session_id]
        return [e for e in typed if (e.get("sentAt") or 0) > since]

    async def _unshown(path: Path, s: S.Session, typed: list[dict]) -> list[dict]:
        """Of `typed`, those not marked delivered that no transcript line shows: no enqueue line (OB.unaccounted), and no user line or
        command record that has them (a message typed at an idle pane is never queued)."""
        if not typed:
            return []
        ops = await run_in_threadpool(OB.read_ops, path, min(e["sentAt"] for e in typed) - OB.SLACK_MS, OB.TAKE_BACK_MAX_BYTES)
        left = [e for e in OB.unaccounted(typed, ops) if e["state"] != OB.DELIVERED]
        if not left:
            return []
        msgs, _cur, _end = await run_in_threadpool(TR.read_tail_page, path, s.session_id, 120)
        shown = set(OB.delivered_ids(left, OB.rows_from_messages(msgs)))
        commands = [(OB.ts_ms(m.get("ts")) or 0, OB.norm_text(b.get("text")).lstrip("! "))
                    for m in msgs for b in m.get("blocks") or [] if b.get("kind") == "command"]
        return [e for e in left if e["id"] not in shown
                and not any(t >= e["sentAt"] - OB.SLACK_MS and c == OB.norm_text(e["text"]).lstrip("! ") for t, c in commands)]

    async def _take_back(name: str, s: S.Session, mid: str) -> Response | None:
        """Take a queued message back out of the pane's queue, so that its owner can cancel or edit it. The CLI can not drop one queued
        message: one Up pulls its whole queue into the input box. So, with the pane's locks held from the first look to the last resend (no
        other send of sala-web's can come between): every message sala typed lately must show in the transcript (the CLI may hold one whose
        line it has not written, which the Up would pull too: waited for TAKE_BACK_LINE_WAIT s), the transcript's queue must hold the
        message and nothing sala did not send, no queued message may have an upload, and no dialog may be open; text in the input line is
        cleared first (and kept, as before any outbox send). The messages about to be pulled are marked `typing` before the key (a server
        that stops now leaves them failed with their text, never sent twice). After the Up the transcript's own lines say which came back
        (popAll) and which the session took first, and the input box says what is in it: the message is withdrawn, the others that came
        back are cleared out of the box and typed again, in their order, and one the session took stays its own. Text in the box that is
        none of these is kept as a failed message and in the cleared-text log. A box with a folded paste, or with rows out of view
        above, is read only when it holds the messages the popAll lines name, in their order, up to its end (OB.box_matches), and with
        rows out of view only when no message typed lately is unaccounted for; what it showed is then logged before it is cleared. Any
        other box that can not be read whole is left as it is, the messages it may hold are failed with their text, and a failed entry
        says that the message taken back may be in it too.

        Returns None when the message is withdrawn (or was never typed). Otherwise the refusal: 409 tooLate for a message the session has
        taken; 409 busy with nothing changed; or, after an Up no line accounts for, 409 busy with the unaccounted messages failed, their text
        kept and never sent again by sala."""
        pane = s.pane_id
        if not pane or s.sleeping or not s.pid:
            return _busy(name, mid, _pane_busy_why("pane"))
        async with pump_locks.setdefault(name, asyncio.Lock()), send_locks.setdefault(pane, asyncio.Lock()):
            deadline = time.monotonic() + TAKE_BACK_LINE_WAIT
            while True:
                await _track(name, s)    # a message the transcript already shows is the session's
                e = outbox.get(name, mid)
                if e is None:
                    return _err(404, "no such message")
                if e["state"] in (OB.HELD, OB.FAILED, OB.WITHDRAWN):
                    return None      # not in the pane (any more): the caller withdraws it
                if e["state"] != OB.QUEUED:
                    return _too_late(name, e)
                queued = sorted((x for x in outbox.entries(name) if x["state"] == OB.QUEUED and _same_run(s, x)), key=lambda x: x.get("sentAt") or 0)
                if mid not in {x["id"] for x in queued}:
                    return _busy(name, mid, "the message went to an earlier run of this session")
                path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
                if path is None:
                    return _busy(name, mid, "the session's transcript can not be read to find its queue")
                uploaded = "a queued message has an upload, which can not be taken back"    # its queue line holds a file path too
                if e["uploads"]:
                    return _busy(name, mid, uploaded)
                if not await _unshown(path, s, _typed_lately(name, s)):
                    break
                if time.monotonic() >= deadline:      # an Up now could pull a message nothing here knows to be in the queue
                    return _busy(name, mid, "a message just typed into the pane is not in the transcript yet; try again in a few seconds")
                await asyncio.sleep(TAKE_BACK_LINE_POLL)
            # the queue this process holds: every line since it started (else since the oldest queued message), and where the file ends now
            since = (s.started_at or min(x.get("sentAt") or 0 for x in queued)) - OB.SLACK_MS
            mark, ops = await run_in_threadpool(OB.snapshot_ops, path, since, OB.TAKE_BACK_MAX_BYTES)
            wanted, foreign = OB.match_queue(OB.queue_items(ops), queued)
            if mid not in {i for i, _t in wanted}:
                seen = [o for o in ops if o["text"] == OB.norm_text(e["text"]) and o["ts"] >= (e.get("sentAt") or 0) - OB.SLACK_MS]
                if any(o["op"] == "enqueue" for o in seen):
                    return _too_late(name, e)
                return _busy(name, mid, "the pane's queue does not show the message")
            if foreign:
                return _busy(name, mid, uploaded if any(x["uploads"] for x in queued)
                             else "the pane's queue holds something sala can not take back and send again")
            pulled = [i for i, _t in wanted]
            if any(x["uploads"] for x in queued if x["id"] in pulled):
                return _busy(name, mid, uploaded)
            reason, detail = await _readiness(s, pane)
            if reason is None:
                _box_emptied(name, pane)
            elif reason == "draft" and _box_kept(name, pane):
                return _busy(name, mid, "the pane's input line holds text an earlier take-back left there; check the terminal")
            if reason == "draft":      # text in the input line is not the owner's: kept in the log and cleared, as before a send
                _log_cleared(s, detail)
                try:
                    await T.clear_box(settings, pane)
                except T.TmuxError:
                    pass
                reason, detail = await _readiness(s, pane)
            if reason is not None:
                return _busy(name, mid, _pane_busy_why(reason))

            def settle(ids, state: str, **fields) -> None:
                for i in ids:
                    outbox.update(name, i, state=state, **fields)

            unsent = {"reason": None, "detail": "", "pasted": False, "sentAt": None, "pid": None, "procStart": None}
            try:
                settle(pulled, OB.TYPING)
                try:
                    # the last look, with nothing between it and the key: an Up into a box with text would not bring the queue back whole
                    if T.input_box(await T.capture(settings, pane))[0] != "empty":
                        settle(pulled, OB.QUEUED)
                        return _busy(name, mid, "the pane's input line was not empty just before the take-back")
                    await T.send_take_back_key(settings, pane, "Up")
                except T.TmuxError as ex:
                    settle(pulled, OB.QUEUED)
                    return _busy(name, mid, f"the key could not be sent ({str(ex)[:120]})")
                popped, taken, left, extra, ops, captured = await _watch_take_back(path, pane, mark, wanted)
                state, box = T.input_box(captured)
                if not popped and not taken and not extra and state != "text":
                    settle(pulled, OB.QUEUED)
                    if state != "empty":      # a box that can not be seen may hold them: the sender does not clear what it finds there
                        outbox.update(name, mid, keptBox=pane)
                    return _busy(name, mid, "the Up took nothing back")
                settle(taken, OB.QUEUED)       # the session's now: the transcript check marks them delivered
                if mid in popped:
                    settle([mid], OB.WITHDRAWN, reason=None, detail="")
                extras: list[str] = []
                for text in extra:      # queued but not in the look's queue: it came back too, so it is typed again
                    known = next((x["id"] for x in outbox.entries(name) if x["state"] == OB.QUEUED and x["id"] not in pulled + extras
                                  and OB.norm_text(x["text"]) == OB.norm_text(text)), None)
                    # a listed message whose enqueue line was written late is held in its own place; another joins at the end, as it was typed
                    extras.append(known or outbox.add(name, text, [])[0]["id"])
                # sala's other messages that no line speaks of: the Up may have pulled them too
                others = [x for x in await _unshown(path, s, queued) if x["id"] not in pulled + extras
                          and outbox.get(name, x["id"])["state"] == OB.QUEUED]
                back = [i for i in popped if i != mid] + extras      # list order is the order they were typed
                shown = T.shown_text(box) if state == "text" else ""
                above, below = T.box_hidden(captured) if state == "text" else (False, False)
                seen_all = state == "text" and not above and not below
                folded = bool(OB.PASTE_CHIP_RE.search(shown))
                # a box with a fold, or with rows out of view above, is read when it holds the messages the popAll lines name, in their
                # order, up to its end (OB.box_matches, on each text as sala-web pasted it)
                matched = False
                if state == "text" and (folded or above) and not below:
                    named = dict(wanted)
                    order = OB.pop_order(ops, [(i, named[i]) for i in popped] + [(i, OB.norm_text(t)) for i, t in zip(extras, extra)])
                    matched = order is not None and OB.box_matches(shown, [outbox.get(name, i)["text"] for i in order], above)
                    if matched and above:      # rows out of view: only when no message typed lately may be among them unnamed
                        unshown = await _unshown(path, s, _typed_lately(name, s))
                        matched = not left and not others and not [x for x in unshown if x["id"] not in extras]
                whole = state == "empty" or matched or (seen_all and not folded)
                if not whole:
                    if shown:
                        _log_cleared(s, shown, "leaving")
                    lost = back + left + [x["id"] for x in others]
                    if not lost and mid not in popped and shown:      # nothing of sala's to hang it on: what can be seen is kept
                        lost = [outbox.add(name, shown, [])[0]["id"]]
                    settle(lost, OB.FAILED, error=TAKE_BACK_UNREAD, keptBox=pane, **unsent)
                    outbox.update(name, mid, keptBox=pane)      # on disk, so that no sender clears this line, even after a restart
                    if mid in popped:      # the answer says withdrawn, and the message is in that line too: told on the page, with its text
                        x, _new = outbox.add(name, outbox.get(name, mid)["text"], [])
                        outbox.update(name, x["id"], state=OB.FAILED, error=TAKE_BACK_STILL_THERE, keptBox=pane)
                    log.warning("outbox: %s: the input box could not be read whole after a take-back; left as it is, %d messages failed, text kept",
                                name, len(lost))
                else:
                    cands = ([outbox.get(name, i)["text"] for i in popped] + extra + [outbox.get(name, i)["text"] for i in left]
                             + [x["text"] for x in others])
                    # a box that matched leaves nothing over, and nothing else of sala's can be in it
                    found, rest = ([False] * len(cands), []) if matched else OB.box_parts(shown, cands)
                    back += [x["id"] for x, here in zip(others, found[len(cands) - len(others):]) if here]
                    settle(left, OB.FAILED, error=TAKE_BACK_UNCONFIRMED, **unsent)
                    settle(back, OB.HELD, error="", resent=True, **unsent)
                    keep = bool(left)      # whether the box's text goes into the cleared-text log before it is cleared
                    # nothing was queued any more: the Up recalls an old prompt, which is no lost text when the session has it
                    if rest and not (popped or extra or left or any(found)):
                        had = {OB.norm_text(outbox.get(name, i)["text"]) for i in taken}
                        rest = [x for x in rest if OB.norm_text(x) not in had]
                        if rest:
                            keep = True
                            msgs, _cur, _end = await run_in_threadpool(TR.read_tail_page, path, s.session_id, 120)
                            had = {r[1] for r in OB.rows_from_messages(msgs)}
                            rest = [x for x in rest if OB.norm_text(x) not in had]
                    if shown and (keep or rest or above):      # rows out of view were never read: what could be seen is logged
                        _log_cleared(s, shown)
                    for text in rest:
                        x, _new = outbox.add(name, text, [])
                        outbox.update(name, x["id"], state=OB.FAILED, error=TAKE_BACK_STRAY)
                    if rest:
                        log.warning("outbox: %s: %d pieces of text in the input box after a take-back are no message taken back; kept as failed",
                                    name, len(rest))
                    # all the box holds is accounted for: typed again below, kept as failed, or the session's already
                    if state == "text":
                        try:
                            ok, why = await T.clear_box(settings, pane)
                        except T.TmuxError as ex:
                            ok, why = False, str(ex)[:200]
                        if not ok:
                            log.warning("outbox: %s: the input box was not cleared after a take-back (%s); the sender clears it before it sends", name, why)
                if left:
                    log.warning("outbox: %s: a take-back could not be confirmed for %d messages; failed, text kept", name, len(left))
                await _release(name, s, locked=True)
            finally:
                for i in pulled:      # nothing stays `typing`: that would stop the session's sender
                    x = outbox.get(name, i)
                    if x is not None and x["state"] == OB.TYPING:
                        outbox.update(name, i, state=OB.FAILED, error="the take-back stopped half way; check the terminal before sending this again", **unsent)
                outbox_kick.set()
            if mid in popped:
                return None
            if mid in taken:
                return _too_late(name, outbox.get(name, mid))
            return _busy(name, mid, "the result could not be confirmed", changed=True)

    async def outbox_cancel(request: Request) -> Response:
        """Cancel a held, failed or queued message: it is withdrawn and will not be sent. 200 {ok, message, messages} with the text and uploads,
        which is what an Edit puts back in the composer. A queued one is first taken back out of the pane's queue (_take_back: the other queued
        messages go back to the held list, in order); 409 busy when the pane can not take it back now, 409 tooLate for a message the session has
        already taken or is typing; 404 for an id the list does not hold."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        name = _outbox_name(request)
        if not name:
            return _err(404, "no such message")
        mid = request.path_params["mid"]
        e = outbox.get(name, mid)
        if e is None:
            return _err(404, "no such message")
        pane = None
        sig = (e["text"].strip(), tuple(e["uploads"]))
        if e["state"] in (OB.QUEUED, OB.TYPING):
            s = await _session_named(name)
            if s is None:
                return _busy(name, mid, "the session is not running")
            pane = s.pane_id
            try:
                refusal = await _take_back(name, s, mid)
            except T.TmuxError as ex:
                return _err(502, f"tmux failed: {ex}")
            if refusal is not None:
                return refusal
        try:
            e = outbox.withdraw(name, mid)
        except OB.NotFound:
            return _err(404, "no such message")
        except OB.TooLate as late:
            return _too_late(name, late.entry)
        _forget_sent(pane, sig)
        return JSONResponse({"ok": True, "message": _view(name, e["id"]), "messages": OB.public(outbox.entries(name))}, headers={"Cache-Control": "no-store"})

    async def outbox_edit(request: Request) -> Response:
        """Edit a held, failed or queued message: the old one is withdrawn first (a queued one is taken back out of the pane's queue, _take_back),
        then the new text joins at the end of the list (a message that was ahead of others does not keep its place). 200 {ok, message (the new
        one), withdrawn (the old id)}; 409 busy or tooLate, nothing changed, when the old one can not be taken back now."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        name = _outbox_name(request)
        s = await _session_named(name) if name else None
        if not s:
            return _err(404, "no session with that name")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        got = _text_and_uploads(body)
        if isinstance(got, Response):
            return got
        text, names, _paths = got
        old = outbox.get(name, request.path_params["mid"])
        if old is None:
            return _err(404, "no such message")
        reply = old.get("reply")   # an edited reply still answers its line
        if reply and reply.get("ready"):
            return _err(409, "a tap on a ready row is not edited: cancel it and tap the row again; nothing was changed")
        if reply:
            reply = _reply_ref(name, reply, text)
            if isinstance(reply, Response):
                return reply
        if old["state"] in (OB.QUEUED, OB.TYPING):
            try:
                refusal = await _take_back(name, s, old["id"])
            except T.TmuxError as ex:
                return _err(502, f"tmux failed: {ex}")
            if refusal is not None:
                return refusal
        try:
            outbox.withdraw(name, old["id"])
        except OB.TooLate as late:
            return _too_late(name, late.entry)
        try:
            view = await _enqueue(name, s, text, names, None, reply)
        except T.TmuxError as e:
            return _err(502, f"tmux failed: {e}")
        return JSONResponse({"ok": True, "message": view, "withdrawn": old["id"], "messages": OB.public(outbox.entries(name))}, headers={"Cache-Control": "no-store"})

    async def stop_bang(request: Request) -> Response:
        """Stop the `!` command running in the session's pane: Escape, and, if the command still runs STOP_WAIT
        seconds later, Ctrl-C. Only while one runs (the pane shows it: T.bang_pane; a transcript record that says one runs
        and a pane without an input box count too); otherwise 409 and nothing is sent. The keys go to that session's own
        pane, under the pane's send lock."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "stop takes application/json")
        s = _session(request)
        if not s:
            return _err(404, "no live session with that pid")
        pane = s.pane_id
        if not pane:
            return _err(409, "session has no tmux pane on record")
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)

        async def running() -> bool:
            if await _bang_screen(pane) is not None:
                return True
            bang = await run_in_threadpool(TR.bang_running, path) if path else None
            return bool(bang) and await _bang_screen(pane, bang) is not None

        async with send_locks.setdefault(pane, asyncio.Lock()):
            try:
                if await _own_pane(s) != pane:
                    return _err(409, f"pane {pane} does not belong to session {s.name}; nothing sent")
                if not await running():
                    return _err(409, "no ! command is running in this session; nothing sent")
                await T.send_key(settings, pane, "Escape")
                sent = ["Escape"]
                await asyncio.sleep(STOP_WAIT)
                if await running():
                    await T.send_key(settings, pane, T.STOP_KEY)
                    sent.append(T.STOP_KEY)
            except T.TmuxError as e:
                return _err(502, f"tmux failed: {e}")
        return JSONResponse({"ok": True, "sent": sent})

    async def send_now(request: Request) -> Response:
        """Press "send the waiting messages now" in the session's pane, only where it loses nothing (sendnow.py): the outbox's
        readiness check (own pane, no dialog, an empty input line), then the screen, then, last and next to the key, the transcript.
        A pane that had the chord less than SEND_NOW_WINDOW ago is refused first: its screen may not show the first press yet.
        Every refusal carries its code (SN.CODES), by which the page words it in its own language."""
        def no(status: int, why: str) -> Response:
            return _err(status, why, code=SN.CODES[why])

        if _cross_origin(request):
            return no(403, SN.CROSS_ORIGIN)
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return no(415, SN.NOT_JSON)
        s = _session(request)
        if not s:
            return no(404, SN.NOT_LIVE)
        pane = s.pane_id
        if not pane:
            return no(409, SN.NO_PANE)
        async with send_locks.setdefault(pane, asyncio.Lock()):
            if time.monotonic() - sent_now.get(pane, float("-inf")) < SEND_NOW_WINDOW:
                return no(409, SN.JUST_PRESSED)
            try:
                reason, _detail = await _readiness(s, pane)
                if reason:
                    return no(409, SN.NOT_READY.get(reason, SN.UNREADABLE))
                why = SN.screen_refusal(await T.capture(settings, pane))
                if why is None:
                    path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
                    why = await run_in_threadpool(SN.transcript_refusal, path)
                if why:
                    return no(409, why)
                sent_now[pane] = time.monotonic()   # before the keys: a press that failed or was cut off may still have reached the pane
                await T.send_now_chord(settings, pane)
            except T.TmuxError as e:
                return _err(502, SN.TMUX_FAILED.format(detail=e), code=SN.CODES[SN.TMUX_FAILED], detail=str(e))
        return JSONResponse({"ok": True})

    async def shell_open(request: Request) -> Response:
        """Make sure the Shell drawer's tmux session (SALA_SHELL_SESSION) exists; the drawer calls it each time it opens,
        before it loads (or reloads) the ttyd iframe, because ttyd-tmux-attach attaches only to a session that is there.
        Creates a plain login bash in the home directory when missing, touches an existing one not at all. `created` tells
        the page the old terminal is gone (the shell had ended), so it reloads the iframe."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "shell/open takes application/json")
        try:
            created = await T.ensure_shell_session(settings)
        except (T.TmuxError, OSError, asyncio.TimeoutError) as e:
            return _err(502, f"could not start the shell: {e}")
        return JSONResponse({"ok": True, "session": SHELL_SESSION, "created": created})

    async def shell_keys(request: Request) -> Response:
        """One key of the Shell drawer's key row (the phone's Esc, Tab, Ctrl+letter, arrows, Ctrl+C) into the shell session
: {"key": "<tmux key name>"}, from the fixed list T.SHELL_KEYS only, never text; 400 for anything else.
        Same guards as the other POSTs: the origin check and JSON."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "shell/keys takes application/json")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        key = body.get("key") if isinstance(body, dict) else None
        if not isinstance(key, str) or key not in T.SHELL_KEYS:
            return _err(400, "key must be one of: " + ", ".join(sorted(T.SHELL_KEYS)))
        try:
            await T.send_shell_key(settings, key)
        except (T.TmuxError, OSError, asyncio.TimeoutError) as e:
            return _err(502, f"tmux failed: {e}")
        return JSONResponse({"ok": True, "sent": key})

    keylog = KL.KeyLog(settings.state_dir / KL.FILE_NAME)

    async def shell_keylog(request: Request) -> Response:
        """The Shell terminal's key log (keylog.py): what the keyboard sends to the frame, to find why the Hangul/English key does nothing.
        A JSON list of at most KL.MAX_EVENTS events in at most KL.MAX_BODY bytes; each is checked and rebuilt by KL.clean, one that
        fails is dropped (a typed character most of all). Same guards as the other POSTs: the origin check and JSON."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "shell/keylog takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > KL.MAX_BODY:
                return _err(400, f"body over {KL.MAX_BODY} bytes")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return _err(400, "body must be JSON")
        if not isinstance(body, list) or len(body) > KL.MAX_EVENTS:
            return _err(400, f"body must be a JSON list of at most {KL.MAX_EVENTS} events")
        try:
            n = await run_in_threadpool(keylog.append, KL.clean_all(body))
        except OSError as e:
            return _err(500, f"could not write the key log: {e.strerror or e}")
        return JSONResponse({"ok": True, "n": n})

    async def get_prefs(request: Request) -> Response:
        prefs = {k: v for k, v in (await run_in_threadpool(_read_prefs, prefs_path)).items() if k != "displayNames"}   # the names are in /api/account, each for its own address
        if not await run_in_threadpool(owners.is_owner, request):
            prefs = {**prefs, "v3Advanced": False}   # Advanced is the owner's (owner.py): another account never reads it as on, whatever the file holds
        return JSONResponse(prefs, headers={"Cache-Control": "no-store"})

    async def put_prefs(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "prefs take application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > PREFS_MAX_BYTES:
                return _err(413, "prefs too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        patch = _validate_prefs(body)
        if isinstance(patch, str):
            return _err(400, patch)
        # the owner check is a thread hop: only a patch that sets Advanced waits on it before the write, so the saves of a quick run of moves (the
        # card order) keep the order they came in; the answer's own check comes after the write
        if "v3Advanced" in patch and not await run_in_threadpool(owners.is_owner, request):
            return OW.refusal()   # the saved Advanced setting is the owner's to change (owner.py)
        async with prefs_lock:
            prefs = await run_in_threadpool(_read_prefs, prefs_path)
            prefs.update(patch)
            if len(json.dumps(prefs, ensure_ascii=False).encode()) > PREFS_MAX_BYTES:
                return _err(413, "prefs too large")
            try:
                await run_in_threadpool(_write_prefs, prefs_path, prefs)
            except OSError as e:
                return _err(500, f"could not save prefs: {e.strerror or e}")
        is_owner = await run_in_threadpool(owners.is_owner, request)
        return JSONResponse({"ok": True, **{k: v for k, v in prefs.items() if k != "displayNames"}, **({} if is_owner else {"v3Advanced": False})})

    async def post_read(request: Request) -> Response:
        """The owner opened a session: its read marker moves up to its latest reply (unread.py). The server takes the time from
        the transcript, so a page cannot mark a reply it was not shown."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "read takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or not name:
            return _err(400, 'body must be {"name": "<session name>"}')
        live = await run_in_threadpool(S.read_live_sessions, settings)
        found = next((x for x in live if x.name == name), None)
        if found is None:
            return _err(404, "no live session with that name")
        # a Slack agent is read in Slack and has no read-marker row (unread.py): opening it moves nothing and writes nothing.
        # Its surface comes from the registry row or the roles entry, the two places the session list reads it from
        await run_in_threadpool(lambda: S.attach_agent_ids(live, S.load_agent_rows(settings.sala_state_dir / "sessions.json")))
        role = (await roles.get()).get(found.name) or {}
        if found.surface == "slack" or role.get("surface") == "slack":
            return JSONResponse({"ok": True, "name": found.name, "moved": False}, headers={"Cache-Control": "no-store"})
        moved = await run_in_threadpool(read_state.mark_read, found.name, found.cwd, found.session_id)
        return JSONResponse({"ok": True, "name": found.name, "moved": moved}, headers={"Cache-Control": "no-store"})

    # THE NEW SESSION FORM (spawn.py has the shapes, the argv and the
    # parsing). The form is the one way this app makes a session, and it makes none itself: a submit is one `sala op
    # spawn …` run as an argv list, with the same origin and content-type guards as send and prefs, every field checked
    # here against the shapes lib/op.sh checks (so a bad one is a 400 here and never reaches sala), the mandate written to
    # a file under state_dir/mandates/ and only its path on the command line, and one spawn in flight at a time (a second
    # while one runs is refused with 409 busy: the page disables its button meanwhile, and the queue would refuse a second
    # spawn of the same name anyway). Nothing typed is logged.
    async def lane_default() -> str:
        """The lane a spawn with no --lane launches on (`sala lane --json`, its `default`); "" when sala cannot say."""
        try:   # a few seconds, not LN.TIMEOUT: a slow sala must not hold the form's options (the label then says "use default" alone)
            rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], SP.LANE_DEFAULT_TIMEOUT)
        except (OSError, TimeoutError):
            return ""
        return LN.default_of(out) if rc == 0 else ""

    async def spawn_options(request: Request) -> Response:
        # what an empty lane, model or effort follows (the form says "use default (<value>)"); "" = could not be read.
        # The project list and the three readings are asked together, so the slowest of them is the wait, not their sum
        projects, lane, claude = await asyncio.gather(pages.get(), lane_default(), run_in_threadpool(SP.claude_defaults, settings.claude_dir))
        defaults = {"lane": lane, **claude}
        return JSONResponse({"projects": projects, "dirs": settings.page_dirs, "lanes": spawn_lanes(), "efforts": list(SP.EFFORTS),
                             "models": list(SP.MODELS), "defaults": defaults,
                             "nameMax": SP.NAME_MAX, "mandateMax": SP.MANDATE_MAX, "error": pages.error},
                            headers={"Cache-Control": "no-store"})

    async def suggest_name(args: list[str]) -> tuple[str | None, tuple[int, str] | None]:
        """`sala spawn --suggest-name <args>` -> (the name, None) or (None, (status, message))."""
        cmd = SP.resolve_cmd(settings.sala_cmd)
        try:
            rc, out, err = await SP.run([*cmd, "spawn", "--suggest-name", *args], SP.SUGGEST_TIMEOUT)
        except (OSError, TimeoutError) as e:
            return None, (502, f"could not run sala: {e}")
        name = out.strip().splitlines()[-1].strip() if out.strip() else ""
        if rc != 0 or not SP.name_ok(name):
            return None, (502, (err.strip() or out.strip() or f"sala exited {rc}")[-1000:])
        return name, None

    async def spawn_suggest(request: Request) -> Response:
        project = (request.query_params.get("project") or "").strip()
        role = (request.query_params.get("role") or "").strip()
        if request.query_params.get("side") == "1":   # a side conversation: the name of a fork of an agent, or of a start about a project's item
            fork_of = (request.query_params.get("fork_of") or "").strip()
            if fork_of:
                if not SP.name_ok(fork_of):
                    return _err(400, "fork_of must be a running agent's session name")
                args = ["--side", "--fork-of", fork_of]
            elif SP.page_key_ok(project, settings.page_dirs):
                args = ["--side", "--project", project]
            else:
                return _err(400, "a side conversation's name needs fork_of (an agent) or project (a page key)")
            name, bad = await suggest_name(args)
            return _err(*bad) if bad else JSONResponse({"name": name}, headers={"Cache-Control": "no-store"})
        if not SP.page_key_ok(project, settings.page_dirs):
            return _err(400, "project must be a page key (<dir>/<slug>)")
        if role not in SP.ROLES:
            return _err(400, "role must be back or none")
        args = ["--project", project, "--role", role]
        prefix = (request.query_params.get("prefix") or "").strip()   # the project's real agent-name prefix, when the page knows it
        if prefix:
            if not SP.prefix_ok(prefix):
                return _err(400, "prefix must be lowercase letters, digits and dashes, no dash at either end")
            args += ["--prefix", prefix]
        if request.query_params.get("new") == "1":   # the project has no page yet (the form's new project): -main is right though no record can know it
            args.append("--new")
        name, bad = await suggest_name(args)
        return _err(*bad) if bad else JSONResponse({"name": name}, headers={"Cache-Control": "no-store"})

    async def spawn_item(request: Request) -> Response:
        """?id=<the item as stackshot shows it> -> {"item", "project", "owner", "status"}: what the Discuss link (side?<id>) prefills the form with."""
        raw = (request.query_params.get("id") or "").strip()
        sid = SP.store_id(raw)
        ref = IR.parse(raw) if sid else None
        if not sid or ref is None:
            return _err(400, "id must be a board item id as stackshot shows it (<board name>#N such as ops#9023, board#N, board-tmp-box#N, sN)")
        # the item's own board (itemref.py): a listed board's name (`pier#7`, the older `pier#s7`) is asked of that board with its token, never of this one
        # under the same digits; a name that is no listed board is this board's (`board#7`, `ops#9023`), a bare id is this board's by its own store id
        route = IR.boards().route(ref) if ref.board else None
        if ref.board and route is None:
            return JSONResponse({"ok": False, "code": "not-found", "error": f"{raw} is on no board this machine reads"}, status_code=404, headers={"Cache-Control": "no-store"})
        other = route.board if route else None
        rep = await run_in_threadpool(stackshot.item_facts, sid, other)
        rows = rep.data.get("items") if rep.status == 200 and isinstance(rep.data, dict) else None
        if not isinstance(rows, dict):
            status, body = PP.failure(rep, "item")
            return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
        row = rows.get(sid)
        if not isinstance(row, dict):
            return JSONResponse({"ok": False, "code": "not-found", "error": f"stackshot does not know {raw}"}, status_code=404, headers={"Cache-Control": "no-store"})
        owner = str(row.get("owner") or "")
        return JSONResponse({"ok": True, "item": str(row.get("shown") or raw), "project": str(row.get("project") or ""),
                             "owner": owner if SP.name_ok(owner) else "", "status": str(row.get("status") or "")},
                            headers={"Cache-Control": "no-store"})

    async def spawn_post(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "spawn takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > SP.BODY_MAX:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        req = SP.validate(body, settings.page_dirs, spawn_lanes())
        if isinstance(req, tuple):
            return _err(*req)
        if spawn_lock.locked():
            return JSONResponse({"ok": False, "code": "busy", "error": "a spawn is already in flight; wait for its answer"}, status_code=409)
        async with spawn_lock:
            cmd = SP.resolve_cmd(settings.sala_cmd)
            if req.side and not req.name:   # a blank name on a side conversation: sala suggests one (<prefix>-side-<word><nn>)
                name, bad = await suggest_name(["--side", "--fork-of", req.fork_of] if req.fork_of else ["--side", "--project", req.project])
                if bad:
                    return _err(*bad)
                req = dataclasses.replace(req, name=name)
            mandate_file: Path | None = None
            try:
                if req.mandate:
                    mandate_file = await run_in_threadpool(SP.write_mandate, settings.mandates_dir, req.name, req.mandate)
            except OSError as e:
                return _err(500, f"could not write the mandate file: {e.strerror or e}")
            argv = SP.argv_for(cmd, req, mandate_file, SP.side_words_for(req) if req.side else SP.words_for(req.role, req.name, req.project))
            try:
                rc, out, err = await SP.run(argv, SP.QUEUE_TIMEOUT)
            except (OSError, TimeoutError) as e:
                if mandate_file:
                    with contextlib.suppress(OSError):
                        mandate_file.unlink()
                return JSONResponse({"ok": False, "code": "error", "error": f"could not run sala: {e}"}, status_code=502)
            status, payload = SP.parse_result(rc, out, err, req)
            if status != 202 and mandate_file:  # a refused spawn leaves no file; a queued one's is the session's to read
                with contextlib.suppress(OSError):
                    mandate_file.unlink()
            return JSONResponse(payload, status_code=status)

    # The form's project step (projpick.py): a scope, a project in it, and on Create the project made or listed
    # again and the agent added to it before the spawn above. Every value is checked here against the shapes stackshot
    # checks (a bad one is a 400 and no request), with the same origin and content-type guards as the spawn; the calls are
    # HTTP with a JSON body, so there is no shell. stackshot's own refusals pass on in plain words (`error`) with a `code`
    # the page words its answer by. Nothing typed is logged; the token and the address never leave projpick.py.
    async def read_json_post(request: Request) -> object:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 16 * 1024:
                return _err(413, "body too large")
        try:
            return json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")

    async def wake_post(request: Request) -> Response:
        """Waking a sleeping session from the page: the same queued operation as `sala op wake --only NAME`, asked as the owner's own act (words: he
        sent it a message, pressed its Wake button, or `how` is not given and he opened it), for a name that is asleep now. 202 {op, name} when queued (the page follows api/spawn/status?op=), 200 `awake` when it is not asleep any more."""
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or not S.SLEEP_NAME_RE.match(name):
            return _err(400, "name must be the name of a sleeping session")
        sleepers = await run_in_threadpool(lambda: S.read_sleeping_sessions(settings, S.read_live_sessions(settings)))
        if name not in {s.name for s in sleepers}:
            return JSONResponse({"ok": True, "code": "awake", "name": name}, headers={"Cache-Control": "no-store"})
        how = body.get("how") if isinstance(body.get("how"), str) else None   # why: "send" (a message wakes it) or "button"; none: opened
        argv = SP.wake_argv(SP.resolve_cmd(settings.sala_cmd), name, SP.wake_words(name, how=how))
        try:
            rc, out, err = await SP.run(argv, SP.QUEUE_TIMEOUT)
        except (OSError, TimeoutError) as e:
            return JSONResponse({"ok": False, "code": "error", "error": f"could not run sala: {e}"}, status_code=502)
        status, payload = SP.parse_wake(rc, out, err, name)
        return JSONResponse(payload, status_code=status, headers={"Cache-Control": "no-store"})

    async def spawn_projects(request: Request) -> Response:
        v = PP.validate_query(dict(request.query_params))
        if isinstance(v[0], int):
            return _err(*v)
        rep = await run_in_threadpool(stackshot.projects, *v)
        data = PP.clean_projects(rep.data) if rep.status == 200 else None
        if data is None:
            if rep.status == 200:
                rep = PP.Reply(502, {"error": "stackshot sent an answer that is not the project list"})
            status, body = PP.failure(rep, "projects")
            return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
        return JSONResponse({"ok": True, **data}, headers={"Cache-Control": "no-store"})

    async def spawn_project_new(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        req = PP.validate_new(body, settings.page_dirs)
        if isinstance(req, tuple):
            return _err(*req)
        if project_jobs.running():
            return JSONResponse({"ok": False, "code": "busy", "error": "a project is being made already; wait for its answer"}, status_code=409)

        def work() -> tuple[int, dict]:
            rep = stackshot.new_project(req)
            if rep.status == 200 and isinstance(rep.data, dict):
                return 200, PP.project_success(rep)
            return PP.failure(rep, "project")

        return JSONResponse({"ok": True, "job": project_jobs.start(work)}, status_code=202)

    async def spawn_project_job(request: Request) -> Response:
        job = project_jobs.get((request.query_params.get("id") or "").strip())
        if job is None:
            return _err(404, "no such job (the app restarted, or it is over an hour old); look for the project in the list")
        return JSONResponse(job, headers={"Cache-Control": "no-store"})

    async def spawn_project_list(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        req = PP.validate_list(body, settings.page_dirs)
        if isinstance(req, tuple):
            return _err(*req)
        rep = await run_in_threadpool(stackshot.list_project, req)
        if rep.status == 200 and isinstance(rep.data, dict):
            return JSONResponse(PP.project_success(rep))
        status, out = PP.failure(rep, "list")
        return JSONResponse(out, status_code=status)

    async def spawn_project_agent(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        req = PP.validate_agent(body, settings.page_dirs)
        if isinstance(req, tuple):
            return _err(*req)
        rep = await run_in_threadpool(stackshot.add_agent, req)
        if rep.status == 200 and isinstance(rep.data, dict):
            return JSONResponse(PP.project_success(rep))
        status, out = PP.failure(rep, "agent")
        return JSONResponse(out, status_code=status)

    # One board item for the v3 item panel (itempanel.py); nothing in either page calls it yet. GET only (the router answers 405 to
    # the rest); the key is checked before it reaches a URL, so a bad one costs no request to the board.
    async def get_v3_item(request: Request) -> Response:
        status, body = await run_in_threadpool(item_reader.read, request.path_params["key"], request.query_params.get("ref"), request.query_params.get("home") == "1")
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
    # The color tool's saved combinations (colors.py; the panel is the pinned static/colortool.js): proxied to stackshot's one list with sala's
    # pass (or this machine's token) and the label sala-web, which this server sets (the browser sends a name and the 14 colors, or an id); not
    # cached; every answer is the list or {"error", "field"}
    def colors_reply(status: int, body: dict) -> Response:
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    async def colors_body(request: Request) -> object:
        body = await read_json_post(request)
        if isinstance(body, Response):      # the origin, type, size and JSON guards answer as {"ok", "error"}: this page's shape is {"error", "field"}
            try:
                msg = json.loads(body.body).get("error") or "bad request"
            except ValueError:
                msg = "bad request"
            return colors_reply(body.status_code, {"error": msg, "field": None})
        return body

    async def get_colors_combos(request: Request) -> Response:
        return colors_reply(*CLR.answer(await run_in_threadpool(color_calls.list)))

    async def post_colors_combos(request: Request) -> Response:
        body = await colors_body(request)
        if isinstance(body, Response):
            return body
        req = CLR.validate_save(body)
        if isinstance(req, tuple):
            return colors_reply(*req)
        return colors_reply(*CLR.answer(await run_in_threadpool(color_calls.save, req)))

    async def post_colors_combos_delete(request: Request) -> Response:
        body = await colors_body(request)
        if isinstance(body, Response):
            return body
        req = CLR.validate_delete(body)
        if isinstance(req, tuple):
            return colors_reply(*req)
        return colors_reply(*CLR.answer(await run_in_threadpool(color_calls.delete, req)))

    async def spawn_status(request: Request) -> Response:
        op = (request.query_params.get("op") or "").strip()
        if not SP.OP_ID_RE.match(op):
            return _err(400, "op must be an operation id (<epoch>-<pid>)")
        rec = await run_in_threadpool(SP.op_status, settings.sala_state_dir, op)
        if rec is None:
            return _err(404, "no such operation")
        return JSONResponse(rec, headers={"Cache-Control": "no-store"})

    # The debug logs (temporary, Wed Oct 14th 2026; debuglog.py): "timing" (timingdebug.py, README "Timing": where a
    # page load's milliseconds went); the input debug and the paste probe (Fri Oct 30th 2026, retired the same day) also used them. A page
    # posts records, batched, with the same origin and content-type guards as send and prefs; the maintainer reads the
    # tail over the unix socket (the timing log's as one readable line a record, ?raw=1 for the JSON lines). Remove a
    # log's entry here and its module with the rest of that debug; the two handlers and their routes go with the last
    # one.
    debug_logs = {"timing": DL.DebugLog(settings.state_dir / TD.LOG_NAME)}
    debug_lock = asyncio.Lock()

    async def post_debug(request: Request) -> Response:
        log = debug_logs.get(request.path_params["kind"])
        if not log:
            return _err(404, "no such debug log")
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "a debug log takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > DL.MAX_BODY:
                return _err(413, "debug body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        events = DL.events_of(body)
        if isinstance(events, str):
            return _err(400, events)
        async with debug_lock:
            try:
                await run_in_threadpool(log.append, events)
            except OSError as e:
                return _err(500, f"could not write the debug log: {e.strerror or e}")
        return Response(status_code=204)

    async def get_debug(request: Request) -> Response:
        kind = request.path_params["kind"]
        log = debug_logs.get(kind)
        if not log:
            return _err(404, "no such debug log")
        try:
            n = max(1, min(int(request.query_params.get("n", DL.TAIL_LINES)), DL.TAIL_MAX))
        except ValueError:
            return _err(400, "n must be a number")
        text = await run_in_threadpool(log.tail, n)
        if kind == "timing" and request.query_params.get("raw") != "1":
            text = TD.summary(text)
        return Response(text, media_type="text/plain", headers={"Cache-Control": "no-store"})

    def prune_uploads() -> None:
        cutoff = time.time() - UPLOAD_MAX_AGE_DAYS * 86400
        if settings.uploads_dir.is_dir():
            now = time.time()
            for p in settings.uploads_dir.iterdir():
                try:
                    if UPLOAD_RE.match(p.name) and p.stat().st_mtime < cutoff:
                        p.unlink()
                    elif UPLOAD_DIR_RE.match(p.name) and p.is_dir() and not p.is_symlink():
                        # a file's folder: gone after 30 days, a half-written one (still holding its temporary file) after one
                        age = now - p.stat().st_mtime
                        if age > UPLOAD_MAX_AGE_DAYS * 86400 or (age > UPLOAD_PARTIAL_MAX_AGE_S and (p / UPLOAD_PARTIAL).exists()):
                            shutil.rmtree(p, ignore_errors=True)
                except OSError:
                    pass
        SP.prune_mandates(settings.mandates_dir, UPLOAD_MAX_AGE_DAYS)  # a spawned session read its mandate long ago

    thread_cache: dict = {}

    async def api_chat_thread(request: Request) -> Response:
        # the chat session's own thread (chatthread.py): read-only. The session is the one SALA_CHAT_SESSION names and no other (nothing of the request names a
        # session), found as GET /api/chat finds it, among the live and sleeping ones; with none set, that route's empty answer
        name = chat_session()
        if not name:
            return JSONResponse({"configured": False}, headers={"Cache-Control": "no-store"})
        try:
            n = max(1, min(int(request.query_params.get("n", TAIL_N)), 2000))
        except ValueError:
            return _err(400, "n is not an integer")
        before, around, after, entry = (request.query_params.get(k) for k in ("before", "around", "after", "entry"))
        if sum(x is not None for x in (before, around, after, entry)) > 1:
            return _err(400, "give one of before, around, after and entry")
        rest = request.query_params.get("replies") == "1"   # the images, questions, API errors and interrupts of the replies too
        host = request.headers.get("host", "")   # a link to a mockup page "on this site" is read against it (the reply's cards)
        rows = await run_in_threadpool(_live_and_sleeping)
        sess = next((x for x in rows if x.name == name), None)
        def hold() -> frozenset:
            # the replies an open ready line keeps out (chatpage.held_by_ready), read on every request: a reload before the press hides them too
            path = TR.transcript_path(settings.projects_dir, sess.cwd, sess.session_id) if sess is not None else None
            return CP.held_by_ready(MO.read_lines(settings.motion_dir, name, settings.stackshot_web), path, sess is not None and sess.status in ("busy", "waiting"),
                                    chat_cache.setdefault("replies", {}), owner_name())
        if entry is not None:   # one message a Search result names, kept back or not (chatthread.entry_answer)
            try:
                doc = await run_in_threadpool(lambda: CTH.entry_answer(
                    name=name, sess=sess, projects_dir=settings.projects_dir, at=entry, session=request.query_params.get("session"), host=host, hold=hold()))
            except TR.BadCursor as e:
                return _err(400, str(e))
            return JSONResponse(doc, headers={"Cache-Control": "no-store"})
        try:
            doc = await run_in_threadpool(lambda: CTH.answer(
                name=name, sess=sess, projects_dir=settings.projects_dir, owner=owner_name(), n=n, before=before, around=around, after=after,
                host=host, cache=thread_cache, rest=rest, hold=hold()))
        except TR.BadCursor as e:
            return _err(400, str(e))
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    static_app = RevalidatedStatic(directory=STATIC)
    app_signin = AS.AppSignin()
    account = ACC.Account(settings.state_dir, app_email=lambda header: app_google.email_of_cookie(AG.cookie_value(header)) if app_google.on else None)
    app_google = AG.AppGoogle(record=lambda email: account._record(email, "app-google"))

    async def api_account(request: Request) -> Response:
        # the signed-in account of THIS request, asked of the sign-in proxy (account.py): {"email": addr | null, "source": whether a source is set}, plus the two
        # paths the menu's rows go to when a source is set. Read-only, no-store; a source that fails is a null email, never an error.
        doc = await run_in_threadpool(account.answer, request.headers.get("cookie"))
        if doc.get("email"):
            doc["name"] = display_name(await run_in_threadpool(_read_prefs, prefs_path), doc["email"])   # the header's name: the saved one, else the address before the @
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def put_account_name(request: Request) -> Response:
        # the display name of the signed-in account of THIS request, saved in the prefs under its address ("" takes the saved name away, the default shows again).
        # The address is the proxy's answer for the request's own cookie, never a field of the body: nobody sets another account's name
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "the name takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        name = clean_name(body.get("name")) if isinstance(body, dict) and set(body) == {"name"} else None
        if name is None:
            return _err(400, f'body must be {{"name": text}}, one line of at most {NAME_MAX} characters')
        email = (await run_in_threadpool(account.answer, request.headers.get("cookie"))).get("email")
        if not email:
            return _err(403, "not signed in")
        async with prefs_lock:
            prefs = await run_in_threadpool(_read_prefs, prefs_path)
            names = dict(prefs.get("displayNames") or {})
            if name:
                names[email.lower()] = name
            else:
                names.pop(email.lower(), None)
            prefs["displayNames"] = names
            if len(json.dumps(prefs, ensure_ascii=False).encode()) > PREFS_MAX_BYTES:
                return _err(413, "prefs too large")
            try:
                await run_in_threadpool(_write_prefs, prefs_path, prefs)
            except OSError as e:
                return _err(500, f"could not save the name: {e.strerror or e}")
        return JSONResponse({"ok": True, "name": display_name(prefs, email)}, headers={"Cache-Control": "no-store"})

    owners = OW.Owner(account, app_google)

    def owned(handler):
        """The owner's routes (owner.py): a request that is not the owner's gets 403 "owner only" and the handler does not run."""
        async def view(request: Request) -> Response:
            if not await run_in_threadpool(owners.is_owner, request):
                return OW.refusal()
            return await handler(request)
        return view

    routes = [
        # the page (v3) is served at the root and at each view's path; /v3 and /v3/<path> are a 302 to the same path without the prefix; the old page is still served under /old/, unlinked
        Route("/", index_v3),
        *(Route(path, index_v3) for path in ("/overview", "/schedules", "/machines", "/usage", "/lane/{id}", "/new", "/side", "/search", "/harness")),
        Route("/s/{name:path}", session_page_v3),
        # the old page: the same views under /old/ (static/address.js reads <html data-ui="old"> and puts "old/" in front of every view's path)
        Route("/old", old_root),
        Route("/old/", owned(index_old)),
        *(Route("/old" + path, owned(index_old)) for path in ("/overview", "/schedules", "/machines", "/usage", "/lane/{id}", "/new", "/side", "/search", "/harness")),
        Route("/old/s/{name:path}", owned(session_page_old)),
        # the same views under /v3 (static/address.js reads <html data-ui> and puts "v3/" in front of every view's path)
        # the bare /v3 is this same page for every launch; the page opens its default view (static/address.js fallback: the chat view when a chat
        # session is set, else the Overview) by rewriting the address in place, so a saved view (the phone's last one) can still win. No redirect here.
        Route("/v3", to_root),
        Route("/v3/{rest:path}", to_root),
        Route("/terminal", terminal_page),
        Route("/chat", chat_page),
        Route("/api/chat", api_chat),
        Route("/api/chat/thread", api_chat_thread),
        Route("/api/chat/motion/confirm", api_chat_confirm, methods=["POST"]),
        Route("/api/chat/rendered", api_chat_rendered, methods=["POST"]),
        *AG.routes(app_google),   # the app's native Google sign-in (appgoogle.py): nonce and google are open doors like pickup, verify is the gate's forward_auth target
        *AS.routes(app_signin),   # the Android app's sign-in (appsignin.py); /app-signin/pickup is the one path with no sign-in in front of it
        Route("/manifest.webmanifest", manifest),
        Route("/sw.js", service_worker),
        # everything under /mockup (any method, any depth) is answered by mockup_page, so no answer of this prefix lacks the sandbox headers
        Route("/mockup/{n:path}", mockup_page, methods=MK.METHODS),
        Route("/mockup", mockup_page, methods=MK.METHODS),
        # everything under /op (any method, any depth) is answered by op_log_page, so no answer of this prefix lacks its headers
        # (an ASGI-app endpoint and no methods= list: a verb no list names, PROPFIND for one, would otherwise get Starlette's own 405, without the headers and with a wrong Allow)
        Route("/op/{id:path}", op_log_app),
        Route("/op", op_log_app),
        Route("/api/config", config),
        Route("/api/account", api_account),
        Route("/api/account/name", put_account_name, methods=["PUT"]),
        Route("/sessions", sessions_page),
        Route("/api/sessions", list_sessions),
        Route("/api/overview", overview),
        Route("/api/lane-names", get_lane_names),
        Route("/api/quota", get_quota),
        Route("/api/credit", get_credit),
        Route("/api/spend", get_spend),
        Route("/api/schedules", owned(get_schedules)),
        Route("/api/machines", owned(get_machines)),
        Route("/api/harness", owned(get_harness)),
        Route("/api/usage", owned(get_usage)),
        Route("/api/usage/digest", owned(get_usage_digest)),
        Route("/api/usage/replies", owned(get_usage_replies)),
        Route("/api/search", get_search),
        Route("/api/lanes/{lane}", owned(get_lane)),
        Route("/api/board-items", get_board_items),
        Route("/api/v3/item/{key:path}", get_v3_item, methods=["GET"]),
        Route("/api/colors/combos", get_colors_combos),
        Route("/api/colors/combos", post_colors_combos, methods=["POST"]),
        Route("/api/colors/combos/delete", post_colors_combos_delete, methods=["POST"]),
        Route("/api/s/{pid:int}/transcript", get_transcript),
        Route("/api/sleeping/{name}/transcript", get_sleeper_transcript),
        Route("/api/s/{pid:int}/stream", stream),
        Route("/api/s/{pid:int}/send", logged("send", send), methods=["POST"]),
        Route("/api/s/{pid:int}/stop", stop_bang, methods=["POST"]),
        Route("/api/s/{pid:int}/send-now", logged("send-now", send_now), methods=["POST"]),
        Route("/api/s/{pid:int}/dialog", get_dialog),
        Route("/api/s/{pid:int}/dialog", logged("dialog", post_dialog), methods=["POST"]),
        Route("/api/outbox/{name}", outbox_get),
        Route("/api/outbox/{name}", logged("outbox", outbox_post), methods=["POST"]),
        Route("/api/outbox/{name}/{mid}/cancel", logged("outbox", outbox_cancel), methods=["POST"]),
        Route("/api/outbox/{name}/{mid}/edit", logged("outbox", outbox_edit), methods=["POST"]),
        Route("/api/image/{sid}/{uuid}/{i:int}/{j}", image),
        Route("/api/file-image/{sid}/{uuid}/{i:int}/{k:int}", file_image),
        Route("/api/md-image/{sid}/{uuid}/{i:int}/{n:int}", md_image),
        Route("/api/upload", logged("upload", upload), methods=["POST"]),
        Route("/api/shell/open", owned(shell_open), methods=["POST"]),
        Route("/api/shell/keys", owned(shell_keys), methods=["POST"]),
        Route("/api/shell/keylog", owned(shell_keylog), methods=["POST"]),
        Route("/api/prefs", get_prefs, methods=["GET"]),
        Route("/api/prefs", put_prefs, methods=["PUT"]),
        Route("/api/read", post_read, methods=["POST"]),
        # the New session form: the options, the suggested name, the spawn through the queue, its state
        Route("/api/spawn/options", spawn_options),
        Route("/api/spawn/suggest", spawn_suggest),
        Route("/api/spawn/status", spawn_status),
        Route("/api/spawn/item", spawn_item),
        Route("/api/spawn/projects", spawn_projects),
        Route("/api/spawn/project", spawn_project_new, methods=["POST"]),
        Route("/api/spawn/project/job", spawn_project_job),
        Route("/api/spawn/project-list", spawn_project_list, methods=["POST"]),
        Route("/api/spawn/project-agent", spawn_project_agent, methods=["POST"]),
        Route("/api/spawn", spawn_post, methods=["POST"]),
        Route("/api/wake", wake_post, methods=["POST"]),
        # the debug logs (temporary): the timing log by kind
        Route("/api/debug/{kind}", get_debug, methods=["GET"]),
        Route("/api/debug/{kind}", post_debug, methods=["POST"]),
        Mount("/static", static_app, name="static"),
    ]
    vouching = VCH.Vouching(settings.sala_state_dir / VCH.FILE_NAME, VCH.make_poster(settings.stackshot_url))
    vouch_paths: dict[tuple[str, str], Path] = {}
    vouch_stop = asyncio.Event()

    def _vouch_path(s: S.Session) -> Path | None:
        key = (s.cwd, s.session_id)
        path = vouch_paths.get(key)
        if path is None or not path.is_file():
            path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)   # a miss globs every project folder
            if len(vouch_paths) > 500:
                vouch_paths.clear()
            if path:
                vouch_paths[key] = path
        return path

    def _vouch_targets(r: dict) -> list[VCH.Target]:
        live = S.read_live_sessions(settings)
        S.attach_agent_ids(live, S.load_agent_rows(settings.sala_state_dir / "sessions.json"))
        return VCH.front_targets(live, r, _vouch_path)

    async def vouch_loop() -> None:
        """Said-vouch (vouch.py): the owner's typed messages in the front agents' transcripts, told to the board. Never raises, never blocks the loop."""
        while not shutting_down.is_set():
            try:
                if said_vouch() and time.monotonic() >= vouching.wait_until:
                    r = await roles.get()
                    await run_in_threadpool(lambda: vouching.cycle(_vouch_targets(r)))
            except Exception as e:
                log.warning("said-vouch: %s", type(e).__name__)
            try:
                await asyncio.wait_for(vouch_stop.wait(), VCH.CYCLE_S)
            except asyncio.TimeoutError:
                pass

    ready_marker = RA.Marker(settings.state_dir / "ready-auto.json")
    ready_stop = asyncio.Event()

    async def _ready_auto_tick() -> None:
        """One look at the chat session's ready rows (readyauto.py), with the switch on (config.ready_auto): a row the chat has answered leaves the list for
        good, and the oldest row not yet sent is sent as the owner's tap would send it (the same text, `outbox.ready_tap_text`, and the same outbox path,
        `_enqueue`) while the session is idle. No session, no pane, a sleeping session or a busy one sends nothing and is no error."""
        name = chat_session()
        if not name or not ready_auto():
            return
        gone: list[tuple[str, int]] = []
        doc = await _chat_doc(name, _ready_taps(name), answers=True, answered_out=gone)
        if not ready_auto():   # switched off while the read ran: nothing is removed or sent
            return
        for text, at in gone:
            try:
                await run_in_threadpool(MO.confirm, settings.motion_dir, name, text, at)
            except OSError as ex:   # the page leaves the row out all the same (chatpage.assemble); the line is tried again at the next look
                log.warning("ready-auto: %s: an answered line was not removed: %s", name, type(ex).__name__)
        rows = await run_in_threadpool(_live_and_sleeping)
        s = next((x for x in rows if x.name == name), None)
        if s is None or s.sleeping or not s.pid or not s.pane_id or s.status != "idle" or not ready_auto():   # the switch again: the reads above took time
            return
        # from here to the outbox's add there is no await that lets another tap in
        taps = _ready_taps(name)
        tapped = {(e["reply"]["text"], e["reply"]["at"]) for e in outbox.entries(name) if (e.get("reply") or {}).get("ready")}
        row, done = RA.pick([m for m in doc.get("motion", []) if "ready" in m], ready_marker, tapped, any(taps.values()))
        for key in done:
            ready_marker.mark(key)
        if row is None:
            return
        ready_marker.mark(RA.row_key(row))   # before the send: whatever becomes of the turn, the row is never sent twice
        item = row.get("item") if isinstance(row.get("item"), dict) else None
        text = OB.ready_tap_text(row["text"], OB.ready_when(row["ready"], time.time(), TZ.zone()), (item.get("ref") or item.get("id")) if item else None)
        reply = _reply_ref(name, {"text": row["text"], "at": row["at"], "ready": row["ready"]}, text)
        if isinstance(reply, Response):
            return   # a line the tap's own checks refuse is not sent by this either
        cid = "ra-" + RA.row_key(row).rsplit(":", 1)[-1] + f"-{row['ready']}"
        try:
            await _enqueue(name, s, text, [], cid, reply)
        except T.TmuxError as ex:
            log.warning("ready-auto: %s: tmux failed: %s", name, str(ex)[:120])

    async def ready_auto_loop() -> None:
        """Sends the chat session's ready rows by itself and removes the answered ones (`_ready_auto_tick`). Never raises."""
        while not shutting_down.is_set():
            try:
                await _ready_auto_tick()
            except Exception as e:
                log.warning("ready-auto: %s: %s", type(e).__name__, " ".join(str(e).split())[:200])
            try:
                await asyncio.wait_for(ready_stop.wait(), READY_AUTO_TICK)
            except asyncio.TimeoutError:
                pass

    @contextlib.asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(prune_uploads)
        await bring_up_shell(settings)
        sender = asyncio.create_task(outbox_loop())   # the outbox's sender: releases what the pages sent, in order, when a pane can take it
        vouch_task = asyncio.create_task(vouch_loop())
        ready_task = asyncio.create_task(ready_auto_loop())
        yield
        shutting_down.set()
        outbox_kick.set()
        vouch_stop.set()
        ready_stop.set()
        ready_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await ready_task
        vouch_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await vouch_task
        with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
            await asyncio.wait_for(sender, GRACEFUL_SHUTDOWN_S - 1)   # a message being typed is finished; else it is left typing and a restart fails it, never sends it twice

    app = Starlette(routes=routes, lifespan=lifespan)
    app.state.settings = settings
    app.state.shutting_down = shutting_down
    app.state.build_version = build_version
    app.state.styles_version = styles_version
    app.state.quota = quota
    app.state.credit = credit
    app.state.spend = spend
    app.state.usage = usage
    app.state.board = board
    app.state.your_move = your_move_cache
    app.state.item_reader = item_reader
    app.state.schedules = schedules
    app.state.outbox = outbox
    app.state.ready_auto_tick = _ready_auto_tick
    app.state.ready_marker = ready_marker
    app.state.app_signin = app_signin
    app.state.app_google = app_google
    app.state.account = account
    return app


SHELL_START_WAIT = 20   # seconds the start-up waits for tmux before it goes on without the Shell session


async def bring_up_shell(settings: Settings) -> None:
    """At start-up: make the Shell's tmux session (SALA_SHELL_SESSION) when a tmux server is already running, so a page that
    attaches to it without the drawer (/terminal, a bookmark, a restored tab) finds it. Best effort: a failure is printed and
    never stops the app. With no tmux server nothing is made (making the session would start a bare server ahead of sala's
    own restore); the full-size page then asks for the session itself (terminal.js, POST api/shell/open)."""
    try:
        if not await asyncio.wait_for(T.server_running(settings), SHELL_START_WAIT):
            return
        await asyncio.wait_for(T.ensure_shell_session(settings), SHELL_START_WAIT)
    except Exception as e:   # best effort by design: tmux missing, a refused command, a timeout
        print(f"sala-web: could not bring up the Shell session at start: {type(e).__name__}: {e}", file=sys.stderr)


def _socket_in_use(path: Path) -> bool:
    if not path.exists():
        return False
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(1)
    try:
        s.connect(str(path))
        return True
    except OSError:
        return False
    finally:
        s.close()


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(prog="sala-web", description=__doc__.splitlines()[0])
    ap.add_argument("--socket", help="unix socket path (default $XDG_RUNTIME_DIR/sala-web/sala-web.sock); "
                    "not used when systemd passes the socket (contrib/sala-web.socket)")
    ap.add_argument("--tmux-socket", help="tmux -L name (default: the default tmux server)")
    args = ap.parse_args()
    settings = Settings()
    if args.socket:
        settings.socket = Path(args.socket)
    if args.tmux_socket is not None:
        settings.tmux_socket_name = args.tmux_socket
    app = create_app(settings)
    # sala-web's own lines (a refused send or upload with its reason) go to stderr, which systemd keeps in the journal
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s:     sala-web: %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False

    class Server(uvicorn.Server):
        def handle_exit(self, sig, frame):
            app.state.shutting_down.set()  # SSE generators return on their next tick (under a second)
            super().handle_exit(sig, frame)

    common = dict(log_level="info", timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S)
    fd = _systemd_listen_fd()  # set only when systemd started this process; a manual run uses the socket path
    if fd is not None:
        # Socket activation (contrib/sala-web.socket): systemd owns the socket, so it outlives a restart and requests
        # that arrive meanwhile wait in the kernel backlog instead of failing.
        config = uvicorn.Config(app, fd=fd, **common)
        link_compat_sockets(settings, _bound_path(fd) or settings.socket)
    else:
        sock = settings.socket
        # Unix socket only, in a 0700 directory: no TCP port, which any local user (such as the CI runner's) could
        # reach.
        if _socket_in_use(sock):
            sys.exit(f"sala-web: something is already serving on {sock}; pass --socket <another path>")
        sock.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(sock.parent, 0o700)
        if sock.exists():
            sock.unlink()
        config = uvicorn.Config(app, uds=str(sock), **common)
        link_compat_sockets(settings, sock)   # a dangling link until uvicorn binds the socket, a moment later
    Server(config).run()


if __name__ == "__main__":
    main()
