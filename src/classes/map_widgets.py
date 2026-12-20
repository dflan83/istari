from collections.abc import Callable
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class ModeToggle(QAbstractButton):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText("Follow")
        self.toggled.connect(self._update_label)

    def _update_label(self, checked: bool) -> None:
        self.setText("Create" if checked else "Follow")
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        w = max(
            fm.horizontalAdvance("Follow"),
            fm.horizontalAdvance("Create"),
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
    def __init__(
        self,
        find_command: str,
        auto_color_rooms: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Automapper Options")
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("Find command:", self))
        self.edit_find = QLineEdit(find_command, self)
        row.addWidget(self.edit_find, 1)
        layout.addLayout(row)

        self.chk_auto_color = QCheckBox(
            "Auto fill color based on room name", self
        )
        self.chk_auto_color.setChecked(auto_color_rooms)
        layout.addWidget(self.chk_auto_color)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def find_command(self) -> str:
        return self.edit_find.text()

    def auto_color_rooms(self) -> bool:
        return self.chk_auto_color.isChecked()



class RoomEditPane(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("roomEditPane")
        self._obj_id: int | None = None
        self.on_save: Callable[..., None] = lambda *_args: None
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

        self.edit_room_id = QLineEdit(self)
        self.edit_room_id.setPlaceholderText("Optional landmark tag (e.g. bree_bank)")
        form.addRow("RoomID", self.edit_room_id)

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

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        self.spin_cost = QDoubleSpinBox(self)
        self.spin_cost.setRange(0.0, 99999.0)
        self.spin_cost.setDecimals(1)
        self.spin_cost.setSingleStep(1.0)
        self.edit_type = QLineEdit(self)
        self.edit_type.setPlaceholderText("shop, inn, bank...")
        self.combo_align = QComboBox(self)
        self.combo_align.setEditable(True)
        self.combo_align.addItems(["neutral", "moral", "evil"])
        meta_row.addWidget(QLabel("Cost:", self))
        meta_row.addWidget(self.spin_cost)
        meta_row.addWidget(QLabel("Type:", self))
        meta_row.addWidget(self.edit_type)
        meta_row.addWidget(QLabel("Align:", self))
        meta_row.addWidget(self.combo_align)
        form.addRow("Meta", meta_row)

        self.edit_note = QLineEdit(self)
        self.edit_note.setPlaceholderText("Optional room note...")
        form.addRow("Note", self.edit_note)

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
        self.exits_scroll.setMinimumHeight(110)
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
            #roomEditPane QSpinBox, #roomEditPane QDoubleSpinBox,
            #roomEditPane QScrollArea, #roomEditPane #exitsContainer {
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
        self.edit_name.setText(str(room["RoomName"]))
        self.edit_room_id.setText(str(room["RoomID"] or ""))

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
        self.spin_cost.setValue(float(room["RoomCost"] or 0.0))
        self.edit_type.setText(str(room["RoomType"] or ""))
        self.combo_align.setCurrentText(str(room["RoomAlign"] or "neutral"))
        self.edit_note.setText(str(room["RoomNote"] or ""))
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
            cmd_tag = f" [{ex['ExitCommand']}]" if ex["ExitCommand"] else ""
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(
                QLabel(f"{ex['Dir']}{cmd_tag}  ->  {dest_text} ({ex['ExitType']})")
            )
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
            self.edit_room_id.text().strip(),
            self.spin_cost.value(),
            self.edit_note.text().strip(),
            self.edit_type.text().strip(),
            self.combo_align.currentText().strip() or "neutral",
        )
