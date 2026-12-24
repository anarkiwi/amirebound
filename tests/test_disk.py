"""Read back newly formatted Amiga partitions."""

import pytest
from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.DosType import DOS3, DOS7
from amitools.fs.FSError import FSError
from amitools.fs.FSString import FSString
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.rdb.RDisk import RDisk

from disk import create_disk


@pytest.mark.parametrize("with_data", [False, True])
def test_disk(tmp_path, with_data):
    """The first partition holds the boot tree and the second may contain a collection."""
    source = tmp_path / "System"
    scripts = source / "S"
    scripts.mkdir(parents=True)
    (scripts / "Startup-Sequence").write_bytes(b"LoadWB\n")
    (scripts / "Startup-Sequence.uaem").write_text(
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
    create_disk(source, output, 512, data=data)
    assert output.stat().st_size == 512 * 1024**2
    raw = RawBlockDevice(str(output), read_only=True)
    raw.open()
    try:
        disk = RDisk(raw)
        assert disk.open()
        assert [p.get_cyl_range() for p in disk.parts] == [(1, 304), (305, 511)]
        assert [p.get_flags() for p in disk.parts] == [1, 0]
        for i, name in enumerate(("flash", "flash2")):
            device = disk.get_partition(i).create_blkdev()
            device.open()
            volume = ADFSVolume(device)
            volume.open()
            assert volume.name.get_unicode() == name
            assert volume.boot.dos_type == (DOS7 if i and data else DOS3)
            assert device.block_bytes == 4096
            if i and data:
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


def test_rejections(tmp_path):
    """Invalid source, undersized image or existing output must fail safely."""
    source = tmp_path / "system"
    output = tmp_path / "disk.img"
    with pytest.raises(NotADirectoryError):
        create_disk(source, output, 512)
    source.mkdir()
    with pytest.raises(ValueError):
        create_disk(source, output, 305)
    with pytest.raises(ValueError):
        create_disk(source, source / "disk.img", 512)
    (source / "link").symlink_to(source)
    with pytest.raises(ValueError):
        create_disk(source, output, 512)
    output.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        create_disk(source, output, 512)
    assert output.read_bytes() == b"original"


def test_case_collision(tmp_path):
    """A host case collision cannot leave a partial output."""
    source = tmp_path / "system"
    source.mkdir()
    (source / "File").touch()
    (source / "file").touch()
    with pytest.raises(FSError):
        create_disk(source, tmp_path / "disk.img", 512)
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
    create_disk(source, image, 512, overlay)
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
