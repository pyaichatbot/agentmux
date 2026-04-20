from .base import Adapter, register


@register("codex")
class CodexAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="codex",
            command="codex",
            args=[],
            description="OpenAI Codex CLI.",
            pre_prompt=(
                "You are running inside agentmux. Read AGENTS.md. "
                "Identity: $AGENTMUX_AGENT. Poll via `agentmux inbox --json`."
            ),
        )
