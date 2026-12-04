## Usage analysis

The fourth Overview tab (`/usage`, after Agents, Schedules and Machines) shows **what the Claude Code replies on this machine cost, at list prices**, by week, day, lane,
model, project, agent and folder. One data layer (`usage.py`, `GET /api/usage`) sits under three views, switched by the small control at the top of the tab: **Report** (the
default), **Explorer** and **Digest**. This release builds the data layer, the tab and all three views. The tab shows **dollars
only**: the server keeps the token counts on each row and the page never shows them. Other machines are not counted: the tab says so.

- **A week** runs from one weekly reset of the subscription lane to the next (the "This week" limit's `resetsAt`, read from the quota cache the lane cards use). Week 0 is the
  one running now, 1 and 2 are seven days back each. A reset that has passed is rolled forward by whole weeks; with no quota answer the last anchor `usage.py` saved is used, and with
  none the weeks are plain seven-day windows ending now (`resetKnown: false`, and the tab says so). Days are KST, always, whatever `SALA_TZ` says.
- **Report** is: the week picker with its range and "resets in…"; the total at list prices with how much of it was billed (everything except the flat-plan lanes) and the change against
  the same hours of the previous week; one card per lane (a flat-plan lane says *flat plan, not billed*, with the weekly limit used when the quota answer has it and is not stale (`quota.is_stale`); a per-use lane says
  *billed per use (estimate)*); **Group by** Day, Lane, Model, Project, Agent or Folder; a stacked chart by day; and a sortable table with share bars. **Every figure filters**:
  a tap on a lane card, a day, a name in the chart's key or a table row filters the total, the chart and the table to it, a chip shows each filter, a second tap clears it. On a phone
  the table keeps its name and cost columns and every control is a 44 px target; the page never scrolls sideways at 390 px.
- **Explorer** compares any two things side by side, down to a single reply. **Compare** picks the dimension (Week, Day, Lane, Model, Project, Agent or Folder); **A** and **B** pick the
  two values (by default the two costliest of the week; Day starts on the two latest days with replies, Week on this week and the one before; a *none* leaves a side empty). **Break down by**
  picks what the table lists (every dimension but the compared one and Week); a **Where** select per other dimension narrows both sides (each offers only what the other filters leave, and
  *Clear filters* removes them). A card per side shows its dollars at list prices, how much was billed, the replies and, for B, the change against A; a flat-plan lane says *not billed* wherever it
  is named. The table has one row per break-down value with A, B and the change (paired bars, sortable). **A tap on a row lists the replies behind it** (time in KST, model, lane, agent, dollars),
  newest first, for A or B (a switch picks the side), narrowed by the same filters, at most 200 with the number there are in all; a second tap closes it. Week choices ask the server for each week.
  It reads when it opens, on a change of what is compared, and on Reload, and nothing while another view is on screen; the words (not billed, the machine note, the price note) are the Report's.
  Code: `static/usage-explorer.js`, `static/usage-explorer.css`; it joins the tab through `usage.registerView` and shares `usage.kit`.
- **Digest** is the week in a few plain sentences, with the same week picker as Report (the week is one for both views). The sentences are **written by code, from the same rows**
  (`usage_digest.py`, a pure function over one week's answer of `/api/usage`; templates, no model call, no second transcript scan): the total at list prices with how much of it was billed (a
  flat-plan lane's dollars are *not billed*); the busiest day; the lane that took the largest share; the model; the project and the agent that took the most; how the week compares with the
  week before (the running week over the same hours of the week before, a closed week with the week before it, the oldest week says there is no earlier one); and how much of a flat-plan lane's
  weekly limit is used (the running week only, and only when the quota answer has it). Plain words, 1 to 7 sentences, dates like `Sat Nov 7th`, money like `$12.40`, days in KST. A week with no
  replies, a first week with nothing before it, a lane with only flat-plan spend and a model with no price each get a sentence that says so, never `NaN` or `undefined`. The same words
  in the same order for the same rows, whatever the order of the rows, so a scheduled job can call `usage_digest.digest(answer)` and deliver the report at the weekly reset. `GET /api/usage/digest?week=0|1|2`
  serves it (the page asks when the Digest is opened, on a change of week and on Reload).
- **Where the figures come from.** The count asks nothing of Anthropic or AWS (only the daily job asks Anthropic's read-only usage check, for each live lane whose reading is due): every assistant reply in a Claude Code transcript carries its token counts, which are multiplied by the model's
  list price. The count is `spend.py`'s, reused: **the one price table** (`spend.PRICES`, USD per million tokens, with `spend.PRICES_AS_OF` beside it: a marker, set by whoever checks the
  prices; the tab prints it as *As of …* under the table), the same model-name normalizer, the same rule that a reply is counted once (a streamed reply is several lines with one message
  id, a fork copies history: each id once, with the largest of each token field), the same reading of subagent transcripts (they belong to the session whose folder holds them) and the
  same lane records (`spend.Facts`). A model with no price is counted as $0 and listed under `unpriced`, never silently. Where `spend.py` reads only the sessions that are or were on an AWS
  lane, this reads **every transcript of the last three weeks**, under the default config directory and under each second login's (`sessions.LANE_DIRS`; a second login's `projects`
  folder that is a link to the first is read once, and its lane comes from the records).
- **Names.** *Lane* is the lane at the reply's time. *Agent* is the session's name in sala's registry (a rename counts under the current name), `(unnamed)` for a session it does not know.
  *Project* is the agent's name up to its project part: sessions are named `<scope>-<project>-…`, the scopes being this machine's (`scopes.py`), so `<scope>-<project>`; a name whose
  first part is no scope has its first part. *Folder* is the directory the session started in (the first `cwd` the transcript names), a worktree counted as its repository and the home
  directory written `~`.
- **Keeping it cheap.** Per transcript the scan cache holds the inode, size and mtime last seen, the offset after the last complete line, the first `cwd` and the replies of the window.
  A file whose size and mtime are as they were is not opened; one that grew is read from where it stopped; a replaced or shortened one is read again. The cache lives in memory and in
  `usage-scan.json` in the state directory (tens of MB on a busy machine; saved at the end of every count), and reaches an
  hour back of the oldest week so a reset moving a little never rebuilds it. A day's growth is read in seconds, so the count is not throttled.
- **When it counts.** The count is **a job of its own, once a day at 05:00 KST, plus the tab's Reload; opening the tab, the Explorer or the Digest never starts one.** The job is
  `contrib/sala-web-usage-count` (`python -m sala_web.usage_job` in the web environment; a timer made with `sala job add`, listed on the Schedules tab; no model call, nothing asked
  of AWS, and of Anthropic only the usage check of a live lane whose saved reading is due, the quota route's own refresh, so the digest keeps its weekly percent): it counts with the code Reload uses, saves `usage-answer.json`, `usage-replies.json` and `usage-scan.json` in the state directory, and exits 1 with one plain line on
  stderr when the count failed, leaving the last saved count in place. The app serves the last saved count at once (`swr.py` `peek`), however old, and reads the files again when the
  job has written newer ones, so a restart or a nightly count needs nothing from anyone. Each answer carries `generated`, and the tab says *counted 5 h ago* from it. `?fresh=1` (the
  tab's Reload) starts one more count in a thread and never blocks the server; a second Reload while one runs joins it, and the page asks again every 3 s (`pending` before there is
  any count, `refreshing` with an older one on screen) until it lands. **With no count made yet** the answer is `noCount: true` (not `pending`: nothing is running, so the page does
  not poll): the tab says *No count yet. The replies are counted once a day; Reload counts them now.*
- **Replies.** Beside the rows the count keeps, per reply, only its time, the key of its row and its dollars. Every count saves them (`usage-replies.json`, a few MB on a busy machine),
  so after a restart, or when the job has counted, `GET /api/usage/replies` reads that file on the first drill-down and counts nothing; with no such file yet (no count made, or only one
  from before the file existed) it answers `noCount: true`, and Reload makes one. `GET /api/usage/replies?week=<0|1|2>&limit=<n>&<dimension>=<value>…` filters by any of `day`, `lane`, `model`, `project`, `agent`, `folder`
  (repeat a name for alternatives) and returns the newest first, at most 200 (`cap`), with `total` and `usd` of all that matched. It reads no transcript of its own and carries no text.
- **What leaves a transcript** is names, counts and dollars: no prompt, reply, tool input or secret. The tab reads when it opens, on a change of week and on Reload, never by itself, and
  what it reads is the last saved count.

**API lane cards: four periods.** Each API lane card (metered/sdk, aws-platform, bedrock) lists *This week*, *Last week*, *This month to date* and *Last month* (the metered card keeps *Spent today* above them) (each label on the left, its amount right-aligned in one column flush to the card's right edge, in tabular digits, the same edge as the Ultra card's percent used) and one line, *Weeks start Wed 2:00 PM*, built from the real weekly reset (the ultra card's and the Usage tab's week, `usage.week_bounds`; with no reset known, Monday 00:00 KST). Metered/sdk: the Admin API cost report's billed days, fetched from the earlier of last month's first day and last week's first day (paged, still one fetch cycle), the hours of a week edge taken from their day by usage; the month is the `SALA_TZ` month. aws-platform and bedrock: `lane-hours.json` in the state directory, written by the daily usage-count job (`lanedays.py`: list prices of `spend.PRICES`, dollars per UTC hour and lane from the transcripts of that lane's sessions, deduplicated like the Usage count; the month is the KST month). A period the record does not reach back to (it reaches back only as far as the machine's oldest transcript, and no further than the month before last) is a dash, never $0.00, and so is a period the record has not reached yet (a week that began after the last job's hours, or a finished week or month whose last hours the last job did not yet count; a running week the record covers in part shows its lagging figure). The record is as old as the last job (daily, 05:00 KST), so *This week* and *Last week* of an AWS lane lag by up to a day; *This month to date* stays live from `api/spend`. *This week* is never behind the live month: it adds what the live month holds beyond the record's own sum for the month (`lanedays.since_the_count`, only while the record reaches back to the month's start), so a lane a session moved onto after the last job shows its dollars at once, not $0.00. `api/spend` lanes and `api/credit` carry `weekUsd`, `lastWeekUsd`, `lastMonthUsd`, `weekStart`, `weekStartKnown`.

Code: `usage.py`, `usage_job.py` with its script `contrib/sala-web-usage-count`, `lanedays.py`, `swr.py` (`peek`, `start`, `refresh_now`, `reload`), `GET /api/usage`, `GET /api/usage/replies`, `static/usage.js`, `static/usage.css`, the tab and panels in `static/index.html`, the tab routing in `static/app.js`; Explorer: `static/usage-explorer.js`, `static/usage-explorer.css`; the Digest: `usage_digest.py`, `GET /api/usage/digest`, `static/usage-digest.js`, `static/usage-digest.css`.
Tests: `tests/test_usage.py` (the data layer over fake transcripts in a temporary folder), `tests/test_usage_count.py` (when it counts: a visit never, Reload once, the job command, a restart), `tests/test_usage_ui.py` (headless Chromium at 1280 px and 390 px); `tests/test_usage_explorer.py` (the replies list and route), `tests/test_usage_explorer_ui.py` (Explorer in Chromium); `tests/test_usage_digest.py` (the sentences and the route), `tests/test_usage_digest_ui.py` (the Digest in a browser, both widths, both themes).

