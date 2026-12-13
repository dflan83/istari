from collections import deque
from pathlib import Path
from typing import Callable

from PySide6.QtGui import QActionGroup, QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenuBar,
    QVBoxLayout,
    QWidget,
)

from src.classes.mapdb import MAP_EXTENSION, MAP_FILE_FILTER, MapDB

CANONICAL_DIRS: dict[str, str] = {
    "n": "n",
    "north": "n",
    "s": "s",
    "south": "s",
    "e": "e",
    "east": "e",
    "w": "w",
    "west": "w",
    "ne": "ne",
    "northeast": "ne",
    "nw": "nw",
    "northwest": "nw",
    "se": "se",
    "southeast": "se",
    "sw": "sw",
    "southwest": "sw",
    "u": "u",
    "up": "u",
    "d": "d",
    "down": "d",
}

DIR_OFFSETS: dict[str, tuple[float, float]] = {
    "n": (0.0, -1.0),
    "s": (0.0, 1.0),
    "e": (1.0, 0.0),
    "w": (-1.0, 0.0),
    "ne": (1.0, -1.0),
    "nw": (-1.0, -1.0),
    "se": (1.0, 1.0),
    "sw": (-1.0, 1.0),
}

STEP_DELTAS: dict[str, tuple[int, int, int]] = {
    "n": (0, 1, 0),
    "ne": (1, 1, 0),
    "e": (1, 0, 0),
    "se": (1, -1, 0),
    "s": (0, -1, 0),
    "sw": (-1, -1, 0),
    "w": (-1, 0, 0),
    "nw": (-1, 1, 0),
    "u": (0, 0, 1),
    "d": (0, 0, -1),
}

REVERSE_DIRS: dict[str, str] = {
    "n": "s",
    "ne": "sw",
    "e": "w",
    "se": "nw",
    "s": "n",
    "sw": "ne",
    "w": "e",
    "nw": "se",
    "u": "d",
    "d": "u",
}

MOVE_FAIL_PHRASES: tuple[str, ...] = (
    "you cannot go",
    "you can't go",
    "there is no exit",
    "the door is closed",
    "is closed.",
    "blocks your way",
    "too exhausted",
)


class MapCanvas(QGraphicsView):
    ROOM_SIZE = 24
    GRID_STEP = 44

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor("#181A1F")))

    def render_level(
        self,
        rooms: list,
        exits: list,
        active_room_id: int | None,
    ) -> None:
        self._scene.clear()
        if not rooms:
            return

        half = self.ROOM_SIZE / 2.0
        centers: dict[int, tuple[float, float]] = {}
        for room in rooms:
            obj_id = int(room["ObjID"])
            cx = int(room["X"]) * self.GRID_STEP
            cy = -int(room["Y"]) * self.GRID_STEP
            centers[obj_id] = (cx, cy)

        exit_pen = QPen(QColor("#8B949E"), 2.0)
        stub_pen = QPen(QColor("#D4AF37"), 1.5)

        for ex in exits:
            from_id = int(ex["FromID"])
            if from_id not in centers:
                continue
            x1, y1 = centers[from_id]
            to_id = ex["ToID"]
            if to_id is not None and int(to_id) in centers:
                x2, y2 = centers[int(to_id)]
                self._scene.addLine(x1, y1, x2, y2, exit_pen)
            else:
                direction = CANONICAL_DIRS.get(str(ex["Dir"]).lower())
                if direction is None:
                    continue
                if direction in DIR_OFFSETS:
                    dx, dy = DIR_OFFSETS[direction]
                    tip_dist = self.GRID_STEP * 0.44
                    tx = x1 + dx * tip_dist
                    ty = y1 + dy * tip_dist
                    self._scene.addLine(
                        x1 + dx * half,
                        y1 + dy * half,
                        tx,
                        ty,
                        stub_pen,
                    )
                elif direction in ("u", "d"):
                    sx = x1 + (half - 4 if direction == "u" else -half + 4)
                    sy = y1 + (-half + 4 if direction == "u" else half - 4)
                    self._scene.addLine(sx, sy - 3.5, sx, sy + 3.5, stub_pen)

        room_pen = QPen(QColor("#C9D1D9"), 1.5)
        active_pen = QPen(QColor("#D4AF37"), 2.5)
        room_brush = QBrush(QColor("#2B303A"))
        active_brush = QBrush(QColor("#3E4C5E"))

        for room in rooms:
            obj_id = int(room["ObjID"])
            cx, cy = centers[obj_id]
            is_active = obj_id == active_room_id
            rect_item = self._scene.addRect(
                cx - half,
                cy - half,
                self.ROOM_SIZE,
                self.ROOM_SIZE,
                active_pen if is_active else room_pen,
                active_brush if is_active else room_brush,
            )
            rect_item.setToolTip(f"#{obj_id}: {room['Name']}")
            if is_active:
                marker_r = 5.0
                player_pen = QPen(QColor("#181A1F"), 1.2)
                player_brush = QBrush(QColor("#3B82F6"))
                marker = self._scene.addEllipse(
                    cx - marker_r,
                    cy - marker_r,
                    marker_r * 2.0,
                    marker_r * 2.0,
                    player_pen,
                    player_brush,
                )
                marker.setZValue(10)
                self.centerOn(cx, cy)

