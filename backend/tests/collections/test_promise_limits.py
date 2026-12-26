"""A promise must be for today up to 14 days ahead (IST) and from ₹1 up to the overdue amount."""

from datetime import date, timedelta

from callpilot.collections.promise_rules import check_promise
from callpilot.conversation.promise import (
    AmountInvalid,
    AmountTooHigh,
    DateAndAmountOutOfRange,
    DateOutOfWindow,
    PromiseOk,
)

TODAY = date(2026, 12, 30)
OVERDUE_PAISE = 3_690_000  # ₹36,900
FURTHEST = TODAY + timedelta(days=14)


def check(amount: int, on: date = TODAY, overdue_paise: int = OVERDUE_PAISE):
    return check_promise(amount, on, overdue_paise, TODAY)


def test_a_promise_for_today_is_accepted():
    assert check(5000, TODAY) == PromiseOk(is_partial=True)


def test_a_promise_for_fourteen_days_ahead_is_accepted():
    assert check(5000, FURTHEST) == PromiseOk(is_partial=True)


def test_a_promise_for_fifteen_days_ahead_is_refused_with_the_latest_date():
    assert check(5000, FURTHEST + timedelta(days=1)) == DateOutOfWindow(FURTHEST)


def test_a_promise_for_yesterday_is_refused():
    assert check(5000, TODAY - timedelta(days=1)) == DateOutOfWindow(FURTHEST)


def test_zero_rupees_is_refused():
    assert check(0) == AmountInvalid()


def test_a_negative_amount_is_refused():
    assert check(-100) == AmountInvalid()


def test_one_rupee_is_accepted_as_a_partial_payment():
    assert check(1) == PromiseOk(is_partial=True)


def test_the_whole_overdue_amount_is_accepted_and_is_not_partial():
    assert check(36900) == PromiseOk(is_partial=False)


def test_one_rupee_more_than_the_overdue_amount_is_refused_with_the_overdue_rupees():
    assert check(36901) == AmountTooHigh(36900)


def test_a_promise_one_rupee_below_the_overdue_amount_is_partial():
    assert check(36899) == PromiseOk(is_partial=True)


def test_when_the_overdue_amount_has_paise_the_whole_rupees_of_it_can_be_promised_as_partial():
    assert check(36900, overdue_paise=3_690_050) == PromiseOk(is_partial=True)
    assert check(36901, overdue_paise=3_690_050) == AmountTooHigh(36900)


def test_a_date_out_of_the_window_is_reported_for_a_fine_amount():
    assert check(100, TODAY + timedelta(days=60)) == DateOutOfWindow(FURTHEST)


def test_a_date_out_of_the_window_and_an_amount_above_overdue_report_both_limits_together():
    assert check(36901, TODAY + timedelta(days=15)) == DateAndAmountOutOfRange(FURTHEST, 36900)


def test_both_limits_are_reported_for_a_past_date_and_a_huge_amount_too():
    assert check(1_000_000, TODAY - timedelta(days=1)) == DateAndAmountOutOfRange(FURTHEST, 36900)


def test_the_overdue_rupees_reported_with_both_limits_leave_out_the_paise():
    result = check(36901, TODAY + timedelta(days=15), overdue_paise=3_690_050)

    assert result == DateAndAmountOutOfRange(FURTHEST, 36900)


def test_a_bad_date_with_a_fine_amount_and_a_bad_amount_with_a_fine_date_stay_single_limits():
    assert check(100, TODAY + timedelta(days=15)) == DateOutOfWindow(FURTHEST)
    assert check(36901, TODAY) == AmountTooHigh(36900)
