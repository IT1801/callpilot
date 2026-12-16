import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    InterruptionFrame,
    LLMTextFrame,
    ProposedUserStoppedSpeakingFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSStartedFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)

from timings import TurnMarks, barge_in_record, build_turn_timing
from turn_timing_observer import TurnTimingTracker, is_voiced, step_from_processor

NS_PER_MS = 1_000_000


def pcm_frame(sample_value: int) -> InputAudioRawFrame:
    audio = sample_value.to_bytes(2, "little", signed=True) * 160
    return InputAudioRawFrame(audio=audio, sample_rate=16000, num_channels=1)


def transcription() -> TranscriptionFrame:
    return TranscriptionFrame(text="hello", user_id="caller", timestamp="t")


def tts_audio() -> TTSAudioRawFrame:
    return TTSAudioRawFrame(audio=b"\x00\x00", sample_rate=16000, num_channels=1)


def browser(message: dict) -> InputTransportMessageFrame:
    return InputTransportMessageFrame(message=message)


class Session:
    """Feeds frames to a tracker at chosen millisecond timestamps and collects output."""

    def __init__(self):
        self.tracker = TurnTimingTracker()
        self.records: list[dict] = []
        self.messages: list[dict] = []

    def at(self, ms: float, frame):
        output = self.tracker.handle(frame, int(ms * NS_PER_MS))
        self.records += output.records
        self.messages += output.messages
        return output

    def turn_records(self) -> list[dict]:
        return [r for r in self.records if r["type"] == "turn"]

    def error_records(self) -> list[dict]:
        return [r for r in self.records if r["type"] == "error"]


def run_full_turn(session: Session, *, rtt_ms=40, playback_delay_ms=30, stt_ms=600):
    """Voiced audio at 0, end of speech at 500, STT 600, LLM 700, TTS start 900,
    first audio 1000, bot started 1010."""
    session.at(0, pcm_frame(1000))
    session.at(500, ProposedUserStoppedSpeakingFrame())
    if rtt_ms is not None:
        session.at(510, browser({"type": "rtt", "ms": rtt_ms}))
    session.at(stt_ms, transcription())
    session.at(700, LLMTextFrame(text="Hi"))
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1020, browser({"type": "playback_started", "turn_id": 1, "delay_ms": playback_delay_ms}))


def test_full_turn_reports_each_step_duration():
    session = Session()
    run_full_turn(session)

    turn = session.turn_records()[0]
    assert turn["listening_ms"] == 100
    assert turn["deciding_ms"] == 300
    assert turn["speaking_ms"] == 100


def test_network_is_half_the_round_trip_plus_browser_playback_delay():
    session = Session()
    run_full_turn(session, rtt_ms=40, playback_delay_ms=30)

    assert session.turn_records()[0]["network_ms"] == 50


def test_total_is_server_time_from_end_of_speech_to_send_plus_network():
    session = Session()
    run_full_turn(session)

    turn = session.turn_records()[0]
    assert turn["server_ms"] == 510
    assert turn["total_ms"] == 560


def test_silence_window_is_gap_between_last_voiced_audio_and_end_of_speech():
    session = Session()
    run_full_turn(session)

    assert session.turn_records()[0]["silence_window_ms"] == 500


def test_silence_window_is_unknown_when_no_voiced_audio_was_seen():
    session = Session()
    session.at(0, pcm_frame(0))
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1020, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    assert session.turn_records()[0]["silence_window_ms"] is None


def test_turn_start_message_is_sent_to_browser_when_agent_starts_speaking():
    session = Session()
    run_full_turn(session)

    assert {"type": "turn_start", "turn_id": 1} in session.messages


