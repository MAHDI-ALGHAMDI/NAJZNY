"""Environment checks: Python, ffmpeg, Ollama and the models Najizni needs.

Used by `scripts/setup.py` now, and by the app's first-run screen later.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

from .config import MIN_RAM_GB, Hardware, Settings, has_ram

MIN_PYTHON = (3, 11)

FFMPEG_HELP = {
    "Darwin": "brew install ffmpeg",
    "Linux": "sudo apt install ffmpeg   (or your distribution's package manager)",
    "Windows": "winget install Gyan.FFmpeg   (then reopen the terminal)",
}
OLLAMA_HELP = "Install from https://ollama.com/download, then start the Ollama app."


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""
    required: bool = True


def check_python(version: tuple[int, ...] | None = None) -> Check:
    version = version or sys.version_info[:3]
    shown = ".".join(map(str, version))
    if tuple(version[:2]) >= MIN_PYTHON:
        return Check("Python", True, shown)
    return Check("Python", False, shown, fix="Install Python 3.11 or newer from https://python.org")


def check_ffmpeg(os_name: str) -> Check:
    path = shutil.which("ffmpeg")
    if path:
        return Check("ffmpeg", True, path)
    return Check(
        "ffmpeg",
        False,
        "not found (needed for audio and video files)",
        fix=FFMPEG_HELP.get(os_name, FFMPEG_HELP["Linux"]),
    )


def check_ram(hw: Hardware) -> Check:
    ok = has_ram(hw.ram_gb, MIN_RAM_GB)
    detail = f"{hw.ram_gb} GB"
    if ok:
        return Check("RAM", True, detail)
    # Not fatal: smaller models are chosen, quality drops.
    return Check(
        "RAM",
        False,
        f"{detail} (below the recommended {MIN_RAM_GB} GB)",
        fix="Najizni will use smaller models; summaries and chat will be weaker.",
        required=False,
    )


def ollama_models(url: str, timeout: float = 3.0) -> list[str] | None:
    """Names of installed Ollama models, or None if the server is not reachable."""
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=timeout) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return [m.get("name", "") for m in data.get("models", [])]


def has_model(installed: list[str], wanted: str) -> bool:
    # Ollama reports "bge-m3:latest" for a model pulled as "bge-m3".
    names = set(installed)
    return wanted in names or f"{wanted}:latest" in names


def check_ollama(settings: Settings, installed: list[str] | None) -> list[Check]:
    if installed is None:
        return [Check("Ollama", False, f"not reachable at {settings.ollama_url}", fix=OLLAMA_HELP)]
    checks = [Check("Ollama", True, f"running at {settings.ollama_url}")]
    for label, model in (
        ("Chat model", settings.models.llm_model),
        ("Embedding model", settings.models.embed_model),
    ):
        if has_model(installed, model):
            checks.append(Check(label, True, model))
        else:
            checks.append(
                Check(label, False, f"{model} not downloaded", fix=f"ollama pull {model}")
            )
    return checks


def run_checks(settings: Settings, hw: Hardware) -> list[Check]:
    return [
        check_python(),
        check_ram(hw),
        check_ffmpeg(hw.os_name),
        *check_ollama(settings, ollama_models(settings.ollama_url)),
    ]


def pull_ollama_model(model: str) -> bool:
    """Download a model with the Ollama CLI, showing its own progress bar."""
    exe = shutil.which("ollama")
    if not exe:
        return False
    return subprocess.run([exe, "pull", model], check=False).returncode == 0


def prefetch_whisper(model: str) -> bool:
    """Download the Whisper model from Hugging Face ahead of the first transcription."""
    try:
        from faster_whisper.utils import download_model
    except ImportError:
        return False
    download_model(model)
    return True
