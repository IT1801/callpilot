"""Spotting a caller who asks for a new code, even when they open with "no"."""

import pytest

from callpilot.conversation.resend_request import asks_for_a_new_code

ASKS_FOR_A_NEW_CODE = [
    "No, it did not arrive",
    "no I did not get it, send another",
    "No, I never got the first one",
    "the code didn't arrive",
    "I didn't get the text",
    "it never came",
    "I haven't received it",
    "not received",
    "send another",
    "send it again",
    "can I have a new code",
    "please resend it",
    "No, it didn't arrive",
    "I didn\u2019t get the code",
    "I didn't get that code",
    "didn't get it",
]

DOES_NOT_ASK_FOR_A_NEW_CODE = [
    "no",
    "no thanks",
    "nope",
    "don't send it",
    "yes",
    "yes please",
    "I don't want a new code",
    "no need to send it again",
    "hmm",
    "why did it expire",
    "",
]

MISHEARD_THE_AGENT = [
    "I didn't get that",
    "didn't catch that",
    "pardon",
    "sorry?",
    "sorry, what",
    "come again",
]


@pytest.mark.parametrize("text", ASKS_FOR_A_NEW_CODE)
def test_saying_the_code_did_not_come_or_asking_for_another_is_a_request(text):
    assert asks_for_a_new_code(text) is True


@pytest.mark.parametrize("text", DOES_NOT_ASK_FOR_A_NEW_CODE)
def test_a_plain_answer_or_a_refusal_is_not_a_request(text):
    assert asks_for_a_new_code(text) is False


@pytest.mark.parametrize("text", MISHEARD_THE_AGENT)
def test_not_hearing_the_agent_is_not_a_request_for_a_new_code(text):
    assert asks_for_a_new_code(text) is False
