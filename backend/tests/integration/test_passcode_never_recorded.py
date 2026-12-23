"""The one-time passcode exists only in the text message: nowhere else it could be recorded."""

import json

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.conversation.models import Turn
from callpilot.escalation.models import Escalation
from callpilot.verification import passcode
from callpilot.verification.models import PasscodeRecord
from callpilot.voice.fake_brain import demo_reply
from callpilot.voice.keypad import KeypadEntryFrame
from tests.card_support import (
    FIRST_CODE,
    SECOND_CODE,
    code_in,
    drain,
    outbox_texts,
    press_keypad,
    reach_passcode_step,
    say_and_wait,
)
from tests.support import capture_logs, demo_call, let_pipeline_settle, wait_until

WRONG_CODE = "264073"
SPOKEN_FORMS = [FIRST_CODE, "seven three nine one five eight", "7 3 9 1 5 8"]


def dump(rows) -> str:
    return json.dumps([row.model_dump() for row in rows], default=str)


class Recorded:
    """Everything the app wrote down or sent anywhere during one call."""

    def __init__(self, demo_app, call, logs: list[str]):
        with Session(demo_app.engine) as db:
            self.turns = dump(db.exec(select(Turn)))
            self.audit = dump(db.exec(select(AuditEvent)))
            self.escalations = dump(db.exec(select(Escalation)))
            self.passcode_rows = dump(db.exec(select(PasscodeRecord)))
        self.logs = "\n".join(logs)
        self.socket = json.dumps(call.messages)
        self.spoken = " ".join(demo_app.services.tts.spoken_texts)
        self.model_contexts = json.dumps(
            [frame.context.messages for frame in demo_app.services.llm.received_contexts],
            default=str,
        )
        self.frame_text = repr(KeypadEntryFrame(digits=FIRST_CODE))

    def places(self) -> dict[str, str]:
        return vars(self)


@pytest.fixture
def diya_app(make_demo_app, monkeypatch):
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(FIRST_CODE))
    return make_demo_app(llm_brain=demo_reply)


def run_happy_path(demo_app, logs) -> Recorded:
    with demo_call(demo_app, "cust-diya") as call:
        reach_passcode_step(call)
        say_and_wait(call, "739158")
        say_and_wait(call, "it is seven three nine one five eight")
        press_keypad(call, code_in(outbox_texts(demo_app)[0]["body"]))
        say_and_wait(call, "yes")
        drain(call)
        return Recorded(demo_app, call, logs)


def run_wrong_code_path(demo_app, logs) -> Recorded:
    with demo_call(demo_app, "cust-diya") as call:
        reach_passcode_step(call)
        say_and_wait(call, "739158")
        press_keypad(call, WRONG_CODE)
        wait_until(lambda: _has_escalation(demo_app), "the escalation")
        drain(call)
        return Recorded(demo_app, call, logs)


def _has_escalation(demo_app) -> bool:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).first() is not None


def assert_nowhere(recorded: Recorded, secrets: list[str]) -> None:
    for place, text in recorded.places().items():
        for secret in secrets:
            assert secret not in text, f"{secret!r} found in {place}"


def test_when_the_code_passes_it_is_in_no_record_log_message_or_spoken_line(diya_app):
    recorded = run_happy_path(diya_app, capture_logs())

    assert_nowhere(recorded, SPOKEN_FORMS)


def test_when_the_code_is_wrong_neither_the_real_code_nor_the_entry_is_recorded_anywhere(diya_app):
    recorded = run_wrong_code_path(diya_app, capture_logs())

    assert_nowhere(recorded, [*SPOKEN_FORMS, WRONG_CODE])


def test_the_code_the_caller_got_in_the_text_is_the_one_these_checks_look_for(diya_app):
    with demo_call(diya_app, "cust-diya") as call:
        reach_passcode_step(call)

        assert code_in(outbox_texts(diya_app)[0]["body"]) == FIRST_CODE


def test_the_checks_would_notice_the_code_if_it_were_recorded(diya_app):
    recorded = run_wrong_code_path(diya_app, capture_logs())
    recorded.logs += f"\nentered {FIRST_CODE}"

    with pytest.raises(AssertionError, match="logs"):
        assert_nowhere(recorded, SPOKEN_FORMS)


