"""The promised amount is whole rupees from ₹1 to the overdue amount, and a borrower may decline to promise."""

from datetime import date

import pytest

from callpilot.conversation import outbound_lines
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_tool
from tests.collections_support import OutboundBench

ASK_AGAIN = "Sorry, I didn't get that. How much will you pay, and on what date?"
ABOVE_OVERDUE = (
    "The overdue amount is ₹36,900, so I can't take a promise for more than that. "
    "How much will you pay?"
)


def propose(bench: OutboundBench, amount, on: str = "2027-01-10"):
    return bench.run("propose_promise", amount_rupees=amount, promise_date=on)


@pytest.fixture
def bench(seeded_engine) -> OutboundBench:
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    return bench


@pytest.mark.parametrize(
    ("amount", "is_partial"),
    [(1, True), (2, True), (36899, True), (36900, False), ("36,900", False), (5000.0, True)],
)
def test_an_amount_from_one_rupee_up_to_the_overdue_amount_is_read_back(bench, amount, is_partial):
    propose(bench, amount)

    assert bench.session.state is CallState.CONFIRMING_PROMISE
    assert bench.session.promise.draft.is_partial is is_partial


@pytest.mark.parametrize("amount", [0, -1, 5000.5, "5000.50", "₹5,000", "five thousand", "", None])
def test_an_amount_that_is_not_a_whole_number_of_rupees_above_zero_is_asked_again(bench, amount):
    outcome = propose(bench, amount)

    assert outcome.say == ASK_AGAIN
    assert bench.session.state is CallState.T2_VERIFIED


@pytest.mark.parametrize("amount", [36901, 100_000, "50,000"])
def test_an_amount_above_the_overdue_amount_is_asked_again_with_the_overdue_amount(bench, amount):
    outcome = propose(bench, amount)

    assert outcome.say == ABOVE_OVERDUE
    assert bench.link.recorded == []


def test_the_overdue_amount_stated_is_whole_rupees_even_when_the_loan_has_paise(seeded_engine):
    from tests.collections_support import FakeCampaignLink

    bench = OutboundBench(seeded_engine, link=FakeCampaignLink(overdue_paise=3_690_050))
    bench.reach_verified()

    outcome = propose(bench, 36901)

    assert "₹36,900" in outcome.say and ".50" not in outcome.say


def test_promising_the_whole_rupees_of_an_overdue_amount_with_paise_is_still_partial(
    seeded_engine,
):
    from tests.collections_support import FakeCampaignLink

    bench = OutboundBench(seeded_engine, link=FakeCampaignLink(overdue_paise=3_690_050))
    bench.reach_verified()

    propose(bench, 36900)

    assert bench.session.promise.draft.is_partial is True


BOTH_LIMITS = (
    "I can only take a promise for a date up to 13 January 2027, and the overdue amount is "
    "₹36,900, so I can't take more than that. How much will you pay, and on what date?"
)


def test_when_both_limits_are_broken_one_combined_line_states_both(bench):
    outcome = propose(bench, 99_999, on="2027-03-01")

    assert outcome.say == BOTH_LIMITS
    assert outcome.ends_call is False
    assert bench.session.state is CallState.T2_VERIFIED
    assert bench.link.noted == []


def test_the_combined_line_counts_as_the_single_re_ask(bench):
    propose(bench, 99_999, on="2027-03-01")

    outcome = propose(bench, 5000, on="2027-03-01")

    assert outcome.say == outbound_lines.NO_PROMISE_OFFER_PERSON
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)]


def test_a_valid_answer_after_the_combined_line_is_read_back(bench):
    propose(bench, 99_999, on="2027-03-01")

    propose(bench, 5000, on="2027-01-10")

    assert bench.session.state is CallState.CONFIRMING_PROMISE


def test_the_combined_line_names_the_overdue_amount_in_whole_rupees_and_the_latest_date():
    line = outbound_lines.date_and_amount_out_of_range(date(2027, 1, 13), 36900)

    assert line == BOTH_LIMITS


def test_a_bad_answer_is_asked_again_only_once_across_the_whole_call(bench):
    propose(bench, 0)
    propose(bench, 99_999)

    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)]


# --- declining to promise ---


def test_a_borrower_who_cannot_commit_gets_no_promise_and_an_offer_of_a_person(bench):
    outcome = bench.run("decline_to_promise", reason="cannot_commit")

    assert outcome.say == outbound_lines.NO_PROMISE_OFFER_PERSON
    assert outcome.ends_call is False
    assert bench.link.recorded == []
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)]
    assert bench.session.person_offered_on_utterance == bench.session.utterances_heard


def test_a_borrower_for_whom_it_is_a_bad_time_hears_a_goodbye_and_the_call_ends(bench):
    outcome = bench.run("decline_to_promise", reason="bad_time")

    assert outcome.say == "I'm sorry for the trouble. We'll try another time. Goodbye."
    assert outcome.ends_call is True
    assert bench.link.recorded == []
    assert bench.link.noted == [(AttemptOutcome.CONNECTED, OutcomeDetail.NO_PROMISE)]


def test_declining_with_no_reason_is_treated_as_cannot_commit(bench):
    outcome = bench.run("decline_to_promise")

    assert outcome.say == outbound_lines.NO_PROMISE_OFFER_PERSON


@pytest.mark.parametrize("reason", ["cannot_commit", "bad_time"])
def test_declining_never_gives_the_borrower_a_promise_to_confirm(bench, reason):
    bench.run("decline_to_promise", reason=reason)

    assert bench.session.promise.draft is None
    assert bench.session.state is CallState.T2_VERIFIED


@pytest.mark.parametrize(
    "state",
    [CallState.RIGHT_PARTY_CHECK, CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE],
)
def test_declining_to_promise_is_refused_before_the_passcode_has_passed(seeded_engine, state):
    bench = OutboundBench(seeded_engine)
    bench.session.state = state

    outcome = run_tool(
        bench.environment, bench.session, "decline_to_promise", {"reason": "bad_time"}
    )

    assert outcome.say is None
    assert bench.link.noted == []


def test_the_borrower_who_refused_then_agrees_can_still_make_a_promise(bench):
    bench.run("decline_to_promise", reason="cannot_commit")

    propose(bench, 3000, on="2027-01-12")

    assert bench.session.promise.draft.promised_for == date(2027, 1, 12)
