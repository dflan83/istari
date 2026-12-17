import ast
from collections.abc import Callable
from dataclasses import dataclass
import json
import operator
from pathlib import Path
import re
from typing import Any

from src.classes.classes import ClassManager, normalize_class_path, parse_args, validate_class_path
from src.classes.cleanup import Cleanup

_VAR_REF_RE = re.compile(r"@([A-Za-z_][A-Za-z0-9_]*)(?:\[([^\]]+)\])?")
_SYS_REF_RE = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)")

_SAFE_BINOPS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_SAFE_UNARYOPS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def get_raw(self, name: str) -> Any:
    """Return raw Python value for @var or %sysvar (raises KeyError if undefined)."""
    if name.startswith("%"):
        key = name[1:].lower()
        sys_vars = {k.lower(): v for k, v in self.sys_vars_provider().items()}
        if key in sys_vars:
            return sys_vars[key]
        raise KeyError(name)
    var = self.resolve(name.lstrip("@"))
    if var is None:
        raise KeyError(f"@{name}")
    return var.value


def parse_typed_value(raw: str) -> Any:
    """Parse a raw string into int, float, bool, list, dict, or fallback str."""
    text = raw.strip()
    if text == "":
        return ""
    low = text.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    try:
        val = json.loads(text)
        if val is None:
            return text
        return val
    except json.JSONDecodeError:
        return text


