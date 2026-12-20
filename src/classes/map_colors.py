from __future__ import annotations

# ~11-15% opacity (#AARRGGBB — Qt puts Alpha FIRST!) tuned for dark slate backgrounds
EXACT_TERRAIN_COLORS: dict[str, str] = {
    # Mirkwood (translucent dark lavender)
    "mirkwood": "#2c6b21a8",
    "the mirkwood": "#2c6b21a8",    
    # Plains / Grasslands (fresh light green)
    "the plains": "#204ade80",
    "some grassy plains": "#204ade80",
    "vast rolling grasslands": "#1e86efac",
    "some sandy plains": "#1ea3e635",
    "tall grassy reeds": "#202dd4bf",
    # Forests / Woods (rich darker green)
    "the western forest": "#2c15803d",
    "the eastern forest": "#2c15803d",
    "the petrified forest": "#2464748b",
    # Marshes / Swamps (muted deep teal)
    "the outer edges of the akhbar qata marshes": "#220d9488",
    "the western swamp": "#28115e59",
    # Water / Coast (river & sea blue)
    "the banks of a river": "#2038bdf8",
    "the banks of the crimson river": "#2038bdf8",
    "the banks of the haja-ajriqa": "#2038bdf8",
    "the shores of the belegaer sea": "#240284c7",
    "the shores of the inner seas": "#240284c7",
    # Roads / Trails (warm packed-earth tan)
    "a large road": "#20d6b88d",
    "a wide road": "#20d6b88d",
    "the eastern road": "#20d6b88d",
    "the valley road": "#20d6b88d",
    "the sea road": "#20d6b88d",
    "the corsair highway": "#20d6b88d",
    "the harad road": "#20d6b88d",
    "a dirt road": "#20d6b88d",
    # Mountains / Cliffs / Desert / Underground
    "the slopes of the grey mountains": "#2094a3b8",
    "at the top of some cliffs": "#2278716c",
    "the bottom of some cliffs": "#2278716c",
    "the desert cliffs": "#2278716c",
    "the harad desert": "#20f59e0b",
    "the wasteland": "#20b45309",
    "the dry lake": "#1ce2e8f0",
    "a dark passage": "#20a855f7",
    "a stinking slave pen": "#20f43f5e",
    "on a boardwalk": "#20b45309",
}

KEYWORD_TERRAIN_COLORS: tuple[tuple[str, str], ...] = (
    ("mirkwood", "#2c6b21a8"),
    ("grassland", "#1e86efac"),    
    ("grassland", "#1e86efac"),
    ("sandy plain", "#1ea3e635"),
    ("plain", "#204ade80"),
    ("reed", "#202dd4bf"),
    ("forest", "#2c15803d"),
    ("woods", "#2c15803d"),
    ("marsh", "#220d9488"),
    ("swamp", "#28115e59"),
    ("river", "#2038bdf8"),
    ("shore", "#240284c7"),
    ("beach", "#240284c7"),
    ("road", "#20d6b88d"),
    ("highway", "#20d6b88d"),
    ("mountain", "#2094a3b8"),
    ("cliff", "#2278716c"),
    ("desert", "#20f59e0b"),
    ("wasteland", "#20b45309"),
    ("passage", "#20a855f7"),
)


def lookup_terrain_color(room_name: str) -> str:
    """Return a translucent #AARRGGBB fill color for a room name, or '' if unmatched."""
    key = room_name.strip().lower()
    if not key:
        return ""
    exact = EXACT_TERRAIN_COLORS.get(key)
    if exact is not None:
        return exact
    for kw, color_hex in KEYWORD_TERRAIN_COLORS:
        if kw in key:
            return color_hex
    return ""
