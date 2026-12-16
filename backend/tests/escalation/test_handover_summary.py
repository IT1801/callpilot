import asyncio
import json

import pytest
from openai import OpenAIError

from callpilot.audit.trail import AuditTrail
from callpilot.conversation import summary
from callpilot.conversation.handover_context import collect_handover_context
from callpilot.conversation.models import Speaker
from callpilot.conversation.recorder import CallDesk, OpenCall
from callpilot.conversation.states import CallState
from callpilot.conversation.summary import (
    SUMMARY_SYSTEM_PROMPT,
    ModelNarrator,
    parse_narrative,
    render_context,
    template_narrative,
)
from callpilot.conversation.tool_runner import run_tool
from callpilot.escalation.handover import HandoverContext, HandoverTurn
from callpilot.escalation.models import EscalationReason
from tests.support import AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR, FakeClock

FULL_ACCOUNT_NUMBER = "501200004821"
GOOD_REPLY = json.dumps(
    {
        "reason": "The caller asked for a person.",
        "summary": "The caller was verified. They asked about their balance, then for a person.",
        "next_step": "Ask what else they need.",
    }
)


class Bench:
    def __init__(self, engine):
        self.engine = engine
        self.clock = FakeClock()
        self.audit = AuditTrail(engine, self.clock)
        self.call: OpenCall = CallDesk(
            engine, self.clock, self.audit, lambda _event: None
        ).open_call("cust-aarav")
        self.call.session.state = CallState.T0_OPEN

    def customer_says(self, text: str) -> None:
        self.call.recorder.record_turn(self.call.session, Speaker.CUSTOMER, text)

    def agent_says(self, text: str) -> None:
        self.call.recorder.record_turn(self.call.session, Speaker.AI, text)

    def verify(self, date_of_birth: str, last_four: str):
        self.call.session.state = CallState.COLLECTING_VERIFICATION
        return run_tool(
            self.call.tool_environment,
            self.call.session,
            "collect_verification",
            {"date_of_birth": date_of_birth, "account_last_four": last_four},
        )

    def context(self, reason=EscalationReason.HUMAN_REQUESTED) -> HandoverContext:
        self.call.session.escalation_reason = reason
        return collect_handover_context(self.engine, self.audit, self.call.session)


@pytest.fixture
def bench(seeded_engine) -> Bench:
    return Bench(seeded_engine)


# --- last turns ---


def test_the_last_six_turns_are_included_oldest_first(bench):
    for number in range(1, 9):
        bench.customer_says(f"message {number}")

    texts = [turn.text for turn in bench.context().last_turns]

    assert texts == [f"message {number}" for number in range(3, 9)]


def test_a_call_with_fewer_than_six_turns_includes_all_of_them_in_order(bench):
    bench.agent_says("Welcome")
    bench.customer_says("hello")

    assert [(t.speaker, t.text) for t in bench.context().last_turns] == [
        ("ai", "Welcome"),
        ("customer", "hello"),
    ]


def test_a_call_with_no_turns_has_an_empty_last_turns_list(bench):
    assert bench.context().last_turns == ()


def test_each_last_turn_names_who_spoke(bench):
    bench.customer_says("hello")
    bench.agent_says("hi")

    assert [turn.speaker for turn in bench.context().last_turns] == ["customer", "ai"]


# --- masking in the last turns ---


def test_a_full_account_number_the_caller_said_is_masked_in_the_last_turns(bench):
    bench.customer_says(f"my account number is {FULL_ACCOUNT_NUMBER}")

    [turn] = bench.context().last_turns

    assert FULL_ACCOUNT_NUMBER not in turn.text
    assert "XXXX 4821" in turn.text


@pytest.mark.parametrize(
    "spoken",
    [
        "I was born on 12 April 1988",
        "my date of birth is 1988-04-12",
        "it is twelve April nineteen eighty eight",
        "my last four are 4821",
        "four eight two one",
    ],
)
def test_dates_of_birth_and_digits_the_caller_said_never_reach_the_last_turns(bench, spoken):
    bench.customer_says(spoken)

    [turn] = bench.context().last_turns

    for value in ("1988", "04-12", "4821", "eight two one", "12 April"):
        assert value not in turn.text


def test_turns_said_while_verifying_are_fully_masked_in_the_last_turns(bench):
    bench.call.session.state = CallState.COLLECTING_VERIFICATION
    bench.customer_says("it is 12 April 1988 and 4821")

    [turn] = bench.context().last_turns

    assert "1988" not in turn.text and "4821" not in turn.text


