"""Environment checks: Python, audio decoding, the model program and its models.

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
from pathlib import Path

from .config import MIN_RAM_GB, Hardware, Settings, has_ram, is_local_url

MIN_PYTHON = (3, 11)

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


def check_audio_decoder() -> Check:
    """PyAV bundles ffmpeg's decoders, so no separate ffmpeg install is needed."""
    try:
        import av
    except ImportError:
        return Check(
            "Audio/video decoding", False, "PyAV is not installed",
            fix="pip install -e .   (from the najzny folder)",
        )
    return Check("Audio/video decoding", True, f"PyAV {av.__version__}")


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


def app_models(url: str, timeout: float = 3.0) -> list[str] | None:
    """Models offered by an OpenAI-compatible program (LM Studio, llama.cpp, Jan),
    or None if it is not running."""
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/models", timeout=timeout) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return [m.get("id", "") for m in data.get("data", []) if isinstance(m, dict)]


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


def check_app(settings: Settings, installed: list[str] | None) -> list[Check]:
    """LM Studio, llama.cpp, Jan or another OpenAI-compatible program."""
    from .llm import is_embedding_model, resolve

    name = settings.engine_name
    if installed is None:
        return [Check(name, False, f"not reachable at {settings.llm_url}",
                      fix="Open it and start its local server.")]
    checks = [Check(name, True, f"running at {settings.llm_url}")]
    m = resolve(settings, installed).models
    for label, model, hint in (("Chat model", m.llm_model, "a chat model, e.g. Qwen2.5 7B"),
                               ("Embedding model", m.embed_model, "an embedding model, e.g. bge-m3")):
        if model and model in installed:
            checks.append(Check(label, True, model))
        else:
            checks.append(Check(label, False, f"{model or 'none'} not loaded",
                                fix=f"Load {hint} in {name}."))
    if not any(is_embedding_model(n) for n in installed):
        checks[-1].detail += " (needed for Chat)"
    return checks


def check_llm_program(settings: Settings) -> list[Check]:
    if not is_local_url(settings.llm_url):
        return [Check("Model program", False, f"{settings.llm_url} is not a local address",
                      fix="Use a program on this computer or your home network.")]
    if settings.llm_engine == "ollama":
        return check_ollama(settings, ollama_models(settings.llm_url))
    return check_app(settings, app_models(settings.llm_url))


def run_checks(settings: Settings, hw: Hardware) -> list[Check]:
    return [
        check_python(),
        check_ram(hw),
        check_audio_decoder(),
        *check_llm_program(settings),
    ]


def pull_ollama_model(model: str) -> bool:
    """Download a model with the Ollama CLI, showing its own progress bar."""
    exe = shutil.which("ollama")
    if not exe:
        return False
    return subprocess.run([exe, "pull", model], check=False).returncode == 0


def pull_ollama(url: str, model: str, on_progress=None, should_stop=None) -> bool:
    """Download an Ollama model through Ollama's own API, reporting bytes.

    `on_progress(done_bytes, total_bytes)`; returns False if stopped (Ollama
    keeps the finished parts, so pulling again continues). Raises
    RuntimeError with Ollama's message if the download fails.
    """
    if not is_local_url(url):
        raise RuntimeError(f"{url} is not a local address.")
    body = json.dumps({"model": model, "stream": True}).encode("utf-8")
    req = urllib.request.Request(f"{url.rstrip('/')}/api/pull", data=body,
                                 headers={"Content-Type": "application/json"})
    layers: dict[str, tuple[int, int]] = {}  # digest -> (completed, total)
    with urllib.request.urlopen(req, timeout=60) as resp:
        for raw in resp:
            if should_stop and should_stop():
                return False
            line = raw.strip()
            if not line:
                continue
            msg = json.loads(line)
            if msg.get("error"):
                raise RuntimeError(f"Ollama could not download {model}: {msg['error']}")
            if msg.get("digest") and msg.get("total"):
                layers[msg["digest"]] = (msg.get("completed", 0), msg["total"])
                if on_progress:
                    on_progress(sum(c for c, _ in layers.values()),
                                sum(t for _, t in layers.values()))
            if msg.get("status") == "success":
                return True
    raise RuntimeError(f"Ollama stopped before {model} was downloaded.")


def whisper_downloaded(size: str, cache_dir: Path) -> bool:
    """True if this Whisper size is already in Najizni's models folder."""
    # Hugging Face stores "Systran/faster-whisper-medium" as models--Systran--faster-whisper-medium.
    return any(p.is_dir() for p in Path(cache_dir).glob(f"models--*--faster-whisper-{size}"))


def prefetch_whisper(model: str, cache_dir: Path) -> bool:
    """Download the Whisper model from Hugging Face ahead of the first transcription.

    Uses the same folder as `Transcriber`, so the app finds it later.
    """
    try:
        from faster_whisper.utils import download_model
    except ImportError:
        return False
    download_model(model, cache_dir=str(cache_dir))
    return True
