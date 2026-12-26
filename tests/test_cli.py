"""Exercise profile selection, integrity checks and publication."""

import hashlib
from unittest.mock import patch
from zipfile import ZipFile

import pytest

import amirebound as app


@pytest.mark.parametrize("profile", list(app.PROFILES))
def test_kit(tmp_path, profile):
    archive = tmp_path / "archive"
    lines = []
    for name in (*app.PROFILES[profile], app.UPDATE):
        app.write(archive, name, name.encode())
        if name == app.SLIP:
            with ZipFile(archive / name, "w") as package:
                package.writestr("amiga/cslip-sana2.lha", b"nested")
        if name == app.INDIVISION:
            with ZipFile(archive / name, "w") as package:
                for member in ("/tool", "/default.conf", ".info"):
                    package.writestr("IndiVision" + member, member)
        digest = hashlib.sha256((archive / name).read_bytes()).hexdigest()
        lines.append(f"{digest}  {name}\n")
    app.write(archive, "manifests/inputs.sha256", "".join(lines).encode())
    kit = tmp_path / "kit"
    args = ["prepare", profile, str(kit), "--archive", str(archive)]
    with patch("amirebound.prepare_media") as stage, patch(
        "amirebound.lhafile.Lhafile"
    ) as lha, patch("amirebound.Update") as update, patch(
        "amirebound.main_rom", return_value=b"rom"
    ) as rom:
        lha.return_value.namelist.side_effect = [[f"{n}/Install"] for n in range(6)]
        lha.return_value.read.side_effect = lambda name: name.encode()
        app.main(args)
        assert stage.call_args.args[2] == profile.split("-")[0]
        assert stage.call_args.args[3] == update.return_value
        assert (kit / "kickstart.rom").read_bytes() == b"rom"
        assert rom.call_args.args[3] is None
        if profile.startswith("a600"):
            assert (kit / "overlay/C/FuriaTune").read_bytes() == b"furiatune"
            config = kit / "overlay/Prefs/Env-Archive/IndivisionECSv2.conf"
            assert config.is_file() == (profile == "a600-furia-ecsv2")
            assert not (kit / "installers").exists()
        else:
            assert (
                kit / "overlay/Devs/Networks/slip.device"
            ).read_bytes() == b"slip/slip.device"
            assert (
                kit / "overlay/IBrowse/IBrowse25Key"
            ).read_bytes() == app.KEY.encode()
            assert (kit / "overlay/Devs/Internet/routes").read_text(
                "ascii"
            ) == "default 192.168.240.1\n"
            assert (
                kit / "overlay/Libs/softieee.library"
            ).read_bytes() == b"MMULib/Libs/softieee.library"
            assert (kit / "overlay/SoftIEEE").read_bytes() == b"SoftIEEE/SoftIEEE"
            lha.return_value.read.assert_any_call("Roadshow-1.15.lha")
            assert len(list((kit / "installers").glob("*/Install"))) == 6
        with pytest.raises(FileExistsError):
            app.main(args)
    (archive / app.BASE[0]).unlink()
    (archive / app.UPDATE).write_bytes(b"broken")
    with pytest.raises(ValueError, match="(?s)missing: .*checksum mismatch"):
        app.verify(archive, profile)
    app.write(archive, app.BASE[0], app.BASE[0].encode())
    app.verify(archive, profile, supplied=archive / "new.lha")


def test_install_members(tmp_path):
    """Directories copy recursively, files rename and absent members fail."""
    source, overlay = tmp_path / "drivers.zip", tmp_path / "overlay"
    with ZipFile(source, "w") as package:
        for name in ("Tool/run", "Tool/sub/a.conf", "Tool.info", "unused"):
            package.writestr(name, name)
    members = {"Tool": "System/Tool", "Tool/sub/a.conf": "Prefs/active.conf"}
    app.install_members(source, members, overlay)
    files = {
        p.relative_to(overlay).as_posix(): p.read_text("ascii")
        for p in overlay.rglob("*")
        if p.is_file()
    }
    assert files == {
        "System/Tool/run": "Tool/run",
        "System/Tool/sub/a.conf": "Tool/sub/a.conf",
        "Prefs/active.conf": "Tool/sub/a.conf",
    }
    with pytest.raises(KeyError):
        app.install_members(source, {"missing": "C/missing"}, overlay)


def test_traversal(tmp_path):
    package = tmp_path / "test.lha"
    package.touch()
    with patch("amirebound.lhafile.Lhafile") as reader:
        reader.return_value.namelist.return_value = ["../evil"]
        with pytest.raises(ValueError, match="unsafe"):
            app.extract_installer(package, tmp_path / "kit")


