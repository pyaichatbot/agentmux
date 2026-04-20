from .base import Adapter, register


@register("shell")
class ShellAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="shell",
            command="bash",
            args=[],
            description="Plain bash. For scripted or human agents.",
            pre_prompt="",
        )
