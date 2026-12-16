from dataclasses import dataclass

from callpilot.conversation.models import StepTimings

NANOS_PER_MILLI = 1_000_000


@dataclass
class TurnMarks:
    turn_id: int
    end_of_speech_ns: int
    stt_final_ns: int | None = None
    llm_first_token_ns: int | None = None
    tts_start_ns: int | None = None
    tts_first_audio_ns: int | None = None
    sent_ns: int | None = None


def elapsed_ms(start_ns: int, end_ns: int) -> float:
    return (end_ns - start_ns) / NANOS_PER_MILLI


def build_step_timings(
    marks: TurnMarks, rtt_ms: float | None, playback_delay_ms: float
) -> StepTimings:
    network_ms = (rtt_ms or 0.0) / 2 + playback_delay_ms
    server_ms = elapsed_ms(marks.end_of_speech_ns, marks.sent_ns)
    return StepTimings(
        listening_ms=max(0.0, elapsed_ms(marks.end_of_speech_ns, marks.stt_final_ns)),
        deciding_ms=_deciding_ms(marks),
        speaking_ms=max(0.0, elapsed_ms(marks.tts_start_ns, marks.tts_first_audio_ns)),
        network_ms=network_ms,
        total_ms=server_ms + network_ms,
        turn_id=marks.turn_id,
    )


def _deciding_ms(marks: TurnMarks) -> float | None:
    if marks.llm_first_token_ns is None:
        return None
    return max(0.0, elapsed_ms(marks.stt_final_ns, marks.tts_start_ns))
