"""A caller sent to a callback stops accruing wait on the supervisor's inbox, over a real call."""

from datetime import datetime

from sqlmodel import Session, select

from callpilot.escalation.models import Escalation
from callpilot.voice.fake_brain import FakeToolCall
from tests.support import demo_call, wait_until


def the_escalation(demo_app) -> Escalation | None:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).first()


def test_a_callback_card_carries_the_moment_the_wait_stopped_and_stays_fixed(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])
    demo_app.sign_in()  # signed in, but no dashboard open: nobody is free, so it goes to callback

    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        demo_app.clock.advance(seconds=42)
        call.say("a person please")
        wait_until(
            lambda: (
                the_escalation(demo_app) is not None
                and the_escalation(demo_app).status.value == "callback_needed"
            ),
            "the callback",
        )
    stopped_at = demo_app.clock()

    [card] = demo_app.client.get("/api/escalations").json()
    assert card["status"] == "callback_needed"
    assert datetime.fromisoformat(card["waitStoppedAt"]) == stopped_at
    frozen_wait = card["waitSeconds"]

    demo_app.clock.advance(hours=2)
    [later] = demo_app.client.get("/api/escalations").json()

    assert later["waitSeconds"] == frozen_wait
    assert later["waitStoppedAt"] == card["waitStoppedAt"]


def test_a_waiting_card_has_no_stop_time_and_its_wait_keeps_growing(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: the_escalation(demo_app) is not None, "the escalation")

        [first] = demo_app.client.get("/api/escalations").json()
        demo_app.clock.advance(seconds=30)
        [second] = demo_app.client.get("/api/escalations").json()

    assert first["status"] == second["status"] == "waiting"
    assert first["waitStoppedAt"] is None and second["waitStoppedAt"] is None
    assert second["waitSeconds"] == first["waitSeconds"] + 30
