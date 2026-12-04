import io
import json
import urllib.error

from najizni import config, doctor
from najizni.config import Hardware


def settings(llm="qwen2.5:7b", embed="bge-m3"):
    models = config.ModelChoice("medium", "cpu", "int8", llm, embed)
    return config.Settings(data_dir=None, ollama_url="http://localhost:11434", models=models)


def test_python_check():
    assert doctor.check_python((3, 12, 1)).ok
    assert not doctor.check_python((3, 10, 9)).ok


def test_ffmpeg_missing_gives_os_specific_fix(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    c = doctor.check_ffmpeg("Windows")
    assert not c.ok and "winget" in c.fix
    assert "brew" in doctor.check_ffmpeg("Darwin").fix


def test_ffmpeg_found(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    assert doctor.check_ffmpeg("Linux").ok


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
