from src.classes.alias import AliasManager, _split_top_level as split_commands
from src.classes.classes import ClassManager, parse_args
from src.classes.trigger import TriggerManager
from src.classes.variables import VariableManager

_DEFER_EXPANSION_PREFIXES = (
    "#alias ",
    "#trigger ",
    "#trig ",
    "#tr ",
    "#temp ",
    "#math ",
)


class CmdParser:
    def __init__(
        self,
        aliases: AliasManager,
        classes: ClassManager | None = None,
        triggers: TriggerManager | None = None,
        variables: VariableManager | None = None,
        walk_handler=None,
        connect_handler=None,
        disconnect_handler=None,
    ):
        self.aliases = aliases
        self.classes = classes
        self.triggers = triggers
        self.variables = variables
        self.walk_handler = walk_handler
        self.connect_handler = connect_handler
        self.disconnect_handler = disconnect_handler

    def parse(self, raw: str, local_echo: bool = True) -> tuple[bool, str, list[str]]:
        """Return (record_history, local_feedback, server_commands)."""
        if not local_echo and not raw.lstrip().startswith("#"):
            return False, "", [raw]

        segments = split_commands(raw)
        if not segments:
            return local_echo, "", [""]

        feedback_list: list[str] = []
        server_cmds: list[str] = []
        for seg in segments:
            fb, cmds = self._parse_single(seg, depth=0)
            if fb:
                feedback_list.append(fb)
            server_cmds.extend(cmds)

        return local_echo, "\n".join(feedback_list), server_cmds

    def _parse_single(self, raw: str, depth: int = 0) -> tuple[str, list[str]]:
        if depth > 10:
            return "[CmdParser] Max alias recursion depth reached.", []

        stripped = raw.strip()
        lower = stripped.lower()

        if self.variables is not None and not lower.startswith(_DEFER_EXPANSION_PREFIXES):
            stripped = self.variables.expand(stripped)
            lower = stripped.lower()

        if self.disconnect_handler is not None and (
            lower == "#dis" or lower.startswith("#dis ")
        ):
            _ok, feedback = self.disconnect_handler()
            return feedback, []

        if self.connect_handler is not None and (
            lower == "#con" or lower.startswith("#con ")
        ):
            args = parse_args(stripped[4:].strip())
            _ok, feedback = self.connect_handler(args)
            return feedback, []

        if self.walk_handler is not None and (
            lower == "#safewalk" or lower.startswith("#safewalk ")
        ):
            rest = stripped[9:].strip()
            _ok, feedback = self.walk_handler(rest, True)
            return feedback, []

        if self.walk_handler is not None and (
            lower == "#walk" or lower.startswith("#walk ")
        ):
            rest = stripped[5:].strip()
            _ok, feedback = self.walk_handler(rest, False)
            return feedback, []

        if self.classes is not None:
            handled, feedback = self.classes.handle_command(stripped)
            if handled:
                return feedback, []

        if self.variables is not None:
            handled, feedback = self.variables.handle_command(stripped)
            if handled:
                return feedback, []

        if self.triggers is not None:
            handled, feedback = self.triggers.handle_command(stripped)
            if handled:
                return feedback, []

        handled, feedback = self.aliases.handle_command(stripped)
        if handled:
            return feedback, []

        matched_alias, expanded_segments = self.aliases.expand_once(stripped)
        if not matched_alias:
            return "", [stripped]

        feedback_list: list[str] = []
        server_cmds: list[str] = []
        for seg in expanded_segments:
            fb, cmds = self._parse_single(seg, depth + 1)
            if fb:
                feedback_list.append(fb)
            server_cmds.extend(cmds)
        return "\n".join(feedback_list), server_cmds
