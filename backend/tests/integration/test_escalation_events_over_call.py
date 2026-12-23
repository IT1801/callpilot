"""What the inbox is told over the event stream while a call escalates.

The test client cannot hold a stream open, so these tests listen where the app publishes.
"""

import pytest
from sqlmodel import Session, select

from callpilot.dashboard.events import EventHub
from callpilot.escalation.models import Escalation
from callpilot.voice.fake_brain import FakeToolCall
from tests.support import demo_call, wait_until


@pytest.fixture
def published(monkeypatch) -> list[dict]:
    events: list[dict] = []
    original = EventHub.publish

    def recording_publish(hub: EventHub, event: dict) -> None:
        events.append(event)
        original(hub, event)

    monkeypatch.setattr(EventHub, "publish", recording_publish)
    return events


def escalation_events(published: list[dict], kind: str) -> list[dict]:
    return [event for event in published if event["type"] == kind]


def the_escalation(demo_app) -> Escalation:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).one()


def test_a_new_escalation_is_published_with_its_id_call_and_customer_name(make_demo_app, published):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: escalation_events(published, "escalation.created"), "the event")
        escalation = the_escalation(demo_app)

    [event] = escalation_events(published, "escalation.created")
    assert event == {
        "type": "escalation.created",
        "escalationId": escalation.id,
        "callId": escalation.call_id,
        "customerName": "Aarav Mehta",
        "isUrgent": False,
    }


def test_the_created_event_names_whichever_customer_is_calling(make_demo_app, published):
    demo_app = make_demo_app()

    with demo_app.free_supervisor(), demo_call(demo_app, "cust-diya") as call:
        call.say("no")
        wait_until(lambda: escalation_events(published, "escalation.created"), "the event")

    [event] = escalation_events(published, "escalation.created")
    assert event["customerName"] == "Diya Kapoor"


def test_a_call_that_does_not_escalate_publishes_no_escalation_event(make_demo_app, published):
    demo_app = make_demo_app(llm_replies=["Hello."])

    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)

    assert [e for e in published if e["type"].startswith("escalation.")] == []


def test_going_to_callback_publishes_an_update_with_the_new_status(make_demo_app, published):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: escalation_events(published, "escalation.updated"), "the update")
        escalation = the_escalation(demo_app)

    [event] = escalation_events(published, "escalation.updated")
    assert event == {
        "type": "escalation.updated",
        "escalationId": escalation.id,
        "callId": escalation.call_id,
        "status": "callback_needed",
    }


def test_the_created_event_comes_before_the_update_for_the_same_escalation(
    make_demo_app, published
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: escalation_events(published, "escalation.updated"), "the update")

    kinds = [e["type"] for e in published if e["type"].startswith("escalation.")]
    assert kinds == ["escalation.created", "escalation.updated"]


def test_a_caller_leaving_publishes_an_update_to_callback_needed(make_demo_app, published):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: escalation_events(published, "escalation.created"), "the event")
        assert escalation_events(published, "escalation.updated") == []
    wait_until(lambda: escalation_events(published, "escalation.updated"), "the update")

    [event] = escalation_events(published, "escalation.updated")
    assert event["status"] == "callback_needed"
