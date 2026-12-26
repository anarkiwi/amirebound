"""Exercise CD32 package selection with synthetic installer directories."""

import pytest

import extras
from extras import CURRENT_MODULES, MODULE_CHECK, install_extras


def _populate(folder, files):
    for name in files.split():
        path = folder / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(name.encode("ascii"))


def test_cd32_install(tmp_path):
    system = tmp_path / "system"
    _populate(system, "Libs/version.library C/SetPatch System/Help.info")
    (system / "S").mkdir()
    (system / "S/User-Startup").write_bytes(b"S/User-Startup\n")
    (system / "S/Startup-Sequence").write_bytes(b"1\n" + MODULE_CHECK + b"\n2\n")
    installers = tmp_path / "installers"
    _populate(
        installers / "Roadshow-1.15/Workbench",
        """C/AddNetInterface Storage/NetInterfaces/CNet Devs/Internet/routes
        Devs/Networks/020/ppp-serial.device S/Network-Startup S/User-Startup
        Libs/usergroup.library Libs/bsdsocket.library Libs/020/bsdsocket.library""",
    )
    _populate(
        installers,
        """MUI.info MUI/Libs/muimaster.library MUI/Libs/mui/Newstring.mcc
        MUI/Libs/z.library MUI/Install-MUI AmiSSL.info""",
    )
    _populate(
        installers / "AmiSSL",
        """Libs/AmigaOS3/AmiSSL/68060/amissl_v41x.library
        Libs/AmigaOS3/AmiSSL/68020-40/amissl_v41x.library
        Libs/AmigaOS3/amisslmaster.library Certs/abc.0 Doc/AmiSSL.doc
        C/openssl.cnf C/AmigaOS3/OpenSSL""",
    )
    _populate(
        installers / "IBrowse3.1-OS3",
        """IBrowse history.txt ReadMe.html ReadMe.html.info
        Icons/IBrowseDrw.info Icons/IBrowse.info Icons/PluginsDrw.info
        Catalogs/test codecs/gif.codec codecs060fpu/gif.codec.spatch
        images/Anim info/logo ibcc/example protocols/http.protocol
        Anims/TransferAnimation.5 Anims/TransferAnimation.info
        javascript/javascript.library.020 javascript/javascript.library.020-060fpu
        mui/Newstring.mcc mui/NList.mcc""",
    )
    _populate(
        installers,
        """DCTelnet.info DCTelnet/DCTelnet DCTelnet/DCTelnet.info
        DCTelnet/SCIcons/quit.info DCTelnet/WBIcons/quit.info
        DCTelnet/Docs/DCTelnet.Guide DCTelnet/Devs/ibmcon.device
        DCTelnet/Fonts/HyperANSI/8 DCTelnet/Libs/xemvt340.library
        ReqToolsLib/reqtools.library""",
    )
    roadshow = installers / "Roadshow-1.15/Workbench/S/User-Startup"
    roadshow.write_bytes(b"If\n  Execute S:Network-Startup\nEndIf\n")
    install_extras(tmp_path, system)
    startup = (system / "S/User-Startup").read_bytes()
    assert startup.endswith(b"If\n  Run <>NIL: Execute S:Network-Startup\nEndIf\n")
    startup = (system / "S/Startup-Sequence").read_bytes()
    assert startup == b"1\n" + CURRENT_MODULES + b"\n2\n"
    for name in ("Devs/ibmcon.device", "Fonts/HyperANSI/8", "Libs/reqtools.library"):
        assert (system / name).is_file()
    assert "192.168.240.1 7777" in (system / "DCTelnet/Configure WiFi").read_text()
    icon = system / "DCTelnet/Configure WiFi.info"
    assert icon.read_bytes() == b"System/Help.info"
    assert (system / "C/SetPatch").is_file()
    assert (
        system / "Libs/bsdsocket.library"
    ).read_bytes() == b"Libs/020/bsdsocket.library"
    assert (system / "Devs/Networks/ppp-serial.device").is_file()
    assert not (system / "Devs/NetInterfaces/CNet").exists()
    assert (
        system / "MUI/Libs/mui/Newstring.mcc"
    ).read_bytes() == b"MUI/Libs/mui/Newstring.mcc"
    assert (system / "MUI/Libs/mui/NList.mcc").is_file()
    assert (system / "Libs/z.library").is_file()
    assert (
        system / "AmiSSL/Libs/AmiSSL/amissl_v41x.library"
    ).read_bytes() == b"Libs/AmigaOS3/AmiSSL/68060/amissl_v41x.library"
    assert (system / "AmiSSL/Certs/abc.0").is_file()
    assert (
        system / "IBrowse/javascript.library"
    ).read_bytes() == b"javascript/javascript.library.020"
    assert (system / "IBrowse/codecs/gif.codec").read_bytes() == b"codecs/gif.codec"
    assert (system / "IBrowse/Plugins").is_dir()
    assert (system / "IBrowse.info").read_bytes() == b"Icons/IBrowseDrw.info"
    startup = (system / "S/User-Startup").read_bytes()
    assert startup.startswith(b"S/User-Startup\n")
    assert startup.index(b"Assign MUI: SYS:MUI") < startup.index(b"MUI:PatchASL")
    assert b"Assign LIBS: AmiSSL:Libs ADD" in startup
    assert b"Assign HELP: LOCALE:Help MUI:Docs\n" in startup


def test_unknown_script(tmp_path):
    """A startup script from another release must not pass unchanged."""
    script = tmp_path / "Startup-Sequence"
    script.write_bytes(b"LoadWB\n")
    with pytest.raises(ValueError, match="expected"):
        extras.edit_script(script, MODULE_CHECK, CURRENT_MODULES)
