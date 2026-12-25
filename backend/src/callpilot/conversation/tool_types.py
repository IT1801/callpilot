from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Engine

from callpilot.banking.card_blocks import generate_reference
from callpilot.clock import Clock
from callpilot.conversation.card_block_records import CardBlockRecords
from callpilot.conversation.outbound import OutboundEnvironment
from callpilot.messaging.sender import SendText
from callpilot.verification.check import VerificationResult
from callpilot.verification.passcode import PasscodeService


def _ignore_heard_values(date_of_birth: date | None, last_four: str | None) -> None:
    return None


def _ignore_refusal(tool_name: str, state: str) -> None:
    return None


@dataclass(frozen=True)
class CardBlockEnvironment:
    passcodes: PasscodeService
    records: CardBlockRecords
    clock: Clock
    send_text: SendText
    new_reference: Callable[[], str] = generate_reference


@dataclass(frozen=True)
class ToolEnvironment:
    engine: Engine
    record_verification: Callable[[VerificationResult], None]
    mask_heard_values: Callable[[date | None, str | None], None] = _ignore_heard_values
    record_refusal: Callable[[str, str], None] = _ignore_refusal
    card_block: CardBlockEnvironment | None = None
    outbound: OutboundEnvironment | None = None


@dataclass(frozen=True)
class ToolOutcome:
    result: dict
    say: str | None = None
    action: dict | None = None
    ends_call: bool = False

    @classmethod
    def spoken(
        cls, status: str, line: str, action: dict | None = None, ends_call: bool = False
    ) -> "ToolOutcome":
        return cls(
            {"status": status, "agent_said": line}, say=line, action=action, ends_call=ends_call
        )
