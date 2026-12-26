"""Update cards which are image files."""

import os
import shutil
from unittest.mock import patch

import pytest
from amitools.fs.DosType import DOS3
from amitools.fs.FSString import FSString

import sync
from disk import create_disk

USER = 513 * 2**20


def snapshot(card, start=0, end=None):
    """Read the parts of an image which are not zero, by position."""
    size = 2**20
    result = {}
    with card.open("rb") as stream:
        for at in range(start, end or card.stat().st_size, size):
            stream.seek(at)
            data = stream.read(size)
            if data.strip(b"\0"):
                result[at] = data
    return result


def fill(root, files):
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(content)


@pytest.fixture(name="card")
def make_card(tmp_path):
    fill(tmp_path / "system", {"Prefs/Env-Archive/Sys/def_drawer.info": b"icon"})
    fill(
        tmp_path / "old",
        {"Games/A/One/One.slave": b"1", "Games/A/Two/Two.slave": b"2" * 9000},
    )
    create_disk(tmp_path / "system", tmp_path / "card.img", 540, data=tmp_path / "old")
    return tmp_path / "card.img"


@pytest.fixture(name="new")
def make_new(tmp_path):
    fill(
        tmp_path / "new",
        {"Games/A/One/One.slave": b"new", "Demos/B/Big/data": os.urandom(3 * 2**20)},
    )
    return tmp_path / "new"


def edit(card, partition, name, content):
    """Write a file as a running Amiga would."""
    with card.open("r+b") as stream, sync.open_disk(card, stream) as disk:
        volume = sync.open_volume(disk, partition)
        if volume.get_path_name(FSString(name)):
            volume.delete(FSString(name))
        volume.write_file(content, FSString(name))
        volume.close()
        disk.rawblk.flush()


def user_exists(card):
    with card.open("rb") as stream:
        stream.seek(USER)
        return any(stream.read(4096))


def read(card):
    return sync.read_card(card)[0]


def run(card, data, backup, *options):
    sync.main([str(card), str(data), str(backup), *options])


def test_update(tmp_path, card, new, capsys):
    """Only user changes, and saves are copied first."""
    edit(card, "state", "Saves/One", b"score")
    before = snapshot(card)
    run(card, new, tmp_path / "backup")
    assert "Nothing was written" in capsys.readouterr().out
    assert snapshot(card) == before
    assert not (tmp_path / "backup").exists()
    run(card, new, tmp_path / "backup", "--write")
    kept = {at: data for at, data in before.items() if at < USER}
    assert snapshot(card, end=USER) == kept
    assert (tmp_path / "backup/state/data/Saves/One").read_bytes() == b"score"
    assert set(read(card)) == {
        "Demos.info",
        "Demos/B.info",
        "Demos/B/Big/data",
        "Games.info",
        "Games/A.info",
        "Games/A/One/One.slave",
    }
    with sync.open_disk(card) as disk:
        data = sync.open_volume(disk, "user").read_file(FSString("Demos/B/Big/data"))
    assert data == (new / "Demos/B/Big/data").read_bytes()
    capsys.readouterr()
    run(card, new, tmp_path / "again", "--write")
    assert "up to date" in capsys.readouterr().out
    assert not (tmp_path / "again").exists()


@pytest.mark.parametrize("name", ["Games/A/Mine", "Games/A/Two/Two.slave", "Mine"])
def test_foreign_files(tmp_path, card, new, name):
    """Added and edited files stop the update, or are saved."""
    edit(card, "user", name, b"my own")
    before = snapshot(card)
    with pytest.raises(SystemExit) as stop:
        run(card, new, tmp_path / "backup", "--write")
    assert stop.value.code == 1
    assert snapshot(card) == before
    run(card, new, tmp_path / "backup", "--write", "--discard")
    assert (tmp_path / "backup/user" / name).read_bytes() == b"my own"
    assert name not in read(card)


def test_compare():
    """Without a record, any file which differs may be the user's own."""
    present = {"Games/a": "1", "Games/b": "2", "Games/c": "3"}
    wanted = {"games/A": "1", "Games/b": "9", "Games/d": "4"}
    result = sync.compare(present, wanted)
    assert result == (["Games/d"], ["Games/b"], ["Games/c"], ["Games/b", "Games/c"])
    assert sync.compare(present, wanted, present)[3] == []


def test_moved_icon():
    """A snapshot of an icon's position is not an edit."""
    icon = bytearray(b"\xe3\x10" + bytes(98))
    before = sync.digest("a.info", bytes(icon))
    icon[58:66] = icon[78:86] = b"\1" * 8
    assert sync.digest("a.info", bytes(icon)) == before
    icon[90] = 1
    assert sync.digest("a.info", bytes(icon)) != before


def test_interrupted(tmp_path, card, new, capsys):
    """An interrupted update leaves no user volume, and can be repeated."""
    before = snapshot(card)
    with patch("sync.os.pread", side_effect=OSError("unplugged")):
        with pytest.raises(OSError, match="unplugged"):
            run(card, new, tmp_path / "first", "--write")
    assert snapshot(card, end=USER) == {k: v for k, v in before.items() if k < USER}
    assert not user_exists(card)
    run(card, new, tmp_path / "second", "--write")
    assert "did not finish" in capsys.readouterr().out
    assert "Demos/B/Big/data" in read(card)


def test_bad_card(tmp_path, card, new):
    """A card which returns other data than was written is reported."""
    real, calls = os.pread, []

    def flaky(descriptor, count, offset):
        calls.append(descriptor)
        data = real(descriptor, count, offset)
        return data if descriptor == calls[0] else bytes(len(data))

    with patch("sync.os.pread", flaky), pytest.raises(OSError, match="other data"):
        run(card, new, tmp_path / "backup", "--write")
    assert not user_exists(card)


def test_too_large(tmp_path, card):
    """A collection which does not fit leaves the card alone."""
    data = tmp_path / "large"
    fill(data, {"Games/A/One/data": b"1"})
    with (data / "Games/A/One/data").open("wb") as stream:
        stream.truncate(40 * 2**20)
    before = snapshot(card)
    with pytest.raises(Exception):
        run(card, data, tmp_path / "backup", "--write", "--discard")
    assert snapshot(card) == before


def test_other_cards(tmp_path, card, new):
    """Cards with another layout are refused."""
    empty = tmp_path / "empty.img"
    empty.write_bytes(bytes(2**20))
    with pytest.raises(SystemExit):
        run(empty, new, tmp_path / "backup", "--write")
    copy = tmp_path / "copy.img"
    shutil.copy(card, copy)
    with copy.open("r+b") as stream, sync.open_disk(copy, stream) as disk:
        sync.create_volume(sync.device(disk, "system"), "other", DOS3).close()
        disk.rawblk.flush()
    before = snapshot(copy)
    with pytest.raises(SystemExit):
        run(copy, new, tmp_path / "backup", "--write")
    assert snapshot(copy) == before
