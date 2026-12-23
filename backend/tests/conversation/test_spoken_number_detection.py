"""Spotting a code said aloud, in the shapes Sarvam speech-to-text produces."""

import pytest

from callpilot.conversation.masking import MASK, contains_spoken_number_run, mask_turn_text
from callpilot.conversation.models import Speaker

SPOKEN_CODES = [
    "482193",
    "4 8 2 1 9 3",
    "4, 8, 2, 1, 9, 3",
    "4-8-2-1-9-3",
    "482 193",
    "my code is 482193",
    "four eight two one nine three",
    "Four eight two one nine three.",
    "four eight two, one nine three",
    "oh four two nine one eight",
    "double four eight two one nine",
    "forty eight twenty one ninety three",
    "the code is four eight two one nine three",
    "four eight two",
]

NOT_CODES = [
    "I lost my card",
    "my card was stolen",
    "yes",
    "please send it again",
    "I did not get any text",
    "I have one card",
    "hold on for two minutes",
    "how do I type it",
    "",
]


@pytest.mark.parametrize("text", SPOKEN_CODES)
def test_a_code_said_in_a_form_speech_to_text_produces_is_detected(text):
    assert contains_spoken_number_run(text) is True


@pytest.mark.parametrize("text", NOT_CODES)
def test_ordinary_speech_is_not_taken_for_a_code(text):
    assert contains_spoken_number_run(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "4. 8. 2. 1. 9. 3.",
        "Four. Eight. Two. One. Nine. Three.",
        "four... eight... two",
        "four…eight…two",
    ],
)
def test_a_code_transcribed_one_digit_per_sentence_is_detected(text):
    assert contains_spoken_number_run(text) is True


def test_a_customer_turn_while_waiting_for_the_passcode_is_stored_with_the_digits_masked():
    stored = mask_turn_text(
        "my code is four eight two one nine three",
        Speaker.CUSTOMER,
        is_collecting_verification=False,
        redact_verification_values=True,
    )

    assert stored == f"my code is {MASK}"


def test_spoken_digits_are_replaced_by_the_mask_not_dropped_silently():
    stored = mask_turn_text("482193", Speaker.CUSTOMER, False, redact_verification_values=True)

    assert stored == MASK


@pytest.mark.parametrize(
    ("text", "stored"),
    [
        ("4. 8. 2. 1. 9. 3.", f"{MASK}."),
        ("Four. Eight. Two. One. Nine. Three.", f"{MASK}."),
        ("four... eight... two", MASK),
        ("my code is 4. 8. 2. 1. 9. 3.", f"my code is {MASK}."),
        ("I have 2 cards", "I have 2 cards"),
        ("I lost it. Please block it.", "I lost it. Please block it."),
        ("it cost 1.5 lakh", "it cost 1.5 lakh"),
    ],
)
def test_a_code_transcribed_one_digit_per_sentence_is_stored_masked(text, stored):
    assert mask_turn_text(text, Speaker.CUSTOMER, False, redact_verification_values=True) == stored


@pytest.mark.parametrize(
    "text",
    [
        "my code is 4.8.2.1.9.3",
        "482.193",
        "4/8/2/1/9/3",
        "4_8_2_1_9_3",
        "4;8;2;1;9;3",
        "it's 482",
        "my code starts with 4 8 2",
    ],
)
def test_digits_joined_by_punctuation_or_a_partial_code_are_detected_while_waiting_for_the_code(
    text,
):
    assert contains_spoken_number_run(text) is True


@pytest.mark.parametrize(
    ("text", "stored"),
    [
        ("my code is 4.8.2.1.9.3", f"my code is {MASK}"),
        ("482.193", MASK),
        ("it's 482", f"it's {MASK}"),
        ("4/8/2/1/9/3 is the code", f"{MASK} is the code"),
        ("I have 2 cards", "I have 2 cards"),
        ("it cost 1.5 lakh", "it cost 1.5 lakh"),
    ],
)
def test_digits_joined_by_punctuation_are_stored_masked_while_waiting_for_the_code(text, stored):
    assert mask_turn_text(text, Speaker.CUSTOMER, False, is_awaiting_passcode=True) == stored


@pytest.mark.parametrize("text", ["it cost 1.5 lakh", "it is 482", "I have 2 cards"])
def test_outside_the_passcode_step_decimals_and_short_digit_runs_are_left_alone(text):
    stored = mask_turn_text(text, Speaker.CUSTOMER, False, redact_verification_values=True)

    assert stored == text


def test_outside_the_passcode_step_a_dotted_run_of_digits_is_not_treated_as_a_code():
    stored = mask_turn_text("4.8.2.1.9.3", Speaker.CUSTOMER, False, redact_verification_values=True)

    assert stored == "4.8.2.1.9.3"


def test_the_ai_turn_is_not_touched_by_passcode_masking():
    stored = mask_turn_text("a 6-digit code to 482", Speaker.AI, False, is_awaiting_passcode=True)

    assert stored == "a 6-digit code to 482"