def test_proposed_stop_frame_is_the_start_of_the_clock():
    session = Session()
    session.at(400, ProposedUserStoppedSpeakingFrame())
    session.at(500, UserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1400, BotStartedSpeakingFrame())
    session.at(1410, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    turn = session.turn_records()[0]
    assert turn["server_ms"] == 1000
    assert turn["listening_ms"] == 200


def test_user_stopped_frame_starts_the_clock_when_no_proposed_frame_arrives():
    session = Session()
    session.at(500, UserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1200, BotStartedSpeakingFrame())
    session.at(1210, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    turn = session.turn_records()[0]
    assert turn["server_ms"] == 700
    assert turn["listening_ms"] == 100


def test_transcript_arriving_before_end_of_speech_gives_zero_listening_and_a_flag():
    session = Session()
    session.at(450, transcription())
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1020, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    turn = session.turn_records()[0]
    assert turn["listening_ms"] == 0
    assert turn["stt_final_before_end_of_speech"] is True


def test_normal_turn_is_not_flagged_as_early_transcript():
    session = Session()
    run_full_turn(session)

    assert session.turn_records()[0]["stt_final_before_end_of_speech"] is False


def test_turn_without_language_model_tokens_still_reports_deciding_to_tts_start():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(750, TTSStartedFrame())
    session.at(800, tts_audio())
    session.at(810, BotStartedSpeakingFrame())
    session.at(820, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    turn = session.turn_records()[0]
    assert turn["deciding_ms"] == 150
    assert turn["llm_first_token_ms"] is None


def test_llm_first_token_is_measured_from_transcript_when_tokens_arrive():
    session = Session()
    run_full_turn(session)

    assert session.turn_records()[0]["llm_first_token_ms"] == 100


def test_missing_round_trip_measurement_is_flagged_and_counts_as_zero():
    session = Session()
    run_full_turn(session, rtt_ms=None, playback_delay_ms=30)

    turn = session.turn_records()[0]
    assert turn["rtt_missing"] is True
    assert turn["network_ms"] == 30


def test_ping_from_browser_is_answered_with_pong_carrying_same_id():
    session = Session()
    session.at(0, browser({"type": "ping", "id": 9}))

    assert session.messages == [{"type": "pong", "id": 9}]


def test_playback_report_for_a_different_turn_is_ignored():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1020, browser({"type": "playback_started", "turn_id": 99, "delay_ms": 5}))

    assert session.turn_records() == []


def test_consecutive_turns_get_increasing_ids():
    session = Session()
    run_full_turn(session)
    session.at(2000, BotStoppedSpeakingFrame())
    session.at(3000, pcm_frame(1000))
    session.at(3500, ProposedUserStoppedSpeakingFrame())
    session.at(3600, transcription())
    session.at(3900, TTSStartedFrame())
    session.at(4000, tts_audio())
    session.at(4010, BotStartedSpeakingFrame())
    session.at(4020, browser({"type": "playback_started", "turn_id": 2, "delay_ms": 0}))

    assert [t["turn_id"] for t in session.turn_records()] == [1, 2]


def test_barge_in_time_is_server_stop_time_plus_half_rtt_plus_browser_stop_delay():
    session = Session()
    run_full_turn(session, rtt_ms=40)
    session.at(2000, UserStartedSpeakingFrame())
    session.at(2100, InterruptionFrame())
    session.at(2110, browser({"type": "playback_stopped", "delay_ms": 15}))

    barge_ins = [r for r in session.records if r["type"] == "barge_in"]
    assert barge_ins == [{"type": "barge_in", "turn_id": 1, "barge_in_ms": 100 + 20 + 15}]


def test_caller_starting_to_speak_while_agent_is_silent_is_not_a_barge_in():
    session = Session()
    run_full_turn(session)
    session.at(2000, BotStoppedSpeakingFrame())
    session.at(3000, UserStartedSpeakingFrame())
    session.at(3100, InterruptionFrame())
    session.at(3110, browser({"type": "playback_stopped", "delay_ms": 5}))

    assert [r for r in session.records if r["type"] == "barge_in"] == []


def test_error_before_transcript_is_attributed_to_the_failing_processor_step():
    class SarvamSTTService:
        pass

    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    error = ErrorFrame(error="connection reset")
    error.processor = SarvamSTTService()
    session.at(600, error)

    assert session.error_records() == [
        {"type": "error", "turn_id": 1, "step": "stt", "message": "connection reset"}
    ]


def test_errored_turn_produces_no_timing_record():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, ErrorFrame(error="boom"))
    session.at(700, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    assert session.turn_records() == []


def test_next_turn_is_measured_normally_after_an_errored_turn():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, ErrorFrame(error="boom"))
    session.at(2000, pcm_frame(1000))
    session.at(2500, ProposedUserStoppedSpeakingFrame())
    session.at(2600, transcription())
    session.at(2900, TTSStartedFrame())
    session.at(3000, tts_audio())
    session.at(3010, BotStartedSpeakingFrame())
    session.at(3020, browser({"type": "playback_started", "turn_id": 2, "delay_ms": 0}))

    assert [t["turn_id"] for t in session.turn_records()] == [2]


def test_error_without_known_processor_is_attributed_to_pipeline():
    assert step_from_processor(None) == "pipeline"
    assert step_from_processor(object()) == "pipeline"


@pytest.mark.parametrize(
    "class_name, expected_step",
    [("SarvamSTTService", "stt"), ("OpenAILLMService", "llm"), ("SarvamTTSService", "tts")],
)
def test_processor_class_name_maps_to_pipeline_step(class_name, expected_step):
    processor = type(class_name, (), {})()

    assert step_from_processor(processor) == expected_step


@pytest.mark.parametrize(
    "marks_so_far, expected_step",
    [
        ({}, "stt"),
        ({"stt_final_ns": 1}, "llm"),
        ({"stt_final_ns": 1, "tts_start_ns": 2}, "tts"),
    ],
)
def test_timeout_names_first_step_that_never_happened(marks_so_far, expected_step):
    session = Session()
    session.at(0, ProposedUserStoppedSpeakingFrame())
    if "stt_final_ns" in marks_so_far:
        session.at(100, transcription())
    if "tts_start_ns" in marks_so_far:
        session.at(200, TTSStartedFrame())

    session.at(10_500, pcm_frame(0))

    assert session.error_records() == [
        {"type": "error", "turn_id": 1, "step": expected_step, "message": "timeout"}
    ]


def test_agent_that_never_reports_playback_times_out_at_the_playback_step():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())

    session.at(1010 + 5_500, pcm_frame(0))

    assert session.error_records() == [
        {"type": "error", "turn_id": 1, "step": "playback", "message": "timeout"}
    ]


