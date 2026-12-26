import ast
from collections.abc import Callable
import functools
import math
import random
import re
import time
from typing import Any

class ExprError(ValueError):
    """Raised when an expression is syntactically invalid or uses disallowed operations."""

_ALLOWED_AST_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
    ast.UAdd,
    ast.USub,
    ast.Invert,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Subscript,
    ast.Slice,
    ast.Call,
    ast.Name,
    ast.Load,
)

_ALLOWED_NAMES = frozenset({"_v", "_f", "True", "False", "None"})

def make_value_key(val: Any) -> tuple[type, Any]:
    """Return a hashable key that prevents bool/int collisions (True != 1, False != 0)."""
    if isinstance(val, float) and val.is_integer():
        return (int, int(val))
    return (type(val), val)


def values_equal(a: Any, b: Any) -> bool:
    """Compare two values without treating bools as ints."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b

def _fn_ismember(val: Any, seq: Any) -> bool:
    if isinstance(seq, (list, tuple, set, dict, str)):
        return val in seq
    return False

def _fn_haskey(key: Any, mapping: Any) -> bool:
    return isinstance(mapping, dict) and key in mapping

def _fn_keys(mapping: Any) -> list[Any]:
    return list(mapping.keys()) if isinstance(mapping, dict) else []

def _fn_values(mapping: Any) -> list[Any]:
    return list(mapping.values()) if isinstance(mapping, dict) else []

def _fn_substr(text: Any, start: int, length: int | None = None) -> str:
    s = str(text)
    idx = int(start)
    if length is None:
        return s[idx:]
    return s[idx : idx + max(0, int(length))]

SAFE_FUNCS: dict[str, Callable[..., Any]] = {
    # Random
    "random": lambda low, high: random.randint(int(low), int(high)),
    "randitem": lambda seq: random.choice(list(seq)) if seq else None,
    # Collections
    "len": len,
    "ismember": _fn_ismember,
    "haskey": _fn_haskey,
    "keys": _fn_keys,
    "values": _fn_values,
    # Strings
    "lower": lambda s: str(s).lower(),
    "upper": lambda s: str(s).upper(),
    "trim": lambda s: str(s).strip(),
    "contains": lambda hay, needle: str(needle) in str(hay),
    "replace": lambda s, old, new: str(s).replace(str(old), str(new)),
    "substr": _fn_substr,
    # Math & Time
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "sqrt": math.sqrt,
    "pow": math.pow,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "time": time.time,
}

_TOKEN_RE = re.compile(
    r"""
    (?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
    |(?P<func>%[A-Za-z_][A-Za-z0-9_]*)(?=\s*\()
    |(?P<sysvar>%[A-Za-z0-9_]+)
    |(?P<var>@[A-Za-z_][A-Za-z0-9_]*)
    |\b(?P<kw>true|false|none)\b
    """,
    re.VERBOSE | re.IGNORECASE,
)

_TOKEN_RE = re.compile(
    r"""
    (?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
    |(?P<func>%[A-Za-z_][A-Za-z0-9_]*)(?=\s*\()
    |(?P<sysvar>%[A-Za-z0-9_]+)
    |(?P<var>@[A-Za-z_][A-Za-z0-9_]*)

    |\b(?P<kw>true|false|none)\b
    """,
    re.VERBOSE | re.IGNORECASE,
)


def _prepare_expr(expr: str) -> str:
    """Rewrite @var, %sysvar, %func(...), and boolean/none literals outside strings."""

    def _sub(match: re.Match[str]) -> str:
        if match.group("str") is not None:
            return match.group("str")
        if match.group("func") is not None:
            name = match.group("func")[1:].lower()
            return f'_f("{name}")'
        if match.group("sysvar") is not None:
            name = match.group("sysvar")[1:].lower()
            return f'_v("%{name}")'
        if match.group("var") is not None:
            name = match.group("var")[1:]
            return f'_v("{name}")'
        if match.group("kw") is not None:
            return match.group("kw").capitalize()
        return match.group(0)

    return _TOKEN_RE.sub(_sub, expr)


def _validate_ast(node: ast.AST) -> None:
    if not isinstance(node, _ALLOWED_AST_NODES):
        raise ExprError(f"Disallowed expression syntax: {type(node).__name__}")
    if isinstance(node, ast.Name) and node.id not in _ALLOWED_NAMES:
        raise ExprError(f"Unknown identifier: {node.id}")
    if isinstance(node, ast.Call):
        is_var_call = isinstance(node.func, ast.Name) and node.func.id in ("_v", "_f")
        is_func_call = (
            isinstance(node.func, ast.Call)
            and isinstance(node.func.func, ast.Name)
            and node.func.func.id == "_f"
        )
        if not (is_var_call or is_func_call):
            raise ExprError("Direct function calls are not allowed; use %func(...)")
    for child in ast.iter_child_nodes(node):
        _validate_ast(child)

@functools.lru_cache(maxsize=512)
def _compile_cached(expr: str):
    prepared = _prepare_expr(expr.strip())
    if not prepared:
        raise ExprError("Empty expression")
    try:
        tree = ast.parse(prepared, mode="eval")
    except SyntaxError as exc:
        raise ExprError(f"Invalid expression syntax: {exc.msg}") from exc
    _validate_ast(tree)
    return compile(tree, "<istari-expr>", "eval")

def _get_func(name: str) -> Callable[..., Any]:
    fn = SAFE_FUNCS.get(name)
    if fn is None:
        raise ExprError(f"Unknown helper function: %{name}")
    return fn

class ExprEvaluator:
    """Fast, bytecode-cached expression evaluator backed by VariableManager."""

    def __init__(self, var_lookup: Callable[[str], Any]):
        self.var_lookup = var_lookup

    def eval_value(
        self, expr: str, locals_map: dict[str, Any] | None = None
    ) -> Any:
        code = _compile_cached(expr)

        def _resolve_var(name: str) -> Any:
            if locals_map and name in locals_map:
                return locals_map[name]
            return self.var_lookup(name)

        env = {
            "__builtins__": {},
            "_v": _resolve_var,
            "_f": _get_func,
        }
        try:
            return eval(code, env, {})
        except ExprError:
            raise
        except Exception as exc:
            raise ExprError(f"Expression error: {exc}") from exc

    def eval_bool(
        self, expr: str, locals_map: dict[str, Any] | None = None
    ) -> bool:
        return bool(self.eval_value(expr, locals_map=locals_map))
