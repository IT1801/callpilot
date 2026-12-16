import pytest

from callpilot.conversation import lines
from callpilot.conversation.session import CallSession, Silent
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from tests.support import (
    AARAV_DATE_OF_BIRTH,
    AARAV_LAST_FOUR,
    ToolBench,
    verified_bench,
)

WRONG_LAST_FOUR = "0000"


def unverified_bench(engine) -> ToolBench:
    return ToolBench(engine)


# --- the caller asks for a person ---


def test_asking_for_a_person_before_verification_escalates_as_human_requested(seeded_engine):
    bench = unverified_bench(seeded_engine)

    outcome = bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.HUMAN_REQUESTED
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert outcome.say == lines.CONNECTING_TO_PERSON


def test_asking_for_a_person_after_verification_escalates_as_human_requested(seeded_engine):
    bench = verified_bench(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.HUMAN_REQUESTED
    assert bench.session.is_waiting_for_a_person is True


def test_the_escalation_keeps_the_callers_verification_tier(seeded_engine):
    bench = verified_bench(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    bench.run("request_human")

    assert bench.session.tier.value == "T1"


def test_a_caller_who_asked_for_a_person_without_verifying_stays_tier_t0(seeded_engine):
    bench = unverified_bench(seeded_engine)

    bench.run("request_human")

    assert bench.session.tier.value == "T0"


# --- the caller accepts the agent's offer of a person ---


def test_asking_for_a_person_right_after_the_agent_offered_one_escalates_as_unresolved(
    seeded_engine,
):
    bench = unverified_bench(seeded_engine)
    bench.session.handle_utterance("what is the weather")
    bench.run("decline_out_of_scope")

    bench.session.handle_utterance("yes please")
    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.UNRESOLVED


def test_asking_for_a_person_later_than_the_turn_after_the_offer_is_human_requested(seeded_engine):
    bench = unverified_bench(seeded_engine)
    bench.session.handle_utterance("what is the weather")
    bench.run("decline_out_of_scope")
    bench.session.handle_utterance("hmm, something else")
    bench.session.handle_utterance("get me a person")

    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.HUMAN_REQUESTED


def test_a_person_requested_in_the_same_turn_as_the_decline_is_human_requested(seeded_engine):
    bench = unverified_bench(seeded_engine)
    bench.session.handle_utterance("weather, or a person")
    bench.run("decline_out_of_scope")

    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.HUMAN_REQUESTED


def test_the_agent_offering_a_person_after_repeated_refused_tools_makes_a_yes_unresolved(
    seeded_engine,
):
    bench = unverified_bench(seeded_engine)
    bench.session.handle_utterance("balance please")
    bench.run("get_balance")
    offer = bench.run("get_balance")
    bench.session.handle_utterance("yes, connect me")

    bench.run("request_human")

    assert offer.say == lines.CANNOT_HELP_OFFER_PERSON
    assert bench.session.escalation_reason is EscalationReason.UNRESOLVED


# --- verification and consent ---


@pytest.mark.parametrize(
    ("date_of_birth", "last_four"),
    [("1990-01-01", AARAV_LAST_FOUR), (AARAV_DATE_OF_BIRTH, WRONG_LAST_FOUR)],
    ids=["wrong-date", "wrong-digits"],
)
def test_a_failed_verification_escalates_as_verification_failed(
    seeded_engine, date_of_birth, last_four
):
    bench = unverified_bench(seeded_engine)

    bench.verify(date_of_birth, last_four)

    assert bench.session.escalation_reason is EscalationReason.VERIFICATION_FAILED
    assert bench.session.is_waiting_for_a_person is True


def test_a_successful_verification_does_not_escalate(seeded_engine):
    bench = unverified_bench(seeded_engine)

    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert bench.session.escalation_reason is None
    assert bench.session.is_waiting_for_a_person is False


def test_refusing_recording_consent_escalates_as_consent_refused():
    session = CallSession("call-1", "cust-aarav")

    session.handle_utterance("no")

    assert session.escalation_reason is EscalationReason.CONSENT_REFUSED
    assert session.is_waiting_for_a_person is True


def test_two_unclear_consent_answers_escalate_as_consent_refused():
    session = CallSession("call-1", "cust-aarav")

    session.handle_utterance("hmm what?")
    session.handle_utterance("uh huh")

    assert session.escalation_reason is EscalationReason.CONSENT_REFUSED


def test_agreeing_to_recording_does_not_escalate():
    session = CallSession("call-1", "cust-aarav")

    session.handle_utterance("yes")

    assert session.escalation_reason is None
    assert session.is_waiting_for_a_person is False


# --- once waiting, the agent stays quiet ---


@pytest.mark.parametrize("utterance", ["hello?", "my date of birth is 1 January 1990", "yes"])
def test_the_agent_says_nothing_to_a_caller_who_is_waiting_for_a_person(utterance):
    session = CallSession("call-1", "cust-aarav")
    session.handle_utterance("no")

    assert session.handle_utterance(utterance) == Silent()
