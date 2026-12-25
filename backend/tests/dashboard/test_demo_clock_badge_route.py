"""GET /api/campaigns/clock tells the campaign pages whether the clock is shifted and what time it shows."""

import pytest

from tests.collections_support import TODAY_AT_TEN_UTC


def clock_of(make_demo_app, **settings):
    demo = make_demo_app(**settings)
    demo.clock.now = TODAY_AT_TEN_UTC  # 15:30 IST on 30 December 2026
    demo.sign_in()
    return demo


def test_with_no_offset_the_clock_is_not_shifted_and_shows_the_real_ist_time(make_demo_app):
    demo = clock_of(make_demo_app)

    response = demo.client.get("/api/campaigns/clock")

    assert response.status_code == 200
    assert response.json() == {"isShifted": False, "nowIst": "2026-12-30T15:30:00+05:30"}


@pytest.mark.parametrize(
    ("offset", "now_ist"),
    [
        (600, "2026-12-31T01:30:00+05:30"),
        (-90, "2026-12-30T14:00:00+05:30"),
        (1440, "2026-12-31T15:30:00+05:30"),
    ],
)
def test_with_an_offset_the_clock_is_shifted_and_shows_the_shifted_ist_time(
    make_demo_app, offset, now_ist
):
    demo = clock_of(make_demo_app, demo_clock_offset_minutes=offset)

    assert demo.client.get("/api/campaigns/clock").json() == {
        "isShifted": True,
        "nowIst": now_ist,
    }


def test_an_offset_of_zero_still_counts_as_shifted_but_shows_the_real_time(make_demo_app):
    demo = clock_of(make_demo_app, demo_clock_offset_minutes=0)

    assert demo.client.get("/api/campaigns/clock").json() == {
        "isShifted": True,
        "nowIst": "2026-12-30T15:30:00+05:30",
    }


def test_the_shown_time_keeps_following_the_clock(make_demo_app):
    demo = clock_of(make_demo_app, demo_clock_offset_minutes=60)
    demo.clock.advance(minutes=5)

    assert demo.client.get("/api/campaigns/clock").json()["nowIst"] == "2026-12-30T16:35:00+05:30"


def test_the_clock_route_is_not_mistaken_for_a_campaign_id(make_demo_app):
    demo = clock_of(make_demo_app, demo_clock_offset_minutes=60)

    response = demo.client.get("/api/campaigns/clock")

    assert response.status_code == 200
    assert response.json() == {"isShifted": True, "nowIst": "2026-12-30T16:30:00+05:30"}
    assert demo.client.get("/api/campaigns/not-the-clock").status_code == 404


def test_the_clock_route_needs_a_signed_in_user(make_demo_app):
    demo = make_demo_app(demo_clock_offset_minutes=600)

    assert demo.client.get("/api/campaigns/clock").status_code == 401
