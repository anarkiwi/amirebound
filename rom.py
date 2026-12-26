"""Build Kickstart ROMs with newer or moved modules from the licensed disks."""

import argparse
import hashlib
import io
import re
import struct
import tempfile
from pathlib import Path
from typing import NamedTuple

import numpy as np
from amitools.binfmt.BinFmt import BinFmt
from amitools.binfmt.Relocate import Relocate

from amirebound import verify_files
from install import read_disk
from media import prepare_media

BASE = 0xF80000
SIZE = 0x80000
CHECKSUM = SIZE - 24
TAG = re.compile(rb"\x4a\xfc")
FREE = 0xFF


class Recipe(NamedTuple):
    """How to change a ROM, and how its chips hold it."""

    sources: tuple[str, ...]
    release: str
    replace: tuple[str, ...] = ()
    shift: tuple[tuple[str, int], ...] = ()


# The A600 driver reads a drive in a loop which hangs on a Furia EC020 unless it
# is aligned to a longword.
# The CD32 modules are those which its startup script would load before a reset.
RECIPES = {
    "a600": Recipe(
        ("roms/a600/3.2.3/ks-323-600-real.bin",),
        "3.2.3",
        shift=(("devs/a600/scsi.device", 2),),
    ),
    "cd32": Recipe(
        tuple(
            f"roms/cd32/3.2/ks_cd32_from_amigashop/CD 3.2 Bank {bank}.BIN"
            for bank in range(2)
        ),
        "3.2",
        replace=(
            "l/ram-handler",
            "l/shell-seg",
            "l/system-startup",
            "libs/dos.library",
            "libs/gadtools.library",
            "libs/graphics.library",
            "libs/intuition.library",
            "libs/modules/bootmenu",
        ),
    ),
}


def join(chips):
    """Interleave the words of the chips, which are in burner byte order."""
    words = [np.frombuffer(chip, "<u2") for chip in chips]
    return np.stack(words, axis=1).ravel().astype(">u2").tobytes()


def split(image, count):
    """Reverse join."""
    words = np.frombuffer(image, ">u2").reshape(-1, count)
    return [words[:, chip].astype("<u2").tobytes() for chip in range(count)]


def with_checksum(rom):
    """Make the end-around carry sum of all longwords come to all ones."""
    result = bytearray(rom)
    struct.pack_into(">L", result, CHECKSUM, 0)
    total = int(np.frombuffer(result, ">u4").sum(dtype=np.uint64))
    while total >> 32:
        total = (total & 0xFFFFFFFF) + (total >> 32)
    struct.pack_into(">L", result, CHECKSUM, total ^ 0xFFFFFFFF)
    return bytes(result)


