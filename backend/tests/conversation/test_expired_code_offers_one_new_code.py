"""An expired or missing passcode is not a mismatch: the caller is offered one new code.

Only one resend is allowed per call. An expiry after the resend, or a third send request, ends in
a person. A new code cancels the old one.
"""

from datetime import timedelta

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import CardStatus
from callpilot.conversation import lines
from callpilot.conversation.call_actions import SpeakLine
from callpilot.conversation.passcode_flow import PasscodeExpiryWatch
from callpilot.conversation.session import AskLLM, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.escalation.models import EscalationReason
from callpilot.escalation.urgency import is_urgent
from callpilot.verification.models import PasscodeRecord, PasscodeStatus
from callpilot.verification.passcode import MAX_SENDS_PER_CALL, PasscodeLimitReached
from callpilot.verification.policy import Action, Tier
from callpilot.voice.call_watch import call_state_message
from tests.card_support import FIRST_CODE, SECOND_CODE, CardBench, audit_events, card_rows

DIYA_DEBIT = "card-cust-diya-debit"
FIVE_MINUTES = {"minutes": 5}


@pytest.fixture
def bench(seeded_engine) -> CardBench:
    return CardBench(seeded_engine)


def watch_for(bench: CardBench) -> PasscodeExpiryWatch:
    return PasscodeExpiryWatch(bench.session, bench.environment, bench.clock)


def records(bench: CardBench) -> list[PasscodeRecord]:
    with Session(bench.engine) as db:
        return list(db.exec(select(PasscodeRecord).order_by(PasscodeRecord.id)))


def passcode_events(bench: CardBench) -> list[dict]:
    return [event.details for event in audit_events(bench.engine, "passcode.outcome")]


def results(bench: CardBench) -> list[tuple[str, str, str]]:
    return [(e["result"], e["send_number"], e["ends_verification"]) for e in passcode_events(bench)]


def expire_first_code_and_accept_a_new_one(bench: CardBench) -> None:
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()
    bench.run_code_action(Action.RESEND_PASSCODE)
    assert bench.session.passcode_send_number == 2


# --- the expiry offer ---


def test_one_second_before_five_minutes_nothing_is_offered(bench):
    bench.reach_passcode_step()
    bench.clock.advance(minutes=4, seconds=59)

    assert watch_for(bench).next_action() is None
    assert bench.session.is_waiting_for_a_code


def test_at_exactly_five_minutes_the_watch_offers_a_new_code_and_nothing_else_happens(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)

    assert watch_for(bench).next_action() == SpeakLine(lines.OFFER_NEW_CODE)

    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert bench.session.escalation_reason is None
    assert len(bench.texts) == 1
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE


def test_a_correct_code_typed_after_five_minutes_is_not_accepted_but_offers_a_new_one(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)

    reply = bench.enter(FIRST_CODE)

    assert reply == SpeakExact(lines.OFFER_NEW_CODE)
    assert bench.session.tier is Tier.T1
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert len(bench.texts) == 1


def test_a_wrong_code_typed_after_five_minutes_is_expired_not_wrong(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)

    reply = bench.enter("000000")

    assert reply == SpeakExact(lines.OFFER_NEW_CODE)
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert bench.session.escalation_reason is None
    assert results(bench) == [("sent", "1", "false"), ("expired", "1", "false")]


def test_a_late_keypad_entry_and_the_watch_offer_once_and_audit_the_expiry_once(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)

    bench.enter(FIRST_CODE)
    watch_action = watch_for(bench).next_action()

    assert watch_action is None
    assert results(bench) == [("sent", "1", "false"), ("expired", "1", "false")]


