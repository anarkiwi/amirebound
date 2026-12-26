"""Read back newly formatted Amiga partitions."""

from contextlib import contextmanager

import pytest
from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.DosType import DOS3, DOS7
from amitools.fs.FSError import FSError
from amitools.fs.FSString import FSString
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.rdb.RDisk import RDisk

from disk import create_disk, fitted_mib
from icons import unplaced


@contextmanager
def volumes(image):
    """Open the filesystem of every partition."""
    raw = RawBlockDevice(str(image), read_only=True)
    raw.open()
    try:
        disk = RDisk(raw)
        assert disk.open()
        devices = [part.create_blkdev() for part in disk.parts]
        for device in devices:
            device.open()
        opened = [ADFSVolume(device) for device in devices]
        for volume in opened:
            volume.open()
        yield opened
    finally:
        raw.close()


@pytest.mark.parametrize("with_data", [False, True])
def test_disk(tmp_path, with_data):
    """The system boots, saves have their own partition and the last holds titles."""
    source = tmp_path / "System"
    for name in ("S", "Prefs/Env-Archive/Sys"):
        (source / name).mkdir(parents=True)
    (source / "Prefs/Env-Archive/Sys/def_drawer.info").write_bytes(b"icon")
    (source / "S/Startup-Sequence").write_bytes(b"LoadWB\n")
    (source / "S/Startup-Sequence.uaem").write_text(
        "-s--rwed 2023-01-01 00:00:00.00 boot\n", encoding="utf-8"
    )
    output = tmp_path / "disk.img"
    data = tmp_path / "collection" if with_data else None
    title = "Games/Long name exceeding the DOS3 filename limit.slave"
    if data:
        (data / "Games").mkdir(parents=True)
        (data / title).write_bytes(b"slave")
        (data / (title + ".uaem")).write_text(
            "-s--rwed 2023-01-01 00:00:00.00 demo\n", encoding="utf-8"
        )
    create_disk(source, output, 768, data=data)
    assert output.stat().st_size == 768 * 1024**2
    raw = RawBlockDevice(str(output), read_only=True)
    raw.open()
    try:
        disk = RDisk(raw)
        assert disk.open()
        assert [p.get_cyl_range() for p in disk.parts] == [
            (1, 256),
            (257, 512),
            (513, 767),
        ]
        assert [p.get_flags() for p in disk.parts] == [1, 0, 0]
        for i, name in enumerate(("system", "state", "user")):
            device = disk.get_partition(i).create_blkdev()
            device.open()
            volume = ADFSVolume(device)
            volume.open()
            assert volume.name.get_unicode() == name
            assert volume.boot.dos_type == (DOS7 if i else DOS3)
            assert device.block_bytes == 4096
            assert disk.get_partition(i).part_blk.dos_env.max_transfer == 0x1FE00
            if name == "state":
                assert volume.get_path_name(FSString("Saves")).is_dir()
            elif i and data:
                assert volume.read_file(FSString("Games.info")) == b"icon"
                slave = volume.get_path_name(FSString(title))
                assert slave.get_file_data() == b"slave"
                assert slave.get_meta_info().get_protect_str() == "-s--rwed"
                assert not volume.get_path_name(FSString(title + ".uaem"))
            elif i:
                assert not volume.get_root_dir().get_entries()
            else:
                script = volume.get_path_name(FSString("s/startup-sequence"))
                assert script.get_file_data() == b"LoadWB\n"
                assert script.get_meta_info().get_protect_str() == "-s--rwed"
                assert not volume.get_path_name(FSString("S/Startup-Sequence.uaem"))
    finally:
        raw.close()


