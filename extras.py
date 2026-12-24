"""Install the TF360 network and browser runtime on an English OS3 system."""

from pathlib import Path
from shutil import copyfile, copytree, ignore_patterns

from tqdm import tqdm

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


def install_extras(kit: Path, system: Path) -> None:
    """Add the CD32 applications before packing with the device/CPU overlay."""
    installers = kit / "installers"
    for install in tqdm(
        (_roadshow, _mui, _amissl, _ibrowse), desc="CD32 applications", unit="package"
    ):
        install(installers, system)
    with (system / "S/User-Startup").open("ab") as startup:
        startup.write(ASSIGNS)
        startup.write(
            (installers / "Roadshow-1.15/Workbench/S/User-Startup").read_bytes()
        )
