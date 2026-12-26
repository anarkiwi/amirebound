"""Stage English AmigaOS floppy images from the licensed distributions."""

import hashlib
import re
from contextlib import closing
from io import BytesIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

import lhafile
import pycdlib
from tqdm import tqdm

BASE = (
    "Backdrops3.2",
    "Classes3.2",
    "DiskDoctor",
    "Extras3.2",
    "Fonts",
    "GlowIcons3.2",
    "HDSetup3.2",
    "Install3.2",
    "Locale",
    "Locale-EN",
    "MMULibs",
    "Storage3.2",
    "Workbench3.2",
)
RELEASE = re.compile(r"_?\d+\.\d+\.\d+")
REQUIRED = {"Classes", "Locale-EN", "Update"}
UPDATE = "os/3.2/AmigaOS-3.2.3.lha"


def verify_files(archive, names, label="Inputs"):
    """Compare private inputs with the digests in the archive manifest."""
    manifest = archive / "manifests/inputs.sha256"
    hashes = {
        name: digest
        for digest, name in (
            line.split("  ", 1) for line in manifest.read_text().splitlines()
        )
    }
    errors = []
    for name in tqdm(names, desc=label, unit="file"):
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


class Update:
    """A cumulative AmigaOS update as published, for any release."""

    def __init__(self, path: Path):
        with path.open("rb") as stream:
            self.package = lhafile.Lhafile(BytesIO(stream.read()))
        self.names = self.package.namelist()
        folders = {
            match[1]
            for match in map(re.compile(r"Update(\d+\.\d+\.\d+)/").match, self.names)
            if match
        }
        if len(folders) != 1:
            raise ValueError(f"not an AmigaOS update: {path}")
        self.version = folders.pop()

    def read(self, name: str) -> bytes | None:
        """Read a file by its path in the update, if there is one."""
        path = f"Update{self.version}/{name}"
        return self.package.read(path) if path in self.names else None

    def disks(self, machine: str) -> dict[str, bytes]:
        """Read the English disks, and the modules of one machine."""
        result = {}
        for path in map(PurePosixPath, self.names):
            if path.parent.name != "ADFs" or path.suffix != ".adf":
                continue
            name = RELEASE.sub("", path.stem)
            if name.startswith("Modules") and name != f"Modules{machine}":
                continue
            if name.startswith("Locale") and name != "Locale-EN":
                continue
            result[path.stem] = self.package.read(str(path))
        found = {RELEASE.sub("", name) for name in result}
        missing = (REQUIRED | {f"Modules{machine}"}) - found
        if missing:
            raise ValueError(f"no {sorted(missing)} in update {self.version}")
        return result

    def rom(self, machine: str) -> bytes | None:
        """Read the ROM of a machine, if the update has it."""
        for path in map(PurePosixPath, self.names):
            if path.parent.name == "ROMs" and path.suffix == ".rom":
                if machine in path.name:
                    return self.package.read(str(path))
        return None


def _stage(source: Path, update: Update, work: Path, machine: str) -> None:
    """Extract the disks, preserving the distribution filenames."""
    disks = update.disks(machine)
    with tqdm(
        total=len(BASE) + len(disks) + 1, desc="AmigaOS", unit="disk"
    ) as progress:
        base = work / "3.2"
        base.mkdir(mode=0o700)
        with (source / "AmigaOS-3.2-full.lha").open("rb") as stream, closing(
            pycdlib.PyCdlib()
        ) as iso:
            iso.open_fp(BytesIO(lhafile.Lhafile(stream).read("AmigaOS3.2CD.iso")))
            for name in (*BASE, f"Modules{machine}_3.2"):
                with (base / f"{name}.adf").open("xb") as disk:
                    iso.get_file_from_iso_fp(disk, iso_path=f"/ADF/{name}.adf;1")
                progress.update()
        folder = work / update.version
        folder.mkdir(mode=0o700)
        for name, data in disks.items():
            (folder / f"{name}.adf").write_bytes(data)
            progress.update()


def prepare_media(
    archive: Path, destination: Path, machine: str, update: Update
) -> None:
    """Populate new 3.2 and update subdirectories for an a600 or cd32."""
    if machine not in ("a600", "cd32"):
        raise ValueError(f"Unsupported machine {machine!r}")
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    for version in ("3.2", update.version):
        path = destination / version
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    with TemporaryDirectory(dir=destination) as temp:
        work = Path(temp)
        _stage(archive / "os/3.2", update, work, machine.upper())
        for folder in work.iterdir():
            folder.rename(destination / folder.name)
