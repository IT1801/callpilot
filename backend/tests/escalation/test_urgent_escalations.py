"""Which escalations are urgent, and that urgency is never lost once it is set."""

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent, AuditTrail
from callpilot.banking.models import CardBlockReason
from callpilot.conversation.states import CallState
from callpilot.conversation.summary import template_narrative
from callpilot.dashboard.escalation_queries import list_inbox
from callpilot.escalation.handover import CardBlockHandover, HandoverContext
from callpilot.escalation.models import (
    CallbackCause,
    Escalation,
    EscalationReason,
    EscalationStatus,
)
from callpilot.escalation.service import EscalationService
from callpilot.escalation.urgency import is_urgent
from callpilot.verification.policy import Action
from tests.card_support import CardBench
from tests.support import FakeClock

NO_CARD_BLOCK = None
UNFINISHED = CardBlockHandover(CardBlockReason.LOST, is_blocked=False)
FINISHED = CardBlockHandover(CardBlockReason.LOST, is_blocked=True)


def context_with(reason: EscalationReason, card_block) -> HandoverContext:
    return HandoverContext(
        reason=reason,
        tier="T1",
        last_turns=(),
        verification_timeline=(),
        agent_actions=(),
        card_block=card_block,
    )


# --- the rule ---


@pytest.mark.parametrize("reason", list(EscalationReason))
def test_an_unfinished_card_block_is_urgent_for_every_reason(reason):
    assert is_urgent(context_with(reason, UNFINISHED))


@pytest.mark.parametrize("reason", list(EscalationReason))
@pytest.mark.parametrize("intent", list(CardBlockReason))
def test_an_unfinished_card_block_is_urgent_for_every_intent(reason, intent):
    assert is_urgent(context_with(reason, CardBlockHandover(intent, is_blocked=False)))


@pytest.mark.parametrize(
    "reason", [reason for reason in EscalationReason if reason is not EscalationReason.FRAUD_REVIEW]
)
def test_a_finished_card_block_is_not_urgent_unless_the_reason_is_a_fraud_review(reason):
    assert not is_urgent(context_with(reason, FINISHED))


def test_a_fraud_review_is_urgent_after_the_card_was_blocked():
    assert is_urgent(context_with(EscalationReason.FRAUD_REVIEW, FINISHED))


def test_a_fraud_review_is_urgent_without_any_card_block_request():
    assert is_urgent(context_with(EscalationReason.FRAUD_REVIEW, NO_CARD_BLOCK))


@pytest.mark.parametrize(
    "reason", [reason for reason in EscalationReason if reason is not EscalationReason.FRAUD_REVIEW]
)
def test_a_call_that_never_asked_to_block_a_card_is_not_urgent(reason):
    assert not is_urgent(context_with(reason, NO_CARD_BLOCK))


# --- a person asked for during a card-block call ---


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


def test_asking_for_a_person_right_after_reporting_the_card_is_urgent(bench):
    bench.ask_to_block()

    bench.run("request_human")

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert is_urgent(bench.handover_context())


def test_asking_for_a_person_while_typing_the_code_is_urgent(bench):
    bench.reach_passcode_step()

    bench.run("request_human")

    assert is_urgent(bench.handover_context())


def test_asking_for_a_person_after_the_card_was_blocked_is_not_urgent(bench):
    bench.reach_confirmation()
    bench.run_code_action(Action.BLOCK_CARD)

    bench.run("request_human")

    assert not is_urgent(bench.handover_context())


def test_asking_for_a_person_after_a_block_is_urgent_when_the_reason_is_a_fraud_review(bench):
    bench.reach_confirmation("suspected_fraud")
    bench.run_code_action(Action.BLOCK_CARD)

    bench.session.mark_awaiting_human(EscalationReason.FRAUD_REVIEW)

    assert is_urgent(bench.handover_context())


def test_asking_for_a_person_on_a_call_that_never_mentioned_a_card_is_not_urgent(bench):
    bench.verify()

    bench.run("request_human")

    assert not is_urgent(bench.handover_context())


