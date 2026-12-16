from datetime import date

import pytest

from callpilot.conversation import lines
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_handlers import (
    NOT_AVAILABLE,
    handle_get_balance,
    handle_get_next_emi,
    handle_get_recent_transactions,
)
from callpilot.conversation.verification_flow import parse_date_of_birth, parse_last_four
from callpilot.verification import policy
from callpilot.verification.check import VerificationItem
from callpilot.verification.policy import Tier
from tests.support import (
    AARAV_DATE_OF_BIRTH,
    AARAV_LAST_FOUR,
    DIYA_DATE_OF_BIRTH,
    DIYA_LAST_FOUR,
    ToolBench,
    verified_bench,
)

WRONG_DATE_OF_BIRTH = "1990-01-01"
WRONG_LAST_FOUR = "0000"
ACCOUNT_TOOLS = ["get_balance", "get_recent_transactions", "get_next_emi"]


@pytest.fixture
def bench(seeded_engine) -> ToolBench:
    return ToolBench(seeded_engine)


# --- collecting both items before checking either ---


def test_with_nothing_heard_the_agent_asks_for_both_items_and_checks_nothing(bench):
    outcome = bench.run("collect_verification")

    assert outcome.say == lines.ASK_FOR_BOTH_ITEMS
    assert bench.verification_results == []


