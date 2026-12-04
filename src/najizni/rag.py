"""Chat with one recording or document (retrieval-augmented generation).

1. The transcript or document is cut into small pieces (about a minute of
   speech, or a part of a page). Each piece remembers where it came from:
   a time like [12:40] or a page like [p. 3].
2. The pieces are embedded with a local Ollama model and stored in a Chroma
   index inside the file's library folder. This runs once per file, and like
   transcription it resumes if it is stopped.
3. For each question the closest pieces are retrieved, and the language
   model answers from them only, citing the places it used.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_text_splitters import RecursiveCharacterTextSplitter

from .content import detect_language
from .documents import Document
from .prompts import language_name
from .storage import write_json_atomic
from .transcribe import Transcript, format_time

CHUNK_SECONDS = 75
CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
TOP_K = 6
BATCH = 32
HISTORY_TURNS = 3
INDEX_DIR = "chat_index"
CHAT_FILE = "chat.json"

ProgressFn = Callable[[int, int], None]  # (pieces done, total pieces)
StopFn = Callable[[], bool]


@dataclass
class Chunk:
    text: str
    cite: str  # "12:40", "p. 3" or "part 2"
    order: int  # position in the file, to list sources in reading order


@dataclass
class Source:
    cite: str
    text: str


@dataclass
class ChatAnswer:
    question: str
    text: str
    sources: list[Source] = field(default_factory=list)


# ----- cutting the content into pieces -----

def chunks_from_transcript(t: Transcript, seconds: int = CHUNK_SECONDS,
                           max_chars: int = CHUNK_CHARS) -> list[Chunk]:
    """About a minute of speech per piece. The last line of a piece is repeated
    at the start of the next one, so a sentence cut in two is still found."""
    chunks: list[Chunk] = []
    current: list = []

    def flush():
        if current:
            text = " ".join(s.text for s in current)
            chunks.append(Chunk(text, format_time(current[0].start), len(chunks)))

    for seg in t.segments:
        size = sum(len(s.text) + 1 for s in current)
        if current and (seg.end - current[0].start > seconds or size + len(seg.text) > max_chars):
            flush()
            current = current[-1:] if len(current) > 1 else []
        current.append(seg)
    flush()
    return chunks


def chunks_from_document(doc: Document, max_chars: int = CHUNK_CHARS,
                         overlap: int = CHUNK_OVERLAP) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars, chunk_overlap=overlap,
        separators=["\n\n", "\n", ". ", "۔ ", "، ", " ", ""],
    )
    single = len(doc.pages) == 1  # a .txt file has no pages: number its parts
    chunks: list[Chunk] = []
    for number, page in enumerate(doc.pages, 1):
        if not page.strip():
            continue
        for piece in splitter.split_text(page):
            cite = f"part {len(chunks) + 1}" if single else f"p. {number}"
            chunks.append(Chunk(piece, cite, len(chunks)))
    return chunks


def fingerprint(chunks: list[Chunk], embed_model: str) -> str:
    h = hashlib.sha1(embed_model.encode("utf-8"))
    for c in chunks:
        h.update(f"{c.cite}\x00{c.text}\x01".encode())
    return h.hexdigest()


# ----- the search index -----

class ChatIndex:
    """A Chroma index of one file's pieces, stored in `<item>/chat_index`.

    `embeddings` is any LangChain Embeddings object: Ollama in the app,
    a small fake in the tests.
    """

    def __init__(self, item_dir: str | Path, embeddings, embed_model: str):
        self.folder = Path(item_dir) / INDEX_DIR
        self.info_path = self.folder / "index.json"
        self.embeddings = embeddings
        self.embed_model = embed_model
        self._store = None

    def _open(self):
        if self._store is None:
            import chromadb
            from langchain_chroma import Chroma

            self.folder.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(
                path=str(self.folder),
                settings=chromadb.config.Settings(anonymized_telemetry=False),
            )
            self._store = Chroma(
                collection_name="pieces",
                embedding_function=self.embeddings,
                client=client,
                collection_metadata={"hnsw:space": "cosine"},
            )
        return self._store

    def _info(self) -> dict:
        try:
            return json.loads(self.info_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def is_ready(self, chunks: list[Chunk]) -> bool:
        info = self._info()
        return info.get("complete") is True and info.get("fingerprint") == fingerprint(
            chunks, self.embed_model)

    def build(self, chunks: list[Chunk], on_progress: ProgressFn | None = None,
              should_stop: StopFn | None = None) -> bool:
        """Embed the pieces that are not indexed yet. Returns False if stopped."""
        fp = fingerprint(chunks, self.embed_model)
        info = self._info()
        store = self._open()
        if info.get("fingerprint") != fp:
            # New file content or another embedding model: start over.
            # (Emptying the collection, not deleting the folder: Chroma keeps
            # the database open for the whole process.)
            store.reset_collection()
            info = {"fingerprint": fp, "count": len(chunks), "complete": False}
        elif info.get("complete"):
            return True
        write_json_atomic(self.info_path, info)

        ids = [f"piece-{c.order}" for c in chunks]
        have = set(store.get(ids=ids, include=[])["ids"]) if ids else set()
        todo = [c for c, i in zip(chunks, ids, strict=True) if i not in have]
        done = len(chunks) - len(todo)
        for start in range(0, len(todo), BATCH):
            if should_stop and should_stop():
                return False
            if on_progress:
                on_progress(done, len(chunks))
            batch = todo[start:start + BATCH]
            store.add_texts(
                [c.text for c in batch],
                metadatas=[{"cite": c.cite, "order": c.order} for c in batch],
                ids=[f"piece-{c.order}" for c in batch],
            )
            done += len(batch)
        if on_progress:
            on_progress(len(chunks), len(chunks))
        info["complete"] = True
        write_json_atomic(self.info_path, info)
        return True

    def search(self, query: str, k: int = TOP_K) -> list[Source]:
        docs = self._open().similarity_search(query, k=k)
        docs.sort(key=lambda d: d.metadata.get("order", 0))
        return [Source(d.metadata.get("cite", ""), d.page_content) for d in docs]

    def close(self) -> None:
        self._store = None


# ----- answering -----

ANSWER_PROMPT = ChatPromptTemplate.from_messages([
    ("system", (
     "You answer questions about one {kind}, using only the excerpts below. "
     "Each excerpt starts with its place in square brackets, like [12:40] or [p. 3]. "
     "After each fact you use, cite its place in the same square brackets. "
     "The excerpts may come from an automatic transcript with recognition errors: "
     "fix obvious mistakes silently. If the excerpts do not contain the answer, say "
     "so plainly and do not guess. Answer in {language}, clearly and briefly.\n\n"
     "Excerpts:\n{context}")),
    MessagesPlaceholder("history"),
    ("human", "{question}"),
])


class ChatSession:
    """A conversation about one file. History is saved in `<item>/chat.json`."""

    def __init__(self, llm, index: ChatIndex, item_dir: str | Path, kind: str = "lecture"):
        self.chain = ANSWER_PROMPT | llm | StrOutputParser()
        self.index = index
        self.path = Path(item_dir) / CHAT_FILE
        self.kind = kind
        self.turns: list[ChatAnswer] = self._load()

    def _load(self) -> list[ChatAnswer]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [ChatAnswer(t["question"], t["text"], [Source(**s) for s in t["sources"]])
                    for t in data.get("turns", [])]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def _save(self) -> None:
        write_json_atomic(self.path, {"turns": [asdict(t) for t in self.turns]})

    def clear(self) -> None:
        self.turns = []
        self.path.unlink(missing_ok=True)

    def _history(self) -> list[tuple[str, str]]:
        messages = []
        for t in self.turns[-HISTORY_TURNS:]:
            messages += [("human", t.question), ("ai", t.text)]
        return messages

    def ask(self, question: str) -> ChatAnswer:
        question = question.strip()
        query = question
        if self.turns and len(question.split()) < 8:
            # Short follow-ups ("and the second one?") are searched together
            # with the previous question, so they still find the right place.
            query = f"{self.turns[-1].question} {question}"
        sources = self.index.search(query)
        context = "\n\n".join(f"[{s.cite}] {s.text}" for s in sources)
        text = self.chain.invoke({
            "kind": self.kind,
            "language": language_name(detect_language(question)),
            "context": context or "(nothing found)",
            "history": self._history(),
            "question": question,
        }).strip()
        answer = ChatAnswer(question, text, sources)
        self.turns.append(answer)
        self._save()
        return answer
