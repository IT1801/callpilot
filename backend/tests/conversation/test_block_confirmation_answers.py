"""The yes / no / unclear reading of the caller's answer to "Shall I block it?"."""

import pytest

from callpilot.banking.models import CardBlockReason, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.card_block import CardBlockRequest
from callpilot.conversation.confirmation import (
    AFFIRMATIVE_WORDS,
    PLAIN_YES_FILLER_WORDS,
    UNFINISHED_ENDING,
    Confirmation,
    asks_to_repeat,
    classify_card_block_confirmation,
    classify_confirmation,
)
from callpilot.conversation.every_card_confirmation import is_clear_yes_to_every_card
from callpilot.conversation.session import AskLLM, CallSession, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.verification.policy import Action
from tests.card_choice_support import AARAV_CREDIT, AARAV_DEBIT, ChoiceBench
from tests.card_support import CardBench, card_rows

CARD = "debit card ending 6183"


@pytest.mark.parametrize(
    "answer",
    [
        "yes",
        "Yes.",
        "yeah",
        "yes please",
        "yes, block it",
        "go ahead",
        "okay",
        "sure",
        "do it",
        "yes block it",
        "please do",
        "block it",
        "that's right, block it",
        "Yes, go ahead.",
    ],
)
def test_a_plain_agreement_is_a_yes(answer):
    assert classify_confirmation(answer) is Confirmation.YES


@pytest.mark.parametrize("answer", ["no", "No.", "nope", "no don't", "cancel", "not now"])
def test_a_plain_refusal_is_a_no(answer):
    assert classify_confirmation(answer) is Confirmation.NO


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "hmm",
        "what card is that",
        "yes but which card is it",
        "yes? I am not sure",
        "yes no",
        "maybe",
        "my card was lost yesterday near the station and I am very upset about it okay",
    ],
)
def test_anything_ambiguous_is_unclear(answer):
    assert classify_confirmation(answer) is Confirmation.UNCLEAR


@pytest.mark.parametrize(
    "answer",
    [
        "don't block it",
        "Don't block it.",
        "do not block it",
        "no don't",
        "please don't",
        "no, do not do it",
        "never block it",
    ],
)
def test_a_refusal_that_contains_the_word_block_is_a_no_and_never_a_yes(answer):
    assert classify_confirmation(answer) is Confirmation.NO


@pytest.mark.parametrize(
    "answer",
    [
        "ok hang on",
        "okay, give me a second",
        "okay let me check",
        "sure, just a moment",
        "yes actually let me think",
        "hmm, okay I guess",
        "is that correct",
        "wait",
        "hold on",
        "yes, one sec",
        "okay, give me a minute",
        "um okay",
        "uh yes",
        "yes maybe",
        "I'm not sure",
        "yes I'm not sure",
    ],
)
def test_hesitation_or_deferral_is_unclear_even_beside_an_agreement(answer):
    assert classify_confirmation(answer) is Confirmation.UNCLEAR


@pytest.mark.parametrize(
    "answer",
    [
        "is that correct",
        "are you sure",
        "can you check which card",
        "could you say it again okay",
        "will it be blocked right away",
        "would that cancel my account",
        "should I say yes",
        "do you mean the debit card",
        "does that confirm it",
        "what is that okay",
        "which card",
        "how long does it take okay",
        "why do you ask sure",
    ],
)
def test_an_answer_that_opens_with_a_question_word_is_unclear(answer):
    assert classify_confirmation(answer) is Confirmation.UNCLEAR


def test_a_yes_that_follows_a_question_word_later_in_the_answer_is_still_a_yes():
    assert classify_confirmation("yes, do it") is Confirmation.YES


def test_a_contradictory_answer_is_never_a_yes():
    assert classify_confirmation("yes no") is not Confirmation.YES


def test_a_yes_buried_in_a_long_answer_is_not_trusted():
    assert classify_confirmation("yes " + "so " * 12 + "done") is Confirmation.UNCLEAR


@pytest.mark.parametrize(
    "text",
    [
        "can you repeat that",
        "say that again",
        "once more please",
        "read it slowly",
        "I didn't catch that",
        "I didn\u2019t catch that",
        "didnt get that",
    ],
)
def test_asking_to_hear_it_again_is_recognised(text):
    assert asks_to_repeat(text) is True


