"""An outbound call opens with the outbound greeting, then confirms who answered before anything else."""

import pytest

from callpilot.consent.decision import ConsentStep
from callpilot.consent.script import (
    AFTER_REFUSAL,
    CONSENT_WORDING,
    DISCLOSURE_AND_CONSENT_QUESTION,
    INBOUND_GREETING,
)
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.session import AskLLM, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_tool
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Action
from tests.collections_support import OutboundBench, outbound_session

OUTBOUND_OPENING = (
    "Hello, this is CallPilot, an AI assistant calling from Nova Bank. "
    "This call is recorded and transcribed for quality and security. "
    "Do you agree to continue? Please say yes or no."
)


def test_the_outbound_call_opens_with_the_outbound_greeting_and_the_consent_question():
    assert outbound_session().opening() == SpeakExact(OUTBOUND_OPENING)


def test_the_outbound_opening_uses_the_phase_1_disclosure_and_question_word_for_word():
    assert outbound_session().opening().text.endswith(DISCLOSURE_AND_CONSENT_QUESTION)
    assert CONSENT_WORDING == INBOUND_GREETING + DISCLOSURE_AND_CONSENT_QUESTION


def test_the_outbound_opening_does_not_use_the_inbound_welcome():
    assert "Welcome to Nova Bank" not in outbound_session().opening().text


def test_the_outbound_opening_gives_no_reason_for_the_call():
    opening = outbound_session().opening().text.lower()

    assert not any(word in opening for word in ("loan", "overdue", "payment", "due", "recovery"))


def test_after_the_borrower_agrees_the_agent_asks_for_them_by_the_first_name_from_the_bank(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)

    reply = bench.agree_to_recording()

    assert reply == SpeakExact("Thank you. May I speak with Aarav?", consent=ConsentStep.AGREED)
    assert bench.session.state is CallState.RIGHT_PARTY_CHECK


def test_the_first_name_asked_for_is_the_one_the_call_was_placed_with():
    session = outbound_session(first_name="Karan")

    assert session.handle_utterance("yes").text == "Thank you. May I speak with Karan?"


def test_a_borrower_who_refuses_recording_goes_to_a_person_with_the_phase_1_line():
    session = outbound_session()

    reply = session.handle_utterance("no")

    assert reply == SpeakExact(AFTER_REFUSAL, consent=ConsentStep.REFUSED, ends_recording=True)
    assert session.state is CallState.AWAITING_HUMAN
    assert session.escalation_reason is EscalationReason.CONSENT_REFUSED


def test_an_unclear_answer_to_the_consent_question_is_asked_once_more():
    session = outbound_session()

    reply = session.handle_utterance("hmm what")

    assert isinstance(reply, SpeakExact)
    assert session.state is CallState.CONSENT


# --- the right-party check ---


def test_only_the_answer_tool_and_a_person_are_offered_while_checking_who_answered():
    tools = outbound_session(CallState.RIGHT_PARTY_CHECK).offered_tools()

    assert [tool.name for tool in tools] == ["answer_right_party", "request_human"]


def test_when_the_borrower_says_it_is_them_the_agent_asks_for_both_verification_items(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    outcome = bench.run("answer_right_party", answer="it_is_me")

    assert outcome.say == lines.ASK_FOR_BOTH_ITEMS
    assert bench.session.state is CallState.COLLECTING_VERIFICATION


@pytest.mark.parametrize(
    "answer", ["not_available", "third_party", "wrong_number", "unclear", "asks_why"]
)
def test_any_answer_other_than_it_is_me_is_treated_as_not_available_and_the_call_ends(
    seeded_engine, answer
):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    outcome = bench.run("answer_right_party", answer=answer)

    assert outcome.say == outbound_lines.NOT_AVAILABLE_GOODBYE
    assert outcome.ends_call is True
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)]


def test_a_tool_call_with_no_answer_is_treated_as_not_available(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    outcome = bench.run("answer_right_party")

    assert outcome.ends_call is True
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)]


def test_the_not_available_goodbye_gives_no_purpose_no_detail_and_no_message():
    line = outbound_lines.NOT_AVAILABLE_GOODBYE.lower()

    assert line == "thank you, we'll try another time."


def test_a_borrower_who_is_not_available_is_never_asked_for_verification(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()
    bench.run("answer_right_party", answer="third_party")

    assert bench.session.state is CallState.RIGHT_PARTY_CHECK
    assert bench.link.facts_fetched == 0
    assert bench.verification_results == []


def test_the_model_is_asked_on_the_first_two_unclear_turns_and_code_decides_after_that(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    first, second = bench.hear("hmm"), bench.hear("uh")
    third = bench.hear("what")

    assert isinstance(first, AskLLM) and isinstance(second, AskLLM)
    assert third == RunCodeAction(Action.ANSWER_RIGHT_PARTY)


def test_a_third_turn_with_no_clear_answer_ends_the_call_as_not_available(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()
    bench.hear("hmm"), bench.hear("uh")

    outcome = bench.say_and_run_code_action("what")

    assert outcome.say == outbound_lines.NOT_AVAILABLE_GOODBYE
    assert outcome.ends_call is True
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)]


def test_a_borrower_asking_for_a_person_before_confirming_who_they_are_is_connected(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    outcome = bench.run("request_human")

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert outcome.ends_call is False


def test_a_model_call_to_a_tool_not_offered_in_the_right_party_check_is_refused(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    outcome = run_tool(bench.environment, bench.session, "propose_promise", {})

    assert outcome.say is None
    assert bench.refusals == [("propose_promise", "right_party_check")]
