import asyncio
import json
from collections.abc import AsyncIterator

KEEPALIVE_SECONDS = 15
SUBSCRIBER_QUEUE_SIZE = 256


class EventHub:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict]] = set()

    def publish(self, event: dict) -> None:
        for queue in self._subscribers:
            if not queue.full():
                queue.put_nowait(event)

    async def stream(self) -> AsyncIterator[str]:
        queue: asyncio.Queue[dict] = asyncio.Queue(SUBSCRIBER_QUEUE_SIZE)
        self._subscribers.add(queue)
        try:
            yield ": connected\n\n"
            while True:
                yield await _next_frame(queue)
        finally:
            self._subscribers.discard(queue)


async def _next_frame(queue: asyncio.Queue[dict]) -> str:
    try:
        event = await asyncio.wait_for(queue.get(), KEEPALIVE_SECONDS)
    except TimeoutError:
        return ": keepalive\n\n"
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
