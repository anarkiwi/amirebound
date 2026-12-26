"""Install system information and hardware test programs."""

import zipfile
from pathlib import Path

import lhafile

from icons import NO_POSITION, arrange, full_screen, move

SCRIPTS = Path(__file__).with_name("scripts")
XSYSINFO = "software/diagnostics/xSysInfo-0.12.0.lha"
SYSINFO = "software/diagnostics/SysInfo-4.4.lha"
TESTKIT = "software/diagnostics/AmigaTestKit-1.21.zip"
PACKAGES = {
    XSYSINFO: {
        "xSysInfo-0.12.0/xSysInfo": "Diagnostics/xSysInfo",
        "xSysInfo-0.12.0/xSysInfo.info": "Diagnostics/xSysInfo.info",
        "xSysInfo-0.12.0/Libs/identify.library": "Libs/identify.library",
    },
    SYSINFO: {
        "SysInfo/" + name: "Diagnostics/" + name
        for name in (
            "SysInfo",
            "SysInfo.info",
            "SysInfo.boards",
            "SysInfo.guide",
            "SysInfo.guide.info",
        )
    },
    TESTKIT: {
        "AmigaTestKit-1.21/AmigaTestKit" + suffix: "Diagnostics/AmigaTestKit" + suffix
        for suffix in ("", ".info", ".adf")
    },
}
READERS = {".zip": zipfile.ZipFile, ".lha": lhafile.Lhafile}
# The system icon for a script run by IconX, and the one for a drawer.
SCRIPT_ICON = "System/Help.info"
DRAWER_ICON = "Prefs/Env-Archive/Sys/def_drawer.info"


def install_diagnostics(archive, system, machine):
    """Add the programs, and scripts which report on the machine."""
    drawer = system / "Diagnostics"
    drawer.mkdir()
    for package, members in PACKAGES.items():
        with (archive / package).open("rb") as stream:
            source = READERS[Path(package).suffix](stream)
            for member, target in members.items():
                (system / target).write_bytes(source.read(member))
    icon = (system / SCRIPT_ICON).read_bytes()
    for name in ("Hardware Report", "Check Furia")[: 2 if machine == "a600" else 1]:
        (drawer / name).write_bytes((SCRIPTS / name).read_bytes())
        (drawer / f"{name}.info").write_bytes(icon)
    icons = {path.name: path.read_bytes() for path in drawer.glob("*.info")}
    for name, content in arrange(icons).items():
        (drawer / name).write_bytes(content)
    icon = full_screen((system / DRAWER_ICON).read_bytes())
    (system / "Diagnostics.info").write_bytes(move(icon, NO_POSITION))