@pytest.mark.parametrize("text", ["thanks", "what is my balance", "no"])
def test_other_phrases_are_not_a_request_to_repeat(text):
    assert asks_to_repeat(text) is False


def confirming_session() -> CallSession:
    session = CallSession("call-1", "cust-diya", state=CallState.CONFIRMING_CARD_BLOCK)
    session.card_block = CardBlockRequest(
        CardBlockReason.LOST, card_ids=("card-cust-diya-debit",), card_label=CARD
    )
    return session


def test_a_yes_hands_the_block_to_code_without_asking_the_model():
    reply = confirming_session().handle_utterance("yes")

    assert reply == RunCodeAction(Action.BLOCK_CARD)


def test_a_no_blocks_nothing_and_goes_back_to_the_verified_state():
    session = confirming_session()

    reply = session.handle_utterance("no")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)
    assert session.state is CallState.T2_VERIFIED


def test_an_unclear_answer_asks_once_more_naming_the_card():
    session = confirming_session()

    reply = session.handle_utterance("hmm what")

    assert reply == SpeakExact(lines.confirm_card_to_block_again(CARD))
    assert session.state is CallState.CONFIRMING_CARD_BLOCK


def test_a_second_unclear_answer_counts_as_no():
    session = confirming_session()
    session.handle_utterance("hmm what")

    reply = session.handle_utterance("what do you mean")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)
    assert session.state is CallState.T2_VERIFIED


def test_a_yes_after_one_unclear_answer_still_blocks():
    session = confirming_session()
    session.handle_utterance("hmm what")

    assert session.handle_utterance("yes") == RunCodeAction(Action.BLOCK_CARD)


def test_the_model_is_never_asked_during_the_confirmation():
    session = confirming_session()

    replies = [session.handle_utterance(text) for text in ("hmm what", "tell me my balance")]

    assert not any(isinstance(reply, AskLLM) for reply in replies)


def blocked_session(reference: str = "REF-ABCD2345") -> CallSession:
    session = CallSession("call-1", "cust-diya", state=CallState.T2_VERIFIED)
    session.card_block = CardBlockRequest(CardBlockReason.LOST, reference=reference)
    return session


def test_the_reference_is_read_again_once_when_the_caller_asks():
    reply = blocked_session().handle_utterance("can you repeat that")

    assert reply == SpeakExact(lines.reference_again("A B C D, 2 3 4 5"))


def test_the_reference_is_not_read_a_second_time():
    session = blocked_session()
    session.handle_utterance("can you repeat that")

    assert isinstance(session.handle_utterance("say that again"), AskLLM)


def test_asking_to_repeat_before_any_block_goes_to_the_model():
    session = CallSession("call-1", "cust-diya", state=CallState.T2_VERIFIED)

    assert isinstance(session.handle_utterance("say that again"), AskLLM)


def test_the_reference_is_spoken_as_two_groups_of_four_characters():
    reply = blocked_session("REF-K7Q2MX9P").handle_utterance("repeat that")

    assert "K 7 Q 2, M X 9 P" in reply.text


# --- a refusal in any spelling is never a yes ---

REFUSALS_IN_ANY_SPELLING = [
    "I wouldn't block it",
    "I'd rather you didn't block it",
    "you shouldn't block it",
    "I wouldn\u2019t block it",
    "wouldnt block it",
    "I cannot",
]

NOT_A_CLEAR_ANSWER = [
    "I can't confirm",
    "unblock it",
    "I didn't say block it",
    "I didn't get what you said",
]

CLEAR_AGREEMENTS = ["yes", "yes please block it", "go ahead", "sure, I want that"]


@pytest.mark.parametrize("answer", REFUSALS_IN_ANY_SPELLING)
def test_a_refusal_in_any_spelling_is_a_no(answer):
    assert classify_confirmation(answer) is Confirmation.NO


@pytest.mark.parametrize("answer", NOT_A_CLEAR_ANSWER)
def test_an_answer_that_is_not_a_clear_yes_or_no_is_unclear(answer):
    assert classify_confirmation(answer) is Confirmation.UNCLEAR


@pytest.mark.parametrize("answer", CLEAR_AGREEMENTS)
def test_a_clear_agreement_is_a_yes_even_with_the_word_block_or_want(answer):
    assert classify_confirmation(answer) is Confirmation.YES


