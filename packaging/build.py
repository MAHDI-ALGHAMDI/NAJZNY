"""Build the Najizni app and its installer for this system.

    pip install . -r packaging/requirements.txt
    python packaging/build.py                 # app + installer
    python packaging/build.py --app-only      # skip the installer

Results in dist/:
* Windows: dist/Najizni/ (the app) and Najizni-Setup-<version>.exe
* macOS:   dist/Najizni.app and Najizni-<version>-arm64.dmg
* Linux:   dist/Najizni/ and a .tar.gz (to check the build; not published)

Steps: draw the icons, bundle the Flet window program so the first start
needs no internet (on Windows unchanged, so it keeps Flet's signature; on
macOS with Najizni's name and icon), run PyInstaller, then make the
installer (Inno Setup on Windows, hdiutil on macOS). Najizni itself is
unsigned for now: see docs/install.md for the first-open warning.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
IS_WIN, IS_MAC = sys.platform == "win32", sys.platform == "darwin"


def version() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from najizni import __version__

    return __version__


def step(text: str) -> None:
    print(f"\n== {text}", flush=True)


def make_icons() -> Path:
    sys.path.insert(0, str(HERE))
    import make_icons

    out = BUILD / "icons"
    make_icons.main(out)
    return out


def pe_signed(data: bytes) -> bool:
    """True if a Windows executable or DLL carries an Authenticode signature.

    Reads the PE header's security directory; it does not check the
    signature itself (Windows does that when it starts the program).
    """
    if data[:2] != b"MZ":
        return False
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return False
    magic = struct.unpack_from("<H", data, pe + 24)[0]
    directories = pe + 24 + (96 if magic == 0x10B else 112)
    _offset, size = struct.unpack_from("<II", data, directories + 4 * 8)
    return size > 0


def check_window_program_signed(archive: Path) -> None:
    """Windows' Smart App Control blocks an unsigned window program, so it must keep Flet's signature."""
    with zipfile.ZipFile(archive) as z:
        exes = [n for n in z.namelist() if n.lower().endswith("/flet.exe")]
        if not exes:
            raise SystemExit(f"{archive.name} holds no flet.exe")
        if not pe_signed(z.read(exes[0])):
            raise SystemExit(f"{exes[0]} in {archive.name} is not signed: Windows would block it.")
    print(f"{exes[0]} keeps its signature")


def windows_version_file(ver: str) -> Path:
    """Version details shown in Najizni.exe's Properties (a PyInstaller version file)."""
    parts = [int(p) for p in re.findall(r"\d+", ver)[:3]]
    nums = tuple(parts + [0] * (4 - len(parts)))
    strings = {"CompanyName": "Najizni", "FileDescription": "Najizni", "FileVersion": ver,
               "InternalName": "Najizni", "LegalCopyright": "MIT License",
               "OriginalFilename": "Najizni.exe", "ProductName": "Najizni", "ProductVersion": ver}
    table = ",\n".join(f"        StringStruct({k!r}, {v!r})" for k, v in strings.items())
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
{table}])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    path = BUILD / "version_info.txt"
    path.write_text(text, encoding="utf-8")
    return path


def prepare_window_program(icons: Path, ver: str) -> None:
    """Bundle the Flet window program, so the first start needs no internet.

    On Windows it is bundled exactly as Flet signed it: changing its name or
    icon removes the signature, and Smart App Control then blocks it
    (WinError 4551). Najizni sets the window's icon and title itself.
    On macOS it gets Najizni's name and icon and an ad-hoc signature.
    """
    import flet_cli.__pyinstaller.config as hook_config
    from flet_cli.__pyinstaller.utils import (
        copy_flet_bin,
        get_client_archive_name,
        stage_client_archive,
    )

    temp = copy_flet_bin()  # downloads the client on the first build
    if temp is None:
        raise SystemExit("Could not get the Flet window program.")
    if IS_MAC:
        from flet_cli.__pyinstaller.macos_utils import (
            sign_app_bundle,
            update_flet_view_icon,
            update_flet_view_version_info,
        )

        (name,) = os.listdir(temp)
        client = os.path.join(temp, name)
        update_flet_view_icon(client, str(icons / "najizni.icns"))
        client = update_flet_view_version_info(
            app_path=client, bundle_id="app.najizni.window", product_name="Najizni",
            product_version=ver, copyright="MIT License")
        sign_app_bundle(client)  # ad-hoc, required on Apple Silicon
    else:
        client = os.path.join(temp, "flet")
    archive = get_client_archive_name(client)
    if not archive:
        raise SystemExit("No Flet window program is built for this system.")
    hook_config.client_files = stage_client_archive(
        client, os.path.basename(client), archive, str(BUILD / "flet-client"))
    print("Bundling", ", ".join(Path(f).name for f in hook_config.client_files))
    if IS_WIN:
        check_window_program_signed(BUILD / "flet-client" / archive)
    shutil.rmtree(temp, ignore_errors=True)


def window_icon(icons: Path) -> None:
    """The window's icon on Windows (the taskbar shows it), bundled with the app's assets."""
    shutil.copyfile(icons / "najizni.ico", ROOT / "src" / "najizni" / "ui" / "assets" / "najizni.ico")


