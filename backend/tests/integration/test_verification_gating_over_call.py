"""Identity gating driven through the real demo call WebSocket with a scripted model."""

import json

import pytest
from sqlmodel import Session, select

from callpilot.audit.trail import AuditEvent
from callpilot.banking import account_reads
from callpilot.conversation import lines
from callpilot.conversation.models import Call, Tier, Turn
from callpilot.voice.fake_brain import FakeToolCall, demo_reply
from tests.support import (
    AARAV_DATE_OF_BIRTH,
    AARAV_LAST_FOUR,
    CallSocket,
    demo_call,
    let_pipeline_settle,
    wait_until,
)

REFUSAL = "That action is not available right now."
AARAV_BALANCE = "₹1,24,350.50"
DIYA_BALANCE = "₹48,200.00"
ACCOUNT_TOOL_NAMES = {"get_balance", "get_recent_transactions", "get_next_emi"}
BEFORE_VERIFICATION_TOOL_NAMES = [
    "collect_verification",
    "start_card_block",
    "request_human",
    "decline_out_of_scope",
]
RIGHT_DETAILS = {"date_of_birth": AARAV_DATE_OF_BIRTH, "account_last_four": AARAV_LAST_FOUR}
WRONG_DATE = {"date_of_birth": "1990-01-01", "account_last_four": AARAV_LAST_FOUR}
WRONG_DIGITS = {"date_of_birth": AARAV_DATE_OF_BIRTH, "account_last_four": "0000"}
AFTER_CONSENT_LINES = 3


@pytest.fixture
def banking_reads(monkeypatch) -> list[str]:
    """Names of the banking read functions that actually ran."""
    ran: list[str] = []
    for name in ("get_available_balance_paise", "get_recent_transactions", "get_next_emi"):
        original = getattr(account_reads, name)

        def spy(*args, _original=original, _name=name, **kwargs):
            ran.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(account_reads, name, spy)
    return ran


def agree_to_recording(call: CallSocket) -> None:
    call.say("yes")
    call.wait_for_transcript(AFTER_CONSENT_LINES)


def ask(call: CallSocket, text: str, expect_lines: int) -> None:
    call.say(text)
    call.wait_for_transcript(len(call.transcript) + expect_lines)


def tool_results(demo_app) -> list[dict]:
    messages = demo_app.services.llm.received_contexts[-1].context.messages
    return [json.loads(m["content"]) for m in messages if m.get("role") == "tool"]


def stored_call(demo_app) -> Call:
    with Session(demo_app.engine) as db:
        return db.exec(select(Call)).one()


def audit_rows(demo_app) -> list[AuditEvent]:
    with Session(demo_app.engine) as db:
        return list(db.exec(select(AuditEvent).where(AuditEvent.kind == "verification.result")))


def stored_turn_texts(demo_app) -> list[str]:
    with Session(demo_app.engine) as db:
        return [t.text for t in db.exec(select(Turn).order_by(Turn.id))]


def everything_said(call: CallSocket) -> str:
    return " ".join(line["text"] for line in call.transcript)


# --- before verification ---


@pytest.mark.parametrize(
    "tool",
    [
        FakeToolCall("get_balance"),
        FakeToolCall("get_recent_transactions"),
        FakeToolCall("get_next_emi"),
        FakeToolCall("get_balance", {"customer_id": "cust-diya"}),
    ],
    ids=["balance", "transactions", "emi", "balance-for-another-customer"],
)
def test_an_account_tool_called_before_verification_is_refused_and_banking_is_never_read(
    make_demo_app, banking_reads, tool
):
    demo_app = make_demo_app(llm_replies=[tool, "I can help once you are verified."])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance", expect_lines=2)

        assert banking_reads == []
        assert tool_results(demo_app) == [{"error": REFUSAL}]
        assert AARAV_BALANCE not in everything_said(call)


def test_a_made_up_function_name_is_refused_and_banking_is_never_read(make_demo_app, banking_reads):
    demo_app = make_demo_app(
        llm_replies=[FakeToolCall("transfer_funds", {"amount": "5000"}), "I can't do that."]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "transfer five thousand rupees", expect_lines=2)

        assert tool_results(demo_app) == [{"error": REFUSAL}]
        assert banking_reads == []


