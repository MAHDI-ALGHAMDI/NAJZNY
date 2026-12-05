import json
from types import SimpleNamespace

import pytest

from najizni import config, transcribe
from najizni.transcribe import Segment, Transcriber, Transcript, format_time

from .conftest import write_wav


class FakeWhisper:
    """Stands in for faster-whisper: one segment per chunk, records each call."""

    def __init__(self):
        self.calls = []

    def transcribe(self, audio, language=None, **kwargs):
        self.calls.append({"samples": len(audio), "language": language})
        n = len(self.calls)
        segs = [SimpleNamespace(start=1.0, end=3.5, text=f" part {n} ")]
        return iter(segs), SimpleNamespace(language="ar")


@pytest.fixture
def small_chunks(monkeypatch):
    monkeypatch.setattr(transcribe, "CHUNK_SECONDS", 10)


@pytest.fixture
def settings(tmp_path):
    models = config.ModelChoice("tiny", "cpu", "int8", "qwen2.5:7b", "bge-m3")
    return config.Settings(tmp_path / "data", "http://localhost:11434", models)


def test_chunks_offsets_and_language(tmp_path, settings, small_chunks):
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 25)  # 3 chunks: 10 + 10 + 5 s
    fake = FakeWhisper()
    progress = []
    result = Transcriber(settings, lambda: fake).transcribe(
        audio, tmp_path / "job", on_progress=lambda d, t: progress.append(d))

    assert len(fake.calls) == 3
    assert fake.calls[0]["language"] is None  # detect on the first chunk...
    assert fake.calls[1]["language"] == "ar"  # ...then keep it
    assert [s.start for s in result.segments] == [1.0, 11.0, 21.0]
    assert [s.text for s in result.segments] == ["part 1", "part 2", "part 3"]
    assert result.language == "ar"
    assert progress[-1] == pytest.approx(25, abs=0.2)
    saved = json.loads((tmp_path / "job" / "transcript.json").read_text(encoding="utf-8"))
    assert Transcript.from_dict(saved) == result
    assert not (tmp_path / "job" / transcribe.CHECKPOINT_NAME).exists()


def test_stop_then_resume(tmp_path, settings, small_chunks):
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 25)
    job = tmp_path / "job"

    first = FakeWhisper()
    stop_after_one = lambda: len(first.calls) >= 1
    assert Transcriber(settings, lambda: first).transcribe(
        audio, job, should_stop=stop_after_one) is None
    assert (job / transcribe.CHECKPOINT_NAME).exists()

    second = FakeWhisper()
    result = Transcriber(settings, lambda: second).transcribe(audio, job)
    assert len(second.calls) == 2  # only the 2 unfinished chunks
    assert len(result.segments) == 3
    assert second.calls[0]["language"] == "ar"  # remembered from the first run


def test_changed_file_starts_over(tmp_path, settings, small_chunks):
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 25)
    job = tmp_path / "job"
    first = FakeWhisper()
    Transcriber(settings, lambda: first).transcribe(
        audio, job, should_stop=lambda: len(first.calls) >= 1)

    write_wav(audio, 15)  # a different recording, same name
    second = FakeWhisper()
    result = Transcriber(settings, lambda: second).transcribe(audio, job)
    assert len(second.calls) == 2  # 15 s = 2 chunks, nothing reused
    assert result.duration == pytest.approx(15, abs=0.2)


def test_language_given_by_user(tmp_path, settings, small_chunks):
    audio = tmp_path / "lecture.wav"
    write_wav(audio, 5)
    fake = FakeWhisper()
    Transcriber(settings, lambda: fake).transcribe(audio, tmp_path / "job", language="en")
    assert fake.calls[0]["language"] == "en"


def test_formats():
    t = Transcript("x.mp3", "en", 4000, [Segment(0.0, 2.5, "Hello"), Segment(3725.0, 3726.25, "Bye")])
    assert t.text == "Hello\nBye"
    assert "00:00:00,000 --> 00:00:02,500" in t.to_srt()
    assert "01:02:05,000 --> 01:02:06,250" in t.to_srt()
    assert format_time(760) == "12:40"
    assert format_time(3725) == "1:02:05"


def test_transcript_records_the_model(tmp_path, settings):
    audio = tmp_path / "a.wav"
    write_wav(audio, 3)
    result = Transcriber(settings, FakeWhisper).transcribe(audio, tmp_path / "job")
    assert result.model == "tiny"
    data = json.loads((tmp_path / "job" / "transcript.json").read_text(encoding="utf-8"))
    assert Transcript.from_dict(data).model == "tiny"
    del data["model"]  # a transcript from before the model was recorded
    assert Transcript.from_dict(data).model == ""


def test_another_size_does_not_reuse_progress(tmp_path, settings, small_chunks):
    from dataclasses import replace

    audio = tmp_path / "lecture.wav"
    write_wav(audio, 25)
    first = FakeWhisper()
    calls = []
    Transcriber(settings, lambda: first).transcribe(
        audio, tmp_path / "job", should_stop=lambda: calls.append(1) or len(calls) > 2)
    assert len(first.calls) == 2

    bigger = replace(settings, models=replace(settings.models, whisper_model="small"))
    second = FakeWhisper()
    result = Transcriber(bigger, lambda: second).transcribe(audio, tmp_path / "job")
    assert len(second.calls) == 3  # started again, not mixed with the tiny model's chunks
    assert result.model == "small"


def gpu_settings(settings):
    from dataclasses import replace

    return replace(settings, models=replace(settings.models, whisper_device="cuda",
                                            whisper_compute_type="float16"))


class GpuFailsWhisper(FakeWhisper):
    """Loads, then fails on the first chunk, like a card without cuDNN."""

    def transcribe(self, audio, language=None, **kwargs):
        raise RuntimeError("Unable to load any of {libcudnn_ops.so.9}")


def test_gpu_error_on_the_first_chunk_switches_to_the_cpu(tmp_path, settings):
    audio = tmp_path / "a.wav"
    write_wav(audio, 3)
    cpu = FakeWhisper()
    t = Transcriber(gpu_settings(settings), lambda: GpuFailsWhisper() if t.device == "cuda" else cpu)
    result = t.transcribe(audio, tmp_path / "job")
    assert t.device == "cpu" and len(cpu.calls) == 1 and result.segments


def test_gpu_error_when_loading_switches_to_the_cpu(tmp_path, settings):
    audio = tmp_path / "a.wav"
    write_wav(audio, 3)
    cpu = FakeWhisper()

    def load():
        if t.device == "cuda":
            raise RuntimeError("CUDA failed with error CUDA driver version is insufficient")
        return cpu
    t = Transcriber(gpu_settings(settings), load)
    assert t.transcribe(audio, tmp_path / "job").segments and t.device == "cpu"


def test_other_errors_are_not_hidden(tmp_path, settings):
    audio = tmp_path / "a.wav"
    write_wav(audio, 3)

    class Broken(FakeWhisper):
        def transcribe(self, audio, language=None, **kwargs):
            raise ValueError("bad audio")
    t = Transcriber(gpu_settings(settings), Broken)
    with pytest.raises(ValueError, match="bad audio"):
        t.transcribe(audio, tmp_path / "job")
    assert t.device == "cuda"
