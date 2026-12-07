### The cost of a poll with the computed strip: `stripproject.py`, `stripsource.py`, `stripfacts.py` (Tue Dec 8th 2026)

Stage G4b-1b of the strip rebuild. With `SALA_WEB_STRIP_SOURCE=facts` a `GET /api/chat` cost far more than with the stored lines. The rows it draws are unchanged; what it costs is not. With the switch off (the default) nothing here runs.

**What was slow.** A proof run on a private instance (a made-up 322 MB transcript, about 843 messages with launched work in the last day) measured `GET /api/chat`:

| polls | off p50 / p95 | on p50 / p95 |
|---|---|---|
| transcript unchanged | 5.6 / 6.1 ms | 49.9 / 80.6 ms |
| a writer appends one line a second | 323 / 419 ms | 777 / 1502 ms |

The bar is on p95 at most 2 times off p95 (and under 250 ms) for unchanged polls, and at most 1.5 times off p95 while the writer runs. Profile (cProfile, a made-up 74 MB transcript with 843 launched messages, one day of them, on the test box):

1. `stripproject._cut` (NFC, white space fold and the grapheme loop, with `_joins` called per character) ran for every message, about 56 percent of `project`, though a message whose row is closed and past the Answered line, or aged away, is dropped and its text never drawn.
2. `project` itself ran on every poll, with nothing changed: the sorts and dicts over 843 messages, launches and ends.
3. A transcript that had grown was read again from its window: `chatturns._read_window` three times (2 MB, 8 MB, 24 MB, the cap), about 5 700 lines parsed, and `_walk` over them, on every poll while the file grew. The cached facts read itself costs well under a millisecond.
4. The drawn logs are read whole again when either changes (15 ms here, 843 lines; not changed in this stage).

**The fix. Row output is unchanged.**

1. `stripproject.project` builds a row's text (`_cut`) only for a row that is kept. `_row` returns the row without its text; `project` cuts the text after it, and a row whose text is empty after the cut is dropped as before.
2. `stripsource.rows` keeps a memo in the caller's cache dict, at most `MEMO_ENTRIES` (4) results, oldest dropped first, keyed by (transcript path, its stamp and how far back it was read, the drawn logs' stamp, the session state, `now` in 5-second buckets). The same key costs the facts' stats and a dict lookup. A caller gets a copy of the rows. A failed projection is not remembered. No new global, lock or thread.
3. `stripfacts` keeps the transcript walk between calls (`_Walk`: the open turn, the message ids sent and answered, the lists). When the file is the same file (device, inode), longer, the bytes before its old end are the last 64 bytes read, and the new bytes end a line, only the new bytes are parsed and fed on. Otherwise (a partial last line, a replaced or shortened file, a mismatch of those 64 bytes, more than `INC_MAX` = 1 MB grown since the last whole read, a `since` the old read did not reach) the window is read as before. The 1 MB bound keeps the window from growing far past the one a whole read would take; each such read starts afresh.
4. `chatturns._read_window` gets its line loop as `_parse_lines` (same code, shared).

**The `now` bucket.** A result is computed at the `now` of the first poll that has its key and served for the rest of that 5-second bucket. Only a change that comes with time alone is late, by under 5 seconds:

- the 24-hour open limit: a row older than a day turns to its aged closed row up to 5 seconds after the day;
- the 10-minute Answered line: a closed row stays drawn up to 5 seconds past the 10 minutes, then goes;
- the stuck threshold: `project` has no time threshold for stuck. A row is stuck by a failed or stopped end, or by the session state (asleep, dead), and both are in the key, so a stuck row appears on the first poll after the fact or the state changes. A fact written after the first poll of the bucket changes the file's stamp, so it has a new key and is seen at once.

The `at` of a row comes from the facts and is not touched by the bucket.

**Tests.** `test_strip_source.py`: a second call with the same stamps and bucket does not project (a count of `project` calls); a new bucket, a changed transcript, a changed drawn log or a changed session state does; the Answered line goes at its bucket; a sleeping session shows its stuck row at once inside a bucket; the memo holds at most 4 and drops the oldest; an edit of a returned row does not reach the next answer; a failure is not remembered. `test_strip_project.py`: `_cut` runs for the kept rows and the blank one only. `test_strip_facts.py`: appended lines give the facts of a whole read with no window read (five appends of a turn, a notice, a message and its peer reply, each compared with a fresh read); a partial last line, an in-place rewrite and a growth past `INC_MAX` read the window again. Two assertions of the older cache tests that counted window reads after an append now only ask that the appended line is seen (an append no longer reads the window). Every other existing case runs unchanged.

**Perf** (on the test box, in process, `stripsource.rows` over a made-up 74 MB transcript with 843 launched messages, 3 rows drawn, a drawn log of 840 lines; 100 calls, 30 for the appends):

| | before p50 / p95 | after p50 / p95 |
|---|---|---|
| first call (cold) | 112 ms | 98 ms |
| repeated call, same `now` | 14.0 / 21.5 ms | 0.03 / 0.03 ms |
| repeated call, `now` moving 1 s a call (a projection every 5th call) | 14.0 / 20.9 ms | 0.05 / 2.5 ms |
| one line appended to the transcript, then a call | 85.6 / 95.7 ms | 1.8 / 3.2 ms |
| one line appended to the drawn log, then a call | 15.4 / 16.2 ms | 2.3 / 3.8 ms |

The full `GET /api/chat` on a private server is measured separately.

**Not done.** The drawn logs are still read whole when they change. A poll where most of the 843 messages are kept rows still pays `_cut` for each of them on a new key.
