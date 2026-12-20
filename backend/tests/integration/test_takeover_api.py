"""Accept, undo and end-call over HTTP: status codes, refusal bodies and who sees what."""

import threading
from datetime import timedelta

import pytest

from callpilot.voice.fake_brain import FakeToolCall
from tests.support import CallSocket, demo_call, let_pipeline_settle, wait_until
from tests.takeover_support import (
    MEERA,
    PRIYA,
    all_escalation_ids,
    sign_in_supervisor,
    supervisor_socket,
    the_call,
    the_escalation,
)

ACTIONS = ("accept", "undo", "end-call")


@pytest.fixture
def demo(make_shared_loop_app):
    return make_shared_loop_app(llm_replies=[FakeToolCall("request_human")])


def ask_for_a_person(call: CallSocket) -> None:
    call.say("yes")
    call.wait_for_transcript(3)
    call.say("a person please")
    call.wait_for_transcript(5)


def waiting_escalation_id(demo) -> str:
    wait_until(lambda: the_escalation(demo) is not None, "the escalation to be created")
    return the_escalation(demo).id


def inbox_ids(demo, supervisor) -> list[str]:
    response = demo.client.get("/api/escalations", headers=supervisor.headers)
    return [card["id"] for card in response.json()]


# --- who may call these ---


@pytest.mark.parametrize("action", ACTIONS)
def test_takeover_actions_need_a_signed_in_supervisor(demo, action):
    demo.client.cookies.clear()

    response = demo.client.post(f"/api/escalations/anything/{action}")

    assert response.status_code == 401


@pytest.mark.parametrize("action", ACTIONS)
def test_takeover_actions_on_an_unknown_escalation_return_404(demo, action):
    priya = sign_in_supervisor(demo)

    response = demo.client.post(f"/api/escalations/nope/{action}", headers=priya.headers)

    assert response.status_code == 404


# --- accept ---


def test_accepting_returns_the_taken_over_escalation_a_ticket_and_the_undo_window(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)

        response = priya.accept(escalation_id)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"escalation", "audioTicket", "undoSeconds", "recordingReminder"}
    assert body["undoSeconds"] == 8
    assert body["audioTicket"]
    assert body["escalation"]["id"] == escalation_id
    assert body["escalation"]["status"] == "taken_over"
    assert body["escalation"]["takenOverBy"] == "Priya Nair"
    assert body["escalation"]["takenOverById"] == priya.user_id
    assert body["escalation"]["handoverSummary"]["aiSummary"]


def test_a_taken_over_escalation_leaves_the_inbox_and_undo_puts_it_back(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        assert inbox_ids(demo, priya) == [escalation_id]

        priya.accept(escalation_id)
        assert inbox_ids(demo, priya) == []

        priya.undo(escalation_id)
        assert inbox_ids(demo, priya) == [escalation_id]


def test_a_second_supervisor_gets_409_already_taken_over_naming_the_first(demo):
    priya = sign_in_supervisor(demo, PRIYA)
    meera = sign_in_supervisor(demo, MEERA)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)

        response = meera.accept(escalation_id)

    assert response.status_code == 409
    assert response.json() == {
        "code": "already_taken_over",
        "message": "Already taken over by Priya Nair",
        "takenOverBy": "Priya Nair",
    }


