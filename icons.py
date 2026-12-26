"""Arrange Workbench icons."""

import struct

MAGIC = b"\xe3\x10"
FACE = b"ICONFACE"
SIZE, POSITION, WINDOW = (
    struct.Struct(">2H"),
    struct.Struct(">2l"),
    struct.Struct(">4h"),
)
SIZE_AT, TYPE_AT, POSITION_AT, WINDOW_AT = 12, 48, 58, 78
DISK, DRAWER = 1, 2
# A window fills a PAL high resolution screen below its title bar.
SCREEN = (0, 11, 640, 245)
WIDTH = 600
LETTER = 8
GAP = 12
LABEL = 20
# The system icon for a script run by IconX.
SCRIPT_ICON = "System/Help.info"


def is_icon(data):
    """Recognise a whole icon of the classic format."""
    return data.startswith(MAGIC) and len(data) >= WINDOW_AT


def move(icon, position):
    """Set where an icon is in its window."""
    result = bytearray(icon)
    if is_icon(icon):
        POSITION.pack_into(result, POSITION_AT, *position)
    return bytes(result)


def _size(icon):
    """Colour icons keep their real size in an appended chunk."""
    face = icon.find(FACE, WINDOW_AT) + len(FACE) + 4
    if face > WINDOW_AT and len(icon) >= face + 2:
        return icon[face] + 1, icon[face + 1] + 1
    return SIZE.unpack_from(icon, SIZE_AT)


def _columns(widths):
    """Fit as many columns as possible, each as wide as its widest cell."""
    for count in range(min(len(widths), WIDTH // GAP), 1, -1):
        columns = [max(widths[i::count]) for i in range(count)]
        if sum(columns) <= WIDTH:
            return columns
    return [max(widths)]


def arrange(icons):
    """Place the icons of one drawer in rows, sorted by name."""
    names = sorted((n for n, data in icons.items() if is_icon(data)), key=str.lower)
    placed = dict(icons)
    if not names:
        return placed
    sizes = [_size(icons[name]) for name in names]
    labels = [LETTER * len(name[: -len(".info")]) for name in names]
    columns = _columns([max(w, t) + GAP for (w, _), t in zip(sizes, labels)])
    top = 0
    for row in range(0, len(names), len(columns)):
        height = max(h for _, h in sizes[row : row + len(columns)])
        left = 0
        for name, (w, h), column in zip(names[row:], sizes[row:], columns):
            position = (left + (column - w) // 2, top + height - h)
            placed[name] = move(icons[name], position)
            left += column
        top += height + LABEL
    return placed


def full_screen(icon):
    """Open the window of a drawer or disk over the whole screen."""
    result = bytearray(icon)
    whole = is_icon(icon) and len(icon) >= WINDOW_AT + WINDOW.size
    if whole and icon[TYPE_AT] in (DISK, DRAWER):
        WINDOW.pack_into(result, WINDOW_AT, *SCREEN)
    return bytes(result)


def arrange_drawer(folder):
    """Arrange the icon files of a folder. Disk.info is the icon of its volume."""
    icons = {path.name: path.read_bytes() for path in folder.glob("*.info")}
    volume = icons.pop("Disk.info", None)
    placed = arrange(icons)
    if volume:
        placed["Disk.info"] = full_screen(volume)
    for name, content in placed.items():
        (folder / name).write_bytes(content)
