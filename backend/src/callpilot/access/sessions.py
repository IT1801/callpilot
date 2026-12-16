import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import Engine
from sqlmodel import Field, Session, SQLModel

from callpilot.clock import Clock, as_utc


class SignInSession(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    expires_at: datetime


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class SessionStore:
    def __init__(self, engine: Engine, clock: Clock, ttl_hours: int):
        self._engine = engine
        self._clock = clock
        self._ttl = timedelta(hours=ttl_hours)

    @property
    def ttl_seconds(self) -> int:
        return int(self._ttl.total_seconds())

    def open(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = as_utc(self._clock()) + self._ttl
        with Session(self._engine) as session:
            session.add(
                SignInSession(token_hash=_digest(token), user_id=user_id, expires_at=expires_at)
            )
            session.commit()
        return token

    def resolve_user_id(self, token: str | None) -> int | None:
        if not token:
            return None
        with Session(self._engine) as session:
            record = session.get(SignInSession, _digest(token))
            if record is None or as_utc(record.expires_at) <= as_utc(self._clock()):
                return None
            return record.user_id

    def close(self, token: str | None) -> None:
        if not token:
            return
        with Session(self._engine) as session:
            record = session.get(SignInSession, _digest(token))
            if record is not None:
                session.delete(record)
                session.commit()
