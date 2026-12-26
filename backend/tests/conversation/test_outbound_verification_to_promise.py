"""An outbound call verifies the borrower, speaks the overdue facts only after the passcode, and records a promise only on a code-read yes."""

from datetime import date

import pytest

from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.promise import PromiseDraft
from callpilot.conversation.session import RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action, Tier
from tests.collections_support import OutboundBench

BANNED_WORDS = ("loan", "overdue", "payment", "emi", "due", "recovery")
OVERDUE_STATEMENT = (
    "Our records show an overdue amount of ₹36,900 on your Nova Bank loan, "
    "outstanding since 5 November 2026. Would you be able to make a payment, and when?"
)
READ_BACK = (
    "Just to confirm: you will pay ₹5,000 on 10 January 2027. Is that right? Please say yes or no."
)
THANKS = "Thank you. I've noted that you will pay ₹5,000 on 10 January 2027. Goodbye."


# --- verification and the passcode: nothing about the loan yet ---


def test_matching_date_of_birth_and_digits_send_a_passcode_and_not_a_verified_greeting(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.confirm_it_is_them()

    outcome = bench.verify()

    assert outcome.say == lines.SENDING_PASSCODE
    assert bench.session.state is CallState.AWAITING_PASSCODE


def test_an_outbound_call_never_sits_at_t1_verified(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.confirm_it_is_them()
    bench.verify()

    assert bench.session.state is not CallState.T1_VERIFIED
    assert bench.session.tier is Tier.T1


def test_no_account_read_is_offered_to_the_model_while_waiting_for_the_passcode(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    offered = {tool.name for tool in bench.session.offered_tools()}

    assert offered == {
        "resend_passcode",
        "record_contact_request",
        "ask_call_purpose",
        "request_human",
        "outbound_decline",
    }


def test_the_passcode_text_does_not_mention_a_loan_an_amount_or_a_payment(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    [(_customer, _phone, body)] = bench.texts

    assert not any(word in body.lower().split() for word in BANNED_WORDS)
    assert "36" not in body.replace(bench.last_code(), "")
    assert "₹" not in body


def test_the_overdue_facts_are_not_fetched_before_the_passcode_passes(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    assert bench.link.facts_fetched == 0
    assert bench.session.promise is None


def test_a_wrong_passcode_ends_verification_without_ever_fetching_the_overdue_facts(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    reply = bench.enter("000000")

    assert reply.text == lines.COULD_NOT_VERIFY
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.link.facts_fetched == 0


def test_a_date_of_birth_mismatch_ends_verification_without_a_passcode(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.confirm_it_is_them()

    outcome = bench.verify(date_of_birth=date(1970, 1, 1))

    assert outcome.say == lines.COULD_NOT_VERIFY
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.texts == []
    assert bench.link.facts_fetched == 0


def test_a_digits_mismatch_ends_verification_without_a_passcode(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.confirm_it_is_them()

    outcome = bench.verify(last_four="0000")

    assert outcome.say == lines.COULD_NOT_VERIFY
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.texts == []


# --- the passcode passes: the fixed overdue statement ---


def test_when_the_passcode_passes_the_call_is_at_t2_and_the_overdue_statement_is_spoken(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)

    statement = bench.reach_verified()

    assert statement == SpeakExact(OVERDUE_STATEMENT)
    assert bench.session.tier is Tier.T2


def test_the_overdue_statement_uses_the_amount_and_date_from_the_campaign_record(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.link.facts = type(bench.link.facts)(1_250_050, date(2026, 12, 1))

    statement = bench.reach_verified()

    assert "₹12,500.50" in statement.text
    assert "outstanding since 1 December 2026" in statement.text


def test_the_overdue_amount_is_written_without_paise_when_it_is_a_whole_number_of_rupees():
    assert outbound_lines.rupees_label(3_690_000) == "₹36,900"
    assert outbound_lines.rupees_label(3_690_050) == "₹36,900.50"


def test_at_t2_the_model_may_propose_a_promise_and_read_account_facts_but_not_block_a_card(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    offered = [tool.name for tool in bench.session.offered_tools()]

    assert offered == [
        "propose_promise",
        "decline_to_promise",
        "record_contact_request",
        "get_balance",
        "get_recent_transactions",
        "get_next_emi",
        "request_human",
        "outbound_decline",
    ]


def test_the_t2_prompt_carries_the_overdue_amount_and_todays_ist_date(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    prompt = bench.session.ask_llm().system_prompt

    assert "₹36,900" in prompt
    assert "Wednesday, 30 December 2026" in prompt


def test_the_t2_prompt_forbids_threats_and_never_lets_the_model_record_anything(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    prompt = bench.session.ask_llm().system_prompt

    assert "Never record anything yourself" in prompt
    assert "Never threaten, shame or pressure" in prompt


# --- proposing a promise ---


def test_a_valid_amount_and_date_are_read_back_and_nothing_is_recorded_yet(seeded_engine):
    bench = OutboundBench(seeded_engine)

    outcome = bench.reach_promise_confirmation()

    assert outcome.say == READ_BACK
    assert bench.link.recorded == []
    assert bench.session.promise.draft == PromiseDraft(5000, date(2027, 1, 10), is_partial=True)


def test_promising_the_whole_overdue_amount_is_not_a_partial_promise(seeded_engine):
    bench = OutboundBench(seeded_engine)

    bench.reach_promise_confirmation(amount=36900)

    assert bench.session.promise.draft.is_partial is False


def test_a_promise_for_today_is_accepted(seeded_engine):
    bench = OutboundBench(seeded_engine)

    bench.reach_promise_confirmation(on="2026-12-30")

    assert bench.session.state is CallState.CONFIRMING_PROMISE


def test_a_promise_fourteen_days_ahead_is_accepted(seeded_engine):
    bench = OutboundBench(seeded_engine)

    bench.reach_promise_confirmation(on="2027-01-13")

    assert bench.session.state is CallState.CONFIRMING_PROMISE


LATEST_DATE_LINE = (
    "I can only take a promise for a date up to 13 January 2027. "
    "On which date, from today up to then, will you pay?"
)
ABOVE_OVERDUE_LINE = (
    "The overdue amount is ₹36,900, so I can't take a promise for more than that. "
    "How much will you pay?"
)
BOTH_LIMITS_LINE = (
    "I can only take a promise for a date up to 13 January 2027, and the overdue amount is "
    "₹36,900, so I can't take more than that. How much will you pay, and on what date?"
)
ASK_AGAIN_LINE = "Sorry, I didn't get that. How much will you pay, and on what date?"


@pytest.mark.parametrize(
    ("amount", "on", "line"),
    [
        (5000, "2027-01-14", LATEST_DATE_LINE),
        (5000, "2026-12-29", LATEST_DATE_LINE),
        (36901, "2027-01-10", ABOVE_OVERDUE_LINE),
        (36901, "2027-03-01", BOTH_LIMITS_LINE),
        (0, "2027-01-10", ASK_AGAIN_LINE),
        (-5, "2027-01-10", ASK_AGAIN_LINE),
        ("five thousand", "2027-01-10", ASK_AGAIN_LINE),
        (5000, "", ASK_AGAIN_LINE),
        (5000, None, ASK_AGAIN_LINE),
        (None, "2027-01-10", ASK_AGAIN_LINE),
        (True, "2027-01-10", ASK_AGAIN_LINE),
    ],
    ids=[
        "date-after-the-window",
        "date-in-the-past",
        "amount-above-overdue",
        "both-wrong-one-combined-line",
        "amount-zero",
        "amount-negative",
        "amount-in-words",
        "date-empty",
        "date-missing",
        "amount-missing",
        "amount-a-boolean",
    ],
)
def test_a_first_promise_outside_the_limits_is_not_taken_and_is_asked_again_once(
    seeded_engine, amount, on, line
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    outcome = bench.run("propose_promise", amount_rupees=amount, promise_date=on)

    assert outcome.say == line
    assert outcome.ends_call is False
    assert bench.session.state is CallState.T2_VERIFIED
    assert bench.link.recorded == []
    assert bench.link.noted == []


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ((5000, "2027-03-01"), (5000, "2027-03-01")),
        ((5000, "2027-03-01"), (36901, "2027-01-10")),
        ((36901, "2027-01-10"), (5000, "2027-03-01")),
        ((36901, "2027-01-10"), (36901, "2027-01-10")),
        ((0, "2027-01-10"), (0, "2027-01-10")),
        ((5000, "2027-03-01"), (5000, None)),
    ],
)
def test_a_second_promise_outside_the_limits_records_nothing_and_offers_a_person(
    seeded_engine, first, second
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.run("propose_promise", amount_rupees=first[0], promise_date=first[1])

    outcome = bench.run("propose_promise", amount_rupees=second[0], promise_date=second[1])

    assert outcome.say == outbound_lines.NO_PROMISE_OFFER_PERSON
    assert bench.session.state is CallState.T2_VERIFIED
    assert bench.link.recorded == []
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)]
    assert bench.session.person_offered_on_utterance == bench.session.utterances_heard


def test_a_valid_second_answer_after_a_bad_first_one_is_read_back_as_normal(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.run("propose_promise", amount_rupees=5000, promise_date="2027-03-01")

    outcome = bench.run("propose_promise", amount_rupees=5000, promise_date="2027-01-10")

    assert outcome.say == READ_BACK
    assert bench.session.state is CallState.CONFIRMING_PROMISE
    assert bench.link.noted == []


def test_after_two_out_of_range_promises_a_yes_to_the_offer_connects_a_person(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.run("propose_promise", amount_rupees=5000, promise_date="2027-03-01")
    bench.run("propose_promise", amount_rupees=5000, promise_date="2027-03-02")

    bench.session.handle_utterance("yes please")
    outcome = bench.run("request_human")

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert outcome.ends_call is False


def test_a_numeric_string_amount_is_accepted_the_way_a_model_may_send_it(seeded_engine):
    bench = OutboundBench(seeded_engine)

    bench.reach_promise_confirmation(amount="5000")

    assert bench.session.promise.draft.amount_rupees == 5000


# --- the code-read yes ---


def test_a_plain_yes_to_the_read_back_hands_recording_to_code_not_the_model(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    assert bench.hear("yes") == RunCodeAction(Action.RECORD_PROMISE)
    assert bench.link.recorded == []


@pytest.mark.parametrize("answer", ["that's right", "that is right", "haan ji", "correct"])
def test_a_bare_confirmation_without_the_word_yes_records_the_promise(seeded_engine, answer):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    outcome = bench.say_and_run_code_action(answer)

    assert outcome.say == THANKS
    assert bench.link.recorded == [PromiseDraft(5000, date(2027, 1, 10), is_partial=True)]


@pytest.mark.parametrize("answer", ["yes block it", "yes pay 6000", "correct but wait"])
def test_a_confirmation_with_something_extra_does_not_record_the_promise(seeded_engine, answer):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    reply = bench.hear(answer)

    assert reply != RunCodeAction(Action.RECORD_PROMISE)
    assert bench.link.recorded == []


def test_the_code_action_records_the_promise_thanks_the_borrower_and_ends_the_call(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    outcome = bench.say_and_run_code_action("yes")

    assert outcome.say == THANKS
    assert outcome.ends_call is True
    assert bench.link.recorded == [PromiseDraft(5000, date(2027, 1, 10), is_partial=True)]


def test_a_promise_is_recorded_only_once_even_if_the_action_runs_twice(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()
    bench.say_and_run_code_action("yes")

    second = bench.run_code_action(Action.RECORD_PROMISE)

    assert len(bench.link.recorded) == 1
    assert second.say == outbound_lines.PROMISE_ALREADY_RECORDED
    assert second.ends_call is True


def test_when_the_campaign_already_has_a_promise_for_the_call_the_borrower_is_told_it_was_not_recorded(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.link.already_promised = True
    bench.reach_promise_confirmation()

    outcome = bench.say_and_run_code_action("yes")

    assert outcome.say == outbound_lines.PROMISE_NOT_RECORDED
    assert outcome.ends_call is True


@pytest.mark.parametrize(
    "answer", ["yes but wait", "yes I'll think about it", "okay and", "yeah right"]
)
def test_a_yes_with_anything_extra_is_not_enough_to_record(seeded_engine, answer):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    reply = bench.hear(answer)

    assert reply != RunCodeAction(Action.RECORD_PROMISE)
    assert bench.link.recorded == []


def test_an_unclear_answer_to_the_read_back_is_read_back_again_once(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    reply = bench.hear("hmm let me see")

    assert reply == SpeakExact(outbound_lines.promise_read_back_again(5000, date(2027, 1, 10)))
    assert reply.text.startswith("Sorry, I didn't catch that.")
    assert bench.session.state is CallState.CONFIRMING_PROMISE


def test_a_second_unclear_answer_counts_as_a_no_and_asks_for_the_amount_and_date_again(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()
    bench.hear("hmm")

    reply = bench.hear("hmm")

    assert reply == SpeakExact(outbound_lines.READBACK_REFUSED_ASK_AGAIN)
    assert bench.session.state is CallState.T2_VERIFIED
    assert bench.session.promise.draft is None
    assert bench.link.recorded == []


def test_a_no_to_the_read_back_records_nothing_and_asks_for_the_amount_and_date_again(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    reply = bench.hear("no")

    assert reply == SpeakExact("No problem. How much will you pay, and on what date?")
    assert bench.session.state is CallState.T2_VERIFIED
    assert bench.session.promise.draft is None
    assert bench.link.recorded == []
    assert bench.link.noted == []


def test_a_second_no_at_the_read_back_records_nothing_and_offers_a_person(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()
    bench.hear("no")
    bench.run("propose_promise", amount_rupees=3000, promise_date="2027-01-12")

    outcome = bench.say_and_run_code_action("no")

    assert outcome.say == outbound_lines.NO_PROMISE_OFFER_PERSON
    assert bench.link.recorded == []
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)]
    assert bench.session.state is CallState.T2_VERIFIED


def test_a_new_promise_after_a_no_is_read_back_and_a_yes_records_that_one(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()
    bench.hear("no")

    bench.run("propose_promise", amount_rupees=3000, promise_date="2027-01-12")
    outcome = bench.say_and_run_code_action("yes")

    assert bench.link.recorded == [PromiseDraft(3000, date(2027, 1, 12), is_partial=True)]
    assert outcome.ends_call is True


def test_a_new_promise_after_an_unclear_pair_gets_a_fresh_unclear_allowance(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()
    bench.hear("hmm")
    bench.hear("hmm")
    bench.run("propose_promise", amount_rupees=3000, promise_date="2027-01-12")

    reply = bench.hear("hmm")

    assert reply.text.startswith("Sorry, I didn't catch that. Just to confirm")


def test_asking_for_a_person_during_the_read_back_goes_to_a_person_not_a_promise(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    reply = bench.hear("I want to speak to a person")

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)
    assert bench.link.recorded == []


# --- the model never records ---


@pytest.mark.parametrize("name", ["record_promise", "RECORD_PROMISE", "Record_Promise"])
def test_a_model_tool_call_to_record_a_promise_is_refused_and_records_nothing(seeded_engine, name):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    outcome = bench.run(name, amount_rupees=5000, promise_date="2027-01-10")

    assert bench.link.recorded == []
    assert outcome.say is None
    assert bench.refusals[-1][1] == "confirming_promise"


def test_the_refused_record_promise_call_is_noted_under_its_own_name_and_the_state_is_unchanged(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.run("propose_promise", amount_rupees=5000, promise_date="2027-01-10")

    bench.run("record_promise")

    assert bench.refusals == [("record_promise", "confirming_promise")]
    assert bench.session.state is CallState.CONFIRMING_PROMISE


def test_a_model_call_to_record_a_promise_at_t2_before_any_read_back_is_refused(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    bench.run("record_promise", amount_rupees=5000, promise_date="2027-01-10")

    assert bench.link.recorded == []
    assert bench.refusals == [("record_promise", "t2_verified")]


def test_two_refused_calls_in_one_turn_make_the_agent_offer_a_person(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.run("record_promise")

    outcome = bench.run("record_promise")

    assert outcome.say == lines.CANNOT_HELP_OFFER_PERSON
    assert bench.link.recorded == []


def test_the_record_promise_code_action_is_refused_anywhere_but_the_read_back(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    outcome = bench.run_code_action(Action.RECORD_PROMISE)

    assert outcome.say is None
    assert bench.link.recorded == []
    assert bench.refusals == [("record_promise", "t2_verified")]


def test_the_record_promise_code_action_is_refused_below_t2(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    bench.run_code_action(Action.RECORD_PROMISE)

    assert bench.link.recorded == []
    assert bench.refusals == [("record_promise", "awaiting_passcode")]


def test_no_tool_offered_to_the_model_in_any_outbound_state_is_a_way_to_record_a_promise(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    offered_anywhere: set[str] = set()
    for state in CallState:
        bench.session.state = state
        offered_anywhere |= {tool.name for tool in bench.session.offered_tools()}

    assert "record_promise" not in offered_anywhere
    assert "propose_promise" in offered_anywhere
