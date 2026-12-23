import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256

from sqlalchemy import Engine, func, update
from sqlmodel import Session, select

from callpilot.banking import accounts
from callpilot.clock import Clock, as_utc
from callpilot.messaging.sender import SendText
from callpilot.verification.models import PasscodeRecord, PasscodeStatus

PASSCODE_DIGITS = 6
PASSCODE_VALIDITY = timedelta(minutes=5)
MAX_SENDS_PER_CALL = 2
PASSCODE_TEXT = (
    "Nova Bank: {code} is your one-time passcode. It is valid for 5 minutes. "
    "Never share it with anyone."
)


class PasscodeLimitReached(Exception):
    """The call has already had its two codes."""


class PasscodeOutcome(StrEnum):
    PASSED = "passed"
    WRONG = "wrong"
    EXPIRED = "expired"
    NO_CODE = "no_code"


@dataclass(frozen=True)
class IssuedPasscode:
    send_number: int
    expires_at: datetime


def random_code() -> str:
    return f"{secrets.randbelow(10**PASSCODE_DIGITS):0{PASSCODE_DIGITS}d}"


class PasscodeService:
    """Sends and checks one-time passcodes. The code itself is never stored."""

    def __init__(
        self,
        engine: Engine,
        clock: Clock,
        send_text: SendText,
        key: bytes | None = None,
        new_code: Callable[[], str] = random_code,
    ):
        self._engine = engine
        self._clock = clock
        self._send_text = send_text
        self._key = key or secrets.token_bytes(32)
        self._new_code = new_code

    def issue(self, call_id: str, customer_id: str) -> IssuedPasscode:
        """Sends a code, cancelling any code still waiting, in one transaction."""
        code = self._new_code()
        with Session(self._engine) as db:
            record = self._replace_pending_code(db, call_id, customer_id, code)
            issued = IssuedPasscode(record.send_number, record.expires_at)
            phone = accounts.find_customer(db, customer_id).phone
            db.commit()
        self._send_text(customer_id, phone, PASSCODE_TEXT.format(code=code))
        return issued

    def resend(self, call_id: str, customer_id: str) -> IssuedPasscode | None:
        """A new code that replaces the old one; None when the call has used all its sends."""
        if not self.has_resend_left(call_id):
            return None
        return self.issue(call_id, customer_id)

    def has_resend_left(self, call_id: str) -> bool:
        with Session(self._engine) as db:
            return _count_sent(db, call_id) < MAX_SENDS_PER_CALL

    def verify(self, call_id: str, entered: str) -> PasscodeOutcome:
        with Session(self._engine) as db:
            record = _latest(db, call_id)
            if record is None:
                return PasscodeOutcome.NO_CODE
            if record.status is PasscodeStatus.EXPIRED:
                return PasscodeOutcome.EXPIRED
            if record.status is not PasscodeStatus.PENDING:
                return PasscodeOutcome.NO_CODE
            if as_utc(self._clock()) >= as_utc(record.expires_at):
                _set_status(db, record.id, PasscodeStatus.EXPIRED)
                return PasscodeOutcome.EXPIRED
            entered_mac = self._mac(call_id, record.send_number, entered)
            matches = hmac.compare_digest(record.code_mac, entered_mac)
            target = PasscodeStatus.PASSED if matches else PasscodeStatus.WRONG
            if not _set_status(db, record.id, target):
                return PasscodeOutcome.NO_CODE
            return PasscodeOutcome.PASSED if matches else PasscodeOutcome.WRONG

    def expire_if_due(self, call_id: str) -> bool:
        """True when a pending code had run out and was marked expired just now."""
        with Session(self._engine) as db:
            record = _latest(db, call_id)
            if record is None or as_utc(self._clock()) < as_utc(record.expires_at):
                return False
            return _set_status(db, record.id, PasscodeStatus.EXPIRED)

    def _replace_pending_code(
        self, db: Session, call_id: str, customer_id: str, code: str
    ) -> PasscodeRecord:
        send_number = _count_sent(db, call_id) + 1
        if send_number > MAX_SENDS_PER_CALL:
            raise PasscodeLimitReached(call_id)
        now = as_utc(self._clock())
        _cancel_pending(db, call_id)
        record = PasscodeRecord(
            call_id=call_id,
            customer_id=customer_id,
            send_number=send_number,
            code_mac=self._mac(call_id, send_number, code),
            sent_at=now,
            expires_at=now + PASSCODE_VALIDITY,
        )
        db.add(record)
        return record

    def _mac(self, call_id: str, send_number: int, code: str) -> str:
        message = f"{call_id}:{send_number}:{code}".encode()
        return hmac.new(self._key, message, sha256).hexdigest()


def _count_sent(db: Session, call_id: str) -> int:
    statement = (
        select(func.count()).select_from(PasscodeRecord).where(PasscodeRecord.call_id == call_id)
    )
    return db.exec(statement).one()


def _cancel_pending(db: Session, call_id: str) -> None:
    db.exec(
        update(PasscodeRecord)
        .where(PasscodeRecord.call_id == call_id, PasscodeRecord.status == PasscodeStatus.PENDING)
        .values(status=PasscodeStatus.CANCELLED)
    )


def _latest(db: Session, call_id: str) -> PasscodeRecord | None:
    statement = (
        select(PasscodeRecord)
        .where(PasscodeRecord.call_id == call_id)
        .order_by(PasscodeRecord.id.desc())
    )
    return db.exec(statement).first()


def _set_status(db: Session, record_id: int, status: PasscodeStatus) -> bool:
    changed = db.exec(
        update(PasscodeRecord)
        .where(PasscodeRecord.id == record_id, PasscodeRecord.status == PasscodeStatus.PENDING)
        .values(status=status)
    ).rowcount
    db.commit()
    return bool(changed)
