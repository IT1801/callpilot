import time
from collections.abc import Callable

from fastapi import APIRouter, WebSocket
from pipecat.services.stt_service import STTService
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

from callpilot.telephony.live_calls import LiveCalls
from callpilot.telephony.origin import is_foreign_origin
from callpilot.telephony.serializer import RawPCMSerializer
from callpilot.voice.call_line import CallLine
from callpilot.voice.live_call import LiveCall
from callpilot.voice.pipeline import OpenCall, run_call
from callpilot.voice.services import CallServices

POLICY_VIOLATION = 1008

TicketRedeemer = Callable[[str], str | None]
CallOpener = Callable[[str], OpenCall]
ServicesFactory = Callable[[], CallServices]
SupervisorSttFactory = Callable[[], STTService]


def build_demo_call_router(
    redeem_ticket: TicketRedeemer,
    open_call: CallOpener,
    build_services: ServicesFactory,
    allowed_origins: tuple[str, ...],
    live_calls: LiveCalls,
    build_supervisor_stt: SupervisorSttFactory,
    clock_ns: Callable[[], int] = time.monotonic_ns,
) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/demo-call")
    async def demo_call(websocket: WebSocket, ticket: str = "") -> None:
        customer_id = (
            None if is_foreign_origin(websocket, allowed_origins) else redeem_ticket(ticket)
        )
        if customer_id is None:
            await websocket.close(code=POLICY_VIOLATION)
            return
        await websocket.accept()
        call, line = open_call(customer_id), CallLine()
        live = LiveCall(call, line, build_supervisor_stt)
        with live_calls.registered(live):
            try:
                await run_call(_build_transport(websocket), call, build_services(), clock_ns, line)
            finally:
                await live.finish()

    return router


def _build_transport(websocket: WebSocket) -> FastAPIWebsocketTransport:
    return FastAPIWebsocketTransport(
        websocket,
        FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            serializer=RawPCMSerializer(),
        ),
    )
