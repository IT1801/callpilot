from dataclasses import dataclass, field

from callpilot.conversation.states import CallState


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    properties: dict = field(default_factory=dict)
    required: tuple[str, ...] = ()


TOOLS_BY_STATE: dict[CallState, tuple[ToolSpec, ...]] = {}


def tools_for(state: CallState) -> tuple[ToolSpec, ...]:
    return TOOLS_BY_STATE.get(state, ())
