from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

SessionCheck = Callable[[str], bool]


@dataclass(eq=False)
class _OpenDashboard:
    user_id: int
    session_token: str


class SupervisorPresence:
    """A supervisor is free when signed in, with the dashboard open, and not in a takeover."""

    def __init__(self, is_session_active: SessionCheck):
        self._is_session_active = is_session_active
        self._open_dashboards: list[_OpenDashboard] = []
        self._users_in_takeover: set[int] = set()

    @contextmanager
    def dashboard_open(self, user_id: int, session_token: str) -> Iterator[None]:
        dashboard = _OpenDashboard(user_id, session_token)
        self._open_dashboards.append(dashboard)
        try:
            yield
        finally:
            self._open_dashboards.remove(dashboard)

    def start_takeover(self, user_id: int) -> None:
        self._users_in_takeover.add(user_id)

    def end_takeover(self, user_id: int) -> None:
        self._users_in_takeover.discard(user_id)

    def is_in_takeover(self, user_id: int) -> bool:
        return user_id in self._users_in_takeover

    def has_free_supervisor(self) -> bool:
        return any(self._is_free(dashboard) for dashboard in self._open_dashboards)

    def _is_free(self, dashboard: _OpenDashboard) -> bool:
        return dashboard.user_id not in self._users_in_takeover and self._is_session_active(
            dashboard.session_token
        )
