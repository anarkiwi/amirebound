"""Merge WHDLoad titles from backups and archives, then select them by platform."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tomllib
import zipfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

import lhafile
import zstandard
from amitools.fs import DosType
from amitools.fs.blkdev.RawBlockDevice import RawBlockDevice
from amitools.fs.rdb.RDisk import RDisk
from tqdm import tqdm

from recover import recover, slave_header

CATALOG = "catalog.jsonl"
PLATFORMS = Path(__file__).with_name("platforms.toml")
SIDECAR = ".uaem"
UNHASHED = (".info", SIDECAR)
NAME_LIMIT = 30
VERSION = re.compile(r"\bv(?:ersion)?[ .:]*(\d+(?:\.\d+)*)", re.IGNORECASE)
PFS = (DosType.PFS1, DosType.PFS2, DosType.PFS3, DosType.PDS3)


def normalize(name):
    return "".join(filter(str.isalnum, name.lower()))


class Tree:
    """An extracted directory. Names of empty directories end with a slash."""

    def __init__(self, root, decode=str):
        self.files = {}
        for folder, folders, files in os.walk(root):
            for name in files:
                path = Path(folder, name)
                self.files[decode(path.relative_to(root).as_posix())] = path
            if not folders and not files and Path(folder) != root:
                path = Path(folder)
                self.files[decode(path.relative_to(root).as_posix()) + "/"] = path

    def names(self):
        return list(self.files)

    def read(self, wanted):
        for name in sorted(wanted):
            yield name, b"" if name.endswith("/") else self.files[name].read_bytes()


class Package:
    """A zip or LhA archive."""

    def __init__(self, reader):
        self.reader = reader

    def names(self):
        return self.reader.namelist()

    def read(self, wanted):
        for name in self.names():
            if name in wanted:
                yield name, b"" if name.endswith("/") else self.reader.read(name)


class Tar:
    """A tar archive, read as a stream because compressed ones cannot seek."""

    def __init__(self, path):
        self.path = path

    def _members(self):
        with self.path.open("rb") as raw:
            if self.path.suffix in (".zst", ".tzst"):
                stream, mode = zstandard.ZstdDecompressor().stream_reader(raw), "r|"
            else:
                stream, mode = raw, "r|*"
            with tarfile.open(fileobj=stream, mode=mode) as archive:
                for member in archive:
                    if member.isfile() or member.isdir():
                        yield member.name + "/" * member.isdir(), archive, member

    def names(self):
        members = tqdm(self._members(), desc=f"Indexing {self.path.name}", unit="entry")
        return [name for name, _, _ in members]

    def read(self, wanted):
        for name, archive, member in self._members():
            if name in wanted:
                stream = archive.extractfile(member)
                yield name, stream.read() if stream else b""


def _unescape(name):
    """Undo the FS-UAE host filename encoding."""
    return re.sub("%([0-9a-fA-F]{2})", lambda m: chr(int(m[1], 16)), name)


def _copy_disk(image, output, size):
    """Copy the start of a disk image, leaving zero blocks sparse."""
    with image.open("rb") as source, output.open("xb") as target:
        with tqdm(
            total=size, desc="Copying disk", unit="B", unit_scale=True
        ) as progress:
            while progress.n < size and (
                block := source.read(min(1 << 20, size - progress.n))
            ):
                if block.count(0) == len(block):
                    target.seek(len(block), os.SEEK_CUR)
                else:
                    target.write(block)
                progress.update(len(block))
        target.truncate(size)


@contextmanager
def _disk(path, read_only=True):
    raw = RawBlockDevice(str(path), read_only=read_only)
    raw.open()
    try:
        disk = RDisk(raw)
        if not disk.open():
            raise ValueError(f"No Amiga partition table: {path}")
        yield disk
    finally:
        raw.close()


def _extract_pfs(image, names, size, output):
    """Extract with hst-imager, which only accepts the PFS tag for PFS3 volumes."""
    copy = output.parent / "disk.img"
    _copy_disk(image, copy, size)
    with _disk(copy, read_only=False) as disk:
        for part in disk.parts:
            if part.part_blk.dos_env.dos_type == DosType.PDS3:
                part.part_blk.dos_env.dos_type = DosType.PFS3
                part.write()
    for name in names:
        (output / name).mkdir(parents=True)
        source = f"{copy}/rdb/{name}"
        options = ("--recursive", "--uaemetadata", "UaeMetafile", "--quiet")
        command = ("hst.imager", "fs", "copy", source, str(output / name), *options)
        subprocess.run(command, check=True)
    copy.unlink()


@contextmanager
def _image(path):
    with _disk(path) as disk:
        kinds = {
            str(p.get_drive_name()): p.part_blk.dos_env.dos_type for p in disk.parts
        }
        size = disk.get_logical_blocks() * disk.block_bytes
    pfs = [name for name, kind in kinds.items() if kind in PFS]
    ffs = [name for name, kind in kinds.items() if DosType.is_valid(kind)]
    if unknown := kinds.keys() - {*pfs, *ffs}:
        tags = {name: DosType.num_to_tag_str(kinds[name]) for name in unknown}
        raise ValueError(f"Unsupported filesystems in {path}: {tags}")
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "partitions/root"
        root.mkdir(parents=True)
        for name in ffs:
            recovered = Path(tmp) / name
            recover(path, recovered, name)
            (recovered / "data").rename(root / name)
        if pfs:
            _extract_pfs(path, pfs, size, root)
        yield Tree(root, _unescape if pfs else str)


@contextmanager
def open_source(path):
    """Open a directory, archive or partitioned disk image as named members."""
    if path.is_dir():
        yield Tree(path)
    elif ".tar" in path.suffixes or path.suffix in (".tgz", ".tzst"):
        yield Tar(path)
    elif path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as reader:
            yield Package(reader)
    elif path.suffix.lower() in (".lha", ".lzh"):
        with path.open("rb") as stream:
            yield Package(lhafile.Lhafile(stream))
    else:
        with _image(path) as tree:
            yield tree


def complete(name):
    """Restore a slave suffix cut off by the filename limit of older filesystems."""
    stem = name.removesuffix(SIDECAR)
    leaf = PurePosixPath(stem).name
    cut = re.search(r"\.sl(?:av?)?$", leaf, re.IGNORECASE)
    if not cut or len(leaf) != NAME_LIMIT:
        return name
    return stem + ".slave"[len(cut[0]) :] + name[len(stem) :]


def find_titles(names):
    """Map member names to the outermost drawer holding a WHDLoad slave.

    The drawer's icon belongs to its title. Members outside any title are omitted.
    """
    drawers = {
        str(PurePosixPath(name).parent)
        for name in names
        if name.lower().endswith(".slave")
    } - {"."}
    lowered = {drawer.lower(): drawer for drawer in drawers}
    owners = {}
    for name in names:
        path = PurePosixPath(name)
        if name.startswith("/") or ".." in path.parts:
            raise ValueError(f"Unsafe name: {name!r}")
        for parent in reversed(path.parents):
            if str(parent) in drawers:
                owners[name] = str(parent)
                break
        else:
            icon = name.lower().removesuffix(SIDECAR)
            if icon.endswith(".info") and icon[:-5] in lowered:
                owners[name] = lowered[icon[:-5]]
    return owners


def _title(drawer, members, source):
    """Describe a title. Icons and dates do not distinguish otherwise equal copies."""
    base = len(drawer) + 1
    content = sorted(
        (name[base:].lower(), hashlib.sha256(data).hexdigest())
        for name, data in members.items()
        if not name.lower().endswith(UNHASHED) and not name.endswith("/")
    )
    slaves = []
    for name, data in sorted(members.items()):
        if name.lower().endswith(".slave"):
            header = slave_header(data) or {}
            slaves.append({"file": name[base:], **header})
    path = PurePosixPath(drawer)
    demo = any("demos" in part.lower() for part in path.parts[:-1])
    return {
        "id": hashlib.sha256(json.dumps(content).encode()).hexdigest()[:16],
        "name": path.name,
        "kind": "Demos" if demo else "Games",
        "size": sum(map(len, members.values())),
        "slaves": slaves,
        "sources": [[source, drawer]],
    }


def _archive(title):
    return f"titles/{normalize(title['name'])}-{title['id']}.zip"


def _store(collection, title, drawer, members):
    target = collection / _archive(title)
    partial = target.with_suffix(".tmp")
    prefix = len(drawer) - len(title["name"])
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as package:
        for name, data in sorted(members.items()):
            package.writestr(zipfile.ZipInfo(name[prefix:]), data, zipfile.ZIP_DEFLATED)
    partial.replace(target)


def load_catalog(collection):
    path = collection / CATALOG
    if not path.exists():
        return {}
    records = map(json.loads, path.read_text("utf-8").splitlines())
    return {record["id"]: record for record in records}


def _save_catalog(collection, catalog):
    partial = collection / (CATALOG + ".tmp")
    records = sorted(catalog.values(), key=lambda t: (normalize(t["name"]), t["id"]))
    partial.write_text("".join(json.dumps(r) + "\n" for r in records), "utf-8")
    partial.replace(collection / CATALOG)


def add_source(collection, label, source):
    """Add the titles of one open source and return its statistics."""
    (collection / "titles").mkdir(parents=True, exist_ok=True)
    catalog = load_catalog(collection)
    names = source.names()
    owners = find_titles([complete(name) for name in names])
    wanted = {name for name in names if complete(name) in owners}
    pending = Counter(owners.values())
    titles = defaultdict(dict)
    stats = Counter(titles=len(pending))
    for name, data in tqdm(
        source.read(wanted), desc=label, total=len(wanted), unit="file"
    ):
        name = complete(name)
        drawer = owners[name]
        titles[drawer][name] = data
        pending[drawer] -= 1
        if pending[drawer]:
            continue
        members = titles.pop(drawer)
        title = _title(drawer, members, label)
        if title["id"] not in catalog:
            _store(collection, title, drawer, members)
            catalog[title["id"]] = title
            stats["added"] += 1
        elif [label, drawer] not in catalog[title["id"]]["sources"]:
            catalog[title["id"]]["sources"].append([label, drawer])
            stats["duplicates"] += 1
    if titles:
        raise ValueError(f"Incomplete titles in {label}: {sorted(titles)}")
    _save_catalog(collection, catalog)
    return {**stats, "files_outside_titles": _outside(names, wanted)}


def _outside(names, wanted):
    """Count the files which belong to no title by their top two folders."""
    others = Counter(
        "/".join(PurePosixPath(name).parts[:2])
        for name in names
        if name not in wanted
        and not name.lower().endswith(UNHASHED)
        and not name.endswith("/")
    )
    return dict(others.most_common())


def _kickstart(name):
    return name.lower().removeprefix("kick")


def obstacles(slave, platform, kickstarts=None):
    """List the documented requirements of a slave which the platform lacks."""
    if "chip" not in slave:
        return ["unreadable slave"]
    found = []
    if slave["aga"] and not platform["aga"]:
        found.append("needs AGA")
    if slave["chip"] > platform["chip_kib"] << 10:
        found.append(f"needs {slave['chip'] >> 10} KiB chip RAM")
    if slave.get("expansion", 0) > platform["fast_kib"] << 10:
        found.append(f"needs {slave['expansion'] >> 10} KiB fast RAM")
    options = [k["name"] for k in slave.get("kickstart_options", ())]
    if name := slave.get("kickstart"):
        options.append(name)
    if kickstarts is not None and options:
        if not kickstarts.intersection(map(_kickstart, options)):
            found.append(f"needs Kickstart {' or '.join(options)}")
    return found


def _version(title):
    versions = [VERSION.findall(s.get("info", "")) for s in title["slaves"]]
    numbers = [tuple(map(int, v.split("."))) for found in versions for v in found]
    return max(numbers, default=())


def choose(catalog, platform, kickstarts=None, prefer=None):
    """Pick the newest playable copy of each title, and explain the rest.

    The preferred source decides between copies of the same version.
    """

    def rank(title):
        origins = {source for source, _ in title["sources"]}
        return _version(title), prefer in origins, title["id"]

    families = defaultdict(list)
    for title in catalog.values():
        families[title["kind"], normalize(title["name"])].append(title)
    chosen, skipped = [], []
    for (kind, _), copies in sorted(families.items()):
        reasons, playable = set(), []
        for title in copies:
            problems = [obstacles(s, platform, kickstarts) for s in title["slaves"]]
            if all(problems):
                reasons.update(reason for found in problems for reason in found)
            else:
                playable.append(title)
        if playable:
            chosen.append(max(playable, key=rank))
        else:
            name = copies[0]["name"]
            skipped.append({"name": name, "kind": kind, "reasons": sorted(reasons)})
    return chosen, skipped


def export(collection, chosen, output):
    """Unpack titles into the drawers of a data partition."""
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "data"
        (root / "Saves").mkdir(parents=True)
        for title in tqdm(chosen, desc="Exporting", unit="title"):
            initial = title["name"][0].upper()
            letter = initial if "A" <= initial <= "Z" else "0_9"
            with zipfile.ZipFile(collection / _archive(title)) as package:
                for name in package.namelist():
                    path = root / title["kind"] / letter / name
                    if name.endswith("/"):
                        path.mkdir(parents=True, exist_ok=True)
                        continue
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(package.read(name))
        root.rename(output)


def select(collection, platform, output, kickstarts=None, prefer=None):
    if output.exists():
        raise FileExistsError(output)
    with PLATFORMS.open("rb") as stream:
        spec = tomllib.load(stream)[platform]
    roms = None
    if kickstarts is not None:
        tables = kickstarts.glob("*.[Rr][Tt][Bb]")
        roms = {_kickstart(t.stem) for t in tables if t.with_suffix("").is_file()}
    chosen, skipped = choose(load_catalog(collection), spec, roms, prefer)
    report = {
        "platform": {"name": platform, **spec},
        "bytes": sum(title["size"] for title in chosen),
        "selected": [
            {k: title[k] for k in ("name", "kind", "id", "sources")} for title in chosen
        ],
        "skipped": skipped,
    }
    export(collection, chosen, output)
    output.with_name(output.name + ".json").write_text(
        json.dumps(report, indent=1), "utf-8"
    )
    return report


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    add = actions.add_parser("import", help="add sources to a collection")
    add.add_argument("collection", type=Path)
    add.add_argument("sources", type=Path, nargs="+")
    pick = actions.add_parser("select", help="unpack the titles a platform can run")
    pick.add_argument("collection", type=Path)
    pick.add_argument("platform")
    pick.add_argument("output", type=Path)
    pick.add_argument("--kickstarts", type=Path)
    pick.add_argument("--prefer", help="source to use when versions are equal")
    opts = parser.parse_args(args)
    if opts.action == "import":
        for path in opts.sources:
            with open_source(path) as source:
                stats = add_source(opts.collection, path.name, source)
            print(json.dumps({"source": path.name, **stats}, indent=1))
        return
    report = select(
        opts.collection, opts.platform, opts.output, opts.kickstarts, opts.prefer
    )
    reasons = Counter(r for s in report["skipped"] for r in s["reasons"])
    summary = {
        "selected": Counter(t["kind"] for t in report["selected"]),
        "bytes": report["bytes"],
        "skipped": len(report["skipped"]),
        "reasons": dict(reasons.most_common()),
    }
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
