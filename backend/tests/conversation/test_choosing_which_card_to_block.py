"""A caller with two cards is asked which to block, and only what they pick is blocked."""

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import CardBlock, CardStatus
from callpilot.conversation import lines
from callpilot.conversation.session import AskLLM, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from callpilot.escalation.urgency import is_urgent
from callpilot.verification.policy import Action
from tests.card_choice_support import (
    AARAV_CREDIT,
    AARAV_DEBIT,
    ISHITA_CREDIT,
    ISHITA_DEBIT,
    ChoiceBench,
)
from tests.card_support import REFERENCE_SHAPE, audit_events, card_rows
from tests.conversation.test_card_selection import ALL_WORD_WITH_AN_EXCEPTION_OR_CORRECTION

CREDIT_7716 = "credit card ending 7716"
DEBIT_3052 = "debit card ending 3052"
BOTH_CARDS = f"{CREDIT_7716} and your {DEBIT_3052}"
LIST_OF_TWO = lines.which_card_to_block(BOTH_CARDS)


@pytest.fixture
def aarav(seeded_engine) -> ChoiceBench:
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.at_the_card_question()
    return bench


def state_of(bench: ChoiceBench, card_id: str) -> CardStatus:
    return card_rows(bench.engine)[card_id].status


def block_rows(bench: ChoiceBench) -> list[CardBlock]:
    with Session(bench.engine) as db:
        return list(db.exec(select(CardBlock)))


# --- the list ---


