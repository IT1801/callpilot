from collections.abc import Callable

from fastapi import WebSocket
from pipecat.services.stt_service import STTService
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

from callpilot.telephony.live_calls import LiveCalls
from callpilot.telephony.serializer import RawPCMSerializer
from callpilot.voice.call_line import CallLine
from callpilot.voice.live_call import LiveCall
from callpilot.voice.pipeline import OpenCall, run_call
from callpilot.voice.services import CallServices

CallOpener = Callable[[], OpenCall]
ServicesFactory = Callable[[], CallServices]
SupervisorSttFactory = Callable[[], STTService]


async def serve_call(
    websocket: WebSocket,
    open_call: CallOpener,
    build_services: ServicesFactory,
    live_calls: LiveCalls,
    build_supervisor_stt: SupervisorSttFactory,
    clock_ns: Callable[[], int],
) -> None:
    await websocket.accept()
    call, line = open_call(), CallLine()
    live = LiveCall(call, line, build_supervisor_stt)
    with live_calls.registered(live):
        try:
            await run_call(_build_transport(websocket), call, build_services(), clock_ns, line)
        finally:
            await live.finish()


def _build_transport(websocket: WebSocket) -> FastAPIWebsocketTransport:
    return FastAPIWebsocketTransport(
        websocket,
        FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            serializer=RawPCMSerializer(),
        ),
    )
