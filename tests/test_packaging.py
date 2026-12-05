"""The installer build's checks that run without building (packaging/build.py)."""

import importlib.util
import struct
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def build():
    spec = importlib.util.spec_from_file_location("najizni_build", ROOT / "packaging" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pe(signed: bool, pe32_plus: bool = True) -> bytes:
    """A minimal PE header with an empty or filled security directory."""
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x80 + 24, 0x20B if pe32_plus else 0x10B)
    directories = 0x80 + 24 + (112 if pe32_plus else 96)
    struct.pack_into("<II", data, directories + 32, 0x300 if signed else 0, 0x100 if signed else 0)
    return bytes(data)


def test_reads_whether_a_program_is_signed(build):
    assert build.pe_signed(_pe(True))
    assert build.pe_signed(_pe(True, pe32_plus=False))
    assert not build.pe_signed(_pe(False))
    assert not build.pe_signed(b"not a program")


def test_build_fails_if_the_window_program_lost_its_signature(build, tmp_path):
    good, bad = tmp_path / "good.zip", tmp_path / "bad.zip"
    for path, signed in ((good, True), (bad, False)):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("flet/flet.exe", _pe(signed))
    build.check_window_program_signed(good)
    with pytest.raises(SystemExit, match="not signed"):
        build.check_window_program_signed(bad)


def test_najizni_exe_gets_its_version_details(build, tmp_path, monkeypatch):
    monkeypatch.setattr(build, "BUILD", tmp_path)
    path = build.windows_version_file("0.7.1")
    text = path.read_text(encoding="utf-8")
    assert "filevers=(0, 7, 1, 0)" in text and "'ProductName', 'Najizni'" in text
    if importlib.util.find_spec("PyInstaller") and importlib.util.find_spec("pefile"):
        from PyInstaller import compat

        # versioninfo imports win32api, which only exists on Windows; parsing needs none of it.
        monkeypatch.setattr(compat, "win32api", getattr(compat, "win32api", None), raising=False)
        from PyInstaller.utils.win32 import versioninfo

        info = versioninfo.load_version_info_from_text_file(str(path))
        assert info.ffi.fileVersionMS == 7  # 0 << 16 | 7
