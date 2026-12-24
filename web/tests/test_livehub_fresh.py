"""A stream that opens is never given an answer older than itself (livehub.py)."""

from __future__ import annotations

import asyncio

from sala_web import livehub as LH


def run(steps):
    now = [100.0]
    hub = LH.Hub(clock=lambda: now[0])
    answer = ["old"]

    async def read() -> object:
        if answer[0] is None:
            raise OSError("cannot read")
        return answer[0]

    async def main():
        async def look(since=None):
            got = hub.look("k", LH.Topic(read, every=60.0), since=since)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            return got

        await steps(hub, now, answer, look)

    asyncio.run(main())


def test_a_failed_first_read_after_an_idle_spell_leaves_no_old_answer():
    async def steps(hub, now, answer, look):
        await look()
        assert hub.doc("k") == "old"
        now[0] += 3600
        answer[0] = None
        await look()
        await look()
        assert hub.doc("k") is None

    run(steps)


def test_a_stream_that_opens_waits_for_a_read_made_since_it_opened():
    async def steps(hub, now, answer, look):
        await look()
        now[0] += 5
        answer[0] = "new"
        assert await look(since=now[0]) is None   # the answer held is older than the stream
        assert await look(since=now[0]) is not None
        assert hub.doc("k") == "new"

    run(steps)
