### `web/tests/test_new_session_page.py`: new, 6 (the form as a page, Sat Oct 24th 2026)

The form is a full page, not a pop-up. It moved from a popover and a bottom
sheet to the page `/new` in the main area (`web/README.md`, *New session* and *Back*). What a wrong answer costs: a project
description cut short so two projects look alike before one is picked, an ordinary create that needs scrolling so Create or the
Open button is out of sight, a pop-up left behind in the code, a page that breaks the sidebar beside it. Headless Chromium,
`FakeStackshot` behind the app. A title of 120 characters is shown whole (computed `white-space`, `text-overflow`, no line clamp,
`scrollHeight <= clientHeight`, wrapped to more than one line inside its row) at 1280 and 390 px and under *all*; an ordinary
create (scope, project, name, Create, then the steps, *starting* and the Open button) at 1280 x 800 with 18 rows in the scope and
a long description, leave the form's and the document's `scrollHeight` within their `clientHeight` before Create, and Create, the
steps and the Open button inside the viewport at every stage after it (the foot is pinned to the bottom edge once the steps are
on the page, so the fields may scroll under it; a new project's two-line note makes them scroll a little before Create too), the
list scrolling inside its box; a phone has one column (the name under the
list) and the form scrolls, the document does not, with no sideways scroll; the sidebar stays usable (New session is marked, a
session row leaves the page, New session opens it again on `/new`); the source holds no `new-sheet`, `new-scrim`, `nsOpen`,
`nsClose` or `defineLayer("new")`, routes the `#new` view and keeps `placePopover` for the items sheet. Changed with it, in
`test_new_session.py`: the markup test (a link to `/new`, the `new-pane` section, the form), the button test (now the page at
phone and desktop widths, the composer gone, no sideways scroll at 320) and the Back test (renamed
`test_back_returns_from_the_page_and_the_link_opens_it_again`: an entry in push and replace mode, Forward, a reload on `/new`
opens the page, a phone through the drawer, an old `"new"` layer record read as none); `test_new_session_scope.py` reads the form
and pane geometry; `test_back_button.py` (the page is an entry, no layer) and `test_sidebar_hover.py` (the sidebar goes as usual
while the page is up, the page stays). Not checked: a real phone's keyboard, a real stackshot.
