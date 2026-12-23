"""Shared setup for the card-block tests: issued callers and a call session without the pipeline."""

import re
from collections.abc import Iterator
from datetime import date

from sqlalchemy import Engine
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent, AuditTrail
from callpilot.banking.models import Card
from callpilot.conversation.card_block_records import CardBlockRecords
from callpilot.conversation.handover_context import collect_handover_context
from callpilot.conversation.models import Call
from callpilot.conversation.passcode_flow import handle_keypad_entry
from callpilot.conversation.session import CallSession, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_code_action, run_tool
from callpilot.conversation.tool_types import CardBlockEnvironment, ToolEnvironment, ToolOutcome
from callpilot.escalation.handover import HandoverContext
from callpilot.verification.check import Claim, VerifiedCaller, check, step_up
from callpilot.verification.passcode import PasscodeOutcome, PasscodeService
from callpilot.verification.policy import Action, Tier
from tests.support import FakeClock

IDENTITY_BY_CUSTOMER = {
    "cust-aarav": (date(1988, 4, 12), "4821"),
    "cust-diya": (date(1991, 9, 23), "7364"),
    "cust-rohan": (date(1985, 1, 5), "2095"),
    "cust-ishita": (date(1994, 11, 30), "9918"),
    "cust-karan": (date(1979, 7, 18), "5507"),
}
CODE_IN_TEXT = re.compile(r"(?<!\d)(\d{6})(?!\d)")
FIRST_CODE = "739158"
SECOND_CODE = "264073"
REFERENCE_SHAPE = re.compile(r"REF-[2-9A-HJKMNP-Z]{8}")


def t1_caller(engine: Engine, customer_id: str) -> VerifiedCaller:
    date_of_birth, last_four = IDENTITY_BY_CUSTOMER[customer_id]
    with Session(engine) as db:
        caller = check(db, customer_id, Claim(date_of_birth, last_four)).caller
    assert caller is not None
    return caller


def t2_caller(engine: Engine, customer_id: str) -> VerifiedCaller:
    caller = step_up(t1_caller(engine, customer_id), PasscodeOutcome.PASSED)
    assert caller is not None
    return caller


def card_rows(engine: Engine) -> dict[str, Card]:
    with Session(engine) as db:
        return {card.id: card for card in db.exec(select(Card))}


def audit_events(engine: Engine, kind: str) -> list[AuditEvent]:
    with Session(engine) as db:
        return list(
            db.exec(select(AuditEvent).where(AuditEvent.kind == kind).order_by(AuditEvent.id))
        )


def code_in(text: str) -> str:
    found = CODE_IN_TEXT.search(text)
    assert found is not None, f"No 6-digit code in {text!r}"
    return found.group(1)


