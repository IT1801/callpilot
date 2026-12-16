"""A failing, odd or badly shaped model summary never costs the caller their escalation."""

import json

import pytest
from loguru import logger
from sqlmodel import Session, select

import callpilot.app as app_module
from callpilot.conversation import lines
from callpilot.conversation.summary import ModelNarrator, parse_narrative, template_narrative
from callpilot.escalation.handover import HandoverContext
from callpilot.escalation.models import Escalation, EscalationReason
from callpilot.voice.fake_brain import FakeToolCall
from tests.escalation.test_escalation_lifecycle import Bench
from tests.support import demo_call, wait_until

SECRET = "account 501200004821 for Aarav Mehta"
ALL_REASONS = list(EscalationReason)


def context_for(reason=EscalationReason.HUMAN_REQUESTED, actions=()) -> HandoverContext:
    return HandoverContext(reason, "T0", (), (), tuple(actions))


def reply(summary, reason="The caller asked for a person.", next_step="Ask what they need."):
    return json.dumps({"reason": reason, "summary": summary, "next_step": next_step})


async def narrate_with(completion: str, context=None):
    async def complete(_system: str, _user: str) -> str:
        return completion

    return await ModelNarrator(complete)(context or context_for())


# --- any failure of the completer falls back to the template ---


@pytest.mark.parametrize(
    "error",
    [IndexError("list index out of range"), RuntimeError(SECRET), KeyError("choices"), OSError()],
    ids=["empty-choices", "runtime-error", "key-error", "os-error"],
)
async def test_any_error_from_the_model_call_falls_back_to_the_template(error):
    async def failing(_system: str, _user: str) -> str:
        raise error

    narrative = await ModelNarrator(failing)(context_for())

    assert narrative == template_narrative(context_for())


async def test_the_log_names_only_the_exception_type_never_its_message():
    messages: list[str] = []
    logger.add(lambda message: messages.append(str(message)), level="WARNING")

    async def failing(_system: str, _user: str) -> str:
        raise RuntimeError(SECRET)

    await ModelNarrator(failing)(context_for())

    logged = " ".join(messages)
    assert "RuntimeError" in logged
    assert "501200004821" not in logged and "Aarav" not in logged


# --- fields must be text ---


@pytest.mark.parametrize("bad", [None, 5, 1.5, ["a", "b"], {"x": 1}, True])
@pytest.mark.parametrize("field", ["reason", "summary", "next_step"])
async def test_a_field_that_is_not_text_makes_the_whole_reply_fall_back_to_the_template(field, bad):
    fields = {
        "reason": "The caller asked for a person.",
        "summary": "First sentence. Second sentence.",
        "next_step": "Ask what they need.",
    }
    fields[field] = bad

    narrative = await narrate_with(json.dumps(fields))

    assert narrative == template_narrative(context_for())


# --- a summary is 2 to 3 sentences ---


@pytest.mark.parametrize(
    ("summary", "accepted"),
    [
        ("Just one sentence.", False),
        ("One. Two.", True),
        ("One. Two. Three.", True),
        ("One. Two. Three. Four.", False),
        ("One. Two. Three. Four. Five.", False),
        ("Is anyone there? Yes, the caller is!", True),
        ("The caller owes ₹1.5 lakh. They want a person.", True),
        ("The balance was 1,24,350.50 rupees. They want a person.", True),
        ("One. Two. Three.   ", True),
    ],
)
async def test_only_summaries_of_two_or_three_sentences_are_accepted(summary, accepted):
    narrative = await narrate_with(reply(summary))

    assert (narrative.ai_summary == summary.strip()) is accepted
    if not accepted:
        assert narrative == template_narrative(context_for())


def test_parse_narrative_refuses_a_one_sentence_summary():
    with pytest.raises(ValueError):
        parse_narrative(reply("Only one sentence."))


@pytest.mark.parametrize("reason", ALL_REASONS)
@pytest.mark.parametrize("actions", [(), ("Asked for verification details",), ("A", "B", "C")])
def test_the_template_summary_is_always_accepted_as_two_to_three_sentences(reason, actions):
    template = template_narrative(context_for(reason, actions))

    parsed = parse_narrative(
        reply(template.ai_summary, template.reason_text, template.suggested_next_step)
    )

    assert parsed.ai_summary == template.ai_summary


async def test_an_abbreviation_does_not_count_as_a_sentence_end():
    summary = "Mr. Mehta asked for a person. He was not verified. He sounded upset."

    narrative = await narrate_with(reply(summary))

    assert narrative.ai_summary == summary


