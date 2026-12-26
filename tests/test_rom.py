"""Rebuild synthetic ROMs from relocatable modules."""

import hashlib
import struct
from unittest.mock import patch

import pytest

import rom


def module(name, size):
    """A load file with a resident tag whose pointers need relocation."""
    code = struct.pack(">HLL", 0x4AFC, 0, size) + name.encode()
    code = code.ljust(size, b"\x11")
    return (
        struct.pack(">8L", 0x3F3, 0, 1, 0, 0, size // 4, 0x3E9, size // 4)
        + code
        + struct.pack(">7L", 0x3EC, 2, 0, 2, 6, 0, 0x3F2)
    )


def make_rom(modules, start=0x100):
    """Lay the modules out one after another, with other code around them."""
    image = bytearray(b"\x22" * start)
    for data in modules.values():
        image += rom.link(data, len(image))
    image += b"\x33" * 8
    return rom.with_checksum(
        image.ljust(rom.CHECKSUM, b"\xff") + bytes(4) + bytes(range(1, 21))
    )


MODULES = {
    f"libs/{name}": module(name, size)
    for name, size in {"a": 400, "b": 64, "c": 800, "d": 200}.items()
}


def test_checksum():
    image = make_rom(MODULES)
    total = sum(struct.unpack(f">{rom.SIZE // 4}L", image))
    assert total % 0xFFFFFFFF == 0
    assert rom.with_checksum(image) == image


@pytest.mark.parametrize("count", [1, 2])
def test_chips(count):
    image = bytes(range(16))
    chips = rom.split(image, count)
    assert rom.join(chips) == image
    assert chips[0][:4] == (bytes((1, 0, 3, 2)) if count == 1 else bytes((1, 0, 5, 4)))


def test_replace():
    """A larger module takes the place of a small one, which moves."""
    image = make_rom(MODULES)
    before = rom.locate(image, MODULES)
    assert before["libs/a"] == range(0x100, 0x100 + 400)
    new = {"libs/a": module("a", 460)}
    limit = len(image[: rom.CHECKSUM].rstrip(b"\xff"))
    full = bytearray(image)
    full[limit + 80 : rom.CHECKSUM] = b"\x44" * (rom.CHECKSUM - limit - 80)
    full[rom.CHECKSUM - 1] = 0x44
    with pytest.raises(ValueError, match="do not fit"):
        rom.rebuild(bytes(full), [MODULES], new)
    result, places = rom.rebuild(image, [MODULES], new)
    assert places["libs/a"] >= limit
    after = rom.locate(result, MODULES | new)
    assert after["libs/a"].start == places["libs/a"]
    for name in ("libs/b", "libs/c", "libs/d"):
        assert after[name] == before[name]
    assert result[0x100 : 0x100 + 400] == b"\xff" * 400


def test_align():
    """A loop moves to a longword, and the module after it makes room."""
    image = make_rom(MODULES)
    before = rom.locate(image, MODULES)
    data = MODULES["libs/c"]
    assert before["libs/c"].start % 4 == 0
    name, loop = "libs/c", b"\x66\x77\x88"
    odd = MODULES | {name: data.replace(b"\x11" * 4, b"\x11" + loop, 1)}
    offset = rom.link(odd[name], 0).index(loop)
    image = make_rom(odd)
    result, places = rom.rebuild(image, [odd], {}, [(name, loop)])
    after = rom.locate(result, odd)
    move = -offset % 4
    assert after[name].start == before[name].start + move
    assert (after[name].start + offset) % 4 == 0
    assert set(places) == ({name, "libs/d"} if move else set())
    assert after["libs/a"] == before["libs/a"]
    again, places = rom.rebuild(result, [odd], {}, [(name, loop)])
    assert (again, places) == (result, {})
    with pytest.raises(ValueError, match="another read loop"):
        rom.rebuild(image, [odd], {}, [(name, b"absent")])


def test_newer_release():
    """A ROM may mix releases, and modules which are current stay in place."""
    newer = {"libs/a": module("a", 440), "libs/b": MODULES["libs/b"]}
    first, _ = rom.rebuild(make_rom(MODULES), [MODULES], newer)
    second, places = rom.rebuild(first, [MODULES, newer], newer)
    assert (second, places) == (first, {})
    newest = {"libs/a": module("a", 480)}
    third, places = rom.rebuild(first, [MODULES, newer, newest], newest)
    assert set(places) == {"libs/a"}
    assert rom.locate(third, newest)


def test_unknown_module():
    with pytest.raises(ValueError, match="not in this ROM.*libs/e"):
        rom.rebuild(make_rom(MODULES), [MODULES], {"libs/e": module("e", 64)})


def test_parse():
    """The checksum tells the byte order and the layout of a ROM."""
    main = make_rom(MODULES, 0x100)
    main = rom.with_checksum(b"\x11\x14" + main[2:])
    extended = b"\x55\x66" * (rom.SIZE // 2)
    banks = rom.split(extended + main, 2)
    for files in (banks, [b"".join(banks)], [extended + main], [extended, main]):
        assert rom.parse(files, 2) == (extended, main)
    for files in ([main], rom.split(main, 1)):
        assert rom.parse(files, 1) == rom.parse(files, 2) == (b"", main)
    for files in (banks[::-1], [main[:-4] + b"evil"], [b""]):
        with pytest.raises(ValueError, match="not a ROM"):
            rom.parse(files, 2)
    with pytest.raises(ValueError, match="not a ROM"):
        rom.parse([extended + main], 1)


@pytest.fixture(name="archive")
def private_archive(tmp_path):
    """An archive with the banks of a CD32 and an update."""
    archive = tmp_path / "archive"
    main = make_rom(MODULES)
    main = rom.with_checksum(b"\x11\x14" + main[2:])
    files = dict(zip(rom.CD32_BANKS, rom.split(b"\x55" * rom.SIZE + main, 2)))
    files[rom.UPDATE] = b"update"
    lines = []
    for name, data in files.items():
        (archive / name).parent.mkdir(parents=True, exist_ok=True)
        (archive / name).write_bytes(data)
        lines.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    (archive / "manifests").mkdir()
    (archive / "manifests/inputs.sha256").write_text("".join(lines), encoding="ascii")
    return archive


def test_cli(tmp_path, archive):
    """The chip keeps the extended ROM. Its image is a valid input."""
    recipe = rom.Recipe(2, replace=("libs/a",))
    new = {"libs/a": module("a", 500)}
    base = ["--archive", str(archive)]
    first, second = tmp_path / "first", tmp_path / "second"
    with patch.dict(rom.RECIPES, {"cd32": recipe}), patch("rom.prepare_media"), patch(
        "rom.Update"
    ) as update, patch(
        "rom.read_disk", lambda path: new if "9.9.9" in path.name else MODULES
    ):
        update.return_value.version = "9.9.9"
        update.return_value.rom.return_value = None
        rom.main(["cd32", str(first), *base])
        with pytest.raises(FileExistsError):
            rom.main(["cd32", str(first), *base])
        chip = first / "cd32-burn.bin"
        supplied = tmp_path / "new.lha"
        rom.main(
            ["cd32", str(second), *base, "--rom", str(chip), "--update", str(supplied)]
        )
        assert update.call_args.args == (supplied,)
        (archive / rom.CD32_BANKS[0]).write_bytes(bytes(rom.SIZE))
        with pytest.raises(ValueError, match="checksum mismatch"):
            rom.main(["cd32", str(tmp_path / "third"), *base])
    main = (first / "cd32-emulator.bin").read_bytes()
    assert rom.parse([chip.read_bytes()], 2) == (b"\x55" * rom.SIZE, main)
    assert set(rom.locate(main, MODULES | new)) == set(MODULES)
    assert (second / "cd32-burn.bin").read_bytes() == chip.read_bytes()


def test_rom_sources(tmp_path, archive):
    """A supplied ROM comes before that of the update."""
    main = make_rom(MODULES, 0x200)
    main = rom.with_checksum(b"\x11\x14" + main[2:])
    other = rom.with_checksum(b"\x11\x14" + make_rom(MODULES, 0x300)[2:])
    folder = tmp_path / "chips"
    folder.mkdir()
    (folder / "main.bin").write_bytes(main)
    with patch("rom.Update") as update:
        update.rom.return_value = other
        assert rom.main_rom(archive, "a600", update) == other
        assert rom.main_rom(archive, "a600", update, folder) == main
        extended = b"\x55" * rom.SIZE
        assert rom.read_rom(archive, "cd32", update, folder) == (extended, main)
