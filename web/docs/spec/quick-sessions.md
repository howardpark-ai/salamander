## Quick sessions

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_side_sessions.py`

A **quick session** (the page's name for it, since inside sala and in the
API it stays `side`, `fork_of`, `item`, `agents`; sala's `docs/side-sessions.md`) is a short-lived session started
in one step to talk something over: a **fork** of a running session's conversation, or a **fresh** session about a board item,
scoped to the item's project page. It is on no page's agents map, has no role, and retires only on the owner's word, after it ran
`sala side done` (the write-up gate; sala's `retire` refuses it until then). The web UI only starts it, through the same queue as
the New session form: `POST /api/spawn` with `{"side": true, "fork_of": "<agent>"}` (with an optional `"item"`) or `{"side": true, "project": "<key>", "item":
"<id>", "agents"?: "a,b"}`, a blank name meaning the one sala suggests (`sala spawn --suggest-name --side …`, also
`GET /api/spawn/suggest?side=1&fork_of=…|project=…`), which runs `sala op spawn NAME --side [--fork-of AGENT | --project KEY --item
ID] [--agents A,B] [--mandate FILE] --from sala-web --words …`. The words say what it is about: "the owner, via the sala web form: new side
conversation NAME (about board#N in projects/demo-docs), 14:05 Mon Jan 5th UTC". The shapes are checked in `spawn.py` as `lib/op.sh` checks
them (a fork takes no project and no agents; a start about a project needs its item; no role; a name with `-side-`).

It has a form of its own on the New session page, shown while the address is `/side?…` (the New session form otherwise). **A segmented
switch, New session | Quick session, sits at the very top of the page, the same on both forms** (the look of the scope
selector; there are no loose text links between the forms). The form has two independent, optional fields, each a picker with
a search box and the project list's look (a one-line summary with an arrow that opens a header row and a list):

- **Board item**: the open items of the running sessions (`api/board-items`), newest first, each with its subject and owner; an
  id can be typed instead (`<board name>#N` such as `ops#9023`, the older `board#N`, `sN`, or a temporary id). On its own it is a fresh session about the item: its project and
  owner are looked up (`GET /api/spawn/item?id=<id>` -> stackshot's client API `item-facts`, label `sala-web`; the store id is `gN`
  for `<board name>#N` and `board#N`, `lN` for a temporary id, `sN` as it is) and shown in fields below, the owner going into "Agents involved". A lookup that
  fails says so and leaves the project to be typed (the box offers the pages' keys).
- **Session to fork**: the running sessions. On its own it is a fork of that session (sala finds its current conversation and
  directory); beside an item, the item is what the fork is about (`--item`).

The backend takes one of the two at least (`--fork-of`, or `--project` with `--item`; the gate is unchanged): with neither, or an
item and no project, the form says what is missing in words and Start waits. A failed start shows the reason the server gave,
in the form, in a box of its own.

- **`/side?<id>`, the Discuss link of stackshot** (`https://sala.example.com/side?board%23N`): the id is everything after `side?`
  up to the first `&`, in any form the board shows (a `#` in it is written `%23`; a bare one is read too, and the page rewrites it;
  an optional `&project=<key>&agents=<a,b>` after the id fills those two). The form opens with the item chosen. The older link
  `/#side=<id>` still works.
- **`/side?from:<name>`**, a link to a fork: the form with that session chosen to fork. Start queues
  `--fork-of <name>`. No button in the session header (its fold is measured to the pixel): the **Fork** entry of a session row's ⋯
  menu in the sidebar is this link.

Start shows the queued operation and, once the session is in the list, a link to it, as the New session form does. Nothing is
logged; a refusal is text. Like the New session form, the name field is emptied when the started session shows in the list (or the start reads Ready), if it
still holds that name; the result line and the Open link stay, so the check cannot call the session just started a clash. A blank
name is valid here (sala suggests one), so Start stays available. Until then, and for a start that fails or ends without the
session, the typed name stays (`sdOwnSeen`).

