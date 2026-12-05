"""What the installed app needs that a source checkout does not.

* `frozen()`: True inside the app built by `packaging/build.py`.
* `setup_logging()`: an installed app has no terminal, so messages and
  errors go to `<data folder>/logs/najizni.log`. On Windows its
  `sys.stdout` and `sys.stderr` are None, and progress bars (Hugging Face
  downloads) would crash writing to them; they write to the log instead.
* `self_test()`: checks that the native parts of a built app load and work,
  without opening a window. The installer build runs it on every system.
* `blocked_by_windows()` / `show_blocked_message()`: when Windows' app
  control (Smart App Control) refuses to start part of the app, say so in
  a message box instead of a raw traceback.
"""

from __future__ import annotations

import gc
import logging
import os
import sys
import tempfile
import time
import traceback
import wave
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "najizni.log"


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def data_dir() -> Path:
    from .config import default_data_dir

    return Path(os.environ.get("NAJIZNI_HOME") or default_data_dir())


def log_path() -> Path:
    return data_dir() / "logs" / LOG_NAME


def setup_logging(force: bool = False) -> Path | None:
    """Send logs, and in the installed app also stdout/stderr, to the log file.

    Does nothing when run from source (unless `force`), so a terminal keeps
    its output. Returns the log file's path, or None.
    """
    if not (frozen() or force):
        return None
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    if root.level > logging.INFO or root.level == logging.NOTSET:
        root.setLevel(logging.INFO)
    stream = _LogStream(handler.stream)
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None or frozen():
            setattr(sys, name, stream)
    logging.getLogger(__name__).info("Najizni %s starting (%s)", _version(), sys.platform)
    return path


class _LogStream:
    """A text stream for print() and progress bars, written to the log file."""

    def __init__(self, stream):
        self._stream = stream

    def write(self, text: str) -> int:
        try:
            self._stream.write(text)
        except (OSError, ValueError):
            pass
        return len(text)

    def flush(self) -> None:
        try:
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def isatty(self) -> bool:
        return False

    def fileno(self) -> int:
        raise OSError("no file descriptor")


def _version() -> str:
    from . import __version__

    return __version__


# ----- Windows app control -----

# 4551: "An Application Control policy has blocked this file" (Smart App
# Control, App Control for Business); 1260: blocked by a group policy.
BLOCKED_WINERRORS = frozenset({4551, 1260})
INSTALL_HELP = ("https://github.com/MAHDI-ALGHAMDI/NAJZNY/blob/main/docs/install.md"
                "#windows-blocked-najizni")


