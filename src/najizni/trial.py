"""A trial run with the real models, to test Najizni on a new computer.

    python scripts/try_real.py lecture.mp3            # a short recording (3-5 minutes)
    python scripts/try_real.py                         # only the built-in Arabic sample text
    python scripts/try_real.py lecture.mp3 --whisper fast --no-content

Every step runs for real: transcription, summary, chat and a short exam.
Each one is timed, and a failure is written down before moving on, so one
run shows everything that works and everything that does not. The result
is saved as `najizni-report.md`, to read and then share for help.
"""

from __future__ import annotations

import argparse
import platform
import sys
import time
import traceback
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from . import config, doctor, media, tasks
from .jobs import Job
from .library import Library
from .llm import LLMUnavailable

SUBJECT = "Test run"
REPORT = "najizni-report.md"
EXAM_QUESTIONS = 5
PACKAGES = ("faster-whisper", "av", "langchain", "langchain-ollama", "langchain-openai",
            "langchain-chroma", "chromadb", "flet", "pypdf", "python-docx")

SAMPLE_NAME = "najizni-sample-ar.txt"
SAMPLE_AR = """\
دورة الماء في الطبيعة

يتحرك الماء على الأرض في دورة مستمرة لا تتوقف. تبدأ الدورة عندما تسخّن الشمس مياه البحار والأنهار، فيتبخر جزء منها ويصعد إلى الجو على شكل بخار.
عندما يرتفع بخار الماء يبرد، فيتكاثف ويتحول إلى قطرات صغيرة تتجمع لتكوّن السحب. وتحمل الرياح السحب من مكان إلى آخر.
إذا ثقلت القطرات في السحب سقطت على الأرض على شكل مطر أو ثلج أو برد، وتسمى هذه المرحلة الهطول.
بعد الهطول يجري جزء من الماء على سطح الأرض إلى الأنهار ثم إلى البحار، ويتسرب جزء آخر إلى باطن الأرض فيكوّن المياه الجوفية التي نستخرجها من الآبار.
وتمتص النباتات الماء من التربة ثم تطلق جزءًا منه إلى الجو من أوراقها في عملية تسمى النتح.
دورة الماء مهمة لأنها توزع المياه العذبة على اليابسة، وتنظم درجة حرارة الأرض، وتحافظ على حياة النباتات والحيوانات والإنسان.
"""

QUESTIONS = {
    "ar": ["ما الموضوع الرئيسي؟", "ما المقصود بالنتح، وأين ذُكر؟"],
    "en": ["What is the main topic?", "Name one important point and where it is mentioned."],
}


@dataclass
class Step:
    file: str
    name: str
    ok: bool | None  # None: skipped
    seconds: float = 0.0
    detail: str = ""
    error: str = ""


