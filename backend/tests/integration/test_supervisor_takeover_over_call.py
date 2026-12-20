"""A supervisor takes over a live demo call, driven through the real HTTP API and both WebSockets.

Every test shares one event loop (make_shared_loop_app) so the caller's and the supervisor's
sockets talk to the same call.
"""

from contextlib import ExitStack

import pytest
from starlette.websockets import WebSocketDisconnect

from callpilot.conversation import lines
from callpilot.conversation.models import CallStatus, ConsentRecord, Speaker
from callpilot.dashboard.events import EventHub
from callpilot.escalation.models import EscalationStatus
from callpilot.voice.fake_brain import FakeToolCall
from tests.support import CallSocket, demo_call, let_pipeline_settle, wait_until
from tests.takeover_support import (
    MEERA,
    PRIYA,
    all_escalation_ids,
    audit_rows,
    escalation_by_id,
    sign_in_supervisor,
    supervisor_socket,
    the_call,
    the_escalation,
    turns_of,
    wait_for_server_to_hang_up,
)

POLICY_VIOLATION = 1008


@pytest.fixture
def published(monkeypatch) -> list[dict]:
    events: list[dict] = []
    original = EventHub.publish

    def recording_publish(hub: EventHub, event: dict) -> None:
        events.append(event)
        original(hub, event)

    monkeypatch.setattr(EventHub, "publish", recording_publish)
    return events


@pytest.fixture
def demo(make_shared_loop_app, published):
    """The app is built after `published` hooks the event hub, so every event is captured."""
    return make_shared_loop_app(llm_replies=[FakeToolCall("request_human")])


def ask_for_a_person(call: CallSocket) -> None:
    call.say("yes")
    call.wait_for_transcript(3)
    call.say("a person please")
    call.wait_for_transcript(5)


def refuse_recording(call: CallSocket) -> None:
    call.say("no")
    call.wait_for_transcript(3)


def waiting_escalation_id(demo) -> str:
    wait_until(lambda: the_escalation(demo) is not None, "the escalation to be created")
    return the_escalation(demo).id


def accepted(demo, supervisor, escalation_id: str) -> str:
    response = supervisor.accept(escalation_id)
    assert response.status_code == 200, response.text
    return response.json()["audioTicket"]


def the_other_escalation(demo, known_id: str) -> str:
    wait_until(lambda: len(all_escalation_ids(demo)) == 2, "the second escalation")
    return next(i for i in all_escalation_ids(demo) if i != known_id)


def status_of(demo, escalation_id: str) -> EscalationStatus:
    return escalation_by_id(demo, escalation_id).status


def wait_for_status(demo, escalation_id: str, status: EscalationStatus) -> None:
    wait_until(lambda: status_of(demo, escalation_id) is status, f"the escalation to be {status}")


def wait_for_call_to_end(demo) -> None:
    wait_until(lambda: the_call(demo).ended_at is not None, "the call to be finalised")


def takeover_audit(demo, kind: str) -> list:
    return audit_rows(demo, f"takeover.{kind}")


# --- connecting the supervisor ---


def test_the_supervisor_is_told_they_are_connected_once_their_socket_opens(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))

        with supervisor_socket(demo, ticket) as supervisor:
            assert supervisor.wait_for_message("connected") == {"type": "connected"}


# --- the AI goes quiet ---


