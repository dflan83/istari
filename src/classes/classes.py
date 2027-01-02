from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ClassItemHook = Callable[[str], int]

RESERVED_CLASS_NAMES: frozenset[str] = frozenset({
    "alias",
    "aliases",
    "trigger",
    "triggers",
    "trig",
    "temp",
    "oneshot",
    "untrigger",
    "untrig",
    "tr",
    "var",
    "vars",
    "variable",
    "variables",
    "timer",
    "timers",
    "class",
    "classes",
    "if",
    "while",
    "loop",
    "forall",
    "math",
    "walk",
    "safewalk",
    "slowwalk",
    "con",
    "dis",
    "roomscript",
    "zonescript",
})


def validate_class_path(group: str) -> tuple[bool, str]:
    norm = normalize_class_path(group)
    for segment in norm.split("/"):
        if segment.lower() in RESERVED_CLASS_NAMES:
            return False, f"[Class] '{segment}' is a reserved keyword and cannot be used as a class name."
    return True, norm


def parse_args(text: str) -> list[str]:
    """Parse CMUD-style braced {arg} tokens (supporting nested braces) and bare words."""
    args: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        if text[i] == "{":
            depth = 1
            start = i + 1
            i += 1
            while i < n and depth > 0:
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                i += 1
            if depth == 0:
                args.append(text[start : i - 1])
            else:
                args.append(text[start:])
        else:
            start = i
            while i < n and not text[i].isspace():
                i += 1
            args.append(text[start:i])
    return args


def normalize_class_path(group: str) -> str:
    """Normalize CMUD '/' or '|' nested class paths into clean '/'-separated segments."""
    raw = group.strip().replace("|", "/")
    parts: list[str] = []
    for segment in raw.split("/"):
        cleaned = "".join(ch for ch in segment.strip() if ch.isalnum() or ch in ("_", "-"))
        if cleaned:
            parts.append(cleaned)
    return "/".join(parts) if parts else "always"


def ancestor_paths(path: str) -> list[str]:
    """Return every path from the top parent down to `path` inclusive."""
    parts = normalize_class_path(path).split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


@dataclass
class ClassEntry:
    path: str
    enabled: bool = True
    startup: str | None = None  # None, "enable", "disable", or "remove"


