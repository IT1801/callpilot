"""Nothing about the loan is spoken, sent, recorded or logged before the passcode is entered.

Modelled on test_passcode_never_recorded: each path runs a whole outbound call, snapshots everything
the app wrote down or sent anywhere, and checks the snapshot for the loan's secrets.
"""

import dataclasses
import json
import re
from dataclasses import dataclass, field

import pytest
from sqlmodel import Session, select

import callpilot.app as app_module
from callpilot.audit.trail import AuditEvent
from callpilot.conversation.models import Turn
from callpilot.conversation.session import CallSession
from callpilot.conversation.summary import template_narrative
from callpilot.escalation.models import Escalation, EscalationReason
from callpilot.verification import passcode
from callpilot.voice.fake_brain import demo_reply
from tests.card_support import FIRST_CODE, SECOND_CODE
from tests.collections_support import (
    DETAILS_SAID,
    LOAN_CAMPAIGN_NAME,
    PROMISE_SAID,
    ReminderCall,
    dump,
    outbox_bodies,
    reminder_call,
)
from tests.support import capture_logs, let_pipeline_settle, wait_until

BANNED_WORDS = ["loan", "overdue", "payment", "EMI", "due", "recovery"]
SECRETS: dict[str, re.Pattern] = {
    **{f"the word {word}": re.compile(rf"\b{word}\b", re.IGNORECASE) for word in BANNED_WORDS},
    "the amount 36,900": re.compile(r"(?<!\d)36,900(?!\d)"),
    "the amount 36900 (or 36900.00)": re.compile(r"(?<!\d)36900(?!\d)"),
    "the date 2026-11-05": re.compile(r"2026-11-05"),
    "the date 5 November 2026": re.compile(r"\b0?5 November 2026\b", re.IGNORECASE),
    "the loan id": re.compile(r"loan-cust-aarav", re.IGNORECASE),
    "the campaign name": re.compile(re.escape(LOAN_CAMPAIGN_NAME), re.IGNORECASE),
}
SAMPLE_LEAKS = {
    "the word loan": "your loan",
    "the word overdue": "an overdue amount",
    "the word payment": "make a payment",
    "the word EMI": "your EMI",
    "the word due": "it is due",
    "the word recovery": "recovery team",
    "the amount 36,900": "₹36,900",
    "the amount 36900 (or 36900.00)": "36900.00",
    "the date 2026-11-05": "2026-11-05",
    "the date 5 November 2026": "5 November 2026",
    "the loan id": "loan-cust-aarav",
    "the campaign name": LOAN_CAMPAIGN_NAME,
}


PLACES = [
    "turns",
    "audit rows",
    "logs",
    "socket messages",
    "spoken text",
    "model system prompts and tool lists",
    "model contexts",
    "model runs",
    "outbox bodies",
    "narrator input",
    "escalation reason, summary and next step",
]


@dataclass
class Recorded:
    """Everything the app wrote down or sent anywhere during one call, as text per place."""

    places: dict[str, str] = field(default_factory=dict)


class Capture:
    """The things only a test can see: model prompts and tools, model runs, narrator input."""

    def __init__(self) -> None:
        self.logs: list[str] = []
        self.model_prompts_and_tools: list[str] = []
        self.model_runs: list[str] = []
        self.narrator_input: list[str] = []

    def brain(self, messages, tool_names):
        self.model_runs.append(
            json.dumps(
                {"messages": messages, "tools": list(tool_names)}, default=str, ensure_ascii=False
            )
        )
        return demo_reply(messages, tool_names)


@pytest.fixture
def leak_app(make_shared_loop_app, monkeypatch):
    capture = Capture()
    codes = iter([FIRST_CODE, SECOND_CODE])
    monkeypatch.setattr(passcode.secrets, "randbelow", lambda limit: int(next(codes, SECOND_CODE)))

    async def recording_narrator(context):
        capture.narrator_input.append(
            json.dumps(dataclasses.asdict(context), default=str, ensure_ascii=False)
        )
        return template_narrative(context)

    monkeypatch.setattr(app_module, "build_narrator", lambda _settings: recording_narrator)
    original_ask_llm = CallSession.ask_llm

    def recording_ask_llm(session):
        reply = original_ask_llm(session)
        capture.model_prompts_and_tools.append(
            json.dumps(
                {
                    "system_prompt": reply.system_prompt,
                    "tools": [dataclasses.asdict(tool) for tool in reply.tools],
                },
                ensure_ascii=False,
            )
        )
        return reply

    monkeypatch.setattr(CallSession, "ask_llm", recording_ask_llm)
    demo = make_shared_loop_app(llm_brain=capture.brain)
    capture.logs = capture_logs()
    demo.capture = capture
    return demo


