from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)


class MapWindow(QMainWindow):
    def __init__(self, map_db, send_command, parent=None):
        super().__init__(parent)
        self.map_db = map_db
        self.send_command = send_command
        self._pending_zone: str | None = None
        self.active_room_id: int | None = None

        self.setWindowTitle("Map")

        file_menu = self.menuBar().addMenu("&File")
        self.act_new = file_menu.addAction("&New Map...")
        self.act_new.triggered.connect(self.start_new_map)
        file_menu.addSeparator()
        self.act_close = file_menu.addAction("&Close")
        self.act_close.triggered.connect(self.close)

        self.options_menu = self.menuBar().addMenu("&Options")

        central = QWidget(self)
        layout = QVBoxLayout(central)

        find_row = QHBoxLayout()
        find_label = QLabel("#FIND command", central)
        self.find_input = QLineEdit(central)
        self.find_input.setClearButtonEnabled(True)
        find_label.setBuddy(self.find_input)

        find_row.addWidget(find_label)
        find_row.addWidget(self.find_input)
        layout.addLayout(find_row)
        layout.addStretch()
        self.setCentralWidget(central)

    def start_new_map(self) -> None:
        zone_name, ok = QInputDialog.getText(self, "New Map", "Zone name:")
        zone_name = zone_name.strip()
        if not ok or not zone_name:
            return

        self._pending_zone = zone_name
        cmd = self.find_input.text().strip() or "#FIND"
        self.send_command(cmd)

    def cancel_pending_new_map(self) -> None:
        self._pending_zone = None

    def on_room_updated(self, short_desc: str) -> int | None:
        if self._pending_zone is None:
            return None

        short_desc = short_desc.strip()
        if not short_desc:
            return None

        zone_name = self._pending_zone
        self._pending_zone = None
        self.active_room_id = self.map_db.seed_initial_room(
            zone_name, short_desc
        )
        return self.active_room_id
