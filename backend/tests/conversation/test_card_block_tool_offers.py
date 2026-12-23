"""Which tools each call state offers the model, and that blocking is never one of them."""

import pytest

from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import TOOL_HANDLERS
from callpilot.conversation.tools import TOOLS_BY_STATE, tools_for
from callpilot.verification.policy import Action

ACCOUNT_TOOLS = {"get_balance", "get_recent_transactions", "get_next_emi"}


def names(state: CallState) -> set[str]:
    return {tool.name for tool in tools_for(state)}


@pytest.mark.parametrize("state", list(CallState))
def test_blocking_a_card_is_offered_to_the_model_in_no_state(state):
    assert Action.BLOCK_CARD.value not in names(state)


def test_blocking_a_card_has_no_model_tool_handler():
    assert Action.BLOCK_CARD.value not in TOOL_HANDLERS


def test_no_tool_in_any_list_is_named_after_the_block_action():
    every_name = {tool.name for tools in TOOLS_BY_STATE.values() for tool in tools}

    assert "block_card" not in every_name


@pytest.mark.parametrize(
    "state", [CallState.T0_OPEN, CallState.COLLECTING_VERIFICATION, CallState.T1_VERIFIED]
)
def test_the_model_can_start_a_card_block_before_the_passcode(state):
    assert "start_card_block" in names(state)


def test_while_waiting_for_the_passcode_the_model_can_resend_it_ask_for_a_person_or_decline():
    assert names(CallState.AWAITING_PASSCODE) == {
        "resend_passcode",
        "request_human",
        "decline_out_of_scope",
    }


def test_while_waiting_for_the_passcode_no_account_tool_is_offered():
    assert names(CallState.AWAITING_PASSCODE).isdisjoint(ACCOUNT_TOOLS)


def test_while_waiting_for_the_passcode_the_model_cannot_start_another_card_block():
    assert "start_card_block" not in names(CallState.AWAITING_PASSCODE)


def test_the_model_has_no_turn_while_the_caller_is_confirming_the_block():
    assert tools_for(CallState.CONFIRMING_CARD_BLOCK) == ()


def test_after_the_passcode_the_caller_keeps_the_account_tools_and_can_ask_again():
    assert names(CallState.T2_VERIFIED) == ACCOUNT_TOOLS | {
        "choose_card_to_block",
        "start_card_block",
        "request_human",
        "decline_out_of_scope",
    }


def test_the_start_card_block_tool_takes_only_a_reason_the_system_understands():
    tool = next(t for t in tools_for(CallState.T0_OPEN) if t.name == "start_card_block")

    assert tool.required == ("reason",)
    assert tool.properties["reason"]["enum"] == ["lost", "stolen", "suspected_fraud"]


def test_the_start_card_block_tool_has_no_card_argument_for_the_model_to_fill_in():
    tool = next(t for t in tools_for(CallState.T0_OPEN) if t.name == "start_card_block")

    assert set(tool.properties) == {"reason"}


def test_while_verifying_for_a_card_block_the_model_is_not_offered_start_card_block_again():
    offered = {
        tool.name
        for tool in tools_for(CallState.COLLECTING_VERIFICATION, has_card_block_request=True)
    }

    assert offered == {"collect_verification", "request_human", "decline_out_of_scope"}


def test_a_call_that_has_not_asked_for_a_block_is_still_offered_start_card_block_when_verifying():
    assert "start_card_block" in names(CallState.COLLECTING_VERIFICATION)
