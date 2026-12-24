"""Build a sparse Amiga RDB image from a prepared system directory."""

from pathlib import Path
from tempfile import NamedTemporaryFile

from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.DosType import DOS3, DOS7
from amitools.fs.FSString import FSString
from amitools.fs.Imager import Imager
from amitools.fs.blkdev.DiskGeometry import DiskGeometry
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.block.rdb.PartitionBlock import PartitionBlock
from amitools.fs.rdb.RDisk import RDisk
from tqdm import tqdm

SYSTEM_MIB = 304


def _format(disk, name, cylinders, flags=0, dos_type=DOS3):
    partition = disk.add_partition(
        FSString(name), cylinders, flags=flags, dos_type=dos_type, fs_block_size=4096
    )
    device = partition.create_blkdev()
    device.open()
    volume = ADFSVolume(device)
    volume.create(FSString(name), dos_type=dos_type)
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


class _Packer(Imager):
    def __init__(self, progress):
        super().__init__()
        self.progress = progress

    def pack_entry(self, in_path, parent_node):
        super().pack_entry(in_path, parent_node)
        self.progress.update()


def _pack(volume, source, output):
    if not source.is_dir() or source.is_symlink():
        raise NotADirectoryError(source)
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError("Output must be outside the staging directory")
    count = 0
    for entry in source.rglob("*"):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise ValueError(f"Unexpected staging entry: {entry}")
        count += 1
    with tqdm(total=count, desc=f"Packing {volume.name}", unit="entry") as progress:
        imager = _Packer(progress)
        imager.pack_begin(str(source))
        for entry in sorted(source.iterdir()):
            imager.pack_entry(str(entry), volume.get_root_dir())


def create_disk(
    source: Path,
    output: Path,
    size_mib: int,
    overlay: Path | None = None,
    data: Path | None = None,
) -> None:
    """Create flash and flash2. Honor .uaem sidecars and sibling .xdfmeta."""
    if size_mib < SYSTEM_MIB + 2:
        raise ValueError("Allow one MiB each for the RDB and data partition")
    if output.exists():
        raise FileExistsError(output)
    geometry = DiskGeometry(cyls=size_mib, heads=64, secs=32)
    with NamedTemporaryFile(dir=output.parent) as image:
        raw = RawBlockDevice(image.name, fobj=image)
        raw.create(geometry.get_num_blocks())
        disk = RDisk(raw)
        disk.create(geometry)
        system = _format(disk, "flash", (1, SYSTEM_MIB), PartitionBlock.FLAG_BOOTABLE)
        _pack(system, source, output)
        if overlay is not None:
            _apply_overlay(system, overlay)
        system.close()
        second = _format(
            disk,
            "flash2",
            (SYSTEM_MIB + 1, size_mib - 1),
            dos_type=DOS7 if data is not None else DOS3,
        )
        if data is not None:
            _pack(second, data, output)
        second.close()
        raw.flush()
        output.hardlink_to(image.name)
