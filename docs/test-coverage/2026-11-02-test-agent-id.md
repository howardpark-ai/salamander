### The agent order kept on the agent, not on its name: `web/tests/test_agent_id.py` new, 5; `test_session_order.py` 7 → 14 (Mon Nov 2nd 2026)

The sidebar's saved agent order was keyed on the session name, which changes (`sala rename`, a conversation's title), so a renamed agent dropped to the end of its
project. It is keyed on the registry's permanent id now. `test_agent_id.py` (5): the id found through the conversation, the name or the tmux session, a row given to
one session only, the conversation beating a crossed name, and the registry file read (live rows only, a bad file gives none). `test_session_order.py` (+4, and the
7 now save ids): a recycle (new pids, panes and conversation ids, part of the fleet gone for a moment) keeps the order, a rename keeps the place and a new agent goes
last, an agent with no registry row is kept by its name, and an order saved by names is read (a renamed agent's old name through its aliases) and rewritten once as ids. A list is saved from the server's current list, never the page's copy:
a page that holds only defaults, or whose prefs failed to load, saves just the project it was dragged in and leaves the stored order of the others (and the other keys)
alone, and a page that cannot read the stored prefs saves nothing.
