"""Calling hours are judged in the borrower's own timezone just before each dial, never during a call."""

from datetime import UTC, datetime

import pytest

from callpilot.collections.contact_rules import SkipReason
from callpilot.collections.models import CampaignStatus
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    FakeSoftphone,
    ReminderCall,
    attempts,
    borrowers,
    campaign_status,
    create_campaign,
    start_run,
    wait_for_run_to_end,
)

DIYA = "cust-diya"
DIYA_ROW = "cust-diya,loan-cust-diya,12500,2026-12-01,"
AARAV_IN_DUBAI = "cust-aarav,loan-cust-aarav,36900.00,2026-11-05,Asia/Dubai"


def utc(hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, 30, hour, minute, second, tzinfo=UTC)


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app(ring_timeout_seconds=30, llm_brain=demo_reply)
    app.clock.now = TODAY_AT_TEN_UTC
    return app


# 08:00 and 19:00 in India are 02:30 and 13:30 UTC; in Dubai (UTC+4) they are 04:00 and 15:00 UTC.
@pytest.mark.parametrize(
    ("row", "now", "is_dialled"),
    [
        (AARAV_ROW, utc(2, 29, 59), False),  # 07:59:59 IST
        (AARAV_ROW, utc(2, 30, 0), True),  # 08:00:00 IST
        (AARAV_ROW, utc(13, 29, 59), True),  # 18:59:59 IST
        (AARAV_ROW, utc(13, 30, 0), False),  # 19:00:00 IST
        (AARAV_IN_DUBAI, utc(3, 59, 59), False),  # 07:59:59 Dubai
        (AARAV_IN_DUBAI, utc(4, 0, 0), True),  # 08:00:00 Dubai
        (AARAV_IN_DUBAI, utc(14, 59, 59), True),  # 18:59:59 Dubai
        (AARAV_IN_DUBAI, utc(15, 0, 0), False),  # 19:00:00 Dubai
    ],
    ids=[
        "ist-07:59:59-skipped",
        "ist-08:00:00-dialled",
        "ist-18:59:59-dialled",
        "ist-19:00:00-skipped",
        "dubai-07:59:59-skipped",
        "dubai-08:00:00-dialled",
        "dubai-18:59:59-dialled",
        "dubai-19:00:00-skipped",
    ],
)
def test_a_borrower_is_dialled_from_08_00_up_to_but_not_including_19_00_local_time(
    demo, row, now, is_dialled
):
    campaign_id = create_campaign(demo, row)
    demo.clock.now = now
    demo.sign_in()

    start_run(demo, campaign_id)
    wait_for_run_to_end(demo, campaign_id)

    assert len(attempts(demo)) == (1 if is_dialled else 0)
    expected_skip = None if is_dialled else SkipReason.OUTSIDE_CALLING_HOURS
    assert borrowers(demo, campaign_id)[0].last_skip_reason == expected_skip


def test_the_hours_are_checked_again_just_before_each_dial_not_once_for_the_whole_run(demo):
    campaign_id = create_campaign(demo, AARAV_ROW, DIYA_ROW)
    aarav_phone, diya_phone = FakeSoftphone(demo, AARAV).open(), FakeSoftphone(demo, DIYA).open()
    demo.clock.now = utc(13, 29, 59)  # 18:59:59 IST: Aarav is still in hours
    start_run(demo, campaign_id)
    ring = aarav_phone.wait_for_ring()

    demo.clock.now = utc(13, 30, 0)  # 19:00:00 IST by the time Aarav's ring ends
    aarav_phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)

    assert [attempt.customer_id for attempt in attempts(demo)] == [AARAV]
    assert diya_phone.rings == []
    assert [b.last_skip_reason for b in borrowers(demo, campaign_id)] == [
        None,
        SkipReason.OUTSIDE_CALLING_HOURS,
    ]
    aarav_phone.close()
    diya_phone.close()


def test_a_call_that_started_at_18_58_is_not_cut_off_at_19_00_and_is_recorded_in_full(demo):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    demo.clock.now = utc(13, 28)  # 18:58 IST
    start_run(demo, campaign_id)

    with phone.answer(phone.wait_for_ring()) as call:
        reminder = ReminderCall(demo, call, campaign_id, phone)
        reminder.agree_to_recording()
        demo.clock.now = utc(13, 31)  # 19:01 IST, mid-call
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()

    [attempt] = attempts(demo)
    assert (attempt.outcome, attempt.detail) == (
        AttemptOutcome.CONNECTED,
        OutcomeDetail.NOT_AVAILABLE,
    )
    assert "another time" in reminder.ai_lines()[-1]
    assert campaign_status(demo, campaign_id) == CampaignStatus.READY.value
    phone.close()
