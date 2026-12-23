import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime

MESSAGES_KEPT_PER_CUSTOMER = 50


@dataclass(frozen=True)
class OutboxMessage:
    id: int
    customer_id: str
    to_phone: str
    body: str
    sent_at: datetime


class DevOutbox:
    """Texts "sent" in this demo, kept in memory only."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_id = 1
        self._by_customer: dict[str, deque[OutboxMessage]] = {}

    def add(self, customer_id: str, to_phone: str, body: str, sent_at: datetime) -> None:
        with self._lock:
            message = OutboxMessage(self._next_id, customer_id, to_phone, body, sent_at)
            self._next_id += 1
            queue = self._by_customer.setdefault(
                customer_id, deque(maxlen=MESSAGES_KEPT_PER_CUSTOMER)
            )
            queue.append(message)

    def newest_first(self, customer_id: str) -> list[OutboxMessage]:
        with self._lock:
            return list(reversed(self._by_customer.get(customer_id, ())))
