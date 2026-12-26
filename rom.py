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

from install import MODULES, read_disk
from media import UPDATE, Update, prepare_media, verify_files

BASE = 0xF80000
SIZE = 0x80000
CHECKSUM = SIZE - 24
TAG = re.compile(rb"\x4a\xfc")
FREE = 0xFF


CD32_BANKS = tuple(
    f"roms/cd32/3.2/ks_cd32_from_amigashop/CD 3.2 Bank {bank}.BIN" for bank in range(2)
)


class Recipe(NamedTuple):
    """How to change a ROM, and how many banks its chip has."""

    banks: int
    replace: tuple[str, ...] = ()
    align: tuple[tuple[str, bytes], ...] = ()


# The A600 driver reads a drive in a loop which hangs on a Furia EC020 unless it
# is aligned to a longword.
# The CD32 modules are those which its startup script would load before a reset.
RECIPES = {
    "a600": Recipe(
        1,
        align=(
            (
                "devs/a600/scsi.device",
                bytes.fromhex("32104841321022c1") * 4 + bytes.fromhex("51c8ffde"),
            ),
        ),
    ),
    "cd32": Recipe(2, replace=MODULES),
}


def join(banks):
    """Interleave the words of the banks, which are in burner byte order."""
    words = [np.frombuffer(bank, "<u2") for bank in banks]
    return np.stack(words, axis=1).ravel().astype(">u2").tobytes()


def split(image, count):
    """Reverse join."""
    words = np.frombuffer(image, ">u2").reshape(-1, count)
    return [words[:, bank].astype("<u2").tobytes() for bank in range(count)]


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


def alignment(place, data, loop):
    """Return how far to move a module so that a loop in it starts on a longword."""
    code = link(data, place.start)
    if code.count(loop) != 1:
        raise ValueError("the driver has another read loop")
    return -(place.start + code.index(loop)) % 4


def identify(rom, releases):
    """Find the modules of a ROM, and their places, on the disks of releases."""
    places, modules = {}, {}
    for disk in releases:
        found = locate(rom, disk)
        places |= found
        modules |= {name: disk[name] for name in found}
    return places, modules


def _moves(places, modules, align):
    """Return the new places of badly aligned modules, and what they cover."""
    fixed = {}
    for name, loop in align:
        by = alignment(places[name], modules[name], loop)
        if by:
            fixed[name] = places[name].start + by
    covered = set(fixed)
    for name, at in fixed.items():
        end = at + len(link(modules[name], at))
        covered |= {n for n, p in places.items() if p.start < end and at < p.stop}
    return fixed, covered


def rebuild(rom, releases, new, align=()):
    """Replace modules, and align loops in others by moving them.

    The releases are the module disks which the ROM may come from. Other modules
    move only if they must, starting with the smallest.
    """
    places, modules = identify(rom, releases)
    missing = (new.keys() | {name for name, _ in align}) - places.keys()
    if missing:
        raise ValueError(f"not in this ROM: {sorted(missing)}")
    new = {name: data for name, data in new.items() if data != modules[name]}
    modules |= new
    fixed, covered = _moves(places, modules, align)
    moving = {*new, *covered}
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


def _valid(image):
    kernel = image[-SIZE:]
    return kernel[:2] == b"\x11\x14" and with_checksum(kernel) == kernel


def parse(files, banks):
    """Return the extended and main ROM from chip or emulator images.

    The files hold the whole ROM or its banks, in either byte order. The checksum
    tells which. The extended ROM is empty if the files have only the main one.
    """
    data = b"".join(files)
    swapped = join([data])
    images = [data, swapped]
    if banks > 1 and len(data) == banks * SIZE:
        images += [
            join([d[i : i + SIZE] for i in range(0, len(d), SIZE)])
            for d in (data, swapped)
        ]
    image = next((i for i in images if len(i) % SIZE == 0 and _valid(i)), None)
    if image is None or len(image) > banks * SIZE:
        raise ValueError("not a ROM of this machine, or damaged")
    return image[:-SIZE], image[-SIZE:]


def read_rom(archive, machine, update, source=None):
    """Read a supplied ROM, that of the update, or the one in the archive."""
    banks = RECIPES[machine].banks
    default = update.rom(machine.upper())
    if source is not None:
        paths = sorted(source.iterdir()) if source.is_dir() else [source]
        extended, kernel = parse([path.read_bytes() for path in paths], banks)
    elif default is not None:
        extended, kernel = parse([default], banks)
    else:
        extended, kernel = b"", None
    if len(extended) < (banks - 1) * SIZE:
        verify_files(archive, CD32_BANKS)
        stock = parse([(archive / name).read_bytes() for name in CD32_BANKS], banks)
        extended, kernel = stock[0], kernel or stock[1]
    return extended, kernel


def main_rom(archive, machine, update, source=None):
    """Return the main ROM in emulator byte order."""
    return read_rom(archive, machine, update, source)[1]


def build(archive, machine, update, source=None):
    """Return the banks of the chip, and the main ROM in emulator byte order."""
    recipe = RECIPES[machine]
    extended, rom = read_rom(archive, machine, update, source)
    with tempfile.TemporaryDirectory() as tmp:
        prepare_media(archive, Path(tmp), machine, update)
        releases = [
            {
                name: data
                for name, data in read_disk(
                    Path(tmp) / version / f"Modules{machine.upper()}_{version}.adf"
                ).items()
                if name.startswith(("devs/", "l/", "libs/"))
                and data[:4] == b"\0\0\3\xf3"
            }
            for version in ("3.2", update.version)
        ]
    new = {name: releases[-1][name] for name in recipe.replace}
    rom, places = rebuild(rom, releases, new, recipe.align)
    return split(extended + rom, recipe.banks), rom, places


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("machine", choices=RECIPES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--archive", type=Path, default=Path("/archive"))
    parser.add_argument("--update", type=Path, help="another AmigaOS update")
    parser.add_argument("--rom", type=Path, help="ROM file, or folder of its banks")
    opts = parser.parse_args(args)
    if opts.update is None:
        verify_files(opts.archive, (UPDATE,))
    update = Update(opts.update or opts.archive / UPDATE)
    print("AmigaOS", update.version)
    banks, rom, places = build(opts.archive, opts.machine, update, opts.rom)
    files = {
        f"{opts.machine}-emulator.bin": rom,
        f"{opts.machine}-burn.bin": b"".join(banks),
    }
    opts.output.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        with (opts.output / name).open("xb") as stream:
            stream.write(data)
        print(hashlib.sha256(data).hexdigest(), name)
    for name, at in sorted(places.items(), key=lambda item: item[1]):
        print(f"{at:05x} {name}")


if __name__ == "__main__":
    main()
