from sqlmodel import Session, select

from callpilot.banking.models import Account, Customer
from callpilot.clock import as_utc
from callpilot.collections.models import Campaign
from callpilot.conversation.masking import mask_account_number
from callpilot.conversation.models import Call, Turn
from callpilot.dashboard.schemas import CallDetail, CallSummary, StepTimingsOut, TurnOut


def list_call_summaries(db: Session) -> list[CallSummary]:
    statement = (
        select(Call, Customer, Account)
        .join(Customer, Call.customer_id == Customer.id)
        .join(Account, Account.customer_id == Customer.id)
        .order_by(Call.started_at.desc())
    )
    return [
        _summarize(call, customer, account, _campaign_name(db, call))
        for call, customer, account in db.exec(statement)
    ]


def find_call_detail(db: Session, call_id: str) -> CallDetail | None:
    statement = (
        select(Call, Customer, Account)
        .join(Customer, Call.customer_id == Customer.id)
        .join(Account, Account.customer_id == Customer.id)
        .where(Call.id == call_id)
    )
    row = db.exec(statement).first()
    if row is None:
        return None
    turns = db.exec(select(Turn).where(Turn.call_id == call_id).order_by(Turn.id))
    summary = _summarize(*row, _campaign_name(db, row[0]))
    return CallDetail(**summary.model_dump(), turns=[_to_turn_out(turn) for turn in turns])


def _campaign_name(db: Session, call: Call) -> str | None:
    campaign = db.get(Campaign, call.campaign_id) if call.campaign_id else None
    return campaign.name if campaign else None


def _summarize(
    call: Call, customer: Customer, account: Account, campaign_name: str | None
) -> CallSummary:
    return CallSummary(
        id=call.id,
        customer_name=customer.name,
        masked_account=mask_account_number(account.account_number),
        started_at=as_utc(call.started_at),
        ended_at=as_utc(call.ended_at) if call.ended_at else None,
        status=call.status,
        tier=call.tier,
        consent=call.consent,
        direction=call.direction,
        campaign_name=campaign_name,
    )


def _to_turn_out(turn: Turn) -> TurnOut:
    return TurnOut(
        speaker=turn.speaker,
        text=turn.text,
        offset_ms=turn.offset_ms,
        action=turn.action,
        timings=_timings_of(turn),
    )


def _timings_of(turn: Turn) -> StepTimingsOut | None:
    if turn.total_ms is None:
        return None
    return StepTimingsOut(
        listening_ms=turn.listening_ms,
        deciding_ms=turn.deciding_ms,
        speaking_ms=turn.speaking_ms,
        network_ms=turn.network_ms,
        total_ms=turn.total_ms,
    )