def test_after_accepting_the_ai_never_asks_the_model_or_speaks_again(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        services = demo.services
        model_runs = len(services.llm.received_contexts)
        phrases_spoken = list(services.tts.spoken_texts)
        ai_lines = call.spoken_texts("ai")
        ticket = accepted(demo, priya, escalation_id)

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            call.say("hello? is anyone there?")
            call.say("I have a problem with my card")
            call.wait_for_transcript(len(call.transcript) + 2)
            demo.clock.advance(minutes=3)
            let_pipeline_settle()

        assert len(services.llm.received_contexts) == model_runs
        assert services.tts.spoken_texts == phrases_spoken
        assert call.spoken_texts("ai") == ai_lines


def test_the_two_minute_hold_stops_once_a_supervisor_has_the_call(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            demo.clock.advance(minutes=5)
            let_pipeline_settle()

            assert status_of(demo, escalation_id) is EscalationStatus.TAKEN_OVER
            assert the_call(demo).ended_at is None
            assert lines.CALLBACK_PROMISE not in demo.services.tts.spoken_texts


def test_the_caller_keeps_being_transcribed_while_the_supervisor_has_the_call(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            call.say("my card was stolen")
            call.wait_for_transcript(len(call.transcript) + 1)

    assert (Speaker.CUSTOMER, "my card was stolen") in [(t.speaker, t.text) for t in turns_of(demo)]


# --- supervisor turns ---


def test_a_supervisor_turn_reaches_the_caller_transcript_labelled_supervisor(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.say("Hello, this is Priya from Nova Bank.")
            call.wait_for_transcript(6)

    assert call.transcript[-1]["speaker"] == "supervisor"
    assert call.transcript[-1]["text"] == "Hello, this is Priya from Nova Bank."


def test_a_supervisor_turn_is_stored_with_the_supervisor_speaker(demo, published):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.say("How can I help you today?")
            call.wait_for_transcript(6)

    stored = [(t.speaker, t.text) for t in turns_of(demo)]
    assert stored[-1] == (Speaker.SUPERVISOR, "How can I help you today?")
    assert {"type": "turn.added", "callId": the_call(demo).id} in published


# --- undo ---


def test_undo_releases_the_supervisor_and_returns_the_escalation_to_waiting(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            assert priya.undo(escalation_id).status_code == 200

            assert supervisor.wait_for_message("released") == {"type": "released"}
            assert supervisor.read_until_closed() == 1000
        assert status_of(demo, escalation_id) is EscalationStatus.WAITING


def test_after_undo_the_caller_hears_that_the_bank_is_still_connecting(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.undo(escalation_id)

        call.wait_for_transcript(6)

        assert call.spoken_texts("ai")[-1] == lines.STILL_CONNECTING
        wait_until(
            lambda: demo.services.tts.spoken_texts[-1] == lines.STILL_CONNECTING,
            "the caller to hear the hold line",
        )


def test_after_undo_another_supervisor_can_take_the_call(demo):
    priya = sign_in_supervisor(demo, PRIYA)
    meera = sign_in_supervisor(demo, MEERA)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        accepted(demo, priya, escalation_id)
        priya.undo(escalation_id)

        response = meera.accept(escalation_id)

        assert response.status_code == 200
        assert response.json()["escalation"]["takenOverBy"] == "Meera Iyer"


def test_after_undo_the_supervisor_counts_as_free_again(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        accepted(demo, priya, escalation_id)
        presence = demo.client.app.state.presence
        assert presence.has_free_supervisor() is False

        priya.undo(escalation_id)

        assert presence.has_free_supervisor() is True


def test_undo_with_no_supervisor_free_sends_the_caller_down_the_callback_path(demo):
    priya = sign_in_supervisor(demo)
    with ExitStack() as stack, demo_call(demo) as call:
        stack.enter_context(priya.dashboard_open())
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        accepted(demo, priya, escalation_id)
        stack.close()  # the supervisor closes their dashboard before undoing

        priya.undo(escalation_id)

        wait_for_call_to_end(demo)
    assert status_of(demo, escalation_id) is EscalationStatus.CALLBACK_NEEDED
    assert demo.services.tts.spoken_texts[-1] == lines.CALLBACK_PROMISE


def test_the_hold_starts_over_for_two_minutes_after_an_undo(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        accepted(demo, priya, escalation_id)
        demo.clock.advance(seconds=5)
        priya.undo(escalation_id)
        call.wait_for_transcript(6)

        demo.clock.advance(seconds=119)
        let_pipeline_settle()
        assert status_of(demo, escalation_id) is EscalationStatus.WAITING

        demo.clock.advance(seconds=2)
        wait_for_status(demo, escalation_id, EscalationStatus.CALLBACK_NEEDED)


# --- presence ---


def test_a_call_that_escalates_while_the_only_supervisor_is_in_a_takeover_gets_a_callback(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as first_call, demo_call(demo) as second_call:
        ask_for_a_person(first_call)
        first_id = waiting_escalation_id(demo)
        priya.accept(first_id)

        ask_for_a_person(second_call)
        second_id = the_other_escalation(demo, first_id)

        wait_for_status(demo, second_id, EscalationStatus.CALLBACK_NEEDED)


def test_a_call_that_escalates_after_the_takeover_ended_is_held_for_the_free_supervisor(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as first_call, demo_call(demo) as second_call:
        ask_for_a_person(first_call)
        first_id = waiting_escalation_id(demo)
        priya.accept(first_id)
        priya.end_call(first_id)

        ask_for_a_person(second_call)
        second_id = the_other_escalation(demo, first_id)

        let_pipeline_settle()
        assert status_of(demo, second_id) is EscalationStatus.WAITING


# --- the 10 s connect grace ---


def test_a_supervisor_who_never_connects_audio_is_released_after_ten_seconds(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)

        demo.clock.advance(seconds=10)
        wait_for_status(demo, escalation_id, EscalationStatus.WAITING)
        call.wait_for_transcript(6)

        assert call.spoken_texts("ai")[-1] == lines.STILL_CONNECTING
        assert len(takeover_audit(demo, "undone")) == 1
        assert _is_rejected(demo, ticket)


def test_a_supervisor_is_not_released_before_the_ten_seconds_are_up(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)

        demo.clock.advance(seconds=9)
        let_pipeline_settle()

        assert status_of(demo, escalation_id) is EscalationStatus.TAKEN_OVER
        with supervisor_socket(demo, ticket) as supervisor:
            assert supervisor.wait_for_message("connected")


def test_a_connected_supervisor_is_not_released_by_the_grace(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            demo.clock.advance(seconds=60)
            let_pipeline_settle()

            assert status_of(demo, escalation_id) is EscalationStatus.TAKEN_OVER


# --- the audio ticket ---


def _is_rejected(demo, ticket: str, origin: str | None = None) -> bool:
    headers = {"origin": origin or "http://localhost:3000"}
    try:
        with demo.client.websocket_connect(f"/ws/supervisor-call?ticket={ticket}", headers=headers):
            return False
    except WebSocketDisconnect as closed:
        return closed.code == POLICY_VIOLATION


def test_a_supervisor_ticket_works_only_once(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")

        assert _is_rejected(demo, ticket)


def test_a_made_up_ticket_is_rejected_with_1008(demo):
    assert _is_rejected(demo, "not-a-real-ticket")


def test_a_missing_ticket_is_rejected_with_1008(demo):
    assert _is_rejected(demo, "")


def test_a_demo_call_ticket_does_not_open_a_supervisor_socket(demo):
    from tests.support import request_ticket

    assert _is_rejected(demo, request_ticket(demo.client))


def test_a_supervisor_ticket_from_another_origin_is_rejected(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))

        assert _is_rejected(demo, ticket, origin="https://evil.example")


def test_a_ticket_is_bound_to_the_supervisor_it_was_issued_to(demo):
    priya = sign_in_supervisor(demo, PRIYA)
    meera = sign_in_supervisor(demo, MEERA)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priyas_ticket = accepted(demo, priya, escalation_id)
        priya.undo(escalation_id)
        meeras_ticket = accepted(demo, meera, escalation_id)

        assert _is_rejected(demo, priyas_ticket)
        with supervisor_socket(demo, meeras_ticket) as supervisor:
            assert supervisor.wait_for_message("connected")


def test_a_ticket_stops_working_once_the_takeover_was_undone(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)
        priya.undo(escalation_id)

        assert _is_rejected(demo, ticket)


# --- the call ends ---


def test_the_supervisor_ending_the_call_completes_it_and_resolves_the_escalation(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            response = priya.end_call(escalation_id)

            assert response.status_code == 200
            assert response.json()["escalation"]["status"] == "resolved"
            assert supervisor.wait_for_message("call_ended") == {
                "type": "call_ended",
                "cause": "supervisor_ended",
            }
            assert supervisor.read_until_closed() == 1000
    finished = the_call(demo)
    assert (finished.status, finished.ended_at is not None) == (CallStatus.COMPLETED, True)
    assert status_of(demo, escalation_id) is EscalationStatus.RESOLVED


def test_ending_the_call_frees_the_supervisor(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.end_call(escalation_id)

        assert demo.client.app.state.presence.has_free_supervisor() is True


def test_the_caller_hanging_up_tells_the_supervisor_and_resolves_the_escalation(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open():
        with demo_call(demo) as call:
            ask_for_a_person(call)
            escalation_id = waiting_escalation_id(demo)
            ticket = accepted(demo, priya, escalation_id)

            with supervisor_socket(demo, ticket) as supervisor:
                supervisor.wait_for_message("connected")
                call.ws.close()

                assert supervisor.wait_for_message("call_ended") == {
                    "type": "call_ended",
                    "cause": "caller_disconnected",
                }
                assert supervisor.read_until_closed() == 1000
        wait_for_call_to_end(demo)
    assert the_call(demo).status is CallStatus.COMPLETED
    assert status_of(demo, escalation_id) is EscalationStatus.RESOLVED
    assert takeover_audit(demo, "ended")[0].details["cause"] == "caller_disconnected"


def test_a_supervisor_socket_that_drops_ends_the_call(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open():
        with demo_call(demo) as call:
            ask_for_a_person(call)
            escalation_id = waiting_escalation_id(demo)
            ticket = accepted(demo, priya, escalation_id)
            with supervisor_socket(demo, ticket) as supervisor:
                supervisor.wait_for_message("connected")
                supervisor.drop()

                wait_for_status(demo, escalation_id, EscalationStatus.RESOLVED)
        wait_for_call_to_end(demo)
    assert the_call(demo).status is CallStatus.COMPLETED
    assert takeover_audit(demo, "ended")[0].details["cause"] == "supervisor_left"


def test_a_dropped_supervisor_socket_also_hangs_up_on_the_caller(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        ticket = accepted(demo, priya, waiting_escalation_id(demo))
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.drop()

            wait_for_call_to_end(demo)
            wait_for_server_to_hang_up(call)


def test_an_undone_takeover_that_drops_the_socket_does_not_end_the_call(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.undo(escalation_id)
        let_pipeline_settle()

        assert the_call(demo).ended_at is None
        assert status_of(demo, escalation_id) is EscalationStatus.WAITING


# --- consent refused ---


def test_accepting_a_consent_refused_call_asks_for_the_recording_reminder(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        refuse_recording(call)

        response = priya.accept(waiting_escalation_id(demo))

        assert response.json()["recordingReminder"] is True


def test_accepting_a_call_that_agreed_to_recording_needs_no_reminder(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)

        response = priya.accept(waiting_escalation_id(demo))

        assert response.json()["recordingReminder"] is False


def test_after_a_refusal_only_the_human_part_of_the_call_is_recorded(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        refuse_recording(call)
        escalation_id = waiting_escalation_id(demo)
        recorded_before = [(t.speaker, t.text) for t in turns_of(demo)]
        ticket = accepted(demo, priya, escalation_id)

        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            supervisor.say("This part of the call is recorded.")
            call.wait_for_transcript(len(call.transcript) + 1)
            call.say("fine, thank you")
            call.wait_for_transcript(len(call.transcript) + 1)
            priya.end_call(escalation_id)

        wait_for_call_to_end(demo)
    stored = [(t.speaker, t.text) for t in turns_of(demo)]
    assert stored[: len(recorded_before)] == recorded_before
    assert stored[len(recorded_before) :] == [
        (Speaker.SUPERVISOR, "This part of the call is recorded."),
        (Speaker.CUSTOMER, "fine, thank you"),
    ]


def test_undo_after_a_refusal_closes_recording_again(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        refuse_recording(call)
        escalation_id = waiting_escalation_id(demo)
        recorded_before = len(turns_of(demo))
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.undo(escalation_id)
        wait_until(lambda: lines.STILL_CONNECTING in demo.services.tts.spoken_texts, "hold line")
        let_pipeline_settle()

        assert len(turns_of(demo)) == recorded_before


def test_a_refusal_call_ends_completed_after_a_takeover_and_consent_stays_refused(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        refuse_recording(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.end_call(escalation_id)

        wait_for_call_to_end(demo)
    finished = the_call(demo)
    assert (finished.status, finished.consent) == (CallStatus.COMPLETED, ConsentRecord.REFUSED)


def test_a_refusal_call_nobody_takes_over_stays_consent_refused(demo):
    with demo_call(demo) as call:
        refuse_recording(call)
        wait_until(lambda: the_escalation(demo) is not None, "the escalation")
        wait_for_call_to_end(demo)

    assert the_call(demo).status is CallStatus.CONSENT_REFUSED


# --- audit trail and live updates ---


def test_a_takeover_is_audited_with_the_supervisor_escalation_and_ist_time(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        accepted(demo, priya, escalation_id)

    [row] = takeover_audit(demo, "started")
    assert row.call_id == the_call(demo).id
    assert row.details == {
        "escalation_id": escalation_id,
        "supervisor_id": str(priya.user_id),
        "supervisor_name": "Priya Nair",
    }
    assert row.occurred_at_ist == "2026-03-02T15:30:00+05:30"


def test_ending_a_takeover_is_audited_with_its_cause(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.end_call(escalation_id)

    [row] = takeover_audit(demo, "ended")
    assert row.details["cause"] == "supervisor_ended"
    assert row.details["escalation_id"] == escalation_id


def test_the_inbox_is_told_about_accept_undo_and_end(demo, published):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        accepted(demo, priya, escalation_id)
        priya.undo(escalation_id)
        ticket = accepted(demo, priya, escalation_id)
        with supervisor_socket(demo, ticket) as supervisor:
            supervisor.wait_for_message("connected")
            priya.end_call(escalation_id)

    updates = [
        (e["status"], e.get("takenOverBy"), e.get("cause"))
        for e in published
        if e["type"] == "escalation.updated" and e["escalationId"] == escalation_id
    ]
    assert updates == [
        ("taken_over", "Priya Nair", None),
        ("waiting", None, None),
        ("taken_over", "Priya Nair", None),
        ("resolved", "Priya Nair", "supervisor_ended"),
    ]
