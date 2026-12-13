from PySide6.QtGui import QColor, QFont, QTextCharFormat

ANSI_NORMAL = {
    0: "#1e1e1e",
    1: "#cc3333",
    2: "#2e8b57",
    3: "#b8860b",
    4: "#3366cc",
    5: "#9933cc",
    6: "#008b8b",
    7: "#cccccc",
}

ANSI_BRIGHT = {
    0: "#666666",
    1: "#ff5555",
    2: "#50fa7b",
    3: "#f1fa8c",
    4: "#6699ff",
    5: "#ff79c6",
    6: "#8be9fd",
    7: "#ffffff",
}


class AnsiParser:
    def __init__(self, default_fg: str = "#d4d4d4", default_bg: str = "#121212"):
        self._buf = ""
        self._default_fg = QColor(default_fg)
        self._default_bg = QColor(default_bg)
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
                palette = ANSI_BRIGHT if self._bold else ANSI_NORMAL
                self._fg = QColor(palette[code - 30])
            elif code == 39:
                self._fg = self._default_fg
            elif 40 <= code <= 47:
                self._bg = QColor(ANSI_NORMAL[code - 40])
            elif code == 49:
                self._bg = self._default_bg
            elif 90 <= code <= 97:
                self._fg = QColor(ANSI_BRIGHT[code - 90])
            elif 100 <= code <= 107:
                self._bg = QColor(ANSI_BRIGHT[code - 100])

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
