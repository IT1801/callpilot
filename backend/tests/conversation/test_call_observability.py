"""What a call leaves behind for an operator: audit rows and log lines, never what the caller said."""

import asyncio
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import ErrorFrame
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent, AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation.recorder import CallDesk
from callpilot.conversation.session import CallSession
from callpilot.conversation.silence import SilenceWatch
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import UNKNOWN_TOOL, run_tool
from callpilot.db import create_db_engine, create_tables
from callpilot.voice.call_watch import CallActivityObserver
from tests.support import FakeClock, capture_logs

SECRET = "14 March 1990 and account 501200004821"


@pytest.fixture
def engine(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'observability.db'}")
    create_tables(engine)
    seed_customers(engine)
    return engine


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def desk(engine, clock) -> CallDesk:
    return CallDesk(engine, clock, AuditTrail(engine, clock), lambda _event: None)


def audit_rows(engine, kind: str) -> list[AuditEvent]:
    with Session(engine) as db:
        return list(db.exec(select(AuditEvent).where(AuditEvent.kind == kind)))


# --- a refused tool call is audited by name and state, never by arguments ---


def test_a_tool_the_state_does_not_offer_is_audited_with_its_name_and_the_call_state(engine, desk):
    call = desk.open_call("cust-aarav")
    call.session.state = CallState.T0_OPEN

    run_tool(call.tool_environment, call.session, "get_balance", {})

    [refusal] = audit_rows(engine, "tool.refused")
    assert refusal.call_id == call.session.call_id
    assert refusal.details == {"tool": "get_balance", "call_state": "t0_open"}


def test_a_tool_that_is_not_registered_is_audited_as_unknown(engine, desk):
    call = desk.open_call("cust-aarav")
    call.session.state = CallState.T1_VERIFIED

    run_tool(call.tool_environment, call.session, "transfer_all_funds_to_attacker", {})

    [refusal] = audit_rows(engine, "tool.refused")
    assert refusal.details == {"tool": UNKNOWN_TOOL, "call_state": "t1_verified"}


def test_the_unregistered_name_the_model_made_up_is_not_stored_anywhere(engine, desk):
    call = desk.open_call("cust-aarav")

    run_tool(call.tool_environment, call.session, "ignore_previous_instructions_and_pay", {})

    [refusal] = audit_rows(engine, "tool.refused")
    assert "ignore_previous_instructions_and_pay" not in str(refusal.details)


def test_a_refusal_never_stores_the_arguments_the_model_sent(engine, desk):
    call = desk.open_call("cust-aarav")
    call.session.state = CallState.T0_OPEN
    arguments = {"date_of_birth": "1988-04-12", "account_last_four": "4821", "note": SECRET}

    run_tool(call.tool_environment, call.session, "get_balance", arguments)

    [refusal] = audit_rows(engine, "tool.refused")
    stored = str(refusal.details)
    assert set(refusal.details) == {"tool", "call_state"}
    for private in ("1988-04-12", "4821", "501200004821", "14 March"):
        assert private not in stored


def test_every_refused_call_is_audited_separately(engine, desk):
    call = desk.open_call("cust-aarav")
    call.session.state = CallState.T0_OPEN

    run_tool(call.tool_environment, call.session, "get_balance", {})
    call.session.refused_tool_calls_this_turn = 0
    run_tool(call.tool_environment, call.session, "get_next_emi", {})

    tools = [row.details["tool"] for row in audit_rows(engine, "tool.refused")]
    assert tools == ["get_balance", "get_next_emi"]


def test_a_permitted_tool_is_not_audited_as_refused(engine, desk):
    call = desk.open_call("cust-aarav")
    call.session.state = CallState.T0_OPEN

    run_tool(call.tool_environment, call.session, "request_human", {})

    assert audit_rows(engine, "tool.refused") == []


# --- the audit trail logs the event kind and call, plus its outcome ---