def format_typed_value(value: Any) -> str:
    """Format a Python value cleanly for command output or inline substitution."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return str(value)


def _eval_math_ast(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _eval_math_ast(node.body)
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    ):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
        left = _eval_math_ast(node.left)
        right = _eval_math_ast(node.right)
        return _SAFE_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARYOPS:
        return _SAFE_UNARYOPS[type(node.op)](_eval_math_ast(node.operand))
    raise ValueError("Unsupported math expression")


def safe_eval_math(expr: str) -> int | float:
    tree = ast.parse(expr.strip(), mode="eval")
    result = _eval_math_ast(tree)
    if isinstance(result, float) and result.is_integer():
        return int(result)
    return result


@dataclass
class Variable:
    name: str
    value: Any
    group: str = "always"

class VariableManager:
    def __init__(
        self,
        variables_dir: Path | None = None,
        classes: ClassManager | None = None,
        sys_vars_provider: Callable[[], dict[str, Any]] | None = None,
    ):
        self._vars: dict[tuple[str, str], Variable] = {}
        self.variables_dir = Path(variables_dir) if variables_dir is not None else None
        self.classes = classes
        self.sys_vars_provider = sys_vars_provider or (lambda: {})
        self.cleanup = Cleanup(self.variables_dir)
        if self.variables_dir is not None:
            self.load_all()

    def _class_file(self, group: str) -> Path:
        assert self.variables_dir is not None
        norm = normalize_class_path(group)
        return self.variables_dir.joinpath(*norm.split("/"), "variables.istar")

    def _register_class(self, group: str) -> str:
        norm = normalize_class_path(group)
        if self.classes is not None:
            self.classes.ensure_exists(norm)
        return norm

    def load_all(self):
        if self.variables_dir is None:
            return
        always_dir = self.variables_dir / "always"
        always_dir.mkdir(parents=True, exist_ok=True)
        self._register_class("always")

        for path in sorted(self.variables_dir.rglob("variables.istar")):
            rel_parts = path.parent.relative_to(self.variables_dir).parts
            folder_group = (
                normalize_class_path("/".join(rel_parts)) if rel_parts else "always"
            )
            self._register_class(folder_group)
            raw_text = path.read_text(encoding="utf-8").strip()
            if not raw_text:
                continue
            try:
                payload = json.loads(raw_text)
            except json.JSONDecodeError:
                continue
            if not isinstance(payload, dict):
                continue
            for raw_name, val in payload.items():
                key = str(raw_name).strip().lower()
                if key:
                    self._vars[(folder_group, key)] = Variable(
                        name=key, value=val, group=folder_group
                    )
        self.cleanup.prune_empty_folders()

    def _save_group(self, group: str):
        if self.variables_dir is None:
            return
        norm = normalize_class_path(group)
        target = self._class_file(norm)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = {
            var.name: var.value
            for (grp, _name), var in sorted(self._vars.items())
            if grp == norm
        }
        if data:
            target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        else:
            if target.exists():
                target.unlink()
            self.cleanup.prune_empty_folders()

    @staticmethod
    def _matches_class_tree(group: str, target: str) -> bool:
        return group == target or group.startswith(f"{target}/")

    def unclass_group(self, target: str) -> int:
        norm = normalize_class_path(target)
        touched_groups: set[str] = set()
        to_move: list[Variable] = []
        for (grp, name), var in list(self._vars.items()):
            if self._matches_class_tree(grp, norm):
                touched_groups.add(grp)
                del self._vars[(grp, name)]
                var.group = "always"
                to_move.append(var)
        for var in to_move:
            self._vars[("always", var.name)] = var
        if to_move:
            for grp in touched_groups:
                self._save_group(grp)
            self._save_group("always")
        return len(to_move)

    def delete_group(self, target: str) -> int:
        norm = normalize_class_path(target)
        keys = [
            key
            for key in self._vars
            if self._matches_class_tree(key[0], norm)
        ]
        touched_groups = {key[0] for key in keys}
        for key in keys:
            del self._vars[key]
        for grp in touched_groups:
            self._save_group(grp)
        return len(keys)

    def _is_group_enabled(self, group: str) -> bool:
        if self.classes is not None and not self.classes.is_enabled(group):
            return False
        return True

    def resolve(self, name: str, group: str | None = None) -> Variable | None:
        """Resolve `name` by explicit group or highest-precedence enabled class."""
        key = name.strip().lower()
        if group is not None:
            return self._vars.get((normalize_class_path(group), key))

        candidates: list[Variable] = [
            var
            for (grp, var_name), var in self._vars.items()
            if var_name == key and self._is_group_enabled(grp)
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda v: (len(v.group.split("/")), v.group))
        return candidates[-1]

    def set_var(self, name: str, value: Any, group: str = "always") -> Variable:
        key = name.strip().lower()
        clean_group = self._register_class(group)
        var = Variable(name=key, value=value, group=clean_group)
        self._vars[(clean_group, key)] = var
        self._save_group(clean_group)
        return var

    def remove_var(self, name: str, group: str | None = None) -> bool:
        key = name.strip().lower()
        if group is not None:
            norm = normalize_class_path(group)
            removed = self._vars.pop((norm, key), None)
            if removed is None:
                return False
            self._save_group(norm)
            return True

        active = self.resolve(key)
        if active is None:
            return False
        del self._vars[(active.group, key)]
        self._save_group(active.group)
        return True

    def expand(self, text: str) -> str:
        """Substitute @var (with optional [index/key]) and %sysvar tokens in `text`."""
        if "@" not in text and "%" not in text:
            return text

        def _replace_var(match: re.Match[str]) -> str:
            name = match.group(1)
            index_raw = match.group(2)
            var = self.resolve(name)
            if var is None:
                return match.group(0)
            val = var.value
            if index_raw is not None:
                idx_str = index_raw.strip().strip("\"'")
                if isinstance(val, list):
                    try:
                        val = val[int(idx_str)]
                    except (ValueError, IndexError):
                        return ""
                elif isinstance(val, dict):
                    val = val.get(idx_str, "")
                else:
                    return ""
            return format_typed_value(val)

        out = _VAR_REF_RE.sub(_replace_var, text)

        if "%" in out:
            sys_vars = {k.lower(): v for k, v in self.sys_vars_provider().items()}

            def _replace_sys(match: re.Match[str]) -> str:
                key = match.group(1).lower()
                if key in sys_vars:
                    return format_typed_value(sys_vars[key])
                return match.group(0)

            out = _SYS_REF_RE.sub(_replace_sys, out)

        return out

    def handle_command(self, line: str) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()

        if lower == "#var":
            if not self._vars:
                return True, "[Variables] None defined."
            rows: list[str] = []
            for (grp, _name), var in sorted(self._vars.items()):
                status = "" if self._is_group_enabled(grp) else " (disabled)"
                type_name = type(var.value).__name__
                rows.append(
                    f"  [{grp}] @{var.name} ({type_name}) = {format_typed_value(var.value)}{status}"
                )
            return True, "[Variables]\n" + "\n".join(rows)

        if lower.startswith("#var "):
            tokens = parse_args(stripped[5:].strip())
            if not tokens:
                return True, "[Variables] Usage: #var {name} {value} [class]"
            name = tokens[0].lstrip("@").strip()
            if len(tokens) == 1:
                var = self.resolve(name)
                if var is None:
                    return True, f"[Variables] @{name} is not defined."
                type_name = type(var.value).__name__
                return (
                    True,
                    f"[Variables] [{var.group}] @{var.name} ({type_name}) = {format_typed_value(var.value)}",
                )
            value = parse_typed_value(tokens[1])
            group = tokens[2] if len(tokens) >= 3 else "always"
            ok, err_or_group = validate_class_path(group)
            if not ok:
                return True, err_or_group
            var = self.set_var(name, value, group=err_or_group)
            type_name = type(var.value).__name__
            return (
                True,
                f"[Variables] Set [{var.group}] @{var.name} ({type_name}) = {format_typed_value(var.value)}",
            )

        if lower.startswith("#unvar "):
            tokens = parse_args(stripped[7:].strip())
            if not tokens:
                return True, "[Variables] Usage: #unvar {name} [class]"
            name = tokens[0].lstrip("@").strip()
            group = tokens[1] if len(tokens) >= 2 else None
            if self.remove_var(name, group=group):
                return True, f"[Variables] Removed @{name}."
            return True, f"[Variables] @{name} is not defined."

        if lower.startswith("#add "):
            tokens = parse_args(stripped[5:].strip())
            if len(tokens) < 2:
                return True, "[Variables] Usage: #add {name} {number}"
            name = tokens[0].lstrip("@").strip()
            delta = parse_typed_value(tokens[1])
            if not isinstance(delta, (int, float)) or isinstance(delta, bool):
                return True, "[Variables] #add delta must be a number."
            existing = self.resolve(name)
            current = existing.value if existing is not None else 0
            group = existing.group if existing is not None else "always"
            if not isinstance(current, (int, float)) or isinstance(current, bool):
                return True, f"[Variables] @{name} is not numeric."
            new_val = current + delta
            if isinstance(new_val, float) and new_val.is_integer():
                new_val = int(new_val)
            var = self.set_var(name, new_val, group=group)
            return True, f"[Variables] @{var.name} = {format_typed_value(var.value)}"

        if lower.startswith("#math "):
            tokens = parse_args(stripped[6:].strip())
            if len(tokens) < 2:
                return True, "[Variables] Usage: #math {name} {expression}"
            name = tokens[0].lstrip("@").strip()
            expr = self.expand(tokens[1])
            try:
                result = safe_eval_math(expr)
            except Exception as exc:
                return True, f"[Variables] Math error: {exc}"
            existing = self.resolve(name)
            group = existing.group if existing is not None else "always"
            var = self.set_var(name, result, group=group)
            return True, f"[Variables] @{var.name} = {format_typed_value(var.value)}"

        if lower.startswith("#additem "):
            tokens = parse_args(stripped[9:].strip())
            if len(tokens) < 2:
                return True, "[Variables] Usage: #additem {list_var} {item}"
            name = tokens[0].lstrip("@").strip()
            item = parse_typed_value(tokens[1])
            existing = self.resolve(name)
            if existing is None:
                lst: list[Any] = []
                group = "always"
            elif isinstance(existing.value, list):
                lst = list(existing.value)
                group = existing.group
            else:
                return True, f"[Variables] @{name} is not a list."
            lst.append(item)
            var = self.set_var(name, lst, group=group)
            return True, f"[Variables] @{var.name} = {format_typed_value(var.value)}"

        if lower.startswith("#delitem "):
            tokens = parse_args(stripped[9:].strip())
            if len(tokens) < 2:
                return True, "[Variables] Usage: #delitem {list_var} {item}"
            name = tokens[0].lstrip("@").strip()
            item = parse_typed_value(tokens[1])
            existing = self.resolve(name)
            if existing is None or not isinstance(existing.value, list):
                return True, f"[Variables] @{name} is not a list."
            lst = list(existing.value)
            if item in lst:
                lst.remove(item)
            elif str(item) in lst:
                lst.remove(str(item))
            else:
                return True, f"[Variables] Item not found in @{name}."
            var = self.set_var(name, lst, group=existing.group)
            return True, f"[Variables] @{var.name} = {format_typed_value(var.value)}"

        return False, ""
