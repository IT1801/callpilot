import asyncio
import json

from callpilot.dashboard.events import EventHub

CREATED = {
    "type": "escalation.created",
    "escalationId": "e1",
    "callId": "c1",
    "customerName": "Aarav Mehta",
}
UPDATED = {
    "type": "escalation.updated",
    "escalationId": "e1",
    "callId": "c1",
    "status": "callback_needed",
}


async def next_frame_after_publishing(event: dict) -> str:
    hub = EventHub()
    stream = hub.stream()
    await anext(stream)
    hub.publish(event)
    frame = await asyncio.wait_for(anext(stream), 1)
    await stream.aclose()
    return frame


async def test_a_created_escalation_reaches_the_dashboard_under_its_own_event_name():
    frame = await next_frame_after_publishing(CREATED)

    name_line, data_line, _ = frame.split("\n", 2)
    assert name_line == "event: escalation.created"
    assert json.loads(data_line.removeprefix("data: ")) == CREATED


async def test_an_updated_escalation_reaches_the_dashboard_under_its_own_event_name():
    frame = await next_frame_after_publishing(UPDATED)

    name_line, data_line, _ = frame.split("\n", 2)
    assert name_line == "event: escalation.updated"
    assert json.loads(data_line.removeprefix("data: ")) == UPDATED
