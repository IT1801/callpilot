from collections.abc import Callable

from fastapi import APIRouter, WebSocket

from callpilot.telephony.bridge import parse_supervisor_line_subject, relay_supervisor_socket
from callpilot.telephony.live_calls import LiveCalls
from callpilot.telephony.origin import is_foreign_origin
from callpilot.voice.live_call import LiveCall

POLICY_VIOLATION = 1008

TicketRedeemer = Callable[[str], str | None]


def build_supervisor_call_router(
    redeem_ticket: TicketRedeemer, live_calls: LiveCalls, allowed_origins: tuple[str, ...]
) -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/supervisor-call")
    async def supervisor_call(websocket: WebSocket, ticket: str = "") -> None:
        subject = None if is_foreign_origin(websocket, allowed_origins) else redeem_ticket(ticket)
        live = _find_connectable_call(subject, live_calls)
        if live is None:
            await websocket.close(code=POLICY_VIOLATION)
            return
        await websocket.accept()
        await relay_supervisor_socket(websocket, live)

    return router


def _find_connectable_call(subject: str | None, live_calls: LiveCalls) -> LiveCall | None:
    parsed = parse_supervisor_line_subject(subject) if subject else None
    if parsed is None:
        return None
    call_id, user_id = parsed
    live = live_calls.find(call_id)
    return live if live is not None and live.can_connect_supervisor(user_id) else None