class Trial:
    def __init__(self, settings: config.Settings, hw: config.Hardware,
                 no_content: bool = False, out=print):
        self.settings = settings
        self.hw = hw
        self.no_content = no_content
        self.out = out
        self.steps: list[Step] = []
        self.checks: list[doctor.Check] = []
        self.library = Library(settings.data_dir / "library")

    # ----- running -----

    def run(self, files: list[Path], sample: bool = True) -> list[Step]:
        self.out("Checking the setup...")
        self.checks = doctor.run_checks(self.settings, self.hw)
        for c in self.checks:
            self.out(f"  [{'OK' if c.ok else 'FAIL'}] {c.name}: {c.detail}")
        if sample:
            files = [*files, self._write_sample()]
        for path in files:
            self._file(path)
        return self.steps

    def _write_sample(self) -> Path:
        folder = self.settings.data_dir / "trial"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / SAMPLE_NAME
        path.write_text(SAMPLE_AR, encoding="utf-8")
        return path

    def _file(self, path: Path) -> None:
        kind = media.kind_of(path)
        self.out(f"\n== {path.name} ==")
        if kind == "unsupported":
            self.steps.append(Step(path.name, "add file", False, error=f"Unsupported file type: {path.suffix}"))
            return
        item = self.library.add(path, kind, subject=SUBJECT)
        have_text = True
        if kind == "media":
            have_text = self._step(path.name, "transcribe", lambda: self._transcribe(item))
        for name, fn in (("summarize", self._summarize), ("chat", self._chat), ("exam", self._exam)):
            if not have_text:
                self.steps.append(Step(path.name, name, None, detail="skipped: needs the transcript"))
                continue
            self._step(path.name, name, lambda fn=fn: fn(item))

    def _step(self, file: str, name: str, fn) -> bool:
        self.out(f"{name}...")
        start = time.monotonic()
        try:
            detail = fn()
        except (LLMUnavailable, tasks.NeedsTranscript, media.MediaError) as exc:
            step = Step(file, name, False, time.monotonic() - start, error=str(exc))
        except Exception as exc:  # noqa: BLE001 - every failure goes into the report
            tb = traceback.format_exc().strip().splitlines()
            step = Step(file, name, False, time.monotonic() - start,
                        error=f"{exc.__class__.__name__}: {exc}\n"
                        + "\n".join(tb[:1] + tb[-14:]))  # header + the last frames
        else:
            step = Step(file, name, True, time.monotonic() - start, detail=detail or "")
        self.steps.append(step)
        status = "OK" if step.ok else "FAILED"
        self.out(f"\r{name}: {status} in {_duration(step.seconds)}"
                 + (f" — {step.error.splitlines()[0]}" if step.error else "") + " " * 20)
        return bool(step.ok)

    def _job(self, title: str, task: str, item, run):
        """Run a task's job in this thread, printing its progress."""
        job = Job(0, title, task, item.id, run)
        start = time.monotonic()

        def progress(done: float, total: float) -> None:
            Job.progress(job, done, total)
            frac = job.fraction
            self.out(f"\r  {task} {frac:4.0%}  ({_duration(time.monotonic() - start)})", end="")

        job.progress = progress
        return run(job)

    def _transcribe(self, item) -> str:
        start = time.monotonic()
        t = self._job(item.title, "transcribe", item, tasks.transcribe(self.settings, item))
        if t is None:
            raise RuntimeError("Stopped before the end.")
        lines = [s.text for s in t.segments]
        speed = t.duration / max(0.001, time.monotonic() - start)
        device = tasks.shared_transcriber(self.settings).device  # "cpu" after a GPU problem
        detail = (f"Whisper {t.model} on {device}, language {t.language}, {len(lines)} lines, "
                  f"{_duration(t.duration)} of audio, about {speed:.1f}× real time")
        return detail + self._sample(" ".join(lines[:5]))

    def _summarize(self, item) -> str:
        result = self._job(item.title, "summarize", item,
                           tasks.summarize(self.settings, item, "lecture"))
        return f"{len(result.sections)} section(s)" + self._sample(result.to_markdown())

    def _chat(self, item) -> str:
        self._job(item.title, "chat", item, tasks.prepare_chat(self.settings, item))
        _, language = tasks.sections_for(item)
        session = tasks.open_chat(self.settings, item)
        session.clear()
        parts = []
        for q in QUESTIONS["ar" if language == "ar" else "en"]:
            answer = session.ask(q)
            cites = ", ".join(s.cite for s in answer.sources) or "no sources"
            parts.append(f"Q: {q}\nA: {answer.text if not self.no_content else '(hidden)'}\n"
                         f"Sources: {cites}")
        if any(p.endswith("Sources: no sources") for p in parts):
            parts.append("Note: an answer came back without sources.")
        return "\n\n".join(parts)

    def _exam(self, item) -> str:
        exam = self._job(item.title, "exam", item,
                         tasks.make_exam(self.settings, item, count=EXAM_QUESTIONS))
        n = len(exam.questions)
        detail = f"{n} of {EXAM_QUESTIONS} questions passed the checks"
        if n:
            q = exam.questions[0]
            detail += self._sample(f"{q.question} → {q.answer}")
        if n == 0:
            raise RuntimeError("No question passed the checks.")
        return detail

    def _sample(self, text: str, limit: int = 400) -> str:
        if self.no_content:
            return ""
        text = text.strip()
        return "\n\n" + (text[:limit] + ("…" if len(text) > limit else ""))

    # ----- report -----

    def report(self) -> str:
        s, hw, m = self.settings, self.hw, self.settings.models
        gpu = "NVIDIA GPU" if hw.nvidia_gpu else ("Apple Silicon" if hw.apple_silicon else "none")
        out = [
            "# Najizni trial report", "",
            f"- System: {platform.platform()} ({hw.machine}), {hw.ram_gb} GB RAM, GPU: {gpu}",
            f"- Python: {sys.version.split()[0]}",
            f"- Packages: {', '.join(_versions())}",
            f"- Model program: {s.engine_name} at {s.llm_url}",
            (f"- Chat model: {m.llm_model or 'first loaded'} · Embedding model: "
            f"{m.embed_model or 'first loaded'}"),
            f"- Whisper: {m.whisper_model} on {m.whisper_device} ({m.whisper_compute_type})",
            "", "## Setup checks", "",
        ]
        out += [f"- {'OK' if c.ok else 'FAIL'} — {c.name}: {c.detail}"
                + (f" ({c.fix})" if c.fix and not c.ok else "") for c in self.checks]
        out += ["", "## Steps", "", "| File | Step | Result | Time |", "|---|---|---|---|"]
        for st in self.steps:
            result = "skipped" if st.ok is None else ("OK" if st.ok else "FAILED")
            out.append(f"| {st.file} | {st.name} | {result} | {_duration(st.seconds)} |")
        for st in self.steps:
            if st.ok is None or not (st.detail or st.error):
                continue
            out += ["", f"### {st.file} › {st.name}", ""]
            if st.detail:
                out.append(st.detail)
            if st.error:
                out += ["```", st.error, "```"]
        ok = sum(st.ok is True for st in self.steps)
        out += ["", f"**{ok} of {len(self.steps)} steps passed.**", ""]
        return "\n".join(out)


