"""End-to-end installation from synthetic FFS floppies."""

import hashlib
from pathlib import Path
from unittest.mock import patch

import ncompress
import pytest
from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.FSString import FSString
from amitools.fs.blkdev.BlkDevFactory import BlkDevFactory

import amirebound
import media
from install import destination, install_os, verify_system


def floppy(path, files):
    path.parent.mkdir(exist_ok=True, parents=True)
    device = BlkDevFactory().create(str(path))
    try:
        volume = ADFSVolume(device)
        volume.create(FSString("Fixture"))
        for name, data in files.items():
            for parent in reversed(Path(name).parents):
                if parent != Path(".") and not volume.get_path_name(
                    FSString(str(parent))
                ):
                    volume.create_dir(FSString(str(parent)))
            volume.write_file(data, FSString(name))
        volume.close()
    finally:
        device.close()


def test_floppy_install(tmp_path):
    base = tmp_path / "3.2"
    update = tmp_path / "3.2.3"
    for name in media.BASE:
        floppy(
            base / f"{name}.adf",
            {
                "Workbench3.2": {
                    "Libs/test.library": b"old",
                    "S/Startup-sequence": b"floppy",
                },
                "Storage3.2": {"Monitors/PAL": b"pal", "Monitors/NTSC": b"ntsc"},
                "MMULibs": {"Libs/68020.library": b"cpu"},
            }.get(name, {"Disk.info": b"floppy icon"}),
        )
    for name in (*media.UPDATE, "ModulesA600_3.2.3"):
        floppy(
            update / f"{name}.adf",
            {
                "Update3.2.3": {
                    "Update/Startup-HardDrive.Z": ncompress.compress(b"LoadWB\n"),
                    "LIBS/test.library.Z": ncompress.compress(b"new"),
                },
                "DiskDoctor3.2.3": {"C/Execute": b"execute"},
                "ModulesA600_3.2.3": {"LIBS/A600/exec.library": b"exec"},
            }.get(name, {}),
        )
    system = tmp_path / "system"
    install_os(tmp_path, system, "a600")
    for name, data in {
        "S/Startup-Sequence": b"LoadWB\n",
        "Libs/test.library": b"new",
        "Libs/68020.library": b"cpu",
        "Libs/A600/exec.library": b"exec",
        "C/Execute": b"execute",
        "Storage/Monitors/NTSC": b"ntsc",
        "Devs/Monitors/PAL": b"pal",
    }.items():
        assert (system / name).read_bytes() == data
        assert (system / (name + ".uaem")).is_file()
    assert not (system / "Disk.info").exists()
    assert not (system / "LIBS").exists()
    with patch("install.lhafile.Lhafile") as reader:
        reader.return_value.read.return_value = (
            hashlib.md5(b"pal", usedforsecurity=False).hexdigest()
            + "  SYS:Storage/Monitors/PAL\n"
        ).encode()
        verify_system(base / "Install3.2.adf", system, "a600")
        (system / "Devs/Monitors/PAL").write_bytes(b"bad")
        with pytest.raises(ValueError, match="PAL"):
            verify_system(base / "Install3.2.adf", system, "a600")


@pytest.mark.parametrize(
    "disk,source,target",
    [
        ("Install3.2", "HDTools/HDToolBox", "Tools/HDToolBox"),
        ("Install3.2", "Installer", "System/Installer"),
        ("Storage3.2", "DefIcons/def_x.info", "Prefs/Env-Archive/Sys/def_x.info"),
        (
            "Storage3.2",
            "Env-Archive/Pointer.prefs",
            "Prefs/Env-Archive/Sys/Pointer.prefs",
        ),
        ("Storage3.2", "Presets/Pointers/test", "Prefs/Presets/Pointers/test"),
        ("Storage3.2", "C/LoadModule", "C/LoadModule"),
        ("Locale", "Countries/uk.country", "Locale/Countries/uk.country"),
        ("Locale-EN", "Help/english/a", "Locale/Help/english/a"),
        ("DiskDoctor3.2.3", "Devs/trackfile.device", "Devs/trackfile.device"),
        ("ModulesCD32_3.2.3", "C/Other", None),
    ],
)
def test_routing(disk, source, target):
    result = destination(disk, Path(source))
    assert (str(result) if result else None) == target


@pytest.mark.parametrize("profile", ["a600-furia", "cd32-tf360"])
def test_build(tmp_path, profile):
    with patch("amirebound.prepare"), patch("amirebound.install_os"), patch(
        "amirebound.verify_system"
    ) as verify, patch("amirebound.install_extras") as extras, patch(
        "amirebound.create_disk"
    ) as pack, patch(
        "amirebound.install_diagnostics"
    ) as diagnostics:
        amirebound.build_image(tmp_path, profile, tmp_path / "card.img", 1024)
        assert extras.called == (profile == "cd32-tf360")
        assert diagnostics.called
        assert pack.call_args.args[0] == verify.call_args.args[1]
        verify.side_effect = ValueError("mismatch")
        with pytest.raises(ValueError, match="mismatch"):
            amirebound.build_image(tmp_path, profile, tmp_path / "card.img", 1024)
        assert pack.call_count == 1
