import functools
import re
import os
from typing import Any
from src.classes.alias import AliasManager, _split_top_level as split_commands
from src.classes.classes import ClassManager, parse_args
from src.classes.expr import ExprError, ExprEvaluator, make_value_key, values_equal
from src.classes.paths import PathManager
from src.classes.timers import TimerManager
from src.classes.trigger import TriggerManager
from src.classes.variables import VariableManager, format_typed_value
from src.classes.help_registry import HelpManager

_DEFER_EXPANSION_PREFIXES = (
    "#alias ",
    "#trigger ",
    "#timer",
    "#trig ",
    "#tr ",
    "#temp ",
    "#math ",
    "#if ",
    "#switch ",
    "#loop ",
    "#forall ",
    "#while ",
    "#path ",
)

MAX_LOOP_ITERS = 1000
_LOOP_VAR_RE = re.compile(r"%i\b", re.IGNORECASE)
_ROOMFIND_RE = re.compile(r"%roomfind\(\s*([^)]*?)\s*\)", re.IGNORECASE)
_PATHLEN_RE = re.compile(r"%pathlen\(\s*([^)]*?)\s*\)", re.IGNORECASE)
_SUBSCRIPT_TARGET_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\[([^\]]+)\]$")


@functools.lru_cache(maxsize=256)
def _compile_switch_body(
    body: str,
) -> tuple[dict[tuple[type, Any], list[str]], list[tuple[str, list[str]]], list[str], str | None]:
    """Parse and cache a #switch body into (literal_map, expr_cases, default_cmds, error)."""
    literal_map: dict[tuple[type, Any], list[str]] = {}
    expr_cases: list[tuple[str, list[str]]] = []
    default_cmds: list[str] = []

    for seg in split_commands(body):
        item = seg.strip()
        if not item:
            continue
        low = item.lower()
        if low == "#case" or low.startswith("#case "):
            tokens = parse_args(item[5:].strip())
            if len(tokens) < 2:
                return {}, [], [], "[CmdParser] Usage: #case {value} {commands}"
            raw_label = tokens[0].strip()
            cmds = split_commands(tokens[1])
            # Try evaluating as a pure constant literal (no @vars/%sysvars/%funcs)
            if not any(ch in raw_label for ch in ("@", "%")):
                try:
                    lit_val = ExprEvaluator(lambda _k: None).eval_value(raw_label)
                    if isinstance(lit_val, (str, int, float, bool)) or lit_val is None:
                        literal_map[make_value_key(lit_val)] = cmds
                        continue
                except ExprError:
                    # Bare unquoted word like {archer} -> treat as string literal
                    if raw_label and not any(
                        op in raw_label for op in ("==", "!=", "<", ">", "+", "-", "*", "/")
                    ):
                        literal_map[make_value_key(raw_label)] = cmds
                        continue
            expr_cases.append((raw_label, cmds))
        elif low == "#default" or low.startswith("#default "):
            tokens = parse_args(item[8:].strip())
            if len(tokens) < 1:
                return {}, [], [], "[CmdParser] Usage: #default {commands}"
            default_cmds = split_commands(tokens[0])
        else:
            return (
                {},
                [],
                [],
                f"[CmdParser] Unexpected statement inside #switch: {item}",
            )

    return literal_map, expr_cases, default_cmds, None

