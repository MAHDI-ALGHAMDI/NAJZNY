import pytest

from najizni import config, llm, tasks
from najizni.jobs import DONE, FAILED, JobManager
from najizni.library import Library
from najizni.transcribe import Transcriber

from .conftest import write_wav
from .test_exam import FakeExamLLM
from .test_rag import WordEmbeddings
from .test_summarize import FakeLLM
from .test_transcribe import FakeWhisper


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("NAJIZNI_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(tasks, "_transcriber", None)
    monkeypatch.setattr(llm, "check_llm", lambda s, embeddings=False: None)
    settings = config.load_settings()
    return settings, Library(settings.data_dir / "library"), tmp_path


def run(job_fn, task="x"):
    m = JobManager()
    job = m.submit("t", task, "item", job_fn)
    m.wait()
    return job


def test_recording_steps_need_the_transcript_first(env, monkeypatch):
    settings, lib, tmp = env
    audio = tmp / "lecture.wav"
    write_wav(audio, 5)
    item = lib.add(audio, "media")
    assert tasks.needs_transcript(item)
    job = run(tasks.summarize(settings, item))
    assert job.state == FAILED and "lecture" in job.error

    fake = FakeWhisper()
    monkeypatch.setattr(Transcriber, "_load_model", lambda self: fake)
    job = run(tasks.transcribe(settings, item), "transcribe")
    assert job.state == DONE and job.fraction == 1.0
    assert (item.path / "transcript.srt").exists() and not tasks.needs_transcript(item)
    assert tasks.shared_transcriber(settings) is tasks.shared_transcriber(settings)

    monkeypatch.setattr(llm, "build_chat_model", lambda s, temperature=0.2: FakeLLM())
    job = run(tasks.summarize(settings, item))
    assert job.state == DONE and (item.path / "summary.md").exists()


def test_document_chat_and_exam(env, monkeypatch):
    settings, lib, tmp = env
    notes = tmp / "notes.txt"
    notes.write_text("Paris is the capital of France. " * 60, encoding="utf-8")
    item = lib.add(notes, "document")
    monkeypatch.setattr(llm, "build_embeddings", lambda s: WordEmbeddings())

    assert not tasks.chat_ready(item)
    job = run(tasks.prepare_chat(settings, item), "chat")
    assert job.state == DONE and tasks.chat_ready(item)

    from .test_rag import FakeChatLLM
    monkeypatch.setattr(llm, "build_chat_model", lambda s, temperature=0.2: FakeChatLLM())
    answer = tasks.open_chat(settings, item).ask("What is the capital?")
    assert answer.sources and answer.sources[0].cite == "part 1"

    monkeypatch.setattr(llm, "build_chat_model", lambda s, temperature=0.2: FakeExamLLM())
    job = run(tasks.make_exam(settings, item, count=3, types="mcq"), "exam")
    assert job.state == DONE and len(job.result.questions) == 3
    assert lib.get(item.id).results["exam"]


def test_choosing_another_whisper_size_loads_it(env):
    from dataclasses import replace

    settings, _, _ = env
    first = tasks.shared_transcriber(settings)
    assert tasks.shared_transcriber(settings) is first
    # Pick a size other than the automatic one (GitHub's Macs get "small").
    other = "tiny" if settings.models.whisper_model != "tiny" else "base"
    changed = replace(settings, models=replace(settings.models, whisper_model=other))
    second = tasks.shared_transcriber(changed)
    assert second is not first and second.settings.models.whisper_model == other


def test_download_models_gets_only_what_is_missing(env, monkeypatch):
    from najizni import doctor
    from najizni.jobs import Job

    settings, _, _ = env
    fetched, pulled = [], []
    monkeypatch.setattr(doctor, "whisper_downloaded", lambda size, folder: False)
    monkeypatch.setattr(doctor, "prefetch_whisper", lambda size, folder: fetched.append(size) or True)
    monkeypatch.setattr(doctor, "ollama_models", lambda url: ["bge-m3:latest"])

    def pull(url, model, on_progress=None, should_stop=None):
        on_progress(5, 10)
        pulled.append(model)
        return True
    monkeypatch.setattr(doctor, "pull_ollama", pull)
    job = Job(1, "models", "download", "setup", tasks.download_models(settings))
    seen = []
    job.progress = lambda d, t: seen.append(round(d / t, 2))
    assert job.run(job) == [settings.models.whisper_model, settings.models.llm_model]
    assert fetched == [settings.models.whisper_model] and pulled == [settings.models.llm_model]
    assert 0.75 in seen and seen[-1] == 1.0  # halfway through the second of two steps

    monkeypatch.setattr(doctor, "ollama_models", lambda url: None)
    with pytest.raises(llm.LLMUnavailable, match="Ollama is not running"):
        job.run(job)
    assert fetched == [settings.models.whisper_model] * 2  # Whisper still came first
