"""The passcode step of a card-block call: what the keypad entry does, and what is written down."""

import json
import re

import pytest

from callpilot.banking.models import CardStatus
from callpilot.conversation import lines
from callpilot.conversation.call_actions import SpeakLine
from callpilot.conversation.card_block_flow import CARD_BLOCKED_ACTION
from callpilot.conversation.passcode_flow import PasscodeExpiryWatch
from callpilot.conversation.session import AskLLM, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action, Tier
from tests.card_support import (
    FIRST_CODE,
    REFERENCE_SHAPE,
    CardBench,
    audit_events,
    card_rows,
)

DIYA_DEBIT = "card-cust-diya-debit"


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


def passcode_audit(bench: CardBench) -> list[dict]:
    return [event.details for event in audit_events(bench.engine, "passcode.outcome")]


# --- the right code ---


def test_the_right_code_moves_the_call_to_the_passcode_tier_and_asks_which_card_to_confirm(bench):
    bench.reach_passcode_step()

    reply = bench.enter(FIRST_CODE)

    assert bench.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert bench.session.tier is Tier.T2
    assert reply == SpeakExact(lines.confirm_card_to_block("debit card ending 6183"))


def test_reaching_the_passcode_tier_is_recorded_on_the_call(bench):
    bench.reach_passcode_step()

    bench.enter(FIRST_CODE)

    assert bench.tiers == [Tier.T2]


def test_the_agent_names_the_single_active_card_by_type_and_last_four(bench):
    bench.reach_passcode_step()

    reply = bench.enter(FIRST_CODE)

    assert "debit card ending 6183" in reply.text
    assert "Shall I block it" in reply.text


def test_nothing_is_blocked_until_the_caller_confirms(bench):
    bench.reach_passcode_step()
    bench.enter(FIRST_CODE)

    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE


def test_confirming_blocks_the_card_and_gives_a_reference_in_the_action(bench):
    bench.reach_confirmation()

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.BLOCKED
    assert outcome.action["kind"] == CARD_BLOCKED_ACTION
    assert REFERENCE_SHAPE.fullmatch(outcome.action["reference"])
    assert outcome.action["cards"] == [{"type": "debit", "lastFour": "6183"}]


def test_the_agent_reads_the_reference_in_two_groups_of_four(bench):
    bench.reach_confirmation()

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    reference = outcome.action["reference"][4:]
    spoken = f"{' '.join(reference[:4])}, {' '.join(reference[4:])}"
    assert f"Your reference is {spoken}." in outcome.say


def test_the_action_holds_only_the_reference_and_the_type_and_last_four_of_each_card(bench):
    bench.reach_confirmation()

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    assert set(outcome.action) == {"kind", "reference", "cards"}
    assert set(outcome.action["cards"][0]) == {"type", "lastFour"}
    assert re.search(r"\d{8,}", json.dumps(outcome.action)) is None


def test_confirming_leaves_the_caller_in_the_passcode_tier_for_more_questions(bench):
    bench.reach_confirmation()

    bench.run_code_action(Action.BLOCK_CARD)

    assert bench.session.state is CallState.T2_VERIFIED
    assert isinstance(bench.session.handle_utterance("what is my balance"), AskLLM)


# --- failing closed ---


@pytest.mark.parametrize("wrong", ["000000", "739159", "739158 ", "73915", ""])
def test_a_wrong_code_fails_the_call_and_blocks_nothing(bench, wrong):
    bench.reach_passcode_step()

    reply = bench.enter(wrong)

    assert reply == SpeakExact(lines.COULD_NOT_VERIFY)
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE


def test_a_wrong_code_keeps_the_call_at_basic_tier(bench):
    bench.reach_passcode_step()

    bench.enter("000000")

    assert bench.session.tier is Tier.T1
    assert bench.tiers == []


def test_a_wrong_code_gets_no_retry_even_with_the_right_code_afterwards(bench):
    bench.reach_passcode_step()
    bench.enter("000000")

    bench.session.state = CallState.AWAITING_PASSCODE
    reply = bench.enter(FIRST_CODE)

    assert reply == SpeakExact(lines.COULD_NOT_VERIFY)
    assert bench.session.tier is Tier.T1


def test_the_failure_line_does_not_say_which_check_failed(bench):
    bench.reach_passcode_step()

    reply = bench.enter("000000")

    for giveaway in ("code", "passcode", "wrong", "incorrect", "date of birth", "digits"):
        assert giveaway not in reply.text.lower()


# --- the audit trail ---