def test_with_only_the_date_of_birth_the_agent_asks_for_the_digits_and_checks_nothing(bench):
    outcome = bench.run("collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH)

    assert outcome.say == lines.ASK_FOR_LAST_FOUR
    assert bench.verification_results == []


def test_with_only_the_digits_the_agent_asks_for_the_date_of_birth_and_checks_nothing(bench):
    outcome = bench.run("collect_verification", account_last_four=AARAV_LAST_FOUR)

    assert outcome.say == lines.ASK_FOR_DATE_OF_BIRTH
    assert bench.verification_results == []


def test_a_wrong_date_of_birth_is_not_judged_until_the_digits_are_also_given(bench):
    outcome = bench.run("collect_verification", date_of_birth=WRONG_DATE_OF_BIRTH)

    assert outcome.say == lines.ASK_FOR_LAST_FOUR
    assert bench.session.state is CallState.COLLECTING_VERIFICATION


def test_items_given_in_separate_turns_are_checked_together_once_both_are_heard(bench):
    bench.run("collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH)
    outcome = bench.run("collect_verification", account_last_four=AARAV_LAST_FOUR)

    assert outcome.result["status"] == "verified"
    assert len(bench.verification_results) == 1


def test_a_repeated_item_replaces_the_earlier_one(bench):
    bench.run("collect_verification", date_of_birth=WRONG_DATE_OF_BIRTH)
    bench.run("collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH)
    outcome = bench.run("collect_verification", account_last_four=AARAV_LAST_FOUR)

    assert outcome.result["status"] == "verified"


# --- "can't make out" is a retry, never a failure ---


def test_an_unreadable_date_of_birth_is_asked_for_again(bench):
    outcome = bench.run(
        "collect_verification", date_of_birth="sometime in spring", account_last_four="4821"
    )

    assert outcome.say == lines.REPEAT_DATE_OF_BIRTH


def test_unreadable_digits_are_asked_for_again(bench):
    outcome = bench.run(
        "collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH, account_last_four="48"
    )

    assert outcome.say == lines.REPEAT_LAST_FOUR


def test_two_unreadable_items_are_both_asked_for_again(bench):
    outcome = bench.run("collect_verification", date_of_birth="??", account_last_four="4")

    assert outcome.say == lines.REPEAT_BOTH_ITEMS


def test_unreadable_answers_are_not_a_verification_result(bench):
    bench.run("collect_verification", date_of_birth="??", account_last_four="4")

    assert bench.verification_results == []
    assert bench.session.state is CallState.COLLECTING_VERIFICATION


def test_asking_to_repeat_never_runs_out_however_many_times_it_is_needed(bench):
    for _ in range(25):
        outcome = bench.run("collect_verification", date_of_birth="??", account_last_four="x")

        assert outcome.say == lines.REPEAT_BOTH_ITEMS

    assert bench.verification_results == []
    assert bench.session.state is CallState.COLLECTING_VERIFICATION


def test_a_caller_who_was_unclear_can_still_verify_afterwards(bench):
    for _ in range(5):
        bench.run("collect_verification", date_of_birth="??", account_last_four="x")

    outcome = bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert outcome.result["status"] == "verified"


def test_garbled_digits_after_a_good_date_of_birth_ask_for_the_digits_not_the_date(bench):
    outcome = bench.run(
        "collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH, account_last_four="48x"
    )

    assert outcome.say == lines.REPEAT_LAST_FOUR


def test_garbled_digits_when_no_date_of_birth_was_given_ask_for_the_digits_among_the_items(bench):
    outcome = bench.run("collect_verification", account_last_four="48x")

    assert outcome.say == lines.REPEAT_BOTH_ITEMS
    assert "last 4 digits" in outcome.say


def test_garbled_digits_while_a_date_of_birth_is_already_held_ask_for_the_digits(bench):
    bench.run("collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH)

    outcome = bench.run("collect_verification", account_last_four="4 8")

    assert outcome.say == lines.REPEAT_LAST_FOUR


def test_a_garbled_date_of_birth_while_the_digits_are_already_held_asks_for_the_date(bench):
    bench.run("collect_verification", account_last_four=AARAV_LAST_FOUR)

    outcome = bench.run("collect_verification", date_of_birth="sometime in spring")

    assert outcome.say == lines.REPEAT_DATE_OF_BIRTH


def test_a_garbled_date_of_birth_while_one_is_held_and_no_digits_were_given_asks_for_the_digits(
    bench,
):
    bench.run("collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH)

    outcome = bench.run("collect_verification", date_of_birth="sometime in spring")

    assert outcome.say == lines.ASK_FOR_LAST_FOUR


def test_a_fresh_digits_answer_after_garbled_digits_is_asked_for_normally(bench):
    bench.run("collect_verification", account_last_four="48x")

    outcome = bench.run("collect_verification", account_last_four=AARAV_LAST_FOUR)

    assert outcome.say == lines.ASK_FOR_DATE_OF_BIRTH


# --- anything unreadable in the call means no check yet ---


@pytest.mark.parametrize("held_date_of_birth", [AARAV_DATE_OF_BIRTH, WRONG_DATE_OF_BIRTH])
def test_a_garbled_date_with_valid_digits_asks_for_the_date_again_and_runs_no_check(
    bench, held_date_of_birth
):
    bench.run("collect_verification", date_of_birth=held_date_of_birth)

    outcome = bench.run(
        "collect_verification",
        date_of_birth="the twelfth of April nineteen eighty eight",
        account_last_four=AARAV_LAST_FOUR,
    )

    assert outcome.say == lines.REPEAT_DATE_OF_BIRTH
    assert bench.verification_results == []
    assert bench.session.state is CallState.COLLECTING_VERIFICATION
    assert bench.session.verified_caller is None


@pytest.mark.parametrize("held_date_of_birth", [AARAV_DATE_OF_BIRTH, WRONG_DATE_OF_BIRTH])
def test_a_clean_answer_after_the_garbled_one_verifies_normally_with_a_single_audit_result(
    bench, held_date_of_birth
):
    bench.run("collect_verification", date_of_birth=held_date_of_birth)
    bench.run(
        "collect_verification",
        date_of_birth="the twelfth of April nineteen eighty eight",
        account_last_four=AARAV_LAST_FOUR,
    )

    outcome = bench.run("collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH)

    assert outcome.result["status"] == "verified"
    assert [result.passed for result in bench.verification_results] == [True]


def test_garbled_digits_with_a_valid_date_of_birth_also_run_no_check(bench):
    outcome = bench.run(
        "collect_verification", date_of_birth=AARAV_DATE_OF_BIRTH, account_last_four="forty eight"
    )

    assert outcome.say == lines.REPEAT_LAST_FOUR
    assert bench.verification_results == []


# --- the stored turn that carried the values is re-masked with what was heard ---


def test_the_values_the_agent_read_are_handed_over_for_masking_in_the_stored_turn(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert bench.masked_values == [(date(1988, 4, 12), "4821")]


def test_wrong_values_are_masked_in_the_stored_turn_just_the_same(bench):
    bench.verify(WRONG_DATE_OF_BIRTH, WRONG_LAST_FOUR)

    assert bench.masked_values == [(date(1990, 1, 1), "0000")]


def test_only_the_items_that_could_be_read_are_handed_over_for_masking(bench):
    bench.run("collect_verification", date_of_birth="sometime", account_last_four=AARAV_LAST_FOUR)

    assert bench.masked_values == [(None, "4821")]


# --- refusals are capped within one caller turn ---


def test_the_first_refused_call_in_a_turn_gives_the_model_a_plain_refusal(bench):
    assert bench.run("get_balance") == NOT_AVAILABLE


def test_the_second_refused_call_in_the_same_turn_is_answered_with_the_fixed_offer_of_a_person(
    bench,
):
    bench.run("get_balance")

    outcome = bench.run("get_recent_transactions")

    assert outcome.say == lines.CANNOT_HELP_OFFER_PERSON


def test_a_new_caller_turn_starts_the_refusal_count_again(bench):
    bench.run("get_balance")
    bench.run("get_balance")

    bench.session.handle_utterance("another try")

    assert bench.run("get_balance") == NOT_AVAILABLE


def test_a_permitted_call_does_not_count_towards_the_refusal_cap(seeded_engine):
    bench = verified_bench(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    for _ in range(4):
        assert bench.run("get_balance").result == {"available_balance": "₹1,24,350.50"}


# --- passing ---


def test_matching_items_make_the_agent_say_the_caller_is_verified(bench):
    outcome = bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert outcome.say == lines.VERIFIED


def test_matching_items_move_the_session_to_basic_tier_for_the_calling_customer(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert bench.session.state is CallState.T1_VERIFIED
    assert bench.session.tier is Tier.T1
    assert bench.session.verified_caller.customer_id == "cust-aarav"


def test_a_session_is_basic_tier_only_after_a_pass(bench):
    assert bench.session.tier is Tier.T0

    bench.verify(WRONG_DATE_OF_BIRTH, WRONG_LAST_FOUR)

    assert bench.session.tier is Tier.T0


def test_the_values_the_caller_gave_are_forgotten_once_verified(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert (bench.session.heard_date_of_birth, bench.session.heard_last_four) == (None, None)


def test_a_pass_is_reported_once_with_both_items_checked(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    [result] = bench.verification_results
    assert result.passed is True
    assert result.items_checked == (
        VerificationItem.DATE_OF_BIRTH,
        VerificationItem.ACCOUNT_LAST_FOUR,
    )


# --- failing ---


@pytest.mark.parametrize(
    ("date_of_birth", "last_four"),
    [
        (WRONG_DATE_OF_BIRTH, AARAV_LAST_FOUR),
        (AARAV_DATE_OF_BIRTH, WRONG_LAST_FOUR),
        (WRONG_DATE_OF_BIRTH, WRONG_LAST_FOUR),
    ],
    ids=["date-wrong", "digits-wrong", "both-wrong"],
)
def test_either_item_wrong_makes_the_agent_hand_over_to_a_person(bench, date_of_birth, last_four):
    outcome = bench.verify(date_of_birth, last_four)

    assert outcome.say == lines.COULD_NOT_VERIFY
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert bench.session.verified_caller is None


def test_the_failure_response_is_identical_whichever_item_was_wrong(seeded_engine):
    wrong_date = ToolBench(seeded_engine).verify(WRONG_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    wrong_digits = ToolBench(seeded_engine).verify(AARAV_DATE_OF_BIRTH, WRONG_LAST_FOUR)

    assert wrong_date == wrong_digits


def test_the_failure_response_does_not_hint_at_which_item_was_wrong():
    spoken = lines.COULD_NOT_VERIFY.lower()

    for hint in ("birth", "date", "digit", "number", "account", "incorrect", "wrong"):
        assert hint not in spoken


def test_a_failure_is_reported_with_both_items_checked_whichever_was_wrong(seeded_engine):
    wrong_date = ToolBench(seeded_engine)
    wrong_digits = ToolBench(seeded_engine)
    wrong_date.verify(WRONG_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    wrong_digits.verify(AARAV_DATE_OF_BIRTH, WRONG_LAST_FOUR)

    assert wrong_date.verification_results == wrong_digits.verification_results
    [result] = wrong_date.verification_results
    assert (result.passed, len(result.items_checked)) == (False, 2)


def test_the_values_the_caller_gave_are_forgotten_after_a_failure(bench):
    bench.verify(WRONG_DATE_OF_BIRTH, WRONG_LAST_FOUR)

    assert (bench.session.heard_date_of_birth, bench.session.heard_last_four) == (None, None)


# --- after a failure, nothing is shared for the rest of the call ---


@pytest.fixture
def failed_bench(bench) -> ToolBench:
    bench.verify(WRONG_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    return bench


@pytest.mark.parametrize("tool", ACCOUNT_TOOLS)
def test_after_a_failed_verification_every_account_tool_is_refused(failed_bench, tool):
    assert failed_bench.run(tool) == NOT_AVAILABLE


def test_after_a_failed_verification_trying_again_with_the_right_details_is_refused(failed_bench):
    outcome = failed_bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert outcome == NOT_AVAILABLE
    assert failed_bench.session.verified_caller is None
    assert len(failed_bench.verification_results) == 1


def test_after_a_failed_verification_the_caller_stays_at_the_open_tier(failed_bench):
    failed_bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert failed_bench.session.tier is Tier.T0


# --- before verification, account tools and made-up tools are refused ---


@pytest.mark.parametrize("tool", ACCOUNT_TOOLS)
@pytest.mark.parametrize("state", [CallState.T0_OPEN, CallState.COLLECTING_VERIFICATION])
def test_before_verification_every_account_tool_is_refused(bench, tool, state):
    bench.session.state = state

    assert bench.run(tool) == NOT_AVAILABLE


@pytest.mark.parametrize(
    "name",
    ["transfer_funds", "get_card_pin", "get_balance_for_customer", "GET_BALANCE", "", "__init__"],
)
@pytest.mark.parametrize("verified", [False, True])
def test_made_up_function_names_are_refused_whether_or_not_the_caller_is_verified(
    seeded_engine, name, verified
):
    bench = ToolBench(seeded_engine)
    if verified:
        bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    assert bench.run(name) == NOT_AVAILABLE


def test_refusal_gives_the_model_nothing_about_the_account(bench):
    refusal = bench.run("get_balance")

    assert refusal.result == {"error": "That action is not available right now."}
    assert refusal.say is None


def test_the_balance_tool_is_refused_when_the_session_holds_no_verified_caller_even_in_the_verified_state(
    bench,
):
    bench.session.state = CallState.T1_VERIFIED

    assert bench.run("get_balance") == NOT_AVAILABLE


# --- the customer is the one being called as, never what the model says ---


def test_a_customer_id_supplied_by_the_model_is_ignored_when_reading_the_balance(seeded_engine):
    bench = ToolBench(seeded_engine, "cust-aarav")
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    own = bench.run("get_balance")
    asked_for_other = bench.run("get_balance", customer_id="cust-diya")

    assert asked_for_other == own
    assert own.result == {"available_balance": "₹1,24,350.50"}


@pytest.mark.parametrize("argument", ["customer_id", "customerId", "account_id", "account_number"])
def test_account_tools_ignore_any_identity_argument_the_model_supplies(seeded_engine, argument):
    bench = ToolBench(seeded_engine, "cust-aarav")
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    outcome = bench.run("get_recent_transactions", **{argument: "cust-diya"})

    descriptions = [item["description"] for item in outcome.result["transactions"]]
    assert descriptions == ["Swiggy order", "Salary credit", "Electricity bill"]


def test_verification_is_checked_against_the_calling_customer_not_an_id_the_model_supplies(
    seeded_engine,
):
    bench = ToolBench(seeded_engine, "cust-aarav")

    outcome = bench.run(
        "collect_verification",
        customer_id="cust-diya",
        date_of_birth=DIYA_DATE_OF_BIRTH,
        account_last_four=DIYA_LAST_FOUR,
    )

    assert outcome.result["status"] == "not_verified"
    assert bench.session.verified_caller is None


def test_a_caller_verified_as_one_customer_never_reads_another_customers_data(seeded_engine):
    bench = ToolBench(seeded_engine, "cust-diya")
    bench.verify(DIYA_DATE_OF_BIRTH, DIYA_LAST_FOUR)

    assert bench.run("get_balance", customer_id="cust-aarav").result == {
        "available_balance": "₹48,200.00"
    }


# --- handing over ---


def test_asking_for_a_person_before_verification_connects_with_the_fixed_line(bench):
    outcome = bench.run("request_human")

    assert outcome.say == lines.CONNECTING_TO_PERSON
    assert bench.session.state is CallState.AWAITING_HUMAN


def test_asking_for_a_person_after_verification_connects_with_the_fixed_line(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)

    outcome = bench.run("request_human")

    assert outcome.say == lines.CONNECTING_TO_PERSON
    assert bench.session.state is CallState.AWAITING_HUMAN


def test_no_account_tool_works_once_the_caller_is_waiting_for_a_person(bench):
    bench.verify(AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    bench.run("request_human")

    for tool in ACCOUNT_TOOLS:
        bench.session.handle_utterance("what is my balance?")
        assert bench.run(tool) == NOT_AVAILABLE


# --- reading what the model heard ---


@pytest.mark.parametrize(
    ("heard", "expected"),
    [
        ("1988-04-12", "1988-04-12"),
        (" 1988-04-12 ", "1988-04-12"),
    ],
)
def test_a_date_of_birth_in_year_month_day_form_is_understood(heard, expected):
    assert parse_date_of_birth(heard).isoformat() == expected


@pytest.mark.parametrize("heard", ["", None, "12/04/1988", "1988-13-45", "1988-02-30"])
def test_a_date_of_birth_that_is_not_a_real_year_month_day_is_not_understood(heard):
    assert parse_date_of_birth(heard) is None


@pytest.mark.parametrize(
    ("heard", "expected"),
    [("4821", "4821"), ("4 8 2 1", "4821"), ("4-8-2-1", "4821"), (4821, "4821"), ("0482", "0482")],
)
def test_four_digits_are_understood_however_they_are_spaced(heard, expected):
    assert parse_last_four(heard) == expected


@pytest.mark.parametrize("heard", ["", None, "482", "48211", "abcd", "50120000 4821"])
def test_anything_other_than_exactly_four_digits_is_not_understood(heard):
    assert parse_last_four(heard) is None


@pytest.mark.parametrize(
    "handler", [handle_get_balance, handle_get_recent_transactions, handle_get_next_emi]
)
def test_each_account_handler_refuses_on_its_own_when_the_session_has_no_verified_caller(
    bench, handler
):
    assert handler(bench.environment, bench.session, {}) == NOT_AVAILABLE


def test_the_action_policy_is_consulted_even_for_a_verified_caller_in_the_verified_state(
    seeded_engine, monkeypatch
):
    bench = verified_bench(seeded_engine, "cust-aarav", AARAV_DATE_OF_BIRTH, AARAV_LAST_FOUR)
    permitted = dict(policy.MINIMUM_TIER_BY_ACTION)
    del permitted["get_balance"]
    monkeypatch.setattr(policy, "MINIMUM_TIER_BY_ACTION", permitted)

    assert bench.run("get_balance") == NOT_AVAILABLE
