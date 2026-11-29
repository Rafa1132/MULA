"""Live shared chats: what watching pages receive. Pure asyncio; no HTTP, database or model."""
import asyncio
import json
import unittest
from unittest.mock import patch

from src.features.chats import live


class LiveTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        live.WATCHERS.clear()
        live.ANSWERING.clear()

    async def read(self, stream, count):
        lines = []
        for _ in range(count):
            lines.append(json.loads(await asyncio.wait_for(anext(stream), 2)))
        return lines

    async def test_every_watching_page_gets_the_turn_in_order(self):
        pages = []
        for _ in range(2):
            stream = live.watch("c1", live.register("c1"), lambda: None)
            pages.append(stream)
        # Start both generators so they are waiting on their queues.
        reads = [asyncio.ensure_future(self.read(stream, 4)) for stream in pages]
        await asyncio.sleep(0)
        live.turn_started("c1", "sari", "hello")
        live.publish("c1", {"type": "token", "content": "Hi"})
        live.turn_ended("c1")
        for lines in await asyncio.gather(*reads):
            self.assertEqual([line["type"] for line in lines], ["ping", "turn_started", "token", "turn_ended"], "a first line at once, then the turn")
            self.assertEqual(lines[1]["author"], "sari")
        for stream in pages:
            await stream.aclose()
        self.assertEqual(live.WATCHERS, {}, "a page that leaves is forgotten")

    async def test_other_chats_hear_nothing(self):
        stream = live.watch("c1", live.register("c1"), lambda: None)
        self.assertEqual((await self.read(stream, 1))[0]["type"], "ping")
        pending = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0)
        live.publish("c2", {"type": "token", "content": "elsewhere"})
        await asyncio.sleep(0.05)
        self.assertFalse(pending.done())
        # Cancelling the read is how a closed page ends the stream; it still unregisters.
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        self.assertEqual(live.WATCHERS, {})

    async def test_a_page_opened_mid_turn_is_told_who_is_answering(self):
        live.turn_started("c1", "budi", "hi")
        lines = await self.read(live.watch("c1", live.register("c1"), lambda: "budi"), 1)
        self.assertEqual(lines, [{"type": "answering", "author": "budi"}])

    async def test_a_turn_that_vanished_still_ends_on_watching_pages(self):
        state = {"author": "budi"}
        with patch.object(live, "PING_SECONDS", 0.01):
            stream = live.watch("c1", live.register("c1"), lambda: state["author"])
            self.assertEqual((await self.read(stream, 1))[0]["type"], "answering")
            state["author"] = None
            self.assertEqual((await self.read(stream, 1))[0]["type"], "turn_ended")
            self.assertEqual((await self.read(stream, 1))[0]["type"], "ping")
            await stream.aclose()

    async def test_a_stalled_page_is_dropped_instead_of_growing_memory(self):
        with patch.object(live, "QUEUE_LIMIT", 2):
            queue = live.register("c1")
            for number in range(5):
                live.publish("c1", {"type": "token", "content": str(number)})
        self.assertEqual(live.WATCHERS.get("c1", set()), set())
        lines = []
        async for line in live.watch("c1", queue, lambda: None):
            lines.append(json.loads(line))
        self.assertEqual([line["type"] for line in lines], ["ping", "token"], "the first line, what was queued before the drop, then the end")

    def test_the_answering_name_follows_the_runner(self):
        live.ANSWERING["c1"] = "sari"
        self.assertEqual(live.answering("c1", True), "sari")
        self.assertIsNone(live.answering("c1", False))
        self.assertNotIn("c1", live.ANSWERING, "a stale name is cleared")

    def test_too_many_pages_are_refused(self):
        with patch.object(live, "MAX_WATCHERS", 1):
            live.register("c1")
            with self.assertRaises(live.TooManyWatchers):
                live.register("c1")
