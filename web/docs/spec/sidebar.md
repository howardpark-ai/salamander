## Sidebar

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_sessions.py`, `test_side_grouping.py`, `test_unread_count.py`, `test_outbox.py`, `test_sleeping_sessions.py`, `test_send_now.py`

Sessions are grouped in two levels. A **scope** is the prefix of a session's name before its first `-` (the fleet names
sessions `<scope>-<project>...`; any other prefix is `other`). The scopes and their order are not built in: they are
`SALA_SCOPES` (space-separated, in the order shown) when it is set and not empty, else the `[project_scopes] order` of stackshot's own file
(`$XDG_CONFIG_HOME/stackshot/stackshot.toml`), else there are none and every session is `other`; `SALA_DEFAULT_SCOPE` (or the
file's `default` when the list came from the file) is the scope the new-session form opens on, else the first. A **project** is a page whose frontmatter `type` is
`project`, and only such a page is a group (the one field every list of projects reads). A session's stackshot project (the
page whose `agents:` map lists it) is its group when that page is a project; when it is a sub-page or a note page
(`projects/demo-docs/notes`, `type` not `project`) the session joins the group of its nearest parent by slug prefix that is one
(`projects/demo-docs`); one with no project page on the way sits in `Unregistered`, whatever its map says, unless its registry row (`sessions.json`) names a project: a session the map misses (its page became a redirect, so its `agents:` map no longer lists the session) takes the row's `project` and `role`, and when that page is no project either it joins the row project's nearest parent that is one, else a group of the row project's own key. The map's project wins when both name one. That holds too when neither is a listed project and the project list has never heard of the map's page (stackshot's project record lists one board's projects, while its roles carry every board's): the group is the map's key, not the row's, which was written when the session started and can name a project that has since moved. The type is read from the
pages checkout (`spawn.page_types`, the files the New session form's list reads, cached 30 s; a new project shows as a group once
its page is in the checkout); where there is no checkout to read, the groups are the projects stackshot's roles name, unfiltered.
A group's scope is the scope most of its sessions carry, a tie going to the first in role order (the front's). A project's title is its slug without the folder (`projects/`, `infra/`) and without its scope's
prefix (`projects/work-docs` under work shows as `docs`); the full slug is the tooltip. Sessions with no project sit
in `Unregistered`, last and not split by scope. **A quick (side) session is grouped by its side record**: it is on no project's agents map, so stackshot's roles give it no project, and sala-web reads sala's record
of it (`$SALA_STATE_DIR/side/<name>.side`, `side_records` in `sessions.py`, under `SALA_WEB_SALA_STATE`). A fork sits in the group its
origin has now (the origin's own project; for a fork of a fork, up the chain; else the project the record kept), a discuss session in
the project of its item, and both after the project's agents, with no role. No record, or one that leads to no project (the origin is
on no page, a loop): `Unregistered` as before. The sessions payload and the overview carry the grouped `project`; a side session's
entry also carries `side` (`kind`, `origin`, `item`). Both levels fold on a click (a folded header shows a busy dot when a
session inside is busy, and the open session stays visible) and reorder by dragging their header. **Sessions reorder by
dragging their row, inside their own project only** (the order is the user's own; the page sorts nothing by itself, a
`-main` is not put first): the same pointer-event mechanism as the headers (a mouse or a pen; a touch is the link), a line marks
where the row will land, a drop over another project's rows ends at the end of its own, and a drag does not open the session. The
order, the folds and the sessions' order are saved in the prefs.

A row has a **⋯** at its end, left of the unread count, which stays at the far right whether the ⋯ shows or not (shown on hover or focus, and on the open session's row; on a touch screen only on the open one)
whose menu holds **Fork**: a link to `side?from:<name>` that opens the Quick session form with the fork of that session filled
in ([*Quick sessions*](quick-sessions.md)). It is in the row's menu and not in the session header, whose fold is measured to the pixel. It is
offered for a session with a tmux pane (`tmuxSession`) and not on the sdk lane (no pane to take a conversation from); a quick
session can be forked too, as `lib/spawn.sh` allows.

The row carries no board count, and neither do the session header and the Overview ([*Board items*](board-items.md)).

**The unread reply count**: a front
agent's row carries a filled accent (orange) count of the replies it has written since the owner last opened it, at the
row's far right (after the ⋯ when that shows). Each turn that ends in a reply adds one; a turn still running does not count
yet. Above 9 it reads **9+**. A folded project or scope header carries the total of the sessions inside it (9+ above 9
there too). The chat session's entry ([*The chat session in sala's own view*](chat-session.md)) wears the same pill at its far right, after its red waiting count, and the Unread total still leaves that session out. The open session never has one, and background agents never get one, nor does a session with no project or a
quick session (only stackshot's role `front` counts, and a session with a project and no role at all: the owner's own, made by the form's *session* choice; it is on no agents map, so its project comes from its registry row (`no_role`), and it sits under that project in the list). The pill is 18 px tall, at least 20 px wide, 11 px type at weight
600, `--accent-text` on `--accent` (white on the light orange, the dark panel colour on the dark one, 5.7:1 and 6.5:1); its `aria-label` reads "3 unread replies in <session>" ("More than 9 unread replies in ..."
above 9). The server decides, so the phone and the desktop agree (`unread.py`): `unread_count` is the number of replies in
the session's transcript newer than its read marker. A reply is the text of a turn that ended (`transcript._ends_turn`): a
main-thread assistant line with text whose message is not followed by a tool call (`stop_reason` is not `tool_use`), so the
narration a turn writes between tool calls is not one. While the session is not `idle` (`busy`, or waiting on an answer,
`waiting`) only a line that says it ended counts, so the text being written at this moment is left out and the replies
of turns that already ended stay counted; an idle session counts a line with no `stop_reason` too (older transcripts). The
**The chat session is the one exception** (`SALA_CHAT_SESSION`, only that session; every other front agent and project session counts every reply as above): its page
shows the replies of the turns the owner started and of the timed turns, so for that session the count, and the marker
below, take only the replies the owner would see (`chatunread.py`): a reply in a turn he started (or spoke into), a reply in a turn another
session, the board, sala, a task notice or a hook started whose first message starts with `[scheduled-turn]` (past the arrival header; every reply of it counts), and a reply that opens with `[for <owner>]`. Any other reply of a turn he did not start adds no number and moves no marker. A reply of a turn he did not start that is exactly `No response requested.` with no image or other block beside it is not shown and not counted, a scheduled turn's too. So is a reply of such a turn that is only the reply-class label and the closing Write-up, Board and Page notes (nothing left to read once the label and the footer are off); the same reply with any words, or in a turn he started, shows as before. The scan feeds the lines to the same
`chatkeep.Keeper` the page runs, with the owner name the page uses (`SALA_OWNER_NAME`), starting just after the first closing reply inside the window (so a turn is never
cut); it reads no more of the file than the plain scan, and widens only when that first closing reply is itself newer than the marker. A chat session so far behind that no
such start lies within 16 MB of tail counts from the first line it holds, the plain count's floor. **Cost bound:** because that marker can lag far behind the file's tail (hidden turns pile up after the last visible reply), a scan that had to widen past the first 256 KB window is reused for 15 s (`chatunread.CHAT_TTL`) even when the file changed, so the chat session's count is at most 15 s stale for such a reader and a poll storm rescans at most once per 15 s; a scan inside the first window is exact on every poll, and a changed `SALA_OWNER_NAME` takes effect at once (it is part of the cache key). scan reads the transcript from its tail, newest first, and stops at the first reply that is not newer than the marker, so a
current reader costs one 256 KB read; it widens the window 4x at a time (up to 16 MB) only while every reply seen is still
newer, and **stops at 10** (`transcript.REPLY_COUNT_MAX`): `unread_count` is at most 10, meaning "10 or more", and the page
shows 9+ for it. The count is a floor, never an exact number, for a reader so far behind that 10 replies lie past 16 MB of tool
output. The markers are `{"<key>": {"read": <epoch ms>, "seen": <epoch ms>}}`, the key being the session's registry id (a rename keeps the count; a session with no registry row keeps its name, and a row an older server wrote under the name, or under an old name only that session had, folds into the id row on the next write: the later read and seen win), in
`$XDG_STATE_HOME/sala-web/read-state.json` (`Settings.state_dir/read-state.json`, written atomically like the prefs; an entry
not seen for 30 days is dropped). A session with no marker yet is on first sight and counts as read, so a deploy floods
nothing. Opening a session, and any reply that lands while it is open and the page is in view, sends `POST /api/read`
`{"name"}`: the server moves the marker up to the session's latest reply (any text line of the main thread; for the chat session, its latest reply the owner would see), taking the time
from the transcript and never moving it down, so the count clears when the session is opened and a reply arriving while it is
open never counts. The polled list (10 s) carries `unread_count` (an integer) and `unread` (`unread_count > 0`) on every
session, so a count on a session you are not in can take up to 10 s to appear, and one that another device just cleared
goes away on this device at its next poll, or when the page comes back into view. Opening or leaving a session posts even
when the page's last poll showed it read, since a reply may have landed since. `tests/test_unread_count.py`

**There is no unread filter on screen.** The sidebar lists no session, so the page does not draw the old **Unread** entry or its "Unread only" filter. The
server still accepts and keeps the pref `unreadOnly` ([*Preferences*](../api.md)). The filter's rules are still pure functions in `shared.js`
(`unreadOfSession`, `unreadTotal`, `unreadKept`, between the `<unread-words>` markers), which `tests/test_unread_filter.py` runs in node.

Above the list, **Overview** opens in the main area in place of a session (`/overview`; a session is
`/s/<id>` (`/s/<name>` in Advanced); what Back, Forward and a reload do with them is under *Back*): every live session's role, surface, status, model, effort and lane
in a sortable table (the name's tooltip is the whole name, then the project on a second line, "unregistered" for a session with no project; *Group by*, below), each account lane's usage limits and one **API (metered)** card above it: what the API key
spent today and this month in the `SALA_TZ` zone (the metered and sdk lanes bill the same key, so one figure for both), the latest
hours labelled as estimated (the Billing link is on the API lane's details page, not on the card). Tokens of a model the cost report has no rate for yet are priced at list prices (`spend.PRICES`, a dated id such as `claude-haiku-4-5-20251001` counting as its family) and counted in both figures; the card says so in one quiet line, `Partly estimated at list price`, and lists no tokens. The details page carries the table *Usage without a confirmed rate yet* (model, kind, tokens, list-price cost, a total row; a model's rows that round to `$0.00` merged into one) from `listPriced`; a row leaves it once the cost report covers the model. Tokens of a model that has no list price either are in no figure: the card says so in a short notice (a warning colour) and the table lists them as `not counted`, never as `$0`. The cards are drawn in one pass from `api/quota` and `api/credit`
together, with same-size placeholders before the first answer, so none lands late; both endpoints answer at once
from their last good answer and refresh in the background (see below). A lane whose check fails keeps its numbers:
the card says so in a quiet line under its figures (the muted colour, not red) with the numbers' time and the next try,
in plain words ("Anthropic is limiting usage checks; numbers as of 1:18 PM · next try 2:05 PM"; "Usage check failed;
…"; a sign-in problem as the server words it), and the server backs off per lane instead of asking again every minute
(`/api/quota` in [*API*](../api.md)). The line is red only when there is nothing saved to show. Numbers that are not live are never drawn as live ones: an answer whose last good reading is older than `quota.STALE_AFTER` (15 minutes, three refresh periods) or whose last check was refused (`errorKind` `refused`) carries `"stale": true` (`quota.is_stale`), and its card (class `q-stale`) says `stale` where each percent was, with an empty bar; the Usage analysis tab leaves such a lane's weekly limit out too. After more than 15 idle minutes the first poll of the Overview shows `stale` until the refresh lands (up to a minute). A lane that sala's dormant record lists (`lane-state.tsv` in sala's state directory, read-only here) keeps its card head (the lane pill, the API card its two pills; the plan name, read from the lane's sign-in file, or `API (metered)`, is on the lane's details page only) with **one line** under it instead of the bars, `No seat since Mon Jan 5th` (the reason as a sentence and the day, no "Dormant" in the line), and a status pill left of `Details ›` on every lane card, drawn in the lane label's own style with its words in lower case: `active` (green), `dormant` (grey), `not configured` (grey outline, restyled), and nothing is asked for it; the New session form leaves it out. **That is the account lanes (subscription-1, subscription-2).** A per-use lane (the API card, aws-platform, bedrock) keeps its figures when it is dormant: its card is the active one (Spent today and This month for the API key, This month and the estimate line for aws-platform and bedrock, `$0.00` when nothing was spent), with the `dormant` pill and the reason line (`No credit on the API key since Mon Jan 5th`) under the head. The aws-platform and bedrock figures are counted from this machine's own transcripts and need no call; the API figure is the same Admin API cost-report read as when active (the admin key, which is not the inference key that has no credit), kept at one read per 15 minutes. If that read fails and nothing is saved, the card says the reason, the error in plain words and `Usage unavailable`, never a blank; a usage check that Anthropic answers with 403 is saved as `errorKind: refused`, which sala's watch reads as the subscription-2 signal. It reads `api/overview`, `api/quota` and
`api/credit` only while it is shown, when it opens and then as the page's stream says (*The chat session*; on timers while no stream answers); a session name in the table opens that session,
and the same red count as the sidebar's sits after the name of a session with an item waiting on the owner (only that
case: the table is for finding what needs the owner). The header's Reload and ⋯ menu are hidden there, so the overview's head carries two chips of its own: **Reload** (the
same reload as the header's icon, which keeps the composer's draft) and **Get Help**, which opens the session named by `SALA_HELP_SESSION`
(the session that looks after the web UI; with none set the chip is not shown).
`/sessions`, where the overview used to be its own page, redirects to `/overview`.

**The Agents table never scrolls sideways, at any width.** Neither does the lane page's table of sessions. Both tables size their columns by content
(`table-layout: auto`; every column but the first is as narrow as its widest cell, `width: 1%` with nowrap text, and the Agent column takes the rest and, if a name is longer than that, wraps at its hyphens onto a second line, while a role, model, lane or board longer than any real one is cut with an ellipsis at 80, 100, 100 and 120 px, so a whole name
shows wherever the other columns leave room for its longest piece); at a phone's width (760 px and under), and only where the other columns and that piece together are wider than the box, the rows fold into cards (`fitTable` in `sessions.js` decides it, on each draw and on each resize
of the box; the `.fold` class on `.sp-wrap` carries the card rules in `index.html`: the header row is hidden, a group heading is the card's full width,
the controls are 40 px high at least), and the same fold is the safety where the columns ever do not fit. The box clips and never scrolls
(`overflow: clip`). `tests/test_agents_no_sideways_scroll.py` holds it for the plain list and for each grouping, at 1920 to 320 px with long names,
models and lanes; `tests/test_table_width.py` holds both tables with sleeping rows.

**The columns and Group by.** The Agents table's columns are Agent, Role, Surface, Status, Model, Effort, Lane and Board; there is no Project column, the project
(`scope/project`, or "unregistered") is the second line of the tooltip of the agent's name, whose first line is the name, and the lane page's table has the same columns. **Board** (its words are the key `ui.col.board`, in both languages; last and
as wide as its longest name up to 120 px; a joined name wraps at its `+` inside that, so it shows whole) is the agent's own board: the row's `board` in `api/overview`, read from stackshot's roster (`client.py get roster`, `agents.<name>.board`, looked up by the session's name, then its aliases), `none` (drawn muted) for an agent the roster does not list or lists with no board, and never the home board's name by default; a failed roster read sets `rosterError` and keeps the last good roster. The column sorts like the others,
with `none` last either way, and a phone's card carries it after the lane. **Surface** says where a front
agent answers its owner: `sala`, or `slack` (in the accent colour) for a row the server marks `surface: "slack"`, each after a 16 px icon (sala's own app icon,
`static/icons/icon-192.png`, and the Slack logo, `static/icons/slack-logo.svg`, a trademark of Slack Technologies, LLC, kept with its notice in
`static/icons/NOTICE.md`; decorative, the word beside it says it and is still the sort key); a back agent and a row with no role show a bare dash, with no
icon (a phone's card leaves the dash out). The Role column shows the role word as it is (`front`, `back`), which keeps it narrow; grouped by Role, the headings say `front agent` and `background agent`. A click or a tap anywhere on a row or a card
opens its session, and every part of it is a link, so a middle-click and "open in new tab" work there too (each cell's link carries the cell's tooltip). Above the table, **Group by** has four buttons, Status, Lane, Role and Project, a toggle group (`aria-pressed`): a lit one
clicked again is the plain list, which is the default. A group is a heading row, a button (`aria-expanded`) with a chevron, the group's name and its count; it
folds and unfolds its rows, an empty group is left out, the header's sort works inside each group; each count is of the group's rows, folded or not. The order is fixed: by Status needs input, working, shell, idle, sleeping; by Lane the lane cards' order (the saved `laneOrder` included, a lane with
no card last), named as the Lane column names it; by Role front, back, any other word, then "no role"; by Project the projects as `api/sessions` groups them, each headed "<scope> / <project>" (the scope left out where it only repeats the project), in the saved `scopeOrder` and `groupOrder`, with
"Sessions with no project" for the rest; until a column is sorted, a project's rows stand in the saved `sessionOrder`. The grouping and the folded groups are saved in
`api/prefs` (`agentsGroup`, `agentsFolded`), so they follow the owner across browsers; a fresh browser shows the plain list. The order and membership are
`agentGroups` in `shared.js`.

**The lane cards drag into the order the owner wants.** Each card on the Overview has a
handle (`⋮⋮`) at the left end of its head. Drag it with a mouse, a finger or a pen and the card takes the place of the card under the pointer; or
focus the handle and press the arrow keys (left or up one place earlier, right or down one later; the handle keeps the focus). The order is saved
when the drag is let go, in `api/prefs` as **`laneOrder`** (lane ids: `subscription-1`, `subscription-2`, `api`, `aws-platform`, `bedrock`; the API card is `api`), so it
follows the owner across browsers like the sidebar's order. The cards of a draw are never swapped under a drag (an answer that
lands meanwhile is drawn when the card is let go), a cancelled drag puts the card back, and a drag does not open anything: only the handle starts it,
and the card's own links (`Details ›`, a session name, `and 3 more ›`) work as before. With nothing saved the order is the default one (active lanes,
then dormant, then not configured; inside a group subscription-1, subscription-2, api, aws-platform, bedrock). **Once an order is saved it rules, whatever
a lane's state is**: a lane that goes dormant stays where the owner put it (its chip says dormant). A lane that is not in the saved order (a new one)
comes after the listed ones, in the default order; an id in it with no card now is ignored (it stays in the list in case the lane returns, at most
20 of them). The lane's details page has no handle. `tests/test_overview_card_drag.py`.

There is no standing line under the cards. The `#q-note` line is empty and hidden, and says something only when the account usage cannot be loaded ("Could not load the account usage (…); retrying.").
The API card still says what it is: its figures are spend, and a lane with no quota has no bars.

