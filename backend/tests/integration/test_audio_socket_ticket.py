import pytest
from starlette.websockets import WebSocketDisconnect

from callpilot.access.tickets import DEFAULT_TICKET_TTL_SECONDS
from callpilot.consent.script import CONSENT_WORDING
from tests.support import DEFAULT_ORIGIN, CallSocket, request_ticket

POLICY_VIOLATION = 1008


def connect(demo_app, ticket: str | None, origin: str | None = DEFAULT_ORIGIN):
    url = "/ws/demo-call" if ticket is None else f"/ws/demo-call?ticket={ticket}"
    headers = {"origin": origin} if origin else {}
    return demo_app.client.websocket_connect(url, headers=headers)


def rejection_code(demo_app, ticket: str | None, origin: str | None = DEFAULT_ORIGIN) -> int:
    with pytest.raises(WebSocketDisconnect) as rejected, connect(demo_app, ticket, origin):
        pass
    return rejected.value.code


def call_count(demo_app) -> int:
    demo_app.sign_in()
    return len(demo_app.client.get("/api/calls").json())


def test_valid_ticket_opens_a_call_that_starts_with_the_consent_wording(demo_app):
    with connect(demo_app, request_ticket(demo_app.client)) as ws:
        call = CallSocket(ws)

        assert call.wait_for_transcript(1)[0]["text"] == CONSENT_WORDING


def test_ticket_cannot_be_used_twice(demo_app):
    ticket = request_ticket(demo_app.client)
    with connect(demo_app, ticket) as ws:
        CallSocket(ws).wait_for_transcript(1)

    assert rejection_code(demo_app, ticket) == POLICY_VIOLATION


def test_ticket_is_rejected_after_thirty_seconds(demo_app):
    ticket = request_ticket(demo_app.client)
    demo_app.clock.advance(seconds=DEFAULT_TICKET_TTL_SECONDS)

    assert rejection_code(demo_app, ticket) == POLICY_VIOLATION


def test_ticket_still_works_just_before_it_expires(demo_app):
    ticket = request_ticket(demo_app.client)
    demo_app.clock.advance(seconds=DEFAULT_TICKET_TTL_SECONDS - 1)

    with connect(demo_app, ticket) as ws:
        assert CallSocket(ws).wait_for_transcript(1)


def test_made_up_ticket_is_rejected(demo_app):
    assert rejection_code(demo_app, "not-a-real-ticket") == POLICY_VIOLATION


def test_missing_ticket_is_rejected(demo_app):
    assert rejection_code(demo_app, None) == POLICY_VIOLATION


def test_ticket_from_a_page_on_another_origin_is_rejected(demo_app):
    ticket = request_ticket(demo_app.client)

    assert rejection_code(demo_app, ticket, origin="https://evil.example") == POLICY_VIOLATION


def test_origin_with_same_host_but_different_port_is_rejected(demo_app):
    ticket = request_ticket(demo_app.client)

    assert rejection_code(demo_app, ticket, origin="http://localhost:3001") == POLICY_VIOLATION


def test_origin_with_different_scheme_is_rejected(demo_app):
    ticket = request_ticket(demo_app.client)

    assert rejection_code(demo_app, ticket, origin="https://localhost:3000") == POLICY_VIOLATION


def test_rejected_connection_does_not_burn_the_ticket_or_open_a_call(demo_app):
    ticket = request_ticket(demo_app.client)
    rejection_code(demo_app, ticket, origin="https://evil.example")

    assert call_count(demo_app) == 0
    with connect(demo_app, ticket) as ws:
        assert CallSocket(ws).wait_for_transcript(1)


def test_rejected_tickets_open_no_call_record(demo_app):
    rejection_code(demo_app, "not-a-real-ticket")

    assert call_count(demo_app) == 0


def test_configured_extra_origin_is_accepted(make_demo_app):
    demo_app = make_demo_app(allowed_origins=("http://localhost:3100",))
    ticket = request_ticket(demo_app.client)

    with connect(demo_app, ticket, origin="http://localhost:3100") as ws:
        assert CallSocket(ws).wait_for_transcript(1)


def test_default_origin_is_rejected_when_configuration_replaces_it(make_demo_app):
    demo_app = make_demo_app(allowed_origins=("http://localhost:3100",))
    ticket = request_ticket(demo_app.client)

    assert rejection_code(demo_app, ticket, origin="http://localhost:3000") == POLICY_VIOLATION


def test_ticket_for_an_unknown_customer_is_not_issued(demo_app):
    response = demo_app.client.post("/api/demo/tickets", json={"customerId": "cust-nobody"})

    assert response.status_code == 404
    assert "ticket" not in response.json()