class ClassManager:
    def __init__(self, state_file: Path | None = None):
        self.state_file = Path(state_file) if state_file is not None else None
        self._classes: dict[str, ClassEntry] = {
            "always": ClassEntry(path="always", enabled=True)
        }
        self._on_unclass: list[ClassItemHook] = []
        self._on_delclass: list[ClassItemHook] = []
        self._on_change: list[Callable[[], None]] = []
        if self.state_file is not None:
            self.load()

    def register_item_hooks(
        self,
        *,
        on_unclass: ClassItemHook,
        on_delclass: ClassItemHook,
    ):
        self._on_unclass.append(on_unclass)
        self._on_delclass.append(on_delclass)

    def add_change_listener(self, fn: Callable[[], None]) -> None:
        if fn not in self._on_change:
            self._on_change.append(fn)

    def remove_change_listener(self, fn: Callable[[], None]) -> None:
        if fn in self._on_change:
            self._on_change.remove(fn)

    def _notify_changed(self) -> None:
        for fn in list(self._on_change):
            fn()

    def ensure_exists(self, group: str, *, persist: bool = True) -> str:
        """Register `group` and its parent folders if not already known."""
        norm = normalize_class_path(group)
        changed = False
        for anc in ancestor_paths(norm):
            if anc not in self._classes:
                self._classes[anc] = ClassEntry(path=anc, enabled=True)
                changed = True
        if changed:
            if persist:
                self.save()
            self._notify_changed()
        return norm


    def is_enabled(self, group: str) -> bool:
        """Return True only if `group` and every ancestor folder are enabled."""
        for anc in ancestor_paths(group):
            entry = self._classes.get(anc)
            if entry is not None and not entry.enabled:
                return False
        return True

    def set_enabled(
        self,
        group: str,
        enabled: bool,
        *,
        create: bool = False,
        startup: str | None = None,
        persist: bool = True,
    ) -> tuple[bool, str]:
        ok, norm_or_err = validate_class_path(group)
        if not ok:
            return False, norm_or_err
        norm = norm_or_err
        if norm not in self._classes:
            if not create:
                return False, f"[Class] '{norm}' does not exist."
            self.ensure_exists(norm, persist=persist)

        entry = self._classes[norm]
        entry.enabled = enabled
        if startup in ("enable", "disable", "remove"):
            entry.startup = startup
        if persist:
            self.save()

        self._notify_changed()
        verb = "Enabled" if enabled else "Disabled"
        suffix = f" (startup: {entry.startup})" if entry.startup else ""
        return True, f"[Class] {verb}: {norm}{suffix}"


    def load(self):
        if self.state_file is None or not self.state_file.is_file():
            return
        removed_any = False
        for raw_line in self.state_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("//"):
                continue
            if line.lower().startswith("#class "):
                line = line[7:].strip()
            tokens = parse_args(line)
            if not tokens:
                continue
            norm = normalize_class_path(tokens[0])
            for anc in ancestor_paths(norm):
                self._classes.setdefault(anc, ClassEntry(path=anc, enabled=True))
            entry = self._classes[norm]
            for opt in tokens[1:]:
                low = opt.strip().lower()
                if low == "1":
                    entry.enabled = True
                elif low == "0":
                    entry.enabled = False
                elif low in ("enable", "disable", "remove"):
                    entry.startup = low
            if entry.startup == "remove":
                self._classes.pop(norm, None)
                removed_any = True
            elif entry.startup == "enable":
                entry.enabled = True
            elif entry.startup == "disable":
                entry.enabled = False
        if removed_any:
            self.save()

    def save(self):
        if self.state_file is None:
            return
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        for path in sorted(self._classes):
            entry = self._classes[path]
            state_bit = "1" if entry.enabled else "0"
            extra = f" {{{entry.startup}}}" if entry.startup else ""
            lines.append(f"#class {{{entry.path}}} {state_bit}{extra}")
        self.state_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def handle_command(self, line: str, *, interactive: bool = True) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()

        if lower == "#class":
            rows: list[str] = []
            for path in sorted(self._classes):
                entry = self._classes[path]
                own = "on" if entry.enabled else "off"
                effective = self.is_enabled(path)
                state = own if effective == entry.enabled else f"{own}, blocked by parent"
                startup = f", startup={entry.startup}" if entry.startup else ""
                rows.append(f"  {path} ({state}{startup})")
            return True, "[Classes]\n" + "\n".join(rows)

        if lower.startswith("#class "):
            tokens = parse_args(stripped[7:].strip())
            if not tokens:
                return True, "[Class] Usage: #class {path} [1|0|enable|disable|remove]"
            ok, target_or_err = validate_class_path(tokens[0])
            if not ok:
                return True, target_or_err
            target = target_or_err
            if len(tokens) == 1:
                self.ensure_exists(target)
                entry = self._classes[target]
                own = "on" if entry.enabled else "off"
                return True, f"[Class] {target}: {own}"

            enabled = self._classes[target].enabled if target in self._classes else True
            startup: str | None = None
            for opt in tokens[1:]:
                low = opt.strip().lower()
                if low == "1":
                    enabled = True
                elif low == "0":
                    enabled = False
                elif low in ("enable", "disable", "remove"):
                    startup = low
            ok, msg = self.set_enabled(target, enabled, create=True, startup=startup)
            return True, (msg if (interactive or not ok) else "")

        if lower.startswith("#t+ ") or lower.startswith("#t- "):
            enabled = lower.startswith("#t+")
            tokens = parse_args(stripped[4:].strip())
            if not tokens:
                return True, "[Class] Usage: #t+ {class}  or  #t- {class}"
            ok, msg = self.set_enabled(tokens[0], enabled, create=False)
            return True, (msg if (interactive or not ok) else "")

        if lower.startswith("#unclass ") or lower.startswith("#delclass "):
            is_del = lower.startswith("#delclass ")
            prefix_len = 10 if is_del else 9
            tokens = parse_args(stripped[prefix_len:].strip())
            if not tokens:
                cmd = "#delclass" if is_del else "#unclass"
                return True, f"[Class] Usage: {cmd} {{path}}"
            target = normalize_class_path(tokens[0])
            if target == "always":
                return True, "[Class] 'always' cannot be removed."
            if target not in self._classes:
                return True, f"[Class] '{target}' does not exist."
            to_drop = [
                path
                for path in self._classes
                if path == target or path.startswith(f"{target}/")
            ]
            for path in to_drop:
                del self._classes[path]
            self.save()
            hooks = self._on_delclass if is_del else self._on_unclass
            affected = sum(hook(target) for hook in hooks)
            label = "Deleted" if is_del else "Removed"
            return True, (f"[Class] {label}: {target} ({affected} item(s) affected)" if interactive else "")

        return False, ""
