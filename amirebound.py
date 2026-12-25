"""Prepare private Amiga installation kits and pack installed systems."""

import argparse
import hashlib
import io
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import NamedTuple

import lhafile
from tqdm import tqdm

from disk import create_disk
from install import install_os, verify_system
from extras import install_extras
from media import prepare_media

BASE = ("os/3.2/AmigaOS-3.2-full.lha", "os/3.2/AmigaOS-3.2.3.lha")
FURIA = "hardware/furia/ft_140304.lha"
INDIVISION = "hardware/indivision-ecsv2/IndivisionECSv2-1.9.zip"
PCMCIA = "hardware/pcmcia-cf/cfd-1.27-fat95.zip"
ECSV2 = {
    INDIVISION: {
        "IndiVision": "System/IndiVision",
        "IndiVision.info": "System/IndiVision.info",
        "IndiVision/default.conf": "Prefs/Env-Archive/IndivisionECSv2.conf",
    },
    PCMCIA: {
        "CFD/C": "C",
        "CFD/DEVS/compactflash.device": "Devs/compactflash.device",
        "CFD/DEVS/CF0": "Devs/DOSDrivers/CF0",
        "CFD/DEVS/CF0.info": "Devs/DOSDrivers/CF0.info",
        "CFD/def_CF0.info": "Prefs/Env-Archive/Sys/def_CF0.info",
        "FAT95/L/FAT95": "L/fat95",
    },
}
A600_ROM = "roms/a600/3.2.1/ks-321-600-uae.bin"
SLIP = "software/network/slip/tf3xxx_slip.zip"
KEY = "licenses/ibrowse/IBrowse25Key"
ROADSHOW = "software/network/roadshow/Roadshow.lha"
MMULIB = "software/system/mmulib/MMULib.lha"
SOFTIEEE = "software/system/softieee/SoftIEEE.lha"
INSTALLERS = (
    "software/libraries/mui/MUI-5.0-20210831-os3.lha",
    ROADSHOW,
    "software/libraries/amissl/AmiSSL-6.2-OS3.lha",
    "software/applications/ibrowse/IBrowse3.1-OS3.lha",
)
FAST_SOFTIEEE = Path(__file__).with_name("softieee.library")
FAST_FPU = Path(__file__).with_name("FastFPU")
ROUNDING_FPU = Path(__file__).with_name("FastFPU-rounding")
SETPATCH = b"\nSetPatch >NIL:\n"
CPU = ("68060.library", "680x0.library", "mmu.library", "softieee.library")
PROFILES = {
    "a600-furia": (*BASE, FURIA, A600_ROM),
    "a600-furia-ecsv2": (*BASE, FURIA, *ECSV2, A600_ROM),
    "cd32-tf360": (
        *BASE,
        SLIP,
        KEY,
        *INSTALLERS,
        MMULIB,
        SOFTIEEE,
        "roms/cd32/3.2/ks-32-cd32-uae.bin",
    ),
}
NETWORK = {
    "Devs/NetInterfaces/Slip": "interface=Slip\ndevice=slip.device\nunit=0\n"
    "address=192.168.240.2\nnetmask=255.255.255.0\nrequiresinitdelay=no\n",
    "Prefs/Env-Archive/Sana2/slip0.config": "serial.device 0 115200 192.168.240.2\n",
    "Devs/Internet/routes": "default 192.168.240.1\n",
    "Devs/Internet/name_resolution": "nameserver 8.8.8.8\n",
}


def verify(archive, profile):
    manifest = archive / "manifests/inputs.sha256"
    hashes = {
        name: digest
        for digest, name in (
            line.split("  ", 1) for line in manifest.read_text().splitlines()
        )
    }
    errors = []
    for name in tqdm(PROFILES[profile], desc=profile, unit="file"):
        path = archive / name
        if not path.is_file():
            errors.append(f"missing: {name}")
        elif name not in hashes:
            errors.append(f"untracked: {name}")
        else:
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != hashes[name]:
                    errors.append(f"checksum mismatch: {name}")
    if errors:
        raise ValueError("\n".join(errors))


