# PyInstaller spec for the Najizni desktop app. Run it through
# `python packaging/build.py`, which prepares the icons and the Flet window
# program and passes their paths in environment variables:
#
#   NAJIZNI_ICON_DIR       folder with najizni.ico / najizni.icns
#   NAJIZNI_VERSION        app version, e.g. 0.7.0
#   NAJIZNI_VERSION_FILE   Windows version resource for Najizni.exe (optional)
#
# One folder, not one file: the app is large (Whisper engine, Chroma, the
# window program), and a one-file app would unpack all of it at every start.

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

HERE = Path(SPECPATH)  # noqa: F821 - set by PyInstaller
ROOT = HERE.parent
ICONS = Path(os.environ.get("NAJIZNI_ICON_DIR", HERE / "icons"))
VERSION = os.environ.get("NAJIZNI_VERSION", "0.0.0")
VERSION_FILE = os.environ.get("NAJIZNI_VERSION_FILE") or None

datas, binaries, hiddenimports = [], [], []

# Najizni itself, with its fonts.
hiddenimports += collect_submodules("najizni")
datas += collect_data_files("najizni", includes=["ui/assets/**/*"])

# Chroma loads parts of itself by name and ships SQL migrations.
for package in ("chromadb",):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# Whisper: the speech-detection model (an .onnx file) and the engine's libraries.
datas += collect_data_files("faster_whisper")
binaries += collect_dynamic_libs("ctranslate2")
hiddenimports += ["langchain_ollama", "langchain_openai", "langchain_chroma",
                  "langchain_text_splitters", "tiktoken_ext.openai_public"]

# Packages that read their own installed version, or find plugins through it.
for dist in ("najizni", "langchain", "langchain-core", "langchain-ollama", "langchain-openai",
             "langchain-chroma", "langchain-text-splitters", "chromadb", "faster-whisper",
             "ctranslate2", "av", "onnxruntime", "tokenizers", "huggingface-hub", "pydantic",
             "flet", "flet-desktop", "opentelemetry-api", "opentelemetry-sdk", "pypdf",
             "python-docx", "tqdm", "regex", "requests", "httpx", "numpy"):
    try:
        datas += copy_metadata(dist, recursive=False)
    except Exception:  # noqa: BLE001 - not every one is installed everywhere
        pass

a = Analysis(  # noqa: F821
    [str(HERE / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "torch", "tensorflow"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

icon = str(ICONS / ("najizni.icns" if sys.platform == "darwin" else "najizni.ico"))

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Najizni",
    console=False,  # a window app: no terminal opens
    icon=icon,
    version=VERSION_FILE,
    upx=False,
    # Command-line arguments reach the app as they are (no macOS Apple events).
    argv_emulation=False,
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="Najizni",
    upx=False,
)

if sys.platform == "darwin":
    app = BUNDLE(  # noqa: F821
        coll,
        name="Najizni.app",
        icon=icon,
        bundle_identifier="app.najizni",
        version=VERSION,
        info_plist={
            "CFBundleName": "Najizni",
            "CFBundleDisplayName": "Najizni",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            # The window belongs to the bundled Flet program (named Najizni,
            # with this icon); this process stays out of the Dock, so there
            # is one Najizni icon, not two.
            "LSUIElement": True,
            "NSHumanReadableCopyright": "MIT License",
        },
    )
