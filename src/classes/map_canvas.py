from collections.abc import Callable
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsRectItem,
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
        self.setViewport(QOpenGLWidget())
        self._pen_normal = QPen(QColor("#C9D1D9"), 1.5)
        self._brush_normal = QBrush(QColor("#2B303A"))
        self._pen_path = QPen(QColor("#58A6FF"), 2.2)
        self._brush_path = QBrush(QColor("#243447"))
        self._pen_active = QPen(QColor("#D4AF37"), 2.5)
        self._brush_active = QBrush(QColor("#3E4C5E"))
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor("#181A1F")))
        self.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate
        )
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
        self._room_items: dict[int, QGraphicsRectItem] = {}
        self._path_room_ids: set[int] = set()
        self._active_room_id: int | None = None
        self._window_center: tuple[int, int] | None = None
        self._player_marker: QGraphicsEllipseItem | None = None
        self._cam_anim = QVariantAnimation(self)
        self._cam_anim.setDuration(115)
        self._cam_anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._cam_anim.valueChanged.connect(self._on_cam_step)

    def _on_cam_step(self, value) -> None:
        if isinstance(value, QPointF):
            self.centerOn(value)

    def set_path_highlight(self, path_room_ids: set[int] | None) -> None:
        """Update path highlight styling in-place without rebuilding the scene."""
        new_ids = set(path_room_ids) if path_room_ids else set()
        changed = (self._path_room_ids ^ new_ids) - {self._active_room_id}
        self._path_room_ids = new_ids

        for obj_id in changed:
            rect = self._room_items.get(obj_id)
            if rect is None:
                continue
            if obj_id in new_ids:
                rect.setPen(self._pen_path)
                rect.setBrush(self._brush_path)
                rect.setZValue(5)
            else:
                rect.setPen(self._pen_normal)
                rect.setBrush(self._brush_normal)
                rect.setZValue(0)

    def move_active_marker(
        self,
        new_active_id: int,
        grid_x: int,
        grid_y: int,
        center_on_active: bool = True,
    ) -> bool:
        """Fast-path marker move on the already-rendered level without rebuilding scene."""
        if self._window_center is not None:
            wx, wy = self._window_center
            if abs(grid_x - wx) > 75 or abs(grid_y - wy) > 75:
                return False

        new_rect = self._room_items.get(new_active_id)
        if new_rect is None:
            return False

        old_id = self._active_room_id
        if old_id is not None and old_id != new_active_id:
            old_rect = self._room_items.get(old_id)
            if old_rect is not None:
                is_path = old_id in self._path_room_ids
                old_rect.setPen(self._pen_path if is_path else self._pen_normal)
                old_rect.setBrush(self._brush_path if is_path else self._brush_normal)
                old_rect.setZValue(5 if is_path else 0)

        new_rect.setPen(self._pen_active)
        new_rect.setBrush(self._brush_active)
        new_rect.setZValue(8)
        self._active_room_id = new_active_id

        new_rect.setPen(QPen(QColor("#D4AF37"), 2.5))
        new_rect.setBrush(QBrush(QColor("#3E4C5E")))
        new_rect.setZValue(8)
        self._active_room_id = new_active_id

        cx = grid_x * self.GRID_STEP
        cy = -grid_y * self.GRID_STEP
        marker_r = 5.0
        if self._player_marker is None:
            self._player_marker = self._scene.addEllipse(
                cx - marker_r,
                cy - marker_r,
                marker_r * 2.0,
                marker_r * 2.0,
                QPen(QColor("#181A1F"), 1.2),
                QBrush(QColor("#3B82F6")),
            )
            self._player_marker.setZValue(10)
        else:
            self._player_marker.setRect(
                cx - marker_r,
                cy - marker_r,
                marker_r * 2.0,
                marker_r * 2.0,
            )

        if center_on_active:
            self.smooth_center_on(cx, cy, animate=True)
        return True

    def _add_vertical_indicator(
        self,
        cx: float,
        cy: float,
        direction: str,
        ex,
        room_zone_id: int,
        obj_id: int,
        tooltip: str,
    ) -> None:
        """Draw a corner chevron for two-way/unlinked, or a stemmed arrow for one-way."""
        half = self.ROOM_SIZE / 2.0
        pad = 1.6
        to_id = ex["ToID"]
        keys = ex.keys() if hasattr(ex, "keys") else ()
        is_two_way = bool(ex["IsTwoWay"]) if "IsTwoWay" in keys else True
        dest_zone = ex["DestZoneID"] if "DestZoneID" in keys else None
        is_cross_zone = (
            to_id is not None
            and dest_zone is not None
            and int(dest_zone) != room_zone_id
        )
        is_one_way = to_id is not None and not is_two_way

        if is_one_way:
            head_w = 8.0
            head_h = 4.6
            stem_w = 2.6
            stem_h = 3.8
            half_head = head_w / 2.0
            half_stem = stem_w / 2.0

            if direction == "u":
                mid_x = cx + half - pad - half_head
                top_y = cy - half + pad
                neck_y = top_y + head_h
                bot_y = neck_y + stem_h
                poly = QPolygonF(
                    [
                        QPointF(mid_x, top_y),
                        QPointF(mid_x + half_head, neck_y),
                        QPointF(mid_x + half_stem, neck_y),
                        QPointF(mid_x + half_stem, bot_y),
                        QPointF(mid_x - half_stem, bot_y),
                        QPointF(mid_x - half_stem, neck_y),
                        QPointF(mid_x - half_head, neck_y),
                    ]
                )
            else:
                mid_x = cx - half + pad + half_head
                bot_y = cy + half - pad
                neck_y = bot_y - head_h
                top_y = neck_y - stem_h
                poly = QPolygonF(
                    [
                        QPointF(mid_x, bot_y),
                        QPointF(mid_x + half_head, neck_y),
                        QPointF(mid_x + half_stem, neck_y),
                        QPointF(mid_x + half_stem, top_y),
                        QPointF(mid_x - half_stem, top_y),
                        QPointF(mid_x - half_stem, neck_y),
                        QPointF(mid_x - half_head, neck_y),
                    ]
                )
            border_color = QColor("#58A6FF") if is_cross_zone else QColor("#E9D5FF")
            pen = QPen(border_color, 1.1 if is_cross_zone else 0.8)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            brush = QBrush(QColor("#9333EA"))
        else:
            tri_w = 8.0
            tri_h = 6.2
            if direction == "u":
                right = cx + half - pad
                top = cy - half + pad
                poly = QPolygonF(
                    [
                        QPointF(right - tri_w, top + tri_h),
                        QPointF(right, top + tri_h),
                        QPointF(right - tri_w / 2.0, top),
                    ]
                )
            else:
                left = cx - half + pad
                bottom = cy + half - pad
                poly = QPolygonF(
                    [
                        QPointF(left, bottom - tri_h),
                        QPointF(left + tri_w, bottom - tri_h),
                        QPointF(left + tri_w / 2.0, bottom),
                    ]
                )

            if to_id is None:
                pen = QPen(QColor("#D4AF37"), 1.3)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                brush = QBrush(Qt.BrushStyle.NoBrush)
            elif is_cross_zone:
                pen = QPen(QColor("#58A6FF"), 1.3)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                brush = QBrush(QColor("#E6EDF3"))
            else:
                pen = QPen(Qt.PenStyle.NoPen)
                brush = QBrush(QColor("#E6EDF3"))

        item = self._scene.addPolygon(poly, pen, brush)
        item.setZValue(9)
        item.setData(0, obj_id)
        item.setToolTip(tooltip)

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
        if event.button() == Qt.MouseButton.LeftButton and self.can_edit():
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
        self._scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self._scene.clear()
        self._room_items.clear()
        self._player_marker = None
        self._active_room_id = active_room_id
        self._window_center = None
        self._path_room_ids = set(path_room_ids) if path_room_ids else set()
        if not rooms:
            return

        if active_room_id is not None and len(rooms) > 400:
            active_coords = next(
                (
                    (int(r["X"]), int(r["Y"]))
                    for r in rooms
                    if int(r["ObjID"]) == active_room_id
                ),
                None,
            )
            if active_coords is not None:
                ax, ay = active_coords
                self._window_center = (ax, ay)
                window = 120
                rooms = [
                    r
                    for r in rooms
                    if abs(int(r["X"]) - ax) <= window
                    and abs(int(r["Y"]) - ay) <= window
                ]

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
        tip_dist = self.GRID_STEP * 0.44
        vertical_exits: dict[int, dict[str, object]] = {}

        exit_path = QPainterPath()
        stub_path = QPainterPath()
        drawn_pairs: set[tuple[int, int]] = set()

        for ex in exits:
            from_id = int(ex["FromID"])
            if from_id not in centers:
                continue

            direction = CANONICAL_DIRS.get(str(ex["Dir"]).lower())
            if direction in ("u", "d"):
                vertical_exits.setdefault(from_id, {})[direction] = ex
                continue

            x1, y1 = centers[from_id]
            to_id = ex["ToID"]
            if to_id is not None:
                to_int = int(to_id)
                if to_int in centers:
                    pair = (from_id, to_int) if from_id < to_int else (to_int, from_id)
                    if pair not in drawn_pairs:
                        drawn_pairs.add(pair)
                        x2, y2 = centers[to_int]
                        exit_path.moveTo(x1, y1)
                        exit_path.lineTo(x2, y2)
                    continue

            if direction is None or direction not in DIR_OFFSETS:
                continue

            dx, dy = DIR_OFFSETS[direction]
            if to_id is not None:
                sx, sy = x1 + dx * half, y1 + dy * half
                tx, ty = sx + dx * gap, sy + dy * gap
                grad = QLinearGradient(sx, sy, tx, ty)
                grad.setColorAt(0.0, QColor("#58A6FF"))
                grad.setColorAt(0.4, QColor(88, 166, 255, 190))
                grad.setColorAt(1.0, QColor(88, 166, 255, 25))
                self._scene.addLine(sx, sy, tx, ty, QPen(QBrush(grad), 2.5))
            else:
                stub_path.moveTo(x1 + dx * half, y1 + dy * half)
                stub_path.lineTo(x1 + dx * tip_dist, y1 + dy * tip_dist)

        if not exit_path.isEmpty():
            self._scene.addPath(exit_path, exit_pen)
        if not stub_path.isEmpty():
            self._scene.addPath(stub_path, stub_pen)

        room_pen = QPen(QColor("#C9D1D9"), 1.5)
        path_pen = QPen(QColor("#58A6FF"), 2.2)
        active_pen = QPen(QColor("#D4AF37"), 2.5)
        room_brush = QBrush(QColor("#2B303A"))
        path_brush = QBrush(QColor("#243447"))
        active_brush = QBrush(QColor("#3E4C5E"))
        highlighted = self._path_room_ids

        for room in rooms:
            obj_id = int(room["ObjID"])
            room_zone_id = int(room["ZoneID"])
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
            self._room_items[obj_id] = rect_item
            tag_line = f" [{room['RoomID']}]" if room["RoomID"] else ""
            tooltip = f"#{obj_id}{tag_line}: {room['RoomName']}\n{room['ZoneName']}"
            rect_item.setToolTip(tooltip)

            room_verts = vertical_exits.get(obj_id)
            if room_verts:
                for v_dir in ("u", "d"):
                    if v_dir in room_verts:
                        self._add_vertical_indicator(
                            cx,
                            cy,
                            v_dir,
                            room_verts[v_dir],
                            room_zone_id,
                            obj_id,
                            tooltip,
                        )

            if is_active:
                rect_item.setZValue(8)
                marker_r = 5.0
                player_pen = QPen(QColor("#181A1F"), 1.2)
                player_brush = QBrush(QColor("#3B82F6"))
                self._player_marker = self._scene.addEllipse(
                    cx - marker_r,
                    cy - marker_r,
                    marker_r * 2.0,
                    marker_r * 2.0,
                    player_pen,
                    player_brush,
                )
                self._player_marker.setZValue(10)
                if center_on_active:
                    self.smooth_center_on(cx, cy, animate=True)
            elif is_path:
                rect_item.setZValue(5)
