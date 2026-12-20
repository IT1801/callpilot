"""Audio between the caller and the supervisor, and who is allowed to be heard."""

import time

import pytest

import callpilot.app as app_module
from callpilot.voice.fake_brain import FakeToolCall
from tests.support import CallSocket, RecordingSTT, demo_call, let_pipeline_settle, wait_until
from tests.takeover_support import (
    sign_in_supervisor,
    supervisor_socket,
    the_escalation,
)

CALLER_VOICE = bytes(range(1, 65)) * 10
# Two whole 40 ms output chunks: the transport holds back a partial chunk until more audio comes.
SUPERVISOR_VOICE = bytes(range(101, 165)) * 40
WAIT_SECONDS = 5.0


@pytest.fixture
def supervisor_stt(monkeypatch) -> list[RecordingSTT]:
    """Every speech-to-text service built for a supervisor's microphone."""
    built: list[RecordingSTT] = []

    def build(_settings) -> RecordingSTT:
        built.append(RecordingSTT())
        return built[-1]

    monkeypatch.setattr(app_module, "build_supervisor_stt", build)
    return built


@pytest.fixture
def demo(make_shared_loop_app, supervisor_stt):
    return make_shared_loop_app(llm_replies=[FakeToolCall("request_human")])


def ask_for_a_person(call: CallSocket) -> None:
    call.say("yes")
    call.wait_for_transcript(3)
    call.say("a person please")
    call.wait_for_transcript(5)


def waiting_escalation_id(demo) -> str:
    wait_until(lambda: the_escalation(demo) is not None, "the escalation to be created")
    return the_escalation(demo).id


def read_caller_audio_until(call: CallSocket, wanted: bytes) -> None:
    """Reads the caller's socket until the supervisor's voice arrives as binary audio."""
    heard = bytearray()
    deadline = time.monotonic() + WAIT_SECONDS
    ping_id = 9000
    while wanted not in heard:
        assert time.monotonic() < deadline, "The caller never heard the supervisor"
        ping_id += 1
        call.send({"type": "ping", "id": ping_id})  # keeps receive() from blocking forever
        frame = call.ws.receive()
        if frame.get("bytes") is not None:
            heard += frame["bytes"]
        time.sleep(0.02)


def test_the_supervisor_hears_the_caller_over_the_socket(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = priya.accept(waiting_escalation_id(demo)).json()["audioTicket"]

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            call.send_audio(CALLER_VOICE)

            assert CALLER_VOICE in b"".join(supervisor.wait_for_audio())


def test_the_caller_hears_the_supervisor_over_the_socket(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = priya.accept(waiting_escalation_id(demo)).json()["audioTicket"]

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.send_audio(SUPERVISOR_VOICE)

            read_caller_audio_until(call, SUPERVISOR_VOICE)


def test_the_supervisors_microphone_feeds_their_own_speech_recognition(demo, supervisor_stt):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = priya.accept(waiting_escalation_id(demo)).json()["audioTicket"]

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.send_audio(SUPERVISOR_VOICE)

            wait_until(lambda: SUPERVISOR_VOICE in b"".join(supervisor_stt[0].audio_chunks), "STT")


def test_the_supervisors_voice_never_reaches_the_callers_speech_recognition(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = priya.accept(waiting_escalation_id(demo)).json()["audioTicket"]
        callers_stt = demo.services.stt

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.send_audio(SUPERVISOR_VOICE)
            read_caller_audio_until(call, SUPERVISOR_VOICE)
            let_pipeline_settle()

            assert SUPERVISOR_VOICE not in b"".join(callers_stt.audio_chunks)


def test_the_caller_is_not_sent_to_the_supervisor_before_the_socket_connects(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = priya.accept(waiting_escalation_id(demo)).json()["audioTicket"]
        call.send_audio(CALLER_VOICE)
        let_pipeline_settle()

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            call.send_audio(bytes(reversed(CALLER_VOICE)))

            heard = b"".join(supervisor.wait_for_audio())
            assert CALLER_VOICE not in heard
            assert bytes(reversed(CALLER_VOICE)) in heard


def test_the_caller_is_no_longer_sent_to_the_supervisor_after_undo(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = priya.accept(escalation_id).json()["audioTicket"]

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.undo(escalation_id)
            assert supervisor.read_until_closed() == 1000
            heard_before = len(supervisor.audio)

            call.send_audio(CALLER_VOICE)
            let_pipeline_settle()

            assert len(supervisor.audio) == heard_before


def test_after_a_refusal_the_callers_voice_is_only_transcribed_during_the_takeover(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        call.say("no")
        call.wait_for_transcript(3)
        escalation_id = waiting_escalation_id(demo)
        callers_stt = demo.services.stt
        let_pipeline_settle()

        call.send_audio(CALLER_VOICE)
        let_pipeline_settle()
        assert CALLER_VOICE not in b"".join(callers_stt.audio_chunks)

        ticket = priya.accept(escalation_id).json()["audioTicket"]
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            call.send_audio(CALLER_VOICE)
            wait_until(lambda: CALLER_VOICE in b"".join(callers_stt.audio_chunks), "caller STT")

            priya.undo(escalation_id)
            supervisor.read_until_closed()
        let_pipeline_settle()
        heard_during_takeover = len(callers_stt.audio_chunks)
        call.send_audio(CALLER_VOICE)
        let_pipeline_settle()

        assert len(callers_stt.audio_chunks) == heard_during_takeover
