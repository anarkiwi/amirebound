"""Build a sparse Amiga RDB image from a prepared system directory."""

from pathlib import Path
from tempfile import NamedTemporaryFile

from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.DosType import DOS3
from amitools.fs.FSString import FSString
from amitools.fs.Imager import Imager
from amitools.fs.blkdev.DiskGeometry import DiskGeometry
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.block.rdb.PartitionBlock import PartitionBlock
from amitools.fs.rdb.RDisk import RDisk
from tqdm import tqdm

SYSTEM_MIB = 304


def _format(disk, name, cylinders, flags=0):
    partition = disk.add_partition(
        FSString(name), cylinders, flags=flags, dos_type=DOS3, fs_block_size=4096
    )
    device = partition.create_blkdev()
    device.open()
    volume = ADFSVolume(device)
    volume.create(FSString(name), dos_type=DOS3)
    return volume


def _apply_overlay(volume, overlay):
    """Merge into the Amiga filesystem with native case-insensitive lookups."""
    if not overlay.is_dir() or overlay.is_symlink():
        raise NotADirectoryError(overlay)
    for path in sorted(overlay.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unexpected overlay entry: {path}")
        name = FSString(path.relative_to(overlay).as_posix())
        current = volume.get_path_name(name)
        if path.is_dir():
            if current is None:
                volume.create_dir(name)
            elif not current.is_dir():
                raise NotADirectoryError(path)
        else:
            if current is not None:
                if current.is_dir():
                    raise IsADirectoryError(path)
                volume.delete(name)
            volume.write_file(path.read_bytes(), name)


def create_disk(
    source: Path, output: Path, size_mib: int, overlay: Path | None = None
) -> None:
    """Create flash and flash2. Honor .uaem sidecars and sibling .xdfmeta."""
    if size_mib < SYSTEM_MIB + 2:
        raise ValueError("Allow one MiB each for the RDB and data partition")
    if not source.is_dir():
        raise NotADirectoryError(source)
    if output.exists():
        raise FileExistsError(output)
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError("Output must be outside the system directory")
    for entry in source.rglob("*"):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise ValueError(f"Unexpected staging entry: {entry}")

    imager = Imager()
    imager.pack_begin(str(source))
    geometry = DiskGeometry(cyls=size_mib, heads=64, secs=32)
    with NamedTemporaryFile(dir=output.parent) as image:
        raw = RawBlockDevice(image.name, fobj=image)
        raw.create(geometry.get_num_blocks())
        disk = RDisk(raw)
        disk.create(geometry)
        system = _format(disk, "flash", (1, SYSTEM_MIB), PartitionBlock.FLAG_BOOTABLE)
        for entry in tqdm(sorted(source.iterdir()), desc="Packing flash", unit="entry"):
            imager.pack_entry(str(entry), system.get_root_dir())
        if overlay is not None:
            _apply_overlay(system, overlay)
        system.close()
        _format(disk, "flash2", (SYSTEM_MIB + 1, size_mib - 1)).close()
        raw.flush()
        output.hardlink_to(image.name)
