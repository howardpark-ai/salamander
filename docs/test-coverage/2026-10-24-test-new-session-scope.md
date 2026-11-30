### `web/tests/test_new_session_scope.py`: new, 13 (Sat Oct 24th 2026); 21 after the all chip and names only

Added (headless Chromium, `FakeStackshot`): the fourth chip *all* is last and lists every scope's projects in stackshot's
order, with no `+ New project` row; typing filters them by key, name or title and brings the hidden matches of every scope
below the divider (a note page disabled, not pickable); under *all* a quiet line "pick a scope to make a new project" shows
only when the typed text matches nothing (hidden matches count as matches), Enter with nothing shown picks and makes
nothing, and a concrete scope offers `+ New project` again; a hidden project picked under *all* is listed again with its
own scope (`work`, never `all`) and its agent name takes that scope; the last used scope may be *all* (the page loaded
afresh from `about:blank`, since a navigation to the same address does not reload it) and the default is unchanged (the open
session's scope, a remembered scope that is no chip ignored). Names only: rows and the `+ New project` row show
the sidebar's name (`sessions.project_title`: no `projects/` or `infra/`, no scope prefix; asserted equal to it for every
row, and the visible text of the box and of the line under it never holds a folder); the title is shown beside the name and
left out when it only repeats it; the box still finds a project by its key; under *all* the scope word stands beside a name
only where two known projects share it (a listed and a hidden twin included), not under a single scope. The widths test also
covers *all* with a long name and a twin at 320, 390 and 1280 px (every chip and tag inside the sheet, no sideways scroll).
`test_new_session.py` follows (the chip list and the row text). Not checked: a real phone, the real stackshot's `scope=all`
answer (the fake follows its documented shape).

The page half (headless Chromium, `FakeStackshot` behind the app). The scope switch and the listed rows of each scope;
typing filtering by key, name or title; with a query the hidden matches below the divider *existing pages, not listed*,
a `type: note` row disabled; `+ New project "<typed>"` always last, inert while the box is empty and gone when the key
exists; the name rule for a new project (`<scope>-<slug>-main`, `-helper`). Create: a new project made with the progress
list (*Make the project page*, *Add the agent*, *Start the session*) and the page waiting on the job without a second
send; a hidden project listed again, then agent, then spawn; a listed project whose agent is already listed skipping
`project-agent`; a listed project with no agent confirming it is listed; 409 *exists* (the page shows it under the
divider), 502 page store with a retry that resumes at the failed step, 403 for a name the project does not list (plain words),
a spawn that fails once because sala's record lags and succeeds on retry, stackshot down. The double-submit guard (two
`requestSubmit`s send one chain), phone (390 px bottom sheet) and desktop (1280 px popover) widths with no sideways
scroll, and a long refusal wrapped inside the sheet. Not checked: a proxy's request timeout (the job and the 2 s poll are the answer to it), a real phone, a CJK IME, a real `sala op spawn`.

`web/tests/fake_stackshot.py` is a test helper, not a test file.
