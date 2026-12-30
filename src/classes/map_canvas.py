import math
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
        self._pen_selected = QPen(
            QColor("#38BDF8"), 2.2, Qt.PenStyle.DashLine
        )
        self._brush_selected = QBrush(QColor("#1E3A5F"))
        self._pen_recording = QPen(QColor("#F85149"), 2.1)
        self._brush_recording = QBrush(QColor("#3D1F24"))
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor("#181A1F")))
        self.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate
        )
        self.can_edit: Callable[[], bool] = lambda: False
        self.can_select: Callable[[], bool] = lambda: False
        self.snap_to_grid: Callable[[], bool] = lambda: True
        self.on_room_clicked: Callable[[int], None] = lambda _obj_id: None
        self.on_room_double_clicked: Callable[[int], None] = lambda _obj_id: None
        self.on_room_moved: Callable[[int, int, int], None] = (
            lambda _obj_id, _x, _y: None
        )
        self.on_rooms_moved: Callable[[list[int], int, int], None] = (
            lambda _obj_ids, _dx, _dy: None
        )
        self.on_set_location: Callable[[int], None] = lambda _obj_id: None
        self._drag_room_id: int | None = None
        self._drag_start_grid: tuple[int, int] | None = None
        self._drag_ghost = None
        self._selected_room_ids: set[int] = set()
        self._group_ghosts: list[tuple[QGraphicsRectItem, QRectF]] = []
        self._marquee_start: QPointF | None = None
        self._marquee_base_selection: set[int] = set()
        self._marquee_rect: QGraphicsRectItem | None = None
        self._has_centered: bool = False
        self._room_items: dict[int, QGraphicsRectItem] = {}
        self._room_custom_styles: dict[int, tuple[str, str]] = {}
        self._custom_brushes: dict[str, QBrush] = {}
        self._custom_pens: dict[str, QPen] = {}
        self._path_room_ids: set[int] = set()
        self._recording_room_ids: set[int] = set()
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

    def _clip_to_room_edge(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> tuple[float, float]:
        """Return the point where the segment (x1, y1)->(x2, y2) exits the room square at (x1, y1)."""
        dx = x2 - x1
        dy = y2 - y1
        if dx == 0.0 and dy == 0.0:
            return x1, y1
        half = self.ROOM_SIZE / 2.0
        scale = half / max(abs(dx), abs(dy))
        return x1 + dx * scale, y1 + dy * scale
    def _get_custom_brush(self, color_str: str) -> QBrush | None:
        if not color_str:
            return None
        if color_str in self._custom_brushes:
            return self._custom_brushes[color_str]
        col = QColor(color_str)
        if not col.isValid():
            return None
        brush = QBrush(col)
        self._custom_brushes[color_str] = brush
        return brush

    def _get_custom_pen(self, color_str: str) -> QPen | None:
        if not color_str:
            return None
        if color_str in self._custom_pens:
            return self._custom_pens[color_str]
        col = QColor(color_str)
        if not col.isValid():
            return None
        pen = QPen(col, 1.8)
        self._custom_pens[color_str] = pen
        return pen

    def _resolve_room_style(self, obj_id: int) -> tuple[QPen, QBrush, float]:
        fill_str, border_str = self._room_custom_styles.get(obj_id, ("", ""))
        custom_brush = self._get_custom_brush(fill_str)
        custom_pen = self._get_custom_pen(border_str)

        if obj_id == self._active_room_id:
            return self._pen_active, (custom_brush or self._brush_active), 8.0
        if obj_id in self._selected_room_ids:
            return self._pen_selected, self._brush_selected, 7.0
        if obj_id in self._recording_room_ids:
            return self._pen_recording, self._brush_recording, 6.0
        if obj_id in self._path_room_ids:
            return self._pen_path, self._brush_path, 5.0
        return (custom_pen or self._pen_normal), (custom_brush or self._brush_normal), 0.0

    def _apply_room_style(self, obj_id: int) -> None:
        rect = self._room_items.get(obj_id)
        if rect is None:
            return
        pen, brush, z_val = self._resolve_room_style(obj_id)
        rect.setPen(pen)
        rect.setBrush(brush)
        rect.setZValue(z_val)

    def clear_selection(self) -> None:
        old_ids = list(self._selected_room_ids)
        self._selected_room_ids.clear()
        for oid in old_ids:
            self._apply_room_style(oid)

    def set_path_highlight(self, path_room_ids: set[int] | None) -> None:
        """Update path highlight styling in-place without rebuilding the scene."""
        new_ids = set(path_room_ids) if path_room_ids else set()
        changed = (self._path_room_ids ^ new_ids) - {self._active_room_id}
        self._path_room_ids = new_ids

        for obj_id in changed:
            self._apply_room_style(obj_id)

    def set_recording_highlight(self, room_ids: set[int] | list[int] | None) -> None:
        """Update live path-recording room trail in-place without rebuilding the scene."""
        new_ids = set(room_ids) if room_ids else set()
        changed = (self._recording_room_ids ^ new_ids) - {self._active_room_id}
        self._recording_room_ids = new_ids
        for obj_id in changed:
            self._apply_room_style(obj_id)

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
            if abs(grid_x - wx) > 30 or abs(grid_y - wy) > 14:
                return False

        new_rect = self._room_items.get(new_active_id)
        if new_rect is None:
            return False

        old_id = self._active_room_id
        self._active_room_id = new_active_id
        if old_id is not None and old_id != new_active_id:
            self._apply_room_style(old_id)
        self._apply_room_style(new_active_id)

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
    
    def add_room_incremental(
        self,
        obj_id: int,
        grid_x: int,
        grid_y: int,
        room_name: str,
        zone_name: str,
        from_room_id: int | None = None,
        fill_color: str = "",
        border_color: str = "",
        center_on_active: bool = True,
    ) -> bool:
        """Append a single newly created room and exit line without rebuilding the scene."""
        if obj_id in self._room_items or not self._room_items:
            return False
        if self._window_center is not None:
            wx, wy = self._window_center
            if abs(grid_x - wx) > 30 or abs(grid_y - wy) > 30:
                return False

        cx = grid_x * self.GRID_STEP
        cy = -grid_y * self.GRID_STEP
        half = self.ROOM_SIZE / 2.0

        if fill_color or border_color:
            self._room_custom_styles[obj_id] = (fill_color, border_color)

        if from_room_id is not None and from_room_id in self._room_items:
            from_rect = self._room_items[from_room_id].rect()
            fx, fy = from_rect.center().x(), from_rect.center().y()
            sx, sy = self._clip_to_room_edge(fx, fy, cx, cy)
            ex_x, ex_y = self._clip_to_room_edge(cx, cy, fx, fy)
            exit_pen = QPen(QColor("#8B949E"), 2.0)
            self._scene.addLine(sx, sy, ex_x, ex_y, exit_pen)

        pen, brush, z_val = self._resolve_room_style(obj_id)
        rect_item = self._scene.addRect(
            cx - half,
            cy - half,
            self.ROOM_SIZE,
            self.ROOM_SIZE,
            pen,
            brush,
        )
        rect_item.setZValue(z_val)
        rect_item.setData(0, obj_id)
        rect_item.setToolTip(f"#{obj_id}: {room_name}\n{zone_name}")
        self._room_items[obj_id] = rect_item

        return self.move_active_marker(
            obj_id, grid_x, grid_y, center_on_active=center_on_active
        )

    def update_room_visual(
        self,
        obj_id: int,
        room_name: str,
        zone_name: str,
        fill_color: str = "",
        border_color: str = "",
    ) -> bool:
        """Update tooltip and custom colors of an already-rendered room in-place."""
        rect = self._room_items.get(obj_id)
        if rect is None:
            return False
        if fill_color or border_color:
            self._room_custom_styles[obj_id] = (fill_color, border_color)
        else:
            self._room_custom_styles.pop(obj_id, None)
        rect.setToolTip(f"#{obj_id}: {room_name}\n{zone_name}")
        self._apply_room_style(obj_id)
        return True

    def add_room_exits_incremental(
        self, obj_id: int, directions: list[str]
    ) -> bool:
        """Draw unlinked cardinal exit stubs for a single newly created room in-place."""
        rect = self._room_items.get(obj_id)
        if rect is None:
            return False
        cx = rect.rect().center().x()
        cy = rect.rect().center().y()
        half = self.ROOM_SIZE / 2.0
        tip_dist = self.GRID_STEP * 0.44
        stub_pen = QPen(QColor("#D4AF37"), 1.5)
        stub_path = QPainterPath()

        for raw_dir in directions:
            d = CANONICAL_DIRS.get(raw_dir.lower())
            if d in DIR_OFFSETS:
                dx, dy = DIR_OFFSETS[d]
                stub_path.moveTo(cx + dx * half, cy + dy * half)
                stub_path.lineTo(cx + dx * tip_dist, cy + dy * tip_dist)

        if not stub_path.isEmpty():
            self._scene.addPath(stub_path, stub_pen)
        return True

    def _add_oneway_arrow(
        self,
        sx: float,
        sy: float,
        ex_x: float,
        ex_y: float,
        is_cross_zone: bool = False,
    ) -> None:
        """Draw a muted purple one-way exit shaft and directional arrowhead pointing to (ex_x, ex_y)."""
        dx = ex_x - sx
        dy = ex_y - sy
        length = math.hypot(dx, dy)
        if length < 1e-3:
            return
        ux, uy = dx / length, dy / length
        px, py = -uy, ux

        head_len = min(7.5, length * 0.48)
        head_half_w = 4.2
        base_x = ex_x - ux * head_len
        base_y = ex_y - uy * head_len

        oneway_fill = QColor("#6E568A")
        shaft_pen = QPen(oneway_fill, 2.0)
        self._scene.addLine(sx, sy, base_x, base_y, shaft_pen)

        poly = QPolygonF(
            [
                QPointF(ex_x, ex_y),
                QPointF(base_x + px * head_half_w, base_y + py * head_half_w),
                QPointF(base_x - px * head_half_w, base_y - py * head_half_w),
            ]
        )
        border_color = QColor("#4A7FB5") if is_cross_zone else QColor("#9D8BB5")
        head_pen = QPen(border_color, 1.0 if is_cross_zone else 0.7)
        head_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        head_brush = QBrush(oneway_fill)
        head_item = self._scene.addPolygon(poly, head_pen, head_brush)
        head_item.setZValue(4)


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

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and (
            self._selected_room_ids or self._marquee_rect is not None
        ):
            self._cleanup_drag_visuals()
            self.clear_selection()
            event.accept()
            return
        super().keyPressEvent(event)

    def _cleanup_drag_visuals(self) -> None:
        if self._drag_ghost is not None:
            self._scene.removeItem(self._drag_ghost)
            self._drag_ghost = None
        for ghost, _orig in self._group_ghosts:
            self._scene.removeItem(ghost)
        self._group_ghosts.clear()
        if self._marquee_rect is not None:
            self._scene.removeItem(self._marquee_rect)
            self._marquee_rect = None
        self._marquee_start = None
        self._drag_room_id = None
        self._drag_start_grid = None
        self.unsetCursor()
    def mouseMoveEvent(self, event) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        if self._marquee_start is not None and self._marquee_rect is not None:
            sel_rect = QRectF(self._marquee_start, scene_pos).normalized()
            self._marquee_rect.setRect(sel_rect)
            hit_ids: set[int] = set()
            for oid, item in self._room_items.items():
                if sel_rect.intersects(item.rect()):
                    hit_ids.add(oid)
            new_sel = self._marquee_base_selection | hit_ids
            if new_sel != self._selected_room_ids:
                changed = self._selected_room_ids ^ new_sel
                self._selected_room_ids = new_sel
                for oid in changed:
                    self._apply_room_style(oid)
            event.accept()
            return

        if self._drag_room_id is not None and self._drag_start_grid is not None:
            gx = round(scene_pos.x() / self.GRID_STEP)
            gy = round(-scene_pos.y() / self.GRID_STEP)
            dx = gx - self._drag_start_grid[0]
            dy = gy - self._drag_start_grid[1]
            if self._group_ghosts:
                off_x = dx * self.GRID_STEP
                off_y = -dy * self.GRID_STEP
                for ghost, orig_rect in self._group_ghosts:
                    ghost.setRect(orig_rect.translated(off_x, off_y))
            elif self._drag_ghost is not None:
                half = self.ROOM_SIZE / 2.0
                if self.snap_to_grid():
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
        if event.button() == Qt.MouseButton.LeftButton and (
            self.can_edit() or self.can_select()
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            clicked_id: int | None = None
            for item in self._scene.items(scene_pos):
                obj_id = item.data(0)
                if obj_id is not None:
                    clicked_id = int(obj_id)
                    break

            shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if clicked_id is not None:
                if self.can_select() and shift_held:
                    if clicked_id in self._selected_room_ids:
                        self._selected_room_ids.remove(clicked_id)
                    else:
                        self._selected_room_ids.add(clicked_id)
                    self._apply_room_style(clicked_id)
                    event.accept()
                    return
                self._drag_room_id = clicked_id
                gx = round(scene_pos.x() / self.GRID_STEP)
                gy = round(-scene_pos.y() / self.GRID_STEP)
                self._drag_start_grid = (gx, gy)
                ghost_pen = QPen(QColor("#58A6FF"), 1.5, Qt.PenStyle.DashLine)
                ghost_brush = QBrush(QColor(88, 166, 255, 50))

                if (
                    clicked_id in self._selected_room_ids
                    and len(self._selected_room_ids) > 1
                ):
                    self._group_ghosts.clear()
                    for oid in self._selected_room_ids:
                        r_item = self._room_items.get(oid)
                        if r_item is not None:
                            orig = r_item.rect()
                            g = self._scene.addRect(orig, ghost_pen, ghost_brush)
                            g.setZValue(20)
                            self._group_ghosts.append((g, orig))
                else:
                    if clicked_id not in self._selected_room_ids:
                        self.clear_selection()
                    half = self.ROOM_SIZE / 2.0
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

            if self.can_select():
                if not shift_held:
                    self.clear_selection()
                self._marquee_base_selection = set(self._selected_room_ids)
                self._marquee_start = scene_pos
                box_pen = QPen(QColor("#58A6FF"), 1.5, Qt.PenStyle.DashLine)
                box_brush = QBrush(QColor(88, 166, 255, 35))
                self._marquee_rect = self._scene.addRect(
                    QRectF(scene_pos, scene_pos), box_pen, box_brush
                )
                self._marquee_rect.setZValue(25)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._marquee_rect is not None:
                self._cleanup_drag_visuals()
                event.accept()
                return

            if self._drag_room_id is not None:
                scene_pos = self.mapToScene(event.position().toPoint())
                if self.snap_to_grid():
                    new_x = round(scene_pos.x() / self.GRID_STEP)
                    new_y = round(-scene_pos.y() / self.GRID_STEP)
                else:
                    new_x = int(scene_pos.x() / self.GRID_STEP)
                    new_y = int(-scene_pos.y() / self.GRID_STEP)
                obj_id = self._drag_room_id
                start = self._drag_start_grid
                was_group = bool(self._group_ghosts)
                selected_copy = list(self._selected_room_ids)
                self._cleanup_drag_visuals()
                if start is not None:
                    dx = new_x - start[0]
                    dy = new_y - start[1]
                    if (dx, dy) != (0, 0):
                        if was_group and len(selected_copy) > 1:
                            self.on_rooms_moved(selected_copy, dx, dy)
                        else:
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
        self._drag_ghost = None
        self._group_ghosts.clear()
        self._marquee_rect = None
        self._marquee_start = None
        self._scene.clear()
        self._room_items.clear()
        self._room_custom_styles.clear()
        self._player_marker = None
        self._active_room_id = active_room_id
        self._window_center = None
        self._path_room_ids = set(path_room_ids) if path_room_ids else set()
        if not rooms:
            return

        if active_room_id is not None:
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
                if len(rooms) > 150:
                    window = 24
                    rooms = [
                        r
                        for r in rooms
                        if abs(int(r["X"]) - ax) <= window
                        and abs(int(r["Y"]) - ay) <= window
                    ]

        half = self.ROOM_SIZE / 2.0
        centers: dict[int, tuple[float, float]] = {}
        room_zones: dict[int, int] = {}
        for room in rooms:
            obj_id = int(room["ObjID"])
            cx = int(room["X"]) * self.GRID_STEP
            cy = -int(room["Y"]) * self.GRID_STEP
            centers[obj_id] = (cx, cy)
            room_zones[obj_id] = int(room["ZoneID"])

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
        drawn_directed: set[tuple[int, int]] = set()

        for ex in exits:
            from_id = int(ex["FromID"])
            if from_id not in centers:
                continue

            direction = CANONICAL_DIRS.get(str(ex["Dir"]).lower())
            if direction in ("u", "d"):
                vertical_exits.setdefault(from_id, {})[direction] = ex
                continue

            keys = ex.keys() if hasattr(ex, "keys") else ()
            is_two_way = bool(ex["IsTwoWay"]) if "IsTwoWay" in keys else True
            dest_zone = ex["DestZoneID"] if "DestZoneID" in keys else None
            to_id = ex["ToID"]
            is_cross_zone = (
                to_id is not None
                and dest_zone is not None
                and int(dest_zone) != room_zones.get(from_id)
            )

            x1, y1 = centers[from_id]
            if to_id is not None:
                to_int = int(to_id)
                if to_int in centers:
                    x2, y2 = centers[to_int]
                    sx, sy = self._clip_to_room_edge(x1, y1, x2, y2)
                    ex_x, ex_y = self._clip_to_room_edge(x2, y2, x1, y1)
                    if is_two_way:
                        pair = (from_id, to_int) if from_id < to_int else (to_int, from_id)
                        if pair not in drawn_pairs:
                            drawn_pairs.add(pair)
                            exit_path.moveTo(sx, sy)
                            exit_path.lineTo(ex_x, ex_y)
                    else:
                        edge_key = (from_id, to_int)
                        if edge_key not in drawn_directed:
                            drawn_directed.add(edge_key)
                            self._add_oneway_arrow(
                                sx, sy, ex_x, ex_y, is_cross_zone=is_cross_zone
                            )
                    continue

            if direction is None or direction not in DIR_OFFSETS:
                continue

            dx, dy = DIR_OFFSETS[direction]
            if to_id is not None:
                sx, sy = x1 + dx * half, y1 + dy * half
                tx, ty = sx + dx * gap, sy + dy * gap
                if not is_two_way:
                    self._add_oneway_arrow(
                        sx, sy, tx, ty, is_cross_zone=is_cross_zone
                    )
                else:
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

        for room in rooms:
            obj_id = int(room["ObjID"])
            room_zone_id = int(room["ZoneID"])
            cx, cy = centers[obj_id]
            keys = room.keys() if hasattr(room, "keys") else ()
            fill_str = str(room["RoomGraphic"] or "") if "RoomGraphic" in keys else ""
            border_str = (
                str(room["RoomGraphicBorder"] or "")
                if "RoomGraphicBorder" in keys
                else ""
            )
            if fill_str or border_str:
                self._room_custom_styles[obj_id] = (fill_str, border_str)

            pen, brush, z_val = self._resolve_room_style(obj_id)
            rect_item = self._scene.addRect(
                cx - half,
                cy - half,
                self.ROOM_SIZE,
                self.ROOM_SIZE,
                pen,
                brush,
            )
            rect_item.setZValue(z_val)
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

            if obj_id == active_room_id:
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
        
