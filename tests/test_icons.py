"""Arrange synthetic icons."""

import struct
from itertools import combinations

import pytest

from icons import DISK, LETTER, SCREEN, WIDTH, arrange, arrange_drawer, full_screen


def make(width, height, colour=None):
    """An icon whose colour image can differ in size from its plain one."""
    icon = struct.pack(">2s10x2H", b"\xe3\x10", width, height).ljust(86, b"\0")
    if colour:
        size = bytes(side - 1 for side in colour)
        icon += b"FORM\0\0\0\x12ICONFACE\0\0\0\x06" + size + bytes(4)
    return icon


def box(name, icon, shape):
    """The left, right, top and bottom of an image with its centred label."""
    x, y = struct.unpack_from(">2l", icon, 58)
    half = max(shape[0], LETTER * len(name)) / 2
    middle = x + shape[0] / 2
    return middle - half, middle + half, y, y + shape[1] + LETTER


def test_no_overlap():
    """Images and labels stay apart, inside the window and in order of name."""
    shapes = {
        f"{'Long title ' * (i % 3)}{i:02}": (20 + 7 * (i % 9), 15 + 5 * (i % 7))
        for i in range(60)
    }
    icons = {f"{name}.info": make(*shape) for name, shape in shapes.items()}
    icons["colour.info"] = make(8, 8, (90, 46))
    shapes["colour"] = (90, 46)
    placed = arrange(icons)
    for name, icon in icons.items():
        assert placed[name][:58] + placed[name][66:] == icon[:58] + icon[66:]
    boxes = {n: box(n, placed[f"{n}.info"], shape) for n, shape in shapes.items()}
    assert min(b[0] for b in boxes.values()) >= 0
    assert max(b[1] for b in boxes.values()) <= WIDTH
    for a, b in combinations(boxes.values(), 2):
        assert a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2]
    order = sorted(boxes, key=lambda name: (boxes[name][3], boxes[name][0]))
    assert order == sorted(shapes, key=str.lower)


@pytest.mark.parametrize("content", [b"", b"text", b"\xe3\x10"])
def test_not_an_icon(content):
    """Files which are not whole icons stay as they are."""
    assert arrange({"a.info": content}) == {"a.info": content}
    assert full_screen(content) == content


def test_folder(tmp_path):
    """The icons of a folder are arranged, but not the icon of its volume."""
    volume = bytearray(make(40, 20))
    volume[48] = DISK
    for name in ("a", "b", "Disk"):
        (tmp_path / f"{name}.info").write_bytes(volume)
    arrange_drawer(tmp_path)
    first, second, disk = (
        (tmp_path / f"{name}.info").read_bytes() for name in ("a", "b", "Disk")
    )
    assert first[58:66] < second[58:66]
    assert disk[:78] == volume[:78]
    assert struct.unpack_from(">4h", disk, 78) == SCREEN
