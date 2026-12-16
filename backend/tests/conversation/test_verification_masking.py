from datetime import date

import pytest

from callpilot.consent import script
from callpilot.conversation import lines
from callpilot.conversation.masking import (
    MASK,
    mask_exact_values,
    mask_turn_text,
    mask_verification_values_in,
)
from callpilot.conversation.models import Speaker


@pytest.mark.parametrize(
    "spoken",
    [
        "12 April 1988",
        "12th of April 1988",
        "April 12, 1988",
        "12/04/1988",
        "12-04-1988",
        "12.4.1988",
        "1988-04-12",
        "12 Apr 88",
    ],
)
def test_a_spoken_date_of_birth_is_masked_in_whatever_written_form_it_arrives(spoken):
    masked = mask_verification_values_in(f"my date of birth is {spoken}")

    assert masked == f"my date of birth is {MASK}"


def test_spoken_last_four_digits_are_masked_and_the_surrounding_words_kept():
    assert mask_verification_values_in("the last four are 4821.") == f"the last four are {MASK}."


def test_both_values_in_one_sentence_are_masked():
    masked = mask_verification_values_in("born 12 April 1988 and the digits are 4821")

    assert "1988" not in masked and "4821" not in masked


def test_a_full_account_number_volunteered_early_leaves_no_digits_readable():
    masked = mask_verification_values_in("my account is 501200004821")

    assert "5012" not in masked and "0000" not in masked


def test_text_without_verification_values_is_left_alone():
    assert mask_verification_values_in("what is my balance") == "what is my balance"


# --- when a customer turn is masked ---


def test_every_customer_turn_is_fully_masked_while_verification_is_being_collected():
    masked = mask_turn_text("anything at all", Speaker.CUSTOMER, is_collecting_verification=True)

    assert masked == MASK


def test_values_volunteered_before_verification_starts_are_masked_when_the_caller_is_unverified():
    masked = mask_turn_text(
        "balance please, I'm born 12 April 1988, digits 4821",
        Speaker.CUSTOMER,
        is_collecting_verification=False,
        redact_verification_values=True,
    )

    assert "1988" not in masked and "4821" not in masked
    assert masked.startswith("balance please")


def test_values_said_after_a_failed_verification_are_still_masked_for_an_unverified_caller():
    masked = mask_turn_text(
        "ok it is 1988-04-12 and 4821",
        Speaker.CUSTOMER,
        is_collecting_verification=False,
        redact_verification_values=True,
    )

    assert "1988" not in masked and "4821" not in masked


def test_a_verified_callers_ordinary_numbers_are_not_blanked():
    spoken = "read my transaction from 27 February 2026 again"

    masked = mask_turn_text(
        spoken, Speaker.CUSTOMER, is_collecting_verification=False, redact_verification_values=False
    )

    assert masked == spoken


def test_the_agents_own_account_data_sentences_keep_their_dates():
    spoken = "27 February 2026, Swiggy order, ₹549.00 debit."

    assert mask_turn_text(spoken, Speaker.AI, is_collecting_verification=False) == spoken


def test_a_date_of_birth_said_with_spaces_only_is_fully_masked():
    masked = mask_verification_values_in("my date of birth is 12 04 1988")

    assert "12" not in masked and "04" not in masked


@pytest.mark.parametrize(
    "spoken",
    ["twelve April nineteen eighty eight", "four eight two one", "4 8 2 1"],
)
def test_values_spoken_as_words_or_single_digits_are_masked_before_verification(spoken):
    masked = mask_turn_text(
        spoken, Speaker.CUSTOMER, is_collecting_verification=False, redact_verification_values=True
    )

    assert masked != spoken


@pytest.mark.parametrize(
    "spoken",
    [
        "12 04 1988",
        "4 8 2 1",
        "4-8-2-1",
        "four eight two one",
        "twelve April nineteen eighty eight",
        "double four two one",
        "12th of April",
    ],
)
def test_every_way_of_saying_a_date_or_digits_is_masked_while_unverified(spoken):
    masked = mask_turn_text(
        f"it is {spoken} thanks",
        Speaker.CUSTOMER,
        is_collecting_verification=False,
        redact_verification_values=True,
    )

    assert masked == f"it is {MASK} thanks"


@pytest.mark.parametrize("ordinary", ["I have two cards", "may I ask something", "I may be late"])
def test_ordinary_sentences_with_a_stray_number_word_or_month_are_left_alone(ordinary):
    assert mask_verification_values_in(ordinary) == ordinary


def test_a_full_account_number_still_reads_as_the_masked_account_form():
    assert mask_verification_values_in("my account is 501200004821") == "my account is XXXX 4821"


