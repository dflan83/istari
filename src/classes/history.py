from collections import deque
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit


class HistoryLineEdit(QLineEdit):
    def __init__(self, parent=None, max_history: int = 100):
        super().__init__(parent)
        self._history: deque[str] = deque(maxlen=max_history)
        self._index: int | None = None
        self._draft: str = ""

    def record(self, command: str):
        if command:
            self._history.append(command)
        self._index = None
        self._draft = ""

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Up:
            if not self._history:
                return
            if self._index is None:
                self._draft = self.text()
                self._index = len(self._history) - 1
            elif self._index > 0:
                self._index -= 1
            self.setText(self._history[self._index])
            self.setCursorPosition(len(self.text()))
            return

        if key == Qt.Key.Key_Down:
            if self._index is None:
                return
            if self._index < len(self._history) - 1:
                self._index += 1
                self.setText(self._history[self._index])
            else:
                self._index = None
                self.setText(self._draft)
            self.setCursorPosition(len(self.text()))
            return

        super().keyPressEvent(event)
