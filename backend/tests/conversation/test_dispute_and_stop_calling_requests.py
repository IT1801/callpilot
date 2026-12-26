"""A borrower who disputes the debt or asks not to be called again is noted, never argued with, and offered a person."""

import pytest

from callpilot.conversation import outbound_lines
from callpilot.conversation.contact_requests import asks_for_a_callback, explicit_contact_request
from callpilot.conversation.outbound import AttemptOutcome, ContactRequestKind
from callpilot.conversation.session import AskLLM, RunCodeAction, SpeakExact
from callpilot.conversation.states import CallState
from callpilot.conversation.tool_runner import run_tool
from callpilot.escalation.models import EscalationReason
from callpilot.verification.policy import Action
from tests.collections_support import OutboundBench, outbound_session

DISPUTE = ContactRequestKind.DISPUTE
STOP = ContactRequestKind.STOP_CALLING
DISPUTE_REPLY = (
    "I've noted your dispute. A person will review it. "
    "Would you like me to connect you to a person now, or would you prefer a callback?"
)
STOP_REPLY = (
    "I've noted that. You won't receive more reminder calls. "
    "Would you like me to connect you to a person now, or would you prefer a callback?"
)
STATES_AFTER_THE_RIGHT_PARTY_CHECK = [
    CallState.COLLECTING_VERIFICATION,
    CallState.AWAITING_PASSCODE,
    CallState.T2_VERIFIED,
    CallState.CONFIRMING_PROMISE,
]


# --- the phrase net ---


@pytest.mark.parametrize(
    "text",
    [
        "stop calling me",
        "please stop calling",
        "Stop ringing me",
        "don't call me again",
        "do not call me anymore",
        "dont call me",
        "don’t call this number",
        "never call me",
        "remove my number",
        "remove my name from your list",
        "no more calls",
        "no, stop calling me",
        "okay okay, don't call me again",
    ],
)
def test_a_stop_calling_wording_is_recognised(text):
    assert explicit_contact_request(text) is STOP


@pytest.mark.parametrize(
    "text",
    [
        "I dispute this",
        "I do dispute it",
        "I'm disputing this",
        "I am disputing this",
        "we dispute this",
        "this is disputed",
        "look, I dispute this",
    ],
)
def test_a_dispute_wording_is_recognised(text):
    assert explicit_contact_request(text) is DISPUTE


@pytest.mark.parametrize(
    "text",
    [
        "don't stop calling",
        "please don't stop calling me",
        "I'm not disputing this",
        "I do not dispute this",
        "I don't dispute it",
        "I'm not going to stop calling my bank",
        "never stop calling",
    ],
)
def test_a_negation_just_before_the_wording_blocks_it(text):
    assert explicit_contact_request(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "I can't pay right now",
        "I need more time",
        "call me tomorrow",
        "can you call back later",
        "why are you calling",
        "I'll pay on Friday",
        "my payment is stuck",
        "",
    ],
)
def test_ordinary_hesitation_is_neither_a_dispute_nor_a_stop_request(text):
    assert explicit_contact_request(text) is None


def test_a_stop_wording_wins_when_both_are_said_so_one_request_is_recorded():
    assert explicit_contact_request("I dispute this, stop calling me") is STOP


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("call me back", True),
        ("call me back later", True),
        ("call back", True),
        ("callback", True),
        ("call me later", True),
        ("ring me back", True),
        ("a callback please", True),
        ("call back tomorrow", True),
        ("Call Me Back Later", True),
        ("yes now", False),
        ("no thanks", False),
        ("call me a taxi", False),
        ("I will pay later", False),
    ],
)
def test_a_callback_wording_is_recognised(text, expected):
    assert asks_for_a_callback(text) is expected


# --- where the code listens ---


@pytest.mark.parametrize("state", STATES_AFTER_THE_RIGHT_PARTY_CHECK)
@pytest.mark.parametrize(
    ("said", "kind"),
    [("I dispute this", DISPUTE), ("stop calling me", STOP)],
    ids=["dispute", "stop"],
)
def test_after_the_right_party_check_code_hears_the_request_in_every_state(state, said, kind):
    session = outbound_session(state)

    reply = session.handle_utterance(said)

    assert reply == RunCodeAction(Action.RECORD_CONTACT_REQUEST)
    assert session.heard_contact_request is kind


@pytest.mark.parametrize("said", ["I dispute this", "stop calling me"])
def test_while_checking_who_answered_the_request_is_not_taken(said):
    session = outbound_session(CallState.RIGHT_PARTY_CHECK)

    reply = session.handle_utterance(said)

    assert isinstance(reply, AskLLM)
    assert session.heard_contact_request is None


NOT_REQUESTS = ["don't stop calling", "I'm not disputing this", "I can't pay right now"]


@pytest.mark.parametrize(
    "state",
    [CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE, CallState.T2_VERIFIED],
)
@pytest.mark.parametrize("said", NOT_REQUESTS)
def test_a_negation_or_hesitation_in_any_state_is_not_taken_as_a_request(state, said):
    session = outbound_session(state)

    reply = session.handle_utterance(said)

    assert reply != RunCodeAction(Action.RECORD_CONTACT_REQUEST)
    assert session.heard_contact_request is None


