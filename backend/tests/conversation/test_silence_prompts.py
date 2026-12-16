import asyncio
from types import SimpleNamespace

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    TranscriptionFrame,
    UserStartedSpeakingFrame,
)

from callpilot.conversation import lines
from callpilot.conversation.session import CallSession
from callpilot.conversation.silence import SilenceWatch
from callpilot.conversation.states import CallState
from callpilot.voice.call_watch import CallActivityObserver
from tests.support import FakeClock


def watch_after_agent_finished_speaking(expects_caller_speech: bool = True):
    clock = FakeClock()
    watch = SilenceWatch(clock)
    watch.agent_stopped_speaking(expects_caller_speech)
    return watch, clock


def test_nothing_is_said_before_the_agent_has_spoken():
    watch = SilenceWatch(FakeClock())

    assert watch.next_action() is None


def test_nothing_is_said_just_under_ten_seconds_of_silence():
    watch, clock = watch_after_agent_finished_speaking()

    clock.advance(seconds=9, milliseconds=999)

    assert watch.next_action() is None


def test_after_ten_seconds_of_silence_the_agent_asks_if_the_caller_is_still_there():
    watch, clock = watch_after_agent_finished_speaking()

    clock.advance(seconds=10)
    action = watch.next_action()

    assert (action.text, action.ends_call, action.abandons_call) == (
        lines.ARE_YOU_STILL_THERE,
        False,
        False,
    )
    assert lines.ARE_YOU_STILL_THERE == "Are you still there?"


def test_the_question_is_asked_only_once_per_silence():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=10)
    watch.next_action()

    assert watch.next_action() is None


def test_ten_more_seconds_after_the_question_the_agent_says_goodbye_and_abandons_the_call():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=10)
    watch.next_action()
    watch.agent_started_speaking()
    watch.agent_stopped_speaking(expects_caller_speech=True)

    clock.advance(seconds=10)
    action = watch.next_action()

    assert (action.text, action.ends_call, action.abandons_call) == (
        lines.SILENCE_GOODBYE,
        True,
        True,
    )


def test_the_goodbye_waits_the_full_ten_seconds_counted_from_the_end_of_the_question():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=10)
    watch.next_action()
    watch.agent_started_speaking()
    clock.advance(seconds=4)
    watch.agent_stopped_speaking(expects_caller_speech=True)

    clock.advance(seconds=9, milliseconds=999)

    assert watch.next_action() is None


def test_the_clock_does_not_run_while_the_agent_is_speaking():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=5)

    watch.agent_started_speaking()
    clock.advance(seconds=60)

    assert watch.next_action() is None


def test_the_caller_speaking_cancels_the_pending_question():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=9)

    watch.caller_active()
    clock.advance(seconds=60)

    assert watch.next_action() is None


def test_after_the_caller_replies_the_next_silence_starts_again_with_the_question_not_goodbye():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=10)
    watch.next_action()
    watch.agent_started_speaking()
    watch.agent_stopped_speaking(expects_caller_speech=True)
    clock.advance(seconds=5)
    watch.caller_active()
    watch.agent_stopped_speaking(expects_caller_speech=True)

    clock.advance(seconds=10)

    assert watch.next_action().text == lines.ARE_YOU_STILL_THERE


def test_no_prompts_are_ever_made_while_the_caller_is_on_hold():
    watch, clock = watch_after_agent_finished_speaking(expects_caller_speech=False)

    clock.advance(minutes=5)

    assert watch.next_action() is None


def test_going_on_hold_after_the_question_cancels_the_goodbye():
    watch, clock = watch_after_agent_finished_speaking()
    clock.advance(seconds=10)
    watch.next_action()

    watch.agent_stopped_speaking(expects_caller_speech=False)
    clock.advance(minutes=5)

    assert watch.next_action() is None


# --- the pipeline observer decides whether silence is expected ---


def push(observer: CallActivityObserver, frame) -> None:
    asyncio.run(observer.on_push_frame(SimpleNamespace(frame=frame)))


def observer_for(state: CallState):
    clock = FakeClock()
    watch = SilenceWatch(clock)
    session = CallSession("call-1", "cust-aarav", state=state)
    return CallActivityObserver(session, watch), watch, clock


def test_after_the_agent_finishes_a_line_in_a_conversation_state_silence_is_timed():
    observer, watch, clock = observer_for(CallState.T1_VERIFIED)

    push(observer, BotStoppedSpeakingFrame())
    clock.advance(seconds=10)

    assert watch.next_action().text == lines.ARE_YOU_STILL_THERE


def test_after_the_agent_finishes_a_line_while_waiting_for_a_person_silence_is_not_timed():
    observer, watch, clock = observer_for(CallState.AWAITING_HUMAN)

    push(observer, BotStoppedSpeakingFrame())
    clock.advance(minutes=1)

    assert watch.next_action() is None


def test_after_a_failed_verification_the_caller_on_hold_is_not_prompted():
    observer, watch, clock = observer_for(CallState.VERIFICATION_FAILED)

    push(observer, BotStoppedSpeakingFrame())
    clock.advance(minutes=1)

    assert watch.next_action() is None


def test_the_agent_starting_to_speak_stops_the_silence_clock():
    observer, watch, clock = observer_for(CallState.T1_VERIFIED)
    push(observer, BotStoppedSpeakingFrame())

    push(observer, BotStartedSpeakingFrame())
    clock.advance(seconds=30)

    assert watch.next_action() is None


def test_a_caller_starting_to_speak_stops_the_silence_clock():
    observer, watch, clock = observer_for(CallState.T1_VERIFIED)
    push(observer, BotStoppedSpeakingFrame())

    push(observer, UserStartedSpeakingFrame())
    clock.advance(seconds=30)

    assert watch.next_action() is None


def test_a_caller_transcription_stops_the_silence_clock():
    observer, watch, clock = observer_for(CallState.T1_VERIFIED)
    push(observer, BotStoppedSpeakingFrame())

    push(observer, TranscriptionFrame(text="hello", user_id="u", timestamp="t"))
    clock.advance(seconds=30)

    assert watch.next_action() is None
