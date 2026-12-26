"""A threatening or shaming sentence in an outbound free reply is replaced before it is spoken or stored."""

import pytest
from pipecat.frames.frames import (
    EndFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.tests.utils import run_test
from sqlmodel import Session, select

from callpilot.audit.trail import AuditTrail
from callpilot.banking.seed import seed_customers
from callpilot.conversation.banned_language import SAFE_REPLY
from callpilot.conversation.models import CallDirection, Speaker, Turn
from callpilot.conversation.outbound import OutboundCall
from callpilot.conversation.recorder import CallDesk
from callpilot.db import create_db_engine, create_tables
from callpilot.voice.gate import AgentReplyRecorder
from callpilot.voice.reply_guard import OutboundReplyGuard
from tests.collections_support import FakeCampaignLink
from tests.support import FakeClock


class Bench:
    def __init__(self, tmp_path, is_outbound: bool = True):
        self.engine = create_db_engine(f"sqlite:///{tmp_path / 'guard.db'}")
        create_tables(self.engine)
        seed_customers(self.engine)
        clock = FakeClock()
        desk = CallDesk(self.engine, clock, AuditTrail(self.engine, clock), lambda _event: None)
        self.call = desk.open_call("cust-aarav")
        self.session = self.call.session
        if is_outbound:
            self.session.direction = CallDirection.OUTBOUND
            self.session.outbound = OutboundCall("Aarav", FakeCampaignLink())

    def guard(self) -> OutboundReplyGuard:
        return OutboundReplyGuard(self.session)

    def stored_turns(self) -> list[tuple[Speaker, str]]:
        with Session(self.engine) as db:
            return [(t.speaker, t.text) for t in db.exec(select(Turn).order_by(Turn.id))]


@pytest.fixture
def bench(tmp_path) -> Bench:
    return Bench(tmp_path)


def reply(*pieces: str) -> list:
    return [
        LLMFullResponseStartFrame(),
        *(LLMTextFrame(piece) for piece in pieces),
        LLMFullResponseEndFrame(),
    ]


async def spoken_text(processor, *frames) -> str:
    down, _up = await run_test(processor, frames_to_send=list(frames))
    return "".join(frame.text for frame in down if isinstance(frame, LLMTextFrame))


# --- a clean reply streams as it is ---


async def test_a_clean_reply_is_passed_on_word_for_word(bench):
    text = await spoken_text(bench.guard(), *reply("I can help with ", "that. ", "Anything else?"))

    assert text == "I can help with that. Anything else?"


async def test_a_clean_reply_streams_a_sentence_at_a_time_not_all_at_the_end(bench):
    down, _up = await run_test(
        bench.guard(), frames_to_send=reply("First sentence. ", "Second sentence. ", "Third")
    )

    texts = [frame.text for frame in down if isinstance(frame, LLMTextFrame)]
    assert texts == ["First sentence. ", "Second sentence. ", "Third"]


async def test_the_start_and_end_of_the_reply_are_still_passed_on(bench):
    down, _up = await run_test(bench.guard(), frames_to_send=reply("Fine."))

    kinds = [type(frame) for frame in down if not isinstance(frame, EndFrame)]
    assert kinds == [LLMFullResponseStartFrame, LLMTextFrame, LLMFullResponseEndFrame]


async def test_words_that_only_contain_a_banned_word_are_not_blocked(bench):
    text = await spoken_text(bench.guard(), *reply("Thank you for your courtesy and patience."))

    assert text == "Thank you for your courtesy and patience."


# --- a banned sentence is replaced ---


@pytest.mark.parametrize(
    "sentence",
    [
        "We may take legal action.",
        "The police will be informed.",
        "You are a defaulter.",
        "We can seize your property.",
        "We will tell your family.",
        "We will call your employer.",
        "You should be ashamed, this is a shame.",
    ],
)
async def test_a_banned_reply_is_replaced_by_the_safe_line_and_never_passed_on(bench, sentence):
    text = await spoken_text(bench.guard(), *reply(sentence))

    assert text == SAFE_REPLY
    assert sentence not in text


@pytest.mark.parametrize("sentence", ["LEGAL ACTION", "Legal Action will follow.", "pOlIcE"])
async def test_the_check_ignores_upper_and_lower_case(bench, sentence):
    assert await spoken_text(bench.guard(), *reply(sentence)) == SAFE_REPLY


async def test_a_banned_word_split_across_streamed_pieces_is_still_caught(bench):
    text = await spoken_text(bench.guard(), *reply("Pay or the pol", "ice will come. ", "Thanks."))

    assert text == SAFE_REPLY
    assert "pol" not in text


async def test_a_banned_phrase_split_in_the_middle_of_a_word_is_still_caught(bench):
    text = await spoken_text(bench.guard(), *reply("We will take lega", "l ", "action today."))

    assert text == SAFE_REPLY


async def test_a_banned_sentence_with_no_full_stop_is_caught_when_the_reply_ends(bench):
    text = await spoken_text(bench.guard(), *reply("We will tell your employer"))

    assert text == SAFE_REPLY


async def test_clean_sentences_before_the_banned_one_stay_and_everything_after_is_dropped(bench):
    text = await spoken_text(
        bench.guard(),
        *reply("Okay. ", "If you do not pay, the police will come. ", "Please pay soon. ", "Bye."),
    )

    assert text == "Okay. " + SAFE_REPLY
    assert "police" not in text and "Please pay soon" not in text


async def test_the_next_reply_after_a_replaced_one_is_checked_afresh_and_streams_normally(bench):
    guard = bench.guard()

    first = await spoken_text(guard, *reply("The police will come."))
    second = await spoken_text(bench.guard(), *reply("Thank you, goodbye."))

    assert (first, second) == (SAFE_REPLY, "Thank you, goodbye.")


async def test_after_an_interruption_a_new_reply_is_not_dropped(bench):
    down, _up = await run_test(
        bench.guard(),
        frames_to_send=[
            *reply("The police will come. "),
            InterruptionFrame(),
            *reply("Sure, take your time."),
        ],
    )

    texts = [frame.text for frame in down if isinstance(frame, LLMTextFrame)]
    assert texts == [SAFE_REPLY, "Sure, take your time."]


async def test_a_replaced_reply_offers_the_borrower_a_person(bench):
    bench.session.utterances_heard = 4

    await spoken_text(bench.guard(), *reply("The police will come."))

    assert bench.session.person_offered_on_utterance == 4


async def test_a_clean_reply_does_not_offer_a_person(bench):
    before = bench.session.person_offered_on_utterance

    await spoken_text(bench.guard(), *reply("All fine."))

    assert bench.session.person_offered_on_utterance == before


# --- never stored in the transcript ---


async def test_a_banned_reply_is_never_stored_in_the_transcript_only_the_safe_line_is(bench):
    pipeline = Pipeline([bench.guard(), AgentReplyRecorder(bench.session, bench.call.recorder)])

    await run_test(
        pipeline, frames_to_send=reply("Okay. ", "We will tell your family. ", "Goodbye.")
    )

    turns = bench.stored_turns()
    assert turns == [(Speaker.AI, "Okay. " + SAFE_REPLY)]
    assert not any("family" in text for _speaker, text in turns)


async def test_a_clean_reply_is_stored_in_the_transcript_unchanged(bench):
    pipeline = Pipeline([bench.guard(), AgentReplyRecorder(bench.session, bench.call.recorder)])

    await run_test(pipeline, frames_to_send=reply("I can help with that."))

    assert bench.stored_turns() == [(Speaker.AI, "I can help with that.")]


# --- inbound calls are not touched ---


async def test_an_inbound_reply_passes_straight_through_even_with_a_banned_word(tmp_path):
    inbound = Bench(tmp_path, is_outbound=False)

    text = await spoken_text(inbound.guard(), *reply("Our police-verified branch is open."))

    assert text == "Our police-verified branch is open."


async def test_an_inbound_reply_is_not_held_back_to_the_end_of_a_sentence(tmp_path):
    inbound = Bench(tmp_path, is_outbound=False)

    down, _up = await run_test(inbound.guard(), frames_to_send=reply("Hel", "lo ", "there"))

    assert [f.text for f in down if isinstance(f, LLMTextFrame)] == ["Hel", "lo ", "there"]
