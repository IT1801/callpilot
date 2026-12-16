from datetime import datetime, timedelta

from callpilot.clock import Clock, as_utc
from callpilot.conversation import lines
from callpilot.conversation.call_actions import SpeakLine

SILENCE_WINDOW = timedelta(seconds=10)


class SilenceWatch:
    """Asks "Are you still there?" after 10 s of caller silence and ends the call 10 s later."""

    def __init__(self, clock: Clock):
        self._clock = clock
        self._deadline: datetime | None = None
        self._has_asked = False

    def agent_started_speaking(self) -> None:
        self._deadline = None

    def agent_stopped_speaking(self, expects_caller_speech: bool) -> None:
        self._deadline = self._now() + SILENCE_WINDOW if expects_caller_speech else None

    def caller_active(self) -> None:
        self._deadline = None
        self._has_asked = False

    def next_action(self) -> SpeakLine | None:
        if self._deadline is None or self._now() < self._deadline:
            return None
        self._deadline = None
        if self._has_asked:
            return SpeakLine(lines.SILENCE_GOODBYE, ends_call=True, abandons_call=True)
        self._has_asked = True
        return SpeakLine(lines.ARE_YOU_STILL_THERE)

    def _now(self) -> datetime:
        return as_utc(self._clock())
