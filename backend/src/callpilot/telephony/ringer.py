import asyncio
from collections.abc import AsyncIterator, Callable
from enum import StrEnum
from typing import Protocol

CALLER_NAME = "Nova Bank"
LISTENER_QUEUE_SIZE = 16
DEFAULT_KEEPALIVE_SECONDS = 15

CallOpener = Callable[[], object]
"""Opens the call once the ring is answered (a conversation OpenCall; telephony stays opaque)."""


class RingTickets(Protocol):
    """Single-use tickets that expire (access.tickets.TicketStore, injected by the app)."""

    def issue(self, subject: str) -> str: ...

    def redeem(self, ticket: str) -> str | None: ...


class RingOutcome(StrEnum):
    ANSWERED = "answered"
    DECLINED = "declined"
    TIMED_OUT = "timed_out"
    NO_SOFTPHONE = "no_softphone"
    CANCELLED = "cancelled"


class Ring:
    """One ring of a customer's softphone: the placer waits on it, the answering page serves it."""

    def __init__(
        self,
        customer_id: str,
        open_call: CallOpener,
        ticket: str | None,
        end_ring: Callable[["Ring", RingOutcome], None],
    ):
        self.customer_id = customer_id
        self.open_call = open_call
        self.ticket = ticket
        self._end_ring = end_ring
        self._outcome: asyncio.Future[RingOutcome] = asyncio.get_running_loop().create_future()
        self._finished = asyncio.Event()

    async def wait_for_answer(self, timeout_seconds: float) -> RingOutcome:
        try:
            return await asyncio.wait_for(asyncio.shield(self._outcome), timeout_seconds)
        except TimeoutError:
            self._end_ring(self, RingOutcome.TIMED_OUT)
            return self._outcome.result()

    async def call_finished(self) -> None:
        await self._finished.wait()

    def cancel(self) -> None:
        """Stops a ring nobody has answered yet; a ring already answered is left alone."""
        self._end_ring(self, RingOutcome.CANCELLED)

    def resolve(self, outcome: RingOutcome) -> bool:
        """The first outcome wins; False when the ring had already ended."""
        if self._outcome.done():
            return False
        self._outcome.set_result(outcome)
        return True

    def mark_finished(self) -> None:
        self._finished.set()


class SoftphoneRinger:
    """Rings a customer's open softphone pages and hands the answer back to whoever placed it."""

    def __init__(self, tickets: RingTickets):
        self._tickets = tickets
        self._listeners: dict[str, set[asyncio.Queue[dict]]] = {}
        self._rings_by_ticket: dict[str, Ring] = {}

    def has_listener(self, customer_id: str) -> bool:
        return bool(self._listeners.get(customer_id))

    async def listen(
        self, customer_id: str, keepalive_seconds: float = DEFAULT_KEEPALIVE_SECONDS
    ) -> AsyncIterator[dict | None]:
        """Ring events for one open page; None whenever the page has been quiet too long."""
        queue: asyncio.Queue[dict] = asyncio.Queue(LISTENER_QUEUE_SIZE)
        self._listeners.setdefault(customer_id, set()).add(queue)
        try:
            while True:
                yield await _next_event(queue, keepalive_seconds)
        finally:
            self._forget_listener(customer_id, queue)

    def ring(self, customer_id: str, open_call: CallOpener) -> Ring:
        if not self.has_listener(customer_id):
            ring = Ring(customer_id, open_call, None, self.end_ring)
            ring.resolve(RingOutcome.NO_SOFTPHONE)
            return ring
        ticket = self._tickets.issue(customer_id)
        ring = Ring(customer_id, open_call, ticket, self.end_ring)
        self._rings_by_ticket[ticket] = ring
        self._broadcast(customer_id, {"type": "ringing", "ticket": ticket, "caller": CALLER_NAME})
        return ring

    def redeem(self, ticket: str) -> Ring | None:
        """The page answers: the first one to redeem the ticket gets the call."""
        ring = self._take_pending_ring(ticket)
        if ring is None or not ring.resolve(RingOutcome.ANSWERED):
            return None
        self._broadcast(ring.customer_id, {"type": "ring_ended"})
        return ring

    def decline(self, ticket: str) -> None:
        ring = self._take_pending_ring(ticket)
        if ring is not None:
            self.end_ring(ring, RingOutcome.DECLINED)

    def end_ring(self, ring: Ring, outcome: RingOutcome) -> None:
        if ring.ticket is not None:
            self._rings_by_ticket.pop(ring.ticket, None)
        if ring.resolve(outcome):
            self._broadcast(ring.customer_id, {"type": "ring_ended"})

    def _take_pending_ring(self, ticket: str) -> Ring | None:
        if self._tickets.redeem(ticket) is None:
            return None
        return self._rings_by_ticket.pop(ticket, None)

    def _broadcast(self, customer_id: str, event: dict) -> None:
        for queue in self._listeners.get(customer_id, ()):
            if not queue.full():
                queue.put_nowait(event)

    def _forget_listener(self, customer_id: str, queue: asyncio.Queue[dict]) -> None:
        queues = self._listeners.get(customer_id, set())
        queues.discard(queue)
        if not queues:
            self._listeners.pop(customer_id, None)


async def _next_event(queue: asyncio.Queue[dict], keepalive_seconds: float) -> dict | None:
    try:
        return await asyncio.wait_for(queue.get(), keepalive_seconds)
    except TimeoutError:
        return None