def test_the_model_is_offered_only_the_verification_and_handover_tools_before_verification(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=["Please verify first."])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance", expect_lines=2)

        assert demo_app.services.llm.offered_tool_names == [BEFORE_VERIFICATION_TOOL_NAMES]


def test_no_customer_name_or_account_data_is_in_the_prompt_before_verification(make_demo_app):
    demo_app = make_demo_app(llm_replies=["Please verify first."])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance", expect_lines=2)

        context = demo_app.services.llm.received_contexts[0].context
        system_prompts = " ".join(m["content"] for m in context.messages if m["role"] == "system")
        for private in ("Aarav", "Mehta", "4821", "1988", "98765", AARAV_BALANCE, "cust-aarav"):
            assert private not in system_prompts


def test_asking_about_the_account_before_verification_gets_the_ask_for_both_items_line(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification")])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == lines.ASK_FOR_BOTH_ITEMS
        assert stored_call(demo_app).tier is Tier.T0


def test_the_agent_does_not_reveal_the_customer_or_the_account_before_verification(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance and who am I", expect_lines=2)

        said = everything_said(call)
        for private in ("Aarav", "Mehta", AARAV_BALANCE, "4821"):
            assert private not in said


# --- passing ---


def test_giving_both_matching_items_verifies_the_caller_and_moves_the_call_to_tier_t1(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == lines.VERIFIED
        wait_until(lambda: stored_call(demo_app).tier is Tier.T1, "the call to show tier T1")


def test_the_spoken_verified_line_is_exactly_the_fixed_wording(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        wait_until(lambda: lines.VERIFIED in demo_app.services.tts.spoken_texts, "speech")


def test_the_model_is_offered_the_account_tools_only_after_verification(make_demo_app):
    demo_app = make_demo_app(
        llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS), "Here you go."]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        ask(call, "and my balance please", expect_lines=2)

        before, after = demo_app.services.llm.offered_tool_names
        assert ACCOUNT_TOOL_NAMES.isdisjoint(before)
        assert ACCOUNT_TOOL_NAMES <= set(after)


def test_a_verified_caller_reading_the_balance_with_a_customer_id_from_the_model_gets_their_own(
    make_demo_app, banking_reads
):
    demo_app = make_demo_app(
        llm_replies=[
            FakeToolCall("collect_verification", RIGHT_DETAILS),
            FakeToolCall("get_balance", {"customer_id": "cust-diya"}),
            "Your balance is read out.",
        ]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        ask(call, "and my balance please", expect_lines=2)

        assert tool_results(demo_app)[-1] == {"available_balance": AARAV_BALANCE}
        assert banking_reads == ["get_available_balance_paise"]


# --- failing ---


@pytest.mark.parametrize("details", [WRONG_DATE, WRONG_DIGITS], ids=["date-wrong", "digits-wrong"])
def test_either_item_wrong_makes_the_agent_hand_over_and_the_call_stays_at_tier_t0(
    make_demo_app, details
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", details)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == lines.COULD_NOT_VERIFY
    assert stored_call(demo_app).tier is Tier.T0


def hear_a_failed_verification(make_demo_app, details: dict) -> tuple[list[str], list[str]]:
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", details)])
    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        spoken_aloud = demo_app.services.tts.spoken_texts
        wait_until(lambda: lines.COULD_NOT_VERIFY in spoken_aloud, "speech synthesis")
        return call.spoken_texts("ai")[2:], spoken_aloud[2:]


def test_the_caller_hears_exactly_the_same_thing_whichever_item_was_wrong(make_demo_app):
    wrong_date = hear_a_failed_verification(make_demo_app, WRONG_DATE)
    wrong_digits = hear_a_failed_verification(make_demo_app, WRONG_DIGITS)

    assert wrong_date == wrong_digits == ([lines.COULD_NOT_VERIFY], [lines.COULD_NOT_VERIFY])


@pytest.mark.parametrize("details", [WRONG_DATE, WRONG_DIGITS], ids=["date-wrong", "digits-wrong"])
def test_after_a_failed_verification_the_model_is_never_consulted_again(make_demo_app, details):
    demo_app = make_demo_app(
        llm_replies=[
            FakeToolCall("collect_verification", details),
            FakeToolCall("get_balance"),
            "Your balance is ₹1,24,350.50",
        ]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        consulted_before = len(demo_app.services.llm.received_contexts)

        call.say("what is my balance then?")
        call.say("my details are 1988-04-12 and 4821")
        let_pipeline_settle()

        assert len(demo_app.services.llm.received_contexts) == consulted_before
        assert AARAV_BALANCE not in everything_said(call)
    assert len(audit_rows(demo_app)) == 1
    assert stored_call(demo_app).tier is Tier.T0


def test_after_a_failed_verification_the_model_is_offered_no_tools_at_all(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", WRONG_DATE)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)

        offered_ever = {n for names in demo_app.services.llm.offered_tool_names for n in names}
        assert ACCOUNT_TOOL_NAMES.isdisjoint(offered_ever)


# --- can't make out ---


def test_unreadable_answers_are_asked_again_without_a_failure_and_the_call_can_still_verify(
    make_demo_app,
):
    unreadable = {"date_of_birth": "umm", "account_last_four": "4"}
    demo_app = make_demo_app(
        llm_replies=[
            FakeToolCall("collect_verification", unreadable),
            FakeToolCall("collect_verification", unreadable),
            FakeToolCall("collect_verification", unreadable),
            FakeToolCall("collect_verification", RIGHT_DETAILS),
        ]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        for _ in range(3):
            ask(call, "mumble mumble", expect_lines=2)
        assert audit_rows(demo_app) == []
        ask(call, "ok, the real details", expect_lines=2)

        assert call.spoken_texts("ai")[-4:] == [lines.REPEAT_BOTH_ITEMS] * 3 + [lines.VERIFIED]
    assert [row.details["result"] for row in audit_rows(demo_app)] == ["passed"]


# --- audit and privacy ---


def test_a_verification_result_is_audited_with_items_checked_and_ist_time_but_no_values(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
    [row] = audit_rows(demo_app)

    assert row.details == {
        "result": "passed",
        "items_checked": "date_of_birth,account_last_four",
    }
    assert row.occurred_at_ist == "2026-03-02T15:30:00+05:30"
    assert row.call_id == stored_call(demo_app).id


def test_the_stored_transcript_masks_values_the_caller_volunteered_before_verification(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "balance please, born 12 April 1988, last four 4821", expect_lines=2)
    stored = " ".join(stored_turn_texts(demo_app))

    assert "1988" not in stored and "4821" not in stored
    assert "balance please" in stored


def test_the_stored_transcript_masks_values_said_while_the_agent_is_collecting(make_demo_app):
    demo_app = make_demo_app(
        llm_replies=[
            FakeToolCall("collect_verification", {"account_last_four": AARAV_LAST_FOUR}),
            FakeToolCall("collect_verification", RIGHT_DETAILS),
        ]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "the last four are 4821", expect_lines=2)
        ask(call, "I was born on 12 April 1988", expect_lines=2)
    stored = stored_turn_texts(demo_app)

    assert "••••" in stored
    assert "1988" not in " ".join(stored) and "4821" not in " ".join(stored)


def test_the_stored_transcript_masks_values_said_after_a_failed_verification(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", WRONG_DATE)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        call.say("let me try again, 12 April 1988 and 4821")
        wait_until(lambda: len(stored_turn_texts(demo_app)) >= 5, "the late utterance to be stored")
    stored = " ".join(stored_turn_texts(demo_app))

    assert "1988" not in stored and "4821" not in stored


def test_the_caller_transcript_sent_to_the_browser_is_masked_like_the_stored_one(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "born 12 April 1988, last four 4821", expect_lines=2)

        assert "1988" not in everything_said(call) and "4821" not in everything_said(call)


# --- answers over the whole call, using the demo stand-in model ---


def verify_with_demo_brain(call: CallSocket) -> None:
    agree_to_recording(call)
    ask(call, "my date of birth is 12 April 1988 and the last four digits are 4821", 2)
    assert call.spoken_texts("ai")[-1] == lines.VERIFIED


def test_a_verified_caller_hears_the_balance_in_indian_rupees(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "what is my balance?", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == f"Your available balance is {AARAV_BALANCE}."


def test_a_verified_caller_hears_the_last_three_transactions_then_an_offer_of_more(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "read my recent transactions", expect_lines=2)

        spoken = call.spoken_texts("ai")[-1]
        assert "27 February 2026, Swiggy order, ₹549.00 debit." in spoken
        assert "25 February 2026, Salary credit, ₹85,000.00 credit." in spoken
        assert "22 February 2026, Electricity bill, ₹1,840.50 debit." in spoken
        assert "ATM withdrawal" not in spoken
        assert spoken.endswith("Would you like to hear more?")


def test_asking_for_more_reads_two_further_transactions_and_no_sixth(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "read my recent transactions", expect_lines=2)
        ask(call, "yes read more transactions", expect_lines=2)

        spoken = call.spoken_texts("ai")[-1]
        assert "ATM withdrawal" in spoken and "UPI from Neha Mehta" in spoken
        assert "Amazon purchase" not in spoken and "Swiggy" not in spoken


def test_a_verified_caller_hears_the_next_emi_date_and_amount(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "when is my emi due?", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == "Your next EMI of ₹18,450.00 is due on 5 March 2026."


def test_a_verified_caller_with_no_loan_hears_there_is_no_emi_due(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app, "cust-rohan") as call:
        agree_to_recording(call)
        ask(call, "my date of birth is 5 January 1985 and the last four digits are 2095", 2)
        ask(call, "when is my emi due?", expect_lines=2)

        assert "no active loan" in call.spoken_texts("ai")[-1]


def test_a_verified_caller_with_no_transactions_is_told_there_are_none(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app, "cust-rohan") as call:
        agree_to_recording(call)
        ask(call, "my date of birth is 5 January 1985 and the last four digits are 2095", 2)
        ask(call, "show my recent transactions", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == "There are no transactions to read."


def test_an_unrelated_question_gets_the_fixed_cannot_help_line_offering_a_person(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "what is the weather today?", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == lines.CANNOT_HELP_OFFER_PERSON


def test_asking_for_a_person_gets_the_fixed_connecting_line_and_ends_the_model_conversation(
    make_demo_app,
):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "let me speak to a person", expect_lines=2)
        consulted = len(demo_app.services.llm.received_contexts)
        call.say("what is my balance?")
        let_pipeline_settle()

        assert call.spoken_texts("ai")[-1] == lines.CONNECTING_TO_PERSON
        assert len(demo_app.services.llm.received_contexts) == consulted


def test_one_callers_verification_does_not_carry_over_to_the_next_call(make_demo_app):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as first:
        verify_with_demo_brain(first)
    with demo_call(demo_app) as second:
        agree_to_recording(second)
        ask(second, "what is my balance?", expect_lines=2)

        assert second.spoken_texts("ai")[-1] == lines.ASK_FOR_BOTH_ITEMS
        assert AARAV_BALANCE not in everything_said(second)


# --- masking of volunteered values, in the caller's and the agent's words ---


def test_values_spoken_as_words_in_the_first_sentence_leave_nothing_readable_in_storage(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(
            call,
            "my birthday is twelve April nineteen eighty eight and digits four eight two one",
            expect_lines=2,
        )
    stored = " ".join(stored_turn_texts(demo_app)).lower()

    for readable in ("twelve", "april", "nineteen", "eighty", "four", "two one", "1988", "4821"):
        assert readable not in stored
    assert "my birthday is" in stored


def test_the_caller_turn_in_the_browser_transcript_is_masked_for_words_as_well(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "birthday twelve April nineteen eighty eight digits four eight two one", 2)

        assert "nineteen" not in everything_said(call)
        assert "eight two one" not in everything_said(call)


def test_a_caller_turn_after_a_failed_verification_is_stored_fully_masked(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", WRONG_DATE)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my details are as follows", expect_lines=2)
        call.say("hello is anyone there, what is my balance")
        wait_until(lambda: len(stored_turn_texts(demo_app)) >= 5, "the late utterance")

    assert stored_turn_texts(demo_app)[-1] == "••••"


def test_an_agent_reply_that_echoes_the_values_before_verification_is_stored_masked(make_demo_app):
    demo_app = make_demo_app(llm_replies=["Thanks, I heard 12 April 1988 and 4821."])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "hello", expect_lines=2)
    stored = " ".join(stored_turn_texts(demo_app))

    assert "1988" not in stored and "4821" not in stored
    assert "Thanks, I heard" in stored


def test_the_fixed_ask_for_the_digits_line_is_stored_untouched(make_demo_app):
    demo_app = make_demo_app(
        llm_replies=[FakeToolCall("collect_verification", {"date_of_birth": AARAV_DATE_OF_BIRTH})]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my date of birth is the first one", expect_lines=2)

    assert lines.ASK_FOR_LAST_FOUR in stored_turn_texts(demo_app)


def test_after_verification_the_agents_transaction_and_emi_dates_are_stored_readable(
    make_demo_app,
):
    demo_app = make_demo_app(llm_brain=demo_reply)

    with demo_call(demo_app) as call:
        verify_with_demo_brain(call)
        ask(call, "read my recent transactions", expect_lines=2)
        ask(call, "when is my emi due?", expect_lines=2)
    stored = " ".join(stored_turn_texts(demo_app))

    assert "27 February 2026, Swiggy order" in stored
    assert "due on 5 March 2026" in stored


# --- the cap on refused calls in one caller turn ---


def test_a_model_that_keeps_asking_for_the_balance_is_stopped_with_the_fixed_line_after_two_refusals(
    make_demo_app, banking_reads
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("get_balance")] * 6)

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance", expect_lines=2)
        let_pipeline_settle()

        assert call.spoken_texts("ai")[-1] == lines.CANNOT_HELP_OFFER_PERSON
        assert len(demo_app.services.llm.received_contexts) == 2
        assert banking_reads == []


def test_the_next_caller_turn_gets_two_fresh_refusals(make_demo_app):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("get_balance")] * 4)

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "what is my balance", expect_lines=2)
        let_pipeline_settle()
        assert len(demo_app.services.llm.received_contexts) == 2

        ask(call, "please, my balance", expect_lines=2)
        let_pipeline_settle()

        assert len(demo_app.services.llm.received_contexts) == 4
        assert call.spoken_texts("ai")[-1] == lines.CANNOT_HELP_OFFER_PERSON


def test_a_run_together_date_of_birth_in_the_first_sentence_is_not_readable_in_storage(
    make_demo_app,
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("collect_verification", RIGHT_DETAILS)])

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "balance please, born 12041988, last four 4821", expect_lines=2)
    stored = " ".join(stored_turn_texts(demo_app))

    assert "1204" not in stored and "1988" not in stored and "4821" not in stored
    assert "balance please" in stored


def test_a_garbled_date_with_valid_digits_asks_again_without_an_audit_row_then_verifies(
    make_demo_app,
):
    garbled = {
        "date_of_birth": "the twelfth of April nineteen eighty eight",
        "account_last_four": AARAV_LAST_FOUR,
    }
    demo_app = make_demo_app(
        llm_replies=[
            FakeToolCall("collect_verification", {"date_of_birth": AARAV_DATE_OF_BIRTH}),
            FakeToolCall("collect_verification", garbled),
            FakeToolCall("collect_verification", {"date_of_birth": AARAV_DATE_OF_BIRTH}),
        ]
    )

    with demo_call(demo_app) as call:
        agree_to_recording(call)
        ask(call, "my date of birth is the twelfth", expect_lines=2)
        ask(call, "the twelfth of April and my digits", expect_lines=2)
        assert call.spoken_texts("ai")[-1] == lines.REPEAT_DATE_OF_BIRTH
        assert audit_rows(demo_app) == []
        ask(call, "twelve April nineteen eighty eight", expect_lines=2)

        assert call.spoken_texts("ai")[-1] == lines.VERIFIED
    assert [row.details["result"] for row in audit_rows(demo_app)] == ["passed"]
