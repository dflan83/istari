from src.classes.alias import AliasManager
from src.classes.classes import ClassManager, parse_args
from src.classes.trigger import TriggerManager


class CmdParser:
    def __init__(
        self,
        aliases: AliasManager,
        classes: ClassManager | None = None,
        triggers: TriggerManager | None = None,
        walk_handler=None,
        connect_handler=None,
        disconnect_handler=None,
    ):
        self.aliases = aliases
        self.classes = classes
        self.triggers = triggers
        self.walk_handler = walk_handler
        self.connect_handler = connect_handler
        self.disconnect_handler = disconnect_handler

    def parse(self, raw: str, local_echo: bool = True) -> tuple[bool, str, list[str]]:
        """Return (record_history, local_feedback, server_commands)."""
        if not local_echo and not raw.lstrip().startswith("#"):
            return False, "", [raw]

        stripped = raw.strip()
        lower = stripped.lower()

        if self.disconnect_handler is not None and (
            lower == "#dis" or lower.startswith("#dis ")
        ):
            _ok, feedback = self.disconnect_handler()
            return local_echo, feedback, []

        if self.connect_handler is not None and (
            lower == "#con" or lower.startswith("#con ")
        ):
            args = parse_args(stripped[4:].strip())
            _ok, feedback = self.connect_handler(args)
            return local_echo, feedback, []

        if self.walk_handler is not None and (
            lower == "#safewalk" or lower.startswith("#safewalk ")
        ):
            rest = stripped[9:].strip()
            _ok, feedback = self.walk_handler(rest, True)
            return local_echo, feedback, []

        if self.walk_handler is not None and (
            lower == "#walk" or lower.startswith("#walk ")
        ):
            rest = stripped[5:].strip()
            _ok, feedback = self.walk_handler(rest, False)
            return local_echo, feedback, []

        if self.classes is not None:
            handled, feedback = self.classes.handle_command(raw)
            if handled:
                return local_echo, feedback, []

        if self.triggers is not None:
            handled, feedback = self.triggers.handle_command(raw)
            if handled:
                return local_echo, feedback, []

        handled, feedback = self.aliases.handle_command(raw)
        if handled:
            return local_echo, feedback, []

        return local_echo, "", self.aliases.expand(raw)
