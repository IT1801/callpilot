from collections.abc import Iterator
from contextlib import contextmanager

from callpilot.voice.live_call import LiveCall


class LiveCalls:
    """The calls running in this process, by call id."""

    def __init__(self) -> None:
        self._by_call_id: dict[str, LiveCall] = {}

    @contextmanager
    def registered(self, live: LiveCall) -> Iterator[None]:
        self._by_call_id[live.call_id] = live
        try:
            yield
        finally:
            del self._by_call_id[live.call_id]

    def find(self, call_id: str) -> LiveCall | None:
        return self._by_call_id.get(call_id)
