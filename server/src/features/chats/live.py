"""Live shared chats: every page that has a chat open sees a teammate's turn as it happens.

The turn's own HTTP response still carries it to the sender. Everything else goes through here:
the route that runs a turn `publish`es each event, and `watch` hands them to the other open pages
(`GET /api/chats/{id}/watch`). It lives in this process's memory: Mula runs one backend process,
and a page that reconnects reloads the saved chat, so nothing is lost when a watcher drops.

Events a watcher can get, besides the turn's own (`token`, `tool_use`, `permission_request`, …):
- `turn_started` {author, text}: someone sent a message; their bubble can be shown at once.
- `turn_ended`: the reply is saved; the page reloads the chat to match what was stored.
- `ping`: sent at once on connect (when nobody is answering) and then while idle, to keep the
  connection open through proxies.
"""
import asyncio
from collections.abc import Callable
import json

# A watcher that falls this far behind (a stalled tab) is dropped rather than letting memory grow;
# its page reconnects and reloads the saved chat.
QUEUE_LIMIT = 1000
PING_SECONDS = 15.0
# At most this many open pages per chat, so one chat can't hold unbounded connections.
MAX_WATCHERS = 50

WATCHERS: dict[str, set[asyncio.Queue]] = {}
# Who is talking to Claude in a chat right now, so a page opened mid-turn can say so.
ANSWERING: dict[str, str] = {}

DROPPED = object()


class TooManyWatchers(Exception):
    pass


def publish(chat_id: str, event: dict) -> None:
    """Send an event to every page watching the chat. Never blocks and never raises."""
    for queue in list(WATCHERS.get(chat_id, ())):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            # Too far behind: end that watcher's stream; its page reconnects and reloads.
            WATCHERS[chat_id].discard(queue)
            queue.get_nowait()
            queue.put_nowait(DROPPED)


def turn_started(chat_id: str, author: str, text: str) -> None:
    ANSWERING[chat_id] = author
    publish(chat_id, {"type": "turn_started", "author": author, "text": text})


def turn_ended(chat_id: str) -> None:
    ANSWERING.pop(chat_id, None)
    publish(chat_id, {"type": "turn_ended"})


def answering(chat_id: str, still_live: bool) -> str | None:
    """Who is talking to Claude in the chat. `still_live` is whether the runner still has a turn for
    it: a turn whose page left before its stream began never reaches `turn_ended`, so the runner,
    which always releases its turns, is the source of truth and a stale name is cleared here."""
    if not still_live:
        ANSWERING.pop(chat_id, None)
        return None
    return ANSWERING.get(chat_id)


def register(chat_id: str) -> asyncio.Queue:
    queues = WATCHERS.setdefault(chat_id, set())
    if len(queues) >= MAX_WATCHERS:
        raise TooManyWatchers()
    queue: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_LIMIT)
    queues.add(queue)
    return queue


def unregister(chat_id: str, queue: asyncio.Queue) -> None:
    queues = WATCHERS.get(chat_id)
    if queues is None:
        return
    queues.discard(queue)
    if not queues:
        WATCHERS.pop(chat_id, None)


async def watch(chat_id: str, queue: asyncio.Queue, author_now: Callable[[], str | None]):
    """NDJSON lines for one watching page until it leaves. `queue` comes from `register`, called
    before the response starts so a full chat is refused with a status code, not mid-stream.
    `author_now` says who is answering right now. It is asked on connect, and again at each ping
    so that a turn that ended without `turn_ended` (its page left before the stream began) still
    ends on watching pages within PING_SECONDS."""
    try:
        author = author_now()
        # A first line at once: some proxies (the Next.js one) pass the response on only when its
        # first bytes arrive, so without it a page would wait a whole ping to be connected.
        if author is not None:
            yield json.dumps({"type": "answering", "author": author}, ensure_ascii=False) + "\n"
        else:
            yield json.dumps({"type": "ping"}) + "\n"
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), PING_SECONDS)
            except TimeoutError:
                if author is not None and author_now() is None:
                    author = None
                    yield json.dumps({"type": "turn_ended"}) + "\n"
                    continue
                yield json.dumps({"type": "ping"}) + "\n"
                continue
            if event is DROPPED:
                return
            if event["type"] == "turn_started":
                author = event["author"]
            if event["type"] == "turn_ended":
                author = None
            yield json.dumps(event, ensure_ascii=False) + "\n"
    finally:
        unregister(chat_id, queue)
