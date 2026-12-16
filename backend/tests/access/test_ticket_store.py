from callpilot.access.tickets import DEFAULT_TICKET_TTL_SECONDS, TicketStore
from tests.support import FakeClock


def test_ticket_redeems_to_the_customer_it_was_issued_for():
    store = TicketStore(FakeClock())

    assert store.redeem(store.issue("cust-aarav")) == "cust-aarav"


def test_ticket_can_only_be_redeemed_once():
    store = TicketStore(FakeClock())
    ticket = store.issue("cust-aarav")
    store.redeem(ticket)

    assert store.redeem(ticket) is None


def test_ticket_is_valid_just_before_it_expires():
    clock = FakeClock()
    store = TicketStore(clock)
    ticket = store.issue("cust-aarav")
    clock.advance(seconds=DEFAULT_TICKET_TTL_SECONDS - 1)

    assert store.redeem(ticket) == "cust-aarav"


def test_ticket_is_rejected_once_its_lifetime_has_passed():
    clock = FakeClock()
    store = TicketStore(clock)
    ticket = store.issue("cust-aarav")
    clock.advance(seconds=DEFAULT_TICKET_TTL_SECONDS)

    assert store.redeem(ticket) is None


def test_unknown_ticket_is_rejected():
    assert TicketStore(FakeClock()).redeem("never-issued") is None


def test_tickets_are_unique_per_issue():
    store = TicketStore(FakeClock())

    assert store.issue("cust-aarav") != store.issue("cust-aarav")


def test_each_ticket_redeems_to_its_own_customer():
    store = TicketStore(FakeClock())
    first, second = store.issue("cust-aarav"), store.issue("cust-diya")

    assert (store.redeem(second), store.redeem(first)) == ("cust-diya", "cust-aarav")
