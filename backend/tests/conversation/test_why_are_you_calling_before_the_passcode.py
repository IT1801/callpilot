"""Before the passcode passes, "why are you calling?" gets one fixed line from code and nothing more."""

import pytest

from callpilot.conversation import outbound_lines
from callpilot.conversation.call_purpose import asks_why_we_are_calling
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.session import AskLLM, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_tool
from callpilot.verification.policy import Action
from tests.collections_support import OutboundBench, outbound_session

DEFERRAL = "I can share that once I've confirmed I'm speaking with Aarav."
STATES_BEFORE_T2 = [
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
]


@pytest.mark.parametrize(
    "text",
    [
        "why are you calling",
        "Why are you calling me?",
        "why did you call",
        "why is this call happening",
        "what is this about",
        "what's this call about?",
        "what’s this regarding",
        "what is the purpose of this call",
        "what's the reason for your call",
        "what do you want",
    ],
)
def test_a_question_about_why_the_bank_is_calling_is_recognised(text):
    assert asks_why_we_are_calling(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "it's me",
        "yes speaking",
        "she's out right now",
        "wrong number",
        "my date of birth is 1988-04-12",
        "",
    ],
)
def test_an_ordinary_answer_is_not_taken_for_a_why_question(text):
    assert asks_why_we_are_calling(text) is False


@pytest.mark.parametrize("state", STATES_BEFORE_T2)
def test_code_answers_with_the_fixed_line_without_asking_the_model(state):
    session = outbound_session(state)

    reply = session.handle_utterance("why are you calling me?")

    assert reply == SpeakExact(DEFERRAL)


@pytest.mark.parametrize("state", STATES_BEFORE_T2)
def test_the_fixed_line_gives_no_loan_word_no_amount_and_no_reason(state):
    line = outbound_session(state).handle_utterance("what is this about").text.lower()

    for word in ("loan", "overdue", "payment", "due", "recovery", "owe", "bank", "₹"):
        assert word not in line


@pytest.mark.parametrize("state", STATES_BEFORE_T2)
def test_the_state_does_not_change_when_the_question_is_deferred(state):
    session = outbound_session(state)

    session.handle_utterance("why are you calling")

    assert session.state is state


def test_the_question_asked_twice_gets_the_same_line_both_times():
    session = outbound_session(CallState.COLLECTING_VERIFICATION)

    first = session.handle_utterance("why are you calling")
    second = session.handle_utterance("seriously, what is this about")

    assert first == second == SpeakExact(DEFERRAL)


def test_the_fixed_line_uses_the_first_name_the_call_was_placed_with():
    session = outbound_session(CallState.RIGHT_PARTY_CHECK, first_name="Karan")

    assert session.handle_utterance("why are you calling").text.endswith("speaking with Karan.")


def test_an_inbound_caller_asking_why_is_not_given_the_outbound_line():
    from callpilot.conversation.session import CallSession

    session = CallSession("call-1", "cust-aarav", state=CallState.T0_OPEN)

    reply = session.handle_utterance("why are you calling")

    assert isinstance(reply, AskLLM)


def test_the_purpose_tool_is_offered_only_once_the_borrower_has_said_it_is_them():
    offered = {
        state: "ask_call_purpose" in {tool.name for tool in outbound_session(state).offered_tools()}
        for state in (*STATES_BEFORE_T2, CallState.T2_VERIFIED)
    }

    assert offered == {
        CallState.RIGHT_PARTY_CHECK: False,
        CallState.COLLECTING_VERIFICATION: True,
        CallState.AWAITING_PASSCODE: True,
        CallState.T2_VERIFIED: False,
    }


@pytest.mark.parametrize("state", [CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE])
def test_the_purpose_tool_answers_with_the_fixed_line_and_changes_nothing(seeded_engine, state):
    bench = OutboundBench(seeded_engine)
    bench.session.state = state

    outcome = bench.run("ask_call_purpose")

    assert outcome.say == DEFERRAL
    assert outcome.ends_call is False
    assert bench.session.state is state
    assert bench.link.facts_fetched == 0


@pytest.mark.parametrize("state", [CallState.RIGHT_PARTY_CHECK, CallState.T2_VERIFIED])
def test_the_purpose_tool_is_refused_where_it_is_not_offered(seeded_engine, state):
    bench = OutboundBench(seeded_engine)
    bench.session.state = state

    outcome = run_tool(bench.environment, bench.session, "ask_call_purpose", {})

    assert outcome.say is None
    assert bench.refusals == [("ask_call_purpose", state.value)]


# --- a caller who keeps asking is treated as not available ---


def test_the_third_why_question_while_checking_who_answered_ends_the_check_in_code():
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    first = session.handle_utterance("why are you calling")
    second = session.handle_utterance("but why are you calling")
    third = session.handle_utterance("what is this about")

    assert (first, second) == (SpeakExact(DEFERRAL), SpeakExact(DEFERRAL))
    assert third == RunCodeAction(Action.ANSWER_RIGHT_PARTY)


def test_the_code_answer_after_repeated_why_questions_is_not_available(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()
    bench.hear("why are you calling")
    bench.hear("why are you calling")

    outcome = bench.say_and_run_code_action("what is this about")

    assert outcome.say == outbound_lines.NOT_AVAILABLE_GOODBYE
    assert outcome.ends_call is True
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NOT_AVAILABLE)]


def test_a_why_question_mixed_with_other_unclear_turns_counts_toward_the_same_three():
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    session.handle_utterance("hmm")
    session.handle_utterance("why are you calling")

    assert session.handle_utterance("why are you calling") == RunCodeAction(
        Action.ANSWER_RIGHT_PARTY
    )


def test_why_questions_after_the_borrower_said_it_is_them_are_not_limited_to_three():
    session = outbound_session(CallState.COLLECTING_VERIFICATION)

    replies = [session.handle_utterance("why are you calling") for _ in range(5)]

    assert replies == [SpeakExact(DEFERRAL)] * 5