def _duration(seconds: float) -> str:
    seconds = round(seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else (f"{m}m {s:02d}s" if m else f"{s}s")


def _versions() -> list[str]:
    found = []
    for name in PACKAGES:
        try:
            found.append(f"{name} {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            found.append(f"{name} (missing)")
    return found


def _print(text: str = "", end: str = "\n") -> None:
    print(text, end=end, flush=True)


def main(argv: list[str] | None = None) -> int:
    from .cli import _with_overrides

    parser = argparse.ArgumentParser(description="Try Najizni with the real models.")
    parser.add_argument("files", nargs="*", type=Path,
                        help="short recordings or documents (3-5 minute recordings are best)")
    parser.add_argument("--whisper", choices=config.WHISPER_CHOICES[1:], metavar="SIZE",
                        help="Whisper size for this run: fast, balanced, best, or an exact size")
    parser.add_argument("--model", help="chat model for this run")
    parser.add_argument("--no-sample", action="store_true", help="skip the built-in Arabic text")
    parser.add_argument("--no-content", action="store_true",
                        help="leave the files' text out of the report")
    parser.add_argument("--report", type=Path, default=Path(REPORT), help="where to save the report")
    args = parser.parse_args(argv)

    missing = [f for f in args.files if not f.exists()]
    if missing:
        print("File not found: " + ", ".join(map(str, missing)))
        return 1
    if not args.files and args.no_sample:
        print("Nothing to try: give a file, or leave out --no-sample.")
        return 1

    hw = config.detect_hardware()
    settings = _with_overrides(config.load_settings(hw), args)
    trial = Trial(settings, hw, no_content=args.no_content, out=_print)
    trial.run(args.files, sample=not args.no_sample)
    args.report.write_text(trial.report(), encoding="utf-8")
    ok = sum(st.ok is True for st in trial.steps)
    print(f"\n{ok} of {len(trial.steps)} steps passed. Report saved to {args.report.resolve()}")
    print("Read it, then paste it into the chat to get help with anything that failed.")
    return 0 if all(st.ok is not False for st in trial.steps) else 1
