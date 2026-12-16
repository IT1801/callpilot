import asyncio
import json
from types import SimpleNamespace

from pipecat.frames.frames import (
    InputAudioRawFrame,
    InputTransportMessageFrame,
    InterruptionFrame,
    OutputAudioRawFrame,
    OutputTransportMessageFrame,
    TextFrame,
)

from serializer import RawPCMSerializer


def run(coroutine):
    return asyncio.run(coroutine)


async def _started_serializer_deserialize(data):
    serializer = RawPCMSerializer()
    await serializer.setup(SimpleNamespace(audio_in_sample_rate=16000))
    return await serializer.deserialize(data)


def test_binary_message_becomes_mono_input_audio_with_same_samples():
    pcm = b"\x01\x00\x02\x00\x03\x00\x04\x00"

    frame = run(_started_serializer_deserialize(pcm))

    assert isinstance(frame, InputAudioRawFrame)
    assert frame.audio == pcm
    assert frame.sample_rate == 16000
    assert frame.num_channels == 1


def test_text_message_becomes_input_transport_message():
    frame = run(RawPCMSerializer().deserialize('{"type": "rtt", "ms": 42}'))

    assert isinstance(frame, InputTransportMessageFrame)
    assert frame.message == {"type": "rtt", "ms": 42}


def test_output_audio_is_sent_as_raw_pcm_bytes():
    pcm = b"\x01\x00\x02\x00" * 4
    frame = OutputAudioRawFrame(audio=pcm, sample_rate=16000, num_channels=1)

    assert run(RawPCMSerializer().serialize(frame)) == pcm


def test_output_transport_message_is_sent_as_json_text():
    frame = OutputTransportMessageFrame(message={"type": "pong", "id": 7})

    assert json.loads(run(RawPCMSerializer().serialize(frame))) == {"type": "pong", "id": 7}


def test_interruption_tells_browser_to_clear_queued_audio():
    sent = run(RawPCMSerializer().serialize(InterruptionFrame()))

    assert json.loads(sent) == {"type": "clear_audio"}


def test_unrelated_frames_are_not_sent_to_browser():
    assert run(RawPCMSerializer().serialize(TextFrame(text="hello"))) is None
