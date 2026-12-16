import json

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

CLEAR_AUDIO_MESSAGE = {"type": "clear_audio"}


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
        return InputTransportMessageFrame(message=json.loads(data))
