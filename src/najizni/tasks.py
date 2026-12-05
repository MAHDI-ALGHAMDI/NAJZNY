"""The work behind each button, written as background jobs.

Every function here returns a `run(job)` callable for `JobManager.submit`.
It reports progress through `job.progress`, stops at `job.should_stop()`,
and returns None when stopped, so a paused job resumes from its checkpoint.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable

from . import content, doctor, llm, rag
from .config import Settings
from .documents import load_document
from .exam import ExamMaker
from .jobs import Job
from .library import Item
from .summarize import Summarizer
from .transcribe import Transcriber, Transcript

STEPS = ("transcribe", "summarize", "chat", "exam")

_transcriber: Transcriber | None = None
_transcriber_lock = threading.Lock()


class NeedsTranscript(Exception):
    """A recording must be transcribed before this step."""


def shared_transcriber(settings: Settings) -> Transcriber:
    """One Whisper model for the whole app, loaded on first use.

    Choosing another size in Settings loads the new model the next time a
    transcription starts; the old one is let go to free its memory.
    """
    global _transcriber
    with _transcriber_lock:
        current = _transcriber
        if (current is None or current.settings.models != settings.models
                or current.settings.data_dir != settings.data_dir):
            _transcriber = Transcriber(settings)
        return _transcriber


def saved_transcript(item: Item) -> Transcript | None:
    try:
        data = json.loads((item.path / "transcript.json").read_text(encoding="utf-8"))
        return Transcript.from_dict(data)
    except (OSError, ValueError, KeyError):
        return None


def sections_for(item: Item, transcript: Transcript | None = None):
    """The file's sections and its language ("ar" or "en")."""
    if item.kind == "document":
        doc = load_document(item.source)
        return content.sections_from_document(doc), content.detect_language(doc.text)
    t = transcript or saved_transcript(item)
    if t is None:
        raise NeedsTranscript(item.title)
    language = t.language if t.language in ("ar", "en") else content.detect_language(t.text)
    return content.sections_from_transcript(t), language


def chunks_for(item: Item):
    if item.kind == "document":
        return rag.chunks_from_document(load_document(item.source))
    t = saved_transcript(item)
    if t is None:
        raise NeedsTranscript(item.title)
    return rag.chunks_from_transcript(t)


def needs_transcript(item: Item) -> bool:
    return item.kind == "media" and not item.has("transcript")


# ----- jobs -----

def transcribe(settings: Settings, item: Item, language: str | None = None) -> Callable[[Job], object]:
    def run(job: Job):
        t = shared_transcriber(settings).transcribe(
            item.source, item.path, language=language,
            on_progress=job.progress, should_stop=job.should_stop)
        if t is not None:
            (item.path / "transcript.txt").write_text(t.text + "\n", encoding="utf-8")
            (item.path / "transcript.srt").write_text(t.to_srt(), encoding="utf-8")
        return t
    return run


def summarize(settings: Settings, item: Item, kind: str = "lecture") -> Callable[[Job], object]:
    def run(job: Job):
        s = llm.check_llm(settings) or settings
        sections, language = sections_for(item)
        result = Summarizer(llm.build_chat_model(s), s.models.llm_model).summarize(
            sections, kind, language, item.path,
            on_progress=job.progress, should_stop=job.should_stop)
        if result is not None:
            (item.path / "summary.md").write_text(result.to_markdown(), encoding="utf-8")
        return result
    return run


def prepare_chat(settings: Settings, item: Item) -> Callable[[Job], object]:
    def run(job: Job):
        s = llm.check_llm(settings, embeddings=True) or settings
        index = chat_index(s, item)
        ok = index.build(chunks_for(item), on_progress=job.progress, should_stop=job.should_stop)
        return index if ok else None
    return run


def make_exam(settings: Settings, item: Item, count: int = 10, types: str = "mixed",
              level: str = "medium", kind: str = "lecture") -> Callable[[Job], object]:
    def run(job: Job):
        s = llm.check_llm(settings) or settings
        sections, language = sections_for(item)
        maker = ExamMaker(llm.build_chat_model(s, temperature=0.7), s.models.llm_model)
        exam = maker.make(sections, language, item.path, count=count, types=types, level=level,
                          kind=kind, on_progress=job.progress, should_stop=job.should_stop)
        if exam is not None:
            (item.path / "exam.md").write_text(exam.to_markdown(), encoding="utf-8")
        return exam
    return run


def download_models(settings: Settings) -> Callable[[Job], object]:
    """Download whatever is missing: the Whisper size, then the Ollama models.

    Whisper comes first because it does not need Ollama. Other programs
    (LM Studio...) download their own models, so only Whisper is fetched then.
    """
    def run(job: Job):
        cache = settings.data_dir / "models"
        whisper = settings.models.whisper_model
        need_whisper = not doctor.whisper_downloaded(whisper, cache)
        installed: list[str] | None = []
        pulls: list[str] = []
        if settings.llm_engine == "ollama":
            installed = doctor.ollama_models(settings.llm_url)
            wanted = dict.fromkeys([settings.models.llm_model, settings.models.embed_model])
            pulls = [m for m in wanted if installed is None or not doctor.has_model(installed, m)]
        steps = int(need_whisper) + len(pulls)
        done = 0
        job.progress(0, max(1, steps))
        if need_whisper:
            if not doctor.prefetch_whisper(whisper, cache):
                raise RuntimeError("faster-whisper is not installed.")
            done += 1
            job.progress(done, steps)
        if pulls and installed is None:
            raise llm.LLMUnavailable(f"Ollama is not running. {doctor.OLLAMA_HELP}")
        for model in pulls:
            if job.should_stop():
                return None
            ok = doctor.pull_ollama(
                settings.llm_url, model, should_stop=job.should_stop,
                on_progress=lambda d, t, base=done: job.progress(base + (d / t if t else 0), steps))
            if not ok:
                return None
            done += 1
            job.progress(done, steps)
        job.progress(1, 1)
        return [whisper] * need_whisper + pulls

    return run


# ----- chat outside jobs (answers are quick) -----

def chat_index(settings: Settings, item: Item) -> rag.ChatIndex:
    return rag.ChatIndex(item.path, llm.build_embeddings(settings), settings.models.embed_model)


def chat_ready(item: Item) -> bool:
    info = item.path / rag.INDEX_DIR / "index.json"
    try:
        return json.loads(info.read_text(encoding="utf-8")).get("complete") is True
    except (OSError, ValueError):
        return False


def open_chat(settings: Settings, item: Item, kind: str = "lecture") -> rag.ChatSession:
    kind = "document" if item.kind == "document" else kind
    return rag.ChatSession(llm.build_chat_model(settings), chat_index(settings, item), item.path, kind)
