"""Summaries of long lectures, meetings and documents (map-reduce).

1. Each section (about 25 minutes, or a few pages) is summarized on its own.
2. If the section summaries together are still too long, they are merged in
   rounds until they fit.
3. The final summary is written in a fixed structure (lecture or meeting).

Progress is saved after every section, so a long job resumes after a stop.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from langchain_core.output_parsers import StrOutputParser
from pydantic import BaseModel

from . import prompts
from .content import MAX_SECTION_CHARS, Section, label_in
from .llm import structured
from .schemas import LectureSummary, MeetingSummary
from .storage import write_json_atomic

CHECKPOINT_NAME = "summary.partial.json"
KINDS = {"lecture": LectureSummary, "meeting": MeetingSummary}

ProgressFn = Callable[[int, int], None]  # (steps done, total steps)
StopFn = Callable[[], bool]


@dataclass
class SectionSummary:
    label: str
    text: str


@dataclass
class SummaryResult:
    kind: str  # "lecture" or "meeting"
    language: str
    overview: dict  # LectureSummary or MeetingSummary, as a dict
    sections: list[SectionSummary] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def to_markdown(self) -> str:
        h = _HEADINGS["ar" if self.language == "ar" else "en"]
        o = self.overview
        out = [f"# {h['summary']}", "", o["summary"], "", f"## {h['key_points']}"]
        out += [f"- {p}" for p in o.get("key_points", [])]
        if o.get("terms"):
            out += ["", f"## {h['terms']}"]
            out += [f"- **{t['term']}**: {t['meaning']}" for t in o["terms"]]
        if o.get("decisions"):
            out += ["", f"## {h['decisions']}"] + [f"- {d}" for d in o["decisions"]]
        if o.get("action_items"):
            out += ["", f"## {h['actions']}"]
            for a in o["action_items"]:
                extra = ", ".join(x for x in (a.get("owner"), a.get("due")) if x)
                out.append(f"- {a['task']}" + (f" ({extra})" if extra else ""))
        if len(self.sections) > 1:
            out += ["", f"## {h['sections']}"]
            for s in self.sections:
                out += ["", f"### {label_in(s.label, self.language)}", "", s.text]
        return "\n".join(out) + "\n"


_HEADINGS = {
    "en": {"summary": "Summary", "key_points": "Key points", "terms": "Terms",
           "decisions": "Decisions", "actions": "Action items", "sections": "Section summaries"},
    "ar": {"summary": "الملخص", "key_points": "النقاط الرئيسية", "terms": "المصطلحات",
           "decisions": "القرارات", "actions": "المهام", "sections": "ملخص الأقسام"},
}


class Summarizer:
    """`llm` is a LangChain chat model; tests pass a fake one."""

    def __init__(self, llm, model_name: str = ""):
        self.llm = llm
        self.model_name = model_name

    def _ask(self, prompt, **values) -> str:
        return (prompt | self.llm | StrOutputParser()).invoke(values).strip()

    def summarize(
        self,
        sections: list[Section],
        kind: str,
        language: str,
        work_dir: str | Path,
        on_progress: ProgressFn | None = None,
        should_stop: StopFn | None = None,
    ) -> SummaryResult | None:
        """Summarize all sections. Returns None if stopped; calling again resumes."""
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {sorted(KINDS)}")
        if not sections:
            raise ValueError("Nothing to summarize: the text is empty.")
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        ckpt_path = work_dir / CHECKPOINT_NAME
        key = self._job_key(sections, kind, language)
        state = _load_checkpoint(ckpt_path, key) or {"key": key, "done": {}}

        lang = prompts.language_name(language)
        total = len(sections) + 1  # every section, plus the final summary
        for i, section in enumerate(sections):
            if str(i) in state["done"]:
                continue
            if should_stop and should_stop():
                return None
            if on_progress:
                on_progress(i, total)
            state["done"][str(i)] = self._ask(
                prompts.SECTION_PROMPT, part=i + 1, parts=len(sections),
                kind=kind, language=lang, text=section.text,
            )
            write_json_atomic(ckpt_path, state)

        if should_stop and should_stop():
            return None
        if on_progress:
            on_progress(len(sections), total)
        partials = [state["done"][str(i)] for i in range(len(sections))]
        overview = self._final(partials, kind, lang)
        if on_progress:
            on_progress(total, total)

        result = SummaryResult(
            kind=kind,
            language=language,
            overview=overview.model_dump(),
            sections=[SectionSummary(s.label, t) for s, t in zip(sections, partials)],
        )
        write_json_atomic(work_dir / "summary.json", result.to_dict())
        ckpt_path.unlink(missing_ok=True)
        return result

    def _final(self, partials: list[str], kind: str, lang: str) -> BaseModel:
        text = _join(partials)
        # Merge in rounds until everything fits in one prompt.
        while len(text) > MAX_SECTION_CHARS and len(partials) > 1:
            partials = [
                self._ask(prompts.COLLAPSE_PROMPT, kind=kind, language=lang, text=_join(group))
                for group in _groups(partials, MAX_SECTION_CHARS)
            ]
            text = _join(partials)
        chain = prompts.FINAL_PROMPT | structured(self.llm, KINDS[kind])
        return chain.invoke({"kind": kind, "language": lang, "text": text})

    def _job_key(self, sections: list[Section], kind: str, language: str) -> str:
        h = hashlib.sha256()
        for part in (kind, language, self.model_name, *(s.text for s in sections)):
            h.update(part.encode("utf-8"))
            h.update(b"\0")
        return h.hexdigest()


def _join(parts: list[str]) -> str:
    return "\n\n---\n\n".join(parts)


def _groups(parts: list[str], max_chars: int) -> list[list[str]]:
    """Consecutive groups whose joined length stays under max_chars (at least 2 per group)."""
    groups: list[list[str]] = [[]]
    size = 0
    for p in parts:
        if len(groups[-1]) >= 2 and size + len(p) > max_chars:
            groups.append([])
            size = 0
        groups[-1].append(p)
        size += len(p)
    return groups


def _load_checkpoint(path: Path, key: str) -> dict | None:
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if state.get("key") == key else None
