"""A suspected-fraud block carries its reason through, then offers a person for the transactions."""

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import CardBlock, CardBlockReason
from callpilot.conversation import lines
from callpilot.conversation.session import AskLLM, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from callpilot.escalation.urgency import is_urgent
from callpilot.verification.policy import Action
from tests.card_choice_support import ChoiceBench
from tests.card_support import audit_events


@pytest.fixture
def blocked_for_fraud(seeded_engine):
    """Diya (one card) has blocked it as suspected fraud; returns the bench and the agent's line."""
    bench = ChoiceBench(seeded_engine, "cust-diya", reason="suspected_fraud")
    bench.at_the_card_question()
    outcome = bench.say_yes_and_block()
    return bench, outcome


def block_row(bench: ChoiceBench) -> CardBlock:
    with Session(bench.engine) as db:
        return db.exec(select(CardBlock)).one()


# --- the reason is carried everywhere ---


def test_the_block_row_records_the_reason_suspected_fraud(blocked_for_fraud):
    bench, _ = blocked_for_fraud

    assert block_row(bench).reason is CardBlockReason.SUSPECTED_FRAUD


def test_the_card_block_audit_records_the_reason_suspected_fraud(blocked_for_fraud):
    bench, _ = blocked_for_fraud

    [blocked] = audit_events(bench.engine, "card.blocked")
    assert blocked.details["reason"] == "suspected_fraud"


def test_the_request_audit_records_the_reason_suspected_fraud(blocked_for_fraud):
    bench, _ = blocked_for_fraud

    [requested] = audit_events(bench.engine, "card_block.requested")
    assert requested.details == {"reason": "suspected_fraud"}


def test_the_reason_stays_suspected_fraud_when_the_caller_picks_from_two_cards(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav", reason="suspected_fraud")
    bench.at_the_card_question()

    outcome = bench.block("all of them")

    assert block_row(bench).reason is CardBlockReason.SUSPECTED_FRAUD
    assert outcome.say.endswith(lines.FRAUD_REVIEW_OFFER)


def test_a_fraud_block_reaches_the_call_record_as_the_card_block_intent(seeded_engine):
    from dataclasses import replace

    from callpilot.conversation.card_block_records import CardBlockRecords

    intents: list[CardBlockReason] = []
    bench = ChoiceBench(seeded_engine, "cust-diya", reason="suspected_fraud")
    records = CardBlockRecords(bench.audit, "call-1", bench.tiers.append, intents.append)
    bench.environment = replace(
        bench.environment, card_block=replace(bench.environment.card_block, records=records)
    )

    bench.at_the_card_question()

    assert intents == [CardBlockReason.SUSPECTED_FRAUD]


# --- the offer ---


def test_after_a_fraud_block_the_agent_offers_a_person_to_look_at_the_transactions(
    blocked_for_fraud,
):
    _, outcome = blocked_for_fraud

    assert outcome.say.endswith(lines.FRAUD_REVIEW_OFFER)
    assert "transactions" in outcome.say.split("Your reference is")[1]
    assert lines.ANYTHING_ELSE not in outcome.say


@pytest.mark.parametrize("reason", ["lost", "stolen"])
def test_after_a_lost_or_stolen_block_the_agent_asks_what_else_and_offers_no_person(
    seeded_engine, reason
):
    bench = ChoiceBench(seeded_engine, "cust-diya", reason=reason)
    bench.at_the_card_question()

    outcome = bench.say_yes_and_block()

    assert outcome.say.endswith(lines.ANYTHING_ELSE)
    assert "person" not in outcome.say


@pytest.mark.parametrize("said", ["yes please", "yes", "yeah sure", "yes nation"])
def test_a_yes_to_the_offer_is_read_by_code_and_not_left_to_the_model(blocked_for_fraud, said):
    bench, _ = blocked_for_fraud

    reply = bench.session.handle_utterance(said)

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)


