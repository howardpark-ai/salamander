# The harness catalog file

The Harness page of sala-web (`/harness`, `web/docs/spec/harness.md` *Harness*) lists the rules sessions must follow and the harness that enforces each.
The page draws one JSON file and nothing else. Another program writes the file; sala-web only reads it, on each request.

## Where

`$SALA_HARNESS_CATALOG` (or a line `SALA_HARNESS_CATALOG=...` in sala's config file); when unset,
`~/.local/share/sala/harness-catalog.json`. A missing, unreadable, too big (over 2 MB) or malformed file gives the page an empty
state with the path, and `GET /api/harness` answers `{"ok": false, "reason": ...}` with status 200.

## Format

```json
{
  "generated_at": "2026-11-30T17:30:00+09:00",
  "rows": [
    {
      "harness": "reply-check.py",
      "rule": "Answer in the language the owner wrote in.",
      "kind": "hook",
      "is_code": true,
      "lead": "infra-lead",
      "where": "scripts/ (Stop, PreToolUse, UserPromptSubmit)",
      "strength": "block",
      "last_fired": "2026-11-29T21:39:39+09:00",
      "misfire_count": 2,
      "owner": "rules-team",
      "enforced_by": ["hook-reply-check"],
      "link_evidence": {"hook-reply-check": "named: reply-check.py"},
      "virtues": {"strength": "stops the step", "token": "0", "speed": "~20 ms per turn", "compute": "0",
                  "availability": "every session", "coherence": "agrees"}
    }
  ]
}
```

| key | meaning |
|---|---|
| `generated_at` | ISO-8601 time the file was made, with an explicit offset (KST at present, such as `+09:00`; a `Z` form is read too); the page shows it in KST as `Mon Nov 30th 19:59`, and a value that does not parse as written |
| `harness` | a `file:line` or a job name (required) |
| `rule` | what it enforces, one line (required) |
| `rule_ko` | a Korean summary line of the rule, on `rulebook` rows; a string or `null`, and code rows may leave the key out. The page shows it as the row's main line with the English `rule` under it, smaller; `null` or absent: the English rule alone |
| `kind` | `mod`, `hook`, `tool`, `server-check`, `job`, `skill` or `rulebook`; any other word is shown as written, the row is never dropped |
| `is_code` | `true` when code enforces the rule (the *Mechanisms* chip), `false` otherwise (the *Rules* chip); absent, the row is in neither chip |
| `lead` | the lead session of the project that holds it; `null` or absent: the page shows a dash and never infers one |
| `where` | where it lives |
| `strength` | `block`, `notify`, `report` or `text-only`; another value is shown as given. `text-only` is the *Rules with no code* chip and the *text only* strength chip, whatever `is_code` says |
| `last_fired` | ISO-8601 time the harness last fired, shown as written; `null` or absent: nothing is shown |
| `misfire_count` | a whole number, how many firings were wrong; `0` is shown (it is a count); `null`, absent or not a whole number: nothing is shown |
| `owner` | who keeps it; `null` or absent: nothing is shown |
| `enforced_by` | a list of ids of the harnesses that enforce the rule (up to 50); absent: nothing is shown |
| `link_evidence` | an object, id to a short text saying why that id is thought to enforce the rule (up to 50 entries); absent: nothing is shown |
| `virtues` | short values: `strength`, `token`, `speed`, `compute`, `availability`, `coherence` (the harnesses agree with one another). A number is kept as its text; a missing object or key shows blank |

The loader ignores keys it does not know, in the file and in a row. The five keys from `last_fired` to `link_evidence` are optional and appear only in the row's *Details*, after the virtues, each only when it holds a value.
A row without a `harness` or without a `rule` is dropped and counted;
the response carries `skipped`, the page says "n rows skipped". Values are cut at 600 characters.

## The response of `GET /api/harness`

`{"ok": bool, "path": str, "generated_at": str | null, "rows": [...], "skipped": int, "reason"?: str}`; each row has the keys above, with
`lead`, `last_fired`, `misfire_count` and `owner` null when none is given, `is_code` null when absent, `enforced_by` an empty list and `link_evidence` an empty object when absent, and `virtues` always holding the six keys (blank when missing). The endpoint
reads the file only: it writes nothing and caches nothing.

`web/tests/fixtures/harness-catalog-sample.json` is a sample in this format; `web/tests/test_harness.py` and `web/tests/test_harness_ui.py` use it.
