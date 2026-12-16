from collections import deque
from collections.abc import Callable
from pathlib import Path
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QMenu,
    QMenuBar,
    QComboBox,
    QFormLayout,
    QScrollArea,
    QSpinBox,
    QAbstractButton,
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
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.classes.mapdb import MapDB
from src.classes.pathfinding import Pathfinder

MAP_EXTENSION = ".dbi"
MAP_FILE_FILTER = "Istari Map (*.dbi);;All Files (*)"

CANONICAL_DIRS: dict[str, str] = {
    "n": "n",
    "north": "n",
    "ne": "ne",
    "northeast": "ne",
    "e": "e",
    "east": "e",
    "se": "se",
    "southeast": "se",
    "s": "s",
    "south": "s",
    "sw": "sw",
    "southwest": "sw",
    "w": "w",
    "west": "w",
    "nw": "nw",
    "northwest": "nw",
    "u": "u",
    "up": "u",
    "d": "d",
    "down": "d",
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

DIR_OFFSETS: dict[str, tuple[int, int]] = {
    "n": (0, -1),
    "ne": (1, -1),
    "e": (1, 0),
    "se": (1, 1),
    "s": (0, 1),
    "sw": (-1, 1),
    "w": (-1, 0),
    "nw": (-1, -1),
}

MOVE_FAIL_PHRASES: tuple[str, ...] = (
    "you cannot go",
    "you can't go",
    "alas, you cannot go",
    "the door is closed",
    "is closed.",
    "you are too exhausted",
    "you are resting",
    "you are sitting",
    "you are sleeping",
)


class ModeToggle(QAbstractButton):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText("Map Mode: Follow")
        self.toggled.connect(self._update_label)

    def _update_label(self, checked: bool) -> None:
        self.setText("Map Mode: Create" if checked else "Map Mode: Follow")
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        w = max(
            fm.horizontalAdvance("Map Mode: Follow"),
            fm.horizontalAdvance("Map Mode: Create"),
        )
        return QSize(34 + 6 + w + 16, 26)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(QColor("#58A6FF" if self.isChecked() else "#3A4150"), 1.0))
        p.setBrush(QColor("#263B52" if self.isChecked() else "#252A34"))
        p.drawRoundedRect(outer, 4.0, 4.0)

        track = QRectF(7.0, (self.height() - 14.0) / 2.0, 26.0, 14.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#3B82F6" if self.isChecked() else "#4B5563"))
        p.drawRoundedRect(track, 7.0, 7.0)

        thumb_x = track.right() - 12.0 if self.isChecked() else track.left() + 2.0
        thumb = QRectF(thumb_x, track.top() + 2.0, 10.0, 10.0)
        p.setBrush(QColor("#E6EDF3"))
        p.drawEllipse(thumb)

        text_rect = QRectF(
            track.right() + 6.0,
            0.0,
            self.width() - track.right() - 12.0,
            float(self.height()),
        )
        p.setPen(QColor("#E6EDF3" if self.isChecked() else "#C9D1D9"))
        p.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )


