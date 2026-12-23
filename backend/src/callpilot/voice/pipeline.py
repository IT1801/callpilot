import asyncio
from collections.abc import Callable

from pipecat.frames.frames import (
    FunctionCallResultProperties,
    OutputTransportMessageUrgentFrame,
    TTSSpeakFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.services.llm_service import FunctionCallParams, LLMService
from pipecat.transports.base_transport import BaseTransport
from pipecat.workers.runner import WorkerRunner

from callpilot.conversation.handover_flow import HandoverFlow
from callpilot.conversation.models import Speaker
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.recorder import CallRecorder, OpenCall
from callpilot.conversation.session import CallSession
from callpilot.conversation.tool_runner import run_tool
from callpilot.conversation.tool_types import ToolEnvironment
from callpilot.voice.audio_format import WIRE_SAMPLE_RATE
from callpilot.voice.call_line import CallLine
from callpilot.voice.call_watch import CallActivityObserver, watch_call
from callpilot.voice.gate import (
    AgentReplyRecorder,
    AudioGate,
    ConversationGate,
    apply_state_to_context,
    transcript_message_frame,
)
from callpilot.voice.keypad import KeypadGate
from callpilot.voice.mute import TakeoverMute
from callpilot.voice.services import CallServices
from callpilot.voice.timing_observer import TurnTimingObserver


def register_tool_gate(
    llm: LLMService,
    session: CallSession,
    recorder: CallRecorder,
    environment: ToolEnvironment,
    handover: HandoverFlow,
) -> None:
    async def run_gated_tool(params: FunctionCallParams) -> None:
        outcome = run_tool(environment, session, params.function_name, params.arguments)
        apply_state_to_context(params.context, session)
        if outcome.say is None:
            await params.result_callback(outcome.result)
        else:
            await params.result_callback(
                outcome.result, properties=FunctionCallResultProperties(run_llm=False)
            )
            await _speak_tool_line(llm, session, recorder, outcome.say)
        handover.start_if_waiting()

    llm.register_function(None, run_gated_tool)


async def _speak_tool_line(
    llm: LLMService, session: CallSession, recorder: CallRecorder, text: str
) -> None:
    turn = recorder.record_turn(session, Speaker.AI, text)
    for frame in transcript_message_frame(turn):
        await llm.push_frame(frame)
    await llm.push_frame(TTSSpeakFrame(text, append_to_context=False))


def build_worker(
    transport: BaseTransport,
    call: OpenCall,
    services: CallServices,
    clock_ns: Callable[[], int],
    line: CallLine,
) -> PipelineWorker:
    session, recorder = call.session, call.recorder
    register_tool_gate(services.llm, session, recorder, call.tool_environment, call.handover)
    context = LLMContext(messages=[{"role": "system", "content": system_prompt_for(session.state)}])
    aggregators = LLMContextAggregatorPair(context)
    pipeline = Pipeline(
        [
            transport.input(),
            line.tap,
            KeypadGate(session, recorder, call.handover, call.tool_environment),
            AudioGate(session),
            services.stt,
            ConversationGate(session, recorder, call.handover, call.tool_environment),
            aggregators.user(),
            services.llm,
            AgentReplyRecorder(session, recorder),
            services.tts,
            TakeoverMute(session),
            line.voice,
            transport.output(),
            aggregators.assistant(),
        ]
    )
    worker = _create_worker(pipeline, call, clock_ns)
    line.attach_worker(worker)
    return worker


def _create_worker(
    pipeline: Pipeline, call: OpenCall, clock_ns: Callable[[], int]
) -> PipelineWorker:
    recorder = call.recorder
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
            ),
            CallActivityObserver(call.session, call.silence),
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
    line: CallLine,
) -> None:
    worker = build_worker(transport, call, services, clock_ns, line)

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client) -> None:
        await worker.cancel()

    await speak_opening(worker, call.session, call.recorder)
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    watcher = asyncio.create_task(watch_call(worker, call))
    try:
        await runner.run()
    finally:
        watcher.cancel()
        await _finish_call(call)


async def _finish_call(call: OpenCall) -> None:
    try:
        await call.handover.settle()
        call.takeover.settle()
    finally:
        call.recorder.finish()
