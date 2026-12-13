from src.classes.alias import AliasManager


class CmdParser:
    def __init__(self, aliases: AliasManager):
        self.aliases = aliases

    def parse(self, raw: str, local_echo: bool = True) -> tuple[bool, str, list[str]]:
        """Return (record_history, local_feedback, server_commands)."""
        if not local_echo and not raw.lstrip().startswith("#"):
            return False, "", [raw]

        handled, feedback = self.aliases.handle_command(raw)
        if handled:
            return local_echo, feedback, []

        return local_echo, "", self.aliases.expand(raw)
