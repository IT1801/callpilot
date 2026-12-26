"""Test doubles and drivers for outbound reminder calls."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime

from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.banking.verified_caller import VerifiedCallerRef, require_step_up
from callpilot.collections.models import CallAttempt, Campaign, CampaignBorrower, PromiseToPay
from callpilot.collections.promise_rules import check_promise
from callpilot.conversation.models import CallDirection
from callpilot.conversation.outbound import (
    AttemptOutcome,
    ContactRequestKind,
    OutboundCall,
    OutboundEnvironment,
    OutboundHandoverFacts,
    OutcomeDetail,
)
from callpilot.conversation.promise import OverdueFacts, PromiseCheck, PromiseDraft
from callpilot.conversation.session import CallSession, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_types import ToolOutcome
from tests.card_support import CardBench
from tests.support import DEFAULT_ORIGIN, CallSocket, wait_until

TODAY_AT_TEN_UTC = datetime(2026, 12, 30, 10, 0, 0, tzinfo=UTC)
"""15:30 IST on 30 December 2026: inside calling hours, and 10 January 2027 is within 14 days."""

AARAV = "cust-aarav"
AARAV_LOAN_ID = "loan-cust-aarav"
AARAV_OVERDUE = "36900.00"
AARAV_OVERDUE_SINCE = "2026-11-05"
CSV_HEADER = "customer_id,loan_id,overdue_amount,overdue_since,timezone"
AARAV_ROW = f"{AARAV},{AARAV_LOAN_ID},{AARAV_OVERDUE},{AARAV_OVERDUE_SINCE},"
LOAN_CAMPAIGN_NAME = "Overdue Loan Recovery Wave"
OVERDUE_PAISE = 3_690_000


def borrower_file(*rows: str) -> bytes:
    return "\n".join([CSV_HEADER, *rows, ""]).encode()


class FakeCampaignLink:
    """Records what an outbound call asks of its campaign and answers from the facts it was given."""

    def __init__(
        self,
        campaign_id: str = "camp-1",
        overdue_paise: int = OVERDUE_PAISE,
        overdue_since: date = date(2026, 11, 5),
        today: date = date(2026, 12, 30),
        already_promised: bool = False,
        promise_on_record: PromiseDraft | None = None,
    ):
        self._campaign_id = campaign_id
        self.facts = OverdueFacts(overdue_paise, overdue_since)
        self.today = today
        self.already_promised = already_promised
        self.promise_on_record = promise_on_record
        self.opened_call_ids: list[str] = []
        self.facts_fetched = 0
        self.checked: list[tuple[int, date]] = []
        self.recorded: list[PromiseDraft] = []
        self.noted: list[tuple[AttemptOutcome, OutcomeDetail | None]] = []
        self.ended = 0
        self.wrong_number_marked = 0
        self.holds: list[tuple[ContactRequestKind, str]] = []

    @property
    def campaign_id(self) -> str:
        return self._campaign_id

    def call_opened(self, call_id: str) -> None:
        self.opened_call_ids.append(call_id)

    def overdue_facts(self, caller: VerifiedCallerRef) -> OverdueFacts:
        require_step_up(caller)
        self.facts_fetched += 1
        return self.facts

    def check_promise(
        self, caller: VerifiedCallerRef, amount_rupees: int, promised_for: date
    ) -> PromiseCheck:
        require_step_up(caller)
        self.checked.append((amount_rupees, promised_for))
        return check_promise(amount_rupees, promised_for, self.facts.overdue_paise, self.today)

    def record_promise(self, caller: VerifiedCallerRef, draft: PromiseDraft) -> bool:
        require_step_up(caller)
        if self.already_promised:
            return False
        self.recorded.append(draft)
        return True

    def mark_wrong_number(self) -> None:
        self.wrong_number_marked += 1
        self.noted.append((AttemptOutcome.CONNECTED, OutcomeDetail.WRONG_NUMBER))

    def place_hold(self, kind: ContactRequestKind, tier: str) -> None:
        self.holds.append((kind, tier))
        self.noted.append((AttemptOutcome.OPTED_OUT, None))

    def note_outcome(self, outcome: AttemptOutcome, detail: OutcomeDetail | None) -> None:
        self.noted.append((outcome, detail))

    def handover_facts(self) -> OutboundHandoverFacts:
        return OutboundHandoverFacts(
            LOAN_CAMPAIGN_NAME, self.facts.overdue_paise, self.promise_on_record
        )

    def call_ended(self) -> None:
        self.ended += 1


def outbound_session(
    state: CallState = CallState.CONSENT,
    link: FakeCampaignLink | None = None,
    first_name: str = "Aarav",
    customer_id: str = AARAV,
) -> CallSession:
    return CallSession(
        call_id="call-1",
        customer_id=customer_id,
        state=state,
        direction=CallDirection.OUTBOUND,
        outbound=OutboundCall(first_name, link or FakeCampaignLink()),
    )


# --- campaigns over the HTTP API ---


def create_campaign(demo, *rows: str, name: str = LOAN_CAMPAIGN_NAME) -> str:
    """Signs in, uploads a borrower file and returns the new campaign's id."""
    demo.sign_in()
    response = demo.client.post(
        "/api/campaigns",
        data={"name": name},
        files={"file": ("borrowers.csv", borrower_file(*rows), "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def start_run(demo, campaign_id: str):
    return demo.client.post(f"/api/campaigns/{campaign_id}/run")


def attempts(demo) -> list[CallAttempt]:
    with Session(demo.engine) as db:
        return list(db.exec(select(CallAttempt).order_by(CallAttempt.id)))


def settled_attempts(demo) -> list[CallAttempt]:
    return [attempt for attempt in attempts(demo) if attempt.outcome is not None]


def campaign_status(demo, campaign_id: str) -> str:
    with Session(demo.engine) as db:
        return db.get(Campaign, campaign_id).status.value


def borrowers(demo, campaign_id: str) -> list[CampaignBorrower]:
    with Session(demo.engine) as db:
        statement = (
            select(CampaignBorrower)
            .where(CampaignBorrower.campaign_id == campaign_id)
            .order_by(CampaignBorrower.row)
        )
        return list(db.exec(statement))


def promises(demo) -> list[PromiseToPay]:
    with Session(demo.engine) as db:
        return list(db.exec(select(PromiseToPay)))


def audit_rows(demo, kind: str) -> list[AuditEvent]:
    with Session(demo.engine) as db:
        return list(
            db.exec(select(AuditEvent).where(AuditEvent.kind == kind).order_by(AuditEvent.id))
        )


def wait_for_run_to_end(demo, campaign_id: str) -> None:
    wait_until(lambda: campaign_status(demo, campaign_id) != "running", "the run to end")


# --- the borrower's softphone ---


@dataclass
class FakeSoftphone:
    """A borrower's open softphone page: it listens on the ringer and records every ring.

    Needs the shared-loop app (make_shared_loop_app) so the listener runs next to the run engine.
    `on_ring` decides what the page does with a ring; by default it only remembers it.
    """

    demo: object
    customer_id: str = AARAV
    on_ring: Callable[[dict], None] | None = None
    rings: list[dict] = field(default_factory=list)
    ended_rings: int = 0
    _task: object = None

    def open(self) -> "FakeSoftphone":
        ringer = self.demo.client.app.state.ringer
        self._task = self.demo.client.portal.start_task_soon(self._listen, ringer)
        self.demo.softphones.append(self)
        wait_until(lambda: ringer.has_listener(self.customer_id), "the softphone to listen")
        return self

    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def _listen(self, ringer) -> None:
        async for event in ringer.listen(self.customer_id):
            if event is None:
                continue
            if event["type"] == "ringing":
                self.rings.append(event)
                if self.on_ring is not None:
                    self.on_ring(event)
            elif event["type"] == "ring_ended":
                self.ended_rings += 1

    def wait_for_ring(self) -> dict:
        wait_until(lambda: bool(self.rings), "the softphone to ring")
        return self.rings[-1]

    def decline(self, ring: dict) -> None:
        response = self.demo.client.post("/api/softphone/decline", json={"ticket": ring["ticket"]})
        assert response.status_code == 204

    def answer(self, ring: dict):
        """Opens the call socket the way the page does; use as a context manager."""
        return answered_call(self.demo, ring["ticket"])


class _AnsweredCall:
    def __init__(self, demo, ticket: str):
        url = f"/ws/softphone?ticket={ticket}"
        self._connection = demo.client.websocket_connect(url, headers={"origin": DEFAULT_ORIGIN})
        self.call: CallSocket | None = None

    def __enter__(self) -> CallSocket:
        ws = self._connection.__enter__()
        self.call = CallSocket(ws)
        self.call.wait_for_transcript(1)
        return self.call

    def __exit__(self, *exc) -> None:
        self._connection.__exit__(*exc)


def answered_call(demo, ticket: str) -> _AnsweredCall:
    return _AnsweredCall(demo, ticket)


def outbox_bodies(demo, customer_id: str = AARAV) -> list[str]:
    response = demo.client.get("/api/dev/outbox", params={"customerId": customer_id})
    assert response.status_code == 200
    return [message["body"] for message in response.json()]


def dump(rows) -> str:
    return json.dumps([row.model_dump() for row in rows], default=str, ensure_ascii=False)


class OutboundBench(CardBench):
    """An outbound call session with the real tool environment and a fake campaign link."""

    def __init__(self, engine, customer_id: str = AARAV, link: FakeCampaignLink | None = None):
        super().__init__(engine, customer_id)
        self.clock.now = TODAY_AT_TEN_UTC
        self.link = link or FakeCampaignLink()
        self.environment = replace(
            self.environment, outbound=OutboundEnvironment(self.link, self.clock)
        )
        self.session = outbound_session(CallState.CONSENT, self.link, customer_id=customer_id)

    def hear(self, text: str):
        """What the session replies to something the caller said."""
        return self.session.handle_utterance(text)

    def agree_to_recording(self) -> SpeakExact:
        return self.hear("yes")

    def confirm_it_is_them(self) -> ToolOutcome:
        self.agree_to_recording()
        return self.run("answer_right_party", answer="it_is_me")

    def reach_passcode_step(self) -> None:
        self.confirm_it_is_them()
        self.verify()
        assert self.session.state is CallState.AWAITING_PASSCODE

    def reach_verified(self) -> SpeakExact:
        """The passcode passed: returns the overdue statement."""
        self.reach_passcode_step()
        statement = self.enter(self.last_code())
        assert self.session.state is CallState.T2_VERIFIED
        return statement

    def reach_promise_confirmation(self, amount: int = 5000, on: str = "2027-01-10") -> ToolOutcome:
        self.reach_verified()
        outcome = self.run("propose_promise", amount_rupees=amount, promise_date=on)
        assert self.session.state is CallState.CONFIRMING_PROMISE
        return outcome

    def say_and_run_code_action(self, text: str) -> ToolOutcome:
        reply = self.hear(text)
        assert isinstance(reply, RunCodeAction), reply
        return self.run_code_action(reply.action)


# --- driving a reminder call over /ws/softphone ---

DETAILS_SAID = "my date of birth is 1988-04-12 and the last four digits are 4821"
PROMISE_SAID = "5000 by 2027-01-10"
OVERDUE_STATEMENT_START = "Our records show an overdue amount of"


@dataclass
class ReminderCall:
    """A campaign run that has rung and been answered: the borrower's side of the call."""

    demo: object
    call: CallSocket
    campaign_id: str
    phone: FakeSoftphone

    def agree_to_recording(self) -> None:
        self.call.say("yes")
        self.call.wait_for_transcript(3)

    def say(self, text: str, lines_expected: int = 2) -> None:
        self.call.say(text)
        self.call.wait_for_transcript(len(self.call.transcript) + lines_expected)

    def confirm_it_is_them(self) -> None:
        self.agree_to_recording()
        self.say("it's me")

    def give_the_verification_items(self) -> None:
        self.confirm_it_is_them()
        self.say(DETAILS_SAID)

    def type_the_code_from_the_text(
        self, digits: str | None = None, lines_expected: int = 2
    ) -> None:
        code = digits or _code_in(outbox_bodies(self.demo)[0])
        self.call.send({"type": "dtmf", "digits": code})
        self.call.wait_for_transcript(len(self.call.transcript) + lines_expected)

    def reach_the_overdue_statement(self) -> None:
        self.give_the_verification_items()
        self.type_the_code_from_the_text()

    def wait_for_the_server_to_hang_up(self) -> None:
        while True:
            frame = self.call.ws.receive()
            if frame.get("type") == "websocket.close":
                self._wait_for_the_server_to_finish_with_the_call()
                return
            if frame.get("bytes") is not None:
                self.call.audio_chunks += 1
            elif frame.get("text"):
                message = json.loads(frame["text"])
                self.call.messages.append(message)
                if message["type"] == "transcript":
                    self.call.transcript.append(message)

    def _wait_for_the_server_to_finish_with_the_call(self) -> None:
        """The close frame comes before the server's clean-up; leaving the socket now would make the
        test client cancel that clean-up (CancelledError on exit). The run ends only after it."""
        wait_for_run_to_end(self.demo, self.campaign_id)

    def ai_lines(self) -> list[str]:
        return self.call.spoken_texts("ai")


def _code_in(text: str) -> str:
    from tests.card_support import code_in

    return code_in(text)


@contextmanager
def reminder_call(demo, *rows: str, name: str = LOAN_CAMPAIGN_NAME) -> Iterator[ReminderCall]:
    """Creates a campaign, opens Aarav's softphone, starts the run and answers the ring."""
    demo.clock.now = TODAY_AT_TEN_UTC
    campaign_id = create_campaign(demo, *(rows or (AARAV_ROW,)), name=name)
    phone = FakeSoftphone(demo).open()
    try:
        assert start_run(demo, campaign_id).status_code == 202
        with phone.answer(phone.wait_for_ring()) as call:
            yield ReminderCall(demo, call, campaign_id, phone)
    finally:
        phone.close()


def wait_for_the_attempt_to_settle(demo) -> CallAttempt:
    wait_until(lambda: bool(settled_attempts(demo)), "the attempt to be settled")
    return settled_attempts(demo)[-1]