def blocked_by_windows(exc: BaseException | None) -> bool:
    """True if Windows' app control refused to start a program or library."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, OSError) and getattr(exc, "winerror", None) in BLOCKED_WINERRORS:
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def blocked_message() -> str:
    return (
        "Windows blocked part of Najizni from starting (Smart App Control, or another "
        "app control rule on this computer). This version of Najizni is not signed yet.\n\n"
        f"See \"Windows blocked Najizni\" in the install guide:\n{INSTALL_HELP}\n\n"
        f"Log: {log_path()}\n\n"
        "منع ويندوز جزءًا من نجزني من التشغيل (التحكم الذكي في التطبيقات، أو قاعدة أخرى "
        "على هذا الجهاز). هذا الإصدار من نجزني غير موقّع بعد. راجع قسم \"Windows blocked "
        "Najizni\" في دليل التثبيت على الرابط أعلاه."
    )


def show_blocked_message(message_box: Callable[..., int] | None = None) -> bool:
    """Tell the user in a message box. Returns False where there is no box to show."""
    log = logging.getLogger(__name__)
    log.error("Windows app control blocked part of the app (see %s)", INSTALL_HELP)
    if message_box is None:
        if sys.platform != "win32":
            return False
        import ctypes

        message_box = ctypes.windll.user32.MessageBoxW
    MB_ICONERROR, MB_SETFOREGROUND, MB_TOPMOST = 0x10, 0x10000, 0x40000
    try:
        message_box(None, blocked_message(), "Najizni",
                    MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST)
    except Exception:  # the box is a courtesy; the log has the details
        log.exception("Could not show the message box")
        return False
    return True


# ----- self-test -----

Check = tuple[str, bool, str]


def self_test() -> list[Check]:
    """Load and use each native part of the app. Every check runs, even after a failure."""
    results: list[Check] = []
    # On Windows, Chroma can keep its index file open until the process ends,
    # so a leftover temporary folder is not an error.
    with tempfile.TemporaryDirectory(prefix="najizni-selftest-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        for name, fn in (
            ("imports", _imports),
            ("audio decoding (PyAV)", lambda: _audio(folder)),
            ("speech detection (Silero VAD, onnxruntime)", lambda: _vad(folder)),
            ("Whisper engine (CTranslate2)", _ctranslate2),
            ("chat index (Chroma)", lambda: _chroma(folder)),
            ("documents (PDF, Word)", lambda: _documents(folder)),
            ("app window (Flet client)", _flet_client),
        ):
            results.append(_run(name, fn))
    return results


def _run(name: str, fn: Callable[[], str]) -> Check:
    start = time.monotonic()
    try:
        detail = fn()
    except Exception as exc:  # noqa: BLE001 - every failure is reported
        tb = traceback.format_exc().strip().splitlines()
        return name, False, f"{exc.__class__.__name__}: {exc}\n" + "\n".join(tb[-12:])
    return name, True, f"{detail} ({time.monotonic() - start:.1f}s)"


def _imports() -> str:
    import importlib

    names = ("faster_whisper", "ctranslate2", "av", "onnxruntime", "tokenizers", "chromadb",
             "langchain_chroma", "langchain_ollama", "langchain_openai",
             "langchain_text_splitters", "pypdf", "docx", "psutil", "flet",
             "najizni.ui.app", "najizni.tasks")
    for name in names:
        importlib.import_module(name)
    return f"{len(names)} modules"


def _tone(folder: Path) -> Path:
    """One second of a 440 Hz tone, 16 kHz mono."""
    import math
    import struct

    path = folder / "tone.wav"
    rate = 16_000
    frames = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
                      for i in range(rate))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return path


def _audio(folder: Path) -> str:
    from . import media

    audio = media.read_audio(_tone(folder), 0, None)
    if not 15_000 <= len(audio) <= 17_000:
        raise RuntimeError(f"expected about 16000 samples, got {len(audio)}")
    return f"{len(audio)} samples"


def _vad(folder: Path) -> str:
    from faster_whisper.vad import get_speech_timestamps

    from . import media

    audio = media.read_audio(_tone(folder), 0, None)
    spans = get_speech_timestamps(audio)
    return f"model loaded, {len(spans)} span(s) in a test tone"


def _ctranslate2() -> str:
    import ctranslate2

    types = ctranslate2.get_supported_compute_types("cpu")
    if "int8" not in types:
        raise RuntimeError(f"int8 is not supported on this CPU: {sorted(types)}")
    return f"version {ctranslate2.__version__}, CPU types {', '.join(sorted(types))}"


def _chroma(folder: Path) -> str:
    import chromadb
    from langchain_chroma import Chroma
    from langchain_core.embeddings import FakeEmbeddings

    client = chromadb.PersistentClient(path=str(folder / "chroma"),
                                       settings=chromadb.config.Settings(anonymized_telemetry=False))
    store = Chroma(collection_name="selftest", client=client,
                   embedding_function=FakeEmbeddings(size=16))
    store.add_texts(["دورة الماء", "the water cycle"], metadatas=[{"n": 1}, {"n": 2}])
    try:
        found = store.similarity_search("water", k=2)
    finally:
        # Let go of the files, so the temporary folder can usually be removed.
        del store, client
        chromadb.api.client.SharedSystemClient.clear_system_cache()
        gc.collect()
    if len(found) != 2:
        raise RuntimeError(f"expected 2 results, got {len(found)}")
    return f"chromadb {chromadb.__version__}"


def _documents(folder: Path) -> str:
    import docx
    import pypdf

    path = folder / "test.docx"
    document = docx.Document()
    document.add_paragraph("نجزني")
    document.save(str(path))
    text = docx.Document(str(path)).paragraphs[0].text
    if text != "نجزني":
        raise RuntimeError(f"read back {text!r}")
    return f"pypdf {pypdf.__version__}, python-docx"


def _flet_client() -> str:
    """The window program ships inside the app, so the first start needs no internet."""
    if not frozen():
        return "not checked when run from source"
    import flet_desktop

    archive = Path(flet_desktop.get_package_bin_dir()) / flet_desktop.get_artifact_filename()
    if not archive.is_file():
        raise RuntimeError(f"{archive} is missing: the app would download it on first start")
    return f"{archive.name}, {archive.stat().st_size / 1e6:.0f} MB"


def write_self_test(path: Path | None) -> int:
    """Run the self-test, print it or write it to `path`; 0 if everything passed."""
    results = self_test()
    lines = [f"Najizni {_version()} self-test on {sys.platform}"]
    lines += [f"[{'OK' if ok else 'FAIL'}] {name}: {detail}" for name, ok, detail in results]
    failed = sum(not ok for _, ok, _ in results)
    lines.append("All checks passed." if not failed else f"{failed} check(s) failed.")
    text = "\n".join(lines) + "\n"
    if path:
        path.write_text(text, encoding="utf-8")
    elif sys.stdout is not None:
        sys.stdout.write(text)
    return 1 if failed else 0
