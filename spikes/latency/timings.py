from dataclasses import asdict, dataclass, field

NANOS_PER_MILLI = 1_000_000


@dataclass
class TurnMarks:
    turn_id: int
    end_of_speech_ns: int
    last_voiced_audio_ns: int | None = None
    stt_final_ns: int | None = None
    llm_first_token_ns: int | None = None
    tts_start_ns: int | None = None
    tts_first_audio_ns: int | None = None
    sent_ns: int | None = None
    pipecat_metrics: list[dict] = field(default_factory=list)


@dataclass
class TurnTiming:
    turn_id: int
    listening_ms: float
    deciding_ms: float
    speaking_ms: float
    network_ms: float
    server_ms: float
    total_ms: float
    silence_window_ms: float | None
    llm_first_token_ms: float | None
    stt_final_before_end_of_speech: bool
    rtt_missing: bool
    pipecat_metrics: list[dict]

    def to_record(self) -> dict:
        return {"type": "turn", **asdict(self)}


def _elapsed_ms(start_ns: int, end_ns: int) -> float:
    return (end_ns - start_ns) / NANOS_PER_MILLI


def build_turn_timing(
    marks: TurnMarks, rtt_ms: float | None, playback_delay_ms: float
) -> TurnTiming:
    raw_listening_ms = _elapsed_ms(marks.end_of_speech_ns, marks.stt_final_ns)
    network_ms = (rtt_ms or 0.0) / 2 + playback_delay_ms
    server_ms = _elapsed_ms(marks.end_of_speech_ns, marks.sent_ns)
    return TurnTiming(
        turn_id=marks.turn_id,
        listening_ms=max(0.0, raw_listening_ms),
        deciding_ms=_elapsed_ms(marks.stt_final_ns, marks.tts_start_ns),
        speaking_ms=_elapsed_ms(marks.tts_start_ns, marks.tts_first_audio_ns),
        network_ms=network_ms,
        server_ms=server_ms,
        total_ms=server_ms + network_ms,
        silence_window_ms=_silence_window_ms(marks),
        llm_first_token_ms=_llm_first_token_ms(marks),
        stt_final_before_end_of_speech=raw_listening_ms < 0,
        rtt_missing=rtt_ms is None,
        pipecat_metrics=marks.pipecat_metrics,
    )


def _silence_window_ms(marks: TurnMarks) -> float | None:
    if marks.last_voiced_audio_ns is None:
        return None
    return _elapsed_ms(marks.last_voiced_audio_ns, marks.end_of_speech_ns)


def _llm_first_token_ms(marks: TurnMarks) -> float | None:
    if marks.llm_first_token_ns is None:
        return None
    return _elapsed_ms(marks.stt_final_ns, marks.llm_first_token_ns)


def barge_in_record(turn_id: int, server_ms: float, rtt_ms: float | None, browser_stop_ms: float) -> dict:
    barge_in_ms = server_ms + (rtt_ms or 0.0) / 2 + browser_stop_ms
    return {"type": "barge_in", "turn_id": turn_id, "barge_in_ms": barge_in_ms}


def error_record(turn_id: int, step: str, message: str) -> dict:
    return {"type": "error", "turn_id": turn_id, "step": step, "message": message}


def discarded_record(turn_id: int, reason: str) -> dict:
    return {"type": "discarded", "turn_id": turn_id, "reason": reason}
