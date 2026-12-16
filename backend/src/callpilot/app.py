import sys

from dotenv import load_dotenv
from fastapi import FastAPI
from loguru import logger

from callpilot.access.routes import Authenticator, build_access_router
from callpilot.access.sessions import SessionStore
from callpilot.access.tickets import TicketStore
from callpilot.access.users import UserDirectory, seed_supervisors
from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.clock import Clock, utc_now
from callpilot.config import Settings
from callpilot.conversation.handover_flow import HandoverServices
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.summary import build_narrator
from callpilot.dashboard.demo_routes import build_demo_router
from callpilot.dashboard.escalation_routes import build_escalation_router
from callpilot.dashboard.events import EventHub
from callpilot.dashboard.routes import build_dashboard_router
from callpilot.db import create_db_engine, create_tables
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.service import EscalationService
from callpilot.telephony.demo_call import build_demo_call_router
from callpilot.voice.services import build_services

PIPECAT_LOG_LEVEL = "INFO"


def configure_logging() -> None:
    logger.remove()
    logger.add(sys.stderr, level=PIPECAT_LOG_LEVEL)


def create_app(settings: Settings | None = None, clock: Clock = utc_now) -> FastAPI:
    load_dotenv()
    settings = settings or Settings.from_env()
    configure_logging()
    engine = create_db_engine(settings.database_url)
    create_tables(engine)
    seed_customers(engine)
    if settings.seed_password:
        seed_supervisors(engine, settings.seed_password)

    hub = EventHub()
    audit = AuditTrail(engine, clock)
    directory = UserDirectory(engine)
    sessions = SessionStore(engine, clock, settings.session_ttl_hours)
    tickets = TicketStore(clock)
    require_user = Authenticator(directory, sessions)
    presence = SupervisorPresence(lambda token: sessions.resolve_user_id(token) is not None)
    handover_services = HandoverServices(
        EscalationService(engine, audit, hub.publish),
        build_narrator(settings),
        presence.has_free_supervisor,
    )
    call_desk = CallDesk(engine, clock, audit, hub.publish, handover_services)

    app = FastAPI(title="CallPilot")
    app.state.presence = presence
    app.include_router(
        build_access_router(directory, sessions, require_user, settings.cookie_secure)
    )
    app.include_router(build_dashboard_router(engine, hub, require_user, presence))
    app.include_router(build_escalation_router(engine, clock, require_user))
    app.include_router(build_demo_router(engine, tickets, settings))
    app.include_router(
        build_demo_call_router(
            tickets.redeem,
            call_desk.open_call,
            lambda: build_services(settings),
            settings.allowed_origins,
        )
    )
    return app
