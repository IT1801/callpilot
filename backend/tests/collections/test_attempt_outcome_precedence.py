"""One outcome per call: final outcomes always win, otherwise the first specific detail does."""

import pytest

from callpilot.collections.outcomes import settle
from callpilot.conversation.outbound import AttemptOutcome, OutcomeDetail

CONNECTED = AttemptOutcome.CONNECTED
PROMISE = (AttemptOutcome.PROMISE_TO_PAY, None)
OPTED_OUT = (AttemptOutcome.OPTED_OUT, None)


def connected(detail: OutcomeDetail) -> tuple[AttemptOutcome, OutcomeDetail]:
    return CONNECTED, detail


def test_a_call_where_nothing_was_noted_is_connected_with_the_borrower_hung_up():
    assert settle([]) == (CONNECTED, OutcomeDetail.BORROWER_HUNG_UP)


def test_a_recorded_promise_is_the_outcome():
    assert settle([PROMISE]) == PROMISE


def test_a_promise_wins_over_every_earlier_detail():
    noted = [
        connected(OutcomeDetail.NO_PROMISE),
        connected(OutcomeDetail.HANDED_TO_PERSON),
        PROMISE,
    ]

    assert settle(noted) == PROMISE


def test_an_opt_out_followed_by_a_handover_stays_opted_out():
    assert settle([OPTED_OUT, connected(OutcomeDetail.HANDED_TO_PERSON)]) == OPTED_OUT


def test_a_wrong_number_wins_over_a_later_detail():
    noted = [connected(OutcomeDetail.WRONG_NUMBER), connected(OutcomeDetail.HANDED_TO_PERSON)]

    assert settle(noted) == connected(OutcomeDetail.WRONG_NUMBER)


def test_a_wrong_number_wins_over_an_earlier_specific_detail():
    noted = [connected(OutcomeDetail.NOT_AVAILABLE), connected(OutcomeDetail.WRONG_NUMBER)]

    assert settle(noted) == connected(OutcomeDetail.WRONG_NUMBER)


@pytest.mark.parametrize(
    "detail",
    [
        OutcomeDetail.CONSENT_REFUSED,
        OutcomeDetail.VERIFICATION_FAILED,
        OutcomeDetail.NO_PROMISE,
        OutcomeDetail.NOT_AVAILABLE,
    ],
)
def test_a_specific_detail_stays_even_though_a_person_is_handed_the_call_afterwards(detail):
    noted = [connected(detail), connected(OutcomeDetail.HANDED_TO_PERSON)]

    assert settle(noted) == connected(detail)


def test_a_specific_detail_stays_when_the_handover_was_noted_before_it():
    noted = [connected(OutcomeDetail.HANDED_TO_PERSON), connected(OutcomeDetail.NO_PROMISE)]

    assert settle(noted) == connected(OutcomeDetail.NO_PROMISE)


def test_the_first_specific_detail_wins_over_a_later_one():
    noted = [connected(OutcomeDetail.NO_PROMISE), connected(OutcomeDetail.VERIFICATION_FAILED)]

    assert settle(noted) == connected(OutcomeDetail.NO_PROMISE)


def test_a_handover_alone_is_handed_to_a_person():
    assert settle([connected(OutcomeDetail.HANDED_TO_PERSON)]) == connected(
        OutcomeDetail.HANDED_TO_PERSON
    )


def test_a_handover_wins_over_the_default_borrower_hung_up():
    noted = [connected(OutcomeDetail.BORROWER_HUNG_UP), connected(OutcomeDetail.HANDED_TO_PERSON)]

    assert settle(noted) == connected(OutcomeDetail.HANDED_TO_PERSON)
