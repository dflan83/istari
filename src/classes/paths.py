from __future__ import annotations

from collections.abc import Callable
import re

from PySide6.QtCore import QObject, QTimer

from src.classes.classes import parse_args, validate_class_path
from src.classes.map_constants import CANONICAL_DIRS, REVERSE_DIRS
from src.classes.variables import VariableManager, format_typed_value

_SPEEDWALK_TOKEN_RE = re.compile(
    r"(\d+)?(ne|nw|se|sw|north|south|east|west|northeast|northwest|southeast|southwest|up|down|[nsewud])",
    re.IGNORECASE,
)


def expand_speedwalk(raw: str) -> list[str]:
    """Expand semicolon-delimited commands and compact speedwalks (e.g. '3n2e;open door')."""
    steps: list[str] = []
    for segment in raw.split(";"):
        part = segment.strip()
        if not part:
            continue
        low = part.lower()
        if low in CANONICAL_DIRS:
            steps.append(CANONICAL_DIRS[low])
            continue

        compact = "".join(part.split())
        pos = 0
        matched_tokens: list[str] = []
        valid_speedwalk = bool(compact)
        while pos < len(compact):
            m = _SPEEDWALK_TOKEN_RE.match(compact, pos)
            if not m:
                valid_speedwalk = False
                break
            count = int(m.group(1)) if m.group(1) else 1
            canon = CANONICAL_DIRS[m.group(2).lower()]
            matched_tokens.extend([canon] * count)
            pos = m.end()

        if valid_speedwalk and matched_tokens:
            steps.extend(matched_tokens)
        else:
            steps.append(part)
    return steps


def zip_steps(steps: list[str]) -> str:
    """Compress consecutive canonical directions into TinTin++ speedwalk notation (e.g. '3n2e')."""
    if not steps:
        return ""
    out: list[str] = []
    i = 0
    n = len(steps)
    while i < n:
        cur = steps[i].strip().lower()
        canon = CANONICAL_DIRS.get(cur)
        if canon is not None and cur == canon:
            run = 1
            while i + run < n and steps[i + run].strip().lower() == canon:
                run += 1
            out.append(f"{run}{canon}" if run > 1 else canon)
            i += run
        else:
            if out and not out[-1].endswith(";"):
                out.append(";")
            out.append(steps[i].strip())
            if i + 1 < n:
                out.append(";")
            i += 1
    return "".join(out)


def reverse_steps(steps: list[str]) -> list[str]:
    """Reverse a step list and invert canonical cardinal directions."""
    rev: list[str] = []
    for step in reversed(steps):
        low = step.strip().lower()
        canon = CANONICAL_DIRS.get(low)
        if canon is not None and canon in REVERSE_DIRS:
            rev.append(REVERSE_DIRS[canon])
        else:
            rev.append(step)
    return rev


