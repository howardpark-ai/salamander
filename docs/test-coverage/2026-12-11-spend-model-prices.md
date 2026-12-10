### `web/tests/test_spend.py`: a list price for `claude-sonnet-5`, `claude-fable-5-2` and every pinned model (Fri Dec 11th 2026)

Neither model had a row in `spend.PRICES`, so their replies counted as $0 and the usage page listed them as unpriced.

- Each of the two is priced from its own row: a million tokens of every kind adds up to the published figures. Both cases fail without the rows.
- Every model id sala pins (the `SALA_LANE_*_MODEL` defaults in `lib/common.sh`, `SW_API_MODEL_PIN` in `lib/watch.sh`) has a row. The ids are read from those files, so a new pin without a price fails here. This one passes without the new rows.

Not covered: a model that only shows up in transcripts (an id typed for `--model`, or what the CLI resolves an alias to) is named nowhere in the repository.
