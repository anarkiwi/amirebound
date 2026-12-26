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
        rom.rebuild(bytes(full), MODULES, new, {})
    result, places = rom.rebuild(image, MODULES, new, {})
    assert places["libs/a"] >= limit
    after = rom.locate(result, MODULES | new)
    assert after["libs/a"].start == places["libs/a"]
    for name in ("libs/b", "libs/c", "libs/d"):
        assert after[name] == before[name]
    assert result[0x100 : 0x100 + 400] == b"\xff" * 400


def test_shift():
    """A shifted module stays in place, and one which it covers moves."""
    image = make_rom(MODULES)
    before = rom.locate(image, MODULES)
    result, places = rom.rebuild(image, MODULES, {}, {"libs/c": 2})
    after = rom.locate(result, MODULES)
    assert after["libs/c"].start == before["libs/c"].start + 2
    assert set(places) == {"libs/c", "libs/d"}
    assert after["libs/d"].start == places["libs/d"] > before["libs/d"].start
    assert after["libs/a"] == before["libs/a"]
    with pytest.raises(ValueError, match="no room"):
        rom.rebuild(image, MODULES, {}, {"libs/d": 2})


def test_unknown_module():
    with pytest.raises(ValueError, match="not in this ROM.*libs/e"):
        rom.rebuild(make_rom(MODULES), MODULES, {"libs/e": module("e", 64)}, {})


def test_cli(tmp_path):
    """The chip keeps the extended ROM, and nothing is overwritten."""
    archive, output = tmp_path / "archive", tmp_path / "out"
    recipe = rom.Recipe(("bank0", "bank1"), "3.2", replace=("libs/a",))
    extended = b"\x55" * rom.SIZE
    (archive / "manifests").mkdir(parents=True)
    lines = []
    for name, chip in zip(
        recipe.sources, rom.split(extended + make_rom(MODULES), 2), strict=True
    ):
        (archive / name).write_bytes(chip)
        lines.append(f"{hashlib.sha256(chip).hexdigest()}  {name}\n")
    (archive / "manifests/inputs.sha256").write_text("".join(lines), encoding="ascii")
    new = {"libs/a": module("a", 500)}
    args = ["cd32", str(output), "--archive", str(archive)]
    with patch.dict(rom.RECIPES, {"cd32": recipe}), patch("rom.prepare_media"), patch(
        "rom.read_disk", lambda path: new if "3.2.3" in path.name else MODULES
    ):
        rom.main(args)
        with pytest.raises(FileExistsError):
            rom.main(args)
        (archive / "bank0").write_bytes(bytes(rom.SIZE))
        with pytest.raises(ValueError, match="checksum mismatch"):
            rom.main(args)
    chip = (output / "cd32-burn.bin").read_bytes()
    main = (output / "cd32-emulator.bin").read_bytes()
    assert rom.join([chip[: rom.SIZE], chip[rom.SIZE :]]) == extended + main
    assert set(rom.locate(main, MODULES | new)) == set(MODULES)
