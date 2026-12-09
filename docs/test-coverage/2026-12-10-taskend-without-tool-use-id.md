### A background agent's real end carries no tool-use-id (Thu Dec 10th 2026)

Display only (the in-progress panel). A row whose background agent had ended stayed "working" or "open" for good. An agent that stops while its own children still run sends two task notices with the same `<task-id>`. The first carries a `<tool-use-id>` and says the agent "is waiting on its own background work"; the reader drops it on purpose, since it is no end. The second is the real end (`completed`, "finished") and carries the `<task-id>` only, so it was dropped too and nothing recorded an end for the launch.

**What moved**

1. `web/src/sala_web/stripfacts.py`: the walk keeps a map of task id to launch id (`_Walk.tasks`, at most `TASKS_KEPT` = 512 pairs, the oldest dropped first). It is filled from any task notice that carries both tags (the waiting ones included) and from a launch's own tool result, which names `agentId: <task id>` beside the launch's `tool_use_id`. A notice with no `tool-use-id` takes the launch id its `task-id` maps to. A waiting notice still never counts as an end, and a notice whose task id is unknown is still dropped. The map lives in the walk, so a walk fed on in parts, as the cache does, keeps it.
2. Left as they were: `transcript.py` and `chatcausal.py` read no tool-use-id (the first folds a notice into a kept line, the second reads the ends the facts already hold), so the same drop is not in them.

**Tests** (`web/tests/test_strip_facts.py`, six added, all on made-up transcripts)

1. Waiting notice with both ids, then the real end with the task id only: exactly one end for the launch, at the second notice's time, status done; the row is deliver-now after the reply.
2. The same with no waiting notice: the launch result's `agentId` alone pairs the ids.
3. A notice of an unknown task with no tool-use-id stays dropped; the row stays open.
4. Two agents in one turn, only one ends through the id-less notice: one end, and the row stays working.
5. A waiting notice alone, with or without the tool-use-id, ends nothing.
6. The map survives a feed in two parts and is capped at `TASKS_KEPT`.

With the `stripfacts.py` change reverted and the tests kept, tests 1, 2, 4 and 6 fail; 3 and 5 pass on both sides (they pin what stays as it was).

**Not covered.** A task id that is reused for a second launch inside one walk takes the later launch (the map keeps the newest pair). A launch whose result lies before the read window, with its id-less notice inside it, finds no pair and is dropped as before.
