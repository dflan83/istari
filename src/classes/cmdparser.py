from src.classes.alias import AliasManager
from src.classes.classes import ClassManager


class CmdParser:
    def __init__(self, aliases: AliasManager, classes: ClassManager | None = None):
        self.aliases = aliases
        self.classes = classes

    def parse(self, raw: str, local_echo: bool = True) -> tuple[bool, str, list[str]]:
        """Return (record_history, local_feedback, server_commands)."""
        if not local_echo and not raw.lstrip().startswith("#"):
            return False, "", [raw]

        if self.classes is not None:
            handled, feedback = self.classes.handle_command(raw)
            if handled:
                return local_echo, feedback, []

        handled, feedback = self.aliases.handle_command(raw)
        if handled:
            return local_echo, feedback, []

        return local_echo, "", self.aliases.expand(raw)
