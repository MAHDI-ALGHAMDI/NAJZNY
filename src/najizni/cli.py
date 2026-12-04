"""Command line for trying Najizni before the desktop app exists.

    najizni transcribe lecture.mp4 [--subject History] [--lang ar|en]
    najizni summarize lecture.mp4 [--subject History] [--kind lecture|meeting]
    najizni chat lecture.mp4 [-q "What is entropy?"]   # no -q: ask in a loop
    najizni library                     # subjects and how many files each has
    najizni library History             # the files in one subject
    najizni subject add|rename|delete ...
    najizni move lecture.mp4 Physics

Every file goes into the library, under a subject (Unsorted if none is
given). Running a command again on the same file reuses saved results and
resumes unfinished work.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import config, content, media
from .documents import DocumentError, load_document
from .library import Item, Library, LibraryError
from .transcribe import Transcriber, Transcript, format_time


def open_library(settings: config.Settings) -> Library:
    return Library(settings.data_dir / "library")


def _bar(done: float, total: float, start: float, label: str) -> None:
    frac = 0 if total <= 0 else min(1.0, done / total)
    eta = ""
    elapsed = time.monotonic() - start
    if 0 < frac < 1 and elapsed > 5:
        eta = f"  ~{format_time(elapsed / frac - elapsed)} left"
    filled = int(frac * 30)
    print(f"\r{label} [{'#' * filled}{'.' * (30 - filled)}] {frac:4.0%}{eta}   ",
          end="", flush=True)


def _add(settings, args) -> Item:
    item = open_library(settings).add(args.file, media.kind_of(args.file), subject=args.subject)
    print(f"Library: {item.subject} › {item.title}")
    return item


def get_transcript(settings: config.Settings, item: Item, lang: str | None) -> Transcript:
    saved = item.path / "transcript.json"
    if saved.exists():
        print("Using the saved transcript.")
        return Transcript.from_dict(json.loads(saved.read_text(encoding="utf-8")))
    m = settings.models
    print(f"Transcribing with Whisper {m.whisper_model} on {m.whisper_device}. "
          "The first run downloads the model.")
    start = time.monotonic()
    t = Transcriber(settings).transcribe(
        item.source, item.path, language=lang,
        on_progress=lambda d, tot: _bar(d, tot, start, "Transcribing"),
    )
    print()
    return t


def cmd_transcribe(args, settings) -> int:
    item = _add(settings, args)
    t = get_transcript(settings, item, args.lang)
    (item.path / "transcript.txt").write_text(t.text + "\n", encoding="utf-8")
    (item.path / "transcript.srt").write_text(t.to_srt(), encoding="utf-8")
    print(f"Language: {t.language} · {len(t.segments)} lines · {format_time(t.duration)}")
    print(f"Saved transcript.txt, transcript.srt and transcript.json in {item.path}")
    return 0


def cmd_summarize(args, settings) -> int:
    from .llm import LLMUnavailable, build_chat_model, check_llm
    from .summarize import Summarizer

    try:
        check_llm(settings)
    except LLMUnavailable as exc:
        print(exc)
        return 1

    item = _add(settings, args)
    if item.kind == "document":
        doc = load_document(item.source)
        sections = content.sections_from_document(doc)
        language = content.detect_language(doc.text)
    else:
        t = get_transcript(settings, item, args.lang)
        sections = content.sections_from_transcript(t)
        language = t.language if t.language in ("ar", "en") else content.detect_language(t.text)

    print(f"Summarizing {len(sections)} section(s) with {settings.models.llm_model}...")
    start = time.monotonic()
    result = Summarizer(build_chat_model(settings), settings.models.llm_model).summarize(
        sections, args.kind, language, item.path,
        on_progress=lambda d, tot: _bar(d, tot, start, "Summarizing"),
    )
    print()
    md = result.to_markdown()
    (item.path / "summary.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Saved summary.md and summary.json in {item.path}")
    return 0


def _print_answer(answer) -> None:
    print(f"\nNajizni: {answer.text}")
    if answer.sources:
        print("Sources: " + "  ".join(f"[{s.cite}]" for s in answer.sources))


def cmd_chat(args, settings) -> int:
    from . import rag
    from .llm import LLMUnavailable, build_chat_model, build_embeddings, check_llm

    try:
        check_llm(settings, embeddings=True)
    except LLMUnavailable as exc:
        print(exc)
        return 1

    item = _add(settings, args)
    if item.kind == "document":
        chunks = rag.chunks_from_document(load_document(item.source))
        kind = "document"
    else:
        chunks = rag.chunks_from_transcript(get_transcript(settings, item, args.lang))
        kind = args.kind
    if not chunks:
        print("This file has no text to chat about.")
        return 1

    embed_model = settings.models.embed_model
    index = rag.ChatIndex(item.path, build_embeddings(settings), embed_model)
    if not index.is_ready(chunks):
        print(f"Preparing the chat: {len(chunks)} pieces with {embed_model}. This runs once per file.")
        start = time.monotonic()
        index.build(chunks, on_progress=lambda d, tot: _bar(d, tot, start, "Preparing"))
        print()

    session = rag.ChatSession(build_chat_model(settings), index, item.path, kind)
    if args.new:
        session.clear()
    if args.question:
        for q in args.question:
            _print_answer(session.ask(q))
        return 0

    print("Ask anything about this file, in Arabic or English. An empty line ends the chat.")
    while True:
        try:
            q = input("\nYou: ").strip()
        except EOFError:
            break
        if not q:
            break
        _print_answer(session.ask(q))
    return 0


def cmd_library(args, settings) -> int:
    lib = open_library(settings)
    if args.subject is None:
        for name in lib.subjects():
            print(f"{name}  ({len(lib.items(name))} files)")
        return 0
    if lib.find_subject(args.subject) is None:
        print(f"There is no subject called “{args.subject}”.")
        return 1
    items = lib.items(args.subject)
    if not items:
        print("No files in this subject yet.")
    for item in items:
        done = [name for name, ok in item.results.items() if ok]
        print(f"{item.title}  [{', '.join(done) or 'nothing yet'}]  id: {item.id}")
    return 0


def cmd_subject(args, settings) -> int:
    lib = open_library(settings)
    if args.action == "add":
        print(f"Added subject “{lib.add_subject(args.name)}”.")
    elif args.action == "rename":
        if not args.new_name:
            print("Give the new name: najizni subject rename OLD NEW")
            return 1
        print(f"Renamed to “{lib.rename_subject(args.name, args.new_name)}”.")
    else:
        lib.delete_subject(args.name)
        print(f"Deleted subject “{args.name}”.")
    return 0


def cmd_move(args, settings) -> int:
    lib = open_library(settings)
    item = lib.find(args.file) if args.file.exists() else None
    target = item.id if item else str(args.file)  # a path, or an id from `najizni library`
    item = lib.move(target, args.subject)
    print(f"Moved “{item.title}” to {item.subject}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="najizni", description="Najizni command line")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("transcribe", help="transcribe an audio or video file")
    p.add_argument("file", type=Path)
    p.add_argument("--subject", help="library subject, e.g. History (created if new)")
    p.add_argument("--lang", choices=["ar", "en"], help="spoken language (default: detect)")
    p.set_defaults(func=cmd_transcribe, needs_file=True)

    p = sub.add_parser("summarize", help="summarize a recording or a document")
    p.add_argument("file", type=Path)
    p.add_argument("--subject", help="library subject, e.g. History (created if new)")
    p.add_argument("--kind", choices=["lecture", "meeting"], default="lecture")
    p.add_argument("--lang", choices=["ar", "en"], help="spoken language (default: detect)")
    p.set_defaults(func=cmd_summarize, needs_file=True)

    p = sub.add_parser("chat", help="ask questions about a recording or a document")
    p.add_argument("file", type=Path)
    p.add_argument("--subject", help="library subject, e.g. History (created if new)")
    p.add_argument("--kind", choices=["lecture", "meeting"], default="lecture")
    p.add_argument("--lang", choices=["ar", "en"], help="spoken language (default: detect)")
    p.add_argument("-q", "--question", action="append",
                   help="ask this and exit (can be given more than once)")
    p.add_argument("--new", action="store_true", help="forget the earlier conversation")
    p.set_defaults(func=cmd_chat, needs_file=True)

    p = sub.add_parser("library", help="list subjects, or the files in one subject")
    p.add_argument("subject", nargs="?")
    p.set_defaults(func=cmd_library, needs_file=False)

    p = sub.add_parser("subject", help="add, rename or delete a subject")
    p.add_argument("action", choices=["add", "rename", "delete"])
    p.add_argument("name")
    p.add_argument("new_name", nargs="?")
    p.set_defaults(func=cmd_subject, needs_file=False)

    p = sub.add_parser("move", help="move a file to another subject")
    p.add_argument("file", type=Path, help="the original file, or its library id")
    p.add_argument("subject")
    p.set_defaults(func=cmd_move, needs_file=False)

    args = parser.parse_args(argv)
    if args.needs_file:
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
    except (media.MediaError, DocumentError, LibraryError) as exc:
        print(exc)
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue where it left off.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
