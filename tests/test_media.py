"""Exercise media selection using synthetic ISO and package contents."""

from io import BytesIO
from unittest.mock import patch

import pycdlib
import pytest

import media

DISKS = (
    "Classes9.9.9",
    "DiskDoctor",
    "Locale9.9.9-DE",
    "Locale9.9.9-EN",
    "Update9.9.9",
)


@pytest.fixture(name="packages")
def archive_packages(tmp_path):
    """Provide synthetic CD and update contents through the archive reader."""
    source = tmp_path / "os/3.2"
    source.mkdir(parents=True)
    (source / "AmigaOS-3.2-full.lha").touch()
    (source / "AmigaOS-3.2.3.lha").touch()
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=4)
    iso.add_directory(iso_path="/ADF")
    for name in (*media.BASE, "ModulesA600_3.2", "ModulesCD32_3.2"):
        payload = name.encode()
        iso.add_fp(BytesIO(payload), len(payload), iso_path=f"/ADF/{name}.adf;1")
    output = BytesIO()
    iso.write_fp(output)
    iso.close()
    files = {"AmigaOS3.2CD.iso": output.getvalue(), "Update9.9.9.info": b""}
    for name in (*DISKS, "ModulesA600_9.9.9", "ModulesCD32_9.9.9"):
        files[f"Update9.9.9/ADFs/{name}.adf"] = name.encode()
    files["Update9.9.9/ROMs/CDTVA500A600A2000.47.999.rom"] = b"rom"
    with patch("media.lhafile.Lhafile") as reader:
        reader.return_value.read.side_effect = files.__getitem__
        reader.return_value.namelist.side_effect = lambda: list(files)
        yield files


def open_update(tmp_path):
    return media.Update(tmp_path / "os/3.2/AmigaOS-3.2.3.lha")


@pytest.mark.parametrize("machine", ["a600", "cd32"])
@pytest.mark.usefixtures("packages")
def test_selection(tmp_path, machine):
    """Only the English disks and the requested hardware's should be included."""
    output = tmp_path / "media"
    update = open_update(tmp_path)
    media.prepare_media(tmp_path, output, machine, update)
    for version in ("3.2", "9.9.9"):
        folder = output / version
        assert [p.stem for p in folder.glob("Modules*")] == [
            f"Modules{machine.upper()}_{version}"
        ]
    assert (output / "3.2/MMULibs.adf").read_bytes() == b"MMULibs"
    assert (output / "9.9.9/Locale9.9.9-EN.adf").read_bytes() == b"Locale9.9.9-EN"
    assert not (output / "9.9.9/Locale9.9.9-DE.adf").exists()
    assert update.rom(machine.upper()) == (b"rom" if machine == "a600" else None)
    assert update.read("absent") is None
    with pytest.raises(FileExistsError):
        media.prepare_media(tmp_path, output, machine, update)


def test_missing_module(tmp_path, packages):
    """Do not publish a partial installation set."""
    del packages["Update9.9.9/ADFs/ModulesA600_9.9.9.adf"]
    output = tmp_path / "media"
    with pytest.raises(ValueError, match="ModulesA600.*9.9.9"):
        media.prepare_media(tmp_path, output, "a600", open_update(tmp_path))
    assert not list(output.iterdir())


def test_not_an_update(tmp_path, packages):
    packages.clear()
    with pytest.raises(ValueError, match="not an AmigaOS update"):
        open_update(tmp_path)


@pytest.mark.usefixtures("packages")
def test_invalid_machine(tmp_path):
    """Reject unknown hardware before creating any files."""
    with pytest.raises(ValueError, match="Unsupported machine"):
        media.prepare_media(tmp_path, tmp_path / "media", "a500", open_update(tmp_path))
