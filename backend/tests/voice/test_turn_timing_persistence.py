from contextlib import contextmanager

import pytest

from callpilot.conversation.recorder import CallRecorder
from tests.support import demo_call as open_demo_call
from tests.support import let_pipeline_settle, wait_until

RTT_MS = 20
PLAYBACK_DELAY_MS = 40


@contextmanager
def demo_call(demo_app):
    """A call whose greeting has finished playing, so the first caller turn is measured cleanly."""
    with open_demo_call(demo_app) as call:
        let_pipeline_settle()
        yield call


def call_detail(demo_app) -> dict:
    [summary] = demo_app.client.get("/api/calls").json()
    return demo_app.client.get(f"/api/calls/{summary['id']}").json()


def timings_by_turn(demo_app) -> list[tuple[str, str, dict | None]]:
    return [(t["speaker"], t["text"], t["timings"]) for t in call_detail(demo_app)["turns"]]


def play_agent_reply(call, turn_id: int) -> None:
    started = call.wait_for_message("turn_start")
    assert started["turn_id"] == turn_id
    call.send({"type": "rtt", "ms": RTT_MS})
    call.send({"type": "playback_started", "turn_id": turn_id, "delay_ms": PLAYBACK_DELAY_MS})


def agent_timings(demo_app) -> list[dict]:
    return [t for speaker, _, t in timings_by_turn(demo_app) if speaker == "ai" and t]


@pytest.fixture
def signed_in(demo_app):
    demo_app.sign_in()
    return demo_app


def test_agent_reply_to_the_caller_has_its_step_timings_saved(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    [timings] = agent_timings(signed_in)
    assert set(timings) == {"listeningMs", "decidingMs", "speakingMs", "networkMs", "totalMs"}
    assert timings["listeningMs"] >= 0
    assert timings["speakingMs"] >= 0


def test_network_time_is_half_the_round_trip_plus_the_browser_playback_delay(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    [timings] = agent_timings(signed_in)
    assert timings["networkMs"] == RTT_MS / 2 + PLAYBACK_DELAY_MS


def test_total_time_includes_the_network_time(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    [timings] = agent_timings(signed_in)
    assert timings["totalMs"] >= timings["networkMs"]


def test_scripted_consent_replies_have_no_deciding_time(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    assert agent_timings(signed_in)[0]["decidingMs"] is None


def test_reply_written_by_the_language_model_has_a_deciding_time(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        call.say("what is my balance?")
        call.wait_for_transcript(5)
        call.messages.clear()
        play_agent_reply(call, turn_id=2)
        wait_until(lambda: len(agent_timings(signed_in)) == 2, "both timings to be saved")

    assert agent_timings(signed_in)[1]["decidingMs"] >= 0


def test_only_agent_replies_to_the_caller_carry_timings(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    has_timings = [
        (speaker, timings is not None) for speaker, _, timings in timings_by_turn(signed_in)
    ]
    assert has_timings == [("ai", False), ("customer", False), ("ai", True)]


def test_reply_without_playback_report_has_no_timings_yet(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.wait_for_message("turn_start")
        call.wait_for_pong(1)

    assert agent_timings(signed_in) == []


def test_playback_report_for_a_different_turn_is_ignored(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.wait_for_message("turn_start")
        call.send({"type": "playback_started", "turn_id": 99, "delay_ms": PLAYBACK_DELAY_MS})
        call.wait_for_pong(1)

    assert agent_timings(signed_in) == []


def test_reply_that_was_never_reported_keeps_no_timings_and_the_next_reply_gets_its_own(
    signed_in,
):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        assert call.wait_for_message("turn_start")["turn_id"] == 1
        call.messages.clear()
        call.say("what is my balance?")
        call.wait_for_transcript(5)
        play_agent_reply(call, turn_id=2)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    replies = [(text, t) for speaker, text, t in timings_by_turn(signed_in) if speaker == "ai"]
    assert [t is not None for _, t in replies] == [False, False, True]
    assert replies[2][0].startswith("I can't help with that here")
    assert replies[2][1]["networkMs"] == RTT_MS / 2 + PLAYBACK_DELAY_MS


def test_report_for_an_unknown_turn_over_the_socket_saves_nothing(signed_in):
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.wait_for_message("turn_start")
        call.send({"type": "playback_started", "turn_id": 42, "delay_ms": 1})
        call.wait_for_pong(5)
        let_pipeline_settle()

    assert agent_timings(signed_in) == []


def test_real_pipeline_always_supplies_the_turn_id_so_the_queue_fallback_is_never_used(
    signed_in, monkeypatch
):
    fallback_uses: list[object] = []
    original = CallRecorder.attach_timings

    def spy(self, timings):
        if timings.turn_id is None:
            fallback_uses.append(timings)
        return original(self, timings)

    monkeypatch.setattr(CallRecorder, "attach_timings", spy)
    with demo_call(signed_in) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        play_agent_reply(call, turn_id=1)
        wait_until(lambda: agent_timings(signed_in), "timings to be saved")

    assert fallback_uses == []


def run_reply_that_starts_playing_before_the_model_finishes(demo_app, report_after_reply_saved):
    demo_app.sign_in()
    with demo_call(demo_app) as call:
        let_pipeline_settle()
        call.say("yes")
        call.wait_for_transcript(3)
        call.wait_for_message("turn_start")
        call.send({"type": "playback_started", "turn_id": 1, "delay_ms": 11})
        call.messages.clear()
        call.say("what is my balance?")
        started = call.wait_for_message("turn_start")
        assert len(call.transcript) < 5, "reply must still be streaming when playback starts"
        if report_after_reply_saved:
            call.wait_for_transcript(5)
        call.send({"type": "playback_started", "turn_id": started["turn_id"], "delay_ms": 77})
        call.wait_for_transcript(5)
        let_pipeline_settle()
    return started["turn_id"], [
        (text, t) for speaker, text, t in timings_by_turn(demo_app) if speaker == "ai"
    ]


def test_streamed_reply_keeps_its_own_timings_when_playback_started_before_it_was_saved(
    make_demo_app,
):
    demo_app = make_demo_app(llm_end_delay_seconds=0.8)

    turn_id, replies = run_reply_that_starts_playing_before_the_model_finishes(
        demo_app, report_after_reply_saved=True
    )

    assert turn_id == 2
    assert [t is not None for _, t in replies] == [False, True, True]
    assert replies[1][1]["networkMs"] == 11
    assert replies[2][0].startswith("I can't help with that here")
    assert replies[2][1]["networkMs"] == 77
    assert replies[2][1]["decidingMs"] is not None


def test_streamed_reply_keeps_its_timings_when_the_playback_report_beats_the_saved_reply(
    make_demo_app,
):
    demo_app = make_demo_app(llm_end_delay_seconds=0.8)

    _, replies = run_reply_that_starts_playing_before_the_model_finishes(
        demo_app, report_after_reply_saved=False
    )

    assert replies[2][1] is not None and replies[2][1]["networkMs"] == 77
