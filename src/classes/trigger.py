from dataclasses import dataclass
from pathlib import Path
import re

from src.classes.alias import _split_top_level
from src.classes.classes import (
    ClassManager,
    normalize_class_path,
    parse_args,
    validate_class_path,
)
from src.classes.cleanup import Cleanup

_TOKEN_PATTERNS = {
    "%d": r"\d+",
    "%n": r"[+-]?\d+",
    "%w": r"[A-Za-z]+",
    "%a": r"[A-Za-z0-9]+",
    "%s": r"\s+",
    "%x": r"\S+",
}


def compile_cmud_pattern(
    pattern: str,
    *,
    case_sensitive: bool = False,
    verbatim: bool = False,
    use_regex: bool = False,
) -> re.Pattern[str]:
    """Compile a CMUD wildcard pattern (or raw regex / verbatim text)."""
    flags = 0 if case_sensitive else re.IGNORECASE
    if use_regex:
        return re.compile(pattern, flags)
    if verbatim:
        return re.compile(re.escape(pattern), flags)

    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "~" and i + 1 < n:
            out.append(re.escape(pattern[i + 1]))
            i += 2
            continue
        if ch == "%" and i + 1 < n and pattern[i : i + 2] in _TOKEN_PATTERNS:
            out.append(_TOKEN_PATTERNS[pattern[i : i + 2]])
            i += 2
            continue
        if ch == "*":
            out.append(".*?")
            i += 1
            continue
        if ch == "?":
            out.append(".")
            i += 1
            continue
        if ch in ("^", "$", "(", ")"):
            out.append(ch)
            i += 1
            continue
        out.append(re.escape(ch))
        i += 1

    return re.compile("".join(out), flags)


def _parse_options(raw: str) -> set[str]:
    if not raw:
        return set()
    normalized = raw.replace("|", ",").replace(";", ",")
    return {item.strip().lower() for item in normalized.split(",") if item.strip()}


@dataclass
class Trigger:
    pattern: str
    body: str
    group: str = "always"
    options: frozenset[str] = frozenset()
    oneshot: bool = False
    ephemeral: bool = False
    enabled: bool = True
    compiled: re.Pattern[str] | None = None

    def __post_init__(self):
        if self.compiled is None:
            self.compiled = compile_cmud_pattern(
                self.pattern,
                case_sensitive="case" in self.options,
                verbatim="verbatim" in self.options,
                use_regex="regex" in self.options,
            )


