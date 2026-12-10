### The sidebar's search box has room, and its session list is gone: `v3-rail.js`, `v3-menu.css` (Thu Dec 10th 2026)

The search box in the sidebar was narrower than the menu entries, had a faint edge and touched the row under it. That row began a second list of sessions, which repeated the Chat entry; the list of sessions is the Overview's Agents tab.

**What changed**

1. The search box is one bordered field as wide as the entries, with 12 px above and below.
2. The sidebar's session list is gone. The one thing only it showed, the chat session's count of unread replies, is on the Chat entry (Advanced).

**Tests**

- `web/tests/test_v3_rail_ui.py` (browser): no session link in the sidebar; the field's edges, icon and words line up with the entries, 12 px of room, edge at 3:1 and placeholder at 4.5:1, at 390 and 1280 px, light and dark, Advanced on and off, and in a short window; a focus ring; the unread count (its label, "9+", none at zero, none while the chat is open, folded or with Advanced off); the Overview's table opens another session.
- `web/tests/test_v3_rail.py` (node and text): the model's front agent and advanced look; neither the script nor `app.js` asks for a list.

**Removed with the list.** In `test_v3_rail_ui.py` the checks of the rows, the "Other sessions" group, its tooltip and the busy dot; in `test_v3_rail.py` the model's order of the other sessions and the `railSessions` line; in `test_hide_sleeping.py` the two checks that the open sleeping session stays in the sidebar (the rule itself is still run under node); in `test_v3_sidebar_ui.py` the folded rail's sessions button. The back button's tests (`helpers_back_button.py`) put their own session links in the sidebar.