@pytest.mark.parametrize("said", NOT_REQUESTS)
def test_a_negation_or_hesitation_at_the_read_back_is_not_taken_as_a_request(seeded_engine, said):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    reply = bench.hear(said)

    assert reply != RunCodeAction(Action.RECORD_CONTACT_REQUEST)
    assert bench.session.heard_contact_request is None


@pytest.mark.parametrize("said", ["I dispute this", "stop calling me"])
def test_a_request_made_at_the_read_back_is_noted_and_nothing_is_recorded(seeded_engine, said):
    bench = OutboundBench(seeded_engine)
    bench.reach_promise_confirmation()

    outcome = bench.say_and_run_code_action(said)

    assert outcome.say in (DISPUTE_REPLY, STOP_REPLY)
    assert bench.link.recorded == []


def test_an_inbound_caller_saying_it_is_not_treated_as_a_contact_request():
    from callpilot.conversation.session import CallSession

    session = CallSession("call-1", "cust-aarav", state=CallState.T1_VERIFIED)

    reply = session.handle_utterance("stop calling me")

    assert isinstance(reply, AskLLM)


# --- the reply and what it sets in motion ---


@pytest.mark.parametrize(
    ("said", "reply", "kind", "reason"),
    [
        ("I dispute this", DISPUTE_REPLY, DISPUTE, EscalationReason.DISPUTE),
        ("stop calling me", STOP_REPLY, STOP, EscalationReason.STOP_CALLING),
    ],
)
@pytest.mark.parametrize("state", STATES_AFTER_THE_RIGHT_PARTY_CHECK)
def test_the_request_gets_the_exact_reply_with_the_offer_and_sets_the_escalation_reason(
    seeded_engine, state, said, reply, kind, reason
):
    bench = OutboundBench(seeded_engine)
    bench.session.state = state
    outcome = bench.say_and_run_code_action(said)

    assert outcome.say == reply
    assert outcome.ends_call is False
    assert bench.session.contact_request is kind
    assert bench.session.escalation_reason is reason
    assert bench.session.person_offered_on_utterance == bench.session.utterances_heard


