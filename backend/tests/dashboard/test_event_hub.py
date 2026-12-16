import asyncio

from callpilot.dashboard import events
from callpilot.dashboard.events import EventHub


async def test_subscriber_receives_published_event_as_sse_frame():
    hub = EventHub()
    stream = hub.stream()
    assert await anext(stream) == ": connected\n\n"

    hub.publish({"type": "call.updated", "callId": "abc123"})

    frame = await asyncio.wait_for(anext(stream), 1)
    assert frame == 'event: call.updated\ndata: {"type": "call.updated", "callId": "abc123"}\n\n'
    await stream.aclose()


async def test_every_subscriber_receives_each_event():
    hub = EventHub()
    first, second = hub.stream(), hub.stream()
    await anext(first)
    await anext(second)

    hub.publish({"type": "turn.added", "callId": "abc123"})

    frames = [await asyncio.wait_for(anext(s), 1) for s in (first, second)]
    assert all(frame.startswith("event: turn.added") for frame in frames)
    await first.aclose()
    await second.aclose()


async def test_idle_stream_sends_keepalive_comment(monkeypatch):
    monkeypatch.setattr(events, "KEEPALIVE_SECONDS", 0.01)
    stream = EventHub().stream()
    await anext(stream)

    assert await asyncio.wait_for(anext(stream), 1) == ": keepalive\n\n"
    await stream.aclose()


async def test_new_subscriber_does_not_replay_earlier_events(monkeypatch):
    monkeypatch.setattr(events, "KEEPALIVE_SECONDS", 0.01)
    hub = EventHub()
    hub.publish({"type": "call.updated", "callId": "earlier"})
    stream = hub.stream()
    await anext(stream)

    assert await asyncio.wait_for(anext(stream), 1) == ": keepalive\n\n"
    await stream.aclose()
