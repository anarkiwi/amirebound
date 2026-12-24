"""Prepare private Amiga installation kits and pack installed systems."""

import argparse
import hashlib
import io
import shutil
import tempfile
import zipfile
from pathlib import Path

import lhafile
from tqdm import tqdm

from disk import create_disk
from media import prepare_media

BASE = ("os/3.2/AmigaOS-3.2-full.lha", "os/3.2/AmigaOS-3.2.3.lha")
FURIA = "hardware/furia/ft_140304.lha"
SLIP = "software/network/slip/tf3xxx_slip.zip"
KEY = "licenses/ibrowse/IBrowse25Key"
ROADSHOW = "software/network/roadshow/Roadshow.lha"
MMULIB = "software/system/mmulib/MMULib.lha"
SOFTIEEE = "software/system/softieee/SoftIEEE.lha"
INSTALLERS = {
    "cd32-tf360": (
        "software/network/roadshow/Roadshow-reg.lha",
        "software/libraries/amissl/AmiSSL-5.8-OS3.lha",
        "software/applications/ibrowse/IBrowse2.5.8-020+.lha",
    ),
    "cd32-tf360-updated": (
        ROADSHOW,
        "software/libraries/amissl/AmiSSL-v5-OS3.lha",
        "software/applications/ibrowse/IBrowse2.5.9-020+.lha",
    ),
    "cd32-tf360-ibrowse3": (
        ROADSHOW,
        "software/libraries/amissl/AmiSSL-6.2-OS3.lha",
        "software/applications/ibrowse/IBrowse3.1-OS3.lha",
    ),
}
MUI = "software/libraries/mui/MUI-5.0-20210831-os3.lha"
RECOVERED = "recovered/cd32-tf360/"
CPU = (
    "Libs/68060.library",
    "Libs/680x0.library",
    "Libs/mmu.library",
    "Libs/softieee.library",
    "SoftIEEE",
)
PROFILES = {
    "a600-furia": (*BASE, FURIA, "roms/a600/3.2.1/ks-321-600-uae.bin"),
    **{
        profile: (
            *BASE,
            SLIP,
            KEY,
            MUI,
            *packages,
            *(
                (MMULIB, SOFTIEEE)
                if ROADSHOW in packages
                else tuple(RECOVERED + p for p in CPU)
            ),
            "roms/cd32/3.2/ks-32-cd32-uae.bin",
        )
        for profile, packages in INSTALLERS.items()
    },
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


def cpu_files(archive, overlay, updated):
    if not updated:
        for name in CPU:
            write(overlay, name, (archive / RECOVERED / name).read_bytes())
        return
    with (archive / MMULIB).open("rb") as stream:
        package = lhafile.Lhafile(stream)
        for name in CPU:
            if name.startswith("Libs/"):
                write(overlay, name, package.read("MMULib/" + name))
    with (archive / SOFTIEEE).open("rb") as stream:
        write(overlay, "SoftIEEE", lhafile.Lhafile(stream).read("SoftIEEE/SoftIEEE"))


def accessories(archive, kit, profile):
    overlay = kit / "overlay"
    if profile == "a600-furia":
        with (archive / FURIA).open("rb") as stream:
            write(overlay, "C/FuriaTune", lhafile.Lhafile(stream).read("furiatune"))
        return
    for name in tqdm((MUI, *INSTALLERS[profile]), desc="Installers"):
        extract_installer(archive / name, kit / "installers")
    cpu_files(archive, overlay, MMULIB in PROFILES[profile])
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


def prepare(archive, profile, destination):
    if destination.exists():
        raise FileExistsError(destination)
    machine = profile.split("-")[0]
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        kit = Path(tmp) / "kit"
        kit.mkdir(mode=0o700)
        prepare_media(archive, kit, machine)
        accessories(archive, kit, profile)
        shutil.copyfile(archive / PROFILES[profile][-1], kit / "kickstart.rom")
        kit.rename(destination)


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("check", "prepare"):
        command = actions.add_parser(action)
        command.add_argument("profile", choices=PROFILES)
        command.add_argument("--archive", type=Path, default=Path("/archive"))
        if action == "prepare":
            command.add_argument("destination", type=Path)
    pack = actions.add_parser("pack")
    pack.add_argument("source", type=Path)
    pack.add_argument("output", type=Path)
    pack.add_argument("--overlay", type=Path)
    pack.add_argument("--size-mib", type=int, required=True)
    opts = parser.parse_args(args)
    if opts.action == "pack":
        if not (opts.source / "S/Startup-Sequence").is_file():
            parser.error("expected an installed system with S/Startup-Sequence")
        create_disk(opts.source, opts.output, opts.size_mib, opts.overlay)
    else:
        verify(opts.archive, opts.profile)
        if opts.action == "prepare":
            prepare(opts.archive, opts.profile, opts.destination)


if __name__ == "__main__":
    main()
