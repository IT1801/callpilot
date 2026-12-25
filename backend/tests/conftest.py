from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from loguru import logger
from sqlalchemy import Engine

import callpilot.app as app_module
from callpilot.app import create_app
from callpilot.banking.seed import seed_customers
from callpilot.config import Settings
from callpilot.db import create_db_engine, create_tables
from callpilot.voice.fake_brain import FakeReply
from callpilot.voice.fakes import Brain, FakeLLMService, FakeTTSService
from callpilot.voice.services import CallServices
from tests.support import DEFAULT_ORIGIN, FakeClock, RecordingSTT

SUPERVISOR_EMAIL = "priya.nair@novabank.example"
SUPERVISOR_PASSWORD = "correct-horse-battery"


@dataclass
class DemoApp:
    client: TestClient
    settings: Settings
    clock: FakeClock
    engine: Engine
    calls_services: list[CallServices] = field(default_factory=list)
    softphones: list = field(default_factory=list)

    def close_softphones(self) -> None:
        for softphone in self.softphones:
            softphone.close()

    @property
    def services(self) -> CallServices:
        return self.calls_services[-1]

    @contextmanager
    def free_supervisor(self) -> Iterator[None]:
        """A signed-in supervisor with the dashboard open, so escalations are not sent to callback."""
        self.sign_in()
        user_id = self.client.get("/api/auth/me").json()["id"]
        session_token = self.client.cookies.get("callpilot_session")
        with self.client.app.state.presence.dashboard_open(user_id, session_token):
            yield

    def sign_in(self, email: str = SUPERVISOR_EMAIL, password: str = SUPERVISOR_PASSWORD) -> None:
        response = self.client.post(
            "/api/auth/sign-in", json={"email": email, "password": password}
        )
        assert response.status_code == 200, response.text


def build_settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "database_url": f"sqlite:///{tmp_path / 'callpilot-test.db'}",
        "provider_mode": "fake",
        "sarvam_api_key": None,
        "allowed_origins": (DEFAULT_ORIGIN,),
        "cookie_secure": False,
        "session_ttl_hours": 8,
        "seed_password": SUPERVISOR_PASSWORD,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    yield
    logger.remove()


@pytest.fixture
def make_demo_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Builds the real app (fake providers, injected clock); call after capture fixtures."""
    opened: list[TestClient] = []

    def make(
        llm_end_delay_seconds: float = 0.0,
        llm_replies: list[FakeReply] | None = None,
        llm_brain: Brain | None = None,
        **setting_overrides,
    ) -> DemoApp:
        settings = build_settings(tmp_path, **setting_overrides)
        clock = FakeClock()
        demo = DemoApp(
            client=None,  # type: ignore[arg-type]
            settings=settings,
            clock=clock,
            engine=create_db_engine(settings.database_url),
        )

        def recording_services(_settings: Settings) -> CallServices:
            services = CallServices(
                RecordingSTT(),
                FakeLLMService(
                    replies=llm_replies, end_delay_seconds=llm_end_delay_seconds, brain=llm_brain
                ),
                FakeTTSService(),
            )
            demo.calls_services.append(services)
            return services

        monkeypatch.setattr(app_module, "build_services", recording_services)
        demo.client = TestClient(create_app(settings, clock))
        opened.append(demo.client)
        return demo

    yield make
    for client in opened:
        client.close()


@pytest.fixture
def make_shared_loop_app(make_demo_app):
    """Like make_demo_app, but every socket and request shares one event loop (needed when two
    sockets talk to the same call)."""
    stack = ExitStack()

    def make(**kwargs) -> DemoApp:
        demo = make_demo_app(**kwargs)
        stack.enter_context(demo.client)
        stack.callback(demo.close_softphones)
        return demo

    yield make
    stack.close()


@pytest.fixture
def demo_app(make_demo_app) -> DemoApp:
    return make_demo_app()


@pytest.fixture
def seeded_engine(tmp_path: Path) -> Engine:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'bank.db'}")
    create_tables(engine)
    seed_customers(engine)
    return engine