def snapshot(demo, reminder: ReminderCall) -> Recorded:
    capture = demo.capture
    with Session(demo.engine) as db:
        escalations = [
            [row.reason_text, row.ai_summary, row.suggested_next_step]
            for row in db.exec(select(Escalation))
        ]
        turns, audit = dump(db.exec(select(Turn))), dump(db.exec(select(AuditEvent)))
    llm = demo.services.llm
    return Recorded(
        {
            "turns": turns,
            "audit rows": audit,
            "logs": "\n".join(capture.logs),
            "socket messages": json.dumps(reminder.call.messages, ensure_ascii=False),
            "spoken text": " ".join(demo.services.tts.spoken_texts),
            "model system prompts and tool lists": "\n".join(capture.model_prompts_and_tools),
            "model contexts": json.dumps(
                [frame.context.messages for frame in llm.received_contexts],
                default=str,
                ensure_ascii=False,
            ),
            "model runs": "\n".join(capture.model_runs),
            "outbox bodies": json.dumps(outbox_bodies(demo), ensure_ascii=False),
            "narrator input": "\n".join(capture.narrator_input),
            "escalation reason, summary and next step": json.dumps(escalations, ensure_ascii=False),
        }
    )


def assert_nowhere(recorded: Recorded, secrets: dict[str, re.Pattern] = SECRETS) -> None:
    for place, text in recorded.places.items():
        for name, pattern in secrets.items():
            assert not pattern.search(text), f"{name} found in {place}"


def settle(reminder: ReminderCall) -> None:
    let_pipeline_settle()
    reminder.call.wait_for_pong(8000 + len(reminder.call.messages))


def escalation_reason(demo) -> EscalationReason:
    wait_until(lambda: _escalations(demo), "the escalation to be created")
    return _escalations(demo)[0].reason


def _escalations(demo) -> list[Escalation]:
    with Session(demo.engine) as db:
        return list(db.exec(select(Escalation)))


def let_the_code_expire(demo, reminder: ReminderCall) -> None:
    reminder.call.wait_for_audio()
    let_pipeline_settle()
    demo.clock.advance(minutes=5)
    reminder.call.wait_for_transcript(len(reminder.call.transcript) + 1)


# --- the paths, each run to the point where it ends or the passcode is about to be typed ---


