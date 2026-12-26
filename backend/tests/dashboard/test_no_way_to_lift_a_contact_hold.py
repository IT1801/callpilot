"""A borrower on a Do not call hold stays on it: the API offers nothing that lifts or edits one."""

import pytest

LIFTING_WORDS = ("hold", "lift", "unblock", "release", "do-not-call", "dnc", "opt-in", "resume")

ROUTES_THAT_CHANGE_DATA = {
    ("POST", "/api/auth/sign-in"),
    ("POST", "/api/auth/sign-out"),
    ("POST", "/api/campaigns"),
    ("POST", "/api/campaigns/preview"),
    ("POST", "/api/campaigns/{campaign_id}/run"),
    ("POST", "/api/campaigns/{campaign_id}/stop"),
    ("POST", "/api/demo/tickets"),
    ("POST", "/api/escalations/{escalation_id}/accept"),
    ("POST", "/api/escalations/{escalation_id}/end-call"),
    ("POST", "/api/escalations/{escalation_id}/undo"),
    ("POST", "/api/softphone/decline"),
}


@pytest.fixture
def paths(demo_app) -> dict[str, dict]:
    return demo_app.client.app.openapi()["paths"]


def test_no_route_is_named_for_lifting_or_editing_a_hold(paths):
    offending = [p for p in paths if any(word in p.lower() for word in LIFTING_WORDS)]

    assert offending == []


def test_the_only_routes_that_change_anything_are_the_known_ones(paths):
    changing = {
        (method.upper(), path)
        for path, operations in paths.items()
        for method in operations
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    }

    assert changing == ROUTES_THAT_CHANGE_DATA


def test_no_campaign_or_escalation_route_deletes_or_edits_anything(paths):
    methods = {
        method.upper()
        for path, operations in paths.items()
        if path.startswith(("/api/campaigns", "/api/escalations"))
        for method in operations
    }

    assert methods <= {"GET", "POST"}


def test_the_borrower_rows_expose_no_hold_toggle(demo_app):
    schema = demo_app.client.app.openapi()["components"]["schemas"]["BorrowerRowOut"]

    assert not any(
        word in name.lower() for name in schema["properties"] for word in ("hold", "lift")
    )
