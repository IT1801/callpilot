from starlette.requests import Request

from callpilot.access.routes import SESSION_COOKIE
from callpilot.dashboard.events import EventHub
from callpilot.dashboard.routes import build_dashboard_router
from callpilot.escalation.presence import SupervisorPresence

ACTIVE_SESSION = "active-token"


class Sessions:
    """Stands in for the sign-in session store: tokens in `active` are signed in."""

    def __init__(self, *active: str):
        self.active = set(active)

    def is_active(self, token: str) -> bool:
        return token in self.active


def presence_with(*active_tokens: str) -> tuple[SupervisorPresence, Sessions]:
    sessions = Sessions(*active_tokens)
    return SupervisorPresence(sessions.is_active), sessions


# --- the presence rule: signed in, dashboard open, not in a takeover ---


def test_nobody_is_free_before_any_dashboard_is_open():
    presence, _ = presence_with(ACTIVE_SESSION)

    assert presence.has_free_supervisor() is False


def test_a_signed_in_supervisor_with_the_dashboard_open_is_free():
    presence, _ = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        assert presence.has_free_supervisor() is True


def test_closing_the_dashboard_makes_the_supervisor_unavailable():
    presence, _ = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        pass

    assert presence.has_free_supervisor() is False


def test_signing_out_makes_a_supervisor_with_an_open_dashboard_unavailable():
    presence, sessions = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        sessions.active.clear()

        assert presence.has_free_supervisor() is False


def test_a_supervisor_in_a_takeover_is_not_free():
    presence, _ = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        presence.start_takeover(1)

        assert presence.has_free_supervisor() is False


def test_a_supervisor_is_free_again_once_the_takeover_ends():
    presence, _ = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        presence.start_takeover(1)
        presence.end_takeover(1)

        assert presence.has_free_supervisor() is True


def test_another_supervisor_with_an_open_dashboard_keeps_the_team_free_during_a_takeover():
    presence, _ = presence_with("token-a", "token-b")

    with presence.dashboard_open(1, "token-a"), presence.dashboard_open(2, "token-b"):
        presence.start_takeover(1)

        assert presence.has_free_supervisor() is True


def test_one_of_two_dashboard_tabs_closing_leaves_the_supervisor_free():
    presence, _ = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        with presence.dashboard_open(1, ACTIVE_SESSION):
            pass

        assert presence.has_free_supervisor() is True


def test_ending_a_takeover_that_never_started_changes_nothing():
    presence, _ = presence_with(ACTIVE_SESSION)

    with presence.dashboard_open(1, ACTIVE_SESSION):
        presence.end_takeover(1)

        assert presence.has_free_supervisor() is True


# --- the open event stream is what marks the dashboard open ---


def events_endpoint(presence: SupervisorPresence):
    router = build_dashboard_router(
        engine=None,  # type: ignore[arg-type]
        hub=EventHub(),
        require_user=lambda: None,  # type: ignore[arg-type]
        presence=presence,
    )
    return next(route.endpoint for route in router.routes if route.path == "/api/events")


def request_with_session_cookie(token: str) -> Request:
    header = f"{SESSION_COOKIE}={token}".encode()
    return Request({"type": "http", "headers": [(b"cookie", header)]})


class SignedInUser:
    id = 7


async def test_an_open_event_stream_marks_the_supervisor_free_and_closing_it_drops_them():
    presence, _ = presence_with(ACTIVE_SESSION)
    endpoint = events_endpoint(presence)
    response = await endpoint(request_with_session_cookie(ACTIVE_SESSION), SignedInUser())

    stream = response.body_iterator
    await anext(stream)
    assert presence.has_free_supervisor() is True

    await stream.aclose()
    assert presence.has_free_supervisor() is False


async def test_an_event_stream_opened_by_a_signed_out_session_does_not_make_anyone_free():
    presence, _ = presence_with()
    endpoint = events_endpoint(presence)
    response = await endpoint(request_with_session_cookie("stale-token"), SignedInUser())

    stream = response.body_iterator
    await anext(stream)

    assert presence.has_free_supervisor() is False
    await stream.aclose()