def test_the_watch_and_then_a_late_keypad_entry_audit_the_expiry_once(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    bench.enter(FIRST_CODE)
    bench.enter(FIRST_CODE)

    assert results(bench) == [("sent", "1", "false"), ("expired", "1", "false")]


def test_while_the_offer_is_open_the_keypad_is_hidden_and_the_caller_is_still_expected_to_speak(
    bench,
):
    bench.reach_passcode_step()
    assert call_state_message(bench.session)["awaitingPasscode"] is True
    assert not bench.session.expects_caller_speech
    bench.clock.advance(**FIVE_MINUTES)

    watch_for(bench).next_action()

    assert call_state_message(bench.session) == {
        "type": "call_state",
        "tier": "T1",
        "awaitingPasscode": False,
    }
    assert bench.session.expects_caller_speech


def test_once_the_new_code_is_sent_the_keypad_returns_and_silence_is_no_longer_timed(bench):
    expire_first_code_and_accept_a_new_one(bench)

    assert call_state_message(bench.session)["awaitingPasscode"] is True
    assert not bench.session.expects_caller_speech


# --- the caller answers the offer ---


@pytest.mark.parametrize("said", ["yes", "yes please", "yeah send it", "sure", "okay"])
def test_yes_to_the_offer_sends_a_new_code_chosen_by_code_not_by_the_model(bench, said):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    assert bench.session.handle_utterance(said) == RunCodeAction(Action.RESEND_PASSCODE)


@pytest.mark.parametrize("said", ["no", "no thanks", "nope", "don't send it"])
def test_no_to_the_offer_asks_for_a_person(bench, said):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    assert bench.session.handle_utterance(said) == RunCodeAction(Action.REQUEST_HUMAN)


@pytest.mark.parametrize(
    "said",
    [
        "No, it did not arrive",
        "no I did not get it, send another",
        "No, I never got the first one",
        "I didn't get it",
        "send it again",
    ],
)
def test_asking_for_a_new_code_while_the_offer_is_open_sends_one_even_after_a_no(bench, said):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    assert bench.session.handle_utterance(said) == RunCodeAction(Action.RESEND_PASSCODE)


def test_a_new_code_asked_for_with_a_no_is_sent_and_does_not_connect_a_person(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()
    said = "No, it did not arrive"

    assert bench.session.handle_utterance(said) == RunCodeAction(Action.RESEND_PASSCODE)
    outcome = bench.run_code_action(Action.RESEND_PASSCODE)

    assert outcome.say == lines.SENT_NEW_CODE
    assert bench.session.escalation_reason is None
    assert len(bench.texts) == 2


@pytest.mark.parametrize(
    "said", ["four eight two one nine three", "739158", "no, it's 482193", "it's 482"]
)
def test_digits_said_while_the_offer_is_open_re_ask_the_offer_and_never_reach_the_model(
    bench, said
):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    reply = bench.session.handle_utterance(said)

    assert reply == SpeakExact(lines.OFFER_NEW_CODE)
    assert bench.session.is_answering_resend_offer
    assert len(bench.texts) == 1


@pytest.mark.parametrize("said", ["hmm", "what?", "maybe later", "why did it expire"])
def test_an_unclear_answer_to_the_offer_gives_the_model_a_turn_with_resend_offered(bench, said):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    reply = bench.session.handle_utterance(said)

    assert isinstance(reply, AskLLM)
    assert [tool.name for tool in reply.tools] == [
        "resend_passcode",
        "request_human",
        "decline_out_of_scope",
    ]


def test_yes_sends_a_new_code_to_the_phone_and_waits_for_it_on_the_keypad(bench):
    expire_first_code_and_accept_a_new_one(bench)

    assert len(bench.texts) == 2
    assert bench.last_code() == SECOND_CODE
    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert bench.session.passcode_expires_at == bench.clock() + timedelta(minutes=5)
    assert results(bench)[-1] == ("sent", "2", "false")


def test_the_new_code_after_an_expiry_passes_and_leads_to_the_card_confirmation(bench):
    expire_first_code_and_accept_a_new_one(bench)

    bench.enter(SECOND_CODE)

    assert bench.session.state is CallState.CONFIRMING_CARD_BLOCK
    assert bench.session.tier is Tier.T2


def test_no_to_the_offer_connects_a_person_for_an_expired_code_and_sends_nothing_more(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    outcome = bench.run_code_action(Action.REQUEST_HUMAN)

    assert outcome.say == lines.CONNECTING_TO_PERSON
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.PASSCODE_EXPIRED
    assert len(bench.texts) == 1
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE
    assert is_urgent(bench.handover_context())


def test_turning_down_the_new_code_ends_verification_in_the_audit_trail(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    bench.run_code_action(Action.REQUEST_HUMAN)

    assert results(bench)[-1] == ("expired", "1", "true")


def test_the_model_asking_for_a_person_during_the_offer_also_ends_verification_as_expired(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    bench.run("request_human")

    assert bench.session.escalation_reason is EscalationReason.PASSCODE_EXPIRED
    assert results(bench)[-1] == ("expired", "1", "true")


def test_the_model_can_send_the_new_code_during_the_offer(bench):
    bench.reach_passcode_step()
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()

    outcome = bench.run("resend_passcode")

    assert outcome.say == lines.SENT_NEW_CODE
    assert len(bench.texts) == 2
    assert bench.session.is_waiting_for_a_code


# --- the code didn't arrive ---


def test_a_code_that_did_not_arrive_is_replaced_by_a_new_one_the_caller_can_use(bench):
    bench.reach_passcode_step()

    outcome = bench.run("resend_passcode")

    assert outcome.say == lines.SENT_NEW_CODE
    assert bench.last_code() == SECOND_CODE
    assert bench.session.state is CallState.AWAITING_PASSCODE
    bench.enter(SECOND_CODE)
    assert bench.session.tier is Tier.T2


def test_after_a_new_code_the_old_code_no_longer_passes(bench):
    bench.reach_passcode_step()
    bench.run("resend_passcode")

    reply = bench.enter(FIRST_CODE)

    assert reply.text == lines.COULD_NOT_VERIFY
    assert bench.session.tier is Tier.T1
    assert bench.session.state is CallState.VERIFICATION_FAILED
    assert is_urgent(bench.handover_context())


def test_the_old_code_is_wrong_after_an_expiry_and_a_resend_too(bench):
    expire_first_code_and_accept_a_new_one(bench)

    reply = bench.enter(FIRST_CODE)

    assert reply.text == lines.COULD_NOT_VERIFY
    assert results(bench)[-1] == ("wrong", "2", "true")


def test_a_resend_cancels_the_waiting_code(bench):
    bench.reach_passcode_step()

    bench.run("resend_passcode")

    assert [r.status for r in records(bench)] == [PasscodeStatus.CANCELLED, PasscodeStatus.PENDING]


@pytest.fixture
def colliding_bench(seeded_engine) -> CardBench:
    """The new code happens to have the same six digits as the old one."""
    return CardBench(seeded_engine, codes=(FIRST_CODE, FIRST_CODE))


def test_a_resend_cancels_the_old_code_even_when_the_new_code_has_the_same_digits(colliding_bench):
    colliding_bench.reach_passcode_step()

    colliding_bench.run("resend_passcode")

    assert [r.status for r in records(colliding_bench)] == [
        PasscodeStatus.CANCELLED,
        PasscodeStatus.PENDING,
    ]


def test_two_codes_with_the_same_digits_on_one_call_are_stored_differently(colliding_bench):
    colliding_bench.reach_passcode_step()
    colliding_bench.run("resend_passcode")

    first, second = records(colliding_bench)

    assert first.code_mac != second.code_mac


def test_the_same_digits_pass_once_and_only_against_the_new_code(colliding_bench):
    colliding_bench.reach_passcode_step()
    colliding_bench.run("resend_passcode")

    colliding_bench.enter(FIRST_CODE)

    assert [r.status for r in records(colliding_bench)] == [
        PasscodeStatus.CANCELLED,
        PasscodeStatus.PASSED,
    ]
    assert results(colliding_bench)[-1] == ("passed", "2", "false")


def test_an_expired_code_with_the_same_digits_as_its_replacement_stays_expired(colliding_bench):
    expire_first_code_and_accept_a_new_one(colliding_bench)

    colliding_bench.enter(FIRST_CODE)

    assert [r.status for r in records(colliding_bench)] == [
        PasscodeStatus.EXPIRED,
        PasscodeStatus.PASSED,
    ]


# --- only one resend ---


def test_a_second_request_for_a_new_code_goes_to_a_person_and_sends_nothing(bench):
    bench.reach_passcode_step()
    bench.run("resend_passcode")

    outcome = bench.run("resend_passcode")

    assert outcome.say == lines.NO_MORE_CODES
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.UNRESOLVED
    assert len(bench.texts) == 2
    assert len(records(bench)) == MAX_SENDS_PER_CALL == 2
    assert is_urgent(bench.handover_context())


def test_the_service_refuses_a_third_code_for_the_call(seeded_engine):
    bench = CardBench(seeded_engine, codes=(FIRST_CODE, SECOND_CODE, "111111"))
    bench.reach_passcode_step()
    bench.run("resend_passcode")
    passcodes = bench.environment.card_block.passcodes

    assert passcodes.resend("call-1", "cust-diya") is None
    with pytest.raises(PasscodeLimitReached):
        passcodes.issue("call-1", "cust-diya")
    assert len(bench.texts) == 2


def test_a_code_that_expires_after_the_resend_goes_to_a_person_not_to_another_offer(bench):
    expire_first_code_and_accept_a_new_one(bench)
    bench.clock.advance(**FIVE_MINUTES)

    action = watch_for(bench).next_action()

    assert action == SpeakLine(lines.CODE_EXPIRED_CONNECTING)
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.PASSCODE_EXPIRED
    assert len(bench.texts) == 2
    assert results(bench)[-1] == ("expired", "2", "true")
    assert is_urgent(bench.handover_context())


def test_a_late_keypad_entry_after_the_resend_expires_goes_to_a_person_too(bench):
    expire_first_code_and_accept_a_new_one(bench)
    bench.clock.advance(**FIVE_MINUTES)

    reply = bench.enter(SECOND_CODE)

    assert reply == SpeakExact(lines.CODE_EXPIRED_CONNECTING)
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.PASSCODE_EXPIRED
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE


def test_a_code_that_expires_when_the_resend_was_used_early_goes_to_a_person(bench):
    bench.reach_passcode_step()
    bench.run("resend_passcode")
    bench.clock.advance(**FIVE_MINUTES)

    action = watch_for(bench).next_action()

    assert action == SpeakLine(lines.CODE_EXPIRED_CONNECTING)
    assert bench.session.escalation_reason is EscalationReason.PASSCODE_EXPIRED


def test_the_second_expiry_is_not_a_mismatch_so_the_caller_stays_at_the_basic_tier(bench):
    expire_first_code_and_accept_a_new_one(bench)
    bench.clock.advance(**FIVE_MINUTES)

    watch_for(bench).next_action()

    assert bench.session.tier is Tier.T1
    assert bench.session.escalation_reason is not EscalationReason.VERIFICATION_FAILED


def test_after_the_second_expiry_the_watch_is_silent_and_no_card_is_blocked(bench):
    expire_first_code_and_accept_a_new_one(bench)
    bench.clock.advance(**FIVE_MINUTES)
    watch_for(bench).next_action()
    bench.clock.advance(minutes=30)

    assert watch_for(bench).next_action() is None
    assert card_rows(bench.engine)[DIYA_DEBIT].status is CardStatus.ACTIVE
    assert audit_events(bench.engine, "card.blocked") == []
