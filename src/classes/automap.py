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

from src.classes.classes import ClassManager, normalize_class_path
from src.classes.map_canvas import MapCanvas
from src.classes.map_colors import lookup_terrain_color
from src.classes.map_commands import MapCommandHandler
from src.classes.map_constants import (
    CANONICAL_DIRS,
    MAP_EXTENSION,
    MAP_FILE_FILTER,
)
from src.classes.map_movement import MoveController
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
        class_manager: ClassManager | None = None,
    ):
        super().__init__(parent)
        self.send_command: Callable[[str], None] = send_command or (lambda _cmd: None)
        self.on_echo: Callable[[str], None] = on_echo or (lambda _msg: None)
        self.map_db: MapDB | None = map_db
        self.class_manager: ClassManager | None = class_manager
        self.default_dir: Path | None = None
        self.default_map_name: str = "map"
        self.find_command: str = "glance"
        self.auto_color_rooms: bool = True
        self._pending_zone: str | None = None
        self._allow_initial_exits: bool = False
        self._last_exits: dict[str, str] = {}
        self._recording_trail: set[int] = set()
        self.active_room_id: int | None = None
        self.active_zone_id: int | None = None

        self._active_zone_script: str = ""
        self._active_room_script: str = ""
        self._script_cache_rev: tuple[int, int] | None = None
        self._zone_scripts: dict[int, str] = {}
        self._room_scripts: dict[int, str] = {}

        self._fastwalk_timer = QTimer(self)
        self._fastwalk_timer.setSingleShot(True)
        self._fastwalk_timer.setInterval(400)

        self._pending_find: bool = False
        self._find_timer = QTimer(self)
        self._find_timer.setSingleShot(True)
        self._find_timer.setInterval(2000)
        self._find_timer.timeout.connect(self._on_find_timeout)

        self._render_pending: bool = False
        self._render_center: bool = True
        self._render_force: bool = False
        self._rendered_zone_id: int | None = None
        self._rendered_z: int | None = None
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(16)
        self._render_timer.timeout.connect(self._flush_render)

        self.mover = MoveController(self)
        self._fastwalk_timer.timeout.connect(self.mover.finish_fastwalk)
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

        self.btn_room_edit = QPushButton("Room Edit", self.tool_bar)
        self.btn_room_edit.setCheckable(True)

        self.btn_select = QPushButton("Select", self.tool_bar)
        self.btn_select.setCheckable(True)

        tool_layout.addWidget(self.btn_mode)
        tool_layout.addWidget(self.btn_grid_snap)
        tool_layout.addWidget(self.btn_room_edit)
        tool_layout.addWidget(self.btn_select)
        tool_layout.addStretch(1)

        self.status_bar = QWidget(self)
        self.status_bar.setObjectName("mapStatusBar")
        status_layout = QHBoxLayout(self.status_bar)
        status_layout.setContentsMargins(6, 3, 6, 4)
        status_layout.setSpacing(6)

        self.lbl_coords = QLabel("X: —  Y: —  Z: —", self.status_bar)
        self.lbl_coords.setObjectName("mapCoordsLabel")

        self.lbl_location = QLabel("Zone: —  Room: —", self.status_bar)
        self.lbl_location.setObjectName("mapLocationLabel")
        self.lbl_location.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        status_layout.addWidget(self.lbl_coords)
        status_layout.addWidget(self.lbl_location, 1)

        bar_style = """
            #mapToolBar, #mapStatusBar {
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
            #mapCoordsLabel {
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
        self.tool_bar.setStyleSheet(bar_style)
        self.status_bar.setStyleSheet(bar_style)
        layout.addWidget(self.tool_bar)
        layout.addWidget(self.status_bar)

        self.canvas = MapCanvas(self)
        self.canvas.on_room_double_clicked = lambda oid: self.walk_to(str(oid))
        self.canvas.can_edit = self._can_drag_rooms
        self.canvas.snap_to_grid = self.btn_grid_snap.isChecked
        self.canvas.on_room_moved = self._move_room
        self.canvas.can_select = self.btn_select.isChecked
        self.canvas.on_rooms_moved = self._move_rooms_bulk
        self.btn_select.toggled.connect(self._on_select_toggled)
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


    def _refresh_script_cache(self) -> None:
        if self.map_db is None:
            self._zone_scripts.clear()
            self._room_scripts.clear()
            self._script_cache_rev = None
            return
        rev = self.map_db.revision
        if rev != self._script_cache_rev:
            raw_z, raw_r = self.map_db.get_script_bindings()
            self._zone_scripts = {
                zid: normalize_class_path(cls)
                for zid, cls in raw_z.items()
                if cls.strip()
            }
            self._room_scripts = {
                oid: normalize_class_path(cls)
                for oid, cls in raw_r.items()
                if cls.strip()
            }
            self._script_cache_rev = rev


    def _clear_location_scripts(self) -> None:
        if self.class_manager is not None:
            if self._active_room_script:
                self.class_manager.set_enabled(
                    self._active_room_script, False, create=False, persist=False
                )
            if self._active_zone_script:
                self.class_manager.set_enabled(
                    self._active_zone_script, False, create=False, persist=False
                )
        self._active_room_script = ""
        self._active_zone_script = ""
        self._script_cache_rev = None

    def sync_location_scripts(self) -> None:
        """Toggle zone and room ScriptClass entries cleanly on room/zone transitions."""
        if self.class_manager is None or self.map_db is None:
            return
        self._refresh_script_cache()

        new_zone_cls = (
            self._zone_scripts.get(self.active_zone_id, "")
            if self.active_zone_id is not None
            else ""
        )
        new_room_cls = (
            self._room_scripts.get(self.active_room_id, "")
            if self.active_room_id is not None
            else ""
        )

        # 1. Zone transition
        if new_zone_cls != self._active_zone_script:
            if self._active_zone_script and self._active_zone_script != new_room_cls:
                self.class_manager.set_enabled(
                    self._active_zone_script, False, create=False, persist=False
                )
            if new_zone_cls:
                self.class_manager.set_enabled(
                    new_zone_cls, True, create=True, persist=False
                )
            self._active_zone_script = new_zone_cls

        # 2. Room transition
        if new_room_cls != self._active_room_script:
            if self._active_room_script and self._active_room_script != new_zone_cls:
                self.class_manager.set_enabled(
                    self._active_room_script, False, create=False, persist=False
                )
            if new_room_cls:
                self.class_manager.set_enabled(
                    new_room_cls, True, create=True, persist=False
                )
            self._active_room_script = new_room_cls

    def auto_fill_room_color(self, obj_id: int, room_name: str) -> None:
        if (
            self.map_db is None
            or not self.auto_color_rooms
            or not self.btn_mode.isChecked()
        ):
            return
        color_hex = lookup_terrain_color(room_name)
        if color_hex:
            self.map_db.set_room_graphic(obj_id, color_hex)

    def set_path_recording_active(self, active: bool) -> None:
        if not active:
            self._recording_trail.clear()
            self.canvas.set_recording_highlight(None)
            return
        self._recording_trail.clear()
        if self.active_room_id is not None:
            self._recording_trail.add(self.active_room_id)
        self.canvas.set_recording_highlight(self._recording_trail)

    def _prewarm_pathfinder(self) -> None:
        if self.map_db is not None:
            Pathfinder(self.map_db).warm_cache(walk_only=True)

    def schedule_render(
        self, center_on_active: bool = True, force_rebuild: bool = False
    ) -> None:
        if center_on_active:
            self._render_center = True
        if force_rebuild:
            self._render_force = True
        if not self._render_pending:
            self._render_pending = True
            self._render_timer.start()

    def _flush_render(self) -> None:
        self._render_pending = False
        center = self._render_center
        force = self._render_force
        self._render_center = False
        self._render_force = False
        self.render_map(center_on_active=center, force_rebuild=force)

    def stop_walk(self) -> tuple[bool, str]:
        label = self.mover.walk_label
        was_active = self.mover.reset(clear_highlight=True)
        if was_active:
            return True, f"[{label}] Stopped active speedwalk."
        return False, "[Walk] No active speedwalk to stop."

    def walk_to(
        self, target: str, safe: bool = False, slow: bool = False
    ) -> tuple[bool, str]:
        return self.mover.walk_to(target, safe=safe, slow=slow)

    def set_location(self, obj_id: int) -> None:
        if self.map_db is None:
            return
        room = self.map_db.get_room(obj_id)
        if room is None:
            return
        self.mover.reset(clear_highlight=True)
        self.active_room_id = obj_id
        self.active_zone_id = int(room["ZoneID"])
        self.sync_location_scripts()
        self.render_map(center_on_active=True, force_rebuild=True)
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
            self.sync_location_scripts()
        self.render_map(center_on_active=False, force_rebuild=True)
        self._load_room_editor(obj_id)

    def _unlink_room_exit(self, exit_id: int) -> None:
        if self.map_db is None:
            return
        self.map_db.unlink_exit(exit_id)
        self.render_map(center_on_active=False, force_rebuild=True)
        if self.room_editor._obj_id is not None:
            self._load_room_editor(self.room_editor._obj_id)

    def _delete_room_exit(self, exit_id: int) -> None:
        if self.map_db is None:
            return
        self.map_db.delete_exit(exit_id)
        self.render_map(center_on_active=False, force_rebuild=True)
        if self.room_editor._obj_id is not None:
            self._load_room_editor(self.room_editor._obj_id)

    def apply_theme(self, theme) -> None:
        bg = getattr(theme, "bg_primary", "#181A1F")
        self.canvas.setBackgroundBrush(QBrush(QColor(bg)))

    def _on_mode_toggled(self, create_enabled: bool) -> None:
        if not create_enabled:
            self.btn_room_edit.setChecked(False)
            self.btn_select.setChecked(False)

    def _on_select_toggled(self, checked: bool) -> None:
        if checked and not self.btn_mode.isChecked():
            self.btn_mode.setChecked(True)
        elif not checked:
            self.canvas.clear_selection()

    def _can_drag_rooms(self) -> bool:
        return self.btn_mode.isChecked() or self.btn_room_edit.isChecked()

    def _move_room(self, obj_id: int, new_x: int, new_y: int) -> None:
        if self.map_db is None:
            return
        self.map_db.update_room_coords(obj_id, new_x, new_y)
        self.render_map(center_on_active=False, force_rebuild=True)
        self._load_room_editor(obj_id)

    def _move_rooms_bulk(
        self, obj_ids: list[int], dx: int, dy: int
    ) -> None:
        if self.map_db is None or not obj_ids:
            return
        self.map_db.move_rooms_by_delta(obj_ids, dx, dy)
        self.render_map(center_on_active=False, force_rebuild=True)


    def _default_dialog_target(self) -> str:
        filename = f"{self.default_map_name}{MAP_EXTENSION}"
        if self.default_dir is not None:
            return str(self.default_dir / filename)
        return filename

    def open_options(self) -> None:
        dialog = MapOptionsDialog(
            self.find_command,
            auto_color_rooms=self.auto_color_rooms,
            parent=self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.find_command = dialog.find_command()
            self.auto_color_rooms = dialog.auto_color_rooms()

    def run_find(self) -> None:
        cmd = self.find_command.strip()
        if cmd:
            self.send_command(cmd)

    def cancel_pending_find(self) -> None:
        if self._pending_find:
            self._pending_find = False
            self._find_timer.stop()

    def trigger_find(self) -> None:
        if self.map_db is None:
            self.on_echo("[Map] Unable to sync to map (no active map).")
            return
        cmd = self.find_command.strip()
        if not cmd:
            self.on_echo("[Map] Unable to sync to map (no find command configured).")
            return
        self._pending_find = True
        self._find_timer.start()
        self.send_command(cmd)

    def _on_find_timeout(self) -> None:
        if not self._pending_find:
            return
        self._pending_find = False
        self.on_echo("[Map] Unable to sync to map")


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

        self._clear_location_scripts()
        if self.map_db is not None:
            self.map_db.close()
        self.map_db = MapDB(db_path)
        self.cancel_pending_find()
        self.mover.reset(clear_highlight=True)
        self.active_room_id = None
        self.active_zone_id = None
        self._rendered_zone_id = None
        self._rendered_z = None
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

        self._clear_location_scripts()
        if self.map_db is not None:
            self.map_db.close()
        self._pending_zone = None
        self._allow_initial_exits = False
        self.cancel_pending_find()
        self.mover.reset(clear_highlight=True)
        self.active_zone_id = None
        self._rendered_zone_id = None
        self._rendered_z = None
        self.map_db = MapDB(Path(selected))
        self.active_room_id = self.map_db.get_origin_room_id()
        if self.active_room_id is not None:
            origin_room = self.map_db.get_room(self.active_room_id)
            if origin_room is not None:
                self.active_zone_id = int(origin_room["ZoneID"])
        self.sync_location_scripts()
        self.render_map(force_rebuild=True)
        QTimer.singleShot(50, self._prewarm_pathfinder)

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
        self.mover.on_command_sent(cmd)

    def handle_output_line(self, plain_text: str) -> None:
        self.mover.handle_output_line(plain_text)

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

        if self._pending_find:
            self.cancel_pending_find()
            target_id = self.map_db.find_unique_room_by_name(short_desc)
            if target_id is not None:
                self.set_location(target_id)
                room = self.map_db.get_room(target_id)
                zone_name = str(room["ZoneName"]) if room is not None else ""
                self.on_echo(
                    f"[Map] Synced to #{target_id} ({short_desc} - {zone_name})."
                )
                return target_id
            self.on_echo("[Map] Unable to sync to map")
            return self.active_room_id

        if self._pending_zone is not None:
            zone_name = self._pending_zone
            self._pending_zone = None
            self.mover.reset(clear_highlight=True)
            self.active_room_id = self.map_db.seed_initial_room(
                zone_name, short_desc
            )
            self.auto_fill_room_color(self.active_room_id, short_desc)
            seeded = self.map_db.get_room(self.active_room_id)
            self.active_zone_id = (
                int(seeded["ZoneID"]) if seeded is not None else None
            )
            self.sync_location_scripts()
            if exits:
                self.record_exits(exits, force=True)
            else:
                self.render_map(force_rebuild=True)
            return self.active_room_id

        return self.mover.reconcile_room(short_desc, exits)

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
            self.schedule_render(force_rebuild=False)
            return
        self._allow_initial_exits = False

        existing_dirs = {
            str(e["Dir"]).strip().lower()
            for e in self.map_db.get_exits_for_rooms([self.active_room_id])
        }
        new_dirs = walk_exits - existing_dirs

        if not new_dirs and not force:
            self.schedule_render(center_on_active=True, force_rebuild=False)
            return

        for canon in new_dirs:
            self.map_db.upsert_exit(
                self.active_room_id,
                canon,
                exit_type="walk",
            )
        self.schedule_render(force_rebuild=True)

    def render_map(
        self, center_on_active: bool = True, force_rebuild: bool = True
    ) -> None:
        if self.map_db is None or self.active_room_id is None:
            self._rendered_zone_id = None
            self._rendered_z = None
            self.lbl_coords.setText("X: —  Y: —  Z: —")
            self.lbl_location.setText("Zone: —  Room: —")
            self.lbl_location.setToolTip("")
            self.canvas.render_level(list(), list(), None)
            return
        active_room = self.map_db.get_room(self.active_room_id)
        if active_room is None:
            self._rendered_zone_id = None
            self._rendered_z = None
            self.lbl_coords.setText("X: —  Y: —  Z: —")
            self.lbl_location.setText("Zone: —  Room: —")
            self.lbl_location.setToolTip("")
            self.canvas.render_level(list(), list(), None)
            return
        x = int(active_room["X"])
        y = int(active_room["Y"])
        z = int(active_room["Z"])
        zone_id = int(active_room["ZoneID"])
        self.lbl_coords.setText(f"X: {x}  Y: {y}  Z: {z}")
        if not self.mover.is_speedwalking:
            zone_name = str(active_room["ZoneName"] or "—")
            room_name = str(active_room["RoomName"] or "—")
            loc_text = f"Zone: {zone_name} | Room: {room_name}"
            self.lbl_location.setText(loc_text)
            self.lbl_location.setToolTip(f"{loc_text} (#{self.active_room_id})")

        if self._recording_trail and self.active_room_id is not None:
            self._recording_trail.add(self.active_room_id)

        if (
            not force_rebuild
            and self._rendered_zone_id == zone_id
            and self._rendered_z == z
            and hasattr(self.canvas, "move_active_marker")
        ):
            if hasattr(self.canvas, "set_path_highlight"):
                self.canvas.set_path_highlight(self.mover.walk_path_ids)
            if hasattr(self.canvas, "set_recording_highlight"):
                self.canvas.set_recording_highlight(self._recording_trail)

            if self.canvas.move_active_marker(
                self.active_room_id,
                x,
                y,
                center_on_active=center_on_active,
            ):
                return

        self._rendered_zone_id = zone_id
        self._rendered_z = z
        rooms = self.map_db.get_rooms_on_level(
            z,
            zone_id=zone_id,
            bounds=(x - 24, x + 24, y - 24, y + 24),
        )
        exits = self.map_db.get_exits_for_rooms([int(r["ObjID"]) for r in rooms])

        self.canvas.render_level(
            rooms,
            exits,
            self.active_room_id,
            center_on_active=center_on_active,
            path_room_ids=self.mover.walk_path_ids,
        )
        if self._recording_trail and hasattr(self.canvas, "set_recording_highlight"):
            self.canvas.set_recording_highlight(self._recording_trail)

        if not getattr(self.map_db, "_rx_graph_cache", None):
            QTimer.singleShot(50, self._prewarm_pathfinder)

    def get_map_variables(self) -> dict[str, object]:
        return self.commands.get_map_variables()

    def room_find(self, query: str) -> int:
        return self.commands.room_find(query)

    def path_len(self, target: str) -> int:
        return self.commands.path_len(target)

    def handle_command(self, line: str) -> tuple[bool, str]:
        return self.commands.handle_command(line)

