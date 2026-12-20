"""A dashboard that stops reading loses events, with a warning, without affecting anyone else."""

import asyncio

import pytest

from callpilot.dashboard import events
from callpilot.dashboard.events import EventHub
from tests.support import capture_logs

QUEUE_SIZE = 2


@pytest.fixture(autouse=True)
def small_queues(monkeypatch):
    monkeypatch.setattr(events, "SUBSCRIBER_QUEUE_SIZE", QUEUE_SIZE)


def event(kind: str = "call.updated", **extra) -> dict:
    return {"type": kind, **extra}


async def read(stream) -> str:
    return await asyncio.wait_for(anext(stream), 1)


async def subscribe(hub: EventHub):
    stream = hub.stream()
    assert await read(stream) == ": connected\n\n"
    return stream


async def test_publishing_to_a_full_subscriber_logs_a_warning_with_only_the_event_type():
    hub = EventHub()
    slow = await subscribe(hub)
    logged = capture_logs(level="WARNING")
    for index in range(QUEUE_SIZE):
        hub.publish(event(callId=f"fill-{index}"))

    hub.publish(event("escalation.created", customerName="Aarav Mehta", callId="secret-call"))

    assert logged == ["event dropped for a full subscriber queue: type=escalation.created"]
    await slow.aclose()


async def test_nothing_is_logged_while_the_queue_has_room():
    hub = EventHub()
    slow = await subscribe(hub)
    logged = capture_logs(level="WARNING")

    for _ in range(QUEUE_SIZE):
        hub.publish(event())

    assert logged == []
    await slow.aclose()


async def test_full_subscribers_do_not_stop_the_others_receiving_events():
    # Subscribers are visited in no fixed order, so several of each make sure a full one is met
    # before some healthy ones.
    hub = EventHub()
    slow = [await subscribe(hub) for _ in range(8)]
    healthy = [await subscribe(hub) for _ in range(8)]

    for index in range(QUEUE_SIZE + 3):
        hub.publish(event(callId=f"call-{index}"))
        frames = [await read(stream) for stream in healthy]
        assert all(f"call-{index}" in frame for frame in frames)

    for stream in slow + healthy:
        await stream.aclose()


async def test_publishing_to_a_full_subscriber_never_raises_to_the_publisher():
    hub = EventHub()
    slow = await subscribe(hub)

    for index in range(QUEUE_SIZE * 3):
        hub.publish(event(callId=f"call-{index}"))

    await slow.aclose()


async def test_the_full_subscriber_keeps_the_events_it_had_and_loses_the_overflow():
    hub = EventHub()
    slow = await subscribe(hub)
    for index in range(QUEUE_SIZE + 2):
        hub.publish(event(callId=f"call-{index}"))

    first, second = await read(slow), await read(slow)

    assert "call-0" in first and "call-1" in second
    await slow.aclose()


async def test_a_subscriber_that_catches_up_receives_new_events_again():
    hub = EventHub()
    slow = await subscribe(hub)
    for _ in range(QUEUE_SIZE + 1):
        hub.publish(event(callId="old"))
    for _ in range(QUEUE_SIZE):
        await read(slow)

    hub.publish(event("turn.added", callId="new"))

    assert "event: turn.added" in await read(slow)
    await slow.aclose()