def test_pack(tmp_path):
    system = tmp_path / "sys"
    image = tmp_path / "disk.img"
    args = ["pack", str(system), str(image), "--size-mib", "768"]
    with pytest.raises(SystemExit):
        app.main(args)
    app.write(system, "S/Startup-Sequence", b"LoadWB\n")
    data = tmp_path / "collection"
    args.extend(["--data", str(data)])
    with pytest.raises(NotADirectoryError):
        app.main(args)
    assert not image.exists()
    data.mkdir()
    app.main(args)
    with image.open("rb") as disk:
        assert disk.read(4) == b"RDSK"


def test_whdload(tmp_path):
    source = tmp_path / "runtime"
    target = tmp_path / "overlay"
    app.write(source, "WHDLoad_dev.lha", b"fixture")
    app.write(source, "Kickstarts/kick34005.A500.RTB", b"table")
    app.write(source, "Kickstarts/kick34005.A500", b"rom")
    with patch("amirebound.lhafile.Lhafile") as package:
        package.return_value.read.side_effect = lambda name: name.encode()
        app.install_whdload(source, target)
    assert (target / "C/WHDLoad").read_bytes() == b"WHDLoad/C/WHDLoad"
    assert (target / "S/WHDLoad.prefs").read_bytes() == b"SavePath=state:Saves\n"
    assert (target / "Devs/Kickstarts/kick34005.A500").read_bytes() == b"rom"


def test_fast_softieee(tmp_path):
    archive, kit = tmp_path / "archive", tmp_path / "kit"
    library = tmp_path / "softieee.library"
    library.write_bytes(b"clean room")
    lines = []
    for name in (*app.PROFILES["cd32-tf360"], app.UPDATE):
        app.write(archive, name, b"input")
        lines.append(f"{hashlib.sha256(b'input').hexdigest()}  {name}\n")
    app.write(archive, "manifests/inputs.sha256", "".join(lines).encode())

    def vendor(_, staged, __):
        app.write(staged, "overlay/Libs/softieee.library", b"vendor")

    with patch("amirebound.prepare_media"), patch(
        "amirebound.accessories", vendor
    ), patch("amirebound.FAST_SOFTIEEE", library), patch("amirebound.Update"), patch(
        "amirebound.main_rom", return_value=b"rom"
    ):
        args = ["--archive", str(archive), "--fast-softieee"]
        app.main(["prepare", "cd32-tf360", str(kit), *args])
        with pytest.raises(SystemExit):
            app.main(["prepare", "a600-furia", str(tmp_path / "other"), *args])
    installed = kit / "overlay/Libs/softieee.library"
    assert installed.read_bytes() == b"clean room"


def test_fast_fpu(tmp_path):
    """The bundled emulator starts after SetPatch in place of the vendor one."""
    program, system = tmp_path / "FastFPU", tmp_path / "system"
    program.write_bytes(b"clean room")
    script = b"Version >NIL:\nSetPatch >NIL:\nMount\n"
    app.write(system, "S/Startup-Sequence", script)
    app.write(tmp_path, "Libs/softieee.library", b"vendor")
    app.write(tmp_path, "Libs/680x0.library", b"vendor")
    app.write(tmp_path, "SoftIEEE", b"vendor")
    app.replace_emulator(program, tmp_path)
    assert not (tmp_path / "Libs/softieee.library").exists()
    assert not (tmp_path / "SoftIEEE").exists()
    assert (tmp_path / "Libs/680x0.library").exists()
    assert (tmp_path / "C/FastFPU").read_bytes() == b"clean room"
    startup = system / "S/Startup-Sequence"
    app.start_emulator(startup)
    assert startup.read_bytes() == script.replace(b"Mount", b"C:FastFPU\nMount")
    startup.write_bytes(b"SetPatch QUIET\n")
    with pytest.raises(ValueError, match="SetPatch"):
        app.start_emulator(startup)


def test_fast_fpu_options(tmp_path):
    args = ["--archive", str(tmp_path), "--size-mib", "768", str(tmp_path / "out")]
    with patch("amirebound.verify"), patch("amirebound.build_image") as build:
        new = ["--update", "new.lha", "--rom", "chips"]
        app.main(["install", "cd32-tf360", "--fast-fpu", *new, *args])
        assert build.call_args.kwargs["options"].update.name == "new.lha"
        assert build.call_args.kwargs["options"].rom.name == "chips"
        assert build.call_args.kwargs["options"].fpu == app.FAST_FPU
        assert build.call_args.kwargs["options"].softieee is None
        app.main(["install", "cd32-tf360", "--fast-fpu", "--round-integers", *args])
        assert build.call_args.kwargs["options"].fpu == app.ROUNDING_FPU
        with pytest.raises(SystemExit):
            app.main(["install", "cd32-tf360", "--round-integers", *args])
        with pytest.raises(SystemExit):
            app.main(["install", "a600-furia", "--fast-fpu", *args])
        with pytest.raises(SystemExit):
            app.main(["install", "cd32-tf360", "--fast-fpu", "--fast-softieee", *args])
