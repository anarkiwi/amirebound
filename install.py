"""Assemble an English PAL Workbench from the original release and update disks."""

import hashlib
from pathlib import Path

import lhafile
import ncompress
from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.MetaInfoFSUAE import MetaInfoFSUAE
from amitools.fs.blkdev.BlkDevFactory import BlkDevFactory
from tqdm import tqdm


def _walk(directory, parent=Path()):
    for entry in directory.get_entries():
        name = entry.get_file_name().get_unicode_name()
        if name in ("", ".", "..") or "/" in name or ":" in name:
            raise ValueError(f"Invalid Amiga filename {name!r}")
        path = parent / name
        if entry.is_dir():
            yield from _walk(entry, path)
        else:
            yield path, entry


def _entries(image):
    device = BlkDevFactory().open(str(image), read_only=True)
    try:
        volume = ADFSVolume(device)
        volume.open()
        yield from _walk(volume.get_root_dir())
    finally:
        device.close()


def read_disk(image):
    """Read every file of a floppy image, by its lower case path."""
    return {
        str(path).lower(): bytes(entry.get_file_data())
        for path, entry in _entries(image)
    }


def _storage(path):
    top = path.parts[0]
    if top in ("Keymaps", "Printers") or (top == "Monitors" and path.stem == "PAL"):
        return Path("Devs") / path
    if top in ("Monitors", "DOSDrivers") or top.endswith(".info"):
        return Path("Storage") / path
    if top == "DefIcons":
        return Path("Prefs/Env-Archive/Sys") / path.name
    if top == "Presets":
        return Path("Prefs") / path
    if top == "Env-Archive":
        folder = "Sys" if path.name.lower() == "pointer.prefs" else ""
        return Path("Prefs/Env-Archive") / folder / path.name
    return path if top in ("Classes", "C", "WBStartup", "LIBS") else None


def _base(disk, path):
    if disk == "Install3.2":
        if path.parts[0] == "HDTools":
            return Path("Tools") / path.name
        return {
            "Installer": "System/Installer",
            "Libs/workbench.library": "Libs/workbench.library",
            "Libs/icon.library": "Libs/icon.library",
            "Update/disk.info": "Disk.info",
        }.get(str(path))
    if disk == "Locale":
        return Path("Locale") / path if path.parts[0] == "Countries" else None
    if disk == "MMULibs":
        return (
            path
            if str(path)
            in ("Libs/68020.library", "Libs/680x0.library", "Libs/mmu.library")
            else None
        )
    if str(path).lower() in (
        "s/startup-sequence",
        "tools/texteditfiletypes/default4types",
    ):
        return None
    return path


def _modules(machine):
    return {
        "l/ram-handler",
        "l/system-startup",
        "l/shell-seg",
        "libs/intuition.library",
        "libs/modules/bootmenu",
        "libs/graphics.library",
        "libs/dos.library",
        "libs/gadtools.library",
        f"libs/{machine}/exec.library",
    }


def _update(disk, path):
    if disk == "DiskDoctor3.2.3":
        commands = {
            "dacontrol",
            "diskdoctor",
            "eval",
            "execute",
            "list",
            "makedir",
            "protect",
            "setpatch",
            "type",
        }
        if path.parts[0] == "C" and path.name.lower() in commands:
            return path
        return path if str(path).lower() == "devs/trackfile.device" else None
    if disk.startswith("Modules"):
        machine = disk.removeprefix("Modules").split("_")[0].lower()
        return path if str(path).lower() in _modules(machine) else None
    if path.parts[0] == "Update":
        return {
            "Release": "Prefs/Env-Archive/Versions/Release",
            "Startup-HardDrive.Z": "S/Startup-Sequence",
            "Startup-HardDrive_NOMEMFKICK.Z": "S/Startup-Sequence_NOMEMFKICK",
        }.get(path.name)
    return path if path.suffix == ".Z" and path.parts[0] != "IconUpdate" else None