@pytest.mark.parametrize("answer", REFUSALS_IN_ANY_SPELLING + NOT_A_CLEAR_ANSWER)
def test_neither_a_refusal_nor_an_unclear_answer_is_ever_a_yes(answer):
    assert classify_confirmation(answer) is not Confirmation.YES


def test_a_refusal_with_a_curly_apostrophe_blocks_nothing_and_ends_the_confirmation():
    session = confirming_session()

    reply = session.handle_utterance("I wouldn\u2019t block it")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)


# --- with several cards, only a real yes confirms them all ---


@pytest.mark.parametrize(
    "answer",
    [
        "do",
        "go",
        "ahead",
        "them",
        "both",
        "do it",
        "yes?",
        "no",
        "yes, all I need is the lost card",
        "",
        "yes but only the debit",
        "yes, the credit",
        "yes 7716",
    ],
)
def test_with_several_cards_a_bare_word_a_question_or_a_qualified_yes_is_not_a_yes(answer):
    assert is_clear_yes_to_every_card(answer) is False


@pytest.mark.parametrize(
    "answer",
    [
        "yes",
        "ok",
        "yes both",
        "okay all of them",
        "go ahead",
        "please do",
        "haan ji",
        "Yes, both of them.",
        "yeah block all the cards",
    ],
)
def test_with_several_cards_a_real_yes_word_or_phrase_is_a_yes(answer):
    assert is_clear_yes_to_every_card(answer) is True


@pytest.mark.parametrize(
    "answer", ["no don't", "yes but don't block the credit", "yes I wouldn\u2019t", "never yes"]
)
def test_with_several_cards_a_negation_beside_a_yes_is_not_a_yes(answer):
    assert is_clear_yes_to_every_card(answer) is False


def two_card_confirming_session() -> CallSession:
    session = CallSession("call-1", "cust-aarav", state=CallState.CONFIRMING_CARD_BLOCK)
    session.card_block = CardBlockRequest(
        CardBlockReason.LOST,
        card_ids=("card-cust-aarav-debit", "card-cust-aarav-credit"),
        card_label="debit card ending 3052 and credit card ending 7716",
    )
    return session


@pytest.mark.parametrize("answer", ["do", "them", "go", "yes, all I need is the lost card"])
def test_with_two_cards_a_loose_answer_does_not_block_them(answer):
    reply = two_card_confirming_session().handle_utterance(answer)

    assert reply != RunCodeAction(Action.BLOCK_CARD)


@pytest.mark.parametrize("answer", ["yes both", "okay all of them", "please do"])
def test_with_two_cards_a_clear_yes_hands_the_block_to_code(answer):
    reply = two_card_confirming_session().handle_utterance(answer)

    assert reply == RunCodeAction(Action.BLOCK_CARD)


# --- asking for a person while the agent waits for the yes ---


@pytest.fixture
def waiting_for_the_yes(seeded_engine) -> CardBench:
    bench = CardBench(seeded_engine)
    bench.reach_confirmation()
    return bench


def test_asking_for_someone_while_confirming_sends_the_request_for_a_person(waiting_for_the_yes):
    reply = waiting_for_the_yes.session.handle_utterance("can I speak to someone")

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)


def test_asking_for_someone_while_confirming_puts_the_call_with_a_person(waiting_for_the_yes):
    bench = waiting_for_the_yes
    bench.session.handle_utterance("can I speak to someone")

    bench.run_code_action(Action.REQUEST_HUMAN)

    assert bench.session.state is CallState.AWAITING_HUMAN


def test_asking_for_someone_blocks_nothing(waiting_for_the_yes):
    bench = waiting_for_the_yes
    bench.session.handle_utterance("can I speak to someone")
    bench.run_code_action(Action.REQUEST_HUMAN)

    assert card_rows(bench.engine)["card-cust-diya-debit"].status is CardStatus.ACTIVE


def test_a_yes_that_mentions_someone_is_asked_again_not_taken_as_a_yes(waiting_for_the_yes):
    reply = waiting_for_the_yes.session.handle_utterance("yes someone stole it, block it")

    assert reply == SpeakExact(lines.confirm_card_to_block_again("debit card ending 6183"))
    assert waiting_for_the_yes.session.state is CallState.CONFIRMING_CARD_BLOCK


