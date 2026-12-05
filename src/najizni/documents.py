"""Text extraction from txt, md, pdf and docx files.

Documents skip transcription and go straight to summary, chat and exam. Each
document keeps its pages (PDF) or a single page (txt, docx) so chat answers can
cite "p. 3".
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path


class DocumentError(Exception):
    """A document that cannot be read."""


@dataclass
class Document:
    source: str
    pages: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p for p in self.pages if p)


def _clean(text: str) -> str:
    # NFKC turns Arabic "presentation forms" that some PDFs contain back into
    # normal letters, so search and the language model see real Arabic text.
    text = unicodedata.normalize("NFKC", text)
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    # utf-8 first; cp1256 is the common Windows Arabic encoding for old files.
    for encoding in ("utf-8-sig", "cp1256"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def load_document(path: str | Path) -> Document:
    path = Path(path)
    ext = path.suffix.lower()
    try:
        if ext in (".txt", ".md"):
            pages = [_read_text_file(path)]
        elif ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            pages = [page.extract_text() or "" for page in reader.pages]
        elif ext == ".docx":
            import docx

            pages = ["\n".join(p.text for p in docx.Document(str(path)).paragraphs)]
        else:
            raise DocumentError(f"Unsupported document type: {ext}")
    except DocumentError:
        raise
    except Exception as exc:  # pypdf/python-docx raise many different types
        raise DocumentError(f"Cannot read {path.name}: {exc}") from exc

    doc = Document(path.name, [_clean(p) for p in pages])
    if not doc.text:
        hint = " It may be a scanned PDF (images of pages), which needs OCR." if ext == ".pdf" else ""
        raise DocumentError(f"No text found in {path.name}.{hint}")
    return doc
