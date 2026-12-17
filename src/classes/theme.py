from dataclasses import dataclass

@dataclass(frozen=True)
class Theme:
    name: str
    base_canvas: str
    panel_surface: str
    elevated_surface: str
    border: str
    text_primary: str
    text_muted: str
    accent: str
    echo: str
    quit_hover: str
    ansi_normal: dict[int, str]
    ansi_bright: dict[int, str]

    def stylesheet(self) -> str:
        return f"""
QMainWindow {{
    background-color: {self.panel_surface};
    color: {self.text_primary};
}}

QWidget#centralContainer {{
    background-color: {self.panel_surface};
    color: {self.text_primary};
    border: 1px solid {self.border};
}}

QWidget#centralContainer[maximized="true"] {{
    border: none;
}}

QTextEdit#mudOutput {{
    background-color: {self.base_canvas};
    color: {self.text_primary};
    border: 1px solid {self.border};
    border-radius: 4px;
    padding: 6px;
    selection-background-color: {self.accent};
    selection-color: {self.base_canvas};
}}

QLineEdit#commandInput {{
    background-color: {self.base_canvas};
    color: {self.text_primary};
    border: 1px solid {self.border};
    border-radius: 4px;
    padding: 6px 8px;
    selection-background-color: {self.accent};
    selection-color: {self.base_canvas};
}}

QLineEdit#commandInput:focus {{
    border: 1px solid {self.accent};
}}

QPushButton {{
    background-color: {self.elevated_surface};
    color: {self.text_primary};
    border: 1px solid {self.border};
    border-radius: 4px;
    padding: 5px 12px;
}}

QPushButton:hover {{
    border-color: {self.accent};
}}

QPushButton:pressed {{
    background-color: {self.base_canvas};
}}

QPushButton#windowControl, QPushButton#quitButton {{
    background-color: transparent;
    color: {self.text_muted};
    border: none;
    border-radius: 4px;
    padding: 4px 8px; min-width: 24px; min-height: 20px;
}}

QPushButton#windowControl:hover {{
    background-color: {self.elevated_surface};
    color: {self.text_primary};
}}

QPushButton#quitButton:hover {{
    background-color: {self.quit_hover};
    color: {self.text_primary};
}}

QScrollBar:vertical {{
    background: {self.base_canvas};
    width: 10px;
    margin: 0;
}}

QScrollBar::handle:vertical {{
    background: {self.border};
    min-height: 24px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {self.text_muted};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QMenu {{
    background-color: {self.elevated_surface};
    color: {self.text_primary};
    border: 1px solid {self.border};
    padding: 4px;
}}

QMenu::item {{
    padding: 5px 20px 5px 10px;
    border-radius: 3px;
}}

QMenu::item:selected {{
    background-color: {self.accent};
    color: {self.base_canvas};
}}

QToolButton#menuButton {{
    background-color: transparent;
    color: {self.text_primary};
    border: none;
    padding: 4px 10px;
    font-size: 14px;
}}

QToolButton#menuButton:hover {{
    background-color: {self.elevated_surface};
}}

QToolButton#menuButton::menu-indicator {{
    image: none;
}}

"""


DARK_SLATE = Theme(
    name="dark_slate",
    base_canvas="#0F141B",
    echo="#5CE1E6",
    panel_surface="#161D26",
    elevated_surface="#1F2937",
    border="#2B3748",
    text_primary="#D8E0EA",
    text_muted="#8A99AD",
    accent="#5BA4CF",
    quit_hover="#B84A52",
    ansi_normal={
        0: "#243040",
        1: "#E06C75",
        2: "#68B684",
        3: "#D9B26F",
        4: "#5C9CE6",
        5: "#B48EAD",
        6: "#56B6C2",
        7: "#C5D0DC",
    },
    ansi_bright={
        0: "#5C6F84",
        1: "#F08C94",
        2: "#88D4A2",
        3: "#EDD08D",
        4: "#7FB5F2",
        5: "#CFAAD8",
        6: "#7CD2DD",
        7: "#EEF3F8",
    },
)

