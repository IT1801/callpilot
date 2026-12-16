import pytest

from callpilot.conversation.masking import (
    MASK,
    mask_account_number,
    mask_account_numbers_in,
    mask_phone,
    mask_turn_text,
)
from callpilot.conversation.models import Speaker


def test_account_number_shows_only_last_four_digits():
    assert mask_account_number("501200004821") == "XXXX 4821"


def test_phone_hides_the_middle_group_and_keeps_country_code_and_last_digits():
    assert mask_phone("+91 98765 43210") == "+91 ••••• 43210"


@pytest.mark.parametrize(
    "spoken",
    [
        "my account is 501200004821",
        "my account is 5012 0000 4821",
        "my account is 5012-0000-4821",
    ],
)
def test_long_account_numbers_in_text_are_masked(spoken):
    assert mask_account_numbers_in(spoken).endswith("XXXX 4821")
    assert "50120000" not in mask_account_numbers_in(spoken)


def test_text_around_an_account_number_is_kept():
    masked = mask_account_numbers_in("Is 501200004821 the right one, please?")

    assert masked == "Is XXXX 4821 the right one, please?"


def test_every_account_number_in_one_message_is_masked():
    masked = mask_account_numbers_in("from 501200004821 to 501200007364")

    assert masked == "from XXXX 4821 to XXXX 7364"


def test_short_digit_runs_are_left_alone():
    assert mask_account_numbers_in("I have 3 cards and 4821 rupees") == (
        "I have 3 cards and 4821 rupees"
    )


def test_customer_turn_while_collecting_verification_is_fully_masked():
    masked = mask_turn_text("14 March 1990", Speaker.CUSTOMER, is_collecting_verification=True)

    assert masked == MASK


def test_ai_turn_while_collecting_verification_is_kept_readable():
    text = "Please tell me your date of birth."

    masked = mask_turn_text(text, Speaker.AI, is_collecting_verification=True)

    assert masked == text


def test_customer_turn_outside_verification_keeps_words_but_masks_account_numbers():
    masked = mask_turn_text(
        "what is the balance of 501200004821", Speaker.CUSTOMER, is_collecting_verification=False
    )

    assert masked == "what is the balance of XXXX 4821"


def test_supervisor_turn_masks_account_numbers_even_during_verification():
    masked = mask_turn_text("account 501200004821", Speaker.SUPERVISOR, True)

    assert masked == "account XXXX 4821"
