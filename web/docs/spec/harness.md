## Harness

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_harness.py`, `test_harness_ui.py`, `test_harness_words.py`

The **Harness** page (`/harness`, the sidebar entry between *Overview* and *Unread*) lists the rules sessions must follow and the
harness (a hook, a scheduled job, an audit, or only text) that enforces each. It writes nothing and holds no text of its own: it
draws the rows of one JSON file that another program generates (`harness.py`, `GET /api/harness`, `static/harness.js`,
`static/harness.css`). The file is read again on each request. The format is in [`docs/harness-catalog.md`](../../../docs/harness-catalog.md);
the sample in `tests/fixtures/harness-catalog-sample.json` follows it.

- **The data path** is `$SALA_HARNESS_CATALOG` (also a line `SALA_HARNESS_CATALOG=...` in sala's config file); when unset,
  `~/.local/share/sala/harness-catalog.json`. A missing or unreadable file gives the page an empty state ("No catalog
  file yet" and the path), never an error page.
- **The page** has a header line (*generated from sources*, the file's `generated_at`, the number of rows shown), the chips
  *All*, *Rules* (`is_code` false), *Mechanisms* (`is_code` true) and *Rules with no code* (`strength` `text-only`), the strength
  chips (*block*, *notify*, *report*, *text only*: one at a time, a second click clears it, and a row must match both chip rows; the
  count follows) and one card per row: harness, rule (a row with a Korean `rule_ko` line shows it as the main line and the English rule under it, smaller; without one, the English rule alone), kind, lead, where, strength. A lead the file does not give is a dash; the page never works one out. A row's
  *Details* button opens its virtues (strength, token, speed, compute, availability, coherence; a missing value is blank).
- **Tips open on a click only**: the *Meanings* box beside each chip row and each *Details* box open on a click or a tap and shut on a second click, a press
  elsewhere or Escape. Hover and focus alone never open them.

Tests: `tests/test_harness.py` (the loader and the endpoint), `tests/test_harness_ui.py` (a headless Chromium: the sidebar entry,
the chips, the click-only tips, the empty state, both palettes, a phone's width).

