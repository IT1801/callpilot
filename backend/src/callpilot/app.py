import sys
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from loguru import logger

from callpilot.access.routes import Authenticator, build_access_router
from callpilot.access.sessions import SessionStore
from callpilot.access.throttle import SignInThrottle
from callpilot.access.tickets import TicketStore
from callpilot.access.users import UserDirectory, seed_supervisors
from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.clock import Clock, shifted, utc_now
from callpilot.collections.recovery import recover_after_restart
from callpilot.collections.run import RunEngine
from callpilot.config import Settings
from callpilot.conversation.handover_flow import HandoverServices
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.summary import build_narrator
from callpilot.conversation.takeover_flow import TakeoverServices
from callpilot.dashboard.campaign_routes import build_campaign_router
from callpilot.dashboard.card_security_routes import build_card_security_router
from callpilot.dashboard.demo_routes import build_demo_router
from callpilot.dashboard.dev_routes import build_dev_router
from callpilot.dashboard.escalation_routes import build_escalation_router
from callpilot.dashboard.events import EventHub
from callpilot.dashboard.routes import build_dashboard_router
from callpilot.dashboard.softphone_routes import build_softphone_router
from callpilot.dashboard.takeover_desk import TakeoverDesk
from callpilot.dashboard.takeover_routes import build_takeover_router
from callpilot.db import create_db_engine, create_tables
from callpilot.escalation.presence import SupervisorPresence
from callpilot.escalation.service import EscalationService
from callpilot.escalation.takeover import TakeoverService
from callpilot.log_privacy import redact_pipecat_content
from callpilot.messaging.outbox import DevOutbox
from callpilot.messaging.sender import OutboxTextSender
from callpilot.telephony.bridge import supervisor_line_subject
from callpilot.telephony.demo_call import build_demo_call_router
from callpilot.telephony.live_calls import LiveCalls
from callpilot.telephony.ringer import SoftphoneRinger
from callpilot.telephony.softphone_call import build_softphone_call_router
from callpilot.telephony.supervisor_call import build_supervisor_call_router
from callpilot.voice.services import build_services, build_supervisor_stt

PIPECAT_LOG_LEVEL = "INFO"
RING_TICKET_GRACE_SECONDS = 5


def configure_logging() -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        level=PIPECAT_LOG_LEVEL,
        filter=redact_pipecat_content,
        diagnose=False,
        backtrace=False,
    )


def create_app(settings: Settings | None = None, clock: Clock = utc_now) -> FastAPI:
    load_dotenv()
    settings = settings or Settings.from_env()
    if settings.demo_clock_offset_minutes is not None:
        clock = shifted(clock, settings.demo_clock_offset_minutes)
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
        EscalationService(engine, audit, hub.publish, clock),
        build_narrator(settings),
        presence.has_free_supervisor,
    )
    takeovers = TakeoverService(engine, audit, hub.publish)
    outbox = DevOutbox()
    call_desk = CallDesk(
        engine,
        clock,
        audit,
        hub.publish,
        handover_services,
        TakeoverServices(takeovers, presence),
        send_text=OutboxTextSender(outbox, clock),
    )
    live_calls = LiveCalls()
    ringer = SoftphoneRinger(
        TicketStore(clock, settings.ring_timeout_seconds + RING_TICKET_GRACE_SECONDS)
    )
    run_engine = RunEngine(
        engine,
        clock,
        audit,
        hub.publish,
        ringer,
        call_desk.open_outbound_call,
        settings.ring_timeout_seconds,
    )
    recover_after_restart(engine, audit, clock)
    supervisor_tickets = TicketStore(clock)
    takeover_desk = TakeoverDesk(
        takeovers,
        presence,
        live_calls,
        lambda call_id, user_id: supervisor_tickets.issue(
            supervisor_line_subject(call_id, user_id)
        ),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await run_engine.shutdown()

    app = FastAPI(title="CallPilot", lifespan=lifespan)
    app.state.ringer = ringer
    app.state.run_engine = run_engine
    app.state.presence = presence
    app.state.outbox = outbox
    app.include_router(
        build_access_router(
            directory,
            sessions,
            require_user,
            settings.cookie_secure,
            SignInThrottle(clock),
            audit.record,
        )
    )
    app.include_router(build_dashboard_router(engine, hub, require_user, presence))
    app.include_router(build_escalation_router(engine, clock, require_user))
    app.include_router(build_card_security_router(engine, require_user))
    app.include_router(build_takeover_router(takeover_desk, engine, clock, require_user))
    app.include_router(
        build_campaign_router(
            engine,
            clock,
            run_engine,
            require_user,
            settings.demo_clock_offset_minutes is not None,
        )
    )
    app.include_router(build_softphone_router(engine, ringer))
    app.include_router(build_demo_router(engine, tickets, settings))
    if settings.dev_outbox_enabled:
        app.include_router(build_dev_router(outbox))
    app.include_router(
        build_demo_call_router(
            tickets.redeem,
            call_desk.open_call,
            lambda: build_services(settings),
            settings.allowed_origins,
            live_calls,
            lambda: build_supervisor_stt(settings),
        )
    )
    app.include_router(
        build_softphone_call_router(
            ringer,
            lambda: build_services(settings),
            settings.allowed_origins,
            live_calls,
            lambda: build_supervisor_stt(settings),
        )
    )
    app.include_router(
        build_supervisor_call_router(
            supervisor_tickets.redeem, live_calls, settings.allowed_origins
        )
    )
    return app
