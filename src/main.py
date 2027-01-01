from pathlib import Path
import sys
import configparser
import json
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QActionGroup,
    QColor,
    QDesktopServices,
    QFont,
    QIntValidator,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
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
from src.classes.app_icon import configure_app_icon
from src.classes.automap import AutoMapPanel
from src.classes.classes import ClassManager, parse_args
from src.classes.cleanup import Cleanup
from src.classes.cmdparser import CmdParser
from src.classes.history import HistoryLineEdit
from src.classes.telnet import MudThread
from src.classes.paths import PathManager
from src.classes.spellbook import SpellbookDialog
from src.classes.theme import DARK_SLATE, THEMES, Theme
from src.classes.timers import TimerManager
from src.classes.trigger import TriggerManager
from src.classes.variables import VariableManager

class MudOutputEdit(QTextEdit):
    linkCommand = Signal(str, bool)  # (command, prompt_only)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.links_enabled = False
        self.setMouseTracking(True)

    def _is_link_clickable(self, raw_href: str) -> bool:
        if self.links_enabled:
            return True
        try:
            data = json.loads(raw_href)
            return bool(data.get("help_link", False))
        except (ValueError, TypeError):
            return False

    def mouseMoveEvent(self, event):
        raw_href = self.anchorAt(event.position().toPoint())
        if raw_href and self._is_link_clickable(raw_href):
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            try:
                data = json.loads(raw_href)
                hint = data.get("hint") or data.get("href", "")
                if hint:
                    self.setToolTip(hint)
            except (ValueError, TypeError):
                pass
            super().mouseMoveEvent(event)
            return
        if self.viewport().cursor().shape() == Qt.CursorShape.PointingHandCursor:
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        if self.toolTip():
            self.setToolTip("")
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not self.textCursor().hasSelection()
        ):
            raw_href = self.anchorAt(event.position().toPoint())
            if raw_href and self._is_link_clickable(raw_href):
                self._activate_link(raw_href, event.globalPosition().toPoint())
                event.accept()
                return
        super().mouseReleaseEvent(event)


    def _activate_link(self, raw_href: str, global_pos):
        try:
            data = json.loads(raw_href)
        except (ValueError, TypeError):
            self.linkCommand.emit(raw_href, False)
            return

        href = str(data.get("href", "")).strip()
        if not href:
            return
        if data.get("is_url"):
            QDesktopServices.openUrl(QUrl(href))
            return

        prompt = bool(data.get("prompt", False))
        choices = [c.strip() for c in href.split("|") if c.strip()]
        if len(choices) <= 1:
            self.linkCommand.emit(choices[0] if choices else href, prompt)
            return

        hints = [h.strip() for h in str(data.get("hint", "")).split("|")]
        menu = QMenu(self)
        for idx, cmd in enumerate(choices):
            label = hints[idx] if idx < len(hints) and hints[idx] else cmd
            act = menu.addAction(label)
            act.triggered.connect(
                lambda _checked=False, c=cmd, p=prompt: self.linkCommand.emit(c, p)
            )
        menu.exec(global_pos)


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
        mxp_links_enabled: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Options")

        self.clearOnSendRadio = QRadioButton("Clear command line on send", self)
        self.clearOnSendRadio.setAutoExclusive(False)
        self.clearOnSendRadio.setChecked(clear_on_send)

        self.mxpLinksRadio = QRadioButton("Enable clickable MXP links", self)
        self.mxpLinksRadio.setAutoExclusive(False)
        self.mxpLinksRadio.setChecked(mxp_links_enabled)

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
        layout.addWidget(self.mxpLinksRadio)
        layout.addLayout(bufferRow)
        layout.addWidget(buttons)

    def clear_on_send(self) -> bool:
        return self.clearOnSendRadio.isChecked()

    def mxp_links_enabled(self) -> bool:
        return self.mxpLinksRadio.isChecked()

    def buffer_lines(self) -> int:
        text = self.bufferLinesEdit.text().strip()
        if not text:
            return 1
        return max(1, min(10000, int(text)))


