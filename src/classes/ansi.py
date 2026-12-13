from PySide6.QtGui import QColor, QFont, QTextCharFormat
from src.classes.theme import DARK_SLATE, Theme


class AnsiParser:
    def __init__(self, theme: Theme = DARK_SLATE):
        self._buf = ""
        self.theme = theme
        self._default_fg = QColor(theme.text_primary)
        self._default_bg = QColor(theme.base_canvas)
        self._fg = self._default_fg
        self._bg = self._default_bg
        self._bold = False


    def current_format(self) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(self._fg)
        fmt.setBackground(self._bg)
        fmt.setFontWeight(
            QFont.Weight.Bold if self._bold else QFont.Weight.Normal
        )
        return fmt

    def _apply_sgr(self, params_str: str):
        parts = [int(p) if p else 0 for p in params_str.split(";")]
        for code in parts:
            if code == 0:
                self._fg = self._default_fg
                self._bg = self._default_bg
                self._bold = False
            elif code == 1:
                self._bold = True
            elif code == 22:
                self._bold = False
            elif 30 <= code <= 37:
                palette = self.theme.ansi_bright if self._bold else self.theme.ansi_normal
                self._fg = QColor(palette[code - 30])
            elif code == 39:
                self._fg = self._default_fg
            elif 40 <= code <= 47:
                self._bg = QColor(self.theme.ansi_normal[code - 40])
            elif code == 49:
                self._bg = self._default_bg
            elif 90 <= code <= 97:
                self._fg = QColor(self.theme.ansi_bright[code - 90])
            elif 100 <= code <= 107:
                self._bg = QColor(self.theme.ansi_bright[code - 100])
                

    def parse(self, text: str) -> list[tuple[str, QTextCharFormat]]:
        data = self._buf + text
        self._buf = ""

        chunks: list[tuple[str, QTextCharFormat]] = []
        plain: list[str] = []
        i = 0
        n = len(data)
        while i < n:
            ch = data[i]
            if ch == "\x1b":
                if i + 1 >= n:
                    self._buf = data[i:]
                    break
                if data[i + 1] == "[":
                    end = i + 2
                    while end < n and not ("@" <= data[end] <= "~"):
                        end += 1
                    if end >= n:
                        self._buf = data[i:]
                        break
                    if plain:
                        chunks.append(("".join(plain), self.current_format()))
                        plain.clear()
                    if data[end] == "m":
                        self._apply_sgr(data[i + 2 : end])
                    i = end + 1
                    continue
                i += 2
                continue
            plain.append(ch)
            i += 1

        if plain:
            chunks.append(("".join(plain), self.current_format()))

        return chunks
    
    def set_theme(self, theme: Theme):
        was_default_fg = self._fg == self._default_fg
        was_default_bg = self._bg == self._default_bg
        self.theme = theme
        self._default_fg = QColor(theme.text_primary)
        self._default_bg = QColor(theme.base_canvas)
        if was_default_fg:
            self._fg = self._default_fg
        if was_default_bg:
            self._bg = self._default_bg
