## The sidebar's header

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_sidebar_header.py`, `test_sidebar_fixed_head.py`, `test_owner_name.py`, `test_scopes_brand.py`

The sidebar's header is the app's icon (`static/icons/icon-192.png`, an `<img>` with `alt=""`
and a fixed 20 x 20 size, so nothing shifts while it loads) and the words **salamander** (or **salamander : <suffix>** when `SALA_BRAND_SUFFIX` is set; written into the page by the server so a reload shows no flash, and served by `api/config` as `brand` for `app.js` to repaint) on one line, in the
drawer on a phone and, on a wide screen, in the one fixed block at the top left. The manifest and the update banner still say "sala", and every tab title ends with it ([*The tab's title*](addresses.md)).

**The owner's name.** The page's own text that names the person running the machine (the New session form's "a session <name> talks
to" hint) and the `--words` the form queues ("<name>, via the sala web form: new ...") take the name from sala's `SALA_OWNER_NAME`
(`config.owner_name()`: the environment, else the config file as text, else `the owner`; one line of at most 40 characters). The hint is
filled into the served page (`{{owner}}`, escaped), like the title bar's name, so a reload shows no flash. Nothing in the script needs the name.

**The toggle and the header are one fixed block (as in Notion's and Claude desktop's):** on a
wide screen the sidebar's toggle button and the header (icon and "salamander", with the suffix when one is set) are `position: fixed` at the top
left, above the title bar and the sidebar, and sit at the same place, size and text whether the sidebar is closed, peeking
(hover) or pinned. There is one toggle (`#side-open`) and one header (`.side-head`, inside `#sidebar`); the older "sala" text was
only the header, nothing in the code draws it now. The block's row is kept free: the sidebar's `padding-top`
leaves it empty, and while the sidebar is not docked the title bar's `padding-left` (296 px, where a docked bar's content starts
too) keeps its content out from under the block and from under a peek. The header is transparent and lets the pointer through, so
it takes the sidebar's colour or the title bar's from what is under it, and only the toggle peeks and pins. Because a transformed
sidebar would carry its fixed header away with it, the sidebar closes by `left` (-280px to 0), not by a transform. The update banner
pushes the title bar down, so the block follows it (`--banner-h`, set by `app.js`). The peek is the pinned sidebar (same width, rows,
scroll and border) drawn over the page with a light shadow; a pinned one still docks beside the page and a peek may cover the title
bar. A phone keeps its drawer: the toggle in the title bar, the header with the close button at the drawer's top, none of it fixed.
The toggle's tooltip says "Show sidebar" (closed) or "Hide sidebar".