def test_the_reply_never_repeats_the_amount_or_argues_the_point(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    outcome = bench.say_and_run_code_action("I dispute this")

    for word in ("₹", "36,900", "overdue", "loan", "owe", "payment", "pay "):
        assert word not in outcome.say


@pytest.mark.parametrize("said", ["I dispute this", "stop calling me"])
def test_the_hold_is_placed_with_the_tier_at_the_time_while_waiting_for_the_passcode_t1(
    seeded_engine, said
):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    bench.say_and_run_code_action(said)

    kind = DISPUTE if "dispute" in said else STOP
    assert bench.link.holds == [(kind, "T1")]
    assert bench.link.noted == [(AttemptOutcome.OPTED_OUT, None)]


def test_a_request_made_at_t2_records_the_tier_t2(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    bench.say_and_run_code_action("stop calling me")

    assert bench.link.holds == [(STOP, "T2")]


def test_the_state_of_the_call_does_not_change_when_a_request_is_noted(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    bench.say_and_run_code_action("I dispute this")

    assert bench.session.state is CallState.AWAITING_PASSCODE
    assert bench.link.facts_fetched == 0


def test_a_passcode_typed_after_a_request_repeats_the_offer_and_never_states_the_amount(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()
    bench.say_and_run_code_action("I dispute this")

    reply = bench.enter(bench.last_code())

    assert reply == SpeakExact(outbound_lines.PERSON_NOW_OR_CALLBACK)
    assert bench.link.facts_fetched == 0
    assert "₹" not in reply.text


# --- the first request wins ---


def test_a_second_request_keeps_the_first_kind_and_the_first_escalation_reason(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")
    bench.hear("hmm")

    bench.say_and_run_code_action("and stop calling me")

    assert bench.session.contact_request is DISPUTE
    assert bench.session.escalation_reason is EscalationReason.DISPUTE
    assert [kind for kind, _tier in bench.link.holds] == [DISPUTE, STOP]


# --- the offer of a person ---


@pytest.mark.parametrize("said", ["yes", "yes please", "a person please", "connect me now", "now"])
def test_yes_or_now_to_the_offer_connects_a_person(seeded_engine, said):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")

    assert bench.hear(said) == RunCodeAction(Action.REQUEST_HUMAN)


@pytest.mark.parametrize("said", ["no", "no thanks", "a callback please", "call me back later"])
def test_no_or_a_callback_to_the_offer_arranges_a_callback(seeded_engine, said):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")

    assert bench.hear(said) == RunCodeAction(Action.LEAVE_CALLBACK)


def test_the_callback_action_says_the_arrangement_and_waits_for_the_handover_to_end_the_call(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("stop calling me")

    outcome = bench.say_and_run_code_action("no thanks")

    assert outcome.say == "Okay. I'll arrange for a person to call you back."
    assert bench.session.callback_requested is True
    assert bench.session.state is CallState.AWAITING_HUMAN
    assert bench.session.escalation_reason is EscalationReason.STOP_CALLING


def test_an_unclear_answer_to_the_offer_goes_to_the_model_not_to_code(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")

    assert isinstance(bench.hear("hmm let me think"), AskLLM)


def test_an_answer_that_comes_a_turn_late_is_not_taken_as_an_answer_to_the_offer(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")
    bench.hear("hmm")

    assert bench.hear("no") != RunCodeAction(Action.LEAVE_CALLBACK)


# --- the model's tool ---


def test_the_tool_is_offered_after_the_right_party_check_and_not_during_it():
    offered = {
        state: "record_contact_request" in {t.name for t in outbound_session(state).offered_tools()}
        for state in (
            CallState.RIGHT_PARTY_CHECK,
            CallState.COLLECTING_VERIFICATION,
            CallState.AWAITING_PASSCODE,
            CallState.T2_VERIFIED,
        )
    }

    assert offered == {
        CallState.RIGHT_PARTY_CHECK: False,
        CallState.COLLECTING_VERIFICATION: True,
        CallState.AWAITING_PASSCODE: True,
        CallState.T2_VERIFIED: True,
    }


@pytest.mark.parametrize(
    "state",
    [CallState.COLLECTING_VERIFICATION, CallState.AWAITING_PASSCODE, CallState.T2_VERIFIED],
)
def test_once_a_request_is_noted_the_model_is_offered_only_the_request_a_person_and_a_decline(
    seeded_engine, state
):
    bench = OutboundBench(seeded_engine)
    bench.session.state = state
    bench.say_and_run_code_action("I dispute this")

    offered = [tool.name for tool in bench.session.offered_tools()]

    assert offered == ["record_contact_request", "request_human", "outbound_decline"]


@pytest.mark.parametrize(
    ("kind", "reply"), [("dispute", DISPUTE_REPLY), ("stop_calling", STOP_REPLY)]
)
def test_the_model_can_record_a_request_with_the_tool_and_the_same_lines_follow(
    seeded_engine, kind, reply
):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    outcome = bench.run("record_contact_request", kind=kind)

    assert outcome.say == reply
    assert bench.link.holds == [(ContactRequestKind(kind), "T1")]


@pytest.mark.parametrize("kind", ["", "complaint", None, "DISPUTE ", 5])
def test_a_tool_call_with_an_unknown_kind_records_nothing(seeded_engine, kind):
    bench = OutboundBench(seeded_engine)
    bench.reach_passcode_step()

    outcome = bench.run("record_contact_request", kind=kind)

    assert outcome.say is None
    assert bench.link.holds == []
    assert bench.session.contact_request is None


def test_the_tool_is_refused_while_checking_who_answered(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.agree_to_recording()

    outcome = run_tool(
        bench.environment, bench.session, "record_contact_request", {"kind": "dispute"}
    )

    assert outcome.say is None
    assert bench.link.holds == []


def test_the_code_action_with_nothing_heard_records_nothing(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    outcome = bench.run_code_action(Action.RECORD_CONTACT_REQUEST)

    assert outcome.say is None
    assert bench.link.holds == []


def test_a_second_request_in_the_turn_right_after_the_offer_is_recorded_audited_and_the_offer_repeated(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")

    outcome = bench.say_and_run_code_action("and stop calling me")

    assert [hold for hold in bench.link.holds] == [(DISPUTE, "T2"), (STOP, "T2")]
    assert outcome.say == STOP_REPLY
    assert bench.session.contact_request is DISPUTE
    assert bench.session.escalation_reason is EscalationReason.DISPUTE


def test_a_request_said_together_with_a_no_to_the_offer_is_recorded_not_taken_as_a_decline(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("I dispute this")

    reply = bench.hear("no, stop calling me")

    assert reply == RunCodeAction(Action.RECORD_CONTACT_REQUEST)


def test_a_paraphrase_that_is_not_in_the_phrase_net_with_a_no_reads_as_a_decline_of_the_offer(
    seeded_engine,
):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("stop calling me")

    reply = bench.hear("no, I already paid this")

    assert reply == RunCodeAction(Action.LEAVE_CALLBACK)
    assert bench.link.holds == [(STOP, "T2")]


def test_i_already_paid_this_is_not_in_the_phrase_net_so_only_the_model_can_record_it(
    seeded_engine,
):
    assert explicit_contact_request("I already paid this") is None
    assert explicit_contact_request("no, I already paid this") is None


def test_a_model_called_request_after_the_offer_is_recorded_and_audited_too(seeded_engine):
    bench = OutboundBench(seeded_engine)
    bench.reach_verified()
    bench.say_and_run_code_action("stop calling me")

    outcome = bench.run("record_contact_request", kind="dispute")

    assert outcome.say == DISPUTE_REPLY
    assert bench.link.holds == [(STOP, "T2"), (DISPUTE, "T2")]
    assert bench.session.contact_request is STOP
