## Pull to refresh

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_pull_refresh_ui.py`

On a touch screen, a drag down from the top of a view reads its data again (`static/v3-pull.js`). It is one behavior of the page's frame: every view with
the phone's bottom bar has it, except the chat's thread and the terminal, and so has the sidebar's list (the phone's drawer), in a browser and in the installed
app alike: the shell's document never scrolls, so neither has a pull of its own there. The app itself is never loaded again.

It follows the platform's way: a round indicator comes down at half the finger's distance, a release past 80 px of it refreshes, a release before that does
nothing. Only a drag that is downward from its first move, with every box under the finger at its top, is taken. A drag that starts lower, a sideways drag, a
tap and a drag that starts in a field stay the browser's.

| Where | A pull reads again |
| --- | --- |
| Overview, Agents tab and a lane's page | the sessions table, the lane, quota and spend cards, the lane's record |
| Overview, Machines tab | the machines |
| Overview, Usage analysis tab | as its Reload: a fresh count, for the view on screen |
| Jobs and a job's page | the jobs and the runs shown |
| Search results | the search shown, run again |
| Harness | the rules |
| New session and Quick session | the lanes, models and projects offered; what was typed and picked stays |
| Board | see below |
| Sidebar | the session list, the open and unread counts, the marks and the version rows; the drawer stays open |
| The chat's two lists | what waits on the owner and what is on it |

- **Board**: a page drawn without a frame (the fragment) is fetched again in place; a framed board page is reloaded. A page that holds something typed or picked
  and not sent, or has an item's sheet open, is left as it is, and the indicator shows a lock. A failed fetch leaves the page on screen. The board is framed only
  when it is served from the app's own origin; otherwise its links leave the app and the browser's own pull applies.
- **Chat and a session's thread**: a drag down there scrolls to older messages, which load by themselves.
- **Terminal tab**: the terminal is a frame of its own and keeps the drag for its scrollback.

A new pane of the main column needs a row in `PANES` (`v3-pull.js`); `web/tests/test_pull_refresh_ui.py` fails without one.
