import json
import os
import tomllib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import WebSocket
from pipecat.frames.frames import OutputTransportMessageUrgentFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.services.groq.llm import GroqLLMService
from pipecat.services.sarvam.llm import SarvamLLMService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.services.tts_service import TextAggregationMode
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)

from filler import FillerPhraseProcessor
from serializer import WIRE_SAMPLE_RATE, RawPCMSerializer
from turn_timing_observer import TurnTimingObserver

CONFIGS_PATH = Path(__file__).parent / "configs.toml"
RESULTS_DIR = Path(__file__).parent / "results"

RecordSink = Callable[[dict], Awaitable[None]]


@dataclass(frozen=True)
class SpikeConfig:
    name: str
    description: str
    stt_model: str
    llm_provider: str
    llm_model: str
    llm_reasoning_effort: str
    tts_model: str
    tts_voice: str
    tts_aggregation: str
    filler_phrase: str
    question: str
    answer: str


def load_configs(path: Path = CONFIGS_PATH) -> dict[str, SpikeConfig]:
    raw = tomllib.loads(path.read_text())
    shared, defaults = raw["shared"], raw["defaults"]
    return {
        name: SpikeConfig(name=name, **{**defaults, **overrides, **shared})
        for name, overrides in raw["configs"].items()
    }


def describe_providers(config: SpikeConfig) -> dict:
    llm_provider = {"sarvam": "Sarvam", "groq": "Groq"}[config.llm_provider]
    reasoning = f", reasoning={config.llm_reasoning_effort}" if config.llm_reasoning_effort else ""
    return {
        "stt": f"Sarvam {config.stt_model}",
        "llm": f"{llm_provider} {config.llm_model}{reasoning}",
        "tts": f"Sarvam {config.tts_model}",
    }


def run_header_record(config: SpikeConfig, started_at: str) -> dict:
    return {
        "type": "run",
        "config": config.name,
        "description": config.description,
        "providers": describe_providers(config),
        "started_at": started_at,
    }


def build_system_prompt(config: SpikeConfig) -> str:
    return (
        "You are a latency test responder. If the caller asks "
        f'"{config.question}" reply with exactly: "{config.answer}" '
        "For anything else reply with exactly: Sorry, I can only answer one question."
    )


def build_stt(config: SpikeConfig) -> SarvamSTTService:
    return SarvamSTTService(
        api_key=os.environ["SARVAM_API_KEY"],
        settings=SarvamSTTService.Settings(model=config.stt_model, vad_signals=True),
    )


def build_llm(config: SpikeConfig):
    if config.llm_provider == "groq":
        return GroqLLMService(
            api_key=os.environ["GROQ_API_KEY"],
            settings=GroqLLMService.Settings(
                model=config.llm_model,
                reasoning_effort=config.llm_reasoning_effort or None,
            ),
        )
    return SarvamLLMService(
        api_key=os.environ["SARVAM_API_KEY"],
        settings=SarvamLLMService.Settings(
            model=config.llm_model,
            reasoning_effort=config.llm_reasoning_effort or None,
        ),
    )


def build_tts(config: SpikeConfig) -> SarvamTTSService:
    return SarvamTTSService(
        api_key=os.environ["SARVAM_API_KEY"],
        sample_rate=WIRE_SAMPLE_RATE,
        text_aggregation_mode=TextAggregationMode(config.tts_aggregation),
        settings=SarvamTTSService.Settings(model=config.tts_model, voice=config.tts_voice),
    )


def build_transport(websocket: WebSocket) -> FastAPIWebsocketTransport:
    return FastAPIWebsocketTransport(
        websocket,
        FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            serializer=RawPCMSerializer(),
        ),
    )


def build_processors(config: SpikeConfig, transport: FastAPIWebsocketTransport) -> list:
    context = LLMContext(messages=[{"role": "system", "content": build_system_prompt(config)}])
    aggregators = LLMContextAggregatorPair(context)
    filler = [FillerPhraseProcessor(config.filler_phrase)] if config.filler_phrase else []
    return [
        transport.input(),
        build_stt(config),
        aggregators.user(),
        *filler,
        build_llm(config),
        build_tts(config),
        transport.output(),
        aggregators.assistant(),
    ]


def build_worker(
    config: SpikeConfig, websocket: WebSocket, on_record: RecordSink
) -> PipelineWorker:
    transport = build_transport(websocket)
    pipeline = Pipeline(build_processors(config, transport))
    worker_holder: list[PipelineWorker] = []

    async def send_message(message: dict) -> None:
        await worker_holder[0].queue_frame(OutputTransportMessageUrgentFrame(message=message))

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=WIRE_SAMPLE_RATE,
            audio_out_sample_rate=WIRE_SAMPLE_RATE,
            enable_metrics=True,
        ),
        observers=[TurnTimingObserver(on_record, send_message)],
        enable_rtvi=False,
    )
    worker_holder.append(worker)
    return worker


def results_file_for(config: SpikeConfig, started_at: str) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    safe_timestamp = started_at.replace(":", "-")
    return RESULTS_DIR / f"{config.name}-{safe_timestamp}.jsonl"


def jsonl_appender(path: Path) -> RecordSink:
    async def append(record: dict) -> None:
        with path.open("a") as results_file:
            results_file.write(json.dumps(record) + "\n")

    return append
