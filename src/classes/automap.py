from PySide6.QtWidgets import (
    QLabel,
    QMenuBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class AutoMapPanel(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("autoMapPanel")

        self.menuBar = QMenuBar(self)
        self.menuBar.setNativeMenuBar(False)

        fileMenu = self.menuBar.addMenu("File")
        fileMenu.addAction("New Map")
        fileMenu.addAction("Open Map...")
        fileMenu.addAction("Save Map")
        fileMenu.addSeparator()
        fileMenu.addAction("Import...")
        fileMenu.addAction("Export...")

        editMenu = self.menuBar.addMenu("Edit")
        editMenu.addAction("Move Room")
        editMenu.addAction("Merge Rooms")
        editMenu.addAction("Delete Room")
        editMenu.addSeparator()
        editMenu.addAction("Set Current Location")
        editMenu.addAction("Room Properties...")
        editMenu.addSeparator()
        editMenu.addAction("Preferences...")

        viewMenu = self.menuBar.addMenu("View")
        viewMenu.addAction("Zoom In")
        viewMenu.addAction("Zoom Out")
        viewMenu.addAction("Reset Zoom")
        viewMenu.addSeparator()
        viewMenu.addAction("Level Up")
        viewMenu.addAction("Level Down")
        viewMenu.addSeparator()
        viewMenu.addAction("Directions...")

        configMenu = self.menuBar.addMenu("Config")
        configMenu.addAction("Explore Mode").setCheckable(True)
        configMenu.addAction("Track Mode").setCheckable(True)
        configMenu.addAction("Follow Mode").setCheckable(True)
        configMenu.addSeparator()
        configMenu.addAction("Auto Configure...")
        configMenu.addAction("Configuration Settings...")

        self.canvasPlaceholder = QLabel("AutoMap canvas", self)
        self.canvasPlaceholder.setObjectName("autoMapPlaceholder")

        self.infoBox = QTextEdit(self)
        self.infoBox.setObjectName("autoMapInfo")
        self.infoBox.setReadOnly(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.menuBar)
        layout.addWidget(self.canvasPlaceholder, 75)
        layout.addWidget(self.infoBox, 25)
        
    def apply_theme(self, theme):
        self.setStyleSheet(
            f"QWidget#autoMapPanel {{"
            f"  background-color: {theme.panel_surface};"
            f"  color: {theme.text_primary};"
            f"}}"
            f"QMenuBar {{"
            f"  background-color: {theme.elevated_surface};"
            f"  color: {theme.text_primary};"
            f"  border-bottom: 1px solid {theme.border};"
            f"}}"
            f"QMenuBar::item:selected {{"
            f"  background-color: {theme.accent};"
            f"  color: {theme.base_canvas};"
            f"}}"
            f"QLabel#autoMapPlaceholder {{"
            f"  background-color: {theme.base_canvas};"
            f"  color: {theme.text_muted};"
            f"  border: 1px solid {theme.border};"
            f"}}"
            f"QTextEdit#autoMapInfo {{"
            f"  background-color: {theme.base_canvas};"
            f"  color: {theme.text_primary};"
            f"  border: 1px solid {theme.border};"
            f"  border-radius: 4px;"
            f"  padding: 6px;"
            f"  selection-background-color: {theme.accent};"
            f"  selection-color: {theme.base_canvas};"
            f"}}"
        )


