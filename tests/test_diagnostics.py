"""Install the diagnostic programs from synthetic packages."""

from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

import diagnostics


@pytest.mark.parametrize("machine", ["a600", "cd32"])
def test_diagnostics(tmp_path, machine):
    """Every program lands in the drawer, with a Furia check only on an A600."""
    archive, system = tmp_path / "archive", tmp_path / "system"
    for package in diagnostics.PACKAGES:
        (archive / package).parent.mkdir(parents=True, exist_ok=True)
        (archive / package).touch()
    with ZipFile(archive / diagnostics.TESTKIT, "w") as package:
        for suffix in ("", ".info", ".adf"):
            package.writestr("AmigaTestKit-1.21/AmigaTestKit" + suffix, "kit" + suffix)
    for name in (diagnostics.SCRIPT_ICON, diagnostics.DRAWER_ICON, "Libs/x"):
        (system / name).parent.mkdir(parents=True, exist_ok=True)
        (system / name).write_text(name, encoding="utf-8")
    lha = Mock()
    lha.return_value.read.side_effect = str.encode
    with patch.dict(diagnostics.READERS, {".lha": lha}):
        diagnostics.install_diagnostics(archive, system, machine)
    drawer = system / "Diagnostics"
    assert (drawer / "AmigaTestKit.adf").read_bytes() == b"kit.adf"
    assert (drawer / "SysInfo").read_bytes() == b"SysInfo/SysInfo"
    assert (system / "Libs/identify.library").is_file()
    assert (system / "Diagnostics.info").read_text() == diagnostics.DRAWER_ICON
    assert (drawer / "Hardware Report.info").read_text() == diagnostics.SCRIPT_ICON
    assert (drawer / "Check Furia").is_file() == (machine == "a600")
