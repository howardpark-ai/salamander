### `web/tests/test_timing_debug.py`: one test added (Mon Dec 7th 2026)

What was wrong: the temporary timing recorder read the page's performance marks by their place in the browser's list, remembering how many it had logged. The default page clears one of its own marks (`v3-names:pass`) on every pass, which removes entries from that list. After a clear, the remembered place pointed past marks not yet read, so marks such as `sessions:response` and `stream:reset` were in the browser but never reached the log. The recorder now remembers each logged mark by its name and start time (and how many share them), so a cleared mark neither hides a later one nor is logged twice.

What the new test covers: on the default page with the timing flag on, it makes two marks and waits for both in the log, clears the first, makes a third and checks that the third arrives, then makes a fourth. The log must hold the four marks once each, in order. On the old recorder the third mark is skipped, so the test fails there.

Not covered: the clearing that the page itself does on every pass. It has the same effect as the test's own clear and is not driven separately.