def test_two_supervisors_accepting_at_the_same_moment_get_one_200_and_one_409(demo):
    priya = sign_in_supervisor(demo, PRIYA)
    meera = sign_in_supervisor(demo, MEERA)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        start_together = threading.Barrier(2)
        responses: dict[str, object] = {}

        def accept(supervisor) -> None:
            start_together.wait()
            responses[supervisor.name] = supervisor.accept(escalation_id)

        threads = [threading.Thread(target=accept, args=(s,)) for s in (priya, meera)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    by_status = {r.status_code: (name, r) for name, r in responses.items()}
    assert sorted(by_status) == [200, 409]
    winner = by_status[200][0]
    assert by_status[409][1].json()["takenOverBy"] == winner
    assert the_escalation(demo).taken_over_by_name == winner


def test_a_supervisor_in_a_takeover_cannot_accept_another_escalation(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as first_call, demo_call(demo) as second_call:
        ask_for_a_person(first_call)
        ask_for_a_person(second_call)
        wait_until(lambda: len(all_escalation_ids(demo)) == 2, "both escalations")
        first_id, second_id = all_escalation_ids(demo)
        assert priya.accept(first_id).status_code == 200

        response = priya.accept(second_id)

    assert response.status_code == 409
    assert response.json() == {
        "code": "supervisor_in_takeover",
        "message": "You are already in a takeover. End that call before accepting another.",
        "takenOverBy": None,
    }


def test_a_refused_second_accept_leaves_the_second_escalation_waiting(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as first_call, demo_call(demo) as second_call:
        ask_for_a_person(first_call)
        ask_for_a_person(second_call)
        wait_until(lambda: len(all_escalation_ids(demo)) == 2, "both escalations")
        first_id, second_id = all_escalation_ids(demo)
        priya.accept(first_id)

        priya.accept(second_id)

        assert inbox_ids(demo, priya) == [second_id]


def test_a_supervisor_can_accept_another_escalation_once_the_first_call_has_ended(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as first_call, demo_call(demo) as second_call:
        ask_for_a_person(first_call)
        ask_for_a_person(second_call)
        wait_until(lambda: len(all_escalation_ids(demo)) == 2, "both escalations")
        first_id, second_id = all_escalation_ids(demo)
        priya.accept(first_id)
        assert priya.end_call(first_id).status_code == 200

        assert priya.accept(second_id).status_code == 200


def test_a_callback_needed_escalation_returns_409_caller_has_left_the_call(demo):
    priya = sign_in_supervisor(demo)
    with demo_call(demo) as call:  # nobody is free, so the agent promises a callback
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        wait_until(lambda: the_call(demo).ended_at is not None, "the call to end")

    response = priya.accept(escalation_id)

    assert response.status_code == 409
    assert response.json() == {
        "code": "caller_left",
        "message": "Caller has left the call",
        "takenOverBy": None,
    }


def test_a_refused_accept_on_a_callback_needed_escalation_changes_nothing(demo):
    priya = sign_in_supervisor(demo)
    with demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        wait_until(lambda: the_call(demo).ended_at is not None, "the call to end")

    priya.accept(escalation_id)

    assert the_escalation(demo).status.value == "callback_needed"
    assert the_escalation(demo).taken_over_by_id is None


def test_a_caller_who_hung_up_after_an_accept_returns_409_caller_left(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open():
        with demo_call(demo) as call:
            ask_for_a_person(call)
            escalation_id = waiting_escalation_id(demo)
        wait_until(lambda: the_call(demo).ended_at is not None, "the call to end")

        response = priya.accept(escalation_id)

    assert response.status_code == 409
    assert response.json()["code"] == "caller_left"


# --- undo ---


def test_undo_returns_the_escalation_to_waiting_with_no_supervisor(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)

        response = priya.undo(escalation_id)

    assert response.status_code == 200
    escalation = response.json()["escalation"]
    assert (escalation["status"], escalation["takenOverBy"], escalation["takenOverById"]) == (
        "waiting",
        None,
        None,
    )


def test_undo_works_exactly_eight_seconds_after_accepting(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)
        demo.clock.advance(seconds=8)

        assert priya.undo(escalation_id).status_code == 200


def test_undo_is_refused_with_409_once_the_eight_seconds_have_passed(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        ticket = priya.accept(escalation_id).json()["audioTicket"]
        demo.clock.advance(seconds=8)
        demo.clock.now += timedelta(milliseconds=1)

        response = priya.undo(escalation_id)

        assert response.status_code == 409
        assert response.json() == {
            "code": "undo_window_closed",
            "message": "The undo window has closed.",
            "takenOverBy": None,
        }
        with supervisor_socket(demo, ticket) as supervisor:
            assert supervisor.wait_for_message("connected")
        assert the_escalation(demo).status.value == "taken_over"


def test_a_supervisor_cannot_undo_a_takeover_that_belongs_to_another(demo):
    priya = sign_in_supervisor(demo, PRIYA)
    meera = sign_in_supervisor(demo, MEERA)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)

        response = meera.undo(escalation_id)

        assert response.status_code == 409
        assert response.json() == {
            "code": "not_your_takeover",
            "message": "This takeover belongs to another supervisor.",
            "takenOverBy": None,
        }
        assert the_escalation(demo).taken_over_by_name == "Priya Nair"


def test_undoing_twice_the_second_time_is_not_your_takeover(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)
        priya.undo(escalation_id)

        response = priya.undo(escalation_id)

        assert response.status_code == 409
        assert response.json()["code"] == "not_your_takeover"


def test_undoing_an_escalation_nobody_took_is_not_your_takeover(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)

        response = priya.undo(waiting_escalation_id(demo))

        assert response.status_code == 409
        assert response.json()["code"] == "not_your_takeover"


def test_undo_after_the_caller_has_gone_returns_409_caller_left(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open():
        with demo_call(demo) as call:
            ask_for_a_person(call)
            escalation_id = waiting_escalation_id(demo)
            priya.accept(escalation_id)
        wait_until(lambda: the_call(demo).ended_at is not None, "the call to end")

        response = priya.undo(escalation_id)

    assert response.status_code == 409
    assert response.json()["code"] == "caller_left"


# --- end call ---


def test_ending_the_call_returns_the_resolved_escalation(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)

        response = priya.end_call(escalation_id)

    assert response.status_code == 200
    assert response.json()["escalation"]["status"] == "resolved"
    assert the_call(demo).ended_at is not None


def test_a_resolved_escalation_is_not_in_the_inbox(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)
        priya.end_call(escalation_id)

        assert inbox_ids(demo, priya) == []


def test_another_supervisor_cannot_end_the_call(demo):
    priya = sign_in_supervisor(demo, PRIYA)
    meera = sign_in_supervisor(demo, MEERA)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)
        escalation_id = waiting_escalation_id(demo)
        priya.accept(escalation_id)

        response = meera.end_call(escalation_id)

        assert response.status_code == 409
        assert response.json() == {
            "code": "not_your_takeover",
            "message": "This takeover belongs to another supervisor.",
            "takenOverBy": None,
        }
        let_pipeline_settle()
        assert the_call(demo).ended_at is None


def test_ending_a_call_nobody_took_over_is_not_your_takeover(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open(), demo_call(demo) as call:
        ask_for_a_person(call)

        response = priya.end_call(waiting_escalation_id(demo))

        assert response.status_code == 409
        assert response.json()["code"] == "not_your_takeover"
        let_pipeline_settle()
        assert the_call(demo).ended_at is None


def test_ending_the_call_after_the_caller_left_returns_409_caller_left(demo):
    priya = sign_in_supervisor(demo)
    with priya.dashboard_open():
        with demo_call(demo) as call:
            ask_for_a_person(call)
            escalation_id = waiting_escalation_id(demo)
            priya.accept(escalation_id)
        wait_until(lambda: the_call(demo).ended_at is not None, "the call to end")

        response = priya.end_call(escalation_id)

    assert response.status_code == 409
    assert response.json()["code"] == "caller_left"
