"""A session picks its prompt and tools by call direction, never mixing them, and fails closed without tables."""

import pytest

from callpilot.banking.models import CardBlockReason
from callpilot.conversation import session as session_module
from callpilot.conversation.models import CallDirection
from callpilot.conversation.outbound_prompts import outbound_system_prompt_for
from callpilot.conversation.outbound_tools import outbound_tools_for
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.session import AskLLM, CallSession, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolOutcome
from callpilot.conversation.tools import tools_for
from tests.collections_support import outbound_session


def session_in(state: CallState, **fields) -> CallSession:
    return CallSession(call_id="call-1", customer_id="cust-aarav", state=state, **fields)


def test_call_direction_values_are_inbound_and_outbound():
    assert [direction.value for direction in CallDirection] == ["inbound", "outbound"]


def test_a_new_session_is_an_inbound_call():
    assert session_in(CallState.CONSENT).direction is CallDirection.INBOUND


@pytest.mark.parametrize("state", [CallState.T0_OPEN, CallState.T1_VERIFIED, CallState.T2_VERIFIED])
def test_an_inbound_session_asks_the_model_with_the_inbound_prompt_and_tools(state):
    reply = session_in(state).ask_llm()

    assert reply == AskLLM(system_prompt_for(state), tools_for(state, has_card_block_request=False))


def test_an_inbound_session_with_a_card_block_offers_the_card_block_tools():
    session = session_in(CallState.COLLECTING_VERIFICATION)
    session.request_card_block(CardBlockReason.LOST)

    expected = tools_for(CallState.COLLECTING_VERIFICATION, has_card_block_request=True)

    assert session.offered_tools() == expected
    assert expected != tools_for(CallState.COLLECTING_VERIFICATION)


OUTBOUND_STATES_THAT_ASK_THE_MODEL = [
    CallState.RIGHT_PARTY_CHECK,
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
    CallState.T2_VERIFIED,
]
INBOUND_ONLY_TOOLS = {"start_card_block", "choose_card_to_block", "decline_out_of_scope"}
OUTBOUND_ONLY_TOOLS = {"answer_right_party", "outbound_decline", "propose_promise"}
INBOUND_STATES_WITH_TOOLS = [
    CallState.T0_OPEN,
    CallState.COLLECTING_VERIFICATION,
    CallState.T1_VERIFIED,
    CallState.AWAITING_PASSCODE,
    CallState.T2_VERIFIED,
]


def tool_names(tools) -> set[str]:
    return {tool.name for tool in tools}


@pytest.mark.parametrize("state", OUTBOUND_STATES_THAT_ASK_THE_MODEL)
def test_an_outbound_session_asks_the_model_with_the_outbound_prompt_and_tools(state):
    session = outbound_session(state)

    reply = session.ask_llm()

    assert reply == AskLLM(
        outbound_system_prompt_for(state, "Aarav", session.promise), outbound_tools_for(state)
    )
    assert reply.system_prompt != system_prompt_for(state)


@pytest.mark.parametrize("state", OUTBOUND_STATES_THAT_ASK_THE_MODEL)
def test_an_outbound_session_never_offers_an_inbound_only_tool(state):
    offered = tool_names(outbound_session(state).offered_tools())

    assert offered
    assert offered.isdisjoint(INBOUND_ONLY_TOOLS)


@pytest.mark.parametrize("state", INBOUND_STATES_WITH_TOOLS)
@pytest.mark.parametrize("has_card_block", [False, True])
def test_an_inbound_session_never_offers_an_outbound_only_tool(state, has_card_block):
    session = session_in(state)
    if has_card_block:
        session.request_card_block(CardBlockReason.LOST)

    offered = tool_names(session.offered_tools())

    assert offered
    assert offered.isdisjoint(OUTBOUND_ONLY_TOOLS)


def test_the_outbound_prompt_is_written_for_the_first_name_the_session_was_given():
    session = outbound_session(CallState.RIGHT_PARTY_CHECK, first_name="Diya")

    assert "Diya" in session.ask_llm().system_prompt
    assert "Aarav" not in session.ask_llm().system_prompt


def test_an_outbound_utterance_in_the_right_party_check_asks_the_model_with_outbound_tables():
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    reply = session.handle_utterance("hello")

    assert reply == AskLLM(
        outbound_system_prompt_for(CallState.RIGHT_PARTY_CHECK, "Aarav", None),
        outbound_tools_for(CallState.RIGHT_PARTY_CHECK),
    )


def test_an_outbound_flow_that_loses_its_tool_table_refuses_instead_of_using_the_inbound_one(
    monkeypatch,
):
    monkeypatch.delitem(session_module.TOOLS_FOR_FLOW, CallDirection.OUTBOUND)
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    with pytest.raises(KeyError):
        session.offered_tools()


def test_an_outbound_flow_with_tools_but_no_prompt_still_refuses_to_ask_the_model(monkeypatch):
    monkeypatch.delitem(session_module.SYSTEM_PROMPT_FOR_FLOW, CallDirection.OUTBOUND)
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    with pytest.raises(KeyError):
        session.ask_llm()


def test_an_outbound_flow_with_a_prompt_but_no_tools_still_refuses_to_ask_the_model(monkeypatch):
    monkeypatch.delitem(session_module.TOOLS_FOR_FLOW, CallDirection.OUTBOUND)
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    with pytest.raises(KeyError):
        session.ask_llm()


def test_an_outbound_utterance_that_reaches_the_model_fails_when_its_tables_are_gone(monkeypatch):
    monkeypatch.delitem(session_module.SYSTEM_PROMPT_FOR_FLOW, CallDirection.OUTBOUND)
    monkeypatch.delitem(session_module.TOOLS_FOR_FLOW, CallDirection.OUTBOUND)
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    with pytest.raises(KeyError):
        session.handle_utterance("hello")


# --- is_wrapping_up and needs_step_up ---


def test_a_call_is_wrapping_up_only_in_the_wrapping_up_state():
    flags = {state: session_in(state).is_wrapping_up for state in CallState}

    assert [state for state, flag in flags.items() if flag] == [CallState.WRAPPING_UP]


@pytest.mark.parametrize("reason", list(CardBlockReason))
def test_a_session_with_a_card_block_request_needs_a_step_up(reason):
    session = session_in(CallState.COLLECTING_VERIFICATION)
    session.request_card_block(reason)

    assert session.needs_step_up is True


def test_a_session_without_a_card_block_request_does_not_need_a_step_up():
    assert session_in(CallState.COLLECTING_VERIFICATION).needs_step_up is False


# --- ends_call defaults ---


def test_a_spoken_reply_does_not_end_the_call_unless_asked():
    assert SpeakExact("Hello").ends_call is False
    assert SpeakExact("Goodbye", ends_call=True).ends_call is True


def test_a_tool_outcome_does_not_end_the_call_unless_asked():
    assert ToolOutcome({"status": "ok"}).ends_call is False
    assert ToolOutcome.spoken("ok", "Fine").ends_call is False
    assert ToolOutcome({"status": "ok"}, say="Bye", ends_call=True).ends_call is True