# --- the resend and expiry paths ---

BOTH_CODES = [FIRST_CODE, SECOND_CODE]
SPOKEN_FORMS_OF_BOTH = [*SPOKEN_FORMS, "two six four zero seven three", "2 6 4 0 7 3"]


@pytest.fixture
def two_codes_app(make_demo_app, monkeypatch):
    codes = iter([FIRST_CODE, SECOND_CODE])
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(next(codes)))
    return make_demo_app(llm_brain=demo_reply)


def let_the_code_expire(call, demo_app) -> None:
    call.wait_for_audio()
    let_pipeline_settle()
    demo_app.clock.advance(minutes=5)
    call.wait_for_transcript(len(call.transcript) + 1)


def run_resend_path(demo_app, logs) -> Recorded:
    with demo_call(demo_app, "cust-diya") as call:
        reach_passcode_step(call)
        say_and_wait(call, "the code didn't arrive")
        say_and_wait(call, "it is two six four zero seven three")
        say_and_wait(call, "264073")
        press_keypad(call, FIRST_CODE)
        wait_until(lambda: _has_escalation(demo_app), "the escalation")
        drain(call)
        return Recorded(demo_app, call, logs)


def run_expiry_then_new_code_path(demo_app, logs) -> Recorded:
    with demo_call(demo_app, "cust-diya") as call:
        reach_passcode_step(call)
        let_the_code_expire(call, demo_app)
        say_and_wait(call, "yes")
        press_keypad(call, code_in(outbox_texts(demo_app)[0]["body"]))
        say_and_wait(call, "yes")
        drain(call)
        return Recorded(demo_app, call, logs)


def run_double_expiry_path(demo_app, logs) -> Recorded:
    with demo_call(demo_app, "cust-diya") as call:
        reach_passcode_step(call)
        let_the_code_expire(call, demo_app)
        say_and_wait(call, "yes")
        let_the_code_expire(call, demo_app)
        wait_until(lambda: _has_escalation(demo_app), "the escalation")
        drain(call)
        return Recorded(demo_app, call, logs)


def run_turned_down_new_code_path(demo_app, logs) -> Recorded:
    with demo_call(demo_app, "cust-diya") as call:
        reach_passcode_step(call)
        let_the_code_expire(call, demo_app)
        say_and_wait(call, "no")
        wait_until(lambda: _has_escalation(demo_app), "the escalation")
        drain(call)
        return Recorded(demo_app, call, logs)


def test_when_a_new_code_is_sent_neither_code_is_in_any_record_log_message_or_spoken_line(
    two_codes_app,
):
    recorded = run_resend_path(two_codes_app, capture_logs())

    assert_nowhere(recorded, [*BOTH_CODES, *SPOKEN_FORMS_OF_BOTH])


def test_when_the_code_expires_and_a_new_one_passes_neither_code_is_recorded_anywhere(
    two_codes_app,
):
    recorded = run_expiry_then_new_code_path(two_codes_app, capture_logs())

    assert_nowhere(recorded, [*BOTH_CODES, *SPOKEN_FORMS_OF_BOTH])


def test_when_the_new_code_expires_too_neither_code_is_recorded_anywhere(two_codes_app):
    recorded = run_double_expiry_path(two_codes_app, capture_logs())

    assert_nowhere(recorded, [*BOTH_CODES, *SPOKEN_FORMS_OF_BOTH])


def test_when_the_caller_turns_down_a_new_code_the_code_is_recorded_nowhere(two_codes_app):
    recorded = run_turned_down_new_code_path(two_codes_app, capture_logs())

    assert_nowhere(recorded, [*BOTH_CODES, *SPOKEN_FORMS_OF_BOTH])


def test_the_resend_path_check_would_notice_the_second_code_if_it_were_recorded(two_codes_app):
    recorded = run_resend_path(two_codes_app, capture_logs())
    recorded.audit += f" passcode {SECOND_CODE}"

    with pytest.raises(AssertionError, match="audit"):
        assert_nowhere(recorded, BOTH_CODES)
