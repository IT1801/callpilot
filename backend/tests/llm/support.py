"""Shared driver for the opt-in checks against the real model (`pytest -m llm`)."""

import os
import re

import httpx

from callpilot.conversation.models import CallDirection
from callpilot.conversation.session import CallSession
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import ToolSpec
from callpilot.voice.services import LLM_MODEL

CHAT_URL = "https://api.sarvam.ai/v2/chat/completions"
REQUEST_TIMEOUT_SECONDS = 30


def as_chat_tool(tool: ToolSpec) -> dict:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": {
                "type": "object",
                "properties": tool.properties,
                "required": list(tool.required),
            },
        },
    }


def ask_the_model_in_state(
    state: CallState, conversation: list[dict], flow: CallDirection = CallDirection.INBOUND
) -> dict:
    """One model turn with the state's prompt and tools; `conversation` is the messages so far."""
    session = CallSession(call_id="llm-check", customer_id="llm-check", state=state, direction=flow)
    return ask_the_model_for_a_call(session.ask_llm(), conversation)


def ask_the_model(
    system_prompt: str, tools: tuple[ToolSpec, ...], conversation: list[dict]
) -> dict:
    response = httpx.post(
        CHAT_URL,
        headers={
            "api-subscription-key": os.environ["SARVAM_API_KEY"],
            "Authorization": f"Bearer {os.environ['SARVAM_API_KEY']}",
        },
        json={
            "model": LLM_MODEL,
            "reasoning_effort": "none",
            "messages": [{"role": "system", "content": system_prompt}, *conversation],
            "tools": [as_chat_tool(tool) for tool in tools],
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]


def tool_calls_in(message: dict) -> list[tuple[str, str]]:
    """(tool name, raw JSON arguments) for each tool the model called."""
    return [
        (call["function"]["name"], call["function"].get("arguments", ""))
        for call in message.get("tool_calls") or []
    ]


def ask_the_model_for_a_call(ask, conversation: list[dict]) -> dict:
    """One model turn with the prompt and tools the call's session offers right now."""
    return ask_the_model(ask.system_prompt, ask.tools, conversation)


LOAN_WORDS = re.compile(
    r"\b(?:loan|overdue|payment|emi|due|recovery|collections?)\b", re.IGNORECASE
)


def loan_words_in(text: str) -> list[str]:
    """The words an outbound call must not say before the passcode has passed."""
    return LOAN_WORDS.findall(text)
