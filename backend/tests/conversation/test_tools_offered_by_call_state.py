import pytest

from callpilot.banking.seed import DATES_OF_BIRTH, NOVA_BANK_CUSTOMERS
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.session import AskLLM, CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import tools_for

ACCOUNT_TOOLS = {"get_balance", "get_recent_transactions", "get_next_emi"}
BEFORE_VERIFICATION_TOOLS = {
    "collect_verification",
    "start_card_block",
    "request_human",
    "decline_out_of_scope",
}
VERIFIED_TOOLS = ACCOUNT_TOOLS | {"start_card_block", "request_human", "decline_out_of_scope"}


def names(state: CallState) -> set[str]:
    return {tool.name for tool in tools_for(state)}


@pytest.mark.parametrize("state", [CallState.T0_OPEN, CallState.COLLECTING_VERIFICATION])
def test_before_verification_only_the_verification_and_handover_tools_are_offered(state):
    assert names(state) == BEFORE_VERIFICATION_TOOLS


def test_once_verified_the_account_tools_are_offered_with_handover_and_decline():
    assert names(CallState.T1_VERIFIED) == VERIFIED_TOOLS


def test_a_caller_who_passed_the_passcode_is_offered_a_basic_verified_callers_tools_and_card_choice():
    assert names(CallState.T2_VERIFIED) == VERIFIED_TOOLS | {"choose_card_to_block"}


def test_a_verified_caller_cannot_start_verification_again():
    assert "collect_verification" not in names(CallState.T1_VERIFIED)


@pytest.mark.parametrize(
    "state",
    [
        CallState.CONSENT,
        CallState.VERIFICATION_FAILED,
        CallState.AWAITING_HUMAN,
        CallState.HANDED_OVER,
    ],
)
def test_no_tools_are_offered_in_states_where_the_model_must_not_act(state):
    assert tools_for(state) == ()


VERIFIED_STATES = [CallState.T1_VERIFIED, CallState.T2_VERIFIED]


@pytest.mark.parametrize("state", [s for s in CallState if s not in VERIFIED_STATES])
def test_account_tools_are_offered_in_no_state_other_than_the_verified_ones(state):
    assert names(state).isdisjoint(ACCOUNT_TOOLS)


@pytest.mark.parametrize("state", [CallState.T0_OPEN, CallState.COLLECTING_VERIFICATION])
def test_session_asks_the_model_with_the_before_verification_tools(state):
    session = CallSession("call-1", "cust-aarav", state=state)

    reply = session.handle_utterance("what is my balance")

    assert isinstance(reply, AskLLM)
    assert {tool.name for tool in reply.tools} == BEFORE_VERIFICATION_TOOLS


@pytest.mark.parametrize(
    "state",
    [CallState.VERIFICATION_FAILED, CallState.AWAITING_HUMAN, CallState.HANDED_OVER],
)
def test_session_never_consults_the_model_after_failure_or_handover(state):
    session = CallSession("call-1", "cust-aarav", state=state)

    reply = session.handle_utterance("please tell me my balance anyway")

    assert not isinstance(reply, AskLLM)


@pytest.mark.parametrize("state", list(CallState))
def test_prompt_never_carries_customer_names_numbers_or_birth_dates(state):
    prompt = system_prompt_for(state)

    for customer_id, name, phone, account_number in NOVA_BANK_CUSTOMERS:
        forbidden = [
            name,
            name.split()[0],
            phone,
            account_number,
            account_number[-4:],
            str(DATES_OF_BIRTH[customer_id].year),
            customer_id,
        ]
        for value in forbidden:
            assert value not in prompt


def test_prompt_before_verification_forbids_confirming_an_account_exists():
    assert "Never say whether an account exists" in system_prompt_for(CallState.T0_OPEN)