def test_icons(tmp_path):
    """Drawers and titles are arranged by Workbench, but a title keeps its layout."""
    placed = bytes.fromhex("e310") + bytes(56) + b"position" + b"image"
    free = placed.replace(b"position", bytes.fromhex("80000000") * 2)
    source, data = tmp_path / "system", tmp_path / "data"
    default = source / "Prefs/Env-Archive/Sys/def_drawer.info"
    default.parent.mkdir(parents=True)
    default.write_bytes(placed)
    (data / "Games/A/Title").mkdir(parents=True)
    for name in ("Games/A/Title.info", "Games/A/Title/Play.INFO"):
        (data / name).write_bytes(placed)
    sidecar = data / "Games/A/Title.info.uaem"
    sidecar.write_text("-s--rwed 2023-01-01 00:00:00.00 \n", encoding="utf-8")
    output = tmp_path / "disk.img"
    create_disk(source, output, 0, data=data)
    with volumes(output) as (system, state, user):
        assert system.read_file(FSString(str(default.relative_to(source)))) == placed
        assert state.read_file(FSString("Saves.info")) == free
        for name in ("Games.info", "Games/A.info", "Games/A/Title.info"):
            assert user.read_file(FSString(name)) == free
        assert user.read_file(FSString("Games/A/Title/Play.INFO")) == placed
        title = user.get_path_name(FSString("Games/A/Title.info"))
        assert title.get_meta_info().get_protect_str() == "-s--rwed"
        assert not user.get_path_name(FSString("Games/A/Title.info.uaem"))


@pytest.mark.parametrize("content", [b"", b"text", bytes.fromhex("e310")])
def test_not_an_icon(content):
    """Files which are not whole icons stay as they are."""
    assert unplaced(content) == content


def test_fitted(tmp_path):
    """The smallest disk holds the data, however many blocks its files need."""
    source, data = tmp_path / "system", tmp_path / "data"
    source.mkdir()
    (data / "Games").mkdir(parents=True)
    (data / "Games/large").write_bytes(bytes(40 * 2**20))
    for i in range(600):
        (data / f"Games/{i}").write_bytes(b"small")
        (data / f"Games/{i}.uaem").write_text(
            "----rwed 2023-01-01 00:00:00.00 \n", encoding="utf-8"
        )
    output = tmp_path / "disk.img"
    create_disk(source, output, 0, data=data)
    assert output.stat().st_size == fitted_mib(data) * 2**20
    assert fitted_mib(data) - fitted_mib(None) == 45


def test_rejections(tmp_path):
    """Invalid source, undersized image or existing output must fail safely."""
    source = tmp_path / "system"
    output = tmp_path / "disk.img"
    with pytest.raises(NotADirectoryError):
        create_disk(source, output, 768)
    source.mkdir()
    with pytest.raises(ValueError):
        create_disk(source, output, 513)
    with pytest.raises(ValueError):
        create_disk(source, source / "disk.img", 768)
    (source / "link").symlink_to(source)
    with pytest.raises(ValueError):
        create_disk(source, output, 768)
    output.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        create_disk(source, output, 768)
    assert output.read_bytes() == b"original"


def test_case_collision(tmp_path):
    """A host case collision cannot leave a partial output."""
    source = tmp_path / "system"
    source.mkdir()
    (source / "File").touch()
    (source / "file").touch()
    with pytest.raises(FSError):
        create_disk(source, tmp_path / "disk.img", 768)
    assert list(tmp_path.iterdir()) == [source]


def test_overlay(tmp_path):
    """Replacing an Amiga file ignores case and leaves the staging tree intact."""
    source = tmp_path / "system"
    (source / "LIBS").mkdir(parents=True)
    original = source / "LIBS/MMU.Library"
    original.write_bytes(b"old")
    overlay = tmp_path / "overlay"
    (overlay / "Libs").mkdir(parents=True)
    (overlay / "Libs/mmu.library").write_bytes(b"updated")
    (overlay / "C").mkdir()
    (overlay / "C/FuriaTune").write_bytes(b"utility")
    image = tmp_path / "system.img"
    create_disk(source, image, 768, overlay)
    assert original.read_bytes() == b"old"
    raw = RawBlockDevice(str(image), read_only=True)
    raw.open()
    try:
        disk = RDisk(raw)
        assert disk.open()
        device = disk.get_partition(0).create_blkdev()
        device.open()
        volume = ADFSVolume(device)
        volume.open()
        assert volume.read_file(FSString("libs/mmu.library")) == b"updated"
        assert volume.read_file(FSString("c/furiatune")) == b"utility"
    finally:
        raw.close()