def link(data, offset):
    """Relocate a load file so that its segments follow each other in the ROM."""
    image = BinFmt().load_image_fobj(io.BytesIO(data))
    sizes = [-(-segment.get_size() // 4) * 4 for segment in image.get_segments()]
    starts = [BASE + offset + sum(sizes[:i]) for i in range(len(sizes))]
    parts = Relocate(image).relocate(starts)
    return b"".join(bytes(p).ljust(n, b"\0") for p, n in zip(parts, sizes))


def tags(code, offset=0):
    """Find resident modules, which start with a pointer to themselves."""
    for match in TAG.finditer(code):
        pointer = code[match.start() + 2 : match.start() + 6]
        if pointer == struct.pack(">L", BASE + offset + match.start()):
            yield match.start()


def locate(rom, modules):
    """Map each module to its place in the ROM, if it is there byte for byte.

    Such a module has no addresses except those which its load file relocates.
    """
    places = {}
    found = list(tags(rom))
    for name, data in modules.items():
        tag = next(tags(link(data, 0)), None)
        for place in (t - tag for t in found if tag is not None and t >= tag):
            code = link(data, place)
            if rom[place : place + len(code)] == code:
                places[name] = range(place, place + len(code))
    return places


def _gaps(used):
    """List the free ranges of a mask, on longword boundaries."""
    edges = np.flatnonzero(np.diff(np.r_[True, used, True].astype(np.int8)))
    return [[-(-int(a) // 4) * 4, int(b)] for a, b in edges.reshape(-1, 2)]


def _fit(sizes, gaps):
    """Place the largest module first, trying every gap for each one."""
    if not sizes:
        return {}
    (name, size), *rest = sizes
    for i, (start, end) in enumerate(gaps):
        if start + size <= end:
            left = [*gaps[:i], [start + size, end], *gaps[i + 1 :]]
            placed = _fit(rest, left)
            if placed is not None:
                return {name: start, **placed}
    return None


def _free(rom, places, moving):
    """Mark the bytes of the moving modules, and the unused end of the ROM."""
    free = np.zeros(SIZE, bool)
    free[len(rom[:CHECKSUM].rstrip(bytes([FREE]))) : CHECKSUM] = True
    for name in moving:
        free[places[name].start : places[name].stop] = True
    return free


def _place(free, fixed, modules):
    """Find room for the modules, some of which have a fixed place."""
    used = ~free
    sizes = {name: len(link(data, 0)) for name, data in modules.items()}
    for name, at in fixed.items():
        area = slice(at, at + sizes.pop(name))
        if used[area].any():
            raise ValueError(f"no room to shift {name}")
        used[area] = True
    order = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))
    placed = _fit(order, _gaps(used))
    return None if placed is None else fixed | placed


def _write(rom, free, modules):
    """Clear the free bytes and link the modules at their places."""
    result = np.frombuffer(rom, np.uint8).copy()
    result[free] = FREE
    for at, data in modules.items():
        code = np.frombuffer(link(data, at), np.uint8)
        result[at : at + len(code)] = code
    return with_checksum(result.tobytes())


def rebuild(rom, current, new, shift):
    """Replace modules, or shift them in place.

    Other modules from the disk move only if they must, starting with the smallest.
    """
    places = locate(rom, current)
    missing = (new.keys() | shift.keys()) - places.keys()
    if missing:
        raise ValueError(f"not in this ROM: {sorted(missing)}")
    modules = current | new
    fixed = {name: places[name].start + by for name, by in shift.items()}
    moving = {*new, *shift}
    for name, at in fixed.items():
        end = at + len(link(modules[name], at))
        moving |= {n for n, p in places.items() if p.start < end and at < p.stop}
    spare = sorted(places.keys() - moving, key=lambda name: -len(places[name]))
    while True:
        free = _free(rom, places, moving)
        placed = _place(free, fixed, {name: modules[name] for name in moving})
        if placed is not None:
            break
        if not spare:
            raise ValueError("the modules do not fit")
        moving.add(spare.pop())
    return _write(rom, free, {at: modules[name] for name, at in placed.items()}), placed


def build(archive, machine):
    """Return the chip images and the main ROM in emulator byte order."""
    recipe = RECIPES[machine]
    verify_files(archive, recipe.sources)
    image = join([(archive / name).read_bytes() for name in recipe.sources])
    extended, rom = image[:-SIZE], image[-SIZE:]
    if with_checksum(rom) != rom:
        raise ValueError("the ROM has a bad checksum")
    with tempfile.TemporaryDirectory() as tmp:
        prepare_media(archive, Path(tmp), machine)
        disks = {
            version: read_disk(
                Path(tmp) / version / f"Modules{machine.upper()}_{version}.adf"
            )
            for version in ("3.2", "3.2.3")
        }
    current = {
        name: data
        for name, data in disks[recipe.release].items()
        if name.startswith(("devs/", "l/", "libs/")) and data[:4] == b"\0\0\3\xf3"
    }
    new = {name: disks["3.2.3"][name] for name in recipe.replace}
    rom, places = rebuild(rom, current, new, dict(recipe.shift))
    return split(extended + rom, len(recipe.sources)), rom, places


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine", choices=RECIPES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive", type=Path, default=Path("/archive"))
    opts = parser.parse_args(args)
    chips, rom, places = build(opts.archive, opts.machine)
    files = {f"{opts.machine}-emulator.bin": rom}
    for i, chip in enumerate(chips):
        name = f"-bank-{i}" if len(chips) > 1 else ""
        files[f"{opts.machine}-burn{name}.bin"] = chip
    opts.output.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        with (opts.output / name).open("xb") as stream:
            stream.write(data)
        print(hashlib.sha256(data).hexdigest(), name)
    for name, at in sorted(places.items(), key=lambda item: item[1]):
        print(f"{at:05x} {name}")


if __name__ == "__main__":
    main()
