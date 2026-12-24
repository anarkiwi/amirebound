"""Stage English AmigaOS floppy images from the licensed distributions."""

from contextlib import closing
from io import BytesIO
from pathlib import Path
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
UPDATE = (
    "4ColorIcons3.2",
    "Classes3.2.3",
    "DiskDoctor3.2.3",
    "Extras3.2.3",
    "Locale3.2.3-EN",
    "Update3.2.3",
)


def _stage(source: Path, work: Path, machine: str) -> None:
    """Extract a fixed set of disks, preserving the distribution filenames."""
    with tqdm(
        total=len(BASE) + len(UPDATE) + 2, desc="AmigaOS", unit="disk"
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
        update = work / "3.2.3"
        update.mkdir(mode=0o700)
        with (source / "AmigaOS-3.2.3.lha").open("rb") as stream:
            package = lhafile.Lhafile(stream)
            for name in (*UPDATE, f"Modules{machine}_3.2.3"):
                disk = update / f"{name}.adf"
                disk.write_bytes(package.read(f"Update3.2.3/ADFs/{disk.name}"))
                progress.update()


def prepare_media(archive: Path, destination: Path, machine: str) -> None:
    """Populate new 3.2 and 3.2.3 subdirectories for an a600 or cd32."""
    if machine not in ("a600", "cd32"):
        raise ValueError(f"Unsupported machine {machine!r}")
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    for version in ("3.2", "3.2.3"):
        path = destination / version
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    with TemporaryDirectory(dir=destination) as temp:
        work = Path(temp)
        _stage(archive / "os/3.2", work, machine.upper())
        for folder in work.iterdir():
            folder.rename(destination / folder.name)
