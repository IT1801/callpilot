"""The model's instructions never use a real card's last four digits as an example."""

import pytest
from sqlmodel import Session, select

from callpilot.banking.models import Card
from callpilot.conversation.prompts import system_prompt_for
from callpilot.conversation.states import CallState
from callpilot.conversation.tools import tools_for


def seeded_last_fours(seeded_engine) -> set[str]:
    with Session(seeded_engine) as db:
        return {card.last_four for card in db.exec(select(Card))}


def texts_the_model_reads(state: CallState) -> list[str]:
    tool_texts = [f"{tool.description} {tool.properties}" for tool in tools_for(state)]
    return [system_prompt_for(state), *tool_texts]


def test_the_seed_has_last_fours_to_check_against(seeded_engine):
    assert len(seeded_last_fours(seeded_engine)) == 7


@pytest.mark.parametrize("state", list(CallState))
def test_no_seeded_last_four_appears_in_a_prompt_or_tool_description(seeded_engine, state):
    texts = texts_the_model_reads(state)

    for last_four in seeded_last_fours(seeded_engine):
        assert all(last_four not in text for text in texts)


def test_the_card_choice_tool_is_among_the_texts_checked_at_t2():
    texts = " ".join(texts_the_model_reads(CallState.T2_VERIFIED))

    assert "choose_card_to_block" in texts
