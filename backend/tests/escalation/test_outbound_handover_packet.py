"""The handover packet of an outbound call: campaign, amount, promise status and the not-verified warning."""

from dataclasses import dataclass
from datetime import date

import pytest

from callpilot.audit.trail import AuditTrail
from callpilot.conversation.handover_context import collect_handover_context
from callpilot.conversation.promise import PromiseDraft
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.conversation.summary import render_context
from callpilot.escalation.handover import NOT_VERIFIED_WARNING, stored_handover
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Tier
from tests.collections_support import LOAN_CAMPAIGN_NAME, FakeCampaignLink, outbound_session
from tests.support import FakeClock


@dataclass(frozen=True)
class StepUpCaller:
    customer_id: str
    tier: str


BELOW_T2 = [
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
]
PROMISE = PromiseDraft(5000, date(2027, 1, 10), is_partial=True)


def packet_for(engine, state: CallState, link: FakeCampaignLink | None = None):
    clock = FakeClock()
    audit = AuditTrail(engine, clock)
    call = CallDesk(engine, clock, audit, lambda _event: None).open_call("cust-aarav")
    session = outbound_session(state, link)
    session.call_id = call.session.call_id
    session.escalation_reason = EscalationReason.HUMAN_REQUESTED
    if state is CallState.T2_VERIFIED:
        session.verified_caller = StepUpCaller("cust-aarav", Tier.T2.value)
    return collect_handover_context(engine, audit, session)


def test_the_warning_is_the_exact_text_the_supervisor_must_see():
    assert NOT_VERIFIED_WARNING == "Not verified: don't discuss the loan"


@pytest.mark.parametrize("state", BELOW_T2)
def test_below_t2_the_packet_says_the_borrower_is_not_verified_for_the_loan(seeded_engine, state):
    outbound = packet_for(seeded_engine, state).outbound

    assert outbound.is_verified_for_loan is False
    assert outbound.not_verified_warning == "Not verified: don't discuss the loan"


def test_at_t2_the_packet_is_verified_and_has_no_warning(seeded_engine):
    outbound = packet_for(seeded_engine, CallState.T2_VERIFIED).outbound

    assert outbound.is_verified_for_loan is True
    assert outbound.not_verified_warning is None


def test_the_packet_shows_the_campaign_name_and_the_overdue_amount_in_rupees(seeded_engine):
    outbound = packet_for(seeded_engine, CallState.COLLECTING_VERIFICATION).outbound

    assert outbound.campaign_name == LOAN_CAMPAIGN_NAME
    assert outbound.overdue_amount_label == "₹36,900"


def test_with_no_promise_the_packet_says_so(seeded_engine):
    outbound = packet_for(seeded_engine, CallState.T2_VERIFIED).outbound

    assert outbound.promise_status_label == "No promise recorded"


def test_with_a_partial_promise_the_packet_gives_the_amount_the_date_and_says_partial(
    seeded_engine,
):
    link = FakeCampaignLink(promise_on_record=PROMISE)

    outbound = packet_for(seeded_engine, CallState.T2_VERIFIED, link).outbound

    assert outbound.promise_status_label == "Promise to pay ₹5,000 by 10 January 2027 (partial)"


def test_with_a_promise_for_the_whole_amount_the_packet_does_not_say_partial(seeded_engine):
    link = FakeCampaignLink(promise_on_record=PromiseDraft(36900, date(2027, 1, 10), False))

    outbound = packet_for(seeded_engine, CallState.T2_VERIFIED, link).outbound

    assert outbound.promise_status_label == "Promise to pay ₹36,900 by 10 January 2027"


def test_the_stored_packet_carries_the_warning_so_the_inbox_can_show_it(seeded_engine):
    below = stored_handover(packet_for(seeded_engine, CallState.AWAITING_PASSCODE))["outbound"]
    verified = stored_handover(packet_for(seeded_engine, CallState.T2_VERIFIED))["outbound"]

    assert below["not_verified_warning"] == NOT_VERIFIED_WARNING
    assert verified["not_verified_warning"] is None


def test_an_inbound_call_has_no_outbound_packet(seeded_engine):
    clock = FakeClock()
    audit = AuditTrail(seeded_engine, clock)
    call = CallDesk(seeded_engine, clock, audit, lambda _event: None).open_call("cust-aarav")
    call.session.escalation_reason = EscalationReason.HUMAN_REQUESTED

    context = collect_handover_context(seeded_engine, audit, call.session)

    assert context.outbound is None
    assert stored_handover(context)["outbound"] is None


@pytest.mark.parametrize("state", [CallState.COLLECTING_VERIFICATION, CallState.T2_VERIFIED])
def test_the_text_given_to_the_summary_writer_never_holds_the_amount_or_the_campaign(
    seeded_engine, state
):
    link = FakeCampaignLink(promise_on_record=PROMISE)

    text = render_context(packet_for(seeded_engine, state, link))

    for secret in ("36,900", "36900", LOAN_CAMPAIGN_NAME, "5,000", "loan-cust-aarav"):
        assert secret not in text
