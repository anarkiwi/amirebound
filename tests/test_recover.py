"""Round-trip a private partition and decode synthetic WHDLoad metadata."""

import hashlib
import json
import struct

import pytest

from disk import create_disk
from recover import main, recover, slave_header


def test_recovery(tmp_path):
    system = tmp_path / "sys"
    system.mkdir()
    data = tmp_path / "data"
    folder = data / "Games"
    folder.mkdir(parents=True)
    header = struct.pack(
        ">4s8sHHI12xiHHHH",
        b"\x70\xffNu",
        b"WHDLOADS",
        16,
        48,
        524288,
        -1048576,
        44,
        0,
        0,
        50,
    )
    blob = b"prefix" + header + b"Title\0kick34005.A500\0"
    (folder / "Example.Slave").write_bytes(blob)
    (folder / "Sample").write_bytes(b"data")
    image = tmp_path / "image.img"
    create_disk(system, image, 310, data=data)
    output = tmp_path / "extracted"
    main([str(image), str(output)])
    entry, other = map(
        json.loads, (output / "inventory.jsonl").read_text("utf-8").splitlines()
    )
    assert entry["path"] == "Games/Example.Slave"
    assert entry["sha256"] == hashlib.sha256(blob).hexdigest()
    assert entry["slave"] == {
        "version": 16,
        "flags": 48,
        "chip": 524288,
        "aga": True,
        "cpu020": True,
        "expansion": -1048576,
        "title": "Title",
        "kickstart": "kick34005.A500",
    }
    assert (output / "data" / entry["path"]).read_bytes() == blob
    assert (output / "data/Games/Sample.uaem").is_file()
    assert other["size"] == 4
    with pytest.raises(FileExistsError):
        recover(image, output)


def test_invalid_headers():
    assert slave_header(b"invalid") is None
    assert slave_header(b"\x70\xffNuWHDLOADS") is None


def test_missing_partition(tmp_path):
    system = tmp_path / "sys"
    system.mkdir()
    image = tmp_path / "test.img"
    create_disk(system, image, 310)
    with pytest.raises(OSError, match="partition"):
        recover(image, tmp_path / "failed", "missing")
    assert set(tmp_path.iterdir()) == {image, system}
