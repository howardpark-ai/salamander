### A page passed on by a relay recorded the relay's own box (Sat Dec 26th 2026)

Before: the right-most `X-Forwarded-For` entry was read on every door, so a page a relay on another box asked for, for a visitor elsewhere, recorded
that box as the owner's.

**What the tests keep**

1. `web/tests/test_where_sight.py`: on the key door the relay's own address starts nothing, the address it forwarded counts (with one and two trusted
   hops), and end to end the record names the visitor's box, never the relay's.
2. The same file: a server, proxy, headless or render agent is no visit.

**What it drops**

A relay that forwards no visitor address: its visits are not seen at all.
