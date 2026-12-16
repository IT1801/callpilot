from datetime import date

import pytest

from callpilot.conversation import lines
from callpilot.conversation.answers import format_date, format_rupees
from callpilot.conversation.states import CallState
from tests.support import (
    AARAV_DATE_OF_BIRTH,
    AARAV_LAST_FOUR,
    DIYA_DATE_OF_BIRTH,
    DIYA_LAST_FOUR,
    ToolBench,
    verified_bench,
)

AARAV_FIRST_THREE = [
    {
        "date": "27 February 2026",
        "description": "Swiggy order",
        "amount": "₹549.00",
        "type": "debit",
    },
    {
        "date": "25 February 2026",
        "description": "Salary credit",
        "amount": "₹85,000.00",
        "type": "credit",
    },
    {
        "date": "22 February 2026",
        "description": "Electricity bill",
        "amount": "₹1,840.50",
        "type": "debit",
    },
]


@pytest.fixture
def aarav(seeded_engine) -> ToolBench:
    return verified_bench(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)


# --- rupee and date wording ---


@pytest.mark.parametrize(
    ("paise", "spoken"),
    [
        (0, "₹0.00"),
        (5, "₹0.05"),
        (99, "₹0.99"),
        (100, "₹1.00"),
        (125_075, "₹1,250.75"),
        (99_999, "₹999.99"),
        (1_000_000, "₹10,000.00"),
        (12_435_050, "₹1,24,350.50"),
        (10_000_000, "₹1,00,000.00"),
        (1_000_000_000, "₹1,00,00,000.00"),
        (-125_075, "-₹1,250.75"),
    ],
)
def test_amounts_use_rupees_with_indian_digit_grouping_and_two_decimals(paise, spoken):
    assert format_rupees(paise) == spoken


def test_dates_are_spelled_with_the_month_name_and_no_leading_zero():
    assert format_date(date(2026, 3, 5)) == "5 March 2026"


# --- balance ---


def test_balance_is_the_available_balance_in_indian_rupees(aarav):
    assert aarav.run("get_balance").result == {"available_balance": "₹1,24,350.50"}


def test_balance_is_for_the_customer_the_call_is_as(seeded_engine):
    rohan = verified_bench(seeded_engine, "cust-rohan", "1985-01-05", "2095")

    assert rohan.run("get_balance").result == {"available_balance": "₹1,250.75"}


def test_an_account_answer_is_data_for_the_model_not_a_line_the_agent_speaks_verbatim(aarav):
    assert aarav.run("get_balance").say is None


# --- transactions ---


def test_the_last_three_transactions_are_read_with_date_description_amount_and_direction(aarav):
    answer = aarav.run("get_recent_transactions").result

    assert answer["transactions"] == AARAV_FIRST_THREE


def test_after_the_first_three_the_agent_is_told_two_more_are_available(aarav):
    assert aarav.run("get_recent_transactions").result["more_available"] == 2


def test_asking_for_more_gives_the_next_two_transactions(aarav):
    answer = aarav.run("get_recent_transactions", more=True).result

    assert [t["description"] for t in answer["transactions"]] == [
        "ATM withdrawal",
        "UPI from Neha Mehta",
    ]
    assert answer["more_available"] == 0


def test_no_more_than_five_transactions_are_ever_available_even_if_the_customer_has_six(aarav):
    first = aarav.run("get_recent_transactions").result["transactions"]
    more = aarav.run("get_recent_transactions", more=True).result["transactions"]

    assert len(first) + len(more) == 5
    assert "Amazon purchase" not in {t["description"] for t in first + more}


def test_more_is_only_honoured_when_the_model_passes_a_real_true(aarav):
    answer = aarav.run("get_recent_transactions", more="true").result

    assert [t["description"] for t in answer["transactions"]] == [
        "Swiggy order",
        "Salary credit",
        "Electricity bill",
    ]


def test_with_fewer_than_three_transactions_the_ones_that_exist_are_read(seeded_engine):
    diya = verified_bench(seeded_engine, "cust-diya", DIYA_DATE_OF_BIRTH, DIYA_LAST_FOUR)

    answer = diya.run("get_recent_transactions").result

    assert [t["description"] for t in answer["transactions"]] == [
        "Grocery store",
        "Freelance payment",
    ]
    assert answer["more_available"] == 0
    assert "note" not in answer


def test_with_no_transactions_the_answer_says_there_are_none(seeded_engine):
    rohan = verified_bench(seeded_engine, "cust-rohan", "1985-01-05", "2095")

    answer = rohan.run("get_recent_transactions").result

    assert answer["transactions"] == []
    assert answer["note"] == "There are no transactions to read."


def test_with_exactly_five_transactions_all_of_them_can_be_read(seeded_engine):
    ishita = verified_bench(seeded_engine, "cust-ishita", "1994-11-30", "9918")

    first = ishita.run("get_recent_transactions").result
    more = ishita.run("get_recent_transactions", more=True).result

    assert len(first["transactions"]) + len(more["transactions"]) == 5
    assert first["more_available"] == 2


# --- EMI ---


def test_next_emi_gives_the_due_date_and_amount(aarav):
    assert aarav.run("get_next_emi").result == {
        "next_emi_due_date": "5 March 2026",
        "amount": "₹18,450.00",
    }


def test_a_customer_with_no_loan_is_told_there_is_no_emi_due(seeded_engine):
    rohan = verified_bench(seeded_engine, "cust-rohan", "1985-01-05", "2095")

    answer = rohan.run("get_next_emi").result

    assert answer == {"note": "The customer has no active loan, so no EMI is due."}


def test_a_closed_loan_is_treated_as_no_active_loan(seeded_engine):
    ishita = verified_bench(seeded_engine, "cust-ishita", "1994-11-30", "9918")

    answer = ishita.run("get_next_emi").result

    assert answer == {"note": "The customer has no active loan, so no EMI is due."}


# --- out of scope and handover ---


def test_a_question_outside_the_three_topics_gets_the_fixed_cannot_help_line_offering_a_person(
    aarav,
):
    outcome = aarav.run("decline_out_of_scope")

    assert outcome.say == lines.CANNOT_HELP_OFFER_PERSON
    assert "person" in outcome.say


def test_declining_before_verification_uses_the_same_fixed_line(seeded_engine):
    outcome = ToolBench(seeded_engine).run("decline_out_of_scope")

    assert outcome.say == lines.CANNOT_HELP_OFFER_PERSON


def test_declining_does_not_end_the_call_or_change_the_state(aarav):
    aarav.run("decline_out_of_scope")

    assert aarav.session.state is CallState.T1_VERIFIED
    assert aarav.run("get_balance").result == {"available_balance": "₹1,24,350.50"}


def test_asking_for_a_person_moves_the_call_to_awaiting_a_human_with_the_fixed_line(aarav):
    outcome = aarav.run("request_human")

    assert outcome.say == lines.CONNECTING_TO_PERSON
    assert aarav.session.state is CallState.AWAITING_HUMAN
