from collections.abc import Callable

from callpilot.clock import Clock
from callpilot.messaging.outbox import DevOutbox

SendText = Callable[[str, str, str], None]
"""(customer_id, to_phone, body). The seam for a real SMS gateway."""


class OutboxTextSender:
    def __init__(self, outbox: DevOutbox, clock: Clock):
        self._outbox = outbox
        self._clock = clock

    def __call__(self, customer_id: str, to_phone: str, body: str) -> None:
        self._outbox.add(customer_id, to_phone, body, self._clock())