class PathManager(QObject):
    """TinTin++-style active path buffer with JSON list variable persistence."""

    def __init__(
        self,
        variables: VariableManager | None = None,
        send_command: Callable[[str], None] | None = None,
        resolve_direction: Callable[[str], str | None] | None = None,
        on_recording_changed: Callable[[bool], None] | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.variables = variables
        self.send_command: Callable[[str], None] = send_command or (lambda _cmd: None)
        self.resolve_direction: Callable[[str], str | None] | None = resolve_direction
        self.steps: list[str] = []
        self.recording: bool = False
        self.cursor: int = 0
        self._run_queue: list[str] = []
        self._run_delay_ms: int = 10
        self._run_timer = QTimer(self)
        self._run_timer.setSingleShot(True)
        self._run_timer.timeout.connect(self._on_run_tick)

    @property
    def is_running(self) -> bool:
        return bool(self._run_queue) or self._run_timer.isActive()

    def stop_run(self) -> bool:
        was_running = self.is_running
        self._run_timer.stop()
        self._run_queue.clear()
        return was_running

    def record_outgoing_command(self, cmd: str) -> None:
        """Capture movement commands sent to the MUD while recording is active."""
        if not self.recording:
            return
        clean = cmd.strip()
        if not clean:
            return
        canon = (
            self.resolve_direction(clean)
            if self.resolve_direction is not None
            else CANONICAL_DIRS.get(clean.lower())
        )
        if canon is not None:
            self.steps.append(canon)
            self.cursor = len(self.steps)

    def _on_run_tick(self) -> None:
        if not self._run_queue:
            return
        cmd = self._run_queue.pop(0)
        self.cursor = min(len(self.steps), self.cursor + 1)
        self.send_command(cmd)
        if self._run_queue:
            self._run_timer.start(self._run_delay_ms)

    def _format_show(self) -> str:
        if not self.steps:
            state = " (recording)" if self.recording else ""
            return f"[Path] Empty{state}."
        rendered: list[str] = []
        for idx, step in enumerate(self.steps):
            if idx == self.cursor:
                rendered.append(f"[{step}]")
            else:
                rendered.append(step)
        tail = " [END]" if self.cursor >= len(self.steps) else ""
        rec_tag = " (recording)" if self.recording else ""
        return (
            f"[Path] ({len(self.steps)} step(s), pos {self.cursor}{rec_tag}): "
            + " ".join(rendered)
            + tail
        )

    def handle_command(
        self, line: str, *, interactive: bool = True
    ) -> tuple[bool, str, list[str]]:
        """Handle #path subcommands. Return (handled, feedback, immediate_server_cmds)."""
        stripped = line.strip()
        lower = stripped.lower()
        if lower != "#path" and not lower.startswith("#path "):
            return False, "", []

        rest = stripped[5:].strip()
        if not rest:
            return True, self._format_show(), []

        tokens = parse_args(rest)
        sub = tokens[0].lower()

        if sub in ("create", "new"):
            self.stop_run()
            self.steps.clear()
            self.cursor = 0
            self.recording = True
            if self.on_recording_changed is not None:
                self.on_recording_changed(True)
            return (
                True,
                (
                    "[Path] Recording started. Walk your route, then use #path stop."
                    if interactive
                    else ""
                ),
                [],
            )

        if sub == "stop":
            was_rec = self.recording
            self.recording = False
            if self.on_recording_changed is not None:
                self.on_recording_changed(False)
            if not interactive:
                return True, "", []
            if was_rec:
                return True, f"[Path] Recording stopped ({len(self.steps)} step(s)).", []
            return True, "[Path] Not currently recording.", []
        if sub == "show":
            return True, self._format_show(), []

        if sub == "clear":
            self.stop_run()
            self.steps.clear()
            self.cursor = 0
            self.recording = False
            if self.on_recording_changed is not None:
                self.on_recording_changed(False)
            return True, ("[Path] Cleared." if interactive else ""), []

        if sub == "insert":
            if len(tokens) < 2 or not tokens[1].strip():
                return True, "[Path] Usage: #path insert {command}", []
            cmd = tokens[1].strip()
            self.steps.append(cmd)
            if self.recording:
                self.cursor = len(self.steps)
            return (
                True,
                (
                    f"[Path] Inserted '{cmd}' ({len(self.steps)} step(s))."
                    if interactive
                    else ""
                ),
                [],
            )

        if sub == "delete":
            if not self.steps:
                return True, "[Path] Path is already empty.", []
            removed = self.steps.pop()
            self.cursor = min(self.cursor, len(self.steps))
            return (
                True,
                (
                    f"[Path] Removed '{removed}' ({len(self.steps)} step(s))."
                    if interactive
                    else ""
                ),
                [],
            )

        if sub == "zip":
            if not self.steps:
                return True, "[Path] Path is empty.", []
            compressed = zip_steps(self.steps)
            self.steps = [compressed] if compressed else []
            self.cursor = 0
            return True, (f"[Path] Zipped: {compressed}" if interactive else ""), []

        if sub == "unzip":
            if not self.steps:
                return True, "[Path] Path is empty.", []
            expanded: list[str] = []
            for item in self.steps:
                expanded.extend(expand_speedwalk(item))
            self.steps = expanded
            self.cursor = 0
            return (
                True,
                (f"[Path] Unzipped into {len(self.steps)} step(s)." if interactive else ""),
                [],
            )

        if sub == "save":
            if self.variables is None:
                return True, "[Path] VariableManager unavailable.", []
            if len(tokens) < 3:
                return (
                    True,
                    "[Path] Usage: #path save {forward|backward} {var_name} [class]",
                    [],
                )
            direction = tokens[1].strip().lower()
            if direction not in ("forward", "backward", "fwd", "back", "rev", "reverse"):
                return True, "[Path] Direction must be 'forward' or 'backward'.", []
            if not self.steps:
                return True, "[Path] Cannot save an empty path.", []

            var_name = tokens[2].lstrip("@").strip()
            if not var_name:
                return True, "[Path] Variable name cannot be empty.", []

            group = tokens[3] if len(tokens) >= 4 else "always"
            ok, err_or_group = validate_class_path(group)
            if not ok:
                return True, err_or_group

            to_save = (
                list(self.steps)
                if direction in ("forward", "fwd")
                else reverse_steps(self.steps)
            )
            var = self.variables.set_var(var_name, to_save, group=err_or_group)
            if not interactive:
                return True, "", []
            group_tag = f"[{var.group}] " if var.group != "always" else ""
            return (
                True,
                f"[Path] Saved {len(to_save)} step(s) to {group_tag}@{var.name} = {format_typed_value(var.value)}",
                [],
            )

        if sub == "load":
            if len(tokens) < 2:
                return True, "[Path] Usage: #path load {var_name | steps}", []
            raw_arg = tokens[1].strip()
            loaded_steps: list[str] | None = None

            if self.variables is not None:
                var_key = raw_arg.lstrip("@").strip()
                var = self.variables.resolve(var_key)
                if var is not None:
                    if isinstance(var.value, list):
                        loaded_steps = [
                            str(x).strip() for x in var.value if str(x).strip()
                        ]
                    elif isinstance(var.value, str):
                        loaded_steps = expand_speedwalk(var.value)

            if loaded_steps is None:
                loaded_steps = expand_speedwalk(raw_arg)

            if not loaded_steps:
                return True, f"[Path] No valid steps found in '{raw_arg}'.", []

            self.stop_run()
            self.recording = False
            self.steps = loaded_steps
            self.cursor = 0
            return (
                True,
                (f"[Path] Loaded {len(self.steps)} step(s)." if interactive else ""),
                [],
            )

        if sub == "walk":
            if len(tokens) < 2:
                return True, "[Path] Usage: #path walk {forward|backward}", []
            if not self.steps:
                return True, "[Path] Path is empty.", []
            direction = tokens[1].strip().lower()
            if direction in ("forward", "fwd"):
                if self.cursor >= len(self.steps):
                    return True, "[Path] Already at end of path.", []
                cmd = self.steps[self.cursor]
                self.cursor += 1
                return True, "", [cmd]
            if direction in ("backward", "back", "rev", "reverse"):
                if self.cursor <= 0:
                    return True, "[Path] Already at start of path.", []
                self.cursor -= 1
                raw_step = self.steps[self.cursor]
                rev = reverse_steps([raw_step])
                return True, "", rev
            return True, "[Path] Direction must be 'forward' or 'backward'.", []

        if sub == "run":
            if not self.steps:
                return True, "[Path] Path is empty.", []
            if self.cursor >= len(self.steps):
                self.cursor = 0
            remaining = self.steps[self.cursor :]
            if not remaining:
                return True, "[Path] No steps remaining.", []

            self.stop_run()
            self.recording = False

            delay_sec = 0.01
            if len(tokens) >= 2:
                try:
                    delay_sec = float(tokens[1])
                except ValueError:
                    return (
                        True,
                        "[Path] Delay must be a number in seconds (e.g., #path run 0.2).",
                        [],
                    )
                if delay_sec < 0.01:
                    delay_sec = 0.01

            self._run_delay_ms = max(10, int(delay_sec * 1000))
            self._run_queue = list(remaining)
            self._on_run_tick()
            return (
                True,
                (
                    f"[Path] Running {len(remaining)} step(s) ({delay_sec:g}s delay)."
                    if interactive
                    else ""
                ),
                [],
            )

        return True, f"[Path] Unknown subcommand '{sub}'. See #help path.", []