def test_accepting_the_offer_creates_an_urgent_fraud_review_handover(blocked_for_fraud):
    bench, _ = blocked_for_fraud
    bench.session.handle_utterance("yes")

    outcome = bench.run_code_action(Action.REQUEST_HUMAN)

    assert outcome.say == lines.CONNECTING_TO_PERSON
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.FRAUD_REVIEW
    context = bench.handover_context()
    assert context.reason is EscalationReason.FRAUD_REVIEW
    assert is_urgent(context)


def test_the_fraud_review_is_urgent_although_the_card_block_was_completed(blocked_for_fraud):
    bench, _ = blocked_for_fraud
    bench.session.handle_utterance("yes")
    bench.run_code_action(Action.REQUEST_HUMAN)

    assert bench.handover_context().card_block.is_blocked is True
    assert is_urgent(bench.handover_context())


def test_a_person_asked_for_in_the_models_words_after_the_offer_is_also_a_fraud_review(
    blocked_for_fraud,
):
    bench, _ = blocked_for_fraud

    reply = bench.session.handle_utterance("I would like to talk to someone about it")
    bench.run("request_human")

    assert isinstance(reply, AskLLM)
    assert bench.session.escalation_reason is EscalationReason.FRAUD_REVIEW
    assert is_urgent(bench.handover_context())


def test_an_unclear_answer_goes_to_the_model_and_a_person_it_then_connects_is_a_fraud_review(
    blocked_for_fraud,
):
    bench, _ = blocked_for_fraud

    reply = bench.session.handle_utterance("hmm")
    bench.run("request_human")

    assert isinstance(reply, AskLLM)
    assert bench.session.escalation_reason is EscalationReason.FRAUD_REVIEW


def test_a_no_to_the_offer_asks_what_else_and_the_call_goes_on(blocked_for_fraud):
    bench, _ = blocked_for_fraud

    reply = bench.session.handle_utterance("no thanks")

    assert reply == SpeakExact(lines.FRAUD_REVIEW_DECLINED)
    assert reply.text.endswith(lines.ANYTHING_ELSE)
    assert bench.session.state is CallState.T2_VERIFIED
    assert bench.session.escalation_reason is None


def test_after_declining_a_later_request_for_a_person_is_not_a_fraud_review(blocked_for_fraud):
    bench, _ = blocked_for_fraud
    bench.session.handle_utterance("no")

    bench.session.handle_utterance("actually let me talk to a person")
    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.HUMAN_REQUESTED
    assert not is_urgent(bench.handover_context())


def test_after_declining_a_yes_is_not_read_as_accepting_the_old_offer(blocked_for_fraud):
    bench, _ = blocked_for_fraud
    bench.session.handle_utterance("no")

    reply = bench.session.handle_utterance("yes")

    assert isinstance(reply, AskLLM)


def test_the_offer_lapses_after_one_unrelated_utterance(blocked_for_fraud):
    bench, _ = blocked_for_fraud
    bench.session.handle_utterance("what is my balance")

    reply = bench.session.handle_utterance("yes")

    assert isinstance(reply, AskLLM)
    assert bench.session.state is CallState.T2_VERIFIED


def test_a_person_requested_after_the_offer_lapsed_is_not_a_fraud_review_or_urgent(
    blocked_for_fraud,
):
    bench, _ = blocked_for_fraud
    bench.session.handle_utterance("what is my balance")
    bench.session.handle_utterance("and my next EMI")

    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.HUMAN_REQUESTED
    assert not is_urgent(bench.handover_context())


def test_a_lost_card_block_never_turns_a_later_yes_into_a_person(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-diya", reason="lost")
    bench.at_the_card_question()
    bench.say_yes_and_block()

    reply = bench.session.handle_utterance("yes")

    assert isinstance(reply, AskLLM)


def test_no_confirmation_means_no_fraud_offer(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-diya", reason="suspected_fraud")
    bench.at_the_card_question()

    reply = bench.session.handle_utterance("no")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)
    assert bench.session.card_block.fraud_review_offered is False