def test_a_spaced_account_number_still_reads_as_the_masked_account_form():
    assert mask_verification_values_in("it is 5012 0000 4821") == "it is XXXX 4821"


def test_the_whole_first_sentence_with_both_values_in_words_leaves_nothing_readable():
    masked = mask_verification_values_in(
        "my birthday is twelve April nineteen eighty eight and digits four eight two one"
    )

    assert masked == f"my birthday is {MASK} and digits {MASK}"


# --- the exact values the agent heard ---


def test_the_exact_date_and_digits_read_by_the_agent_are_masked_wherever_they_appear():
    masked = mask_exact_values(
        "born 12 April 1988, digits 4 8 2 1", date(1988, 4, 12), last_four="4821"
    )

    assert masked == f"born {MASK}, digits {MASK}"


def test_the_exact_digits_run_together_are_masked_too():
    assert (
        mask_exact_values("digits 4821 thanks", None, last_four="4821") == f"digits {MASK} thanks"
    )


def test_text_that_is_not_one_of_the_heard_values_is_left_alone_by_the_exact_mask():
    text = "what is my balance, I have 2 cards"

    assert mask_exact_values(text, date(1988, 4, 12), last_four="4821") == text


def test_nothing_is_masked_when_nothing_was_heard():
    assert mask_exact_values("12 April 1988", None, None) == "12 April 1988"


# --- the agent's own words ---


@pytest.mark.parametrize("echoed", ["12 April 1988", "4821", "1988-04-12"])
def test_the_agent_echoing_a_value_before_verification_is_masked(echoed):
    masked = mask_turn_text(
        f"Thanks, I heard {echoed}.",
        Speaker.AI,
        is_collecting_verification=False,
        redact_verification_values=True,
    )

    assert masked == f"Thanks, I heard {MASK}."


def test_the_agents_fixed_lines_that_mention_digits_are_not_blanked():
    spoken = "Thank you. And the last 4 digits of your account number?"

    masked = mask_turn_text(
        spoken, Speaker.AI, is_collecting_verification=False, redact_verification_values=True
    )

    assert masked == spoken


@pytest.mark.parametrize(
    "line",
    [
        value
        for module in (lines, script)
        for name, value in vars(module).items()
        if name.isupper() and isinstance(value, str)
    ],
)
def test_none_of_the_agents_fixed_lines_is_altered_by_masking_before_verification(line):
    masked = mask_turn_text(
        line, Speaker.AI, is_collecting_verification=False, redact_verification_values=True
    )

    assert masked == line


# --- dates and digits run together ---


@pytest.mark.parametrize("run_together", ["12041988", "19880412"])
def test_a_date_of_birth_said_as_one_run_of_digits_is_wholly_masked_while_unverified(run_together):
    masked = mask_verification_values_in(f"born {run_together}")

    assert masked == f"born {MASK}"


def test_the_whole_first_sentence_with_a_run_together_date_leaves_nothing_readable():
    masked = mask_verification_values_in("balance please, born 12041988, last four 4821")

    assert "1204" not in masked and "1988" not in masked and "4821" not in masked
    assert masked.startswith("balance please, born ")


@pytest.mark.parametrize("run_together", ["12041988", "19880412"])
def test_the_exact_mask_hides_a_run_together_date_in_either_order(run_together):
    assert mask_exact_values(f"born {run_together}", date(1988, 4, 12), None) == f"born {MASK}"


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        ("my account is 501200004821", "my account is XXXX 4821"),
        ("my account is 5012000048211", "my account is XXXX 8211"),
        ("it is 123456789", "it is XXXX 6789"),
        ("call 9876543210", "call XXXX 3210"),
    ],
)
def test_runs_of_nine_or_more_digits_are_still_read_as_an_account_number_not_a_date(
    spoken, expected
):
    assert mask_verification_values_in(spoken) == expected


def test_an_already_masked_account_number_is_left_as_it_is():
    assert mask_verification_values_in("account XXXX 4821 ok") == "account XXXX 4821 ok"


def test_a_verified_callers_long_numbers_are_not_blanked_beyond_account_numbers():
    spoken = "I paid 12345678 rupees on 12041988"

    masked = mask_turn_text(
        spoken, Speaker.CUSTOMER, is_collecting_verification=False, redact_verification_values=False
    )

    assert masked == spoken


@pytest.mark.parametrize("digits", ["12345", "123456", "1234567", "12345678"])
def test_runs_of_five_to_eight_digits_are_masked_while_unverified(digits):
    assert mask_verification_values_in(f"it is {digits} ok") == f"it is {MASK} ok"