**Every card ends with its updated line.**
A card is its head, its figures or bars (the API and AWS cards' estimate line included), then its notes, then **one muted line, `updated 7 min ago`**, the card's last child
(`c-updated`; `updatedFoot` in `sessions.js`). The notes are every loose line the card has: the "not counted" warnings, the dormant reason (`No credit on the API key since
Mon Jan 5th`), an error or the soft "numbers as of … · next try …" line. They sit under the figures, not under the head, and
the cards of a row share one height, so the closing lines sit at the bottom of each card on one level (`pinEnd`, the `q-end` class: the first of them
takes the free room above it). The head, the status pill and `Details ›` are as before. The time is the answer's own **`fetchedAt`**, the moment of the card's
last **good** reading (the swr cache stamps it on a good refresh and keeps it while refreshes fail, so a failing check shows the last good
time, never the time of the failed try): subscription-1 and subscription-2 from `api/quota`, the API card from `api/credit`, the AWS cards from `api/spend`. A dormant
subscription-1 or subscription-2 lane is asked nothing, so its answer carries the `fetchedAt` of its saved answer (`state_dir/quota-<lane>.json`, kept across restarts) beside the dormant record; a lane that
never answered has none, and its card says **`updated unknown`**, never a time of the page's own. The words are relative (`just now`, `7 min ago`, `3 hours ago`, `2 days ago`;
`relTime` in `shared.js`, which the chat's message stamps also use), turn to **`as of 3 hours ago`** when the answer is older than its card's stale mark
(10 minutes for subscription-1 and subscription-2, 20 for the API card, 15 for the AWS cards: its refreshes are failing), and the exact time in the `SALA_TZ` zone is the line's tooltip. They are
rewritten by the same 30-second tick that ages the chat's stamps (`app.js`), so a card left open never reads `7 min ago` an hour later. A card still waiting for its first answer holds the
line's place, empty. The line also ends the cards on a lane's details page. Tests: `test_card_updated_line.py`.

**The text of a lane card is three sizes.** 15px/600 is the amount (`.c-v`) alone; 13px is a row's title (`.q-name`, 600, in a 20px line), the amount's label (`.c-k`), the percent (`.q-pct`), `Details ›` and the dormant line; 12px is the reset time, the estimate, updated and warning lines, the spend-limit strip, an error note and the pills and chips. The details page's extras (`.q-plan`, the models and sessions lists `.s-h`, `.s-row`, `.s-share`, `.s-more`) are drawn only there and keep their sizes. Tests: `test_lane_card_text_scale.py` (computed size and weight per piece at 390 and 1280 px, and no label wraps), `test_look_scale.py` (the sizes the page may use).

**The AWS lanes' spend cards.** After the API card come two more, **aws
platform** (Claude Platform on AWS, the `aws-platform` lane) and **bedrock** (every lane label is lower case, like subscription-1, subscription-2 and sdk). Each shows this month's spend as **an
estimate at list prices** (the card says so under the figure: "Estimate at list prices since Thu Jan 1st"; the real bill, the AWS
Console with about two hours' lag or the invoice, can differ), the models (name, dollars, share of the lane),
the sessions on the lane (name linked while it runs, dollars, share; the top five, then "and K more ›" to the lane's page,
which lists all) and when it was counted. The head is the label, the status pill and "Details ›", like the others. There is **no AWS
usage or cost API we can read** for them (the Platform org's Admin API usage and cost endpoints are not available to it;
Cost Explorer has a day's lag and needs a permission of its own), so the figure is **our own count**
(`spend.py`): the usage each assistant reply records in the Claude Code transcripts (`message.usage`: input, output, cache
reads, and the 5-minute and 1-hour cache writes apart) times the model's list price, the same rates and the same rules as the
fleet spend report (a script of a separate repo; the price table is copied, with a pointer): each
message id counted once with the largest value of each field (a streamed reply is several lines; a fork copies history),
subagent transcripts counted with their session, the **KST calendar month** (Asia/Seoul, from 00:00 on the 1st), a model
without a list price listed on the card as not counted, never as $0. Model ids are normalised (`global.anthropic.claude-opus-5-5-v1:0`
is `claude-opus-5-5`). Only transcripts under `claude_dir/projects` are read, and only the sessions that are or were on an AWS
lane, from files modified since the month began, each read from where the last read stopped. The cache, `state_dir/spend-scan.sqlite3`, keeps no
list of messages: per transcript its offset and totals so far (per lane and model: messages and the five token counts), and for the month the set of
the ids of the messages already counted, which keeps a fork's copied history from being counted twice. However many messages the month holds, a count
needs the memory of one transcript's newest few messages and nothing refuses at some number of them; the file is held under a 2 GiB disk limit
(about sixty bytes an id; this month's cache is 15 MB). A transcript that was replaced or shrank makes the month be read again from the first byte. The JSON cache an earlier
release kept (`spend-scan.json`) is read once into the new file and removed. Nothing but ids, times, model names and token counts is kept or sent, no
prompt, no reply, no tool input.
**The API spend limit (the aws-platform card's strip).** One line under the figure, above the estimate line: `Limit $1,000 · Tier 3 · Paused until Tue Dec 1st`
(the day in the `SALA_TZ` zone). The three facts come from Anthropic's "Monthly Claude API Spend Exceeding Thresholds" emails: a briefing job
(`contrib/briefing/aws-limit.sh`) keeps the newest one's limit, tier and pause-until instant in `aws-api-limit.json` in sala's state directory, and
`GET /api/spend` puts them on the aws-platform lane's entry as `api_limit` (`limit`, `tier`, `pausedUntil`, `emailDate`, `fetchedAt`, `org`,
`stale`, `staleDays`, `pauseEnded`; `null` when the file is missing, unreadable, incomplete or corrupt (a limit that is not a finite number
above 0 and below 1e9, a tier outside 0 to 1000), or when `SALA_AWS_LIMIT_ORG` is unset or names another organization than the file's `org`, and
then the card has no strip and no error). The file and the setting are read at each ask, so the flags are the moment's and a cleared or changed organization
shows no figure of the old one. The line never wraps: a narrow card cuts its end with an ellipsis, and the tooltip is the whole
text with the pause instant's time and zone, the email's date and the source. A newest email **more than 14 days old** keeps the figures and adds a second
line, `as of Mon Nov 9th, no newer email`; once the pause-until instant has passed the strip says `Pause ended Tue Dec 1st` instead of `Paused until`
(and keeps that second line if the email is stale). Only the Overview card carries the strip; the lane's details page does not.

**The Bedrock lane card and the temporary Bedrock key card (`SALA_BEDROCK_SM_CARD`).** Both show the counts AWS itself keeps, from CloudWatch (namespace `AWS/Bedrock`, metrics
`InputTokenCount`, `OutputTokenCount`, `CacheReadInputTokenCount` and `CacheWriteInputTokenCount`, dimension `ModelId`), with the dollars at the list prices of `spend.py` (its one price table: the
cards hold no price). **This week** has a row per model in the spend card's own rows (the name, which gives way with an ellipsis when it is long, and the dollars on the right, the tokens in and out on a line under it; In is input plus cache reads and writes); **Last week**, **This month** and **Last month** are one row each (the label and the dollars, the date range in its short form on one line and the tokens in and
out together under it), with no model rows. Neither card names a setting on its face. The week is the subscription lane's weekly reset, else Monday 00:00 KST; the months are KST calendar months. CloudWatch has one cache
write counter and does not say 5 minutes or 1 hour, so cache writes are priced at the 5-minute rate; the (?) beside Cost says so (a click-open box, never inline). A model with no price shows
*no price*, never $0. The closing line says *from AWS, read <time>*. One `aws cloudwatch get-metric-data` reads the twelve hourly series (three models, four metrics) from the start of last month.
The **bedrock lane card** reads the lane's pinned base ids (`SALA_LANE_BEDROCK_OPUS_MODEL`, `_SONNET_MODEL`, `_HAIKU_MODEL`) and does not depend on the setting below; its counts ride on the bedrock
entry of `GET /api/spend` as `aws`. When the read fails, or no credential is set, the card says so in plain words and keeps the transcripts' figures it always showed, labelled as counted from this
machine's transcripts; it never shows a zero for a failed read. The aws-platform card is not on Bedrock and is untouched.

`SALA_BEDROCK_SM_CARD=dormant` keeps the card as a dormant lane's: its name and the chip `dormant`, ranked with the dormant cards and counted in the phone strip's `N dormant`, with no
figures and no line under the head (a setting has no reason or day), and nothing is asked of AWS for it (`GET /api/bedrock-key` answers `{on, label, state: "dormant"}`). The Bedrock lane card's own counts do not depend on the setting.
The key card is off by default: with `SALA_BEDROCK_SM_CARD` off the Overview has no such card and `GET /api/bedrock-key` answers `{"on": false}` and asks
AWS nothing. On, it is one more card at the end of the grid, built from the spend card's parts: a pill (the name, `SALA_BEDROCK_SM_LABEL`, default "Bedrock key"), a **temporary**
tag with a (?) box, the chip (active, *not connected*, *can't read*), **Today against the line** (today's tokens on a bar that runs a little
past the daily line (`SALA_BEDROCK_SM_DAILY_TOKENS`, default 10000000) with a marker at the line, amber once today is past it) and the same counts block, for its inference profiles. On a phone's chip strip the key card's chip is its name alone: the line is a marker, not a limit. The
`ModelId` is the profile's bare id, the part of its ARN after the last `/`, which is how CloudWatch records it; `SALA_BEDROCK_SM_ACCOUNT` only completes a bare id into an ARN and does not reach the query
(`bedrockcard.py`); a profile's family word, `opus=`, `sonnet=` or `haiku=` in `SALA_BEDROCK_SM_PROFILES`, picks its price row, and a profile with none is counted and not priced. The credential (both cards) lives in a separate credentials file (`SALA_BEDROCK_SM_CREDENTIALS_FILE`, with `SALA_BEDROCK_SM_PROFILE`): the
aws command is run with a clean environment that holds that path and nothing else (never `~/.aws`, never a lane's `AWS_PROFILE`), with a timeout, and the file is never opened, printed or logged.
Either credential setting or the profile list empty: the card says **not connected** and asks nobody. An answer is kept in memory for 5 minutes (a failed read for 60 seconds, shown as
**can't read** with one fixed sentence for access denied, a refused key, a timeout, a missing `aws` or any other failure, never the command's own message, which can carry an ARN or a key id),
and the page's polling is served from it, so CloudWatch is asked at most once a window. The settings are read at each ask: no restart to turn the card on or off.

**Which lane a message was on** is not in the transcript or its folder (both AWS lanes run with the default config directory), so it is worked
out from sala's records: `lanes.log` (the lane a session was put on and when; a session is found by its stable id: a name the registry row has since lost, through a rename or a dropped alias, is looked up in sala's ledger `sessions.log` and counted once under the id, retired rows included;
`(default)` read as the default lane then), the lane of each live claude process this page sees (its environment, from the
time it started; remembered in `state_dir/spend-lanes.json`), and for a session with no record the lane it is on now.
**Known inaccuracies**: a change in `lanes.log` is when the lane was recorded and the session moves at its next relaunch, so the messages in between
(usually minutes) land on the new lane; a session launched by hand on an AWS lane that sala never recorded has all its earlier messages
counted on its current lane; a name `lanes.log` has that no session was ever filed under in `sessions.log`, or that two sessions held, is not counted
and the card says how many and why (`unmatchedWhy` in `api/spend`); web search and fast-mode surcharges are not priced. A lane that is not set up (the lane table's `status`)
reads "Not configured" and "Not set up on this machine."; a dormant lane keeps its figures, with the `dormant` pill and its reason line under the head; a lane with no usage yet is
Active with $0.00; a count that cannot be made (sala's records unreadable, no transcripts folder) says so on the card in plain
words, with no figure. Before the first count lands the card is quiet (`api/spend` answers `pending`; the first read of a big transcript can take a while and runs in a thread).

**Lane codes and names.** A lane's code is what is stored and sent: `subscription-1`, `subscription-2`, `api`, `bedrock`, `aws-platform` (and `sdk`, which reads as `api`).
Older lane words (`max`, `team`, `awsplatform`) are still read as **aliases on every read** (`lanestate.RENAMED`, `lanestate.norm`
and `renamed` on the server, `laneNorm` in `shared.js`): sala's files written before the rename (`lane-state.tsv`, `lanes.tsv`, `lanes.log`, `spend-lanes.json`), a saved
link (`/lane/max`, or the older `#lane=max`), a saved `laneOrder`, a form loaded before the change, a schedule's `X-Model-Lane=max` and a saved `quota-max.json` all read as the new code. Nothing stored is
rewritten, and everything this app writes uses the new codes (`quota-subscription-1.json`, a spawn's lane). What a lane is *called* on a page is sala's to say, not this app's:
`GET /api/lane-names` ([*API*](../api.md)) gives each lane's display name, `laneLabel(code)` in `shared.js` draws it in lower case on a pill (api, sdk, aws-platform and bedrock keep their own
words in `LANE_LABEL`), and no display name is written in this package. The CSS has `.lane-subscription-1` and `.lane-subscription-2` (colours `--lane-subscription-1`, `--lane-subscription-2`),
with `.lane-max` and `.lane-team` kept beside them so a page loaded before still draws. Anthropic's own plan words (`subscriptionType`, `PLAN_NAMES` in `quota.py`) are not lane codes and
are not renamed. Tests: `tests/test_lane_subscription_codes.py`.

**A lane's details page.** Each lane card has **Details ›** at the right
end of its head (the dormant ones too), a link to `/lane/<id>` (`subscription-1`, `subscription-2`, `api`; the API card is the api lane, which
the sdk lane's sessions share). The page is a view of the Overview's pane, drawn in place of the cards and the table
while `body` has `lane-open`, and reads what the Overview reads, so its usage and its sessions are the cards' own
answers drawn by the cards' own code and nothing new is asked of Anthropic. It shows, in the header, **Back** (a link to
`/overview`; in a browser, when the Overview is the entry under the page, the browser's Back instead, so the history does
not grow a second Overview entry) and **Reload**; then
- **Status**: the words are lower case like the status pill (`active`, `dormant`, `not configured`): active, dormant with its reason and the day it began in the `SALA_TZ` zone (`lane-state.tsv`, as the card's one line says it:
  `no seat since Mon Jan 5th`), or not set up (the lane table says so; no session can be put on it), or "not available
  just now" when sala's record could not be read. The api lane (`/lane/api` or `/lane/sdk`) with no row in
  `lane-state.tsv` is also dormant while the shared API-credit record holds a refusal (`apicredit.py`): the same pill, and
  the card's line `No credit on the API key since Mon Jan 5th` with the refusal's day, as on the Overview;
- **Record**: the lane's row of sala's lane table, as `sala lane --json` prints it (`lane_fields_tsv` in `lib/common.sh`):
  provider, client, organization, project, billing, payment, plan, account, how it signs in and region; a field the table
  leaves empty is left out. **No file path ever reaches the page**: the API lane's `credential` is
  `key file ~/… + workspace id file ~/…` in the table and reads `Key file + workspace id file` here (`lanes.py` takes
  every path out of every field), and nothing is read from a `.credentials.json` for this page. Usage over time is not
  part of it;
- **Usage**: the lane's card, without its own Details link: limits for subscription-1 and subscription-2, spend and the Billing link for the
  API lane, the month's estimate at list prices with every session for the aws-platform and bedrock lanes, and the dormant
  line for a dormant one (under the figures' head for a per-use lane; alone for subscription-1 and subscription-2). The page's own
  line says "No usage check is made for it, and the New session form does not offer it." for subscription-1 and subscription-2, and only "The New
  session form does not offer it." for a per-use lane, which is still read. A lane that is dormant only by the API-credit
  record has no such line: the New session form reads `lane-state.tsv` only, so it still offers that lane;
- **Sessions on this lane**: the Overview's rows for the lane, each linked to its session (`/s/<id>`, `/s/<name>` in Advanced).

A table sala cannot print blanks the Record section only ("The lane record is not available just now.", the reason in a
quiet line above it) and is read again when the stream says the answer changed; the rest of the page stays. `/lane/<unknown>` says
sala's lane table has no such lane. The header reads `Lane <name>` and the tab's title `Lane <name> · sala` (the lane's name as sala says it, lower case: `laneLabel`). The page's own title is the label pill and the lane's name in the labels' words, `bedrock lane`, `aws-platform lane` (`laneLabel`, lower case), never the lane table's capitalised label (`Bedrock`, `Claude Platform on AWS`). **Details ›** on a card is in the plain text colour (`--text`), not the lane's colour; it keeps its hover underline and focus ring. The page is asked for at most as often
as the quota is: when it opens, every minute, and when the tab is shown again.

### Sleeping sessions

A session sala put to sleep (`sala sleep`: its claude ended on purpose, its tmux session, pane and pane-map row stay; a marker file
`$SALA_SLEEP_DIR/<conversation id>`, default `<sala state>/sleeping/`, holds `<ISO-Z time> <name>`) has no registry file, so
`read_live_sessions` never lists it. `read_sleeping_sessions` does, read-only, from the markers: a marker counts only while the pane map
### Messages held by the server (the outbox)

A message sent from any sala web page goes to the session even while a turn runs (Claude Code queues what is typed mid-turn). What the pane cannot
take yet is **held on the server**, not in the browser, and typed when the pane can take it, in the order it was sent. A reload, a second tab and a
phone read the same list. The code is `outbox.py` (the store and the reading of the transcript, no tmux) and `routes_outbox.py` (the routes,
the take-back's transcript check), with the sender in `app.py`; the page's side is `static/waiting.js` (*The page* below).

- **States of a message.** `held` (waiting: `reason` says for what), `typing` (being pasted into the pane now), `queued` (typed and submitted; the
  session has it, in its input queue or taken, and no transcript line shows it yet), `delivered` (a transcript line shows the session took it),
  `withdrawn` (the owner cancelled or edited it before Claude read it), `failed` (`error` says why; the text stays, so Edit takes it back).
- **Reasons of a held message** (`REASONS` in `outbox.py`): `asleep` (the session sleeps: the page asks for the wake), `gone` (no session of that name is
  listed now: it may be relaunching), `pane` (its pane is not found, or is not the session's own), `tmux` (tmux did not answer), `noInput` (the pane shows
  no input box: a menu, a screen being drawn, a woken session still loading), `dialog` (a permission or question dialog is open), `draft` (the terminal's
  input box holds text that sala could not clear; `detail` is that text, and nothing is typed into it), `ahead` (an earlier message waits first: only the oldest held message is tried).
  A message held for `gone`, `pane` or `tmux` for 30 minutes (`OUTBOX_GIVE_UP`) becomes `failed` with its text kept.
- **The sender.** One loop (`outbox_loop`, a tick of `OUTBOX_TICK` seconds and a kick on every new message) walks the sessions that have work. For each, in
  order, when the session is live, its pane is its own, the pane shows an input box and no dialog or overlay is up, the oldest held
  message is typed (text found in the box is cleared first, with the keys the page's Replace uses, and kept in `outbox-cleared.jsonl`; it is not waited for; `POST /api/s/<pid>/send` itself still refuses a box with text, as before) through the same code as `POST /api/s/<pid>/send` (`_send_locked` with `clear_stray`, under the pane's send lock) and becomes `queued`. It does **not** read the
  web `busy` status: a turn in progress does not hold a message (Claude Code queues it). A pasted message the pane did not submit (`pasted`) is submitted
  only while the box holds exactly its text, else it is `failed`: never typed twice. A message the box did not take through the mod had no Enter pressed: it is typed again, and is `failed` (`why` `notTaken`) after 5 tries.
  Every failure carries a `why` code beside its English `error`. The bubble's red line words the code in the page's language (`PEND_WHY` in `app.js`); a code it does not list, or none, gets one line that names no reason. The server's English is never shown there.
- **Delivered, and lost.** A transcript user line (or a `queued_command` line, or a line that joins several queued messages) with the message's text,
  stamped no earlier than the message was sent (3 s of slack), marks it `delivered`; an older message that no line matches does not stop the
  ones after it. A `queued` message that a `popAll` line stamped
  after it was sent names (it was pulled back into the input line by an Up that sala-web did not press) is `failed` with its text kept. A `queued` message whose session process has ended before any such
  line is **resent once, only on positive evidence**: an `enqueue` line of the transcript's `queue-operation` rows carrying exactly its text, with no
  `remove`, `dequeue` or `popAll` line that took its place in the queue (first in, first out). An enqueue made during a compaction has no content and is
  no evidence. This reads Claude Code's own bookkeeping (2.1.332), which is not a documented contract: a shape it does not recognise is not acted on.
- **Unknown outcome.** A `failed` message sala can not tell the fate of (`why` `unsure`) is marked `delivered` when, within an hour of failing, the transcript has its user line; its bubble then goes.
- **Answers pass at once.** A message that is a lone option number or `esc` while a dialog shows that option is pressed immediately (`dialogAnswer`) and is
  never kept. A `!` command is never held: `POST /api/outbox/<name>` refuses it (400, `bang: true`) and it goes through `POST /api/s/<pid>/send`.
- **Edit and Cancel.** A `held` or `failed` message is not in the pane: it is withdrawn at once. Edit = withdraw it first, then the new text
  joins at the end of the list (it does not keep its place). A `queued` message (typed, not yet read by Claude) is **taken back** first
  (`_take_back` in `routes_outbox.py`). Once Claude took it the answer is **409 `tooLate`** ("too late: ...; nothing was changed").
- **Taking a queued message back.** Claude Code cannot drop one queued message: one **Up** pulls its whole queue into the input box. So,
  with the pane's locks held from the first look to the last resend: every message sala-web typed into the pane in the last 120 s
  (`LINE_PATIENCE`; through the outbox or `api/s/<pid>/send`) must show in the transcript, as its `enqueue` line, a user line or a command
  record. Claude Code writes that line seconds after the Enter (about 2.5 s as a rule, up to 10.4 s seen on 2.1.332), and an Up pulls a
  message whose line is not written yet, so the take-back waits up to 12 s (`TAKE_BACK_LINE_WAIT`; a send into that pane waits behind
  it), then answers busy. The `queue-operation` lines must show the asked message in the
  queue and nothing there that sala-web did not send (Claude Code's own notices, a task's or another session's, are passed over); no queued
  message may have an upload (a message that has one is not pulled back: it is asked, below); no permission or question dialog may be open; text in the input line is cleared first (kept as below), and
  the Up is pressed only into a line read empty just before it. The
  messages about to be pulled are marked `typing`, then Up is pressed. The lines written after it and the input box say what happened: the
  asked message is withdrawn; the others that came back (`popAll`, or found in the box) are cleared out of the box and typed again, in their
  order; one that Claude took first stays its own (and the answer for it is `tooLate`). Otherwise the answer is **409 `busy`** with why and
  nothing changed. A queued message that has an upload (a video or an image) has *Cancel* too, and no *Edit*; the Up is never pressed for it,
  since its file's path can not be put back into the box. The server first reads the transcript back to the time the message was sent (in
  pages, up to `BACK_PAGES` of them, once for each queued message, so a long turn since does not hide its line): when Claude has it, the
  answer is `tooLate`; when the CLI's queue does not hold it either, and the grace for its line is over, it is withdrawn (nothing is typed
  again, and a line of the pane's box that is this message is cleared as above); when the queue does hold it, the answer is 409 `busy` and the
  status line says the file can not be pulled back until Claude has read it (nothing was pressed or sent again). When no line accounts for a message after the Up, it is `failed` with its text kept and never typed again by sala-web.
  Text in the box that is none of these messages becomes a `failed` message of its own and goes into `outbox-cleared.jsonl` before the box
  is cleared. Two things keep the box from showing each message as typed (as drawn by 2.1.332). A long paste is **folded** into one row:
  `[Pasted text #1 +5 lines]` for 5 line breaks (3 or more, or more than 800 characters in all), `[Pasted text #1]` for more than 800
  characters with no line break (UTF-16 units, a tab as four spaces). A queue **taller than the box** shows only its last rows, the top
  rule saying `↑ N more` (past 17 rows in a 45-row pane, 7 in a 24-row one). Such a box counts as read only when, from its last row
  upwards, it holds the messages the `popAll` lines name, in the lines' order, each open or as the one fold its own text (as sala-web
  sent it) makes, and nothing else; with rows out of view above, every message sala-web typed lately must be accounted for too, no rows
  may be out of view below, the open rows at the top of the view are never taken as the end of a message that folds, and a box ending
  in folds alike, which would read the same with one fold more pasted at the terminal, does not count (so a queue taller than the box
  made only of such folds, long one-line messages or pastes of one line count, is left as it is even when nothing was pasted: that
  costs a resend by hand, clearing could lose a paste that was never seen). Then it is cleared (what was in view goes into
  `outbox-cleared.jsonl` when rows were out of view) and the others are typed again from sala-web's own entries and the transcript's
  lines, never from the box. What a fold or a row out of view holds is not seen: text typed at the terminal inside the rows out of view
  in the seconds between the Up and the clearing, with the cursor then moved back to the end, would be cleared unnoticed. So would a
  fold pasted above the last row of a tall box (the cursor moved there) among folds shaped like it that reach the top of the view. A box
  that cannot be read whole (a fold that fits no message, further text, rows out of view below, a message with no line, a
  `[...Truncated text` row, a box tmux no longer shows) is left as it is: the other messages it may hold are `failed` with their text,
  one more `failed` entry carries the text of the message taken back and says that it may still be in the line (Enter in the terminal
  would send it), and the sender types nothing there until the line is empty.
  Nothing is typed twice, and nothing else is dropped without being told. Taking one of many back types all the others again,
  so it takes time, and Claude may read them later than it would have.
- **Text in the terminal's box.** It is never the owner's, so it is cleared and the message goes in, never held behind it (`draft` is held only when the
  keys could not clear it, or when a take-back left the box as it was because it could not read it whole). What was cleared is appended to `<state dir>/outbox-cleared.jsonl` before the keys go in: one JSON line `{t, session, text}`,
  mode 600, the newest half kept when the file passes 256 KB.
- **On disk.** `<state dir>/outbox/<session name>.json`, one file a session, written whole to a temporary file and renamed into place, the folder mode 700
  and the files 600; an odd name is made a safe file name (never a path) with a short hash; a corrupt file reads as an empty list (the next write replaces it), not a crash. A message left `typing`
  by a stopped server is `failed` (it may or may not have gone in; its text stays). Delivered, withdrawn and failed entries stay 6 hours, at most 200 a
  session. A shutdown lets the sender finish the message it is typing.
- **The page** (`static/waiting.js`). The composer posts a message to `api/outbox/<name>`; a `!` command still goes to `api/s/<pid>/send`, and so
  does a slash command to a live session with nothing waiting ahead of it. A message the server holds, or has typed and Claude has not read, is drawn
  one way: a dashed bubble, *Waiting* under it, no time, *Edit* and *Cancel*. While Claude asks something (a question or a
  permission: the session's `waiting` status) the line adds *answer Claude's question first*, and a message already in the pane offers no button; nor
  does it while another dialog or menu is open in the pane (no reason is written for that). Otherwise a message in the pane also has *Send now*
  (below); one that is a slash command, or a text-only one in the pane while another has an upload, has only that, no *Edit* or *Cancel*; one with an upload has *Send now* and *Cancel* (no *Edit*). Cancel and Edit ask the server to take the message back (Edit puts it in the composer: sent again, it joins at the
  end), and the status line says when Claude had read it first (that bubble then offers no
  button while its transcript line is on the way), or when it could not be taken back. A failed one keeps *Retry*, *Edit* and *Dismiss*, which
  withdraw it on the server first. The list comes from the stream's `outbox` event (`{"messages": [...]}`, at open and at each change) and, for a
  sleeper, from `GET /api/outbox/<name>` on each poll, so a reload and a second device draw the same bubbles; a waiting bubble stays at the bottom: above
  the working mark is what has reached Claude, below it what still waits, so a reply and a message Claude has just read go in above the mark (while
  Claude asks, the waiting ones stand above the question card). A bubble goes when the transcript shows its message, 3 s after the list says `delivered` when no such line came, or when the
  message is withdrawn. A message asked for with a `cid` is one message however often it is asked.
- **Tests.** `tests/test_outbox.py` (the store and the transcript matching), `tests/test_outbox_send_hold.py`, `tests/test_outbox_send_takeback.py` and `tests/test_outbox_send_delivery.py` (the routes and the sender against a made-up pane), `tests/test_waiting_ui.py` (the page, in a headless Chromium).

### Send now: the waiting messages read at once

`POST /api/s/<pid>/send-now` presses Claude Code's `chat:sendNow` chord, **Ctrl+X Ctrl+S**, in the session's own pane: Claude reads every message
waiting in the terminal's queue at once, and the one step that is running moves to the background, where it goes on. The page's side is
`sendNow(session, button)` in `app.js`, called by the button "Send now" that `static/waiting.js` (`view`) puts under a waiting message's bubble.
It shows only on a message that is typed and waiting in the terminal and not while a dialog is open; never on one the server holds. A refusal
(409, nothing pressed) shows its reason in the status line under the composer, and the button is disabled while its request is out. What the
button does is in its tooltip (`app.sendnow.tip`: all waiting messages are sent at once, the running step goes on in the background); where
nothing hovers (a phone) a (?) beside the button shows the same words on a tap, and sends nothing.

The reason is in the page's language: the route sends a `code` beside each refusal's sentence (`sendnow.py` `CODES`), and the page words that
code from its own tables (`app.js` `SEND_NOW_WHY`, the keys `app.sendnow.why.<code>`); a code the page does not know shows the server's
sentence.

**A repeat press.** Once the chord has been pressed in a pane, another send-now for that pane within `SEND_NOW_WINDOW` (5 s), from this page or
another, answers 409 (`again`) and presses nothing: the screen may not yet show what the first press did. A press that tmux reports as failed
counts too, since the keys may have arrived; a refused one starts no window.

The chord loses work outside one case, so `sendnow.py` allows exactly that case and answers 409 with the reason, nothing pressed, for everything else.
All of this must hold, checked under the pane's send lock:

| Must hold | Because otherwise (Claude Code 2.1.332) |
|---|---|
| the pane is the session's own, no dialog or overlay, an input line that is empty and not in `!` mode | text in the line is submitted |
| the screen shows `Queued · ctrl+x ctrl+s to send now` once | nothing is waiting, or the chord is bound to another key |
| `(ctrl+b to run in background)` is the line just above the waiting messages | a call that has not started (a hook runs before it), or a running command with background tasks off, is **cancelled** |
| no `!` command runs or waits in the queue | the running command is **cancelled** |
| the screen is not one subagent's own | that subagent's command is lost |
| the transcript's latest reply is complete (`stop_reason` `tool_use`) with exactly one call unfinished | a later call of the same reply that has not started is **cancelled** |

**While a reply is being written the button is refused.** The chord does cut the reply there (the part written stays, and the waiting messages are
read at once), but Claude Code writes none of a reply to the transcript until the whole of it has come in, so a call the reply has already finished,
which may be running, cannot be told apart from the only one: when the reply's next call then finishes, the chord cancels it. A refusal here
passes by itself once the reply is complete and a step runs. It is also refused while an MCP tool runs: the chord would move that to the background,
but the screen shows no hint for it, so it looks like a call that has not started.

Measured on Claude Code 2.1.332 in sessions made for it, on a private tmux socket, with a stand-in for the API (not a documented contract; a screen
or a transcript line in another shape is refused). Two things the chord does that the checks do not stop: a `PostToolUse` hook still running 10 s
after it is stopped (the step's result is kept without the hook's answer), and a press that comes just as the running step ends can cut the reply
Claude has just begun. **Tests.** `tests/test_send_now.py` (the screens, the transcript, the route against a made-up pane, the repeat press,
each refusal's words in both tables) and `tests/test_send_now_ui.py` (the button, its reason in each language, the tooltip, and no sideways
scroll at 390 and 320 px).

(`SALA_SIDECAR`, default `<sala state>/pane-map.tsv`) has a row with its conversation id (a marker left by a session that is gone is no
session), and a conversation or a name a live session already has is not listed twice (a wake in flight). The row is a session with pid `0`,
status `sleeping` and `sleeping` set to the marker's time; `api/sessions` and `api/overview` carry the key on a sleeper and on nothing else.
Every pid-keyed route (`/api/s/<pid>/...`) finds nothing at pid 0, and spend, usage and the transcript readers never see a sleeper.

- **Sidebar**: a hollow dot, the word *sleeping* beside the name, and *asleep since ...* in the row's tooltip. **Overview**: the status cell of a
  sleeper is the one word *sleeping* (the time it went to sleep is in the sleeper band above the table and in the cell's tooltip, never in the
  cell). The time is the marker's, written in the page's zone (the same zone the rest of the page uses,
  `zoneFormat`), never UTC and never the box's. A sleeping session is never drawn as idle, shell or a crashed one.
- **A sleeper's Lane and Model cells are what its wake will start.** A sleeper has no process to read a lane or a launch line from, so
  `api/overview` asks sala (`sala sleep --list --json`, `lib/sleep.sh`, kept 30 seconds and asked only while a session sleeps) and takes the lane
  (`lane_for_session`: the `lanes.tsv` row, else the pin, else the default) and the model and effort off the line `resume_cmd` builds, the line a
  wake types: sala's own functions, no rule of its is copied here. A model family (`opus`) is then resolved to a version as the CLI does on that
  lane: the lane's own `ANTHROPIC_DEFAULT_<FAMILY>_MODEL` id when it pins one (the AWS lanes), else the catalog of the `claude` a wake starts. A sleeper
  never reads *version unknown* or an unknown lane; a sala that cannot answer (missing, older, slow) leaves the cells as sala's record and the transcript
  give them. `tests/test_wake_plan.py`.
- **The Agents tab lists every sleeper.** There is no "Show sleeping sessions" box: the sidebar lists no session. The server still accepts and
  keeps the pref `showSleeping` ([*Preferences*](../api.md)), and the table ignores it. The old list's rule, `sleepersKept` in `shared.js` (between the
  `<sleeping-words>` markers), is still there; `tests/test_hide_sleeping.py` runs it in node and drives a headless Chromium to check that the
  table lists a sleeper with the pref off.
- **Opening one shows its conversation and wakes nothing; a message wakes it ("Wake on send").** Selecting a sleeper (a tap in the sidebar, an
  Overview link, `/s/<name>`) draws its transcript like a live session's chat, read from the file on disk by `GET /api/sleeping/<name>/transcript`
  (below); reading is free. A band above the composer (`#sleep-band`) says *asleep since ... Sending a message wakes it, and the message goes in
  when it is back* with the *Wake it* button, and the composer works as it does for a live session. A sleeper whose file cannot be found (or read)
  shows the old note in the chat and the same band, never an error page.
- **A message sent to a sleeper is held by the server, and goes in once when the session is back.** Send posts it to `api/outbox/<name>` (*The
  page*, above: the bubble says *Waiting*, with *Edit*, *Cancel* and, while no wake is on its way, the wake's button) and asks `POST /api/wake` with
  `how: "send"`, once (a second message asks for no second wake unless the first ask failed). The band then says *Waking ...*, then follows the queued
  operation (`GET /api/spawn/status?op=`) and the sessions list every 2 s. When the session is listed live (the ordinary poll opens it; a woken
  session keeps its conversation and its name) the server types what it holds, in order. A `!` command, which the server never holds, and whatever is
  sent to that session behind one, is held by the page: a bubble that says *Waiting for NAME to wake* (state `held`; a held message is never matched
  against the transcript), sent once the server has typed what it holds, one at a time, each leaving `held` for `sending` before its first request.
  A woken pane draws its input box some seconds after its registry file appears, and the server answers a send to a pane with no input box with a 409
  that carries `noInputBox: true` (nothing was typed); a page-held message is asked again every 2 s for a minute on that answer alone, and
  fails after that, worded by its `why` code. Every other refusal is the bubble's red line as for any message, with Retry and Edit. A refused or
  stuck wake, or four minutes without one, shows the reason in the band (with *Try again*) and, on a page-held message, in its bubble (*Not sent
  yet: NAME did not wake. The message is kept. Press Try again.*); the message stays held, *Try again* asks for the wake again and the message goes in once it
  is back, *Edit* puts it back in the composer and nothing is sent. Where a message lives while it waits: the server's outbox, or for a page-held one
  the page (`state.pending`) and `localStorage` `salaweb.held` (`{name: {op, msgs: [{text, at, images}]}}`, text and the names of what was uploaded;
  a pasted image's thumbnail is not kept and shows as a file chip), written when a message is held and removed when its request is answered, dropped
  or edited back. The same key keeps the wake's operation id, with `msgs` empty when only the server holds a message. A reload reads it before the
  chat is drawn, brings the page's bubbles back and follows the queued wake instead of asking for another. A page-held message whose request was in
  flight at the moment of a reload is held again on the next load; the server's duplicate window (`DUP_WINDOW`, 20 s) refuses a second paste of the
  same text to the same pane, and the page drops its copy on that answer.
- **`GET /api/sleeping/<name>/transcript`**: the same JSON and the same `?n`, `?before`, `?around` and `?after` as `GET /api/s/<pid>/transcript`
  (`session` carries `sleeping` and pid 0), for a name `read_sleeping_sessions` lists: the file is `transcript.transcript_path(<projects dir>,
  <the pane map's directory>, <the marker's conversation id>)` (the directory's project folder, else any project folder holding that id; a name
  that is not a conversation id never reaches a path). Read-only; sala is not run. 404 for a name that is not asleep (no marker, a marker with no
  pane-map row, a live name, a name that is no session name); 200 with `messages: []` and `path: null` when the file is not found. The page reads the
  newest messages once and older ones as the chat is scrolled up, as for a live session; there is no stream, a sleeper writes nothing.
- **`POST /api/wake`** `{"name", "how"?}` (`application/json`): for a name that is asleep now, runs `sala op wake --only NAME --from sala-web --words
  "<owner>, via the sala web page: <what> NAME, <time>"`, the owner's own act (the queue's words door; the reason door is for a Claude session).
  `how`: `"send"` (*sent a message to the sleeping session*), `"button"` (*pressed Wake on the sleeping session*), anything else or none (*opened the
  sleeping session*, the page's first way). 202 `{ok, op, name}` when queued; 200 `{ok, code: "awake"}` when the name is not asleep (nothing is queued
  and sala is not run); 409 with sala's words when the queue refuses; 502 when sala cannot be run or answers with no `queued op` line; 400 for a body
  with no valid name.
- Nothing here puts a session to sleep. The idle tick that does is a later stage; today `sala sleep` is the only way.

### The sidebar

The page has one sidebar: the page's own `#sidebar`, drawn always, with Advanced off or on (Advanced gates entries inside it, not the sidebar). From the top:
a fixed 44 px row with the fold button (`#v3-side-fold`, at x 8 to 52, open or folded) and, only when the sidebar is open, the wordmark (`#v3-wordmark`, a link
to the chat session's own view, whichever session is open; a phone's drawer closes behind it) that shows only the signed-in account's display name (below), or
"salamander" when nobody is signed in; the menu, top to bottom: the search box (a bordered field as wide as the entries, directly under the head; its edge
reads at 3:1 and its placeholder at 4.5:1 in both schemes; folded, its icon at the same y), Chat directly under it, the **Board** group, then the **Sessions** group, at the same x and y open or folded (the icons at x 20 to 40, the
entries 44 px high), a thin rule between the blocks; and the foot
(`#v3-side-foot`): the version line and, last, the account row (`#v3-acc-row`, a letter in a circle and the display name), whose one popup
holds what the ⋯ menu used to hold: Account (when signed in), Theme, Language, Notifications and the Advanced switch. Folded to its icon rail, the sidebar draws the
account avatar alone at the bottom (a 44 px button at the icons' x); a press opens the same popup to the right of the rail, and the rail shows no version. The bar's ⋯ button stays only for what belongs to the open session (its facts and the Chat / Terminal switch, both Advanced only), so it is
not drawn with Advanced off. The strip (Your move, On it) stays in the top bar on a wide screen, which is 45 px high on the chat.

**A phone has no top strip (up to 760 px).** The bar has no height, and its controls float over the screen, 8 px under the safe area's edge and 8 px in from the sides (plus the side insets): the round menu button (the drawer) at the top left, the session's pill at the top centre (an avatar, the session's picture or else a circle with the name's first letter on a colour taken from a hash of the session's own id, and the name; a press opens the ⋯ menu where that button is drawn, with Advanced on), the call button (the Android app only) and the ⋯ button (Advanced) at the top right. Each is 44 x 44 px (the pill 44 high). Nothing is hidden under them at rest: every pane pads its own top by 52 px (the chat 36, with its own 16), and what is scrolled past goes under the controls. A list the drawer opens (Your move, On it) is a card under them. The rules are the last block of `v3-rail.css` (the last block).

Inside the sala Android app the foot adds one row under the version line (both above the account row), `app 0.5.2` (`#v3-app-version`). The app ends the WebView's user agent in
` salaapp/<versionName>`, and `v3.js` reads that token (digits, letters and `. - +` only) and draws it as text. In an ordinary browser there is no token and
no row.

**The app's update row** (`#v3-app-update`, above the version rows). An app that has an update flow gives the page `window.SalaAppBridge` with three
synchronous methods that return strings: `state()` (JSON: `version`, `code`, `update` one of `none`, `checking`, `available`, `downloading`, `verifying`,
`permission`, `installing`, `failed`; `latest`; `percent` 0 to 100 or -1; `text`, the app's own Korean status line; `action`, the Korean label of the one button
that makes sense now, empty when there is none), `check()` (starts an update check) and `install()` (the primary action of the state: start the download or
install, ask for the install permission, retry). The row is drawn only when the bridge exists and `update` is not `none`: with no bridge (a browser, or an
app that sends the `salaapp/` token but has no bridge) nothing is drawn and nothing is read. It shows `text` (a Korean default per state when the app sent none; "new version
0.5.4 is available" for `available`) and, when `action` is not empty, a button with that label; the button calls `install()` and reads `state()` again. When the
sidebar opens (a phone's drawer, or the wide sidebar unfolded) the page calls `check()` once and reads `state()`; while `update` is `checking`,
`downloading`, `verifying`, `permission` or `installing` it reads `state()` about every second, and it stops when the update settles or the sidebar closes.
An answer that is not JSON, or names an unknown state, draws no row. The row and its button are 44 px high, and the orange accent (`--accent`, 4.5:1 or better
in both themes) shows while an update is available. The row carries no explanation: the app's text is the whole message.

**The two groups** (`static/v3-rail.js`). Search and Chat come first (`#v3-sec-search`, the folded rail's `#v3-nav-search`, and `#v3-screens-top`). *Sessions* (`#v3-screens`) is this app's other views, under the Board group: Overview, Jobs, Runners, Machines, Usage. *Runners* opens the board's CI runners page in the shell's frame, at the page's own address (`/runners` where the board is on the root, [*Addresses*](addresses.md)), and on it the entry and the title bar say Runners, not Board; it is drawn only when the board answers this viewer's `HEAD` of the page's data (`/runners.json`), which it does for its admin alone, so the board's own rule decides who sees it. Machines is
Advanced's (`static/v3-advanced.js` takes it out of the page with it off); Jobs and Usage are the owner's, with Advanced off or on. For an account that is not the owner's (`data-owner="0"`) the page never makes the Jobs, Machines and Usage rows at all. *Board* (`#v3-board-group`) is the board
the page links to (`SALA_BOARD_URL`): Open items, Closed, Projects, Canvas and, with Advanced on, Audits. Open items is one link (the board's `/open` page) with the number of items on the owner's move and a red dot while there is one, read from the board's signed-in count feed (`/open-counts.json`) (`static/board-open-count.js`, which holds every address of the group; no number and no dot when the feed does not answer, never a zero); Closed
is a link to the board's `/closed`; Projects and Canvas are links to the board's projects and canvas list: `/projects?board=<name>` and `/canvas?board=<name>` where the count feed names the board server's own board (a server that offers boards by name sends the bare `/projects` or `/canvas` home), else `/projects` or `/canvas` once a `HEAD` of it answers with that page. Until one of the two is known, the row is a greyed span marked `aria-disabled` (no link, no tab stop, no hover, a click does nothing). Audits is a link to the board's `/audits`, drawn with Advanced on and only when `<board>/audit/status` answers this viewer's `HEAD` (the board's admin). The page asks the board for that count feed (30 s cache), the `HEAD` of the audit status and, with no board name in the feed, of `/projects` and `/canvas`. With no board address configured
the Board group is not drawn, and with it the two groups' small headings are not either (the menu is the one Sessions list). A count shows only where this page already
has the number: Open items carries the feed's `mine`, Overview none (the owner does not see the session list), Jobs and Machines a hidden badge that `v3-rail.js` puts no number in; the other
rows have none. Folded to the icon rail, each row keeps its name as `aria-label` (no native `title`); that name shows beside the icon, the fold button and the account avatar included, on hover and on keyboard focus (`static/rail-tip.js`, the terminal page's rail too); a click on an icon always follows the link, as it does on the open rail. A phone's drawer holds both groups (the bottom tab bar
keeps its Chat and Overview tabs), and the search box and the groups scroll inside the drawer, so the foot stays in reach on a short window.

The sidebar lists no session: the list of them is the Overview's Agents tab (Advanced). While a chat session is set, the Chat entry carries one number,
with Advanced on or off and whatever view is open: the answers of every row of *Answer in preparation* (a topic's row holds several) plus the unread replies
no row stands for ("9+" above nine, nothing at zero; the folded rail draws none). The phone's Chat tab shows the same number; a press on the sidebar's
number opens the chat at that list.

**The display name.** The header shows the account's display name, kept per signed-in address in the machine's `prefs.json` (`displayNames`, never given by
`GET /api/prefs` and refused by `PUT /api/prefs`). Unset it is the part of the address before the @. It is set in the menu's Account row (*Display name*, a small
inline edit: Enter or Save keeps it, Escape cancels, empty goes back to the default; at most 40 characters) and through `PUT /api/account/name` with
`{"name": "..."}` (the address is the one of the request's own sign-in cookie), and it is read as `name` in `GET /api/account`.

On a wide window the sidebar is docked: 260 px open, or 60 px folded to an icon rail (both groups as icons with their names as labels, and a search button
12 px under them, where the field's magnifier is). With no saved choice it is open from 1100 px and folded below. The fold button (`aria-expanded`, `aria-controls="sidebar"`) saves
the choice in this browser (`localStorage` key `sala-v3-side`, `open` or `folded`; the rest of the preferences are the server's, this one is a per-device
layout choice) and it is there after a reload; the icon rail's search button and Ctrl+K open it for the page without saving. At 800 px with the sidebar
open the thread keeps at least 540 px. On a phone (up to 760 px) the sidebar is the drawer the bar's ☰ button opens. The drawer has the same top row: its fold button sits where that ☰ button does (x 8 to 52, y 0 to 44), so the spot
that opens it also closes it (there is no close X). Escape, a tap outside it, an entry or Back close it too, and the saved fold does not touch it. Every target is 44 px, a keyboard focus is drawn, and the colours are set for both schemes
(`tests/test_v3_sidebar_ui.py`, `tests/test_v3_sidebar_one_spot_ui.py`, `tests/test_display_name.py`, `tests/test_v3_rail_ui.py`, `tests/test_v3_menu_ui.py`).


The full-size terminal page (`/terminal`) has no sidebar of its own, so it carries the same icon rail as fixed links at its left (`#term-rail` in `static/terminal.html`, 48 px: Search, Chat, Overview, Jobs, Machines, Usage; a press follows the link), and its frame starts right of it (`tests/test_terminal_rail_ui.py`). The board's own pages are served by the board and carry the sidebar only when the board draws it (the one-shell stage).

**Figures with no source on this server.** With `SALA_USAGE_LIMITS_PEERS` set (a page server with no sign-in) the limit cards show what those
machines last read (`/api/quota` in [*API*](../api.md)). Such a figure stays until its window resets, never `stale`, and the card's last line
says when it was read; past its reset the week reads `unknown` until a new reading and the five hour row goes; a figure over
an hour old carries its age in the phone's chip strip and is left out of the Usage analysis tab's lane card; a lane with no reading at all says `No reading since the move to this server` in
one line. While `SALA_VIEWS_MOVING` holds `spend`, the API card, the two AWS lanes' cards and the temporary Bedrock key card each speak for
themselves: the lane's name and its last saved month with that figure's time, else one line (`Not measured on this server` for an AWS lane,
`No reading since the move to this server` for the other two). An AWS month of $0 was counted from no session and is no figure.
