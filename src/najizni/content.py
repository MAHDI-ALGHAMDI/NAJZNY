"""Turn a transcript or a document into sections the language model can read.

A 4-hour lecture is far too long for one prompt, so it is cut into sections of
about 25 minutes (or a few pages), each small enough to fit the model's
context. Summaries, and later chat and exams, work section by section.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .documents import Document
from .transcribe import Transcript, format_time

SECTION_SECONDS = 25 * 60
# About 8-10k tokens of Arabic, fewer for English: fits CONTEXT_TOKENS with room
# for instructions and the answer.
MAX_SECTION_CHARS = 12_000


@dataclass
class Section:
    label: str  # "25:00 – 50:00" or "pp. 3–5"
    text: str
    start: float | None = None
    end: float | None = None


def sections_from_transcript(
    t: Transcript, seconds: int = SECTION_SECONDS, max_chars: int = MAX_SECTION_CHARS
) -> list[Section]:
    sections: list[Section] = []
    current: list = []
    size = 0

    def flush():
        nonlocal current, size
        if current:
            start, end = current[0].start, current[-1].end
            sections.append(Section(
                f"{format_time(start)} – {format_time(end)}",
                " ".join(s.text for s in current), start, end,
            ))
        current, size = [], 0

    for seg in t.segments:
        too_long = current and seg.end - current[0].start > seconds
        too_big = current and size + len(seg.text) + 1 > max_chars
        if too_long or too_big:
            flush()
        current.append(seg)
        size += len(seg.text) + 1
    flush()
    return sections


def _split_long(text: str, max_chars: int) -> list[str]:
    """Cut text longer than max_chars at spaces (or hard, if there are none)."""
    pieces = []
    while len(text) > max_chars:
        cut = text.rfind(" ", 0, max_chars)
        cut = cut if cut > max_chars // 2 else max_chars
        pieces.append(text[:cut])
        text = text[cut:].lstrip()
    if text:
        pieces.append(text)
    return pieces


def sections_from_document(d: Document, max_chars: int = MAX_SECTION_CHARS) -> list[Section]:
    # (page number, text) pieces, each at most max_chars long.
    pieces = [(n, p) for n, page in enumerate(d.pages, 1) for p in _split_long(page, max_chars)]
    paged = len(d.pages) > 1  # PDFs have pages; txt and docx are one long page

    sections: list[Section] = []
    group: list[tuple[int, str]] = []
    size = 0

    def flush():
        if not group:
            return
        if paged:
            a, b = group[0][0], group[-1][0]
            label = f"p. {a}" if a == b else f"pp. {a}–{b}"
        else:
            label = f"part {len(sections) + 1}"
        sections.append(Section(label, "\n\n".join(t for _, t in group)))

    for number, text in pieces:
        if group and size + len(text) > max_chars:
            flush()
            group, size = [], 0
        group.append((number, text))
        size += len(text)
    flush()
    return sections


def detect_language(text: str) -> str:
    """'ar' if most letters are Arabic, else 'en'. Good enough to pick the reply language."""
    letters = [c for c in text[:5000] if c.isalpha()]
    if not letters:
        return "en"
    arabic = sum(1 for c in letters if "؀" <= c <= "ۿ" or "ݐ" <= c <= "ݿ")
    return "ar" if arabic / len(letters) > 0.5 else "en"



def label_in(label: str, language: str) -> str:
    """A section's place, written for the reader: "0:00 – 25:00" stays as is in
    English and becomes "0:00 إلى 25:00" in Arabic. With an Arabic word between
    the numbers, the range also reads in the right order in a right-to-left line."""
    if language != "ar":
        return label
    label = re.sub(r"^pp?\. ", "ص ", label)
    label = re.sub(r"^part ", "جزء ", label)
    return re.sub(r"\s*–\s*", " إلى ", label)
