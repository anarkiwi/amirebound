"""Merge synthetic backups and select titles for different machines."""

import io
import json
import struct
import subprocess
import tarfile
import zipfile
from unittest.mock import patch

import pytest
import zstandard
from amitools.fs import DosType
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.rdb.RDisk import RDisk

import library
from disk import create_disk

PLATFORM = {"aga": False, "chip_kib": 1024, "fast_kib": 4096}


def slave(chip=512, fast=0, aga=False, info="", kickstart=""):
    """Build a loader with the header fields which decide compatibility."""
    start = 50
    text = info.encode("latin1") + b"\0" + kickstart.encode("latin1") + b"\0"
    return (
        b"\x70\xff\x4e\x75WHDLOADS"
        + struct.pack(">HHI12x", 16, 32 if aga else 0, chip << 10)
        + struct.pack(">i", fast << 10)
        + struct.pack(">HHH", 0, 0, start if info else 0)
        + struct.pack(">HIH", start + len(info) + 1 if kickstart else 0, 0, 0)
        + text
    )


def fill(root, files):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def run(*args):
    library.main(list(map(str, args)))


GAME = {
    "Games/Elf/Elf.slave": slave(),
    "Games/Elf/data/disk.1": b"disk",
    "Games/Elf/data/disk.1.uaem": b"----rwed 2020-01-01 00:00:00.00 \n",
    "Games/Elf.info": b"icon",
}


def test_formats(tmp_path):
    """The same title from every format is stored once with all its origins."""
    tree = fill(tmp_path / "tree", {**GAME, "Games/notes": b"unrelated"})
    (tree / "Games/Elf/saves").mkdir()
    bundle = tmp_path / "all.zip"
    with zipfile.ZipFile(bundle, "w") as package:
        for name, data in GAME.items():
            package.writestr("Set_v1/" + name.upper(), data)
    plain, packed = tmp_path / "all.tar.gz", tmp_path / "all.tar.zst"
    with tarfile.open(plain, "w:gz") as archive:
        archive.add(tree, "backup/data")
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        archive.add(tree, "backup/data")
    packed.write_bytes(zstandard.compress(stream.getvalue()))
    collection = tmp_path / "collection"
    run("import", collection, tree, bundle, plain, packed)
    run("import", collection, tree)
    (title,) = library.load_catalog(collection).values()
    assert title["sources"] == [
        ["tree", "Games/Elf"],
        ["all.zip", "Set_v1/GAMES/ELF"],
        ["all.tar.gz", "backup/data/Games/Elf"],
        ["all.tar.zst", "backup/data/Games/Elf"],
    ]
    (stored,) = (collection / "titles").iterdir()
    with zipfile.ZipFile(stored) as package:
        assert package.namelist() == [
            "Elf.info",
            "Elf/Elf.slave",
            "Elf/data/disk.1",
            "Elf/data/disk.1.uaem",
            "Elf/saves/",
        ]


def test_lha(tmp_path):
    package = tmp_path / "Elf.lha"
    package.touch()
    with patch("library.lhafile.Lhafile") as reader:
        reader.return_value.namelist.return_value = list(GAME)
        reader.return_value.read.side_effect = GAME.get
        run("import", tmp_path / "collection", package)
    assert len(library.load_catalog(tmp_path / "collection")) == 1


def test_find_titles():
    """Nested slaves stay in the outer drawer, and unsafe names are rejected."""
    names = ["A/A.slave", "A/data/B.Slave", "a.info", "a.info.uaem", "A.txt", "C/x"]
    assert library.find_titles(names) == dict.fromkeys(names[:4], "A")
    for name in ("../A/A.slave", "/A/A.slave"):
        with pytest.raises(ValueError, match="Unsafe"):
            library.find_titles([name])


def test_truncated_slave(tmp_path):
    """Icons name the full slave, which a 30 character limit cuts short."""
    name = "KalasPuffExpressenSe512KB"
    tree = fill(
        tmp_path / "tree",
        {f"{name}/{name}.slav": slave(), f"{name}/{name}.slav.uaem": b"meta"},
    )
    run("import", tmp_path / "collection", tree)
    (stored,) = (tmp_path / "collection/titles").iterdir()
    with zipfile.ZipFile(stored) as package:
        slaves = [f"{name}/{name}.slave", f"{name}/{name}.slave.uaem"]
        assert package.namelist() == slaves
    assert library.complete("Short.slav") == "Short.slav"


@pytest.mark.parametrize(
    "header, reason",
    [
        ({}, None),
        ({"chip": 1024, "fast": 4096}, None),
        ({"fast": -8192}, None),
        ({"kickstart": "kick34005.a500"}, None),
        ({"chip": 2048}, "needs 2048 KiB chip RAM"),
        ({"fast": 8192}, "needs 8192 KiB fast RAM"),
        ({"aga": True}, "needs AGA"),
        ({"kickstart": "40068.a1200"}, "needs Kickstart 40068.a1200"),
    ],
)
def test_obstacles(header, reason):
    parsed = library.slave_header(slave(**header))
    found = library.obstacles(parsed, PLATFORM, {"34005.a500"})
    assert found == ([reason] if reason else [])


