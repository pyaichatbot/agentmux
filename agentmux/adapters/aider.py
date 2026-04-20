from .base import Adapter, register


@register("aider")
class AiderAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="aider",
            command="aider",
            args=["--no-auto-commits"],
            description="Aider AI pair programmer.",
            pre_prompt=(
                "You are aider inside agentmux. Identity: $AGENTMUX_AGENT. "
                "Use agentmux send/inbox to coordinate."
            ),
        )