def test_turn_that_finishes_within_the_timeout_is_not_reported_as_error():
    session = Session()
    run_full_turn(session)
    session.at(9_000, pcm_frame(0))

    assert session.error_records() == []


def test_loud_audio_counts_as_voiced_and_quiet_audio_does_not():
    assert is_voiced(pcm_frame(1000).audio) is True
    assert is_voiced(pcm_frame(100).audio) is False


def test_empty_audio_is_not_voiced():
    assert is_voiced(b"") is False


def test_build_turn_timing_clamps_negative_listening_but_keeps_flag():
    marks = TurnMarks(
        turn_id=1, end_of_speech_ns=500 * NS_PER_MS, stt_final_ns=400 * NS_PER_MS,
        tts_start_ns=600 * NS_PER_MS, tts_first_audio_ns=700 * NS_PER_MS, sent_ns=710 * NS_PER_MS,
    )

    timing = build_turn_timing(marks, rtt_ms=0, playback_delay_ms=0)

    assert timing.listening_ms == 0
    assert timing.stt_final_before_end_of_speech is True
    assert timing.deciding_ms == 200


def test_barge_in_record_treats_missing_rtt_as_zero():
    assert barge_in_record(3, 100.0, None, 15.0)["barge_in_ms"] == 115.0


def test_only_the_first_timestamp_of_repeated_pipeline_frames_is_kept():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(650, transcription())
    session.at(700, LLMTextFrame(text="Hi"))
    session.at(750, LLMTextFrame(text=" there"))
    session.at(900, TTSStartedFrame())
    session.at(950, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1050, tts_audio())
    session.at(1100, tts_audio())
    session.at(1110, BotStartedSpeakingFrame())
    session.at(1120, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    turn = session.turn_records()[0]
    assert turn["listening_ms"] == 100
    assert turn["llm_first_token_ms"] == 100
    assert turn["deciding_ms"] == 300
    assert turn["speaking_ms"] == 100


def discarded_records(session: Session) -> list[dict]:
    return [r for r in session.records if r["type"] == "discarded"]


def test_caller_resuming_before_agent_replies_discards_the_turn():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(700, UserStartedSpeakingFrame())

    assert discarded_records(session) == [
        {"type": "discarded", "turn_id": 1, "reason": "caller_resumed"}
    ]


def test_discarded_turn_never_produces_a_timing_record():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(700, UserStartedSpeakingFrame())
    session.at(900, transcription())
    session.at(1000, TTSStartedFrame())

    assert session.turn_records() == []


def test_end_of_speech_while_previous_turn_awaits_playback_is_discarded_as_overlapping():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1100, ProposedUserStoppedSpeakingFrame())

    assert discarded_records(session) == [
        {"type": "discarded", "turn_id": 2, "reason": "overlapping_turn"}
    ]


def test_repeated_end_of_speech_for_the_same_turn_is_not_discarded():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(520, UserStoppedSpeakingFrame())

    assert session.records == []


def test_turn_after_an_overlapping_discard_gets_the_next_id():
    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1100, ProposedUserStoppedSpeakingFrame())
    session.at(1200, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))
    session.at(2000, BotStoppedSpeakingFrame())
    session.at(3000, ProposedUserStoppedSpeakingFrame())
    session.at(3100, transcription())
    session.at(3300, TTSStartedFrame())
    session.at(3400, tts_audio())
    session.at(3410, BotStartedSpeakingFrame())
    session.at(3420, browser({"type": "playback_started", "turn_id": 3, "delay_ms": 0}))

    assert [t["turn_id"] for t in session.turn_records()] == [1, 3]


def test_error_with_no_turn_in_flight_is_recorded_without_a_turn_id():
    session = Session()
    session.at(100, ErrorFrame(error="websocket dropped"))

    assert session.error_records() == [
        {"type": "error", "turn_id": None, "step": "pipeline", "message": "websocket dropped"}
    ]


def test_pipecat_metrics_during_a_turn_are_attached_to_its_record():
    from pipecat.frames.frames import MetricsFrame
    from pipecat.metrics.metrics import TTFBMetricsData

    session = Session()
    session.at(500, ProposedUserStoppedSpeakingFrame())
    session.at(
        550, MetricsFrame(data=[TTFBMetricsData(processor="SarvamSTTService", model="saaras", value=0.12)])
    )
    session.at(600, transcription())
    session.at(900, TTSStartedFrame())
    session.at(1000, tts_audio())
    session.at(1010, BotStartedSpeakingFrame())
    session.at(1020, browser({"type": "playback_started", "turn_id": 1, "delay_ms": 0}))

    assert session.turn_records()[0]["pipecat_metrics"] == [
        {"kind": "TTFBMetricsData", "processor": "SarvamSTTService", "model": "saaras", "value_s": 0.12}
    ]
