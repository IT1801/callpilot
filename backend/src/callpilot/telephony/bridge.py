import json

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

from callpilot.voice.live_call import LiveCall


def supervisor_line_subject(call_id: str, user_id: int) -> str:
    return f"{call_id}:{user_id}"


def parse_supervisor_line_subject(subject: str) -> tuple[str, int] | None:
    call_id, _, user_id = subject.rpartition(":")
    return (call_id, int(user_id)) if call_id and user_id.isdigit() else None


class WebSocketSupervisorConnection:
    """The supervisor's browser socket as the call sees it; a vanished supervisor is not an error."""

    def __init__(self, websocket: WebSocket):
        self._websocket = websocket

    async def send_audio(self, pcm: bytes) -> None:
        await self._ignoring_closed_socket(self._websocket.send_bytes(pcm))

    async def send_message(self, message: dict) -> None:
        await self._ignoring_closed_socket(self._websocket.send_text(json.dumps(message)))

    async def close(self) -> None:
        await self._ignoring_closed_socket(self._websocket.close())

    @staticmethod
    async def _ignoring_closed_socket(sending) -> None:
        try:
            await sending
        except (WebSocketDisconnect, RuntimeError):
            return


async def relay_supervisor_socket(websocket: WebSocket, live: LiveCall) -> None:
    """Runs until the supervisor's socket closes: their voice goes to the call, the caller's comes back."""
    connection = WebSocketSupervisorConnection(websocket)
    await live.connect_supervisor(connection)
    try:
        await _relay_until_disconnected(websocket, live)
    finally:
        await live.supervisor_disconnected(connection)


async def _relay_until_disconnected(websocket: WebSocket, live: LiveCall) -> None:
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        if message.get("bytes") is not None:
            await live.supervisor_audio(message["bytes"])
        elif message.get("text") is not None:
            await _relay_text_message(live, message["text"])


async def _relay_text_message(live: LiveCall, text: str) -> None:
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError:
        return
    if isinstance(decoded, dict):
        await live.supervisor_message(decoded)