def write(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(content)


def extract_installer(source, destination):
    with source.open("rb") as stream:
        package = lhafile.Lhafile(stream)
        if source.name == Path(ROADSHOW).name:
            inner = io.BytesIO(package.read("Roadshow-1.15.lha"))
            package = lhafile.Lhafile(inner)
        for name in package.namelist():
            if name.startswith("/") or ".." in Path(name).parts or ":" in name:
                raise ValueError(f"unsafe member: {name}")
            if not name.endswith("/"):
                write(destination, name, package.read(name))


def cpu_files(archive, overlay):
    with (archive / MMULIB).open("rb") as stream:
        package = lhafile.Lhafile(stream)
        for name in CPU:
            write(overlay / "Libs", name, package.read("MMULib/Libs/" + name))
    with (archive / SOFTIEEE).open("rb") as stream:
        write(overlay, "SoftIEEE", lhafile.Lhafile(stream).read("SoftIEEE/SoftIEEE"))


def install_members(source, members, overlay):
    """Copy the listed files, and the files of listed directories, from a zip."""
    with zipfile.ZipFile(source) as package:
        for member, target in members.items():
            names = [n for n in package.namelist() if n.startswith(member + "/")]
            for name in names or [member]:
                write(overlay, target + name.removeprefix(member), package.read(name))


def accessories(archive, kit, profile):
    overlay = kit / "overlay"
    if profile.startswith("a600-"):
        with (archive / FURIA).open("rb") as stream:
            write(overlay, "C/FuriaTune", lhafile.Lhafile(stream).read("furiatune"))
        for name in ECSV2.keys() & set(PROFILES[profile]):
            install_members(archive / name, ECSV2[name], overlay)
        return
    for name in tqdm(INSTALLERS, desc="Installers"):
        extract_installer(archive / name, kit / "installers")
    cpu_files(archive, overlay)
    write(overlay, "IBrowse/IBrowse25Key", (archive / KEY).read_bytes())
    with zipfile.ZipFile(archive / SLIP) as package:
        nested = io.BytesIO(package.read("amiga/cslip-sana2.lha"))
        write(
            overlay,
            "Devs/Networks/slip.device",
            lhafile.Lhafile(nested).read("slip/slip.device"),
        )
    for name, config in NETWORK.items():
        write(overlay, name, config.encode("ascii"))


class Options(NamedTuple):
    data: Path | None = None
    whdload: Path | None = None
    softieee: Path | None = None
    fpu: Path | None = None


def prepare(archive, profile, destination, options=Options()):
    if destination.exists():
        raise FileExistsError(destination)
    machine = profile.split("-")[0]
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        kit = Path(tmp) / "kit"
        kit.mkdir(mode=0o700)
        prepare_media(archive, kit, machine)
        accessories(archive, kit, profile)
        if options.whdload is not None:
            install_whdload(options.whdload, kit / "overlay")
        if options.softieee is not None:
            vendor = kit / "overlay/Libs/softieee.library"
            vendor.write_bytes(options.softieee.read_bytes())
        if options.fpu is not None:
            replace_emulator(options.fpu, kit / "overlay")
        shutil.copyfile(archive / PROFILES[profile][-1], kit / "kickstart.rom")
        kit.rename(destination)


def replace_emulator(program, overlay):
    """Without its library, the CPU support does not start the vendor emulator."""
    (overlay / "Libs/softieee.library").unlink()
    (overlay / "SoftIEEE").unlink()
    write(overlay, "C/FastFPU", program.read_bytes())


def start_emulator(startup):
    """Run the emulator as soon as SetPatch has set up the CPU."""
    script = startup.read_bytes()
    if script.count(SETPATCH) != 1:
        raise ValueError(f"expected one SetPatch command in {startup}")
    startup.write_bytes(script.replace(SETPATCH, SETPATCH + b"C:FastFPU\n"))


def install_whdload(source, overlay):
    """Install runtime commands and privately supplied Kickstart pairs."""
    with (source / "WHDLoad_dev.lha").open("rb") as stream:
        package = lhafile.Lhafile(stream)
        for command in (
            "WHDLoad",
            "WHDLoadCD32",
            "WHDInfo",
            "DIC",
            "RawDIC",
            "Patcher",
        ):
            write(overlay, "C/" + command, package.read("WHDLoad/C/" + command))
    write(overlay, "S/WHDLoad.prefs", b"SavePath=flash2:Saves\n")
    for table in sorted((source / "Kickstarts").glob("kick*.RTB")):
        for path in (table.with_suffix(""), table):
            if path.is_symlink():
                raise ValueError(path)
            write(overlay, "Devs/Kickstarts/" + path.name, path.read_bytes())


def build_image(archive, profile, output, size_mib, *, options=Options()):
    """Stage privately and publish only a complete disk image."""
    if options.whdload is not None and (
        options.data is None or not (options.data / "Saves").is_dir()
    ):
        raise ValueError("WHDLoad requires a Saves drawer in the data directory")
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory() as tmp:
        kit = Path(tmp) / "kit"
        prepare(archive, profile, kit, options)
        system = kit / "system"
        machine = profile.split("-")[0]
        install_os(kit, system, machine)
        verify_system(archive / BASE[1], system, machine)
        if machine == "cd32":
            install_extras(kit, system)
        if options.fpu is not None:
            start_emulator(system / "S/Startup-Sequence")
        create_disk(system, output, size_mib, kit / "overlay", options.data)


def select_fpu(parser, opts):
    """Return the bundled emulator to install, if any."""
    fpu = getattr(opts, "fast_fpu", None)
    if getattr(opts, "round_integers", False):
        if not fpu:
            parser.error("--round-integers needs --fast-fpu")
        fpu = ROUNDING_FPU
    if fpu or getattr(opts, "fast_softieee", None):
        if SOFTIEEE not in PROFILES[opts.profile]:
            parser.error("FPU emulation needs a profile with SoftIEEE")
    return fpu


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "prepare", "install"):
        command = actions.add_parser(action)
        command.add_argument("profile", choices=PROFILES)
        command.add_argument("--archive", type=Path, default=Path("/archive"))
        if action == "install":
            command.add_argument("--data", type=Path)
            command.add_argument("--whdload", type=Path)
            command.add_argument("--size-mib", type=int, required=True)
        if action != "check":
            command.add_argument("destination", type=Path)
            emulators = command.add_mutually_exclusive_group()
            emulators.add_argument(
                "--fast-softieee",
                action="store_const",
                const=FAST_SOFTIEEE,
                help="replace the vendor softieee.library with the bundled one",
            )
            if action == "install":
                emulators.add_argument(
                    "--fast-fpu",
                    action="store_const",
                    const=FAST_FPU,
                    help="replace the vendor FPU emulator with the bundled one",
                )
                command.add_argument(
                    "--round-integers",
                    action="store_true",
                    help="let --fast-fpu round integer stores like a real FPU",
                )
    pack = actions.add_parser("pack")
    pack.add_argument("source", type=Path)
    pack.add_argument("output", type=Path)
    pack.add_argument("--data", type=Path)
    pack.add_argument("--overlay", type=Path)
    pack.add_argument("--size-mib", type=int, required=True)
    opts = parser.parse_args(args)
    if opts.action == "pack":
        if not (opts.source / "S/Startup-Sequence").is_file():
            parser.error("expected an installed system with S/Startup-Sequence")
        create_disk(opts.source, opts.output, opts.size_mib, opts.overlay, opts.data)
    else:
        fpu = select_fpu(parser, opts)
        verify(opts.archive, opts.profile)
        if opts.action == "install":
            build_image(
                opts.archive,
                opts.profile,
                opts.destination,
                opts.size_mib,
                options=Options(opts.data, opts.whdload, opts.fast_softieee, fpu),
            )
        elif opts.action == "prepare":
            prepare(
                opts.archive,
                opts.profile,
                opts.destination,
                Options(softieee=opts.fast_softieee),
            )


if __name__ == "__main__":
    main()