def test_declining_the_confirmation_leaves_the_block_unfinished_and_a_later_person_urgent(bench):
    bench.reach_confirmation()
    bench.session.handle_utterance("no")

    bench.run("request_human")

    assert is_urgent(bench.handover_context())


# --- the stored escalation ---


class Stored:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock()
        self.published: list[dict] = []
        self.audit = AuditTrail(engine, self.clock)
        self.service = EscalationService(engine, self.audit, self.published.append, self.clock)

    def create(self, context: HandoverContext) -> str:
        return self.service.create(
            "call-1", "cust-diya", context, template_narrative(context), self.clock()
        )

    def row(self, escalation_id: str) -> Escalation:
        with Session(self.engine) as db:
            return db.get(Escalation, escalation_id)

    def created_audit(self) -> dict:
        with Session(self.engine) as db:
            event = db.exec(select(AuditEvent).where(AuditEvent.kind == "escalation.created")).one()
        return event.details


@pytest.fixture
def stored(seeded_engine) -> Stored:
    return Stored(seeded_engine)


def test_an_urgent_escalation_is_stored_published_and_audited_as_urgent(stored):
    escalation_id = stored.create(context_with(EscalationReason.VERIFICATION_FAILED, UNFINISHED))

    assert stored.row(escalation_id).is_urgent is True
    assert stored.published[0]["isUrgent"] is True
    assert stored.created_audit()["is_urgent"] == "true"


def test_an_escalation_that_is_not_urgent_is_stored_published_and_audited_as_not_urgent(stored):
    escalation_id = stored.create(context_with(EscalationReason.HUMAN_REQUESTED, NO_CARD_BLOCK))

    assert stored.row(escalation_id).is_urgent is False
    assert stored.published[0]["isUrgent"] is False
    assert stored.created_audit()["is_urgent"] == "false"


@pytest.mark.parametrize("intent", list(CardBlockReason))
def test_the_card_block_intent_is_stored_with_the_escalation(stored, intent):
    escalation_id = stored.create(
        context_with(EscalationReason.UNRESOLVED, CardBlockHandover(intent, is_blocked=False))
    )

    assert stored.row(escalation_id).card_block_intent is intent


def test_an_escalation_without_a_card_block_stores_no_intent(stored):
    escalation_id = stored.create(context_with(EscalationReason.UNRESOLVED, NO_CARD_BLOCK))

    assert stored.row(escalation_id).card_block_intent is None


def test_the_escalation_audit_event_carries_only_the_reason_and_the_urgency(stored):
    stored.create(context_with(EscalationReason.UNRESOLVED, UNFINISHED))

    assert set(stored.created_audit()) == {"escalation_id", "reason", "reason_text", "is_urgent"}


# --- urgency survives the callback path ---


@pytest.mark.parametrize("cause", list(CallbackCause))
def test_an_urgent_escalation_stays_urgent_when_it_becomes_callback_needed(stored, cause):
    escalation_id = stored.create(context_with(EscalationReason.PASSCODE_EXPIRED, UNFINISHED))

    assert stored.service.mark_callback_needed(escalation_id, cause)

    row = stored.row(escalation_id)
    assert row.status is EscalationStatus.CALLBACK_NEEDED
    assert row.is_urgent is True
    assert row.card_block_intent is CardBlockReason.LOST


def test_the_callback_update_event_does_not_clear_urgency_in_the_inbox_card(stored):
    escalation_id = stored.create(context_with(EscalationReason.CARD_BLOCK_FAILED, UNFINISHED))

    stored.service.mark_callback_needed(escalation_id, CallbackCause.NO_SUPERVISOR_FREE)

    with Session(stored.engine) as db:
        [card] = list_inbox(db, stored.clock())
    assert (card.status, card.is_urgent) == (EscalationStatus.CALLBACK_NEEDED, True)


def test_a_non_urgent_escalation_does_not_become_urgent_on_callback(stored):
    escalation_id = stored.create(context_with(EscalationReason.HUMAN_REQUESTED, NO_CARD_BLOCK))

    stored.service.mark_callback_needed(escalation_id, CallbackCause.TIMED_OUT)

    assert stored.row(escalation_id).is_urgent is False
