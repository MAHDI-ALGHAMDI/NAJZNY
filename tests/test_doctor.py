import io
import json
import urllib.error

from najizni import config, doctor
from najizni.config import Hardware


def settings(llm="qwen2.5:7b", embed="bge-m3"):
    models = config.ModelChoice("medium", "cpu", "int8", llm, embed)
    return config.Settings(data_dir=None, llm_url="http://localhost:11434", models=models)


def test_python_check():
    assert doctor.check_python((3, 12, 1)).ok
    assert not doctor.check_python((3, 10, 9)).ok


def test_audio_decoder_available():
    c = doctor.check_audio_decoder()
    assert c.ok and c.detail.startswith("PyAV")


def test_low_ram_is_a_warning_not_a_failure():
    c = doctor.check_ram(Hardware("Linux", "x86_64", 8.0, False))
    assert not c.ok and not c.required
    assert doctor.check_ram(Hardware("Linux", "x86_64", 15.7, False)).ok


def test_ollama_unreachable(monkeypatch):
    def boom(*a, **k):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(doctor.urllib.request, "urlopen", boom)
    assert doctor.ollama_models("http://localhost:11434") is None
    [c] = doctor.check_ollama(settings(), None)
    assert not c.ok and "ollama.com" in c.fix


def test_ollama_models_parsed(monkeypatch):
    body = json.dumps({"models": [{"name": "qwen2.5:7b"}, {"name": "bge-m3:latest"}]})

    class Resp(io.StringIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(doctor.urllib.request, "urlopen", lambda *a, **k: Resp(body))
    installed = doctor.ollama_models("http://localhost:11434")
    checks = doctor.check_ollama(settings(), installed)
    assert all(c.ok for c in checks)


def test_missing_model_suggests_pull():
    checks = doctor.check_ollama(settings(llm="qwen2.5:14b"), ["bge-m3:latest"])
    chat = next(c for c in checks if c.name == "Chat model")
    assert not chat.ok and chat.fix == "ollama pull qwen2.5:14b"


def app_settings(chat="", embed=""):
    models = config.ModelChoice("medium", "cpu", "int8", chat, embed)
    return config.Settings(None, "http://localhost:1234/v1", models, llm_engine="local_app")


def test_local_app_checks():
    [c] = doctor.check_app(app_settings(), None)
    assert not c.ok and c.name == "LM Studio"
    checks = doctor.check_app(app_settings(), ["qwen2.5-7b-instruct", "text-embedding-bge-m3"])
    assert all(c.ok for c in checks)
    checks = doctor.check_app(app_settings(), ["qwen2.5-7b-instruct"])
    embed = next(c for c in checks if c.name == "Embedding model")
    assert not embed.ok and "Load an embedding model" in embed.fix


def test_online_address_fails_the_check(monkeypatch):
    s = config.Settings(None, "https://api.example.com/v1", app_settings().models, "local_app")
    monkeypatch.setattr(doctor, "app_models", lambda url: 1 / 0)  # must not be called
    [c] = doctor.check_llm_program(s)
    assert not c.ok and "not a local address" in c.detail
