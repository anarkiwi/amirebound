"""Exercise media selection using synthetic ISO and package contents."""

from io import BytesIO
from unittest.mock import patch

import pycdlib
import pytest

import media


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
    files = {"AmigaOS3.2CD.iso": output.getvalue()}
    for name in (*media.UPDATE, "ModulesA600_3.2.3", "ModulesCD32_3.2.3"):
        files[f"Update3.2.3/ADFs/{name}.adf"] = name.encode()
    with patch("media.lhafile.Lhafile") as reader:
        reader.return_value.read.side_effect = files.__getitem__
        yield files


@pytest.mark.parametrize("machine", ["a600", "cd32"])
@pytest.mark.usefixtures("packages")
def test_selection(tmp_path, machine):
    """Only the requested hardware's module disks should be included."""
    output = tmp_path / "media"
    media.prepare_media(tmp_path, output, machine)
    for version in ("3.2", "3.2.3"):
        folder = output / version
        assert [p.stem for p in folder.glob("Modules*")] == [
            f"Modules{machine.upper()}_{version}"
        ]
    assert (output / "3.2/MMULibs.adf").read_bytes() == b"MMULibs"
    assert (output / "3.2/Install3.2.adf").read_bytes() == b"Install3.2"
    assert (output / "3.2.3/Locale3.2.3-EN.adf").read_bytes() == b"Locale3.2.3-EN"
    assert (output / "3.2.3/Update3.2.3.adf").read_bytes() == b"Update3.2.3"
    with pytest.raises(FileExistsError):
        media.prepare_media(tmp_path, output, machine)


def test_missing_module(tmp_path, packages):
    """Do not publish a partial installation set."""
    del packages["Update3.2.3/ADFs/ModulesA600_3.2.3.adf"]
    output = tmp_path / "media"
    with pytest.raises(KeyError, match="ModulesA600"):
        media.prepare_media(tmp_path, output, "a600")
    assert not list(output.iterdir())


def test_invalid_machine(tmp_path):
    """Reject unknown hardware before creating any files."""
    with pytest.raises(ValueError, match="Unsupported machine"):
        media.prepare_media(tmp_path, tmp_path / "media", "a500")
