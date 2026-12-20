"""When the escalation cannot be created the caller is told a callback will follow, never left on hold."""

import pytest
from sqlmodel import Session, select

from callpilot.conversation import lines
from callpilot.conversation.models import Call, CallStatus
from callpilot.escalation.models import Escalation
from callpilot.escalation.service import EscalationService
from callpilot.voice.fake_brain import FakeToolCall
from tests.escalation.test_escalation_lifecycle import CALL_ID, Bench
from tests.support import capture_logs, demo_call, wait_until

SECRET_MESSAGE = "insert failed for Aarav Mehta account 501200004821 born 14 March 1990"


class DatabaseDown(Exception):
    pass


def failing_create(*_args, **_kwargs):
    raise DatabaseDown(SECRET_MESSAGE)


@pytest.fixture
def bench(seeded_engine) -> Bench:
    bench = Bench(seeded_engine, has_free_supervisor=True)
    bench.service.create = failing_create
    return bench


async def let_the_failed_attempt_finish(bench: Bench) -> None:
    bench.flow.start_if_waiting()
    await bench.flow._escalation_task


async def test_the_caller_is_promised_a_callback_and_the_call_ends_as_abandoned(bench):
    await let_the_failed_attempt_finish(bench)

    action = bench.flow.next_action()

    assert action.text == lines.CALLBACK_PROMISE
    assert action.ends_call is True
    assert action.abandons_call is True


async def test_the_promise_is_spoken_once_only(bench):
    await let_the_failed_attempt_finish(bench)
    bench.flow.next_action()

    assert bench.flow.next_action() is None


async def test_no_escalation_exists_after_the_failure(bench):
    await let_the_failed_attempt_finish(bench)

    assert bench.escalation() is None


async def test_settling_after_the_failure_returns_without_error_or_a_callback(bench):
    await let_the_failed_attempt_finish(bench)

    await bench.flow.settle()

    assert bench.escalation() is None
    assert bench.abandon_calls == 0


async def test_the_log_names_the_call_and_the_exception_type(bench):
    logged = capture_logs()

    await let_the_failed_attempt_finish(bench)

    assert any(CALL_ID in line and "DatabaseDown" in line for line in logged)


async def test_the_log_never_carries_the_exception_message_or_personal_data(bench):
    logged = capture_logs()

    await let_the_failed_attempt_finish(bench)

    everything = " ".join(logged)
    for private in ("insert failed", "Aarav", "501200004821", "4821", "14 March 1990"):
        assert private not in everything


async def test_a_failure_while_collecting_the_handover_is_handled_the_same_way(
    seeded_engine, monkeypatch
):
    def failing_collect(*_args):
        raise DatabaseDown(SECRET_MESSAGE)

    monkeypatch.setattr(
        "callpilot.conversation.handover_flow.collect_handover_context", failing_collect
    )
    bench = Bench(seeded_engine, has_free_supervisor=True)

    await let_the_failed_attempt_finish(bench)

    assert bench.flow.next_action().text == lines.CALLBACK_PROMISE
    assert bench.escalation() is None


# --- over a real call ---


def the_call(demo_app) -> Call:
    with Session(demo_app.engine) as db:
        return db.exec(select(Call)).one()


def test_a_real_call_hears_the_callback_promise_and_ends_abandoned(make_demo_app, monkeypatch):
    monkeypatch.setattr(EscalationService, "create", failing_create)
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        call.wait_for_transcript(6)

    assert call.spoken_texts("ai")[-1] == lines.CALLBACK_PROMISE
    wait_until(lambda: the_call(demo_app).ended_at is not None, "the call to be finalised")
    assert the_call(demo_app).status is CallStatus.ABANDONED
    with Session(demo_app.engine) as db:
        assert db.exec(select(Escalation)).first() is None
