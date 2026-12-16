from dataclasses import asdict, dataclass

from callpilot.escalation.models import EscalationReason


@dataclass(frozen=True)
class HandoverTurn:
    speaker: str
    text: str


@dataclass(frozen=True)
class VerificationTimelineEntry:
    check: str
    result: str
    at_ist: str


@dataclass(frozen=True)
class HandoverContext:
    """Everything the supervisor is told about a call. The conversation fills it, already masked."""

    reason: EscalationReason
    tier: str
    last_turns: tuple[HandoverTurn, ...]
    verification_timeline: tuple[VerificationTimelineEntry, ...]
    agent_actions: tuple[str, ...]


@dataclass(frozen=True)
class HandoverNarrative:
    reason_text: str
    ai_summary: str
    suggested_next_step: str


def stored_handover(context: HandoverContext) -> dict:
    return {
        "verification_timeline": [asdict(entry) for entry in context.verification_timeline],
        "agent_actions": list(context.agent_actions),
        "last_turns": [asdict(turn) for turn in context.last_turns],
    }