class CardBench:
    """One call session with the real tool environment, driven without audio."""

    def __init__(
        self,
        engine: Engine,
        customer_id: str = "cust-diya",
        codes: tuple[str, ...] = (FIRST_CODE, SECOND_CODE),
    ):
        self.engine = engine
        self.customer_id = customer_id
        self.clock = FakeClock()
        self.texts: list[tuple[str, str, str]] = []
        self.tiers: list[Tier] = []
        self.verification_results: list = []
        self.refusals: list[tuple[str, str]] = []
        self._codes: Iterator[str] = iter(codes)
        passcodes = PasscodeService(
            engine,
            self.clock,
            lambda customer, phone, body: self.texts.append((customer, phone, body)),
            key=b"k" * 32,
            new_code=lambda: next(self._codes),
        )
        self.audit = AuditTrail(engine, self.clock)
        records = CardBlockRecords(self.audit, "call-1", self.tiers.append, lambda reason: None)
        self.environment = ToolEnvironment(
            engine,
            self.verification_results.append,
            record_refusal=lambda tool, state: self.refusals.append((tool, state)),
            card_block=CardBlockEnvironment(
                passcodes, records, self.clock, lambda customer, phone, body: None
            ),
        )
        self.session = CallSession("call-1", customer_id, state=CallState.T0_OPEN)

    def run(self, name: str, **arguments) -> ToolOutcome:
        return run_tool(self.environment, self.session, name, arguments)

    def run_code_action(self, action: Action) -> ToolOutcome:
        return run_code_action(self.environment, self.session, action)

    def verify(self, date_of_birth: date | None = None, last_four: str | None = None):
        known_date, known_last_four = IDENTITY_BY_CUSTOMER[self.customer_id]
        return self.run(
            "collect_verification",
            date_of_birth=(date_of_birth or known_date).isoformat(),
            account_last_four=last_four or known_last_four,
        )

    def ask_to_block(self, reason: str = "lost") -> ToolOutcome:
        return self.run("start_card_block", reason=reason)

    def reach_passcode_step(self, reason: str = "lost") -> None:
        self.ask_to_block(reason)
        self.verify()
        assert self.session.state is CallState.AWAITING_PASSCODE

    def reach_confirmation(self, reason: str = "lost") -> str:
        self.reach_passcode_step(reason)
        code = self.last_code()
        self.enter(code)
        assert self.session.state is CallState.CONFIRMING_CARD_BLOCK
        return code

    def enter(self, digits: str) -> SpeakExact:
        return handle_keypad_entry(self.environment, self.session, digits)

    def last_code(self) -> str:
        return code_in(self.texts[-1][2])

    def handover_context(self) -> HandoverContext:
        """What a supervisor would be told if the call went to a person right now."""
        with Session(self.engine) as db:
            if db.get(Call, self.session.call_id) is None:
                db.add(
                    Call(
                        id=self.session.call_id,
                        customer_id=self.customer_id,
                        started_at=self.clock(),
                    )
                )
                db.commit()
        return collect_handover_context(self.engine, self.audit, self.session)


# --- driving a card-block call over the demo call socket ---

CARD_BLOCK_WORDING = "I lost my card"
DIYA_DETAILS_SAID = "my date of birth is 1991-09-23 and the last four digits are 7364"
AFTER_CONSENT_LINES = 3


def say_and_wait(call, text: str, lines_expected: int = 2) -> None:
    call.say(text)
    call.wait_for_transcript(len(call.transcript) + lines_expected)


def press_keypad(call, digits: str, lines_expected: int = 2) -> None:
    call.send({"type": "dtmf", "digits": digits})
    call.wait_for_transcript(len(call.transcript) + lines_expected)


def agree_to_recording(call) -> None:
    call.say("yes")
    call.wait_for_transcript(AFTER_CONSENT_LINES)


def reach_passcode_step(call, said: str = CARD_BLOCK_WORDING) -> None:
    agree_to_recording(call)
    say_and_wait(call, said)
    say_and_wait(call, DIYA_DETAILS_SAID)


def reach_confirmation(call, code: str = FIRST_CODE) -> None:
    reach_passcode_step(call)
    press_keypad(call, code)


def call_state_steps(call) -> list[tuple[str, bool]]:
    """The (tier, keypad shown) pairs the browser was told, with repeats collapsed."""
    steps: list[tuple[str, bool]] = []
    for message in call.messages:
        if message["type"] == "call_state":
            step = (message["tier"], message["awaitingPasscode"])
            if not steps or steps[-1] != step:
                steps.append(step)
    return steps


def wait_for_call_state(call, tier: str, awaiting_passcode: bool) -> None:
    call._read_until(
        lambda: (tier, awaiting_passcode) in call_state_steps(call),
        f"call_state {tier} awaitingPasscode={awaiting_passcode}",
    )


def outbox_texts(demo_app, customer_id: str = "cust-diya") -> list[dict]:
    response = demo_app.client.get("/api/dev/outbox", params={"customerId": customer_id})
    assert response.status_code == 200
    return response.json()


def drain(call, ping_id: int = 900) -> None:
    """Lets the pipeline settle, then reads everything the server has sent so far.

    When the server hangs up (a callback promise ends the call), the read stops at the close.
    """
    from starlette.websockets import WebSocketDisconnect

    from tests.support import let_pipeline_settle

    let_pipeline_settle()
    try:
        call.wait_for_pong(ping_id)
    except (KeyError, AssertionError, WebSocketDisconnect, RuntimeError):
        pass