def test_the_agents_own_words_to_a_verified_caller_are_kept_as_spoken(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    bench.agent_says("Your available balance is ₹1,24,350.50.")

    turn = bench.context().last_turns[-1]

    assert turn.text == "Your available balance is ₹1,24,350.50."


# --- verification timeline ---


def test_a_passed_check_appears_in_the_timeline_with_its_result_and_ist_time(bench):
    bench.clock.advance(minutes=3)
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    [entry] = bench.context().verification_timeline

    assert entry.result == "passed"
    assert entry.at_ist == "2026-03-02T15:33:00+05:30"
    assert "Date of birth" in entry.check


def test_a_failed_check_appears_in_the_timeline_as_failed(bench):
    bench.verify("1990-01-01", AARAV_LAST_FOUR)

    [entry] = bench.context().verification_timeline

    assert entry.result == "failed"


def test_the_timeline_never_holds_the_values_that_were_checked(bench):
    bench.verify("1990-01-01", "9999")

    [entry] = bench.context().verification_timeline

    assert "1990" not in f"{entry}" and "9999" not in f"{entry}"


def test_a_call_with_no_checks_has_an_empty_timeline(bench):
    assert bench.context().verification_timeline == ()


def test_the_timeline_lists_checks_in_the_order_they_happened(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, "0000")
    bench.clock.advance(seconds=30)
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    entries = bench.context().verification_timeline

    assert [e.result for e in entries] == ["failed", "passed"]
    assert entries[0].at_ist < entries[1].at_ist


# --- agent actions and tier ---


def test_agent_actions_are_described_in_plain_words_in_order(bench):
    for tool in ("collect_verification", "get_balance", "get_next_emi"):
        bench.call.session.note_agent_action(tool)

    assert bench.context().agent_actions == (
        "Asked for verification details",
        "Told the caller their available balance",
        "Told the caller their next EMI due date",
    )


def test_the_same_action_repeated_straight_away_is_listed_once(bench):
    for tool in ("collect_verification", "collect_verification", "get_balance"):
        bench.call.session.note_agent_action(tool)

    assert bench.context().agent_actions == (
        "Asked for verification details",
        "Told the caller their available balance",
    )


def test_an_unknown_tool_name_is_left_out_of_the_agent_actions(bench):
    bench.call.session.note_agent_action("transfer_funds")

    assert bench.context().agent_actions == ()


def test_the_consent_the_caller_gave_is_the_first_agent_action(bench):
    from callpilot.consent.decision import ConsentStep

    bench.call.recorder.record_consent(ConsentStep.AGREED)
    bench.call.session.note_agent_action("get_balance")

    assert bench.context().agent_actions == (
        "Asked for recording consent: the caller agreed",
        "Told the caller their available balance",
    )


def test_a_refused_consent_is_the_first_agent_action(bench):
    from callpilot.consent.decision import ConsentStep

    bench.call.recorder.record_consent(ConsentStep.REFUSED)

    assert bench.context().agent_actions == ("Asked for recording consent: the caller refused",)


def test_the_context_carries_the_reason_and_the_callers_tier(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    context = bench.context(EscalationReason.UNRESOLVED)

    assert (context.reason, context.tier) == (EscalationReason.UNRESOLVED, "T1")


# --- the template summary ---


@pytest.mark.parametrize("reason", list(EscalationReason))
def test_the_template_gives_a_reason_summary_and_next_step_for_every_reason(reason):
    context = HandoverContext(reason, "T0", (), (), ())

    narrative = template_narrative(context)

    assert narrative.reason_text and narrative.ai_summary and narrative.suggested_next_step


def test_the_template_summary_mentions_the_tier_and_what_the_agent_did():
    context = HandoverContext(
        EscalationReason.HUMAN_REQUESTED, "T1", (), (), ("Told the caller their available balance",)
    )

    assert "T1" in template_narrative(context).ai_summary
    assert "Told the caller their available balance" in template_narrative(context).ai_summary


def test_the_template_suggests_verifying_the_caller_after_a_failed_verification():
    context = HandoverContext(EscalationReason.VERIFICATION_FAILED, "T0", (), (), ())

    assert "Verify the caller yourself" in template_narrative(context).suggested_next_step


def test_the_template_never_repeats_what_the_caller_said():
    context = HandoverContext(
        EscalationReason.HUMAN_REQUESTED,
        "T0",
        (HandoverTurn("customer", "my account is 501200004821"),),
        (),
        (),
    )

    assert FULL_ACCOUNT_NUMBER not in template_narrative(context).ai_summary


# --- the model-written summary ---


def narrator_returning(reply: str, **kwargs) -> tuple[ModelNarrator, list[tuple[str, str]]]:
    prompts: list[tuple[str, str]] = []

    async def complete(system_prompt: str, user_text: str) -> str:
        prompts.append((system_prompt, user_text))
        return reply

    return ModelNarrator(complete, **kwargs), prompts


def a_context() -> HandoverContext:
    return HandoverContext(EscalationReason.HUMAN_REQUESTED, "T0", (), (), ())


async def test_a_good_model_reply_becomes_the_summary():
    narrator, _ = narrator_returning(GOOD_REPLY)

    narrative = await narrator(a_context())

    assert narrative.reason_text == "The caller asked for a person."
    assert narrative.ai_summary.startswith("The caller was verified.")
    assert narrative.suggested_next_step == "Ask what else they need."


async def test_a_reply_wrapped_in_a_json_code_fence_is_still_understood():
    narrator, _ = narrator_returning(f"```json\n{GOOD_REPLY}\n```")

    narrative = await narrator(a_context())

    assert narrative.suggested_next_step == "Ask what else they need."


async def test_a_full_account_number_the_model_writes_is_masked_before_it_is_shown():
    reply = json.dumps(
        {
            "reason": "Caller gave account 501200004821.",
            "summary": f"The caller read out {FULL_ACCOUNT_NUMBER}. They want a person.",
            "next_step": "Call back.",
        }
    )
    narrator, _ = narrator_returning(reply)

    narrative = await narrator(a_context())

    shown = f"{narrative.reason_text} {narrative.ai_summary} {narrative.suggested_next_step}"
    assert FULL_ACCOUNT_NUMBER not in shown
    assert "XXXX 4821" in narrative.ai_summary


@pytest.mark.parametrize(
    "reply",
    [
        "not json at all",
        "[]",
        json.dumps({"reason": "x", "summary": "y"}),
        json.dumps({"reason": "x", "summary": "  ", "next_step": "z"}),
        json.dumps({"reason": None, "summary": "y", "next_step": "z"}),
    ],
    ids=["not-json", "not-an-object", "missing-field", "blank-field", "null-field"],
)
async def test_an_unusable_model_reply_falls_back_to_the_template(reply):
    narrator, _ = narrator_returning(reply)

    narrative = await narrator(a_context())

    assert narrative == template_narrative(a_context())


async def test_a_model_provider_error_falls_back_to_the_template():
    async def failing(_system_prompt: str, _user_text: str) -> str:
        raise OpenAIError("provider down")

    narrative = await ModelNarrator(failing)(a_context())

    assert narrative == template_narrative(a_context())


async def test_a_model_that_takes_too_long_falls_back_to_the_template():
    async def slow(_system_prompt: str, _user_text: str) -> str:
        await asyncio.sleep(5)
        return GOOD_REPLY

    narrator = ModelNarrator(slow, timeout_seconds=0.02)

    narrative = await asyncio.wait_for(narrator(a_context()), 2)

    assert narrative == template_narrative(a_context())


async def test_the_model_is_given_eight_seconds_by_default(monkeypatch):
    seen: list[float] = []
    real_wait_for = asyncio.wait_for

    async def spy(awaitable, timeout):
        seen.append(timeout)
        return await real_wait_for(awaitable, timeout)

    monkeypatch.setattr(summary.asyncio, "wait_for", spy)
    narrator, _ = narrator_returning(GOOD_REPLY)

    await narrator(a_context())

    assert seen == [8]


# --- what the model is allowed to see ---


async def test_the_model_prompt_holds_no_name_account_birth_date_or_digits_the_caller_said(bench):
    bench.agent_says("Welcome to Nova Bank.")
    bench.customer_says("yes")
    bench.customer_says("I am Aarav Mehta, born 12 April 1988")
    bench.customer_says(f"account {FULL_ACCOUNT_NUMBER}, last four 4821")
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    bench.customer_says("my date of birth is 12/04/1988 and the digits are 4 8 2 1")
    bench.customer_says("please get me a person")
    narrator, prompts = narrator_returning(GOOD_REPLY)

    await narrator(bench.context())

    [(system_prompt, user_text)] = prompts
    everything_the_model_sees = f"{system_prompt}\n{user_text}"
    for private in (
        FULL_ACCOUNT_NUMBER,
        "4821",
        "1988",
        "12 April",
        "12/04",
        "4 8 2 1",
        "98765",
        "cust-aarav",
        "501200",
    ):
        assert private not in everything_the_model_sees


def test_the_model_prompt_does_not_name_the_customer(bench):
    bench.customer_says("hello")
    bench.call.session.note_agent_action("get_balance")

    prompt = render_context(bench.context())

    assert "Aarav" not in prompt and "Mehta" not in prompt


def test_the_model_is_told_never_to_write_account_numbers_or_digits():
    assert "Never write account numbers, dates of birth or digits" in SUMMARY_SYSTEM_PROMPT


def test_the_rendered_prompt_lists_reason_tier_checks_actions_and_turns_oldest_first():
    from callpilot.escalation.handover import VerificationTimelineEntry

    context = HandoverContext(
        EscalationReason.UNRESOLVED,
        "T1",
        (HandoverTurn("customer", "first"), HandoverTurn("ai", "second")),
        (VerificationTimelineEntry("DOB and digits", "passed", "2026-03-02T15:30:00+05:30"),),
        ("Read out recent transactions",),
    )

    prompt = render_context(context)

    assert "unresolved" in prompt
    assert "Verification tier: T1" in prompt
    assert "DOB and digits: passed at 2026-03-02T15:30:00+05:30" in prompt
    assert "Read out recent transactions" in prompt
    assert prompt.index("customer: first") < prompt.index("ai: second")


def test_parse_narrative_trims_whitespace_around_each_field():
    narrative = parse_narrative(
        json.dumps(
            {"reason": "  r ", "summary": " One sentence. Two sentences.\n", "next_step": "\tn"}
        )
    )

    assert (narrative.reason_text, narrative.ai_summary, narrative.suggested_next_step) == (
        "r",
        "One sentence. Two sentences.",
        "n",
    )
