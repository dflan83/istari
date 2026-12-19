from collections import deque
from collections.abc import Callable
from pathlib import Path
from PySide6.QtGui import QBrush, QColor
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenuBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.classes.map_canvas import MapCanvas
from src.classes.map_commands import MapCommandHandler
from src.classes.map_constants import (
    CANONICAL_DIRS,
    MAP_EXTENSION,
    MAP_FILE_FILTER,
    MOVE_FAIL_PHRASES,
    REVERSE_DIRS,
    STEP_DELTAS,
)
from src.classes.map_widgets import MapOptionsDialog, ModeToggle, RoomEditPane
from src.classes.mapdb import MapDB
from src.classes.pathfinding import Pathfinder


class AutoMapPanel(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
        send_command: Callable[[str], None] | None = None,
        map_db: MapDB | None = None,
        on_echo: Callable[[str], None] | None = None,
    ):
        super().__init__(parent)
        self.send_command: Callable[[str], None] = send_command or (lambda _cmd: None)
        self.on_echo: Callable[[str], None] = on_echo or (lambda _msg: None)
        self.map_db: MapDB | None = map_db
        self.default_dir: Path | None = None
        self.default_map_name: str = "map"
        self.find_command: str = "#FIND"
        self._pending_zone: str | None = None
        self._allow_initial_exits: bool = False
        self._last_exits: dict[str, str] = {}
        self._move_queue: deque[str] = deque()
        self.active_room_id: int | None = None
        self.active_zone_id: int | None = None
        self._suppress_queue: bool = False
        self._walk_path_ids: set[int] = set()
        self._remaining_walk_steps: int = 0
        self._slowwalk_steps: deque[tuple[str, int]] = deque()
        self._slowwalk_expected_room: int | None = None
        self._in_flight_target: int | None = None
        self._render_pending: bool = False
        self._render_center: bool = True
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(16)
        self._render_timer.timeout.connect(self._flush_render)
        self.commands = MapCommandHandler(self)



        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.menu_bar = QMenuBar(self)
        file_menu = self.menu_bar.addMenu("&File")
        self.act_new = file_menu.addAction("&New Map...")
        self.act_new.triggered.connect(self.new_map)
        self.act_open = file_menu.addAction("&Open Map...")
        self.act_open.triggered.connect(self.open_map)
        self.act_save = file_menu.addAction("&Save")
        self.act_save.triggered.connect(self.save_map)

        new_menu = self.menu_bar.addMenu("&New")
        self.act_new_zone = new_menu.addAction("&Zone...")
        self.act_new_zone.triggered.connect(self.new_zone)

        self.options_menu = self.menu_bar.addMenu("&Options")
        self.act_options = self.options_menu.addAction("&Options...")
        self.act_options.triggered.connect(self.open_options)

        layout.addWidget(self.menu_bar)
        self.tool_bar = QWidget(self)
        self.tool_bar.setObjectName("mapToolBar")
        tool_layout = QHBoxLayout(self.tool_bar)
        tool_layout.setContentsMargins(6, 4, 6, 4)
        tool_layout.setSpacing(6)

        self.btn_mode = ModeToggle(self.tool_bar)
        self.btn_mode.toggled.connect(self._on_mode_toggled)

        self.btn_grid_snap = QPushButton("# Grid Snap", self.tool_bar)
        self.btn_grid_snap.setCheckable(True)
        self.btn_grid_snap.setChecked(True)

        self.lbl_z_level = QLabel("Z: 0", self.tool_bar)
        self.lbl_z_level.setObjectName("mapZLabel")

        self.btn_room_edit = QPushButton("Room Edit", self.tool_bar)
        self.btn_room_edit.setCheckable(True)

        self.lbl_location = QLabel("Zone: —  Room: —", self.tool_bar)
        self.lbl_location.setObjectName("mapLocationLabel")
        self.lbl_location.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        tool_layout.addWidget(self.btn_mode)
        tool_layout.addWidget(self.btn_grid_snap)
        tool_layout.addWidget(self.lbl_z_level)
        tool_layout.addWidget(self.btn_room_edit)
        tool_layout.addWidget(self.lbl_location, 1)


        self.tool_bar.setStyleSheet(
            """
            #mapToolBar {
                background-color: #1E222A;
                border-bottom: 1px solid #2F3542;
            }
            #mapToolBar QPushButton {
                background-color: #252A34;
                color: #C9D1D9;
                border: 1px solid #3A4150;
                border-radius: 4px;
                padding: 3px 8px;
            }
            #mapToolBar QPushButton:checked {
                background-color: #263B52;
                color: #E6EDF3;
                border: 1px solid #58A6FF;
            }
            #mapZLabel {
                background-color: #252A34;
                color: #C9D1D9;
                border: 1px solid #3A4150;
                border-radius: 4px;
                padding: 3px 8px;
            }
            #mapLocationLabel {
                color: #C9D1D9;
                padding-left: 6px;
            }

            """
        )
        layout.addWidget(self.tool_bar)

        self.canvas = MapCanvas(self)
        self.canvas.on_room_double_clicked = lambda oid: self.walk_to(str(oid))
        self.canvas.can_edit = self._can_drag_rooms
        self.canvas.snap_to_grid = self.btn_grid_snap.isChecked
        self.canvas.on_room_moved = self._move_room
        layout.addWidget(self.canvas, 1)

        self.btn_room_edit.toggled.connect(self._on_room_edit_toggled)
        self.canvas.on_room_clicked = self._load_room_editor
        self.canvas.on_set_location = self.set_location
        self.room_editor = RoomEditPane(self)
        self.room_editor.setVisible(False)
        self.room_editor.on_save = self._save_room_edit
        self.room_editor.on_unlink_exit = self._unlink_room_exit
        self.room_editor.on_delete_exit = self._delete_room_exit
        self.room_editor.on_cancel = lambda: self.btn_room_edit.setChecked(False)
        layout.addWidget(self.room_editor, 1)

    def schedule_render(self, center_on_active: bool = True) -> None:
        if center_on_active:
            self._render_center = True
        if not self._render_pending:
            self._render_pending = True
            self._render_timer.start()

    def _flush_render(self) -> None:
        self._render_pending = False
        center = self._render_center
        self._render_center = False
        self.render_map(center_on_active=center)


    def cancel_slowwalk(self, clear_highlight: bool = True) -> bool:
        was_active = bool(self._slowwalk_steps) or self._slowwalk_expected_room is not None
        self._slowwalk_steps.clear()
        self._slowwalk_expected_room = None
        if clear_highlight and self._walk_path_ids:
            self._walk_path_ids.clear()
            self.render_map(center_on_active=False)
        return was_active

    def stop_walk(self) -> tuple[bool, str]:
        had_slowwalk = self.cancel_slowwalk(clear_highlight=True)
        had_remaining = self._remaining_walk_steps > 0
        self._remaining_walk_steps = 0
        if self._walk_path_ids:
            self._walk_path_ids.clear()
            self.render_map(center_on_active=False)
        if had_slowwalk or had_remaining:
            return True, "[Walk] Stopped active speedwalk."
        return False, "[Walk] No active speedwalk to stop."

    def _dispatch_next_slowwalk_step(self) -> None:
        if not self._slowwalk_steps:
            self._slowwalk_expected_room = None
            return
        move_cmd, expected_id = self._slowwalk_steps.popleft()
        self._slowwalk_expected_room = expected_id
        self._in_flight_target = expected_id
        self.send_command(move_cmd)


    def walk_to(
        self, target: str, safe: bool = False, slow: bool = False
    ) -> tuple[bool, str]:
        if self.map_db is None or self.active_room_id is None:
            return False, "No active map or current room."

        pf = Pathfinder(self.map_db)
        target_id, err = pf.resolve_target(target, active_zone_id=self.active_zone_id)
        if target_id is None:
            return False, err

        in_flight_room = (
            self._in_flight_target
            if (slow and self._in_flight_target is not None and self._move_queue)
            else None
        )

        start_id = in_flight_room if in_flight_room is not None else self.active_room_id

        result = pf.find_path(start_id, target_id, walk_only=True)
        if not result.ok or result.directions is None:
            return False, result.message

        self.cancel_slowwalk(clear_highlight=False)

        if slow:
            self._remaining_walk_steps = 0
            room_ids = result.room_ids or []
            self._walk_path_ids = set(room_ids)
            if in_flight_room is not None:
                self._walk_path_ids.add(self.active_room_id)
            for idx, move_cmd in enumerate(result.directions):
                next_id = room_ids[idx + 1] if idx + 1 < len(room_ids) else target_id
                self._slowwalk_steps.append((move_cmd, next_id))
            self.render_map()
            if in_flight_room is not None:
                self._slowwalk_expected_room = in_flight_room
                return True, f"[SlowWalk] Rerouting via #{in_flight_room}: {result.message}"
            if not result.directions:
                return True, f"[SlowWalk] {result.message}"
            self._move_queue.clear()
            self._dispatch_next_slowwalk_step()
            return True, f"[SlowWalk] {result.message}"


        if safe:
            self._walk_path_ids = set(result.room_ids or [])
            self._remaining_walk_steps = len(result.directions)
            self.render_map()
            for direction in result.directions:
                self.send_command(direction)
            return True, f"[SafeWalk] {result.message}"

        self._move_queue.clear()
        self._remaining_walk_steps = 0
        self._walk_path_ids = set(result.room_ids or [])
        self.active_room_id = target_id
        dest_room = self.map_db.get_room(target_id)
        if dest_room is not None:
            self.active_zone_id = int(dest_room["ZoneID"])
        self.render_map(center_on_active=True)

        self._suppress_queue = True
        try:
            for direction in result.directions:
                self.send_command(direction)
        finally:
            self._suppress_queue = False

        return True, f"[Walk] {result.message}"


    def set_location(self, obj_id: int) -> None:
        if self.map_db is None:
            return
        room = self.map_db.get_room(obj_id)
        if room is None:
            return
        self.cancel_slowwalk(clear_highlight=False)
        self._move_queue.clear()
        self._in_flight_target = None
        self._remaining_walk_steps = 0
        self._walk_path_ids.clear()
        self.active_room_id = obj_id
        self.active_zone_id = int(room["ZoneID"])
        self.render_map(center_on_active=True)
        if self.btn_room_edit.isChecked():
            self._load_room_editor(obj_id)

    def _on_room_edit_toggled(self, checked: bool) -> None:
        self.room_editor.setVisible(checked)
        if checked and self.active_room_id is not None:
            self._load_room_editor(self.active_room_id)

    def _load_room_editor(self, obj_id: int) -> None:
        if self.map_db is None or not self.btn_room_edit.isChecked():
            return
        room = self.map_db.get_room(obj_id)
        if room is None:
            return
        zones = self.map_db.get_all_zones()
        exits = self.map_db.get_exits_for_rooms([obj_id])
        self.room_editor.load_room(room, zones, exits)

    def _save_room_edit(
        self,
        obj_id: int,
        zone_id: int,
        name: str,
        x: int,
        y: int,
        z: int,
        no_enter: int,
        is_stub: int,
        room_id: str = "",
        room_cost: float = 0.0,
        room_note: str = "",
        room_type: str = "",
        room_align: str = "neutral",
    ) -> None:
        if self.map_db is None:
            return
        self.map_db.update_room(
            obj_id,
            zone_id,
            name,
            x,
            y,
            z,
            no_enter,
            is_stub,
            room_id=room_id,
            room_cost=room_cost,
            room_note=room_note,
            room_type=room_type,
            room_align=room_align,
        )
        if obj_id == self.active_room_id:
            self.active_zone_id = zone_id
        self.render_map(center_on_active=False)
        self._load_room_editor(obj_id)

    def _unlink_room_exit(self, exit_id: int) -> None:
        if self.map_db is None:
            return
        self.map_db.unlink_exit(exit_id)
        self.render_map(center_on_active=False)
        if self.room_editor._obj_id is not None:
            self._load_room_editor(self.room_editor._obj_id)

    def _delete_room_exit(self, exit_id: int) -> None:
        if self.map_db is None:
            return
        self.map_db.delete_exit(exit_id)
        self.render_map(center_on_active=False)
        if self.room_editor._obj_id is not None:
            self._load_room_editor(self.room_editor._obj_id)

    def apply_theme(self, theme) -> None:
        bg = getattr(theme, "bg_primary", "#181A1F")
        self.canvas.setBackgroundBrush(QBrush(QColor(bg)))

    def _on_mode_toggled(self, create_enabled: bool) -> None:
        if not create_enabled:
            self.btn_room_edit.setChecked(False)

    def _can_drag_rooms(self) -> bool:
        return self.btn_mode.isChecked() or self.btn_room_edit.isChecked()

    def _move_room(self, obj_id: int, new_x: int, new_y: int) -> None:
        if self.map_db is None:
            return
        self.map_db.update_room_coords(obj_id, new_x, new_y)
        self.render_map(center_on_active=False)
        self._load_room_editor(obj_id)

    def _default_dialog_target(self) -> str:
        filename = f"{self.default_map_name}{MAP_EXTENSION}"
        if self.default_dir is not None:
            return str(self.default_dir / filename)
        return filename

    def open_options(self) -> None:
        dialog = MapOptionsDialog(self.find_command, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.find_command = dialog.find_command()

    def run_find(self) -> None:
        cmd = self.find_command.strip()
        if cmd:
            self.send_command(cmd)

    def new_map(self) -> None:
        zone_name, ok = QInputDialog.getText(self, "New Map", "Zone name:")
        zone_name = zone_name.strip()
        if not ok or not zone_name:
            return

        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Create Map File",
            self._default_dialog_target(),
            MAP_FILE_FILTER,
        )
        if not selected:
            return

        db_path = Path(selected)
        if not db_path.suffix:
            db_path = db_path.with_suffix(MAP_EXTENSION)

        if self.map_db is not None:
            self.map_db.close()
        self.map_db = MapDB(db_path)

        self._move_queue.clear()
        self._in_flight_target = None
        self.active_zone_id = None
        self._pending_zone = zone_name
        self._allow_initial_exits = True
        self.run_find()

    def open_map(self) -> None:
        start_dir = str(self.default_dir) if self.default_dir is not None else ""
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Map File",
            start_dir,
            MAP_FILE_FILTER,
        )
        if not selected:
            return

        if self.map_db is not None:
            self.map_db.close()
        self._pending_zone = None
        self._allow_initial_exits = False
        self._move_queue.clear()
        self._in_flight_target = None
        self.active_zone_id = None
        self.map_db = MapDB(Path(selected))
        self.active_room_id = self.map_db.get_origin_room_id()
        self.render_map()

    def new_zone(self) -> None:
        if self.map_db is None:
            return
        zone_name, ok = QInputDialog.getText(self, "New Zone", "Zone name:")
        zone_name = zone_name.strip()
        if not ok or not zone_name:
            return
        self.active_zone_id = self.map_db.ensure_zone(zone_name)

    def save_map(self) -> None:
        if self.map_db is not None:
            self.map_db.save()
    def resolve_move_command(self, cmd: str) -> str:
        """Translate virtual cardinal exits (e.g. 'n' -> 'enter') if configured."""
        if self.map_db is None or self.active_room_id is None:
            return cmd
        canon = CANONICAL_DIRS.get(cmd.strip().lower())
        if canon is None:
            return cmd
        ex = self.map_db.get_exit_by_dir(self.active_room_id, canon)
        if ex is not None and ex["ExitCommand"]:
            return str(ex["ExitCommand"])
        return cmd

    def queue_command(self, cmd: str) -> None:
        if self._suppress_queue:
            return
        low = cmd.strip().lower()
        canon = CANONICAL_DIRS.get(low)
        if canon is not None:
            self._move_queue.append(canon)
            return
        if self.map_db is not None and self.active_room_id is not None:
            for ex in self.map_db.get_exits_for_rooms([self.active_room_id]):
                if ex["ExitCommand"] and str(ex["ExitCommand"]).strip().lower() == low:
                    self._move_queue.append(str(ex["Dir"]).strip().lower())
                    return

    def handle_output_line(self, plain_text: str) -> None:
        if not self._move_queue:
            return
        lowered = plain_text.lower()
        if any(phrase in lowered for phrase in MOVE_FAIL_PHRASES):
            self._move_queue.popleft()
            self._in_flight_target = None
            if self._remaining_walk_steps > 0:
                self._remaining_walk_steps = 0
                self._walk_path_ids.clear()
                self.render_map()
            if self._slowwalk_expected_room is not None or self._slowwalk_steps:
                self.cancel_slowwalk(clear_highlight=True)
                self.on_echo("[SlowWalk] Stopped: movement blocked.")


    def record_exits(self, exits: dict[str, str], force: bool = False) -> None:
        walk_exits: set[str] = set()
        for raw_dir, exit_type in exits.items():
            if (exit_type or "walk").lower() != "walk":
                continue
            canon = CANONICAL_DIRS.get(raw_dir.strip().lower())
            if canon is not None:
                walk_exits.add(canon)

        self._last_exits = {d: "walk" for d in walk_exits}
        if self.map_db is None or self.active_room_id is None:
            return
        if (
            not force
            and not self._allow_initial_exits
            and not self.btn_mode.isChecked()
        ):
            self.schedule_render()
            return
        self._allow_initial_exits = False

        for canon in walk_exits:
            self.map_db.upsert_exit(
                self.active_room_id,
                canon,
                exit_type="walk",
            )
        self.schedule_render()

    def on_room_updated(
        self,
        short_desc: str,
        exits: dict[str, str] | None = None,
    ) -> int | None:
        if self.map_db is None:
            return None

        short_desc = short_desc.strip()
        if not short_desc:
            return None

        if self._pending_zone is not None:
            zone_name = self._pending_zone
            self._pending_zone = None
            self._move_queue.clear()
            self.active_room_id = self.map_db.seed_initial_room(
                zone_name, short_desc
            )
            seeded = self.map_db.get_room(self.active_room_id)
            self.active_zone_id = (
                int(seeded["ZoneID"]) if seeded is not None else None
            )
            if exits:
                self.record_exits(exits, force=True)
            else:
                self.render_map()
            return self.active_room_id

        if self.active_room_id is None or not self._move_queue:
            return None

        direction = self._move_queue.popleft()
        self._in_flight_target = None

        if self._remaining_walk_steps > 0:
            self._remaining_walk_steps -= 1
        elif (
            self._walk_path_ids
            and not self._move_queue
            and not self._slowwalk_steps
            and self._slowwalk_expected_room is None
        ):
            self._walk_path_ids.clear()

        target_id = self.map_db.get_linked_exit_target(
            self.active_room_id, direction
        )
        if target_id is not None:
            self.active_room_id = target_id
            target_room = self.map_db.get_room(target_id)
            if target_room is not None:
                self.active_zone_id = int(target_room["ZoneID"])
            if exits and self._remaining_walk_steps == 0 and not self._slowwalk_steps:
                self.record_exits(exits)
            else:
                self.schedule_render()

            if self._slowwalk_expected_room is not None:
                if target_id != self._slowwalk_expected_room:
                    expected = self._slowwalk_expected_room
                    self.cancel_slowwalk(clear_highlight=True)
                    self.on_echo(
                        f"[SlowWalk] Stopped: arrived at #{target_id} instead of expected #{expected}."
                    )
                elif self._slowwalk_steps:
                    self._dispatch_next_slowwalk_step()
                else:
                    self._slowwalk_expected_room = None
                    self._walk_path_ids.clear()
                    self.render_map(center_on_active=False)


            return self.active_room_id

        if not self.btn_mode.isChecked():
            return None

        prev_id = self.active_room_id
        prev_room = self.map_db.get_room(prev_id)
        if prev_room is None:
            return None

        if direction not in STEP_DELTAS:
            return None

        dx, dy, dz = STEP_DELTAS[direction]
        target_x = int(prev_room["X"]) + dx
        target_y = int(prev_room["Y"]) + dy
        target_z = int(prev_room["Z"]) + dz

        existing_id = self.map_db.find_room_at(
            target_x, target_y, target_z, short_desc
        )
        if existing_id is not None:
            dest_id = existing_id
            existing_room = self.map_db.get_room(existing_id)
            if existing_room is not None:
                self.active_zone_id = int(existing_room["ZoneID"])
        else:
            zone_id = (
                self.active_zone_id
                if self.active_zone_id is not None
                else int(prev_room["ZoneID"])
            )
            dest_id = self.map_db.add_room(
                zone_id,
                short_desc,
                x=target_x,
                y=target_y,
                z=target_z,
            )
            self.active_zone_id = zone_id

        self.map_db.upsert_exit(prev_id, direction, exit_type="walk", to_id=dest_id)
        if direction in REVERSE_DIRS:
            self.map_db.upsert_exit(
                dest_id, REVERSE_DIRS[direction], exit_type="walk", to_id=prev_id
            )
        self.active_room_id = dest_id
        if exits:
            self.record_exits(exits)
        else:
            self.render_map()
        return self.active_room_id

    def render_map(self, center_on_active: bool = True) -> None:
        if self.map_db is None or self.active_room_id is None:
            self.lbl_location.setText("Zone: —  Room: —")
            self.lbl_location.setToolTip("")
            self.canvas.render_level([], [], None)
            return
        active_room = self.map_db.get_room(self.active_room_id)
        if active_room is None:
            self.lbl_location.setText("Zone: —  Room: —")
            self.lbl_location.setToolTip("")
            self.canvas.render_level([], [], None)
            return
        z = int(active_room["Z"])
        self.lbl_z_level.setText(f"Z: {z}")
        if not self._slowwalk_steps:
            zone_name = str(active_room["ZoneName"] or "—")
            room_name = str(active_room["RoomName"] or "—")
            loc_text = f"Zone: {zone_name} | Room: {room_name}"
            self.lbl_location.setText(loc_text)
            self.lbl_location.setToolTip(f"{loc_text} (#{self.active_room_id})")
        zone_id = int(active_room["ZoneID"])
        rooms = self.map_db.get_rooms_on_level(z, zone_id=zone_id)
        exits = self.map_db.get_exits_for_rooms([int(r["ObjID"]) for r in rooms])
        self.canvas.render_level(
            rooms,
            exits,
            self.active_room_id,
            center_on_active=center_on_active,
            path_room_ids=self._walk_path_ids,
        )


    def get_map_variables(self) -> dict[str, object]:
        return self.commands.get_map_variables()

    def room_find(self, query: str) -> int:
        return self.commands.room_find(query)

    def path_len(self, target: str) -> int:
        return self.commands.path_len(target)

    def handle_command(self, line: str) -> tuple[bool, str]:
        return self.commands.handle_command(line)
