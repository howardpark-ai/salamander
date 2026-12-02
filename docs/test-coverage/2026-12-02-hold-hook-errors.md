### A stop hook summary with hook errors is not a pass: `web/tests/test_chat_thread.py` +3 tests (Wed Dec 2nd 2026)

The cause: a hook that crashed fills `hookErrors` in its `stop_hook_summary` line but may write no "Stop hook feedback:" line, so the held reply was let through. A summary whose `hookErrors` is a non-empty list now drops the held reply and logs `dropped by refusal (hook errors)`; missing, null or empty `hookErrors` still passes.

New: `test_a_summary_with_hook_errors_and_no_feedback_line_drops_the_held_reply` (also the log line), `test_a_summary_with_empty_hook_errors_passes`, `test_a_summary_with_hook_errors_missing_or_null_passes`. The existing refusal tests are unchanged.