def run_pyinstaller(icons: Path, ver: str, version_file: Path | None) -> Path:
    import PyInstaller.__main__

    os.environ["NAJIZNI_ICON_DIR"] = str(icons)
    os.environ["NAJIZNI_VERSION"] = ver
    if version_file:
        os.environ["NAJIZNI_VERSION_FILE"] = str(version_file)
    PyInstaller.__main__.run([str(HERE / "najizni.spec"), "--noconfirm", "--clean",
                              "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller")])
    app = DIST / ("Najizni.app" if IS_MAC else "Najizni")
    if not app.exists():
        raise SystemExit(f"PyInstaller did not produce {app}")
    return app


def app_executable(app: Path) -> Path:
    if IS_MAC:
        return app / "Contents" / "MacOS" / "Najizni"
    return app / ("Najizni.exe" if IS_WIN else "Najizni")


def find_iscc() -> str:
    """Inno Setup's compiler, in its own folder (where its Languages folder is).

    The install folders come first: on PATH there may be only a launcher,
    such as Chocolatey's, with no Languages folder beside it.
    """
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.environ.get("LOCALAPPDATA", "") + r"\Programs"):
        if base and Path(base, "Inno Setup 6", "ISCC.exe").is_file():
            return str(Path(base, "Inno Setup 6", "ISCC.exe"))
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return found
    raise SystemExit("Inno Setup 6.5+ is needed: winget install JRSoftware.InnoSetup")


def windows_installer(app: Path, icons: Path, ver: str) -> Path:
    iscc = find_iscc()
    defines = [f"/DAppVersion={ver}", f"/DSourceDir={app}", f"/DOutputDir={DIST}",
               f"/DIconFile={icons / 'najizni.ico'}"]
    if (Path(iscc).parent / "Languages" / "Arabic.isl").is_file():
        defines.append("/DWithArabic=1")
    else:
        message = (f"{iscc} has no Languages\\Arabic.isl (Inno Setup 6.5+ has it), "
                   "so the installer would be in English only.")
        if os.environ.get("GITHUB_ACTIONS"):
            raise SystemExit(message)  # the published installer must offer Arabic
        print("Warning: " + message)
    subprocess.run([iscc, "/Q", *defines, str(HERE / "windows" / "najizni.iss")], check=True)
    return DIST / f"Najizni-Setup-{ver}.exe"


def windows_portable(app: Path, ver: str) -> Path:
    """The app folder as a zip: unzip it anywhere and run Najizni.exe, no setup needed.

    For computers where Windows blocks the setup program itself (Smart App
    Control and Inno Setup's unsigned helper, Najizni-Setup-*.tmp).
    """
    out = DIST / f"Najizni-{ver}-windows-portable.zip"
    out.unlink(missing_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path in sorted(app.rglob("*")):
            if path.is_file():
                z.write(path, Path("Najizni") / path.relative_to(app))
    return out


def mac_dmg(app: Path, ver: str) -> Path:
    stage = BUILD / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    # ditto keeps the bundle's links and signature intact.
    subprocess.run(["ditto", str(app), str(stage / app.name)], check=True)
    (stage / "Applications").symlink_to("/Applications")
    arch = "arm64" if platform.machine() == "arm64" else platform.machine()
    dmg = DIST / f"Najizni-{ver}-{arch}.dmg"
    dmg.unlink(missing_ok=True)
    subprocess.run(["hdiutil", "create", "-volname", "Najizni", "-srcfolder", str(stage),
                    "-ov", "-format", "UDZO", str(dmg)], check=True)
    return dmg


def linux_archive(app: Path, ver: str) -> Path:
    out = DIST / f"Najizni-{ver}-linux-{platform.machine()}.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        tar.add(app, arcname="Najizni")
    return out


def size(path: Path) -> str:
    total = path.stat().st_size if path.is_file() else sum(
        f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())
    return f"{total / 1e6:,.0f} MB"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--app-only", action="store_true", help="build the app, not the installer")
    args = parser.parse_args(argv)

    ver = version()
    BUILD.mkdir(exist_ok=True)
    step(f"Najizni {ver} for {platform.system()} {platform.machine()}")
    step("Icons")
    icons = make_icons()
    window_icon(icons)
    step("Window program (Flet)")
    prepare_window_program(icons, ver)
    step("App (PyInstaller)")
    app = run_pyinstaller(icons, ver, windows_version_file(ver) if IS_WIN else None)
    print(f"{app}: {size(app)}")
    print(f"Executable: {app_executable(app)}")
    if args.app_only:
        return 0
    step("Installer")
    portable = None
    if IS_WIN:
        out = windows_installer(app, icons, ver)
        portable = windows_portable(app, ver)
        print(f"{portable}: {size(portable)}")
    elif IS_MAC:
        out = mac_dmg(app, ver)
    else:
        out = linux_archive(app, ver)
    print(f"{out}: {size(out)}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"installer={out}\nexecutable={app_executable(app)}\n")
            if portable:
                f.write(f"portable={portable}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
