import re
from collections.abc import Mapping
from datetime import date

from callpilot.clock import ist_date
from callpilot.conversation import outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.promise import (
    AmountInvalid,
    AmountTooHigh,
    DateAndAmountOutOfRange,
    DateOutOfWindow,
    PromiseCheck,
    PromiseDraft,
    PromiseOk,
)
from callpilot.conversation.session import CallSession, SpeakExact
from callpilot.conversation.spoken_dates import resolve_spoken_date
from callpilot.conversation.tool_types import ToolEnvironment, ToolOutcome

PAISE_PER_RUPEE = 100
BAD_TIME = "bad_time"
THOUSANDS_GROUPED = re.compile(r"^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})$")


def begin_promise(environment: ToolEnvironment, session: CallSession) -> SpeakExact:
    """The passcode passed: only now are the overdue facts fetched and spoken, by fixed wording."""
    outbound = environment.outbound
    facts = outbound.link.overdue_facts(session.verified_caller)
    session.begin_promise(facts, ist_date(outbound.clock()))
    return SpeakExact(outbound_lines.overdue_statement(facts.overdue_paise, facts.overdue_since))


def handle_propose_promise(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    amount = parse_amount_rupees(arguments.get("amount_rupees"))
    promised_for = _promise_date(session, arguments.get("promise_date"))
    check = _check(environment, session, amount, promised_for)
    if not isinstance(check, PromiseOk):
        return _ask_again_or_give_up(environment, session, check)
    session.confirm_promise(PromiseDraft(amount, promised_for, check.is_partial))
    return ToolOutcome.spoken(
        "confirming_promise", outbound_lines.promise_read_back(amount, promised_for)
    )


def handle_decline_to_promise_tool(
    environment: ToolEnvironment, session: CallSession, arguments: Mapping
) -> ToolOutcome:
    if arguments.get("reason") == BAD_TIME:
        environment.outbound.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)
        return ToolOutcome.spoken("bad_time", outbound_lines.BAD_TIME_GOODBYE, ends_call=True)
    return _no_promise(environment, session)


def handle_record_promise(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    """Code only: runs after code read a plain yes to the read-back."""
    promise = session.promise
    draft = promise.draft
    if promise.recorded:
        return _not_recorded(environment, outbound_lines.PROMISE_ALREADY_RECORDED)
    if not environment.outbound.link.record_promise(session.verified_caller, draft):
        return _not_recorded(environment, outbound_lines.PROMISE_NOT_RECORDED)
    promise.recorded = True
    line = outbound_lines.promise_thanks(draft.amount_rupees, draft.promised_for)
    return ToolOutcome.spoken("recorded", line, ends_call=True)


def handle_decline_to_promise(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    """Code only: the read-back was refused again, or stayed unclear again."""
    session.mark_promise_declined()
    return _no_promise(environment, session)


def parse_amount_rupees(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        return _positive(int(value)) if value.is_integer() else None
    if isinstance(value, int):
        return _positive(value)
    text = str(value).strip()
    return _positive(int(text.replace(",", ""))) if THOUSANDS_GROUPED.match(text) else None


def _positive(amount: int) -> int | None:
    return amount if amount > 0 else None


def parse_promise_date(value: object, today: date) -> date | None:
    """An ISO date, or else the caller's own words resolved by code."""
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return resolve_spoken_date(str(value), today)


def _promise_date(session: CallSession, argument: object) -> date | None:
    """A date the caller named in their own words is resolved by code, not trusted to the model."""
    today = session.promise.today
    return resolve_spoken_date(session.last_caller_text, today) or parse_promise_date(
        argument, today
    )


def _check(
    environment: ToolEnvironment, session: CallSession, amount: int | None, day: date | None
) -> PromiseCheck:
    if amount is None or day is None:
        return AmountInvalid()
    return environment.outbound.link.check_promise(session.verified_caller, amount, day)


def _ask_again_or_give_up(
    environment: ToolEnvironment, session: CallSession, check: PromiseCheck
) -> ToolOutcome:
    """The first answer outside the limits is asked again once; the second ends in No promise."""
    promise = session.promise
    if promise.reasks_used >= 1:
        return _no_promise(environment, session)
    promise.reasks_used += 1
    return ToolOutcome.spoken("asking_again", _reask_line(check))


def _reask_line(check: PromiseCheck) -> str:
    if isinstance(check, DateAndAmountOutOfRange):
        return outbound_lines.date_and_amount_out_of_range(check.latest, check.overdue_rupees)
    if isinstance(check, DateOutOfWindow):
        return outbound_lines.date_out_of_window(check.latest)
    if isinstance(check, AmountTooHigh):
        return outbound_lines.amount_above_overdue(check.overdue_rupees)
    return outbound_lines.ASK_AMOUNT_AND_DATE_AGAIN


def _no_promise(environment: ToolEnvironment, session: CallSession) -> ToolOutcome:
    environment.outbound.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)
    session.note_person_offered()
    return ToolOutcome.spoken("no_promise", outbound_lines.NO_PROMISE_OFFER_PERSON)


def _not_recorded(environment: ToolEnvironment, line: str) -> ToolOutcome:
    environment.outbound.link.note_outcome(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)
    return ToolOutcome.spoken("not_recorded", line, ends_call=True)
