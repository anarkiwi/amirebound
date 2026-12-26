"""Update the user partition of a card without touching system and state."""

import argparse
import gzip
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, contextmanager
from multiprocessing import get_context
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.DosType import DOS3, DOS7
from amitools.fs.FSString import FSString
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.rdb.RDisk import RDisk
from tqdm import tqdm

from disk import (
    BLOCK,
    CONTENTS,
    DRAWER_ICON,
    create_volume,
    digest,
    expected,
    pack_titles,
)
from icons import full_screen
from recover import recover, walk

LAYOUT = {"system": DOS3, "state": DOS7, "user": DOS7}
CHUNK = 1024
SHOWN = 20


@contextmanager
def open_disk(path, stream=None):
    """Open the partition table of a card or image."""
    raw = RawBlockDevice(str(path), read_only=stream is None, fobj=stream)
    raw.open()
    try:
        disk = RDisk(raw)
        if not disk.open():
            raise ValueError(f"no Amiga partition table on {path}")
        yield disk
    finally:
        if stream is None:
            raw.close()


def device(disk, name):
    """Open the block device of a partition."""
    result = disk.parts[list(LAYOUT).index(name)].create_blkdev()
    result.open()
    return result


def open_volume(disk, name):
    volume = ADFSVolume(device(disk, name))
    volume.open()
    return volume


def drawer_icon(disk):
    """Return the icon which the build gives to drawers without one."""
    icon = open_volume(disk, "system").get_path_name(DRAWER_ICON)
    return icon and full_screen(icon.get_file_data())


def check_layout(disk):
    """Accept only a card with the partitions of this project.

    Return whether the user partition is complete.
    """
    layout = {
        part.get_drive_name().get_unicode(): part.part_blk.dos_env.dos_type
        for part in disk.parts
    }
    if layout != LAYOUT or list(layout) != list(LAYOUT):
        raise ValueError(f"expected partitions {list(LAYOUT)}, found {list(layout)}")
    for name in ("system", "state"):
        found = open_volume(disk, name).name.get_unicode()
        if found != name:
            raise ValueError(f"expected volume {name}, found {found}")
    user = device(disk, "user")
    if user.block_bytes != BLOCK:
        raise ValueError(f"expected blocks of {BLOCK} bytes in user")
    return any(user.read_block(0))


def _digests(task):
    """Read one folder, or the files of the root if its name is empty."""
    path, folder = task
    with open_disk(path) as disk:
        volume = open_volume(disk, "user")
        if folder:
            node, parent = volume.get_path_name(FSString(folder)), Path(folder)
            entries = walk(node, parent)
        else:
            entries = (
                (node, Path(node.name.get_unicode_name()))
                for node in volume.get_root_dir().get_entries()
            )
        return {
            str(path): digest(str(path), bytes(node.get_file_data()))
            for node, path in entries
            if node.is_file()
        }


def _folders(path):
    """Split the volume into folders of the second level, and loose files."""
    folders, loose = [""], {}
    with open_disk(path) as disk:
        for top in open_volume(disk, "user").get_root_dir().get_entries():
            for node in top.get_entries() if top.is_dir() else ():
                name = "/".join(n.name.get_unicode_name() for n in (top, node))
                if node.is_dir():
                    folders.append(name)
                else:
                    loose[name] = digest(name, bytes(node.get_file_data()))
    return folders, loose


def _record(path):
    """Read the digests of the files which were placed on the card."""
    with open_disk(path) as disk:
        data = open_volume(disk, "user").read_file(FSString(CONTENTS))
    lines = gzip.decompress(data).decode("utf-8").splitlines()
    return {name: value for value, name in (line.split("  ", 1) for line in lines)}


def read_card(path):
    """Return what is on user, and what was placed there if it is on record."""
    folders, present = _folders(path)
    workers = min(os.cpu_count(), len(folders))
    with ProcessPoolExecutor(workers, get_context("forkserver")) as pool:
        results = pool.map(_digests, [(path, folder) for folder in folders])
        for found in tqdm(results, total=len(folders), desc="Reading card", unit="dir"):
            present |= found
    return present, _record(path) if present.pop(CONTENTS, None) else None


def compare(present, wanted, placed=None):
    """Return the files to add, change and remove, and those which are not ours.

    Amiga names ignore case. Without a record of what was placed, every file
    which differs from the new collection may be the user's own.
    """
    new = {name.lower(): value for name, value in wanted.items()}
    ours = {name.lower(): value for name, value in (placed or {}).items()}
    old = {name.lower(): value for name, value in present.items()}
    changed = [
        n for n in present if new.get(n.lower(), old[n.lower()]) != old[n.lower()]
    ]
    removed = [n for n in present if n.lower() not in new]
    added = [n for n in wanted if n.lower() not in old]
    foreign = [n for n in (*changed, *removed) if ours.get(n.lower()) != old[n.lower()]]
    return added, changed, removed, foreign


def runs(volume):
    """List the ranges of blocks in use, with the boot block last."""
    bitmap = volume.bitmap
    longs = np.frombuffer(bitmap.bitmap_data, ">u4").astype("<u4")
    free = np.unpackbits(longs.view(np.uint8), bitorder="little")
    used = free[: bitmap.bitmap_bits] == 0
    edges = np.flatnonzero(np.diff(np.r_[False, used, False].astype(np.int8)))
    reserved = volume.blkdev.reserved
    for start, end in edges.reshape(-1, 2) + reserved:
        for at in range(start, end, CHUNK):
            yield int(at), int(min(at + CHUNK, end))
    for block in reversed(range(reserved)):
        yield block, block + 1


