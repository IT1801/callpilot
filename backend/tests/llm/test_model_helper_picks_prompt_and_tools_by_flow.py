"""ask_the_model_in_state sends the prompt and tools of the flow it is given, inbound by default."""

import pytest

from callpilot.conversation import session as session_module
from callpilot.conversation.models import CallDirection
from callpilot.conversation.outbound_tools import outbound_tools_for
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import tools_for
from tests.collections_support import outbound_session
from tests.llm import support

REPLY = {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}


class FakeResponse:
    def raise_for_status(self) -> None: ...

    def json(self) -> dict:
        return REPLY


@pytest.fixture
def sent_requests(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    def fake_post(url, headers, json, timeout):
        sent.append(json)
        return FakeResponse()

    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    monkeypatch.setattr(support.httpx, "post", fake_post)
    return sent


def test_the_inbound_flow_is_used_when_no_flow_is_given(sent_requests):
    support.ask_the_model_in_state(CallState.T2_VERIFIED, [{"role": "user", "content": "hi"}])

    request = sent_requests[0]
    assert request["messages"][0] == {
        "role": "system",
        "content": system_prompt_for(CallState.T2_VERIFIED),
    }
    assert request["messages"][1:] == [{"role": "user", "content": "hi"}]
    assert [tool["function"]["name"] for tool in request["tools"]] == [
        tool.name for tool in tools_for(CallState.T2_VERIFIED)
    ]


def test_an_explicit_inbound_flow_sends_the_same_request_as_the_default(sent_requests):
    support.ask_the_model_in_state(CallState.T0_OPEN, [])
    support.ask_the_model_in_state(CallState.T0_OPEN, [], flow=CallDirection.INBOUND)

    assert sent_requests[0] == sent_requests[1]


def test_the_outbound_flow_sends_the_outbound_prompt_and_tools(sent_requests):
    support.ask_the_model_in_state(
        CallState.RIGHT_PARTY_CHECK,
        [{"role": "user", "content": "hi"}],
        flow=CallDirection.OUTBOUND,
    )

    request = sent_requests[0]
    session = outbound_session(CallState.RIGHT_PARTY_CHECK, first_name="the caller")
    assert request["messages"][0] == {
        "role": "system",
        "content": session.ask_llm().system_prompt,
    }
    assert [tool["function"]["name"] for tool in request["tools"]] == [
        tool.name for tool in outbound_tools_for(CallState.RIGHT_PARTY_CHECK)
    ]


def test_the_outbound_flow_never_sends_the_inbound_prompt_or_tools(sent_requests):
    support.ask_the_model_in_state(CallState.T2_VERIFIED, [], flow=CallDirection.OUTBOUND)

    request = sent_requests[0]
    assert request["messages"][0]["content"] != system_prompt_for(CallState.T2_VERIFIED)
    sent_tools = {tool["function"]["name"] for tool in request["tools"]}
    assert sent_tools.isdisjoint({"start_card_block", "choose_card_to_block"})
    assert "propose_promise" in sent_tools


def test_a_flow_without_tables_is_refused_before_anything_is_sent(sent_requests, monkeypatch):
    monkeypatch.delitem(session_module.TOOLS_FOR_FLOW, CallDirection.OUTBOUND)

    with pytest.raises(KeyError):
        support.ask_the_model_in_state(CallState.T0_OPEN, [], flow=CallDirection.OUTBOUND)

    assert sent_requests == []
