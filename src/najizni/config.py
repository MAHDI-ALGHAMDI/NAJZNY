"""Settings, data location and hardware-based model choices.

Every value can be overridden with an environment variable, so users with
unusual hardware can pick their own models:

    NAJIZNI_HOME           where recordings, transcripts and indexes are stored
    NAJIZNI_WHISPER_MODEL  faster-whisper model size (tiny, base, small, medium, large-v3)
    NAJIZNI_LLM_MODEL      Ollama chat model
    NAJIZNI_EMBED_MODEL    Ollama embedding model
    NAJIZNI_OLLAMA_URL     Ollama server address
"""

from __future__ import annotations

import os
import platform
import shutil
from dataclasses import dataclass
from pathlib import Path

GB = 1024**3

DEFAULT_OLLAMA_URL = "http://localhost:11434"
# bge-m3 is multilingual (Arabic + English) and is served by Ollama, so
# embeddings need no PyTorch install.
DEFAULT_EMBED_MODEL = "bge-m3"
MIN_RAM_GB = 16
# The OS reports less than the installed RAM (a "16 GB" laptop often shows
# 15.4-15.9 GB), so thresholds allow this much slack.
RAM_SLACK_GB = 1.0


def has_ram(ram_gb: float, needed_gb: float) -> bool:
    return ram_gb >= needed_gb - RAM_SLACK_GB


@dataclass(frozen=True)
class Hardware:
    os_name: str  # "Darwin", "Linux" or "Windows"
    machine: str  # e.g. "x86_64", "arm64", "AMD64"
    ram_gb: float
    nvidia_gpu: bool

    @property
    def apple_silicon(self) -> bool:
        return self.os_name == "Darwin" and self.machine == "arm64"


def detect_hardware() -> Hardware:
    import psutil

    return Hardware(
        os_name=platform.system(),
        machine=platform.machine(),
        ram_gb=round(psutil.virtual_memory().total / GB, 1),
        # nvidia-smi ships with the NVIDIA driver on Linux and Windows.
        nvidia_gpu=shutil.which("nvidia-smi") is not None,
    )


@dataclass(frozen=True)
class ModelChoice:
    whisper_model: str
    whisper_device: str  # "cuda" or "cpu"
    whisper_compute_type: str  # "float16" on GPU, "int8" on CPU
    llm_model: str
    embed_model: str


def recommend_models(hw: Hardware) -> ModelChoice:
    """Pick model sizes that fit the machine. Pure function, easy to test."""
    if hw.nvidia_gpu:
        whisper, device, compute = "large-v3", "cuda", "float16"
    elif has_ram(hw.ram_gb, MIN_RAM_GB):
        whisper, device, compute = "medium", "cpu", "int8"
    else:
        whisper, device, compute = "small", "cpu", "int8"

    # Qwen2.5 handles Arabic and English well. Sizes are chosen so the model
    # leaves room in RAM for Whisper, the vector store and the app.
    if has_ram(hw.ram_gb, 32):
        llm = "qwen2.5:14b"
    elif has_ram(hw.ram_gb, MIN_RAM_GB):
        llm = "qwen2.5:7b"
    else:
        llm = "qwen2.5:3b"

    return ModelChoice(whisper, device, compute, llm, DEFAULT_EMBED_MODEL)


def default_data_dir(os_name: str | None = None) -> Path:
    """The usual per-user app data folder for each OS."""
    os_name = os_name or platform.system()
    home = Path.home()
    if os_name == "Windows":
        base = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        return base / "Najizni"
    if os_name == "Darwin":
        return home / "Library" / "Application Support" / "Najizni"
    base = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share"))
    return base / "najizni"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    ollama_url: str
    models: ModelChoice


def load_settings(hw: Hardware | None = None) -> Settings:
    hw = hw or detect_hardware()
    rec = recommend_models(hw)
    whisper = os.environ.get("NAJIZNI_WHISPER_MODEL") or rec.whisper_model
    models = ModelChoice(
        whisper_model=whisper,
        whisper_device=rec.whisper_device,
        whisper_compute_type=rec.whisper_compute_type,
        llm_model=os.environ.get("NAJIZNI_LLM_MODEL") or rec.llm_model,
        embed_model=os.environ.get("NAJIZNI_EMBED_MODEL") or rec.embed_model,
    )
    data_dir = Path(os.environ.get("NAJIZNI_HOME") or default_data_dir(hw.os_name))
    url = (os.environ.get("NAJIZNI_OLLAMA_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
    return Settings(data_dir=data_dir, ollama_url=url, models=models)
