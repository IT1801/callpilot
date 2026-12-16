from collections.abc import Callable

from pipecat.frames.frames import OutputTransportMessageUrgentFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.services.llm_service import FunctionCallParams, LLMService
from pipecat.transports.base_transport import BaseTransport
from pipecat.workers.runner import WorkerRunner

from callpilot.conversation.models import Speaker
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.recorder import CallRecorder, OpenCall
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_runner import run_tool
from callpilot.voice.audio_format import WIRE_SAMPLE_RATE
from callpilot.voice.gate import (
    AgentReplyRecorder,
    AudioGate,
    ConversationGate,
    transcript_message_frame,
)
from callpilot.voice.mute import TakeoverMute
from callpilot.voice.services import CallServices
from callpilot.voice.timing_observer import TurnTimingObserver


def register_tool_gate(llm: LLMService, session: CallSession) -> None:
    async def run_gated_tool(params: FunctionCallParams) -> None:
        await params.result_callback(run_tool(session, params.function_name, params.arguments))

    llm.register_function(None, run_gated_tool)


def build_worker(
    transport: BaseTransport,
    session: CallSession,
    recorder: CallRecorder,
    services: CallServices,
    clock_ns: Callable[[], int],
) -> PipelineWorker:
    register_tool_gate(services.llm, session)
    context = LLMContext(messages=[{"role": "system", "content": system_prompt_for(session.state)}])
    aggregators = LLMContextAggregatorPair(context)
    pipeline = Pipeline(
        [
            transport.input(),
            AudioGate(session),
            services.stt,
            ConversationGate(session, recorder),
            aggregators.user(),
            services.llm,
            AgentReplyRecorder(session, recorder),
            services.tts,
            TakeoverMute(session),
            transport.output(),
            aggregators.assistant(),
        ]
    )
    return _create_worker(pipeline, recorder, clock_ns)


def _create_worker(
    pipeline: Pipeline, recorder: CallRecorder, clock_ns: Callable[[], int]
) -> PipelineWorker:
    holder: list[PipelineWorker] = []

    async def send_message(message: dict) -> None:
        await holder[0].queue_frame(OutputTransportMessageUrgentFrame(message=message))

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=WIRE_SAMPLE_RATE,
            audio_out_sample_rate=WIRE_SAMPLE_RATE,
            enable_metrics=True,
        ),
        observers=[
            TurnTimingObserver(
                recorder.attach_timings,
                send_message,
                clock_ns,
                on_turn_started=recorder.note_reply_started,
            )
        ],
        enable_rtvi=False,
    )
    holder.append(worker)
    return worker


async def speak_opening(
    worker: PipelineWorker, session: CallSession, recorder: CallRecorder
) -> None:
    opening = session.opening()
    turn = recorder.record_turn(session, Speaker.AI, opening.text)
    await worker.queue_frames(
        [*transcript_message_frame(turn), TTSSpeakFrame(opening.text, append_to_context=False)]
    )


async def run_call(
    transport: BaseTransport,
    call: OpenCall,
    services: CallServices,
    clock_ns: Callable[[], int],
) -> None:
    worker = build_worker(transport, call.session, call.recorder, services, clock_ns)

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client) -> None:
        await worker.cancel()

    await speak_opening(worker, call.session, call.recorder)
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await runner.run()
    finally:
        call.recorder.finish()
