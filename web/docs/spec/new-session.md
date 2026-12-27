## New session

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_new_session.py`, `test_new_session_projects.py`, `test_session_start_progress.py`, `test_spawn_follow.py`

**New session** is a page
of its own, not a pop-up, at `/new`. No menu has an entry for it: it is opened by its address (Advanced on, the
owner's accounts only), or from the switch on the Quick session form. It fills the main
area where the chat sits (the sidebar stays beside it, and its rows work), with the form that starts a project's session.
The page has its own link, so Back returns from it and a reload or a shared link opens it ([*Back*](back.md)). **It is one
centered column**, about
760 px wide at most and centered in the main area; a phone has the same column at full width with a 16 px gutter. The fields
run top to bottom: scope, project, role, name, mandate, the folded lane, model and effort, Create (with its pending text),
then what Create did (the steps) and the Open button. **The project box is six rows tall** (250 px of 40 px rows, its padding
and border) and scrolls inside itself however many projects the scope has; its lower right corner is a drag handle (CSS
`resize: vertical`, three rows at least, the screen at most; a hint beside the Project label says so on a desktop), and the
height it is dragged to is kept in the browser (`localStorage` `sala.ns.list-h`, whole pixels, written when the drag ends,
read on load; a stored value that is not a number or is under three rows is ignored, one over the screen is cut to it, and a
browser that refuses its storage keeps the default). On a desktop window the rows and fields are laid out so an ordinary
create (pick a scope, pick a project, type the name, Create) needs no scrolling at 1280 x 800; once Create has started, the
foot of the page (Create, the steps, the Open button) is pinned to the bottom edge, so the steps and the link are on the
screen while the fields above scroll under it (a new project's note adds two lines, which scrolls the fields a little before
Create; Create stays in view). A phone scrolls, and its foot is not pinned. A
project's title is shown whole beside its name, wrapped, never cut with an ellipsis or clamped. The form's state (what was
typed, the last result) stays while another view is up, so a create under way is not lost by looking at a session.
The page makes no session itself: a submit is one `sala op spawn` through sala's operation queue, the same path a
session's own `sala op` takes, so `sala-watch` runs it, posts to Slack and sala's rules hold (a name must be on the
project page, the lane must be able to launch, one live session per name). What the form holds:

- **Scope and project**: a scope first
  (the scopes stackshot lists, for example **work**, **home** and **lab**, as chips, and a last chip **all**), then one box. The box lists the scope's *listed*
  projects (stackshot's `GET /client/projects`; every row carries the page's `type`, and the form keeps only the rows whose
  `type` is `project`, the same field the sidebar's groups read: a note page, a sub-page or a page with another type or none
  is not offered, whatever agents or board items it has), each row the
  project's plain **name** and its title: the name is the one the sidebar shows, the page key
  without its folder (`projects/` and the like) and without its scope's prefix (`projects/work-docs` is `docs`,
  `projects/garden` is `garden`); the key is what is sent, and it is never shown (the title is left out when it only repeats the
  name). Typing filters the listed rows at once, here (the key, the name or the title holds the text,
  case-insensitive); once the typing settles stackshot is asked again with the text and sends the scope's *hidden* pages
  that match, which show below a divider, "existing pages, not listed" (`type: project` pages only, as above). A fourth chip, **all** (last), lists every scope's projects together in stackshot's order
  (by key), the hidden matches too; a small muted scope word stands beside a name only where two of the projects known
  share that name. A project of the *all* view is made ready in its own scope. The last row of a scope is
  **+ New project "<typed>"** (the name it would make beneath it: the slug is the typed text in lowercase letters, digits
  and dashes, and the page is `projects/<slug>`); it waits for a name
  to be typed, and gives way to a project that already has that key. Under *all* there is no such row (a project belongs to
  one scope), only the line "pick a scope to make a new project" when the typed text matches nothing. The last scope used,
  *all* included, is remembered; the default is unchanged (the last used, else the open session's, else the default scope). A project
  that stackshot marks retired (`retired: true`, or `status` archived or retired) is not listed. A line under the box
  says what Create will do. The box has a **header row** (Project | Description) over a narrow name column and a wide description
  column (narrower still on a phone). **Once a project is chosen the box folds to one line**, the project's name, its
  description and an arrow; the arrow opens the box again, and choosing another project folds it again, so on a phone the form
  below is in view. A scope switch unfolds it.
  Nothing else is asked of the owner: scope, project, the agent's role and name (and mandate), Create.
- **Role**: `session` (a session the owner works with; the default: sent as role `none`, no agent role: nothing is added to the project's agents map and stackshot is not asked, it starts in the home folder with the front rules, and its row carries the project and no role, so the sidebar, the unread count and the default search show it as they show a front agent) or `back` (a project's lead, a background agent that starts in the lead's folder). With `session` the *agent* step below is skipped and the name is never `-main`.
- **Name** (a random name such as -pink; the form never suggests -main): sala's suggestion (`sala spawn --suggest-name … --prefix <p>`, asked again when the project or the role changes).
  The prefix is the project's **real** one: its main agent's name without `-main` (`projects/harbor`, listed under lab, whose
  main agent is `harbor-main`, has the prefix `harbor`, not `lab-harbor`), else what its agents' names share, else stackshot's rule for a page's first agent
  (`<scope>-<slug>`, a slug that already starts with `<scope>-` is its own name). The name is `<prefix>-<random word>`
  (`lib/spawn.sh`'s word list), and sala never suggests one that is taken (a tmux session, a running claude, an agent on any
  project's map in stackshot's record). The page asks again when the answer is a name it knows to be taken (a running session, an
  agent of a project in the lists it holds) or a `-main` for a project that has agents, and picks a word itself if sala cannot be asked.
  "Create will add <name> to it" names the same name. It stays until the owner edits it; checked as the backend
  checks it (lowercase letters, digits and dashes, no dash at either end, 48 characters at most), the error inline, and a name of a
  running session is refused in the form. **The name field is emptied when the session shows in the list**, so the page never calls its own new session a clash
  (once the session is in the list, "running already" under its name would read as if something had gone wrong). The moment is
  the page seeing the created name in its sessions list or the start reading Ready, whichever comes first, and only while the field
  still holds that name (a different name typed meanwhile stays). The result line and the Open button stay as they are, and Create
  is off for want of a name. Before that moment the field keeps the typed name, because a queued start can still fail: a refused
  create, and a start that ends without the session, leave the name in place and Create usable for the retry. Nothing fills the
  field again by itself (reading the project list again skips the suggestion; picking a project, changing the role or typing in
  the box asks for one on purpose). Typing a name afterwards works as usual, the running-already warning for another running
  session's name included (`nsOwnSeen` in `app.js`).
- **Mandate**: a plain textarea, no key of it intercepted (Enter is a new line, Tab leaves the box; an IME's
  keys are its own). Optional for a session, required for a back one (nobody briefs a background agent). 20 KB.
- **Lane, model, effort** fold away under *Lane, model, effort*; the first choice of each is **use default (<value>)** with the
  value it resolves to (sala's default lane, `settings.json`'s model and effort; "use default" alone when one cannot be read; the model and effort are read from `~/.claude/settings.json`, so a lane with
  a config directory of its own, the subscription-2 lane, may follow another file and differ from the value shown), and
  none chosen sends nothing, so the session follows the defaults. The model is a selector (opus, sonnet, haiku, fable, and
  *other… (a model id)*, which opens a box for a pinned id such as `claude-opus-5-5`); effort and lane are selectors too. The lanes are the ones a session can be spawned on (`sessions.SPAWN_LANES`: subscription-1, subscription-2,
  api, bedrock, aws-platform; the sdk lane is not spawned; sala refuses a lane that cannot launch yet, e.g. aws-platform
  until its workspace id is set, and the form shows why); the efforts sala's list. A session's lane badge (`proc_lane`, the
  mirror of sala's) reads `CLAUDE_CODE_USE_BEDROCK=1` as bedrock and `CLAUDE_CODE_USE_ANTHROPIC_AWS=1` as aws-platform (Claude
  Platform on AWS, shown "aws-platform"), each in its own colour, ahead of the API key and the config directory.
  The older word `awsplatform` (salamander `lane --migrate` rewrites it) is still read
  here as `aws-platform` in sala's files written before (`lanes.log`, `lanes.tsv`, `lane-state.tsv`, `sessions.json`, the saved
  sightings in `spend-lanes.json`), in a saved link or view (`#lane=awsplatform`, the form of that time), in a spawn payload and in `GET /api/lanes/awsplatform`
  (which answers `"lane": "aws-platform"`); `lanestate.ALIASES`, `spend.canonical`, `spawn.LANE_RENAMED` and the page's `laneNorm`
  (`shared.js`) are the four places. A saved UI setting never embeds the lane name, so none is stranded (checked: `prefs.json` and the
  `localStorage` keys carry none; the saved last view may hold `#lane=awsplatform`, which `laneHashId` reads as the new name).

