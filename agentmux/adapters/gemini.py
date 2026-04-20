from .base import Adapter, register


@register("gemini")
class GeminiAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="gemini",
            command="gemini",
            args=[],
            description="Google Gemini CLI.",
            pre_prompt=(
                "You are gemini inside agentmux. Identity: $AGENTMUX_AGENT. "
                "Read AGENTS.md. Poll via agentmux inbox."
            ),
        )