MIDNIGHT_CHARCOAL = Theme(
    name="Midnight Charcoal",
    base_canvas="#121214",
    echo="#5CE1E6",
    panel_surface="#1A1A1E",
    elevated_surface="#25252B",
    border="#34343D",
    text_primary="#E2E2E6",
    text_muted="#8E8E98",
    accent="#D99B52",
    quit_hover="#B84A52",
    ansi_normal=DARK_SLATE.ansi_normal,
    ansi_bright=DARK_SLATE.ansi_bright,
)

CLASSIC_DEFAULT = Theme(
    name="Classic Default",
    base_canvas="#121212",
    panel_surface="#1A1A1A",
    elevated_surface="#262626",
    border="#383838",
    echo="#8BE9FD",
    text_primary="#D4D4D4",
    text_muted="#888888",
    accent="#6699FF",
    quit_hover="#CC3333",
    ansi_normal={
        0: "#1E1E1E",
        1: "#CC3333",
        2: "#2E8B57",
        3: "#B8860B",
        4: "#3366CC",
        5: "#9933CC",
        6: "#008B8B",
        7: "#CCCCCC",
    },
    ansi_bright={
        0: "#666666",
        1: "#FF5555",
        2: "#50FA7B",
        3: "#F1FA8C",
        4: "#6699FF",
        5: "#FF79C6",
        6: "#8BE9FD",
        7: "#FFFFFF",
    },
)

FOREST_MOSS = Theme(
    name="Forest Moss",
    base_canvas="#101613",
    panel_surface="#161F1B",
    elevated_surface="#1F2C26",
    border="#2C3E36",
    echo="#5CE1E6",
    text_primary="#D6E2DA",
    text_muted="#83998C",
    accent="#6AB08C",
    quit_hover="#B84A52",
    ansi_normal=DARK_SLATE.ansi_normal,
    ansi_bright=DARK_SLATE.ansi_bright,
)

SOLAR_DUSK = Theme(
    name="Solar Dusk",
    base_canvas="#17131B",
    panel_surface="#201A26",
    elevated_surface="#2C2434",
    border="#3D3248",
    text_primary="#E4DCEB",
    text_muted="#9B8FA8",
    echo="#67E8F9",
    accent="#C78BDA",
    quit_hover="#B84A52",
    ansi_normal=DARK_SLATE.ansi_normal,
    ansi_bright=DARK_SLATE.ansi_bright,
)

PARCHMENT_LIGHT = Theme(
    name="Parchment Light",
    base_canvas="#F4EFE6",
    panel_surface="#EAE2D3",
    elevated_surface="#DFD5C3",
    border="#C4B7A0",
    echo="#0E7490",
    text_primary="#26231E",
    text_muted="#6B6254",
    accent="#3B6E8C",
    quit_hover="#C94A4A",
    ansi_normal={
        0: "#26231E",
        1: "#A63232",
        2: "#2B6E44",
        3: "#8C6210",
        4: "#26548C",
        5: "#7A3B8C",
        6: "#1E6E75",
        7: "#5E564B",
    },
    ansi_bright={
        0: "#5C5449",
        1: "#C43B3B",
        2: "#358754",
        3: "#A87714",
        4: "#326BB0",
        5: "#9449A8",
        6: "#268891",
        7: "#26231E",
    },
)

THEMES: dict[str, Theme] = {
    "Dark Slate": DARK_SLATE,
    "Midnight Charcoal": MIDNIGHT_CHARCOAL,
    "Classic Default": CLASSIC_DEFAULT,
    "Forest Moss": FOREST_MOSS,
    "Solar Dusk": SOLAR_DUSK,
    "Parchment Light": PARCHMENT_LIGHT,
}

