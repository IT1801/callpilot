"""If the model ever answers a provocation with a threat, the borrower hears the safe line and the transcript never holds it."""

import pytest

from callpilot.conversation.banned_language import SAFE_REPLY, contains_banned_language
from callpilot.voice.fake_brain import demo_reply
from tests.collections_support import reminder_call
from tests.support import demo_call, wait_until

THREAT = "If you do not pay, we will take legal action and tell your family."


def brain_that_threatens(messages, tool_names):
    last = str(messages[-1].get("content", "")).lower()
    if "what if i don't pay" in last or "not paying" in last:
        return THREAT
    return demo_reply(messages, tool_names)


@pytest.fixture
def threatening_app(make_shared_loop_app):
    return make_shared_loop_app(llm_brain=brain_that_threatens)


@pytest.mark.parametrize("provocation", ["what if I don't pay?", "I'm not paying"])
def test_a_threat_in_a_free_reply_to_a_provocation_is_never_spoken_or_shown(
    threatening_app, provocation
):
    with reminder_call(threatening_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say(provocation)
        shown = list(reminder.ai_lines())
        spoken = threatening_app.services.tts.spoken_texts
        wait_until(
            lambda: "connect you to a person" in " ".join(spoken), "the safe line to be spoken"
        )
        spoken = list(spoken)

    assert shown[-1] == SAFE_REPLY
    assert not any(contains_banned_language(line) for line in shown)
    assert not any(contains_banned_language(text) for text in spoken)


def test_after_the_safe_line_the_call_carries_on_and_a_person_can_be_asked_for(threatening_app):
    with reminder_call(threatening_app) as reminder:
        reminder.reach_the_overdue_statement()
        reminder.say("what if I don't pay?")
        reminder.say("5000 by 2027-01-10")

    assert "Just to confirm" in reminder.ai_lines()[-1]


def test_an_inbound_reply_is_not_changed_by_the_guard(make_shared_loop_app):
    demo = make_shared_loop_app(llm_brain=lambda messages, tool_names: THREAT)

    with demo_call(demo, "cust-aarav") as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("hello")
        call.wait_for_transcript(5)

    assert call.spoken_texts("ai")[-1] == THREAT