def test_unreadable():
    assert library.obstacles({}, PLATFORM) == ["unreadable slave"]


def test_select(tmp_path):
    """Each machine gets the newest copy it can run, exactly as it was backed up."""
    old, new = slave(info="Version 1.9 (2001)"), slave(info="v1.10")
    first = fill(
        tmp_path / "first",
        {
            "Games/Elf/Elf.slave": old,
            "Games/Elf/data/#?*": b"odd name",
            "Games/1869AGA/1869.slave": slave(aga=True),
            "Games/1869AGA/1869ECS.slave": slave(),
            "Demos/Elf/Elf.slave": slave(aga=True),
        },
    )
    newest = slave(aga=True, info="Version 2.0")
    second = fill(tmp_path / "second", {"sskid/E/Elf_v1/ELF/Elf.slave": new})
    third = fill(tmp_path / "third", {"sskid/E/Elf_v2/Elf/Elf.slave": newest})
    collection = tmp_path / "collection"
    run("import", collection, first, second, third)
    roms = fill(tmp_path / "roms", {"kick34005.A500": b"", "kick34005.A500.RTB": b""})

    run("select", collection, "a600-furia", tmp_path / "a600", "--kickstarts", roms)
    assert (tmp_path / "a600/Games/E/ELF/Elf.slave").read_bytes() == new
    assert (tmp_path / "a600/Games/0_9/1869AGA/1869.slave").is_file()
    assert not (tmp_path / "a600/Demos").exists()
    assert (tmp_path / "a600/Saves").is_dir()
    report = json.loads((tmp_path / "a600.json").read_text("utf-8"))
    assert report["skipped"] == [
        {"name": "Elf", "kind": "Demos", "reasons": ["needs AGA"]}
    ]

    run("select", collection, "cd32-tf360", tmp_path / "cd32")
    assert (tmp_path / "cd32/Games/E/Elf/Elf.slave").read_bytes() == newest
    assert (tmp_path / "cd32/Demos/E/Elf/Elf.slave").is_file()
    with pytest.raises(FileExistsError):
        run("select", collection, "cd32-tf360", tmp_path / "cd32")


def test_prefer(tmp_path):
    """Equal versions are settled by the preferred source, newer ones are not."""
    sources = [
        fill(tmp_path / label, {"Elf/Elf.slave": slave(info="v1.0"), "Elf/save": data})
        for label, data in (("one", b"1"), ("two", b"2"))
    ]
    run("import", tmp_path / "collection", *sources)
    catalog = library.load_catalog(tmp_path / "collection")
    for label in ("one", "two"):
        (title,), _ = library.choose(catalog, PLATFORM, prefer=label)
        assert title["sources"] == [[label, "Elf"]]


def _image(tmp_path):
    system = tmp_path / "sys"
    system.mkdir()
    image = tmp_path / "card.img"
    data = fill(tmp_path / "card", GAME)
    create_disk(system, image, 310, data=data)
    return image


def _retag(image, dos_type):
    raw = RawBlockDevice(str(image))
    raw.open()
    disk = RDisk(raw)
    assert disk.open()
    for part in disk.parts:
        part.part_blk.dos_env.dos_type = dos_type
        part.write()
    raw.close()


def test_ffs_image(tmp_path):
    image = _image(tmp_path)
    run("import", tmp_path / "collection", image)
    (title,) = library.load_catalog(tmp_path / "collection").values()
    assert title["sources"] == [["card.img", "flash2/Games/Elf"]]
    _retag(image, DosType.tag_str_to_num("SFS0"))
    with pytest.raises(ValueError, match="SFS0"):
        run("import", tmp_path / "collection", image)
    with image.open("r+b") as disk:
        disk.write(bytes(1 << 16))
    with pytest.raises(ValueError, match="partition table"):
        run("import", tmp_path / "collection", image)


def test_pfs_image(tmp_path):
    """The extractor sees PFS3 tags on a private copy and names are decoded."""
    image = _image(tmp_path)
    _retag(image, DosType.PDS3)
    before = image.read_bytes()

    def extract(command, check):
        assert check
        copy, _, name = command[3].partition("/rdb/")
        raw = RawBlockDevice(copy, read_only=True)
        raw.open()
        disk = RDisk(raw)
        assert disk.open()
        kinds = {p.part_blk.dos_env.dos_type for p in disk.parts}
        raw.close()
        assert kinds == {DosType.PFS3}
        if name == "flash2":
            fill(tmp_path / command[4], {"Games/Why%3f/a.slave": slave()})
        return subprocess.CompletedProcess(command, 0)

    with patch("library.subprocess.run", extract):
        run("import", tmp_path / "collection", image)
    (title,) = library.load_catalog(tmp_path / "collection").values()
    assert title["name"] == "Why?"
    assert image.read_bytes() == before
