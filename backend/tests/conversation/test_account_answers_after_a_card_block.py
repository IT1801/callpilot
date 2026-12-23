"""A fully verified (T2) caller keeps the balance, transactions and EMI answers, before and after a block."""

import pytest

from tests.card_choice_support import ChoiceBench


@pytest.fixture
def aarav_after_blocking_a_card(seeded_engine) -> ChoiceBench:
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.block("the credit one")
    return bench


def test_after_a_block_the_caller_hears_their_balance(aarav_after_blocking_a_card):
    outcome = aarav_after_blocking_a_card.run("get_balance")

    assert "error" not in outcome.result
    assert "1,24,350.50" in str(outcome.result)


def test_after_a_block_the_caller_hears_their_recent_transactions(aarav_after_blocking_a_card):
    outcome = aarav_after_blocking_a_card.run("get_recent_transactions")

    descriptions = [item["description"] for item in outcome.result["transactions"]]
    assert descriptions[:3] == ["Swiggy order", "Salary credit", "Electricity bill"]


def test_after_a_block_the_caller_hears_more_transactions_when_they_ask(
    aarav_after_blocking_a_card,
):
    outcome = aarav_after_blocking_a_card.run("get_recent_transactions", more=True)

    assert [item["description"] for item in outcome.result["transactions"]] == [
        "ATM withdrawal",
        "UPI from Neha Mehta",
    ]


def test_after_a_block_the_caller_hears_their_next_emi_due_date(aarav_after_blocking_a_card):
    outcome = aarav_after_blocking_a_card.run("get_next_emi")

    assert "error" not in outcome.result
    assert "2026-03-05" in str(outcome.result) or "5 March" in str(outcome.result)


def test_at_the_card_question_before_any_block_the_account_answers_already_work(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()

    assert "error" not in bench.run("get_balance").result
    assert "error" not in bench.run("get_recent_transactions").result
    assert "error" not in bench.run("get_next_emi").result


def test_after_declining_a_block_the_account_answers_still_work(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.choose("debit")
    bench.session.handle_utterance("no")

    assert "error" not in bench.run("get_balance").result


def test_a_caller_with_no_active_card_still_gets_their_balance(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-rohan")
    bench.at_the_card_question()

    assert "error" not in bench.run("get_balance").result
