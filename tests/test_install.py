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
from install import (
    MODULES,
    check_modules,
    destination,
    install_os,
    verify_system,
)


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


@pytest.mark.parametrize("suffix", ["", ".Z"])
def test_floppy_install(tmp_path, suffix):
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
    for name in ("Update3.2.3", "Classes3.2.3", "DiskDoctor", "ModulesA600_3.2.3"):
        floppy(
            update / f"{name}.adf",
            {
                "Update3.2.3": {
                    f"Update/Startup-HardDrive{suffix}": (
                        ncompress.compress(b"LoadWB\n") if suffix else b"LoadWB\n"
                    ),
                    "LIBS/test.library.Z": ncompress.compress(b"new"),
                },
                "DiskDoctor": {"C/Execute": b"execute"},
                "ModulesA600_3.2.3": {"LIBS/A600/exec.library": b"exec"},
            }.get(name, {}),
        )
    system = tmp_path / "system"
    with pytest.raises(ValueError, match="no startup script"):
        floppy(tmp_path / "9.9.9/Classes9.9.9.adf", {})
        install_os(tmp_path, tmp_path / "other", "a600", "9.9.9")
    install_os(tmp_path, system, "a600", "3.2.3")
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
    with patch("media.Update") as release:
        release.read.return_value = (
            hashlib.md5(b"pal", usedforsecurity=False).hexdigest()
            + "  SYS:Storage/Monitors/PAL\n"
        ).encode()
        verify_system(release, system, "a600")
        (system / "Devs/Monitors/PAL").write_bytes(b"bad")
        with pytest.raises(ValueError, match="PAL"):
            verify_system(release, system, "a600")
        release.read.return_value = None
        verify_system(release, system, "a600")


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
        ("DiskDoctor9.9.9", "Devs/trackfile.device", "Devs/trackfile.device"),
        ("Locale9.9.9-EN", "Help/a", "Locale/Help/a"),
        ("ModulesCD32_9.9.9", "C/Other", None),
        ("ModulesCD32_9.9.9", "L/Ram-Handler", "L/Ram-Handler"),
    ],
)
def test_routing(disk, source, target):
    result = destination(disk, Path(source), "9.9.9" in disk)
    assert (str(result) if result else None) == target


@pytest.mark.parametrize("profile", ["a600-furia", "cd32-tf360"])
def test_build(tmp_path, profile):
    with patch("amirebound.prepare"), patch("amirebound.install_os"), patch(
        "amirebound.verify_system"
    ) as verify, patch("amirebound.install_extras") as extras, patch(
        "amirebound.create_disk"
    ) as pack, patch(
        "amirebound.install_diagnostics"
    ) as diagnostics, patch(
        "amirebound.check_modules"
    ) as check:
        amirebound.build_image(tmp_path, profile, tmp_path / "card.img", 1024)
        assert extras.called == (profile == "cd32-tf360")
        assert diagnostics.called
        assert check.called == extras.called
        assert pack.call_args.args[0] == verify.call_args.args[1]
        verify.side_effect = ValueError("mismatch")
        with pytest.raises(ValueError, match="mismatch"):
            amirebound.build_image(tmp_path, profile, tmp_path / "card.img", 1024)
        assert pack.call_count == 1


ROM_CHECK = b"""Version exec.library version 47 >NIL:
If Warn
  LoadModule L:System-Startup ROMUPDATE
Else
  Version strap version 47 >NIL:
  If Warn
    LoadModule DOWNGRADE L:Ram-Handler >NIL:
  EndIf
EndIf
"""


@pytest.mark.parametrize(
    "newest,check",
    [
        ("libs/intuition.library", b"Version intuition.library version 48 revision 2"),
        ("l/ram-handler", b"Version ram-handler version 48 revision 2"),
        ("l/shell-seg", None),
    ],
)
def test_check_modules(tmp_path, newest, check):
    """Startup looks for the newest module, whatever the release."""
    for name in MODULES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = "48.2 (3.1.2027)" if name == newest else "47.9 (28.12.2026)"
        path.write_text(f"$VER: x {stamp}", encoding="ascii")
    script = tmp_path / "S/Startup-Sequence"
    script.parent.mkdir()
    script.write_bytes(b"1\n" + ROM_CHECK + b"2\n")
    if check is None:
        with pytest.raises(ValueError, match="shell-seg"):
            check_modules(tmp_path)
    else:
        check_modules(tmp_path)
        guarded = check + b" >NIL:\nIf Warn\n" + ROM_CHECK + b"EndIf\n"
        assert script.read_bytes() == b"1\n" + guarded + b"2\n"
        script.write_bytes(ROM_CHECK.replace(b"  EndIf\n", b""))
        with pytest.raises(ValueError, match="one check of the ROM"):
            check_modules(tmp_path)