def destination(disk, path):
    """Map a disk-relative path to its installed name, or omit it."""
    if str(path).lower() == "disk.info":
        return None
    if disk == "Storage3.2":
        return _storage(path)
    if disk == "GlowIcons3.2" and path == Path("Storage/Monitors/PAL.info"):
        return Path("Devs/Monitors/PAL.info")
    prefix = {
        "Locale-EN": "Locale",
        "Locale3.2.3-EN": "Locale",
        "Fonts": "Fonts",
        "Backdrops3.2": "Prefs/Presets/Backdrops",
    }.get(disk)
    if prefix:
        return Path(prefix) / path
    if disk.endswith("3.2.3"):
        return _update(disk, path)
    return _base(disk, path)


class SystemTree:
    """Resolve case variants once while applying successive distribution disks."""

    def __init__(self, root):
        self.root = root
        self.names = {".": root}
        for name in (
            "Libs",
            "Devs/Monitors",
            "Devs/DOSDrivers",
            "Storage/DataTypes",
            "Storage/Keymaps",
            "Storage/Printers",
            "T",
            "Expansion",
            "S",
        ):
            self.resolve(Path(name)).mkdir(parents=True, exist_ok=True)
        self.names["s/user-startup"] = root / "S/User-Startup"

    def resolve(self, path):
        key = str(path).lower()
        if key not in self.names:
            self.names[key] = self.resolve(path.parent) / path.name
        return self.names[key]

    def install(self, image):
        for path, entry in _entries(image):
            target = destination(image.stem, path)
            if not target:
                continue
            output = self.resolve(Path(str(target).removesuffix(".Z")))
            content = bytes(entry.get_file_data())
            if path.suffix == ".Z":
                content = ncompress.decompress(content)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(content)
            MetaInfoFSUAE().save_meta(str(output) + ".uaem", entry.get_meta_info())


def install_os(kit, system, machine):
    """Install 3.2, then apply the cumulative 3.2.3 release."""
    tree = SystemTree(system)
    base = [
        "Install3.2",
        "Workbench3.2",
        "Extras3.2",
        "Classes3.2",
        "Fonts",
        "Storage3.2",
        "Backdrops3.2",
        "Locale",
        "Locale-EN",
        "GlowIcons3.2",
    ]
    if machine == "a600":
        base.append("MMULibs")
    update = [
        "Update3.2.3",
        "Classes3.2.3",
        "DiskDoctor3.2.3",
        "Extras3.2.3",
        "Locale3.2.3-EN",
        f"Modules{machine.upper()}_3.2.3",
    ]
    for version, disks in (("3.2", base), ("3.2.3", update)):
        for name in tqdm(disks, desc=f"Installing {version}", unit="disk"):
            tree.install(kit / version / f"{name}.adf")


def verify_system(update, system, machine):
    """Check the installed files against the publisher's private manifests."""
    paths = {
        p.relative_to(system).as_posix().lower(): p
        for p in system.rglob("*")
        if p.is_file()
    }
    paths["storage/monitors/pal"] = system / "Devs/Monitors/PAL"
    with update.open("rb") as stream:
        package = lhafile.Lhafile(stream)
        for group in ("FILES", "MODULES"):
            records = package.read(f"Update3.2.3/InstallCheck/AOS_{group}_MD5").decode(
                "latin1"
            )
            for line in tqdm(records.splitlines(), desc=group, unit="file"):
                expected, name = line.split("  SYS:", 1)
                key = name.lower()
                if key == "t/ed-backup":
                    continue
                if group == "MODULES" and key not in _modules(machine):
                    continue
                if (
                    key not in paths
                    or hashlib.md5(
                        paths[key].read_bytes(), usedforsecurity=False
                    ).hexdigest()
                    != expected
                ):
                    raise ValueError(f"OS file missing or different: {name}")
