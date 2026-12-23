"""What start_card_block does at each tier, and what is written down about it."""

import pytest

from callpilot.banking.models import CardStatus
from callpilot.conversation import lines
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Tier
from tests.card_support import CardBench, audit_events, card_rows


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


def test_a_lost_card_report_before_verification_says_the_caller_must_be_verified_first(bench):
    outcome = bench.ask_to_block("lost")

    assert outcome.say == lines.VERIFY_BEFORE_BLOCKING
    assert bench.session.state is CallState.COLLECTING_VERIFICATION
    assert bench.session.tier is Tier.T0


def test_the_report_before_verification_sends_no_passcode(bench):
    bench.ask_to_block("lost")

    assert bench.texts == []


@pytest.mark.parametrize("customer_id", ["cust-diya", "cust-rohan", "cust-aarav"])
def test_before_verification_the_reply_is_the_same_whether_or_not_the_customer_has_a_card(
    seeded_engine, customer_id
):
    outcome = CardBench(seeded_engine, customer_id).ask_to_block("stolen")

    assert (outcome.result, outcome.say) == (
        {"status": "verification_needed", "agent_said": lines.VERIFY_BEFORE_BLOCKING},
        lines.VERIFY_BEFORE_BLOCKING,
    )


@pytest.mark.parametrize(
    ("said", "recorded"),
    [
        ("lost", "lost"),
        ("stolen", "stolen"),
        ("suspected_fraud", "suspected_fraud"),
        ("fraud", "suspected_fraud"),
        ("Suspected Fraud", "suspected_fraud"),
        ("suspected-fraud", "suspected_fraud"),
        ("STOLEN", "stolen"),
    ],
)
def test_the_reason_is_recorded_in_the_audit_trail(bench, said, recorded):
    bench.ask_to_block(said)

    [event] = audit_events(bench.engine, "card_block.requested")
    assert event.details == {"reason": recorded}


@pytest.mark.parametrize("said", ["", "bored", None, "lost it", "123"])
def test_a_reason_the_system_does_not_know_is_asked_for_again(bench, said):
    outcome = bench.run("start_card_block", reason=said)

    assert outcome.say == lines.ASK_CARD_BLOCK_REASON
    assert bench.session.card_block is None
    assert audit_events(bench.engine, "card_block.requested") == []


def test_matching_details_on_a_card_block_call_send_the_passcode_instead_of_the_usual_greeting(
    bench,
):
    bench.ask_to_block("lost")

    outcome = bench.verify()

    assert outcome.say == lines.SENDING_PASSCODE
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert len(bench.texts) == 1


def test_the_agent_says_it_is_sending_a_six_digit_code_by_text_message():
    assert "6-digit code by text message" in lines.SENDING_PASSCODE


def test_matching_details_on_an_ordinary_call_do_not_send_a_passcode(bench):
    outcome = bench.verify()

    assert outcome.say == lines.VERIFIED
    assert bench.texts == []


def test_a_wrong_date_of_birth_on_a_card_block_call_sends_no_passcode_and_blocks_nothing(bench):
    from datetime import date

    bench.ask_to_block("lost")

    bench.verify(date_of_birth=date(1990, 1, 1))

    assert bench.texts == []
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert card_rows(bench.engine)["card-cust-diya-debit"].status is CardStatus.ACTIVE


def test_wrong_last_four_digits_on_a_card_block_call_fail_the_call_without_a_retry(bench):
    bench.ask_to_block("lost")

    outcome = bench.verify(last_four="0000")

    assert outcome.say == lines.COULD_NOT_VERIFY
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.texts == []


def test_a_caller_already_at_basic_tier_is_sent_the_passcode_straight_away(bench):
    bench.verify()

    outcome = bench.ask_to_block("stolen")

    assert outcome.say == lines.SENDING_PASSCODE
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert len(bench.texts) == 1
