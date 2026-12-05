"""Build the Najizni app and its installer for this system.

    pip install . -r packaging/requirements.txt
    python packaging/build.py                 # app + installer
    python packaging/build.py --app-only      # skip the installer

Results in dist/:
* Windows: dist/Najizni/ (the app) and Najizni-Setup-<version>.exe
* macOS:   dist/Najizni.app and Najizni-<version>-arm64.dmg
* Linux:   dist/Najizni/ and a .tar.gz (to check the build; not published)

Steps: draw the icons, copy the Flet window program and give it Najizni's
name and icon, bundle it so the first start needs no internet, run
PyInstaller, then make the installer (Inno Setup on Windows, hdiutil on
macOS). Unsigned for now: see docs/install.md for the first-open warning.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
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


def prepare_window_program(icons: Path, ver: str) -> str | None:
    """Copy the Flet client, give it Najizni's name and icon, and stage it for bundling.

    Returns the Windows version-resource file for Najizni.exe, if any.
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
    version_file = None
    if IS_WIN:
        from flet_cli.__pyinstaller.win_utils import (
            remove_signature,
            update_flet_view_icon,
            update_flet_view_version_info,
        )

        client = os.path.join(temp, "flet")
        exe = os.path.join(client, "flet.exe")
        remove_signature(exe)  # patching invalidates Flet's signature anyway
        update_flet_view_icon(exe, str(icons / "najizni.ico"))
        version_file = update_flet_view_version_info(
            exe_path=exe, product_name="Najizni", file_description="Najizni",
            product_version=ver, file_version=ver, company_name="Najizni",
            copyright="MIT License")
    elif IS_MAC:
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
    shutil.rmtree(temp, ignore_errors=True)
    return version_file


def run_pyinstaller(icons: Path, ver: str, version_file: str | None) -> Path:
    import PyInstaller.__main__

    os.environ["NAJIZNI_ICON_DIR"] = str(icons)
    os.environ["NAJIZNI_VERSION"] = ver
    if version_file:
        os.environ["NAJIZNI_VERSION_FILE"] = version_file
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
    step("Window program (Flet)")
    version_file = prepare_window_program(icons, ver)
    step("App (PyInstaller)")
    app = run_pyinstaller(icons, ver, version_file)
    print(f"{app}: {size(app)}")
    print(f"Executable: {app_executable(app)}")
    if args.app_only:
        return 0
    step("Installer")
    if IS_WIN:
        out = windows_installer(app, icons, ver)
    elif IS_MAC:
        out = mac_dmg(app, ver)
    else:
        out = linux_archive(app, ver)
    print(f"{out}: {size(out)}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"installer={out}\nexecutable={app_executable(app)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
