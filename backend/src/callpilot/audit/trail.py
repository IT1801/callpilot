from loguru import logger
from sqlalchemy import Engine
from sqlmodel import JSON, Column, Field, Session, SQLModel, select

from callpilot.clock import Clock, to_ist_iso

LOGGABLE_DETAILS = ("decision", "result", "cause", "reason", "reference", "ends_verification")
WARNING_EVENTS = (("card_block.failed", None), ("passcode.outcome", "wrong"))


class AuditEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)
    call_id: str | None = Field(default=None, index=True)
    occurred_at_ist: str
    details: dict = Field(default_factory=dict, sa_column=Column(JSON))


class AuditTrail:
    def __init__(self, engine: Engine, clock: Clock):
        self._engine = engine
        self._clock = clock

    def record(self, kind: str, call_id: str | None = None, **details: str) -> None:
        event = AuditEvent(
            kind=kind,
            call_id=call_id,
            occurred_at_ist=to_ist_iso(self._clock()),
            details=details,
        )
        with Session(self._engine) as session:
            session.add(event)
            session.commit()
        _log_lifecycle_event(kind, call_id, details)

    def events_for_call(self, call_id: str) -> list[AuditEvent]:
        with Session(self._engine) as session:
            statement = (
                select(AuditEvent).where(AuditEvent.call_id == call_id).order_by(AuditEvent.id)
            )
            return list(session.exec(statement))


def _log_lifecycle_event(kind: str, call_id: str | None, details: dict[str, str]) -> None:
    outcomes = " ".join(f"{key}={details[key]}" for key in LOGGABLE_DETAILS if key in details)
    level = "WARNING" if _is_worth_alerting_on(kind, details) else "INFO"
    logger.log(level, f"event={kind} call_id={call_id} {outcomes}".rstrip())


def _is_worth_alerting_on(kind: str, details: dict[str, str]) -> bool:
    return any(
        kind == warned_kind and warned_result in (None, details.get("result"))
        for warned_kind, warned_result in WARNING_EVENTS
    )
