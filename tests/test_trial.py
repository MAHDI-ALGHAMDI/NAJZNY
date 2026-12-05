"""The real-model trial runner, driven by the same fakes as the other tests."""

import pytest

from najizni import config, doctor, llm, tasks, trial
from najizni.config import Hardware
from najizni.transcribe import Transcriber

from .conftest import write_wav
from .test_exam import FakeExamLLM
from .test_rag import WordEmbeddings
from .test_summarize import FakeLLM
from .test_transcribe import FakeWhisper


@pytest.fixture
def fakes(tmp_path, monkeypatch):
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(tasks, "_transcriber", None)
    monkeypatch.setattr(config, "detect_hardware",
                        lambda: Hardware("Windows", "AMD64", 16.0, False))
    monkeypatch.setattr(Transcriber, "_load_model", lambda self: FakeWhisper())
    monkeypatch.setattr(doctor, "run_checks",
                        lambda s, hw: [doctor.Check("Ollama", True, "running")])
    monkeypatch.setattr(llm, "check_llm", lambda s, embeddings=False: s)
    # Exams ask for more variety (temperature 0.7); summaries and chat use 0.2.
    monkeypatch.setattr(llm, "build_chat_model", lambda s, temperature=0.2:
                        FakeExamLLM() if temperature > 0.5 else FakeLLM())
    monkeypatch.setattr(llm, "build_embeddings", lambda s: WordEmbeddings())
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 5)
    return audio, tmp_path / "report.md"


def test_every_step_runs_and_is_reported(fakes, capsys):
    audio, report = fakes
    assert trial.main([str(audio), "--report", str(report), "--whisper", "fast"]) == 0
    text = report.read_text(encoding="utf-8")
    for step in ("transcribe", "summarize", "chat", "exam"):
        assert f"| lecture.wav | {step} | OK |" in text
    for step in ("summarize", "chat", "exam"):
        assert f"| {trial.SAMPLE_NAME} | {step} | OK |" in text
    assert "**7 of 7 steps passed.**" in text
    assert "Whisper: small" in text and "faster-whisper" in text
    assert "Whisper small on cpu, language ar" in text  # what the transcript was made with
    assert "ما الموضوع الرئيسي؟" in text  # the Arabic sample gets Arabic questions
    assert "7 of 7 steps passed" in capsys.readouterr().out


def test_no_content_leaves_the_text_out(fakes):
    audio, report = fakes
    trial.main([str(audio), "--report", str(report), "--no-content"])
    text = report.read_text(encoding="utf-8")
    # Summaries, answers, questions and the sample's own text are left out.
    assert "Overall." not in text and "دورة الماء" not in text and "(hidden)" in text
    assert "| lecture.wav | summarize | OK |" in text


def test_a_failure_is_written_down_and_the_rest_still_runs(fakes, monkeypatch):
    audio, report = fakes

    def not_running(s, embeddings=False):
        raise llm.LLMUnavailable("Ollama is not running.")
    monkeypatch.setattr(llm, "check_llm", not_running)
    assert trial.main([str(audio), "--report", str(report)]) == 1
    text = report.read_text(encoding="utf-8")
    assert "| lecture.wav | transcribe | OK |" in text
    assert "| lecture.wav | summarize | FAILED |" in text
    assert "Ollama is not running." in text and "Traceback" not in text


def test_unexpected_errors_keep_their_traceback(fakes, monkeypatch):
    audio, report = fakes

    def broken(self):
        raise ZeroDivisionError("division by zero")
    monkeypatch.setattr(Transcriber, "_load_model", broken)
    trial.main([str(audio), "--report", str(report), "--no-sample"])
    text = report.read_text(encoding="utf-8")
    assert "| lecture.wav | transcribe | FAILED |" in text
    assert "| lecture.wav | summarize | skipped |" in text
    assert "ZeroDivisionError" in text and "Traceback" in text


def test_bad_arguments(tmp_path, capsys):
    assert trial.main([str(tmp_path / "missing.mp3")]) == 1
    assert trial.main(["--no-sample"]) == 1
