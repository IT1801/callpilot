import time
from collections.abc import Callable
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

from callpilot.telephony.serializer import RawPCMSerializer
from callpilot.voice.pipeline import OpenCall, run_call
from callpilot.voice.services import CallServices

POLICY_VIOLATION = 1008

TicketRedeemer = Callable[[str], str | None]
CallOpener = Callable[[str], OpenCall]
ServicesFactory = Callable[[], CallServices]


def build_demo_call_router(
    redeem_ticket: TicketRedeemer,
    open_call: CallOpener,
    build_services: ServicesFactory,
    allowed_origins: tuple[str, ...],
    clock_ns: Callable[[], int] = time.monotonic_ns,
) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/demo-call")
    async def demo_call(websocket: WebSocket, ticket: str = "") -> None:
        customer_id = (
            None if _is_foreign_origin(websocket, allowed_origins) else redeem_ticket(ticket)
        )
        if customer_id is None:
            await websocket.close(code=POLICY_VIOLATION)
            return
        await websocket.accept()
        await run_call(
            _build_transport(websocket), open_call(customer_id), build_services(), clock_ns
        )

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


def _is_foreign_origin(websocket: WebSocket, allowed_origins: tuple[str, ...]) -> bool:
    origin = websocket.headers.get("origin")
    if origin is None:
        return False
    parsed = urlparse(origin)
    return f"{parsed.scheme}://{parsed.netloc}" not in allowed_origins
