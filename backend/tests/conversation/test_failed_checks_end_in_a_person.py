"""A failed check on a card-block call leaves the card active and ends in an urgent person.

After a failure the agent says nothing about which check failed, and it blocks nothing and shares
no account or card information for the rest of the call, whatever the model or the keypad does.
"""

from datetime import date

import pytest
from sqlmodel import Session, select, update

from callpilot.banking.models import Card, CardBlock, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.passcode_flow import PasscodeExpiryWatch
from callpilot.conversation.session import RunCodeAction, Silent
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from callpilot.escalation.urgency import is_urgent
from callpilot.verification.models import PasscodeRecord
from callpilot.verification.policy import Action, Tier
from tests.card_support import FIRST_CODE, CardBench, audit_events, card_rows

DIYA_DEBIT = "card-cust-diya-debit"
WRONG_CODE = "000000"
ACCOUNT_ANSWER_KEYS = {"available_balance", "transactions", "next_emi_due_date"}


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


# --- ways a card-block call fails ---


def after_a_wrong_date_of_birth(bench: CardBench) -> None:
    bench.ask_to_block()
    bench.verify(date_of_birth=date(1990, 1, 1))


def after_wrong_last_four_digits(bench: CardBench) -> None:
    bench.ask_to_block()
    bench.verify(last_four="0000")


def after_a_wrong_passcode(bench: CardBench) -> None:
    bench.reach_passcode_step()
    bench.enter(WRONG_CODE)


def after_the_caller_turns_down_a_new_code(bench: CardBench) -> None:
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)
    PasscodeExpiryWatch(bench.session, bench.environment, bench.clock).next_action()
    assert bench.session.handle_utterance("no") == RunCodeAction(Action.REQUEST_HUMAN)
    bench.run_code_action(Action.REQUEST_HUMAN)


def after_the_block_could_not_be_completed(bench: CardBench) -> None:
    bench.reach_confirmation()
    with Session(bench.engine) as db:
        db.exec(update(Card).where(Card.id == DIYA_DEBIT).values(status=CardStatus.BLOCKED))
        db.commit()
    bench.run_code_action(Action.BLOCK_CARD)


FAILURES = {
    "wrong date of birth": after_a_wrong_date_of_birth,
    "wrong last four digits": after_wrong_last_four_digits,
    "wrong passcode": after_a_wrong_passcode,
    "new code turned down": after_the_caller_turns_down_a_new_code,
    "block could not be completed": after_the_block_could_not_be_completed,
}
EXPECTED_STATE = {
    "wrong date of birth": CallState.VERIFICATION_FAILED,
    "wrong last four digits": CallState.VERIFICATION_FAILED,
    "wrong passcode": CallState.VERIFICATION_FAILED,
    "new code turned down": CallState.AWAITING_HUMAN,
    "block could not be completed": CallState.AWAITING_HUMAN,
}


@pytest.fixture(params=list(FAILURES))
def failed(request, bench) -> CardBench:
    FAILURES[request.param](bench)
    bench.failure = request.param
    return bench


def snapshot_of_cards(bench: CardBench) -> list[dict]:
    return [card.model_dump() for card in card_rows(bench.engine).values()]


def block_rows(bench: CardBench) -> list[CardBlock]:
    with Session(bench.engine) as db:
        return list(db.exec(select(CardBlock)))


# --- date of birth or digits do not match ---


@pytest.mark.parametrize(
    "mismatch",
    [
        {"date_of_birth": date(1990, 1, 1)},
        {"last_four": "0000"},
        {"date_of_birth": date(1990, 1, 1), "last_four": "0000"},
    ],
    ids=["date of birth", "digits", "both"],
)
def test_a_mismatch_sends_no_passcode_blocks_nothing_and_hands_the_call_to_a_person(
    bench, mismatch
):
    before = snapshot_of_cards(bench)
    bench.ask_to_block()

    outcome = bench.verify(**mismatch)

    assert outcome.say == lines.COULD_NOT_VERIFY
    assert bench.texts == []
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.session.escalation_reason is EscalationReason.VERIFICATION_FAILED
    assert snapshot_of_cards(bench) == before
    assert block_rows(bench) == []


def test_a_mismatch_leaves_no_passcode_record_and_no_passcode_audit_event(bench):
    bench.ask_to_block()

    bench.verify(last_four="0000")

    with Session(bench.engine) as db:
        assert list(db.exec(select(PasscodeRecord))) == []
    assert audit_events(bench.engine, "passcode.outcome") == []


def test_what_the_model_is_told_does_not_say_which_item_was_wrong(seeded_engine):
    told = []
    for mismatch in ({"date_of_birth": date(1990, 1, 1)}, {"last_four": "0000"}):
        bench = CardBench(seeded_engine)
        bench.ask_to_block()
        told.append(bench.verify(**mismatch).result)

    assert told[0] == told[1] == {"status": "not_verified", "agent_said": lines.COULD_NOT_VERIFY}


def test_a_mismatch_leaves_the_caller_at_the_lowest_tier(bench):
    bench.ask_to_block()

    bench.verify(date_of_birth=date(1990, 1, 1))

    assert bench.session.tier is Tier.T0


# --- a wrong passcode ---


@pytest.mark.parametrize(
    "wrong", [WRONG_CODE, "739159", "139158", "958137", "73915", "7391580"], ids=str
)
def test_a_wrong_code_blocks_nothing_and_goes_straight_to_a_person_with_no_reason_given(
    bench, wrong
):
    bench.reach_passcode_step()
    before = snapshot_of_cards(bench)

    reply = bench.enter(wrong)

    assert reply.text == lines.COULD_NOT_VERIFY
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.session.tier is Tier.T1
    assert snapshot_of_cards(bench) == before
    assert block_rows(bench) == []


