from dataclasses import dataclass
from pathlib import Path

from src.classes.classes import (
    ClassManager,
    normalize_class_path,
    parse_args,
    validate_class_path
)
from src.classes.cleanup import Cleanup


def _parse_oneshot(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on", "oneshot"}


def _split_top_level(text: str) -> list[str]:
    """Split `text` on top-level `;` outside `{...}` braces and quotes."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_quote: str | None = None

    for ch in text:
        if in_quote is not None:
            buf.append(ch)
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ('"', "'") and depth == 0:
            in_quote = ch
            buf.append(ch)
        elif ch == "{":
            depth += 1
            buf.append(ch)
        elif ch == "}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == ";" and depth == 0:
            segment = "".join(buf).strip()
            if segment:
                parts.append(segment)
            buf.clear()
        else:
            buf.append(ch)

    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


@dataclass
class Alias:
    name: str
    body: str
    group: str = "always"
    oneshot: bool = False
    enabled: bool = True


class AliasManager:
    def __init__(
        self,
        aliases_dir: Path | None = None,
        max_depth: int = 10,
        classes: ClassManager | None = None,
    ):
        self._aliases: dict[str, Alias] = {}
        self.aliases_dir = Path(aliases_dir) if aliases_dir is not None else None
        self.max_depth = max_depth
        self.classes = classes
        self.cleanup = Cleanup(self.aliases_dir)
        if self.aliases_dir is not None:
            self.load_all()

    def _class_file(self, group: str) -> Path:
        assert self.aliases_dir is not None
        norm = normalize_class_path(group)
        return self.aliases_dir.joinpath(*norm.split("/"), "aliases.istar")

    def _register_class(self, group: str) -> str:
        norm = normalize_class_path(group)
        if self.classes is not None:
            self.classes.ensure_exists(norm)
        return norm

    def load_all(self):
        if self.aliases_dir is None:
            return
        always_dir = self.aliases_dir / "always"
        always_dir.mkdir(parents=True, exist_ok=True)
        self._register_class("always")

        alias_files = list(self.aliases_dir.rglob("aliases.istar"))
        seen_dirs = {p.parent for p in alias_files}
        for legacy in self.aliases_dir.rglob("aliases.txt"):
            if legacy.parent not in seen_dirs:
                alias_files.append(legacy)

        for path in sorted(alias_files):
            rel_parts = path.parent.relative_to(self.aliases_dir).parts
            folder_group = (
                normalize_class_path("/".join(rel_parts)) if rel_parts else "always"
            )
            self._register_class(folder_group)
            active_group = folder_group
            for raw_line in path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("//"):
                    continue
                if line.lower().startswith("#class "):
                    cls_tokens = parse_args(line[7:].strip())
                    if not cls_tokens or cls_tokens[0] == "0":
                        active_group = folder_group
                    else:
                        active_group = self._register_class(cls_tokens[0])
                    continue
                if line.lower().startswith("#alias "):
                    line = line[7:].strip()
                tokens = parse_args(line)
                if len(tokens) < 2:
                    continue
                name = tokens[0].strip().lower()
                body = tokens[1].strip()
                group = (
                    self._register_class(tokens[2])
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
        self.cleanup.prune_empty_folders()

    def _save_group(self, group: str):
        if self.aliases_dir is None:
            return
        norm = normalize_class_path(group)
        target = self._class_file(norm)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        for alias in sorted(self._aliases.values(), key=lambda a: a.name):
            if alias.group != norm or alias.oneshot:
                continue
            lines.append(f"#alias {{{alias.name}}} {{{alias.body}}} {{{alias.group}}}")
        target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        if not lines:
            self.cleanup.prune_empty_folders()

    @staticmethod
    def _matches_class_tree(group: str, target: str) -> bool:
        return group == target or group.startswith(f"{target}/")

    def unclass_group(self, target: str) -> int:
        norm = normalize_class_path(target)
        touched_groups: set[str] = set()
        count = 0
        for alias in self._aliases.values():
            if self._matches_class_tree(alias.group, norm):
                touched_groups.add(alias.group)
                alias.group = "always"
                count += 1
        if count:
            for grp in touched_groups:
                self._save_group(grp)
            self._save_group("always")
        return count

    def delete_group(self, target: str) -> int:
        norm = normalize_class_path(target)
        keys = [
            key
            for key, alias in self._aliases.items()
            if self._matches_class_tree(alias.group, norm)
        ]
        touched_groups = {self._aliases[k].group for k in keys}
        for key in keys:
            del self._aliases[key]
        for grp in touched_groups:
            self._save_group(grp)
        return len(keys)
    def add(
        self,
        name: str,
        body: str,
        group: str = "always",
        oneshot: bool = False,
    ) -> Alias:
        key = name.strip().lower()
        clean_group = self._register_class(group)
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

    def list_aliases(self, group: str | None = None) -> list[Alias]:
        items = self._aliases.values()
        if group is not None:
            norm = normalize_class_path(group)
            items = (a for a in items if a.group == norm)
        return sorted(items, key=lambda a: (a.group, a.name))

    def _is_alias_active(self, alias: Alias) -> bool:
        if not alias.enabled:
            return False
        if self.classes is not None and not self.classes.is_enabled(alias.group):
            return False
        return True

    def handle_command(self, line: str, *, interactive: bool = True) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()

        if lower == "#alias":
            aliases = self.list_aliases()
            if not aliases:
                return True, "[Aliases] None defined."
            rows: list[str] = []
            for a in aliases:
                flags: list[str] = []
                if a.oneshot:
                    flags.append("oneshot")
                if not self._is_alias_active(a):
                    flags.append("disabled")
                suffix = f" ({', '.join(flags)})" if flags else ""
                rows.append(f"  [{a.group}] {{{a.name}}} {{{a.body}}}{suffix}")
            return True, "[Aliases]\n" + "\n".join(rows)

        if lower.startswith("#alias "):
            rest = stripped[7:].strip()
            tokens = parse_args(rest)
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
            ok, err_or_group = validate_class_path(group)
            if not ok:
                return True, err_or_group
            oneshot = _parse_oneshot(tokens[3]) if len(tokens) >= 4 else False
            alias = self.add(name, body, group=err_or_group, oneshot=oneshot)
            if not interactive:
                return True, ""
            oneshot_tag = " [oneshot]" if alias.oneshot else ""
            return (
                True,
                f"[Aliases] Added [{alias.group}]: {{{alias.name}}} -> {{{alias.body}}}{oneshot_tag}",
            )

        if lower.startswith("#unalias "):
            rest = stripped[9:].strip()
            tokens = parse_args(rest)
            target = tokens[0] if tokens else rest
            if self.remove(target):
                return True, (f"[Aliases] Removed: {target}" if interactive else "")
            return True, f"[Aliases] '{target}' is not defined."

        return False, ""


    def expand_once(self, line: str) -> tuple[bool, list[str]]:
        """If `line` invokes an active alias, expand one level and split on top-level `;`."""
        stripped = line.strip()
        if not stripped:
            return False, [""]

        parts = stripped.split(None, 1)
        head = parts[0].lower()
        rest = parts[1] if len(parts) > 1 else ""

        alias = self._aliases.get(head)
        if not alias or not self._is_alias_active(alias):
            return False, [stripped]

        if alias.oneshot:
            self._aliases.pop(head, None)

        substituted = self._substitute_args(alias.body, rest)
        segments = _split_top_level(substituted)
        return True, segments or [""]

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
        if not alias or not self._is_alias_active(alias) or head in seen:
            return [stripped]

        if alias.oneshot:
            self._aliases.pop(head, None)

        substituted = self._substitute_args(alias.body, rest)
        commands: list[str] = []
        for segment in _split_top_level(substituted):
            commands.extend(self._expand(segment, depth + 1, seen | {head}))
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
