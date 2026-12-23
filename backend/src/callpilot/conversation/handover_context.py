from itertools import groupby

from sqlalchemy import Engine
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent, AuditTrail
from callpilot.conversation.masking import mask_verification_values_in
from callpilot.conversation.models import Call, ConsentRecord, Speaker, Turn
from callpilot.conversation.session import CallSession
from callpilot.escalation.handover import (
    CardBlockHandover,
    HandoverContext,
    HandoverTurn,
    VerificationTimelineEntry,
)
from callpilot.verification.policy import Action

LAST_TURN_COUNT = 6
VERIFICATION_CHECK_LABEL = "Date of birth and last 4 digits of account number"
PASSCODE_CHECK_LABEL = "One-time passcode"

CONSENT_ACTION_LABELS = {
    ConsentRecord.AGREED: "Asked for recording consent: the caller agreed",
    ConsentRecord.REFUSED: "Asked for recording consent: the caller refused",
}

AGENT_ACTION_LABELS = {
    Action.COLLECT_VERIFICATION.value: "Asked for verification details",
    Action.GET_BALANCE.value: "Told the caller their available balance",
    Action.GET_RECENT_TRANSACTIONS.value: "Read out recent transactions",
    Action.GET_NEXT_EMI.value: "Told the caller their next EMI due date",
    Action.DECLINE_OUT_OF_SCOPE.value: "Said it could not help and offered a person",
    Action.REQUEST_HUMAN.value: "Told the caller it is connecting them to a person",
    Action.START_CARD_BLOCK.value: "Started a card block request",
    Action.RESEND_PASSCODE.value: "Sent a new one-time passcode",
    Action.CHOOSE_CARD_TO_BLOCK.value: "Asked which card to block",
    Action.BLOCK_CARD.value: "Blocked the caller's card",
}


def collect_handover_context(
    engine: Engine, audit: AuditTrail, session: CallSession
) -> HandoverContext:
    with Session(engine) as db:
        consent = db.get(Call, session.call_id).consent
        last_turns = _last_turns(db, session.call_id)
    return HandoverContext(
        reason=session.escalation_reason,
        tier=session.tier.value,
        last_turns=last_turns,
        verification_timeline=_verification_timeline(audit, session.call_id),
        agent_actions=_agent_actions(consent, session.agent_actions),
        card_block=_card_block(session),
    )


def _last_turns(db: Session, call_id: str) -> tuple[HandoverTurn, ...]:
    statement = select(Turn).where(Turn.call_id == call_id).order_by(Turn.id.desc())
    newest_first = db.exec(statement.limit(LAST_TURN_COUNT))
    return tuple(_to_handover_turn(turn) for turn in reversed(list(newest_first)))


def _to_handover_turn(turn: Turn) -> HandoverTurn:
    text = mask_verification_values_in(turn.text) if turn.speaker is Speaker.CUSTOMER else turn.text
    return HandoverTurn(speaker=turn.speaker.value, text=text)


def _verification_timeline(
    audit: AuditTrail, call_id: str
) -> tuple[VerificationTimelineEntry, ...]:
    entries: list[VerificationTimelineEntry] = []
    shown_passcode_outcomes: set[tuple[str, str]] = set()
    for event in audit.events_for_call(call_id):
        entry = _timeline_entry(event)
        if entry is None or _is_repeated_passcode_outcome(event, shown_passcode_outcomes):
            continue
        entries.append(entry)
    return tuple(entries)


def _is_repeated_passcode_outcome(event: AuditEvent, shown: set[tuple[str, str]]) -> bool:
    """The same expiry is audited again when it ends verification; show it once."""
    if event.kind != "passcode.outcome":
        return False
    outcome = (event.details["result"], event.details["send_number"])
    is_repeat = outcome in shown
    shown.add(outcome)
    return is_repeat


def _timeline_entry(event: AuditEvent) -> VerificationTimelineEntry | None:
    if event.kind == "verification.result":
        check = VERIFICATION_CHECK_LABEL
    elif event.kind == "passcode.outcome":
        check = PASSCODE_CHECK_LABEL
    else:
        return None
    return VerificationTimelineEntry(
        check=check, result=event.details["result"], at_ist=event.occurred_at_ist
    )


def _card_block(session: CallSession) -> CardBlockHandover | None:
    request = session.card_block
    if request is None:
        return None
    return CardBlockHandover(intent=request.reason, is_blocked=request.reference is not None)


def _agent_actions(consent: ConsentRecord | None, tool_names: list[str]) -> tuple[str, ...]:
    labels = [AGENT_ACTION_LABELS[name] for name in tool_names if name in AGENT_ACTION_LABELS]
    without_repeats = [label for label, _ in groupby(labels)]
    consent_label = CONSENT_ACTION_LABELS.get(consent)
    return tuple([consent_label, *without_repeats] if consent_label else without_repeats)
