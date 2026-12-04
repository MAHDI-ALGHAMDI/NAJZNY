"""Command line for trying Najizni before the desktop app exists.

    najizni transcribe lecture.mp4 [--lang ar|en]
    najizni summarize lecture.mp4 [--kind lecture|meeting]
    najizni summarize notes.pdf

Results are saved in the library folder (see `python scripts/setup.py`), so
running a command again on the same file reuses the saved transcript and
resumes unfinished work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

from . import config, content, media
from .documents import DocumentError, load_document
from .transcribe import Transcriber, Transcript, format_time


def library_dir(settings: config.Settings, source: Path) -> Path:
    """One folder per source file: readable name plus a short hash of its path."""
    digest = hashlib.sha1(str(source.resolve()).encode("utf-8")).hexdigest()[:8]
    stem = re.sub(r"[^\w\-]+", "_", source.stem, flags=re.UNICODE).strip("_")[:40] or "file"
    return settings.data_dir / "library" / f"{stem}-{digest}"


def _bar(done: float, total: float, start: float, label: str) -> None:
    frac = 0 if total <= 0 else min(1.0, done / total)
    eta = ""
    elapsed = time.monotonic() - start
    if 0 < frac < 1 and elapsed > 5:
        eta = f"  ~{format_time(elapsed / frac - elapsed)} left"
    filled = int(frac * 30)
    print(f"\r{label} [{'#' * filled}{'.' * (30 - filled)}] {frac:4.0%}{eta}   ",
          end="", flush=True)


def get_transcript(settings: config.Settings, source: Path, lang: str | None) -> Transcript:
    job = library_dir(settings, source)
    saved = job / "transcript.json"
    if saved.exists():
        data = json.loads(saved.read_text(encoding="utf-8"))
        print(f"Using the saved transcript in {job}")
        return Transcript.from_dict(data)
    m = settings.models
    print(f"Transcribing with Whisper {m.whisper_model} on {m.whisper_device}. "
          "The first run downloads the model.")
    start = time.monotonic()
    t = Transcriber(settings).transcribe(
        source, job, language=lang,
        on_progress=lambda d, tot: _bar(d, tot, start, "Transcribing"),
    )
    print()
    return t


def cmd_transcribe(args, settings) -> int:
    t = get_transcript(settings, args.file, args.lang)
    job = library_dir(settings, args.file)
    (job / "transcript.txt").write_text(t.text + "\n", encoding="utf-8")
    (job / "transcript.srt").write_text(t.to_srt(), encoding="utf-8")
    print(f"Language: {t.language} · {len(t.segments)} lines · {format_time(t.duration)}")
    print(f"Saved transcript.txt, transcript.srt and transcript.json in {job}")
    return 0


def cmd_summarize(args, settings) -> int:
    from .llm import LLMUnavailable, build_chat_model, check_llm
    from .summarize import Summarizer

    try:
        check_llm(settings)
    except LLMUnavailable as exc:
        print(exc)
        return 1

    if media.kind_of(args.file) == "document":
        doc = load_document(args.file)
        sections = content.sections_from_document(doc)
        language = content.detect_language(doc.text)
    else:
        t = get_transcript(settings, args.file, args.lang)
        sections = content.sections_from_transcript(t)
        language = t.language if t.language in ("ar", "en") else content.detect_language(t.text)

    print(f"Summarizing {len(sections)} section(s) with {settings.models.llm_model}...")
    start = time.monotonic()
    job = library_dir(settings, args.file)
    result = Summarizer(build_chat_model(settings), settings.models.llm_model).summarize(
        sections, args.kind, language, job,
        on_progress=lambda d, tot: _bar(d, tot, start, "Summarizing"),
    )
    print()
    md = result.to_markdown()
    (job / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Saved summary.md and summary.json in {job}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="najizni", description="Najizni command line")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("transcribe", help="transcribe an audio or video file")
    p.add_argument("file", type=Path)
    p.add_argument("--lang", choices=["ar", "en"], help="spoken language (default: detect)")
    p.set_defaults(func=cmd_transcribe)

    p = sub.add_parser("summarize", help="summarize a recording or a document")
    p.add_argument("file", type=Path)
    p.add_argument("--kind", choices=["lecture", "meeting"], default="lecture")
    p.add_argument("--lang", choices=["ar", "en"], help="spoken language (default: detect)")
    p.set_defaults(func=cmd_summarize)

    args = parser.parse_args(argv)
    if not args.file.exists():
        print(f"File not found: {args.file}")
        return 1
    kind = media.kind_of(args.file)
    if kind == "unsupported" or (args.command == "transcribe" and kind != "media"):
        print(f"Unsupported file type for {args.command}: {args.file.suffix}")
        return 1

    settings = config.load_settings()
    try:
        return args.func(args, settings)
    except (media.MediaError, DocumentError) as exc:
        print(exc)
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue where it left off.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
