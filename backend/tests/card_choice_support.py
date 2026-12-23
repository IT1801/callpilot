"""Shared setup for the tests of choosing which card to block, and of what follows a block.

Builds on CardBench, adding the one thing it leaves out: a text sender, so the confirmation text
that goes to the customer after a block can be read.
"""

from dataclasses import replace

from sqlalchemy import Engine

from callpilot.conversation.session import RunCodeAction
from callpilot.conversation.tool_types import ToolOutcome
from callpilot.verification.policy import Action
from tests.card_support import CardBench

AARAV_DEBIT = "card-cust-aarav-debit"
AARAV_CREDIT = "card-cust-aarav-credit"
ISHITA_DEBIT = "card-cust-ishita-debit"
ISHITA_CREDIT = "card-cust-ishita-credit"


class ChoiceBench(CardBench):
    """A card-block call whose texts to the customer (after the passcode) are kept."""

    def __init__(self, engine: Engine, customer_id: str, reason: str = "lost"):
        super().__init__(engine, customer_id)
        self.confirmation_texts: list[tuple[str, str, str]] = []
        card_block = replace(
            self.environment.card_block,
            send_text=lambda *text: self.confirmation_texts.append(text),
        )
        self.environment = replace(self.environment, card_block=card_block)
        self.reason = reason

    def at_the_card_question(self) -> str:
        """Verified and past the passcode; returns what the agent said about the cards."""
        self.reach_passcode_step(self.reason)
        return self.enter(self.last_code()).text

    def choose(self, said: str) -> ToolOutcome:
        return self.run("choose_card_to_block", selection=said)

    def say_yes_and_block(self) -> ToolOutcome:
        reply = self.session.handle_utterance("yes")
        assert reply == RunCodeAction(Action.BLOCK_CARD)
        return self.run_code_action(Action.BLOCK_CARD)

    def block(self, said: str) -> ToolOutcome:
        """Picks the card(s), then says yes."""
        self.choose(said)
        return self.say_yes_and_block()

    @property
    def confirmation_bodies(self) -> list[str]:
        return [body for _, _, body in self.confirmation_texts]
