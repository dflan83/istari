MAP_EXTENSION = ".dbi"
MAP_FILE_FILTER = "Istari Map (*.dbi);;All Files (*)"

CANONICAL_DIRS: dict[str, str] = {
    "n": "n",
    "north": "n",
    "ne": "ne",
    "northeast": "ne",
    "e": "e",
    "east": "e",
    "se": "se",
    "southeast": "se",
    "s": "s",
    "south": "s",
    "sw": "sw",
    "southwest": "sw",
    "w": "w",
    "west": "w",
    "nw": "nw",
    "northwest": "nw",
    "u": "u",
    "up": "u",
    "d": "d",
    "down": "d",
}

REVERSE_DIRS: dict[str, str] = {
    "n": "s",
    "ne": "sw",
    "e": "w",
    "se": "nw",
    "s": "n",
    "sw": "ne",
    "w": "e",
    "nw": "se",
    "u": "d",
    "d": "u",
}

STEP_DELTAS: dict[str, tuple[int, int, int]] = {
    "n": (0, 1, 0),
    "ne": (1, 1, 0),
    "e": (1, 0, 0),
    "se": (1, -1, 0),
    "s": (0, -1, 0),
    "sw": (-1, -1, 0),
    "w": (-1, 0, 0),
    "nw": (-1, 1, 0),
    "u": (0, 0, 1),
    "d": (0, 0, -1),
}

DIR_OFFSETS: dict[str, tuple[int, int]] = {
    "n": (0, -1),
    "ne": (1, -1),
    "e": (1, 0),
    "se": (1, 1),
    "s": (0, 1),
    "sw": (-1, 1),
    "w": (-1, 0),
    "nw": (-1, -1),
}

MOVE_FAIL_PHRASES: tuple[str, ...] = (
    "you cannot go",
    "you can't go",
    "alas, you cannot go",
    "the door is closed",
    "is closed.",
    "you are too exhausted",
    "you are resting",
    "you are sitting",
    "you are sleeping",
)
