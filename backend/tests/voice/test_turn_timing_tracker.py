import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    InputTransportMessageFrame,
    LLMTextFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
)

from callpilot.voice.timing_observer import TurnTimingTracker
from callpilot.voice.timings import TurnMarks, build_step_timings

MS = 1_000_000


def feed(tracker: TurnTimingTracker, steps: list[tuple[int, object]]):
    timings, messages = [], []
    for at_ms, frame in steps:
        new_timings, new_messages = tracker.handle(frame, at_ms * MS)
        timings += new_timings
        messages += new_messages
    return timings, messages


def end_of_speech():
    return ProposedUserStoppedSpeakingFrame()


def transcription():
    return TranscriptionFrame("yes", "caller", "2026-03-02T10:00:00Z", finalized=True)


def llm_text():
    return LLMTextFrame("Sure")


def tts_started():
    return TTSStartedFrame()


def tts_audio():
    return TTSAudioRawFrame(audio=bytes(640), sample_rate=16000, num_channels=1)


def bot_started():
    return BotStartedSpeakingFrame()


def browser(message: dict):
    return InputTransportMessageFrame(message=message)


def scripted_reply() -> list[tuple[int, object]]:
    return [
        (1000, end_of_speech()),
        (1100, transcription()),
        (1300, llm_text()),
        (1320, tts_started()),
        (1520, tts_audio()),
        (1530, bot_started()),
    ]


def test_server_sends_turn_start_when_agent_audio_leaves_the_server():
    tracker = TurnTimingTracker()

    _, messages = feed(tracker, scripted_reply())

    assert messages == [{"type": "turn_start", "turn_id": 1}]


def test_step_timings_are_reported_once_the_browser_confirms_playback():
    tracker = TurnTimingTracker()
    feed(tracker, scripted_reply())

    timings, _ = feed(
        tracker,
        [
            (1700, browser({"type": "rtt", "ms": 30})),
            (1700, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 25})),
        ],
    )

    [step] = timings
    assert step.listening_ms == 100
    assert step.deciding_ms == 220
    assert step.speaking_ms == 200
    assert step.network_ms == 30 / 2 + 25
    assert step.total_ms == 530 + 40


def test_no_timings_are_reported_before_the_browser_confirms_playback():
    tracker = TurnTimingTracker()

    timings, _ = feed(tracker, scripted_reply())

    assert timings == []


def test_reply_without_language_model_text_has_no_deciding_time():
    tracker = TurnTimingTracker()
    steps = [s for s in scripted_reply() if not isinstance(s[1], LLMTextFrame)]
    feed(tracker, steps)

    timings, _ = feed(
        tracker, [(1700, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 10}))]
    )

    assert timings[0].deciding_ms is None


def test_missing_round_trip_measurement_counts_only_the_playback_delay():
    tracker = TurnTimingTracker()
    feed(tracker, scripted_reply())

    timings, _ = feed(
        tracker, [(1700, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 40}))]
    )

    assert timings[0].network_ms == 40


def test_transcript_that_lands_before_end_of_speech_gives_zero_listening_time():
    tracker = TurnTimingTracker()
    steps = scripted_reply()
    steps[0], steps[1] = (1000, transcription()), (1000, end_of_speech())
    feed(tracker, steps)

    timings, _ = feed(
        tracker, [(1700, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))]
    )

    assert timings[0].listening_ms == 0


def test_playback_report_for_another_turn_is_ignored():
    tracker = TurnTimingTracker()
    feed(tracker, scripted_reply())

    timings, _ = feed(
        tracker, [(1700, browser({"type": "playback_started", "turn_id": 7, "delay_ms": 40}))]
    )

    assert timings == []


def test_playback_report_is_used_only_once():
    tracker = TurnTimingTracker()
    feed(tracker, scripted_reply())
    report = browser({"type": "playback_started", "turn_id": 1, "delay_ms": 40})
    feed(tracker, [(1700, report)])

    timings, _ = feed(tracker, [(1800, report)])

    assert timings == []


def test_audio_without_a_completed_turn_does_not_announce_a_turn():
    tracker = TurnTimingTracker()

    _, messages = feed(tracker, [(10, tts_audio()), (20, bot_started())])

    assert messages == []


def test_turn_that_lacks_speech_synthesis_marks_is_not_announced():
    tracker = TurnTimingTracker()

    _, messages = feed(
        tracker, [(1000, end_of_speech()), (1100, transcription()), (1200, bot_started())]
    )

    assert messages == []


def test_turn_ids_increase_with_each_reply():
    tracker = TurnTimingTracker()
    feed(tracker, scripted_reply())
    feed(tracker, [(1700, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 1}))])

    _, messages = feed(tracker, [(s[0] + 5000, s[1]) for s in scripted_reply()])

    assert messages == [{"type": "turn_start", "turn_id": 2}]


def test_ping_is_answered_with_a_pong_carrying_the_same_id():
    tracker = TurnTimingTracker()

    _, messages = feed(tracker, [(1, browser({"type": "ping", "id": 42}))])

    assert messages == [{"type": "pong", "id": 42}]


@pytest.mark.parametrize("message", ["hello", {"no": "type"}, {"type": "something_else"}, None])
def test_unrelated_browser_messages_are_ignored(message):
    tracker = TurnTimingTracker()

    assert feed(tracker, [(1, browser(message))]) == ([], [])


def played(tracker: TurnTimingTracker, turn_id: int = 1):
    timings, _ = feed(
        tracker,
        [(1700, browser({"type": "playback_started", "turn_id": turn_id, "delay_ms": 5}))],
    )
    return timings[0]


def with_greeting_audio_after_end_of_speech():
    steps = scripted_reply()
    steps.insert(1, (1010, tts_audio()))
    return steps


def test_greeting_audio_arriving_after_end_of_speech_is_not_counted_as_the_reply_audio():
    tracker = TurnTimingTracker()
    feed(tracker, with_greeting_audio_after_end_of_speech())

    assert played(tracker).speaking_ms == 200


def test_reply_is_still_announced_when_greeting_audio_came_first():
    tracker = TurnTimingTracker()

    _, messages = feed(tracker, with_greeting_audio_after_end_of_speech())

    assert messages == [{"type": "turn_start", "turn_id": 1}]


def test_speaking_time_is_never_negative():
    marks = TurnMarks(
        turn_id=1,
        end_of_speech_ns=0,
        stt_final_ns=10 * MS,
        tts_start_ns=50 * MS,
        tts_first_audio_ns=40 * MS,
        sent_ns=60 * MS,
    )

    assert build_step_timings(marks, None, 0).speaking_ms == 0


def test_step_timings_carry_the_turn_id_announced_to_the_browser():
    tracker = TurnTimingTracker()
    feed(tracker, scripted_reply())

    assert played(tracker).turn_id == 1
