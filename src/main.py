from pathlib import Path
import sys
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QActionGroup, QColor, QFont, QIntValidator, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QRadioButton,
    QStyle,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.classes.alias import AliasManager
from src.classes.ansi import AnsiParser
from src.classes.automap import AutoMapPanel
from src.classes.classes import ClassManager
from src.classes.cmdparser import CmdParser
from src.classes.history import HistoryLineEdit
from src.classes.telnet import MudThread
from src.classes.theme import DARK_SLATE, THEMES, Theme
from src.classes.trigger import TriggerManager


class TitleBar(QWidget):
    def __init__(self, parent: QMainWindow):
        super().__init__(parent)
        self.setObjectName("titleBar")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.window().toggleMaximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class OptionsDialog(QDialog):
    def __init__(
        self,
        clear_on_send: bool,
        buffer_lines: int,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Options")

        self.clearOnSendRadio = QRadioButton("Clear command line on send", self)
        self.clearOnSendRadio.setAutoExclusive(False)
        self.clearOnSendRadio.setChecked(clear_on_send)

        bufferRow = QHBoxLayout()
        bufferLabel = QLabel("# of lines to keep in buffer:", self)
        self.bufferLinesEdit = QLineEdit(str(buffer_lines), self)
        self.bufferLinesEdit.setValidator(QIntValidator(1, 10000, self))
        bufferRow.addWidget(bufferLabel)
        bufferRow.addWidget(self.bufferLinesEdit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.clearOnSendRadio)
        layout.addLayout(bufferRow)
        layout.addWidget(buttons)

    def clear_on_send(self) -> bool:
        return self.clearOnSendRadio.isChecked()

    def buffer_lines(self) -> int:
        text = self.bufferLinesEdit.text().strip()
        if not text:
            return 1
        return max(1, min(10000, int(text)))

class MudClient(QMainWindow):
    commandEntered = Signal(str)

    def __init__(
        self,
        host: str,
        port: int,
        aliases_dir: Path | None = None,
        theme: Theme = DARK_SLATE,
    ):
        super().__init__()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.host = host
        self.port = port
        self.theme = theme
        self.clear_on_send = False
        self.buffer_lines = 1000
        self.room_short: str = ""
        self.room_exits: dict[str, str] = {}
        state_file = (
            aliases_dir.parent / "classes.istar" if aliases_dir is not None else None
        )
        triggers_dir = (
            aliases_dir.parent / "triggers" if aliases_dir is not None else None
        )
        self.classes = ClassManager(state_file=state_file)
        self.aliases = AliasManager(aliases_dir=aliases_dir, classes=self.classes)
        self.triggers = TriggerManager(
            triggers_dir=triggers_dir, classes=self.classes
        )
        self.cmd_parser = CmdParser(
            self.aliases, classes=self.classes, triggers=self.triggers
        )
        self.ansi = AnsiParser(self.theme)
        self._local_echo = True
        self.initUI()

    def initUI(self):
        self.setWindowTitle(f"Istari - {self.host}:{self.port}")
        self.setGeometry(100, 100, 760, 520)

        self.menuButton = QToolButton(self)
        self.menuButton.setObjectName("menuButton")
        self.menuButton.setText("☰")
        self.menuButton.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        mainMenu = QMenu(self)
        themeMenu = mainMenu.addMenu("Theme")
        themeGroup = QActionGroup(self)
        themeGroup.setExclusive(True)

        for label, theme_obj in THEMES.items():
            action = themeMenu.addAction(label)
            action.setCheckable(True)
            action.setChecked(theme_obj == self.theme)
            action.triggered.connect(
                lambda checked, t=theme_obj: checked and self.applyTheme(t)
            )
            themeGroup.addAction(action)

        mainMenu.addSeparator()
        optionsAction = mainMenu.addAction("Options...")
        optionsAction.triggered.connect(self.openOptions)

        self.menuButton.setMenu(mainMenu)

        self.autoMapButton = QPushButton("AutoMap", self)
        self.autoMapButton.setObjectName("autoMapButton")
        self.autoMapButton.setCheckable(True)
        self.autoMapButton.toggled.connect(self.toggleAutoMap)

        self.titleLabel = QLabel("Istari Client", self)
        self.titleLabel.setObjectName("titleLabel")
        self.titleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.titleLabel.setStyleSheet(
            "color: #D4AF37; font-weight: bold; background: transparent;"
        )

        topBar = QHBoxLayout()
        topBar.setContentsMargins(6, 4, 6, 4)
        topBar.addWidget(self.menuButton)
        topBar.addWidget(self.autoMapButton)
        topBar.addStretch(1)
        topBar.addWidget(self.titleLabel)
        topBar.addStretch(1)

        style = self.style()

        self.minButton = QPushButton(self)
        self.minButton.setObjectName("windowControl")
        self.minButton.setIcon(
            style.standardIcon(QStyle.StandardPixmap.SP_TitleBarMinButton)
        )
        self.minButton.setToolTip("Minimize")
        self.minButton.clicked.connect(self.showMinimized)

        self.maxButton = QPushButton(self)
        self.maxButton.setObjectName("windowControl")
        self.maxButton.setIcon(
            style.standardIcon(QStyle.StandardPixmap.SP_TitleBarMaxButton)
        )
        self.maxButton.setToolTip("Maximize")
        self.maxButton.clicked.connect(self.toggleMaximize)

        self.quitButton = QPushButton(self)
        self.quitButton.setObjectName("quitButton")
        self.quitButton.setIcon(
            style.standardIcon(QStyle.StandardPixmap.SP_TitleBarCloseButton)
        )
        self.quitButton.setToolTip("Quit")
        self.quitButton.clicked.connect(self.close)

        topBar.addWidget(self.minButton)
        topBar.addWidget(self.maxButton)
        topBar.addWidget(self.quitButton)

        titleBar = TitleBar(self)
        titleBar.setLayout(topBar)

        mono = QFont("Monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        mono.setPointSize(10)

        self.textEdit = QTextEdit(self)
        self.textEdit.setObjectName("mudOutput")
        self.textEdit.setReadOnly(True)
        self.textEdit.setFont(mono)
        self.textEdit.document().setMaximumBlockCount(self.buffer_lines)

        self.commandLineEdit = HistoryLineEdit(self, max_history=100)
        self.commandLineEdit.setObjectName("commandInput")
        self.commandLineEdit.setFont(mono)
        self.commandLineEdit.returnPressed.connect(self.sendCommand)

        self.sendButton = QPushButton("Send", self)
        self.sendButton.clicked.connect(self.sendCommand)

        leftPane = QWidget(self)
        leftLayout = QVBoxLayout(leftPane)
        leftLayout.setContentsMargins(0, 0, 0, 0)
        inputRow = QHBoxLayout()
        inputRow.setContentsMargins(0, 0, 0, 0)
        inputRow.setSpacing(4)
        inputRow.addWidget(self.commandLineEdit, 1)
        inputRow.addWidget(self.sendButton)
        leftLayout.addWidget(self.textEdit)
        leftLayout.addLayout(inputRow)

        self.autoMapPanel = AutoMapPanel(self)
        self.autoMapPanel.setVisible(False)
        self.autoMapPanel.apply_theme(self.theme)

        bodyLayout = QHBoxLayout()
        bodyLayout.setContentsMargins(0, 0, 0, 0)
        bodyLayout.setSpacing(0)
        bodyLayout.addWidget(leftPane, 60)
        bodyLayout.addWidget(self.autoMapPanel, 40)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(titleBar)
        layout.addLayout(bodyLayout, 1)

        container = QWidget(self)
        container.setObjectName("centralContainer")
        container.setLayout(layout)
        self.setCentralWidget(container)
        self.setStyleSheet(self.theme.stylesheet())

    def applyTheme(self, theme: Theme):
        self.theme = theme
        self.ansi.set_theme(theme)
        self.setStyleSheet(theme.stylesheet())
        self.autoMapPanel.apply_theme(theme)

    def openOptions(self):
        dialog = OptionsDialog(self.clear_on_send, self.buffer_lines, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.clear_on_send = dialog.clear_on_send()
            self.buffer_lines = dialog.buffer_lines()
            self.textEdit.document().setMaximumBlockCount(self.buffer_lines)

    def toggleAutoMap(self, visible: bool):
        self.autoMapPanel.setVisible(visible)

    def toggleMaximize(self):
        style = self.style()
        container = self.centralWidget()
        if self.isMaximized():
            self.showNormal()
            self.maxButton.setIcon(
                style.standardIcon(QStyle.StandardPixmap.SP_TitleBarMaxButton)
            )
            self.maxButton.setToolTip("Maximize")
            container.setProperty("maximized", False)
        else:
            self.showMaximized()
            self.maxButton.setIcon(
                style.standardIcon(QStyle.StandardPixmap.SP_TitleBarNormalButton)
            )
            self.maxButton.setToolTip("Restore")
            container.setProperty("maximized", True)
        style.unpolish(container)
        style.polish(container)

    def setLocalEcho(self, enabled: bool):
        self._local_echo = enabled
        mode = (
            QLineEdit.EchoMode.Normal
            if enabled
            else QLineEdit.EchoMode.Password
        )
        self.commandLineEdit.setEchoMode(mode)

    def sendCommand(self):
        raw = self.commandLineEdit.text()
        if not self._local_echo or self.clear_on_send:
            self.commandLineEdit.clear()
        else:
            self.commandLineEdit.selectAll()

        record, feedback, to_send = self.cmd_parser.parse(raw, self._local_echo)
        if record:
            self.commandLineEdit.record(raw)
        if feedback:
            self._appendPlain(f"\n{feedback}\n")
        expanded = self._local_echo and to_send != [raw.strip()]
        for cmd in to_send:
            if expanded and cmd:
                self._echoLine(f"[alias] {cmd}", self.theme.text_muted)
            self.commandEntered.emit(cmd)

    def appendOutput(self, text: str):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        plain_parts: list[str] = []
        for chunk, fmt in self.ansi.parse(text):
            cursor.insertText(chunk, fmt)
            plain_parts.append(chunk)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()

        if plain_parts:
            plain_text = "".join(plain_parts)
            self.autoMapPanel.handle_output_line(plain_text)
            for fired in self.triggers.process_text(plain_text):
                self._echoLine(f"[trigger] {fired}", self.theme.accent)
                _, feedback, to_send = self.cmd_parser.parse(fired, True)
                if feedback:
                    self._appendPlain(f"\n{feedback}\n")
                for cmd in to_send:
                    if cmd != fired.strip():
                        self._echoLine(f"[alias] {cmd}", self.theme.text_muted)
                    self.commandEntered.emit(cmd)

    def _appendPlain(self, text: str):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        for chunk, fmt in self.ansi.parse(text):
            cursor.insertText(chunk, fmt)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()

    def _echoLine(self, text: str, color_hex: str):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = self.ansi.current_format()
        fmt.setForeground(QColor(color_hex))
        cursor.insertText(f"{text}\n", fmt)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()


if __name__ == "__main__":
    import configparser

    aliases_dir: Path | None = None
    map_dir: Path | None = None
    map_name = "map"
    if len(sys.argv) == 2:
        profile = sys.argv[1]
        cfg_path = ROOT / "muds" / profile / "mud.cfg"
        if not cfg_path.is_file():
            print(f"Config not found: {cfg_path}")
            sys.exit(1)
        cfg = configparser.ConfigParser()
        cfg.read(cfg_path, encoding="utf-8")
        host = cfg.get("connection", "host")
        port = cfg.getint("connection", "port")
        aliases_dir = ROOT / "muds" / profile / "aliases"
        map_dir = ROOT / "muds" / profile / "map"
        map_name = profile
    elif len(sys.argv) == 3:
        host = sys.argv[1]
        try:
            port = int(sys.argv[2])
        except ValueError:
            print("Port must be an integer.")
            sys.exit(1)
    else:
        print("Usage: python -m src.main <mud_name>  OR  <host> <port>")
        sys.exit(1)

    app = QApplication(sys.argv)
    mud_client = MudClient(host, port, aliases_dir=aliases_dir)
    if map_dir is not None:
        mud_client.autoMapPanel.default_dir = map_dir
    mud_client.autoMapPanel.default_map_name = map_name
    mud_client.autoMapPanel.send_command = mud_client.commandEntered.emit
    mud_client.show()
    mud_thread = MudThread(host, port)
    mud_thread.newMessage.connect(mud_client.appendOutput)
    mud_thread.echoChanged.connect(mud_client.setLocalEcho)

    def _on_room_short(short: str) -> None:
        mud_client.room_short = short
        mud_client.autoMapPanel.on_room_updated(short, mud_client.room_exits)

    def _on_room_exits(exits) -> None:
        exits_copy: dict[str, str] = {}
        for direction, exit_type in exits:
            kind = (exit_type or "walk").lower()
            if exits_copy.get(direction) == "walk":
                continue
            exits_copy[direction] = kind
        mud_client.room_exits = exits_copy
        mud_client.autoMapPanel.record_exits(exits_copy)


    mud_thread.roomShortChanged.connect(_on_room_short)
    mud_thread.roomExitsChanged.connect(_on_room_exits)

    mud_client.commandEntered.connect(mud_thread.sendMessage)
    mud_client.commandEntered.connect(mud_client.autoMapPanel.queue_command)
    app.aboutToQuit.connect(mud_thread.stop)
    mud_thread.start()
    sys.exit(app.exec())
