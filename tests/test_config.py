from pathlib import Path

import pytest

from najizni import config
from najizni.config import Hardware
from najizni.prefs import Prefs

MODEL_VARS = ("NAJIZNI_WHISPER_MODEL", "NAJIZNI_LLM_MODEL", "NAJIZNI_EMBED_MODEL",
              "NAJIZNI_OLLAMA_URL", "NAJIZNI_LLM_URL", "NAJIZNI_LLM_ENGINE")


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for var in MODEL_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path))


def hw(ram=16.0, gpu=False, os_name="Linux", machine="x86_64"):
    return Hardware(os_name=os_name, machine=machine, ram_gb=ram, nvidia_gpu=gpu)


@pytest.mark.parametrize(
    "hardware, whisper, device, llm",
    [
        (hw(ram=64, gpu=True), "large-v3", "cuda", "qwen2.5:14b"),
        (hw(ram=16), "medium", "cpu", "qwen2.5:7b"),
        # A "16 GB" machine reports a little less than 16.
        (hw(ram=15.4), "medium", "cpu", "qwen2.5:7b"),
        (hw(ram=31.2), "medium", "cpu", "qwen2.5:14b"),
        (hw(ram=8), "small", "cpu", "qwen2.5:3b"),
        (hw(ram=32, os_name="Darwin", machine="arm64"), "medium", "cpu", "qwen2.5:14b"),
    ],
)
def test_recommend_models(hardware, whisper, device, llm):
    m = config.recommend_models(hardware)
    assert (m.whisper_model, m.whisper_device, m.llm_model) == (whisper, device, llm)
    assert m.whisper_compute_type == ("float16" if device == "cuda" else "int8")
    assert m.embed_model == "bge-m3"


def test_apple_silicon_flag():
    assert hw(os_name="Darwin", machine="arm64").apple_silicon
    assert not hw(os_name="Darwin", machine="x86_64").apple_silicon


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path))
    monkeypatch.setenv("NAJIZNI_WHISPER_MODEL", "small")
    monkeypatch.setenv("NAJIZNI_LLM_MODEL", "llama3.1:8b")
    monkeypatch.setenv("NAJIZNI_OLLAMA_URL", "http://127.0.0.1:9999/")
    s = config.load_settings(hw(ram=64, gpu=True))
    assert s.data_dir == tmp_path
    assert s.models.whisper_model == "small"
    assert s.models.whisper_device == "cuda"
    assert s.models.llm_model == "llama3.1:8b"
    assert s.ollama_url == "http://127.0.0.1:9999"


def test_defaults_without_env(monkeypatch):
    for var in ("NAJIZNI_HOME", *MODEL_VARS):
        monkeypatch.delenv(var, raising=False)
    s = config.load_settings(hw(ram=16), prefs=Prefs())
    assert s.ollama_url == "http://localhost:11434"
    assert s.models.llm_model == "qwen2.5:7b"


def test_default_data_dir_per_os(monkeypatch):
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("APPDATA", str(Path("C:/Users/x/AppData/Roaming")))
    assert config.default_data_dir("Windows").name == "Najizni"
    assert config.default_data_dir("Darwin").parts[-3:] == (
        "Library", "Application Support", "Najizni")
    assert config.default_data_dir("Linux").parts[-3:] == (".local", "share", "najizni")


def test_detect_hardware_runs():
    h = config.detect_hardware()
    assert h.ram_gb > 0
    assert h.os_name


# ----- choices from Settings -----

def test_saved_choices_beat_the_hardware(clean_env):
    s = config.load_settings(hw(ram=16), prefs=Prefs(whisper="fast", llm_model="llama3.1:8b"))
    assert s.models.whisper_model == "small" and s.models.whisper_device == "cpu"
    assert s.models.llm_model == "llama3.1:8b" and s.models.embed_model == "bge-m3"
    assert s.llm_engine == "ollama" and s.engine_name == "Ollama"


def test_saved_choices_are_read_from_the_data_folder(clean_env, tmp_path):
    from najizni.prefs import save_prefs

    save_prefs(Prefs(whisper="best"), tmp_path)
    assert config.load_settings(hw(ram=16)).models.whisper_model == "large-v3"


def test_environment_beats_saved_choices(clean_env, monkeypatch):
    monkeypatch.setenv("NAJIZNI_WHISPER_MODEL", "balanced")
    monkeypatch.setenv("NAJIZNI_LLM_MODEL", "mistral")
    s = config.load_settings(hw(ram=16), prefs=Prefs(whisper="fast", llm_model="llama3.1:8b"))
    assert s.models.whisper_model == "large-v3-turbo" and s.models.llm_model == "mistral"


@pytest.mark.parametrize("choice, size", [
    ("auto", "medium"), ("fast", "small"), ("balanced", "large-v3-turbo"), ("best", "large-v3"),
    ("tiny", "tiny"), ("large-v3", "large-v3"), ("medium.en", "medium"),
])
def test_whisper_choices(choice, size):
    assert config.whisper_size(choice, "medium") == size


def test_local_app_engine(clean_env):
    s = config.load_settings(hw(ram=16), prefs=Prefs(llm_engine="local_app"))
    assert s.llm_url == "http://localhost:1234/v1" and s.engine_name == "LM Studio"
    assert s.models.llm_model == "" and s.models.embed_model == ""  # picked from the app later
    s = config.load_settings(hw(ram=16), prefs=Prefs(llm_engine="local_app",
                                                     llm_url="http://localhost:8080/v1/"))
    assert s.llm_url == "http://localhost:8080/v1" and s.engine_name == "llama.cpp server"
    assert s.ollama_url == s.llm_url  # the older name still works


@pytest.mark.parametrize("url, ok", [
    ("http://localhost:11434", True),
    ("http://127.0.0.1:1234/v1", True),
    ("http://[::1]:8080", True),
    ("http://192.168.1.5:11434", True),
    ("http://10.0.0.7:1234/v1", True),
    ("http://172.20.1.2:1234", True),
    ("http://studio-pc.local:1234/v1", True),
    ("https://api.openai.com/v1", False),
    ("http://8.8.8.8:11434", False),
    ("http://172.40.1.2:1234", False),
    ("http://example.com", False),
    ("ftp://localhost", False),
    ("localhost:11434", False),
    ("", False),
])
def test_only_local_addresses(url, ok):
    assert config.is_local_url(url) is ok