def test_a_wrong_code_is_answered_with_the_same_line_as_a_wrong_date_of_birth(seeded_engine):
    wrong_date = CardBench(seeded_engine)
    wrong_date.ask_to_block()
    wrong_code = CardBench(seeded_engine)
    wrong_code.reach_passcode_step()

    spoken_for_date = wrong_date.verify(date_of_birth=date(1990, 1, 1)).say
    spoken_for_code = wrong_code.enter(WRONG_CODE).text

    assert spoken_for_date == spoken_for_code


def test_a_wrong_code_gives_no_retry_and_no_new_code(bench):
    bench.reach_passcode_step()
    bench.enter(WRONG_CODE)

    bench.run("resend_passcode")

    assert len(bench.texts) == 1
    assert bench.session.state is CallState.VERIFICATION_FAILED


# --- every failure is an urgent person ---


def test_every_failure_waits_for_a_person_as_urgent(failed):
    assert failed.session.state is EXPECTED_STATE[failed.failure]
    assert failed.session.is_waiting_for_a_person

    assert is_urgent(failed.handover_context())


def test_every_failure_hands_over_with_the_card_not_blocked(failed):
    card_block = failed.handover_context().card_block

    assert card_block.intent.value == "lost"
    assert card_block.status_label == "Card not blocked"


def test_no_failure_blocks_a_card_or_writes_a_block_to_the_audit_trail(failed):
    assert block_rows(failed) == []
    assert audit_events(failed.engine, "card.blocked") == []
    assert failed.session.card_block.reference is None


# --- after a failure: nothing blocked, nothing shared ---

TOOL_CALLS_AFTER_A_FAILURE = [
    ("collect_verification", {"date_of_birth": "1991-09-23", "account_last_four": "7364"}),
    ("start_card_block", {"reason": "lost"}),
    ("resend_passcode", {}),
    ("get_balance", {}),
    ("get_recent_transactions", {"more": False}),
    ("get_next_emi", {}),
    ("block_card", {}),
    ("choose_card_to_block", {"selection": "all"}),
]


@pytest.mark.parametrize(("tool", "arguments"), TOOL_CALLS_AFTER_A_FAILURE, ids=lambda v: str(v))
def test_a_tool_call_the_model_makes_after_a_failure_is_refused_and_changes_nothing(
    failed, tool, arguments
):
    before_cards, before_texts = snapshot_of_cards(failed), list(failed.texts)
    state_before, tier_before = failed.session.state, failed.session.tier

    outcome = failed.run(tool, **arguments)

    assert "error" in outcome.result
    assert ACCOUNT_ANSWER_KEYS.isdisjoint(outcome.result)
    assert outcome.say is None and outcome.action is None
    assert (failed.session.state, failed.session.tier) == (state_before, tier_before)
    assert snapshot_of_cards(failed) == before_cards
    assert failed.texts == before_texts
    assert block_rows(failed) == []


def test_a_refused_tool_call_after_a_failure_is_recorded_as_a_refusal(failed):
    failed.run("get_balance")

    assert failed.refusals == [("get_balance", failed.session.state.value)]


def test_a_block_the_code_tries_after_a_failure_is_refused(failed):
    outcome = failed.run_code_action(Action.BLOCK_CARD)

    assert "error" in outcome.result
    assert outcome.action is None
    assert block_rows(failed) == []
    assert audit_events(failed.engine, "card.blocked") == []


def test_a_code_sent_again_by_the_code_after_a_failure_is_refused(failed):
    texts_before = len(failed.texts)

    outcome = failed.run_code_action(Action.RESEND_PASSCODE)

    assert "error" in outcome.result
    assert len(failed.texts) == texts_before


@pytest.mark.parametrize(
    "said",
    ["what is my balance", "my last four digits are 7364", "yes block it", "send the code again"],
)
def test_what_the_caller_says_after_a_failure_gets_no_answer_and_never_reaches_the_model(
    failed, said
):
    assert failed.session.handle_utterance(said) == Silent()


def test_while_the_call_waits_for_the_person_the_model_is_offered_no_tools(failed):
    assert failed.session.offered_tools() == ()


# --- the same holds while the caller is typing the code ---


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [("get_balance", {}), ("get_recent_transactions", {}), ("get_next_emi", {})],
)
def test_no_account_information_is_given_while_the_caller_is_typing_the_code(
    bench, tool, arguments
):
    bench.reach_passcode_step()

    outcome = bench.run(tool, **arguments)

    assert "error" in outcome.result
    assert ACCOUNT_ANSWER_KEYS.isdisjoint(outcome.result)
    assert bench.session.state is CallState.AWAITING_PASSCODE


def test_no_card_is_blocked_by_a_model_tool_call_while_the_caller_is_typing_the_code(bench):
    bench.reach_passcode_step()

    outcome = bench.run("block_card")

    assert "error" in outcome.result
    assert block_rows(bench) == []
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE


def test_the_right_code_is_still_the_only_way_to_the_confirmation_after_other_tools_were_refused(
    bench,
):
    bench.reach_passcode_step()
    bench.run("get_balance")
    bench.run("block_card")

    bench.enter(FIRST_CODE)

    assert bench.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert block_rows(bench) == []