def test_sending_the_code_is_audited_as_sent_without_the_code(bench):
    bench.reach_passcode_step()

    assert passcode_audit(bench) == [
        {"result": "sent", "send_number": "1", "ends_verification": "false"}
    ]


def test_a_passed_code_is_audited_as_passed(bench):
    bench.reach_passcode_step()

    bench.enter(FIRST_CODE)

    assert [event["result"] for event in passcode_audit(bench)] == ["sent", "passed"]


def test_a_wrong_code_is_audited_as_wrong_and_ending_verification(bench):
    bench.reach_passcode_step()

    bench.enter("000000")

    assert passcode_audit(bench)[-1] == {
        "result": "wrong",
        "send_number": "1",
        "ends_verification": "true",
    }


def test_no_audit_event_holds_the_code_or_a_hash_of_it(bench):
    bench.reach_passcode_step()
    bench.enter("000000")
    bench.session.state = CallState.AWAITING_PASSCODE

    everything = json.dumps([e.details for e in audit_events(bench.engine, "passcode.outcome")])

    assert FIRST_CODE not in everything and "000000" not in everything


def test_a_block_is_audited_once_per_card_with_type_last_four_reason_and_reference(bench):
    bench.reach_confirmation("stolen")

    outcome = bench.run_code_action(Action.BLOCK_CARD)

    [event] = audit_events(bench.engine, "card.blocked")
    assert event.details == {
        "customer_id": "cust-diya",
        "card_type": "debit",
        "last_four": "6183",
        "reason": "stolen",
        "reference": outcome.action["reference"],
    }


def test_the_audit_time_of_a_block_is_in_ist(bench):
    bench.reach_confirmation()

    bench.run_code_action(Action.BLOCK_CARD)

    [event] = audit_events(bench.engine, "card.blocked")
    assert event.occurred_at_ist == "2026-03-02T15:30:00+05:30"


def test_a_declined_block_writes_no_card_blocked_event(bench):
    bench.reach_confirmation()

    bench.session.handle_utterance("no")

    assert audit_events(bench.engine, "card.blocked") == []


# --- the expiry watch ---


def watch_for(bench: CardBench) -> PasscodeExpiryWatch:
    return PasscodeExpiryWatch(bench.session, bench.environment, bench.clock)


def test_the_watch_does_nothing_just_before_five_minutes(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=4, seconds=59)

    assert watch_for(bench).next_action() is None
    assert bench.session.state is CallState.AWAITING_PASSCODE


def test_at_five_minutes_the_watch_offers_a_new_code_and_blocks_nothing(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)

    action = watch_for(bench).next_action()

    assert action == SpeakLine(lines.OFFER_NEW_CODE)
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE


def test_an_expired_code_with_a_resend_left_is_audited_as_expired_without_ending_verification(
    bench,
):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)

    watch_for(bench).next_action()

    assert passcode_audit(bench)[-1] == {
        "result": "expired",
        "send_number": "1",
        "ends_verification": "false",
    }


def test_the_watch_acts_only_once(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)
    watch = watch_for(bench)
    watch.next_action()

    assert watch.next_action() is None


def test_the_watch_ignores_a_call_that_is_not_waiting_for_a_passcode(bench):
    bench.verify()
    bench.clock.advance(minutes=30)

    assert watch_for(bench).next_action() is None


def test_the_right_code_after_the_watch_has_expired_it_does_not_pass(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)
    watch_for(bench).next_action()

    reply = bench.enter(FIRST_CODE)

    assert reply == SpeakExact(lines.OFFER_NEW_CODE)
    assert bench.session.tier is Tier.T1


# --- what the caller says while waiting ---


def test_a_code_said_aloud_is_answered_with_the_keypad_line_and_never_reaches_the_model(bench):
    bench.reach_passcode_step()

    reply = bench.session.handle_utterance("four eight two one nine three")

    assert reply == SpeakExact(lines.USE_THE_KEYPAD)


def test_a_code_said_aloud_does_not_end_the_wait_or_count_as_an_entry(bench):
    bench.reach_passcode_step()

    bench.session.handle_utterance("4 8 2 1 9 3")

    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert passcode_audit(bench)[-1]["result"] == "sent"


def test_other_speech_while_waiting_goes_to_the_model_with_only_the_waiting_tools(bench):
    bench.reach_passcode_step()

    reply = bench.session.handle_utterance("where do I type it")

    assert isinstance(reply, AskLLM)
    assert {tool.name for tool in reply.tools} == {
        "resend_passcode",
        "request_human",
        "decline_out_of_scope",
    }
    assert "keypad" in reply.system_prompt
