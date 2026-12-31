## Board items

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_board_items.py`, `test_board_items_ui.py`, `test_boards_feed.py`

The page reads each live session's open stackshot items for one thing: the **New session** form's board item picker, which lists
the open items of the running sessions (`sdItemRows` in `app.js`, one row per item, newest number first, with the owning session in
brackets); any other id can be typed. The page reads them while the New session page is open (when it opens, every 60 seconds and on return to it), not at its start. There is no item count, button or sheet in the session header, the Overview or the sidebar
rows (the sidebar rows show the unread reply count instead, *The unread reply count*); they were removed.
`tests/test_board_items_ui.py` holds that the markup, the page's script and the stylesheets carry none of them, and that the
picker still gets its items.

**Where the data comes from.** `GET /api/board-items` reads stackshot's client API (`GET <server>/client/items?key=<session
name>`, `Authorization: Bearer <token>`, the same read stackshot's `client.py` makes, from `$SALA_STACKSHOT_DIR`, `~/stackshot` unset) once per live session,
at most 4 at a time, through the same serve-stale-while-revalidating cache as `api/quota` and `api/credit`: the page
is answered at once from the last good answer (`pending` with none yet, `refreshing` while a round runs, `partial`
when one session's read failed and its last answer is kept), and the answer is kept
in `state_dir/board-items.json` (ids, subjects, needs and the public link only; never the token or the server
address). The token and the server address are read from stackshot's own files (`$XDG_CONFIG_HOME/stackshot/client.token`
and `client.url`, 0600; `STACKSHOT_URL` in the environment wins over the file, as for the client), and the item's page
is `SALA_WEB_STACKSHOT_WEB` + `/items/<n>` (`client.url` is the loopback address, which a phone cannot open): `<board name>#N`
(`ops#9023`, or the older `board#N`; the page is the same) → `/items/N`, a temporary id as its dashed form, an older `sN` as it is. A missing file, a 401 and an
unreachable server each give a plain `error` ("No stackshot token on this machine.", "stackshot refused this machine's
token (HTTP 401)", "stackshot unreachable (…)"); the page then keeps the items it has.

**How often the board is asked.** A round starts no sooner than one period after the last one ended, after a failed round too.
The period is `SALA_WEB_BOARD_ITEMS_PERIOD` seconds (environment, else sala's config file; 300 when unset, not a number or
under 60; read at start). One round runs at a time, English and Korean alike. A read waits 240 s for its answer, and one
given up unanswered (a timeout, a 504 or a 524) keeps its place among the 4 until 240 s after it was sent, so the server is
not handed another while it is likely still working. One read takes one session: the client API has no read for several.

`board.py` passes through each row's `state` (a short string) and `list` (only when it is `your-move`, `agents` or `waiting`), its
`mover` (`session` | `owner` | `outside`, `who`, and `via` when it waits after another item), the kind of `wait` (`after`, `failed`,
`hold`, `wake`, `recycle`, `due`, `check`, `needs`, `end`, `idle`), `expected_by` (epoch seconds, kept only when positive) and
`overdue`; an absent or malformed field is left out. An item in state `doing` is sent with `wait` `doing`, `expected_by` `null` and
`overdue` `false`, so `board.py` leaves out the kind and the date. No page reads these fields now (the picker uses the id and the
subject); the route keeps sending them as stackshot's interface describes (`docs/stackshot-contracts.md`).

The page polls `api/board-items` once a minute while it is visible (and once on coming back after 5 s hidden; while its
stream is up it asks only when the stream says the answer changed, *The chat session*), with a few quick follow-ups while a first
answer is still `pending`. Nothing waits for it: the first paint does not, and the picker says
"No open board items of the running sessions are known yet" until the first answer lands. Sessions' names are taken from
the live registry, so a retired pane stops being asked on the next round.



**More than one board.** With a boards file (below), the feeds read every board of it as well as this machine's own: `GET /api/board-items` and the Your move list (`yourmove.py`) ask each board with its own token and address (`token_file`, and `url` or `url_file`, of its table, the same reader as an item reference: `board.board_target`), one failing without the others. Each item then carries its `board` and an id that names it (`<board>#<n>`, never a bare number or letter id), and linked under that board's own `web` address. The answer adds `boards`, one `{name, reached, reason?}` per board, and a board that does not answer is `reached: false` with the class of why: `no answer` (refused connection, timeout, an unusable answer), `refused sign-in` (401 or 403) or `no token file` (missing, unreadable or empty); its last items stay in the list under that status, and the chat strip says "<board>: not reached (<reason>)" (`notReached` in `GET /api/chat`) so a board is never left out unsaid. A round where every board fails is still an answer that says so. With no boards file nothing changes: no `board` key, no `boards`, ids as the board sends them. No token or address is in an answer, a file or a log line.

**Items of another board.** An item named `<board>#<n>` or `<board>#s<n>` is read and linked on its own board when the boards file lists it (`SALA_WEB_BOARDS`, else `$XDG_CONFIG_HOME/stackshot/boards.toml`); with no such file only this machine's board is known:

```toml
[boards.harbor]
url = "http://127.0.0.1:8081"            # or url_file = "<path to a file holding the address>"
token_file = "~/.config/example/harbor.token"
web = "https://harbor.example.test"      # where the item's page is linked: <web>/items/<id>
letters = ["s"]                          # bare letter ids (`s7`) that belong to this board
```
