### The computed strip reads a `created` fact and counts a quoting hand-over as work: `stripfacts.py`, `stripproject.py` (Wed Dec 9th 2026)

Behind `SALA_WEB_STRIP_SOURCE=facts` (default `stored`, unchanged). Nothing the owner sees changes: no panel state, limit or stored line is touched.

**What moved**

1. `stripfacts.py`: a new fact `created`, one per stackshot create call whose result announces the item. A create is found as a message is: the Portal's `portal_codemode_execute` with `stackshot_create` in its code, or a tool name ending `stackshot__create` / `Stackshot__create`. The result (a list of text blocks or a string, plain `created [name#N](...)` or the Portal's JSON `{"result": "created ..."}`) is matched at its start with a tolerant regex; the number comes from the result, the board from the call's `board:` argument (else the name in the result). A result that starts with `Refused` or `Error`, or never comes, records nothing. The fact is `{id, ts, turn, board, item}` with the call's time and turn. It is no launch, so it makes no row.
2. `stripproject.counts_as_work`: one rule for `project`, `digests` and `open_at`. A message that names a board item is still work when it quotes his message of the turn: after folding white space and lowercasing, the two share a run of at least 12 characters (Korean or English). A launch with `item` set stays no work. `stripfacts` does not set `item` on a launch: the text rule already covers a message, and an `item` would bypass the quote rule.

**Tests**

- `tests/test_strip_facts.py`: both board shapes, two creates in one turn, a tool-name create with a string result, refused and error results (also `Refused` inside the JSON wrapper), no result yet (then the result appended later, through the cache), a result of another call, the empty-facts shape with `created`.
- `tests/test_strip_project.py`: quoting or not, case and white space folded, the 11 and 12 character boundary (a whole 11 or 12 character message too), Korean at 11 and 12, only his message of the same turn counts (not another turn's, not a sala line), a launch with `item` set, and all three functions agreeing on every case.
