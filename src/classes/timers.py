from dataclasses import dataclass
from pathlib import Path
import time

from src.classes.classes import (
    ClassManager,
    normalize_class_path,
    parse_args,
    validate_class_path,
)
from src.classes.cleanup import Cleanup

MAX_TIMERS = 200
MIN_TIMER_INTERVAL = 0.1


def _parse_oneshot(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on", "oneshot"}


@dataclass
class TimerEntry:
    name: str
    body: str
    interval: float
    group: str = "always"
    oneshot: bool = False
    enabled: bool = True
    remaining: float = 0.0
    next_fire: float = 0.0

    def __post_init__(self):
        self.interval = max(MIN_TIMER_INTERVAL, float(self.interval))
        if self.remaining <= 0.0:
            self.remaining = self.interval
        if self.next_fire <= 0.0:
            self.next_fire = time.monotonic() + self.remaining


class TimerManager:
    def __init__(
        self,
        timers_dir: Path | None = None,
        classes: ClassManager | None = None,
    ):
        self._timers: dict[str, TimerEntry] = {}
        self.timers_dir = Path(timers_dir) if timers_dir is not None else None
        self.classes = classes
        self.cleanup = Cleanup(self.timers_dir)
        self.global_enabled: bool = True
        if self.timers_dir is not None:
            self.load_all()

    def _class_file(self, group: str) -> Path:
        assert self.timers_dir is not None
        norm = normalize_class_path(group)
        return self.timers_dir.joinpath(*norm.split("/"), "timers.istar")

    def _register_class(self, group: str) -> str:
        norm = normalize_class_path(group)
        if self.classes is not None:
            self.classes.ensure_exists(norm)
        return norm

    def load_all(self):
        if self.timers_dir is None:
            return
        always_dir = self.timers_dir / "always"
        always_dir.mkdir(parents=True, exist_ok=True)
        self._register_class("always")

        now = time.monotonic()
        for path in sorted(self.timers_dir.rglob("timers.istar")):
            rel_parts = path.parent.relative_to(self.timers_dir).parts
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
                if line.lower().startswith("#timer "):
                    line = line[7:].strip()
                tokens = parse_args(line)
                if len(tokens) < 3:
                    continue
                name = tokens[0].strip().lower()
                body = tokens[1].strip()
                try:
                    interval = float(tokens[2])
                except ValueError:
                    continue
                if interval < MIN_TIMER_INTERVAL or len(self._timers) >= MAX_TIMERS:
                    continue
                group = (
                    self._register_class(tokens[3])
                    if len(tokens) >= 4 and tokens[3].strip()
                    else active_group
                )
                oneshot = _parse_oneshot(tokens[4]) if len(tokens) >= 5 else False
                self._timers[name] = TimerEntry(
                    name=name,
                    body=body,
                    interval=interval,
                    group=group,
                    oneshot=oneshot,
                    enabled=True,
                    remaining=interval,
                    next_fire=now + interval,
                )
        self.cleanup.prune_empty_folders()

    def _save_group(self, group: str):
        if self.timers_dir is None:
            return
        norm = normalize_class_path(group)
        target = self._class_file(norm)
        target.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []
        for t in sorted(self._timers.values(), key=lambda item: item.name):
            if t.group != norm or t.oneshot:
                continue
            lines.append(
                f"#timer {{{t.name}}} {{{t.body}}} {{{t.interval:g}}} {{{t.group}}}"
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
        for t in self._timers.values():
            if self._matches_class_tree(t.group, norm):
                touched_groups.add(t.group)
                t.group = "always"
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
            for key, t in self._timers.items()
            if self._matches_class_tree(t.group, norm)
        ]
        touched_groups = {self._timers[k].group for k in keys}
        for key in keys:
            del self._timers[key]
        for grp in touched_groups:
            self._save_group(grp)
        return len(keys)

    def _is_timer_active(self, timer: TimerEntry) -> bool:
        if not self.global_enabled or not timer.enabled:
            return False
        if self.classes is not None and not self.classes.is_enabled(timer.group):
            return False
        return True

    def add(
        self,
        name: str,
        body: str,
        interval: float,
        group: str = "always",
        oneshot: bool = False,
    ) -> TimerEntry:
        key = name.strip().lower()
        clean_group = self._register_class(group)
        previous = self._timers.get(key)
        now = time.monotonic()
        entry = TimerEntry(
            name=key,
            body=body.strip(),
            interval=interval,
            group=clean_group,
            oneshot=oneshot,
            enabled=True,
            remaining=interval,
            next_fire=now + interval,
        )
        self._timers[key] = entry
        if previous and previous.group != clean_group:
            self._save_group(previous.group)
        if not oneshot:
            self._save_group(clean_group)
        return entry

    def remove(self, name: str) -> bool:
        removed = self._timers.pop(name.strip().lower(), None)
        if removed is None:
            return False
        if not removed.oneshot:
            self._save_group(removed.group)
        return True

    def tick(self, now: float | None = None) -> list[str]:
        """Advance all timers and return command bodies for any that fired."""
        cur = time.monotonic() if now is None else now
        fired_bodies: list[str] = []
        to_remove: list[str] = []

        for key, timer in list(self._timers.items()):
            if not self._is_timer_active(timer):
                timer.next_fire = cur + max(MIN_TIMER_INTERVAL, timer.remaining)
                continue

            if cur >= timer.next_fire:
                fired_bodies.append(timer.body)
                if timer.oneshot:
                    to_remove.append(key)
                else:
                    # Reschedule cleanly without burst-flooding after system sleep
                    next_due = timer.next_fire + timer.interval
                    if next_due <= cur:
                        next_due = cur + timer.interval
                    timer.next_fire = next_due
                    timer.remaining = max(0.0, timer.next_fire - cur)
            else:
                timer.remaining = max(0.0, timer.next_fire - cur)

        for key in to_remove:
            self._timers.pop(key, None)

        return fired_bodies

    def handle_command(self, line: str, *, interactive: bool = True) -> tuple[bool, str]:
        stripped = line.strip()
        lower = stripped.lower()

        if lower == "#tickoff":
            self.global_enabled = False
            return True, ("[Timers] All timers paused." if interactive else "")

        if lower == "#tickon":
            now = time.monotonic()
            for t in self._timers.values():
                t.next_fire = now + max(MIN_TIMER_INTERVAL, t.remaining)
            self.global_enabled = True
            return True, ("[Timers] All timers resumed." if interactive else "")

        if lower == "#timer":
            if not self._timers:
                return True, "[Timers] None defined."
            now = time.monotonic()
            rows: list[str] = []
            for t in sorted(self._timers.values(), key=lambda item: (item.group, item.name)):
                active = self._is_timer_active(t)
                rem = max(0.0, t.next_fire - now) if active else t.remaining
                flags: list[str] = []
                if t.oneshot:
                    flags.append("oneshot")
                if not active:
                    flags.append("paused")
                suffix = f" ({', '.join(flags)})" if flags else ""
                rows.append(
                    f"  [{t.group}] {{{t.name}}} every {t.interval:g}s (next: {rem:.1f}s) -> {{{t.body}}}{suffix}"
                )
            header = "[Timers]" if self.global_enabled else "[Timers] (global: paused)"
            return True, header + "\n" + "\n".join(rows)

        if lower.startswith("#timer "):
            tokens = parse_args(stripped[7:].strip())
            if not tokens:
                return True, "[Timers] Usage: #timer {name} {command} {seconds} [class] [oneshot]"

            key = tokens[0].strip().lower()
            if len(tokens) == 1:
                t = self._timers.get(key)
                if not t:
                    return True, f"[Timers] '{tokens[0]}' is not defined."
                oneshot_tag = " {oneshot}" if t.oneshot else ""
                return (
                    True,
                    f"[Timers] {{{t.name}}} {{{t.body}}} {{{t.interval:g}}} {{{t.group}}}{oneshot_tag}",
                )

            if len(tokens) == 2 and tokens[1].strip().lower() in ("pause", "stop", "off", "resume", "start", "on", "reset"):
                action = tokens[1].strip().lower()
                t = self._timers.get(key)
                if not t:
                    return True, f"[Timers] '{tokens[0]}' is not defined."
                now = time.monotonic()
                if action in ("pause", "stop", "off"):
                    if t.enabled:
                        t.remaining = max(MIN_TIMER_INTERVAL, t.next_fire - now)
                        t.enabled = False
                    return True, (f"[Timers] Paused: {t.name}" if interactive else "")
                if action in ("resume", "start", "on"):
                    t.enabled = True
                    t.next_fire = now + max(MIN_TIMER_INTERVAL, t.remaining)
                    return True, (f"[Timers] Resumed: {t.name}" if interactive else "")
                t.remaining = t.interval
                t.next_fire = now + t.interval
                return True, (f"[Timers] Reset: {t.name} ({t.interval:g}s)" if interactive else "")

            if len(tokens) < 3:
                return True, "[Timers] Usage: #timer {name} {command} {seconds} [class] [oneshot]"

            if key not in self._timers and len(self._timers) >= MAX_TIMERS:
                return True, f"[Timers] Max active timers reached ({MAX_TIMERS})."

            raw_a = tokens[1].strip()
            raw_b = tokens[2].strip()
            try:
                interval = float(raw_b)
                body = tokens[1]
            except ValueError:
                try:
                    interval = float(raw_a)
                    body = tokens[2]
                except ValueError:
                    return True, "[Timers] Interval must be a number of seconds."

            if interval < MIN_TIMER_INTERVAL:
                return True, f"[Timers] Minimum timer interval is {MIN_TIMER_INTERVAL}s."

            group = "always"
            oneshot = False
            for extra in tokens[3:5]:
                cleaned = extra.strip()
                if not cleaned:
                    continue
                if _parse_oneshot(cleaned):
                    oneshot = True
                else:
                    group = cleaned

            ok, err_or_group = validate_class_path(group)
            if not ok:
                return True, err_or_group
            entry = self.add(key, body, interval, group=err_or_group, oneshot=oneshot)
            if not interactive:
                return True, ""
            oneshot_tag = " [oneshot]" if entry.oneshot else ""
            return (
                True,
                f"[Timers] Added [{entry.group}]: {{{entry.name}}} ({entry.interval:g}s) -> {{{entry.body}}}{oneshot_tag}",
            )

        if lower.startswith("#untimer "):
            tokens = parse_args(stripped[9:].strip())
            target = tokens[0] if tokens else stripped[9:].strip()
            if self.remove(target):
                return True, (f"[Timers] Removed: {target}" if interactive else "")
            return True, f"[Timers] '{target}' is not defined."

        return False, ""