# --- an outright request for a person beats a yes, with one card or several ---

OUTRIGHT_PERSON_REQUESTS = [
    "okay, let me speak to a person",
    "yes, connect me to someone",
    "ok I want an agent",
    "ok talk to a human",
    "yes put me through to a supervisor",
    "ok I need a manager",
]


@pytest.mark.parametrize("said", OUTRIGHT_PERSON_REQUESTS)
def test_a_yes_that_also_asks_for_a_person_sends_the_request_for_a_person(
    waiting_for_the_yes, said
):
    reply = waiting_for_the_yes.session.handle_utterance(said)

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)


@pytest.mark.parametrize("said", OUTRIGHT_PERSON_REQUESTS)
def test_a_yes_that_also_asks_for_a_person_blocks_nothing_and_hands_over(waiting_for_the_yes, said):
    bench = waiting_for_the_yes
    bench.session.handle_utterance(said)

    bench.run_code_action(Action.REQUEST_HUMAN)

    assert bench.session.state is CallState.AWAITING_HUMAN
    assert card_rows(bench.engine)["card-cust-diya-debit"].status is CardStatus.ACTIVE


@pytest.fixture
def waiting_for_the_yes_on_two_cards(seeded_engine) -> ChoiceBench:
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    bench.choose("both")
    assert bench.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert len(bench.session.card_block.card_ids) == 2
    return bench


@pytest.mark.parametrize("said", OUTRIGHT_PERSON_REQUESTS)
def test_with_two_cards_a_yes_that_also_asks_for_a_person_hands_over_and_blocks_nothing(
    waiting_for_the_yes_on_two_cards, said
):
    bench = waiting_for_the_yes_on_two_cards

    reply = bench.session.handle_utterance(said)
    bench.run_code_action(Action.REQUEST_HUMAN)

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)
    assert bench.session.state is CallState.AWAITING_HUMAN
    statuses = card_rows(bench.engine)
    assert statuses[AARAV_DEBIT].status is CardStatus.ACTIVE
    assert statuses[AARAV_CREDIT].status is CardStatus.ACTIVE


def test_with_two_cards_a_yes_that_mentions_someone_is_not_a_clear_yes_and_never_blocks(
    waiting_for_the_yes_on_two_cards,
):
    reply = waiting_for_the_yes_on_two_cards.session.handle_utterance(
        "yes someone stole them, block them all"
    )

    assert reply != RunCodeAction(Action.BLOCK_CARD)


def test_with_two_cards_a_plain_request_for_someone_still_sends_the_request_for_a_person(
    waiting_for_the_yes_on_two_cards,
):
    reply = waiting_for_the_yes_on_two_cards.session.handle_utterance("can I speak to someone")

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)


# --- taking the yes back is never a yes ---

RETRACTIONS = [
    "ok forget it",
    "okay, nevermind",
    "ok never mind",
    "sure, scratch that",
    "yes, just kidding",
    "ok I found it",
    "yes I found it",
    "ok, block it tomorrow",
    "ok ruko",
    "ok rehne do",
    "ok na",
    "ok naa",
    "yeah right",
    "yes, the other one",
]


@pytest.mark.parametrize("answer", RETRACTIONS)
def test_a_yes_that_is_taken_back_is_unclear_for_one_card(answer):
    assert classify_confirmation(answer) is Confirmation.UNCLEAR


@pytest.mark.parametrize("answer", RETRACTIONS)
def test_a_yes_that_is_taken_back_is_not_a_yes_for_several_cards(answer):
    assert is_clear_yes_to_every_card(answer) is False


def test_a_retraction_asks_once_more_and_a_second_one_blocks_nothing():
    session = confirming_session()

    first = session.handle_utterance("ok forget it")
    second = session.handle_utterance("yes, just kidding")

    assert first == SpeakExact(lines.confirm_card_to_block_again(CARD))
    assert second == SpeakExact(lines.NOTHING_BLOCKED)
    assert session.state is CallState.T2_VERIFIED


def test_a_retraction_never_hands_the_block_to_code_for_two_cards():
    session = two_card_confirming_session()

    replies = [session.handle_utterance("okay both, never mind")]

    assert RunCodeAction(Action.BLOCK_CARD) not in replies