def test_after_the_passcode_two_active_cards_are_listed_credit_before_debit(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")

    said = bench.at_the_card_question()

    assert said == LIST_OF_TWO
    assert said.index("credit") < said.index("debit")


def test_listing_the_cards_keeps_the_call_verified_and_blocks_nothing(aarav):
    assert aarav.session.state is CallState.T2_VERIFIED
    assert {state_of(aarav, AARAV_CREDIT), state_of(aarav, AARAV_DEBIT)} == {CardStatus.ACTIVE}
    assert audit_events(aarav.engine, "card.blocked") == []
    assert aarav.confirmation_texts == []


def test_the_caller_is_not_asked_to_say_yes_before_they_have_picked_a_card(aarav):
    reply = aarav.session.handle_utterance("yes")

    assert isinstance(reply, AskLLM)
    assert "choose_card_to_block" in {tool.name for tool in reply.tools}
    assert aarav.session.state is CallState.T2_VERIFIED


# --- picking one card ---


@pytest.mark.parametrize(
    ("said", "picked", "other"),
    [
        ("the credit one", AARAV_CREDIT, AARAV_DEBIT),
        ("the one ending 7716", AARAV_CREDIT, AARAV_DEBIT),
        ("debit", AARAV_DEBIT, AARAV_CREDIT),
        ("3052", AARAV_DEBIT, AARAV_CREDIT),
    ],
)
def test_picking_one_card_blocks_only_that_card(aarav, said, picked, other):
    aarav.choose(said)
    aarav.say_yes_and_block()

    assert state_of(aarav, picked) is CardStatus.BLOCKED
    assert card_rows(aarav.engine)[other].status is CardStatus.ACTIVE
    assert card_rows(aarav.engine)[other].block_reference is None


def test_picking_a_card_asks_the_caller_to_confirm_that_card_and_blocks_nothing_yet(aarav):
    outcome = aarav.choose("the credit one")

    assert outcome.say == lines.confirm_chosen_cards(CREDIT_7716, False)
    assert aarav.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert state_of(aarav, AARAV_CREDIT) is CardStatus.ACTIVE
    assert audit_events(aarav.engine, "card.blocked") == []


def test_one_picked_card_gives_one_reference_one_audit_and_a_singular_line(aarav):
    aarav.choose("the credit one")
    outcome = aarav.say_yes_and_block()

    [blocked] = audit_events(aarav.engine, "card.blocked")
    [block] = block_rows(aarav)
    assert blocked.details["last_four"] == "7716"
    assert blocked.details["card_type"] == "credit"
    assert blocked.details["reference"] == block.reference
    assert outcome.action["cards"] == [{"type": "credit", "lastFour": "7716"}]
    assert f"Your {CREDIT_7716} is now blocked" in outcome.say


def test_the_picked_card_is_blocked_for_the_call_that_is_verified_as_the_caller(aarav):
    aarav.block("debit")

    [block] = block_rows(aarav)
    assert (block.customer_id, block.call_id) == ("cust-aarav", "call-1")
    assert card_rows(aarav.engine)[AARAV_DEBIT].block_reference == block.reference


def test_a_caller_can_pick_the_other_card_after_the_first_is_blocked(aarav):
    aarav.block("the credit one")

    aarav.block("debit")

    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED
    assert len(block_rows(aarav)) == 2


# --- picking all ---


@pytest.mark.parametrize("said", ["all of them", "both", "block everything", "every card"])
def test_saying_all_blocks_every_active_card(aarav, said):
    aarav.block(said)

    assert state_of(aarav, AARAV_CREDIT) is CardStatus.BLOCKED
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED


def test_naming_both_types_blocks_both_cards(aarav):
    aarav.block("the debit and the credit")

    assert state_of(aarav, AARAV_CREDIT) is CardStatus.BLOCKED
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED


def test_blocking_all_cards_makes_one_reference_that_covers_every_card(aarav):
    outcome = aarav.block("all of them")

    [block] = block_rows(aarav)
    cards = card_rows(aarav.engine)
    assert REFERENCE_SHAPE.fullmatch(block.reference)
    assert cards[AARAV_CREDIT].block_reference == block.reference
    assert cards[AARAV_DEBIT].block_reference == block.reference
    assert outcome.action["reference"] == block.reference


def test_blocking_all_cards_audits_each_card_with_the_same_reference(aarav):
    aarav.block("all of them")

    events = audit_events(aarav.engine, "card.blocked")
    [block] = block_rows(aarav)
    assert sorted(e.details["last_four"] for e in events) == ["3052", "7716"]
    assert {e.details["reference"] for e in events} == {block.reference}


def test_blocking_all_cards_asks_once_in_the_plural_and_reads_out_one_reference(aarav):
    asked = aarav.choose("both")
    done = aarav.say_yes_and_block()

    [block] = block_rows(aarav)
    assert asked.say == lines.confirm_chosen_cards(BOTH_CARDS, True)
    assert f"Your {BOTH_CARDS} are now blocked" in done.say
    assert done.say.count("Your reference is") == 1
    assert done.action["cards"] == [
        {"type": "credit", "lastFour": "7716"},
        {"type": "debit", "lastFour": "3052"},
    ]
    assert done.action["reference"] == block.reference


def test_all_leaves_the_call_verified_and_asking_if_there_is_anything_else(aarav):
    done = aarav.block("all of them")

    assert aarav.session.state is CallState.T2_VERIFIED
    assert done.say.endswith(lines.ANYTHING_ELSE)


# --- a card that cannot be matched ---


def test_a_card_that_matches_nothing_is_said_so_and_the_active_cards_are_listed_again(aarav):
    outcome = aarav.choose("the green one")

    assert outcome.say == lines.could_not_match_card(BOTH_CARDS)
    assert aarav.session.state is CallState.T2_VERIFIED
    assert audit_events(aarav.engine, "card.blocked") == []


def test_after_a_match_failure_the_caller_can_pick_a_card_and_that_card_is_blocked(aarav):
    aarav.choose("the green one")

    aarav.block("the credit one")

    assert state_of(aarav, AARAV_CREDIT) is CardStatus.BLOCKED
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.ACTIVE


def test_last_four_digits_of_another_customers_card_match_nothing(aarav):
    outcome = aarav.choose("ending 6183")

    assert outcome.say == lines.could_not_match_card(BOTH_CARDS)
    assert card_rows(aarav.engine)["card-cust-diya-debit"].status is CardStatus.ACTIVE


def test_an_empty_selection_matches_nothing(aarav):
    outcome = aarav.choose("")

    assert outcome.say == lines.could_not_match_card(BOTH_CARDS)


def test_when_only_one_card_is_left_a_failed_match_goes_straight_to_confirming_it(aarav):
    aarav.block("the credit one")

    outcome = aarav.choose("the green one")

    assert outcome.say == lines.could_not_match_only_card(DEBIT_3052)
    assert aarav.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert aarav.session.card_block.card_ids == (AARAV_DEBIT,)
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.ACTIVE


def test_the_single_remaining_card_is_blocked_when_the_caller_confirms_it(aarav):
    aarav.block("the credit one")
    aarav.choose("the green one")

    aarav.say_yes_and_block()

    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED


def test_the_single_remaining_card_is_not_blocked_when_the_caller_declines_it(aarav):
    aarav.block("the credit one")
    aarav.choose("the green one")

    reply = aarav.session.handle_utterance("no")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.ACTIVE


# --- a card that is already blocked ---


def test_naming_a_card_that_is_already_blocked_says_so_and_changes_nothing(aarav):
    aarav.block("the credit one")
    before = card_rows(aarav.engine)
    blocks_before = len(block_rows(aarav))

    outcome = aarav.choose("the credit one")

    assert outcome.say == lines.card_already_blocked(CREDIT_7716, False)
    assert aarav.session.state is CallState.T2_VERIFIED
    assert card_rows(aarav.engine) == before
    assert len(block_rows(aarav)) == blocks_before
    assert len(audit_events(aarav.engine, "card.blocked")) == 1
    assert len(aarav.confirmation_texts) == 1


def test_an_already_blocked_card_is_not_blocked_again_even_when_the_caller_says_yes(aarav):
    aarav.block("the credit one")
    aarav.choose("the credit one")

    reply = aarav.session.handle_utterance("yes")

    assert isinstance(reply, AskLLM)
    assert len(block_rows(aarav)) == 1


@pytest.fixture
def ishita(seeded_engine) -> ChoiceBench:
    """Ishita has one active debit card (8847) and an already blocked credit card (2290)."""
    bench = ChoiceBench(seeded_engine, "cust-ishita")
    assert bench.at_the_card_question() == lines.confirm_card_to_block("debit card ending 8847")
    assert bench.session.handle_utterance("no") == SpeakExact(lines.NOTHING_BLOCKED)
    return bench


@pytest.mark.parametrize("said", ["ending 2290", "the credit one", "2290"])
def test_a_caller_naming_a_card_that_was_blocked_before_the_call_is_told_it_is_blocked(
    ishita, said
):
    before = card_rows(ishita.engine)

    outcome = ishita.choose(said)

    assert outcome.say == lines.card_already_blocked("credit card ending 2290", False)
    assert ishita.session.state is CallState.T2_VERIFIED
    assert card_rows(ishita.engine) == before
    assert audit_events(ishita.engine, "card.blocked") == []
    assert block_rows(ishita) == []


def test_after_hearing_that_a_card_is_blocked_the_caller_can_pick_the_active_card(ishita):
    ishita.choose("ending 2290")

    outcome = ishita.choose("debit 8847")
    ishita.say_yes_and_block()

    assert outcome.say == lines.confirm_chosen_cards("debit card ending 8847", False)
    assert state_of(ishita, ISHITA_DEBIT) is CardStatus.BLOCKED
    assert card_rows(ishita.engine)[ISHITA_CREDIT].block_reference != (
        card_rows(ishita.engine)[ISHITA_DEBIT].block_reference
    )


def test_a_blocked_card_is_not_in_the_list_the_caller_hears(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-ishita")

    said = bench.at_the_card_question()

    assert "2290" not in said and "8847" in said


# --- no active card ---


@pytest.fixture
def rohan(seeded_engine) -> ChoiceBench:
    """Rohan's only card is already blocked."""
    bench = ChoiceBench(seeded_engine, "cust-rohan")
    assert bench.at_the_card_question() == lines.NO_ACTIVE_CARD
    return bench


def test_a_caller_with_no_active_card_hears_there_is_none_and_is_offered_a_person(seeded_engine):
    said = ChoiceBench(seeded_engine, "cust-rohan").at_the_card_question()

    assert "no active card" in said
    assert "connect you to a person" in said


def test_with_no_active_card_the_call_stays_verified_and_nothing_changes_or_is_sent(rohan):
    assert rohan.session.state is CallState.T2_VERIFIED
    assert {card.status for card in card_rows(rohan.engine).values() if "rohan" in card.id} == {
        CardStatus.BLOCKED
    }
    assert audit_events(rohan.engine, "card.blocked") == []
    assert block_rows(rohan) == []
    assert rohan.confirmation_texts == []


def test_choosing_a_card_when_none_is_active_says_so_again_and_changes_nothing(rohan):
    outcome = rohan.choose("debit")

    assert outcome.say == lines.NO_ACTIVE_CARD
    assert block_rows(rohan) == []
    assert rohan.session.state is CallState.T2_VERIFIED


def test_accepting_the_offered_person_hands_the_call_over_as_urgent(rohan):
    rohan.session.handle_utterance("yes please")

    rohan.run("request_human")

    assert rohan.session.state is CallState.AWAITING_HUMAN
    assert rohan.session.escalation_reason is EscalationReason.UNRESOLVED
    assert is_urgent(rohan.handover_context())


# --- the caller does not confirm ---


def test_a_no_after_picking_a_card_blocks_nothing_and_asks_what_else_it_can_help_with(aarav):
    aarav.choose("the credit one")

    reply = aarav.session.handle_utterance("no")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)
    assert "anything else I can help" in reply.text
    assert aarav.session.state is CallState.T2_VERIFIED
    assert state_of(aarav, AARAV_CREDIT) is CardStatus.ACTIVE
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.ACTIVE
    assert aarav.confirmation_texts == []
    assert audit_events(aarav.engine, "card.blocked") == []


def test_two_unclear_answers_after_picking_all_block_nothing(aarav):
    aarav.choose("all of them")

    first = aarav.session.handle_utterance("hmm")
    second = aarav.session.handle_utterance("umm")

    assert first == SpeakExact(lines.confirm_card_to_block_again(BOTH_CARDS, True))
    assert second == SpeakExact(lines.NOTHING_BLOCKED)
    assert block_rows(aarav) == []


def test_after_declining_the_caller_can_pick_again_and_block(aarav):
    aarav.choose("the credit one")
    aarav.session.handle_utterance("no")

    aarav.block("debit")

    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED
    assert state_of(aarav, AARAV_CREDIT) is CardStatus.ACTIVE


# --- already at T1 ---


def test_a_caller_already_at_t1_is_sent_the_passcode_without_being_asked_for_their_details_again(
    seeded_engine,
):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()
    assert bench.session.state is CallState.T1_VERIFIED

    outcome = bench.ask_to_block()

    assert outcome.say == lines.SENDING_PASSCODE
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert len(bench.texts) == 1
    assert len(bench.verification_results) == 1


def test_a_caller_who_stepped_up_from_t1_is_then_asked_which_card_to_block(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()
    bench.ask_to_block()

    reply = bench.enter(bench.last_code())

    assert reply.text == LIST_OF_TWO
    assert bench.session.state is CallState.T2_VERIFIED


def test_stepping_up_from_t1_audits_one_verification_not_two(seeded_engine):
    bench = ChoiceBench(seeded_engine, "cust-aarav")
    bench.verify()
    bench.ask_to_block()
    bench.enter(bench.last_code())

    assert [e.details["result"] for e in audit_events(seeded_engine, "passcode.outcome")] == [
        "sent",
        "passed",
    ]
    assert len(bench.verification_results) == 1


# --- phrasing that limits the choice never blocks more than the caller meant ---


@pytest.mark.parametrize(
    "said",
    [
        "not the credit one, the debit one",
        "just the debit, keep the credit",
        "block the debit, the credit is with me",
    ],
)
def test_a_phrase_naming_both_cards_while_limiting_them_lists_the_cards_again(aarav, said):
    outcome = aarav.choose(said)

    assert outcome.say == lines.could_not_match_card(BOTH_CARDS)
    assert aarav.session.state is CallState.T2_VERIFIED
    assert block_rows(aarav) == []


@pytest.mark.parametrize("said", ["yes, just the debit", "yes the credit one", "yes 3052"])
def test_a_yes_that_also_names_a_card_among_several_is_asked_again_and_blocks_nothing(aarav, said):
    aarav.choose("all of them")

    reply = aarav.session.handle_utterance(said)

    assert reply == SpeakExact(lines.confirm_card_to_block_again(BOTH_CARDS, True))
    assert block_rows(aarav) == []


def test_a_second_yes_that_names_a_card_counts_as_no_and_blocks_nothing(aarav):
    aarav.choose("all of them")
    aarav.session.handle_utterance("yes, just the debit")

    reply = aarav.session.handle_utterance("yes, the debit")

    assert reply == SpeakExact(lines.NOTHING_BLOCKED)
    assert block_rows(aarav) == []
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.ACTIVE


def test_a_plain_yes_still_blocks_every_card_when_several_are_pending(aarav):
    aarav.choose("both")

    aarav.say_yes_and_block()

    assert state_of(aarav, AARAV_CREDIT) is CardStatus.BLOCKED
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED


def test_a_yes_that_names_a_card_type_is_asked_again_rather_than_blocking(aarav):
    aarav.choose("the debit one")

    reply = aarav.session.handle_utterance("yes, the debit")

    assert reply != RunCodeAction(Action.BLOCK_CARD)


def test_an_active_card_and_a_blocked_card_named_together_confirm_one_and_report_the_other(ishita):
    outcome = ishita.choose("debit and credit")

    assert outcome.say == (
        f"{lines.also_already_blocked('credit card ending 2290')} "
        f"{lines.confirm_chosen_cards('debit card ending 8847', False)}"
    )
    assert ishita.session.card_block.card_ids == (ISHITA_DEBIT,)
    ishita.say_yes_and_block()
    assert state_of(ishita, ISHITA_DEBIT) is CardStatus.BLOCKED
    assert [e.details["last_four"] for e in audit_events(ishita.engine, "card.blocked")] == ["8847"]


# --- with several cards pending, only a bare yes or an explicit both/all/them is a yes ---


@pytest.mark.parametrize(
    "said",
    [
        "no to the credit and yes to the debit",
        "debit and credit no",
        "debit and credit? no, debit",
        "3052 and 7716 no",
        "the debit and the credit is fine",
        "the debit and the credit can stay",
        "the debit, and credit is ok",
        "block the debit and hold the credit",
        "both? I mean the debit",
        "both, sorry, the debit one",
        "all of them, well, the debit",
        "debit and credit nahi",
    ],
)
def test_a_loose_phrase_naming_both_cards_lists_the_cards_again_and_blocks_nothing(aarav, said):
    outcome = aarav.choose(said)

    assert outcome.say == lines.could_not_match_card(BOTH_CARDS)
    assert aarav.session.card_block is None or aarav.session.card_block.card_ids == ()
    assert block_rows(aarav) == []


@pytest.mark.parametrize(
    "said",
    [
        "yes, all I need is the lost card",
        "ok them, I lost the blue card",
        "yes all lost cards",
        "yes, all I lost was my wallet card",
        "yes, block it",
        "do it",
        "okay block it please",
        "yes, only that one",
        "yes just one",
        "yeah only one",
        "yes, the one I lost",
        "sure, the stolen one",
        "yes, the visa",
        "yes, three zero five two",
        "yes, the debit",
        "yes 3052",
    ],
)
def test_a_yes_with_anything_more_than_a_bare_yes_is_asked_again_when_two_cards_are_pending(
    aarav, said
):
    aarav.choose("both")

    first = aarav.session.handle_utterance(said)
    second = aarav.session.handle_utterance(said)

    assert first == SpeakExact(lines.confirm_card_to_block_again(BOTH_CARDS, True))
    assert second == SpeakExact(lines.NOTHING_BLOCKED)
    assert block_rows(aarav) == []


@pytest.mark.parametrize(
    "said",
    [
        "yes",
        "yes please",
        "yeah",
        "go ahead",
        "sure",
        "please do",
        "yes, both",
        "yes, all",
    ],
)
def test_a_bare_yes_or_an_explicit_both_blocks_both_pending_cards(aarav, said):
    aarav.choose("both")

    reply = aarav.session.handle_utterance(said)

    assert reply == RunCodeAction(Action.BLOCK_CARD)


def test_the_question_for_two_cards_names_both_cards_and_says_both(aarav):
    outcome = aarav.choose("debit and credit")

    assert outcome.say == (f"Shall I block both cards, your {BOTH_CARDS}? Please say yes or no.")


@pytest.mark.parametrize("said", ["3052 and 7716 please", "debit and credit"])
def test_a_plain_x_and_y_blocks_both_after_a_yes(aarav, said):
    aarav.block(said)

    assert state_of(aarav, AARAV_CREDIT) is CardStatus.BLOCKED
    assert state_of(aarav, AARAV_DEBIT) is CardStatus.BLOCKED


@pytest.mark.parametrize("said", ALL_WORD_WITH_AN_EXCEPTION_OR_CORRECTION)
def test_an_all_word_with_an_exception_lists_the_cards_again_and_blocks_nothing(aarav, said):
    outcome = aarav.choose(said)

    assert outcome.say == lines.could_not_match_card(BOTH_CARDS)
    assert block_rows(aarav) == []


def test_the_question_for_three_cards_says_all_three_cards():
    said = lines.confirm_chosen_cards("a, b and c", True, 3)

    assert said == "Shall I block all 3 cards, your a, b and c? Please say yes or no."
    assert lines.confirm_card_to_block_again("a, b and c", True, 3).startswith(
        "Sorry, I didn't catch that. Shall I block all 3 cards"
    )
