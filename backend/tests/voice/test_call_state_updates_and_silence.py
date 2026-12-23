"""What the browser is told about the call, and when silence is timed while waiting for the code."""

import asyncio
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import BotStoppedSpeakingFrame

from callpilot.conversation import lines
from callpilot.conversation.session import CallSession
from callpilot.conversation.silence import SilenceWatch
from callpilot.conversation.states import CallState
from callpilot.voice.call_watch import CallActivityObserver, call_state_message
from callpilot.voice.keypad import KeypadEntryFrame
from tests.card_support import CardBench
from tests.support import FakeClock


def push(observer: CallActivityObserver, frame) -> None:
    asyncio.run(observer.on_push_frame(SimpleNamespace(frame=frame)))


def observer_for(state: CallState):
    clock = FakeClock()
    watch = SilenceWatch(clock)
    session = CallSession("call-1", "cust-diya", state=state)
    return CallActivityObserver(session, watch), watch, clock


def test_the_silence_watch_stays_quiet_while_waiting_for_the_passcode():
    observer, watch, clock = observer_for(CallState.AWAITING_PASSCODE)

    push(observer, BotStoppedSpeakingFrame())
    clock.advance(minutes=4, seconds=59)

    assert watch.next_action() is None


def test_the_silence_watch_still_runs_while_the_caller_confirms_the_block():
    observer, watch, clock = observer_for(CallState.CONFIRMING_CARD_BLOCK)

    push(observer, BotStoppedSpeakingFrame())
    clock.advance(seconds=10)

    assert watch.next_action().text == lines.ARE_YOU_STILL_THERE


def test_a_keypad_entry_counts_as_the_caller_being_there():
    observer, watch, clock = observer_for(CallState.CONFIRMING_CARD_BLOCK)
    push(observer, BotStoppedSpeakingFrame())
    clock.advance(seconds=9)

    push(observer, KeypadEntryFrame(digits="739158"))
    clock.advance(seconds=9)

    assert watch.next_action() is None


@pytest.mark.parametrize(
    ("state", "tier", "awaiting"),
    [
        (CallState.T0_OPEN, "T0", False),
        (CallState.COLLECTING_VERIFICATION, "T0", False),
        (CallState.VERIFICATION_FAILED, "T0", False),
    ],
)
def test_before_verification_the_browser_is_told_tier_t0_and_no_keypad(state, tier, awaiting):
    session = CallSession("call-1", "cust-diya", state=state)

    assert call_state_message(session) == {
        "type": "call_state",
        "tier": tier,
        "awaitingPasscode": awaiting,
    }


def test_while_waiting_for_the_passcode_the_browser_is_told_tier_t1_and_to_show_the_keypad(
    seeded_engine,
):
    bench = CardBench(seeded_engine)
    bench.reach_passcode_step()

    assert call_state_message(bench.session) == {
        "type": "call_state",
        "tier": "T1",
        "awaitingPasscode": True,
    }


def test_after_the_passcode_the_browser_is_told_tier_t2_and_to_hide_the_keypad(seeded_engine):
    bench = CardBench(seeded_engine)
    bench.reach_confirmation()

    assert call_state_message(bench.session) == {
        "type": "call_state",
        "tier": "T2",
        "awaitingPasscode": False,
    }


def test_after_a_wrong_code_the_keypad_is_hidden_and_the_tier_stays_t1(seeded_engine):
    bench = CardBench(seeded_engine)
    bench.reach_passcode_step()
    bench.enter("000000")

    assert call_state_message(bench.session) == {
        "type": "call_state",
        "tier": "T1",
        "awaitingPasscode": False,
    }