class CmdParser:
    def __init__(
        self,
        aliases: AliasManager,
        classes: ClassManager | None = None,
        triggers: TriggerManager | None = None,
        variables: VariableManager | None = None,
        timers: TimerManager | None = None,
        paths: PathManager | None = None,
        walk_handler=None,
        map_handler=None,
        stop_handler=None,
        move_translator=None,
        room_find_fn=None,
        path_len_fn=None,
        connect_handler=None,
        disconnect_handler=None,
        clear_handler=None,
        exit_handler=None,
        help_manager: HelpManager | None = None,
        script_dir: str | None = None,
    ):
        self.aliases = aliases
        self.classes = classes
        self.triggers = triggers
        self.timers = timers
        self.paths = paths
        self.variables = variables
        self.walk_handler = walk_handler
        self.map_handler = map_handler
        self.stop_handler = stop_handler
        self.move_translator = move_translator
        self.room_find_fn = room_find_fn
        self.path_len_fn = path_len_fn
        self.connect_handler = connect_handler
        self.disconnect_handler = disconnect_handler
        self.clear_handler = clear_handler
        self.exit_handler = exit_handler
        self.help_manager = help_manager or HelpManager()
        self.script_dir = script_dir
        self.expr = ExprEvaluator(self._lookup_var)


    def _lookup_var(self, name: str) -> Any:
        if self.variables is None:
            raise KeyError(name)
        if hasattr(self.variables, "get_raw"):
            return self.variables.get_raw(name)
        if name.startswith("%"):
            key = name[1:].lower()
            sys_vars = {
                k.lower(): v for k, v in self.variables.sys_vars_provider().items()
            }
            if key in sys_vars:
                return sys_vars[key]
            raise KeyError(name)
        var = self.variables.resolve(name.lstrip("@"))
        if var is None:
            raise KeyError(f"@{name}")
        return var.value

    @staticmethod
    def _apply_locals(text: str, locals_map: dict[str, Any] | None) -> str:
        if not locals_map or "%i" not in locals_map or "%i" not in text.lower():
            return text
        replacement = format_typed_value(locals_map["%i"])
        return _LOOP_VAR_RE.sub(lambda _m: replacement, text)

    def _expand_map_funcs(self, text: str) -> str:
        if "%" not in text:
            return text
        out = text
        if self.room_find_fn is not None and "%roomfind(" in out.lower():
            def _sub_find(m: re.Match[str]) -> str:
                arg = m.group(1).strip().strip("\"'")
                return str(self.room_find_fn(arg))
            out = _ROOMFIND_RE.sub(_sub_find, out)
        if self.path_len_fn is not None and "%pathlen(" in out.lower():
            def _sub_len(m: re.Match[str]) -> str:
                arg = m.group(1).strip().strip("\"'")
                return str(self.path_len_fn(arg))
            out = _PATHLEN_RE.sub(_sub_len, out)
        return out

    def parse(
        self,
        raw: str,
        local_echo: bool = True,
        interactive: bool = True,
    ) -> tuple[bool, str, list[str]]:
        """Return (record_history, local_feedback, server_commands)."""
        if not local_echo and not raw.lstrip().startswith("#"):
            return False, "", [raw]

        segments = split_commands(raw)
        if not segments:
            return local_echo, "", [""]

        start_depth = 0 if interactive else 1
        feedback_list: list[str] = []
        server_cmds: list[str] = []
        for seg in segments:
            fb, cmds = self._parse_single(seg, depth=start_depth, locals_map=None)
            if fb:
                feedback_list.append(fb)
            server_cmds.extend(cmds)

        return local_echo, "\n".join(feedback_list), server_cmds

    def _run_block(
        self,
        segments: list[str],
        depth: int,
        locals_map: dict[str, Any] | None,
    ) -> tuple[list[str], list[str]]:
        feedback_list: list[str] = []
        server_cmds: list[str] = []
        for seg in segments:
            fb, cmds = self._parse_single(seg, depth=depth, locals_map=locals_map)
            if fb:
                feedback_list.append(fb)
            server_cmds.extend(cmds)
        return feedback_list, server_cmds

    def _parse_single(
        self,
        raw: str,
        depth: int = 0,
        locals_map: dict[str, Any] | None = None,
    ) -> tuple[str, list[str]]:
        if depth > 10:
            return "[CmdParser] Max alias recursion depth reached.", []

        interactive = depth == 0
        stripped = raw.strip()
        lower = stripped.lower()

        if not lower.startswith(_DEFER_EXPANSION_PREFIXES):
            stripped = self._apply_locals(stripped, locals_map)
            stripped = self._expand_map_funcs(stripped)
            if self.variables is not None:
                stripped = self.variables.expand(stripped)
            lower = stripped.lower()

        if lower == "#echo" or lower.startswith("#echo "):
            rest = stripped[5:].strip()
            tokens = parse_args(rest)
            return (tokens[0] if len(tokens) == 1 else rest), []

        if lower == "#read" or lower.startswith("#read "):
            return self._handle_read(stripped[5:].strip(), depth, locals_map)

        if self.clear_handler is not None and (
            lower == "#clear" or lower.startswith("#clear ")
        ):
            self.clear_handler()
            return "", []

        if self.exit_handler is not None and (
            lower == "#exit" or lower.startswith("#exit ")
        ):
            self.exit_handler()
            return "", []

        if self.help_manager is not None and (
            lower == "#help" or lower.startswith("#help ")
        ):
            _ok, feedback = self.help_manager.handle_command(stripped)
            return (feedback if interactive else ""), []

        if lower == "#if" or lower.startswith("#if "):
            return self._handle_if(stripped[3:].strip(), depth, locals_map)

        if lower == "#switch" or lower.startswith("#switch "):
            return self._handle_switch(stripped[7:].strip(), depth, locals_map)

        if lower == "#loop" or lower.startswith("#loop "):
            return self._handle_loop(stripped[5:].strip(), depth, locals_map)

        if lower == "#forall" or lower.startswith("#forall "):
            return self._handle_forall(stripped[7:].strip(), depth, locals_map)

        if lower == "#while" or lower.startswith("#while "):
            return self._handle_while(stripped[6:].strip(), depth, locals_map)

        if lower.startswith("#math ") and self.variables is not None:
            return self._handle_math(
                stripped[6:].strip(), locals_map, interactive=interactive
            )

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

        if lower == "#stop" or lower.startswith("#stop "):
            stopped_path = self.paths.stop_run() if self.paths is not None else False
            if self.stop_handler is not None:
                _ok, feedback = self.stop_handler()
                if stopped_path and not _ok:
                    feedback = "[Path] Stopped active path run."
                return (feedback if interactive else ""), []
            if stopped_path:
                return ("[Path] Stopped active path run." if interactive else ""), []

        if self.paths is not None and (
            lower == "#path" or lower.startswith("#path ")
        ):
            handled, feedback, cmds = self.paths.handle_command(
                stripped, interactive=interactive
            )
            if handled:
                return feedback, cmds


        if self.walk_handler is not None and (
            lower == "#slowwalk" or lower.startswith("#slowwalk ")
        ):
            rest = stripped[9:].strip()
            _ok, feedback = self.walk_handler(rest, False, True)
            return feedback, []

        if self.walk_handler is not None and (
            lower == "#safewalk" or lower.startswith("#safewalk ")
        ):
            rest = stripped[9:].strip()
            _ok, feedback = self.walk_handler(rest, True, False)
            return feedback, []

        if self.walk_handler is not None and (
            lower == "#walk" or lower.startswith("#walk ")
        ):
            rest = stripped[5:].strip()
            _ok, feedback = self.walk_handler(rest, False, False)
            return feedback, []

        if self.map_handler is not None and stripped.startswith("#"):
            handled, feedback = self.map_handler(stripped)
            if handled:
                return (feedback if interactive else ""), []

        if self.classes is not None:
            handled, feedback = self.classes.handle_command(
                stripped, interactive=interactive
            )
            if handled:
                return feedback, []

        if self.variables is not None:
            handled, feedback = self.variables.handle_command(
                stripped, interactive=interactive
            )
            if handled:
                return feedback, []

        if self.timers is not None:
            handled, feedback = self.timers.handle_command(
                stripped, interactive=interactive
            )
            if handled:
                return feedback, []

        if self.triggers is not None:
            handled, feedback = self.triggers.handle_command(
                stripped, interactive=interactive
            )
            if handled:
                return feedback, []

        handled, feedback = self.aliases.handle_command(
            stripped, interactive=interactive
        )
        if handled:
            return feedback, []

        if self.move_translator is not None:
            translated = self.move_translator(stripped)
            if translated != stripped:
                stripped = translated

        matched_alias, expanded_segments = self.aliases.expand_once(stripped)
        if not matched_alias:
            return "", [stripped]

        feedback_list, server_cmds = self._run_block(
            expanded_segments, depth + 1, locals_map
        )
        return "\n".join(feedback_list), server_cmds

    def _resolve_script_path(self, raw_path: str) -> str:
        expanded = os.path.expanduser(raw_path.strip())
        if os.path.isabs(expanded):
            return expanded

        search_roots: list[str] = []
        base_dir: str | None = None
        if self.script_dir:
            base_dir = self.script_dir
        elif self.classes is not None and getattr(self.classes, "state_file", None):
            base_dir = str(self.classes.state_file.parent)

        if base_dir:
            search_roots.append(os.path.join(base_dir, "scripts"))
            search_roots.append(base_dir)
        search_roots.append(os.getcwd())

        for root in search_roots:
            candidate = os.path.join(root, expanded)
            if os.path.isfile(candidate):
                return candidate
        return expanded


    @staticmethod
    def _extract_file_commands(content: str) -> list[str]:
        commands: list[str] = []
        current_lines: list[str] = []
        brace_depth = 0

        for raw_line in content.splitlines():
            stripped = raw_line.strip()
            if brace_depth == 0:
                if (
                    not stripped
                    or stripped.startswith("//")
                    or stripped.lower().startswith("#nop")
                ):
                    continue

            escape = False
            for ch in raw_line:
                if escape:
                    escape = False
                    continue
                if ch == "\\":
                    escape = True
                elif ch == "{":
                    brace_depth += 1
                elif ch == "}":
                    brace_depth = max(0, brace_depth - 1)

            current_lines.append(stripped)

            if brace_depth == 0 and current_lines:
                commands.append(" ".join(current_lines))
                current_lines.clear()

        if current_lines:
            commands.append(" ".join(current_lines))

        return commands

    def _handle_read(
        self,
        rest: str,
        depth: int,
        locals_map: dict[str, Any] | None,
    ) -> tuple[str, list[str]]:
        if depth > 2:
            return "[CmdParser] Nested #read depth limit reached.", []

        tokens = parse_args(rest)
        if not tokens or not tokens[0].strip():
            return "[CmdParser] Usage: #read {filename}", []

        raw_path = tokens[0].strip()
        filepath = self._resolve_script_path(raw_path)

        if not os.path.isfile(filepath):
            return f"[CmdParser] #read error: File not found '{raw_path}'", []

        try:
            with open(filepath, "r", encoding="utf-8") as handle:
                content = handle.read()
        except OSError as exc:
            return f"[CmdParser] #read error: {exc}", []

        commands = self._extract_file_commands(content)
        if not commands:
            return f"[CmdParser] No commands found in '{os.path.basename(filepath)}'.", []

        # Run at depth + 1 so individual #var/#alias/#trigger calls stay quiet
        # while still registering and saving into .istar files
        feedback_list, server_cmds = self._run_block(commands, depth + 1, locals_map)

        summary = (
            f"[CmdParser] Read {len(commands)} command(s) "
            f"from '{os.path.basename(filepath)}'."
        )
        feedback_list.append(summary)
        return "\n".join(feedback_list), server_cmds


    def _handle_math(
        self,
        rest: str,
        locals_map: dict[str, Any] | None,
        *,
        interactive: bool = True,
    ) -> tuple[str, list[str]]:
        assert self.variables is not None
        tokens = parse_args(rest)
        if len(tokens) < 2:
            return "[Variables] Usage: #math {name} {expression}", []
        raw_target = tokens[0].lstrip("@").strip()
        try:
            expr_str = self._expand_map_funcs(tokens[1])
            result = self.expr.eval_value(expr_str, locals_map=locals_map)
        except ExprError as exc:
            return f"[Variables] Math error: {exc}", []
        if isinstance(result, float) and result.is_integer():
            result = int(result)

        sub_match = _SUBSCRIPT_TARGET_RE.match(raw_target)
        if sub_match:
            base_name = sub_match.group(1)
            raw_idx = sub_match.group(2).strip()
            existing = self.variables.resolve(base_name)
            group = existing.group if existing is not None else "always"
            container = existing.value if existing is not None else {}

            try:
                idx_val = self.expr.eval_value(
                    self._expand_map_funcs(raw_idx), locals_map=locals_map
                )
            except ExprError:
                idx_val = raw_idx.strip("\"'")

            if isinstance(container, dict):
                updated = dict(container)
                updated[idx_val] = result
                var = self.variables.set_var(base_name, updated, group=group)
            elif isinstance(container, list):
                if not isinstance(idx_val, int) or isinstance(idx_val, bool):
                    return f"[Variables] List index must be an integer: {raw_idx}", []
                updated_list = list(container)
                try:
                    updated_list[idx_val] = result
                except IndexError:
                    return f"[Variables] List index out of range: {idx_val}", []
                var = self.variables.set_var(base_name, updated_list, group=group)
            else:
                return f"[Variables] @{base_name} is not a dict or list.", []
        else:
            existing = self.variables.resolve(raw_target)
            group = existing.group if existing is not None else "always"
            var = self.variables.set_var(raw_target, result, group=group)

        if not interactive:
            return "", []
        group_tag = f"[{var.group}] " if var.group != "always" else ""
        return f"{group_tag}@{var.name} = {format_typed_value(var.value)}", []


    def _handle_if(
        self, rest: str, depth: int, locals_map: dict[str, Any] | None
    ) -> tuple[str, list[str]]:
        tokens = parse_args(rest)
        if len(tokens) < 2:
            return "[CmdParser] Usage: #if {condition} {then_commands} [{else_commands}]", []
        cond_expr = self._expand_map_funcs(tokens[0])
        then_body = tokens[1]
        else_body = tokens[2] if len(tokens) >= 3 else ""
        try:
            passed = self.expr.eval_bool(cond_expr, locals_map=locals_map)
        except ExprError as exc:
            return f"[CmdParser] #if error: {exc}", []
        chosen = then_body if passed else else_body
        if not chosen.strip():
            return "", []
        feedback_list, server_cmds = self._run_block(
            split_commands(chosen), depth + 1, locals_map
        )
        return "\n".join(feedback_list), server_cmds

    def _handle_switch(
        self, rest: str, depth: int, locals_map: dict[str, Any] | None
    ) -> tuple[str, list[str]]:
        tokens = parse_args(rest)
        if len(tokens) < 2:
            return "[CmdParser] Usage: #switch {expression} {#case {val} {cmds}; ...}", []

        switch_expr = self._expand_map_funcs(tokens[0]).strip()
        try:
            target_val = self.expr.eval_value(switch_expr, locals_map=locals_map)
        except ExprError:
            # Allow bare word fallback if switch_expr has no operators/vars
            if switch_expr and not any(ch in switch_expr for ch in ("@", "%", "(", ")")):
                target_val = switch_expr
            else:
                try:
                    self.expr.eval_value(switch_expr, locals_map=locals_map)
                except ExprError as exc:
                    return f"[CmdParser] #switch error: {exc}", []
                target_val = switch_expr

        literal_map, expr_cases, default_cmds, parse_err = _compile_switch_body(tokens[1])
        if parse_err is not None:
            return parse_err, []

        # 1. O(1) dict lookup for literal #case labels (type-safe against bool/int collision)
        chosen_cmds: list[str] | None = literal_map.get(make_value_key(target_val))

        # 2. Fallback to dynamic expression #case labels if present
        if chosen_cmds is None and expr_cases:
            for raw_label, cmds in expr_cases:
                try:
                    case_val = self.expr.eval_value(
                        self._expand_map_funcs(raw_label), locals_map=locals_map
                    )
                except ExprError as exc:
                    return f"[CmdParser] #case error: {exc}", []
                if values_equal(case_val, target_val):
                    chosen_cmds = cmds
                    break

        # 3. Fallback to #default
        if chosen_cmds is None:
            chosen_cmds = default_cmds

        if not chosen_cmds:
            return "", []

        feedback_list, server_cmds = self._run_block(
            chosen_cmds, depth + 1, locals_map
        )
        return "\n".join(feedback_list), server_cmds


    def _handle_loop(
        self, rest: str, depth: int, locals_map: dict[str, Any] | None
    ) -> tuple[str, list[str]]:
        tokens = parse_args(rest)
        if len(tokens) < 3:
            return "[CmdParser] Usage: #loop {start} {end} {commands}", []
        try:
            start_val = int(
                self.expr.eval_value(
                    self._expand_map_funcs(tokens[0]), locals_map=locals_map
                )
            )
            end_val = int(
                self.expr.eval_value(
                    self._expand_map_funcs(tokens[1]), locals_map=locals_map
                )
            )
        except (ExprError, TypeError, ValueError) as exc:
            return f"[CmdParser] #loop error: {exc}", []

        count = abs(end_val - start_val) + 1
        if count > MAX_LOOP_ITERS:
            return f"[CmdParser] #loop exceeds max iterations ({MAX_LOOP_ITERS}).", []

        body_segments = split_commands(tokens[2])
        if not body_segments:
            return "", []

        step = 1 if end_val >= start_val else -1
        base_locals = dict(locals_map) if locals_map else {}
        feedback_list: list[str] = []
        server_cmds: list[str] = []

        for idx in range(start_val, end_val + step, step):
            base_locals["%i"] = idx
            fb, cmds = self._run_block(body_segments, depth + 1, base_locals)
            feedback_list.extend(fb)
            server_cmds.extend(cmds)

        return "\n".join(feedback_list), server_cmds

    def _handle_forall(
        self, rest: str, depth: int, locals_map: dict[str, Any] | None
    ) -> tuple[str, list[str]]:
        tokens = parse_args(rest)
        if len(tokens) < 2:
            return "[CmdParser] Usage: #forall {list_or_dict_expr} {commands}", []
        try:
            collection = self.expr.eval_value(
                self._expand_map_funcs(tokens[0]), locals_map=locals_map
            )
        except ExprError as exc:
            return f"[CmdParser] #forall error: {exc}", []

        if isinstance(collection, dict):
            items = list(collection.keys())
        elif isinstance(collection, (list, tuple, str)):
            items = list(collection)
        else:
            return "[CmdParser] #forall target must be a list, dict, or string.", []

        if len(items) > MAX_LOOP_ITERS:
            return f"[CmdParser] #forall exceeds max iterations ({MAX_LOOP_ITERS}).", []

        body_segments = split_commands(tokens[1])
        if not body_segments:
            return "", []

        base_locals = dict(locals_map) if locals_map else {}
        feedback_list: list[str] = []
        server_cmds: list[str] = []

        for item in items:
            base_locals["%i"] = item
            fb, cmds = self._run_block(body_segments, depth + 1, base_locals)
            feedback_list.extend(fb)
            server_cmds.extend(cmds)

        return "\n".join(feedback_list), server_cmds

    def _handle_while(
        self, rest: str, depth: int, locals_map: dict[str, Any] | None
    ) -> tuple[str, list[str]]:
        tokens = parse_args(rest)
        if len(tokens) < 2:
            return "[CmdParser] Usage: #while {condition} {commands}", []
        cond_expr = self._expand_map_funcs(tokens[0])
        body_segments = split_commands(tokens[1])
        if not body_segments:
            return "", []

        feedback_list: list[str] = []
        server_cmds: list[str] = []
        iters = 0

        while True:
            try:
                keep_going = self.expr.eval_bool(cond_expr, locals_map=locals_map)
            except ExprError as exc:
                return f"[CmdParser] #while error: {exc}", []
            if not keep_going:
                break
            iters += 1
            if iters > MAX_LOOP_ITERS:
                feedback_list.append(
                    f"[CmdParser] #while stopped at max iterations ({MAX_LOOP_ITERS})."
                )
                break
            fb, cmds = self._run_block(body_segments, depth + 1, locals_map)
            feedback_list.extend(fb)
            server_cmds.extend(cmds)

        return "\n".join(feedback_list), server_cmds
