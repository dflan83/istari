from pathlib import Path
import sys
from PySide6.QtCore import Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
    
from src.classes.alias import AliasManager
from src.classes.ansi import AnsiParser
from src.classes.cmdparser import CmdParser
from src.classes.history import HistoryLineEdit
from src.classes.telnet import MudThread


class MudClient(QMainWindow):
    commandEntered = Signal(str)

    def __init__(self, host: str, port: int, aliases_dir: Path | None = None):
        super().__init__()
        print(f"[DEBUG] MudClient aliases_dir={aliases_dir!r}")
        self.host = host
        self.port = port
        self.aliases = AliasManager(aliases_dir=aliases_dir)
        self.cmd_parser = CmdParser(self.aliases)
        self.ansi = AnsiParser()
        self._local_echo = True
        self.initUI()

    def initUI(self):
        self.setWindowTitle(f"Istari - {self.host}:{self.port}")
        self.setGeometry(100, 100, 760, 520)

        topBar = QHBoxLayout()
        topBar.addStretch()

        self.minButton = QPushButton("Minimize", self)
        self.minButton.clicked.connect(self.showMinimized)

        self.maxButton = QPushButton("Maximize", self)
        self.maxButton.clicked.connect(self.toggleMaximize)

        self.quitButton = QPushButton("Quit", self)
        self.quitButton.clicked.connect(self.close)

        topBar.addWidget(self.minButton)
        topBar.addWidget(self.maxButton)
        topBar.addWidget(self.quitButton)

        mono = QFont("Monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        mono.setPointSize(10)

        self.textEdit = QTextEdit(self)
        self.textEdit.setReadOnly(True)
        self.textEdit.setFont(mono)
        self.textEdit.setStyleSheet(
            "QTextEdit { background-color: #121212; color: #d4d4d4; }"
        )

        self.commandLineEdit = HistoryLineEdit(self, max_history=100)
        self.commandLineEdit.setFont(mono)
        self.commandLineEdit.returnPressed.connect(self.sendCommand)

        self.sendButton = QPushButton("Send", self)
        self.sendButton.clicked.connect(self.sendCommand)

        layout = QVBoxLayout()
        layout.addLayout(topBar)
        layout.addWidget(self.textEdit)
        layout.addWidget(self.commandLineEdit)
        layout.addWidget(self.sendButton)

        container = QWidget(self)
        container.setLayout(layout)
        self.setCentralWidget(container)

    def toggleMaximize(self):
        if self.isMaximized():
            self.showNormal()
            self.maxButton.setText("Maximize")
        else:
            self.showMaximized()
            self.maxButton.setText("Restore")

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
        print(f"[DEBUG] sendCommand raw={raw!r} local_echo={self._local_echo!r}")
        self.commandLineEdit.clear()

        record, feedback, to_send = self.cmd_parser.parse(raw, self._local_echo)
        if record:
            self.commandLineEdit.record(raw)
        if feedback:
            self.appendOutput(f"\n{feedback}\n")
        for cmd in to_send:
            self.commandEntered.emit(cmd)

    def appendOutput(self, text: str):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        for chunk, fmt in self.ansi.parse(text):
            cursor.insertText(chunk, fmt)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()

if __name__ == "__main__":
    import configparser

    aliases_dir: Path | None = None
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
    mud_client.show()

    mud_thread = MudThread(host, port)
    mud_thread.newMessage.connect(mud_client.appendOutput)
    mud_thread.echoChanged.connect(mud_client.setLocalEcho)
    mud_client.commandEntered.connect(mud_thread.sendMessage)
    app.aboutToQuit.connect(mud_thread.stop)
    mud_thread.start()
    sys.exit(app.exec())