def resolve_mud_profile(profile: str) -> tuple[bool, str, dict]:
    """Resolve a MUD profile folder under ROOT / 'muds' / profile."""
    cfg_path = ROOT / "muds" / profile / "mud.cfg"
    if not cfg_path.is_file():
        return False, f"[Connection] Profile not found: {cfg_path}", {}
    cfg = configparser.ConfigParser()
    cfg.read(cfg_path, encoding="utf-8")
    try:
        host = cfg.get("connection", "host").strip()
        port = cfg.getint("connection", "port")
    except (configparser.Error, ValueError) as exc:
        return False, f"[Connection] Invalid mud.cfg for '{profile}': {exc}", {}

    character = cfg.get("login", "character", fallback="").strip()
    name_prompt = cfg.get("login", "name_prompt", fallback="name").strip()
    password_prompt = cfg.get("login", "password_prompt", fallback="password").strip()

    base_dir = ROOT / "muds" / profile
    return True, "", {
        "profile": profile,
        "host": host,
        "port": port,
        "aliases_dir": base_dir / "aliases",
        "map_dir": base_dir / "map",
        "map_name": profile,
        "character": character,
        "name_prompt": name_prompt,
        "password_prompt": password_prompt,
    }


class MudClient(QMainWindow):
    commandEntered = Signal(str)

    def __init__(
        self,
        host: str = "",
        port: int = 0,
        aliases_dir: Path | None = None,
        theme: Theme = DARK_SLATE,
        profile_name: str | None = None,
    ):
        super().__init__()
        self._login_char: str = ""
        self._login_password: str = ""
        self._name_prompt: str = "name"
        self._password_prompt: str = "password"
        self._login_stage: str = "idle"
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setWindowIcon(QApplication.windowIcon())
        self.host = host
        self.port = port
        self.mxp_links_enabled = False
        self.theme = theme
        self.profile_name = profile_name
        self.mud_thread: MudThread | None = None
        self.spellbook_dialog: SpellbookDialog | None = None
        self.clear_on_send = False
        self.buffer_lines = 1000
        self.room_short: str = ""
        self.room_exits: dict[str, str] = {}

        self._load_script_managers(aliases_dir)
        self.paths = PathManager(
            variables=self.variables,
            send_command=self._dispatch_path_step,
            parent=self,
        )
        self.commandEntered.connect(self.paths.record_outgoing_command)
        script_dir = (
            str(aliases_dir.parent) if aliases_dir is not None else None
        )
        self.cmd_parser = CmdParser(
            self.aliases,
            classes=self.classes,
            triggers=self.triggers,
            variables=self.variables,
            timers=self.timers,
            paths=self.paths,
            connect_handler=self.handle_connect,
            disconnect_handler=self.handle_disconnect,
            clear_handler=self.clearOutput,
            exit_handler=self.close,
            script_dir=script_dir
        )
        self._scheduler_timer = QTimer(self)
        self._scheduler_timer.setInterval(50)
        self._scheduler_timer.timeout.connect(self._on_scheduler_tick)
        self._scheduler_timer.start()        
        self.ansi = AnsiParser(self.theme)
        self._local_echo = True
        self.initUI()

    def _run_cleanup(self) -> None:
        if not hasattr(self, "classes") or self.classes is None:
            return
        profile_dir = (
            self.classes.state_file.parent
            if self.classes.state_file is not None
            else None
        )
        map_db = (
            self.autoMapPanel.map_db
            if hasattr(self, "autoMapPanel")
            else None
        )
        Cleanup(profile_dir=profile_dir).run_all(
            classes=self.classes,
            map_db=map_db,
        )


    def _on_scheduler_tick(self):
        if not hasattr(self, "timers") or self.timers is None:
            return
        for body in self.timers.tick():
            _, feedback, to_send = self.cmd_parser.parse(
                body, True, interactive=False
            )
            if feedback:
                self._echoLine(feedback, self.theme.echo)
            for cmd in to_send:
                self.commandEntered.emit(cmd)

    def _dispatch_path_step(self, cmd: str) -> None:
        if hasattr(self, "autoMapPanel"):
            cmd = self.autoMapPanel.resolve_move_command(cmd)
        self.commandEntered.emit(cmd)


    def _echoHelp(self, raw_cmd: str = "#help"):
        hm = self.cmd_parser.help_manager
        if hm is None:
            return
        stripped = raw_cmd.strip()
        if stripped.lower() == "#help":
            text, links = hm.format_overview_rich()
        else:
            tokens = parse_args(stripped[6:].strip())
            text, links = (
                hm.format_topic_rich(tokens[0])
                if tokens
                else hm.format_overview_rich()
            )

        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if cursor.position() > 0 and cursor.columnNumber() > 0:
            cursor.insertText("\n")
        base_pos = cursor.position()

        fmt = self.ansi.current_format()
        fmt.setForeground(QColor(self.theme.echo))
        payload = f"{text}\n"
        cursor.insertText(payload, fmt)
        base_pos = max(0, cursor.position() - len(payload))
        doc_max = max(0, self.textEdit.document().characterCount() - 1)

        for lk in links:
            start_pos = min(base_pos + lk.start, doc_max)
            end_pos = min(base_pos + lk.end, doc_max)
            if end_pos <= start_pos:
                continue
            link_fmt = QTextCharFormat()
            link_fmt.setForeground(QColor(self.theme.echo))
            link_fmt.setFontUnderline(True)
            link_fmt.setAnchor(True)
            link_fmt.setAnchorHref(
                json.dumps(
                    {
                        "href": lk.command,
                        "hint": lk.hint,
                        "prompt": False,
                        "is_url": False,
                        "help_link": True,
                    }
                )
            )
            span = QTextCursor(self.textEdit.document())
            span.setPosition(start_pos)
            span.setPosition(end_pos, QTextCursor.MoveMode.KeepAnchor)
            span.mergeCharFormat(link_fmt)


        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()


    def _prompt_login_password(self, character: str) -> str | None:
        pwd, ok = QInputDialog.getText(
            self,
            "Auto-Login",
            f"Password for {character} ({self.profile_name}):",
            QLineEdit.EchoMode.Password,
        )
        if not ok or not pwd:
            return None
        return pwd

    def _clear_login_state(self):
        self._login_char = ""
        self._login_password = ""
        self._login_stage = "idle"
        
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

        helpAction = mainMenu.addAction("Command Help")
        helpAction.triggered.connect(self.showCommandHelp)

        self.menuButton.setMenu(mainMenu)

        self.spellbookButton = QPushButton("Spellbook", self)
        self.spellbookButton.setObjectName("spellbookButton")
        self.spellbookButton.clicked.connect(self.openSpellbook)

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
        topBar.addWidget(self.spellbookButton)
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

        self.textEdit = MudOutputEdit(self)
        self.textEdit.setObjectName("mudOutput")
        self.textEdit.setReadOnly(True)
        self.textEdit.setFont(mono)
        self.textEdit.document().setMaximumBlockCount(self.buffer_lines)
        self.textEdit.linkCommand.connect(self._on_mxp_link_clicked)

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

        self.autoMapPanel = AutoMapPanel(self, class_manager=self.classes)
        self.paths.resolve_direction = self.autoMapPanel.mover.resolve_direction
        self.paths.on_recording_changed = self.autoMapPanel.set_path_recording_active
        self.autoMapPanel.send_command = self.commandEntered.emit
        self.commandEntered.connect(self.autoMapPanel.queue_command)
        self.cmd_parser.walk_handler = self.autoMapPanel.walk_to
        self.autoMapPanel.on_echo = lambda msg: self._echoLine(msg, self.theme.echo)
        self.cmd_parser.stop_handler = self.autoMapPanel.stop_walk
        self.cmd_parser.map_handler = self.autoMapPanel.handle_command
        self.cmd_parser.move_translator = self.autoMapPanel.resolve_move_command
        self.cmd_parser.room_find_fn = self.autoMapPanel.room_find
        self.cmd_parser.path_len_fn = self.autoMapPanel.path_len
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
        self._update_window_title()

    def _system_variables(self) -> dict[str, object]:
        data: dict[str, object] = {
            "room": self.room_short,
            "host": self.host,
            "port": self.port,
            "profile": self.profile_name or "",
            "pathpos": self.paths.cursor if hasattr(self, "paths") else 0,
            "pathsize": len(self.paths.steps) if hasattr(self, "paths") else 0,
            "walking": (
                1
                if hasattr(self, "autoMapPanel")
                and self.autoMapPanel.mover.is_speedwalking
                else 0
            ),
        }
        if hasattr(self, "autoMapPanel"):
            data.update(self.autoMapPanel.get_map_variables())
        else:
            data.update(
                {
                    "roomnum": 0,
                    "roomid": "",
                    "roomname": self.room_short,
                    "roomzone": "",
                    "roomcost": 0.0,
                    "roomweight": 0.0,
                    "roomnote": "",
                    "roomtype": "",
                    "roomalign": "neutral",
                    "roomscript": "",
                    "zonescript": "",
                    "roomexits": [],
                    "roomcoords": [],
                }
            )
        return data

    def _load_script_managers(self, aliases_dir: Path | None):
        profile_dir = aliases_dir.parent if aliases_dir is not None else None
        if profile_dir is not None:
            for folder in ("scripts", "aliases", "triggers", "variables", "timers"):
                (profile_dir / folder).mkdir(parents=True, exist_ok=True)

        state_file = (
            profile_dir / "classes.istar" if profile_dir is not None else None
        )
        triggers_dir = (
            profile_dir / "triggers" if profile_dir is not None else None
        )
        variables_dir = (
            profile_dir / "variables" if profile_dir is not None else None
        )
        timers_dir = (
            profile_dir / "timers" if profile_dir is not None else None
        )
        self.classes = ClassManager(state_file=state_file)
        self.aliases = AliasManager(aliases_dir=aliases_dir, classes=self.classes)
        self.triggers = TriggerManager(
            triggers_dir=triggers_dir, classes=self.classes
        )
        self.variables = VariableManager(
            variables_dir=variables_dir,
            classes=self.classes,
            sys_vars_provider=self._system_variables,
        )
        self.timers = TimerManager(
            timers_dir=timers_dir, classes=self.classes
        )
        self.classes.register_item_hooks(
            on_unclass=self.aliases.unclass_group,
            on_delclass=self.aliases.delete_group,
        )
        self.classes.register_item_hooks(
            on_unclass=self.triggers.unclass_group,
            on_delclass=self.triggers.delete_group,
        )
        self.classes.register_item_hooks(
            on_unclass=self.variables.unclass_group,
            on_delclass=self.variables.delete_group,
        )
        self.classes.register_item_hooks(
            on_unclass=self.timers.unclass_group,
            on_delclass=self.timers.delete_group,
        )
        self.classes.register_item_hooks(
            on_unclass=lambda _path: 0,
            on_delclass=lambda path: (
                self.autoMapPanel.map_db.clear_script_class_prefix(path)
                if hasattr(self, "autoMapPanel") and self.autoMapPanel.map_db is not None
                else 0
            ),
        )

        if hasattr(self, "paths"):
            self.paths.variables = self.variables

        if hasattr(self, "cmd_parser"):
            self.cmd_parser.classes = self.classes
            self.cmd_parser.aliases = self.aliases
            self.cmd_parser.triggers = self.triggers
            self.cmd_parser.variables = self.variables
            self.cmd_parser.timers = self.timers
            self.cmd_parser.script_dir = (
                str(profile_dir) if profile_dir is not None else None
            )

        if hasattr(self, "autoMapPanel"):
            self.autoMapPanel._active_zone_script = ""
            self.autoMapPanel._active_room_script = ""
            self.autoMapPanel.class_manager = self.classes
            self.autoMapPanel.sync_location_scripts()

        if self.classes.state_file is not None:
            Cleanup(profile_dir=self.classes.state_file.parent).prune_empty_folders()

    def openSpellbook(self):
        if self.spellbook_dialog is not None and self.spellbook_dialog.isVisible():
            self.spellbook_dialog.refresh_all()
            self.spellbook_dialog.raise_()
            self.spellbook_dialog.activateWindow()
            return

        map_db = (
            self.autoMapPanel.map_db
            if hasattr(self, "autoMapPanel")
            else None
        )
        dlg = SpellbookDialog(
            classes=self.classes,
            triggers=self.triggers,
            aliases=self.aliases,
            variables=self.variables,
            timers=self.timers,
            cmd_parser=self.cmd_parser,
            map_db=map_db,
            profile_name=self.profile_name,
            theme=self.theme,
            parent=self,
        )
        self.spellbook_dialog = dlg
        dlg.show()

            
    def is_connected(self) -> bool:
        return self.mud_thread is not None and self.mud_thread.isRunning()

    def handle_disconnect(self) -> tuple[bool, str]:
        if not self.is_connected():
            return False, "[Connection] Not currently connected."
        self.disconnect_session()
        return True, f"[Connection] Disconnected from {self.host}:{self.port}."

    def disconnect_session(self):
        if hasattr(self, "autoMapPanel"):
            self.autoMapPanel.cancel_pending_find()
        thread = self.mud_thread
        self.mud_thread = None
        if thread is not None:
            try:
                self.commandEntered.disconnect(thread.sendMessage)
            except (RuntimeError, TypeError):
                pass
            thread.stop()
            thread.deleteLater()
        self._login_stage = "idle"
        self.setLocalEcho(True)
        self._update_window_title()

    def handle_connect(self, args: list[str]) -> tuple[bool, str]:
        if len(args) == 0:
            if not self.host or not self.port:
                return False, "[Connection] Usage: #con {mud_name}  or  #con {host} {port}"
            if self.is_connected():
                return False, f"[Connection] Already connected to {self.host}:{self.port}. Use #dis first."
            if self._login_char and not self._login_password:
                pwd = self._prompt_login_password(self._login_char)
                if pwd is not None:
                    self._login_password = pwd
            self._login_stage = "awaiting_name" if (self._login_char and self._login_password) else "idle"
            self.connect_session(self.host, self.port)
            return True, ""

        if len(args) == 1:
            ok, err, info = resolve_mud_profile(args[0])
            if not ok:
                return False, err
            if self.is_connected():
                self.disconnect_session()

            self.profile_name = info["profile"]
            self._load_script_managers(info["aliases_dir"])
            self.autoMapPanel.default_dir = info["map_dir"]
            self.autoMapPanel.default_map_name = info["map_name"]

            char = info["character"]
            if char:
                if char != self._login_char or not self._login_password:
                    pwd = self._prompt_login_password(char)
                    if pwd is not None:
                        self._login_char = char
                        self._login_password = pwd
                    else:
                        self._clear_login_state()
                self._name_prompt = info["name_prompt"]
                self._password_prompt = info["password_prompt"]
                self._login_stage = "awaiting_name" if self._login_password else "idle"
            else:
                self._clear_login_state()

            self.connect_session(info["host"], info["port"])
            return True, f"[Connection] Loaded profile '{self.profile_name}'."

        if len(args) == 2:
            host = args[0].strip()
            try:
                port = int(args[1].strip())
            except ValueError:
                return False, "[Connection] Port must be an integer."
            if not host or not (1 <= port <= 65535):
                return False, "[Connection] Invalid host or port."
            if self.is_connected():
                self.disconnect_session()
            self.profile_name = None
            self._clear_login_state()
            self.connect_session(host, port)
            return True, ""

        return False, "[Connection] Usage: #con [mud_name | host port]"

    def connect_session(self, host: str, port: int):
        self.host = host
        self.port = port
        self._update_window_title()

        thread = MudThread(host, port)
        thread.newRichMessage.connect(self.appendOutput)
        thread.echoChanged.connect(self.setLocalEcho)
        thread.roomUpdated.connect(self._on_room_updated)
        thread.disconnected.connect(self._on_thread_disconnected)
        self.commandEntered.connect(thread.sendMessage)

        self.mud_thread = thread
        thread.start()

    def _on_thread_disconnected(self):
        self._login_stage = "idle"
        self.setLocalEcho(True)
        self._update_window_title()

    def _on_room_updated(self, short: str, exits) -> None:
        exits_copy: dict[str, str] = {}
        for direction, exit_type in exits:
            kind = (exit_type or "walk").lower()
            if exits_copy.get(direction) == "walk":
                continue
            exits_copy[direction] = kind
        self.room_short = short
        self.room_exits = exits_copy
        self.autoMapPanel.on_room_updated(short, exits_copy)

    def _update_window_title(self):
        status = f"{self.host}:{self.port}" if self.host and self.port else "Disconnected"
        self.setWindowTitle(f"Istari - {status}")
        self.titleLabel.setText(f"Istari Client — {status}")

    def applyTheme(self, theme: Theme):
        self.theme = theme
        self.ansi.set_theme(theme)
        self.setStyleSheet(theme.stylesheet())
        self.autoMapPanel.apply_theme(theme)
        if self.spellbook_dialog is not None:
            self.spellbook_dialog.apply_theme(theme)

    def showCommandHelp(self):
        self._echoHelp("#help")

    def openOptions(self):
        dialog = OptionsDialog(
            self.clear_on_send, self.buffer_lines, self.mxp_links_enabled, self
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.clear_on_send = dialog.clear_on_send()
            self.mxp_links_enabled = dialog.mxp_links_enabled()
            self.textEdit.links_enabled = self.mxp_links_enabled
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
        self._login_stage = "idle"
        raw = self.commandLineEdit.text()
        if not self._local_echo or self.clear_on_send:
            self.commandLineEdit.clear()
        else:
            self.commandLineEdit.selectAll()

        low_cmd = raw.strip().lower()
        if low_cmd == "#help" or low_cmd.startswith("#help "):
            self.commandLineEdit.record(raw)
            self._echoHelp(raw)
            return

        record, feedback, to_send = self.cmd_parser.parse(raw, self._local_echo)
        if record:
            self.commandLineEdit.record(raw)
        if feedback:
            self._echoLine(feedback, self.theme.echo)
        for cmd in to_send:
            self.commandEntered.emit(cmd)


    def appendOutput(self, text: str, links: list | None = None):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        plain_parts: list[str] = []
        for chunk, fmt in self.ansi.parse(text):
            cursor.insertText(chunk, fmt)
            plain_parts.append(chunk)

        if self.mxp_links_enabled and links:
            inserted_len = sum(len(p) for p in plain_parts)
            base_pos = max(0, cursor.position() - inserted_len)
            doc_max = max(0, self.textEdit.document().characterCount() - 1)
            for lk in links:
                start_pos = min(base_pos + lk.start, doc_max)
                end_pos = min(base_pos + lk.end, doc_max)
                if end_pos <= start_pos:
                    continue
                link_fmt = QTextCharFormat()
                link_fmt.setAnchor(True)
                link_fmt.setAnchorHref(
                    json.dumps(
                        {
                            "href": lk.href,
                            "hint": lk.hint,
                            "prompt": lk.prompt,
                            "is_url": lk.is_url,
                        }
                    )
                )
                link_fmt.setFontUnderline(True)
                span_cursor = QTextCursor(self.textEdit.document())
                span_cursor.setPosition(start_pos)
                span_cursor.setPosition(end_pos, QTextCursor.MoveMode.KeepAnchor)
                span_cursor.mergeCharFormat(link_fmt)

        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()


        if plain_parts:
            plain_text = "".join(plain_parts)
            self._process_auto_login(plain_text)
            self.autoMapPanel.handle_output_line(plain_text)
            for fired in self.triggers.process_text(plain_text):
                _, feedback, to_send = self.cmd_parser.parse(
                    fired, True, interactive=False
                )
                if feedback:
                    self._echoLine(feedback, self.theme.echo)

                for cmd in to_send:
                    self.commandEntered.emit(cmd)

    def _on_mxp_link_clicked(self, cmd: str, prompt_only: bool):
        if prompt_only:
            self.commandLineEdit.setText(cmd)
            self.commandLineEdit.setFocus()
            return

        low_cmd = cmd.strip().lower()
        if low_cmd == "#help" or low_cmd.startswith("#help "):
            self._echoHelp(cmd)
            return
        
        record, feedback, to_send = self.cmd_parser.parse(cmd, self._local_echo)
        if record:
            self.commandLineEdit.record(cmd)
        if feedback:
            self._echoLine(feedback, self.theme.echo)
        for out_cmd in to_send:
            if self._local_echo and out_cmd:
                self._echoLine(out_cmd, self.theme.text_muted)
            self.commandEntered.emit(out_cmd)

    def _process_auto_login(self, plain_text: str):
        if self._login_stage == "idle":
            return
        low = plain_text.lower()
        if self._login_stage == "awaiting_name":
            if self._name_prompt.lower() in low:
                self._login_stage = "awaiting_password"
                self.commandEntered.emit(self._login_char)
        elif self._login_stage == "awaiting_password":
            if not self._local_echo and self._password_prompt.lower() in low:
                self._login_stage = "idle"
                self.commandEntered.emit(self._login_password)

    def _appendPlain(self, text: str):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        for chunk, fmt in self.ansi.parse(text):
            cursor.insertText(chunk, fmt)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()

    def clearOutput(self):
        self.textEdit.clear()

    def _echoLine(self, text: str, color_hex: str):
        cursor = self.textEdit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if cursor.position() > 0 and cursor.columnNumber() > 0:
            cursor.insertText("\n")
        fmt = self.ansi.current_format()
        fmt.setForeground(QColor(color_hex))
        cursor.insertText(f"{text}\n", fmt)
        self.textEdit.setTextCursor(cursor)
        self.textEdit.ensureCursorVisible()

    def closeEvent(self, event):
        self._run_cleanup()
        if hasattr(self, "autoMapPanel") and self.autoMapPanel.map_db is not None:
            self.autoMapPanel.map_db.close()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    configure_app_icon(app)
    mud_client = MudClient()
    app.aboutToQuit.connect(mud_client.disconnect_session)
    mud_client.show()

    if len(sys.argv) == 2:
        ok, msg = mud_client.handle_connect([sys.argv[1]])
        if not ok:
            mud_client.appendOutput(f"{msg}\n")
    elif len(sys.argv) == 3:
        ok, msg = mud_client.handle_connect([sys.argv[1], sys.argv[2]])
        if not ok:
            mud_client.appendOutput(f"{msg}\n")
    elif len(sys.argv) > 3:
        print("Usage: python -m src.main [<mud_name> | <host> <port>]")
        sys.exit(1)

    sys.exit(app.exec())