@pytest.mark.parametrize("answer", ["no, forget it", "no, never mind"])
def test_a_no_that_is_also_taken_back_is_still_a_no(answer):
    assert classify_confirmation(answer) is Confirmation.NO


@pytest.mark.parametrize(
    "answer", ["yes", "yes please block it", "go ahead", "sure, I want that", "okay"]
)
def test_the_plain_agreements_are_still_a_yes_beside_the_retraction_rules(answer):
    assert classify_confirmation(answer) is Confirmation.YES


# --- words that only look like retraction words ---


@pytest.mark.parametrize(
    "answer",
    ["yes nation", "yes foundation", "yes forgetful", "yes the other card", "ok one more time"],
)
def test_a_word_that_only_contains_a_retraction_word_is_still_a_yes(answer):
    assert classify_confirmation(answer) is Confirmation.YES


def test_a_yes_that_says_the_card_was_found_out_stolen_is_unclear_and_asks_again():
    assert classify_confirmation("yes, I found out it was stolen, block it") is Confirmation.UNCLEAR


# --- the card-block confirmation keeps a yes only when nothing but yes-words is left ---

PLAIN_YESES = [
    "yes",
    "yes please",
    "go ahead",
    "okay",
    "do it",
    "please do",
    "block it",
    "that's right, block it",
    "yes, that's the one",
    "sure, I want that",
    "yes please block it",
    "okay, go ahead and block it",
    "sure, block it please",
    "yes, block it now",
    "yes, please block my card",
    "correct",
]

A_YES_WITH_SOMETHING_ELSE = [
    "ok, leave it",
    "yes leave it for now",
    "sure, skip it",
    "yes, I'll call back",
    "ok I'll do it myself",
    "ok, I changed my mind",
    "ok, ignore that",
    "ok, that's the wrong card",
    "yes, wrong card",
    "yes, it's in my bag after all",
    "ok I've got it now",
    "yes block it next week",
    "ok, block it in an hour",
    "yes it was stolen, block it",
    "yes someone stole it, block it",
    "yes, the debit",
    "yes nation",
]

WORDS_OUTSIDE_THE_ALLOW_LIST = [
    "leave", "skip", "tomorrow", "stolen", "wrong", "later", "bag", "myself", "ignore", "mind",
    "changed", "found", "debit", "credit", "week", "hour", "call", "back", "wallet", "friend",
    "nation", "stole", "hold", "except",
]  # fmt: skip


@pytest.mark.parametrize("answer", PLAIN_YESES)
def test_a_plain_yes_to_blocking_the_card_is_a_yes(answer):
    assert classify_card_block_confirmation(answer) is Confirmation.YES


@pytest.mark.parametrize("answer", A_YES_WITH_SOMETHING_ELSE)
def test_a_yes_with_anything_else_in_it_is_unclear_and_never_a_yes(answer):
    assert classify_card_block_confirmation(answer) is Confirmation.UNCLEAR


@pytest.mark.parametrize("extra_word", WORDS_OUTSIDE_THE_ALLOW_LIST)
def test_a_yes_followed_by_any_word_outside_the_allow_list_is_never_a_yes(extra_word):
    assert extra_word not in AFFIRMATIVE_WORDS | PLAIN_YES_FILLER_WORDS

    assert classify_card_block_confirmation(f"yes {extra_word}") is not Confirmation.YES
    assert classify_card_block_confirmation(f"yes, block it {extra_word}") is not Confirmation.YES


@pytest.mark.parametrize("answer", ["no", "don't block it", "I wouldn't block it", "cancel"])
def test_a_no_to_blocking_the_card_is_still_a_no(answer):
    assert classify_card_block_confirmation(answer) is Confirmation.NO


@pytest.mark.parametrize("answer", ["hmm", "what card is that", "is that correct", ""])
def test_an_unclear_answer_to_blocking_the_card_is_still_unclear(answer):
    assert classify_card_block_confirmation(answer) is Confirmation.UNCLEAR


def test_the_general_yes_reading_is_unchanged_by_the_card_block_rule():
    assert classify_confirmation("yes nation") is Confirmation.YES


