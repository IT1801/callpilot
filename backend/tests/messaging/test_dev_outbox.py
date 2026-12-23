"""The in-memory developer outbox that stands in for text messages."""

from datetime import timedelta

from callpilot.messaging.outbox import MESSAGES_KEPT_PER_CUSTOMER, DevOutbox
from callpilot.messaging.sender import OutboxTextSender
from tests.support import START_OF_DAY_UTC, FakeClock


def test_a_customer_with_no_texts_has_an_empty_outbox():
    assert DevOutbox().newest_first("cust-diya") == []


def test_texts_come_back_newest_first():
    outbox = DevOutbox()
    for index, body in enumerate(["first", "second", "third"]):
        outbox.add(
            "cust-diya", "+91 91234 55678", body, START_OF_DAY_UTC + timedelta(minutes=index)
        )

    assert [m.body for m in outbox.newest_first("cust-diya")] == ["third", "second", "first"]


def test_each_customer_sees_only_their_own_texts():
    outbox = DevOutbox()
    outbox.add("cust-diya", "+91 91234 55678", "for Diya", START_OF_DAY_UTC)
    outbox.add("cust-aarav", "+91 98765 43210", "for Aarav", START_OF_DAY_UTC)

    assert [m.body for m in outbox.newest_first("cust-diya")] == ["for Diya"]


def test_every_text_gets_its_own_increasing_id_across_customers():
    outbox = DevOutbox()
    outbox.add("cust-diya", "+91 1", "a", START_OF_DAY_UTC)
    outbox.add("cust-aarav", "+91 2", "b", START_OF_DAY_UTC)
    outbox.add("cust-diya", "+91 1", "c", START_OF_DAY_UTC)

    ids = [m.id for m in outbox.newest_first("cust-diya")]
    assert ids == sorted(set(ids), reverse=True) and len(ids) == 2


def test_only_the_latest_fifty_texts_are_kept_for_a_customer():
    outbox = DevOutbox()
    for number in range(MESSAGES_KEPT_PER_CUSTOMER + 5):
        outbox.add("cust-diya", "+91 1", f"text {number}", START_OF_DAY_UTC)

    bodies = [m.body for m in outbox.newest_first("cust-diya")]
    assert len(bodies) == MESSAGES_KEPT_PER_CUSTOMER
    assert bodies[0] == f"text {MESSAGES_KEPT_PER_CUSTOMER + 4}"
    assert "text 0" not in bodies


def test_the_sender_puts_the_text_in_the_outbox_stamped_with_the_clock():
    outbox, clock = DevOutbox(), FakeClock()
    sender = OutboxTextSender(outbox, clock)

    sender("cust-diya", "+91 91234 55678", "hello")
    clock.advance(minutes=1)
    sender("cust-diya", "+91 91234 55678", "again")

    sent = outbox.newest_first("cust-diya")
    assert [(m.body, m.sent_at) for m in sent] == [
        ("again", START_OF_DAY_UTC + timedelta(minutes=1)),
        ("hello", START_OF_DAY_UTC),
    ]
