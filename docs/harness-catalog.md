# The harness catalog file

The Harness page of sala-web (`/harness`, `web/README.md` *Harness*) lists the rules sessions must follow and the harness that enforces each.
The page draws one JSON file and nothing else. Another program writes the file; sala-web only reads it, on each request.

## Where

`$SALA_HARNESS_CATALOG` (or a line `SALA_HARNESS_CATALOG=...` in sala's config file); when unset,
`~/.local/share/sala/harness-catalog.json`. A missing, unreadable, too big (over 2 MB) or malformed file gives the page an empty
state with the path, and `GET /api/harness` answers `{"ok": false, "reason": ...}` with status 200.

## Format

```json
{
  "generated_at": "2026-11-30T08:30:00Z",
  "rows": [
    {
      "harness": "reply-check.py",
      "rule": "Answer in the language the owner wrote in.",
      "kind": "hook",
      "is_code": true,
      "lead": "infra-lead",
      "where": "scripts/ (Stop, PreToolUse, UserPromptSubmit)",
      "strength": "block",
      "virtues": {"strength": "stops the step", "token": "0", "speed": "~20 ms per turn", "compute": "0",
                  "availability": "every session", "coherence": "agrees"}
    }
  ]
}
```

| key | meaning |
|---|---|
| `generated_at` | ISO-8601 UTC time the file was made; shown as written |
| `harness` | a `file:line` or a job name (required) |
| `rule` | what it enforces, one line (required) |
| `kind` | `mod`, `hook`, `tool`, `server-check`, `job`, `skill` or `rulebook`; any other word is shown as written, the row is never dropped |
| `is_code` | `true` when code enforces the rule (the *Code* chip), `false` otherwise (the *Text* chip); absent, the row is in neither chip |
| `lead` | the lead session of the project that holds it; `null` or absent: the page shows a dash and never infers one |
| `where` | where it lives |
| `strength` | `block`, `notify`, `report` or `text-only`; another value is shown as given. `text-only` is the *Text only* chip, whatever `is_code` says |
| `virtues` | short values: `strength`, `token`, `speed`, `compute`, `availability`, `coherence` (the harnesses agree with one another). A number is kept as its text; a missing object or key shows blank |

The loader ignores keys it does not know, in the file and in a row. A row without a `harness` or without a `rule` is dropped and counted;
the response carries `skipped`, the page says "n rows skipped". Values are cut at 600 characters.

## The response of `GET /api/harness`

`{"ok": bool, "path": str, "generated_at": str | null, "rows": [...], "skipped": int, "reason"?: str}`; each row has the keys above, with
`lead` null when none is given, `is_code` null when absent and `virtues` always holding the six keys (blank when missing). The endpoint
reads the file only: it writes nothing and caches nothing.

`web/tests/fixtures/harness-catalog-sample.json` is a sample in this format; `web/tests/test_harness.py` and `web/tests/test_harness_ui.py` use it.
