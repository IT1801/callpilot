from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Engine

from callpilot.verification.check import VerificationResult


def _ignore_heard_values(date_of_birth: date | None, last_four: str | None) -> None:
    return None


@dataclass(frozen=True)
class ToolEnvironment:
    engine: Engine
    record_verification: Callable[[VerificationResult], None]
    mask_heard_values: Callable[[date | None, str | None], None] = _ignore_heard_values


@dataclass(frozen=True)
class ToolOutcome:
    result: dict
    say: str | None = None

    @classmethod
    def spoken(cls, status: str, line: str) -> "ToolOutcome":
        return cls({"status": status, "agent_said": line}, say=line)
