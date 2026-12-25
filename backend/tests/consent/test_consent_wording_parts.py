"""The inbound opening is built from two parts, and the spoken words stay exactly as they were."""

from callpilot.consent.script import (
    CONSENT_WORDING,
    DISCLOSURE_AND_CONSENT_QUESTION,
    INBOUND_GREETING,
)
from callpilot.conversation.session import CallSession

OPENING_AS_SPOKEN_BEFORE_THE_SPLIT = (
    "Welcome to Nova Bank. I'm CallPilot, an AI assistant. "
    "This call is recorded and transcribed for quality and security. "
    "Do you agree to continue? Please say yes or no."
)


def test_the_inbound_greeting_followed_by_the_disclosure_is_the_consent_wording():
    assert INBOUND_GREETING + DISCLOSURE_AND_CONSENT_QUESTION == CONSENT_WORDING


def test_the_consent_wording_is_word_for_word_what_callers_heard_before_the_split():
    assert CONSENT_WORDING == OPENING_AS_SPOKEN_BEFORE_THE_SPLIT


def test_an_inbound_call_opens_with_the_unchanged_consent_wording():
    session = CallSession(call_id="call-1", customer_id="cust-aarav")

    assert session.opening().text == OPENING_AS_SPOKEN_BEFORE_THE_SPLIT


def test_the_disclosure_part_discloses_recording_and_asks_for_a_yes_or_no():
    assert DISCLOSURE_AND_CONSENT_QUESTION.startswith("This call is recorded and transcribed")
    assert DISCLOSURE_AND_CONSENT_QUESTION.endswith("Please say yes or no.")
