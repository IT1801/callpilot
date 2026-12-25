"""The amount a model proposes is taken only when it is clearly a whole number of rupees."""

from datetime import date

import pytest

from callpilot.collections.promise_rules import check_promise
from callpilot.conversation.promise import AmountTooHigh
from callpilot.conversation.promise_flow import parse_amount_rupees
from tests.collections_support import FakeCampaignLink, OutboundBench


@pytest.mark.parametrize(
    ("value", "rupees"),
    [
        (5000, 5000),
        (5000.0, 5000),
        ("5000", 5000),
        (" 5000 ", 5000),
        ("5,000", 5000),
        ("50,000", 50_000),
        ("1,00,000", 100_000),
        ("1,000", 1000),
        (1, 1),
    ],
)
def test_a_whole_number_of_rupees_is_taken_in_any_usual_form(value, rupees):
    assert parse_amount_rupees(value) == rupees


@pytest.mark.parametrize(
    "value",
    [
        5000.5,
        -5000,
        -0.5,
        0,
        0.0,
        True,
        False,
        "abc",
        "",
        None,
        "5000.0",
        "1,000,00",
        "5,00",
        ",500",
        "5,0000",
        "-5,000",
        float("inf"),
        float("nan"),
    ],
)
def test_anything_that_is_not_clearly_a_positive_whole_rupee_amount_is_refused(value):
    assert parse_amount_rupees(value) is None


def test_an_absurdly_large_amount_parses_and_is_then_refused_as_too_high_by_the_promise_rules():
    amount = parse_amount_rupees(1e30)

    assert amount is not None
    today = date(2026, 12, 30)
    assert check_promise(amount, today, 3_690_000, today) == AmountTooHigh(36900)


@pytest.mark.parametrize("proposed", [5000.0, "5,000", "5000", 5000])
def test_a_proposed_amount_in_any_form_is_read_back_as_five_thousand_rupees(
    seeded_engine, proposed
):
    bench = OutboundBench(seeded_engine, link=FakeCampaignLink())
    bench.reach_verified()

    outcome = bench.run("propose_promise", amount_rupees=proposed, promise_date="2027-01-10")

    assert "₹5,000 on 10 January 2027" in outcome.say
    assert bench.link.checked == [(5000, date(2027, 1, 10))]


@pytest.mark.parametrize("proposed", [5000.5, "5000.0", "1,000,00"])
def test_an_ambiguous_proposed_amount_is_not_read_back_and_a_person_is_offered(
    seeded_engine, proposed
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    bench.run("propose_promise", amount_rupees=proposed, promise_date="2027-01-10")

    assert bench.link.checked == []
    assert bench.session.promise.draft is None
