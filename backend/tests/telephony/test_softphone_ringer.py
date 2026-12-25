"""A ring reaches the borrower's open softphone pages, the first answer wins, and the placer hears how it ended."""

import asyncio

import pytest

from callpilot.access.tickets import TicketStore
from callpilot.telephony.ringer import CALLER_NAME, RingOutcome, SoftphoneRinger
from tests.support import FakeClock

CUSTOMER = "cust-aarav"
SHORT_WAIT = 0.05


def build_ringer(clock: FakeClock | None = None) -> SoftphoneRinger:
    return SoftphoneRinger(TicketStore(clock or FakeClock(), ttl_seconds=35))


class OpenPage:
    """One open softphone page: it listens until closed and keeps every event it was sent."""

    def __init__(self, ringer: SoftphoneRinger, customer_id: str = CUSTOMER):
        self.events: list[dict] = []
        self._task = asyncio.create_task(self._listen(ringer, customer_id))

    async def _listen(self, ringer: SoftphoneRinger, customer_id: str) -> None:
        async for event in ringer.listen(customer_id, keepalive_seconds=0.01):
            if event is not None:
                self.events.append(event)

    async def settle(self) -> None:
        await asyncio.sleep(SHORT_WAIT)

    async def close(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)


async def open_page(ringer: SoftphoneRinger, customer_id: str = CUSTOMER) -> OpenPage:
    page = OpenPage(ringer, customer_id)
    await page.settle()
    return page


OPEN_CALL = object


async def test_a_customer_with_no_open_page_has_no_listener():
    assert build_ringer().has_listener(CUSTOMER) is False


async def test_an_open_page_is_a_listener_until_it_closes():
    ringer = build_ringer()
    page = await open_page(ringer)
    assert ringer.has_listener(CUSTOMER) is True

    await page.close()

    assert ringer.has_listener(CUSTOMER) is False


async def test_ringing_with_no_open_page_ends_at_once_as_no_softphone():
    ringer = build_ringer()

    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    assert await asyncio.wait_for(ring.wait_for_answer(30), 1) is RingOutcome.NO_SOFTPHONE


async def test_a_ring_sends_the_open_page_a_ticket_and_the_caller_name_and_nothing_else():
    ringer = build_ringer()
    page = await open_page(ringer)

    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    await page.settle()

    assert page.events == [{"type": "ringing", "ticket": ring.ticket, "caller": CALLER_NAME}]
    assert CALLER_NAME == "Nova Bank"
    await page.close()


async def test_a_ring_for_one_customer_is_not_sent_to_another_customers_page():
    ringer = build_ringer()
    other = await open_page(ringer, "cust-diya")

    ringer.ring(CUSTOMER, OPEN_CALL)
    await other.settle()

    assert other.events == []
    await other.close()


async def test_answering_resolves_the_ring_as_answered_and_hands_back_the_call_opener():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    answered = ringer.redeem(ring.ticket)

    assert answered is ring
    assert answered.open_call is OPEN_CALL
    assert await ring.wait_for_answer(1) is RingOutcome.ANSWERED
    await page.close()


async def test_answering_tells_every_open_page_the_ring_ended():
    ringer = build_ringer()
    first, second = await open_page(ringer), await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    ringer.redeem(ring.ticket)
    await first.settle()

    assert [event["type"] for event in first.events] == ["ringing", "ring_ended"]
    assert [event["type"] for event in second.events] == ["ringing", "ring_ended"]
    await first.close()
    await second.close()


async def test_a_ticket_can_answer_only_once_so_a_second_page_gets_nothing():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    ringer.redeem(ring.ticket)

    assert ringer.redeem(ring.ticket) is None
    await page.close()


async def test_a_made_up_ticket_answers_nothing():
    assert build_ringer().redeem("not-a-ticket") is None


async def test_a_ticket_that_expired_cannot_answer():
    clock = FakeClock()
    ringer = build_ringer(clock)
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    clock.advance(seconds=36)

    assert ringer.redeem(ring.ticket) is None
    await page.close()


