"""Recover an Amiga data partition into a private staging tree and JSONL index."""

import argparse
import hashlib
import json
import struct
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.MetaInfoFSUAE import MetaInfoFSUAE
from amitools.fs.blkdev.BlkDevFactory import BlkDevFactory
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.rdb.RDisk import RDisk
from tqdm import tqdm


@contextmanager
def open_disk(path, read_only=True):
    """Open the partition table of a disk or image."""
    raw = RawBlockDevice(str(path), read_only=read_only)
    raw.open()
    try:
        disk = RDisk(raw)
        if not disk.open():
            raise ValueError(f"No Amiga partition table: {path}")
        yield disk
    finally:
        raw.close()


def _string(header, start):
    end = header.find(b"\0", start)
    return header[start:end].decode("latin1") if 0 < start < end else None


def _kickstarts(header):
    """Decode the CRC and relative pointer table defined by WHDLoad 16.1."""
    position = struct.unpack_from(">H", header, 42)[0]
    while 0 < position <= len(header) - 4:
        crc, start = struct.unpack_from(">HH", header, position)
        if not crc:
            break
        if name := _string(header, start):
            yield {"name": name, "crc16": crc}
        position += 4


def slave_header(data):
    """Decode the versioned fields of WHDLoad's Include/whdload.i."""
    offset = data.find(b"\x70\xff\x4e\x75WHDLOADS")
    if offset < 0:
        return None
    header = data[offset:]
    if len(header) < 32:
        return None
    version, flags, chip = struct.unpack_from(">HHI", header, 12)
    result = {
        "version": version,
        "flags": flags,
        "chip": chip,
        "aga": bool(flags & 32),
        "cpu020": bool(flags & 16),
    }
    if version >= 8 and len(header) >= 36:
        result["expansion"] = struct.unpack_from(">i", header, 32)[0]
    for key, minimum, pos in (
        ("title", 10, 36),
        ("copyright", 10, 38),
        ("info", 10, 40),
        ("kickstart", 16, 42),
    ):
        if version >= minimum and len(header) >= pos + 2:
            start = struct.unpack_from(">H", header, pos)[0]
            if key == "kickstart" and header[48:50] == b"\xff\xff":
                result["kickstart_options"] = list(_kickstarts(header))
            elif value := _string(header, start):
                result[key] = value
    return result


def walk(directory, parent=Path()):
    for node in directory.get_entries_sorted_by_name():
        name = node.name.get_unicode_name()
        if name in ("", ".", "..") or "/" in name or name.lower().endswith(".uaem"):
            raise ValueError(f"Unsafe or reserved name: {name!r}")
        path = parent / name
        yield node, path
        if node.is_dir():
            yield from walk(node, path)
        node.flush()
    directory.check_entries()


def _extract(volume, root, index):
    metadata = MetaInfoFSUAE()
    for node, path in tqdm(
        walk(volume.get_root_dir()), desc="Recovering", unit="entry"
    ):
        target = root / path
        if node.is_dir():
            target.mkdir()
        elif node.is_file():
            data = node.get_file_data()
            with target.open("xb") as stream:
                stream.write(data)
            record = {
                "path": str(path),
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            if path.suffix.lower() == ".slave":
                record["slave"] = slave_header(data)
            print(json.dumps(record), file=index)
        else:
            raise ValueError(f"Unsupported entry: {path}")
        metadata.save_meta(str(target) + ".uaem", node.get_meta_info())


def recover(image, output, partition="user"):
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "data"
        root.mkdir()
        with closing(
            BlkDevFactory().open(
                str(image), read_only=True, options={"part": partition}
            )
        ) as device:
            volume = ADFSVolume(device)
            volume.open()
            with (root.parent / "inventory.jsonl").open("x", encoding="utf-8") as index:
                _extract(volume, root, index)
        Path(tmp).rename(output)


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--partition", default="user")
    args = parser.parse_args(args)
    recover(args.image, args.output, args.partition)


if __name__ == "__main__":
    main()
