"""Assemble an English PAL Workbench from the original release and update disks."""

import hashlib
import re
from pathlib import Path

import ncompress
from amitools.fs.ADFSVolume import ADFSVolume
from amitools.fs.MetaInfoFSUAE import MetaInfoFSUAE
from amitools.fs.blkdev.BlkDevFactory import BlkDevFactory
from tqdm import tqdm

from media import RELEASE

STAMP = re.compile(rb"(\d+)\.(\d+) \((\d+)\.(\d+)\.(\d+)\)")
IF = re.compile(rb"^\s*If ", re.M)
END = re.compile(rb"^\s*EndIf\b", re.M)
STARTUP = "S/Startup-Sequence"
# The ROM modules are loaded, with a reset, only if the ROM has older ones.
MODULE_CHECK = re.compile(
    rb"^Version exec\.library version \d+ >NIL:\nIf Warn\n.*?^EndIf\n", re.M | re.S
)
MODULES = (
    "l/ram-handler",
    "l/shell-seg",
    "l/system-startup",
    "libs/dos.library",
    "libs/gadtools.library",
    "libs/graphics.library",
    "libs/intuition.library",
    "libs/modules/bootmenu",
)
# These can be found by the name of their file.
RESIDENTS = {Path(name).name for name in MODULES if name.endswith(".library")} | {
    "ram-handler"
}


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
    return {*MODULES, f"libs/{machine}/exec.library"}


def _update(disk, path):
    if disk == "DiskDoctor":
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
        machine = disk.removeprefix("Modules").lower()
        return path if str(path).lower() in _modules(machine) else None
    if path.parts[0] == "Update":
        return {
            "Release": "Prefs/Env-Archive/Versions/Release",
            "Startup-HardDrive": "S/Startup-Sequence",
            "Startup-HardDrive_NOMEMFKICK": "S/Startup-Sequence_NOMEMFKICK",
        }.get(path.name.removesuffix(".Z"))
    return path if path.suffix == ".Z" and path.parts[0] != "IconUpdate" else None


def destination(disk, path, update=False):
    """Map a disk-relative path to its installed name, or omit it."""
    if str(path).lower() == "disk.info":
        return None
    if disk == "Storage3.2":
        return _storage(path)
    if disk == "GlowIcons3.2" and path == Path("Storage/Monitors/PAL.info"):
        return Path("Devs/Monitors/PAL.info")
    name = RELEASE.sub("", disk)
    prefix = {
        "Locale-EN": "Locale",
        "Fonts": "Fonts",
        "Backdrops3.2": "Prefs/Presets/Backdrops",
    }.get(name)
    if prefix:
        return Path(prefix) / path
    return _update(name, path) if update else _base(disk, path)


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

    def install(self, image, update=False):
        for path, entry in _entries(image):
            target = destination(image.stem, path, update)
            if not target:
                continue
            output = self.resolve(Path(str(target).removesuffix(".Z")))
            content = bytes(entry.get_file_data())
            if path.suffix == ".Z":
                content = ncompress.decompress(content)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(content)
            MetaInfoFSUAE().save_meta(str(output) + ".uaem", entry.get_meta_info())


def install_os(kit, system, machine, version):
    """Install 3.2, then apply a cumulative update."""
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
    for name in tqdm(base, desc="Installing 3.2", unit="disk"):
        tree.install(kit / "3.2" / f"{name}.adf")
    disks = {RELEASE.sub("", path.stem): path for path in (kit / version).iterdir()}
    order = ("Update", "Classes", "DiskDoctor", "Extras", "Locale-EN")
    order = [name for name in (*order, f"Modules{machine.upper()}") if name in disks]
    for name in tqdm(order, desc=f"Installing {version}", unit="disk"):
        tree.install(disks[name], update=True)
    if not (system / STARTUP).is_file():
        raise ValueError(f"update {version} has no startup script")


def edit_script(script, old, new):
    """Replace the only occurrence of some text."""
    content = script.read_bytes()
    if content.count(old) != 1:
        raise ValueError(f"expected {old!r} once in {script}")
    script.write_bytes(content.replace(old, new))


def _files(system):
    """Map lower case names to the installed files."""
    return {
        p.relative_to(system).as_posix().lower(): p
        for p in system.rglob("*")
        if p.is_file()
    }


def check_modules(system):
    """Let startup load the ROM modules only if the ROM lacks the newest one."""
    paths = _files(system)
    stamps = {}
    for name in MODULES:
        match = STAMP.search(paths[name].read_bytes())
        if match:
            version, revision, day, month, year = map(int, match.groups())
            stamps[(year, month, day)] = (Path(name).name, version, revision)
    name, version, revision = stamps[max(stamps)]
    if name not in RESIDENTS:
        raise ValueError(f"startup cannot check the version of {name}")
    script = system / STARTUP
    checks = MODULE_CHECK.findall(script.read_bytes())
    if len(checks) != 1 or len(IF.findall(checks[0])) != len(END.findall(checks[0])):
        raise ValueError(f"expected one check of the ROM in {script}")
    guard = f"Version {name} version {version} revision {revision} >NIL:\nIf Warn\n"
    edit_script(script, checks[0], guard.encode("ascii") + checks[0] + b"EndIf\n")


def verify_system(update, system, machine):
    """Check the installed files against the publisher's private manifests."""
    paths = _files(system)
    paths["storage/monitors/pal"] = system / "Devs/Monitors/PAL"
    for group in ("FILES", "MODULES"):
        records = update.read(f"InstallCheck/AOS_{group}_MD5")
        if records is None:
            tqdm.write(f"Update {update.version} has no checksums of its {group}")
            continue
        lines = records.decode("latin1").splitlines()
        for line in tqdm(lines, desc=group, unit="file"):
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
