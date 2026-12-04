"""Settings, data location and hardware-based model choices.

Models are chosen in three layers, each one overriding the one before:

1. the hardware: `recommend_models` picks sizes that fit the computer;
2. the user's choices in Settings (`prefs.json`);
3. environment variables, for scripts and unusual setups:

    NAJIZNI_HOME           where recordings, transcripts and indexes are stored
    NAJIZNI_WHISPER_MODEL  Whisper size or preset (small, large-v3-turbo, fast, best...)
    NAJIZNI_LLM_ENGINE     "ollama" or "local_app" (LM Studio, llama.cpp, Jan...)
    NAJIZNI_LLM_URL        address of the model program
    NAJIZNI_LLM_MODEL      chat model
    NAJIZNI_EMBED_MODEL    embedding model
    NAJIZNI_OLLAMA_URL     older name for NAJIZNI_LLM_URL with Ollama

Files never leave the computer: only local and home-network addresses are
accepted for the model program (`is_local_url`).
"""

from __future__ import annotations

import ipaddress
import os
import platform
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from .prefs import Prefs

GB = 1024**3

DEFAULT_OLLAMA_URL = "http://localhost:11434"
# bge-m3 is multilingual (Arabic + English) and is served by Ollama, so
# embeddings need no PyTorch install.
DEFAULT_EMBED_MODEL = "bge-m3"

# ----- the language model program -----

ENGINES = ("ollama", "local_app")
# Programs with an OpenAI-compatible server, and their usual addresses.
LOCAL_APPS = {
    "lmstudio": ("LM Studio", "http://localhost:1234/v1"),
    "llamacpp": ("llama.cpp server", "http://localhost:8080/v1"),
    "jan": ("Jan", "http://localhost:1337/v1"),
}
DEFAULT_APP_URL = LOCAL_APPS["lmstudio"][1]


def default_url(engine: str) -> str:
    return DEFAULT_APP_URL if engine == "local_app" else DEFAULT_OLLAMA_URL


def is_local_url(url: str) -> bool:
    """True for this computer or the home network; False for anything online.

    Keeps recordings private: a model on another computer at home is fine,
    an online service is not.
    """
    try:
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not host:
        return False
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False  # any other name could point anywhere on the internet
    return ip.is_loopback or ip.is_private or ip.is_link_local


# ----- Whisper sizes -----

# Multilingual sizes only: the ".en" and distil models cannot write Arabic.
# (size, download, speed on a laptop CPU, quality) for the Settings screen.
WHISPER_SIZES = {
    "tiny": ("75 MB", "fastest", "rough"),
    "base": ("145 MB", "very fast", "basic"),
    "small": ("480 MB", "fast", "good"),
    "medium": ("1.5 GB", "medium", "very good"),
    "large-v3-turbo": ("1.6 GB", "medium", "very good, close to the best"),
    "large-v3": ("3.1 GB", "slow without a GPU", "best"),
}
WHISPER_PRESETS = {"fast": "small", "balanced": "large-v3-turbo", "best": "large-v3"}
WHISPER_CHOICES = ("auto", *WHISPER_PRESETS, *WHISPER_SIZES)


def whisper_size(choice: str, recommended: str) -> str:
    """The model size for a Settings choice: a preset, an exact size, or "auto"."""
    if choice in WHISPER_PRESETS:
        return WHISPER_PRESETS[choice]
    if choice in WHISPER_SIZES:
        return choice
    return recommended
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
    llm_url: str
    models: ModelChoice
    llm_engine: str = "ollama"

    @property
    def ollama_url(self) -> str:
        """Older name, kept for callers written before other programs were supported."""
        return self.llm_url

    @property
    def engine_name(self) -> str:
        if self.llm_engine == "ollama":
            return "Ollama"
        for name, url in LOCAL_APPS.values():
            if self.llm_url.rstrip("/") == url:
                return name
        return "the model program"


def load_settings(hw: Hardware | None = None, prefs: Prefs | None = None) -> Settings:
    """Hardware recommendation, then the saved choices, then environment variables.

    Without `prefs`, the choices saved in the data folder are read.
    """
    from .prefs import load_prefs

    hw = hw or detect_hardware()
    rec = recommend_models(hw)
    env = os.environ.get
    data_dir = Path(env("NAJIZNI_HOME") or default_data_dir(hw.os_name))
    if prefs is None:
        prefs = load_prefs(data_dir)

    engine = env("NAJIZNI_LLM_ENGINE") or prefs.llm_engine
    if engine not in ENGINES:
        engine = "ollama"
    url = env("NAJIZNI_LLM_URL") or (engine == "ollama" and env("NAJIZNI_OLLAMA_URL"))
    url = (url or prefs.llm_url or default_url(engine)).rstrip("/")

    # For Ollama "automatic" means the recommended model. Other programs name
    # their models differently, so there it stays empty and `llm.resolve`
    # picks one of the models the program reports.
    auto_llm = rec.llm_model if engine == "ollama" else ""
    auto_embed = rec.embed_model if engine == "ollama" else ""
    whisper = whisper_size(env("NAJIZNI_WHISPER_MODEL") or prefs.whisper, rec.whisper_model)
    if env("NAJIZNI_WHISPER_MODEL") and env("NAJIZNI_WHISPER_MODEL") not in WHISPER_CHOICES:
        whisper = env("NAJIZNI_WHISPER_MODEL")  # trust an exact name given by hand
    models = replace(
        rec,
        whisper_model=whisper,
        llm_model=env("NAJIZNI_LLM_MODEL") or prefs.llm_model or auto_llm,
        embed_model=env("NAJIZNI_EMBED_MODEL") or prefs.embed_model or auto_embed,
    )
    return Settings(data_dir=data_dir, llm_url=url, models=models, llm_engine=engine)
