"""Command line for trying Najizni before the desktop app exists.

    najizni transcribe lecture.mp4 [--subject History] [--lang ar|en]
    najizni summarize lecture.mp4 [--subject History] [--kind lecture|meeting]
    najizni chat lecture.mp4 [-q "What is entropy?"]   # no -q: ask in a loop
    najizni exam lecture.mp4 [--count 10] [--type mixed|mcq|short] [--level easy|medium|hard]
    najizni library                     # subjects and how many files each has
    najizni library History             # the files in one subject
    najizni subject add|rename|delete ...
    najizni move lecture.mp4 Physics
    najizni models                      # the model program, its models, the Whisper size

Model choices made in the app's Settings apply here too. For one run:
    najizni transcribe lecture.mp4 --whisper fast     # fast, balanced, best or a size
    najizni summarize lecture.mp4 --model llama3.1:8b

Every file goes into the library, under a subject (Unsorted if none is
given). Running a command again on the same file reuses saved results and
resumes unfinished work.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

from . import config, media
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


def get_sections(settings: config.Settings, item: Item, lang: str | None):
    """The file's sections (about 25 minutes, or a few pages, each) and its language."""
    from .tasks import sections_for

    if item.kind == "document":
        return sections_for(item)
    return sections_for(item, get_transcript(settings, item, lang))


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
        settings = check_llm(settings) or settings
    except LLMUnavailable as exc:
        print(exc)
        return 1

    item = _add(settings, args)
    sections, language = get_sections(settings, item, args.lang)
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
        settings = check_llm(settings, embeddings=True) or settings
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


_CHOICES = {"a": 0, "b": 1, "c": 2, "d": 3, "1": 0, "2": 1, "3": 2, "4": 3,
            "أ": 0, "ا": 0, "ب": 1, "ج": 2, "د": 3}
_YES = {"y", "yes", "ن", "نعم"}


def take_exam(exam) -> tuple[int, int]:
    """Ask every question in the terminal. Returns (right, total)."""
    letters = exam.letters()
    right = 0
    for n, q in enumerate(exam.questions, 1):
        print(f"\n{n}/{len(exam.questions)}. {q.question}")
        if q.type == "mcq":
            for i, opt in enumerate(q.options):
                print(f"   {letters[i]}) {opt}")
            choice = _CHOICES.get(input("Your answer: ").strip().lower().rstrip(")"))
            ok = choice is not None and q.is_correct(choice)
            print("Correct!" if ok else f"Not quite. The answer is {letters[q.correct]}) {q.answer}")
        else:
            input("Your answer: ")
            print(f"Model answer: {q.answer}")
            ok = input("Did you get it right? (y/n): ").strip().lower() in _YES
        right += ok
        print(f"   {q.explanation} [{q.cite}]")
    return right, len(exam.questions)


def cmd_exam(args, settings) -> int:
    from .exam import CHECKPOINT_NAME, EXAM_FILE, ExamMaker, load_exam
    from .llm import LLMUnavailable, build_chat_model, check_llm

    try:
        settings = check_llm(settings) or settings
    except LLMUnavailable as exc:
        print(exc)
        return 1

    item = _add(settings, args)
    sections, language = get_sections(settings, item, args.lang)
    if not sections:
        print("This file has no text to make an exam from.")
        return 1
    # A little more variety than summaries: a new exam should not repeat the last one.
    maker = ExamMaker(build_chat_model(settings, temperature=0.7), settings.models.llm_model)
    key = maker.job_key(sections, language, args.count, args.type, args.level, args.kind)
    if args.new:
        for name in (EXAM_FILE, CHECKPOINT_NAME):
            (item.path / name).unlink(missing_ok=True)
    exam = load_exam(item.path)
    if exam and exam.key == key:
        print("Using the saved exam. Add --new for new questions.")
    else:
        print(f"Writing {args.count} questions from {len(sections)} section(s) "
              f"with {settings.models.llm_model}...")
        start = time.monotonic()
        exam = maker.make(
            sections, language, item.path, count=args.count, types=args.type,
            level=args.level, kind=args.kind,
            on_progress=lambda d, tot: _bar(d, tot, start, "Writing"),
        )
        print()
        if len(exam.questions) < args.count:
            print(f"Made {len(exam.questions)} good questions out of {args.count}: "
                  "the others did not pass the checks.")
    (item.path / "exam.md").write_text(exam.to_markdown(), encoding="utf-8")
    print(f"Saved exam.md (questions, then answers) in {item.path}")
    if args.no_quiz or not exam.questions:
        return 0
    right, total = take_exam(exam)
    print(f"\nScore: {right} / {total} ({right / total:.0%})")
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