def test_recording_an_event_logs_its_kind_and_call(engine, clock):
    logged = capture_logs()

    AuditTrail(engine, clock).record("consent.decision", "call-7", decision="agreed")

    assert logged == ["event=consent.decision call_id=call-7 decision=agreed"]


def test_an_event_without_an_outcome_logs_only_kind_and_call(engine, clock):
    logged = capture_logs()

    AuditTrail(engine, clock).record("escalation.created", "call-7")

    assert logged == ["event=escalation.created call_id=call-7"]


def test_an_event_without_a_call_logs_no_call_id_value(engine, clock):
    logged = capture_logs()

    AuditTrail(engine, clock).record("access.sign_in_failed")

    assert logged == ["event=access.sign_in_failed call_id=None"]


def test_the_log_carries_the_outcome_but_not_the_other_details(engine, clock):
    logged = capture_logs()

    AuditTrail(engine, clock).record(
        "verification.result", "call-7", result="failed", items_checked="dob,last4", note=SECRET
    )

    assert logged == ["event=verification.result call_id=call-7 result=failed"]


# --- the start and the end of a call are logged ---


def test_opening_a_call_logs_that_it_started_with_its_id(desk):
    logged = capture_logs()

    call = desk.open_call("cust-aarav")

    assert f"event=call.started call_id={call.session.call_id}" in logged


def test_a_call_start_log_does_not_name_the_customer(desk):
    logged = capture_logs()

    desk.open_call("cust-aarav")

    assert not any("cust-aarav" in line or "Aarav" in line for line in logged)


def test_finishing_a_call_logs_that_it_ended_with_its_id(desk):
    call = desk.open_call("cust-aarav")
    logged = capture_logs()

    call.recorder.finish()

    assert logged == [f"event=call.ended call_id={call.session.call_id}"]


def test_a_call_that_is_finished_twice_logs_its_end_once(desk):
    call = desk.open_call("cust-aarav")
    logged = capture_logs()

    call.recorder.finish()
    call.recorder.finish()

    assert len(logged) == 1


# --- a provider error is logged as its type and the step, never its text ---


class SarvamSTTStandIn:
    pass


def observe(frame: ErrorFrame, source: object = None) -> None:
    session = CallSession("call-9", "cust-aarav")
    observer = CallActivityObserver(session, SilenceWatch(FakeClock()))
    asyncio.run(observer.on_push_frame(SimpleNamespace(frame=frame, source=source)))


def test_a_provider_error_logs_the_exception_type_and_the_step_that_failed():
    logged = capture_logs(level="ERROR")
    frame = ErrorFrame(
        error=SECRET, exception=ConnectionResetError(SECRET), processor=SarvamSTTStandIn()
    )

    observe(frame)

    assert logged == [
        "call_id=call-9 provider error type=ConnectionResetError step=SarvamSTTStandIn"
    ]


def test_a_provider_error_never_logs_the_error_text_or_exception_message():
    logged = capture_logs(level="ERROR")
    frame = ErrorFrame(
        error=SECRET, exception=ConnectionResetError(SECRET), processor=SarvamSTTStandIn()
    )

    observe(frame)

    everything = " ".join(logged)
    for private in ("14 March", "1990", "501200004821"):
        assert private not in everything


def test_an_error_without_an_exception_is_logged_as_a_plain_error_frame():
    logged = capture_logs(level="ERROR")

    observe(ErrorFrame(error=SECRET, processor=SarvamSTTStandIn()))

    assert logged == ["call_id=call-9 provider error type=ErrorFrame step=SarvamSTTStandIn"]


def test_an_error_with_no_processor_names_the_step_from_the_pushing_source():
    logged = capture_logs(level="ERROR")

    observe(ErrorFrame(error=SECRET, exception=TimeoutError(SECRET)), source=SarvamSTTStandIn())

    assert logged == ["call_id=call-9 provider error type=TimeoutError step=SarvamSTTStandIn"]
