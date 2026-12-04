import pytest

from najizni import cli, config, llm

from .test_summarize import FakeLLM


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def test_library_dir_is_stable_and_readable(home, tmp_path):
    settings = config.load_settings()
    a = cli.library_dir(settings, tmp_path / "محاضرة 1.mp4")
    assert a == cli.library_dir(settings, tmp_path / "محاضرة 1.mp4")
    assert a.parent == home / "library"
    assert a.name.startswith("محاضرة_1-")
    assert cli.library_dir(settings, tmp_path / "other" / "محاضرة 1.mp4") != a


def test_summarize_a_document(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm, "check_llm", lambda s: None)
    monkeypatch.setattr(llm, "build_chat_model", lambda s: FakeLLM())
    notes = tmp_path / "notes.txt"
    notes.write_text("الذكاء الاصطناعي يغير طريقة التعلم. " * 20, encoding="utf-8")

    assert cli.main(["summarize", str(notes)]) == 0
    out = capsys.readouterr().out
    assert "# الملخص" in out  # Arabic text gives an Arabic summary
    job = cli.library_dir(config.load_settings(), notes)
    assert (job / "summary.md").exists() and (job / "summary.json").exists()


def test_summarize_without_ollama_explains_the_fix(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm.doctor, "ollama_models", lambda url: None)
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    assert cli.main(["summarize", str(notes)]) == 1
    assert "ollama.com/download" in capsys.readouterr().out


def test_rejects_bad_input(home, tmp_path, capsys):
    assert cli.main(["transcribe", str(tmp_path / "missing.mp3")]) == 1
    pdf = tmp_path / "slides.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert cli.main(["transcribe", str(pdf)]) == 1
    assert "Unsupported" in capsys.readouterr().out


def test_transcribe_then_reuse(home, tmp_path, monkeypatch, capsys):
    from najizni.transcribe import Transcriber

    from .conftest import write_wav
    from .test_transcribe import FakeWhisper

    fake = FakeWhisper()
    monkeypatch.setattr(Transcriber, "_load_model", lambda self: fake)
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 5)

    assert cli.main(["transcribe", str(audio)]) == 0
    job = cli.library_dir(config.load_settings(), audio)
    assert (job / "transcript.srt").read_text(encoding="utf-8").startswith("1\n00:00:01,000")
    assert len(fake.calls) == 1

    assert cli.main(["transcribe", str(audio)]) == 0  # second run reuses the saved transcript
    assert len(fake.calls) == 1
    assert "Using the saved transcript" in capsys.readouterr().out
