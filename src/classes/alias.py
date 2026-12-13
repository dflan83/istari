from dataclasses import dataclass
from pathlib import Path


def _parse_args(text: str) -> list[str]:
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


def _parse_oneshot(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on", "oneshot"}


def _safe_folder_name(group: str) -> str:
    cleaned = "".join(ch for ch in group.strip() if ch.isalnum() or ch in ("_", "-"))
    return cleaned or "always"


@dataclass
class Alias:
    name: str
    body: str
    group: str = "always"
    oneshot: bool = False
    enabled: bool = True


class AliasManager:
    def __init__(self, aliases_dir: Path | None = None, max_depth: int = 10):
        self._aliases: dict[str, Alias] = {}
        self.aliases_dir = Path(aliases_dir) if aliases_dir is not None else None
        self.max_depth = max_depth
        if self.aliases_dir is not None:
            self.load_all()

    def _class_file(self, group: str) -> Path:
        assert self.aliases_dir is not None
        return self.aliases_dir / _safe_folder_name(group) / "aliases.txt"

    def load_all(self):
        if self.aliases_dir is None:
            return
        always_dir = self.aliases_dir / "always"
        always_dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(self.aliases_dir.glob("*/aliases.txt")):
            folder_group = path.parent.name
            active_group = folder_group
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("//"):
                    continue
                if line.lower().startswith("#class "):
                    cls_tokens = _parse_args(line[7:].strip())
                    if not cls_tokens or cls_tokens[0] == "0":
                        active_group = folder_group
                    else:
                        active_group = _safe_folder_name(cls_tokens[0])
                    continue
                if line.lower().startswith("#alias "):
                    line = line[7:].strip()
                tokens = _parse_args(line)
                if len(tokens) < 2:
                    continue
                name = tokens[0].strip().lower()
                body = tokens[1].strip()
                group = (
                    _safe_folder_name(tokens[2])
                    if len(tokens) >= 3
                    else active_group
                )
                oneshot = _parse_oneshot(tokens[3]) if len(tokens) >= 4 else False
                self._aliases[name] = Alias(
                    name=name,
                    body=body,
                    group=group,
                    oneshot=oneshot,
                    enabled=True,
                )

    def _save_group(self, group: str):
        if self.aliases_dir is None:
            return
        folder = _safe_folder_name(group)
        target = self._class_file(folder)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        for alias in sorted(self._aliases.values(), key=lambda a: a.name):
            if alias.group != folder or alias.oneshot:
                continue
            lines.append(f"#alias {{{alias.name}}} {{{alias.body}}} {{{alias.group}}}")
        target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    def add(
        self,
        name: str,
        body: str,
        group: str = "always",
        oneshot: bool = False,
    ) -> Alias:
        key = name.strip().lower()
        clean_group = _safe_folder_name(group)
        previous = self._aliases.get(key)
        alias = Alias(
            name=key,
            body=body.strip(),
            group=clean_group,
            oneshot=oneshot,
            enabled=True,
        )
        self._aliases[key] = alias
        if previous and previous.group != clean_group:
            self._save_group(previous.group)
        if not oneshot:
            self._save_group(clean_group)
        return alias

    def remove(self, name: str) -> bool:
        removed = self._aliases.pop(name.strip().lower(), None)
        if removed is None:
            return False
        if not removed.oneshot:
            self._save_group(removed.group)
        return True

    def set_group_enabled(self, group: str, enabled: bool) -> int:
        folder = _safe_folder_name(group)
        count = 0
        for alias in self._aliases.values():
            if alias.group == folder:
                alias.enabled = enabled
                count += 1
        return count

    def list_aliases(self, group: str | None = None) -> list[Alias]:
        items = self._aliases.values()
        if group is not None:
            folder = _safe_folder_name(group)
            items = (a for a in items if a.group == folder)
        return sorted(items, key=lambda a: (a.group, a.name))

    def handle_command(self, line: str) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()

        if lower == "#alias":
            aliases = self.list_aliases()
            if not aliases:
                return True, "[Aliases] None defined."
            rows = []
            for a in aliases:
                flags = []
                if a.oneshot:
                    flags.append("oneshot")
                if not a.enabled:
                    flags.append("disabled")
                suffix = f" ({', '.join(flags)})" if flags else ""
                rows.append(f"  [{a.group}] {{{a.name}}} {{{a.body}}}{suffix}")
            return True, "[Aliases]\n" + "\n".join(rows)

        if lower.startswith("#alias "):
            rest = stripped[7:].strip()
            tokens = _parse_args(rest)
            if not tokens:
                return True, "[Aliases] Usage: #alias {name} {command} {class} {oneshot}"

            if len(tokens) == 1:
                alias = self._aliases.get(tokens[0].lower())
                if not alias:
                    return True, f"[Aliases] '{tokens[0]}' is not defined."
                oneshot_tag = " {oneshot}" if alias.oneshot else ""
                return (
                    True,
                    f"[Aliases] {{{alias.name}}} {{{alias.body}}} {{{alias.group}}}{oneshot_tag}",
                )

            name = tokens[0]
            body = tokens[1]
            group = tokens[2] if len(tokens) >= 3 else "always"
            oneshot = _parse_oneshot(tokens[3]) if len(tokens) >= 4 else False
            alias = self.add(name, body, group=group, oneshot=oneshot)
            oneshot_tag = " [oneshot]" if alias.oneshot else ""
            return (
                True,
                f"[Aliases] Added [{alias.group}]: {{{alias.name}}} -> {{{alias.body}}}{oneshot_tag}",
            )

        if lower.startswith("#unalias "):
            rest = stripped[9:].strip()
            tokens = _parse_args(rest)
            target = tokens[0] if tokens else rest
            if self.remove(target):
                return True, f"[Aliases] Removed: {target}"
            return True, f"[Aliases] '{target}' is not defined."

        return False, ""

    def expand(self, line: str) -> list[str]:
        return self._expand(line, depth=0, seen=frozenset())

    def _expand(self, line: str, depth: int, seen: frozenset[str]) -> list[str]:
        stripped = line.strip()
        if not stripped:
            return [""]

        if depth >= self.max_depth:
            return [stripped]

        parts = stripped.split(None, 1)
        head = parts[0].lower()
        rest = parts[1] if len(parts) > 1 else ""

        alias = self._aliases.get(head)
        if not alias or not alias.enabled or head in seen:
            return [stripped]

        if alias.oneshot:
            self._aliases.pop(head, None)

        substituted = self._substitute_args(alias.body, rest)
        commands: list[str] = []
        for segment in substituted.split(";"):
            seg = segment.strip()
            if seg:
                commands.extend(self._expand(seg, depth + 1, seen | {head}))
        return commands or [""]

    @staticmethod
    def _substitute_args(body: str, raw_args: str) -> str:
        tokens = raw_args.split()
        result = body.replace("%0", raw_args)
        for idx in range(1, 10):
            placeholder = f"%{idx}"
            value = tokens[idx - 1] if idx - 1 < len(tokens) else ""
            result = result.replace(placeholder, value)
        return result