class TriggerManager:
    def __init__(
        self,
        triggers_dir: Path | None = None,
        classes: ClassManager | None = None,
    ):
        self._triggers: list[Trigger] = []
        self._line_buf: str = ""
        self.triggers_dir = Path(triggers_dir) if triggers_dir is not None else None
        self.classes = classes
        self.cleanup = Cleanup(self.triggers_dir)
        if self.triggers_dir is not None:
            self.load_all()

    def _class_file(self, group: str) -> Path:
        assert self.triggers_dir is not None
        norm = normalize_class_path(group)
        return self.triggers_dir.joinpath(*norm.split("/"), "triggers.istar")

    def _register_class(self, group: str) -> str:
        norm = normalize_class_path(group)
        if self.classes is not None:
            self.classes.ensure_exists(norm)
        return norm

    def load_all(self):
        if self.triggers_dir is None:
            return
        always_dir = self.triggers_dir / "always"
        always_dir.mkdir(parents=True, exist_ok=True)
        self._register_class("always")

        for path in sorted(self.triggers_dir.rglob("triggers.istar")):
            rel_parts = path.parent.relative_to(self.triggers_dir).parts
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
                for prefix in ("#trigger ", "#trig ", "#tr "):
                    if line.lower().startswith(prefix):
                        line = line[len(prefix) :].strip()
                        break
                tokens = parse_args(line)
                if len(tokens) < 2:
                    continue
                pattern = tokens[0]
                body = tokens[1].strip()
                group = (
                    self._register_class(tokens[2])
                    if len(tokens) >= 3 and tokens[2].strip()
                    else active_group
                )
                raw_opts = _parse_options(tokens[3]) if len(tokens) >= 4 else set()
                is_oneshot = "oneshot" in raw_opts
                opts = frozenset(raw_opts - {"oneshot", "temp"})
                self._triggers.append(
                    Trigger(
                        pattern=pattern,
                        body=body,
                        group=group,
                        options=opts,
                        oneshot=is_oneshot,
                        ephemeral=False,
                        enabled="disable" not in opts,
                    )
                )
        self.cleanup.prune_empty_folders()
    def _save_group(self, group: str):
        if self.triggers_dir is None:
            return
        norm = normalize_class_path(group)
        target = self._class_file(norm)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        for trig in self._triggers:
            if trig.group != norm or trig.ephemeral:
                continue
            save_opts = set(trig.options)
            if trig.oneshot:
                save_opts.add("oneshot")
            opt_part = f" {{{'|'.join(sorted(save_opts))}}}" if save_opts else ""
            lines.append(
                f"#trigger {{{trig.pattern}}} {{{trig.body}}} {{{trig.group}}}{opt_part}"
            )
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
        for trig in self._triggers:
            if self._matches_class_tree(trig.group, norm):
                touched_groups.add(trig.group)
                trig.group = "always"
                count += 1
        if count:
            for grp in touched_groups:
                self._save_group(grp)
            self._save_group("always")
        return count

    def delete_group(self, target: str) -> int:
        norm = normalize_class_path(target)
        kept: list[Trigger] = []
        touched_groups: set[str] = set()
        removed = 0
        for trig in self._triggers:
            if self._matches_class_tree(trig.group, norm):
                touched_groups.add(trig.group)
                removed += 1
            else:
                kept.append(trig)
        self._triggers = kept
        for grp in touched_groups:
            self._save_group(grp)
        return removed

    def add(
        self,
        pattern: str,
        body: str,
        group: str = "always",
        options: set[str] | None = None,
        oneshot: bool = False,
        ephemeral: bool = False,
    ) -> Trigger:
        clean_group = self._register_class(group)
        opts = frozenset(options or ())
        trig = Trigger(
            pattern=pattern,
            body=body.strip(),
            group=clean_group,
            options=opts,
            oneshot=oneshot,
            ephemeral=ephemeral,
            enabled="disable" not in opts,
        )
        self._triggers.append(trig)
        if not ephemeral:
            self._save_group(clean_group)
        return trig

    def remove(self, pattern: str) -> bool:
        for idx, trig in enumerate(self._triggers):
            if trig.pattern == pattern:
                removed = self._triggers.pop(idx)
                if not removed.ephemeral:
                    self._save_group(removed.group)
                return True
        return False

    def _is_active(self, trig: Trigger) -> bool:
        if not trig.enabled:
            return False
        if self.classes is not None and not self.classes.is_enabled(trig.group):
            return False
        return True

    def handle_command(self, line: str, *, interactive: bool = True) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()

        if lower in ("#trigger", "#trig", "#tr"):
            if not self._triggers:
                return True, "[Triggers] None defined."
            rows: list[str] = []
            for t in self._triggers:
                flags: list[str] = []
                if t.ephemeral:
                    flags.append("temp")
                elif t.oneshot:
                    flags.append("oneshot")
                if not self._is_active(t):
                    flags.append("disabled")
                flags.extend(sorted(t.options - {"disable"}))
                suffix = f" ({', '.join(flags)})" if flags else ""
                rows.append(f"  [{t.group}] {{{t.pattern}}} {{{t.body}}}{suffix}")
            return True, "[Triggers]\n" + "\n".join(rows)

        for prefix in ("#trigger ", "#trig ", "#tr "):
            if lower.startswith(prefix):
                tokens = parse_args(stripped[len(prefix) :].strip())
                if len(tokens) < 2:
                    return (
                        True,
                        "[Triggers] Usage: #trigger {pattern} {command} [class] [options]",
                    )
                pattern = tokens[0]
                body = tokens[1]
                group = (
                    tokens[2].strip()
                    if len(tokens) >= 3 and tokens[2].strip()
                    else "always"
                )
                ok, err_or_group = validate_class_path(group)
                if not ok:
                    return True, err_or_group
                opts = _parse_options(tokens[3]) if len(tokens) >= 4 else set()
                is_oneshot = "oneshot" in opts or "temp" in opts
                opts -= {"oneshot", "temp"}
                trig = self.add(
                    pattern,
                    body,
                    group=err_or_group,
                    options=opts,
                    oneshot=is_oneshot,
                    ephemeral=False,
                )
                if not interactive:
                    return True, ""
                tag = " (oneshot)" if is_oneshot else ""
                return (
                    True,
                    f"[Triggers] Added [{trig.group}]{tag}: {{{trig.pattern}}} -> {{{trig.body}}}",
                )
        if lower.startswith("#temp "):
            tokens = parse_args(stripped[6:].strip())
            if len(tokens) < 2:
                return True, "[Triggers] Usage: #temp {pattern} {command} [options]"
            opts = _parse_options(tokens[2]) if len(tokens) >= 3 else set()
            opts -= {"oneshot", "temp"}
            trig = self.add(
                tokens[0],
                tokens[1],
                group="always",
                options=opts,
                oneshot=True,
                ephemeral=True,
            )
            if not interactive:
                return True, ""
            return (
                True,
                f"[Triggers] Added [temp]: {{{trig.pattern}}} -> {{{trig.body}}}",
            )

        if lower.startswith("#oneshot "):
            tokens = parse_args(stripped[9:].strip())
            if len(tokens) < 2:
                return (
                    True,
                    "[Triggers] Usage: #oneshot {pattern} {command} [class] [options]",
                )
            group = (
                tokens[2].strip()
                if len(tokens) >= 3 and tokens[2].strip()
                else "always"
            )
            ok, err_or_group = validate_class_path(group)
            if not ok:
                return True, err_or_group
            opts = _parse_options(tokens[3]) if len(tokens) >= 4 else set()
            opts -= {"oneshot", "temp"}
            trig = self.add(
                tokens[0],
                tokens[1],
                group=err_or_group,
                options=opts,
                oneshot=True,
                ephemeral=False,
            )
            if not interactive:
                return True, ""
            return (
                True,
                f"[Triggers] Added [{trig.group}] (oneshot): {{{trig.pattern}}} -> {{{trig.body}}}",
            )

        for prefix in ("#untrigger ", "#untrig "):
            if lower.startswith(prefix):
                tokens = parse_args(stripped[len(prefix) :].strip())
                target = tokens[0] if tokens else stripped[len(prefix) :].strip()
                if self.remove(target):
                    return True, (f"[Triggers] Removed: {target}" if interactive else "")
                return True, f"[Triggers] '{target}' is not defined."

        return False, ""

    def process_text(self, plain_text: str) -> list[str]:
        """Match complete lines (plus partial prompts for `prompt` triggers)."""
        combined = self._line_buf + plain_text
        parts = combined.split("\n")
        complete_lines = parts[:-1]
        self._line_buf = parts[-1]

        commands: list[str] = []
        for line in complete_lines:
            commands.extend(self._match_line(line, is_prompt=False))
        if self._line_buf:
            commands.extend(self._match_line(self._line_buf, is_prompt=True))
        return commands

    def _match_line(self, line: str, *, is_prompt: bool) -> list[str]:
        commands: list[str] = []
        to_remove: list[Trigger] = []
        for trig in list(self._triggers):
            if not self._is_active(trig):
                continue
            if is_prompt and "prompt" not in trig.options:
                continue
            assert trig.compiled is not None
            match = trig.compiled.search(line)
            if not match:
                continue
            substituted = self._substitute(trig.body, match)
            for seg in _split_top_level(substituted):
                commands.append(seg)

            if trig.oneshot:
                to_remove.append(trig)
            if "notrig" in trig.options:
                break

        touched_groups: set[str] = set()
        for trig in to_remove:
            if trig in self._triggers:
                self._triggers.remove(trig)
                if not trig.ephemeral:
                    touched_groups.add(trig.group)
        for grp in touched_groups:
            self._save_group(grp)
        return commands

    @staticmethod
    def _substitute(body: str, match: re.Match[str]) -> str:
        result = body.replace("%0", match.group(0))
        groups = match.groups()
        for idx in range(len(groups), 0, -1):
            result = result.replace(f"%{idx}", groups[idx - 1] or "")
        return result
