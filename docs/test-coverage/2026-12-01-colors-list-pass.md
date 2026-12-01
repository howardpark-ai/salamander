### The color tool's saved list is read with sala's pass: `web/tests/test_formpass.py`, changed (Tue Dec 1st 2026)

Why: the board now accepts only sala's own pass on the colors routes, the read included. The list call went out with the machine token and was refused with a 403, so the color tool could not load its saved combinations. `colors.Calls.list` now passes `form=True` like `save` and `delete`.

Held: all three color calls (list, save, delete) go with the pass when one exists; when the server answers 401 or 403 to the pass, the list call is made again once with the machine token; every other call (projects, project, project-list, item-facts) still keeps the machine token. A stand-in server and a stand-in key script stand for the board, so nothing reaches the network.

Not held here: the real signing and the real server (`tests/stackshotkey.sh`).