class MapOptionsDialog(QDialog):
    def __init__(self, find_command: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("AutoMap Options")

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Command sent to locate current room:", self))

        self.find_edit = QLineEdit(find_command, self)
        layout.addWidget(self.find_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def find_command(self) -> str:
        return self.find_edit.text().strip()

class RoomEditPane(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("roomEditPane")
        self._obj_id: int | None = None
        self.on_save: Callable[[int, int, str, int, int, int, int, int], None] = (
            lambda *_args: None
        )
        self.on_unlink_exit: Callable[[int], None] = lambda _exit_id: None
        self.on_delete_exit: Callable[[int], None] = lambda _exit_id: None
        self.on_cancel: Callable[[], None] = lambda: None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 8)
        outer.setSpacing(6)

        header = QHBoxLayout()
        self.lbl_title = QLabel("Room Properties", self)
        self.lbl_title.setStyleSheet("color: #E6EDF3; font-weight: bold;")
        self.lbl_id = QLabel("", self)
        self.lbl_id.setStyleSheet("color: #8B949E;")
        header.addWidget(self.lbl_title)
        header.addStretch(1)
        header.addWidget(self.lbl_id)
        outer.addLayout(header)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)

        self.edit_name = QLineEdit(self)
        form.addRow("Name", self.edit_name)

        self.combo_zone = QComboBox(self)
        form.addRow("Zone", self.combo_zone)

        coord_row = QHBoxLayout()
        coord_row.setSpacing(6)
        self.spin_x = QSpinBox(self)
        self.spin_y = QSpinBox(self)
        self.spin_z = QSpinBox(self)
        for spin in (self.spin_x, self.spin_y, self.spin_z):
            spin.setRange(-99999, 99999)
        coord_row.addWidget(QLabel("X:", self))
        coord_row.addWidget(self.spin_x)
        coord_row.addWidget(QLabel("Y:", self))
        coord_row.addWidget(self.spin_y)
        coord_row.addWidget(QLabel("Z:", self))
        coord_row.addWidget(self.spin_z)
        form.addRow("Coords", coord_row)

        flag_row = QHBoxLayout()
        flag_row.setSpacing(12)
        self.chk_no_enter = QCheckBox("NoEnter", self)
        self.chk_is_stub = QCheckBox("IsStub", self)
        flag_row.addWidget(self.chk_no_enter)
        flag_row.addWidget(self.chk_is_stub)
        flag_row.addStretch(1)
        form.addRow("Flags", flag_row)

        outer.addLayout(form)

        outer.addWidget(QLabel("Exits", self))
        self.exits_scroll = QScrollArea(self)
        self.exits_scroll.setWidgetResizable(True)
        self.exits_scroll.setMinimumHeight(140)
        self.exits_container = QWidget()
        self.exits_container.setObjectName("exitsContainer")
        self.exits_layout = QVBoxLayout(self.exits_container)
        self.exits_layout.setContentsMargins(4, 4, 4, 4)
        self.exits_layout.setSpacing(4)
        self.exits_scroll.setWidget(self.exits_container)
        outer.addWidget(self.exits_scroll)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton("Cancel", self)
        self.btn_cancel.clicked.connect(lambda: self.on_cancel())
        self.btn_save = QPushButton("Save", self)
        self.btn_save.setObjectName("roomSaveBtn")
        self.btn_save.clicked.connect(self._emit_save)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_save)
        outer.addLayout(btn_row)

        self.setStyleSheet(
            """
            #roomEditPane {
                background-color: #1E222A;
                border-top: 1px solid #2F3542;
            }
            #roomEditPane QLabel { color: #C9D1D9; }
            #roomEditPane QLineEdit, #roomEditPane QComboBox,
            #roomEditPane QSpinBox, #roomEditPane QScrollArea,
            #roomEditPane #exitsContainer {
                background-color: #252A34;
                color: #E6EDF3;
                border: 1px solid #3A4150;
                border-radius: 4px;
                padding: 2px 6px;
            }        
            #roomEditPane QCheckBox { color: #C9D1D9; }
            #roomEditPane QPushButton {
                background-color: #252A34;
                color: #C9D1D9;
                border: 1px solid #3A4150;
                border-radius: 4px;
                padding: 3px 10px;
            }
            #roomEditPane QPushButton#roomSaveBtn {
                background-color: #263B52;
                color: #E6EDF3;
                border: 1px solid #58A6FF;
            }
            #exitsContainer { background-color: #252A34; }
            """
        )

    def load_room(self, room, zones: list, exits: list) -> None:
        self._obj_id = int(room["ObjID"])
        self.lbl_title.setText(f"Room Properties — #{self._obj_id}")
        self.lbl_id.setText(f"ObjID: {self._obj_id}")
        self.edit_name.setText(str(room["Name"]))

        self.combo_zone.clear()
        selected_idx = 0
        for idx, z in enumerate(zones):
            zid = int(z["ZoneID"])
            self.combo_zone.addItem(str(z["Name"]), zid)
            if zid == int(room["ZoneID"]):
                selected_idx = idx
        self.combo_zone.setCurrentIndex(selected_idx)

        self.spin_x.setValue(int(room["X"]))
        self.spin_y.setValue(int(room["Y"]))
        self.spin_z.setValue(int(room["Z"]))
        self.chk_no_enter.setChecked(bool(room["NoEnter"]))
        self.chk_is_stub.setChecked(bool(room["IsStub"]))

        while self.exits_layout.count():
            item = self.exits_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

        for ex in exits:
            exit_id = int(ex["ExitID"])
            to_id = ex["ToID"]
            dest_text = f"#{int(to_id)}" if to_id is not None else "(unlinked)"
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(QLabel(f"{ex['Dir']}  ->  {dest_text} ({ex['ExitType']})"))
            row.addStretch(1)
            if to_id is not None:
                btn_unlink = QPushButton("Unlink", self.exits_container)
                btn_unlink.clicked.connect(
                    lambda _checked=False, eid=exit_id: self.on_unlink_exit(eid)
                )
                row.addWidget(btn_unlink)
            btn_del = QPushButton("Del", self.exits_container)
            btn_del.clicked.connect(
                lambda _checked=False, eid=exit_id: self.on_delete_exit(eid)
            )
            row.addWidget(btn_del)
            holder = QWidget(self.exits_container)
            holder.setLayout(row)
            self.exits_layout.addWidget(holder)
        self.exits_layout.addStretch(1)

    def _emit_save(self) -> None:
        if self._obj_id is None:
            return
        name = self.edit_name.text().strip()
        if not name:
            return
        zone_id = int(self.combo_zone.currentData())
        self.on_save(
            self._obj_id,
            zone_id,
            name,
            self.spin_x.value(),
            self.spin_y.value(),
            self.spin_z.value(),
            1 if self.chk_no_enter.isChecked() else 0,
            1 if self.chk_is_stub.isChecked() else 0,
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
        self.can_edit: Callable[[], bool] = lambda: False        
        self.snap_to_grid: Callable[[], bool] = lambda: True
        self.on_room_clicked: Callable[[int], None] = lambda _obj_id: None
        self.on_room_double_clicked: Callable[[int], None] = lambda _obj_id: None
        self.on_room_moved: Callable[[int, int, int], None] = (
            lambda _obj_id, _x, _y: None
        )
        self.on_set_location: Callable[[int], None] = lambda _obj_id: None
        self._drag_room_id: int | None = None
        self._drag_start_grid: tuple[int, int] | None = None
        self._drag_ghost = None

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            for item in self._scene.items(scene_pos):
                obj_id = item.data(0)
                if obj_id is not None:
                    self.on_room_double_clicked(int(obj_id))
                    event.accept()
                    return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_room_id is not None and self._drag_ghost is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            half = self.ROOM_SIZE / 2.0
            if self.snap_to_grid():
                gx = round(scene_pos.x() / self.GRID_STEP)
                gy = round(-scene_pos.y() / self.GRID_STEP)
                self._drag_ghost.setRect(
                    gx * self.GRID_STEP - half,
                    -gy * self.GRID_STEP - half,
                    self.ROOM_SIZE,
                    self.ROOM_SIZE,
                )
            else:
                self._drag_ghost.setRect(
                    scene_pos.x() - half,
                    scene_pos.y() - half,
                    self.ROOM_SIZE,
                    self.ROOM_SIZE,
                )
            event.accept()
            return
        super().mouseMoveEvent(event)


    def mousePressEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.can_edit()
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            for item in self._scene.items(scene_pos):
                obj_id = item.data(0)
                if obj_id is not None:
                    self._drag_room_id = int(obj_id)
                    gx = round(scene_pos.x() / self.GRID_STEP)
                    gy = round(-scene_pos.y() / self.GRID_STEP)
                    self._drag_start_grid = (gx, gy)
                    half = self.ROOM_SIZE / 2.0
                    ghost_pen = QPen(QColor("#58A6FF"), 1.5, Qt.PenStyle.DashLine)
                    ghost_brush = QBrush(QColor(88, 166, 255, 50))
                    self._drag_ghost = self._scene.addRect(
                        gx * self.GRID_STEP - half,
                        -gy * self.GRID_STEP - half,
                        self.ROOM_SIZE,
                        self.ROOM_SIZE,
                        ghost_pen,
                        ghost_brush,
                    )
                    self._drag_ghost.setZValue(20)
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    event.accept()
                    return
        super().mousePressEvent(event)


    def mouseReleaseEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_room_id is not None
        ):
            self.unsetCursor()
            if self._drag_ghost is not None:
                self._scene.removeItem(self._drag_ghost)
                self._drag_ghost = None
            scene_pos = self.mapToScene(event.position().toPoint())
            if self.snap_to_grid():
                new_x = round(scene_pos.x() / self.GRID_STEP)
                new_y = round(-scene_pos.y() / self.GRID_STEP)
            else:
                new_x = int(scene_pos.x() / self.GRID_STEP)
                new_y = int(-scene_pos.y() / self.GRID_STEP)
            obj_id = self._drag_room_id
            start = self._drag_start_grid
            self._drag_room_id = None
            self._drag_start_grid = None
            if start is not None:
                if (new_x, new_y) != start:
                    self.on_room_moved(obj_id, new_x, new_y)
                else:
                    self.on_room_clicked(obj_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.pos())
        for item in self._scene.items(scene_pos):
            obj_id = item.data(0)
            if obj_id is not None:
                room_id = int(obj_id)
                menu = QMenu(self)
                menu.setStyleSheet(
                    """
                    QMenu {
                        background-color: #252A34;
                        color: #E6EDF3;
                        border: 1px solid #3A4150;
                        padding: 4px;
                    }
                    QMenu::item {
                        padding: 4px 16px;
                        border-radius: 3px;
                    }
                    QMenu::item:selected {
                        background-color: #263B52;
                        color: #58A6FF;
                    }
                    """
                )
                act_set_loc = menu.addAction("Set as Location")
                act_set_loc.triggered.connect(
                    lambda _checked=False, rid=room_id: self.on_set_location(rid)
                )
                menu.exec(event.globalPos())
                event.accept()
                return
        super().contextMenuEvent(event)

    def render_level(
        self,
        rooms: list,
        exits: list,
        active_room_id: int | None,
        center_on_active: bool = True,
        path_room_ids: set[int] | None = None,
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
        gap = self.GRID_STEP - self.ROOM_SIZE

        for ex in exits:
            from_id = int(ex["FromID"])
            if from_id not in centers:
                continue
            x1, y1 = centers[from_id]
            to_id = ex["ToID"]
            if to_id is not None and int(to_id) in centers:
                x2, y2 = centers[int(to_id)]
                self._scene.addLine(x1, y1, x2, y2, exit_pen)
                continue

            direction = CANONICAL_DIRS.get(str(ex["Dir"]).lower())
            if direction is None:
                continue

            if to_id is not None:
                if direction in DIR_OFFSETS:
                    dx, dy = DIR_OFFSETS[direction]
                    sx, sy = x1 + dx * half, y1 + dy * half
                    tx, ty = sx + dx * gap, sy + dy * gap
                elif direction in ("u", "d"):
                    sx = x1 + (half - 4 if direction == "u" else -half + 4)
                    sy = y1 + (-half + 4 if direction == "u" else half - 4)
                    tx = sx
                    ty = sy - gap if direction == "u" else sy + gap
                else:
                    continue
                grad = QLinearGradient(sx, sy, tx, ty)
                grad.setColorAt(0.0, QColor("#58A6FF"))
                grad.setColorAt(0.4, QColor(88, 166, 255, 190))
                grad.setColorAt(1.0, QColor(88, 166, 255, 25))
                self._scene.addLine(sx, sy, tx, ty, QPen(QBrush(grad), 2.5))
            elif direction in DIR_OFFSETS:
                dx, dy = DIR_OFFSETS[direction]
                tip_dist = self.GRID_STEP * 0.44
                self._scene.addLine(
                    x1 + dx * half,
                    y1 + dy * half,
                    x1 + dx * tip_dist,
                    y1 + dy * tip_dist,
                    stub_pen,
                )
            elif direction in ("u", "d"):
                sx = x1 + (half - 4 if direction == "u" else -half + 4)
                sy = y1 + (-half + 4 if direction == "u" else half - 4)
                self._scene.addLine(sx, sy - 3.5, sx, sy + 3.5, stub_pen)

        room_pen = QPen(QColor("#C9D1D9"), 1.5)
        path_pen = QPen(QColor("#58A6FF"), 2.2)
        active_pen = QPen(QColor("#D4AF37"), 2.5)
        room_brush = QBrush(QColor("#2B303A"))
        path_brush = QBrush(QColor("#243447"))
        active_brush = QBrush(QColor("#3E4C5E"))
        highlighted = path_room_ids or set()

        for room in rooms:
            obj_id = int(room["ObjID"])
            cx, cy = centers[obj_id]
            is_active = obj_id == active_room_id
            is_path = obj_id in highlighted
            pen = active_pen if is_active else (path_pen if is_path else room_pen)
            brush = active_brush if is_active else (path_brush if is_path else room_brush)
            rect_item = self._scene.addRect(
                cx - half,
                cy - half,
                self.ROOM_SIZE,
                self.ROOM_SIZE,
                pen,
                brush,
            )
            rect_item.setData(0, obj_id)
            rect_item.setToolTip(
                f"#{obj_id}: {room['Name']}\n{room['ZoneName']}"
            )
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
                if center_on_active:
                    self.centerOn(cx, cy)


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
        self._pending_reverse: tuple[int, str, int] | None = None
        self.active_room_id: int | None = None
        self.active_zone_id: int | None = None
        self._suppress_queue: bool = False
        self._walk_path_ids: set[int] = set()
        self._remaining_walk_steps: int = 0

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

        tool_layout.addWidget(self.btn_mode)
        tool_layout.addWidget(self.btn_grid_snap)
        tool_layout.addWidget(self.lbl_z_level)
        tool_layout.addWidget(self.btn_room_edit)
        tool_layout.addStretch(1)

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
        layout.addWidget(self.room_editor,1)

    def walk_to(self, target: str, safe: bool = False) -> tuple[bool, str]:
        if self.map_db is None or self.active_room_id is None:
            return False, "No active map or current room."

        pf = Pathfinder(self.map_db)
        target_id, err = pf.resolve_target(target, active_zone_id=self.active_zone_id)
        if target_id is None:
            return False, err

        result = pf.find_path(self.active_room_id, target_id, walk_only=True)
        if not result.ok or result.directions is None:
            return False, result.message

        if safe:
            self._walk_path_ids = set(result.room_ids or [])
            self._remaining_walk_steps = len(result.directions)
            self.render_map()
            for direction in result.directions:
                self.send_command(direction)
            return True, f"[SafeWalk] {result.message}"

        # Fast #walk mode: jump player marker immediately to destination
        self._move_queue.clear()
        self._pending_reverse = None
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
        self._move_queue.clear()
        self._pending_reverse = None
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
    ) -> None:
        if self.map_db is None:
            return
        self.map_db.update_room(obj_id, zone_id, name, x, y, z, no_enter, is_stub)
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

    def queue_command(self, cmd: str) -> None:
        if self._suppress_queue:
            return
        canon = CANONICAL_DIRS.get(cmd.strip().lower())
        if canon is not None:
            self._move_queue.append(canon)

    def handle_output_line(self, plain_text: str) -> None:
        if not self._move_queue:
            return
        lowered = plain_text.lower()
        if any(phrase in lowered for phrase in MOVE_FAIL_PHRASES):
            self._move_queue.popleft()
            if self._remaining_walk_steps > 0:
                self._remaining_walk_steps = 0
                self._walk_path_ids.clear()
                self.render_map()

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
            self.render_map()
            return
        self._allow_initial_exits = False

        pending_rev = self._pending_reverse
        if pending_rev is not None:
            rev_from, rev_dir, rev_to = pending_rev
            if rev_from != self.active_room_id:
                self._pending_reverse = None
            elif rev_dir in walk_exits:
                self.map_db.upsert_exit(
                    rev_from, rev_dir, exit_type="walk", to_id=rev_to
                )
                self._pending_reverse = None

        for canon in walk_exits:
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

        if self._remaining_walk_steps > 0:
            self._remaining_walk_steps -= 1
        elif self._walk_path_ids:
            self._walk_path_ids.clear()
        
        target_id = self.map_db.get_linked_exit_target(
            self.active_room_id, direction
        )
        if target_id is not None:
            self.active_room_id = target_id
            target_room = self.map_db.get_room(target_id)
            if target_room is not None:
                self.active_zone_id = int(target_room["ZoneID"])
            if exits:
                self.record_exits(exits)
            else:
                self.render_map()
            return self.active_room_id

        if not self.btn_mode.isChecked():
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
        self._pending_reverse = (dest_id, REVERSE_DIRS[direction], prev_id)
        self.active_room_id = dest_id
        if exits:
            self.record_exits(exits)
        else:
            self.render_map()
        return self.active_room_id

    def render_map(self, center_on_active: bool = True) -> None:
        if self.map_db is None or self.active_room_id is None:
            self.canvas.render_level([], [], None)
            return
        active_room = self.map_db.get_room(self.active_room_id)
        if active_room is None:
            self.canvas.render_level([], [], None)
            return
        z = int(active_room["Z"])
        self.lbl_z_level.setText(f"Z: {z}")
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