@pytest.mark.parametrize("answer", A_YES_WITH_SOMETHING_ELSE)
def test_a_yes_with_something_else_does_not_block_the_card_in_the_call(answer):
    reply = confirming_session().handle_utterance(answer)

    assert reply != RunCodeAction(Action.BLOCK_CARD)


# --- more outright ways to ask for a person ---

MORE_PERSON_REQUESTS = [
    "ok put me through to the bank",
    "yes, transfer me",
    "ok I need help from someone",
    "can I speak to someone",
]


@pytest.mark.parametrize("said", MORE_PERSON_REQUESTS)
def test_these_requests_for_a_person_hand_over_with_the_card_still_active(
    waiting_for_the_yes, said
):
    bench = waiting_for_the_yes

    reply = bench.session.handle_utterance(said)
    bench.run_code_action(Action.REQUEST_HUMAN)

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert card_rows(bench.engine)["card-cust-diya-debit"].status is CardStatus.ACTIVE


@pytest.mark.parametrize("said", MORE_PERSON_REQUESTS)
def test_with_two_cards_these_requests_for_a_person_hand_over_with_both_cards_active(
    waiting_for_the_yes_on_two_cards, said
):
    bench = waiting_for_the_yes_on_two_cards

    reply = bench.session.handle_utterance(said)
    bench.run_code_action(Action.REQUEST_HUMAN)

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)
    assert bench.session.state is CallState.AWAITING_HUMAN
    rows = card_rows(bench.engine)
    assert rows[AARAV_DEBIT].status is CardStatus.ACTIVE
    assert rows[AARAV_CREDIT].status is CardStatus.ACTIVE


@pytest.mark.parametrize("said", ["I need someone", "ok, get me someone who can help"])
def test_a_wish_for_someone_is_handed_to_a_person_not_asked_again(waiting_for_the_yes, said):
    reply = waiting_for_the_yes.session.handle_utterance(said)

    assert reply == RunCodeAction(Action.REQUEST_HUMAN)


# --- a yes that trails off, or wants something else, is not a yes ---

A_YES_THAT_WANTS_SOMETHING_ELSE_OR_TRAILS_OFF = [
    "ok, I want my card",
    "ok I want the card",
    "yes I want it",
    "ok so",
    "okay and",
    "okay, so\u2026",
    "yes, but",
    "ok and\u2026",
    "yes so block it",
    "yes I want to block it",
]


@pytest.mark.parametrize("answer", A_YES_THAT_WANTS_SOMETHING_ELSE_OR_TRAILS_OFF)
def test_a_yes_that_wants_something_else_or_trails_off_is_unclear(answer):
    assert classify_card_block_confirmation(answer) is Confirmation.UNCLEAR


@pytest.mark.parametrize("answer", A_YES_THAT_WANTS_SOMETHING_ELSE_OR_TRAILS_OFF)
def test_a_yes_that_wants_something_else_or_trails_off_asks_again_in_the_call(answer):
    session = confirming_session()

    reply = session.handle_utterance(answer)

    assert reply == SpeakExact(lines.confirm_card_to_block_again(CARD))
    assert session.state is CallState.CONFIRMING_CARD_BLOCK


@pytest.mark.parametrize(
    "answer",
    [
        "sure, I want that",
        "okay, go ahead and block it",
        "yes please block my card",
        "yes, block it now",
        "ok thank you",
        "yes thank you",
    ],
)
def test_a_complete_yes_that_ends_in_a_filler_is_still_a_yes(answer):
    assert classify_card_block_confirmation(answer) is Confirmation.YES


@pytest.mark.parametrize("answer", ["ok and", "ok so", "yes, but", "yes... and", "okay so,"])
def test_an_answer_that_ends_on_and_so_or_but_has_an_unfinished_ending(answer):
    assert UNFINISHED_ENDING.search(answer.lower()) is not None


@pytest.mark.parametrize(
    "answer", ["ok android", "ok sandwich", "yes also", "yes bandit", "ok sand"]
)
def test_a_word_that_merely_ends_like_and_or_so_is_not_an_unfinished_ending(answer):
    assert UNFINISHED_ENDING.search(answer.lower()) is None


def test_a_yes_that_adds_also_is_unclear_because_also_is_not_a_filler():
    assert classify_card_block_confirmation("yes, also block it") is Confirmation.UNCLEAR
