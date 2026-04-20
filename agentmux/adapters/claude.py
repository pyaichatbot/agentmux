from .base import Adapter, register


@register("claude")
class ClaudeAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="claude",
            command="claude",
            args=[],
            description="Anthropic Claude Code CLI.",
            pre_prompt=(
                "You are running inside agentmux. Read AGENTS.md before starting. "
                "Your identity is $AGENTMUX_AGENT. Poll via `agentmux inbox --json`."
            ),
        )
