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

from icons import arrange, full_screen

SYSTEM_MIB = 256
STATE_MIB = 256
SPARE_MIB = 16
BLOCK = 4096
MAX_TRANSFER = 0x1FE00
DRAWER_ICON = FSString("Prefs/Env-Archive/Sys/def_drawer.info")


def _format(disk, name, cylinders, *, boot=False, buffers=128):
    dos_type = DOS3 if boot else DOS7
    partition = disk.add_partition(
        FSString(name),
        cylinders,
        flags=PartitionBlock.FLAG_BOOTABLE if boot else 0,
        dos_type=dos_type,
        fs_block_size=BLOCK,
        more_dos_env=[("max_transfer", MAX_TRANSFER), ("num_buffer", buffers)],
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
    """Pack a directory, replacing the contents of some files."""

    def __init__(self, progress, contents):
        super().__init__()
        self.progress = progress
        self.contents = contents

    def pack_entry(self, in_path, parent_node):
        name = Path(in_path).name
        path = self.pack_ami_path(parent_node.get_node_path_name().get_unicode(), name)
        if path in self.contents:
            meta = self.pack_meta_info(in_path, path)
            content = self.contents[path]
            parent_node.create_file(FSString(name), content, meta, False).flush()
        else:
            super().pack_entry(in_path, parent_node)
        self.progress.update()


def _pack(volume, source, output, contents=()):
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
        imager = _Packer(progress, contents)
        imager.pack_begin(str(source))
        for entry in sorted(source.iterdir()):
            imager.pack_entry(str(entry), volume.get_root_dir())


def _title_icons(data, drawer):
    """Arrange the icons of titles and of the drawers above them, by path.

    Drawers without an icon get the given one.
    """
    if not data.is_dir():
        raise NotADirectoryError(data)
    result = {}
    parents = [data]
    for level in range(3):
        for parent in parents:
            icons = {
                path.name: path.read_bytes()
                for path in parent.iterdir()
                if path.name.lower().endswith(".info") and path.is_file()
            }
            if drawer and level < 2:
                present = {name.lower() for name in icons}
                names = (f"{path.name}.info" for path in parent.glob("*/"))
                icons |= {n: drawer for n in names if n.lower() not in present}
            for name, icon in arrange(icons).items():
                result[(parent / name).relative_to(data).as_posix()] = icon
        parents = [path for parent in parents for path in parent.glob("*/")]
    return result


def _pack_titles(volume, data, output, drawer):
    icons = _title_icons(data, drawer)
    _pack(volume, data, output, icons)
    for name, icon in icons.items():
        if not (data / name).exists():
            volume.write_file(icon, FSString(name))


def fitted_mib(data):
    """Size a disk whose last partition just holds the data and some spare room."""
    pointers = BLOCK // 4 - 56
    blocks = 0
    for path in data.rglob("*") if data else ():
        if path.suffix in (".uaem", ".xdfmeta"):
            continue
        content = 0 if path.is_dir() else -(-path.stat().st_size // BLOCK)
        blocks += content + max(1, -(-content // pointers))
    bitmaps = -(-blocks // (BLOCK * 8 - 32))
    used = -(-(blocks + bitmaps) * BLOCK // 2**20)
    return 1 + SYSTEM_MIB + STATE_MIB + used + SPARE_MIB


def create_disk(
    source: Path,
    output: Path,
    size_mib: int,
    overlay: Path | None = None,
    data: Path | None = None,
) -> None:
    """Create system, state and user. Honor .uaem sidecars and sibling .xdfmeta.

    A size of zero makes the smallest disk which holds the data.
    """
    size_mib = size_mib or fitted_mib(data)
    last = SYSTEM_MIB + STATE_MIB
    if size_mib < last + 2:
        raise ValueError("Allow one MiB each for the RDB and user partition")
    if output.exists():
        raise FileExistsError(output)
    geometry = DiskGeometry(cyls=size_mib, heads=64, secs=32)
    with NamedTemporaryFile(dir=output.parent) as image:
        raw = RawBlockDevice(image.name, fobj=image)
        raw.create(geometry.get_num_blocks())
        disk = RDisk(raw)
        disk.create(geometry)
        system = _format(disk, "system", (1, SYSTEM_MIB), boot=True)
        _pack(system, source, output)
        if overlay is not None:
            _apply_overlay(system, overlay)
        icon = system.get_path_name(DRAWER_ICON)
        icon = icon and full_screen(icon.get_file_data())
        system.close()
        state = _format(disk, "state", (SYSTEM_MIB + 1, last), buffers=30)
        state.create_dir(FSString("Saves"))
        if icon:
            saves = arrange({"Saves.info": icon})["Saves.info"]
            state.write_file(saves, FSString("Saves.info"))
        state.close()
        user = _format(disk, "user", (last + 1, size_mib - 1))
        if data is not None:
            _pack_titles(user, data, output, icon)
        user.close()
        raw.flush()
        output.hardlink_to(image.name)
