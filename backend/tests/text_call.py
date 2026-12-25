"""A whole call driven as text: caller text in, spoken text out, the model injected.

Speech-to-text and text-to-speech are left out (text goes straight to the conversation gate and
the agent's words are captured as text). Everything after them is the production path: the
session's utterance handling, tool offers, the tool runner, code-only actions, the keypad entry,
the passcode service and the database.
"""

import json
from collections.abc import Callable

from sqlalchemy import Engine

from callpilot.audit.trail import AuditTrail
from callpilot.conversation.card_block_records import CardBlockRecords
from callpilot.conversation.models import CallDirection
from callpilot.conversation.outbound import OutboundCall, OutboundEnvironment
from callpilot.conversation.passcode_flow import handle_keypad_entry
from callpilot.conversation.session import AskLLM, CallSession, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_code_action, run_tool
from callpilot.conversation.tool_types import CardBlockEnvironment, ToolEnvironment
from callpilot.messaging.outbox import DevOutbox
from callpilot.messaging.sender import OutboxTextSender
from callpilot.verification.passcode import PasscodeService
from callpilot.voice.fake_brain import FakeToolCall, demo_reply
from tests.card_support import code_in
from tests.support import FakeClock

Messages = list[dict]
AskModel = Callable[[AskLLM, Messages], dict]
"""(system prompt and tools for the call's state, conversation so far) -> assistant message."""

MAX_MODEL_RUNS_PER_UTTERANCE = 4


class TextCall:
    def __init__(
        self,
        engine: Engine,
        ask_model: AskModel,
        customer_id: str = "cust-diya",
        outbound: OutboundCall | None = None,
        clock: FakeClock | None = None,
    ):
        """An inbound call, or an outbound one when `outbound` (the borrower and campaign link) is given."""
        self.engine = engine
        self.outbox = DevOutbox()
        self.customer_id = customer_id
        self.spoken: list[str] = []
        self.tools_called: list[str] = []
        self._ask_model = ask_model
        self._messages: Messages = []
        clock = clock or FakeClock()
        passcodes = PasscodeService(engine, clock, OutboxTextSender(self.outbox, clock))
        records = CardBlockRecords(
            AuditTrail(engine, clock), "call-1", lambda tier: None, lambda reason: None
        )
        self._environment = ToolEnvironment(
            engine,
            lambda result: None,
            card_block=CardBlockEnvironment(
                passcodes, records, clock, lambda customer, phone, body: None
            ),
            outbound=OutboundEnvironment(outbound.link, clock) if outbound else None,
        )
        self.session = (
            CallSession(
                "call-1",
                customer_id,
                state=CallState.CONSENT,
                direction=CallDirection.OUTBOUND,
                outbound=outbound,
            )
            if outbound
            else CallSession("call-1", customer_id, state=CallState.T0_OPEN)
        )

    def caller_says(self, text: str) -> None:
        reply = self.session.handle_utterance(text)
        if isinstance(reply, SpeakExact):
            self.spoken.append(reply.text)
        elif isinstance(reply, RunCodeAction):
            self._speak_outcome(run_code_action(self._environment, self.session, reply.action))
        elif isinstance(reply, AskLLM):
            self._messages.append({"role": "user", "content": text})
            self._run_model()

    def caller_types_code_from_the_text_message(self) -> None:
        text = self.outbox.newest_first(self.customer_id)[0]
        reply = handle_keypad_entry(self._environment, self.session, code_in(text.body))
        self.spoken.append(reply.text)

    def _run_model(self) -> None:
        for _ in range(MAX_MODEL_RUNS_PER_UTTERANCE):
            message = self._ask_model(self.session.ask_llm(), self._messages)
            calls = message.get("tool_calls") or []
            self._messages.append(_as_history(message, calls))
            if not calls:
                self.spoken.append(message.get("content") or "")
                return
            if self._run_tools(calls):
                return

    def _run_tools(self, calls: list[dict]) -> bool:
        """Runs the model's tools; True once the system spoke for itself (the model stops)."""
        for call in calls:
            name = call["function"]["name"]
            self.tools_called.append(name)
            arguments = json.loads(call["function"].get("arguments") or "{}")
            outcome = run_tool(self._environment, self.session, name, arguments)
            self._messages.append(
                {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(outcome.result)}
            )
            if outcome.say is not None:
                self.spoken.append(outcome.say)
                return True
        return False

    def _speak_outcome(self, outcome) -> None:
        if outcome.say is not None:
            self.spoken.append(outcome.say)


def _as_history(message: dict, calls: list[dict]) -> dict:
    kept = {"role": "assistant", "content": message.get("content")}
    return {**kept, "tool_calls": calls} if calls else kept


def fake_model(ask: AskLLM, messages: Messages) -> dict:
    """The offline stand-in brain, in the shape of a chat-completions assistant message."""
    reply = demo_reply(messages, [tool.name for tool in ask.tools])
    if isinstance(reply, FakeToolCall):
        call = {
            "id": f"call-{len(messages)}",
            "type": "function",
            "function": {"name": reply.name, "arguments": json.dumps(reply.arguments)},
        }
        return {"role": "assistant", "content": None, "tool_calls": [call]}
    return {"role": "assistant", "content": reply}
