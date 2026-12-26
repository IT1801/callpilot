import asyncio
import json
import re
from collections.abc import Awaitable, Callable

from loguru import logger
from openai import AsyncOpenAI

from callpilot.config import Settings
from callpilot.conversation.masking import mask_account_numbers_in
from callpilot.escalation.handover import HandoverContext, HandoverNarrative
from callpilot.escalation.models import EscalationReason

SUMMARY_MODEL = "sarvam-105b"
SARVAM_CHAT_URL = "https://api.sarvam.ai/v2"
SUMMARY_TIMEOUT_SECONDS = 8
SUMMARY_MAX_TOKENS = 400
MIN_SUMMARY_SENTENCES = 2
MAX_SUMMARY_SENTENCES = 3
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
ABBREVIATION_DOT = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Shri|Smt|St|e\.g|i\.e|etc|vs|No|Rs|[A-Z])\.")

Narrator = Callable[[HandoverContext], Awaitable[HandoverNarrative]]
Completer = Callable[[str, str], Awaitable[str]]

REASON_TEXTS = {
    EscalationReason.HUMAN_REQUESTED: "The caller asked to speak to a person.",
    EscalationReason.CONSENT_REFUSED: "The caller did not agree to the call being recorded.",
    EscalationReason.VERIFICATION_FAILED: "The caller could not be verified.",
    EscalationReason.UNRESOLVED: "The caller needs help the agent could not give.",
    EscalationReason.PASSCODE_EXPIRED: "The one-time passcode ran out before the caller used it.",
    EscalationReason.CARD_BLOCK_FAILED: "The agent could not complete blocking the caller's card.",
    EscalationReason.FRAUD_REVIEW: "The caller wants a person to look at suspected card fraud.",
    EscalationReason.DISPUTE: "The person disputes this call and asked for a person to review it.",
    EscalationReason.STOP_CALLING: "The person asked not to receive more calls.",
}

SUGGESTED_NEXT_STEPS = {
    EscalationReason.HUMAN_REQUESTED: "Ask how you can help and carry on from what the agent covered.",
    EscalationReason.CONSENT_REFUSED: (
        "Tell the caller this part of the call is recorded, then ask how you can help."
    ),
    EscalationReason.VERIFICATION_FAILED: (
        "Verify the caller yourself before sharing any account details."
    ),
    EscalationReason.UNRESOLVED: "Pick up the question the agent could not answer.",
    EscalationReason.PASSCODE_EXPIRED: (
        "Verify the caller yourself before doing anything with their card."
    ),
    EscalationReason.CARD_BLOCK_FAILED: (
        "The card is still active. Verify the caller, then block the card through the bank's "
        "normal process."
    ),
    EscalationReason.FRAUD_REVIEW: "Go through the recent transactions with the caller.",
    EscalationReason.DISPUTE: "Hear the dispute and review it. Do not argue the point.",
    EscalationReason.STOP_CALLING: "Confirm the person will not be called again, and answer any questions.",
}

SUMMARY_SYSTEM_PROMPT = (
    "You write handover notes for a bank supervisor taking over a phone call from an AI agent. "
    "Reply with only a JSON object with three string fields: "
    '"reason" (one short sentence on why the call needs a person), '
    '"summary" (2 to 3 sentences on what happened so far), '
    '"next_step" (one sentence on what the supervisor should do first). '
    "Never write account numbers, dates of birth or digits the caller said, and never write "
    "a passcode."
)


def template_narrative(context: HandoverContext) -> HandoverNarrative:
    return HandoverNarrative(
        reason_text=REASON_TEXTS[context.reason],
        ai_summary=_template_summary(context),
        suggested_next_step=SUGGESTED_NEXT_STEPS[context.reason],
    )


def _template_summary(context: HandoverContext) -> str:
    covered = "; ".join(context.agent_actions) or "nothing yet"
    return (
        f"{REASON_TEXTS[context.reason]} Verification tier: {context.tier}. "
        f"{_template_card_block_sentence(context)}"
        f"So far the agent did the following: {covered}."
    )


def _template_card_block_sentence(context: HandoverContext) -> str:
    if context.card_block is None:
        return ""
    intent = context.card_block.intent.value.replace("_", " ")
    return f"The caller asked to block a card ({intent}). {context.card_block.status_label}. "


async def template_narrator(context: HandoverContext) -> HandoverNarrative:
    return template_narrative(context)


class ModelNarrator:
    def __init__(self, complete: Completer, timeout_seconds: float = SUMMARY_TIMEOUT_SECONDS):
        self._complete = complete
        self._timeout_seconds = timeout_seconds

    async def __call__(self, context: HandoverContext) -> HandoverNarrative:
        try:
            reply = await asyncio.wait_for(
                self._complete(SUMMARY_SYSTEM_PROMPT, render_context(context)),
                self._timeout_seconds,
            )
            return parse_narrative(reply)
        except Exception as error:  # noqa: BLE001 - any failure must fall back to the template
            logger.warning(f"Handover summary fell back to the template: {type(error).__name__}")
            return template_narrative(context)


def render_context(context: HandoverContext) -> str:
    timeline = [f"{e.check}: {e.result} at {e.at_ist}" for e in context.verification_timeline]
    turns = [f"{turn.speaker}: {turn.text}" for turn in context.last_turns]
    return "\n".join(
        [
            f"Why the call needs a person: {context.reason.value}",
            f"Verification tier: {context.tier}",
            _render_card_block(context),
            "Verification checks: " + ("; ".join(timeline) or "none"),
            "What the agent did: " + ("; ".join(context.agent_actions) or "nothing"),
            "Last turns:",
            *turns,
        ]
    )


def _render_card_block(context: HandoverContext) -> str:
    if context.card_block is None:
        return "Card block: the caller did not ask for one"
    intent = context.card_block.intent.value.replace("_", " ")
    return f"Card block: the caller reported {intent}. {context.card_block.status_label}."


def parse_narrative(reply: str) -> HandoverNarrative:
    body = reply.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    fields = json.loads(body)
    summary = _clean(fields["summary"])
    if not MIN_SUMMARY_SENTENCES <= _sentence_count(summary) <= MAX_SUMMARY_SENTENCES:
        raise ValueError("The summary was not 2 to 3 sentences")
    return HandoverNarrative(
        reason_text=_clean(fields["reason"]),
        ai_summary=summary,
        suggested_next_step=_clean(fields["next_step"]),
    )


def _clean(text: object) -> str:
    if not isinstance(text, str):
        raise TypeError("The summary field was not text")
    cleaned = mask_account_numbers_in(text.strip())
    if not cleaned:
        raise ValueError("The summary had an empty field")
    return cleaned


def _sentence_count(text: str) -> int:
    without_abbreviation_dots = ABBREVIATION_DOT.sub(lambda m: m.group()[:-1], text)
    return len(
        [sentence for sentence in SENTENCE_BREAK.split(without_abbreviation_dots) if sentence]
    )


def sarvam_completer(api_key: str) -> Completer:
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=SARVAM_CHAT_URL,
        default_headers={"api-subscription-key": api_key},
    )

    async def complete(system_prompt: str, user_text: str) -> str:
        response = await client.chat.completions.create(
            model=SUMMARY_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            max_tokens=SUMMARY_MAX_TOKENS,
            extra_body={"reasoning_effort": "none"},
        )
        return response.choices[0].message.content or ""

    return complete


def build_narrator(settings: Settings) -> Narrator:
    if settings.provider_mode == "fake" or not settings.sarvam_api_key:
        return template_narrator
    return ModelNarrator(sarvam_completer(settings.sarvam_api_key))
