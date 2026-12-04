"""Exams from a recording or a document.

1. The number of questions is shared between the sections (about 25 minutes,
   or a few pages, each) by length, so the whole file is covered, not only
   its beginning.
2. Each section gets its questions from the model as structured JSON.
3. Every question is checked before it is kept: a multiple-choice question
   needs 4 different options and an answer that is one of them; repeated
   questions are dropped. A few spare questions are asked for, so the exam
   still has the requested length when some are dropped.
4. Options are shuffled, because models tend to put the right answer first.

Progress is saved after each section, so a long job resumes after a stop.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import prompts
from .content import Section, label_in
from .llm import structured
from .schemas import ExamQuestion, QuestionSet
from .storage import write_json_atomic

CHECKPOINT_NAME = "exam.partial.json"
EXAM_FILE = "exam.json"
TYPES = tuple(prompts.EXAM_TYPES)
LEVELS = tuple(prompts.EXAM_LEVELS)
MAX_QUESTIONS = 50
MAX_PER_SECTION = 12  # more than this in one request and small models repeat themselves

ProgressFn = Callable[[int, int], None]  # (sections done, total sections)
StopFn = Callable[[], bool]


@dataclass
class Question:
    type: str  # "mcq" or "short"
    question: str
    answer: str  # the correct option, or a model answer
    explanation: str
    cite: str  # where in the file: "25:00 – 50:00" or "pp. 3–5"
    options: list[str] = field(default_factory=list)
    correct: int | None = None  # index of the right option (mcq)

    def is_correct(self, choice: int) -> bool:
        return self.type == "mcq" and choice == self.correct


@dataclass
class Exam:
    language: str
    level: str
    questions: list[Question]
    key: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Exam:
        return cls(data["language"], data["level"],
                   [Question(**q) for q in data["questions"]], data.get("key", ""))

    def letters(self) -> list[str]:
        return _LETTERS["ar" if self.language == "ar" else "en"]

    def to_markdown(self, with_answers: bool = True) -> str:
        h = _HEADINGS["ar" if self.language == "ar" else "en"]
        letters = self.letters()
        out = [f"# {h['exam']}", ""]
        for n, q in enumerate(self.questions, 1):
            out.append(f"**{n}. {q.question}**")
            out.append("")
            if q.type == "mcq":
                out += [f"- {letters[i]}) {opt}" for i, opt in enumerate(q.options)]
            else:
                out.append("_" * 40)
            out.append("")
        if with_answers:
            out += [f"## {h['answers']}", ""]
            for n, q in enumerate(self.questions, 1):
                right = (f"{letters[q.correct]}) {q.answer}" if q.type == "mcq" else q.answer)
                out.append(f"{n}. **{right}** — {q.explanation} [{label_in(q.cite, self.language)}]")
        return "\n".join(out) + "\n"


_LETTERS = {"en": ["A", "B", "C", "D", "E"], "ar": ["أ", "ب", "ج", "د", "هـ"]}
_HEADINGS = {
    "en": {"exam": "Exam", "answers": "Answers"},
    "ar": {"exam": "الاختبار", "answers": "الإجابات"},
}


# ----- planning and checking -----

def allocate(total: int, weights: list[int]) -> list[int]:
    """Share `total` questions between sections in proportion to `weights`."""
    s = sum(weights)
    if total <= 0 or s <= 0:
        return [0] * len(weights)
    raw = [total * w / s for w in weights]
    quotas = [math.floor(r) for r in raw]
    by_remainder = sorted(range(len(raw)), key=lambda i: raw[i] - quotas[i], reverse=True)
    for i in by_remainder[: total - sum(quotas)]:
        quotas[i] += 1
    return quotas


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join("".join(ch for ch in text if ch.isalnum() or ch.isspace()).split())


def check_question(q: ExamQuestion, types: str, cite: str) -> Question | None:
    """A clean Question, or None if this one cannot be used."""
    text = q.question.strip()
    answer = q.answer.strip()
    if len(text) < 8 or not answer:
        return None
    if types != "mixed" and q.type != types:
        return None
    if q.type == "short":
        return Question("short", text, answer, q.explanation.strip(), cite)

    options = [o.strip() for o in q.options if o.strip()]
    if len(options) != 4 or len({_norm(o) for o in options}) != 4:
        return None
    keys = [_norm(o) for o in options]
    target = _norm(answer)
    if target in keys:
        correct = keys.index(target)
    elif len(target) == 1 and target in "abcd":  # "B" instead of the option itself
        correct = "abcd".index(target)
    else:
        return None
    right = options[correct]
    random.Random(text).shuffle(options)  # the same question always gets the same order
    return Question("mcq", text, right, q.explanation.strip(), cite,
                    options, options.index(right))


# ----- making the exam -----

class ExamMaker:
    """`llm` is a LangChain chat model; tests pass a fake one."""

    def __init__(self, llm, model_name: str = ""):
        self.llm = llm
        self.model_name = model_name

    def make(
        self,
        sections: list[Section],
        language: str,
        work_dir: str | Path,
        count: int = 10,
        types: str = "mixed",
        level: str = "medium",
        kind: str = "lecture",
        on_progress: ProgressFn | None = None,
        should_stop: StopFn | None = None,
    ) -> Exam | None:
        """Make an exam. Returns None if stopped; calling again resumes."""
        if types not in TYPES:
            raise ValueError(f"types must be one of {TYPES}")
        if level not in LEVELS:
            raise ValueError(f"level must be one of {LEVELS}")
        if not 1 <= count <= MAX_QUESTIONS:
            raise ValueError(f"An exam has 1 to {MAX_QUESTIONS} questions.")
        if not sections:
            raise ValueError("Nothing to ask about: the text is empty.")
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        ckpt_path = work_dir / CHECKPOINT_NAME
        key = self.job_key(sections, language, count, types, level, kind)
        state = _load_checkpoint(ckpt_path, key) or {"key": key, "done": {}}

        quotas = allocate(count, [len(s.text) for s in sections])
        quotas = [min(q, MAX_PER_SECTION) for q in quotas]
        planned = [i for i, q in enumerate(quotas) if q]
        lang = prompts.language_name(language)
        for step, i in enumerate(planned):
            if str(i) in state["done"]:
                continue
            if should_stop and should_stop():
                return None
            if on_progress:
                on_progress(step, len(planned))
            ask = min(quotas[i] + max(1, quotas[i] // 4), MAX_PER_SECTION)  # a few spares
            chain = prompts.EXAM_PROMPT | structured(self.llm, QuestionSet)
            result = chain.invoke({
                "part": i + 1, "parts": len(sections), "kind": kind, "count": ask,
                "types": prompts.EXAM_TYPES[types], "level": prompts.EXAM_LEVELS[level],
                "language": lang, "text": sections[i].text,
            })
            kept = [check_question(q, types, sections[i].label) for q in result.questions]
            state["done"][str(i)] = [asdict(q) for q in kept if q]
            write_json_atomic(ckpt_path, state)
        if on_progress:
            on_progress(len(planned), len(planned))

        exam = Exam(language, level, self._choose(state, planned, quotas, count), key)
        write_json_atomic(work_dir / EXAM_FILE, exam.to_dict())
        ckpt_path.unlink(missing_ok=True)
        return exam

    @staticmethod
    def _choose(state: dict, planned: list[int], quotas: list[int], count: int) -> list[Question]:
        """Each section's share first, then spares to make up for dropped ones."""
        seen: set[str] = set()
        chosen: dict[int, list[Question]] = {i: [] for i in planned}
        spares: list[tuple[int, Question]] = []
        for i in planned:
            for raw in state["done"][str(i)]:
                q = Question(**raw)
                if _norm(q.question) in seen:
                    continue
                seen.add(_norm(q.question))
                if len(chosen[i]) < quotas[i]:
                    chosen[i].append(q)
                else:
                    spares.append((i, q))
        missing = count - sum(len(v) for v in chosen.values())
        for i, q in spares[:max(0, missing)]:
            chosen[i].append(q)
        return [q for i in planned for q in chosen[i]]  # in the order of the file

    def job_key(self, sections: list[Section], language: str, count: int, types: str,
                level: str, kind: str) -> str:
        h = hashlib.sha256()
        for part in (language, str(count), types, level, kind, self.model_name,
                     *(s.text for s in sections)):
            h.update(part.encode("utf-8"))
            h.update(b"\0")
        return h.hexdigest()


def load_exam(work_dir: str | Path) -> Exam | None:
    try:
        data = json.loads((Path(work_dir) / EXAM_FILE).read_text(encoding="utf-8"))
        return Exam.from_dict(data)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _load_checkpoint(path: Path, key: str) -> dict | None:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if state.get("key") == key else None
