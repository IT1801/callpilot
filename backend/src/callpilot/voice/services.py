from dataclasses import dataclass

from pipecat.services.llm_service import LLMService
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.services.stt_service import STTService
from pipecat.services.tts_service import TextAggregationMode, TTSService

from callpilot.config import Settings
from callpilot.voice.audio_format import WIRE_SAMPLE_RATE
from callpilot.voice.fake_brain import demo_reply
from callpilot.voice.fakes import FakeLLMService, FakeSTTService, FakeTTSService

STT_MODEL = "saaras:v4"
LLM_MODEL = "sarvam-105b"
LLM_REASONING_EFFORT = "none"
TTS_MODEL = "bulbul:v3"
TTS_VOICE = "shubh"


@dataclass(frozen=True)
class CallServices:
    stt: STTService
    llm: LLMService
    tts: TTSService


def build_services(settings: Settings) -> CallServices:
    if settings.provider_mode == "fake":
        return CallServices(FakeSTTService(), FakeLLMService(brain=demo_reply), FakeTTSService())
    return _build_sarvam_services(_require_sarvam_key(settings))


def build_supervisor_stt(settings: Settings) -> STTService:
    if settings.provider_mode == "fake":
        return FakeSTTService()
    return _build_sarvam_stt(_require_sarvam_key(settings))


def _require_sarvam_key(settings: Settings) -> str:
    if not settings.sarvam_api_key:
        raise RuntimeError("SARVAM_API_KEY is required when CALLPILOT_PROVIDERS=real")
    return settings.sarvam_api_key


def _build_sarvam_services(api_key: str) -> CallServices:
    return CallServices(
        stt=_build_sarvam_stt(api_key),
        llm=SarvamLLMService(
            api_key=api_key,
            settings=SarvamLLMService.Settings(
                model=LLM_MODEL, reasoning_effort=LLM_REASONING_EFFORT
            ),
        ),
        tts=SarvamTTSService(
            api_key=api_key,
            sample_rate=WIRE_SAMPLE_RATE,
            text_aggregation_mode=TextAggregationMode("sentence"),
            settings=SarvamTTSService.Settings(model=TTS_MODEL, voice=TTS_VOICE),
        ),
    )


def _build_sarvam_stt(api_key: str) -> STTService:
    return SarvamSTTService(
        api_key=api_key,
        settings=SarvamSTTService.Settings(model=STT_MODEL, vad_signals=True),
    )
