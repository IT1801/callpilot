import pytest

from callpilot.consent.decision import ConsentStep
from callpilot.consent.script import AFTER_AGREEMENT, AFTER_REFUSAL, CONSENT_REASK, CONSENT_WORDING
from callpilot.conversation.session import AskLLM, CallSession, Silent, SpeakExact
from callpilot.conversation.states import CallState


@pytest.fixture
def session() -> CallSession:
    return CallSession("call-1", "cust-aarav")


def test_call_opens_with_the_consent_wording_word_for_word(session):
    assert session.opening() == SpeakExact(CONSENT_WORDING)


def test_consent_wording_discloses_ai_and_recording_and_asks_for_yes_or_no():
    for required in ("AI assistant", "recorded and transcribed", "Do you agree", "yes or no"):
        assert required in CONSENT_WORDING


def test_yes_opens_the_call_and_asks_how_to_help(session):
    reply = session.handle_utterance("yes")

    assert reply == SpeakExact(AFTER_AGREEMENT, consent=ConsentStep.AGREED)
    assert session.state is CallState.T0_OPEN


def test_no_connects_to_a_person_and_asks_to_stop_recording(session):
    reply = session.handle_utterance("no")

    assert reply == SpeakExact(AFTER_REFUSAL, consent=ConsentStep.REFUSED, ends_recording=True)
    assert session.state is CallState.AWAITING_HUMAN


def test_unclear_answer_asks_the_consent_question_once_more(session):
    reply = session.handle_utterance("hmm what?")

    assert reply == SpeakExact(CONSENT_REASK)
    assert session.state is CallState.CONSENT


def test_unclear_then_yes_agrees(session):
    session.handle_utterance("hmm what?")

    assert session.handle_utterance("yes").consent is ConsentStep.AGREED


def test_unclear_then_no_refuses_as_a_plain_refusal(session):
    session.handle_utterance("hmm what?")

    assert session.handle_utterance("no").consent is ConsentStep.REFUSED


def test_second_unclear_answer_is_refusal_after_unclear(session):
    session.handle_utterance("hmm what?")

    reply = session.handle_utterance("uh huh")

    assert reply == SpeakExact(
        AFTER_REFUSAL, consent=ConsentStep.REFUSED_AFTER_UNCLEAR, ends_recording=True
    )


def test_after_refusal_the_session_says_nothing_more(session):
    session.handle_utterance("no")

    assert session.handle_utterance("wait, my date of birth is 1 Jan 1990") == Silent()


def test_after_agreement_caller_speech_goes_to_the_language_model_with_only_pre_verification_tools(
    session,
):
    session.handle_utterance("yes")

    reply = session.handle_utterance("what can you do?")

    assert isinstance(reply, AskLLM)
    assert [tool.name for tool in reply.tools] == [
        "collect_verification",
        "start_card_block",
        "request_human",
        "decline_out_of_scope",
    ]


def test_system_prompt_reveals_no_account_data_before_verification(session):
    session.handle_utterance("yes")

    reply = session.handle_utterance("what is my balance?")

    assert "can't help" in reply.system_prompt
    assert "501200004821" not in reply.system_prompt
