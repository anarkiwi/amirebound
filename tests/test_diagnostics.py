"""Install the diagnostic programs from synthetic packages."""

from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

import diagnostics
from icons import NO_POSITION, move

ICON = bytes.fromhex("e310") + bytes(76)


@pytest.mark.parametrize("machine", ["a600", "cd32"])
def test_diagnostics(tmp_path, machine):
    """Every program lands in the drawer, with a Furia check only on an A600."""
    archive, system = tmp_path / "archive", tmp_path / "system"
    for package in diagnostics.PACKAGES:
        (archive / package).parent.mkdir(parents=True, exist_ok=True)
        (archive / package).touch()
    with ZipFile(archive / diagnostics.TESTKIT, "w") as package:
        for suffix in ("", ".info", ".adf"):
            package.writestr(
                "AmigaTestKit-1.21/AmigaTestKit" + suffix, ICON + suffix.encode()
            )
    for name in (diagnostics.SCRIPT_ICON, diagnostics.DRAWER_ICON, "Libs/x"):
        (system / name).parent.mkdir(parents=True, exist_ok=True)
        (system / name).write_bytes(ICON + name.encode())
    lha = Mock()
    lha.return_value.read.side_effect = lambda name: ICON + name.encode()
    with patch.dict(diagnostics.READERS, {".lha": lha}):
        diagnostics.install_diagnostics(archive, system, machine)
    drawer = system / "Diagnostics"
    assert (drawer / "AmigaTestKit.adf").read_bytes() == ICON + b".adf"
    assert (drawer / "SysInfo").read_bytes() == ICON + b"SysInfo/SysInfo"
    assert (system / "Libs/identify.library").is_file()
    icon = ICON + diagnostics.DRAWER_ICON.encode()
    assert (system / "Diagnostics.info").read_bytes() == move(icon, NO_POSITION)
    icons = [path.read_bytes() for path in drawer.glob("*.info")]
    assert len({icon[58:66] for icon in icons}) == len(icons)
    assert (drawer / "Check Furia").is_file() == (machine == "a600")
