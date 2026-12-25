"""When a code action says it ends the call, the gate's spoken reply says so too."""

import pytest
from pipecat.frames.frames import TranscriptionFrame
from pipecat.tests.utils import run_test
from pipecat.utils.time import time_now_iso8601

import callpilot.voice.gate as gate_module
from callpilot.audit.trail import AuditTrail
from callpilot.banking.models import CardBlockReason
from callpilot.banking.seed import seed_customers
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolOutcome
from callpilot.db import create_db_engine, create_tables
from callpilot.voice.gate import ConversationGate
from tests.support import FakeClock


@pytest.fixture
def spoken(monkeypatch) -> list:
    replies: list = []

    async def record_reply(_processor, _session, _recorder, _handover, reply) -> None:
        replies.append(reply)

    monkeypatch.setattr(gate_module, "speak_exact", record_reply)
    return replies


@pytest.fixture
def gate(tmp_path) -> ConversationGate:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'gate.db'}")
    create_tables(engine)
    seed_customers(engine)
    clock = FakeClock()
    call = CallDesk(engine, clock, AuditTrail(engine, clock), lambda _event: None).open_call(
        "cust-aarav"
    )
    session = call.session
    session.state = CallState.CONFIRMING_CARD_BLOCK
    session.request_card_block(CardBlockReason.LOST)
    session.card_block.card_ids = ("card-1",)
    session.card_block.card_label = "debit card"
    return ConversationGate(session, call.recorder, call.handover, call.tool_environment)


async def caller_says_yes(gate: ConversationGate) -> None:
    frame = TranscriptionFrame("yes", "caller", time_now_iso8601(), finalized=True)
    await run_test(gate, frames_to_send=[frame])


@pytest.mark.parametrize("ends_call", [True, False])
async def test_the_spoken_reply_ends_the_call_exactly_when_the_outcome_does(
    gate, spoken, monkeypatch, ends_call
):
    outcome = ToolOutcome({"status": "done"}, say="All done.", ends_call=ends_call)
    monkeypatch.setattr(gate_module, "run_code_action", lambda _env, _session, _name: outcome)

    await caller_says_yes(gate)

    assert [(reply.text, reply.ends_call) for reply in spoken] == [("All done.", ends_call)]


async def test_an_outcome_that_does_not_say_ends_call_by_default_is_not_an_ending(
    gate, spoken, monkeypatch
):
    outcome = ToolOutcome.spoken("done", "All done.")
    monkeypatch.setattr(gate_module, "run_code_action", lambda _env, _session, _name: outcome)

    await caller_says_yes(gate)

    assert spoken[0].ends_call is False