class AutoMapOptionsDialog(QDialog):
    def __init__(self, find_command: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Map Options")

        find_row = QHBoxLayout()
        find_label = QLabel("#FIND command", self)
        self.find_input = QLineEdit(find_command, self)
        self.find_input.setClearButtonEnabled(True)
        find_label.setBuddy(self.find_input)
        find_row.addWidget(find_label)
        find_row.addWidget(self.find_input)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(find_row)
        layout.addWidget(buttons)

    def find_command(self) -> str:
        return self.find_input.text().strip()


class AutoMapPanel(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
        send_command: Callable[[str], None] | None = None,
        map_db: MapDB | None = None,
    ):
        super().__init__(parent)
        self.send_command: Callable[[str], None] = send_command or (lambda _cmd: None)
        self.map_db: MapDB | None = map_db
        self.default_dir: Path | None = None
        self.default_map_name: str = "map"
        self.find_command: str = "#FIND"
        self._pending_zone: str | None = None
        self._allow_initial_exits: bool = False
        self._last_exits: dict[str, str] = {}
        self._move_queue: deque[str] = deque()
        self.active_room_id: int | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.menu_bar = QMenuBar(self)
        file_menu = self.menu_bar.addMenu("&File")
        self.act_new = file_menu.addAction("&New Map...")
        self.act_new.triggered.connect(self.new_map)
        self.act_open = file_menu.addAction("&Open Map...")
        self.act_open.triggered.connect(self.open_map)
        self.act_save = file_menu.addAction("&Save")
        self.act_save.triggered.connect(self.save_map)

        self.options_menu = self.menu_bar.addMenu("&Options")
        self.act_options = self.options_menu.addAction("&Options...")
        self.act_options.triggered.connect(self.open_options)

        mode_menu = self.menu_bar.addMenu("&Map Mode")
        mode_group = QActionGroup(self)
        mode_group.setExclusive(True)

        self.act_mode_follow = mode_menu.addAction("&Follow")
        self.act_mode_follow.setCheckable(True)
        self.act_mode_follow.setChecked(True)
        mode_group.addAction(self.act_mode_follow)

        self.act_mode_create = mode_menu.addAction("&Create")
        self.act_mode_create.setCheckable(True)
        mode_group.addAction(self.act_mode_create)

        layout.addWidget(self.menu_bar)

        self.canvas = MapCanvas(self)
        layout.addWidget(self.canvas, 1)

    def apply_theme(self, _theme) -> None:
        self.style().unpolish(self)
        self.style().polish(self)

    def render_map(self) -> None:
        if self.map_db is None or self.active_room_id is None:
            self.canvas.render_level([], [], None)
            return
        z = self.map_db.get_room_z(self.active_room_id)
        rooms = self.map_db.get_rooms_on_level(z)
        exits = self.map_db.get_exits_for_rooms([int(r["ObjID"]) for r in rooms])
        self.canvas.render_level(rooms, exits, self.active_room_id)

    def open_options(self) -> None:
        dialog = AutoMapOptionsDialog(self.find_command, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.find_command = dialog.find_command() or "#FIND"

    def _default_dialog_target(self) -> str:
        if self.default_dir is not None:
            return str(self.default_dir / f"{self.default_map_name}{MAP_EXTENSION}")
        return f"{self.default_map_name}{MAP_EXTENSION}"

    def run_find(self) -> None:
        cmd = self.find_command.strip() or "#FIND"
        self.send_command(cmd)

    def queue_command(self, cmd: str) -> None:
        canon = CANONICAL_DIRS.get(cmd.strip().lower())
        if canon is not None:
            self._move_queue.append(canon)

    def handle_output_line(self, plain_text: str) -> None:
        if not self._move_queue:
            return
        lowered = plain_text.lower()
        if any(phrase in lowered for phrase in MOVE_FAIL_PHRASES):
            self._move_queue.popleft()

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
        self.map_db = MapDB(Path(selected))
        self.active_room_id = self.map_db.get_origin_room_id()
        self.render_map()

    def save_map(self) -> None:
        if self.map_db is not None:
            self.map_db.save()

    def cancel_pending_new_map(self) -> None:
        self._pending_zone = None
        self._allow_initial_exits = False
        self._move_queue.clear()

    def record_exits(self, exits: dict[str, str], force: bool = False) -> None:
        walk_exits = {
            raw_dir: exit_type
            for raw_dir, exit_type in exits.items()
            if (exit_type or "walk").lower() == "walk"
        }
        self._last_exits = walk_exits
        if self.map_db is None or self.active_room_id is None:
            return
        if (
            not force
            and not self._allow_initial_exits
            and not self.act_mode_create.isChecked()
        ):
            return
        self._allow_initial_exits = False

        pending_rev = getattr(self, "_pending_reverse", None)
        if pending_rev is not None:
            self._pending_reverse = None
            rev_from, rev_dir, rev_to = pending_rev
            if rev_from == self.active_room_id and rev_dir in walk_exits:
                self.map_db.upsert_exit(
                    rev_from, rev_dir, exit_type="walk", to_id=rev_to
                )

        for raw_dir in walk_exits:
            canon = CANONICAL_DIRS.get(raw_dir.strip().lower())
            if canon is None:
                continue
            self.map_db.upsert_exit(
                self.active_room_id,
                canon,
                exit_type="walk",
            )
        self.render_map()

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
            if exits:
                self.record_exits(exits, force=True)
            else:
                self.render_map()
            return self.active_room_id

        if self.active_room_id is None or not self._move_queue:
            return None

        direction = self._move_queue.popleft()
        target_id = self.map_db.get_linked_exit_target(
            self.active_room_id, direction
        )
        if target_id is not None:
            self.active_room_id = target_id
            self.render_map()
            return self.active_room_id

        if not self.act_mode_create.isChecked():
            return None

        prev_id = self.active_room_id
        prev_room = self.map_db.get_room(prev_id)
        if prev_room is None:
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
        else:
            dest_id = self.map_db.add_room(
                int(prev_room["ZoneID"]),
                short_desc,
                x=target_x,
                y=target_y,
                z=target_z,
            )

        self.map_db.upsert_exit(prev_id, direction, exit_type="walk", to_id=dest_id)
        self._pending_reverse = (dest_id, REVERSE_DIRS[direction], prev_id)
        self.active_room_id = dest_id
        self.render_map()
        return self.active_room_id


