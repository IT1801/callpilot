import time
from collections.abc import Callable

from fastapi import APIRouter, WebSocket

from callpilot.telephony.call_socket import ServicesFactory, SupervisorSttFactory, serve_call
from callpilot.telephony.live_calls import LiveCalls
from callpilot.telephony.origin import is_foreign_origin
from callpilot.telephony.ringer import SoftphoneRinger

POLICY_VIOLATION = 1008


def build_softphone_call_router(
    ringer: SoftphoneRinger,
    build_services: ServicesFactory,
    allowed_origins: tuple[str, ...],
    live_calls: LiveCalls,
    build_supervisor_stt: SupervisorSttFactory,
    clock_ns: Callable[[], int] = time.monotonic_ns,
) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/softphone")
    async def softphone_call(websocket: WebSocket, ticket: str = "") -> None:
        ring = None if is_foreign_origin(websocket, allowed_origins) else ringer.redeem(ticket)
        if ring is None:
            await websocket.close(code=POLICY_VIOLATION)
            return
        try:
            await serve_call(
                websocket,
                ring.open_call,
                build_services,
                live_calls,
                build_supervisor_stt,
                clock_ns,
            )
        finally:
            ring.mark_finished()

    return router
