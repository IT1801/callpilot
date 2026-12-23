"""A caller whose code did not arrive says so in their own words, and gets a new code.

The whole call runs as text through the production gates with the offline fake model.
"""

import pytest

from callpilot.conversation import lines
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Tier
from tests.card_support import DIYA_DETAILS_SAID
from tests.text_call import TextCall, fake_model

WAYS_OF_SAYING_IT_DID_NOT_ARRIVE = [
    "the code didn't arrive",
    "I didn't get the text",
    "send it again",
    "I haven't received anything",
    "please send a new code",
]


@pytest.fixture
def call(seeded_engine) -> TextCall:
    text_call = TextCall(seeded_engine, fake_model)
    text_call.caller_says("I lost my card")
    text_call.caller_says(DIYA_DETAILS_SAID)
    assert text_call.session.state is CallState.AWAITING_PASSCODE
    return text_call


@pytest.mark.parametrize("said", WAYS_OF_SAYING_IT_DID_NOT_ARRIVE)
def test_saying_the_code_did_not_arrive_sends_a_new_code(call, said):
    call.caller_says(said)

    assert call.tools_called[-1] == "resend_passcode"
    assert call.spoken[-1] == lines.SENT_NEW_CODE
    assert len(call.outbox.newest_first("cust-diya")) == 2


def test_the_new_code_is_the_one_that_works(call):
    call.caller_says("the code didn't arrive")

    call.caller_types_code_from_the_text_message()

    assert call.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert call.session.tier is Tier.T2


def test_the_caller_is_still_waiting_for_a_code_after_the_new_one_is_sent(call):
    call.caller_says("send it again")

    assert call.session.state is CallState.AWAITING_PASSCODE
    assert call.session.is_waiting_for_a_code


def test_asking_for_a_code_a_second_time_connects_a_person_and_sends_nothing(call):
    call.caller_says("the code didn't arrive")
    call.caller_says("it still didn't arrive, send it again")

    assert call.spoken[-1] == lines.NO_MORE_CODES
    assert call.session.state is CallState.AWAITING_HUMAN
    assert len(call.outbox.newest_first("cust-diya")) == 2