# --- the flow guards the narrator itself ---


class ExplodingNarrator:
    async def __call__(self, _context):
        raise RuntimeError(SECRET)


def bench_with_exploding_narrator(engine, has_free_supervisor: bool) -> Bench:
    bench = Bench(engine, has_free_supervisor)
    bench.flow._services = type(bench.flow._services)(
        bench.service, ExplodingNarrator(), lambda: bench.free
    )
    return bench


async def test_a_narrator_that_raises_still_creates_the_escalation_with_the_template(seeded_engine):
    bench = bench_with_exploding_narrator(seeded_engine, has_free_supervisor=True)

    escalation = await bench.start_and_wait_for_escalation()

    expected = template_narrative(context_for())
    assert escalation.ai_summary == expected.ai_summary
    assert escalation.reason_text == expected.reason_text


async def test_a_narrator_that_raises_still_gives_the_hold_a_two_minute_deadline(seeded_engine):
    bench = bench_with_exploding_narrator(seeded_engine, has_free_supervisor=True)
    await bench.start_and_wait_for_escalation()

    bench.clock.advance(minutes=1, seconds=59)
    assert bench.flow.next_action() is None
    bench.clock.advance(seconds=1)

    assert bench.flow.next_action().text == lines.CALLBACK_PROMISE


async def test_a_narrator_that_raises_with_nobody_free_still_goes_to_callback(seeded_engine):
    bench = bench_with_exploding_narrator(seeded_engine, has_free_supervisor=False)

    await bench.start_and_wait_for_escalation()

    assert bench.flow.next_action().text == lines.CALLBACK_PROMISE


async def test_settling_after_a_narrator_failure_does_not_raise(seeded_engine):
    bench = bench_with_exploding_narrator(seeded_engine, has_free_supervisor=True)
    await bench.start_and_wait_for_escalation()

    await bench.flow.settle()

    assert bench.abandon_calls == 1


# --- over a real call ---


@pytest.fixture
def model_that_fails(monkeypatch):
    async def complete(_system: str, _user: str) -> str:
        raise IndexError("list index out of range")

    monkeypatch.setattr(app_module, "build_narrator", lambda _settings: ModelNarrator(complete))


def the_escalation(demo_app) -> Escalation:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).one()


def test_a_real_call_with_no_one_free_still_gets_its_callback_when_the_model_fails(
    make_demo_app, model_that_fails
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        call.wait_for_transcript(6)
        wait_until(lambda: the_escalation(demo_app).status.value == "callback_needed", "callback")

    assert call.spoken_texts("ai")[-1] == lines.CALLBACK_PROMISE
    assert the_escalation(demo_app).ai_summary.startswith("The caller asked to speak to a person.")


def test_a_real_call_on_hold_is_held_not_dropped_when_the_model_fails(
    make_demo_app, model_that_fails
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: _has_escalation(demo_app), "the escalation")
        assert the_escalation(demo_app).status.value == "waiting"

        demo_app.clock.advance(minutes=2)
        call.wait_for_transcript(6)

        assert call.spoken_texts("ai")[-1] == lines.CALLBACK_PROMISE
    assert the_escalation(demo_app).status.value == "callback_needed"


def _has_escalation(demo_app) -> bool:
    with Session(demo_app.engine) as db:
        return db.exec(select(Escalation)).first() is not None


def test_a_caller_who_leaves_after_a_model_failure_still_leaves_a_callback(
    make_demo_app, model_that_fails
):
    demo_app = make_demo_app(llm_replies=[FakeToolCall("request_human")])

    with demo_app.free_supervisor(), demo_call(demo_app) as call:
        call.say("yes")
        call.wait_for_transcript(3)
        call.say("a person please")
        wait_until(lambda: _has_escalation(demo_app), "the escalation")
    wait_until(lambda: the_escalation(demo_app).status.value == "callback_needed", "callback")


async def test_the_flow_logs_only_the_type_of_a_narrator_failure(seeded_engine):
    messages: list[str] = []
    logger.add(lambda message: messages.append(str(message)), level="WARNING")
    bench = bench_with_exploding_narrator(seeded_engine, has_free_supervisor=True)

    await bench.start_and_wait_for_escalation()

    logged = " ".join(messages)
    assert "RuntimeError" in logged
    assert "501200004821" not in logged and "Aarav" not in logged
