"""Transcription with faster-whisper, built for long recordings.

The audio is processed in 10-minute chunks. After each chunk the result is
saved to a checkpoint file, so:

* a 4-hour lecture never needs more than one chunk of audio in memory,
* closing the app (or pressing Stop) loses at most the chunk in progress,
* running the same file again resumes where it stopped.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import media
from .config import Settings
from .storage import write_json_atomic

log = logging.getLogger(__name__)

CHUNK_SECONDS = 600
# Words in the errors CTranslate2 gives when NVIDIA's libraries are missing or too old.
_GPU_ERRORS = ("cuda", "cublas", "cudnn", "libcu", "nvidia")
CHECKPOINT_NAME = "transcript.partial.json"


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    source: str
    language: str
    duration: float
    segments: list[Segment] = field(default_factory=list)
    model: str = ""  # the Whisper size that wrote it ("" in files from before v0.6)

    @property
    def text(self) -> str:
        return "\n".join(s.text for s in self.segments)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Transcript:
        segs = [Segment(**s) for s in data.get("segments", [])]
        return cls(data["source"], data["language"], data["duration"], segs,
                   data.get("model", ""))

    def to_srt(self) -> str:
        blocks = [
            f"{i}\n{_srt_time(s.start)} --> {_srt_time(s.end)}\n{s.text}\n"
            for i, s in enumerate(self.segments, 1)
        ]
        return "\n".join(blocks)


def format_time(seconds: float) -> str:
    """12:40 or 1:02:05, as shown next to transcript lines and chat citations."""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _srt_time(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


ProgressFn = Callable[[float, float], None]  # (seconds done, total seconds)
StopFn = Callable[[], bool]


class Transcriber:
    """Loads the Whisper model once and transcribes files chunk by chunk.

    `model_factory` exists so tests can pass a fake model instead of
    downloading a real one.
    """

    def __init__(self, settings: Settings, model_factory: Callable[[], object] | None = None):
        self.settings = settings
        self._factory = model_factory or self._load_model
        self._model = None
        self.device = settings.models.whisper_device

    def _load_model(self):
        from faster_whisper import WhisperModel

        m = self.settings.models
        on_gpu = self.device == "cuda"
        return WhisperModel(
            m.whisper_model,
            device=self.device,
            compute_type=m.whisper_compute_type if on_gpu else "int8",
            download_root=str(self.settings.data_dir / "models"),
        )

    @property
    def model(self):
        if self._model is None:
            try:
                self._model = self._factory()
            except Exception as exc:
                if not self._use_cpu_instead(exc):
                    raise
                self._model = self._factory()
        return self._model

    def _use_cpu_instead(self, exc: Exception) -> bool:
        """After a GPU error, switch to the CPU: slower, but the transcription finishes.

        An NVIDIA card without CUDA 12 and cuDNN 9 fails like this, at load
        time or on the first chunk.
        """
        if self.device == "cpu" or not any(w in str(exc).lower() for w in _GPU_ERRORS):
            return False
        log.warning("Whisper cannot use the GPU (%s); using the CPU instead", exc)
        self.device = "cpu"
        self._model = None
        return True

    def _chunk(self, audio, start: float, language: str | None):
        """Transcribe one chunk: its rows and the language Whisper heard."""
        for attempt in (1, 2):
            try:
                segments, info = self.model.transcribe(
                    audio,
                    language=language,
                    vad_filter=True,  # skips silence: faster, fewer made-up words
                    beam_size=5,
                )
                # The segments are produced while this list is read, so GPU
                # errors show up here too.
                rows = [
                    [round(start + s.start, 2), round(start + s.end, 2), s.text.strip()]
                    for s in segments
                    if s.text.strip()
                ]
                return rows, info.language
            except Exception as exc:
                if attempt == 2 or not self._use_cpu_instead(exc):
                    raise
        raise AssertionError("unreachable")

    def transcribe(
        self,
        path: str | Path,
        work_dir: str | Path,
        language: str | None = None,
        on_progress: ProgressFn | None = None,
        should_stop: StopFn | None = None,
    ) -> Transcript | None:
        """Transcribe `path`, keeping progress in `work_dir`.

        `language` is "ar", "en", or None to detect it from the first chunk.
        Returns None if stopped early; calling again later resumes.
        """
        path = Path(path)
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        ckpt_path = work_dir / CHECKPOINT_NAME

        stat = path.stat()
        # The model is part of it: progress made with another Whisper size is
        # not mixed into this one.
        model_name = self.settings.models.whisper_model
        fingerprint = {"name": path.name, "size": stat.st_size, "mtime": stat.st_mtime,
                       "model": model_name}
        state = self._load_checkpoint(ckpt_path, fingerprint)
        if state is None:
            state = {
                "fingerprint": fingerprint,
                "chunk_seconds": CHUNK_SECONDS,
                "duration": media.duration_seconds(path),
                "language": language,
                "chunks": {},
            }
        duration = state["duration"]
        chunk = state["chunk_seconds"]
        n_chunks = max(1, math.ceil(duration / chunk))

        for i in range(n_chunks):
            if str(i) in state["chunks"]:
                continue
            if should_stop and should_stop():
                return None
            if on_progress:
                on_progress(min(i * chunk, duration), duration)

            start = i * chunk
            audio = media.read_audio(path, start, chunk)
            rows = []
            if audio.size:
                rows, heard = self._chunk(audio, start, state["language"])
                if state["language"] is None:
                    # Keep one language for the whole file once detected.
                    state["language"] = heard
            state["chunks"][str(i)] = rows
            write_json_atomic(ckpt_path, state)

        if on_progress:
            on_progress(duration, duration)

        segments = [
            Segment(*row)
            for i in range(n_chunks)
            for row in state["chunks"][str(i)]
        ]
        result = Transcript(path.name, state["language"] or "unknown", duration, segments,
                            model_name)
        write_json_atomic(work_dir / "transcript.json", result.to_dict())
        ckpt_path.unlink(missing_ok=True)
        return result

    @staticmethod
    def _load_checkpoint(ckpt_path: Path, fingerprint: dict) -> dict | None:
        if not ckpt_path.exists():
            return None
        try:
            state = json.loads(ckpt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        # A different (or edited) file, or another model, must not reuse old progress.
        if state.get("fingerprint") != fingerprint:
            return None
        return state
