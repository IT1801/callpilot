"""A campaign run dials the borrowers one at a time, in file order, and keeps its attempts honest."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session
from starlette.websockets import WebSocketDisconnect

from callpilot.app import create_app
from callpilot.collections import attempts as attempt_rules
from callpilot.collections.contact_rules import SKIP_LABELS, SkipReason
from callpilot.collections.models import Campaign, CampaignBorrower, CampaignStatus, FinalState
from callpilot.collections.run import (
    CampaignFinished,
    CampaignNotFound,
    RunInProgress,
    Started,
)
from callpilot.conversation.outbound import AttemptOutcome
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import audit_events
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
    settled_attempts,
    start_run,
    wait_for_run_to_end,
)
from tests.support import DEFAULT_ORIGIN, capture_logs, wait_until

DIYA = "cust-diya"
KARAN = "cust-karan"
DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
KARAN_DUBAI_ROW = "cust-karan,loan-cust-karan,45000,2026-10-15,Asia/Dubai"


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 30, hour, minute, tzinfo=UTC)


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app()
    app.clock.now = TODAY_AT_TEN_UTC
    return app


# --- order, one at a time, and the attempt saved before the ring ---


def test_a_run_rings_the_borrowers_one_at_a_time_in_file_order(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav_phone, diya_phone = FakeSoftphone(demo, AARAV).open(), FakeSoftphone(demo, DIYA).open()

    start_run(demo, campaign_id)
    first_ring = aarav_phone.wait_for_ring()
    threading.Event().wait(0.3)
    assert diya_phone.rings == []

    aarav_phone.decline(first_ring)
    diya_phone.decline(diya_phone.wait_for_ring())
    wait_for_run_to_end(demo, campaign_id)

    assert [attempt.customer_id for attempt in attempts(demo)] == [AARAV, DIYA]
    aarav_phone.close()
    diya_phone.close()


def test_the_second_borrower_is_not_dialled_until_the_first_call_has_finished(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    snapshots: list[list[tuple[str, object]]] = []
    diya_phone = FakeSoftphone(demo, DIYA).open()
    aarav_phone = FakeSoftphone(
        demo,
        AARAV,
        on_ring=lambda ring: snapshots.append(
            [(attempt.customer_id, attempt.outcome) for attempt in attempts(demo)]
        ),
    ).open()

    start_run(demo, campaign_id)
    ring = aarav_phone.wait_for_ring()
    aarav_phone.decline(ring)
    diya_phone.decline(diya_phone.wait_for_ring())
    wait_for_run_to_end(demo, campaign_id)

    assert snapshots == [[(AARAV, None)]]
    aarav_phone.close()
    diya_phone.close()


def test_the_attempt_is_already_saved_and_pending_while_the_softphone_rings(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    seen_while_ringing: list[tuple] = []
    phone = FakeSoftphone(
        demo,
        AARAV,
        on_ring=lambda ring: seen_while_ringing.extend(
            (a.customer_id, a.outcome, a.call_id, a.settled_at) for a in attempts(demo)
        ),
    ).open()

    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()

    assert seen_while_ringing == [(AARAV, None, None, None)]
    assert audit_events(demo.engine, "call_attempt.started") != []
    phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)
    phone.close()


def test_the_campaign_shows_running_while_a_call_rings_and_ready_after_the_run(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()

    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()
    assert campaign_status(demo, campaign_id) == CampaignStatus.RUNNING.value
    phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)

    assert campaign_status(demo, campaign_id) == CampaignStatus.READY.value
    phone.close()


# --- the borrower row says when someone is being called ---


def rows_being_called(demo, campaign_id: str) -> list[bool]:
    detail = demo.client.get(f"/api/campaigns/{campaign_id}").json()
    return [row["isBeingCalled"] for row in detail["borrowers"]]


def test_a_borrower_is_being_called_while_the_softphone_rings_and_not_after_it_is_declined(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    assert rows_being_called(demo, campaign_id) == [False, False]

    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()
    assert rows_being_called(demo, campaign_id) == [True, False]
    phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)

    assert rows_being_called(demo, campaign_id) == [False, False]
    phone.close()


def test_a_borrower_is_still_being_called_during_the_live_call_and_not_once_it_ends(
    make_shared_loop_app,
):
    demo = make_shared_loop_app(llm_brain=demo_reply)
    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()
        assert rows_being_called(demo, reminder.campaign_id) == [True]
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()

    assert rows_being_called(demo, reminder.campaign_id) == [False]


# --- one run at a time ---


def test_two_simultaneous_starts_give_one_accepted_and_one_run_in_progress(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: start_run(demo, campaign_id), range(2)))

    refused = [response for response in responses if response.status_code == 409]
    assert sorted(response.status_code for response in responses) == [202, 409]
    assert refused[0].json() == {
        "code": "run_in_progress",
        "message": "Another campaign run is in progress",
    }
    phone.decline(phone.wait_for_ring())
    wait_for_run_to_end(demo, campaign_id)
    assert len(attempts(demo)) == 1
    phone.close()


def test_a_run_in_progress_blocks_a_run_of_any_other_campaign(demo):
    first = create_campaign(demo, AARAV_ROW, name="First")
    second = create_campaign(demo, DIYA_ROW, name="Second")
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, first)
    ring = phone.wait_for_ring()

    response = start_run(demo, second)

    assert response.status_code == 409
    assert response.json() == {
        "code": "run_in_progress",
        "message": "Another campaign run is in progress",
    }
    assert campaign_status(demo, second) == CampaignStatus.READY.value
    phone.decline(ring)
    wait_for_run_to_end(demo, first)
    phone.close()


def test_a_new_run_can_start_once_the_previous_one_has_ended(demo):
    first = create_campaign(demo, AARAV_ROW, name="First")
    second = create_campaign(demo, DIYA_ROW, name="Second")
    start_run(demo, first)
    wait_for_run_to_end(demo, first)

    assert start_run(demo, second).status_code == 202
    wait_for_run_to_end(demo, second)


def test_the_run_engine_answers_started_then_in_progress_when_asked_twice_in_one_breath(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    engine = demo.client.app.state.run_engine

    results = demo.client.portal.call(
        lambda: [engine.start(campaign_id), engine.start(campaign_id)]
    )

    assert results == [Started(), RunInProgress()]
    phone.decline(phone.wait_for_ring())
    wait_for_run_to_end(demo, campaign_id)
    phone.close()


def test_starting_an_unknown_campaign_is_not_found(demo):
    demo.sign_in()
    engine = demo.client.app.state.run_engine

    assert demo.client.portal.call(lambda: engine.start("nope")) == CampaignNotFound()
    assert start_run(demo, "nope").status_code == 404


def test_starting_a_finished_campaign_is_refused(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    with Session(demo.engine) as db:
        campaign = db.get(Campaign, campaign_id)
        campaign.status = CampaignStatus.FINISHED
        db.add(campaign)
        db.commit()
    engine = demo.client.app.state.run_engine

    response = start_run(demo, campaign_id)

    assert demo.client.portal.call(lambda: engine.start(campaign_id)) == CampaignFinished()
    assert response.status_code == 409
    assert response.json()["code"] == "campaign_finished"
    assert attempts(demo) == []


def test_a_run_needs_a_signed_in_user(make_shared_loop_app):
    demo = make_shared_loop_app()

    assert demo.client.post("/api/campaigns/anything/run").status_code == 401


# --- ring outcomes ---

POLICY_VIOLATION = 1008


def call_socket_is_refused(demo, ticket: str, origin: str) -> bool:
    url = f"/ws/softphone?ticket={ticket}"
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        demo.client.websocket_connect(url, headers={"origin": origin}),
    ):
        pass
    return refused.value.code == POLICY_VIOLATION


def test_with_no_open_softphone_the_attempt_is_no_answer_straight_away_and_still_counts(
    make_shared_loop_app,
):
    demo = make_shared_loop_app(ring_timeout_seconds=30)
    demo.clock.now = TODAY_AT_TEN_UTC
    campaign_id = create_campaign(demo, AARAV_ROW)

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    [attempt] = attempts(demo)
    assert attempt.outcome is AttemptOutcome.NO_ANSWER
    assert attempt.detail is None
    assert attempt.call_id is None
    assert attempt.settled_at is not None
    assert borrowers(demo, campaign_id)[0].final_state is None


def test_a_declined_ring_is_no_answer(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)

    phone.decline(phone.wait_for_ring())
    wait_for_run_to_end(demo, campaign_id)

    assert [attempt.outcome for attempt in attempts(demo)] == [AttemptOutcome.NO_ANSWER]
    phone.close()


def test_a_ring_nobody_answers_times_out_as_no_answer_and_the_page_is_told_it_ended(
    make_shared_loop_app,
):
    demo = make_shared_loop_app(ring_timeout_seconds=1)
    demo.clock.now = TODAY_AT_TEN_UTC
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()

    start_run(demo, campaign_id)
    phone.wait_for_ring()
    wait_for_run_to_end(demo, campaign_id)

    assert [attempt.outcome for attempt in attempts(demo)] == [AttemptOutcome.NO_ANSWER]
    wait_until(lambda: phone.ended_rings == 1, "the page to be told the ring ended")
    phone.close()


def test_a_no_answer_attempt_is_audited_without_a_call_or_a_detail(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    [outcome] = audit_events(demo.engine, "call_attempt.outcome")
    assert outcome.call_id is None
    assert outcome.details == {
        "campaign_id": campaign_id,
        "customer_id": AARAV,
        "outcome": "no_answer",
    }


def test_a_ring_the_page_never_answered_cannot_be_answered_late(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()
    phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)

    assert call_socket_is_refused(demo, ring["ticket"], DEFAULT_ORIGIN)
    phone.close()


def test_a_ring_ticket_does_not_open_a_call_from_a_foreign_origin(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()

    assert call_socket_is_refused(demo, ring["ticket"], "http://evil.example")
    assert settled_attempts(demo) == []
    phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)
    phone.close()


def test_one_call_that_blows_up_is_failed_and_the_run_carries_on_without_logging_personal_data(
    demo, monkeypatch
):
    logs = capture_logs()
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    ringer = demo.client.app.state.ringer
    real_ring = ringer.ring
    calls = []

    def ring_that_fails_once(customer_id, open_call):
        calls.append(customer_id)
        if len(calls) == 1:
            raise RuntimeError("cust-aarav 36900 loan-cust-aarav")
        return real_ring(customer_id, open_call)

    monkeypatch.setattr(ringer, "ring", ring_that_fails_once)

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert [attempt.outcome for attempt in attempts(demo)] == [
        AttemptOutcome.FAILED,
        AttemptOutcome.NO_ANSWER,
    ]
    joined = "\n".join(logs)
    assert "RuntimeError" in joined
    assert "36900" not in joined and "loan-cust-aarav" not in joined


# --- calling hours ---


def clock_run(demo, rows, now: datetime) -> str:
    demo.clock.now = TODAY_AT_TEN_UTC
    campaign_id = create_campaign(demo, *rows)
    demo.clock.now = now
    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)
    return campaign_id


@pytest.mark.parametrize(
    ("now", "is_dialled"),
    [
        (at(2, 29), False),  # 07:59 IST
        (at(2, 30), True),  # 08:00 IST
        (at(13, 29), True),  # 18:59 IST
        (at(13, 30), False),  # 19:00 IST
    ],
)
def test_an_ist_borrower_is_dialled_from_08_00_up_to_but_not_including_19_00(demo, now, is_dialled):
    clock_run(demo, [AARAV_ROW], now)

    assert len(attempts(demo)) == (1 if is_dialled else 0)


def test_a_borrower_outside_calling_hours_gets_no_attempt_and_the_row_says_why(demo):
    campaign_id = clock_run(demo, [AARAV_ROW], at(14, 0))  # 19:30 IST

    [borrower] = borrowers(demo, campaign_id)
    detail = demo.client.get(f"/api/campaigns/{campaign_id}").json()
    [row] = detail["borrowers"]
    assert attempts(demo) == []
    assert borrower.last_skip_reason == SkipReason.OUTSIDE_CALLING_HOURS
    assert (
        row["skipReason"]
        == "Skipped: outside calling hours"
        == SKIP_LABELS[SkipReason.OUTSIDE_CALLING_HOURS]
    )
    assert row["nextEligibleIst"] == "2026-12-31T08:00:00+05:30"
    assert detail["callsMade"] == 0


def test_a_skipped_borrower_does_not_stop_the_run_from_dialling_the_next_one(demo):
    # 14:00 UTC is 19:30 in India (closed) and 18:00 in Dubai (open).
    campaign_id = clock_run(demo, [AARAV_ROW, KARAN_DUBAI_ROW], at(14, 0))

    assert [attempt.customer_id for attempt in attempts(demo)] == [KARAN]
    assert [b.last_skip_reason for b in borrowers(demo, campaign_id)] == [
        SkipReason.OUTSIDE_CALLING_HOURS,
        None,
    ]


def test_a_non_ist_borrower_is_held_to_calling_hours_in_their_own_timezone(demo):
    clock_run(demo, [KARAN_DUBAI_ROW], at(15, 0))  # 20:30 IST but 19:00 in Dubai

    assert attempts(demo) == []


def test_a_borrower_dialled_after_being_skipped_loses_the_skip_reason(demo):
    campaign_id = clock_run(demo, [AARAV_ROW], at(14, 0))
    demo.clock.now = datetime(2026, 12, 31, 5, 0, tzinfo=UTC)  # 10:30 IST the next morning

    demo.sign_in()

    assert start_run(demo, campaign_id).status_code == 202
    wait_until(lambda: len(settled_attempts(demo)) == 1, "the attempt after the skip")

    assert borrowers(demo, campaign_id)[0].last_skip_reason is None


def test_a_borrower_with_a_final_state_is_skipped_and_never_dialled(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    with Session(demo.engine) as db:
        borrower = db.get(CampaignBorrower, borrowers(demo, campaign_id)[0].id)
        borrower.final_state = FinalState.PROMISE_TO_PAY
        db.add(borrower)
        db.commit()

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert attempts(demo) == []
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.FINAL_OUTCOME
    assert campaign_status(demo, campaign_id) == CampaignStatus.FINISHED.value


# --- the demo clock ---


def test_with_a_demo_clock_offset_the_calling_hours_are_judged_on_the_shifted_clock(
    make_shared_loop_app,
):
    demo = make_shared_loop_app(demo_clock_offset_minutes=600)
    demo.clock.now = TODAY_AT_TEN_UTC  # shifted: 20:00 UTC, which is 01:30 IST
    campaign_id = create_campaign(demo, AARAV_ROW)

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert attempts(demo) == []
    assert borrowers(demo, campaign_id)[0].last_skip_reason == SkipReason.OUTSIDE_CALLING_HOURS


def test_a_negative_demo_clock_offset_can_bring_a_closed_hour_back_inside(make_shared_loop_app):
    demo = make_shared_loop_app(demo_clock_offset_minutes=-120)
    demo.clock.now = at(14, 0)  # shifted: 12:00 UTC, which is 17:30 IST
    campaign_id = create_campaign(demo, AARAV_ROW)

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert len(attempts(demo)) == 1


def test_without_a_demo_clock_offset_the_same_moment_is_inside_the_hours(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)  # 15:30 IST

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert len(attempts(demo)) == 1


def test_attempt_times_and_audit_times_follow_the_shifted_clock(make_shared_loop_app):
    demo = make_shared_loop_app(demo_clock_offset_minutes=-60)
    demo.clock.now = TODAY_AT_TEN_UTC  # shifted: 09:00 UTC, which is 14:30 IST
    campaign_id = create_campaign(demo, AARAV_ROW)

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    [attempt] = attempts(demo)
    [started] = audit_events(demo.engine, "call_attempt.started")
    assert attempt.dialled_at.replace(tzinfo=UTC) == datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
    assert started.occurred_at_ist == "2026-12-30T14:30:00+05:30"


# --- restart ---


def test_building_the_app_again_fails_the_unfinished_attempt_and_stops_the_running_campaign(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    borrower = borrowers(demo, campaign_id)[0]
    attempt_id = attempt_rules.start_attempt(
        demo.engine, demo.client.app.state.run_engine._audit, demo.clock, borrower
    )
    with Session(demo.engine) as db:
        campaign = db.get(Campaign, campaign_id)
        campaign.status = CampaignStatus.RUNNING
        db.add(campaign)
        db.commit()

    with TestClient(create_app(demo.settings, demo.clock)):
        pass

    [attempt] = attempts(demo)
    assert attempt.id == attempt_id
    assert attempt.outcome is AttemptOutcome.FAILED
    assert campaign_status(demo, campaign_id) == CampaignStatus.STOPPED.value
