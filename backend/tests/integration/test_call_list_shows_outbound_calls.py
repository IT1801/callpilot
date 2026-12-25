"""Outbound calls are marked in the call list and detail with their campaign; inbound calls are not."""

import pytest

from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import LOAN_CAMPAIGN_NAME, reminder_call, wait_for_run_to_end
from tests.support import demo_call, wait_until


@pytest.fixture
def demo(make_shared_loop_app):
    app = make_shared_loop_app(llm_brain=demo_reply)
    app.sign_in()
    return app


def finished_calls(demo) -> list[dict]:
    wait_until(
        lambda: (
            (calls := demo.client.get("/api/calls").json())
            and all(call["endedAt"] for call in calls)
        ),
        "the calls to finish",
    )
    return demo.client.get("/api/calls").json()


def an_outbound_call_that_ends(demo) -> None:
    with reminder_call(demo, name=LOAN_CAMPAIGN_NAME) as reminder:
        reminder.call.say("no")
        reminder.call.wait_for_transcript(3)
        reminder.wait_for_the_server_to_hang_up()
    wait_for_run_to_end(demo, reminder.campaign_id)


def an_inbound_call_that_ends(demo) -> None:
    with demo_call(demo, "cust-diya") as call:
        call.say("yes")
        call.wait_for_transcript(3)


def test_an_outbound_call_in_the_list_says_outbound_and_names_its_campaign(demo):
    an_outbound_call_that_ends(demo)

    [call] = finished_calls(demo)

    assert (call["direction"], call["campaignName"]) == ("outbound", LOAN_CAMPAIGN_NAME)


def test_an_outbound_call_detail_says_outbound_and_names_its_campaign_with_the_transcript(demo):
    an_outbound_call_that_ends(demo)
    [call] = finished_calls(demo)

    detail = demo.client.get(f"/api/calls/{call['id']}").json()

    assert (detail["direction"], detail["campaignName"]) == ("outbound", LOAN_CAMPAIGN_NAME)
    assert detail["turns"] != []


def test_an_inbound_call_in_the_list_and_detail_has_neither_key(demo):
    an_inbound_call_that_ends(demo)
    [call] = finished_calls(demo)

    detail = demo.client.get(f"/api/calls/{call['id']}").json()

    for body in (call, detail):
        assert "direction" not in body
        assert "campaignName" not in body
        assert "campaign_name" not in body


def test_inbound_and_outbound_calls_side_by_side_each_keep_their_own_shape(demo):
    an_inbound_call_that_ends(demo)
    an_outbound_call_that_ends(demo)

    calls = {call["customerName"]: call for call in finished_calls(demo)}

    assert "direction" not in calls["Diya Kapoor"]
    assert calls["Aarav Mehta"]["direction"] == "outbound"
