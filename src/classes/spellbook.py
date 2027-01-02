from __future__ import annotations

import copy
from dataclasses import dataclass
import json
import re
from typing import Any

from PySide6.QtCore import QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.classes.alias import Alias, AliasManager
from src.classes.classes import (
    ClassManager,
    normalize_class_path,
    validate_class_path,
)
from src.classes.cmdparser import CmdParser
from src.classes.mapdb import MapDB
from src.classes.theme import DARK_SLATE, Theme
from src.classes.timers import MIN_TIMER_INTERVAL, TimerEntry, TimerManager
from src.classes.trigger import Trigger, TriggerManager, compile_cmud_pattern
from src.classes.variables import (
    Variable,
    VariableManager,
    format_typed_value,
    parse_typed_value,
)

ITEM_TYPES = ("Trigger", "Alias", "Variable", "Timer")


def _make_badge_icon(kind: str, theme: Theme, size: int = 16) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    palette = {
        "Trigger": theme.accent,
        "Alias": theme.echo,
        "Variable": theme.ansi_normal.get(2, "#68B684"),
        "Timer": theme.ansi_normal.get(3, "#D9B26F"),
        "folder": theme.text_muted,
        "combat": theme.ansi_normal.get(1, "#E06C75"),
        "healing": theme.ansi_normal.get(2, "#68B684"),
        "map": theme.accent,
        "pin": "#4DA3FF",
    }
    color = QColor(palette.get(kind, theme.accent))
    pen = QPen(color, 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    if kind == "Trigger":
        p.setBrush(color)
        pts = [
            QPointF(size * 0.58, size * 0.12),
            QPointF(size * 0.25, size * 0.54),
            QPointF(size * 0.50, size * 0.54),
            QPointF(size * 0.40, size * 0.88),
            QPointF(size * 0.76, size * 0.44),
            QPointF(size * 0.52, size * 0.44),
        ]
        p.drawPolygon(QPolygonF(pts))
    elif kind == "Alias":
        p.drawRoundedRect(2, 3, size - 4, size - 7, 3, 3)
        p.drawLine(4, 6, size - 5, 6)
        p.drawLine(4, 9, size - 7, 9)
    elif kind == "Variable":
        p.drawLine(5, 3, 4, size - 3)
        p.drawLine(11, 3, 10, size - 3)
        p.drawLine(2, 6, size - 2, 6)
        p.drawLine(2, 10, size - 2, 10)
    elif kind == "Timer":
        p.drawEllipse(2, 2, size - 4, size - 4)
        p.drawLine(size // 2, 4, size // 2, size // 2)
        p.drawLine(size // 2, size // 2, size - 5, size // 2 + 2)
    elif kind == "combat":
        p.drawLine(3, 3, size - 3, size - 3)
        p.drawLine(size - 3, 3, 3, size - 3)
    elif kind == "healing":
        p.drawLine(size // 2, 3, size // 2, size - 3)
        p.drawLine(3, size // 2, size - 3, size // 2)
    elif kind == "map":
        p.drawRect(3, 3, 4, 4)
        p.drawRect(9, 9, 4, 4)
        p.drawLine(7, 5, 11, 9)
    else:
        p.drawRoundedRect(2, 4, size - 4, size - 6, 2, 2)
        p.drawLine(2, 6, size - 2, 6)

    p.end()
    return QIcon(pm)
class IstariScriptHighlighter(QSyntaxHighlighter):
    def __init__(self, doc: QTextDocument, theme: Theme):
        super().__init__(doc)
        self.theme = theme
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []
        self.rebuild_rules(theme)

    def rebuild_rules(self, theme: Theme):
        self.theme = theme
        self._rules.clear()

        cmd_fmt = QTextCharFormat()
        cmd_fmt.setForeground(QColor(theme.accent))
        cmd_fmt.setFontWeight(QFont.Weight.Bold)
        self._rules.append((re.compile(r"#[A-Za-z_][A-Za-z0-9_+-]*"), cmd_fmt))

        var_fmt = QTextCharFormat()
        var_fmt.setForeground(QColor(theme.echo))
        self._rules.append(
            (re.compile(r"@[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]+\])?"), var_fmt)
        )

        sys_fmt = QTextCharFormat()
        sys_fmt.setForeground(QColor(theme.ansi_normal.get(3, "#D9B26F")))
        self._rules.append((re.compile(r"%[A-Za-z0-9_]+"), sys_fmt))

        brace_fmt = QTextCharFormat()
        brace_fmt.setForeground(QColor(theme.text_muted))
        self._rules.append((re.compile(r"[{};]"), brace_fmt))

        str_fmt = QTextCharFormat()
        str_fmt.setForeground(QColor(theme.ansi_normal.get(2, "#68B684")))
        self._rules.append((re.compile(r'"[^"]*"|\'[^\']*\''), str_fmt))

        comment_fmt = QTextCharFormat()
        comment_fmt.setForeground(QColor(theme.text_muted))
        comment_fmt.setFontItalic(True)
        self._rules.append((re.compile(r"//.*$"), comment_fmt))

        self.rehighlight()

    def highlightBlock(self, text: str):
        for pattern, fmt in self._rules:
            for m in pattern.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self._editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self, theme: Theme, parent: QWidget | None = None):
        super().__init__(parent)
        self.theme = theme
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        mono.setPointSize(10)
        self.setFont(mono)
        self.setTabStopDistance(28.0)

        self._gutter = _LineNumberArea(self)
        self.highlighter = IstariScriptHighlighter(self.document(), theme)

        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self._update_gutter_width(0)

    def apply_theme(self, theme: Theme):
        self.theme = theme
        self.highlighter.rebuild_rules(theme)
        self._gutter.update()

    def line_number_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, _new_block_count: int):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_gutter(self, rect: QRect, dy: int):
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._gutter.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def paint_line_numbers(self, event):
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), QColor(self.theme.panel_surface))
        painter.setPen(QColor(self.theme.border))
        painter.drawLine(
            self._gutter.width() - 1,
            event.rect().top(),
            self._gutter.width() - 1,
            event.rect().bottom(),
        )

        block = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top = round(
            self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        )
        bottom = top + round(self.blockBoundingRect(block).height())
        painter.setPen(QColor(self.theme.text_muted))
        painter.setFont(self.font())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(
                    0,
                    top,
                    self._gutter.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    str(block_num + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_num += 1
@dataclass
class _SpellItemRow:
    kind: str  # "Trigger" | "Alias" | "Variable" | "Timer"
    group: str
    key_or_pattern: str
    preview: str
    enabled: bool
    ref: Any


class _ClassTreeDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        fg = index.data(Qt.ItemDataRole.ForegroundRole)
        if fg is not None:
            brush = fg if hasattr(fg, "color") else None
            color = brush.color() if brush is not None else QColor(fg)
            option.palette.setColor(option.palette.ColorRole.Text, color)
            option.palette.setColor(option.palette.ColorRole.HighlightedText, color)


class SpellbookDialog(QDialog):
    """Unified GUI editor & dry-run tester for Classes, Triggers, Aliases, Variables, and Timers."""

    scriptChanged = Signal()

    def __init__(
        self,
        *,
        classes: ClassManager,
        triggers: TriggerManager,
        aliases: AliasManager,
        variables: VariableManager,
        timers: TimerManager,
        cmd_parser: CmdParser,
        map_db: MapDB | None = None,
        profile_name: str | None = None,
        theme: Theme = DARK_SLATE,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.classes = classes
        self.triggers = triggers
        self.aliases = aliases
        self.variables = variables
        self.timers = timers
        self.cmd_parser = cmd_parser
        self.map_db = map_db
        self.profile_name = (profile_name or "").strip() or "profile"
        self.theme = theme

        self._selected_class: str = "always"
        self._editing_row: _SpellItemRow | None = None
        self._visible_rows: list[_SpellItemRow] = []
        self._syncing_tree: bool = False
        self._syncing_table: bool = False

        self.setWindowTitle("Istari - Spellbook")
        self.resize(1120, 760)
        self.setMinimumSize(900, 620)

        self._build_ui()
        self.apply_theme(self.theme)
        self.refresh_all()
        self.classes.add_change_listener(self._on_external_class_change)

    def _on_external_class_change(self):
        if not self._syncing_tree and self.isVisible():
            self.refresh_all()

    def closeEvent(self, event):
        self.classes.remove_change_listener(self._on_external_class_change)
        super().closeEvent(event)


    def _build_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(8, 8, 8, 8)
        root_layout.setSpacing(6)

        main_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        main_splitter.setHandleWidth(4)

        left_panel = QFrame(self)
        left_panel.setObjectName("spellbookPanel")
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(8, 8, 8, 8)
        left_layout.setSpacing(6)

        cls_header = QHBoxLayout()
        cls_title = QLabel("Classes", left_panel)
        cls_title.setObjectName("sectionTitle")
        self.addClassBtn = QToolButton(left_panel)
        self.addClassBtn.setText("+")
        self.addClassBtn.setToolTip("Create new script class")
        self.addClassBtn.clicked.connect(lambda: self._on_add_class(""))
        cls_header.addWidget(cls_title)
        cls_header.addStretch(1)
        cls_header.addWidget(self.addClassBtn)

        self.classFilterEdit = QLineEdit(left_panel)
        self.classFilterEdit.setPlaceholderText("Filter classes...")
        self.classFilterEdit.setClearButtonEnabled(True)
        self.classFilterEdit.textChanged.connect(self._filter_class_tree)

        self.classTree = QTreeWidget(left_panel)
        self.classTree.setItemDelegate(_ClassTreeDelegate(self.classTree))
        self.classTree.setObjectName("classTree")
        self.classTree.setHeaderHidden(True)
        self.classTree.setIndentation(16)
        self.classTree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.classTree.customContextMenuRequested.connect(self._on_class_context_menu)
        self.classTree.itemSelectionChanged.connect(self._on_class_selected)
        self.classTree.itemChanged.connect(self._on_class_item_changed)

        left_layout.addLayout(cls_header)
        left_layout.addWidget(self.classFilterEdit)
        left_layout.addWidget(self.classTree, 1)

        right_splitter = QSplitter(Qt.Orientation.Vertical, self)
        right_splitter.setHandleWidth(4)

        top_panel = QFrame(self)
        top_panel.setObjectName("spellbookPanel")
        top_layout = QVBoxLayout(top_panel)
        top_layout.setContentsMargins(8, 8, 8, 8)
        top_layout.setSpacing(6)

        action_bar = QHBoxLayout()
        action_bar.setSpacing(6)

        self.addItemBtn = QPushButton("+ Add", top_panel)
        self.addItemBtn.clicked.connect(self._on_new_item)

        self.deleteItemBtn = QPushButton("Delete", top_panel)
        self.deleteItemBtn.clicked.connect(self._on_delete_item)

        self.duplicateItemBtn = QPushButton("Duplicate", top_panel)
        self.duplicateItemBtn.clicked.connect(self._on_duplicate_item)

        self.typeFilterCombo = QComboBox(top_panel)
        self.typeFilterCombo.addItems(["All Types", *ITEM_TYPES])
        self.typeFilterCombo.currentTextChanged.connect(self._populate_table)

        self.itemSearchEdit = QLineEdit(top_panel)
        self.itemSearchEdit.setPlaceholderText("Search...")
        self.itemSearchEdit.setClearButtonEnabled(True)
        self.itemSearchEdit.setMaximumWidth(240)
        self.itemSearchEdit.textChanged.connect(self._populate_table)

        action_bar.addWidget(self.addItemBtn)
        action_bar.addWidget(self.deleteItemBtn)
        action_bar.addWidget(self.duplicateItemBtn)
        action_bar.addSpacing(6)
        action_bar.addWidget(self.typeFilterCombo)
        action_bar.addStretch(1)
        action_bar.addWidget(self.itemSearchEdit)

        self.itemsTable = QTableWidget(0, 4, top_panel)
        self.itemsTable.setObjectName("itemsTable")
        self.itemsTable.setHorizontalHeaderLabels(
            ["Type", "Name / Pattern", "Action Preview", "Enabled"]
        )
        self.itemsTable.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.itemsTable.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.itemsTable.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.itemsTable.verticalHeader().setVisible(False)
        self.itemsTable.setShowGrid(False)

        header = self.itemsTable.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.itemsTable.setColumnWidth(1, 230)

        self.itemsTable.itemSelectionChanged.connect(self._on_table_row_selected)
        self.itemsTable.itemChanged.connect(self._on_table_item_changed)

        top_layout.addLayout(action_bar)
        top_layout.addWidget(self.itemsTable, 1)
        editor_panel = QFrame(self)
        editor_panel.setObjectName("spellbookPanel")
        editor_layout = QVBoxLayout(editor_panel)
        editor_layout.setContentsMargins(8, 8, 8, 8)
        editor_layout.setSpacing(6)

        ed_header = QHBoxLayout()
        self.editorHeaderLabel = QLabel("Item Editor — Trigger", editor_panel)
        self.editorHeaderLabel.setObjectName("sectionTitle")
        self.editorClassBadge = QLabel("[always]", editor_panel)
        self.editorClassBadge.setObjectName("mutedLabel")
        ed_header.addWidget(self.editorHeaderLabel)
        ed_header.addSpacing(8)
        ed_header.addWidget(self.editorClassBadge)
        ed_header.addStretch(1)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.nameLabel = QLabel("Label:", editor_panel)
        self.nameLabel.setFixedWidth(56)
        self.nameEdit = QLineEdit(editor_panel)

        type_lbl = QLabel("Type:", editor_panel)
        self.typeCombo = QComboBox(editor_panel)
        self.typeCombo.addItems(list(ITEM_TYPES))
        self.typeCombo.setMinimumWidth(140)
        self.typeCombo.currentTextChanged.connect(self._on_editor_type_changed)

        row1.addWidget(self.nameLabel)
        row1.addWidget(self.nameEdit, 1)
        row1.addWidget(type_lbl)
        row1.addWidget(self.typeCombo)

        self.patternRowWidget = QWidget(editor_panel)
        row2 = QHBoxLayout(self.patternRowWidget)
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(8)
        self.patternLabel = QLabel("Pattern:", self.patternRowWidget)
        self.patternLabel.setFixedWidth(56)
        self.patternEdit = QLineEdit(self.patternRowWidget)
        self.patternEdit.setPlaceholderText(
            r"e.g., ^(\w+) swings at you with (.*)!$ or * hits you for %d *"
        )
        self.intervalSpin = QDoubleSpinBox(self.patternRowWidget)
        self.intervalSpin.setRange(MIN_TIMER_INTERVAL, 86400.0)
        self.intervalSpin.setDecimals(1)
        self.intervalSpin.setSingleStep(1.0)
        self.intervalSpin.setValue(10.0)
        self.intervalSpin.setSuffix(" s")
        self.intervalSpin.setVisible(False)

        row2.addWidget(self.patternLabel)
        row2.addWidget(self.patternEdit, 1)
        row2.addWidget(self.intervalSpin, 1)

        row3 = QHBoxLayout()
        row3.setSpacing(8)
        action_col = QVBoxLayout()
        self.actionLabel = QLabel("Action:", editor_panel)
        self.actionLabel.setFixedWidth(56)
        action_col.addWidget(self.actionLabel)
        action_col.addStretch(1)

        self.actionEdit = CodeEditor(self.theme, editor_panel)
        self.actionEdit.setPlaceholderText(
            "Commands separated by ';' or newlines, e.g.:\n#if {%1 == @target} {\n    parry;riposte\n}"
        )
        self.actionEdit.setMinimumHeight(86)

        row3.addLayout(action_col)
        row3.addWidget(self.actionEdit, 1)

        flags_row = QHBoxLayout()
        flags_row.setSpacing(12)

        self.enabledCheck = QCheckBox("Enabled", editor_panel)
        self.enabledCheck.setChecked(True)
        self.regexCheck = QCheckBox("Regex", editor_panel)
        self.oneshotCheck = QCheckBox("Single Shot", editor_panel)
        self.caseCheck = QCheckBox("Case Sensitive", editor_panel)
        self.promptCheck = QCheckBox("Prompt", editor_panel)

        self.saveItemBtn = QPushButton("Save", editor_panel)
        self.saveItemBtn.setObjectName("primaryButton")
        self.saveItemBtn.setMinimumWidth(84)
        self.saveItemBtn.clicked.connect(self._on_save_item)

        self.newItemBtn = QPushButton("New", editor_panel)
        self.newItemBtn.setMinimumWidth(84)
        self.newItemBtn.clicked.connect(self._on_new_item)

        flags_row.addWidget(self.enabledCheck)
        flags_row.addWidget(self.regexCheck)
        flags_row.addWidget(self.oneshotCheck)
        flags_row.addWidget(self.caseCheck)
        flags_row.addWidget(self.promptCheck)
        flags_row.addStretch(1)
        flags_row.addWidget(self.saveItemBtn)
        flags_row.addWidget(self.newItemBtn)

        editor_layout.addLayout(ed_header)
        editor_layout.addLayout(row1)
        editor_layout.addWidget(self.patternRowWidget)
        editor_layout.addLayout(row3, 1)
        editor_layout.addLayout(flags_row)

        wizard_panel = QFrame(self)
        wizard_panel.setObjectName("spellbookPanel")
        wizard_layout = QVBoxLayout(wizard_panel)
        wizard_layout.setContentsMargins(8, 6, 8, 8)
        wizard_layout.setSpacing(6)

        wiz_header = QHBoxLayout()
        self.wizardToggleBtn = QToolButton(wizard_panel)
        self.wizardToggleBtn.setObjectName("wizardToggle")
        self.wizardToggleBtn.setText("▾  Wizard — Pattern & Expansion Tester")
        self.wizardToggleBtn.setCheckable(True)
        self.wizardToggleBtn.setChecked(True)
        self.wizardToggleBtn.toggled.connect(self._toggle_wizard_drawer)

        self.isolatedModeBtn = QPushButton("Isolated Item", wizard_panel)
        self.isolatedModeBtn.setObjectName("segmentBtn")
        self.isolatedModeBtn.setCheckable(True)
        self.isolatedModeBtn.setChecked(True)

        self.stackModeBtn = QPushButton("Full Active Stack", wizard_panel)
        self.stackModeBtn.setObjectName("segmentBtn")
        self.stackModeBtn.setCheckable(True)

        mode_group = QButtonGroup(self)
        mode_group.setExclusive(True)
        mode_group.addButton(self.isolatedModeBtn)
        mode_group.addButton(self.stackModeBtn)

        wiz_header.addWidget(self.wizardToggleBtn)
        wiz_header.addStretch(1)
        wiz_header.addWidget(self.isolatedModeBtn)
        wiz_header.addWidget(self.stackModeBtn)

        self.wizardBody = QWidget(wizard_panel)
        wiz_body_layout = QVBoxLayout(self.wizardBody)
        wiz_body_layout.setContentsMargins(0, 2, 0, 0)
        wiz_body_layout.setSpacing(6)

        sample_row = QHBoxLayout()
        sample_row.setSpacing(8)
        sample_lbl = QLabel("Sample MUD Line / Input:", self.wizardBody)
        self.sampleInputEdit = QLineEdit(self.wizardBody)
        self.sampleInputEdit.setPlaceholderText(
            "Enter simulated MUD output or user command to dry-run..."
        )
        self.sampleInputEdit.returnPressed.connect(self._run_wizard_test)

        self.testRunBtn = QPushButton("Test", self.wizardBody)
        self.testRunBtn.setObjectName("primaryButton")
        self.testRunBtn.setMinimumWidth(84)
        self.testRunBtn.clicked.connect(self._run_wizard_test)

        sample_row.addWidget(sample_lbl)
        sample_row.addWidget(self.sampleInputEdit, 1)
        sample_row.addWidget(self.testRunBtn)

        self.wizardOutput = QTextEdit(self.wizardBody)
        self.wizardOutput.setObjectName("wizardConsole")
        self.wizardOutput.setReadOnly(True)
        self.wizardOutput.setMinimumHeight(96)
        self.wizardOutput.setMaximumHeight(150)
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        mono.setPointSize(9)
        self.wizardOutput.setFont(mono)

        wiz_body_layout.addLayout(sample_row)
        wiz_body_layout.addWidget(self.wizardOutput)

        wizard_layout.addLayout(wiz_header)
        wizard_layout.addWidget(self.wizardBody)

        right_splitter.addWidget(top_panel)
        right_splitter.addWidget(editor_panel)
        right_splitter.addWidget(wizard_panel)
        right_splitter.setStretchFactor(0, 4)
        right_splitter.setStretchFactor(1, 4)
        right_splitter.setStretchFactor(2, 2)

        main_splitter.addWidget(left_panel)
        main_splitter.addWidget(right_splitter)
        main_splitter.setSizes([250, 870])

        root_layout.addWidget(main_splitter, 1)
        self._on_editor_type_changed(self.typeCombo.currentText())
    def apply_theme(self, theme: Theme):
        self.theme = theme
        self.actionEdit.apply_theme(theme)
        self.setStyleSheet(
            f"""
QDialog {{
    background-color: {theme.base_canvas};
    color: {theme.text_primary};
}}
QFrame#spellbookPanel {{
    background-color: {theme.panel_surface};
    border: 1px solid {theme.border};
    border-radius: 6px;
}}
QLabel#sectionTitle {{
    color: {theme.text_primary};
    font-weight: bold;
    font-size: 13px;
    background: transparent;
}}
QLabel#mutedLabel {{
    color: {theme.text_muted};
    background: transparent;
}}
QLabel {{
    color: {theme.text_primary};
    background: transparent;
}}
QLineEdit, QComboBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background-color: {theme.base_canvas};
    color: {theme.text_primary};
    border: 1px solid {theme.border};
    border-radius: 4px;
    padding: 4px 8px;
    selection-background-color: {theme.accent};
    selection-color: {theme.base_canvas};
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {theme.accent};
}}
QTreeWidget#classTree {{
    background-color: {theme.panel_surface};
    border: none;
    outline: none;
    show-decoration-selected: 1;
}}
QTreeWidget#classTree::item {{
    padding: 4px 6px;
    border-radius: 4px;
}}
QTreeWidget#classTree::item:selected,
QTreeWidget#classTree::branch:selected {{
    background-color: {theme.elevated_surface};
}}
QTreeWidget#classTree::item:selected {{
    border-left: 3px solid {theme.accent};
}}
QTreeWidget#classTree::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 3px;
    border: 1px solid {theme.text_muted};
    background-color: {theme.base_canvas};
}}
QTreeWidget#classTree::indicator:hover {{
    border-color: {theme.accent};
}}
QTreeWidget#classTree::indicator:checked {{
    background-color: {theme.accent};
    border-color: {theme.accent};
}}
QTableWidget#itemsTable {{
    background-color: {theme.base_canvas};
    color: {theme.text_primary};
    border: 1px solid {theme.border};
    border-radius: 4px;
    gridline-color: {theme.border};
    outline: none;
}}
QTableWidget#itemsTable::item {{
    padding: 4px 6px;
    border-bottom: 1px solid {theme.panel_surface};
}}
QTableWidget#itemsTable::item:selected {{
    background-color: {theme.elevated_surface};
    color: {theme.text_primary};
}}
QHeaderView::section {{
    background-color: {theme.elevated_surface};
    color: {theme.text_muted};
    border: none;
    border-bottom: 1px solid {theme.border};
    padding: 5px 8px;
    font-weight: bold;
}}
QPushButton, QToolButton {{
    background-color: {theme.elevated_surface};
    color: {theme.text_primary};
    border: 1px solid {theme.border};
    border-radius: 4px;
    padding: 5px 12px;
}}
QToolButton {{
    padding: 2px 7px;
}}
QPushButton:hover, QToolButton:hover {{
    border-color: {theme.accent};
}}
QPushButton#primaryButton {{
    background-color: {theme.accent};
    color: {theme.base_canvas};
    font-weight: bold;
    border: 1px solid {theme.accent};
}}
QPushButton#segmentBtn {{
    padding: 3px 10px;
    font-size: 11px;
}}
QPushButton#segmentBtn:checked {{
    background-color: {theme.accent};
    color: {theme.base_canvas};
    font-weight: bold;
    border-color: {theme.accent};
}}
QToolButton#wizardToggle {{
    background: transparent;
    border: none;
    color: {theme.text_primary};
    font-weight: bold;
    font-size: 13px;
}}
QTextEdit#wizardConsole {{
    background-color: {theme.base_canvas};
    border: 1px solid {theme.border};
    border-radius: 4px;
    padding: 6px;
}}
QSplitter::handle {{
    background-color: {theme.border};
}}
"""
        )

    def refresh_all(self):
        self._populate_class_tree()
        self._populate_table()

    def _bound_map_classes(self) -> dict[str, list[str]]:
        bindings: dict[str, list[str]] = {}
        if self.map_db is None:
            return bindings
        try:
            zones, rooms = self.map_db.get_script_bindings()
            for zid, cls in zones.items():
                norm = normalize_class_path(cls)
                bindings.setdefault(norm, []).append(f"Zone #{zid}")
            for oid, cls in rooms.items():
                norm = normalize_class_path(cls)
                bindings.setdefault(norm, []).append(f"Room #{oid}")
        except Exception:
            pass
        return bindings

    def _category_icon_for_path(self, path: str) -> QIcon:
        low = path.lower()
        if any(k in low for k in ("combat", "kill", "attack", "fight", "pk")):
            return _make_badge_icon("combat", self.theme)
        if any(k in low for k in ("heal", "cure", "buff", "regen", "survival")):
            return _make_badge_icon("healing", self.theme)
        if any(k in low for k in ("map", "travel", "walk", "nav", "zone", "room")):
            return _make_badge_icon("map", self.theme)
        return _make_badge_icon("folder", self.theme)

    def _is_class_dimmed(self, path: str) -> bool:
        """Return True if class is disabled OR all toggleable items inside it are disabled."""
        if not self.classes.is_enabled(path):
            return True
        norm = normalize_class_path(path)
        toggleable_states: list[bool] = [
            *(t.enabled for t in self.triggers._triggers if t.group == norm),
            *(a.enabled for a in self.aliases._aliases.values() if a.group == norm),
            *(tm.enabled for tm in self.timers._timers.values() if tm.group == norm),
        ]
        if not toggleable_states:
            return False
        return not any(toggleable_states)
    def _checked_classes(self) -> set[str]:
        """Return all class paths currently checked in the left filter tree."""
        checked: set[str] = set()

        def _walk(node: QTreeWidgetItem):
            path = node.data(0, Qt.ItemDataRole.UserRole)
            if path and node.checkState(0) == Qt.CheckState.Checked:
                checked.add(path)
            for i in range(node.childCount()):
                _walk(node.child(i))

        for idx in range(self.classTree.topLevelItemCount()):
            _walk(self.classTree.topLevelItem(idx))
        return checked
    
    def _populate_class_tree(self):
        prev_checked = (
            self._checked_classes() if self.classTree.topLevelItemCount() > 0 else None
        )

        self._syncing_tree = True
        self.classTree.clear()
        map_bindings = self._bound_map_classes()

        sys_root = QTreeWidgetItem(self.classTree, ["system"])
        sys_root.setIcon(0, _make_badge_icon("folder", self.theme))
        sys_root.setData(0, Qt.ItemDataRole.UserRole, None)
        sys_root.setFlags(sys_root.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        sys_root.setForeground(0, QColor(self.theme.text_muted))
        profile_root = QTreeWidgetItem(self.classTree, [self.profile_name])
        profile_root.setIcon(0, _make_badge_icon("folder", self.theme))
        profile_root.setData(0, Qt.ItemDataRole.UserRole, None)
        profile_root.setFlags(profile_root.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        profile_root.setForeground(0, QColor(self.theme.text_muted))        

        nodes: dict[str, QTreeWidgetItem] = {}
        all_paths = sorted(self.classes._classes.keys())
        if "always" not in all_paths:
            all_paths.insert(0, "always")

        selected_item: QTreeWidgetItem | None = None
        bright_white = self.theme.ansi_bright.get(7, self.theme.text_primary)

        for path in all_paths:
            is_active = self.classes.is_enabled(path)
            parts = path.split("/")
            leaf_name = parts[-1]

            if path == "always" or parts[0] == "always":
                parent_node = (
                    sys_root
                    if len(parts) == 1
                    else nodes.get("/".join(parts[:-1]), sys_root)
                )
            else:
                parent_node = (
                    profile_root
                    if len(parts) == 1
                    else nodes.get("/".join(parts[:-1]), profile_root)
                )

            item = QTreeWidgetItem(parent_node, [leaf_name])
            item.setData(0, Qt.ItemDataRole.UserRole, path)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)

            filter_checked = (
                (path in prev_checked) if prev_checked is not None else is_active
            )
            item.setCheckState(
                0, Qt.CheckState.Checked if filter_checked else Qt.CheckState.Unchecked
            )
            item.setIcon(0, self._category_icon_for_path(path))

            font = item.font(0)
            if self._is_class_dimmed(path):
                font.setBold(False)
                item.setFont(0, font)
                item.setForeground(0, QColor(self.theme.text_muted))
            else:
                font.setBold(True)
                item.setFont(0, font)
                item.setForeground(0, QColor(bright_white))

            state_lbl = "Enabled" if is_active else "Disabled"
            if path in map_bindings:
                item.setText(0, f"{leaf_name}  📍")
                item.setToolTip(
                    0,
                    f"Class: {path} ({state_lbl})\nMap Bound: {', '.join(map_bindings[path])}",
                )
            else:
                item.setToolTip(0, f"Class: {path} ({state_lbl})")

            nodes[path] = item
            if path == self._selected_class:
                selected_item = item

        sys_root.setExpanded(True)
        profile_root.setExpanded(True)
        for node in nodes.values():
            node.setExpanded(True)

        if selected_item is not None:
            self.classTree.setCurrentItem(selected_item)
        elif "always" in nodes:
            self._selected_class = "always"
            self.classTree.setCurrentItem(nodes["always"])

        self._syncing_tree = False
        self._filter_class_tree(self.classFilterEdit.text())



    def _filter_class_tree(self, query: str):
        needle = query.strip().lower()

        def _apply_filter(node: QTreeWidgetItem) -> bool:
            path = node.data(0, Qt.ItemDataRole.UserRole)
            self_match = not needle or (
                path is not None and needle in path.lower()
            )
            child_match = False
            for i in range(node.childCount()):
                if _apply_filter(node.child(i)):
                    child_match = True
            visible = self_match or child_match
            node.setHidden(not visible)
            return visible

        for idx in range(self.classTree.topLevelItemCount()):
            _apply_filter(self.classTree.topLevelItem(idx))

    def _on_class_selected(self):
        if self._syncing_tree:
            return
        items = self.classTree.selectedItems()
        if not items:
            return
        path = items[0].data(0, Qt.ItemDataRole.UserRole)
        if not path:
            return
        self._selected_class = path
        self.editorClassBadge.setText(f"[{path}]")
        self._on_new_item()

    def _on_class_item_changed(self, item: QTreeWidgetItem, column: int):
        if self._syncing_tree or column != 0:
            return
        if not item.data(0, Qt.ItemDataRole.UserRole):
            return
        self._populate_table()

    def _on_add_class(self, default_prefix: str = ""):
        prompt = (
            f"New subclass under '{default_prefix}':"
            if default_prefix
            else "Enter class path (e.g. combat or zones/rivendell):"
        )
        raw, ok = QInputDialog.getText(self, "New Script Class", prompt)
        if not ok or not raw.strip():
            return
        full_path = f"{default_prefix}/{raw.strip()}" if default_prefix else raw.strip()
        valid, norm_or_err = validate_class_path(full_path)
        if not valid:
            QMessageBox.warning(self, "Invalid Class Name", norm_or_err)
            return
        self.classes.ensure_exists(norm_or_err, persist=True)
        self._selected_class = norm_or_err
        self._populate_class_tree()
        self._set_class_filter_checked(norm_or_err, True)
        self._populate_table()
        self.scriptChanged.emit()

    def _set_class_filter_checked(self, path: str, checked: bool):
        def _walk(node: QTreeWidgetItem):
            if node.data(0, Qt.ItemDataRole.UserRole) == path:
                node.setCheckState(
                    0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                )
            for i in range(node.childCount()):
                _walk(node.child(i))

        for idx in range(self.classTree.topLevelItemCount()):
            _walk(self.classTree.topLevelItem(idx))

    def _on_class_context_menu(self, pos):
        item = self.classTree.itemAt(pos)
        path = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        menu = QMenu(self)

        if path:
            entry = self.classes._classes.get(path)
            own_enabled = entry.enabled if entry is not None else True
            toggle_label = f"Disable '{path}'" if own_enabled else f"Enable '{path}'"
            act_toggle = menu.addAction(toggle_label)
            act_toggle.triggered.connect(
                lambda: self._toggle_class_live_state(path, not own_enabled)
            )
            menu.addSeparator()

        act_new = menu.addAction("New Class...")
        act_new.triggered.connect(lambda: self._on_add_class(""))

        if path:
            act_sub = menu.addAction(f"New Subclass in '{path}'...")
            act_sub.triggered.connect(lambda: self._on_add_class(path))

            if path != "always":
                menu.addSeparator()
                act_unclass = menu.addAction("Unclass (Move items to 'always')")
                act_unclass.triggered.connect(lambda: self._unclass_target(path))

                act_del = menu.addAction("Delete Class && All Items")
                act_del.triggered.connect(lambda: self._delete_class_target(path))

        menu.exec(self.classTree.viewport().mapToGlobal(pos))

    def _toggle_class_live_state(self, path: str, enabled: bool):
        self._syncing_tree = True
        try:
            self.classes.set_enabled(path, enabled, create=False, persist=True)
        finally:
            self._syncing_tree = False
        self._populate_class_tree()
        self._populate_table()
        self.scriptChanged.emit()

    def _unclass_target(self, path: str):
        self.classes.handle_command(f"#unclass {{{path}}}", interactive=False)
        self._selected_class = "always"
        self.refresh_all()
        self.scriptChanged.emit()

    def _delete_class_target(self, path: str):
        reply = QMessageBox.question(
            self,
            "Delete Class",
            f"Delete class '{path}' and all triggers, aliases, variables, and timers inside it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.classes.handle_command(f"#delclass {{{path}}}", interactive=False)
        self._selected_class = "always"
        self.refresh_all()
        self.scriptChanged.emit()
    def _collect_items_for_classes(self, groups: set[str]) -> list[_SpellItemRow]:
        rows: list[_SpellItemRow] = []
        norm_groups = {normalize_class_path(g) for g in groups}
        if not norm_groups:
            return rows

        for trig in self.triggers._triggers:
            if trig.group in norm_groups:
                rows.append(
                    _SpellItemRow(
                        kind="Trigger",
                        group=trig.group,
                        key_or_pattern=trig.pattern,
                        preview=trig.body,
                        enabled=trig.enabled,
                        ref=trig,
                    )
                )

        for alias in sorted(
            self.aliases._aliases.values(), key=lambda a: (a.group, a.name)
        ):
            if alias.group in norm_groups:
                rows.append(
                    _SpellItemRow(
                        kind="Alias",
                        group=alias.group,
                        key_or_pattern=alias.name,
                        preview=alias.body,
                        enabled=alias.enabled,
                        ref=alias,
                    )
                )

        for (grp, _name), var in sorted(self.variables._vars.items()):
            if grp in norm_groups:
                rows.append(
                    _SpellItemRow(
                        kind="Variable",
                        group=var.group,
                        key_or_pattern=var.name,
                        preview=format_typed_value(var.value),
                        enabled=True,
                        ref=var,
                    )
                )

        for timer in sorted(
            self.timers._timers.values(), key=lambda t: (t.group, t.name)
        ):
            if timer.group in norm_groups:
                rows.append(
                    _SpellItemRow(
                        kind="Timer",
                        group=timer.group,
                        key_or_pattern=f"{timer.name} ({timer.interval:g}s)",
                        preview=timer.body,
                        enabled=timer.enabled,
                        ref=timer,
                    )
                )

        return rows

    def _populate_table(self):
        self._syncing_table = True
        self.itemsTable.setRowCount(0)

        type_filter = self.typeFilterCombo.currentText()
        search_needle = self.itemSearchEdit.text().strip().lower()

        checked_groups = self._checked_classes()
        raw_rows = self._collect_items_for_classes(checked_groups)
        filtered: list[_SpellItemRow] = []
        for r in raw_rows:
            if type_filter != "All Types" and r.kind != type_filter:
                continue
            if search_needle and (
                search_needle not in r.key_or_pattern.lower()
                and search_needle not in r.preview.lower()
                and search_needle not in r.kind.lower()
                and search_needle not in r.group.lower()
            ):
                continue
            filtered.append(r)

        self._visible_rows = filtered
        self.itemsTable.setRowCount(len(filtered))

        for row_idx, item_row in enumerate(filtered):
            type_item = QTableWidgetItem(item_row.kind)
            type_item.setIcon(_make_badge_icon(item_row.kind, self.theme))

            label = (
                f"[{item_row.group}] {item_row.key_or_pattern}"
                if len(checked_groups) > 1
                else item_row.key_or_pattern
            )
            pat_item = QTableWidgetItem(label)
            prev_item = QTableWidgetItem(item_row.preview.replace("\n", " "))

            en_item = QTableWidgetItem()
            if item_row.kind == "Variable":
                en_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                en_item.setCheckState(Qt.CheckState.Checked)
            else:
                en_item.setFlags(
                    Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsUserCheckable
                )
                en_item.setCheckState(
                    Qt.CheckState.Checked
                    if item_row.enabled
                    else Qt.CheckState.Unchecked
                )

            self.itemsTable.setItem(row_idx, 0, type_item)
            self.itemsTable.setItem(row_idx, 1, pat_item)
            self.itemsTable.setItem(row_idx, 2, prev_item)
            self.itemsTable.setItem(row_idx, 3, en_item)

        self._syncing_table = False

    def _on_table_row_selected(self):
        if self._syncing_table:
            return
        sel = self.itemsTable.selectionModel().selectedRows()
        if not sel:
            return
        idx = sel[0].row()
        if 0 <= idx < len(self._visible_rows):
            self._load_row_into_editor(self._visible_rows[idx])

    def _on_table_item_changed(self, item: QTableWidgetItem):
        if self._syncing_table or item.column() != 3:
            return
        row_idx = item.row()
        if not (0 <= row_idx < len(self._visible_rows)):
            return
        row = self._visible_rows[row_idx]
        if row.kind == "Variable":
            return

        new_enabled = item.checkState() == Qt.CheckState.Checked
        row.enabled = new_enabled

        if row.kind == "Trigger":
            trig: Trigger = row.ref
            trig.enabled = new_enabled
            opts = set(trig.options)
            if new_enabled:
                opts.discard("disable")
            else:
                opts.add("disable")
            trig.options = frozenset(opts)
            if not trig.ephemeral:
                self.triggers._save_group(trig.group)
        elif row.kind == "Alias":
            row.ref.enabled = new_enabled
        elif row.kind == "Timer":
            row.ref.enabled = new_enabled

        if self._editing_row is row:
            self.enabledCheck.setChecked(new_enabled)
        self._populate_class_tree()
        self.scriptChanged.emit()

    def _on_editor_type_changed(self, kind: str):
        self.editorHeaderLabel.setText(f"Item Editor — {kind}")
        is_trigger = kind == "Trigger"
        is_alias = kind == "Alias"
        is_var = kind == "Variable"
        is_timer = kind == "Timer"

        self.patternRowWidget.setVisible(is_trigger or is_timer)
        self.patternEdit.setVisible(is_trigger)
        self.intervalSpin.setVisible(is_timer)

        if is_trigger:
            self.nameLabel.setText("Label:")
            self.nameEdit.setPlaceholderText("Optional note / identifier")
            self.patternLabel.setText("Pattern:")
            self.actionLabel.setText("Action:")
        elif is_alias:
            self.nameLabel.setText("Alias:")
            self.nameEdit.setPlaceholderText("e.g., k or buffup")
            self.actionLabel.setText("Action:")
        elif is_var:
            self.nameLabel.setText("Var:")
            self.nameEdit.setPlaceholderText("e.g., target (without @)")
            self.actionLabel.setText("Value:")
        elif is_timer:
            self.nameLabel.setText("Name:")
            self.nameEdit.setPlaceholderText("e.g., tick_check")
            self.patternLabel.setText("Interval:")
            self.actionLabel.setText("Action:")

        self.enabledCheck.setVisible(not is_var)
        self.regexCheck.setVisible(is_trigger)
        self.caseCheck.setVisible(is_trigger)
        self.promptCheck.setVisible(is_trigger)
        self.oneshotCheck.setVisible(is_trigger or is_alias or is_timer)

    def _load_row_into_editor(self, row: _SpellItemRow):
        self._editing_row = row
        self._selected_class = row.group
        self.editorClassBadge.setText(f"[{row.group}]")
        self.typeCombo.setCurrentText(row.kind)
        self._on_editor_type_changed(row.kind)

        if row.kind == "Trigger":
            trig: Trigger = row.ref
            self.nameEdit.setText("")
            self.patternEdit.setText(trig.pattern)
            self.actionEdit.setPlainText(trig.body)
            self.enabledCheck.setChecked(trig.enabled)
            self.regexCheck.setChecked("regex" in trig.options)
            self.caseCheck.setChecked("case" in trig.options)
            self.promptCheck.setChecked("prompt" in trig.options)
            self.oneshotCheck.setChecked(trig.oneshot)
        elif row.kind == "Alias":
            alias: Alias = row.ref
            self.nameEdit.setText(alias.name)
            self.actionEdit.setPlainText(alias.body)
            self.enabledCheck.setChecked(alias.enabled)
            self.oneshotCheck.setChecked(alias.oneshot)
        elif row.kind == "Variable":
            var: Variable = row.ref
            self.nameEdit.setText(var.name)
            if isinstance(var.value, (list, dict)):
                self.actionEdit.setPlainText(json.dumps(var.value, indent=2))
            else:
                self.actionEdit.setPlainText(format_typed_value(var.value))
        elif row.kind == "Timer":
            timer: TimerEntry = row.ref
            self.nameEdit.setText(timer.name)
            self.intervalSpin.setValue(timer.interval)
            self.actionEdit.setPlainText(timer.body)
            self.enabledCheck.setChecked(timer.enabled)
            self.oneshotCheck.setChecked(timer.oneshot)
    def _on_new_item(self):
        self._editing_row = None
        self.itemsTable.clearSelection()
        self.nameEdit.clear()
        self.patternEdit.clear()
        self.actionEdit.clear()
        self.enabledCheck.setChecked(True)
        self.regexCheck.setChecked(False)
        self.caseCheck.setChecked(False)
        self.promptCheck.setChecked(False)
        self.oneshotCheck.setChecked(False)
        self.intervalSpin.setValue(10.0)

    def _on_save_item(self):
        kind = self.typeCombo.currentText()
        group = self._selected_class
        body = self.actionEdit.toPlainText().strip()

        if kind == "Trigger":
            pattern = self.patternEdit.text()
            if not pattern or not body:
                QMessageBox.warning(
                    self, "Missing Fields", "Trigger requires Pattern and Action."
                )
                return
            opts: set[str] = set()
            if self.regexCheck.isChecked():
                opts.add("regex")
            if self.caseCheck.isChecked():
                opts.add("case")
            if self.promptCheck.isChecked():
                opts.add("prompt")
            if not self.enabledCheck.isChecked():
                opts.add("disable")

            try:
                compile_cmud_pattern(
                    pattern,
                    case_sensitive="case" in opts,
                    use_regex="regex" in opts,
                )
            except re.error as exc:
                QMessageBox.warning(self, "Invalid Pattern", f"Regex error: {exc}")
                return

            if self._editing_row and self._editing_row.kind == "Trigger":
                old_trig: Trigger = self._editing_row.ref
                if old_trig in self.triggers._triggers:
                    self.triggers._triggers.remove(old_trig)
                if not old_trig.ephemeral:
                    self.triggers._save_group(old_trig.group)

            trig = self.triggers.add(
                pattern=pattern,
                body=body,
                group=group,
                options=opts,
                oneshot=self.oneshotCheck.isChecked(),
                ephemeral=False,
            )
            trig.enabled = self.enabledCheck.isChecked()
            self.triggers._save_group(group)

        elif kind == "Alias":
            name = self.nameEdit.text().strip().lower()
            if not name or not body:
                QMessageBox.warning(
                    self, "Missing Fields", "Alias requires Name and Action."
                )
                return
            if self._editing_row and self._editing_row.kind == "Alias":
                old_alias: Alias = self._editing_row.ref
                if old_alias.name != name:
                    self.aliases.remove(old_alias.name)
            alias = self.aliases.add(
                name=name,
                body=body,
                group=group,
                oneshot=self.oneshotCheck.isChecked(),
            )
            alias.enabled = self.enabledCheck.isChecked()

        elif kind == "Variable":
            name = self.nameEdit.text().lstrip("@").strip().lower()
            if not name:
                QMessageBox.warning(self, "Missing Name", "Variable requires a name.")
                return
            if self._editing_row and self._editing_row.kind == "Variable":
                old_var: Variable = self._editing_row.ref
                if old_var.name != name:
                    self.variables.remove_var(old_var.name, group=group)
            self.variables.set_var(name, parse_typed_value(body), group=group)

        elif kind == "Timer":
            name = self.nameEdit.text().strip().lower()
            if not name or not body:
                QMessageBox.warning(
                    self, "Missing Fields", "Timer requires Name and Action."
                )
                return
            if self._editing_row and self._editing_row.kind == "Timer":
                old_timer: TimerEntry = self._editing_row.ref
                if old_timer.name != name:
                    self.timers.remove(old_timer.name)
            entry = self.timers.add(
                name=name,
                body=body,
                interval=self.intervalSpin.value(),
                group=group,
                oneshot=self.oneshotCheck.isChecked(),
            )
            entry.enabled = self.enabledCheck.isChecked()

        self._editing_row = None
        self.refresh_all()
        self.scriptChanged.emit()
    def _on_delete_item(self):
        sel = self.itemsTable.selectionModel().selectedRows()
        if not sel:
            return
        idx = sel[0].row()
        if not (0 <= idx < len(self._visible_rows)):
            return
        row = self._visible_rows[idx]

        if row.kind == "Trigger":
            trig: Trigger = row.ref
            if trig in self.triggers._triggers:
                self.triggers._triggers.remove(trig)
            if not trig.ephemeral:
                self.triggers._save_group(trig.group)
        elif row.kind == "Alias":
            self.aliases.remove(row.ref.name)
        elif row.kind == "Variable":
            self.variables.remove_var(row.ref.name, group=row.group)
        elif row.kind == "Timer":
            self.timers.remove(row.ref.name)

        self._on_new_item()
        self.refresh_all()
        self.scriptChanged.emit()

    def _on_duplicate_item(self):
        sel = self.itemsTable.selectionModel().selectedRows()
        if not sel:
            return
        idx = sel[0].row()
        if not (0 <= idx < len(self._visible_rows)):
            return
        row = self._visible_rows[idx]
        self._load_row_into_editor(row)
        self._editing_row = None
        if row.kind in ("Alias", "Variable", "Timer"):
            self.nameEdit.setText(f"{self.nameEdit.text()}_copy")
        else:
            self.patternEdit.setText(f"{self.patternEdit.text()}_copy")

    def _toggle_wizard_drawer(self, expanded: bool):
        self.wizardBody.setVisible(expanded)
        prefix = "▾" if expanded else "▸"
        self.wizardToggleBtn.setText(f"{prefix}  Wizard — Pattern & Expansion Tester")

    def _build_dry_run_parser(self) -> CmdParser:
        sandbox_vars = VariableManager(
            variables_dir=None,
            classes=self.classes,
            sys_vars_provider=self.variables.sys_vars_provider,
        )
        sandbox_vars._vars = copy.deepcopy(self.variables._vars)

        sandbox_aliases = AliasManager(
            aliases_dir=None,
            max_depth=self.aliases.max_depth,
            classes=self.classes,
        )
        sandbox_aliases._aliases = copy.deepcopy(self.aliases._aliases)

        return CmdParser(
            aliases=sandbox_aliases,
            classes=self.classes,
            triggers=None,
            variables=sandbox_vars,
            timers=None,
            paths=None,
            move_translator=self.cmd_parser.move_translator,
            room_find_fn=self.cmd_parser.room_find_fn,
            path_len_fn=self.cmd_parser.path_len_fn,
            script_dir=self.cmd_parser.script_dir,
        )
    def _run_wizard_test(self):
        sample = self.sampleInputEdit.text()
        if not sample:
            self.wizardOutput.setHtml(
                f"<span style='color:{self.theme.text_muted}'>Enter a sample MUD line or input command above and click Test.</span>"
            )
            return

        isolated = self.isolatedModeBtn.isChecked()
        kind = self.typeCombo.currentText()
        dry_parser = self._build_dry_run_parser()

        ok_c = self.theme.ansi_normal.get(2, "#68B684")
        warn_c = self.theme.ansi_normal.get(3, "#D9B26F")
        err_c = self.theme.ansi_normal.get(1, "#E06C75")
        out: list[str] = []

        if isolated:
            if kind == "Trigger":
                pattern = self.patternEdit.text()
                body = self.actionEdit.toPlainText().strip()
                use_regex = self.regexCheck.isChecked()
                try:
                    compiled = compile_cmud_pattern(
                        pattern,
                        case_sensitive=self.caseCheck.isChecked(),
                        use_regex=use_regex,
                    )
                except re.error as exc:
                    self.wizardOutput.setHtml(
                        f"<span style='color:{err_c}'>Regex Error: {self._esc(str(exc))}</span>"
                    )
                    return

                match = compiled.search(sample)
                if not match:
                    out.append(f"<span style='color:{err_c}'>NO MATCH against pattern: {self._esc(pattern)}</span>")
                    out.append(f"<span style='color:{err_c}'>Status: No Match</span>")
                else:
                    caps = [f'%0 = "{self._esc(match.group(0))}"']
                    for idx, grp in enumerate(match.groups(), start=1):
                        caps.append(f'%{idx} = "{self._esc(grp or "")}"')
                    out.append(f"<span style='color:{ok_c}'>MATCHED: {'  |  '.join(caps)}</span>")
                    sub = TriggerManager._substitute(body, match)
                    _, fb, cmds = dry_parser.parse(sub, True, interactive=False)
                    out.append(f"<span style='color:{warn_c}'>EXPANDED OUTPUT (Dry Run):</span>")
                    if cmds:
                        out.append(f"  {' -&gt; '.join(self._esc(c) for c in cmds)}")
                    if fb:
                        out.append(f"  [Local] {self._esc(fb)}")
                    mode = "Regex" if use_regex else "Wildcard"
                    out.append(f"<span style='color:{ok_c}'>Status: Match Successful ({mode})</span>")

            elif kind == "Alias":
                name = self.nameEdit.text().strip().lower()
                body = self.actionEdit.toPlainText().strip()
                parts = sample.strip().split(None, 1)
                head = parts[0].lower() if parts else ""
                rest = parts[1] if len(parts) > 1 else ""
                if head != name:
                    out.append(f"<span style='color:{err_c}'>NO MATCH: '{self._esc(head)}' != '{self._esc(name)}'</span>")
                else:
                    sub = AliasManager._substitute_args(body, rest)
                    _, fb, cmds = dry_parser.parse(sub, True, interactive=False)
                    out.append(f"<span style='color:{ok_c}'>MATCHED ALIAS: {self._esc(name)}</span>")
                    out.append(f"<span style='color:{warn_c}'>EXPANDED OUTPUT (Dry Run):</span>")
                    if cmds:
                        out.append(f"  {' -&gt; '.join(self._esc(c) for c in cmds)}")
                    if fb:
                        out.append(f"  [Local] {self._esc(fb)}")
            else:
                body = self.actionEdit.toPlainText().strip() or sample
                _, fb, cmds = dry_parser.parse(body, True, interactive=False)
                out.append(f"<span style='color:{warn_c}'>DRY RUN ({kind}):</span>")
                if cmds:
                    out.append(f"  {' -&gt; '.join(self._esc(c) for c in cmds)}")
                if fb:
                    out.append(f"  [Local] {self._esc(fb)}")
        else:
            matched_trigs: list[tuple[Trigger, re.Match[str]]] = []
            for trig in self.triggers._triggers:
                if not self.triggers._is_active(trig):
                    continue
                assert trig.compiled is not None
                m = trig.compiled.search(sample)
                if m:
                    matched_trigs.append((trig, m))
                    if "notrig" in trig.options:
                        break

            if matched_trigs:
                out.append(f"<span style='color:{ok_c}'>ACTIVE STACK: {len(matched_trigs)} trigger(s) matched</span>")
                for trig, m in matched_trigs:
                    sub = TriggerManager._substitute(trig.body, m)
                    _, fb, cmds = dry_parser.parse(sub, True, interactive=False)
                    cmd_str = " -&gt; ".join(self._esc(c) for c in cmds) if cmds else "(no server cmd)"
                    out.append(f"  • [{self._esc(trig.group)}] {self._esc(trig.pattern)} → {cmd_str}")
                    if fb:
                        out.append(f"    [Local] {self._esc(fb)}")
            else:
                _, fb, cmds = dry_parser.parse(sample, True, interactive=False)
                out.append(f"<span style='color:{warn_c}'>ACTIVE STACK (Command / Alias Expansion):</span>")
                if cmds:
                    out.append(f"  {' -&gt; '.join(self._esc(c) for c in cmds)}")
                if fb:
                    out.append(f"  [Local] {self._esc(fb)}")

        self.wizardOutput.setHtml("<br>".join(out))

    @staticmethod
    def _esc(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
