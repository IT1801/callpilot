from dataclasses import dataclass


@dataclass(frozen=True)
class SpeakLine:
    """Something the agent should say on its own, with no caller utterance to answer."""

    text: str
    ends_call: bool = False
    abandons_call: bool = False
