"""Stop run: no more dials, an answered call finishes, an unanswered ring is cancelled as No answer."""

import pytest
from sqlmodel import Session, select
from starlette.websockets import WebSocketDisconnect

from callpilot.collections.contact_rules import SkipReason
from callpilot.collections.models import CampaignStatus
from callpilot.collections.run import NotRunning, Stopping
from callpilot.conversation.models import Call
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    FakeSoftphone,
    attempts,
    borrowers,
    campaign_status,
    create_campaign,
    reminder_call,
    start_run,
    wait_for_run_to_end,
)
from tests.support import DEFAULT_ORIGIN, wait_until

DIYA = "cust-diya"
DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
NOT_RUNNING = {"code": "not_running", "message": "This campaign is not running"}


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app(ring_timeout_seconds=30, llm_brain=demo_reply)
    app.clock.now = TODAY_AT_TEN_UTC
    return app


def stop_run(demo, campaign_id: str):
    return demo.client.post(f"/api/campaigns/{campaign_id}/stop")


def stored_calls(demo) -> list[Call]:
    with Session(demo.engine) as db:
        return list(db.exec(select(Call)))


def ring_ticket_is_refused(demo, ticket: str) -> bool:
    with (
        pytest.raises(WebSocketDisconnect),
        demo.client.websocket_connect(
            f"/ws/softphone?ticket={ticket}", headers={"origin": DEFAULT_ORIGIN}
        ),
    ):
        pass
    return True


# --- a ring nobody has answered ---


def test_stopping_while_it_rings_cancels_the_ring_and_records_no_answer_at_once(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    phone.wait_for_ring()

    response = stop_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert (response.status_code, response.json()) == (202, {})
    [attempt] = attempts(demo)
    assert attempt.outcome is AttemptOutcome.NO_ANSWER
    assert attempt.detail is None
    assert attempt.settled_at is not None
    assert campaign_status(demo, campaign_id) == CampaignStatus.STOPPED.value
    phone.close()


def test_the_softphone_page_is_told_the_ring_ended_and_its_ticket_no_longer_works(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()

    stop_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    wait_until(lambda: phone.ended_rings == 1, "the page to be told the ring ended")
    assert ring_ticket_is_refused(demo, ring["ticket"])
    assert stored_calls(demo) == []
    phone.close()


def test_a_cancelled_ring_still_counts_as_the_days_attempt(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    phone.wait_for_ring()
    stop_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert start_run(demo, campaign_id).status_code == 202
    wait_for_run_to_end(demo, campaign_id)

    assert len(attempts(demo)) == 1
    assert len(phone.rings) == 1
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.DAILY_LIMIT
    phone.close()


def test_stopping_does_not_dial_the_borrowers_still_waiting_in_the_file(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav_phone, diya_phone = FakeSoftphone(demo, AARAV).open(), FakeSoftphone(demo, DIYA).open()
    start_run(demo, campaign_id)
    aarav_phone.wait_for_ring()

    stop_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert [attempt.customer_id for attempt in attempts(demo)] == [AARAV]
    assert diya_phone.rings == []
    aarav_phone.close()
    diya_phone.close()


def test_a_stopped_campaign_can_be_run_again_and_carries_on_with_the_borrowers_not_yet_rung(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav_phone, diya_phone = FakeSoftphone(demo, AARAV).open(), FakeSoftphone(demo, DIYA).open()
    start_run(demo, campaign_id)
    aarav_phone.wait_for_ring()
    stop_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)
    assert campaign_status(demo, campaign_id) == CampaignStatus.STOPPED.value

    response = start_run(demo, campaign_id)
    diya_phone.decline(diya_phone.wait_for_ring())
    wait_for_run_to_end(demo, campaign_id)

    assert response.status_code == 202
    assert [attempt.customer_id for attempt in attempts(demo)] == [AARAV, DIYA]
    assert [b.last_skip_reason for b in borrowers(demo, campaign_id)] == [
        SkipReason.DAILY_LIMIT,
        None,
    ]
    assert campaign_status(demo, campaign_id) == CampaignStatus.READY.value
    aarav_phone.close()
    diya_phone.close()


# --- a call that was answered ---


def test_an_answered_call_carries_on_after_stop_and_the_campaign_is_stopped_once_it_ends(demo):
    with reminder_call(demo, AARAV_ROW, DIYA_ROW) as reminder:
        diya_phone = FakeSoftphone(demo, DIYA).open()
        response = stop_run(demo, reminder.campaign_id)

        reminder.agree_to_recording()
        assert campaign_status(demo, reminder.campaign_id) == CampaignStatus.RUNNING.value
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()

    assert response.status_code == 202
    [attempt] = attempts(demo)
    assert (attempt.outcome, attempt.detail) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NOT_AVAILABLE,
    )
    assert attempt.call_id is not None
    assert campaign_status(demo, reminder.campaign_id) == CampaignStatus.STOPPED.value
    assert diya_phone.rings == []
    diya_phone.close()


def test_stopping_an_answered_call_does_not_hang_it_up_or_turn_it_into_no_answer(demo):
    with reminder_call(demo) as reminder:
        stop_run(demo, reminder.campaign_id)

        reminder.agree_to_recording()

        assert reminder.ai_lines()[-1] == "Thank you. May I speak with Aarav?"
        assert reminder.call.spoken_texts("customer") == ["yes"]
        assert [a.outcome for a in attempts(demo)] == [None]
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()
    assert [a.outcome for a in attempts(demo)] == [AttemptOutcome.CONNECTED]


# --- stop when there is nothing to stop ---


def test_a_second_stop_after_the_run_has_stopped_is_refused_as_not_running(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    phone.wait_for_ring()
    assert stop_run(demo, campaign_id).status_code == 202
    wait_for_run_to_end(demo, campaign_id)

    second = stop_run(demo, campaign_id)

    assert (second.status_code, second.json()) == (409, NOT_RUNNING)
    phone.close()


def test_stopping_a_campaign_that_never_ran_is_refused_as_not_running(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)

    response = stop_run(demo, campaign_id)

    assert (response.status_code, response.json()) == (409, NOT_RUNNING)


def test_stopping_a_campaign_that_is_not_the_one_running_is_refused_and_leaves_the_run_going(demo):
    running = create_campaign(demo, AARAV_ROW, name="Running")
    idle = create_campaign(demo, DIYA_ROW, name="Idle")
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, running)
    ring = phone.wait_for_ring()

    response = stop_run(demo, idle)

    assert (response.status_code, response.json()) == (409, NOT_RUNNING)
    assert campaign_status(demo, running) == CampaignStatus.RUNNING.value
    phone.decline(ring)
    wait_for_run_to_end(demo, running)
    phone.close()


def test_stopping_an_unknown_campaign_is_not_found(demo):
    demo.sign_in()

    assert stop_run(demo, "nope").status_code == 404


def test_stop_needs_a_signed_in_user(make_shared_loop_app):
    demo = make_shared_loop_app()

    assert stop_run(demo, "anything").status_code == 401


def test_the_run_engine_answers_stopping_while_it_runs_and_not_running_when_idle(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    engine = demo.client.app.state.run_engine
    assert demo.client.portal.call(lambda: engine.stop(campaign_id)) == NotRunning()
    start_run(demo, campaign_id)
    phone.wait_for_ring()

    assert demo.client.portal.call(lambda: engine.stop(campaign_id)) == Stopping()

    wait_for_run_to_end(demo, campaign_id)
    assert demo.client.portal.call(lambda: engine.stop(campaign_id)) == NotRunning()
    phone.close()
