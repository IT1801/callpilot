import asyncio
from collections.abc import Callable

from pipecat.services.stt_service import STTService

from callpilot.conversation.recorder import OpenCall
from callpilot.conversation.takeover_flow import Supervisor, TakeoverEnd, UndoOutcome
from callpilot.voice.call_line import CallLine, SupervisorConnection
from callpilot.voice.supervisor_listener import SupervisorListener

FAKE_UTTERANCE_MESSAGE = "fake_utterance"


class LiveCall:
    """A call that is running now: what a supervisor can do to it, from accept to hang-up."""

    def __init__(
        self, call: OpenCall, line: CallLine, build_supervisor_stt: Callable[[], STTService]
    ):
        self.call = call
        self.line = line
        self._build_supervisor_stt = build_supervisor_stt
        self._listener: SupervisorListener | None = None
        self._finished = asyncio.Event()

    @property
    def call_id(self) -> str:
        return self.call.session.call_id

    def is_taken_by(self, user_id: int) -> bool:
        return self.call.takeover.is_taken_by(user_id)

    def can_connect_supervisor(self, user_id: int) -> bool:
        return self.is_taken_by(user_id) and not self.line.has_supervisor

    @property
    def needs_recording_reminder(self) -> bool:
        return self.call.takeover.needs_recording_reminder

    async def begin_takeover(self, supervisor: Supervisor, escalation_id: str) -> None:
        self.call.takeover.begin(supervisor, escalation_id)
        await self.line.cut_queued_audio()

    async def undo_takeover(self, user_id: int) -> UndoOutcome:
        outcome = self.call.takeover.undo(user_id)
        if outcome is UndoOutcome.UNDONE:
            await self._release_supervisor({"type": "released"})
            await self.line.cut_queued_audio()
        return outcome

    async def end_call(self, user_id: int) -> bool:
        if not self.is_taken_by(user_id):
            return False
        self.call.takeover.note_ended_by(TakeoverEnd.SUPERVISOR_ENDED)
        await self.line.hang_up()
        return True

    async def connect_supervisor(self, connection: SupervisorConnection) -> None:
        self.line.attach_supervisor(connection)
        self.call.takeover.mark_supervisor_connected()
        self._listener = SupervisorListener(
            self._build_supervisor_stt(), self._record_supervisor_utterance
        )
        await self._listener.start()
        await connection.send_message({"type": "connected"})

    async def supervisor_audio(self, pcm: bytes) -> None:
        if not self.call.takeover.is_active:
            return
        await self.line.play_supervisor_audio(pcm)
        await self._listener.hear_audio(pcm)

    async def supervisor_message(self, message: dict) -> None:
        if self.call.takeover.is_active and message.get("type") == FAKE_UTTERANCE_MESSAGE:
            await self._listener.hear_message(message)

    async def supervisor_disconnected(self, connection: SupervisorConnection) -> None:
        if not self.line.is_attached(connection):
            return
        self.line.detach_supervisor()
        try:
            await self._stop_listener()
        finally:
            await self._hang_up_after_supervisor_left()

    async def _hang_up_after_supervisor_left(self) -> None:
        if self.call.takeover.is_active:
            self.call.takeover.note_ended_by(TakeoverEnd.SUPERVISOR_LEFT)
            await self.line.hang_up()

    async def finish(self) -> None:
        """Runs once the call is over: tells the supervisor why, then lets go of the line."""
        cause = self.call.takeover.last_end
        message = {"type": "call_ended", "cause": cause.value if cause else None}
        await self._release_supervisor(message)
        self._finished.set()

    async def wait_until_finished(self, timeout_seconds: float) -> bool:
        try:
            await asyncio.wait_for(self._finished.wait(), timeout_seconds)
        except TimeoutError:
            return False
        return True

    async def _record_supervisor_utterance(self, text: str) -> None:
        turn = self.call.takeover.record_supervisor_turn(text)
        if turn is not None:
            await self.line.send_to_caller(turn.as_client_message())

    async def _release_supervisor(self, message: dict) -> None:
        connection = self.line.detach_supervisor()
        await self._stop_listener()
        if connection is not None:
            await connection.send_message(message)
            await connection.close()

    async def _stop_listener(self) -> None:
        listener, self._listener = self._listener, None
        if listener is not None:
            await listener.stop()
