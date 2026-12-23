import json
import re

from pipecat.frames.frames import (
    Frame,
    InputAudioRawFrame,
    InputTransportMessageFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
    OutputTransportMessageUrgentFrame,
)
from pipecat.serializers.base_serializer import FrameSerializer

from callpilot.voice.audio_format import WIRE_SAMPLE_RATE
from callpilot.voice.keypad import KeypadEntryFrame

CLEAR_AUDIO_MESSAGE = {"type": "clear_audio"}
DTMF_MESSAGE = "dtmf"
PASSCODE_ENTRY = re.compile(r"[0-9]{6}")


class RawPCMSerializer(FrameSerializer):
    def __init__(self) -> None:
        super().__init__(
            FrameSerializer.InputParams(
                audio_in_sample_rate=WIRE_SAMPLE_RATE,
                audio_out_sample_rate=WIRE_SAMPLE_RATE,
            )
        )

    async def serialize(self, frame: Frame) -> str | bytes | None:
        if isinstance(frame, OutputAudioRawFrame):
            return await self._resample_audio_out(frame)
        if isinstance(frame, (OutputTransportMessageFrame, OutputTransportMessageUrgentFrame)):
            return json.dumps(frame.message)
        if isinstance(frame, InterruptionFrame):
            await self._reset_audio_out()
            return json.dumps(CLEAR_AUDIO_MESSAGE)
        return None

    async def deserialize(self, data: str | bytes) -> Frame | None:
        if isinstance(data, bytes):
            audio = await self._resample_audio_in(data)
            return InputAudioRawFrame(audio=audio, sample_rate=self._sample_rate, num_channels=1)
        message = json.loads(data)
        if isinstance(message, dict) and message.get("type") == DTMF_MESSAGE:
            return _keypad_entry_from(message)
        return InputTransportMessageFrame(message=message)


def _keypad_entry_from(message: dict) -> KeypadEntryFrame | None:
    digits = message.get("digits")
    is_passcode = isinstance(digits, str) and PASSCODE_ENTRY.fullmatch(digits) is not None
    return KeypadEntryFrame(digits=digits) if is_passcode else None
