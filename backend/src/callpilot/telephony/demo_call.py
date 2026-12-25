import time
from collections.abc import Callable

from fastapi import APIRouter, WebSocket

from callpilot.telephony.call_socket import ServicesFactory, SupervisorSttFactory, serve_call
from callpilot.telephony.live_calls import LiveCalls
from callpilot.telephony.origin import is_foreign_origin
from callpilot.voice.pipeline import OpenCall

POLICY_VIOLATION = 1008

TicketRedeemer = Callable[[str], str | None]
CallOpener = Callable[[str], OpenCall]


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
        await serve_call(
            websocket,
            lambda: open_call(customer_id),
            build_services,
            live_calls,
            build_supervisor_stt,
            clock_ns,
        )

    return router