def build(card, data, work):
    """Make the new user partition at its place in a sparse copy of the card."""
    with open_disk(card) as disk:
        first = disk.parts[0].get_cyl_range()[0] * disk.get_cylinder_bytes()
        size = disk.rawblk.img_file.size
        icon = drawer_icon(disk)
    shadow = NamedTemporaryFile(dir=work)  # pylint: disable=consider-using-with
    with open(card, "rb") as stream:
        shadow.write(stream.read(first))
    shadow.truncate(size)
    with open_disk(shadow.name, shadow) as disk:
        user = create_volume(device(disk, "user"), "user", DOS7)
        pack_titles(user, data, Path(shadow.name), icon)
        user.close()
        disk.rawblk.flush()
        start = user.blkdev.blk_off * disk.block_bytes
        blocks = list(runs(user))
    return shadow, [(start + a * BLOCK, start + b * BLOCK) for a, b in blocks]


def _progress(ranges, label):
    total = sum(end - start for start, end in ranges)
    return tqdm(total=total, desc=label, unit="B", unit_scale=True)


def write(shadow, target, ranges):
    """Copy the ranges to the card and compare them with what it returns.

    The boot block goes first as zeros and last with its contents, so that an
    interrupted card shows no user volume instead of a damaged one.
    """
    source = shadow.fileno()
    boot = ranges[-1][0]
    os.pwrite(target, bytes(BLOCK), boot)
    os.fsync(target)
    with _progress(ranges, "Writing") as progress:
        for start, end in ranges[:-1]:
            os.pwrite(target, os.pread(source, end - start, start), start)
            progress.update(end - start)
        os.fsync(target)
        os.pwrite(target, os.pread(source, BLOCK, boot), boot)
        os.fsync(target)
        progress.update(BLOCK)
    os.posix_fadvise(target, 0, 0, os.POSIX_FADV_DONTNEED)
    with _progress(ranges, "Verifying") as progress:
        for start, end in ranges:
            if os.pread(target, end - start, start) != os.pread(
                source, end - start, start
            ):
                os.pwrite(target, bytes(BLOCK), boot)
                os.fsync(target)
                raise OSError(f"the card returned other data at byte {start}")
            progress.update(end - start)


def save_files(card, names, output):
    """Copy files of the user partition to a folder."""
    with open_disk(card) as disk:
        volume = open_volume(disk, "user")
        for name in tqdm(names, desc="Saving files", unit="file"):
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(volume.read_file(FSString(name)))


def _show(label, names):
    print(f"{label}: {len(names)}")
    drawers = Counter("/".join(name.split("/")[:3]) for name in names)
    for name in sorted(drawers)[:SHOWN]:
        print(f"  {name}")
    if len(drawers) > SHOWN:
        print(f"  and {len(drawers) - SHOWN} more")


def review(card, data):
    """Show what an update would change.

    Return whether there is anything to do, and the files which are not ours.
    """
    with open_disk(card) as disk:
        complete = check_layout(disk)
        icon = drawer_icon(disk)
    if not complete:
        print("The last update of user did not finish. It will be written again.")
    present, placed = read_card(card) if complete else ({}, None)
    changes = compare(present, expected(data, icon), placed)
    labels = ("Add", "Change", "Remove", "Not placed by this tool, or edited")
    for label, names in zip(labels, changes, strict=True):
        _show(label, names)
    return not complete or any(changes[:3]), changes[3]


def update(card, data, backup, foreign):
    """Back up what must not be lost, then replace the user partition."""
    backup.mkdir(parents=True)
    recover(card, backup / "state", "state")
    if foreign:
        save_files(card, foreign, backup / "user")
    shadow, ranges = build(card, data, backup)
    flags = os.O_RDWR | (os.O_EXCL if card.is_block_device() else 0)
    with closing(shadow):
        target = os.open(card, flags)
        try:
            write(shadow, target, ranges)
        finally:
            os.close(target)


def sync(card, data, backup, *, apply=False, discard=False):
    """Show what would change, and with apply also change it."""
    pending, foreign = review(card, data)
    if not pending:
        print("The card is up to date.")
    elif foreign and not discard:
        raise ValueError(
            "user has files of its own. Move them to state, or discard them. "
            "Copies of discarded files are kept in the backup."
        )
    elif not apply:
        print("Nothing was written.")
    else:
        update(card, data, backup, foreign)
        print(f"The card is up to date. The backup is in {backup.name}.")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("card", type=Path, help="card device or image")
    parser.add_argument("data", type=Path, help="the whole new collection")
    parser.add_argument("backup", type=Path, help="new folder for the backup")
    parser.add_argument("--write", action="store_true", help="change the card")
    parser.add_argument(
        "--discard", action="store_true", help="remove files which are not ours"
    )
    opts = parser.parse_args(args)
    try:
        sync(opts.card, opts.data, opts.backup, apply=opts.write, discard=opts.discard)
    except ValueError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
