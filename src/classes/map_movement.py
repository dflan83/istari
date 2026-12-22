from __future__ import annotations
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from src.classes.map_constants import (
    CANONICAL_DIRS,
    MOVE_FAIL_PHRASES,
    REVERSE_DIRS,
    STEP_DELTAS,
)
from src.classes.pathfinding import Pathfinder

if TYPE_CHECKING:
    from src.classes.automap import AutoMapPanel
    from src.classes.mapdb import MapDB


@dataclass(slots=True)
class PendingMove:
    direction: str
    from_room_id: int
    to_room_id: int | None
    is_manual: bool = True
    created_room_id: int | None = None
    created_exits: list[tuple[int, str, int | None, bool]] = field(
        default_factory=list
    )


class MoveController:
    """CMUD-style client-driven movement, rollback, and speedwalk controller."""

    def __init__(self, panel: AutoMapPanel):
        self.panel = panel
        self.queue: deque[PendingMove] = deque()
        self.walk_path_ids: set[int] = set()
        self.walk_steps: deque[tuple[str, int]] = deque()
        self.walk_verify_rooms: bool = False
        self.walk_label: str = "Walk"
        self.fastwalk_target_id: int | None = None
        self._suppress_queue: bool = False
        self._executing_walk_step: bool = False

        self._walk_timer = QTimer(panel)
        self._walk_timer.setSingleShot(True)
        self._walk_timer.timeout.connect(self._dispatch_next_walk_step)

    @property
    def is_speedwalking(self) -> bool:
        return (
            bool(self.walk_steps)
            or self._walk_timer.isActive()
            or self.fastwalk_target_id is not None
        )

    def reset(self, clear_highlight: bool = True) -> bool:
        was_active = self.is_speedwalking
        self._walk_timer.stop()
        self.panel._fastwalk_timer.stop()
        self.queue.clear()
        self.walk_steps.clear()
        self.walk_verify_rooms = False
        self.fastwalk_target_id = None
        if clear_highlight and self.walk_path_ids:
            self.walk_path_ids.clear()
            self.panel.schedule_render(center_on_active=False, force_rebuild=False)
        return was_active

    def finish_fastwalk(self) -> None:
        self.fastwalk_target_id = None
        if self.walk_path_ids:
            self.walk_path_ids.clear()
            self.panel.schedule_render(center_on_active=False, force_rebuild=False)

    def resolve_direction(self, cmd: str) -> str | None:
        low = cmd.strip().lower()
        canon = CANONICAL_DIRS.get(low)
        if canon is not None:
            return canon
        db = self.panel.map_db
        cur_id = self.panel.active_room_id
        if db is not None and cur_id is not None:
            for ex in db.get_exits_for_rooms([cur_id]):
                if ex["ExitCommand"] and str(ex["ExitCommand"]).strip().lower() == low:
                    return str(ex["Dir"]).strip().lower()
        return None

    def _set_active_room(
        self,
        room_id: int,
        center: bool = True,
        render: bool = True,
        force_rebuild: bool = False,
    ) -> None:
        db = self.panel.map_db
        self.panel.active_room_id = room_id
        if db is not None:
            room = db.get_room(room_id)
            if room is not None:
                self.panel.active_zone_id = int(room["ZoneID"])
        self.panel.sync_location_scripts()
        if render:
            self.panel.schedule_render(
                center_on_active=center, force_rebuild=force_rebuild
            )

    def on_command_sent(self, cmd: str) -> None:
        if self._suppress_queue:
            return
        direction = self.resolve_direction(cmd)
        if direction is None:
            return

        self.panel.cancel_pending_find()

        db = self.panel.map_db
        from_id = self.panel.active_room_id
        if db is None or from_id is None:
            return

        is_manual = not self._executing_walk_step
        if is_manual and self.is_speedwalking:
            self.reset(clear_highlight=True)

        create_mode = self.panel.btn_mode.isChecked()
        target_id = db.get_linked_exit_target(from_id, direction)

        while len(self.queue) >= 12:
            self.queue.popleft()

        # 1. Known linked exit (Follow Mode OR Create Mode): step immediately
        if target_id is not None:
            self._set_active_room(target_id, center=True, render=True)
            self.queue.append(
                PendingMove(
                    direction=direction,
                    from_room_id=from_id,
                    to_room_id=target_id,
                    is_manual=is_manual,
                )
            )
            return

        # 2. Unlinked / unknown exit in Follow Mode: hold marker (no guessing)
        if not create_mode or not is_manual:
            self.queue.append(
                PendingMove(
                    direction=direction,
                    from_room_id=from_id,
                    to_room_id=None,
                    is_manual=is_manual,
                )
            )
            return

        # 3. Unlinked / new direction in Create Mode: create/link immediately
        prev_room = db.get_room(from_id)
        if prev_room is None or direction not in STEP_DELTAS:
            self.queue.append(
                PendingMove(
                    direction=direction,
                    from_room_id=from_id,
                    to_room_id=None,
                    is_manual=True,
                )
            )
            return

        dx, dy, dz = STEP_DELTAS[direction]
        tx = int(prev_room["X"]) + dx
        ty = int(prev_room["Y"]) + dy
        tz = int(prev_room["Z"]) + dz
        zone_id = (
            self.panel.active_zone_id
            if self.panel.active_zone_id is not None
            else int(prev_room["ZoneID"])
        )

        existing_at_coords = [
            r
            for r in db.get_rooms_on_level(
                tz, zone_id=zone_id, bounds=(tx, tx, ty, ty)
            )
            if int(r["X"]) == tx and int(r["Y"]) == ty
        ]

        created_room_id: int | None = None
        created_exits: list[tuple[int, str, int | None, bool]] = []

        if existing_at_coords:
            dest_id = int(existing_at_coords[0]["ObjID"])
        else:
            dest_id = db.add_room(zone_id, "New Room", x=tx, y=ty, z=tz)
            created_room_id = dest_id

        old_fwd = db.get_exit_by_dir(from_id, direction)
        created_exits.append(
            (
                from_id,
                direction,
                int(old_fwd["ToID"]) if (old_fwd and old_fwd["ToID"] is not None) else None,
                old_fwd is not None,
            )
        )
        db.upsert_exit(from_id, direction, exit_type="walk", to_id=dest_id)

        if direction in REVERSE_DIRS:
            rev_dir = REVERSE_DIRS[direction]
            old_rev = db.get_exit_by_dir(dest_id, rev_dir)
            if old_rev is None or old_rev["ToID"] is None:
                created_exits.append(
                    (
                        dest_id,
                        rev_dir,
                        None,
                        old_rev is not None,
                    )
                )
                db.upsert_exit(dest_id, rev_dir, exit_type="walk", to_id=from_id)

        if (
            created_room_id is not None
            and self.panel._rendered_zone_id == zone_id
            and self.panel._rendered_z == tz
            and self.panel.canvas.add_room_incremental(
                created_room_id,
                tx,
                ty,
                "New Room",
                str(prev_room["ZoneName"] or ""),
                from_room_id=from_id,
                center_on_active=True,
            )
        ):
            self._set_active_room(dest_id, center=True, render=False)
            self.panel.lbl_coords.setText(f"X: {tx}  Y: {ty}  Z: {tz}")
            self.panel.lbl_location.setText(
                f"Zone: {prev_room['ZoneName']} | Room: New Room"
            )
        else:
            self._set_active_room(dest_id, center=True, render=True, force_rebuild=True)

        self.queue.append(
            PendingMove(
                direction=direction,
                from_room_id=from_id,
                to_room_id=dest_id,
                is_manual=True,
                created_room_id=created_room_id,
                created_exits=created_exits,
            )
        )

    def _undo_pending_move(self, move: PendingMove) -> None:
        db = self.panel.map_db
        if db is not None:
            for ex_from, ex_dir, prev_to_id, existed_before in reversed(
                move.created_exits
            ):
                if existed_before:
                    db.upsert_exit(
                        ex_from,
                        ex_dir,
                        exit_type="walk",
                        to_id=prev_to_id,
                        allow_clear_target=True,
                    )
                else:
                    db.delete_exit_dir(ex_from, ex_dir)

            if move.created_room_id is not None:
                db.delete_room(move.created_room_id)

        self._set_active_room(
            move.from_room_id,
            center=True,
            render=True,
            force_rebuild=move.created_room_id is not None or bool(move.created_exits),
        )

    def confirm_ok(self) -> None:
        """CMUD #OK: confirm oldest pending move."""
        if self.queue:
            self.queue.popleft()

    def rollback_nodir(self, reason: str = "movement blocked") -> None:
        """CMUD #NODIR: direction blocked—undo optimistic move/room and stop walking."""
        if self.queue:
            move = self.queue.pop()
            self.queue.clear()
            self._undo_pending_move(move)

        if self.is_speedwalking:
            label = self.walk_label
            self.reset(clear_highlight=True)
            self.panel.on_echo(f"[{label}] Stopped: {reason}.")

    def rollback_nomap(self, reason: str = "move ignored") -> None:
        """CMUD #NOMAP: temporary block (exhaustion/combat)—revert position and stop walking."""
        if self.queue:
            move = self.queue.pop()
            self.queue.clear()
            self._undo_pending_move(move)

        if self.is_speedwalking:
            label = self.walk_label
            self.reset(clear_highlight=True)
            self.panel.on_echo(f"[{label}] Stopped: {reason}.")

    def handle_output_line(self, plain_text: str) -> None:
        if not self.queue and not self.is_speedwalking:
            return
        for raw_line in plain_text.splitlines():
            line = raw_line.strip().lower()
            if not line:
                continue
            if any(line.startswith(phrase) for phrase in MOVE_FAIL_PHRASES):
                self.rollback_nodir("movement blocked")
                return

    @staticmethod
    def _room_name_matches(db: MapDB, room_id: int, short_desc: str) -> bool:
        room = db.get_room(room_id)
        if room is None:
            return False
        target = short_desc.strip().lower()
        if str(room["RoomName"]).strip().lower() == target:
            return True
        return any(
            alt.strip().lower() == target for alt in db.get_room_names(room_id)
        )

    def reconcile_room(
        self, short_desc: str, exits: dict[str, str] | None = None
    ) -> int | None:
        """CMUD-style passive MXP handler: populates newly created rooms without overriding user pathing."""
        db = self.panel.map_db
        if db is None:
            return None

        short_desc = short_desc.strip()
        if not short_desc:
            return None

        if self.fastwalk_target_id is not None:
            if self._room_name_matches(db, self.fastwalk_target_id, short_desc):
                self.panel._fastwalk_timer.start(400)
            return self.panel.active_room_id

        # 1. If a newly created room is waiting in the queue, stamp its real name & exits
        for idx, move in enumerate(self.queue):
            if move.created_room_id is not None:
                for _ in range(idx + 1):
                    self.queue.popleft()
                db.set_room_name(move.created_room_id, short_desc)
                self.panel.auto_fill_room_color(move.created_room_id, short_desc)
                updated = db.get_room(move.created_room_id)
                if updated is not None:
                    self.panel.canvas.update_room_visual(
                        move.created_room_id,
                        short_desc,
                        str(updated["ZoneName"] or ""),
                        fill_color=str(updated["RoomGraphic"] or ""),
                        border_color=str(updated["RoomGraphicBorder"] or ""),
                    )
                self._set_active_room(move.created_room_id, center=True, render=False)
                if updated is not None and not self.panel.mover.is_speedwalking:
                    loc_text = f"Zone: {updated['ZoneName'] or '—'} | Room: {short_desc}"
                    self.panel.lbl_location.setText(loc_text)
                    self.panel.lbl_location.setToolTip(
                        f"{loc_text} (#{move.created_room_id})"
                    )
                if exits:
                    walk_dirs = [
                        CANONICAL_DIRS[d.strip().lower()]
                        for d, et in exits.items()
                        if (et or "walk").lower() == "walk"
                        and d.strip().lower() in CANONICAL_DIRS
                    ]
                    self.panel._last_exits = {d: "walk" for d in walk_dirs}
                    existing_dirs = {
                        str(e["Dir"]).strip().lower()
                        for e in db.get_exits_for_rooms([move.created_room_id])
                    }
                    new_dirs = [d for d in walk_dirs if d not in existing_dirs]
                    for canon in new_dirs:
                        db.upsert_exit(
                            move.created_room_id, canon, exit_type="walk"
                        )
                    if not self.panel.canvas.add_room_exits_incremental(
                        move.created_room_id, new_dirs
                    ):
                        self.panel.schedule_render(
                            center_on_active=True, force_rebuild=True
                        )
                elif move.created_room_id not in self.panel.canvas._room_items:
                    self.panel.schedule_render(
                        center_on_active=True, force_rebuild=True
                    )
                return move.created_room_id

        # 2. Consume oldest pending move cleanly without jumping or aborting on late/day-night MXP
        if self.queue:
            self.queue.popleft()
        if exits and self.panel.btn_mode.isChecked() and not self.is_speedwalking:
            self.panel.record_exits(exits)
        return self.panel.active_room_id

    def _dispatch_next_walk_step(self) -> None:
        if not self.walk_steps:
            self.walk_verify_rooms = False
            if self.walk_path_ids:
                self.walk_path_ids.clear()
                self.panel.schedule_render(center_on_active=False, force_rebuild=False)
            return

        move_cmd, _expected_id = self.walk_steps.popleft()
        self._executing_walk_step = True
        try:
            self.panel.send_command(move_cmd)
        finally:
            self._executing_walk_step = False

        if self.walk_steps:
            delay_ms = 120 if self.walk_label == "SlowWalk" else 50
            self._walk_timer.start(delay_ms)
        else:
            QTimer.singleShot(350, self._finish_paced_walk)

    def _finish_paced_walk(self) -> None:
        if not self.walk_steps and not self._walk_timer.isActive():
            self.walk_verify_rooms = False
            if self.walk_path_ids:
                self.walk_path_ids.clear()
                self.panel.schedule_render(center_on_active=False, force_rebuild=False)

    def walk_to(
        self, target: str, safe: bool = False, slow: bool = False
    ) -> tuple[bool, str]:
        db = self.panel.map_db
        if db is None or self.panel.active_room_id is None:
            return False, "No active map or current room."

        pf = Pathfinder(db)
        target_id, err = pf.resolve_target(
            target, active_zone_id=self.panel.active_zone_id
        )
        if target_id is None:
            return False, err

        start_id = self.panel.active_room_id
        result = pf.find_path(start_id, target_id, walk_only=True)
        if not result.ok or result.directions is None:
            return False, result.message

        self.panel.cancel_pending_find()
        self.reset(clear_highlight=False)

        if not result.directions:
            return True, f"[Walk] {result.message}"

        # Raw CMUD #WALK: blast all commands immediately, snap marker to destination
        if not safe and not slow:
            self.walk_label = "Walk"
            self.walk_path_ids = set(result.room_ids or [])
            self.fastwalk_target_id = target_id
            self.panel._fastwalk_timer.start(
                max(1500, len(result.directions) * 250)
            )
            self._set_active_room(
                target_id, center=True, render=True, force_rebuild=False
            )

            self._suppress_queue = True
            try:
                for move_cmd in result.directions:
                    self.panel.send_command(move_cmd)
            finally:
                self._suppress_queue = False

            return True, f"[Walk] {result.message}"

        self.walk_label = "SlowWalk" if slow else "SafeWalk"
        self.walk_verify_rooms = True
        room_ids = result.room_ids or []
        self.walk_path_ids = set(room_ids)

        for idx, move_cmd in enumerate(result.directions):
            next_id = room_ids[idx + 1] if idx + 1 < len(room_ids) else target_id
            self.walk_steps.append((move_cmd, next_id))

        self.panel.schedule_render(center_on_active=True, force_rebuild=False)
        self._dispatch_next_walk_step()
        return True, f"[{self.walk_label}] {result.message}"