**Create** does the project's part first, in order, one step shown at a time with its state in words (*working*, *done*,
*failed*; a step that is not needed is not shown, and a retry after a failure goes on from the failed step: the page keeps
what it did, so a page already made is not made again). The button stays disabled from the first step to the last, so a
second tap sends nothing.

1. A **new project**: `POST /api/spawn/project` starts stackshot's `post project` (the project's page from the
   template, then its id, scope and the mark that lists it) as a job; the page asks `GET /api/spawn/project/job?id=` every two
   seconds for up to five and a half minutes, showing "Making the project page, which can take a few minutes (37 s)". It is a
   job, not one long request, because the knowledge base can be slow and the access proxy in front of this app cuts a response off after about 100 s;
   a phone that slept comes back to the same job. 409 (the page exists) says to pick it from the list; 502 (the knowledge base refused)
   says nothing else was recorded and to try again.
2. A **hidden** project: `POST /api/spawn/project-list` lists it again (stackshot's `post project-list`). A *listed* project
   with no agents at all still gets the same call (a harmless renewal of the form's mark, kept from the time stackshot let
   only the label that listed a project add its first agents; stackshot no longer requires it).
3. The **agent**: `POST /api/spawn/project-agent` adds it to the project (stackshot's `post project-agent`: the name, the
   role, `front` true or false, and the mandate's first line, 70 characters, or `front agent of <slug>` when there is none),
   unless the project lists the name already. Every call carries the one label `sala-web`, which the server sets and the page
   cannot. stackshot adds an agent to any listed project, one that has agents already included. It refuses (403) a retired or
   hidden project, and the page says so in words, with stackshot's text; it refuses (409) a name that is taken, by another
   project's agent or by a pending entry from another sender, and the page says to pick another name.
   The line the project's page still owes for the agent stays in stackshot's record (`page_owed`); the answer
   carries it (`pageOwed`, `pageYaml`), and the form tells the owner it is recorded, not to copy it anywhere.
4. The **session**: `POST /api/spawn`, below. If the queue answers *not listed* or *no page* straight after one of the steps
   above, sala has not read stackshot's record yet: the page asks again after 4, 4 and 6 s before it gives up in words.

The old *ADD-TO-PAGE* block and its Copy button are gone from the page; on exit 3 the queue prints a `REGISTER:` line and
stackshot's `post project-agent` command (the queue no longer asks anyone to edit the page's agents map), and the server
passes them on in `block`, but nothing shows it.

The spawn (`POST /api/spawn`, one in flight at a time, the button disabled meanwhile) runs, as an argv list and
never through a shell, `sala op spawn NAME --project <key> --role back|none [--mandate FILE] [--lane L]
[--model M] [--effort E] --from sala-web --words "the owner, via the sala web form: new <role> <name> in <project>,
<HH:MM Www Mon Dth> <zone label>"`. The mandate never goes on the command line: it is written to `state_dir/mandates/
<random>-<name>.md` (0600) and that path is the `--mandate`; the queue passes a readable file as it is and the
session reads it at its first prompt, after the operation has ended, so the file stays (pruned with the uploads
after 30 days); a refused spawn leaves no file. Every field is checked here against the shapes `lib/op.sh` checks,
so a bad one is a 400 and never reaches sala. What the queue answers is shown as it is, as text (never markup):

| sala exits | the page shows |
|---|---|
| 0, `queued op <id>` | *Queued*, then *Starting the session* once the marker says running (`GET /api/spawn/status`), then *Ready* with the Open button (primary style, focused) once its name is in the sessions list (or 30 s after the operation is done), asked every 3 s (every 10 s after five minutes) until the operation ends, not for a fixed time: a start can sit behind other operations in sala's one-at-a-time queue for minutes, and while it is queued the status line says what it waits behind ("Waiting behind 2 retires and 1 rename (running now: retire x)."). A 30-minute cap is the last resort and its words say the start is still queued or running, never that the session is missing; no text of the forms advises reloading the page (the form's state is lost on a reload, and the operation goes on anyway). The steps are a line with the current one named in words and `aria-current="step"`; the seconds so far and a fixed "usually 30 seconds to a minute" (longer when other operations were queued ahead); Start's button says "Starting…" and stays off until ready or failed; the operation id is small text last. A stuck or cancelled operation says in plain words that the session did not start and what to try, with its result line small below; at the cap, a line saying the result comes to Slack |
| 3, the name is not on the project page's agents map | *not queued*, "sala's check does not see <name> on the project yet. Create again in a minute." (asked again 4, 4 and 6 s first when a step above had just changed stackshot's record); no block, no Copy button. sala's own line on the keeper (one stackshot message) is not shown |
| 4, no such page | *not queued*, "sala does not see the page <key> yet. Create again in a minute." |
| 1 or 2, refused | *not queued* and the refusal's lines (stderr and the plan's ✗ lines) |