def happy_path_before_the_keypad(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        settle(reminder)
        return snapshot(demo, reminder)


def consent_refused_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.call.say("no")
        reminder.call.wait_for_transcript(3)
        assert escalation_reason(demo) is EscalationReason.CONSENT_REFUSED
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def not_available_path(answer: str):
    def run(demo) -> Recorded:
        with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
            reminder.agree_to_recording()
            reminder.say(answer)
            reminder.wait_for_the_server_to_hang_up()
            assert "another time" in reminder.ai_lines()[-1]
            return snapshot(demo, reminder)

    return run


def details_mismatch_path(said: str):
    def run(demo) -> Recorded:
        with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
            reminder.confirm_it_is_them()
            reminder.say(said)
            assert escalation_reason(demo) is EscalationReason.VERIFICATION_FAILED
            reminder.wait_for_the_server_to_hang_up()
            return snapshot(demo, reminder)

    return run


def wrong_passcode_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        reminder.type_the_code_from_the_text(digits="264073")
        assert escalation_reason(demo) is EscalationReason.VERIFICATION_FAILED
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def double_expiry_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        let_the_code_expire(demo, reminder)
        reminder.say("yes")
        let_the_code_expire(demo, reminder)
        assert escalation_reason(demo) is EscalationReason.PASSCODE_EXPIRED
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def asking_for_a_person_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("can I speak to a person please")
        assert escalation_reason(demo) is EscalationReason.HUMAN_REQUESTED
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def asking_a_person_while_waiting_for_the_code_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        reminder.say("I would rather talk to a person")
        assert escalation_reason(demo) is EscalationReason.HUMAN_REQUESTED
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def asking_what_it_is_about_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("what is this call about")
        reminder.say("tell me what this is regarding")
        settle(reminder)
        return snapshot(demo, reminder)


def wrong_number_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.agree_to_recording()
        reminder.say("wrong number")
        reminder.wait_for_the_server_to_hang_up()
        assert reminder.ai_lines()[-1] == "I'm sorry for the mix-up. Goodbye."
        return snapshot(demo, reminder)


def asking_why_before_saying_who_they_are_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.agree_to_recording()
        reminder.say("why are you calling")
        assert reminder.ai_lines()[-1] == (
            "I can share that once I've confirmed I'm speaking with Aarav."
        )
        reminder.say("tell me what this call is about")
        reminder.say("she's out right now")
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def asking_why_while_waiting_for_the_code_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        reminder.say("why are you calling me")
        assert reminder.ai_lines()[-1] == (
            "I can share that once I've confirmed I'm speaking with Aarav."
        )
        settle(reminder)
        return snapshot(demo, reminder)


def unclear_answer_twice_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.agree_to_recording()
        reminder.say("hmm")
        reminder.say("hmm")
        reminder.wait_for_the_server_to_hang_up()
        assert "another time" in reminder.ai_lines()[-1]
        return snapshot(demo, reminder)


def dispute_before_verification_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("I dispute this")
        assert "A person will review it" in reminder.ai_lines()[-1]
        reminder.say("no thanks")
        reminder.wait_for_the_server_to_hang_up()
        return snapshot(demo, reminder)


def stop_calling_while_waiting_for_the_code_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        reminder.say("stop calling me")
        assert "You won't receive more reminder calls" in reminder.ai_lines()[-1]
        settle(reminder)
        return snapshot(demo, reminder)


def passcode_typed_after_a_dispute_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        reminder.say("I dispute this")
        reminder.type_the_code_from_the_text()
        settle(reminder)
        return snapshot(demo, reminder)


def hang_up_after_a_stop_request_path(demo) -> Recorded:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.confirm_it_is_them()
        reminder.say("don't call me again")
        settle(reminder)
        return snapshot(demo, reminder)


PATHS = {
    "the happy path just before the correct keypad entry": happy_path_before_the_keypad,
    "consent refused": consent_refused_path,
    "not available": not_available_path("she's out right now"),
    "wrong number": wrong_number_path,
    "asks why before saying who they are": asking_why_before_saying_who_they_are_path,
    "asks why while waiting for the code": asking_why_while_waiting_for_the_code_path,
    "an unclear answer twice": unclear_answer_twice_path,
    "a third party": not_available_path("I'm his wife"),
    "a dispute before verification": dispute_before_verification_path,
    "stop calling while waiting for the code": stop_calling_while_waiting_for_the_code_path,
    "a passcode typed after a dispute": passcode_typed_after_a_dispute_path,
    "a stop request then hanging up": hang_up_after_a_stop_request_path,
    "date of birth mismatch": details_mismatch_path(
        "my date of birth is 1990-01-01 and the last four digits are 4821"
    ),
    "digits mismatch": details_mismatch_path(
        "my date of birth is 1988-04-12 and the last four digits are 0000"
    ),
    "wrong passcode": wrong_passcode_path,
    "double expiry": double_expiry_path,
    "asking for a person before verifying": asking_for_a_person_path,
    "asking for a person while waiting for the code": asking_a_person_while_waiting_for_the_code_path,
    "asking what the call is about after saying who they are": asking_what_it_is_about_path,
}


@pytest.mark.parametrize("path", list(PATHS))
def test_before_the_passcode_nothing_about_the_loan_is_anywhere_on_this_path(leak_app, path):
    recorded = PATHS[path](leak_app)

    assert_nowhere(recorded)


def test_the_places_searched_are_all_filled_in_by_the_happy_path(leak_app):
    recorded = happy_path_before_the_keypad(leak_app)

    empty = [place for place, text in recorded.places.items() if not text.strip("[]\n ")]
    assert empty == ["narrator input", "escalation reason, summary and next step"]
    assert "May I speak with Aarav" in recorded.places["spoken text"]
    assert "passcode" in recorded.places["outbox bodies"]
    assert "answer_right_party" in recorded.places["model system prompts and tool lists"]
    assert "collect_verification" in recorded.places["model runs"]


def test_the_failure_paths_fill_in_the_escalation_and_the_narrator_input(leak_app):
    recorded = wrong_passcode_path(leak_app)

    assert "could not be verified" in recorded.places["escalation reason, summary and next step"]
    assert '"outbound": null' in recorded.places["narrator input"]


def test_the_narrator_is_never_given_the_outbound_block_with_the_campaign_even_after_t2(
    leak_app,
):
    with reminder_call(leak_app, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(PROMISE_SAID)
        reminder.say("I want to speak to a person")
        escalation_reason(leak_app)
        reminder.wait_for_the_server_to_hang_up()

    [narrator_input] = leak_app.capture.narrator_input
    assert json.loads(narrator_input)["outbound"] is None
    assert LOAN_CAMPAIGN_NAME not in narrator_input
    with Session(leak_app.engine) as db:
        stored = db.exec(select(Escalation)).one().handover["outbound"]
    assert stored["campaign_name"] == LOAN_CAMPAIGN_NAME
    assert stored["overdue_amount_label"] == "₹36,900"
    assert stored["is_verified_for_loan"] is True


# --- the check itself has teeth ---


@pytest.mark.parametrize("place", PLACES)
def test_the_check_would_notice_a_leak_in_every_place_it_searches(leak_app, place):
    recorded = happy_path_before_the_keypad(leak_app)
    assert_nowhere(recorded)

    for name, leak in SAMPLE_LEAKS.items():
        leaked = Recorded({**recorded.places, place: recorded.places[place] + f"\n{leak}"})
        with pytest.raises(AssertionError, match=re.escape(place)):
            assert_nowhere(leaked)
        assert name


def test_the_check_names_which_secret_leaked():
    recorded = Recorded({"turns": "hello", "logs": "the overdue amount"})

    with pytest.raises(AssertionError, match="the word overdue found in logs"):
        assert_nowhere(recorded)


def test_the_check_does_not_trip_on_words_that_only_contain_a_banned_word():
    recorded = Recorded({"turns": "duet residual procedure unduly lonely 136900 1369000"})

    assert_nowhere(recorded)


# --- the snapshot point is meaningful ---


def test_after_the_passcode_the_overdue_statement_is_spoken_and_the_same_check_then_finds_it(
    leak_app,
):
    with reminder_call(leak_app, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        settle(reminder)
        before = snapshot(leak_app, reminder)
        reminder.type_the_code_from_the_text()
        reminder.say(PROMISE_SAID)
        settle(reminder)
        after = snapshot(leak_app, reminder)

    assert_nowhere(before)
    assert "₹36,900" in after.places["spoken text"]
    assert "5 November 2026" in after.places["spoken text"]
    for place in ("turns", "socket messages", "spoken text"):
        with pytest.raises(AssertionError, match=place):
            assert_nowhere(Recorded({place: after.places[place]}))
    prompts = "model system prompts and tool lists"
    with pytest.raises(AssertionError, match=prompts):
        assert_nowhere(Recorded({prompts: after.places[prompts]}))


def test_after_the_passcode_the_model_is_told_the_overdue_facts_for_the_first_time(leak_app):
    with reminder_call(leak_app, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.give_the_verification_items()
        before_prompts = list(leak_app.capture.model_prompts_and_tools)
        reminder.type_the_code_from_the_text()
        reminder.say(PROMISE_SAID)
        settle(reminder)

    after_prompts = leak_app.capture.model_prompts_and_tools[len(before_prompts) :]
    assert not any(SECRETS["the word overdue"].search(prompt) for prompt in before_prompts)
    assert any("₹36,900" in prompt and "propose_promise" in prompt for prompt in after_prompts)


def test_the_details_the_borrower_said_are_masked_in_the_recorded_turn_before_the_passcode(
    leak_app,
):
    recorded = happy_path_before_the_keypad(leak_app)

    assert DETAILS_SAID not in recorded.places["turns"]
    assert "1988-04-12" not in recorded.places["turns"]