async def test_declining_ends_the_ring_as_declined_and_tells_the_pages():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    ringer.decline(ring.ticket)
    await page.settle()

    assert await ring.wait_for_answer(1) is RingOutcome.DECLINED
    assert [event["type"] for event in page.events] == ["ringing", "ring_ended"]
    await page.close()


async def test_a_ring_nobody_answers_times_out_and_the_pages_are_told_it_ended():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    outcome = await ring.wait_for_answer(SHORT_WAIT)
    await page.settle()

    assert outcome is RingOutcome.TIMED_OUT
    assert [event["type"] for event in page.events] == ["ringing", "ring_ended"]
    await page.close()


async def test_a_ticket_cannot_answer_a_ring_that_already_timed_out():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    await ring.wait_for_answer(SHORT_WAIT)

    assert ringer.redeem(ring.ticket) is None
    await page.close()


async def test_a_ring_that_was_answered_is_not_ended_by_a_late_decline_or_timeout():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    ringer.redeem(ring.ticket)

    ringer.decline(ring.ticket)

    assert await ring.wait_for_answer(SHORT_WAIT) is RingOutcome.ANSWERED
    await page.close()


async def test_cancelling_a_ring_nobody_answered_ends_it_as_cancelled_and_tells_the_pages():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    ring.cancel()
    await page.settle()

    assert await ring.wait_for_answer(SHORT_WAIT) is RingOutcome.CANCELLED
    assert [event["type"] for event in page.events] == ["ringing", "ring_ended"]
    await page.close()


async def test_a_ticket_cannot_answer_a_ring_that_was_cancelled():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    ring.cancel()

    assert ringer.redeem(ring.ticket) is None
    await page.close()


async def test_a_ring_cancelled_while_the_placer_is_waiting_wakes_the_placer_at_once():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    waiting = asyncio.create_task(ring.wait_for_answer(30))
    await asyncio.sleep(SHORT_WAIT)
    assert not waiting.done()

    ring.cancel()

    assert await asyncio.wait_for(waiting, 1) is RingOutcome.CANCELLED
    await page.close()


async def test_cancelling_a_ring_that_was_already_answered_leaves_it_answered():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    ringer.redeem(ring.ticket)

    ring.cancel()
    await page.settle()

    assert await ring.wait_for_answer(SHORT_WAIT) is RingOutcome.ANSWERED
    assert [event["type"] for event in page.events] == ["ringing", "ring_ended"]
    await page.close()


@pytest.mark.parametrize(
    ("first_end", "expected"),
    [("decline", RingOutcome.DECLINED), ("timeout", RingOutcome.TIMED_OUT)],
)
async def test_cancelling_a_ring_that_already_ended_keeps_how_it_ended(first_end, expected):
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    if first_end == "decline":
        ringer.decline(ring.ticket)
    else:
        await ring.wait_for_answer(SHORT_WAIT)

    ring.cancel()
    await page.settle()

    assert await ring.wait_for_answer(SHORT_WAIT) is expected
    assert [event["type"] for event in page.events].count("ring_ended") == 1
    await page.close()


async def test_cancelling_a_ring_that_found_no_softphone_keeps_it_as_no_softphone():
    ring = build_ringer().ring(CUSTOMER, OPEN_CALL)

    ring.cancel()

    assert await ring.wait_for_answer(SHORT_WAIT) is RingOutcome.NO_SOFTPHONE


async def test_the_placer_can_wait_for_the_call_to_finish_after_it_was_answered():
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)
    answered = ringer.redeem(ring.ticket)
    waiting = asyncio.create_task(ring.call_finished())
    await asyncio.sleep(SHORT_WAIT)
    assert not waiting.done()

    answered.mark_finished()

    await asyncio.wait_for(waiting, 1)
    await page.close()


@pytest.mark.parametrize("ticket", ["", "x" * 500])
async def test_declining_with_an_unknown_ticket_leaves_a_ringing_call_answerable(ticket):
    ringer = build_ringer()
    page = await open_page(ringer)
    ring = ringer.ring(CUSTOMER, OPEN_CALL)

    ringer.decline(ticket)

    assert ringer.redeem(ring.ticket) is ring
    await page.close()
