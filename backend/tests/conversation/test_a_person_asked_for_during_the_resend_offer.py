"""While the agent offers a new code, asking for a person wins over everything else."""

import pytest

from callpilot.conversation.passcode_flow import PasscodeExpiryWatch
from callpilot.conversation.session import AskLLM, RunCodeAction
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from callpilot.escalation.urgency import is_urgent
from callpilot.verification.policy import Action
from tests.card_support import CardBench


@pytest.fixture
def offered_a_new_code(seeded_engine) -> CardBench:
    bench = CardBench(seeded_engine)
    bench.reach_passcode_step()
    bench.clock.advance(minutes=5)
    PasscodeExpiryWatch(bench.session, bench.environment, bench.clock).next_action()
    assert bench.session.is_answering_resend_offer
    return bench


@pytest.mark.parametrize(
    "said",
    [
        "can I speak to a person",
        "yes, please connect me to a person",
        "I didn't get the code, let me talk to someone",
        "send it again or give me a supervisor",
    ],
)
def test_asking_for_a_person_is_a_request_for_a_person_even_with_other_words_in_it(
    offered_a_new_code, said
):
    assert offered_a_new_code.session.handle_utterance(said) == RunCodeAction(Action.REQUEST_HUMAN)


def test_asking_for_a_person_hands_the_card_block_call_over_as_urgent(offered_a_new_code):
    bench = offered_a_new_code
    bench.session.handle_utterance("yes, connect me to a person")

    bench.run_code_action(Action.REQUEST_HUMAN)

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.PASSCODE_EXPIRED
    assert is_urgent(bench.handover_context())


def test_asking_for_a_person_sends_no_new_code(offered_a_new_code):
    bench = offered_a_new_code
    bench.session.handle_utterance("yes, connect me to a person")
    bench.run_code_action(Action.REQUEST_HUMAN)

    assert len(bench.texts) == 1


@pytest.mark.parametrize(
    "said",
    [
        "I didn't get what you said",
        "sorry, I didn't get what you said",
        "what you said, I missed it",
    ],
)
def test_not_hearing_the_agent_is_not_a_request_for_a_new_code_and_goes_to_the_model(
    offered_a_new_code, said
):
    reply = offered_a_new_code.session.handle_utterance(said)

    assert isinstance(reply, AskLLM)
    assert offered_a_new_code.session.state is CallState.AWAITING_PASSCODE
    assert len(offered_a_new_code.texts) == 1


@pytest.mark.parametrize(
    "said", ["I didn't get the code", "send it again", "yes", "yeah send it", "yes nation"]
)
def test_asking_for_a_new_code_still_sends_one(offered_a_new_code, said):
    assert offered_a_new_code.session.handle_utterance(said) == RunCodeAction(
        Action.RESEND_PASSCODE
    )


def test_saying_no_still_hands_the_call_to_a_person(offered_a_new_code):
    assert offered_a_new_code.session.handle_utterance("no thanks") == RunCodeAction(
        Action.REQUEST_HUMAN
    )
