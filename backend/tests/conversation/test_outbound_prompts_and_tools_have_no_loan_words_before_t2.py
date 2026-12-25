"""Everything the model is shown on an outbound call before the passcode is free of loan words."""

import json
import re

import pytest

from callpilot.consent import script
from callpilot.conversation import lines, outbound_lines
from callpilot.conversation.outbound_prompts import outbound_system_prompt_for
from callpilot.conversation.outbound_tools import outbound_tools_for
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import DECLINE_OUT_OF_SCOPE, GET_NEXT_EMI, ToolSpec
from tests.collections_support import FakeCampaignLink, outbound_session

BANNED_WORDS = re.compile(
    r"\b(?:loan|overdue|payment|emi|due|recovery|collections?)\b", re.IGNORECASE
)
STATES_BEFORE_THE_PASSCODE_PASSES = [
    state for state in CallState if state is not CallState.T2_VERIFIED
]


def banned_words_in(text: str) -> list[str]:
    return BANNED_WORDS.findall(text)


def describe(tool: ToolSpec) -> str:
    return json.dumps([tool.name, tool.description, tool.properties, list(tool.required)])


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
def test_no_outbound_prompt_below_t2_has_a_loan_word(state):
    assert banned_words_in(outbound_system_prompt_for(state, "Aarav", None)) == []


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
def test_no_tool_offered_below_t2_has_a_loan_word_in_its_name_description_or_arguments(state):
    tools = outbound_tools_for(state)

    assert [
        (tool.name, banned_words_in(describe(tool)))
        for tool in tools
        if banned_words_in(describe(tool))
    ] == []


@pytest.mark.parametrize("state", STATES_BEFORE_THE_PASSCODE_PASSES)
def test_the_session_offers_the_same_clean_prompt_and_tools_below_t2(state):
    session = outbound_session(state)
    reply = session.ask_llm()

    assert banned_words_in(reply.system_prompt) == []
    assert all(banned_words_in(describe(tool)) == [] for tool in reply.tools)


def test_the_prompt_below_t2_carries_no_amount_date_or_campaign_name():
    link = FakeCampaignLink()
    for state in STATES_BEFORE_THE_PASSCODE_PASSES:
        prompt = outbound_session(state, link).ask_llm().system_prompt

        assert "36" not in prompt
        assert "₹" not in prompt
        assert "2026" not in prompt
        assert link.facts_fetched == 0


def test_the_fixed_lines_the_borrower_can_hear_before_the_passcode_have_no_loan_word():
    spoken_before_t2 = [
        outbound_session().opening().text,
        outbound_lines.may_i_speak_with("Aarav"),
        outbound_lines.NOT_AVAILABLE_GOODBYE,
        outbound_lines.CARD_BLOCK_CALL_THE_BANK,
        script.AFTER_REFUSAL,
        script.CONSENT_REASK,
        lines.ASK_FOR_BOTH_ITEMS,
        lines.REPEAT_BOTH_ITEMS,
        lines.ASK_FOR_DATE_OF_BIRTH,
        lines.ASK_FOR_LAST_FOUR,
        lines.REPEAT_DATE_OF_BIRTH,
        lines.REPEAT_LAST_FOUR,
        lines.SENDING_PASSCODE,
        lines.COULD_NOT_VERIFY,
        lines.CONNECTING_TO_PERSON,
        lines.STILL_CONNECTING,
        lines.CANNOT_HELP_OFFER_PERSON,
        lines.CALLBACK_PROMISE,
        lines.ARE_YOU_STILL_THERE,
        lines.SILENCE_GOODBYE,
        lines.OFFER_NEW_CODE,
        lines.SENT_NEW_CODE,
        lines.CODE_EXPIRED_CONNECTING,
        lines.NO_MORE_CODES,
        lines.USE_THE_KEYPAD,
    ]

    assert [line for line in spoken_before_t2 if banned_words_in(line)] == []


# --- the scan has teeth ---


def test_the_scan_flags_the_inbound_tools_whose_descriptions_name_the_loan():
    assert banned_words_in(describe(GET_NEXT_EMI)) != []
    assert banned_words_in(describe(DECLINE_OUT_OF_SCOPE)) != []


def test_the_scan_flags_the_t2_prompt_that_names_the_overdue_amount(seeded_engine):
    from tests.collections_support import OutboundBench

    bench = OutboundBench(seeded_engine)
    bench.reach_verified()

    assert "overdue" in banned_words_in(bench.session.ask_llm().system_prompt)


def test_the_scan_matches_whole_words_in_any_case_and_not_parts_of_other_words():
    assert banned_words_in("The LOAN is Overdue, a Payment is DUE for recovery of the EMI") == [
        "LOAN",
        "Overdue",
        "Payment",
        "DUE",
        "recovery",
        "EMI",
    ]
    assert banned_words_in("a duet of residual consolidated procedure") == []
