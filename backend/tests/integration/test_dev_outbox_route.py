"""GET /api/dev/outbox: the texts "sent" to the customer selected in "Calling as"."""

from datetime import timedelta

import pytest

from tests.support import START_OF_DAY_UTC

DIYA_PHONE = "+91 91234 55678"
AARAV_PHONE = "+91 98765 43210"


def put(demo_app, customer_id: str, phone: str, body: str, minutes: int = 0) -> None:
    demo_app.client.app.state.outbox.add(
        customer_id, phone, body, START_OF_DAY_UTC + timedelta(minutes=minutes)
    )


def get(demo_app, customer_id: str | None = "cust-diya"):
    params = {} if customer_id is None else {"customerId": customer_id}
    return demo_app.client.get("/api/dev/outbox", params=params)


# --- when it is off ---


def test_the_route_is_not_found_when_the_dev_outbox_is_off(make_demo_app):
    demo_app = make_demo_app(dev_outbox_enabled=False)

    assert get(demo_app).status_code == 404


def test_the_route_is_not_found_when_the_dev_outbox_is_off_with_real_providers(make_demo_app):
    demo_app = make_demo_app(dev_outbox_enabled=False, provider_mode="real")

    assert get(demo_app).status_code == 404


def test_the_demo_config_tells_the_page_the_outbox_is_off(make_demo_app):
    demo_app = make_demo_app(dev_outbox_enabled=False)

    assert demo_app.client.get("/api/demo/config").json()["devOutbox"] is False


# --- when it is on ---


@pytest.mark.parametrize("provider_mode", ["fake", "real"])
def test_the_route_answers_with_fake_and_with_real_providers(make_demo_app, provider_mode):
    demo_app = make_demo_app(provider_mode=provider_mode)
    put(demo_app, "cust-diya", DIYA_PHONE, "hello")

    response = get(demo_app)

    assert response.status_code == 200
    assert [m["body"] for m in response.json()] == ["hello"]


def test_the_demo_config_tells_the_page_the_outbox_is_on(demo_app):
    assert demo_app.client.get("/api/demo/config").json()["devOutbox"] is True


def test_an_empty_outbox_is_an_empty_list(demo_app):
    assert get(demo_app).json() == []


def test_the_route_needs_no_sign_in(demo_app):
    assert get(demo_app).status_code == 200


def test_only_texts_sent_to_the_asked_for_customer_are_returned(demo_app):
    put(demo_app, "cust-diya", DIYA_PHONE, "for Diya")
    put(demo_app, "cust-aarav", AARAV_PHONE, "for Aarav")

    assert [m["body"] for m in get(demo_app, "cust-aarav").json()] == ["for Aarav"]


def test_an_unknown_customer_gets_an_empty_list(demo_app):
    put(demo_app, "cust-diya", DIYA_PHONE, "for Diya")

    assert get(demo_app, "cust-nobody").json() == []


def test_texts_are_newest_first(demo_app):
    put(demo_app, "cust-diya", DIYA_PHONE, "old", minutes=0)
    put(demo_app, "cust-diya", DIYA_PHONE, "middle", minutes=1)
    put(demo_app, "cust-diya", DIYA_PHONE, "new", minutes=2)

    assert [m["body"] for m in get(demo_app).json()] == ["new", "middle", "old"]


def test_the_phone_number_is_masked(demo_app):
    put(demo_app, "cust-diya", DIYA_PHONE, "hello")

    [message] = get(demo_app).json()

    assert message["toMaskedPhone"] == "+91 ••••• 55678"
    assert "91234" not in str(message)


def test_each_text_carries_an_id_body_and_utc_time_the_page_can_show_in_ist(demo_app):
    put(demo_app, "cust-diya", DIYA_PHONE, "hello", minutes=3)

    [message] = get(demo_app).json()

    assert set(message) == {"id", "toMaskedPhone", "body", "sentAt"}
    assert message["sentAt"].startswith("2026-03-02T10:03:00")


def test_a_request_without_a_customer_is_rejected(demo_app):
    assert get(demo_app, None).status_code == 422
