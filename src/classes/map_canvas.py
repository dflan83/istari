from collections.abc import Callable
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsView,
    QMenu,
    QWidget,
)

from src.classes.map_constants import CANONICAL_DIRS, DIR_OFFSETS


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
        self._has_centered: bool = False
        self._cam_anim = QVariantAnimation(self)
        self._cam_anim.setDuration(140)
        self._cam_anim.setEasingCurve(QEasingCurve.Type.OutQuad)
        self._cam_anim.valueChanged.connect(self._on_cam_step)

    def _on_cam_step(self, value) -> None:
        if isinstance(value, QPointF):
            self.centerOn(value)

    def smooth_center_on(self, cx: float, cy: float, *, animate: bool = True) -> None:
        target = QPointF(cx, cy)
        if not animate or not self._has_centered:
            self._cam_anim.stop()
            self.centerOn(target)
            self._has_centered = True
            return
        current = self.mapToScene(self.viewport().rect().center())
        if (current - target).manhattanLength() < 1.0:
            return
        self._cam_anim.stop()
        self._cam_anim.setStartValue(current)
        self._cam_anim.setEndValue(target)
        self._cam_anim.start()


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

        xs = [pt[0] for pt in centers.values()]
        ys = [pt[1] for pt in centers.values()]
        pad = 2000.0
        self._scene.setSceneRect(
            QRectF(
                min(xs) - pad,
                min(ys) - pad,
                (max(xs) - min(xs)) + pad * 2.0,
                (max(ys) - min(ys)) + pad * 2.0,
            )
        )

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
            tag_line = f" [{room['RoomID']}]" if room["RoomID"] else ""
            rect_item.setToolTip(
                f"#{obj_id}{tag_line}: {room['RoomName']}\n{room['ZoneName']}"
            )
            if is_active:
                rect_item.setZValue(8)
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
                    self.smooth_center_on(cx, cy, animate=True)
            elif is_path:
                rect_item.setZValue(5)


