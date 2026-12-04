from pathlib import Path

import pytest

from najizni import config
from najizni.config import Hardware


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
    for var in ("NAJIZNI_HOME", "NAJIZNI_WHISPER_MODEL", "NAJIZNI_LLM_MODEL",
                "NAJIZNI_EMBED_MODEL", "NAJIZNI_OLLAMA_URL"):
        monkeypatch.delenv(var, raising=False)
    s = config.load_settings(hw(ram=16))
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
