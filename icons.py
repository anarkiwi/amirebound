"""Edit Workbench icons."""

import struct

MAGIC = b"\xe3\x10"
POSITION = slice(58, 66)
# Workbench finds a free place for an icon at this position.
NO_POSITION = struct.pack(">2L", 0x80000000, 0x80000000)


def unplaced(icon):
    """Forget where an icon was saved, so that it cannot cover another."""
    if not icon.startswith(MAGIC) or len(icon) < POSITION.stop:
        return icon
    return icon[: POSITION.start] + NO_POSITION + icon[POSITION.stop :]