def cmd_models(args, settings) -> int:
    from . import llm

    m = settings.models
    print(f"Program: {settings.engine_name} at {settings.llm_url}")
    print(f"Chat model: {m.llm_model or '(first loaded model)'}")
    print(f"Embedding model: {m.embed_model or '(first loaded embedding model)'}")
    size = m.whisper_model
    download = config.WHISPER_SIZES.get(size, ("?",))[0]
    print(f"Whisper: {size} on {m.whisper_device} ({download} download)")
    if not config.is_local_url(settings.llm_url):
        print("\nThis address is not on this computer or your home network, so it is not used.")
        return 1
    found = llm.list_models(settings)
    if found is None:
        print(f"\n{settings.engine_name} is not running, so its models cannot be listed.")
        return 1
    print(f"\nInstalled in {settings.engine_name}:")
    for name in found:
        kind = "embedding" if llm.is_embedding_model(name) else "chat"
        print(f"  {name}  ({kind})")
    if not found:
        print("  (none)")
    print("\nWhisper sizes: " + ", ".join(config.WHISPER_SIZES)
          + "  (presets: " + ", ".join(f"{k}={v}" for k, v in config.WHISPER_PRESETS.items()) + ")")
    return 0


def _with_overrides(settings: config.Settings, args) -> config.Settings:
    """Apply --whisper and --model for this run only."""
    models = settings.models
    if getattr(args, "whisper", None):
        models = replace(models, whisper_model=config.whisper_size(args.whisper, models.whisper_model))
    if getattr(args, "model", None):
        models = replace(models, llm_model=args.model)
    return replace(settings, models=models)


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

    p = sub.add_parser("exam", help="make an exam from a recording or a document, and take it")
    p.add_argument("file", type=Path)
    p.add_argument("--subject", help="library subject, e.g. History (created if new)")
    p.add_argument("--count", type=int, default=10, choices=range(1, 51), metavar="1-50",
                   help="number of questions (default 10)")
    p.add_argument("--type", choices=["mixed", "mcq", "short"], default="mixed",
                   help="multiple choice, short answer, or both (default)")
    p.add_argument("--level", choices=["easy", "medium", "hard"], default="medium")
    p.add_argument("--kind", choices=["lecture", "meeting"], default="lecture")
    p.add_argument("--lang", choices=["ar", "en"], help="spoken language (default: detect)")
    p.add_argument("--new", action="store_true", help="write new questions")
    p.add_argument("--no-quiz", action="store_true", help="only save the exam, do not ask it")
    p.set_defaults(func=cmd_exam, needs_file=True)

    for name in ("transcribe", "summarize", "chat", "exam"):
        p = sub.choices[name]
        p.add_argument("--whisper", choices=config.WHISPER_CHOICES[1:], metavar="SIZE",
                       help="Whisper size for this run: fast, balanced, best, or "
                            + ", ".join(config.WHISPER_SIZES))
        if name != "transcribe":
            p.add_argument("--model", help="chat model for this run, e.g. qwen2.5:14b")

    p = sub.add_parser("models", help="show the model program, its models and the Whisper size")
    p.set_defaults(func=cmd_models, needs_file=False)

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

    settings = _with_overrides(config.load_settings(), args)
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
