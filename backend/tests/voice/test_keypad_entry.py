"""Keypad entries: how the browser message becomes a frame, and that the digits stay off the line."""

import json

import pytest
from pipecat.frames.frames import (
    EndFrame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
    TTSSpeakFrame,
)
from pipecat.tests.utils import run_test
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation import lines
from callpilot.conversation.models import Speaker, Turn
from callpilot.conversation.passcode_flow import KEYPAD_ENTRY_TURN_TEXT
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_tool
from callpilot.db import create_db_engine, create_tables
from callpilot.messaging.outbox import DevOutbox
from callpilot.messaging.sender import OutboxTextSender
from callpilot.telephony.serializer import RawPCMSerializer
from callpilot.voice.keypad import KeypadEntryFrame, KeypadGate
from tests.card_support import code_in
from tests.support import FakeClock

CODE = "739158"


def dtmf(digits) -> str:
    return json.dumps({"type": "dtmf", "digits": digits})


async def deserialize(raw: str):
    return await RawPCMSerializer().deserialize(raw)


# --- the serializer ---


async def test_a_six_digit_dtmf_message_becomes_a_keypad_entry():
    frame = await deserialize(dtmf(CODE))

    assert isinstance(frame, KeypadEntryFrame)
    assert frame.digits == CODE


async def test_a_keypad_entry_never_becomes_an_ordinary_transport_message():
    frame = await deserialize(dtmf(CODE))

    assert not isinstance(frame, InputTransportMessageFrame)


async def test_the_printed_form_of_a_keypad_entry_has_no_digits():
    frame = await deserialize(dtmf(CODE))

    assert CODE not in repr(frame)
    assert CODE not in str(frame)


def test_the_printed_form_of_a_keypad_entry_built_directly_has_no_digits():
    assert CODE not in repr(KeypadEntryFrame(digits=CODE))


@pytest.mark.parametrize(
    "digits",
    ["12345", "1234567", "", "12345a", " 123456", "123456 ", "123-456", "12 3456", "123456\n"],
    ids=[
        "five",
        "seven",
        "empty",
        "letter",
        "leading-space",
        "trailing-space",
        "dash",
        "inner-space",
        "newline",
    ],
)
async def test_an_entry_that_is_not_exactly_six_digits_is_dropped(digits):
    assert await deserialize(dtmf(digits)) is None


@pytest.mark.parametrize("digits", [123456, None, ["1", "2", "3", "4", "5", "6"], {"a": 1}])
async def test_an_entry_that_is_not_a_string_is_dropped(digits):
    assert await deserialize(dtmf(digits)) is None


async def test_a_dtmf_message_without_digits_is_dropped():
    assert await deserialize(json.dumps({"type": "dtmf"})) is None


@pytest.mark.parametrize("digits", ["٧٣٩١٥٨", "７３９１５８"], ids=["arabic-indic", "full-width"])
async def test_an_entry_of_non_ascii_digits_is_dropped(digits):
    assert await deserialize(dtmf(digits)) is None


async def test_other_browser_messages_still_become_transport_messages():
    frame = await deserialize(json.dumps({"type": "ping", "id": 1}))

    assert isinstance(frame, InputTransportMessageFrame)
    assert frame.message == {"type": "ping", "id": 1}


# --- the gate ---


class Bench:
    def __init__(self, tmp_path):
        self.engine = create_db_engine(f"sqlite:///{tmp_path / 'keypad.db'}")
        create_tables(self.engine)
        seed_customers(self.engine)
        clock = FakeClock()
        self.outbox = DevOutbox()
        desk = CallDesk(
            self.engine,
            clock,
            AuditTrail(self.engine, clock),
            lambda _event: None,
            send_text=OutboxTextSender(self.outbox, clock),
        )
        self.call = desk.open_call("cust-diya")
        self.session = self.call.session
        self.gate = KeypadGate(
            self.session, self.call.recorder, self.call.handover, self.call.tool_environment
        )

    def wait_for_passcode(self) -> str:
        self.session.state = CallState.T0_OPEN
        environment = self.call.tool_environment
        run_tool(environment, self.session, "start_card_block", {"reason": "lost"})
        run_tool(
            environment,
            self.session,
            "collect_verification",
            {"date_of_birth": "1991-09-23", "account_last_four": "7364"},
        )
        assert self.session.state is CallState.AWAITING_PASSCODE
        return code_in(self.outbox.newest_first("cust-diya")[0].body)

    def stored_turns(self) -> list[tuple[Speaker, str]]:
        with Session(self.engine) as db:
            return [(t.speaker, t.text) for t in db.exec(select(Turn).order_by(Turn.id))]


@pytest.fixture
def bench(tmp_path) -> Bench:
    return Bench(tmp_path)


async def frames_through(gate, *frames) -> list:
    down, _up = await run_test(gate, frames_to_send=list(frames))
    return [frame for frame in down if not isinstance(frame, EndFrame)]


async def test_a_keypad_entry_never_reaches_the_next_processor(bench):
    code = bench.wait_for_passcode()

    passed = await frames_through(bench.gate, KeypadEntryFrame(digits=code))

    assert not any(isinstance(frame, KeypadEntryFrame) for frame in passed)


async def test_a_wrong_entry_is_answered_by_speaking_the_fixed_failure_line(bench):
    bench.wait_for_passcode()

    passed = await frames_through(bench.gate, KeypadEntryFrame(digits="000000"))

    spoken = [frame.text for frame in passed if isinstance(frame, TTSSpeakFrame)]
    assert spoken == [lines.COULD_NOT_VERIFY]
    assert bench.session.state is CallState.VERIFICATION_FAILED


async def test_the_right_entry_moves_the_call_on_and_asks_for_confirmation(bench):
    code = bench.wait_for_passcode()

    passed = await frames_through(bench.gate, KeypadEntryFrame(digits=code))

    spoken = [frame.text for frame in passed if isinstance(frame, TTSSpeakFrame)]
    assert len(spoken) == 1 and "debit card ending 6183" in spoken[0]
    assert bench.session.state is CallState.CONFIRMING_CARD_BLOCK


async def test_the_entry_shows_in_the_transcript_only_as_the_fixed_text(bench):
    code = bench.wait_for_passcode()

    passed = await frames_through(bench.gate, KeypadEntryFrame(digits=code))

    messages = [f.message for f in passed if isinstance(f, OutputTransportMessageUrgentFrame)]
    assert messages[0]["text"] == KEYPAD_ENTRY_TURN_TEXT
    assert code not in json.dumps(messages)
    assert (Speaker.CUSTOMER, KEYPAD_ENTRY_TURN_TEXT) in bench.stored_turns()


async def test_no_stored_turn_holds_the_digits(bench):
    code = bench.wait_for_passcode()

    await frames_through(bench.gate, KeypadEntryFrame(digits=code))

    assert code not in " ".join(text for _, text in bench.stored_turns())


@pytest.mark.parametrize(
    "state", [CallState.T0_OPEN, CallState.T2_VERIFIED, CallState.AWAITING_HUMAN]
)
async def test_an_entry_when_no_code_is_expected_is_dropped_without_any_effect(bench, state):
    bench.session.state = state

    passed = await frames_through(bench.gate, KeypadEntryFrame(digits=CODE))

    assert passed == []
    assert bench.session.state is state
    assert bench.stored_turns() == []


async def test_other_frames_pass_through_the_gate_unchanged(bench):
    audio = InputAudioRawFrame(audio=bytes(640), sample_rate=16000, num_channels=1)

    passed = await frames_through(bench.gate, audio)

    assert passed == [audio]
