"""An inbound demo call opens and works whether a campaign run is ringing or on a call."""

import pytest

from callpilot.consent.script import AFTER_AGREEMENT, CONSENT_WORDING
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import (
    AARAV,
    AARAV_ROW,
    TODAY_AT_TEN_UTC,
    FakeSoftphone,
    attempts,
    campaign_status,
    create_campaign,
    reminder_call,
    start_run,
    wait_for_run_to_end,
)
from tests.support import demo_call

DIYA = "cust-diya"


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app(ring_timeout_seconds=30, llm_brain=demo_reply)
    app.clock.now = TODAY_AT_TEN_UTC
    return app


@pytest.mark.parametrize(
    "inbound_customer", [DIYA, AARAV], ids=["another-customer", "same-customer"]
)
def test_an_inbound_call_opens_and_is_answered_while_the_run_is_ringing(demo, inbound_customer):
    campaign_id = create_campaign(demo, AARAV_ROW)
    phone = FakeSoftphone(demo, AARAV).open()
    start_run(demo, campaign_id)
    ring = phone.wait_for_ring()

    with demo_call(demo, inbound_customer) as inbound:
        inbound.say("yes")
        inbound.wait_for_transcript(3)

    assert inbound.spoken_texts("ai") == [CONSENT_WORDING, AFTER_AGREEMENT]
    assert campaign_status(demo, campaign_id) == "running"
    phone.decline(ring)
    wait_for_run_to_end(demo, campaign_id)
    assert [attempt.customer_id for attempt in attempts(demo)] == [AARAV]
    phone.close()


@pytest.mark.parametrize(
    "inbound_customer", [DIYA, AARAV], ids=["another-customer", "same-customer"]
)
def test_an_inbound_call_opens_and_is_answered_while_the_run_has_a_call_in_progress(
    demo, inbound_customer
):
    with reminder_call(demo) as reminder:
        reminder.agree_to_recording()

        with demo_call(demo, inbound_customer) as inbound:
            inbound.say("yes")
            inbound.wait_for_transcript(3)

        assert inbound.spoken_texts("ai") == [CONSENT_WORDING, AFTER_AGREEMENT]
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()

    assert campaign_status(demo, reminder.campaign_id) == "ready"
    assert [attempt.customer_id for attempt in attempts(demo)] == [AARAV]
