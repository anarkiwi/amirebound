"""Install the TF360 network and browser runtime on an English OS3 system."""

from pathlib import Path
from shutil import copyfile, copytree, ignore_patterns

from tqdm import tqdm

from icons import SCRIPT_ICON, arrange_drawer, full_screen

ASSIGNS = b"""
Assign AmiSSL: SYS:AmiSSL
Assign LIBS: AmiSSL:Libs ADD
Path AmiSSL: ADD
Assign MUI: SYS:MUI
Assign LIBS: MUI:Libs ADD
Assign LOCALE: MUI:Locale ADD
Assign HELP: LOCALE:Help MUI:Docs
Run <>NIL: MUI:PatchASL
"""


# The ROM modules are loaded, with a reset, only if the ROM has older ones.
MODULE_CHECK = b"Version exec.library version 48 >NIL:"
CURRENT_MODULES = b"Version ram-handler version 47 revision 57 >NIL:"
NETWORK_START = b"  Execute S:Network-Startup"
WIFI = """; Open the settings console of the serial WiFi bridge.
SYS:DCTelnet/DCTelnet 192.168.240.1 7777
"""


def edit_script(script, old, new):
    """Replace the only occurrence of some text."""
    content = script.read_bytes()
    if content.count(old) != 1:
        raise ValueError(f"expected {old!r} once in {script}")
    script.write_bytes(content.replace(old, new))


def _roadshow(installers, system):
    source = installers / "Roadshow-1.15/Workbench"
    for name in ("C", "Storage/NetInterfaces", "Devs/Internet"):
        copytree(source / name, system / name, dirs_exist_ok=True)
    copytree(
        source / "S",
        system / "S",
        dirs_exist_ok=True,
        ignore=ignore_patterns("User-Startup"),
    )
    copytree(source / "Devs/Networks/020", system / "Devs/Networks", dirs_exist_ok=True)
    copyfile(source / "Libs/020/bsdsocket.library", system / "Libs/bsdsocket.library")
    copyfile(source / "Libs/usergroup.library", system / "Libs/usergroup.library")


def _mui(installers, system):
    source = installers / "MUI"
    target = system / "MUI"
    copyfile(installers / "MUI.info", system / "MUI.info")
    copytree(source, target, ignore=ignore_patterns("Install-MUI*", "Demos*"))
    for library in (target / "Libs").glob("*.library"):
        if library.name not in ("muimaster.library", "muiasl.library"):
            library.replace(system / "Libs" / library.name)


def _amissl(installers, system):
    source = installers / "AmiSSL"
    target = system / "AmiSSL"
    libs = source / "Libs/AmigaOS3"
    copytree(libs / "AmiSSL/68060", target / "Libs/AmiSSL")
    copyfile(libs / "amisslmaster.library", target / "Libs/amisslmaster.library")
    copyfile(installers / "AmiSSL.info", system / "AmiSSL.info")
    copytree(source / "Certs", target / "Certs")
    for name in ("UserCerts", "Private"):
        (target / name).mkdir()
    copytree(source / "Doc", target, dirs_exist_ok=True)
    copyfile(source / "C/AmigaOS3/OpenSSL", target / "OpenSSL")
    copyfile(source / "C/openssl.cnf", target / "openssl.cnf")


def _ibrowse(installers, system):
    source = installers / "IBrowse3.1-OS3"
    target = system / "IBrowse"
    target.mkdir()
    for name in ("Cache", "Plugins"):
        (target / name).mkdir()
    for name in ("codecs", "images", "info", "ibcc", "protocols", "Catalogs"):
        copytree(source / name, target / name)
    for name in ("IBrowse", "history.txt", "ReadMe.html", "ReadMe.html.info"):
        copyfile(source / name, target / name)
    copyfile(source / "Icons/IBrowseDrw.info", system / "IBrowse.info")
    copyfile(source / "Icons/IBrowse.info", target / "IBrowse.info")
    copyfile(source / "Icons/PluginsDrw.info", target / "Plugins.info")
    copyfile(
        source / "javascript/javascript.library.020", target / "javascript.library"
    )
    copyfile(source / "Anims/TransferAnimation.5", target / "images/TransferAnimation")
    copyfile(
        source / "Anims/TransferAnimation.info",
        target / "images/TransferAnimation.info",
    )
    copytree(
        source / "mui",
        system / "MUI/Libs/mui",
        dirs_exist_ok=True,
        ignore=ignore_patterns("Newstring.mc?"),
    )


def _telnet(installers, system):
    source = installers / "DCTelnet"
    target = system / "DCTelnet"
    target.mkdir()
    for name in ("DCTelnet", "DCTelnet.info"):
        copyfile(source / name, target / name)
    for name in ("SCIcons", "WBIcons"):
        copytree(source / name, target / name)
    copytree(source / "Docs", target, dirs_exist_ok=True)
    for name in ("Devs", "Fonts", "Libs"):
        copytree(source / name, system / name, dirs_exist_ok=True)
    copyfile(
        installers / "ReqToolsLib/reqtools.library", system / "Libs/reqtools.library"
    )
    icon = full_screen((installers / "DCTelnet.info").read_bytes())
    (system / "DCTelnet.info").write_bytes(icon)
    (target / "Configure WiFi").write_text(WIFI, encoding="ascii")
    copyfile(system / SCRIPT_ICON, target / "Configure WiFi.info")
    arrange_drawer(target)


def install_extras(kit: Path, system: Path) -> None:
    """Add the CD32 applications before packing with the device/CPU overlay."""
    installers = kit / "installers"
    for install in tqdm(
        (_roadshow, _mui, _amissl, _ibrowse, _telnet),
        desc="CD32 applications",
        unit="package",
    ):
        install(installers, system)
    user_startup = system / "S/User-Startup"
    with user_startup.open("ab") as startup:
        startup.write(ASSIGNS)
        startup.write(
            (installers / "Roadshow-1.15/Workbench/S/User-Startup").read_bytes()
        )
    edit_script(
        user_startup, NETWORK_START, NETWORK_START.replace(b"Exec", b"Run <>NIL: Exec")
    )
    edit_script(system / "S/Startup-Sequence", MODULE_CHECK, CURRENT_MODULES)
