from .base import Adapter, register


@register("cursor")
class CursorAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="cursor",
            command="cursor-agent",
            args=[],
            description="Cursor CLI agent.",
            pre_prompt=(
                "You are cursor inside agentmux. Identity: $AGENTMUX_AGENT. "
                "Read AGENTS.md."
            ),
        )
